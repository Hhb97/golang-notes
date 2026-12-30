---
level: 进阶
tags: [database/sql, 连接池, 事务, 连接泄漏, sql.Null]
summary: 用一个几十行的内存假驱动，把连接池的占用、归还、泄漏和事务自锁真实跑出来，并给出参数怎么定。
---

# database/sql：连接池与事务

> [!ABSTRACT] 一句话版本
> - `sql.DB` 是**连接池**，不是一条连接：全程序共用一个，不要每次请求都 `Open`。
> - 池子默认**不限连接数、只留 2 条空闲**，也没有「获取连接超时」，全靠传进去的 `ctx`。
> - `Rows` 不关闭就占着连接不还；事务里误用 `db` 会再要一条连接，池子小的时候自己等自己。

## 一、sql.DB 是连接池

Java 里要引入 HikariCP，再配一个 `DataSource`。Go 的 `sql.DB` 自带池子，角色就等于 `DataSource`：并发安全，要用时借一条连接，用完归还。标准库只有池子和接口，访问具体数据库要另外引入驱动。

为了让例子在哪都能跑，这里写一个**内存假驱动**，只有一张 `meters(id, kwh)` 表。它不解析 SQL，只看参数，够用来观察池子的行为。先是数据和结果集：

```go
type memDB struct {
	conns, prepares atomic.Int64     // 建过几条连接、预编译过几次
	rows            [][]driver.Value // 每行是 id, kwh
}
type memConn struct { // 一条连接，兼做事务
	d      *memDB
	backup [][]driver.Value // 事务里改过数据才有，回滚时用
}

type memRows [][]driver.Value // 还没读的行

var _ driver.Rows = (*memRows)(nil) // 少写一个方法，这行就编译不过

func (r *memRows) Columns() []string { return []string{"id", "kwh"} }
func (r *memRows) Close() error      { return nil }
func (r *memRows) Next(dst []driver.Value) error {
	if len(*r) == 0 {
		return io.EOF
	}
	copy(dst, (*r)[0])
	*r = (*r)[1:]
	return nil
}
```

再是语句。`Query` 按编号查，`Exec` 按编号加上一个增量：

```go
type memStmt struct {
	c *memConn
	q string
}

func (s *memStmt) Close() error  { return nil }
func (s *memStmt) NumInput() int { return strings.Count(s.q, "?") }
func (s *memStmt) Exec(a []driver.Value) (driver.Result, error) { // 参数：增量, id
	d := s.c.d
	if s.c.backup == nil {
		s.c.backup = slices.Clone(d.rows)
	}
	for i, r := range d.rows {
		if r[0] == a[1] {
			d.rows[i] = []driver.Value{r[0], r[1].(float64) + a[0].(float64)}
			return driver.RowsAffected(1), nil
		}
	}
	return driver.RowsAffected(0), nil
}
func (s *memStmt) Query(a []driver.Value) (driver.Rows, error) { // 参数：无，或 id
	out := &memRows{}
	for _, r := range s.c.d.rows {
		if len(a) == 0 || r[0] == a[0] {
			*out = append(*out, r)
		}
	}
	return out, nil
}
```

最后是建连接和事务：

```go
func (d *memDB) Driver() driver.Driver { return nil }
func (d *memDB) Connect(context.Context) (driver.Conn, error) {
	d.conns.Add(1)
	return &memConn{d: d}, nil
}
func (c *memConn) Prepare(q string) (driver.Stmt, error) {
	c.d.prepares.Add(1)
	return &memStmt{c, q}, nil
}
func (c *memConn) Begin() (driver.Tx, error) { c.backup = nil; return c, nil }
func (c *memConn) Commit() error             { return nil }
func (c *memConn) Close() error              { return nil }
func (c *memConn) Rollback() error {
	if c.backup != nil {
		c.d.rows = c.backup
	}
	return nil
}
```

```go
func open(maxOpen int) (*sql.DB, *memDB) { // 0 表示不限
	d := &memDB{rows: [][]driver.Value{{"M1", 320.0}, {"M2", 80.0}, {"M3", nil}}}
	db := sql.OpenDB(d) // 真实驱动用 sql.Open("驱动名", 连接串)
	db.SetMaxOpenConns(maxOpen)
	return db, d
}

func main() {
	db, d := open(0)
	defer db.Close()
	fmt.Println("打开之后：", d.conns.Load())
	db.Ping()
	fmt.Println("Ping 之后：", d.conns.Load())
}
```

```output
打开之后： 0
Ping 之后： 1
```

`sql.Open` 不会真的去连数据库，地址写错也不报错。启动时要跟一句 `PingContext`，让配置问题马上暴露。

## 二、查询：Query、QueryRow、Exec

| 方法 | 用在 | 什么时候还连接 |
| --- | --- | --- |
| `QueryContext` | 多行 | `Next` 返回 `false` 或 `rows.Close()` 时 |
| `QueryRowContext` | 最多一行 | `Scan` 时，所以**必须调用 `Scan`** |
| `ExecContext` | 增删改 | 立刻；用 `RowsAffected` 看改了几行 |

不带 `Context` 的版本等于没有超时，服务代码里不要用。下面是查多行的固定写法：

```go
type Meter struct {
	ID  string
	Kwh sql.Null[float64] // 1.22 起；V 是值，Valid 表示不是 NULL
}

func list(ctx context.Context, db *sql.DB) ([]Meter, error) {
	rows, err := db.QueryContext(ctx, "SELECT id, kwh FROM meters")
	if err != nil {
		return nil, err
	}
	defer rows.Close() // ① 中途 return 也能归还连接
	var out []Meter
	for rows.Next() {
		var m Meter
		if err := rows.Scan(&m.ID, &m.Kwh); err != nil {
			return nil, err
		}
		out = append(out, m)
	}
	return out, rows.Err() // ② 循环结束可能是读完了，也可能是中途断了
}

func main() {
	ctx := context.Background()
	db, _ := open(0)
	defer db.Close()
	ms, err := list(ctx, db)
	fmt.Println(ms, err)

	q := "SELECT id, kwh FROM meters WHERE id = ?"
	var id string
	var kwh float64
	fmt.Println(db.QueryRowContext(ctx, q, "M3").Scan(&id, &kwh))
	err = db.QueryRowContext(ctx, q, "M9' OR '1'='1").Scan(&id, &kwh)
	fmt.Println(err, errors.Is(err, sql.ErrNoRows))
}
```

```output
[{M1 {320 true}} {M2 {80 true}} {M3 {0 false}}] <nil>
sql: Scan error on column index 1, name "kwh": converting NULL to float64 is unsupported
sql: no rows in result set true
```

- **NULL**：直接扫进 `float64` 会报错，不会像 `ResultSet.getDouble` 那样悄悄给 0。用 `sql.Null[T]`，或者用指针 `*float64`。
- **查不到**：`QueryRow` 返回 `sql.ErrNoRows`，要和真正的错误分开处理。
- **占位符**：参数和 SQL 分开传给驱动，`M9' OR '1'='1` 只是一个查不到的编号。用 `fmt.Sprintf` 拼就成了注入。它等于 MyBatis 的 `#{}`，拼接等于 `${}`。占位符写法由驱动决定，MySQL 用 `?`，PostgreSQL 用 `$1`。
- 表名、排序列不能用占位符，要对照白名单。

## 三、池子的四个参数

| 参数 | 默认 | 对应 HikariCP | 怎么定 |
| --- | --- | --- | --- |
| `SetMaxOpenConns` | 不限 | `maximumPoolSize` | **必须设**。实例数 × 它，要小于数据库的连接上限 |
| `SetMaxIdleConns` | 2 | 没有（`minimumIdle` 是下限，它是上限） | 设成和上面一样，避免反复建连接 |
| `SetConnMaxLifetime` | 不限 | `maxLifetime` | 比数据库、代理的断开时间短，常用 5～30 分钟 |
| `SetConnMaxIdleTime` | 不限 | `idleTimeout` | 想让低峰期缩容时设 |
| 没有 | 一直等 | `connectionTimeout` | 只能靠 `ctx` 的超时 |

空闲上限只有 2，并发一高就会不停地建、不停地关。每轮同时借 10 条再还回去，跑 3 轮：

```go
func churn(idle int) (int64, int64) {
	db, d := open(10)
	defer db.Close()
	if idle > 0 {
		db.SetMaxIdleConns(idle)
	}
	for range 3 {
		var held []*sql.Conn
		for range 10 {
			c, _ := db.Conn(context.Background()) // 借一条，自己拿着
			held = append(held, c)
		}
		for _, c := range held {
			c.Close() // 归还，不是断开
		}
	}
	return d.conns.Load(), db.Stats().MaxIdleClosed
}

func main() {
	fmt.Println(churn(0))  // 默认 2
	fmt.Println(churn(10)) // 和最大连接数一致
}
```

```output
26 24
10 0
```

两个数分别是建过的连接和因空闲超额关掉的连接。默认值下第 1 轮建 10 条、留 2 条，后两轮各补 8 条，共 26 条；设成 10 就一直是那 10 条。

最大连接数从小往大试，10～20 起步，看 `db.Stats()` 的 `WaitCount` 和 `WaitDuration`。一直在涨才考虑加，加之前先确认不是慢查询或泄漏。连接不是越多越快，数据库同时能干的活受 CPU 和磁盘限制。

## 四、事务：写一个模板函数

没有 `@Transactional`，但可以把「开始、提交、回滚」收进一个函数，业务只写中间那段：

```go
func inTx(ctx context.Context, db *sql.DB, fn func(*sql.Tx) error) error {
	tx, err := db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback() // 提交之后再调用只会返回 ErrTxDone；panic 时也能回滚
	if err := fn(tx); err != nil {
		return err
	}
	return tx.Commit() // 提交也可能失败，错误要返回
}

func add(ctx context.Context, tx *sql.Tx, id string, n float64) error {
	res, err := tx.ExecContext(ctx, "UPDATE meters SET kwh = kwh + ? WHERE id = ?", n, id)
	if err != nil {
		return err
	}
	if c, _ := res.RowsAffected(); c != 1 {
		return fmt.Errorf("没有电表 %s", id)
	}
	return nil
}

// move 把 n 度电从一块表的账上挪到另一块。
func move(ctx context.Context, db *sql.DB, from, to string, n float64) error {
	return inTx(ctx, db, func(tx *sql.Tx) error {
		if err := add(ctx, tx, from, -n); err != nil {
			return err
		}
		return add(ctx, tx, to, n)
	})
}
```

```go
func main() {
	db, d := open(2)
	defer db.Close()
	ctx := context.Background()
	fmt.Println(move(ctx, db, "M1", "M2", 20), d.rows)
	fmt.Println(move(ctx, db, "M1", "M9", 20), d.rows) // 第二条更新失败
}
```

```output
<nil> [[M1 300] [M2 100] [M3 <nil>]]
没有电表 M9 [[M1 300] [M2 100] [M3 <nil>]]
```

第二次调用先扣了 M1 的 20 度，发现 M9 不存在后回滚，M1 仍是 300。

| 点 | `@Transactional` | Go |
| --- | --- | --- |
| 事务放在哪 | `ThreadLocal`，看不见 | `*sql.Tx` 变量，**显式往下传** |
| 什么时候回滚 | 默认只对运行时异常和 `Error` | 返回任何 `error` 都回滚，由模板决定 |
| 自己调自己 | 绕过代理，失效 | 没有代理，不存在 |
| 传播行为 | 七种 | 没有，自己决定传 `tx` 还是新开一个 |

想让同一个查询函数既能单独用又能放进事务，参数用一个小接口，写上 `ExecContext`、`QueryContext`、`QueryRowContext` 三个方法，`*sql.DB` 和 `*sql.Tx` 都满足它。这是[接口由使用方定义](#/core/interface)的典型用法。

## 五、取消与预编译

`ctx` 管三件事：等连接、执行语句、事务的寿命。`BeginTx` 的 ctx 一取消，事务自动回滚。执行到一半能不能真的让数据库停下来，取决于驱动。

每次 `db.QueryContext` 带参数时，如果驱动没有实现直接执行的接口，会先预编译、执行、再关闭。同一条语句要跑很多次，可以自己留着：

```go
func main() {
	ctx := context.Background()
	const q = "SELECT id, kwh FROM meters WHERE id = ?"
	var m Meter

	db, d := open(1)
	for range 100 {
		db.QueryRowContext(ctx, q, "M1").Scan(&m.ID, &m.Kwh)
	}
	fmt.Println("每次直接查，预编译次数：", d.prepares.Load())

	db, d = open(1)
	stmt, _ := db.PrepareContext(ctx, q)
	defer stmt.Close()
	for range 100 {
		stmt.QueryRowContext(ctx, "M1").Scan(&m.ID, &m.Kwh)
	}
	fmt.Println("复用 Stmt，预编译次数：", d.prepares.Load())
}
```

```output
每次直接查，预编译次数： 100
复用 Stmt，预编译次数： 1
```

`Stmt` 可以并发使用，但它在每条连接上都要各自预编译一次，池子里有 10 条连接就最多 10 次。中间隔着连接代理时预编译可能不可用，先查代理的文档。

## 六、手写 SQL、代码生成还是 ORM

下面是个人经验，不是定论：

| 方案 | 像 Java 里的 | 适合 | 代价 |
| --- | --- | --- | --- |
| 直接用 `database/sql` | `JdbcTemplate` | 表少、SQL 十几条 | `Scan` 要手写，列多了容易错位 |
| sqlc：写 SQL，生成 Go 代码 | MyBatis，但编译期就检查 | SQL 固定、看重类型安全 | 动态条件不好写 |
| GORM：结构体映射 | JPA、MyBatis-Plus | 后台管理、大量增删改查 | 生成的 SQL 要盯着看，零值默认不更新 |

我的顺序是先手写，SQL 多到烦了上 sqlc，后台管理类的项目直接用 GORM。不管选哪个，底下都是 `sql.DB`，本页的池子参数和事务问题照样存在。

## 例子：忘了关 Rows，池子怎么被耗干

最大 2 条连接，查一行就提前返回，没关 `rows`。第三次查询给 200 毫秒的超时：

```go
func first(ctx context.Context, db *sql.DB) (m Meter, err error) {
	rows, err := db.QueryContext(ctx, "SELECT id, kwh FROM meters")
	if err != nil {
		return m, err
	}
	rows.Next() // 只要第一行，忘了 defer rows.Close()
	err = rows.Scan(&m.ID, &m.Kwh)
	return m, err
}

func main() {
	db, _ := open(2)
	for i := range 3 {
		ctx := context.Background()
		if i == 2 { // 前两次不设超时，第三次设
			c, cancel := context.WithTimeout(ctx, 200*time.Millisecond)
			defer cancel()
			ctx = c
		}
		_, err := first(ctx, db)
		s := db.Stats()
		fmt.Printf("第 %d 次：err=%v 使用中=%d 空闲=%d 等待次数=%d\n",
			i+1, err, s.InUse, s.Idle, s.WaitCount)
	}
}
```

```output
第 1 次：err=<nil> 使用中=1 空闲=0 等待次数=0
第 2 次：err=<nil> 使用中=2 空闲=0 等待次数=0
第 3 次：err=context deadline exceeded 使用中=2 空闲=0 等待次数=1
```

<figure class="fig">
<svg viewBox="0 0 760 206" class="dg" role="img" aria-label="图 1：两条连接都被没关的 Rows 占着，第三次查询只能排队，等到 ctx 到期">
<text class="tb" x="20" y="24" dominant-baseline="middle">第 1 次</text>
<rect class="bg" x="20" y="40" width="200" height="100" rx="10"/>
<rect class="b3" x="36" y="58" width="76" height="64"/>
<text class="ts" x="74" y="90.5" text-anchor="middle" dominant-baseline="middle">连接 1</text>
<rect class="nf" x="128" y="58" width="76" height="64"/>
<text class="ts" x="166" y="90.5" text-anchor="middle" dominant-baseline="middle">还没建</text>
<text class="ts" x="20" y="162" dominant-baseline="middle">使用中 1，Rows 没关</text>
<text class="tb" x="280" y="24" dominant-baseline="middle">第 2 次</text>
<rect class="bg" x="280" y="40" width="200" height="100" rx="10"/>
<rect class="b3" x="296" y="58" width="76" height="64"/>
<text class="ts" x="334" y="90.5" text-anchor="middle" dominant-baseline="middle">连接 1</text>
<rect class="b3" x="388" y="58" width="76" height="64"/>
<text class="ts" x="426" y="90.5" text-anchor="middle" dominant-baseline="middle">连接 2</text>
<text class="ts" x="280" y="162" dominant-baseline="middle">使用中 2，到上限了</text>
<text class="tb" x="540" y="24" dominant-baseline="middle">第 3 次</text>
<rect class="bg" x="540" y="40" width="200" height="100" rx="10"/>
<rect class="b3" x="556" y="58" width="76" height="64"/>
<text class="ts" x="594" y="90.5" text-anchor="middle" dominant-baseline="middle">连接 1</text>
<rect class="b3" x="648" y="58" width="76" height="64"/>
<text class="ts" x="686" y="90.5" text-anchor="middle" dominant-baseline="middle">连接 2</text>
<rect class="b4" x="540" y="152" width="200" height="30"/>
<text class="ts" x="640" y="167.5" text-anchor="middle" dominant-baseline="middle">排队 200 ms 后超时</text>
<line class="l" x1="640" y1="152" x2="640" y2="140" marker-end="url(#arr)"/>
</svg>
<figcaption>图 1：两条连接都被没关的 Rows 占着，第三次查询只能排队，等到 ctx 到期</figcaption>
</figure>

| 次数 | 查询前使用中 | 发生了什么 | 结果 |
| --- | --- | --- | --- |
| 1 | 0 | 没有空闲，新建连接 1；没关，不归还 | 成功 |
| 2 | 1 | 没有空闲，没到上限，新建连接 2；也不归还 | 成功 |
| 3 | 2 | 到上限，排队，等待次数 +1 | 200 ms 后 `context deadline exceeded` |

最坑的地方是**报错的是第三次，出错的代码在前两次**，而且报的是超时，容易误以为数据库慢。判断方法：`InUse` 一直等于上限、数据库那边却很闲，就是泄漏。改法是在 `QueryContext` 判断完错误后马上 `defer rows.Close()`；只要一行的话，直接用 `QueryRowContext`。

如果前两次用的是会取消的 ctx，取消时 `Rows` 会被自动关掉，连接能还回来。所以给每个请求都带超时，也能给泄漏兜底。

## 深化：事务里误用 db，自己等自己

事务从开始到结束独占一条连接。这时如果在里面顺手调了 `db.Query`（而不是 `tx.Query`），它会去池子里**再要一条**。下面让 `workers` 个事务同时开始，再各自查一次，数一数有几个超时：

```go
func timeouts(workers, pool int, wrong bool) int64 {
	db, _ := open(pool)
	defer db.Close()
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	var begun, wg sync.WaitGroup
	var failed atomic.Int64
	begun.Add(workers)
	for range workers {
		wg.Go(func() {
			err := inTx(ctx, db, func(tx *sql.Tx) error {
				begun.Done()
				begun.Wait() // 等所有事务都拿到自己的连接
				query := tx.QueryRowContext
				if wrong {
					query = db.QueryRowContext // 又去池子里要一条
				}
				var id, kwh any
				return query(ctx, "SELECT id, kwh FROM meters").Scan(&id, &kwh)
			})
			if errors.Is(err, context.DeadlineExceeded) {
				failed.Add(1)
			}
		})
	}
	wg.Wait()
	return failed.Load()
}

func main() {
	fmt.Println("1 个事务，池子 1，误用 db：", timeouts(1, 1, true))
	fmt.Println("10 个事务，池子 10，误用 db：", timeouts(10, 10, true))
	fmt.Println("10 个事务，池子 11，误用 db：", timeouts(10, 11, true))
	fmt.Println("10 个事务，池子 10，用 tx：", timeouts(10, 10, false))
}
```

```output
1 个事务，池子 1，误用 db： 1
10 个事务，池子 10，误用 db： 10
10 个事务，池子 11，误用 db： 0
10 个事务，池子 10，用 tx： 0
```

<figure class="fig">
<svg viewBox="0 0 760 176" class="dg" role="img" aria-label="图 2：池子只有 1 条连接时的死循环：事务拿着它不放，里面的查询又在等它">
<rect class="b1" x="20" y="60" width="190" height="60" rx="8"/>
<text class="tb" x="115" y="81" text-anchor="middle" dominant-baseline="middle">事务 inTx</text>
<text class="ts" x="115" y="101" text-anchor="middle" dominant-baseline="middle">等里面的查询返回</text>
<rect class="b3" x="290" y="60" width="180" height="60" rx="8"/>
<text class="tb" x="380" y="81" text-anchor="middle" dominant-baseline="middle">连接 1（唯一一条）</text>
<text class="ts" x="380" y="101" text-anchor="middle" dominant-baseline="middle">归还要等事务结束</text>
<rect class="b4" x="550" y="60" width="190" height="60" rx="8"/>
<text class="tb" x="645" y="81" text-anchor="middle" dominant-baseline="middle">db.QueryRow</text>
<text class="ts" x="645" y="101" text-anchor="middle" dominant-baseline="middle">在池子里排队</text>
<line class="l" x1="210" y1="90" x2="290" y2="90" marker-end="url(#arr)"/>
<text class="ts" x="226" y="78" dominant-baseline="middle">占着</text>
<line class="l" x1="550" y1="90" x2="470" y2="90" marker-end="url(#arr)"/>
<text class="ts" x="492" y="78" dominant-baseline="middle">等它</text>
<line class="la" x1="115" y1="60" x2="115" y2="26"/>
<line class="la" x1="115" y1="26" x2="645" y2="26"/>
<line class="la" x1="645" y1="26" x2="645" y2="60" marker-end="url(#arr-a)"/>
<text class="ta" x="380" y="14" text-anchor="middle" dominant-baseline="middle">fn 里面调用，必须等它返回</text>
<line class="ld" x1="380" y1="120" x2="380" y2="144" marker-end="url(#arr)"/>
<text class="ts" x="380" y="158" text-anchor="middle" dominant-baseline="middle">没有 ctx 超时的话，这里会永远卡住，而且运行时不一定报死锁</text>
</svg>
<figcaption>图 2：池子只有 1 条连接时的死循环：事务拿着它不放，里面的查询又在等它</figcaption>
</figure>

第二行更值得警惕：池子有 10 条，平时测不出来，刚好 10 个事务同时进来就全部卡死。每个任务最多同时占 `Cm` 条连接、有 `Tn` 个并发任务时，池子至少要 `Tn × (Cm − 1) + 1` 条才不会互相等死：10 × (2 − 1) + 1 = 11，和第三行吻合。HikariCP 的文档里也有这个公式，Java 里 `REQUIRES_NEW` 会遇到同样的问题。

加大池子只是绕开，查询也不在事务里，读不到未提交的修改。正确的做法是**拿到 `tx` 的函数里不出现 `db`**：让 `fn` 只收 `tx`，业务方法的参数用前面说的小接口，从写法上就够不着 `db`。

## 常见坑

- **每个请求都 `sql.Open`**：等于每次建一个新池子，连接数很快打满数据库。在 `main` 里建一次，往下传。
- **循环结束不看 `rows.Err()`**：网络中断时 `Next` 也返回 `false`，拿到的是半份数据，还以为读完了。
- **在事务里调外部接口**：对方慢 3 秒，这条连接就占 3 秒，行锁也不放。先调接口，再开事务。
- **在 `rows` 没读完时又发一条查询**：循环里查明细会再占一条连接，和误用 `db` 一样可能互相等死。先读完关掉，或者改成一次连表查询。
- **`Stats` 里 `WaitCount` 涨了就加大连接数**：先查慢查询、长事务和没关的 `Rows`，否则只是把压力推给数据库。

## 自测题

> [!QUESTION] `sql.Open` 返回的 `err` 是 `nil`，能说明数据库连上了吗？
> 不能。例子里打开之后连接数是 0，`Ping` 之后才变成 1。启动时要用 `PingContext` 确认一次。

> [!QUESTION] 每轮同时借 10 条再归还，跑 5 轮，`SetMaxIdleConns(4)`，一共建多少条连接？
> 第 1 轮 10 条，之后每轮留 4 条、补 6 条：10 + 6 × 4 = 34。

> [!QUESTION] 泄漏的例子里，为什么第三次查询才报错？
> 前两次各占一条连接没还，但还没到上限 2，能新建。第三次既没有空闲又不能新建，只能排队，200 ms 后 ctx 到期。

> [!QUESTION] `defer tx.Rollback()` 写在前面，后面又 `Commit` 成功了，数据会被回滚吗？
> 不会。提交后事务已经结束，再调 `Rollback` 只返回 `sql.ErrTxDone`，没有任何作用。

> [!QUESTION] 20 个并发任务，每个在事务里又误用 `db` 查一次，池子至少要多大才不会卡死？
> 20 × (2 − 1) + 1 = 21。更好的办法是改用 `tx`，这样 20 条就够，再小也只是排队，不会互相等死。
