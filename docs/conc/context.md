---
level: 进阶
tags: [context, 超时, 取消, WithValue]
summary: 用一棵取消树讲清 context 的超时与取消怎么往下传，自己的循环怎么响应，以及忘记调用 cancel 会漏掉什么。
---

# context：超时与取消

> [!ABSTRACT] 一句话版本
> - context 解决的是「上游不要结果了，下游所有环节一起停」。取消**只往下传，不往上传**。
> - 子超时再长也不会晚于父超时；每个 `WithXxx` 返回的 `cancel` 都要调用，习惯写法是紧跟一行 `defer cancel()`。
> - 取消只是一个通知。你的代码不去看 `ctx.Done()`，就停不下来。

## 一、解决什么问题

查一张电费账单要做三件事：查电表档案、查用电量、算电价。用户等了 800 毫秒就关了页面，这时后面的查询还在跑，占着数据库连接，算出来也没人要。

给每一步单独设超时解决不了：三步各设 800 毫秒，加起来最多要等 2.4 秒。需要的是**整条链路共用一个截止时间**，再加一个统一喊停的开关。这就是 `context.Context`，它只有四个方法：

| 方法 | 返回什么 |
| --- | --- |
| `Done()` | 一个 channel，取消时被关闭，所有等它的 goroutine 同时醒来 |
| `Err()` | 没取消是 `nil`；之后是 `context.Canceled` 或 `context.DeadlineExceeded` |
| `Deadline()` | 截止时间，以及有没有设 |
| `Value(key)` | 跟着请求走的数据 |

约定放在**第一个参数**，名字叫 `ctx`，一层层往下传。标准库里会等待的操作基本都有带 ctx 的版本，例如 `http.NewRequestWithContext`、`db.QueryContext`。

## 二、取消树

每次调用 `WithXxx`，都是在父节点下面挂一个新节点。

<figure class="fig">
<svg viewBox="0 0 760 262" class="dg" role="img" aria-label="图 1：请求只有 800 ms，算电价那一步写了 2 s 也没用，实际截止时间仍是 800 ms；取消沿箭头往下传">
<rect class="b" x="300" y="16" width="160" height="44" rx="8"/>
<text class="tb" x="380" y="29" text-anchor="middle" dominant-baseline="middle">Background()</text>
<text class="ts" x="380" y="49" text-anchor="middle" dominant-baseline="middle">根，永远不会取消</text>
<line class="l" x1="380" y1="60" x2="380" y2="92" marker-end="url(#arr)"/>
<rect class="b1" x="280" y="92" width="200" height="46" rx="8"/>
<text class="tb" x="380" y="106" text-anchor="middle" dominant-baseline="middle">请求 WithTimeout</text>
<text class="ts" x="380" y="126" text-anchor="middle" dominant-baseline="middle">800 ms 后截止</text>
<line class="l" x1="280" y1="122" x2="140" y2="122"/>
<line class="l" x1="140" y1="122" x2="140" y2="176" marker-end="url(#arr)"/>
<line class="l" x1="380" y1="138" x2="380" y2="176" marker-end="url(#arr)"/>
<line class="l" x1="480" y1="122" x2="620" y2="122"/>
<line class="l" x1="620" y1="122" x2="620" y2="176" marker-end="url(#arr)"/>
<rect class="b2" x="40" y="176" width="200" height="46" rx="8"/>
<text class="tb" x="140" y="190" text-anchor="middle" dominant-baseline="middle">查档案 WithTimeout</text>
<text class="ts" x="140" y="210" text-anchor="middle" dominant-baseline="middle">写 300 ms，300 ms 后截止</text>
<rect class="b3" x="280" y="176" width="200" height="46" rx="8"/>
<text class="tb" x="380" y="190" text-anchor="middle" dominant-baseline="middle">算电价 WithTimeout</text>
<text class="ts" x="380" y="210" text-anchor="middle" dominant-baseline="middle">写 2 s，实际 800 ms 截止</text>
<rect class="b2" x="520" y="176" width="200" height="46" rx="8"/>
<text class="tb" x="620" y="190" text-anchor="middle" dominant-baseline="middle">查用量 WithCancel</text>
<text class="ts" x="620" y="210" text-anchor="middle" dominant-baseline="middle">没写，跟着父节点 800 ms</text>
<text class="ts" x="140" y="244" text-anchor="middle" dominant-baseline="middle">自己到点，不影响旁边两个</text>
<text class="ts" x="500" y="244" text-anchor="middle" dominant-baseline="middle">父节点一取消，三个孩子全部取消</text>
</svg>
<figcaption>图 1：请求只有 800 ms，算电价那一步写了 2 s 也没用，实际截止时间仍是 800 ms；取消沿箭头往下传</figcaption>
</figure>

`WithCancel` 只有手动 `cancel()` 或父节点取消时才停；`WithTimeout` 再加一条「过了这么久」；`WithDeadline` 给的是具体时刻，`WithTimeout` 就是用它实现的。跑一遍，确认子节点的截止时间取的是两者中较早的那个：

```go
func main() {
	req, cancel := context.WithTimeout(context.Background(), 800*time.Millisecond)
	defer cancel()
	price, cancelPrice := context.WithTimeout(req, 2*time.Second)
	defer cancelPrice()
	meter, cancelMeter := context.WithTimeout(req, 300*time.Millisecond)
	defer cancelMeter()

	d, _ := req.Deadline()
	p, _ := price.Deadline()
	fmt.Println("算电价的截止时间和请求相同：", p.Equal(d))

	cancelMeter() // 取消一个孩子
	fmt.Println("档案", meter.Err(), "| 请求", req.Err(), "| 电价", price.Err())
	cancel() // 取消父节点
	fmt.Println("请求", req.Err(), "| 电价", price.Err())
}
```

```output
算电价的截止时间和请求相同： true
档案 context canceled | 请求 <nil> | 电价 <nil>
请求 context canceled | 电价 context canceled
```

## 三、为什么被取消

`ctx.Err()` 只有两种值，用 `errors.Is` 判断：

- `context.DeadlineExceeded`：到点了。对外通常回 504，值得告警。
- `context.Canceled`：有人主动喊停，多半是客户端断开。一般不算故障，不要按错误告警。

光知道「被取消」不够排查问题。1.20 起可以带上原因，用 `context.Cause` 取出来：

```go
ctx, cancel := context.WithCancelCause(context.Background())
child, stop := context.WithTimeout(ctx, time.Hour)
defer stop()

cancel(errors.New("网关 G7 掉线"))
cancel(errors.New("第二次调用")) // 只有第一次有效
fmt.Println(child.Err())
fmt.Println(context.Cause(child)) // 原因也会传给孩子
```

```output
context canceled
网关 G7 掉线
```

超时也能带原因，用 1.21 的 `WithTimeoutCause`。没设原因时 `Cause` 返回的就是 `Err()` 的值，所以打日志直接用 `Cause`。

### cancel 一定要调用

`WithTimeout` 到点会自己取消，那 `cancel` 能不能不管？不能。活儿 10 毫秒就干完了，定时器和节点却要留到超时那一刻。`go vet` 会查这件事：

```go
// 文件：load/load.go
package load

import (
	"context"
	"time"
)

// Load 忘了 cancel。
func Load(parent context.Context) error {
	ctx, _ := context.WithTimeout(parent, time.Minute)
	return query(ctx)
}

func query(ctx context.Context) error { return ctx.Err() }
```

```console
$ go vet ./load
# app/load
load/load.go:11:7: the cancel function returned by context.WithTimeout should be called, not discarded, to avoid a context leak
```

只在部分分支里调用，它也能查出来。把 `defer cancel()` 紧跟在创建那一行后面，就不会漏。重复调用 `cancel` 没有副作用。

## 四、自己的循环怎么响应

context 不会杀掉 goroutine，Go 也没有这种能力。它只关闭一个 channel，**停不停由你的代码决定**。先看反例：

```go
// readAll 收了 ctx 却从来不看。
func readAll(ctx context.Context) (n int) {
	for range 10 {
		time.Sleep(10 * time.Millisecond) // 读一块表
		n++
	}
	return n
}

func main() {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Millisecond)
	defer cancel()
	n := readAll(ctx)
	fmt.Println("读了", n, "块，此时 ctx：", ctx.Err())
}
```

```output
读了 10 块，此时 ctx： context deadline exceeded
```

30 毫秒就该停，它照样读完了 10 块。改法是把每次等待都换成能被打断的：

```go
// sleep 是能被打断的等待。
func sleep(ctx context.Context, d time.Duration) error {
	select {
	case <-time.After(d):
		return nil
	case <-ctx.Done():
		return context.Cause(ctx)
	}
}

// readAll 在每次等待时都响应取消，并告诉调用方做到了哪里。
func readAll(ctx context.Context) (n int, err error) {
	for range 10 {
		if err := sleep(ctx, 10*time.Millisecond); err != nil {
			return n, fmt.Errorf("读到第 %d 块时停下：%w", n+1, err)
		}
		n++
	}
	return n, nil
}

func main() {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Millisecond)
	defer cancel()
	n, err := readAll(ctx)
	fmt.Println("没读完：", n < 10, "| 是超时：", errors.Is(err, context.DeadlineExceeded))
}
```

```output
没读完： true | 是超时： true
```

没有等待的纯计算循环，就隔一段查一次 `if ctx.Err() != nil`。本机实测查一次约 2 ns，循环体只有几条指令时，隔几千次查一次。`select` 的细节见 [channel 与 select](#/conc/channel)。

## 五、WithValue 只放请求级数据

`WithValue` 适合放**跟着请求走、又不影响业务结果**的东西：追踪编号、登录用户、日志字段。它对应 Java 的 `ThreadLocal`，但要显式传递，换 goroutine 也不会丢。

key 要用**自己包里的私有类型**。用字符串当 key，两个包很容易撞上：

```go
type traceKey struct{} // 私有类型，别的包造不出一样的 key

func WithTrace(ctx context.Context, id string) context.Context {
	return context.WithValue(ctx, traceKey{}, id)
}

func Trace(ctx context.Context) string {
	id, _ := ctx.Value(traceKey{}).(string) // 没有就是空串，不会 panic
	return id
}

func main() {
	ctx := context.WithValue(context.Background(), "id", "请求 R-1001")
	ctx = context.WithValue(ctx, "id", "电表 M3") // 另一个包也用了 "id"
	fmt.Println("字符串 key：", ctx.Value("id"))

	ctx = WithTrace(ctx, "R-1001")
	fmt.Println("私有 key：", Trace(ctx), "| 没设过：", Trace(context.Background()) == "")
}
```

```output
字符串 key： 电表 M3
私有 key： R-1001 | 没设过： true
```

字符串 key 的请求编号被盖住了，而且没有任何报错。

数据库连接、配置放结构体字段，启动时注入；电表编号、日期这类业务参数老实写成函数参数。放进 context，漏传了编译器也查不出来。

## 六、两个好用的补充，以及和 Java 对照

1.21 加了两个函数：`AfterFunc` 在取消时跑一段清理，适合打断**不认识 ctx 的阻塞调用**；`WithoutCancel` 保留数据但不跟着取消，适合请求结束后还要做完的收尾。

```go
func main() {
	ctx, cancel := context.WithCancel(WithTrace(context.Background(), "R-1001"))
	audit := context.WithoutCancel(ctx) // 审计日志要写完，不受请求取消影响

	conn, peer := net.Pipe() // 对端一直不发数据
	defer peer.Close()
	stop := context.AfterFunc(ctx, func() { conn.Close() })
	defer stop() // 正常结束时撤销登记

	time.AfterFunc(20*time.Millisecond, cancel)
	_, err := conn.Read(make([]byte, 8)) // Read 不收 ctx，靠关连接打断
	fmt.Println("Read 返回：", err)
	fmt.Println(ctx.Err(), "|", audit.Err(), "|", Trace(audit))
}
```

```output
Read 返回： io: read/write on closed pipe
context canceled | <nil> | R-1001
```

`WithoutCancel` 之后就没有截止时间了，记得自己再套一个 `WithTimeout`。

| 点 | Java | Go |
| --- | --- | --- |
| 取消的对象 | 某个线程（`interrupt`）或某个任务（`Future.cancel(true)`） | 一棵树，下面所有环节 |
| 怎么感知 | 阻塞方法抛 `InterruptedException`，计算时查 `isInterrupted()` | `select` 等 `Done()`，计算时查 `Err()` |
| 容易丢吗 | 会，`catch` 之后中断标记被清掉 | 不会，取消后一直是取消状态 |
| 整体截止时间 | 每次调用自己算剩余时间 | 自带，孩子自动取较早的 |

两边都是协作式，都没有安全的强制停止。差别在于 Go 把信号做成了显式参数，看函数签名就知道它能不能被取消。

## 例子：800 毫秒怎么花完的

请求总共 800 毫秒，三步依次执行，每步还有自己的上限：

| 步骤 | 自己的上限 | 需要 | 开始时还剩 | 实际上限 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 查档案 | 300 ms | 100 ms | 800 ms | min(300, 800) = 300 | 100 ms 完成 |
| 查用量 | 500 ms | 200 ms | 700 ms | min(500, 700) = 500 | 200 ms 完成 |
| 算电价 | 2000 ms | 900 ms | 500 ms | min(2000, 500) = **500** | 第 800 ms 被取消 |

<figure class="fig">
<svg viewBox="0 0 760 176" class="dg" role="img" aria-label="图 2：第三步自己写了 2 s">
<line class="l" x1="60" y1="120" x2="740" y2="120"/>
<rect class="b2" x="60" y="60" width="70" height="40"/>
<text class="ts" x="95" y="80.5" text-anchor="middle" dominant-baseline="middle">档案 100</text>
<rect class="b2" x="130" y="60" width="140" height="40"/>
<text class="ts" x="200" y="80.5" text-anchor="middle" dominant-baseline="middle">查用量 200</text>
<rect class="b3" x="270" y="60" width="350" height="40"/>
<text class="ts" x="445" y="80.5" text-anchor="middle" dominant-baseline="middle">算电价，做了 500</text>
<rect class="bg" x="620" y="60" width="110" height="40" rx="10"/>
<text class="ts" x="675" y="80.5" text-anchor="middle" dominant-baseline="middle">还差 400</text>
<line class="la" x1="620" y1="30" x2="620" y2="136"/>
<text class="ta" x="620" y="18" text-anchor="middle" dominant-baseline="middle">请求截止</text>
<text class="ts" x="60" y="140" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="130" y="140" text-anchor="middle" dominant-baseline="middle">100</text>
<text class="ts" x="270" y="140" text-anchor="middle" dominant-baseline="middle">300</text>
<text class="ts" x="620" y="150" text-anchor="middle" dominant-baseline="middle">800 ms</text>
<text class="ts" x="330" y="160" dominant-baseline="middle">横轴：请求开始后的毫秒数</text>
</svg>
<figcaption>图 2：第三步自己写了 2 s，但请求只剩 500 ms，所以在第 800 ms 被切断，没做完的 400 ms 不会再占资源</figcaption>
</figure>

```go
// 复用上面的 sleep，它代表一次能响应取消的远程调用。
func step(ctx context.Context, name string, limit, need time.Duration) error {
	ctx, cancel := context.WithTimeout(ctx, limit)
	defer cancel() // 每步结束就释放，不拖到请求结束
	if err := sleep(ctx, need); err != nil {
		return fmt.Errorf("%s：%w", name, err)
	}
	fmt.Println(name, "完成")
	return nil
}

func main() {
	const ms = time.Millisecond
	ctx, cancel := context.WithTimeout(context.Background(), 800*ms)
	defer cancel()
	start := time.Now()
	err := errors.Join(
		step(ctx, "查档案", 300*ms, 100*ms),
		step(ctx, "查用量", 500*ms, 200*ms),
		step(ctx, "算电价", 2000*ms, 900*ms),
	)
	fmt.Println(err)
	used := time.Since(start)
	fmt.Println("到点就停，没有等满 1200 ms：", used >= 800*ms && used < 1200*ms)
}
```

```output
查档案 完成
查用量 完成
算电价：context deadline exceeded
到点就停，没有等满 1200 ms： true
```

## 深化：不调 cancel，到底漏了什么

父节点要能通知孩子，就得**记住每个孩子**。所以 `WithCancel(父)` 会把新节点放进父节点的一个 map 里，`cancel()` 除了发通知，还负责把自己从这个 map 里摘掉。

如果父节点活得和进程一样久（比如后台采集任务的 ctx），每轮采集都派生一个又不取消，map 就只增不减：

```go
func heapKB() int {
	runtime.GC()
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	return int(m.HeapAlloc >> 10)
}

func main() {
	parent, stop := context.WithCancel(context.Background()) // 活得很久
	base := heapKB()
	for range 100_000 {
		_, cancel := context.WithCancel(parent)
		cancel()
	}
	fmt.Println("都取消了，增长不到 1 MB：", heapKB()-base < 1024)

	for range 100_000 {
		_, cancel := context.WithCancel(parent)
		_ = cancel // 骗过编译器，但没有调用
	}
	fmt.Println("都没取消，增长超过 5 MB：", heapKB()-base > 5*1024)
	stop()
	fmt.Println("父节点取消后又降回来：", heapKB()-base < 1024)
}
```

```output
都取消了，增长不到 1 MB： true
都没取消，增长超过 5 MB： true
父节点取消后又降回来： true
```

本机实测（Go 1.25.1、Windows）：10 万个没取消的孩子占 11.5 MB，每个约 115 字节。单个不大，但每秒派生 100 个，一天就是 860 多万个，接近 1 GB。

这种泄漏在 goroutine 数量上看不出来，因为标准库的节点互相挂接**不需要额外的 goroutine**，要看堆的 pprof。

## 常见坑

- **把 ctx 存进结构体**：结构体通常比一次请求活得久，存进去的可能是早就取消的 ctx，也分不清它管的是哪次调用。当参数传。
- **请求里开后台任务，还用请求的 ctx**：处理函数一返回，`r.Context()` 就被取消，任务做到一半失败。用 `WithoutCancel` 再加自己的超时。
- **循环里 `defer cancel()`**：要等整个函数结束才执行，循环多少次就攒多少个。把循环体抽成函数。
- **收到取消就直接 `return nil`**：调用方以为成功了。要返回 `ctx.Err()` 或 `Cause`。
- **传 `nil` 当 ctx**：一用就 panic。没想好传什么时用 `context.TODO()`。

## 自测题

> [!QUESTION] 父 ctx 还剩 200 ms，`WithTimeout(父, 5*time.Second)` 得到的 ctx 多久后取消？
> 200 ms 后。派生时会比较两个截止时间，取较早的。想要更长的时间，只能从没有这个限制的 ctx 派生，或者用 `WithoutCancel` 脱离父节点。

> [!QUESTION] 三个并行查询各有一个子 ctx，其中一个超时了，另外两个会停吗？
> 不会。取消只往下传，兄弟和父节点都不受影响。想要「一个失败全部停」，要在失败时主动取消它们共同的父节点，写法见[并发模式](#/conc/pattern)。

> [!QUESTION] 函数里有一个 `for` 循环做纯计算，外面 ctx 已经取消，它会停下来吗？
> 不会。ctx 只是关闭了一个 channel。循环里要隔一段检查 `ctx.Err()`，不为 `nil` 就返回。

> [!QUESTION] `WithTimeout` 到点会自动取消，为什么还要 `defer cancel()`？
> 活儿往往提前做完。不调用的话，定时器和父节点里的登记要一直留到超时。父节点长寿、超时又设得长时，内存会持续上涨。

> [!QUESTION] 用 `ctx.Value("userID")` 取登录用户有什么问题？
> 字符串 key 可能被别的包用同名的 key 盖住，取出来是 `any`，类型也没保证。应该定义私有的 key 类型，并提供 `WithUser`、`User` 这样的存取函数。
