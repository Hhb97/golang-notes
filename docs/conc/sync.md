---
level: 进阶
tags: [数据竞争, Mutex, atomic, race, 内存模型]
summary: 从 counter++ 为什么会少算讲起，学会用锁、原子类型和 -race，并实测三种计数器与读写锁的真实差距。
---

# 锁、原子操作与竞态检测

> [!ABSTRACT] 一句话版本
> - 两个 goroutine 同时访问同一个变量，至少一个在写，又没有同步，就是**数据竞争**，结果没有任何保证。
> - 一组变量要一起改用 `Mutex`；单个数字或整份替换的配置用 `atomic`。**Go 的锁不可重入。**
> - 测试一律加 `-race`：它看的是有没有同步，不用等结果真的算错。

## 一、counter++ 为什么会少算

`n++` 是三步：读出来、加一、写回去。两个 goroutine 的步骤交错，就会丢掉一次：

<figure class="fig">
<svg viewBox="0 0 760 176" class="dg" role="img" aria-label="图 1：G1、G2 都读到 41，各自写回 42，加了两次只多了 1">
<text class="ts" x="175" y="18" text-anchor="middle" dominant-baseline="middle">第 1 步</text>
<text class="ts" x="275" y="18" text-anchor="middle" dominant-baseline="middle">第 2 步</text>
<text class="ts" x="375" y="18" text-anchor="middle" dominant-baseline="middle">第 3 步</text>
<text class="ts" x="475" y="18" text-anchor="middle" dominant-baseline="middle">第 4 步</text>
<text class="ts" x="575" y="18" text-anchor="middle" dominant-baseline="middle">第 5 步</text>
<text class="ts" x="675" y="18" text-anchor="middle" dominant-baseline="middle">第 6 步</text>
<text class="tb" x="20" y="48" dominant-baseline="middle">G1</text>
<rect class="b1" x="128" y="34" width="94" height="28"/>
<text class="ts" x="175" y="48.5" text-anchor="middle" dominant-baseline="middle">读到 41</text>
<rect class="b1" x="328" y="34" width="94" height="28"/>
<text class="ts" x="375" y="48.5" text-anchor="middle" dominant-baseline="middle">算出 42</text>
<rect class="b1" x="528" y="34" width="94" height="28"/>
<text class="ts" x="575" y="48.5" text-anchor="middle" dominant-baseline="middle">写回 42</text>
<text class="tb" x="20" y="90" dominant-baseline="middle">G2</text>
<rect class="b3" x="228" y="76" width="94" height="28"/>
<text class="ts" x="275" y="90.5" text-anchor="middle" dominant-baseline="middle">读到 41</text>
<rect class="b3" x="428" y="76" width="94" height="28"/>
<text class="ts" x="475" y="90.5" text-anchor="middle" dominant-baseline="middle">算出 42</text>
<rect class="b3" x="628" y="76" width="94" height="28"/>
<text class="ts" x="675" y="90.5" text-anchor="middle" dominant-baseline="middle">写回 42</text>
<text class="tb" x="20" y="140" dominant-baseline="middle">内存里的 n</text>
<rect class="b" x="125" y="124" width="100" height="32"/>
<text class="tm" x="175" y="140.5" text-anchor="middle" dominant-baseline="middle">41</text>
<rect class="b" x="225" y="124" width="100" height="32"/>
<text class="tm" x="275" y="140.5" text-anchor="middle" dominant-baseline="middle">41</text>
<rect class="b" x="325" y="124" width="100" height="32"/>
<text class="tm" x="375" y="140.5" text-anchor="middle" dominant-baseline="middle">41</text>
<rect class="b" x="425" y="124" width="100" height="32"/>
<text class="tm" x="475" y="140.5" text-anchor="middle" dominant-baseline="middle">41</text>
<rect class="b" x="525" y="124" width="100" height="32"/>
<text class="tm" x="575" y="140.5" text-anchor="middle" dominant-baseline="middle">42</text>
<rect class="b4" x="625" y="124" width="100" height="32"/>
<text class="tm" x="675" y="140.5" text-anchor="middle" dominant-baseline="middle">42</text>
<text class="ts" x="675" y="168" text-anchor="middle" dominant-baseline="middle">应该是 43</text>
</svg>
<figcaption>图 1：G1、G2 都读到 41，各自写回 42，加了两次只多了 1</figcaption>
</figure>

把三步拆开写，中间主动让出一次，就能稳定重现：

```go
func main() {
	n := 0
	var wg sync.WaitGroup
	for range 10 {
		wg.Go(func() {
			for range 100 {
				old := n
				runtime.Gosched() // 让别的 goroutine 先跑
				n = old + 1
			}
		})
	}
	wg.Wait()
	fmt.Println("应该是 1000，少算了：", n < 1000)
}
```

```output
应该是 1000，少算了： true
```

不拆开也一样会错：8 个 goroutine 各执行 10 万次 `n++`，本机跑了 6 次，结果在 18.5 万到 37.3 万之间，没有一次是 80 万。

比少算更麻烦的是，字符串、切片、接口都占两三个机器字，可能读到「新指针配旧长度」，直接读到不该读的内存。**Java 的引用读写是原子的，不会出现半个引用；Go 只有单个机器字的值才这样。** 所以别相信「无害的数据竞争」。

## 二、用 -race 把它找出来

```go
// 文件：race/main.go
package main

import (
	"fmt"
	"sync"
	"time"
)

func main() {
	total := 0
	var wg sync.WaitGroup
	wg.Go(func() { total++ })
	wg.Go(func() {
		time.Sleep(50 * time.Millisecond) // 特意错开
		total++
	})
	wg.Wait()
	fmt.Println(total)
}
```

```console
# 需要 cgo
$ CGO_ENABLED=1 go run -race ./race
==================
WARNING: DATA RACE
Read at 0x... by goroutine ...:
  main.main.func2()
      ...race/main.go:16 ...
  ...

Previous write at 0x... by goroutine ...:
  main.main.func1()
      ...race/main.go:13 ...
...
==================
2
Found 1 data race(s)
exit status 66
```

两次加一隔了 50 毫秒，结果 2 也是对的，它照样报告。因为它检查的是两次访问之间**有没有同步关系**，而不是碰巧撞上。报告先看两段调用栈：第 16 行的读和第 13 行的写（文件名那行注释也算一行），中间缺一把锁。

它只能发现**真的执行到**的代码，所以要靠测试覆盖。官方文档给的开销是内存 5～10 倍、耗时 2～20 倍，适合放在 CI 里（`go test -race ./...`），不适合全量上生产。它需要 cgo，构建机上要有 C 编译器。

## 三、Mutex 与 RWMutex

锁和它保护的字段放在一起，方法用指针接收者，`defer` 解锁：

```go
type Usage struct {
	mu  sync.Mutex // 保护下面的 kwh
	kwh map[string]float64
}

func NewUsage() *Usage { return &Usage{kwh: map[string]float64{}} }

func (u *Usage) Add(id string, v float64) {
	u.mu.Lock()
	defer u.mu.Unlock()
	u.kwh[id] += v
}

func (u *Usage) Get(id string) float64 {
	u.mu.Lock() // 读也要加锁
	defer u.mu.Unlock()
	return u.kwh[id]
}

func main() {
	u := NewUsage()
	var wg sync.WaitGroup
	for range 100 {
		wg.Go(func() { u.Add("M1", 0.5) })
	}
	wg.Wait()
	fmt.Println(u.Get("M1"))
}
```

```output
50
```

| | `synchronized` | `ReentrantLock` | `sync.Mutex` |
| --- | --- | --- | --- |
| 同一线程重复加锁 | 可以 | 可以 | **死锁** |
| 解锁 | 自动 | `finally` 里手动 | `defer` 手动 |
| 谁能解锁 | 持有者 | 持有者 | 任何 goroutine |
| 等锁时能超时、中断 | 不能 | 能 | 不能，只有 `TryLock` |
| 条件等待 | `wait/notify` | `Condition` | `sync.Cond`，多数时候用 channel |

不可重入最容易踩：加了锁的方法去调另一个加锁的方法。

```go
// 运行时出错
func (u *Usage) Report(id string) string {
	u.mu.Lock()
	defer u.mu.Unlock()
	return fmt.Sprintf("%s %.1f", id, u.Get(id)) // Get 又要加同一把锁
}

func main() { fmt.Println(NewUsage().Report("M1")) }
```

```output
fatal error: all goroutines are asleep - deadlock!
...
```

改法是拆出一个不加锁的内部方法，比如 `getLocked`，名字写明「调用前必须已经拿到锁」。

`RWMutex` 允许多个读者同时进来（`RLock`），写者独占。听起来总是更好，实测却不是。8 个 goroutine 读写同一个 `map`，每次操作的平均耗时：

| 持锁期间做的事 | 写的比例 | Mutex | RWMutex |
| --- | --- | --- | --- |
| 访问 1 次 `map` | 0 | 53 ns | 56 ns |
| 访问 1 次 `map` | 10% | 80 ns | 83 ns |
| 访问 1 次 `map` | 100% | 86 ns | **109 ns** |
| 访问 1000 次 | 0 | 10.2 µs | **0.9 µs** |
| 访问 1000 次 | 10% | 7.0 µs | **3.9 µs** |
| 访问 1000 次 | 50% | 5.7 µs | 6.5 µs |

读者进出都要改同一个计数器，持锁很短时，这个开销抵消了并行的好处。**只有「读得久、写得少」才换 `RWMutex`**，否则用 `Mutex`。另外，持有读锁时不能再 `Lock` 升级成写锁，会把自己锁死。

> [!NOTE] 本页实测环境
> Go 1.25.1、Windows、28 逻辑核，每项测 5～7 次取中位数。多核争抢的数字波动较大，看倍数，不要看个位。

## 四、atomic：一个值就不用锁

`atomic.Int64`、`atomic.Bool` 这些类型（1.19 起）对应 Java 的 `AtomicLong`、`AtomicBoolean`，零值直接能用。更有用的是 `atomic.Pointer`，适合**整份替换**的配置热更新：

```go
type Config struct {
	Interval time.Duration
	Limit    float64
}

func main() {
	var cfg atomic.Pointer[Config]
	cfg.Store(&Config{Interval: 15 * time.Second, Limit: 235.4})

	snap := cfg.Load() // 处理一次请求时只取一次
	cfg.Store(&Config{Interval: 5 * time.Second, Limit: 242})

	fmt.Println("旧请求：", snap.Interval, snap.Limit)
	fmt.Println("新请求：", cfg.Load().Interval, cfg.Load().Limit)
}
```

```output
旧请求： 15s 235.4
新请求： 5s 242
```

读的一方不会被卡住，也不会看到「新的间隔配旧的上限」。前提是 **`Store` 之后不再改那个对象**，要改就复制一份新的再换上去。

两个原子变量各自是原子的，合起来不是。「余额减少、流水加一」必须同时成立时，用锁。

## 五、sync 包里的其他工具

`sync.OnceValue`（1.21 起）把「只初始化一次」包成函数，相当于 Java 的静态内部类单例：

```go
func main() {
	var loads atomic.Int64
	tariff := sync.OnceValue(func() float64 {
		loads.Add(1) // 假装在读电价表
		return 0.52
	})
	var wg sync.WaitGroup
	for range 10 {
		wg.Go(func() { tariff() })
	}
	wg.Wait()
	fmt.Println("电价", tariff(), "，加载次数", loads.Load())
}
```

```output
电价 0.52 ，加载次数 1
```

| 工具 | 适合 | 不适合 |
| --- | --- | --- |
| `sync.Once` | 只执行一次，没有返回值 | 失败后想重试：出错也算执行过了 |
| `sync.Map` | 键写一次、读很多次；或各 goroutine 各管各的键 | 普通场景：没有类型检查，也不能和别的字段一起保证一致，用 `map` 加锁 |
| `sync.Pool` | 复用频繁分配的临时缓冲区 | 当连接池用：里面的对象随时可能被 GC 清掉 |

`Pool` 取出来的对象带着上次的内容，用之前要清空，见[性能](#/eng/performance)。

## 六、happens-before：什么时候一定看得到

一个 goroutine 写了变量，另一个什么时候保证能看到？按 Go 内存模型，要有一条同步关系连着：

| 先发生的 | 后发生的 |
| --- | --- |
| `go` 语句 | 新 goroutine 开始执行 |
| 向 channel 发送 | 对应的接收完成 |
| 关闭 channel | 因关闭而返回的接收 |
| 从**无缓冲** channel 接收 | 对应的发送完成 |
| `Unlock` | 之后的 `Lock` 返回 |
| `wg.Done` | 它放行的 `Wait` 返回 |
| 原子写 | 读到这个值的原子读 |

<figure class="fig">
<svg viewBox="0 0 760 166" class="dg" role="img" aria-label="图 2：左边的写和读之间有 channel 连着，一定读到 0.52；右边没有，读到什么都有可能">
<rect class="bg" x="20" y="12" width="350" height="146" rx="10"/>
<text class="tb" x="36" y="34" dominant-baseline="middle">有同步</text>
<rect class="b1" x="40" y="52" width="130" height="32"/>
<text class="ts" x="105" y="68.5" text-anchor="middle" dominant-baseline="middle">price = 0.52</text>
<rect class="b2" x="40" y="110" width="130" height="32"/>
<text class="ts" x="105" y="126.5" text-anchor="middle" dominant-baseline="middle">ready &lt;- true</text>
<rect class="b2" x="220" y="52" width="130" height="32"/>
<text class="ts" x="285" y="68.5" text-anchor="middle" dominant-baseline="middle">&lt;-ready</text>
<rect class="b1" x="220" y="110" width="130" height="32"/>
<text class="ts" x="285" y="126.5" text-anchor="middle" dominant-baseline="middle">读 price</text>
<line class="l" x1="105" y1="84" x2="105" y2="110" marker-end="url(#arr)"/>
<line class="la" x1="170" y1="126" x2="220" y2="72" marker-end="url(#arr-a)"/>
<line class="l" x1="285" y1="84" x2="285" y2="110" marker-end="url(#arr)"/>
<rect class="bg" x="390" y="12" width="350" height="146" rx="10"/>
<text class="tb" x="406" y="34" dominant-baseline="middle">没有同步</text>
<rect class="b1" x="410" y="52" width="130" height="32"/>
<text class="ts" x="475" y="68.5" text-anchor="middle" dominant-baseline="middle">price = 0.52</text>
<rect class="b4" x="410" y="110" width="130" height="32"/>
<text class="ts" x="475" y="126.5" text-anchor="middle" dominant-baseline="middle">done = true</text>
<rect class="b4" x="590" y="52" width="130" height="32"/>
<text class="ts" x="655" y="68.5" text-anchor="middle" dominant-baseline="middle">for !done { }</text>
<rect class="b1" x="590" y="110" width="130" height="32"/>
<text class="ts" x="655" y="126.5" text-anchor="middle" dominant-baseline="middle">读 price</text>
<line class="l" x1="475" y1="84" x2="475" y2="110" marker-end="url(#arr)"/>
<line class="ld" x1="540" y1="126" x2="590" y2="72"/>
<line class="l" x1="655" y1="84" x2="655" y2="110" marker-end="url(#arr)"/>
</svg>
<figcaption>图 2：左边的写和读之间有 channel 连着，一定读到 0.52；右边没有，读到什么都有可能</figcaption>
</figure>

右边不仅可能读到旧价格，循环还可能永远不结束，因为编译器可以认为 `done` 没人改。Go 没有 `volatile` 关键字，**原子类型的语义就等同于 Java 的 `volatile`**。注意表里没有「goroutine 结束」：退出本身不构成同步，所以才需要 `WaitGroup`。

## 例子：三种计数器差多少

同一个需求，统计上报条数，三种写法：

```go
func byMutex(g, n int) (total int) {
	var mu sync.Mutex
	var wg sync.WaitGroup
	for range g {
		wg.Go(func() {
			for range n {
				mu.Lock()
				total++
				mu.Unlock()
			}
		})
	}
	wg.Wait()
	return total
}

func byAtomic(g, n int) int {
	var total atomic.Int64
	var wg sync.WaitGroup
	for range g {
		wg.Go(func() {
			for range n {
				total.Add(1)
			}
		})
	}
	wg.Wait()
	return int(total.Load())
}
```

```go
func byChan(g, n int) (total int) {
	ch := make(chan int, 128)
	var wg sync.WaitGroup
	for range g {
		wg.Go(func() {
			for range n {
				ch <- 1
			}
		})
	}
	go func() { wg.Wait(); close(ch) }()
	for v := range ch { // 只有这里改 total，不用锁
		total += v
	}
	return total
}

func main() { fmt.Println(byMutex(8, 1000), byAtomic(8, 1000), byChan(8, 1000)) }
```

```output
8000 8000 8000
```

结果都对，平均每加一次的耗时（总耗时 ÷ 总次数）：

| 写法 | 1 个 goroutine | 8 个 | 64 个 |
| --- | --- | --- | --- |
| `atomic.Int64` | 8.7 ns | 24 ns | 19 ns |
| `Mutex` | 15 ns | 84 ns | 88 ns |
| channel，缓冲 128 | 76 ns | 146 ns | 306 ns |
| channel，无缓冲 | 242 ns | 460 ns | 472 ns |

两个结论。第一，**单个计数器用 `atomic`**，带缓冲的 channel 也要慢 6～16 倍，它是用来交接数据的。第二，8 个 goroutine 一起加，每次反而比 1 个更慢：大家在抢同一块内存。真要快，就让每个 goroutine 先加自己的局部变量，最后合并一次。

也别过度优化：每秒 1 万次请求，每次加锁多花 84 ns，一秒总共不到 1 毫秒。

## 深化：Mutex 的正常模式与饥饿模式

锁被释放时，排队的 G2 被唤醒，可这时刚跑来的 G9 正在 CPU 上，往往先抢到手。这是**正常模式**：允许插队，吞吐高，但 G2 可能一直抢不到。

所以 `internal/sync/mutex.go` 里定了一条线：**等待超过 1 毫秒还没拿到，锁就切到饥饿模式**，`Unlock` 直接把锁交给队头，新来的不抢也不自旋，老实排到队尾。

<figure class="fig">
<svg viewBox="0 0 760 218" class="dg" role="img" aria-label="图 3：正常模式下 G9 能插队；G2 等满 1 毫秒后切到饥饿模式，锁直接交给队头">
<text class="tb" x="20" y="20" dominant-baseline="middle">正常模式</text>
<rect class="b" x="20" y="36" width="130" height="44" rx="8"/>
<text class="tb" x="85" y="49" text-anchor="middle" dominant-baseline="middle">G1</text>
<text class="ts" x="85" y="69" text-anchor="middle" dominant-baseline="middle">Unlock</text>
<rect class="b3" x="290" y="36" width="190" height="44" rx="8"/>
<text class="tb" x="385" y="49" text-anchor="middle" dominant-baseline="middle">G9 刚到，正在 CPU 上</text>
<text class="ts" x="385" y="69" text-anchor="middle" dominant-baseline="middle">抢到锁</text>
<rect class="b4" x="560" y="36" width="180" height="44" rx="8"/>
<text class="tb" x="650" y="49" text-anchor="middle" dominant-baseline="middle">G2 被唤醒</text>
<text class="ts" x="650" y="69" text-anchor="middle" dominant-baseline="middle">没抢到，回到队头</text>
<line class="l" x1="150" y1="58" x2="290" y2="58" marker-end="url(#arr)"/>
<line class="ld" x1="560" y1="58" x2="480" y2="58" marker-end="url(#arr)"/>
<text class="ts" x="220" y="46" text-anchor="middle" dominant-baseline="middle">放开锁</text>
<text class="tb" x="20" y="126" dominant-baseline="middle">饥饿模式（G2 已等 1.3 ms）</text>
<rect class="b" x="20" y="142" width="130" height="44" rx="8"/>
<text class="tb" x="85" y="155" text-anchor="middle" dominant-baseline="middle">G1</text>
<text class="ts" x="85" y="175" text-anchor="middle" dominant-baseline="middle">Unlock</text>
<rect class="b2" x="290" y="142" width="190" height="44" rx="8"/>
<text class="tb" x="385" y="155" text-anchor="middle" dominant-baseline="middle">G2（队头）</text>
<text class="ts" x="385" y="175" text-anchor="middle" dominant-baseline="middle">直接得到锁</text>
<rect class="b" x="560" y="142" width="180" height="44" rx="8"/>
<text class="tb" x="650" y="155" text-anchor="middle" dominant-baseline="middle">G9 刚到</text>
<text class="ts" x="650" y="175" text-anchor="middle" dominant-baseline="middle">排到队尾</text>
<line class="la" x1="150" y1="164" x2="290" y2="164" marker-end="url(#arr-a)"/>
<text class="ta" x="220" y="152" text-anchor="middle" dominant-baseline="middle">移交</text>
<text class="ts" x="380" y="206" text-anchor="middle" dominant-baseline="middle">G2 等了超过 1 ms，队里也还有别人，所以模式保持不变</text>
</svg>
<figcaption>图 3：正常模式下 G9 能插队；G2 等满 1 毫秒后切到饥饿模式，锁直接交给队头</figcaption>
</figure>

拿到锁的 goroutine 发现自己是队里最后一个，或者只等了不到 1 毫秒，就切回正常模式。因为饥饿模式每次都要切换 goroutine，慢得多，只用来救急。

Java 的 `ReentrantLock` 要在创建时选公平还是非公平，Go 是自动切换，没有参数可调。对写代码的人来说，要记住的是：**持锁期间不要做 IO**。一次 200 毫秒的网络请求放在锁里，后面所有人都要等。

## 常见坑

- **锁被拷贝**：方法用了值接收者，每次调用锁的都是副本，等于没锁。`go vet` 能查出来：

```go
// 文件：stat/stat.go
package stat

import "sync"

// Counter 统计上报条数。
type Counter struct {
	mu sync.Mutex
	n  int
}

// Inc 的接收者应该是 *Counter。
func (c Counter) Inc() {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.n++
}
```

```console
$ go vet ./stat
# app/stat
stat/stat.go:13:9: Inc passes lock by value: app/stat.Counter contains sync.Mutex
```

- **只给写加锁，读不加**：读写同时发生一样是数据竞争。`map` 还会直接让进程崩溃，见 [map](#/core/map)。
- **把内部的 `map` 或切片直接返回**：锁已经放开了，调用方还在读同一份数据。返回副本，例如 `maps.Clone`。
- **两把锁加锁顺序不一致**：A 先锁账户再锁电表，B 反过来，就会互相等。全局约定一个顺序。
- **忘了解锁的提前返回**：中间 `return` 或 panic 会让锁永远不放。默认用 `defer`，确实要缩短持锁时间时，把那一段抽成小函数。

## 自测题

> [!QUESTION] `-race` 跑了一遍没报告，能说明没有数据竞争吗？
> 不能，只说明这次执行到的代码里没发现。没覆盖到的分支、没并发起来的路径都看不到。它报出来的则基本都是真问题。

> [!QUESTION] 图 1 里两次加一，`n` 从 41 变成 42。换成 `atomic.Int64` 的 `Add(1)`，为什么就是 43？
> `Add` 把读、加、写合成一条不可分割的操作，G2 只能在 G1 写回 42 之后才读，得到 43。改成 `Store(Load() + 1)` 则没有用，中间仍然能插进来。

> [!QUESTION] 配置每分钟改一次，每秒读 10 万次，用 `Mutex`、`RWMutex` 还是 `atomic.Pointer`？
> `atomic.Pointer`。读只是一次原子加载，互不影响。`RWMutex` 的读者也要改同一个计数器，读得这么短，几乎没有优势。

> [!QUESTION] 持有 `Mutex` 的方法里要调用另一个也加锁的方法，怎么办？
> Go 的锁不可重入，直接调会死锁。把公共逻辑抽成不加锁的内部方法，由外层的公开方法统一加锁。

> [!QUESTION] 正常模式已经允许插队了，为什么不一直用饥饿模式保证公平？
> 饥饿模式每次都要把锁交给一个睡着的 goroutine，等它醒来才能继续，锁空着的时间变长。正常模式让正在 CPU 上的直接拿走，吞吐高得多，所以只在有人等满 1 毫秒时才切换。
