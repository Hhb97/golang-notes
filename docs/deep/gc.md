---
level: 深入
tags: [内存分配, 三色标记, 写屏障, GOGC, GOMEMLIMIT]
summary: 从 48 字节的格子讲到三色标记，手算 GOGC 的触发点并跑程序印证，说明容器里 GOMEMLIMIT 怎么设。
---

# 内存分配与垃圾回收

> [!ABSTRACT] 一句话版本
> - 小对象按大小归到 67 种格子里，每个 P 有自己的缓存，分配多数时候不用加锁。
> - GC 和你的代码**同时运行**，只在开头和结尾各停一下。它不分代、不移动对象。
> - `GOGC` 决定堆涨多少触发一次，`GOMEMLIMIT` 给总内存划软上限。容器里两个一起用。

常量和流程对着 Go 1.25.1 源码核对过，属于实现细节，会随版本变化。

## 一、一次分配走了哪几层

编译器先决定放哪里：函数返回后没人再用的，放**栈**上，返回即释放，不归 GC 管；可能被外面用到的才放**堆**上。怎么看、怎么减少，见[指针与值](#/core/pointer)和[性能](#/eng/performance)。

堆分配按大小分三条路：

| 大小 | 怎么分 |
| --- | --- |
| 小于 16 字节且不含指针 | 几个拼进同一个 16 字节的格子（tiny） |
| 到 32 KB 为止（准确说是 32760 字节） | 向上取到最近的规格，从本地缓存拿一格 |
| 超过 32 KB | 直接向堆要整页，每页 8 KB |

规格表一共 68 项，0 号留给大对象，实际能用的是 67 种：8、16、24、32、48、64……32768 字节。

<figure class="fig">
<svg viewBox="0 0 760 216" class="dg" role="img" aria-label="图 1：申请 33 字节，取 48 字节的格子；自己 P 的缓存里有空格就直接拿，后面两层都不用碰">
<rect class="b3" x="20" y="20" width="120" height="44" rx="8"/>
<text class="tb" x="80" y="33" text-anchor="middle" dominant-baseline="middle">申请 33 字节</text>
<text class="ts" x="80" y="53" text-anchor="middle" dominant-baseline="middle">规格 48</text>
<line class="l" x1="140" y1="42" x2="190" y2="42" marker-end="url(#arr)"/>
<rect class="b1" x="190" y="20" width="170" height="44" rx="8"/>
<text class="tb" x="275" y="33" text-anchor="middle" dominant-baseline="middle">P0 的 mcache</text>
<text class="ts" x="275" y="53" text-anchor="middle" dominant-baseline="middle">不加锁</text>
<line class="l" x1="360" y1="42" x2="420" y2="42" marker-end="url(#arr)"/>
<rect class="b2" x="420" y="20" width="130" height="44" rx="8"/>
<text class="tb" x="485" y="33" text-anchor="middle" dominant-baseline="middle">mcentral</text>
<text class="ts" x="485" y="53" text-anchor="middle" dominant-baseline="middle">按规格分开</text>
<line class="l" x1="550" y1="42" x2="610" y2="42" marker-end="url(#arr)"/>
<rect class="b" x="610" y="20" width="130" height="44" rx="8"/>
<text class="tb" x="675" y="33" text-anchor="middle" dominant-baseline="middle">mheap</text>
<text class="ts" x="675" y="53" text-anchor="middle" dominant-baseline="middle">全局，管页</text>
<text class="ts" x="390" y="26" text-anchor="middle" dominant-baseline="middle">用完了</text>
<text class="ts" x="580" y="26" text-anchor="middle" dominant-baseline="middle">也没了</text>
<text class="tb" x="20" y="104" dominant-baseline="middle">规格 48 的一个 span：8192 字节，切成 170 格，尾部剩 32 字节</text>
<rect class="b5" x="20" y="122" width="60" height="36"/>
<text class="tm" x="50" y="140.5" text-anchor="middle" dominant-baseline="middle">用</text>
<rect class="b5" x="80" y="122" width="60" height="36"/>
<text class="tm" x="110" y="140.5" text-anchor="middle" dominant-baseline="middle">用</text>
<rect class="b5" x="140" y="122" width="60" height="36"/>
<text class="tm" x="170" y="140.5" text-anchor="middle" dominant-baseline="middle">用</text>
<rect class="b3" x="200" y="122" width="60" height="36"/>
<text class="tm" x="230" y="140.5" text-anchor="middle" dominant-baseline="middle">新</text>
<rect class="b" x="260" y="122" width="60" height="36"/>
<rect class="b" x="320" y="122" width="60" height="36"/>
<rect class="b" x="380" y="122" width="60" height="36"/>
<rect class="b" x="440" y="122" width="60" height="36"/>
<text class="tm" x="470" y="140.5" text-anchor="middle" dominant-baseline="middle">…</text>
<rect class="b" x="500" y="122" width="60" height="36"/>
<rect class="b" x="560" y="122" width="60" height="36"/>
<text class="ts" x="50" y="172" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="110" y="172" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="ts" x="170" y="172" text-anchor="middle" dominant-baseline="middle">2</text>
<text class="ts" x="230" y="172" text-anchor="middle" dominant-baseline="middle">3</text>
<text class="ts" x="290" y="172" text-anchor="middle" dominant-baseline="middle">4</text>
<text class="ts" x="350" y="172" text-anchor="middle" dominant-baseline="middle">5</text>
<text class="ts" x="410" y="172" text-anchor="middle" dominant-baseline="middle">6</text>
<text class="ts" x="530" y="172" text-anchor="middle" dominant-baseline="middle">168</text>
<text class="ts" x="590" y="172" text-anchor="middle" dominant-baseline="middle">169</text>
<text class="ts" x="636" y="140" dominant-baseline="middle">没写字的是空格</text>
<text class="ts" x="20" y="200" dominant-baseline="middle">33 字节占了 48，浪费 15 字节，换来的是不用找合适的空隙，也不产生零碎的洞</text>
</svg>
<figcaption>图 1：申请 33 字节，取 48 字节的格子；自己 P 的缓存里有空格就直接拿，后面两层都不用碰</figcaption>
</figure>

容量被取整这件事能直接看到：

```go
for _, n := range []int{1, 33, 1025, 32768, 32769} {
	s := append([]byte(nil), make([]byte, n)...)
	fmt.Print(n, "→", cap(s), "  ")
}
```

```output
1→8  33→48  1025→1152  32768→32768  32769→40960  
```

32769 超过了 32 KB，按 8 KB 的页取整，占 5 页，40960 字节。

缓存挂在 P 上而不是线程上，所以线程卡住时缓存能跟着 P 走，见[调度器](#/deep/scheduler)。这和 JVM 的 TLAB 目的一样，都是让多数分配不用抢锁。区别是 TLAB 里只要挪一下指针，Go 要在格子里找下一个空位。

## 二、三色标记

GC 要找出还用得到的对象。从**根**（全局变量、每个 goroutine 的栈）出发，用三种颜色记进度：

- **白**：还没发现。结束时仍是白的就是垃圾。
- **灰**：发现了，但它指向的对象还没看。
- **黑**：自己和它指向的都看过了，不会再看第二遍。

有 7 个对象：栈指向 A，全局变量指向 D；A 指向 B、C；C 指向 E；F 和 G 互相指着，外面没人指它们。

| 步骤 | 做什么 | 白 | 灰 | 黑 |
| --- | --- | --- | --- | --- |
| 0 | 开始 | A B C D E F G | | |
| 1 | 扫描根 | B C E F G | A D | |
| 2 | 扫描 A，发现 B、C | E F G | D B C | A |
| 3 | 扫描 D，它不指向别人 | E F G | B C | A D |
| 4 | 扫描 B，也没有 | E F G | C | A D B |
| 5 | 扫描 C，发现 E | F G | E | A D B C |
| 6 | 扫描 E，灰色空了，结束 | **F G** | | A D B C E |

F、G 互相引用也照样回收，因为看的是「从根走不走得到」，不是引用计数。

### 边标记边改怎么办

标记时你的代码还在跑。假设第 4 步之后，程序执行了两行：`A.x = E`，`C.e = nil`。E 从灰的 C 挪到了黑的 A 下面：

<figure class="fig">
<svg viewBox="0 0 760 220" class="dg" role="img" aria-label="图 2：实心是黑">
<text class="tb" x="20" y="20" dominant-baseline="middle">没有写屏障</text>
<circle class="bf" cx="80" cy="70" r="24"/>
<text class="tw" x="80" y="70.5" text-anchor="middle" dominant-baseline="middle">A</text>
<circle class="b3" cx="80" cy="170" r="24"/>
<text class="tb" x="80" y="170.5" text-anchor="middle" dominant-baseline="middle">C</text>
<circle class="b" cx="260" cy="120" r="24"/>
<text class="tb" x="260" y="120.5" text-anchor="middle" dominant-baseline="middle">E</text>
<line class="la" x1="104" y1="76" x2="237" y2="113" marker-end="url(#arr-a)"/>
<line class="ld" x1="103" y1="162" x2="237" y2="127"/>
<text class="ts" x="180" y="74" text-anchor="middle" dominant-baseline="middle">新加的引用</text>
<text class="ts" x="170" y="172" text-anchor="middle" dominant-baseline="middle">被删掉的引用</text>
<text class="ts" x="300" y="120" dominant-baseline="middle">白，会被误收</text>
<line class="l" x1="390" y1="16" x2="390" y2="204"/>
<text class="tb" x="410" y="20" dominant-baseline="middle">有写屏障</text>
<circle class="bf" cx="470" cy="70" r="24"/>
<text class="tw" x="470" y="70.5" text-anchor="middle" dominant-baseline="middle">A</text>
<circle class="b3" cx="470" cy="170" r="24"/>
<text class="tb" x="470" y="170.5" text-anchor="middle" dominant-baseline="middle">C</text>
<circle class="b3" cx="640" cy="120" r="24"/>
<text class="tb" x="640" y="120.5" text-anchor="middle" dominant-baseline="middle">E</text>
<line class="la" x1="494" y1="76" x2="617" y2="113" marker-end="url(#arr-a)"/>
<line class="ld" x1="493" y1="162" x2="617" y2="127"/>
<text class="ts" x="676" y="120" dominant-baseline="middle">灰，安全</text>
<text class="ts" x="560" y="74" text-anchor="middle" dominant-baseline="middle">赋值时涂灰</text>
</svg>
<figcaption>图 2：实心是黑，橙色是灰。左边没有写屏障，A 已经是黑的不会再看，E 一直是白的，正在用却被当垃圾回收；右边赋值时顺手把 E 涂灰</figcaption>
</figure>

**写屏障**是编译器在堆上指针赋值处插入的一小段代码，只在标记期间生效。Go 用的是混合写屏障：把**被覆盖的旧指针**和**写进去的新指针**都涂灰。标记期间新分配的对象直接算黑。代价是标记期间指针赋值变慢，并可能多留一些垃圾到下一轮。

## 三、一轮 GC 的过程

| 阶段 | 停顿吗 | 做什么 |
| --- | --- | --- |
| 准备 | **短暂停** | 收尾上一轮清扫，打开写屏障 |
| 标记 | 不停 | 扫描根和对象，占约 25% 的 CPU |
| 标记结束 | **短暂停** | 确认没有灰色对象，关掉写屏障 |
| 清扫 | 不停 | 用到哪个 span 再清哪个，白格子变回空格 |

两次停顿基本不随堆变大而变长。扫描栈时只停正在被扫的那个 goroutine，不停所有人。

标记期间分配得太快，运行时会让分配内存的 goroutine **自己帮忙标记**（mark assist）。所以分配多的服务，延迟变差往往不是因为停顿，而是因为帮工。解决办法是少分配，或者把 GC 触发得稀一点。

| 点 | G1 | ZGC | Go |
| --- | --- | --- | --- |
| 分代 | 是 | JDK 21 起支持 | **否** |
| 移动对象 | 是 | 是 | **否** |
| 停顿 | 目标默认 200 ms | 通常 1 ms 以内 | 通常 1 ms 以内 |
| 碎片 | 靠搬动整理 | 靠搬动整理 | 靠固定规格控制 |
| 主要旋钮 | `-Xmx`、`MaxGCPauseMillis` | `-Xmx` | `GOGC`、`GOMEMLIMIT` |

不分代能行得通，一个原因是短命的小对象很多被放在了栈上，根本没进堆。不移动的好处是指针一直有效，和 C 打交道方便；坏处是一个 span 里只要还有一格在用，整块就还不回去。

1.25 带了一个实验性的新回收器 Green Tea（编译时加 `GOEXPERIMENT=greenteagc`），改成按内存块扫描小对象，对 CPU 缓存更友好；**1.26 起默认启用**。官方给出的数字是：大量使用 GC 的程序，GC 开销降低 10%～40%。三色标记、写屏障和下面的公式都没变。

## 四、什么时候触发：GOGC

每轮结束时算好下一轮的目标：

```text
目标堆大小 = 存活堆 + (存活堆 + GC 根) × GOGC ÷ 100
```

「GC 根」是 goroutine 正在用的栈和全局变量里要扫描的部分，1.18 起才算进来。`GOGC` 默认 100，目标最小 4 MB（随 `GOGC` 等比例变化）。运行时会在到达目标之前就开始标记，争取在碰到目标时刚好做完。

另外两种情况也会触发：手动调 `runtime.GC()`，或者已经 2 分钟没有回收过。

## 五、GOMEMLIMIT 与容器

只有 `GOGC` 时，存活 300 MB 的服务会涨到 600 MB 才回收。容器只给 512 MB，就会在 GC 之前被系统杀掉。`GOMEMLIMIT`（1.19 起）告诉运行时总内存别超过多少，快到了就提前回收：

```go
var sink []byte

func main() {
	debug.SetGCPercent(-1)         // 关掉按比例触发，等于 GOGC=off
	debug.SetMemoryLimit(64 << 20) // 等于 GOMEMLIMIT=64MiB
	var m runtime.MemStats
	var peak uint64
	for range 640 { // 总共分配 640 MB，每次都丢掉上一块
		sink = make([]byte, 1<<20)
		runtime.ReadMemStats(&m)
		peak = max(peak, m.HeapAlloc)
	}
	fmt.Println("峰值不到 320 MB：", peak < 320<<20, "| 触发过 GC：", m.NumGC > 0)
}
```

```output
峰值不到 320 MB： true | 触发过 GC： true
```

不回收的话堆会涨到 640 MB。本机实测峰值 58～60 MB，GC 了十几次。代码里不敢断言「不超过 64」，因为它是**软上限**：核少又忙的时候，GC 赶不上分配，会短暂超一点。

容器里的设法：

- `GOMEMLIMIT` 设成容器内存上限的 90%～95%，给运行时管不到的部分（cgo、文件映射、程序本身）留余地。上限 512 MB，就写 `GOMEMLIMIT=460MiB`。cgo 用得多要留更多。
- `GOGC` 保持默认，让平时按比例回收，涨高了再由上限兜底。
- 和 `-Xmx` 不同，超了不会报 OOM，只会更卖力地回收。
- Go 会识别容器的 CPU 限额，但**不会**自动读内存限额，这个变量要自己写。

## 六、看懂 gctrace

加上 `GODEBUG=gctrace=1`，每轮 GC 往标准错误打一行。本机真实采样，程序留着约 55 MB 数据并不断替换：

```text
gc 29 @0.614s 3%: 0+4.0+0 ms clock, 0+1.0/21/47+0 ms cpu, 101->105->55 MB, 112 MB goal, 0 MB stacks, 0 MB globals, 28 P
```

| 字段 | 含义 |
| --- | --- |
| `gc 29 @0.614s 3%` | 第 29 轮，启动后 0.614 秒；到目前为止 GC 占总 CPU 的 3% |
| `0+4.0+0 ms clock` | 停顿 + 并发标记 + 停顿。Windows 计时粒度约 0.5 ms，不到就显示 0 |
| `0+1.0/21/47+0 ms cpu` | 中间三个是：帮工 1.0、专职标记 21、趁空闲标记 47 |
| `101->105->55 MB` | 开始时 101，结束时 105，其中存活 55 |
| `112 MB goal` | 这一轮的目标，约等于上一轮存活的两倍 |
| `28 P` | `GOMAXPROCS` |

先看两处：第三段的**存活值是否一直涨**（涨就是泄漏）；帮工的数字大不大（大就是分配太快）。

### 内存一直涨，去哪里找

Go 的泄漏是**还有人引用着**，GC 没法收：

| 来源 | 处理 |
| --- | --- |
| goroutine 卡住不退出，栈和引用的数据都留着 | 先看 goroutine 数量，见 [goroutine](#/conc/goroutine) |
| 全局 `map` 当缓存，只加不删 | 设上限和过期；删了元素桶也不一定缩，见 [map](#/core/map) |
| 从大切片、大字符串截一小段长期保存 | 用 `slices.Clone`、`strings.Clone`，见[切片](#/core/slice) |
| 派生 ctx 不调 `cancel` | 见 [context](#/conc/context) |

用 pprof 抓两次堆，间隔几分钟，对比 `inuse_space` 多出来的是哪一行。

如果堆正常、只是系统看到的占用不降，多半不是泄漏：运行时会在后台慢慢把空闲内存还给系统，不会立刻归还。

## 例子：手算触发点

服务存活堆 64 MB，栈和全局变量很小，先忽略：

| GOGC | 算式 | 目标 | 相当于存活堆的 |
| --- | --- | --- | --- |
| 50 | 64 + 64 × 0.5 | 96 MB | 1.5 倍 |
| 100 | 64 + 64 × 1 | 128 MB | 2 倍 |
| 200 | 64 + 64 × 2 | 192 MB | 3 倍 |
| 100，另有 32 MB 栈正在用 | 64 + (64 + 32) × 1 | 160 MB | 2.5 倍 |

<figure class="fig">
<svg viewBox="0 0 760 210" class="dg" role="img" aria-label="图 3：存活堆始终是 64 MB">
<line class="l" x1="60" y1="180" x2="740" y2="180"/>
<line class="ld" x1="60" y1="140" x2="740" y2="140"/>
<text class="ta" x="34" y="140" text-anchor="middle" dominant-baseline="middle">64</text>
<text class="ts" x="34" y="100" text-anchor="middle" dominant-baseline="middle">128</text>
<text class="ts" x="34" y="60" text-anchor="middle" dominant-baseline="middle">192</text>
<line class="l" x1="60" y1="140" x2="130" y2="100"/>
<line class="l" x1="130" y1="100" x2="130" y2="140"/>
<line class="l" x1="130" y1="140" x2="200" y2="100"/>
<line class="l" x1="200" y1="100" x2="200" y2="140"/>
<line class="l" x1="200" y1="140" x2="270" y2="100"/>
<line class="l" x1="270" y1="100" x2="270" y2="140"/>
<line class="l" x1="270" y1="140" x2="340" y2="100"/>
<line class="l" x1="340" y1="100" x2="340" y2="140"/>
<line class="ld" x1="60" y1="100" x2="340" y2="100"/>
<text class="tb" x="120" y="80" dominant-baseline="middle">GOGC=100，回收 4 次</text>
<line class="la" x1="400" y1="140" x2="540" y2="60"/>
<line class="la" x1="540" y1="60" x2="540" y2="140"/>
<line class="la" x1="540" y1="140" x2="680" y2="60"/>
<line class="la" x1="680" y1="60" x2="680" y2="140"/>
<line class="ld" x1="400" y1="60" x2="680" y2="60"/>
<text class="tb" x="480" y="36" dominant-baseline="middle">GOGC=200，回收 2 次</text>
<text class="ts" x="390" y="196" text-anchor="middle" dominant-baseline="middle">横轴：累计分配量，两边都是 256 MB</text>
</svg>
<figcaption>图 3：存活堆始终是 64 MB，GOGC=100 时每分配 64 MB 回收一次，调到 200 后次数减半，峰值多出 64 MB</figcaption>
</figure>

`MemStats.NextGC` 就是算出来的目标，跑一遍对照：

```go
const mb = 1 << 20

// ratio 强制回收一次，返回目标是 64 MB 的几倍。
func ratio() string {
	runtime.GC()
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	return fmt.Sprintf("%.1f 倍", float64(m.NextGC)/(64*mb))
}

// deep 递归 n 层，每层占 1 KB 多一点的栈，到底后调用 f。
func deep(n int, f func()) byte {
	var pad [1024]byte
	pad[n%1024] = 1
	if n == 0 {
		f()
		return pad[0]
	}
	return deep(n-1, f) + pad[1]
}

func main() {
	live := make([]byte, 64*mb)
	for _, p := range []int{50, 100, 200} {
		debug.SetGCPercent(p)
		fmt.Println("GOGC", p, ratio())
	}
	debug.SetGCPercent(100)
	deep(32*1024, func() { fmt.Println("栈上多用 32 MB", ratio()) })
	runtime.KeepAlive(live)
}
```

```output
GOGC 50 1.5 倍
GOGC 100 2.0 倍
GOGC 200 3.0 倍
栈上多用 32 MB 2.5 倍
```

本机的原始值是 96.7、129.0、193.7 和 162.0 MB，比手算多一两 MB，来自运行时自己的少量对象、全局变量和每层栈帧的额外开销。

`GOGC` 本质是**用内存换 CPU**：翻倍，GC 次数大约减半，多占的内存也翻倍。CPU 紧、内存松就调大。

## 深化：GOMEMLIMIT 设小了会怎样

存活数据本身就有 112 MB，上限却设成 100 MB。怎么回收都降不下去，运行时只能一轮接一轮地做。同一个程序分配 200 万个 1 KB 的小块，`GOMAXPROCS=4` 模拟 4 核容器，本机跑五次取中位：

| GOMEMLIMIT | 耗时 | GC 次数 | 结束时的内存 |
| --- | --- | --- | --- |
| 不设 | 0.42 s | 12 | 353 MB |
| 400 MB | 0.48 s | 12 | 336 MB |
| 150 MB | 1.9 s | 103 | 146 MB |
| 100 MB（低于存活） | 3.8 s | 189 | **138 MB，还是超了** |

400 MB 和不设基本一样，因为 `GOGC` 先触发了。150 MB 守住了上限，代价是慢了四倍多。100 MB 慢了九倍，内存也没守住。

为了不让程序完全停摆，运行时把 GC 的 CPU 占用限制在大约 50%，超过就宁可突破内存上限。所以现象是「变得很慢，内存还是超了」，而不是干脆地崩掉。看到 gctrace 里 GC 占比到了三成、一秒几十轮，就要想到这一条。

正确做法：先看存活堆是多少，上限至少留到它的 1.5～2 倍；留不出来就加内存，或者减少存活数据，调参数救不了。

## 常见坑

- **在代码里定期调 `runtime.GC()`**：它会等整轮做完，还打乱节奏。只在测试和一次性的大块释放之后用。
- **容器里只设 `GOGC=off`**：不配 `GOMEMLIMIT` 就等于不回收，一定会被杀。
- **为了省内存到处传指针**：指针让对象逃逸到堆上，GC 还要沿着它扫描。小结构体直接传值。
- **`[]*Reading` 存几百万条**：每个指针都要追。换成 `[]Reading`，结构体里没有指针的话，整块都不用扫。
- **靠 `SetFinalizer` 释放资源**：执行时间没有保证。用 `defer Close()`，确实要兜底时用 1.24 的 `runtime.AddCleanup`。

## 自测题

> [!QUESTION] 存活堆 200 MB，栈和全局共 20 MB，`GOGC=50`，下一轮目标是多少？
> 200 + (200 + 20) × 50 ÷ 100 = 310 MB。

> [!QUESTION] 申请一个 100 字节的结构体，实际占多少？
> 112 字节。规格表里 96 放不下，下一档是 112，浪费 12 字节。

> [!QUESTION] 没有写屏障，什么情况下会误收正在用的对象？
> 两件事同时发生：黑色对象新指向了一个白色对象，而且灰色对象到它的引用都断了。黑色不会再扫，于是它到最后还是白的。

> [!QUESTION] 容器上限 1 GB，服务存活约 300 MB，怎么设？
> `GOGC` 保持 100，平时目标约 600 MB；`GOMEMLIMIT` 设 920～970 MiB，防止流量高峰时超限。

> [!QUESTION] gctrace 里存活值稳定在 55 MB，但接口延迟高，帮工时间也很长，该查什么？
> 不是泄漏，是分配太快。用 pprof 看 `alloc_space` 找出分配最多的地方，复用缓冲、预分配容量；内存有富余时可以调大 `GOGC`。
