---
level: 进阶
tags: [map, comma-ok, 遍历顺序, 并发写, Swiss Table]
summary: map 的零值、判断存在、随机遍历和并发崩溃怎么应对，再看 1.24 起的 Swiss Table 怎么查找和扩容。
---

# map：用法、遍历与内部结构

> [!ABSTRACT] 一句话版本
> - 查不到时返回**零值**，不报错；要区分「没有」和「值就是 0」，用 `v, ok := m[k]`。
> - 遍历顺序是故意打乱的；并发读写会让**整个进程直接退出**，`recover` 拦不住。
> - 1.24 起内部是 Swiss Table：8 个槽一组，靠 1 字节的哈希片段一次筛完一组。

## 一、基本用法：零值很好用

```go
kwh := map[string]float64{"M1": 12.5, "M2": 0}

fmt.Println(kwh["M2"], kwh["M9"]) // 都是 0，分不清
v, ok := kwh["M9"]
fmt.Println(v, ok)

kwh["M3"] += 7.5 // 没有就从 0 开始加，不用先判断
delete(kwh, "M1")
delete(kwh, "M9") // 删不存在的也没事
fmt.Println(len(kwh), kwh)
```

```output
0 0
0 false
2 map[M2:0 M3:7.5]
```

`v, ok := m[k]` 这种写法叫 **comma-ok**，等于把 `containsKey` 和 `get` 合成一次查找。零值还让分组和计数变得很短：

```go
type Reading struct {
	Site string
	Kwh  float64
}

func main() {
	rows := []Reading{{"东区", 10}, {"西区", 4}, {"东区", 6}}
	group := map[string][]Reading{}
	seen := map[string]struct{}{} // 当 Set 用，值不占空间
	for _, r := range rows {
		group[r.Site] = append(group[r.Site], r) // nil 切片可以直接 append
		seen[r.Site] = struct{}{}
	}
	fmt.Println(len(group["东区"]), len(group["西区"]), len(seen))
}
```

```output
2 1 2
```

**只声明不初始化的 map 是 nil**：可以读、可以 `len`、可以遍历，但写入会 panic。

```go
// 运行时出错
var limits map[string]int
fmt.Println(limits["M1"], len(limits))
limits["M1"] = 80
```

```output
0 0
panic: assignment to entry in nil map
...
```

结构体里的 map 字段最容易踩到：`Cache{}` 里的 map 是 nil，要在构造函数里 `make`。

## 二、什么能当 key，值为什么不能直接改

key 必须能用 `==` 比较：数字、字符串、布尔、指针、数组，以及**所有字段都可比较的结构体**。切片、map、函数不行。Java 里要重写 `equals` 和 `hashCode` 的复合 key，Go 直接用结构体：

```go
type Point struct {
	Meter string
	Hour  int
}

func main() {
	load := map[Point]float64{}
	load[Point{"M1", 8}] = 3.2
	load[Point{"M1", 9}] = 4.1
	fmt.Println(load[Point{"M1", 8}])
}
```

```output
3.2
```

比拼字符串 `"M1#8"` 省事，也没有分隔符冲突的问题。key 存进去时已经拷贝了一份，后面改原变量不会影响 map，所以没有 Java 里「key 改了就找不到」的麻烦（指针当 key 时比的是地址）。

值这一侧有个限制：**map 里的元素不能取地址**，也不能直接改它的字段。

```go
// 编译失败
type Meter struct {
	ID  string
	Kwh float64
}
meters := map[string]Meter{"M1": {"M1", 10}}
meters["M1"].Kwh = 20
p := &meters["M1"]
fmt.Println(p)
```

```output
cannot assign to struct field meters["M1"].Kwh in map
invalid operation: cannot take address of meters["M1"] (map index expression of struct type Meter)
```

原因是扩容时元素会搬家，如果允许拿地址，搬完之后地址就指向旧位置了。两种改法：

```go
type Meter struct {
	ID  string
	Kwh float64
}

func main() {
	byValue := map[string]Meter{"M1": {"M1", 10}}
	m := byValue["M1"] // 取出来是一份拷贝
	m.Kwh = 20
	byValue["M1"] = m // 写回去

	byPtr := map[string]*Meter{"M1": {"M1", 10}}
	byPtr["M1"].Kwh = 20 // 改的是指针指向的对象
	fmt.Println(byValue["M1"].Kwh, byPtr["M1"].Kwh)
}
```

```output
20 20
```

小结构体、很少改，用值；要频繁改字段，用指针，代价是每个对象单独分配一次。

## 三、遍历顺序：随机是故意的

每次 `range`，运行时都会取随机数当起点，防止有人依赖顺序。要稳定输出，就先把 key 排好序：

```go
fee := map[string]int{"M3": 30, "M1": 10, "M2": 20}

orders := map[string]bool{}
for range 1000 {
	s := ""
	for k := range fee {
		s += k
	}
	orders[s] = true
}
fmt.Println("出现过不止一种顺序：", len(orders) > 1)

for _, k := range slices.Sorted(maps.Keys(fee)) {
	fmt.Print(k, "=", fee[k], " ")
}
fmt.Println()
fmt.Println(fee) // fmt 打印时会自己按 key 排序
```

```output
出现过不止一种顺序： true
M1=10 M2=20 M3=30 
map[M1:10 M2:20 M3:30]
```

`maps.Keys` 从 1.23 起返回迭代器，配合 `slices.Sorted` 一行搞定。`fmt` 和 `encoding/json` 输出 map 时都会排序，所以**打印出来有序，不代表遍历有序**。

遍历时删除当前 key 是安全的；遍历时新增，新 key 这一轮可能出现也可能不出现，不要依赖。

## 四、并发读写：直接退出进程

普通 map 没有锁。两个 goroutine 同时写，运行时会尽量检测出来，而且用的不是 panic：

```go
// 运行时出错
func main() {
	m := map[int]int{}
	for range 2 {
		go func() {
			defer func() { fmt.Println("拦住了：", recover()) }()
			for i := 0; ; i++ {
				m[i%100] = i
			}
		}()
	}
	time.Sleep(5 * time.Second)
}
```

```output
fatal error: concurrent map writes
...
```

写了 `recover` 也没有用，「拦住了」没有打印出来。源码里它走的是 `fatal`，打印堆栈后直接退出，因为 map 的内部状态可能已经坏了，继续跑更危险。同时读和写报的是 `concurrent map read and map write`。

Java 的 `HashMap` 并发写不会崩，但会悄悄丢数据。Go 选了更显眼的方式。注意检测只是**尽力而为**：没崩不代表没问题，要靠 `go test -race` 查。

多个 goroutine 只读、没人写，是安全的。要边读边写，用 `sync.RWMutex` 包一层，或者用 `sync.Map`，怎么选见[锁与竞态检测](#/conc/sync)。

## 五、内部结构：Swiss Table

1.24 起，内置 map 换成了 Swiss Table 实现。下面的常量来自 1.25 源码 `internal/runtime/maps`：

- **组**：8 个槽放在一起，每个槽存一对 key 和 value。组前面有 8 字节的**控制字**，一个槽对应一个字节。
- **控制字节**：`0x80` 表示空，`0xFE` 表示已删除；最高位是 0 表示有数据，低 7 位存哈希的一段。
- **哈希拆两段**：低 7 位叫 **H2**，写进控制字节；高 57 位叫 **H1**，决定从哪一组开始找。
- **表**：若干个组，槽数是 2 的幂，最多 1024 槽。装到 7/8 就要扩容。
- **目录**：表的数组，用哈希最高的几位选表。
- 不超过 8 个元素时，只有一个组，没有表和目录。

<figure class="fig">
<svg viewBox="0 0 760 306" class="dg" role="img" aria-label="图 1：一个 1000 项的 map 有两张表；哈希最高位选表，中间选组，低 7 位和 8 个控制字节一次比完">
<text class="tb" x="20" y="20" dominant-baseline="middle">hash = 0x9A3C51D70B624F15</text>
<rect class="b3" x="20" y="36" width="110" height="36"/>
<text class="ts" x="75" y="54.5" text-anchor="middle" dominant-baseline="middle">最高 1 位 = 1</text>
<rect class="b" x="130" y="36" width="290" height="36"/>
<text class="ts" x="275" y="54.5" text-anchor="middle" dominant-baseline="middle">其余位（这一步没用到）</text>
<rect class="b1" x="420" y="36" width="160" height="36"/>
<text class="ts" x="500" y="54.5" text-anchor="middle" dominant-baseline="middle">第 7～13 位 = 30</text>
<rect class="b2" x="580" y="36" width="160" height="36"/>
<text class="ts" x="660" y="54.5" text-anchor="middle" dominant-baseline="middle">低 7 位 = 21（0x15）</text>
<line class="l" x1="75" y1="72" x2="75" y2="100"/>
<line class="l" x1="75" y1="100" x2="110" y2="100"/>
<line class="l" x1="110" y1="100" x2="110" y2="130" marker-end="url(#arr)"/>
<rect class="b" x="20" y="130" width="60" height="34"/>
<text class="tm" x="50" y="147.5" text-anchor="middle" dominant-baseline="middle">表 0</text>
<rect class="b3" x="80" y="130" width="60" height="34"/>
<text class="tm" x="110" y="147.5" text-anchor="middle" dominant-baseline="middle">表 1</text>
<line class="l" x1="140" y1="147" x2="230" y2="147" marker-end="url(#arr)"/>
<rect class="b" x="230" y="130" width="56" height="34"/>
<text class="tm" x="258" y="147.5" text-anchor="middle" dominant-baseline="middle">组 29</text>
<rect class="b1" x="286" y="130" width="56" height="34"/>
<text class="tm" x="314" y="147.5" text-anchor="middle" dominant-baseline="middle">组 30</text>
<rect class="b" x="342" y="130" width="56" height="34"/>
<text class="tm" x="370" y="147.5" text-anchor="middle" dominant-baseline="middle">组 31</text>
<text class="ts" x="410" y="147" dominant-baseline="middle">共 128 组</text>
<line class="l" x1="500" y1="72" x2="500" y2="100"/>
<line class="l" x1="500" y1="100" x2="314" y2="100"/>
<line class="l" x1="314" y1="100" x2="314" y2="130" marker-end="url(#arr)"/>
<line class="l" x1="314" y1="164" x2="314" y2="186"/>
<line class="l" x1="314" y1="186" x2="110" y2="186"/>
<line class="l" x1="110" y1="186" x2="110" y2="222"/>
<line class="l" x1="110" y1="222" x2="130" y2="222" marker-end="url(#arr)"/>
<line class="l" x1="660" y1="72" x2="660" y2="206" marker-end="url(#arr)"/>
<text class="ts" x="650" y="186" text-anchor="end" dominant-baseline="middle">同时比 8 个控制字节</text>
<text class="tb" x="20" y="222" dominant-baseline="middle">控制字</text>
<rect class="b" x="130" y="206" width="70" height="32"/>
<text class="tm" x="165" y="222.5" text-anchor="middle" dominant-baseline="middle">2A</text>
<rect class="b2" x="200" y="206" width="70" height="32"/>
<text class="tm" x="235" y="222.5" text-anchor="middle" dominant-baseline="middle">15</text>
<rect class="b" x="270" y="206" width="70" height="32"/>
<text class="tm" x="305" y="222.5" text-anchor="middle" dominant-baseline="middle">63</text>
<rect class="b2" x="340" y="206" width="70" height="32"/>
<text class="tm" x="375" y="222.5" text-anchor="middle" dominant-baseline="middle">15</text>
<rect class="b" x="410" y="206" width="70" height="32"/>
<text class="tm" x="445" y="222.5" text-anchor="middle" dominant-baseline="middle">07</text>
<rect class="b" x="480" y="206" width="70" height="32"/>
<text class="tm" x="515" y="222.5" text-anchor="middle" dominant-baseline="middle">80</text>
<rect class="b" x="550" y="206" width="70" height="32"/>
<text class="tm" x="585" y="222.5" text-anchor="middle" dominant-baseline="middle">80</text>
<rect class="b" x="620" y="206" width="70" height="32"/>
<text class="tm" x="655" y="222.5" text-anchor="middle" dominant-baseline="middle">80</text>
<text class="tb" x="20" y="254" dominant-baseline="middle">8 个槽</text>
<rect class="b" x="130" y="238" width="70" height="32"/>
<text class="tm" x="165" y="254.5" text-anchor="middle" dominant-baseline="middle">M12</text>
<rect class="b" x="200" y="238" width="70" height="32"/>
<text class="tm" x="235" y="254.5" text-anchor="middle" dominant-baseline="middle">M31</text>
<rect class="b" x="270" y="238" width="70" height="32"/>
<text class="tm" x="305" y="254.5" text-anchor="middle" dominant-baseline="middle">M90</text>
<rect class="b2" x="340" y="238" width="70" height="32"/>
<text class="tm" x="375" y="254.5" text-anchor="middle" dominant-baseline="middle">M7</text>
<rect class="b" x="410" y="238" width="70" height="32"/>
<text class="tm" x="445" y="254.5" text-anchor="middle" dominant-baseline="middle">M5</text>
<rect class="b" x="480" y="238" width="70" height="32"/>
<rect class="b" x="550" y="238" width="70" height="32"/>
<rect class="b" x="620" y="238" width="70" height="32"/>
<text class="ts" x="165" y="284" text-anchor="middle" dominant-baseline="middle">槽 0</text>
<text class="ts" x="235" y="284" text-anchor="middle" dominant-baseline="middle">槽 1</text>
<text class="ts" x="305" y="284" text-anchor="middle" dominant-baseline="middle">槽 2</text>
<text class="ts" x="375" y="284" text-anchor="middle" dominant-baseline="middle">槽 3</text>
<text class="ts" x="445" y="284" text-anchor="middle" dominant-baseline="middle">槽 4</text>
<text class="ts" x="515" y="284" text-anchor="middle" dominant-baseline="middle">槽 5</text>
<text class="ts" x="585" y="284" text-anchor="middle" dominant-baseline="middle">槽 6</text>
<text class="ts" x="655" y="284" text-anchor="middle" dominant-baseline="middle">槽 7</text>
</svg>
<figcaption>图 1：一个 1000 项的 map 有两张表；哈希最高位选表，中间选组，低 7 位和 8 个控制字节一次比完</figcaption>
</figure>

和 `HashMap` 对照：

| 点 | Java `HashMap` | Go `map`（1.24 起） |
| --- | --- | --- |
| 冲突怎么放 | 链表，过长转红黑树 | 放进同组或后面组的空槽（开放寻址） |
| 何时扩容 | 元素数超过容量的 0.75 | 单张表装到 7/8 |
| 怎么扩容 | 整个数组翻倍，一次搬完 | 一次只动一张表，最多搬 1024 个槽 |
| 内存布局 | 每项一个 `Node` 对象，靠引用串起来 | key 和 value 直接放在槽里（各不超过 128 字节时） |
| `null` key | 允许一个 | 没有这个概念，`""` 是普通 key |
| 有序的版本 | `LinkedHashMap`、`TreeMap` | 没有内置；要插入顺序就另用切片存 key |

## 例子：手工查一次 key

照图 1 的数据查 `M7`，假设它的哈希是 `0x9A3C51D70B624F15`（真实哈希带随机种子，每个 map 都不同）。map 里有 1000 项，目录有 2 项，每张表 1024 ÷ 8 = 128 组。

```go
const lsb, msb = 0x0101010101010101, 0x8080808080808080

// matchH2 是运行时源码里的通用算法：找出等于 h2 的控制字节。
func matchH2(ctrl, h2 uint64) uint64 {
	v := ctrl ^ lsb*h2
	return (v - lsb) &^ v & msb
}

func main() {
	hash := uint64(0x9A3C51D70B624F15)
	h1, h2 := hash>>7, hash&0x7F
	fmt.Println("表", hash>>63, "组", h1%128, "H2", h2)

	ctrl := uint64(0x808080_07_15_63_15_2A) // 槽 0 在最低字节
	found := matchH2(ctrl, h2)
	for i := range 8 {
		if found>>(8*i)&0x80 != 0 {
			fmt.Println("候选槽", i)
		}
	}
}
```

```output
表 1 组 30 H2 21
候选槽 1
候选槽 3
```

| 步骤 | 计算 | 结果 |
| --- | --- | --- |
| ① 选表 | 最高 1 位，`0x9A` = `1001 1010` | 表 1 |
| ② 选组 | H1 对 128 取余，也就是第 7～13 位 `0011110` | 组 30 |
| ③ 取 H2 | 最低字节 `0x15`，去掉最高位 | 21 |
| ④ 筛控制字 | `2A 15 63 15 07 80 80 80` 里找 `15` | 槽 1、槽 3 |
| ⑤ 比 key | 槽 1 是 `M31`，不等；槽 3 是 `M7`，相等 | 找到 |

第 ④ 步几条位运算就筛掉 6 个槽，amd64 上用的是 SIMD 指令。H2 只有 7 位，碰巧相同的概率是 1/128，所以必须再比一次 key。

如果第 ⑤ 步都不相等，就看这一组有没有空槽。组 30 有 3 个空槽，说明 key 不存在，直接返回零值；没有空槽才去下一组继续找。

## 深化：扩容时一次搬多少

从空 map 开始逐个插入，容量变化可以推出来：不超过 8 个元素用一个组；超过后换成 16 槽的表，装到 7/8 再翻倍。

| 槽数 | 最多装 | 第几个元素触发下一次扩容 |
| --- | --- | --- |
| 8（单组，可装满） | 8 | 9 |
| 16 | 14 | 15 |
| 32 | 28 | 29 |
| 64 | 56 | 57 |
| 128 / 256 / 512 | 112 / 224 / 448 | 113 / 225 / 449 |
| 1024 | 896 | 897：**拆成两张表** |

我在本机逐个插入 `map[int]int` 并记录每次的分配量，大块分配正好出现在第 9、15、29、57、113、225、449、897 个。

到 1024 槽就不再翻倍，而是把一张表拆成两张，用哈希再多看一位来区分。目录跟着变长，**没满的表不用动**，只是有两个目录项同时指向它：

<figure class="fig">
<svg viewBox="0 0 760 214" class="dg" role="img" aria-label="图 2：表 A 满了就拆成 A1、A2，目录从 2 项变 4 项；表 B 原封不动，被两个目录项共用">
<text class="tb" x="20" y="20" dominant-baseline="middle">拆分前：看最高 1 位</text>
<rect class="b" x="20" y="56" width="60" height="40"/>
<text class="tm" x="50" y="76.5" text-anchor="middle" dominant-baseline="middle">0</text>
<rect class="b" x="20" y="96" width="60" height="40"/>
<text class="tm" x="50" y="116.5" text-anchor="middle" dominant-baseline="middle">1</text>
<rect class="b4" x="170" y="44" width="140" height="46" rx="8"/>
<text class="tb" x="240" y="58" text-anchor="middle" dominant-baseline="middle">表 A</text>
<text class="ts" x="240" y="78" text-anchor="middle" dominant-baseline="middle">896 个，满了</text>
<rect class="b" x="170" y="116" width="140" height="46" rx="8"/>
<text class="tb" x="240" y="130" text-anchor="middle" dominant-baseline="middle">表 B</text>
<text class="ts" x="240" y="150" text-anchor="middle" dominant-baseline="middle">700 个</text>
<line class="l" x1="80" y1="76" x2="170" y2="67" marker-end="url(#arr)"/>
<line class="l" x1="80" y1="116" x2="170" y2="139" marker-end="url(#arr)"/>
<text class="tb" x="400" y="20" dominant-baseline="middle">拆分后：看最高 2 位</text>
<rect class="b" x="400" y="48" width="60" height="36"/>
<text class="tm" x="430" y="66.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b" x="400" y="84" width="60" height="36"/>
<text class="tm" x="430" y="102.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b" x="400" y="120" width="60" height="36"/>
<text class="tm" x="430" y="138.5" text-anchor="middle" dominant-baseline="middle">10</text>
<rect class="b" x="400" y="156" width="60" height="36"/>
<text class="tm" x="430" y="174.5" text-anchor="middle" dominant-baseline="middle">11</text>
<rect class="b2" x="570" y="36" width="160" height="46" rx="8"/>
<text class="tb" x="650" y="50" text-anchor="middle" dominant-baseline="middle">表 A1</text>
<text class="ts" x="650" y="70" text-anchor="middle" dominant-baseline="middle">约一半</text>
<rect class="b2" x="570" y="92" width="160" height="46" rx="8"/>
<text class="tb" x="650" y="106" text-anchor="middle" dominant-baseline="middle">表 A2</text>
<text class="ts" x="650" y="126" text-anchor="middle" dominant-baseline="middle">约一半</text>
<rect class="b" x="570" y="150" width="160" height="46" rx="8"/>
<text class="tb" x="650" y="164" text-anchor="middle" dominant-baseline="middle">表 B</text>
<text class="ts" x="650" y="184" text-anchor="middle" dominant-baseline="middle">700 个，没搬</text>
<line class="l" x1="460" y1="66" x2="570" y2="59" marker-end="url(#arr)"/>
<line class="l" x1="460" y1="102" x2="570" y2="115" marker-end="url(#arr)"/>
<line class="l" x1="460" y1="138" x2="570" y2="164" marker-end="url(#arr)"/>
<line class="l" x1="460" y1="174" x2="570" y2="180" marker-end="url(#arr)"/>
</svg>
<figcaption>图 2：表 A 满了就拆成 A1、A2，目录从 2 项变 4 项；表 B 原封不动，被两个目录项共用</figcaption>
</figure>

这种做法叫**可扩展哈希**。好处是 map 再大，单次插入最多搬一张表，不会出现几百万项一起搬的长停顿。Java 的 `HashMap` 扩容时，那一次 `put` 要把所有元素搬完。

知道大概数量就写 `make(map[int]int, n)`，能省掉中间这些搬运。实测（Go 1.25.1、Windows、28 逻辑核，多次运行取最快的一次）：

| 插入数量 | 不预分配 | 预分配 | 分配总量 |
| --- | --- | --- | --- |
| 1 万 | 约 370 µs，81 次分配 | 约 140 µs，34 次分配 | 592 KB → 296 KB |
| 100 万 | 约 59 ms，约 8200 次分配 | 约 46 ms，约 4100 次分配 | 75.5 MB → 37.8 MB |

分配总量稳定减半。几十个元素的 map 不值得为此多写代码。

## 常见坑

- **删光了内存也不降**：`delete` 和 `clear` 只清空槽，不缩小表。实测 100 万项的 `map[int]int` 占 36 MB，全删后还是 36 MB。大起大落的缓存要定期换一个新 map。
- **用 `v == 0` 判断不存在**：读数本来就可能是 0。用 `ok`。
- **接口类型当 key**：`map[any]int` 能编译，放进一个切片当 key 时才会 panic：`hash of unhashable type`。
- **`NaN` 当 key**：`NaN != NaN`，存进去就再也查不出来，也删不掉，只能 `clear`。不要用浮点数当 key。
- **把 map 当参数传，以为是拷贝**：传过去的是同一个 map，函数里改了外面也变。要独立一份用 `maps.Clone`，它是浅拷贝。

## 自测题

> [!QUESTION] `var m map[string]int` 之后，`m["a"]`、`len(m)`、`m["a"]++` 哪个会出错？
> 只有 `m["a"]++`。它包含写入，对 nil map 写会 panic；读取返回 0，`len` 返回 0。

> [!QUESTION] 为什么 `m["M1"].Kwh = 20` 编译不过，`m["M1"].Kwh` 却能读？
> 读取时用的是一份拷贝。赋值需要元素的地址，而 map 元素会在扩容时搬家，所以语言规定它不可取地址。取出来改完再写回去，或者把值类型换成指针。

> [!QUESTION] HTTP 处理函数里写了统一的 `recover` 中间件，全局 map 并发写时服务还是挂了，为什么？
> 并发写触发的是 `fatal error`，不是 panic，`recover` 捕获不到，整个进程退出。只能从根上解决：加锁或换 `sync.Map`。

> [!QUESTION] 一个 map 从空开始插到 30 个元素，扩容过几次？
> 三次。第 9 个元素时从单组变成 16 槽，第 15 个时变成 32 槽，第 29 个时变成 64 槽。

> [!QUESTION] 接口返回的 JSON 里 map 的字段顺序一直不变，能不能说明 `range` 也有序？
> 不能。`encoding/json` 输出 map 时会先按 key 排序，`fmt` 打印也一样。直接 `range` 的顺序每次都可能不同。
