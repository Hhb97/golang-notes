---
level: 基础
tags: [goroutine, WaitGroup, 泄漏, 虚拟线程, 循环变量]
summary: 用 go 语句启动、用 WaitGroup 等待，实测十万个 goroutine 的开销，再亲手跑出一次泄漏并修好它。
---

# goroutine：启动、等待与泄漏

> [!ABSTRACT] 一句话版本
> - `go f()` 开一个 goroutine，不等它、拿不到返回值；**`main` 一返回，其余的全部当场结束**。
> - 等一批任务用 `sync.WaitGroup`，1.25 起直接写 `wg.Go(f)`，不会再把 `Add` 放错地方。
> - goroutine 很便宜，但不会被回收：**卡住的永远占着内存**。写每个 `go` 之前先想好谁让它退出。

## 一、go 语句：开了就不管

读一块表要 200 毫秒，一百块表排队读要 20 秒，CPU 却几乎闲着。在函数调用前加 `go`，它就在一个新的 goroutine 里跑，当前代码继续往下走：

```go
func main() {
	go func() {
		time.Sleep(200 * time.Millisecond) // 模拟读表
		fmt.Println("M1 读完了")
	}()
	fmt.Println("main 结束")
}
```

```output
main 结束
```

「M1 读完了」没有打印。Java 里普通线程会让 JVM 一直活着，**goroutine 更像守护线程**：`main` 返回，进程就退出，不等任何人，它们的 `defer` 也不会执行。

另外三点和 `Thread` 不同：没有 `join()` 和返回值，结果要靠 channel 或共享变量带出来；没有 `interrupt()`，外面不能强行停掉它；没有公开的 ID，也就没有 `ThreadLocal`，请求级数据用 [context](#/conc/context) 传。

## 二、用 WaitGroup 等它们做完

`WaitGroup` 是一个计数器：开工加一，完工减一，`Wait` 等到归零。作用类似 `CountDownLatch`，只是数量可以边开边加。

```go
func read(id string) string { return id + " 230.1 V" }

func main() {
	ids := []string{"M1", "M2", "M3"}
	out := make([]string, len(ids))

	var wg sync.WaitGroup
	for i, id := range ids { // 1.24 及以前的写法
		wg.Add(1) // 必须在 go 之前
		go func() {
			defer wg.Done()
			out[i] = read(id)
		}()
	}
	wg.Wait()

	for i, id := range ids { // 1.25 起：Add 和 Done 都包好了
		wg.Go(func() { out[i] = read(id) })
	}
	wg.Wait()
	fmt.Println(out)
}
```

```output
[M1 230.1 V M2 230.1 V M3 230.1 V]
```

旧写法最常见的错误，是把 `Add` 写进 goroutine 里：

<figure class="fig">
<svg viewBox="0 0 760 236" class="dg" role="img" aria-label="图 1：Add 写在 goroutine 里时，main 可能先走到 Wait，看见计数是 0 就直接过去了">
<text class="tb" x="20" y="20" dominant-baseline="middle">写对：先 Add，再 go</text>
<text class="ts" x="20" y="52" dominant-baseline="middle">main</text>
<text class="ts" x="20" y="94" dominant-baseline="middle">goroutine</text>
<rect class="b1" x="110" y="38" width="80" height="28"/>
<text class="ts" x="150" y="52.5" text-anchor="middle" dominant-baseline="middle">Add(1)</text>
<rect class="b" x="200" y="38" width="50" height="28"/>
<text class="ts" x="225" y="52.5" text-anchor="middle" dominant-baseline="middle">go</text>
<rect class="b1" x="260" y="38" width="290" height="28"/>
<text class="ts" x="405" y="52.5" text-anchor="middle" dominant-baseline="middle">Wait()：计数是 1，等着</text>
<rect class="b2" x="560" y="38" width="180" height="28"/>
<text class="ts" x="650" y="52.5" text-anchor="middle" dominant-baseline="middle">计数归零，继续</text>
<line class="l" x1="225" y1="66" x2="225" y2="94"/>
<line class="l" x1="225" y1="94" x2="270" y2="94" marker-end="url(#arr)"/>
<rect class="b2" x="270" y="80" width="180" height="28"/>
<text class="ts" x="360" y="94.5" text-anchor="middle" dominant-baseline="middle">读电表</text>
<rect class="b3" x="460" y="80" width="80" height="28"/>
<text class="ts" x="500" y="94.5" text-anchor="middle" dominant-baseline="middle">Done()</text>
<line class="l" x1="540" y1="94" x2="650" y2="94"/>
<line class="l" x1="650" y1="94" x2="650" y2="66" marker-end="url(#arr)"/>
<text class="tb" x="20" y="136" dominant-baseline="middle">写错：在 goroutine 里 Add</text>
<text class="ts" x="20" y="168" dominant-baseline="middle">main</text>
<text class="ts" x="20" y="210" dominant-baseline="middle">goroutine</text>
<rect class="b" x="110" y="154" width="50" height="28"/>
<text class="ts" x="135" y="168.5" text-anchor="middle" dominant-baseline="middle">go</text>
<rect class="b4" x="170" y="154" width="250" height="28"/>
<text class="ts" x="295" y="168.5" text-anchor="middle" dominant-baseline="middle">Wait()：计数是 0，直接返回</text>
<rect class="b4" x="430" y="154" width="310" height="28"/>
<text class="ts" x="585" y="168.5" text-anchor="middle" dominant-baseline="middle">读结果：还没写进来</text>
<line class="l" x1="135" y1="182" x2="135" y2="210"/>
<line class="l" x1="135" y1="210" x2="200" y2="210" marker-end="url(#arr)"/>
<rect class="b" x="200" y="196" width="230" height="28"/>
<text class="ts" x="315" y="210.5" text-anchor="middle" dominant-baseline="middle">还在排队，没开始跑</text>
<rect class="b3" x="440" y="196" width="80" height="28"/>
<text class="ts" x="480" y="210.5" text-anchor="middle" dominant-baseline="middle">Add(1)</text>
<rect class="b2" x="530" y="196" width="210" height="28"/>
<text class="ts" x="635" y="210.5" text-anchor="middle" dominant-baseline="middle">读电表（没人等了）</text>
</svg>
<figcaption>图 1：Add 写在 goroutine 里时，main 可能先走到 Wait，看见计数是 0 就直接过去了</figcaption>
</figure>

这种错误时灵时不灵，测试很难稳定复现。1.25 的 `go vet` 专门加了一项检查：

```go
// 文件：meter/all.go
package meter

import "sync"

// ReadAll 把 Add 放错了位置。
func ReadAll(ids []string, read func(string)) {
	var wg sync.WaitGroup
	for _, id := range ids {
		go func() {
			wg.Add(1)
			defer wg.Done()
			read(id)
		}()
	}
	wg.Wait()
}
```

```console
$ go vet ./meter
# app/meter
meter/all.go:11:10: WaitGroup.Add called from inside new goroutine
```

> [!CAUTION] goroutine 里的 panic 会带走整个进程
> `recover` 只能接住自己这个 goroutine 的 panic，外层函数包一层没有用。`wg.Go` 也不会替你接，文档明确要求传进去的函数不能 panic。处理办法见[错误处理](#/core/error)。

## 三、为什么敢开这么多

| | Java 平台线程 | Java 虚拟线程（21 起） | goroutine |
| --- | --- | --- | --- |
| 对应关系 | 一对一占用系统线程 | 多个共用少量系统线程 | 多个共用少量系统线程 |
| 栈 | 创建时定上限，常见 1 MB | 放在堆上，按需增长 | 初始 2 KB 起，不够就翻倍 |
| 阻塞时 | 系统线程一起卡住 | 让出系统线程 | 让出系统线程 |
| 怎么启动 | `new Thread` | `Thread.startVirtualThread` | `go f()` |

平台线程的创建和切换都要进内核；goroutine 由 Go 运行时自己调度，细节见[调度器](#/deep/scheduler)。栈不够时，运行时申请两倍大的新栈，把内容整个拷过去；64 位系统上单个栈最多长到 1 GB，所以无限递归最后仍会崩溃。

开 N 个只等着收 channel 的 goroutine，实测（Go 1.25.1、Windows、28 逻辑核）：

| 数量 | 全部启动 | 栈内存合计 | 平均每个 |
| --- | --- | --- | --- |
| 1 万 | 约 34 ms | 78 MB | 8 KB |
| 10 万 | 约 0.38 s | 781 MB | 8 KB |

> [!NOTE] 说好的 2 KB，怎么测出 8 KB
> 源码 `runtime/stack.go` 里 `stackMin` 是 2048，但 Windows 要给每个栈多留 4096 字节给系统用，合计 6 KB，再向上取到 2 的幂就是 8 KB。Linux 没有这一项，起步就是 2 KB，10 万个算下来约 195 MB。另外，每次 GC 会按平均用量调整新 goroutine 的起始大小。

同一台机器上，JDK 17 启动 1 万个平台线程，三次分别用了 0.6～2.0 秒。但对方只允许 20 个连接时，开 1 万个也只是排队，该[限制并发数](#/conc/pattern)。

## 四、循环变量：老代码里的 id := id

1.22 之前，`for` 的变量整个循环只有一个，闭包里拿到的往往是最后的值。用文件级的版本约束可以重现旧行为：

```go
// 文件：old/main.go
//go:build go1.21

package main

import "fmt"

func main() {
	var jobs []func()
	for _, id := range []string{"M1", "M2", "M3"} {
		jobs = append(jobs, func() { fmt.Print(id, " ") })
	}
	for _, job := range jobs {
		job()
	}
}
```

```console
$ go run ./old
M3 M3 M3 
```

三次都是 M3。从 1.22 起每次循环都是新变量，删掉第一行就会得到 `M1 M2 M3`。是否生效看 `go.mod` 里的 `go` 版本：**写着 `go 1.21` 的老项目，换了新编译器仍是旧行为**，循环里的 `id := id` 要等升过 1.22 才能删。

## 五、泄漏：没人接收的那一次发送

同时问三个数据源，谁先回来用谁：

```go
func query(sources []string) string {
	ch := make(chan string) // 无缓冲：没人收，发送就一直等
	for i, s := range sources {
		go func() {
			time.Sleep(time.Duration(i+1) * time.Millisecond) // 模拟耗时
			ch <- s + " 230.1 V"
		}()
	}
	return <-ch // 收到第一个就返回
}
```

<figure class="fig">
<svg viewBox="0 0 760 206" class="dg" role="img" aria-label="图 2：query 收下 G1 的结果就返回，G2、G3 卡在发送上，再也等不到接收方">
<rect class="b2" x="20" y="16" width="210" height="46" rx="8"/>
<text class="tb" x="125" y="30" text-anchor="middle" dominant-baseline="middle">G1</text>
<text class="ts" x="125" y="50" text-anchor="middle" dominant-baseline="middle">发送成功，已退出</text>
<rect class="b4" x="20" y="80" width="210" height="46" rx="8"/>
<text class="tb" x="125" y="94" text-anchor="middle" dominant-baseline="middle">G2</text>
<text class="ts" x="125" y="114" text-anchor="middle" dominant-baseline="middle">卡在 ch &lt;- s</text>
<rect class="b4" x="20" y="144" width="210" height="46" rx="8"/>
<text class="tb" x="125" y="158" text-anchor="middle" dominant-baseline="middle">G3</text>
<text class="ts" x="125" y="178" text-anchor="middle" dominant-baseline="middle">卡在 ch &lt;- s</text>
<rect class="b1" x="330" y="74" width="140" height="58" rx="8"/>
<text class="tb" x="400" y="94" text-anchor="middle" dominant-baseline="middle">ch</text>
<text class="ts" x="400" y="114" text-anchor="middle" dominant-baseline="middle">无缓冲</text>
<line class="l" x1="230" y1="39" x2="330" y2="84" marker-end="url(#arr)"/>
<line class="ld" x1="230" y1="103" x2="330" y2="103" marker-end="url(#arr)"/>
<line class="ld" x1="230" y1="167" x2="330" y2="122" marker-end="url(#arr)"/>
<rect class="b" x="570" y="16" width="170" height="46" rx="8"/>
<text class="tb" x="655" y="30" text-anchor="middle" dominant-baseline="middle">query</text>
<text class="ts" x="655" y="50" text-anchor="middle" dominant-baseline="middle">收 1 个，已返回</text>
<line class="l" x1="470" y1="84" x2="570" y2="39" marker-end="url(#arr)"/>
<rect class="bg" x="570" y="136" width="170" height="50" rx="10"/>
<text class="ts" x="655" y="161" text-anchor="middle" dominant-baseline="middle">不会再有接收方</text>
<text class="ts" x="400" y="150" text-anchor="middle" dominant-baseline="middle">发送等待队列：G2、G3</text>
</svg>
<figcaption>图 2：query 收下 G1 的结果就返回，G2、G3 卡在发送上，再也等不到接收方</figcaption>
</figure>

功能正常，测试也能过，但每次调用都留下两个 goroutine。普通 GC 不会回收它们，栈和栈上引用的对象都留着。

修法是让每次发送都有地方放，缓冲区开到和发送次数一样大：

```go
func queryOK(sources []string) string {
	ch := make(chan string, len(sources)) // 发送不再需要等接收方
	for i, s := range sources {
		go func() {
			time.Sleep(time.Duration(i+1) * time.Millisecond)
			ch <- s + " 230.1 V"
		}()
	}
	return <-ch
}
```

没人收的结果留在缓冲区里，goroutine 都退出后，channel 跟着被回收。更进一步，用 context 通知另外两个「不用查了」。

## 六、每个 goroutine，都要说清谁让它退出

| goroutine 在做什么 | 靠什么退出 | 谁负责 |
| --- | --- | --- |
| 算完一件事就结束 | 函数返回；结果有地方放 | 自己 |
| `for v := range ch` 处理数据 | channel 被关闭 | 发送方 |
| 定时采集、后台循环 | `ctx.Done()` | 启动它的人 |
| 读网络连接 | 超时，或连接被关闭 | 连接的持有者 |

后台循环要同时等「活」和「退出通知」，并让外面能确认它真的停了：

```go
func main() {
	ctx, cancel := context.WithCancel(context.Background())
	var wg sync.WaitGroup
	wg.Go(func() {
		tick := time.NewTicker(time.Hour) // 每小时采一次
		defer tick.Stop()
		for {
			select {
			case <-tick.C:
				fmt.Println("采集")
			case <-ctx.Done():
				fmt.Println("采集循环退出")
				return
			}
		}
	})
	cancel()  // 通知退出
	wg.Wait() // 确认已经退出
	fmt.Println("可以安全关闭数据库了")
}
```

```output
采集循环退出
可以安全关闭数据库了
```

`select` 的用法见 [channel 与 select](#/conc/channel)。

## 例子：算清楚漏了多少

`runtime.NumGoroutine()` 返回当前的 goroutine 数。分别调用两个版本，看比开始时多出几个：

```go
func leaked(f func([]string) string, times int) int {
	before := runtime.NumGoroutine()
	for range times {
		f([]string{"网关", "缓存", "数据库"})
	}
	time.Sleep(200 * time.Millisecond) // 等该退出的都退出
	return runtime.NumGoroutine() - before
}

func main() {
	for _, n := range []int{1, 10, 100} {
		fmt.Println(n, "次：", leaked(query, n), leaked(queryOK, n))
	}
}
```

```output
1 次： 2 0
10 次： 20 0
100 次： 200 0
```

每次开 3 个、退出 1 个、剩下 2 个，手算一下线上会怎样（按 Linux 的 2 KB 起步栈，每秒 10 次请求）：

| 时间 | 调用次数 | 泄漏的 goroutine | 光是栈就占 |
| --- | --- | --- | --- |
| 1 分钟 | 600 | 1200 | 2.3 MB |
| 1 小时 | 36,000 | 72,000 | 141 MB |
| 1 天 | 864,000 | 1,728,000 | 3.3 GB |

头一个小时看不出来，所以泄漏常在上线几天后才爆发。`NumGoroutine` 要进监控：**数量跟着流量涨落是正常的，只涨不落就是漏了。**

## 深化：怎么找到漏在哪一行

第一种办法所有版本都有：打印 goroutine 分析，相同调用栈会合并计数，数量异常大的那一组就是嫌疑。

```go
func main() {
	for range 100 {
		query([]string{"网关", "缓存", "数据库"})
	}
	time.Sleep(200 * time.Millisecond)
	pprof.Lookup("goroutine").WriteTo(os.Stdout, 1)
}
```

```output
goroutine profile: total 201
200 @ ...
#	...	main.query.func1+...main.go:...
...
```

200 个停在 `query` 的第一个匿名函数里，直接指向那行发送。缺点是要人来判断：1000 个空闲连接也会排在前面，却不是泄漏。

Go 1.27 转正了专门的泄漏分析 `goroutineleak`（1.26 是实验功能），它借用垃圾回收来判断：goroutine 卡在某个 channel 或锁上，而**所有还能运行的、以及能被它们唤醒的 goroutine 都够不到这个 channel**，那它就永远醒不来。

<figure class="fig">
<svg viewBox="0 0 760 200" class="dg" role="img" aria-label="图 3：左边除了 G2 自己没人够得到 ch，可以断定泄漏；右边 ch 是全局变量，查不出来">
<rect class="bg" x="20" y="12" width="350" height="176" rx="10"/>
<text class="tb" x="36" y="34" dominant-baseline="middle">能查出来</text>
<rect class="b2" x="40" y="56" width="110" height="44" rx="8"/>
<text class="tb" x="95" y="69" text-anchor="middle" dominant-baseline="middle">main</text>
<text class="ts" x="95" y="89" text-anchor="middle" dominant-baseline="middle">可运行</text>
<rect class="b1" x="236" y="56" width="116" height="44" rx="8"/>
<text class="tb" x="294" y="69" text-anchor="middle" dominant-baseline="middle">ch</text>
<text class="ts" x="294" y="89" text-anchor="middle" dominant-baseline="middle">局部变量</text>
<rect class="b4" x="236" y="128" width="116" height="44" rx="8"/>
<text class="tb" x="294" y="141" text-anchor="middle" dominant-baseline="middle">G2</text>
<text class="ts" x="294" y="161" text-anchor="middle" dominant-baseline="middle">等着发送</text>
<line class="ld" x1="294" y1="128" x2="294" y2="100" marker-end="url(#arr)"/>
<text class="ts" x="193" y="78" text-anchor="middle" dominant-baseline="middle">没有引用</text>
<text class="ta" x="40" y="150" dominant-baseline="middle">判定：永远醒不来</text>
<rect class="bg" x="390" y="12" width="350" height="176" rx="10"/>
<text class="tb" x="406" y="34" dominant-baseline="middle">查不出来</text>
<rect class="b2" x="410" y="56" width="110" height="44" rx="8"/>
<text class="tb" x="465" y="69" text-anchor="middle" dominant-baseline="middle">main</text>
<text class="ts" x="465" y="89" text-anchor="middle" dominant-baseline="middle">可运行</text>
<rect class="b1" x="606" y="56" width="116" height="44" rx="8"/>
<text class="tb" x="664" y="69" text-anchor="middle" dominant-baseline="middle">ch</text>
<text class="ts" x="664" y="89" text-anchor="middle" dominant-baseline="middle">全局变量</text>
<rect class="b4" x="606" y="128" width="116" height="44" rx="8"/>
<text class="tb" x="664" y="141" text-anchor="middle" dominant-baseline="middle">G2</text>
<text class="ts" x="664" y="161" text-anchor="middle" dominant-baseline="middle">等着发送</text>
<line class="ld" x1="664" y1="128" x2="664" y2="100" marker-end="url(#arr)"/>
<line class="l" x1="520" y1="78" x2="606" y2="78" marker-end="url(#arr)"/>
<text class="ta" x="410" y="150" dominant-baseline="middle">说不定有人会来收</text>
</svg>
<figcaption>图 3：左边除了 G2 自己没人够得到 ch，可以断定泄漏；右边 ch 是全局变量，查不出来</figcaption>
</figure>

```go
// 示意
// 需要 Go 1.27
pprof.Lookup("goroutineleak").WriteTo(os.Stdout, 1)
// 或者引入 net/http/pprof 后访问 /debug/pprof/goroutineleak
```

它报出来的基本可以直接修，但没报不代表没漏：卡在全局 channel 上、或者 channel 还被某个活着的 goroutine 拿在手里，它都查不出来。后台循环忘了退出也不算，因为定时器还会叫醒它。

测试阶段可以更早拦住：`testing/synctest`（1.25）会等测试里启动的 goroutine 全部退出，都卡死了就判失败，见[测试](#/eng/testing)。

## 常见坑

- **用 `time.Sleep` 等 goroutine 做完**：机器一忙就不够，平时又白等。用 `WaitGroup` 或 channel。本页例子里的 `Sleep` 只是模拟耗时。
- **多个 goroutine 往同一个切片 `append`**：会丢数据。各写各的下标，或者加锁，见[锁与竞态检测](#/conc/sync)。
- **`WaitGroup` 按值传参**：函数里 `Done` 的是副本，外面的 `Wait` 永远等不到。传指针，或者直接用闭包。
- **库函数偷偷开 goroutine**：调用方不知道，也停不掉。要么让调用方自己决定并发，要么提供 `Close`。

## 自测题

> [!QUESTION] `main` 里写了 `go save()` 就返回，数据一定没保存吗？
> 不一定，但没有保证。`save` 可能没开始、做了一半或刚好做完，进程就退出了。要用 `WaitGroup` 或 channel 等它。

> [!QUESTION] 为什么 `wg.Add(1)` 必须写在 `go` 语句前面？
> 写在里面，`Add` 什么时候执行要看调度，主 goroutine 可能先走到 `Wait`，看到 0 就返回。写在前面或用 `wg.Go`，能保证 `Wait` 时已经加上。

> [!QUESTION] 三个数据源取最快的一个，缓冲区开成 1 够不够？
> 不够。第一个结果被收走后，第二个放进缓冲区，第三个仍然没地方放，每次还是漏一个。要开到 `len(sources)`，或者发送时用 `select` 同时监听 `ctx.Done()`。

> [!QUESTION] 同事说 goroutine 初始栈是 2 KB，你在 Windows 上测出来是 8 KB，谁错了？
> 都没错。2 KB 是 Go 代码的最小值，也是 Linux 上的实际值；Windows 每个栈另加 4 KB 给系统用，6 KB 向上取 2 的幂得到 8 KB。

> [!QUESTION] 监控上 goroutine 数从 500 涨到 5 万，怎么判断是不是泄漏？
> 先看流量回落后它降不降，不降就很可疑。再抓 goroutine 分析，看数量最多的那组停在哪一行；1.27 可以直接抓 `goroutineleak`。最后对着那一行问：谁负责让它退出？
