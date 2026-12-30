---
level: 进阶
tags: [面试, 复习, 看代码说输出, 易混概念]
summary: 21 道 Go 高频题的一句话答案、展开点与追问，6 段看代码说输出，一张易混概念表，以及一道题怎么答到点上。
---

# 面试高频题与答题思路

> [!ABSTRACT] 一句话版本
> - 先用一句话给结论，再讲机制，最后讲代价和自己踩过的坑。
> - 高频题集中在四处：切片和 map、接口与 nil、channel 与泄漏、GMP 与 GC。
> - 看代码题不靠背：在纸上画出底层数组、接口的两个字、defer 的栈，答案就出来了。

这一页用来复习，不适合初学。每题只给要点，不熟的点进链接看完整推导。

## 一、数据结构

**1. `append` 会不会影响原切片？**

- 答案：容量够就原地写，会影响共用底层数组的切片；不够就换新数组，从此无关。
- 展开：切片是指针、长度、容量三个字段，传参拷贝的是这三个字段。→ [切片](#/core/slice)
- 追问：怎么避免？用 `s[:2:2]` 限制容量，或者 `slices.Clone`。

**2. 切片怎么扩容？**

- 答案：旧容量小于 256 翻倍，之后每次加 `(旧容量 + 768) / 4`，慢慢趋近 1.25 倍，最后按内存规格向上取整。
- 追问：一次追加很多呢？需要的长度超过两倍时，直接按需要的长度算。能预估就 `make([]T, 0, n)`。

**3. map 的内部结构？**

- 答案：1.24 起是 Swiss Table，8 个槽一组，每个槽配 1 字节控制信息，一次比较就能筛完一组。
- 展开：单张表最多 1024 个槽，再大就分裂成两张，所以扩容不会一次搬完整个 map。→ [map](#/core/map)
- 追问：以前是什么？桶加溢出桶，渐进式搬迁。背旧版本的答案时要说明版本。

**4. map 并发读写会怎样？**

- 答案：运行时检测到就报 `fatal error`，整个进程退出，`recover` 拦不住。
- 展开：检测是尽力而为，没报错不等于没问题，要靠 `-race`。
- 追问：怎么办？默认用 `map` 加锁；读多写少、或者各协程的 key 不重叠时才考虑 `sync.Map`。

**5. `string` 和 `[]byte` 互转要拷贝吗？**

- 答案：一般要，因为字符串只读；编译器在少数场合会省掉，比如 `m[string(b)]` 查 map。→ [字符串](#/core/string)
- 追问：`len("电表")` 是几？6，数的是字节。

## 二、接口与错误

**6. 为什么返回了 `nil`，`err != nil` 却成立？**

- 答案：接口值由类型和数据两部分组成，都空才等于 `nil`；返回一个值为空的 `*MyErr`，类型部分不空。→ [接口](#/core/interface)
- 追问：怎么改？返回类型写 `error`，成功时直接 `return nil`。

**7. 值接收者和指针接收者怎么选？**

- 答案：要改原件、含锁、对象大就用指针；同一个类型保持一致。→ [结构体](#/core/struct)
- 追问：为什么 `T` 的值不能赋给接口？方法定义在 `*T` 上时，只有 `*T` 满足接口。

**8. `errors.Is` 和 `errors.As` 的区别？**

- 答案：`Is` 问「链条里有没有这个错误」，`As` 问「有没有这种类型，有就取出来」。用 `%w` 包装才有链条。→ [错误处理](#/core/error)

**9. `panic` 和 `recover` 的边界在哪？**

- 答案：`recover` 只在 `defer` 直接调用的函数里有效，只能接住同一个 goroutine 的 panic。
- 追问：HTTP 处理函数 panic，服务会挂吗？不会，`net/http` 会接住；但它里面另开的 goroutine 会让进程退出。→ [HTTP 服务](#/app/http)

## 三、并发

**10. goroutine 和线程差在哪？**

- 答案：初始栈只有 2 KB，按需增长；切换在用户态完成；等网络时不占线程。→ [goroutine](#/conc/goroutine)
- 追问：和 Java 21 的虚拟线程呢？思路一样，区别是 Go 从一开始就只有这一种，没有「平台线程」要选。

**11. 对 channel 做各种操作，结果是什么？**

- 答案：背这张表，再说出「由发送方关闭」。→ [channel](#/conc/channel)

| | `nil` | 正常 | 已关闭 |
| --- | --- | --- | --- |
| 发送 | 永远阻塞 | 成功或等待 | **panic** |
| 接收 | 永远阻塞 | 成功或等待 | 先读完剩下的，再得零值和 `false` |
| 关闭 | **panic** | 成功 | **panic** |

**12. 怎么发现和避免 goroutine 泄漏？**

- 答案：每个 `go` 都要说得出谁让它退出；排查看 goroutine 数量曲线和 pprof 的 goroutine 栈，1.27 起有专门的泄漏分析。
- 追问：最常见的原因？没人接收的发送、没有超时的网络读、没关的响应体。

**13. `context` 取消后，goroutine 会自动停吗？**

- 答案：不会，它只是关闭一个 channel，代码要自己检查 `ctx.Done()`。→ [context](#/conc/context)
- 追问：阻塞在 `conn.Read` 上怎么办？用 `AfterFunc` 改连接的截止时间，见[采集网关](#/app/collector)。

**14. `Mutex`、`RWMutex`、`atomic`、`channel` 怎么选？**

- 答案：保护一组变量用锁；单个计数或整份替换用 `atomic`；传递数据和通知用 `channel`。→ [锁](#/conc/sync)
- 追问：`Mutex` 公平吗？平时不公平，有人等超过 1 ms 就切到饥饿模式，按顺序直接交接。

**15. 怎么限制并发数？**

- 答案：带缓冲的 channel 当信号量，或者固定数量的工作 goroutine。→ [并发模式](#/conc/pattern)

## 四、调度与 GC

**16. 讲一下 GMP。**

- 答案：G 是任务，M 是线程，P 是执行资格加本地队列；M 拿到 P 才能跑 G。→ [调度器](#/deep/scheduler)
- 展开：本地队列 256 个位置，没活先看全局队列，再从别的 P 偷一半；每 61 次调度先看一次全局队列，防止饿死。
- 追问：死循环会卡住别人吗？1.14 起不会，跑满 10 ms 会被发信号抢占。

**17. 一轮 GC 做了什么，什么时候停顿？**

- 答案：并发的三色标记加清扫，只在标记开始和标记结束时短暂停顿。不分代、不移动对象。→ [GC](#/deep/gc)
- 追问：写屏障干什么？标记期间程序在改指针，写屏障把相关对象标上，避免漏标。

**18. 什么时候触发 GC？**

- 答案：堆涨到目标值（`GOGC=100` 大约是翻倍）、超过 2 分钟没跑过、手动 `runtime.GC()`。
- 追问：容器里怎么配？用 `GOMEMLIMIT` 留出余量，1.25 起 `GOMAXPROCS` 会自动识别 CPU 限额。

**19. 什么是逃逸？**

- 答案：编译器证明不了变量只在函数内用，就放到堆上。用 `go build -gcflags=-m` 看。→ [性能](#/eng/performance)

## 五、工程

**20. 怎么做优雅退出？**

- 答案：`signal.NotifyContext` 收信号，`Shutdown` 停止收新请求并等在途的，再停后台任务，最后关数据库。
- 追问：等不完呢？给 `Shutdown` 一个超时，短于平台的强杀时间。

**21. 服务偶发 `context deadline exceeded`，怎么查？**

- 答案：先分清卡在哪一段：等连接池、建连接、还是下游真的慢。看 `db.Stats()` 的 `InUse` 和 `WaitCount`，再抓 goroutine 栈。→ [database/sql](#/app/database)
- 追问：`InUse` 一直等于上限、数据库却很闲？多半是 `Rows` 没关，或者事务里误用了 `db`。

## 六、易混概念对照

| 容易混的 | 区别 |
| --- | --- |
| `new(T)` / `make(T)` | 前者返回指向零值的 `*T`；后者只用于切片、map、channel，返回能直接用的值 |
| `nil` 切片 / 空切片 | 都能 `append`、`len` 都是 0；转 JSON 时一个是 `null`，一个是 `[]` |
| `nil` 切片 / `nil` map | 前者可以 `append`；后者一写就 panic，读没问题 |
| 数组 / 切片 | 数组长度是类型的一部分，赋值拷贝全部；切片只拷贝三个字段 |
| `byte` / `rune` | `uint8`，一个字节；`int32`，一个 Unicode 码点 |
| 并发 / 并行 | 同时**处理**多件事，单核也行；同时**执行**，需要多核 |
| 无缓冲 / 容量 1 | 发送要等对方来拿；第一次发送不等 |
| 死锁报错 / 泄漏 | 全部 goroutine 都卡住才报 `deadlock`；只卡一部分不会报 |
| `Shutdown` / `Close` | 等在途请求；立刻断开 |

## 例子：看代码说输出

**第 1 段：切片共享。** 先自己写出两行输出，再看推演：

```go
a := []int{1, 2, 3, 4}
b := a[:2]
b = append(b, 9)
fmt.Println(a, b, cap(b))
b = append(b, 8, 7)
b[0] = 100
fmt.Println(a, b)
```

```output
[1 2 9 4] [1 2 9] 4
[1 2 9 4] [100 2 9 8 7]
```

<figure class="fig">
<svg viewBox="0 0 760 226" class="dg" role="img" aria-label="图 1：第一次追加原地写，把 a 的 3 改成了 9；第二次放不下，b 搬到新数组，再改就影响不到 a">
<text class="tb" x="20" y="38" dominant-baseline="middle">b := a[:2]</text>
<rect class="b1" x="200" y="22" width="50" height="32"/>
<text class="tm" x="225" y="38.5" text-anchor="middle" dominant-baseline="middle">1</text>
<rect class="b1" x="250" y="22" width="50" height="32"/>
<text class="tm" x="275" y="38.5" text-anchor="middle" dominant-baseline="middle">2</text>
<rect class="b" x="300" y="22" width="50" height="32"/>
<text class="tm" x="325" y="38.5" text-anchor="middle" dominant-baseline="middle">3</text>
<rect class="b" x="350" y="22" width="50" height="32"/>
<text class="tm" x="375" y="38.5" text-anchor="middle" dominant-baseline="middle">4</text>
<text class="ts" x="420" y="38" dominant-baseline="middle">b 长度 2，容量 4，和 a 共用数组</text>
<text class="tb" x="20" y="98" dominant-baseline="middle">append(b, 9)</text>
<rect class="b1" x="200" y="82" width="50" height="32"/>
<text class="tm" x="225" y="98.5" text-anchor="middle" dominant-baseline="middle">1</text>
<rect class="b1" x="250" y="82" width="50" height="32"/>
<text class="tm" x="275" y="98.5" text-anchor="middle" dominant-baseline="middle">2</text>
<rect class="b3" x="300" y="82" width="50" height="32"/>
<text class="tm" x="325" y="98.5" text-anchor="middle" dominant-baseline="middle">9</text>
<rect class="b" x="350" y="82" width="50" height="32"/>
<text class="tm" x="375" y="98.5" text-anchor="middle" dominant-baseline="middle">4</text>
<text class="ts" x="420" y="98" dominant-baseline="middle">容量够，原地写，a[2] 也变成 9</text>
<text class="tb" x="20" y="158" dominant-baseline="middle">append(b, 8, 7)</text>
<rect class="b" x="200" y="142" width="50" height="32"/>
<text class="tm" x="225" y="158.5" text-anchor="middle" dominant-baseline="middle">1</text>
<rect class="b" x="250" y="142" width="50" height="32"/>
<text class="tm" x="275" y="158.5" text-anchor="middle" dominant-baseline="middle">2</text>
<rect class="b" x="300" y="142" width="50" height="32"/>
<text class="tm" x="325" y="158.5" text-anchor="middle" dominant-baseline="middle">9</text>
<rect class="b" x="350" y="142" width="50" height="32"/>
<text class="tm" x="375" y="158.5" text-anchor="middle" dominant-baseline="middle">4</text>
<text class="ts" x="420" y="158" dominant-baseline="middle">a 留在旧数组</text>
<rect class="b3" x="200" y="184" width="50" height="32"/>
<text class="tm" x="225" y="200.5" text-anchor="middle" dominant-baseline="middle">100</text>
<rect class="b2" x="250" y="184" width="50" height="32"/>
<text class="tm" x="275" y="200.5" text-anchor="middle" dominant-baseline="middle">2</text>
<rect class="b2" x="300" y="184" width="50" height="32"/>
<text class="tm" x="325" y="200.5" text-anchor="middle" dominant-baseline="middle">9</text>
<rect class="b2" x="350" y="184" width="50" height="32"/>
<text class="tm" x="375" y="200.5" text-anchor="middle" dominant-baseline="middle">8</text>
<rect class="b2" x="400" y="184" width="50" height="32"/>
<text class="tm" x="425" y="200.5" text-anchor="middle" dominant-baseline="middle">7</text>
<text class="ts" x="470" y="200" dominant-baseline="middle">b 需要 5 个，搬到新数组再改 b[0]</text>
</svg>
<figcaption>图 1：第一次追加原地写，把 a 的 3 改成了 9；第二次放不下，b 搬到新数组，再改就影响不到 a</figcaption>
</figure>

| 步骤 | `b` 的长度 / 容量 | 需要的长度 | 动作 | `a` |
| --- | --- | --- | --- | --- |
| `a[:2]` | 2 / 4 | | 共用数组 | `[1 2 3 4]` |
| 追加 9 | 3 / 4 | 3 ≤ 4 | 原地写 | `[1 2 9 4]` |
| 追加 8、7 | 5 / 8 | 5 > 4 | 换新数组 | `[1 2 9 4]` |
| `b[0] = 100` | 5 / 8 | | 写新数组 | `[1 2 9 4]` |

**第 2 段：接口与 nil。**

```go
type MeterErr struct{ ID string }

func (e *MeterErr) Error() string { return e.ID + " 无响应" }

func check(bad bool) error {
	var e *MeterErr
	if bad {
		e = &MeterErr{"M3"}
	}
	return e
}

func main() {
	fmt.Println(check(true) == nil, check(false) == nil)
}
```

```output
false false
```

`check(false)` 返回的接口里，类型是 `*MeterErr`，数据是空，两部分不全为空，所以不等于 `nil`。

**第 3 段：defer、返回值与 recover。**

```go
func f() (n int) {
	defer func() {
		if recover() != nil {
			n *= 10
		}
	}()
	defer fmt.Println("defer 时 n =", n)
	n = 3
	panic("读取失败")
}

func main() { fmt.Println("返回", f()) }
```

```output
defer 时 n = 0
返回 30
```

`Println` 的参数在写下 `defer` 那行就算好了，当时 `n` 是 0。闭包读的是变量本身，此时是 3，乘 10 后作为返回值。

**第 4 段：关闭后的 channel。**

```go
ch := make(chan int, 3)
ch <- 230
ch <- 0
close(ch)
for range 3 {
	v, ok := <-ch
	fmt.Print(v, " ", ok, "; ")
}
var none chan int
select {
case <-none:
	fmt.Println("收到")
default:
	fmt.Println("nil channel 永远不就绪")
}
```

```output
230 true; 0 true; 0 false; nil channel 永远不就绪
```

第二次和第三次都读到 0，只有 `ok` 能分清是真数据还是已经读完。

**第 5 段：range 拿到的是拷贝。**

```go
type Bill struct{ Kwh int }

func main() {
	vals := []Bill{{10}, {20}}
	ptrs := []*Bill{{10}, {20}}
	for _, b := range vals {
		b.Kwh += 5
	}
	for _, b := range ptrs {
		b.Kwh += 5
	}
	fmt.Println(vals, *ptrs[0], *ptrs[1])
}
```

```output
[{10} {20}] {15} {25}
```

两个循环里 `b` 都是拷贝。第一个拷贝的是整个结构体，第二个拷贝的是指针，指向的还是原件。

**第 6 段：字符串与 rune。**

```go
s := "电表M1"
fmt.Println(len(s), len([]rune(s)), string(s[6]))
for i := range s {
	fmt.Print(i, " ")
}
fmt.Println()
```

```output
8 4 M
0 3 6 7 
```

每个汉字占 3 字节，所以总长 3 + 3 + 1 + 1 = 8，下标从 0 跳到 3，再到 6、7。

## 深化：一道题怎么答到点上

面试官想知道的不是你背没背过，而是你有没有想过「为什么」和「什么时候不行」。按四层往下讲，讲到哪层由对方的反应决定：

<figure class="fig">
<svg viewBox="0 0 760 236" class="dg" role="img" aria-label="图 2：以「map 能不能并发写」为例，前两层保证不丢分，后两层拉开差距">
<rect class="b1" x="20" y="20" width="150" height="42" rx="8"/>
<text class="tb" x="95" y="41.5" text-anchor="middle" dominant-baseline="middle">① 结论</text>
<text class="t" x="190" y="41" dominant-baseline="middle">不能。检测到就整个进程退出，recover 拦不住</text>
<line class="l" x1="95" y1="62" x2="95" y2="74" marker-end="url(#arr)"/>
<rect class="b2" x="20" y="74" width="150" height="42" rx="8"/>
<text class="tb" x="95" y="95.5" text-anchor="middle" dominant-baseline="middle">② 机制</text>
<text class="t" x="190" y="95" dominant-baseline="middle">写之前在 map 里打标记，别人看到标记就报 fatal error</text>
<line class="l" x1="95" y1="116" x2="95" y2="128" marker-end="url(#arr)"/>
<rect class="b3" x="20" y="128" width="150" height="42" rx="8"/>
<text class="tb" x="95" y="149.5" text-anchor="middle" dominant-baseline="middle">③ 代价与取舍</text>
<text class="t" x="190" y="149" dominant-baseline="middle">加锁最通用；竞争大就分片；key 不重叠才用 sync.Map</text>
<line class="l" x1="95" y1="170" x2="95" y2="182" marker-end="url(#arr)"/>
<rect class="b5" x="20" y="182" width="150" height="42" rx="8"/>
<text class="tb" x="95" y="203.5" text-anchor="middle" dominant-baseline="middle">④ 实战</text>
<text class="t" x="190" y="203" dominant-baseline="middle">说一个自己遇到的：什么现象、怎么定位、怎么改、怎么防</text>
</svg>
<figcaption>图 2：以「map 能不能并发写」为例，前两层保证不丢分，后两层拉开差距</figcaption>
</figure>

对照两种答法。问「goroutine 为什么轻量」：

- **背的**：「因为它是协程，在用户态，初始 2 KB。」说完就停，追问「2 KB 用完了呢」就卡住。
- **理解的**：「初始栈 2 KB，不够时换一块两倍大的，把内容拷过去；切换不进内核；等网络时线程去干别的。代价是它不会自动退出，忘了收尾就泄漏。我们有次……」每一句都给对方留了追问的入口，而且是你准备过的方向。

几条实用做法：

1. **先问清前提**。「哪个版本」「并发多少」「读多还是写多」，答案会因此不同。map、定时器、GC 在近几个版本都改过。
2. **不会就说到哪算哪**。「具体数字记不清，但我会用 `pprof` 看分配」比编一个数字强，编的数字很容易被追问戳穿。
3. **主动对照 Java**，但要说出差异。只说「像线程池」不够，要说「没有池，直接开，靠信号量限制数量」。
4. **看代码题边画边说**。算错了，对方也能看到思路是对的。

第 ④ 层平时就要攒。每次线上问题记四行：现象、定位手段、根因、预防措施。有三个这样的例子，大部分工程题都能接上。

## 常见坑

- **用旧版本的答案**：循环变量要写 `x := x`（1.22 起不用）、map 是桶加溢出链（1.24 起换了）、定时器不 `Stop` 会泄漏（1.23 起能回收）。
- **说「channel 比锁高级，优先用 channel」**：保护一个计数器用 channel 又慢又绕。按用途选，不按风格选。
- **说「指针传参更快」**：小结构体传值通常更快，指针还可能让对象逃逸到堆上。
- **说「有 GC 就不会内存泄漏」**：卡住的 goroutine、只增不减的 map、小切片拖住大数组，GC 都收不走。
- **一上来背源码字段名**：先讲它解决什么问题。对方追问到结构体字段时再说也不迟。

## 自测题

> [!QUESTION] `a := make([]int, 3, 10)`，`b := append(a, 1)`，`c := append(a, 2)`，`b[3]` 是几？
> 是 2。`a` 的容量够，两次追加都写在同一个底层数组的第 4 格，后写的盖掉先写的。

> [!QUESTION] 主 goroutine 卡在 `<-ch`，另一个 goroutine 在 `time.Sleep` 循环，会报 deadlock 吗？
> 不会。只要还有 goroutine 能被唤醒，运行时就不认为是死锁。所以真实服务里几乎见不到这个报错，卡住的只会变成泄漏。

> [!QUESTION] `for range 3 { defer fmt.Print("x") }` 和 `for i := range 3 { defer func() { fmt.Print(i) }() }` 各打印什么？
> 前者 `xxx`，后者 `210`。1.22 起每次循环的 `i` 是新变量，闭包各抓各的，再按后进先出执行。

> [!QUESTION] 被问到「`sync.Map` 什么时候用」，怎么按四层回答？
> 结论：默认用 `map` 加锁，两种情况例外。机制：它针对读多写少、和各 goroutine 的 key 不重叠做了优化。代价：没有类型检查，也没有长度方法。实战：说一个自己的缓存场景，最好带上压测对比。

> [!QUESTION] 面试官问了一个你只知道一半的问题，怎么办？
> 先把确定的那一半讲清楚，说明哪部分不确定，再说会怎么验证，例如写个基准测试、看 `-gcflags=-m`、查源码的哪个包。
