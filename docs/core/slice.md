---
level: 进阶
tags: [slice, append, 扩容, 底层数组, slices 包]
summary: 切片是指向底层数组的 24 字节小结构，弄清共享、append 与扩容规则，就知道改一个切片会不会动到另一个。
---

# 切片：底层数组与扩容

> [!ABSTRACT] 一句话版本
> - 切片只有三个字段：**指针、长度、容量**。真正的数据在底层数组里，多个切片可以共用一份。
> - `append` 时容量够就原地写，会影响共用数组的切片；不够就换新数组，从此各走各的。
> - 容量小于 256 时翻倍，之后逐渐降到 1.25 倍，最后还要按内存分配的规格向上取整。

## 一、切片只是一个小结构

Go 的数组长度写死在类型里，`[3]int` 和 `[4]int` 是两种类型，日常几乎不直接用。要一个能变长的列表，用的是切片。它在运行时就是这么个结构（`runtime/slice.go`）：

```go
// 示意
type slice struct {
	array unsafe.Pointer // 指向底层数组里的某一格
	len   int            // 能访问几个
	cap   int            // 从这一格到数组末尾有几格
}
```

64 位平台上一共 24 字节。切片表达式 `day[1:3]` 取下标 1、2（左闭右开），它**不复制数据**，只是造一个新的小结构指向同一个数组：

```go
day := []int{10, 11, 12, 13, 14}
peak := day[1:3]
fmt.Println(peak, len(peak), cap(peak))

peak[0] = 99
fmt.Println(day) // day 也变了
```

```output
[11 12] 2 4
[10 99 12 13 14]
```

<figure class="fig">
<svg viewBox="0 0 760 232" class="dg" role="img" aria-label="图 1：peak 和 day 指向同一个数组，peak 的容量从它的起点一直算到数组末尾，所以是 4 而不是 2">
<text class="tb" x="20" y="22" dominant-baseline="middle">day（切片本身，24 字节）</text>
<rect class="b1" x="20" y="38" width="90" height="34"/>
<text class="tm" x="65" y="55.5" text-anchor="middle" dominant-baseline="middle">指针</text>
<rect class="b1" x="110" y="38" width="90" height="34"/>
<text class="tm" x="155" y="55.5" text-anchor="middle" dominant-baseline="middle">len 5</text>
<rect class="b1" x="200" y="38" width="90" height="34"/>
<text class="tm" x="245" y="55.5" text-anchor="middle" dominant-baseline="middle">cap 5</text>
<text class="tb" x="430" y="22" dominant-baseline="middle">peak := day[1:3]</text>
<rect class="b2" x="430" y="38" width="90" height="34"/>
<text class="tm" x="475" y="55.5" text-anchor="middle" dominant-baseline="middle">指针</text>
<rect class="b2" x="520" y="38" width="90" height="34"/>
<text class="tm" x="565" y="55.5" text-anchor="middle" dominant-baseline="middle">len 2</text>
<rect class="b2" x="610" y="38" width="90" height="34"/>
<text class="tm" x="655" y="55.5" text-anchor="middle" dominant-baseline="middle">cap 4</text>
<rect class="b" x="180" y="124" width="80" height="36"/>
<text class="tm" x="220" y="142.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b2" x="260" y="124" width="80" height="36"/>
<text class="tm" x="300" y="142.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b2" x="340" y="124" width="80" height="36"/>
<text class="tm" x="380" y="142.5" text-anchor="middle" dominant-baseline="middle">12</text>
<rect class="b" x="420" y="124" width="80" height="36"/>
<text class="tm" x="460" y="142.5" text-anchor="middle" dominant-baseline="middle">13</text>
<rect class="b" x="500" y="124" width="80" height="36"/>
<text class="tm" x="540" y="142.5" text-anchor="middle" dominant-baseline="middle">14</text>
<text class="ts" x="220" y="174" text-anchor="middle" dominant-baseline="middle">day[0]</text>
<text class="ts" x="300" y="174" text-anchor="middle" dominant-baseline="middle">day[1]</text>
<text class="ts" x="380" y="174" text-anchor="middle" dominant-baseline="middle">day[2]</text>
<text class="ts" x="460" y="174" text-anchor="middle" dominant-baseline="middle">day[3]</text>
<text class="ts" x="540" y="174" text-anchor="middle" dominant-baseline="middle">day[4]</text>
<line class="l" x1="65" y1="72" x2="65" y2="142"/>
<line class="l" x1="65" y1="142" x2="180" y2="142" marker-end="url(#arr)"/>
<line class="l" x1="475" y1="72" x2="300" y2="124" marker-end="url(#arr)"/>
<text class="ts" x="600" y="142" dominant-baseline="middle">底层数组，只有一份</text>
<line class="la" x1="260" y1="194" x2="580" y2="194"/>
<text class="ts" x="420" y="212" text-anchor="middle" dominant-baseline="middle">peak 的 cap：下标 1 到末尾，共 4 格</text>
</svg>
<figcaption>图 1：peak 和 day 指向同一个数组，peak 的容量从它的起点一直算到数组末尾，所以是 4 而不是 2</figcaption>
</figure>

和 Java 对照：

| 点 | Java `ArrayList` | Go 切片 |
| --- | --- | --- |
| 变量里放的是 | 对象引用 | 三个字段，赋值和传参会拷贝这三个字段 |
| 取一段 | `subList(1, 3)`，也是视图 | `day[1:3]`，也是视图 |
| 父列表增删之后再用视图 | 抛 `ConcurrentModificationException` | **不报错**，可能共享也可能已经分开 |
| 添加元素 | `list.add(x)` 直接改对象 | `s = append(s, x)`，**必须接住返回值** |
| 越界 | `IndexOutOfBoundsException` | panic：`index out of range` |
| 存基本类型 | 装箱成 `Integer` | 连续存放，不装箱 |

## 二、append 什么时候影响原切片

只看一条：**容量还有没有空位**。有空位就写进原数组：

```go
base := []int{10, 11, 12, 13}
a := base[:2] // len 2，cap 4
a = append(a, 99)
fmt.Println(a, base)
```

```output
[10 11 99] [10 11 99 13]
```

本来只想给 `a` 加一个元素，却把 `base[2]` 的 12 盖掉了。要避免，就用**三下标切片** `base[低:高:上限]`，第三个数限制容量：

```go
base := []int{10, 11, 12, 13}
b := base[:2:2] // len 2，cap 2，没有空位
b = append(b, 77)
fmt.Println(b, base)
```

```output
[10 11 77] [10 11 12 13]
```

<figure class="fig">
<svg viewBox="0 0 760 214" class="dg" role="img" aria-label="图 2：左边有空位，99 盖掉了 base 的 12；右边容量被限制成 2，只能搬到新数组，base 不受影响">
<text class="tb" x="20" y="22" dominant-baseline="middle">a := base[:2]，cap 4</text>
<text class="ts" x="20" y="46" dominant-baseline="middle">append(a, 99)：有空位，原地写</text>
<rect class="b" x="20" y="62" width="70" height="36"/>
<text class="tm" x="55" y="80.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b" x="90" y="62" width="70" height="36"/>
<text class="tm" x="125" y="80.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b4" x="160" y="62" width="70" height="36"/>
<text class="tm" x="195" y="80.5" text-anchor="middle" dominant-baseline="middle">99</text>
<rect class="b" x="230" y="62" width="70" height="36"/>
<text class="tm" x="265" y="80.5" text-anchor="middle" dominant-baseline="middle">13</text>
<text class="ts" x="55" y="112" text-anchor="middle" dominant-baseline="middle">base[0]</text>
<text class="ts" x="125" y="112" text-anchor="middle" dominant-baseline="middle">base[1]</text>
<text class="ts" x="195" y="112" text-anchor="middle" dominant-baseline="middle">base[2]</text>
<text class="ts" x="265" y="112" text-anchor="middle" dominant-baseline="middle">base[3]</text>
<text class="ta" x="20" y="140" dominant-baseline="middle">base[2] 从 12 变成 99</text>
<text class="tb" x="400" y="22" dominant-baseline="middle">b := base[:2:2]，cap 2</text>
<text class="ts" x="400" y="46" dominant-baseline="middle">append(b, 77)：没空位，换新数组</text>
<rect class="b" x="400" y="62" width="70" height="36"/>
<text class="tm" x="435" y="80.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b" x="470" y="62" width="70" height="36"/>
<text class="tm" x="505" y="80.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b" x="540" y="62" width="70" height="36"/>
<text class="tm" x="575" y="80.5" text-anchor="middle" dominant-baseline="middle">12</text>
<rect class="b" x="610" y="62" width="70" height="36"/>
<text class="tm" x="645" y="80.5" text-anchor="middle" dominant-baseline="middle">13</text>
<text class="ts" x="690" y="80" dominant-baseline="middle">base</text>
<line class="l" x1="435" y1="98" x2="435" y2="138" marker-end="url(#arr)"/>
<line class="l" x1="505" y1="98" x2="505" y2="138" marker-end="url(#arr)"/>
<text class="ts" x="520" y="118" dominant-baseline="middle">复制 2 个元素</text>
<rect class="b2" x="400" y="138" width="70" height="36"/>
<text class="tm" x="435" y="156.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b2" x="470" y="138" width="70" height="36"/>
<text class="tm" x="505" y="156.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b3" x="540" y="138" width="70" height="36"/>
<text class="tm" x="575" y="156.5" text-anchor="middle" dominant-baseline="middle">77</text>
<rect class="b2" x="610" y="138" width="70" height="36"/>
<text class="ts" x="690" y="156" dominant-baseline="middle">b</text>
<text class="ta" x="400" y="194" dominant-baseline="middle">以后互不影响</text>
</svg>
<figcaption>图 2：左边有空位，99 盖掉了 base 的 12；右边容量被限制成 2，只能搬到新数组，base 不受影响</figcaption>
</figure>

所以规矩是：**把一个切片的一段交给别人，而对方可能会 `append`，就用三下标或者复制一份**。

切片当参数传时，拷贝的是那三个字段。函数里改元素，外面看得到；函数里 `append`，外面的 `len` 不会变：

```go
func fill(s []int) {
	s[0] = 1         // 改的是共用的数组
	s = append(s, 2) // 只改了函数里的 s
}

func main() {
	s := make([]int, 1, 4)
	fill(s)
	fmt.Println(s, s[:2]) // 2 其实写进了数组，只是 s 的 len 还是 1
}
```

```output
[1] [1 2]
```

需要在函数里追加，就把新切片返回：`s = fill(s)`，标准库的 `append`、`slices.Insert` 都是这个套路。

## 三、扩容规则

空位不够时，运行时申请新数组、复制旧数据。新容量由 `runtime/slice.go` 的 `nextslicecap` 决定：

1. 需要的长度超过旧容量的两倍：直接用需要的长度。
2. 旧容量小于 256：翻倍。
3. 否则反复执行 `新容量 += (新容量 + 3×256) / 4`，直到够用。旧容量刚过 256 时约是 2 倍，越大越接近 1.25 倍。

算出来的还不是最终值。内存分配器只有固定的几十种规格（8、16、24、32、48、64……32768 字节），超过规格的按 8 KB 的页取整。申请多少就**向上取整到最近的规格**，多出来的部分也算进容量。

```go
var history []int // 包级变量，数组一定在堆上

func main() {
	last := -1
	for i := range 5000 {
		history = append(history, i)
		if cap(history) != last {
			last = cap(history)
			fmt.Print(last, " ")
		}
	}
	fmt.Println()
}
```

```output
1 2 4 8 16 32 64 128 256 512 848 1280 1792 2560 3408 5120 
```

> [!NOTE] 你跑出来开头可能是 4 8 16
> 如果切片是局部变量，而且没有逃逸到堆上，编译器会先给它一块 32 字节的栈内存，正好放 4 个 `int`，于是跳过了 1 和 2。Go 1.25.1 实测如此。扩容细节不在语言规范里，**不要写依赖具体容量的代码**。

知道大概要放多少，就提前给容量。往切片里追加 1 万个 16 字节的结构体，实测如下（Go 1.25.1、Windows、28 逻辑核，多次运行取最快的一次）：

| 写法 | 耗时 | 分配次数 | 分配总量 |
| --- | --- | --- | --- |
| `var s []R` 再 append | 约 83 µs | 19 | 685 KB |
| `make([]R, 0, 10000)` 再 append | 约 22 µs | 1 | 164 KB |

注意是 `make([]R, 0, n)`。写成 `make([]R, n)` 再 `append`，前面会多出 n 个零值。

## 四、nil 切片与空切片

`var s []int` 是 nil 切片，指针为空；`[]int{}` 是空切片，指针不为空。两者 `len` 都是 0，都能 `range`、能 `append`，平时不用区分。**转 JSON 时有区别**：

```go
var a []int
b := []int{}
fmt.Println(a == nil, b == nil, len(a), len(b))

out, _ := json.Marshal(map[string][]int{"a": a, "b": b})
fmt.Println(string(out))
fmt.Println(append(a, 1))
```

```output
true false 0 0
{"a":null,"b":[]}
[1]
```

前端拿到 `null` 再调 `.length` 就会报错。对外的接口要返回 `[]`，初始化成 `[]int{}` 即可。内部代码判断「有没有数据」一律用 `len(s) == 0`，不要用 `s == nil`。

## 五、slices 包：别再手写循环

1.21 起标准库有 `slices` 包，泛型实现，任何元素类型都能用：

```go
ids := []string{"M3", "M1", "M2", "M5"}
bak := slices.Clone(ids) // 独立的一份
slices.Sort(ids)         // 原地排序
pos, ok := slices.BinarySearch(ids, "M2")
fmt.Println(ids, bak, pos, ok)

ids = slices.Delete(ids, 0, 2) // 删掉下标 0、1
fmt.Println(ids, len(ids), cap(ids), slices.Contains(ids, "M1"))
fmt.Printf("%q\n", ids[:4])
```

```output
[M1 M2 M3 M5] [M3 M1 M2 M5] 1 true
[M3 M5] 2 4 false
["M3" "M5" "" ""]
```

`Delete` 是把后面的元素往前挪，复杂度 O(n)，用的还是原数组。从 1.22 起，空出来的尾部会清成零值，免得旧指针挡住垃圾回收，上面最后一行的两个空串就是这么来的。

| 需求 | 用什么 | 注意 |
| --- | --- | --- |
| 排序 | `slices.Sort`、`slices.SortFunc` | 要保持相等元素的顺序，用 `SortStableFunc` |
| 查找 | `slices.Contains`、`slices.Index` | 逐个比，O(n)；查得多就换 [map](#/core/map) |
| 有序查找 | `slices.BinarySearch` | 必须先排好序，否则结果没有意义 |
| 复制 | `slices.Clone` | 浅拷贝，元素是指针时仍指向同一个对象 |
| 比较 | `slices.Equal` | 切片之间不能用 `==`，只能和 `nil` 比 |

## 例子：把容量序列一步步算出来

`int` 占 8 字节。上面的输出从 512 开始不再翻倍，照三步推：先套公式，再换成字节，最后取整到规格（规格表在 `internal/runtime/gc/sizeclasses.go`）。

| 旧容量 | 公式结果 | 需要字节 | 取整到 | 新容量 | 实际倍数 |
| --- | --- | --- | --- | --- | --- |
| 128 | 不到 256，翻倍 = 256 | 2048 | 2048 | **256** | 2.00 |
| 256 | 256 + (256+768)/4 = 512 | 4096 | 4096 | **512** | 2.00 |
| 512 | 512 + (512+768)/4 = 832 | 6656 | 6784 | **848** | 1.66 |
| 848 | 848 + (848+768)/4 = 1252 | 10016 | 10240 | **1280** | 1.51 |
| 1280 | 1280 + (1280+768)/4 = 1792 | 14336 | 14336 | **1792** | 1.40 |
| 1792 | 1792 + (1792+768)/4 = 2432 | 19456 | 20480 | **2560** | 1.43 |
| 2560 | 2560 + (2560+768)/4 = 3392 | 27136 | 27264 | **3408** | 1.33 |
| 3408 | 3408 + (3408+768)/4 = 4452 | 35616 | 40960（5 页） | **5120** | 1.50 |

每一行都和输出对得上。最后一行超过 32 KB，不走规格表，按 8 KB 的页取整，所以倍数又高了一点。

再算一个一次追加多个的：`append([]int{1, 2, 3}, 4, 5, 6, 7)` 需要 7 个，超过 3 的两倍，用 7；7 × 8 = 56 字节，取整到 64 字节，容量是 **8**。

作为对照，Java 的 `ArrayList` 每次扩成 1.5 倍，不做规格取整。

## 深化：小切片拖住大数组

垃圾回收看的是整个数组：只要有一个切片还指着其中一格，**整个数组都不能释放**。采集程序常见的写法是读一大帧、只留开头几个字节：

```go
func heapMB() uint64 {
	runtime.GC()
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	return m.HeapAlloc >> 20
}

func collect(keep func(frame []byte) []byte) uint64 {
	var heads [][]byte
	for range 64 {
		frame := make([]byte, 1<<20) // 一帧 1 MB
		heads = append(heads, keep(frame))
	}
	used := heapMB()
	runtime.KeepAlive(heads)
	return used
}

func main() {
	cut := func(f []byte) []byte { return f[:8] }
	clone := func(f []byte) []byte { return slices.Clone(f[:8]) }
	fmt.Println("直接切片：", collect(cut), "MB")
	fmt.Println("复制一份：", collect(clone), "MB")
}
```

```output
直接切片： 64 MB
复制一份： 0 MB
```

<figure class="fig">
<svg viewBox="0 0 760 150" class="dg" role="img" aria-label="图 3：上面只留 8 字节的视图，却让 1 MB 的数组一直活着；下面复制出 8 字节，大数组随即可以回收">
<rect class="b1" x="20" y="26" width="120" height="34"/>
<text class="ts" x="80" y="43.5" text-anchor="middle" dominant-baseline="middle">heads[0] 切片</text>
<line class="l" x1="140" y1="43" x2="190" y2="43" marker-end="url(#arr)"/>
<rect class="b2" x="190" y="26" width="90" height="34"/>
<text class="tm" x="235" y="43.5" text-anchor="middle" dominant-baseline="middle">前 8 字节</text>
<rect class="b4" x="280" y="26" width="440" height="34"/>
<text class="ts" x="500" y="43.5" text-anchor="middle" dominant-baseline="middle">其余 1048568 字节：没人用，也回收不了</text>
<rect class="b1" x="20" y="94" width="120" height="34"/>
<text class="ts" x="80" y="111.5" text-anchor="middle" dominant-baseline="middle">heads[0] 克隆</text>
<line class="l" x1="140" y1="111" x2="190" y2="111" marker-end="url(#arr)"/>
<rect class="b2" x="190" y="94" width="90" height="34"/>
<text class="tm" x="235" y="111.5" text-anchor="middle" dominant-baseline="middle">新的 8 字节</text>
<rect class="bg" x="340" y="94" width="380" height="34" rx="10"/>
<text class="ts" x="530" y="111.5" text-anchor="middle" dominant-baseline="middle">原来的 1 MB 数组：没人引用，可以回收</text>
</svg>
<figcaption>图 3：上面只留 8 字节的视图，却让 1 MB 的数组一直活着；下面复制出 8 字节，大数组随即可以回收</figcaption>
</figure>

64 帧一共只需要 512 字节，直接切片却占着 64 MB。所以：**从大块数据里取一小段并且要长期保存，就 `slices.Clone`**；只在函数里临时用一下，直接切片更省。字符串的子串有同样的问题，用 `strings.Clone`，见[字符串](#/core/string)。

## 常见坑

- **忘了接 `append` 的返回值**：直接写 `append(s, x)` 编译不过；写成 `t := append(s, x)` 又继续用 `s`，才是查不出来的那种。
- **两次从同一个切片 append**：`a := append(s, 1); b := append(s, 2)`，如果 `s` 还有空位，两次写的是同一格，`a` 的末尾也变成 2。
- **`copy` 到空切片**：`copy(dst, src)` 只复制两者较短的长度，`dst` 是 nil 时一个也不复制。用 `slices.Clone`。
- **复用缓冲区还把切片存起来**：循环里反复读进同一个 `buf`，再把 `buf[:n]` 放进列表，最后列表里全是最后一次的内容。存之前先复制。
- **边遍历边删除**：`for i := range s` 的次数在开始时就定了，中途删除会越界或漏掉元素。用 `slices.DeleteFunc`。

## 自测题

> [!QUESTION] `s := make([]int, 3, 10)`，`t := s[1:2]`，`len(t)` 和 `cap(t)` 是多少？
> 长度 1，容量 9。长度是 2 - 1；容量从下标 1 算到底层数组末尾，10 - 1 = 9。

> [!QUESTION] `s := []int{1, 2, 3}`，执行 `t := append(s, 4)` 后改 `t[0] = 9`，`s[0]` 是多少？
> 还是 1。字面量切片的长度和容量都是 3，追加时没有空位，`t` 用的是新数组，和 `s` 已经分开。

> [!QUESTION] 容量 1280 的 `[]int` 满了再追加一个，新容量怎么算出 1792？
> 1280 不小于 256，套公式：1280 + (1280 + 768) / 4 = 1792。换成字节是 14336，正好是一个分配规格，不用再取整。

> [!QUESTION] 接口返回的列表没有数据时，前端收到的是 `null`，怎么改？
> 切片没有初始化，是 nil，`encoding/json` 会输出 `null`。声明时写成 `list := []Item{}` 或 `make([]Item, 0)`，就会输出 `[]`。

> [!QUESTION] 从 1 MB 的报文里取 8 字节的表号存进缓存，为什么内存一直涨？
> 直接切片让缓存里的 8 字节引用着整个 1 MB 数组，GC 无法只回收一部分。存之前用 `slices.Clone` 复制出来，大数组就能释放。
