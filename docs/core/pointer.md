---
level: 基础
tags: [指针, 值传递, 逃逸分析, 内存对齐, 循环变量]
summary: Go 只有值传递，区别只在拷贝的是数据本身还是一个指针；顺带讲清逃逸、循环变量和结构体对齐。
---

# 指针与值：到底拷贝了什么

> [!ABSTRACT] 一句话版本
> - 赋值、传参、`range`、放进接口，**全都是拷贝**。结构体和数组拷贝整份，切片、map 只拷贝里面的指针。
> - 要改对方的数据、对象里有锁、对象很大，用指针；其余优先用值。
> - 返回局部变量的地址是安全的，编译器会把它放到堆上。

## 一、只有值传递

Java 里 `b = a` 之后，两个变量指向同一个对象。Go 的结构体变量**就是数据本身**，`b = a` 会得到两份：

```go
type Meter struct {
	ID  string
	Kwh float64
}

func reset(m Meter)     { m.Kwh = 0 }            // 改的是拷贝
func resetPtr(m *Meter) { m.Kwh = 0 }            // 改的是原来那份
func replace(m *Meter)  { m = &Meter{"M9", 99} } // 只改了自己手里的指针

func main() {
	a := Meter{"M1", 10}
	b := a
	b.Kwh = 20
	fmt.Println(a.Kwh, b.Kwh)

	reset(a)
	fmt.Println("reset 之后", a)
	replace(&a)
	fmt.Println("replace 之后", a)
	resetPtr(&a)
	fmt.Println("resetPtr 之后", a)
}
```

```output
10 20
reset 之后 {M1 10}
replace 之后 {M1 10}
resetPtr 之后 {M1 0}
```

`&a` 取地址，`*p` 取出指针指向的值。访问字段时 `p.Kwh` 会自动解引用，不用写成 `(*p).Kwh`。

`replace` 没有效果，因为**指针本身也是按值传的**。这一点和 Java 完全相同：在 Java 方法里给参数重新赋一个对象，调用方也看不到。

## 二、各种类型拷贝了什么

看一个值被拷贝时搬走多少字节，用 `unsafe.Sizeof` 就行，它在编译期算出类型自身的大小：

```go
fmt.Println("数组 [100]int", unsafe.Sizeof([100]int{}))
fmt.Println("切片 []int   ", unsafe.Sizeof([]int{}))
fmt.Println("字符串       ", unsafe.Sizeof("很长很长的一段文字"))
fmt.Println("接口 any     ", unsafe.Sizeof(any(1)))
fmt.Println("map          ", unsafe.Sizeof(map[string]int{}))
fmt.Println("chan         ", unsafe.Sizeof(make(chan int)))
fmt.Println("指针         ", unsafe.Sizeof(new(int)))
```

```output
数组 [100]int 800
切片 []int    24
字符串        16
接口 any      16
map           8
chan          8
指针          8
```

| 类型 | 拷贝的内容 | 改拷贝，原来的会变吗 |
| --- | --- | --- |
| 数字、布尔、结构体、数组 | 整份数据 | 不会 |
| `string` | 指针 + 长度 | 内容只读，谈不上改 |
| 切片 | 指针 + 长度 + 容量 | 改元素会变；`append` 不一定，见[切片](#/core/slice) |
| `map`、`chan`、函数 | 一个指针 | 会，两边是同一个 |
| 接口 | 类型信息 + 数据指针，两个字 | 装的是指针才会 |

<figure class="fig">
<svg viewBox="0 0 760 244" class="dg" role="img" aria-label="图 1：调用函数时，数组整份复制；切片只复制三个字段，map 只复制一个指针，数据还是同一份">
<text class="tb" x="185" y="20" text-anchor="middle" dominant-baseline="middle">调用方的变量</text>
<text class="tb" x="375" y="20" text-anchor="middle" dominant-baseline="middle">函数里的参数</text>
<text class="tb" x="635" y="20" text-anchor="middle" dominant-baseline="middle">共用的数据</text>
<text class="tb" x="20" y="60" dominant-baseline="middle">数组</text>
<rect class="b" x="110" y="44" width="50" height="32"/>
<text class="tm" x="135" y="60.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b" x="160" y="44" width="50" height="32"/>
<text class="tm" x="185" y="60.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b" x="210" y="44" width="50" height="32"/>
<text class="tm" x="235" y="60.5" text-anchor="middle" dominant-baseline="middle">12</text>
<rect class="b2" x="300" y="44" width="50" height="32"/>
<text class="tm" x="325" y="60.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b2" x="350" y="44" width="50" height="32"/>
<text class="tm" x="375" y="60.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b2" x="400" y="44" width="50" height="32"/>
<text class="tm" x="425" y="60.5" text-anchor="middle" dominant-baseline="middle">12</text>
<text class="ts" x="635" y="60" text-anchor="middle" dominant-baseline="middle">没有，各有一份</text>
<text class="tb" x="20" y="124" dominant-baseline="middle">切片</text>
<rect class="b" x="110" y="108" width="50" height="32"/>
<text class="tm" x="135" y="124.5" text-anchor="middle" dominant-baseline="middle">指针</text>
<rect class="b" x="160" y="108" width="50" height="32"/>
<text class="tm" x="185" y="124.5" text-anchor="middle" dominant-baseline="middle">3</text>
<rect class="b" x="210" y="108" width="50" height="32"/>
<text class="tm" x="235" y="124.5" text-anchor="middle" dominant-baseline="middle">3</text>
<rect class="b2" x="300" y="108" width="50" height="32"/>
<text class="tm" x="325" y="124.5" text-anchor="middle" dominant-baseline="middle">指针</text>
<rect class="b2" x="350" y="108" width="50" height="32"/>
<text class="tm" x="375" y="124.5" text-anchor="middle" dominant-baseline="middle">3</text>
<rect class="b2" x="400" y="108" width="50" height="32"/>
<text class="tm" x="425" y="124.5" text-anchor="middle" dominant-baseline="middle">3</text>
<rect class="b1" x="560" y="108" width="50" height="32"/>
<text class="tm" x="585" y="124.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b1" x="610" y="108" width="50" height="32"/>
<text class="tm" x="635" y="124.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b1" x="660" y="108" width="50" height="32"/>
<text class="tm" x="685" y="124.5" text-anchor="middle" dominant-baseline="middle">12</text>
<line class="l" x1="450" y1="124" x2="560" y2="124" marker-end="url(#arr)"/>
<line class="l" x1="135" y1="140" x2="135" y2="154"/>
<line class="l" x1="135" y1="154" x2="585" y2="154"/>
<line class="l" x1="585" y1="154" x2="585" y2="140" marker-end="url(#arr)"/>
<text class="tb" x="20" y="194" dominant-baseline="middle">map</text>
<rect class="b" x="110" y="178" width="150" height="32"/>
<text class="ts" x="185" y="194.5" text-anchor="middle" dominant-baseline="middle">指针，8 字节</text>
<rect class="b2" x="300" y="178" width="150" height="32"/>
<text class="ts" x="375" y="194.5" text-anchor="middle" dominant-baseline="middle">指针，8 字节</text>
<rect class="b1" x="560" y="174" width="150" height="40" rx="8"/>
<text class="tb" x="635" y="194.5" text-anchor="middle" dominant-baseline="middle">同一张哈希表</text>
<line class="l" x1="450" y1="194" x2="560" y2="194" marker-end="url(#arr)"/>
<line class="l" x1="135" y1="210" x2="135" y2="228"/>
<line class="l" x1="135" y1="228" x2="635" y2="228"/>
<line class="l" x1="635" y1="228" x2="635" y2="214" marker-end="url(#arr)"/>
</svg>
<figcaption>图 1：调用函数时，数组整份复制；切片只复制三个字段，map 只复制一个指针，数据还是同一份</figcaption>
</figure>

结构体里有切片或 map 时要当心：**拷贝结构体只是浅拷贝**，数字字段分开了，切片字段还指着同一个数组。

```go
type Station struct {
	Limit int
	Tags  []string
}

func main() {
	a := Station{Limit: 80, Tags: []string{"东区"}}
	b := a
	b.Limit, b.Tags[0] = 90, "西区"
	fmt.Println(a.Limit, a.Tags)

	var x any = a // 放进接口也是拷贝一份
	a.Limit = 100
	fmt.Println(x.(Station).Limit)
}
```

```output
80 [西区]
80
```

要完全独立，得把切片和 map 字段逐个 `slices.Clone`、`maps.Clone`。

## 三、什么时候用指针

| 情况 | 选择 | 原因 |
| --- | --- | --- |
| 函数要修改调用方的数据 | 指针 | 不然改的是拷贝 |
| 结构体里有 `sync.Mutex` 等锁 | 指针 | 拷贝之后是两把锁，`go vet` 会报 |
| 结构体很大（几百字节以上） | 指针 | 省掉复制 |
| 要区分「没填」和「填了 0」 | 指针 | `nil` 表示没填 |
| 小结构体、只读，如时间、坐标 | 值 | 简单，也不会被别人改掉 |
| 切片、map、chan | 值 | 本身就含指针，几乎不需要 `*[]T`、`*map` |

方法的接收者怎么选，规则类似但还牵涉到接口，放在[结构体与方法](#/core/struct)讲。

指针可以是 `nil`，解引用就会 panic，相当于 Java 的空指针异常：

```go
// 运行时出错
type Meter struct {
	ID  string
	Kwh float64
}

func find(id string) *Meter { return nil }

func main() {
	fmt.Println(find("M1").Kwh)
}
```

```output
panic: runtime error: invalid memory address or nil pointer dereference
...
```

函数可能找不到时，不要只返回一个 nil 指针让调用方猜，返回 `(*Meter, error)` 或 `(Meter, bool)`，签名上就写清楚了。

用指针表示「没填」，最常见的是更新接口的参数：

```go
type Patch struct {
	Limit *int `json:"limit"`
}

func main() {
	for _, body := range []string{`{}`, `{"limit": 0}`} {
		var p Patch
		if err := json.Unmarshal([]byte(body), &p); err != nil {
			fmt.Println(err)
			continue
		}
		if p.Limit == nil {
			fmt.Println("没传，不改")
		} else {
			fmt.Println("改成", *p.Limit)
		}
	}
}
```

```output
没传，不改
改成 0
```

反过来要构造这种字段时，字面量不能直接取地址，`&80` 编译不过。1.26 起内置的 `new` 可以接受表达式：

```go
// 示意
p := Patch{Limit: new(80)} // 1.26 起；new 的结果是 *int，指向 80

limit := 80 // 1.25 及更早：先存进变量
p = Patch{Limit: &limit}
```

## 四、返回局部变量的地址是安全的

C 里返回局部变量的地址是错误，Go 里是日常写法。编译器会做**逃逸分析**：变量在函数返回后还可能被用到，就分配在堆上，由 GC 管；否则放在栈上，函数返回就没了。加 `-gcflags=-m` 能看到它的决定，`-l` 是关掉内联，让输出简单些：

```go
// 文件：esc/esc.go
package esc

type Meter struct {
	ID  string
	Kwh float64
}

func ByValue() Meter {
	m := Meter{"M1", 10}
	return m // 拷贝一份给调用方
}

func ByPointer() *Meter {
	m := Meter{"M2", 20}
	return &m // 函数返回后还有人用
}

func Read(m *Meter) float64 { return m.Kwh }
```

```console
$ go build -gcflags="-m -l" ./esc
# app/esc
esc/esc.go:15:2: moved to heap: m
esc/esc.go:19:11: m does not escape
```

只有第二个函数的 `m` 被移到堆上（`moved to heap`）。`Read` 虽然收的是指针，但没有把它存到别处，所以 `does not escape`，调用方的变量仍可以留在栈上。怎么利用这些信息减少分配，见[性能](#/eng/performance)。

Go 的指针**不能做加减运算**，`p++` 编译不过，因此不会越界跑到别的内存里。`unsafe.Pointer` 可以绕过限制，但只该出现在和 C 或硬件打交道的底层代码里，业务代码不要用。

## 五、range 拿到的是拷贝

```go
type Meter struct {
	ID  string
	Kwh float64
}

func main() {
	meters := []Meter{{"M1", 10}, {"M2", 20}}
	for _, m := range meters {
		m.Kwh = 0 // m 是元素的拷贝
	}
	fmt.Println(meters)

	for i := range meters {
		meters[i].Kwh = 0 // 用下标才改到原来的元素
	}
	fmt.Println(meters)
}
```

```output
[{M1 10} {M2 20}]
[{M1 0} {M2 0}]
```

另一个老问题是循环变量。1.22 之前，整个循环共用一个变量，闭包里看到的都是最后的值；**1.22 起每次循环都是新变量**：

```go
var fs []func()
for i := 0; i < 3; i++ {
	fs = append(fs, func() { fmt.Print(i, " ") })
}
for _, f := range fs {
	f()
}
```

```output
0 1 2 
```

同样的代码按旧语义编译会怎样？给文件加一行构建约束，就能让这一个文件按 1.21 的规则编译：

```go
// 文件：old/main.go
//go:build go1.21

package main

import "fmt"

func main() {
	var fs []func()
	for i := 0; i < 3; i++ {
		fs = append(fs, func() { fmt.Print(i, " ") })
	}
	for _, f := range fs {
		f()
	}
	fmt.Println()
}
```

```console
$ go run ./old
3 3 3 
```

决定语义的是 `go.mod` 里的 `go` 版本，不是你装的编译器。老项目升级这一行之前，先跑一遍测试；老代码里的 `i := i` 就是当年的补救写法，升级后可以删。

## 例子：换一下字段顺序，省三分之一内存

CPU 按对齐的地址读数据更快，所以编译器会在字段之间填空字节。规则两条：

1. 每个字段的起始位置，必须是它自身对齐值的倍数。`bool`、`uint8` 是 1，`uint32` 是 4，`float64`、`int`、指针是 8（64 位平台）。
2. 结构体总大小，必须是其中最大对齐值的倍数。

```go
type Loose struct {
	On    bool
	Kwh   float64
	Phase uint8
	ID    uint32
}

type Tight struct {
	Kwh   float64
	ID    uint32
	On    bool
	Phase uint8
}

func main() {
	var a Loose
	fmt.Println(unsafe.Offsetof(a.On), unsafe.Offsetof(a.Kwh),
		unsafe.Offsetof(a.Phase), unsafe.Offsetof(a.ID), "共", unsafe.Sizeof(a))
	var b Tight
	fmt.Println(unsafe.Offsetof(b.Kwh), unsafe.Offsetof(b.ID),
		unsafe.Offsetof(b.On), unsafe.Offsetof(b.Phase), "共", unsafe.Sizeof(b))
}
```

```output
0 8 16 20 共 24
0 8 12 13 共 16
```

照规则推 `Loose`：

| 字段 | 大小 | 对齐 | 上一个结束于 | 起始位置 | 填了几个空字节 |
| --- | --- | --- | --- | --- | --- |
| `On` | 1 | 1 | 0 | 0 | 0 |
| `Kwh` | 8 | 8 | 1 | **8** | 7 |
| `Phase` | 1 | 1 | 16 | 16 | 0 |
| `ID` | 4 | 4 | 17 | **20** | 3 |
| 结尾 | | 8 | 24 | 24 | 0 |

<figure class="fig">
<svg viewBox="0 0 760 194" class="dg" role="img" aria-label="图 2：每格 1 字节，四个字段一共 14 字节；大的放前面，空洞从 10 字节减到 2 字节">
<text class="tb" x="20" y="20" dominant-baseline="middle">Loose：24 字节</text>
<rect class="b3" x="60" y="34" width="28" height="32"/>
<rect class="b" x="88" y="34" width="28" height="32"/>
<rect class="b" x="116" y="34" width="28" height="32"/>
<rect class="b" x="144" y="34" width="28" height="32"/>
<rect class="b" x="172" y="34" width="28" height="32"/>
<rect class="b" x="200" y="34" width="28" height="32"/>
<rect class="b" x="228" y="34" width="28" height="32"/>
<rect class="b" x="256" y="34" width="28" height="32"/>
<rect class="b1" x="284" y="34" width="28" height="32"/>
<rect class="b1" x="312" y="34" width="28" height="32"/>
<rect class="b1" x="340" y="34" width="28" height="32"/>
<rect class="b1" x="368" y="34" width="28" height="32"/>
<rect class="b1" x="396" y="34" width="28" height="32"/>
<rect class="b1" x="424" y="34" width="28" height="32"/>
<rect class="b1" x="452" y="34" width="28" height="32"/>
<rect class="b1" x="480" y="34" width="28" height="32"/>
<rect class="b4" x="508" y="34" width="28" height="32"/>
<rect class="b" x="536" y="34" width="28" height="32"/>
<rect class="b" x="564" y="34" width="28" height="32"/>
<rect class="b" x="592" y="34" width="28" height="32"/>
<rect class="b2" x="620" y="34" width="28" height="32"/>
<rect class="b2" x="648" y="34" width="28" height="32"/>
<rect class="b2" x="676" y="34" width="28" height="32"/>
<rect class="b2" x="704" y="34" width="28" height="32"/>
<text class="ts" x="74" y="80" text-anchor="middle" dominant-baseline="middle">On</text>
<text class="ts" x="186" y="80" text-anchor="middle" dominant-baseline="middle">空 7</text>
<text class="ts" x="396" y="80" text-anchor="middle" dominant-baseline="middle">Kwh</text>
<text class="ts" x="522" y="80" text-anchor="middle" dominant-baseline="middle">Phase</text>
<text class="ts" x="578" y="80" text-anchor="middle" dominant-baseline="middle">空 3</text>
<text class="ts" x="676" y="80" text-anchor="middle" dominant-baseline="middle">ID</text>
<text class="tb" x="20" y="112" dominant-baseline="middle">Tight：16 字节</text>
<rect class="b1" x="60" y="126" width="28" height="32"/>
<rect class="b1" x="88" y="126" width="28" height="32"/>
<rect class="b1" x="116" y="126" width="28" height="32"/>
<rect class="b1" x="144" y="126" width="28" height="32"/>
<rect class="b1" x="172" y="126" width="28" height="32"/>
<rect class="b1" x="200" y="126" width="28" height="32"/>
<rect class="b1" x="228" y="126" width="28" height="32"/>
<rect class="b1" x="256" y="126" width="28" height="32"/>
<rect class="b2" x="284" y="126" width="28" height="32"/>
<rect class="b2" x="312" y="126" width="28" height="32"/>
<rect class="b2" x="340" y="126" width="28" height="32"/>
<rect class="b2" x="368" y="126" width="28" height="32"/>
<rect class="b3" x="396" y="126" width="28" height="32"/>
<rect class="b4" x="424" y="126" width="28" height="32"/>
<rect class="b" x="452" y="126" width="28" height="32"/>
<rect class="b" x="480" y="126" width="28" height="32"/>
<text class="ts" x="172" y="172" text-anchor="middle" dominant-baseline="middle">Kwh</text>
<text class="ts" x="340" y="172" text-anchor="middle" dominant-baseline="middle">ID</text>
<text class="ts" x="410" y="172" text-anchor="middle" dominant-baseline="middle">On</text>
<text class="ts" x="441" y="172" text-anchor="middle" dominant-baseline="middle">Phase</text>
<text class="ts" x="484" y="172" text-anchor="middle" dominant-baseline="middle">空 2</text>
</svg>
<figcaption>图 2：每格 1 字节，四个字段一共 14 字节；大的放前面，空洞从 10 字节减到 2 字节</figcaption>
</figure>

有效数据都是 14 字节。100 万条记录放在切片里，一个占 24 MB，一个占 16 MB。

JVM 会自动重排字段，Go **严格按你写的顺序排**，所以要自己动手。但只有会创建几十万份的结构体才值得调，普通配置、请求对象按含义分组更好读。

## 深化：传指针不一定更快

从 Java 过来容易觉得「传指针不用拷贝，肯定快」。实测几种情况（Go 1.25.1、Windows、28 逻辑核，关闭内联，多次运行取最快的一次）：

| 操作 | 用值 | 用指针 |
| --- | --- | --- |
| 传 24 字节的结构体 | 约 0.7 ns | 约 0.7 ns |
| 传 1024 字节的结构体 | 约 11 ns | 约 0.7 ns |
| 函数里新建 24 字节的结构体并返回 | 约 0.7 ns，0 次分配 | 约 15 ns，**1 次分配** |

小结构体的几个字段直接走寄存器，和传指针一样快。返回指针反而慢二十倍，因为对象逃逸到堆上，要分配，之后还要 GC 扫描和回收。

所以顺序是：先看**语义**，要不要共享、要不要修改；语义上都行，小的用值；只有对象真的大、又在热点路径上，才为了性能换成指针，并且用基准测试确认。把 `[]Meter` 写成 `[]*Meter` 也是同理：前者一次分配、数据连续，后者每个元素单独分配一次。

## 常见坑

- **`range` 里取 `&m` 想改元素**：1.22 之后每次的 `m` 是不同变量，但仍是拷贝，改它不影响切片。用 `&meters[i]`。
- **长期拿着 `&s[i]`**：切片扩容后数据搬到新数组，旧指针指的是旧数组，改了没有效果。存下标，或者用 `[]*Meter`。
- **拷贝带锁的结构体**：`b := a` 会连锁的状态一起拷贝，两边各锁各的。`go vet` 会提示 `copies lock value`，见[锁](#/conc/sync)。
- **指针之间用 `==`**：比的是地址，两个内容相同的对象也不相等。比较内容写 `*p == *q`。
- **为了「可能为空」到处用指针**：每次用之前都要判空，漏一处就 panic。零值本身有意义时，直接用值。

## 自测题

> [!QUESTION] 函数 `func f(a [3]int) { a[0] = 9 }`，调用后原数组变吗？换成 `func f(a []int)` 呢？
> 数组不变，传进去的是整份拷贝。切片会变，拷贝的只是三个字段，指针仍指向同一个底层数组。

> [!QUESTION] `func find() *Meter { m := Meter{}; return &m }` 为什么不会变成野指针？
> 逃逸分析发现 `m` 在函数返回后仍被引用，就把它分配在堆上。只要还有指针指着它，GC 就不会回收。

> [!QUESTION] 结构体依次是 `bool`、`int64`、`bool`，占多少字节？怎么改更小？
> 24 字节：1 + 7 空 + 8 + 1 + 7 空，末尾要补到 8 的倍数。把两个 `bool` 放一起，变成 8 + 1 + 1 + 6 空 = 16 字节。

> [!QUESTION] 本机装了 Go 1.25，`go.mod` 写着 `go 1.20`，循环里的闭包看到的是哪种行为？
> 旧行为，所有闭包共用一个循环变量。新语义只对 `go.mod` 声明 1.22 及以上的模块生效。

> [!QUESTION] 更新接口里 `Limit int` 收到 0，分不清是「没传」还是「改成 0」，怎么办？
> 改成 `Limit *int`。没传时是 `nil`，传了 0 时是指向 0 的指针。
