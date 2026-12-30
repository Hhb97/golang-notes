---
level: 基础
tags: [值接收者, 方法集, 嵌入, 函数选项, copylocks]
summary: 结构体怎么声明、比较和构造，方法选值接收者还是指针接收者，嵌入和 Java 继承到底差在哪。
---

# 结构体、方法与嵌入

> [!ABSTRACT] 一句话版本
> - 结构体是**值**：赋值、传参都会整个拷贝。方法要改原件，就用指针接收者。
> - 嵌入是把里层的字段和方法「提升」到外层，**不是继承**：里层方法永远不会调到外层的同名方法。
> - 含锁的结构体用过之后不能拷贝，`go vet` 能查出来。

## 一、声明、字面量与比较

Java 用类把数据和方法捆在一起。Go 拆成两样：`struct` 只管数据，方法写在外面，挂到类型上。

```go
type Meter struct {
	ID    string
	Phase int
	kwh   float64 // 小写，包外看不到
}

a := Meter{ID: "M1", Phase: 3} // 没写的字段是零值
b := a                         // 整个拷贝，不是多一个引用
b.kwh = 12.5
p := &a // 指针，p.Phase 会自动解引用
p.Phase = 1
fmt.Printf("%+v\n%+v\n", a, b)
fmt.Println(a == Meter{ID: "M1", Phase: 1})
```

```output
{ID:M1 Phase:1 kwh:0}
{ID:M1 Phase:3 kwh:12.5}
true
```

`b := a` 之后两边各改各的。最后一行说明 `==` 比的是**每个字段的值**，不是地址。

| 点 | Java | Go |
| --- | --- | --- |
| 创建 | `new Meter()`，得到引用 | `Meter{}` 得到值，`&Meter{}` 得到指针 |
| `b = a` | 两个引用指向同一个对象 | 拷贝出第二份 |
| `==` | 比引用，比内容要写 `equals` | 逐字段比较，不用写 |
| 当 map 的键 | 要写 `hashCode` | 字段都能比较就能直接当键 |
| 私有的范围 | 类 | **包**：同一个包里都能访问小写字段 |

只要有一个字段是切片、map 或函数，整个结构体就不能用 `==`：

```go
// 编译失败
type Batch struct {
	ID     string
	Values []float64
}
x, y := Batch{ID: "B1"}, Batch{ID: "B1"}
fmt.Println(x == y)
```

```output
invalid operation: x == y (struct containing []float64 cannot be compared)
```

测试里要比较它们，用 `reflect.DeepEqual`。

字面量尽量写字段名。`Meter{"M1", 3, 0}` 也合法，但以后加一个字段，这行就编译不过。

字段后面还能跟一段反引号写的标签，例如 `` `json:"meter_id"` ``。它只是一段字符串，由库用反射去读，作用类似 Java 注解，细节见[标准库精选](#/eng/stdlib)。

## 二、没有构造函数，怎么保证对象可用

优先做到**零值可用**：调用方 `var buf bytes.Buffer` 声明完就能写，`sync.Mutex` 也是这样。里面有 map 的，可以等第一次写入时再 `make`。

零值没有意义时（比如单价为 0），才按惯例写一个普通函数 `NewXxx`，顺便校验参数，失败返回 `error`：

```go
type Tariff struct{ price float64 }

func NewTariff(price float64) (*Tariff, error) {
	if price <= 0 {
		return nil, fmt.Errorf("单价必须大于 0，收到 %v", price)
	}
	return &Tariff{price: price}, nil
}

func main() {
	_, err := NewTariff(-1)
	fmt.Println(err)
}
```

```output
单价必须大于 0，收到 -1
```

`NewXxx` 只是约定，**挡不住别人在包外写 `billing.Tariff{}`**。

## 三、值接收者还是指针接收者

方法名前面的 `(c Counter)` 叫接收者，相当于显式写出来的 `this`。写成值，方法拿到的就是一份拷贝：

```go
type Counter struct{ total float64 }

func (c Counter) AddWrong(kwh float64) { c.total += kwh } // 改的是副本
func (c *Counter) Add(kwh float64)     { c.total += kwh }

func main() {
	var c Counter
	c.AddWrong(10)
	fmt.Println("值接收者：", c.total)
	c.Add(10) // 自动变成 (&c).Add(10)
	fmt.Println("指针接收者：", c.total)
}
```

```output
值接收者： 0
指针接收者： 10
```

<figure class="fig">
<svg viewBox="0 0 760 204" class="dg" role="img" aria-label="图 1：值接收者改的是一份副本，方法返回就丢了；指针接收者拿到的是地址，改的是原来那个">
<text class="tb" x="20" y="24" dominant-baseline="middle">c.AddWrong(10)</text>
<rect class="b" x="20" y="44" width="150" height="50" rx="8"/>
<text class="tb" x="95" y="60" text-anchor="middle" dominant-baseline="middle">c</text>
<text class="ts" x="95" y="80" text-anchor="middle" dominant-baseline="middle">total = 0</text>
<line class="l" x1="170" y1="69" x2="240" y2="69" marker-end="url(#arr)"/>
<text class="ts" x="205" y="56" text-anchor="middle" dominant-baseline="middle">拷贝</text>
<rect class="b4" x="240" y="44" width="190" height="50" rx="8"/>
<text class="tb" x="335" y="60" text-anchor="middle" dominant-baseline="middle">副本</text>
<text class="ts" x="335" y="80" text-anchor="middle" dominant-baseline="middle">total：0 → 10</text>
<text class="ts" x="446" y="69" dominant-baseline="middle">方法返回后丢弃，c.total 还是 0</text>
<text class="tb" x="20" y="124" dominant-baseline="middle">c.Add(10)</text>
<rect class="b2" x="20" y="142" width="150" height="50" rx="8"/>
<text class="tb" x="95" y="158" text-anchor="middle" dominant-baseline="middle">c</text>
<text class="ts" x="95" y="178" text-anchor="middle" dominant-baseline="middle">total：0 → 10</text>
<line class="l" x1="240" y1="167" x2="170" y2="167" marker-end="url(#arr)"/>
<rect class="b1" x="240" y="142" width="190" height="50" rx="8"/>
<text class="tb" x="335" y="158" text-anchor="middle" dominant-baseline="middle">接收者 *Counter</text>
<text class="ts" x="335" y="178" text-anchor="middle" dominant-baseline="middle">存着 c 的地址</text>
<text class="ts" x="446" y="167" dominant-baseline="middle">顺着地址改原件，c.total 变成 10</text>
</svg>
<figcaption>图 1：值接收者改的是一份副本，方法返回就丢了；指针接收者拿到的是地址，改的是原来那个</figcaption>
</figure>

怎么选：

| 情况 | 用哪种 |
| --- | --- |
| 方法要修改字段 | 指针 |
| 含有 `sync.Mutex` 等不能拷贝的字段 | 指针 |
| 结构体较大，或者以后会变大 | 指针 |
| 小而不变的值，像 `time.Time`、坐标、金额 | 值 |
| 拿不准 | 指针 |

同一个类型的方法**最好统一用一种**。混着用时，方法集会不一样，影响它能不能满足接口：

| 手上的类型 | 方法集包含 | 变量直接调用 | 赋给接口 |
| --- | --- | --- | --- |
| `T` | 只有值接收者的方法 | 两种都行，编译器自动取地址 | 接口要的方法里有指针接收者的，就编译不过 |
| `*T` | 两种都有 | 两种都行 | 都可以 |

「自动取地址」只对变量有效。map 里的元素不能取地址，所以 `m["M1"].Add(10)` 编译不过，要么存指针 `map[string]*Counter`，要么取出来改完再放回去。

## 四、嵌入：把别的类型装进来

只写类型、不写字段名，就是嵌入。里层的字段和方法可以直接从外层访问，这叫**提升**：

```go
type Device struct {
	ID     string
	Online bool
}

func (d *Device) Connect()      { d.Online = true }
func (d *Device) Label() string { return "设备 " + d.ID }

type Gateway struct {
	Device // 嵌入，字段名就是 Device
	Port   int
}

type Named struct {
	Device
	ID string // 和里层同名，遮住 Device.ID
}

func main() {
	g := Gateway{Device: Device{ID: "GW1"}, Port: 502}
	g.Connect() // 等于 g.Device.Connect()
	fmt.Println(g.ID, g.Online, g.Label())

	n := Named{Device: Device{ID: "里层"}, ID: "外层"}
	fmt.Println(n.ID, n.Device.ID, n.Label())
}
```

```output
GW1 true 设备 GW1
外层 里层 设备 里层
```

<figure class="fig">
<svg viewBox="0 0 760 170" class="dg" role="img" aria-label="图 2：Gateway 里真的装着一个完整的 Device（64 位系统上共 32 字节）">
<rect class="bg" x="50" y="34" width="490" height="82" rx="10"/>
<text class="tb" x="60" y="50" dominant-baseline="middle">Device（字段名也是 Device）</text>
<rect class="b1" x="60" y="66" width="320" height="40"/>
<text class="ts" x="220" y="86.5" text-anchor="middle" dominant-baseline="middle">ID：string（16 字节）= &quot;GW1&quot;</text>
<rect class="b2" x="380" y="66" width="150" height="40"/>
<text class="ts" x="455" y="86.5" text-anchor="middle" dominant-baseline="middle">Online：1 字节 + 7 填充</text>
<rect class="b3" x="550" y="66" width="150" height="40"/>
<text class="ts" x="625" y="86.5" text-anchor="middle" dominant-baseline="middle">Port：8 字节 = 502</text>
<text class="ts" x="60" y="128" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="380" y="128" text-anchor="middle" dominant-baseline="middle">16</text>
<text class="ts" x="550" y="128" text-anchor="middle" dominant-baseline="middle">24</text>
<text class="ts" x="700" y="128" text-anchor="middle" dominant-baseline="middle">32</text>
<text class="ts" x="60" y="152" dominant-baseline="middle">下面的数字是从 Gateway 开头算起的偏移（字节）</text>
</svg>
<figcaption>图 2：Gateway 里真的装着一个完整的 Device（64 位系统上共 32 字节），g.ID 只是 g.Device.ID 的简写</figcaption>
</figure>

规则就两条：

1. 同名时**层数浅的优先**，所以 `n.ID` 是外层的。里层的还在，写全路径就能拿到。
2. 两个嵌入类型在同一层有同名字段，声明不报错，**用到那个名字时**才报 `ambiguous selector`。

看最后一行输出：`n.Label()` 打印的是「里层」。`Label` 是 `Device` 的方法，它只认识 `Device`。这就引出了下一节。

嵌入也可以是接口。常见用法是包一层、只改其中一个方法，比如嵌入 `http.ResponseWriter` 来记录状态码，见 [HTTP 服务](#/app/http)。

## 五、嵌入不是继承

写 Java 的人很容易把嵌入当 `extends` 用，然后得到意外的结果：

```go
type Base struct{ Name string }

func (b Base) Unit() string { return "kWh" }
func (b Base) Format(v float64) string {
	return fmt.Sprintf("%s %.1f %s", b.Name, v, b.Unit())
}

type GasMeter struct{ Base }

func (g GasMeter) Unit() string { return "m³" } // 以为重写了 Unit

func main() {
	g := GasMeter{Base{"G1"}}
	fmt.Println(g.Unit())
	fmt.Println(g.Format(12.5))
}
```

```output
m³
G1 12.5 kWh
```

燃气表打印出了 kWh。同样结构的 Java 代码会打印 `G1 12.5 m³`：

```java
class Base {
    String name;
    String unit() { return "kWh"; }
    String format(double v) { return name + " " + v + " " + unit(); } // 运行时找子类
}
class GasMeter extends Base {
    @Override String unit() { return "m³"; }
}
```

<figure class="fig">
<svg viewBox="0 0 760 204" class="dg" role="img" aria-label="图 3：Java 在运行时按对象的实际类型找方法；Go 的 Format 拿到的只是 Base">
<text class="tb" x="20" y="24" dominant-baseline="middle">Java：g.format(12.5)</text>
<rect class="b" x="20" y="42" width="190" height="46" rx="8"/>
<text class="tb" x="115" y="56" text-anchor="middle" dominant-baseline="middle">Base.format()</text>
<text class="ts" x="115" y="76" text-anchor="middle" dominant-baseline="middle">里面调 unit()</text>
<line class="l" x1="210" y1="65" x2="285" y2="65" marker-end="url(#arr)"/>
<rect class="b" x="285" y="42" width="190" height="46" rx="8"/>
<text class="tb" x="380" y="56" text-anchor="middle" dominant-baseline="middle">看对象的实际类型</text>
<text class="ts" x="380" y="76" text-anchor="middle" dominant-baseline="middle">是 GasMeter</text>
<line class="l" x1="475" y1="65" x2="550" y2="65" marker-end="url(#arr)"/>
<rect class="b2" x="550" y="42" width="190" height="46" rx="8"/>
<text class="tb" x="645" y="56" text-anchor="middle" dominant-baseline="middle">GasMeter.unit()</text>
<text class="ts" x="645" y="76" text-anchor="middle" dominant-baseline="middle">m³</text>
<text class="tb" x="20" y="124" dominant-baseline="middle">Go：g.Format(12.5)</text>
<rect class="b" x="20" y="142" width="190" height="46" rx="8"/>
<text class="tb" x="115" y="156" text-anchor="middle" dominant-baseline="middle">Base.Format(b)</text>
<text class="ts" x="115" y="176" text-anchor="middle" dominant-baseline="middle">b 是 g 里的 Base 部分</text>
<line class="l" x1="210" y1="165" x2="285" y2="165" marker-end="url(#arr)"/>
<rect class="b" x="285" y="142" width="190" height="46" rx="8"/>
<text class="tb" x="380" y="156" text-anchor="middle" dominant-baseline="middle">b 的类型就是 Base</text>
<text class="ts" x="380" y="176" text-anchor="middle" dominant-baseline="middle">编译时定死</text>
<line class="l" x1="475" y1="165" x2="550" y2="165" marker-end="url(#arr)"/>
<rect class="b4" x="550" y="142" width="190" height="46" rx="8"/>
<text class="tb" x="645" y="156" text-anchor="middle" dominant-baseline="middle">Base.Unit()</text>
<text class="ts" x="645" y="176" text-anchor="middle" dominant-baseline="middle">kWh</text>
</svg>
<figcaption>图 3：Java 在运行时按对象的实际类型找方法；Go 的 Format 拿到的只是 Base，不知道外面还有 GasMeter</figcaption>
</figure>

所以 Java 的「模板方法」模式（父类写流程、子类填步骤）搬不过来。改法是把会变的部分当参数传进去：

```go
type Uniter interface{ Unit() string }

func Format(name string, v float64, u Uniter) string {
	return fmt.Sprintf("%s %.1f %s", name, v, u.Unit())
}

func main() {
	g := GasMeter{Base{"G1"}}
	fmt.Println(Format(g.Name, 12.5, g))
}
```

```output
G1 12.5 m³
```

另外，`GasMeter` 也不能赋给 `Base` 类型的变量。要多态就用[接口](#/core/interface)，嵌入只用来省掉重复的字段和转发代码。

## 六、函数选项：参数多了怎么办

Go 没有重载和默认参数。可选配置多的时候，Java 用 Builder，Go 常用函数选项：

```go
type Client struct {
	addr    string
	timeout time.Duration
	retry   int
}

type Option func(*Client)

func WithTimeout(d time.Duration) Option { return func(c *Client) { c.timeout = d } }
func WithRetry(n int) Option             { return func(c *Client) { c.retry = n } }

func NewClient(addr string, opts ...Option) *Client {
	c := &Client{addr: addr, timeout: 3 * time.Second, retry: 2} // 先填默认值
	for _, opt := range opts {
		opt(c)
	}
	return c
}

func main() {
	a := NewClient("gw1:502")
	b := NewClient("gw1:502", WithRetry(0), WithTimeout(time.Second))
	fmt.Println(a.timeout, a.retry)
	fmt.Println(b.timeout, b.retry)
}
```

```output
3s 2
1s 0
```

好处是以后加选项不影响老调用方，而且 `WithRetry(0)` 和「没设置」分得清。

它也有代价：每个选项一个函数，代码多、跳转多。**只在给别人用的库里、选项确实多时才值得**。内部代码两三个参数就直接传；配置来自文件的，传一个 `Config` 结构体更简单。

## 例子：月末结算，为什么费用全是 0

两块表结算电费，单价 0.5 元，用量是本次读数减上次读数：

```go
type Account struct {
	ID        string
	Last, Now float64
	Fee       float64
}

func (a *Account) Settle(price float64) { a.Fee = (a.Now - a.Last) * price }

func main() {
	list := []Account{{ID: "A1", Last: 100, Now: 320}, {ID: "A2", Last: 50, Now: 80}}

	for _, a := range list {
		a.Settle(0.5) // 指针接收者，应该没问题？
	}
	fmt.Println("range 值：", list[0].Fee, list[1].Fee)

	for i := range list {
		list[i].Settle(0.5)
	}
	fmt.Println("range 下标：", list[0].Fee, list[1].Fee)
}
```

```output
range 值： 0 0
range 下标： 110 15
```

`Settle` 用的确实是指针接收者，问题出在 `a` 上：它是每次循环从切片里**拷贝出来的变量**。

| 第一个循环 | 变量 `a` | `Settle` 改了谁 | `list` 里的 `Fee` |
| --- | --- | --- | --- |
| 第 1 次 | `list[0]` 的拷贝 | `a.Fee` = (320 − 100) × 0.5 = 110 | 仍是 0 |
| 第 2 次 | `list[1]` 的拷贝 | `a.Fee` = (80 − 50) × 0.5 = 15 | 仍是 0 |

第二个循环里，`list[i].Settle` 取的是切片元素自己的地址，110 和 15 才真正写了进去。把切片改成 `[]*Account` 也行，代价是每个元素单独分配，见[指针与值](#/core/pointer)。

## 深化：含锁的结构体为什么不能拷贝

锁的状态就存在结构体里，拷贝结构体会把**当时的状态**一起拷走：

```go
type Registry struct {
	mu    sync.Mutex
	count map[string]int
}

r1 := &Registry{count: map[string]int{}}
r1.mu.Lock()
r2 := *r1 // 拷贝时 r1 正锁着
r1.mu.Unlock()

fmt.Println("r1 能加锁：", r1.mu.TryLock())
fmt.Println("r2 能加锁：", r2.mu.TryLock())
r2.count["M1"]++
fmt.Println("r1 里也变了：", r1.count["M1"])
```

```output
r1 能加锁： true
r2 能加锁： false
r1 里也变了： 1
```

两个后果都很糟：

- `r2` 的锁一出生就是锁住的，没有人会去解它，谁调 `r2.mu.Lock()` 谁就永远卡住。
- 锁变成了两把，`count` 却还是同一个 map（map 变量里存的是指针）。两边各锁各的，等于没锁。

更隐蔽的写法是值接收者：每次调用都拷贝一把新锁，看起来加了锁，实际完全不互斥。`go vet` 的 `copylocks` 检查专门抓这个：

```go
// 文件：reg/reg.go
package reg

import "sync"

type Registry struct {
	mu    sync.Mutex
	count map[string]int
}

func (r Registry) Inc(id string) { // 应该是 *Registry
	r.mu.Lock()
	defer r.mu.Unlock()
	r.count[id]++
}

func Clone(r *Registry) Registry {
	return *r
}
```

```console
$ go build ./reg
$ go vet ./reg
# app/reg
reg/reg.go:11:9: Inc passes lock by value: app/reg.Registry contains sync.Mutex
reg/reg.go:18:9: return copies lock value: app/reg.Registry contains sync.Mutex
```

编译照样通过，所以 `go vet` 一定要放进 CI。改法：方法全用指针接收者，构造函数返回 `*Registry`；真要一份快照，就加锁后只拷贝里面的数据，返回一个不带锁的类型。

`sync.WaitGroup`、`sync.Once` 和 `atomic.Int64` 这些类型同样不能拷贝。锁的用法见[锁、原子操作与竞态检测](#/conc/sync)。

## 常见坑

- **以为 `for _, v := range` 能改到元素**：`v` 是拷贝。用下标 `list[i]`，或者存指针。
- **嵌入 `sync.Mutex` 图省事**：`Lock` 和 `Unlock` 会被提升成公开方法，外部也能随便锁。写成小写字段 `mu sync.Mutex`。
- **嵌入指针 `*Device` 却忘了赋值**：外层零值里它是 `nil`，一访问 `g.ID` 就 panic。没有特别理由就嵌入值。
- **给每个字段写 getter**：没有校验逻辑就直接公开字段。真要写，按惯例叫 `Name()`，不叫 `GetName()`。
- **公开类型随手嵌入别的类型**：里层所有公开方法都成了你的 API，以后想换掉就是破坏性修改。

## 自测题

> [!QUESTION] `func (c Counter) Add(n float64) { c.total += n }`，调用三次后 `c.total` 是多少？
> 还是原来的值。值接收者每次拿到的是 `c` 的拷贝，改完就丢了。要写成 `func (c *Counter) Add`。

> [!QUESTION] `type A struct{ B }`，两者都有 `Name()` 方法。`B` 的 `Hello()` 里调用 `Name()`，执行 `a.Hello()` 会用哪个？
> 用 `B` 的。`Hello` 的接收者类型是 `B`，调用在编译时就定了，它不知道自己被装在 `A` 里。Java 会用子类的，这是两者最大的区别。

> [!QUESTION] 结构体里有一个 `[]float64` 字段，它能当 map 的键吗？改成 `[3]float64` 呢？
> 有切片不行，编译报错，因为切片不能用 `==` 比较。数组可以比较，`[3]float64` 就行。

> [!QUESTION] `m := map[string]Counter{}`，为什么 `m["M1"].Add(10)` 编译不过，而 `c.Add(10)` 可以？
> `Add` 是指针接收者，需要取地址。变量 `c` 可以自动取地址；map 元素在扩容时会搬家，Go 不允许取它的地址。改成 `map[string]*Counter`。

> [!QUESTION] 一个带 `sync.Mutex` 的类型，方法写成值接收者并在里面加锁，为什么还有数据竞争？
> 每次调用都拷贝了整个结构体，锁的是各自那把新锁，互相挡不住；而里面的 map、指针还指向同一份数据。`go vet` 会报 `passes lock by value`。
