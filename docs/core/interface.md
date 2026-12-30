---
level: 进阶
tags: [隐式实现, 类型断言, nil 接口, any, 方法集]
summary: 接口由使用方定义、不用声明实现；看懂接口值里的类型和数据两个字，避开带类型的 nil 和比较时的 panic。
---

# 接口：隐式实现与 nil 陷阱

> [!ABSTRACT] 一句话版本
> - 方法对得上就算实现，**不用写 `implements`**；接口由使用方定义，越小越好。
> - 接口值是两个字：**类型 + 数据**。两个都空才等于 `nil`。
> - 函数返回 `error` 时，成功就直接写 `return nil`，不要返回一个值为空的具体指针。

## 一、方法对得上就算实现

接口解决的问题和 Java 一样：调用方只依赖「能做什么」，不依赖具体是谁。区别是实现方不用声明：

```go
type Reader interface {
	Read(id string) (float64, error)
}

type Modbus struct{ Addr int } // 没有一个字提到 Reader

func (m *Modbus) Read(id string) (float64, error) { return 230.1, nil }

type Fake map[string]float64 // 测试用，不是结构体也能有方法

func (f Fake) Read(id string) (float64, error) {
	if v, ok := f[id]; ok {
		return v, nil
	}
	return 0, errors.New("没有 " + id)
}

func show(r Reader, id string) {
	v, err := r.Read(id)
	fmt.Println(v, err)
}

func main() {
	show(&Modbus{Addr: 5}, "M1")
	show(Fake{"M1": 219.8}, "M1")
	show(Fake{}, "M1")
}
```

```output
230.1 <nil>
219.8 <nil>
0 没有 M1
```

因为不用声明，你可以给**别人写好的类型**定义接口。比如第三方客户端有 20 个方法，你只用其中一个，就自己写一个单方法接口，测试时换成假的，对方完全不知情。

| 点 | Java | Go |
| --- | --- | --- |
| 怎么算实现 | 写 `implements` | 方法名和签名完全一致 |
| 接口放在哪 | 通常和实现放一起 | 通常放在**使用方**的包里 |
| 默认方法 | `default` | 没有。用普通函数，或嵌入一个带默认实现的结构体 |
| 接口里的常量、静态方法 | 可以有 | 没有，放在包里 |
| 给接口加一个方法 | 有 `default` 就不影响旧实现 | **所有实现都编译不过** |

最后一行很要紧：公开的接口一旦发布就很难改。标准库的办法是另外定义一个小接口，用的时候再问对方支不支持，见第四节。

## 二、小接口，由使用方定义

标准库里用得最多的接口都只有一个方法：`io.Reader`、`io.Writer`、`fmt.Stringer`、`error`。方法越少，能满足它的类型越多；需要更多能力时再组合，例如 `io.ReadCloser` 就是 `Reader` 加 `Closer`。

落到日常代码里是两条习惯：

- **参数用接口**：函数需要什么能力就要什么，调用方更灵活。
- **返回用具体类型**：调用方能用到全部方法，以后加方法也不会破坏谁。`error` 是例外，永远返回接口。

Java 项目里常见的「一个 `XxxService` 接口配一个 `XxxServiceImpl`」不要搬过来。**只有一个实现、测试也不需要替换时，直接用结构体**；等第二个实现出现了再抽接口，因为不用改实现方，晚抽没有代价。

## 三、接口值里装了什么

接口变量在 64 位系统上占 16 字节，两个指针大小的字：第一个记录类型，第二个指向数据。

<figure class="fig">
<svg viewBox="0 0 760 220" class="dg" role="img" aria-label="图 1：接口值由两个字组成；调用 r.Read 时，先从 itab 里取出函数地址，再把 data 当接收者传进去">
<text class="tb" x="20" y="24" dominant-baseline="middle">var r Reader = &amp;Modbus{5}</text>
<rect class="b1" x="20" y="42" width="150" height="40"/>
<text class="ts" x="95" y="62.5" text-anchor="middle" dominant-baseline="middle">tab</text>
<rect class="b1" x="20" y="82" width="150" height="40"/>
<text class="ts" x="95" y="102.5" text-anchor="middle" dominant-baseline="middle">data</text>
<text class="ts" x="260" y="24" dominant-baseline="middle">itab：每一对「接口 + 类型」一份</text>
<line class="l" x1="170" y1="62" x2="260" y2="62" marker-end="url(#arr)"/>
<rect class="b" x="260" y="42" width="210" height="30"/>
<text class="ts" x="365" y="57.5" text-anchor="middle" dominant-baseline="middle">接口：Reader</text>
<rect class="b" x="260" y="72" width="210" height="30"/>
<text class="ts" x="365" y="87.5" text-anchor="middle" dominant-baseline="middle">类型：*Modbus</text>
<rect class="b" x="260" y="102" width="210" height="30"/>
<text class="ts" x="365" y="117.5" text-anchor="middle" dominant-baseline="middle">Read → (*Modbus).Read</text>
<line class="l" x1="170" y1="102" x2="215" y2="102"/>
<line class="l" x1="215" y1="102" x2="215" y2="175"/>
<line class="l" x1="215" y1="175" x2="260" y2="175" marker-end="url(#arr)"/>
<rect class="b2" x="260" y="158" width="210" height="34"/>
<text class="ts" x="365" y="175.5" text-anchor="middle" dominant-baseline="middle">Modbus：Addr = 5</text>
<text class="tb" x="540" y="24" dominant-baseline="middle">var v any = r</text>
<rect class="b5" x="540" y="42" width="190" height="40"/>
<text class="ts" x="635" y="62.5" text-anchor="middle" dominant-baseline="middle">类型：*Modbus</text>
<rect class="b5" x="540" y="82" width="190" height="40"/>
<text class="ts" x="635" y="102.5" text-anchor="middle" dominant-baseline="middle">data</text>
<line class="l" x1="635" y1="122" x2="635" y2="175"/>
<line class="l" x1="635" y1="175" x2="470" y2="175" marker-end="url(#arr)"/>
<text class="ts" x="540" y="198" dominant-baseline="middle">any 没有方法，不需要 itab</text>
</svg>
<figcaption>图 1：接口值由两个字组成；调用 r.Read 时，先从 itab 里取出函数地址，再把 data 当接收者传进去</figcaption>
</figure>

源码在 `runtime/runtime2.go`：有方法的接口是 `iface`（`tab` + `data`），没有方法的 `any` 是 `eface`（`_type` + `data`）。

所以一个接口变量的「类型」有两层：声明时的静态类型 `Reader`，和运行时装着的动态类型 `*Modbus`。`%T` 打印的是后者。

## 四、any、类型断言与 type switch

`any` 就是 `interface{}` 的别名，什么都能装，相当于 Java 的 `Object`，但 `int` 这类基本类型也能直接放。取出来要断言：

```go
func toFloat(v any) (float64, error) {
	switch x := v.(type) { // 每个分支里 x 的类型不同
	case float64:
		return x, nil
	case int:
		return float64(x), nil
	case string:
		return strconv.ParseFloat(x, 64)
	case nil:
		return 0, errors.New("没有值")
	default:
		return 0, fmt.Errorf("不支持 %T", v)
	}
}

func main() {
	for _, v := range []any{230.5, 12, "219.8", nil, true} {
		f, err := toFloat(v)
		fmt.Println(f, err)
	}
	var v any = 12
	_, ok := v.(int64) // 类型必须完全一致，不做数值转换
	fmt.Println("是 int64 吗：", ok)
}
```

```output
230.5 <nil>
12 <nil>
219.8 <nil>
0 没有值
0 不支持 bool
是 int64 吗： false
```

单个断言一定要用两个返回值的写法。`f := v.(float64)` 类型不对时直接 panic，相当于 `ClassCastException`。

断言的目标也可以是接口，意思是「你还支持这个能力吗」：

```go
// 示意
if c, ok := r.(io.Closer); ok { // 有 Close 就顺便关掉
	defer c.Close()
}
```

自己的业务代码里到处是 `any`，多半是少定义了一个接口，或者该用[泛型](#/core/generics)。

## 五、指针接收者：值类型不满足接口

`Read` 定义在 `*Modbus` 上，那么只有指针实现了接口，值没有：

```go
// 编译失败
var r Reader = Modbus{Addr: 5}
fmt.Println(r)
```

```output
cannot use Modbus{…} (value of struct type Modbus) as Reader value in variable declaration: Modbus does not implement Reader (method Read has pointer receiver)
```

原因是接口里装的是一份拷贝，不能取地址；就算允许，方法改的也只是那份拷贝。规则见[结构体的方法集表格](#/core/struct)，改成 `&Modbus{Addr: 5}` 就行。

隐式实现还有个副作用：方法签名写错了，要等到真正赋值的地方才报错，报错位置离实现很远。可以在实现旁边加一行，让编译器当场检查：

```go
var _ Reader = (*Modbus)(nil) // 不占内存，只为了让编译器检查
var _ Reader = Fake(nil)
fmt.Println("都实现了 Reader")
```

```output
都实现了 Reader
```

给别人用的类型、插件类的实现值得加；普通业务代码里已经有赋值的地方，就不用加。

## 六、接口能用 ==，但可能 panic

两个接口比较，先比类型，类型不同就是 `false`；类型相同再比数据。如果这个类型本身不能比较（切片、map、函数），编译器看不出来，**运行时才 panic**：

```go
// 运行时出错
var a, b any = 1, int64(1)
fmt.Println(a == b) // 类型不同，不比数据

a, b = []int{1}, []int{1}
fmt.Println(a == b)
```

```output
false
panic: runtime error: comparing uncomparable type []int
...
```

`map[any]string` 用切片当键也是同样的问题。键的类型尽量写具体，别用 `any`。

## 例子：明明成功了，err 却不等于 nil

校验读数，失败时返回自定义错误。这段代码看上去很合理：

```go
type RangeError struct{ V float64 }

func (e *RangeError) Error() string { return fmt.Sprintf("读数越界：%v", e.V) }

func check(v float64) error {
	var e *RangeError // 指针，初始是 nil
	if v < 0 {
		e = &RangeError{V: v}
	}
	return e // 问题在这里
}

func main() {
	for _, v := range []float64{-5, 230} {
		err := check(v)
		fmt.Printf("%v → 失败=%t，类型=%T，值=%v\n", v, err != nil, err, err)
	}
}
```

```output
-5 → 失败=true，类型=*main.RangeError，值=读数越界：-5
230 → 失败=true，类型=*main.RangeError，值=<nil>
```

230 是正常读数，却被判成失败，日志里的值还是 `<nil>`，看着更糊涂（`fmt` 发现接收者是空指针，就打印成了这样）。按接口的两个字来推：

| `check(230)` 里的步骤 | 类型字 | 数据字 | `== nil` |
| --- | --- | --- | --- |
| `var e *RangeError` | （不是接口，只是个指针） | nil | true |
| `return e`，转成 `error` 接口 | `*RangeError` | nil | **false** |
| 改成 `return nil` | 空 | 空 | true |

<figure class="fig">
<svg viewBox="0 0 760 190" class="dg" role="img" aria-label="图 2：只有类型和数据都为空，接口才等于 nil；中间那种是「装着一个空指针的盒子」，盒子本身不空">
<text class="tb" x="20" y="24" dominant-baseline="middle">return nil</text>
<rect class="b2" x="20" y="42" width="100" height="40"/>
<text class="tm" x="70" y="62.5" text-anchor="middle" dominant-baseline="middle">空</text>
<rect class="b2" x="120" y="42" width="100" height="40"/>
<text class="tm" x="170" y="62.5" text-anchor="middle" dominant-baseline="middle">空</text>
<text class="ts" x="70" y="96" text-anchor="middle" dominant-baseline="middle">类型</text>
<text class="ts" x="170" y="96" text-anchor="middle" dominant-baseline="middle">数据</text>
<text class="t" x="20" y="128" dominant-baseline="middle">err == nil：true</text>
<text class="tb" x="285" y="24" dominant-baseline="middle">return e（e 是空指针）</text>
<rect class="b4" x="285" y="42" width="100" height="40"/>
<text class="tm" x="335" y="62.5" text-anchor="middle" dominant-baseline="middle">*RangeErr</text>
<rect class="b4" x="385" y="42" width="100" height="40"/>
<text class="tm" x="435" y="62.5" text-anchor="middle" dominant-baseline="middle">nil</text>
<text class="ts" x="335" y="96" text-anchor="middle" dominant-baseline="middle">类型</text>
<text class="ts" x="435" y="96" text-anchor="middle" dominant-baseline="middle">数据</text>
<text class="t" x="285" y="128" dominant-baseline="middle">err == nil：false</text>
<text class="ts" x="285" y="154" dominant-baseline="middle">误判成失败</text>
<text class="tb" x="550" y="24" dominant-baseline="middle">return &amp;RangeError{-5}</text>
<rect class="b1" x="550" y="42" width="100" height="40"/>
<text class="tm" x="600" y="62.5" text-anchor="middle" dominant-baseline="middle">*RangeErr</text>
<rect class="b1" x="650" y="42" width="100" height="40"/>
<text class="tm" x="700" y="62.5" text-anchor="middle" dominant-baseline="middle">地址</text>
<text class="ts" x="600" y="96" text-anchor="middle" dominant-baseline="middle">类型</text>
<text class="ts" x="700" y="96" text-anchor="middle" dominant-baseline="middle">数据</text>
<text class="t" x="550" y="128" dominant-baseline="middle">err == nil：false</text>
<text class="ts" x="550" y="154" dominant-baseline="middle">真的失败</text>
</svg>
<figcaption>图 2：只有类型和数据都为空，接口才等于 nil；中间那种是「装着一个空指针的盒子」，盒子本身不空</figcaption>
</figure>

改法是不要声明具体类型的错误变量，每条路径直接返回：

```go
func checkOK(v float64) error {
	if v < 0 {
		return &RangeError{V: v}
	}
	return nil
}

func main() { fmt.Println(checkOK(230) == nil, checkOK(-5)) }
```

```output
true 读数越界：-5
```

同样的坑也出在别的接口上：把一个可能为空的 `*Modbus` 传给 `Reader` 参数，函数里 `if r != nil` 拦不住它。**该在转成接口之前判断。**

## 深化：装进接口要付什么代价

数据字只能放一个指针。值不是指针时，运行时要另找地方放一份拷贝，通常就是一次堆分配。可以数出来：

```go
type Point struct{ V, A float64 }

var sink any
var big, small = 1000, 200

func main() {
	p := Point{230, 5}
	ptr := &p
	count := func(f func()) float64 { return testing.AllocsPerRun(100, f) }

	fmt.Println("int 1000：", count(func() { sink = big }))
	fmt.Println("int 200：", count(func() { sink = small }))
	fmt.Println("结构体：", count(func() { sink = p }))
	fmt.Println("指针：", count(func() { sink = ptr }))

	sink = p
	p.V = 0 // 改原件，接口里的那份不变
	fmt.Println("接口里的 V：", sink.(Point).V)
}
```

```output
int 1000： 1
int 200： 0
结构体： 1
指针： 0
接口里的 V： 230
```

- 1000 要在堆上分配一次；200 不用，因为运行时预先准备了 0～255 这 256 个值（`runtime/iface.go` 里的 `staticuint64s`），直接指过去。
- 结构体整个拷贝到堆上，之后改原件，接口里的那份不受影响。
- 指针本来就是一个字，直接放进去，不分配。

调用本身也比直接调用慢一点：要先查函数地址，编译器通常也没法内联。对 1000 个元素逐个调用一个很小的计费方法，单核实测（Go 1.25.1、Windows）：

| 写法 | 1000 次调用 |
| --- | --- |
| 具体类型 `[]*Meter`，方法被内联 | 约 0.4 µs |
| 接口切片，经过接口调用 | 约 1.6 µs |

平均每次多 1 纳秒左右。读一次电表是毫秒级的，这点开销可以忽略；**只有在每秒几千万次的热循环里才值得为它改代码**，而且要先测，见[性能](#/eng/performance)。

## 常见坑

- **先定义接口再写实现**：Go 里顺序反过来，先写具体类型，使用方需要替换时再抽接口。
- **用指向接口的指针 `*Reader`**：几乎总是写错了。接口本身已经能装指针，直接传 `Reader`。
- **`[]Modbus` 不能当 `[]Reader` 传**：两种切片的元素大小不同，要自己循环转换，或者用泛型。
- **单返回值断言**：`v.(string)` 类型不对就 panic。处理 JSON 解出来的 `map[string]any` 时尤其要写 `ok`，数字默认是 `float64`，不是 `int`。
- **给已发布的接口加方法**：所有外部实现都会编译失败。新开一个小接口，用断言探测。

## 自测题

> [!QUESTION] `var p *Modbus; var r Reader = p`，`r == nil` 是什么？调用 `r.Read("M1")` 会怎样？
> `false`，因为类型字是 `*Modbus`。调用能进到方法里，接收者是空指针；例子里的 `Read` 没有访问字段，所以能正常返回，一旦访问 `m.Addr` 就 panic。

> [!QUESTION] 为什么推荐把接口定义在使用方的包里？
> 使用方最清楚自己需要哪几个方法，接口能做到最小；实现方不用依赖这个包，也就不会循环引用。隐式实现让这种写法成为可能。

> [!QUESTION] `Read` 的接收者是 `*Modbus`，`var m Modbus` 之后，`m.Read("M1")` 能编译，`var r Reader = m` 却不能，为什么？
> 直接调用时 `m` 是变量，编译器自动改写成 `(&m).Read`。赋给接口时装的是拷贝，没有地址可取，而 `Modbus` 的方法集里不含指针接收者的方法。

> [!QUESTION] `var a, b any = 1, 1.0`，`a == b` 是什么？
> `false`。`a` 的动态类型是 `int`，`b` 是 `float64`，类型不同就不再比较数据。

> [!QUESTION] Java 8 用 `default` 方法给老接口加功能，Go 怎么办？
> 另外定义一个只含新方法的小接口，使用时写 `if x, ok := v.(NewCap); ok` 探测，不支持就走旧逻辑。这样老的实现不用改。
