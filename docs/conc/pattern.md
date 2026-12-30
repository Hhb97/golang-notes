---
level: 进阶
tags: [工作池, 流水线, 限流, 背压, 优雅停止]
summary: 只用标准库写出工作池、信号量、出错即取消、流水线和令牌桶，讲清谁关 channel、怎么停、并发数怎么定。
---

# 并发模式：工作池、流水线与限流

> [!ABSTRACT] 一句话版本
> - goroutine 很便宜，下游不便宜。并发模式的核心是**给同时干活的数量设上限**。
> - 谁发送谁关闭 channel；有多个发送者时，等他们全部结束后由一个人关。
> - 任何往 channel 里发送的地方，都要想好「没人收了怎么办」：要么 `select` 上 `ctx.Done()`，要么留够缓冲。

## 一、固定工作池

一万块表要读，网关只允许 3 个连接。直接 `go` 一万次，goroutine 不是问题，网关会被打垮。最直接的办法是固定 3 个工人，从同一个 channel 里领活：

```go
// collect 用固定数量的工人读表，结果按原来的顺序返回。
func collect(ids []int, workers int, read func(int) int) []int {
	jobs := make(chan int, 4) // 里面放下标
	out := make([]int, len(ids))
	var wg sync.WaitGroup
	for range workers {
		wg.Go(func() {
			for i := range jobs { // 关闭并取空后自动退出
				out[i] = read(ids[i])
			}
		})
	}
	for i := range ids {
		jobs <- i // 队列满了就在这里等
	}
	close(jobs)
	wg.Wait()
	return out
}

func main() {
	ids := []int{11, 12, 13, 14, 15, 16, 17, 18, 19, 20}
	fmt.Println(collect(ids, 3, func(id int) int { return id * 100 }))
}
```

```output
[1100 1200 1300 1400 1500 1600 1700 1800 1900 2000]
```

<figure class="fig">
<svg viewBox="0 0 760 200" class="dg" role="img" aria-label="图 1：3 个工人各忙一个，队列 4 格已满，提交第 8 个任务的人被挡在外面，压力就这样传回了上游">
<rect class="b4" x="20" y="78" width="130" height="44" rx="8"/>
<text class="tb" x="85" y="91" text-anchor="middle" dominant-baseline="middle">提交任务 8</text>
<text class="ts" x="85" y="111" text-anchor="middle" dominant-baseline="middle">等在 jobs &lt;- 8</text>
<line class="ld" x1="150" y1="100" x2="214" y2="100" marker-end="url(#arr)"/>
<text class="tb" x="220" y="56" dominant-baseline="middle">jobs（容量 4）</text>
<rect class="b3" x="220" y="78" width="55" height="44"/>
<text class="tm" x="247.5" y="100.5" text-anchor="middle" dominant-baseline="middle">7</text>
<rect class="b3" x="275" y="78" width="55" height="44"/>
<text class="tm" x="302.5" y="100.5" text-anchor="middle" dominant-baseline="middle">6</text>
<rect class="b3" x="330" y="78" width="55" height="44"/>
<text class="tm" x="357.5" y="100.5" text-anchor="middle" dominant-baseline="middle">5</text>
<rect class="b3" x="385" y="78" width="55" height="44"/>
<text class="tm" x="412.5" y="100.5" text-anchor="middle" dominant-baseline="middle">4</text>
<line class="l" x1="440" y1="100" x2="474" y2="100"/>
<line class="l" x1="474" y1="100" x2="474" y2="38"/>
<line class="l" x1="474" y1="38" x2="520" y2="38" marker-end="url(#arr)"/>
<line class="l" x1="440" y1="100" x2="520" y2="100" marker-end="url(#arr)"/>
<line class="l" x1="440" y1="100" x2="474" y2="100"/>
<line class="l" x1="474" y1="100" x2="474" y2="162"/>
<line class="l" x1="474" y1="162" x2="520" y2="162" marker-end="url(#arr)"/>
<rect class="b2" x="520" y="16" width="200" height="44" rx="8"/>
<text class="tb" x="620" y="29" text-anchor="middle" dominant-baseline="middle">工人 A</text>
<text class="ts" x="620" y="49" text-anchor="middle" dominant-baseline="middle">正在读第 1 块</text>
<rect class="b2" x="520" y="78" width="200" height="44" rx="8"/>
<text class="tb" x="620" y="91" text-anchor="middle" dominant-baseline="middle">工人 B</text>
<text class="ts" x="620" y="111" text-anchor="middle" dominant-baseline="middle">正在读第 2 块</text>
<rect class="b2" x="520" y="140" width="200" height="44" rx="8"/>
<text class="tb" x="620" y="153" text-anchor="middle" dominant-baseline="middle">工人 C</text>
<text class="ts" x="620" y="173" text-anchor="middle" dominant-baseline="middle">正在读第 3 块</text>
<text class="ts" x="220" y="144" dominant-baseline="middle">先进先出，下一个取走 4</text>
</svg>
<figcaption>图 1：3 个工人各忙一个，队列 4 格已满，提交第 8 个任务的人被挡在外面，压力就这样传回了上游</figcaption>
</figure>

这就是**背压**：下游慢了，上游自然被拖慢，内存不会涨。队列只用来吸收短时间的波动，加大队列不会让系统变快，只会让任务排得更久。

对应到 Java，就是核心线程数等于最大线程数、配 `ArrayBlockingQueue` 的 `ThreadPoolExecutor`。`jobs <- i` 会阻塞，Java 默认则是抛 `RejectedExecutionException`。队列满时有几种选择：

| 策略 | 写法 | 适合 |
| --- | --- | --- |
| 等 | `jobs <- j` | 批处理、补采历史数据 |
| 等一会儿 | `select` 加 `ctx.Done()` | 接口请求 |
| 丢掉新的 | `select` 加 `default` | 实时曲线、调试日志 |
| 直接报错 | `default` 里返回错误 | 对外服务，返回 429 或 503 |

```go
queue := make(chan int, 3)
dropped := 0
for v := range 5 { // 没有人在取
	select {
	case queue <- v:
	default:
		dropped++
	}
}
fmt.Println("收下", len(queue), "丢掉", dropped)
```

```output
收下 3 丢掉 2
```

## 二、信号量：只限数量，不养工人

任务零散、不好统一放进一个队列时，用带缓冲的 channel 当信号量：放得进去才能开工，干完取出来。

```go
func main() {
	sem := make(chan struct{}, 3) // 容量就是并发上限
	var mu sync.Mutex
	running, peak := 0, 0
	count := func(d int) { mu.Lock(); running += d; peak = max(peak, running); mu.Unlock() }
	var wg sync.WaitGroup
	for range 20 {
		sem <- struct{}{} // 先占名额，再开 goroutine
		wg.Go(func() {
			defer func() { <-sem }()
			count(1)
			time.Sleep(2 * time.Millisecond)
			count(-1)
		})
	}
	wg.Wait()
	fmt.Println("同时运行没超过 3 个：", peak <= 3)
}
```

```output
同时运行没超过 3 个： true
```

占名额要放在 `go` **外面**。放进 goroutine 里面，并发数是限住了，可一万个 goroutine 和它们抓住的数据已经全堆在内存里。它对应 Java 的 `Semaphore`；Java 虚拟线程的推荐做法也是这样，不要拿线程池去限流。

## 三、第一个错误就取消其余

读 5 块表凑一份报表，一块失败，报表就出不来，其余的没必要读完。需要三件事：等所有人、记住第一个错误、出错时取消。

```go
// Group 等一组任务，第一个错误会取消其余的。
type Group struct {
	wg     sync.WaitGroup
	once   sync.Once
	err    error
	cancel context.CancelCauseFunc
}

func NewGroup(ctx context.Context) (*Group, context.Context) {
	ctx, cancel := context.WithCancelCause(ctx)
	return &Group{cancel: cancel}, ctx
}

func (g *Group) Go(f func() error) {
	g.wg.Go(func() {
		if err := f(); err != nil {
			g.once.Do(func() { g.err = err; g.cancel(err) })
		}
	})
}

func (g *Group) Wait() error {
	g.wg.Wait()
	g.cancel(nil) // 全部成功也要释放 ctx
	return g.err
}

func main() {
	g, ctx := NewGroup(context.Background())
	var canceled atomic.Int64
	start := time.Now()
	for id := 1; id <= 5; id++ {
		g.Go(func() error {
			if id == 3 {
				return errors.New("M3 无响应")
			}
			select {
			case <-time.After(10 * time.Second): // 读得很慢
				return nil
			case <-ctx.Done():
				canceled.Add(1)
				return ctx.Err()
			}
		})
	}
	fmt.Println(g.Wait(), "| 被取消", canceled.Load(), "个")
	fmt.Println("没有等满 10 秒：", time.Since(start) < 5*time.Second)
}
```

```output
M3 无响应 | 被取消 4 个
没有等满 10 秒： true
```

后面四个也返回了错误（`context canceled`），但 `once` 保证留下的是真正的原因。这就是官方扩展库 `golang.org/x/sync/errgroup` 的核心，实际项目直接用它：

```go
// 示意
g, ctx := errgroup.WithContext(ctx)
g.SetLimit(3) // 顺便限制并发，满了 g.Go 会阻塞
g.Go(func() error { return read(ctx, id) })
err := g.Wait()
```

取消要靠任务自己响应，见 [context](#/conc/context)。

## 四、流水线与扇入扇出

处理分几步、每步速度不同，就拆成几段，用 channel 连起来。慢的那段多开几个 goroutine（扇出），结果再汇到一个 channel（扇入）。

<figure class="fig">
<svg viewBox="0 0 760 190" class="dg" role="img" aria-label="图 2：每个 channel 只有一方负责关闭；out 有 3 个发送者">
<rect class="b1" x="20" y="72" width="130" height="46" rx="8"/>
<text class="tb" x="85" y="86" text-anchor="middle" dominant-baseline="middle">source</text>
<text class="ts" x="85" y="106" text-anchor="middle" dominant-baseline="middle">发完关闭 raw</text>
<line class="l" x1="150" y1="95" x2="270" y2="95" marker-end="url(#arr)"/>
<text class="tm" x="178" y="80" dominant-baseline="middle">raw</text>
<rect class="b2" x="270" y="14" width="130" height="40" rx="8"/>
<text class="tb" x="335" y="34.5" text-anchor="middle" dominant-baseline="middle">decode 1</text>
<rect class="b2" x="270" y="75" width="130" height="40" rx="8"/>
<text class="tb" x="335" y="95.5" text-anchor="middle" dominant-baseline="middle">decode 2</text>
<rect class="b2" x="270" y="136" width="130" height="40" rx="8"/>
<text class="tb" x="335" y="156.5" text-anchor="middle" dominant-baseline="middle">decode 3</text>
<line class="l" x1="230" y1="95" x2="230" y2="34"/>
<line class="l" x1="230" y1="95" x2="230" y2="156"/>
<line class="l" x1="230" y1="34" x2="270" y2="34" marker-end="url(#arr)"/>
<line class="l" x1="230" y1="156" x2="270" y2="156" marker-end="url(#arr)"/>
<line class="l" x1="400" y1="34" x2="460" y2="34"/>
<line class="l" x1="460" y1="34" x2="460" y2="156"/>
<line class="l" x1="460" y1="156" x2="400" y2="156"/>
<line class="l" x1="400" y1="95" x2="580" y2="95" marker-end="url(#arr)"/>
<text class="tm" x="500" y="80" dominant-baseline="middle">out</text>
<rect class="b3" x="580" y="72" width="160" height="46" rx="8"/>
<text class="tb" x="660" y="86" text-anchor="middle" dominant-baseline="middle">汇总</text>
<text class="ts" x="660" y="106" text-anchor="middle" dominant-baseline="middle">for range 到关闭</text>
<text class="ts" x="480" y="160" dominant-baseline="middle">wg.Wait() 之后 close(out)</text>
</svg>
<figcaption>图 2：每个 channel 只有一方负责关闭；out 有 3 个发送者，所以由等待他们的那个 goroutine 来关</figcaption>
</figure>

```go
func source(ctx context.Context, n int) <-chan int {
	raw := make(chan int)
	go func() {
		defer close(raw) // 只有我发送，所以我来关
		for i := 1; i <= n; i++ {
			select {
			case raw <- i:
			case <-ctx.Done(): // 下游不收了，别卡在这里
				return
			}
		}
	}()
	return raw
}

func decode(ctx context.Context, raw <-chan int, workers int) <-chan int {
	out := make(chan int)
	var wg sync.WaitGroup
	for range workers {
		wg.Go(func() {
			for v := range raw {
				select {
				case out <- v * 10:
				case <-ctx.Done():
					return
				}
			}
		})
	}
	go func() { wg.Wait(); close(out) }() // 发送者全部结束后，关一次
	return out
}

func main() {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel() // 提前退出时，让上游都停下
	sum := 0
	for v := range decode(ctx, source(ctx, 100), 3) {
		sum += v
	}
	fmt.Println(sum)
}
```

```output
50500
```

核对：(1 + 2 + … + 100) × 10 = 50500。3 个工人的输出顺序不固定，求和不受影响；要保序就带上下标。

别为了「优雅」硬拆流水线。本机实测，无缓冲 channel 交接一次约 130 纳秒（单个 P）。一段的活儿如果只是加减乘除，写在一个循环里更快也更好懂。

## 五、停下来：排空还是丢弃

服务要重启，队列里还有活儿。标准顺序是：**先停止接收 → 关闭队列 → 等工人干完，但有时限**。

```go
// drain 关闭队列并等工人做完；超过 ctx 的期限就不等了。
func drain(ctx context.Context, jobs chan int, wg *sync.WaitGroup) error {
	close(jobs)
	done := make(chan struct{})
	go func() { wg.Wait(); close(done) }()
	select {
	case <-done:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

func try(cost, limit time.Duration) {
	jobs := make(chan int, 6)
	var wg sync.WaitGroup
	for range 2 {
		wg.Go(func() {
			for range jobs {
				time.Sleep(cost)
			}
		})
	}
	for i := range 6 {
		jobs <- i
	}
	ctx, cancel := context.WithTimeout(context.Background(), limit)
	defer cancel()
	fmt.Println("每个", cost, "，限时", limit, "：", drain(ctx, jobs, &wg))
}

func main() {
	try(5*time.Millisecond, 5*time.Second)         // 6 个活、2 个工人，约 15 ms
	try(500*time.Millisecond, 50*time.Millisecond) // 要 1.5 s，等不及
}
```

```output
每个 5ms ，限时 5s ： <nil>
每个 500ms ，限时 50ms ： context deadline exceeded
```

`close` 之后队列里剩的还能取到，这就是「排空」。要丢弃，就让工人同时监听 `ctx.Done()`。计费这类不能丢的数据，超时后应该把剩下的存盘，而不是无限等：容器平台到点会强制杀进程。HTTP 服务的停法见[优雅退出](#/app/http)。

## 六、合并重复请求

电价缓存刚过期，50 个请求同时去查同一条电价，数据库就挨了 50 次。让第一个去查，其余的等它的结果，叫 singleflight：

```go
type call struct {
	done chan struct{}
	val  string
}

type Flight struct {
	mu sync.Mutex
	m  map[string]*call
}

func (f *Flight) Do(key string, load func() string) string {
	f.mu.Lock()
	if c, ok := f.m[key]; ok { // 已经有人在查，等他
		f.mu.Unlock()
		<-c.done
		return c.val
	}
	c := &call{done: make(chan struct{})}
	f.m[key] = c
	f.mu.Unlock()

	c.val = load()
	f.mu.Lock()
	delete(f.m, key) // 只合并「同时」的请求，它不是缓存
	f.mu.Unlock()
	close(c.done)
	return c.val
}

func main() {
	f := &Flight{m: map[string]*call{}}
	var loads atomic.Int64
	var wg sync.WaitGroup
	for range 50 {
		wg.Go(func() {
			f.Do("峰段", func() string {
				loads.Add(1)
				time.Sleep(300 * time.Millisecond)
				return "1.2 元"
			})
		})
	}
	wg.Wait()
	fmt.Println("50 个请求，实际查询", loads.Load(), "次")
}
```

```output
50 个请求，实际查询 1 次
```

这个版本没处理 `load` 发生 panic 的情况，等的人会永远卡住。实际项目用 `golang.org/x/sync/singleflight`。

## 例子：令牌桶一步步算

限并发管的是「同时几个」，限速管的是「每秒几个」。匀速发送用 `time.NewTicker` 就够；要允许短时突发，用令牌桶：每秒生成 10 个令牌，桶里最多存 3 个，来一个请求拿走一个，拿不到就拒绝。

不需要后台 goroutine 定时加令牌，请求来的时候按经过的时间补上即可：

```go
type Bucket struct {
	rate, burst, tokens float64
	last                time.Time
}

func (b *Bucket) Allow(now time.Time) bool {
	b.tokens = min(b.burst, b.tokens+now.Sub(b.last).Seconds()*b.rate)
	b.last = now
	if b.tokens < 1 {
		return false
	}
	b.tokens--
	return true
}

func main() {
	t0 := time.Now()
	b := &Bucket{rate: 10, burst: 3, tokens: 3, last: t0}
	for _, ms := range []int{0, 0, 0, 0, 50, 100, 150, 1000} {
		ok := b.Allow(t0.Add(time.Duration(ms) * time.Millisecond))
		fmt.Printf("%4d ms 放行=%-5t 剩 %.1f\n", ms, ok, b.tokens)
	}
}
```

```output
   0 ms 放行=true  剩 2.0
   0 ms 放行=true  剩 1.0
   0 ms 放行=true  剩 0.0
   0 ms 放行=false 剩 0.0
  50 ms 放行=false 剩 0.5
 100 ms 放行=true  剩 0.0
 150 ms 放行=false 剩 0.5
1000 ms 放行=true  剩 2.0
```

| 时刻 | 补多少 | 补完 | 结果 | 剩 |
| --- | --- | --- | --- | --- |
| 0（连来 4 个） | 0 | 3 | 前 3 个放行，第 4 个拒绝 | 0 |
| 50 ms | 0.05 × 10 = 0.5 | 0.5 | 不够 1，拒绝 | 0.5 |
| 100 ms | 0.5 | 1.0 | 放行 | 0 |
| 150 ms | 0.5 | 0.5 | 拒绝 | 0.5 |
| 1000 ms | 0.85 × 10 = 8.5 | min(3, 9.0) = **3** | 放行 | 2 |

把 `now` 当参数传进来，测试就不用真的等，结果每次都一样。必须依赖真实时钟的代码，可以用 1.25 的 `testing/synctest`，见[测试](#/eng/testing)。多个 goroutine 共用时，`Allow` 要加锁。

## 深化：并发数怎么定

先分清活儿的类型。

**等 I/O 的活儿**用排队论里的利特尔法则：同时在处理的数量 = 每秒完成数 × 每个耗时。下游每次 20 毫秒，想要每秒 500 次，并发就是 500 × 0.02 = **10**。

再多有没有用？用一个最多同时处理 10 个、每个 20 毫秒的假下游实测（Go 1.25.1、Windows、28 逻辑核）：

| 我方并发 | 每秒完成 | 中位耗时 | 99% 耗时 |
| --- | --- | --- | --- |
| 1 | 49 | 20.3 ms | 21 ms |
| 5 | 246 | 20.3 ms | 21 ms |
| **10** | **491** | 20.4 ms | 21 ms |
| 20 | 491 | 40.7 ms | 41 ms |
| 50 | 491 | 101.8 ms | 103 ms |

过了 10，吞吐一点没涨，耗时按倍数上升：50 ÷ 491 ≈ 0.102 秒，和公式对得上。多出来的并发全在排队。真实的下游更糟，过载后吞吐往往还会往下掉。

**吃 CPU 的活儿**，上限就是核数。同一台机器算 64 KB 数据的 SHA-256，五次取中位：1 个工人每秒 3.1 万次，14 个 31 万，28 个 48 万，56 个 50 万，280 个 48 万。到核数之后就不涨了，用 `runtime.GOMAXPROCS(0)` 当工人数即可。

实际做法是先用公式估一个值，再压测：并发翻倍而吞吐不涨，就退回上一档。并发数做成配置项，不要写死。

## 常见坑

- **消费者提前退出，生产者卡在发送上**：goroutine 永久泄漏。发送处一律 `select` 上 `ctx.Done()`。
- **让接收方关闭 channel**：发送方再发就 panic。多个发送者时也不能各自关，重复关闭同样 panic。
- **在工人里往自己的队列提交新任务**：队列满时所有工人都卡在提交上，没人取，死锁。递归任务换成信号量，或者另开队列。
- **用 `len(ch)` 判断要不要发送**：看完到发送之间，别人可能已经填满了。用 `select` 加 `default`。
- **每个实例限速 100，部署了 5 个实例**：下游收到的是 500。单机限流管不住总量，要按实例数均分或做集中限流。

## 自测题

> [!QUESTION] 队列从 100 调到 10000，处理能力会提高吗？
> 不会，处理能力由工人数和下游决定。队列变大只是让突发时少拒绝一些，代价是排队更久、占更多内存。如果长期是满的，说明该扩容或该拒绝。

> [!QUESTION] 三个 goroutine 往同一个 channel 发送，谁来 `close`？
> 三个都不关。另起一个 goroutine，`wg.Wait()` 等他们全部结束后关一次。

> [!QUESTION] 下游每次 50 ms，目标每秒 200 次，并发至少多少？
> 200 × 0.05 = 10。考虑耗时抖动，可以配 12～15 再压测确认。

> [!QUESTION] 令牌桶每秒 5 个、容量 10，空闲一分钟后突然来 30 个请求，立刻放行几个？
> 10 个。空闲再久，桶里最多攒 10 个；之后每 200 ms 才多一个。

> [!QUESTION] `Group` 里 5 个任务，有一个出错后其余 4 个却照样跑完了，可能是什么原因？
> 任务没有使用 `NewGroup` 返回的那个 ctx，或者拿到了却不检查。取消只是通知，要在等待的地方监听 `ctx.Done()`。
