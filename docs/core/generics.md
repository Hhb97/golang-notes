---
level: 进阶
tags: [类型参数, 类型约束, 类型推断, 迭代器, GC shape]
summary: 泛型用来写与类型无关的容器和算法：约束怎么写、~ 是什么意思、什么时候该用接口，以及编译后到底有几份代码。
---

# 泛型：类型参数与约束

> [!ABSTRACT] 一句话版本
> - 泛型（1.18 起）适合**容器和通用算法**：逻辑完全一样，只是元素类型不同。
> - 约束说明类型参数能做什么：`any` 只能存取，`comparable` 能 `==`，`cmp.Ordered` 能比大小。
> - 行为因类型而异时用接口，不用泛型。拿不准就先写具体类型。

## 一、解决什么问题

求一组读数的最大值，`int` 写一遍，`float64` 再写一遍，除了类型一字不差。以前要么复制代码，要么用 `any` 加断言，把类型错误推迟到运行时。泛型把类型也变成参数：

```go
func MaxOf[T cmp.Ordered](first T, rest ...T) T {
	m := first
	for _, v := range rest {
		if v > m {
			m = v
		}
	}
	return m
}

func main() {
	fmt.Println(MaxOf(3, 9, 4))
	fmt.Println(MaxOf(229.5, 231.0))
	fmt.Println(MaxOf("M1", "M7", "M3"))
}
```

```output
9
231
M7
```

方括号里的 `T cmp.Ordered` 读作「T 是任意一种能比大小的类型」。真实项目里不用自己写这个，1.21 起有内置的 `min`、`max`，切片用 `slices.Max`。**动手写泛型之前，先翻一遍 `slices` 和 `maps` 两个包。**

## 二、约束：类型参数能做什么

约束就是接口，只是多了一种写法：可以列出允许哪些类型。

| 约束 | 能做的操作 | 典型用途 |
| --- | --- | --- |
| `any` | 赋值、传递、取零值 | 队列、缓存的值 |
| `comparable` | 加上 `==`、`!=`，能当 map 的键 | 去重、缓存的键 |
| `cmp.Ordered` | 加上 `<`、`>`、`+` | 排序、最值 |
| 自己列出的类型 `~int64 \| ~float64` | 这些类型共有的运算 | 求和、单位换算 |
| 带方法的接口 | 调用这些方法 | 要求元素有 `ID()` |

`~int64` 的意思是「底层类型是 `int64` 的都算」。少了这个波浪号，自己定义的类型就用不了：

```go
// 编译失败
type Wh int64 // 电量，单位瓦时

func Total[T int64 | float64](xs []T) (sum T) {
	for _, x := range xs {
		sum += x
	}
	return sum
}

func main() { fmt.Println(Total([]Wh{1200, 800})) }
```

```output
Wh does not satisfy int64 | float64 (possibly missing ~ for int64 in int64 | float64)
```

报错里已经提示了少写 `~`。改对之后，返回的还是 `Wh`，不会退化成 `int64`：

```go
type Wh int64

type Number interface {
	~int64 | ~float64
}

func Total[T Number](xs []T) (sum T) { // sum 自动是 T 的零值
	for _, x := range xs {
		sum += x
	}
	return sum
}

func main() {
	t := Total([]Wh{1200, 800})
	fmt.Printf("%v %T\n", t, t)
}
```

```output
2000 main.Wh
```

`Number` 这种列了类型的接口**只能当约束用**，不能声明 `var n Number`。

## 三、类型推断：什么时候要写方括号

编译器根据**参数**反推类型，所以调用时一般不用写。只出现在返回值里的类型，推不出来：

```go
func Convert[T, R any](xs []T, f func(T) R) []R {
	out := make([]R, 0, len(xs))
	for _, x := range xs {
		out = append(out, f(x))
	}
	return out
}

func Pick[T any](m map[string]any, key string) (T, bool) {
	v, ok := m[key].(T) // 断言成类型参数是允许的
	return v, ok
}

func main() {
	fmt.Println(Convert([]Wh{1500, 800}, func(w Wh) float64 { return float64(w) / 1000 }))

	cfg := map[string]any{"addr": "gw1:502", "retry": 3}
	retry, ok := Pick[int](cfg, "retry") // 必须写明 int
	fmt.Println(retry, ok)
}
```

```output
[1.5 0.8]
3 true
```

`Convert` 这样的函数标准库故意没有提供。Go 里一个 `for` 循环通常更直白，不要为了像 Java Stream 而造一套链式调用。

## 四、泛型类型：并发安全的环形缓冲区

网关要为每块表保留最近几次读数，旧的自动丢掉。元素可能是 `float64`，也可能是带时间的结构体，正好适合泛型：

```go
// Ring 保留最近 size 个元素，可并发使用。size 必须大于 0。
type Ring[T any] struct {
	mu   sync.Mutex
	buf  []T
	next int // 下一个写入的位置
	n    int // 已有几个
}

func NewRing[T any](size int) *Ring[T] { return &Ring[T]{buf: make([]T, size)} }

func (r *Ring[T]) Push(v T) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.buf[r.next] = v
	r.next = (r.next + 1) % len(r.buf)
	r.n = min(r.n+1, len(r.buf))
}

// Items 按从旧到新的顺序返回一份拷贝。
func (r *Ring[T]) Items() []T {
	r.mu.Lock()
	defer r.mu.Unlock()
	out := make([]T, 0, r.n)
	start := (r.next - r.n + len(r.buf)) % len(r.buf)
	for i := range r.n {
		out = append(out, r.buf[(start+i)%len(r.buf)])
	}
	return out
}

func main() {
	r := NewRing[float64](3) // 参数里没有 T，要写明
	for _, v := range []float64{230, 231, 229, 232} {
		r.Push(v)
	}
	fmt.Println(r.buf, r.next, r.Items())
	fmt.Printf("%T\n", r)
}
```

```output
[232 231 229] 1 [231 229 232]
*main.Ring[float64]
```

方法的接收者要写成 `*Ring[T]`，但不用重复约束。`Ring[float64]` 和 `Ring[int]` 是两个完全不同的类型，不能互相赋值。这里为什么返回拷贝、为什么用指针接收者，见[切片](#/core/slice)和[结构体](#/core/struct)。

## 五、和接口怎么选，有哪些限制

| 情况 | 用什么 |
| --- | --- |
| 逻辑一样，只是元素类型不同：队列、缓存、去重、排序 | 泛型 |
| 每种类型的做法不同：Modbus 和 HTTP 各有各的读法 | [接口](#/core/interface) |
| 一个切片里要混放不同类型 | 接口，`[]T` 里只能是同一种 |
| 函数只是调用参数的方法，例如 `func Save(w io.Writer)` | 接口，写成 `[W io.Writer]` 没有好处 |
| 目前只有一种类型在用 | 都不用，写具体类型 |

几条绕不开的限制：

- **方法不能有自己的类型参数，直到 1.27。** 之前 `func (r *Ring[T]) Map[R any](…)` 编译不过，只能写成包级函数。1.27 放开了，但接口里的方法仍然不能带类型参数，泛型方法也不能用来实现接口。
- **不能直接对类型参数的值做类型判断**，要先转成 `any`。
- **没有特化**：不能为 `string` 单独提供一个更快的版本。
- **没有协变**：Java 的 `List<? extends Number>` 没有对应写法，`[]Wh` 也不能当 `[]any` 传。

第二条的样子：

```go
// 编译失败
func Show[T any](v T) string {
	switch x := v.(type) {
	case float64:
		return strconv.FormatFloat(x, 'f', 1, 64)
	}
	return fmt.Sprint(v)
}

func main() { fmt.Println(Show(230.14)) }
```

```output
cannot use type switch on type parameter value v (variable of type T constrained by any)
```

写成 `switch x := any(v).(type)` 就能编译。不过一个泛型函数里要按类型分情况，往往说明它不该是泛型。

## 六、迭代器：让自己的容器能 for range

1.23 起，`for range` 后面可以放一个函数。`iter.Seq[T]` 就是这种函数的类型名：`func(yield func(T) bool)`。给 `Ring` 加上：

```go
func (r *Ring[T]) All() iter.Seq[T] {
	return func(yield func(T) bool) {
		for _, v := range r.Items() { // 先拿快照，不在持锁时跑别人的代码
			if !yield(v) { // 调用方 break 了
				return
			}
		}
	}
}

func main() {
	r := NewRing[float64](3)
	for _, v := range []float64{230, 231, 229, 232} {
		r.Push(v)
	}
	for v := range r.All() {
		fmt.Println("看到", v)
		if v < 230 {
			break
		}
	}
	fmt.Println(slices.Sorted(r.All()))
}
```

```output
看到 231
看到 229
[229 231 232]
```

编译器把循环体变成了 `yield` 函数：循环体正常走完，`yield` 返回 `true`；遇到 `break` 或 `return`，返回 `false`。所以**每次都要检查 `yield` 的返回值**，返回 `false` 后还继续调用，会直接 panic。

它对应 Java 的 `Iterable`，但不用写 `hasNext` 和 `next` 两个方法，状态就放在普通的局部变量里。能直接返回切片时就返回切片；数据量大、要边读边处理（分页查询、逐行读文件）时，迭代器才划算。

## 例子：推演环形缓冲区

容量 3，依次写入 230、231、229、232。初始 `next = 0`，`n = 0`：

| 写入 | 写到哪格 | `buf` | `next` | `n` |
| --- | --- | --- | --- | --- |
| 230 | 0 | 230, 0, 0 | 1 | 1 |
| 231 | 1 | 230, 231, 0 | 2 | 2 |
| 229 | 2 | 230, 231, 229 | (2 + 1) % 3 = 0 | 3 |
| 232 | 0，盖掉 230 | 232, 231, 229 | 1 | min(4, 3) = 3 |

读的时候先算最旧的在哪：`start = (next − n + 3) % 3 = (1 − 3 + 3) % 3 = 1`，再依次取下标 1、2、0：

<figure class="fig">
<svg viewBox="0 0 760 170" class="dg" role="img" aria-label="图 1：第 4 次写入盖掉了最旧的 230，读取时从下标 1 开始绕一圈，得到 231、229、232">
<text class="tb" x="20" y="24" dominant-baseline="middle">写完 229</text>
<rect class="b1" x="20" y="44" width="70" height="40"/>
<text class="tm" x="55" y="64.5" text-anchor="middle" dominant-baseline="middle">230</text>
<rect class="b1" x="90" y="44" width="70" height="40"/>
<text class="tm" x="125" y="64.5" text-anchor="middle" dominant-baseline="middle">231</text>
<rect class="b1" x="160" y="44" width="70" height="40"/>
<text class="tm" x="195" y="64.5" text-anchor="middle" dominant-baseline="middle">229</text>
<text class="ts" x="55" y="98" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="125" y="98" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="ts" x="195" y="98" text-anchor="middle" dominant-baseline="middle">2</text>
<text class="ts" x="20" y="124" dominant-baseline="middle">next = 0，n = 3</text>
<line class="l" x1="230" y1="64" x2="300" y2="64" marker-end="url(#arr)"/>
<text class="ts" x="265" y="50" text-anchor="middle" dominant-baseline="middle">写 232</text>
<text class="tb" x="300" y="24" dominant-baseline="middle">写完 232</text>
<rect class="b3" x="300" y="44" width="70" height="40"/>
<text class="tm" x="335" y="64.5" text-anchor="middle" dominant-baseline="middle">232</text>
<rect class="b2" x="370" y="44" width="70" height="40"/>
<text class="tm" x="405" y="64.5" text-anchor="middle" dominant-baseline="middle">231</text>
<rect class="b1" x="440" y="44" width="70" height="40"/>
<text class="tm" x="475" y="64.5" text-anchor="middle" dominant-baseline="middle">229</text>
<text class="ts" x="335" y="98" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="405" y="98" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="ts" x="475" y="98" text-anchor="middle" dominant-baseline="middle">2</text>
<text class="ts" x="300" y="124" dominant-baseline="middle">next = 1，n = 3</text>
<text class="ts" x="300" y="146" dominant-baseline="middle">绿色是最旧的，start = 1</text>
<line class="l" x1="510" y1="64" x2="570" y2="64" marker-end="url(#arr)"/>
<text class="ts" x="540" y="50" text-anchor="middle" dominant-baseline="middle">Items</text>
<text class="tb" x="570" y="24" dominant-baseline="middle">返回的切片</text>
<rect class="b2" x="570" y="44" width="56" height="40"/>
<text class="tm" x="598" y="64.5" text-anchor="middle" dominant-baseline="middle">231</text>
<rect class="b2" x="626" y="44" width="56" height="40"/>
<text class="tm" x="654" y="64.5" text-anchor="middle" dominant-baseline="middle">229</text>
<rect class="b3" x="682" y="44" width="56" height="40"/>
<text class="tm" x="710" y="64.5" text-anchor="middle" dominant-baseline="middle">232</text>
<text class="ts" x="570" y="98" dominant-baseline="middle">从旧到新</text>
</svg>
<figcaption>图 1：第 4 次写入盖掉了最旧的 230，读取时从下标 1 开始绕一圈，得到 231、229、232</figcaption>
</figure>

和前面程序的输出 `[232 231 229] 1 [231 229 232]` 一致。

## 深化：编译出来到底有几份代码

Java 用类型擦除：只有一份字节码，`T` 变成 `Object`，所以 `List<int>` 不行，`int` 得装箱成 `Integer`。C++ 走另一头，每种类型生成一份代码。Go 在中间：**按「形状」生成代码，同一形状的共用一份，再额外传一个字典**，记录这次用的到底是什么类型。

形状怎么分，写在编译器源码 `cmd/compile/internal/noder/reader.go` 的 `shapify` 函数里（1.25.1）：

- 一般情况，形状就是**底层类型**。`int64` 和 `type Wh int64` 同一个形状。
- 类型参数的约束只含方法（或者是 `any`）时，**所有指针类型共用**一个形状，记作 `*uint8`。

用 `Last[T any]` 分别传 `int64`、`Reading`（底层是 `int64`）、`float64`、`*A`、`*B` 五种类型，编译后用 `go tool nm` 看符号表（去掉了地址，`R` 是只读数据，`T` 是代码）：

```text
R main..dict.Last[*main.A]
R main..dict.Last[*main.B]
R main..dict.Last[float64]
R main..dict.Last[int64]
R main..dict.Last[main.Reading]
T main.Last[go.shape.*uint8]
T main.Last[go.shape.float64]
T main.Last[go.shape.int64]
```

<figure class="fig">
<svg viewBox="0 0 760 246" class="dg" role="img" aria-label="图 2：5 种类型有 5 个字典，但函数代码只有 3 份，因为形状只有 3 种">
<text class="tb" x="20" y="22" dominant-baseline="middle">类型实参</text>
<text class="tb" x="250" y="22" dominant-baseline="middle">字典（只读数据）</text>
<text class="tb" x="520" y="22" dominant-baseline="middle">函数代码</text>
<rect class="b" x="20" y="40" width="140" height="28"/>
<text class="ts" x="90" y="54.5" text-anchor="middle" dominant-baseline="middle">int64</text>
<rect class="b" x="20" y="78" width="140" height="28"/>
<text class="ts" x="90" y="92.5" text-anchor="middle" dominant-baseline="middle">Reading</text>
<rect class="b" x="20" y="116" width="140" height="28"/>
<text class="ts" x="90" y="130.5" text-anchor="middle" dominant-baseline="middle">float64</text>
<rect class="b" x="20" y="154" width="140" height="28"/>
<text class="ts" x="90" y="168.5" text-anchor="middle" dominant-baseline="middle">*A</text>
<rect class="b" x="20" y="192" width="140" height="28"/>
<text class="ts" x="90" y="206.5" text-anchor="middle" dominant-baseline="middle">*B</text>
<line class="l" x1="160" y1="54" x2="250" y2="54" marker-end="url(#arr)"/>
<line class="l" x1="160" y1="92" x2="250" y2="92" marker-end="url(#arr)"/>
<line class="l" x1="160" y1="130" x2="250" y2="130" marker-end="url(#arr)"/>
<line class="l" x1="160" y1="168" x2="250" y2="168" marker-end="url(#arr)"/>
<line class="l" x1="160" y1="206" x2="250" y2="206" marker-end="url(#arr)"/>
<rect class="b1" x="250" y="40" width="170" height="28"/>
<text class="ts" x="335" y="54.5" text-anchor="middle" dominant-baseline="middle">dict.Last[int64]</text>
<rect class="b1" x="250" y="78" width="170" height="28"/>
<text class="ts" x="335" y="92.5" text-anchor="middle" dominant-baseline="middle">dict.Last[Reading]</text>
<rect class="b1" x="250" y="116" width="170" height="28"/>
<text class="ts" x="335" y="130.5" text-anchor="middle" dominant-baseline="middle">dict.Last[float64]</text>
<rect class="b1" x="250" y="154" width="170" height="28"/>
<text class="ts" x="335" y="168.5" text-anchor="middle" dominant-baseline="middle">dict.Last[*A]</text>
<rect class="b1" x="250" y="192" width="170" height="28"/>
<text class="ts" x="335" y="206.5" text-anchor="middle" dominant-baseline="middle">dict.Last[*B]</text>
<line class="l" x1="420" y1="54" x2="520" y2="69" marker-end="url(#arr)"/>
<line class="l" x1="420" y1="92" x2="520" y2="77" marker-end="url(#arr)"/>
<line class="l" x1="420" y1="130" x2="520" y2="130" marker-end="url(#arr)"/>
<line class="l" x1="420" y1="168" x2="520" y2="183" marker-end="url(#arr)"/>
<line class="l" x1="420" y1="206" x2="520" y2="191" marker-end="url(#arr)"/>
<rect class="b2" x="520" y="59" width="220" height="28"/>
<text class="ts" x="630" y="73.5" text-anchor="middle" dominant-baseline="middle">Last[go.shape.int64]</text>
<rect class="b2" x="520" y="116" width="220" height="28"/>
<text class="ts" x="630" y="130.5" text-anchor="middle" dominant-baseline="middle">Last[go.shape.float64]</text>
<rect class="b2" x="520" y="173" width="220" height="28"/>
<text class="ts" x="630" y="187.5" text-anchor="middle" dominant-baseline="middle">Last[go.shape.*uint8]</text>
</svg>
<figcaption>图 2：5 种类型有 5 个字典，但函数代码只有 3 份，因为形状只有 3 种</figcaption>
</figure>

这带来一个反直觉的结果：**泛型不一定比接口快**。共用代码里调用 `T` 的方法时，编译器不知道具体是哪个，得从字典里查，和接口调用差不多。对 1000 个元素求和，单核实测（Go 1.25.1、Windows）：

| 写法 | 只做加法 | 每个元素调一次小方法 |
| --- | --- | --- |
| 手写具体类型 | 约 0.4 µs | 约 0.4 µs（方法被内联） |
| 泛型 | 约 0.4 µs | 约 1.7 µs（元素是指针） |
| `[]any` 断言 / 接口调用 | 约 0.4 µs | 约 1.6 µs |

所以用泛型的理由是类型安全、少写重复代码、不用装箱，不要指望把接口改成泛型来提速。

这些都是编译器的实现细节，语言规范没有承诺，源码注释里也写了形状以后可能分得更粗。知道大意就够，别写依赖它的代码。

## 常见坑

- **给只用一次的函数加类型参数**：读起来更费劲，没有收益。等出现第二种类型再改。
- **约束里忘写 `~`**：自定义类型用不了。自己列类型时默认都带上。
- **想用 `nil` 表示「没有」**：`T` 可能是 `int`，`return nil` 编译不过。写 `var zero T`，再多返回一个 `ok`。
- **以为 `comparable` 保证不 panic**：1.20 起 `any` 也满足它，里面装了切片，比较时照样 panic，见[接口](#/core/interface)。
- **在持有锁时调用 `yield`**：循环体里再调用同一个对象的方法就死锁。先拷贝再遍历。

## 自测题

> [!QUESTION] `func Sum[T int64 | float64](xs []T) T`，传 `[]Wh`（`type Wh int64`）为什么编译不过？
> 约束里写的是 `int64` 本身，`Wh` 是另一个类型。改成 `~int64 | ~float64`，表示底层类型是它们的都可以。

> [!QUESTION] `NewRing(3)` 为什么报「cannot infer T」？
> 编译器只看参数推断，`3` 是容量，和 `T` 无关。要写成 `NewRing[float64](3)`。

> [!QUESTION] 要写一个 `Save(r Reader)`，里面只调用 `r.Read()`，用泛型还是接口？
> 接口。它不关心具体类型，也不需要把类型原样返回。泛型在这里既不更快，签名还更难读。

> [!QUESTION] 容量 3 的 `Ring`，依次写入 1、2、3、4、5，`buf`、`next` 和 `Items()` 各是什么？
> 4 盖掉下标 0，5 盖掉下标 1，`buf` 是 `[4 5 3]`，`next` 是 2；`start = (2 − 3 + 3) % 3 = 2`，所以返回 `[3 4 5]`。

> [!QUESTION] Go 的泛型和 Java 的类型擦除，运行时最明显的区别是什么？
> Go 保留了类型信息：`%T` 能打印 `Ring[float64]`，也能断言成 `T`；`[]int` 里直接放整数，不用装箱。Java 运行时看不到 `List<Integer>` 里的 `Integer`。
