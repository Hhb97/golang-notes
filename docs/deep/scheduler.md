---
level: 深入
tags: [GMP, 工作窃取, 抢占, GOMAXPROCS, 虚拟线程]
summary: 用带编号的 goroutine 逐步推演 GMP 调度：从哪里取任务、线程卡住怎么办、长循环怎么被抢占，容器里设几个 P。
---

# 调度器：GMP 怎么工作

> [!ABSTRACT] 一句话版本
> - G 是任务，M 是系统线程，P 是「执行资格」加一条本地队列。**M 必须拿到 P 才能跑 Go 代码**，P 的数量就是 `GOMAXPROCS`。
> - 本地没活就去全局队列拿，再没有就从别的 P 那里偷一半。
> - 等网络不占线程；卡在系统调用里会占住线程，但 P 会被拿走给别人用。

本篇的常量和流程都对着 Go 1.25.1 的 `runtime/proc.go`、`runtime2.go` 核对过。它们是实现细节，不是承诺，知道原理即可，别写依赖它们的代码。

## 一、为什么要自己做调度

系统线程贵在两处：每个线程要预留一大块栈，切换要进内核。goroutine 初始栈只有 2 KB，不够再长；切换在用户态完成，本机实测两个 goroutine 用无缓冲 channel 来回一趟约 260 纳秒，包含两次切换。

于是 Go 把大量 goroutine 放到少量线程上跑，这叫 M:N 调度。Java 21 的虚拟线程是同一个思路：

| 点 | Java 平台线程 | Java 虚拟线程 | goroutine |
| --- | --- | --- | --- |
| 和系统线程的关系 | 1:1 | M:N | M:N |
| 谁来调度 | 操作系统 | JDK 里的 `ForkJoinPool` | Go 运行时 |
| 并行上限 | 核数 | 载体线程数，默认等于核数 | `GOMAXPROCS`，默认等于核数 |
| 长时间计算会被切走吗 | 会 | **不会**，要等它自己阻塞 | 会，约 10 ms 一次 |
| 阻塞时 | 线程跟着睡 | 多数会让出载体线程 | 让出 M，或把 P 交出去 |

## 二、G、M、P 各是什么

<figure class="fig">
<svg viewBox="0 0 760 230" class="dg" role="img" aria-label="图 1：某一刻的现场，两个 P 各带一条本地队列；M3 没有 P，只能闲着，G7 在全局队列里等人来取">
<rect class="bg" x="20" y="14" width="350" height="146" rx="10"/>
<rect class="b2" x="36" y="30" width="90" height="40" rx="8"/>
<text class="tb" x="81" y="41" text-anchor="middle" dominant-baseline="middle">M1</text>
<text class="ts" x="81" y="61" text-anchor="middle" dominant-baseline="middle">系统线程</text>
<rect class="b1" x="136" y="30" width="90" height="40" rx="8"/>
<text class="tb" x="181" y="41" text-anchor="middle" dominant-baseline="middle">P0</text>
<text class="ts" x="181" y="61" text-anchor="middle" dominant-baseline="middle">执行资格</text>
<rect class="b3" x="236" y="30" width="118" height="40" rx="8"/>
<text class="tb" x="295" y="50.5" text-anchor="middle" dominant-baseline="middle">正在跑 G1</text>
<text class="ts" x="36" y="92" dominant-baseline="middle">runnext</text>
<rect class="b" x="36" y="104" width="44" height="32"/>
<text class="ts" x="104" y="92" dominant-baseline="middle">本地队列（最多 256 个）</text>
<rect class="b5" x="104" y="104" width="44" height="32"/>
<text class="tm" x="126" y="120.5" text-anchor="middle" dominant-baseline="middle">G2</text>
<rect class="b5" x="148" y="104" width="44" height="32"/>
<text class="tm" x="170" y="120.5" text-anchor="middle" dominant-baseline="middle">G3</text>
<rect class="b5" x="192" y="104" width="44" height="32"/>
<text class="tm" x="214" y="120.5" text-anchor="middle" dominant-baseline="middle">G4</text>
<rect class="b5" x="236" y="104" width="44" height="32"/>
<text class="tm" x="258" y="120.5" text-anchor="middle" dominant-baseline="middle">G5</text>
<rect class="b5" x="280" y="104" width="44" height="32"/>
<rect class="bg" x="390" y="14" width="350" height="146" rx="10"/>
<rect class="b2" x="406" y="30" width="90" height="40" rx="8"/>
<text class="tb" x="451" y="41" text-anchor="middle" dominant-baseline="middle">M2</text>
<text class="ts" x="451" y="61" text-anchor="middle" dominant-baseline="middle">系统线程</text>
<rect class="b1" x="506" y="30" width="90" height="40" rx="8"/>
<text class="tb" x="551" y="41" text-anchor="middle" dominant-baseline="middle">P1</text>
<text class="ts" x="551" y="61" text-anchor="middle" dominant-baseline="middle">执行资格</text>
<rect class="b3" x="606" y="30" width="118" height="40" rx="8"/>
<text class="tb" x="665" y="50.5" text-anchor="middle" dominant-baseline="middle">正在跑 G6</text>
<text class="ts" x="406" y="92" dominant-baseline="middle">runnext</text>
<rect class="b" x="406" y="104" width="44" height="32"/>
<text class="ts" x="474" y="92" dominant-baseline="middle">本地队列</text>
<rect class="b" x="474" y="104" width="44" height="32"/>
<rect class="b" x="518" y="104" width="44" height="32"/>
<rect class="b" x="562" y="104" width="44" height="32"/>
<rect class="b" x="606" y="104" width="44" height="32"/>
<rect class="b" x="650" y="104" width="44" height="32"/>
<text class="tb" x="36" y="198" dominant-baseline="middle">全局队列</text>
<rect class="b5" x="104" y="182" width="44" height="32"/>
<text class="tm" x="126" y="198.5" text-anchor="middle" dominant-baseline="middle">G7</text>
<rect class="b5" x="148" y="182" width="44" height="32"/>
<rect class="b5" x="192" y="182" width="44" height="32"/>
<rect class="b" x="406" y="178" width="90" height="40" rx="8"/>
<text class="tb" x="451" y="189" text-anchor="middle" dominant-baseline="middle">M3</text>
<text class="ts" x="451" y="209" text-anchor="middle" dominant-baseline="middle">空闲线程</text>
<text class="ts" x="512" y="198" dominant-baseline="middle">没有 P，睡着等人叫醒</text>
</svg>
<figcaption>图 1：某一刻的现场，两个 P 各带一条本地队列；M3 没有 P，只能闲着，G7 在全局队列里等人来取</figcaption>
</figure>

- **G**：一个 goroutine，包含栈和执行到哪里。状态主要是「可运行」「正在运行」「等待中」「在系统调用里」。
- **M**：一个系统线程，数量按需增加，默认上限 10000，超过就崩溃。
- **P**：执行资格。除了本地队列，还带着内存分配用的缓存（见[内存分配](#/deep/gc)），所以同一个 P 上分配小对象不用加锁。

为什么要多一层 P？早期只有一条全局队列，所有线程抢同一把锁。有了 P，大多数时候只操作自己的队列；线程卡住时，把 P 连同队列整个交给另一个线程就行。

## 三、下一个跑谁

M 跑完一个 G，按这个顺序找下一个：

1. 每调度 61 次，先看一眼**全局队列**，免得那里的 G 饿死。
2. `runnext`：一个单独的格子，放刚被当前 G 创建或唤醒的 G。
3. 本地队列，先进先出。
4. 全局队列，拿一批回来。
5. 网络轮询器，看有没有等到数据的 G。
6. 随机挑别的 P，**偷走它本地队列的一半**（向上取整），最多转 4 轮。

都没有，就把 P 还回去，线程去睡觉。

新建的 G 直接占 `runnext`，把原来那个挤到队尾。所以最后创建的反而先跑：

```go
func once() string {
	var wg sync.WaitGroup
	var mu sync.Mutex
	order := ""
	for i := 1; i <= 5; i++ {
		wg.Go(func() { mu.Lock(); order += strconv.Itoa(i); mu.Unlock() })
	}
	wg.Wait()
	return order
}

func main() {
	runtime.GOMAXPROCS(1)
	seen, best := map[string]int{}, ""
	for range 100 {
		o := once()
		if seen[o]++; seen[o] > seen[best] {
			best = o
		}
	}
	fmt.Println("跑 100 次，最常见的顺序：", best)
}
```

```output
跑 100 次，最常见的顺序： 51234
```

5 占着 `runnext`，1～4 依次被挤进队列。为什么只敢说「最常见」？机器很忙时，主 goroutine 可能创建到一半就被抢占，顺序就变了：把程序绑在 2 个核上再加满负载，单独跑 200 次，有 3 次不是这个顺序。所以**不要依赖 goroutine 的执行顺序**。

本地队列只有 256 格。满了再放，就把**前一半**（128 个）连同要放的那个一起搬到全局队列。同样用一个 P，一口气创建 300 个，本机空闲时的结果：

| 编号 | 去了哪里 | 什么时候跑 |
| --- | --- | --- |
| 300 | `runnext` | 第 1 个 |
| 129～256、258～299 | 本地队列 | 从第 2 个开始依次跑 |
| 1～128、257 | 全局队列 | 1 号排在第 59 个，2 号排在第 120 个，其余等本地跑完 |

1 号和 2 号正好隔 61 个，就是上面第 1 条规则的效果。

## 四、goroutine 卡住时

关键看卡在哪里：

| 卡在 | 发生什么 | 占线程吗 |
| --- | --- | --- |
| channel、锁、`time.Sleep` | G 挂到等待队列，M 立刻跑下一个 G | 不占 |
| 网络读写 | 套接字登记到 epoll 等系统接口（netpoll），G 挂起；数据到了再变回可运行 | 不占 |
| 阻塞的系统调用、cgo（典型的是读写磁盘文件） | M 跟着卡在内核里，P 被别人接手 | **占** |

```go
func main() {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	wait := func(c net.Conn) { io.ReadFull(c, make([]byte, 1)) } // 永远等不到数据
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			go wait(c)
		}
	}()
	for range 200 {
		c, err := net.Dial("tcp", ln.Addr().String())
		if err != nil {
			panic(err)
		}
		go wait(c)
	}
	for runtime.NumGoroutine() < 400 {
		time.Sleep(time.Millisecond)
	}
	threads := pprof.Lookup("threadcreate").Count()
	fmt.Println("400 个 goroutine 在等网络，线程少于 100 个：", threads < 100)
}
```

```output
400 个 goroutine 在等网络，线程少于 100 个： true
```

本机把连接数加到 500（1000 个 goroutine 在等），线程一共 8 个。换成 500 个 goroutine 各调用一次会阻塞的系统函数，线程变成 504 个。所以**网络并发可以很高，磁盘和 cgo 的并发要自己限住**，写法见[并发模式](#/conc/pattern)。

进入系统调用时，P 不会马上交出去，因为多数调用几微秒就回来。后台线程 `sysmon` 不需要 P，它定期巡查：P 停在系统调用里超过一个巡查周期（至少 20 微秒），而它的本地队列还有活，就把 P 拿走，交给另一个 M；队列是空的、又有别的 P 闲着时，最多宽限到 10 毫秒。

<figure class="fig">
<svg viewBox="0 0 760 206" class="dg" role="img" aria-label="图 2：G1 卡在读文件里，M1 陪着它等；P0 带着队列换到 M3 上，后面的 G9、G5、G8 不受影响">
<text class="tb" x="20" y="22" dominant-baseline="middle">进入系统调用</text>
<rect class="b2" x="20" y="40" width="80" height="40" rx="8"/>
<text class="tb" x="60" y="60.5" text-anchor="middle" dominant-baseline="middle">M1</text>
<rect class="b1" x="110" y="40" width="80" height="40" rx="8"/>
<text class="tb" x="150" y="60.5" text-anchor="middle" dominant-baseline="middle">P0</text>
<rect class="b4" x="200" y="40" width="100" height="40" rx="8"/>
<text class="tb" x="250" y="51" text-anchor="middle" dominant-baseline="middle">G1</text>
<text class="ts" x="250" y="71" text-anchor="middle" dominant-baseline="middle">读文件</text>
<text class="tm" x="20" y="104" dominant-baseline="middle">runnext G9</text>
<text class="tm" x="20" y="126" dominant-baseline="middle">队列    G5,G8</text>
<line class="la" x1="316" y1="60" x2="412" y2="60" marker-end="url(#arr-a)"/>
<text class="ts" x="364" y="44" text-anchor="middle" dominant-baseline="middle">超过 20 µs</text>
<text class="tb" x="430" y="22" dominant-baseline="middle">P0 被 sysmon 拿走之后</text>
<rect class="b2" x="430" y="40" width="80" height="40" rx="8"/>
<text class="tb" x="470" y="60.5" text-anchor="middle" dominant-baseline="middle">M1</text>
<rect class="b4" x="520" y="40" width="100" height="40" rx="8"/>
<text class="tb" x="570" y="51" text-anchor="middle" dominant-baseline="middle">G1</text>
<text class="ts" x="570" y="71" text-anchor="middle" dominant-baseline="middle">还在内核里</text>
<rect class="b2" x="430" y="100" width="80" height="40" rx="8"/>
<text class="tb" x="470" y="120.5" text-anchor="middle" dominant-baseline="middle">M3</text>
<rect class="b1" x="520" y="100" width="80" height="40" rx="8"/>
<text class="tb" x="560" y="120.5" text-anchor="middle" dominant-baseline="middle">P0</text>
<rect class="b3" x="610" y="100" width="110" height="40" rx="8"/>
<text class="tb" x="665" y="120.5" text-anchor="middle" dominant-baseline="middle">正在跑 G9</text>
<text class="tm" x="430" y="164" dominant-baseline="middle">队列 G5,G8</text>
<text class="ts" x="430" y="188" dominant-baseline="middle">G1 返回后先找空闲的 P，找不到就进全局队列</text>
</svg>
<figcaption>图 2：G1 卡在读文件里，M1 陪着它等；P0 带着队列换到 M3 上，后面的 G9、G5、G8 不受影响</figcaption>
</figure>

## 五、GOMAXPROCS 与容器

它限制的是**同时执行 Go 代码的线程数**，不是线程总数。默认值多数时候不用改，但容器里有过一个老问题：机器 64 核、容器限 2 核，1.24 及以前默认取 64，64 个线程抢 2 核的配额，配额用完就被整体暂停，表现为延迟毛刺。

1.25 起，Linux 上会读 cgroup 的 CPU 限额：

| 机器 | 容器 CPU limit | 1.24 | 1.25 |
| --- | --- | --- | --- |
| 64 核 | 2 | 64 | 2 |
| 64 核 | 2.5 | 64 | 3（向上取整） |
| 64 核 | 0.5 | 64 | 2（限额算出来的最少是 2） |
| 64 核 | 只设了 request | 64 | 64 |

限额变了，运行时也会跟着调，最多每秒一次。一旦用环境变量或 `runtime.GOMAXPROCS(n)` 手动设过，自动识别和更新就都关掉了，所以升级到 1.25 后记得删掉以前写死的值。还停在 1.24 的服务，要按 limit 手动设。

## 六、看一眼真实现场

`GODEBUG=schedtrace=300` 让运行时每 300 毫秒往标准错误打一行。下面是本机真实采样：4 个 P，100 个纯计算的 goroutine，行尾的 `schedticks` 省略了：

```text
$ GOMAXPROCS=4 GODEBUG=schedtrace=300 ./calc
SCHED 0ms: gomaxprocs=4 idleprocs=0 threads=6 spinningthreads=0 needspinning=1 idlethreads=0 runqueue=0 [ 92 0 2 2 ] ...
SCHED 306ms: gomaxprocs=4 idleprocs=0 threads=6 spinningthreads=0 needspinning=1 idlethreads=0 runqueue=38 [ 33 11 0 1 ] ...
SCHED 610ms: gomaxprocs=4 idleprocs=0 threads=6 spinningthreads=0 needspinning=1 idlethreads=0 runqueue=12 [ 19 3 4 3 ] ...
```

- `[ 92 0 2 2 ]` 是每个 P 的本地队列长度。刚启动时活都在 P0，其他 P 才开始偷。
- `runqueue=38` 是全局队列长度。被抢占的 G 会放到这里，所以计算型程序会看到它涨起来。
- `idleprocs=0` 说明 CPU 用满了。

怎么判断：`idleprocs` 长期为 0 且队列很长，是 CPU 不够；`threads` 一直涨，是阻塞的系统调用或 cgo 太多；`idleprocs` 很高但服务很慢，问题在锁或下游，去看阻塞分析。要看单个 goroutine 的来龙去脉，用 `go tool trace`。

## 例子：逐步推演

从图 1 的现场开始，`GOMAXPROCS=2`：

| 步骤 | 发生什么 | P0（正在跑 / runnext / 本地） | P1（正在跑 / 本地） | 全局 |
| --- | --- | --- | --- | --- |
| 0 | 初始 | G1 / 空 / G2 G3 G4 G5 | G6 / 空 | G7 |
| 1 | G1 执行 `go`，创建 G8 | G1 / G8 / G2 G3 G4 G5 | G6 / 空 | G7 |
| 2 | G1 又创建 G9，G8 被挤到队尾 | G1 / G9 / G2 G3 G4 G5 G8 | G6 / 空 | G7 |
| 3 | G6 结束，P1 本地是空的，去全局拿 | 不变 | G7 / 空 | 空 |
| 4 | G7 结束，全局也空，去偷 P0 | G1 / G9 / G5 G8 | G4 / G2 G3 | 空 |
| 5 | G1 读磁盘文件卡住，P0 换到 M3 | G9 / 空 / G5 G8 | G4 / G2 G3 | 空 |
| 6 | G4 等网络，挂到 netpoll | G9 / 空 / G5 G8 | G2 / G3 | 空 |
| 7 | G1 读完，没有空闲的 P | G9 / 空 / G5 G8 | G2 / G3 | G1 |

第 4 步值得自己算一遍：P0 的本地队列有 5 个，偷一半向上取整是 3 个，从队头拿走 G2、G3、G4。偷来的**最后一个** G4 马上跑，前两个放进自己的队列。`runnext` 里的 G9 没动，因为它很可能马上就要跑，只有前三轮都没偷到东西，最后一轮才会打它的主意。

<figure class="fig">
<svg viewBox="0 0 760 158" class="dg" role="img" aria-label="图 3：第 4 步的偷取，P1 从 P0 的队头拿走 3 个，G4 立刻执行，G2、G3 留在自己的队列里">
<text class="tb" x="20" y="34" dominant-baseline="middle">P0 本地队列</text>
<rect class="b5" x="140" y="16" width="60" height="36"/>
<text class="tm" x="170" y="34.5" text-anchor="middle" dominant-baseline="middle">G2</text>
<rect class="b5" x="200" y="16" width="60" height="36"/>
<text class="tm" x="230" y="34.5" text-anchor="middle" dominant-baseline="middle">G3</text>
<rect class="b5" x="260" y="16" width="60" height="36"/>
<text class="tm" x="290" y="34.5" text-anchor="middle" dominant-baseline="middle">G4</text>
<rect class="b" x="320" y="16" width="60" height="36"/>
<text class="tm" x="350" y="34.5" text-anchor="middle" dominant-baseline="middle">G5</text>
<rect class="b" x="380" y="16" width="60" height="36"/>
<text class="tm" x="410" y="34.5" text-anchor="middle" dominant-baseline="middle">G8</text>
<text class="ts" x="460" y="34" dominant-baseline="middle">5 − ⌊5 ÷ 2⌋ = 3</text>
<line class="la" x1="140" y1="60" x2="320" y2="60"/>
<line class="l" x1="230" y1="60" x2="230" y2="104" marker-end="url(#arr)"/>
<text class="ts" x="244" y="84" dominant-baseline="middle">偷走这一段</text>
<text class="tb" x="20" y="124" dominant-baseline="middle">P1 本地队列</text>
<rect class="b5" x="140" y="106" width="60" height="36"/>
<text class="tm" x="170" y="124.5" text-anchor="middle" dominant-baseline="middle">G2</text>
<rect class="b5" x="200" y="106" width="60" height="36"/>
<text class="tm" x="230" y="124.5" text-anchor="middle" dominant-baseline="middle">G3</text>
<rect class="b3" x="380" y="104" width="130" height="40" rx="8"/>
<text class="tb" x="445" y="124.5" text-anchor="middle" dominant-baseline="middle">正在跑 G4</text>
</svg>
<figcaption>图 3：第 4 步的偷取，P1 从 P0 的队头拿走 3 个，G4 立刻执行，G2、G3 留在自己的队列里</figcaption>
</figure>

## 深化：死循环为什么卡不死别人

只有一个 P，一个 goroutine 写了死循环，里面一次函数调用都没有。别的 goroutine 还有机会吗？

```go
func main() {
	runtime.GOMAXPROCS(1)
	go func() {
		for n := 0; ; n++ { // 没有函数调用，也不阻塞
		}
	}()
	time.Sleep(time.Millisecond) // 让出 P，死循环开始跑
	fmt.Println("main 又拿到了 P")
}
```

```output
main 又拿到了 P
```

有。Go 的抢占分两种：

- **协作式**：编译器在多数函数开头插了一段「栈够不够」的检查。想抢占某个 G，就把它的栈边界改成一个特殊值，下次调用函数时检查失败，顺势让出。循环里没有函数调用，就永远走不到这里。
- **异步**：1.14 加入。直接打断线程（Linux 上发信号，Windows 上挂起线程），确认停在安全的位置，就把 G 换下来。

发起者都是 `sysmon`：同一个时间片占用 P 超过 **10 毫秒**（源码里的 `forcePreemptNS`）就抢。本机三次实测，`main` 分别在 10.1、10.9、10.6 毫秒后拿回 P。加上 `GODEBUG=asyncpreemptoff=1` 关掉异步抢占，同一个程序等 5 秒也没有输出，这就是 1.14 之前的行为。

由此能推出两件事：

1. P 全被计算占满时，一个刚收到数据的请求可能要先等上好几个 10 毫秒。延迟敏感的服务里，大块计算要用工作池限住数量，给请求留出 P。
2. 垃圾回收要让所有 goroutine 停在安全点，也靠这套抢占。1.14 之前，一个死循环能让整个进程停在 GC 上。

虚拟线程没有第二种手段：几个纯计算的虚拟线程就能把载体线程占满，其他虚拟线程只能等。

## 常见坑

- **以为 `GOMAXPROCS` 等于线程数**：它只限制同时执行 Go 代码的线程。卡在系统调用里的不算，所以线程数会比它多。
- **用 `runtime.Gosched()` 等别人干完**：它只是让出一次，不保证对方跑到哪里。等待要用 `WaitGroup` 或 channel。
- **把 I/O 密集服务的 `GOMAXPROCS` 调得比核数大**：等网络的 G 不占 P，调大没有收益，只多出切换。
- **成千上万个 goroutine 同时读写文件**：每个都占一个线程，内存上涨，到 10000 个直接崩溃。用信号量限住。
- **靠 `GOMAXPROCS(1)` 躲数据竞争**：抢占可以发生在 `n++` 的中间，一样会丢更新。该加锁还是要加，见[锁与竞态](#/conc/sync)。

## 自测题

> [!QUESTION] P0 的本地队列有 9 个 G，P1 空闲来偷，偷走几个？P1 的队列里最后有几个？
> 偷 9 − ⌊9 ÷ 2⌋ = 5 个。其中 1 个立刻执行，所以队列里剩 4 个。

> [!QUESTION] 8 核机器上，1 万个 goroutine 都在等 HTTP 响应，大约有多少个线程？
> 几个到十几个。等网络的 goroutine 挂在 netpoll 上，不占线程。

> [!QUESTION] 既然有本地队列，为什么每 61 次还要看一眼全局队列？
> 如果本地的 G 不停创建新的 G，本地队列永远不空，全局队列里的就永远轮不到。定期看一眼保证公平。

> [!QUESTION] 容器 CPU limit 是 4，宿主机 32 核，Go 1.25 的服务启动后 `GOMAXPROCS` 是多少？如果环境变量写了 `GOMAXPROCS=32` 呢？
> 默认是 4。写了环境变量就是 32，并且自动识别和更新都会关闭。

> [!QUESTION] 一个 goroutine 正在做 cgo 调用，要 2 秒，会挡住别的 goroutine 吗？
> 不会挡住。M 陪着它卡住，P 会被 `sysmon` 拿走交给别的 M。代价是多占一个线程，同时有很多这样的调用，线程数就会涨上去。
