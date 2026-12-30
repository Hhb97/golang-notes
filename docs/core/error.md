---
level: 进阶
tags: [errors.Is, errors.As, 错误包装, panic, recover]
summary: 错误就是返回值：什么时候用哨兵、自定义类型和 %w 包装，怎么沿错误链判断，panic 又该留给哪些场合。
---

# 错误处理：error、包装与 panic

> [!ABSTRACT] 一句话版本
> - `error` 是普通的返回值。往上传时用 `%w` 补一句上下文，判断时用 `errors.Is` 和 `errors.As`，**不要比字符串**。
> - 一个错误只处理一次：要么记日志并就地解决，要么包装后返回，不要两样都做。
> - `panic` 留给程序自己写错的情况。goroutine 里没接住的 panic 会让**整个进程**退出。

## 一、error 只是一个接口

```go
// 示意
type error interface {
	Error() string
}
```

任何有 `Error() string` 方法的类型都是错误。没有抛出、没有跳转，失败就是函数多返回一个值，调用方当场看。和 Java 对照：

| Java | Go |
| --- | --- |
| 受检异常：编译器逼你处理或声明 | 返回 `error`，写在签名里；但用 `_` 丢掉时编译器不管 |
| 运行时异常：`NullPointerException` 等 | `panic`：空指针、下标越界、类型断言失败 |
| `catch (XxxException e)` 按类型捕获 | `errors.As` 按类型判断 |
| `new RuntimeException("…", cause)` | `fmt.Errorf("…：%w", err)` |
| 自带调用栈 | **没有调用栈**，靠每层补的上下文定位 |
| `try-with-resources` | `defer f.Close()` |

最大的变化是倒数第二行。Java 看栈就知道从哪来，Go 要靠你在每一层写清楚「在做什么时失败的」。

## 二、三种写法，按调用方的需要选

关键问题是：**调用方需要根据这个错误做不同的事吗？**

| 写法 | 什么时候用 | 调用方怎么判断 |
| --- | --- | --- |
| `errors.New`、`fmt.Errorf` | 调用方只会往上传或记日志 | 不判断 |
| 哨兵错误 `var ErrXxx = errors.New(…)` | 要区分「是哪种失败」，不需要更多信息 | `errors.Is` |
| 自定义类型 `XxxError` | 还要带上数据，比如哪块表、哪个字段 | `errors.As` |

标准库里 `io.EOF`、`sql.ErrNoRows` 是哨兵，`*fs.PathError` 是自定义类型。下面两种都定义一个，再用 `%w` 包一层：

```go
var ErrTimeout = errors.New("超时")

type ReadError struct {
	ID  string
	Err error
}

func (e *ReadError) Error() string { return "读 " + e.ID + "：" + e.Err.Error() }
func (e *ReadError) Unwrap() error { return e.Err } // 让 errors.Is 能继续往里找

func readMeter(id string) error { return &ReadError{ID: id, Err: ErrTimeout} }

func collect(batch int) error {
	if err := readMeter("M3"); err != nil {
		return fmt.Errorf("采集第 %d 批：%w", batch, err)
	}
	return nil
}

func main() {
	err := collect(7)
	fmt.Println(err)
	fmt.Println(err == ErrTimeout, errors.Is(err, ErrTimeout))

	var re *ReadError
	if errors.As(err, &re) { // 传的是指针变量的地址
		fmt.Println("要重试的表：", re.ID)
	}
}
```

```output
采集第 7 批：读 M3：超时
false true
要重试的表： M3
```

`==` 只比最外层，所以是 `false`。包装过的错误一定要用 `errors.Is`。

`%w` 也有代价：里层错误成了你对外承诺的一部分，调用方可以依赖它。不想暴露底层用了什么数据库，就用 `%v`，只留文字、断开链条。

## 三、错误链是怎么找的

<figure class="fig">
<svg viewBox="0 0 760 176" class="dg" role="img" aria-label="图 1：collect 返回的错误有三层">
<rect class="b1" x="20" y="40" width="210" height="50" rx="8"/>
<text class="tb" x="125" y="56" text-anchor="middle" dominant-baseline="middle">*fmt.wrapError</text>
<text class="ts" x="125" y="76" text-anchor="middle" dominant-baseline="middle">采集第 7 批：…</text>
<line class="l" x1="230" y1="65" x2="285" y2="65" marker-end="url(#arr)"/>
<text class="ts" x="257" y="50" text-anchor="middle" dominant-baseline="middle">Unwrap</text>
<rect class="b3" x="285" y="40" width="200" height="50" rx="8"/>
<text class="tb" x="385" y="56" text-anchor="middle" dominant-baseline="middle">*ReadError</text>
<text class="ts" x="385" y="76" text-anchor="middle" dominant-baseline="middle">ID = &quot;M3&quot;</text>
<line class="l" x1="485" y1="65" x2="540" y2="65" marker-end="url(#arr)"/>
<text class="ts" x="512" y="50" text-anchor="middle" dominant-baseline="middle">Unwrap</text>
<rect class="b2" x="540" y="40" width="200" height="50" rx="8"/>
<text class="tb" x="640" y="56" text-anchor="middle" dominant-baseline="middle">ErrTimeout</text>
<text class="ts" x="640" y="76" text-anchor="middle" dominant-baseline="middle">超时</text>
<text class="ts" x="20" y="122" dominant-baseline="middle">errors.Is(err, ErrTimeout)</text>
<text class="ts" x="385" y="122" text-anchor="middle" dominant-baseline="middle">不相等，继续</text>
<text class="ta" x="640" y="122" text-anchor="middle" dominant-baseline="middle">相等，返回 true</text>
<text class="ts" x="20" y="152" dominant-baseline="middle">errors.As(err, &amp;re)</text>
<text class="ta" x="385" y="152" text-anchor="middle" dominant-baseline="middle">类型对上，re 指向它</text>
<text class="ts" x="640" y="152" text-anchor="middle" dominant-baseline="middle">不用再找</text>
</svg>
<figcaption>图 1：collect 返回的错误有三层，errors.Is 和 errors.As 从最外层开始，一层层 Unwrap 往里找</figcaption>
</figure>

- `errors.Is(err, target)`：每一层用 `==` 和 `target` 比；如果这一层有 `Is(error) bool` 方法，也会问它一声。
- `errors.As(err, &x)`：每一层看类型能不能赋给 `x`，能就赋值并返回 `true`。

批量操作可能同时有好几个失败，用 `errors.Join`（1.20 起）合成一个。链条这时变成了树，`Is` 和 `As` 会按深度优先逐个找：

```go
var errs []error
for _, id := range []string{"M1", "M3", "M7"} {
	if id != "M1" { // 假设 M3、M7 读失败
		errs = append(errs, readMeter(id))
	}
}
err := errors.Join(errs...) // 全是 nil 时返回 nil
fmt.Println(err)
fmt.Println(errors.Is(err, ErrTimeout))
fmt.Println(errors.Join(nil, nil) == nil)
```

```output
读 M3：超时
读 M7：超时
true
true
```

注意 `errors.As` 只会取到**第一个** `*ReadError`，也就是 M3。要处理每一个，就自己保留 `errs` 切片。

1.26 起有泛型版本，不用先声明变量，类型写错也能在编译时发现：

```go
// 示意
if re, ok := errors.AsType[*ReadError](err); ok { // 需要 Go 1.26
	fmt.Println(re.ID)
}
```

## 四、补上下文，但只处理一次

最常见的坏习惯是每一层都记一遍日志再往上传：

```go
func layer1() error {
	err := readMeter("M3")
	fmt.Println("[ERROR] 读取失败：", err)
	return err
}

func layer2() error {
	err := layer1()
	fmt.Println("[ERROR] 采集失败：", err)
	return err
}

func main() {
	if err := layer2(); err != nil {
		fmt.Println("[ERROR] 任务失败：", err)
	}
}
```

```output
[ERROR] 读取失败： 读 M3：超时
[ERROR] 采集失败： 读 M3：超时
[ERROR] 任务失败： 读 M3：超时
```

一次超时出了三条 ERROR，告警数量翻三倍，而且哪一条都没说是第几批。规则很简单：

- **中间层**：`return fmt.Errorf("采集第 %d 批：%w", n, err)`，补上这一层才知道的信息，不记日志。
- **最外层**（HTTP 处理函数、定时任务入口、`main`）：记一次日志，或转成响应。
- **就地解决了**（用了缓存值、重试成功）：可以记一条 WARN，但不要再返回这个错误。

上下文写「在做什么」，别写「失败」「出错」。每层都写，拼出来就是「采集失败：读取失败：连接失败：超时」，全是废话。上一层已经知道的参数也不用重复。

## 五、defer 里的 Close 也会失败

写文件时，数据可能到 `Close` 才真正写下去。直接 `defer f.Close()` 会把这个错误丢掉：

```go
type disk struct{} // 模拟：写入成功，关闭时才发现空间不够

func (disk) Write(p []byte) (int, error) { return len(p), nil }
func (disk) Close() error                { return errors.New("磁盘空间不足") }

func saveWrong() error {
	var f disk
	defer f.Close() // 返回值没人看
	_, err := f.Write([]byte("M1=230.1"))
	return err
}

func save() (err error) { // 返回值必须有名字，defer 才改得到
	var f disk
	defer func() { err = errors.Join(err, f.Close()) }()
	_, err = f.Write([]byte("M1=230.1"))
	return err
}

func main() {
	fmt.Println("错误写法：", saveWrong())
	fmt.Println("正确写法：", save())
}
```

```output
错误写法： <nil>
正确写法： 磁盘空间不足
```

`errors.Join` 会忽略 `nil`，两边都成功时结果就是 `nil`。只读的文件和 HTTP 响应体不用这么麻烦，`defer f.Close()` 就够了。返回值为什么要有名字，见[语法速通](#/start/syntax)里的推演。

## 六、panic 和 recover 用在哪

`panic` 会沿调用栈往上，逐层执行 `defer`，没人接就退出进程。`recover` 只有在 **`defer` 的函数里直接调用**才有效。

| 场合 | 用什么 |
| --- | --- |
| 超时、参数不合法、文件不存在 | `error`，这些都是预料之中的 |
| 启动时配置错误，跑下去没意义 | `main` 里打印后 `os.Exit(1)` |
| 写死的正则、模板编译不过 | `regexp.MustCompile` 这类 `MustXxx`，直接 panic |
| 走到了逻辑上不可能的分支 | `panic`，说明代码有 bug |
| 框架边界，不想让一个请求拖垮整个服务 | `recover`，记下调用栈后返回 500 |

不要拿 `panic` / `recover` 当 `throw` / `catch` 用。`recover` 之后，中途改了一半的数据还在那里，没人保证它是对的。

## 例子：把错误映射成 HTTP 状态码

业务代码只管返回错误，在 HTTP 这一层用**一个函数**统一翻译，不要在每个处理函数里各写一遍：

```go
var ErrNotFound = errors.New("不存在")

type FieldError struct{ Field string }

func (e *FieldError) Error() string { return "参数不合法：" + e.Field }

func statusOf(err error) int {
	var fe *FieldError
	switch {
	case err == nil:
		return http.StatusOK
	case errors.As(err, &fe):
		return http.StatusBadRequest
	case errors.Is(err, ErrNotFound):
		return http.StatusNotFound
	case errors.Is(err, context.DeadlineExceeded):
		return http.StatusGatewayTimeout
	default:
		return http.StatusInternalServerError
	}
}

func main() {
	for _, err := range []error{
		nil,
		fmt.Errorf("查询账单：%w", &FieldError{Field: "month"}),
		fmt.Errorf("查询账单：%w", fmt.Errorf("表 M9：%w", ErrNotFound)),
		fmt.Errorf("读 M3：%w", context.DeadlineExceeded),
		fmt.Errorf("表 M9：%v", ErrNotFound), // 用了 %v
	} {
		fmt.Println(statusOf(err), err)
	}
}
```

```output
200 <nil>
400 查询账单：参数不合法：month
404 查询账单：表 M9：不存在
504 读 M3：context deadline exceeded
500 表 M9：不存在
```

逐个推演 `switch` 是怎么走的：

| 错误 | 拆开后的链 | 命中哪个分支 | 状态码 |
| --- | --- | --- | --- |
| 1 | `nil` | `err == nil` | 200 |
| 2 | 包装 → `*FieldError` | `As` 在第 2 层对上 | 400 |
| 3 | 包装 → 包装 → `ErrNotFound` | `Is` 在第 3 层相等 | 404 |
| 4 | 包装 → `DeadlineExceeded` | `Is` 在第 2 层相等 | 504 |
| 5 | 只有一层，`%v` 把里层变成了文字 | 都不中 | **500** |

第 5 个的文字和第 3 个几乎一样，结果却不同，这就是 `%w` 和 `%v` 的差别。

响应里别直接写 `err.Error()`：500 的错误文字可能带着 SQL、文件路径。给用户一句固定的话，详细内容记日志。完整写法见 [HTTP 服务](#/app/http)。

## 深化：goroutine 里的 panic，外层接不住

写 Java 时，线程池里的任务抛异常，进程照常跑。Go 不是这样：

```go
// 运行时出错
func main() {
	defer func() { fmt.Println("外层 recover：", recover()) }()
	go func() {
		panic("解析 M3 失败")
	}()
	time.Sleep(time.Second)
	fmt.Println("主流程继续")
}
```

```output
panic: 解析 M3 失败

goroutine ... [running]:
...
```

「外层 recover」和「主流程继续」都没有打印，进程直接以非零状态退出。

<figure class="fig">
<svg viewBox="0 0 760 196" class="dg" role="img" aria-label="图 2：panic 只沿着自己那个 goroutine 的栈往上走，到顶都没有 recover，整个进程就退出">
<rect class="bg" x="20" y="16" width="330" height="164" rx="10"/>
<text class="tb" x="36" y="38" dominant-baseline="middle">main goroutine</text>
<rect class="b2" x="36" y="56" width="298" height="34"/>
<text class="ts" x="185" y="73.5" text-anchor="middle" dominant-baseline="middle">defer：recover()，只管这个栈</text>
<rect class="b" x="36" y="90" width="298" height="34"/>
<text class="ts" x="185" y="107.5" text-anchor="middle" dominant-baseline="middle">main()，正在 Sleep</text>
<text class="ts" x="36" y="150" dominant-baseline="middle">这个栈没有 panic，recover 等不到东西</text>
<rect class="bg" x="400" y="16" width="340" height="164" rx="10"/>
<text class="tb" x="416" y="38" dominant-baseline="middle">新开的 goroutine</text>
<rect class="b" x="416" y="56" width="200" height="34"/>
<text class="ts" x="516" y="73.5" text-anchor="middle" dominant-baseline="middle">栈顶到头了，没有 recover</text>
<rect class="b4" x="416" y="124" width="200" height="34"/>
<text class="ts" x="516" y="141.5" text-anchor="middle" dominant-baseline="middle">panic(&quot;解析 M3 失败&quot;)</text>
<line class="la" x1="516" y1="124" x2="516" y2="90" marker-end="url(#arr-a)"/>
<text class="ta" x="630" y="73" dominant-baseline="middle">进程退出</text>
</svg>
<figcaption>图 2：panic 只沿着自己那个 goroutine 的栈往上走，到顶都没有 recover，整个进程就退出</figcaption>
</figure>

`net/http` 会接住处理函数里的 panic，所以一个请求出错不影响别人。但处理函数里**自己再开的 goroutine 不受保护**，它一 panic，整个服务就没了。

需要防护时，在那个 goroutine 里面接住，并转成错误交出来：

```go
func safely(f func()) (err error) {
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("任务崩溃：%v", r) // 实际项目里再记下 debug.Stack()
		}
	}()
	f()
	return nil
}

func main() {
	errc := make(chan error, 1)
	go func() {
		errc <- safely(func() {
			raw := []byte{1, 2}
			i := len(raw)
			fmt.Println(raw[i]) // 越界
		})
	}()
	fmt.Println(<-errc)
	fmt.Println("主流程继续")
}
```

```output
任务崩溃：runtime error: index out of range [2] with length 2
主流程继续
```

不是每个 `go` 都要套这一层。适合套的是执行外来代码或外来数据的地方，比如插件、报文解析、任务调度框架。另外有些错误是 `recover` 不住的，比如并发写 map 的 `fatal error` 和内存耗尽。

## 常见坑

- **用字符串判断**：`strings.Contains(err.Error(), "超时")`，文字一改就失效。用 `errors.Is`。
- **自定义错误的值和指针混用**：返回的是 `&ReadError{}`，`As` 的目标就必须是 `*ReadError` 变量。如果 `Error` 定义在值上，两种都能编译，但对不上，只会得到 `false`。1.27 的 `go vet` 会检查 `%w` 里的这类写法。
- **返回了具体类型的空指针**：`return e` 时 `e` 是空的 `*ReadError`，`err != nil` 依然成立，见[接口](#/core/interface)。
- **`log.Fatal` 写在库里**：它会直接退出进程，`defer` 也不执行。只在 `main` 里用。
- **内层 `:=` 遮住了外层的 `err`**：错误丢了还不报错，见[语法速通](#/start/syntax)。

## 自测题

> [!QUESTION] `err := fmt.Errorf("查询：%w", sql.ErrNoRows)`，`err == sql.ErrNoRows` 和 `errors.Is(err, sql.ErrNoRows)` 分别是什么？
> 前者是 `false`，比的是外面那层包装；后者是 `true`，会一层层 `Unwrap` 往里找。

> [!QUESTION] 自定义错误类型里存了底层的 `Err`，但 `errors.Is` 找不到它，少了什么？
> 少了 `Unwrap() error` 方法。`errors.Is` 不会用反射去翻字段，只认这个方法。

> [!QUESTION] HTTP 处理函数里 `go sendReport()`，`sendReport` 里数组越界，会怎样？
> 整个服务进程退出。`net/http` 的保护只覆盖处理函数所在的 goroutine。要在 `sendReport` 开头加 `defer` 和 `recover`。

> [!QUESTION] 为什么说「记日志并返回错误」是坏习惯？
> 上层还会再处理一次，同一个错误会出现好几条日志，看起来像多次故障。中间层只补充上下文，由最外层记一次。

> [!QUESTION] `defer func() { err = errors.Join(err, f.Close()) }()`，函数签名写成 `func save() error` 行不行？
> 不行。`return` 时已经把返回值定下来了，`defer` 改的只是局部变量。要写成 `func save() (err error)`。
