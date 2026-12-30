---
level: 进阶
tags: [channel, select, 关闭规则, hchan, BlockingQueue]
summary: 有无缓冲的区别、关闭规则与行为总表、select 的四种用法，再打开 hchan 看环形缓冲和直接交接。
---

# channel 与 select

> [!ABSTRACT] 一句话版本
> - 无缓冲 channel 是**当面交接**：发送方要等到接收方来拿；有缓冲的满了才等。
> - **由发送方关闭，只关一次**。向已关闭的发送会 panic，从已关闭的接收立即得到零值。
> - `select` 同时等多个 channel，都就绪时**随机**选一个；加 `default` 就不等，加 `time.After` 就有超时。

## 一、无缓冲与有缓冲

goroutine 之间要交数据，还要互相等。channel 把两件事合在一起，相当于语言自带的阻塞队列：`ch <- v` 发送，`v := <-ch` 接收。

```go
func main() {
	ch := make(chan float64) // 无缓冲
	go func() {
		time.Sleep(30 * time.Millisecond)
		fmt.Println("接收方：忙完了，来取")
		fmt.Println("接收方：拿到", <-ch)
		ch <- 0 // 告诉 main 打印完了
	}()
	ch <- 230.1 // 卡在这里，直到对方来取
	<-ch
	fmt.Println("发送方：对方已经收到")

	buf := make(chan float64, 2) // 能存 2 个
	buf <- 229.8
	buf <- 231.0 // 没有接收方也不会卡
	fmt.Println("存了", len(buf), "个，容量", cap(buf))
}
```

```output
接收方：忙完了，来取
接收方：拿到 230.1
发送方：对方已经收到
存了 2 个，容量 2
```

<figure class="fig">
<svg viewBox="0 0 760 230" class="dg" role="img" aria-label="图 1：接收方 30 毫秒后才来，无缓冲的第 1 次发送就要等，容量为 2 的到第 3 次才等">
<text class="tb" x="20" y="20" dominant-baseline="middle">无缓冲</text>
<text class="ts" x="20" y="52" dominant-baseline="middle">发送方</text>
<text class="ts" x="20" y="90" dominant-baseline="middle">接收方</text>
<rect class="b4" x="120" y="38" width="300" height="28"/>
<text class="ts" x="270" y="52.5" text-anchor="middle" dominant-baseline="middle">ch &lt;- 1：等 30 ms</text>
<rect class="b2" x="420" y="38" width="300" height="28"/>
<text class="ts" x="570" y="52.5" text-anchor="middle" dominant-baseline="middle">继续干活</text>
<rect class="b" x="120" y="76" width="300" height="28"/>
<text class="ts" x="270" y="90.5" text-anchor="middle" dominant-baseline="middle">忙别的</text>
<rect class="b2" x="420" y="76" width="300" height="28"/>
<text class="ts" x="570" y="90.5" text-anchor="middle" dominant-baseline="middle">v := &lt;-ch，拿到 1</text>
<text class="tb" x="20" y="128" dominant-baseline="middle">容量 2</text>
<text class="ts" x="20" y="160" dominant-baseline="middle">发送方</text>
<text class="ts" x="20" y="198" dominant-baseline="middle">接收方</text>
<rect class="b2" x="120" y="146" width="50" height="28"/>
<text class="ts" x="145" y="160.5" text-anchor="middle" dominant-baseline="middle">发 1</text>
<rect class="b2" x="170" y="146" width="50" height="28"/>
<text class="ts" x="195" y="160.5" text-anchor="middle" dominant-baseline="middle">发 2</text>
<rect class="b4" x="220" y="146" width="200" height="28"/>
<text class="ts" x="320" y="160.5" text-anchor="middle" dominant-baseline="middle">发 3：满了，等着</text>
<rect class="b2" x="420" y="146" width="300" height="28"/>
<text class="ts" x="570" y="160.5" text-anchor="middle" dominant-baseline="middle">继续干活</text>
<rect class="b" x="120" y="184" width="300" height="28"/>
<text class="ts" x="270" y="198.5" text-anchor="middle" dominant-baseline="middle">忙别的</text>
<rect class="b2" x="420" y="184" width="300" height="28"/>
<text class="ts" x="570" y="198.5" text-anchor="middle" dominant-baseline="middle">取走 1，腾出一格</text>
<text class="ts" x="120" y="222" text-anchor="middle" dominant-baseline="middle">0 ms</text>
<text class="ts" x="420" y="222" text-anchor="middle" dominant-baseline="middle">30 ms</text>
<text class="ts" x="720" y="222" text-anchor="middle" dominant-baseline="middle">60 ms</text>
</svg>
<figcaption>图 1：接收方 30 毫秒后才来，无缓冲的第 1 次发送就要等，容量为 2 的到第 3 次才等</figcaption>
</figure>

怎么选容量：**默认用无缓冲**，发送返回就说明对方已经拿到；明确知道会有几次发送时，容量开成那个数，防止[泄漏](#/conc/goroutine)；用来削峰时，容量是你愿意积压的上限。缓冲只能吸收短时波动，消费一直比生产慢，多大都会满。

## 二、关闭与遍历

关闭的意思是「不会再有新数据」。`for range` 会一直收，直到 channel 关闭并且取空：

```go
func produce(id string, out chan<- string) { // chan<- 只能发
	for i := range 2 {
		out <- fmt.Sprintf("%s-%d", id, i)
	}
}

func main() {
	ch := make(chan string)
	var wg sync.WaitGroup
	for _, id := range []string{"M1", "M2"} {
		wg.Go(func() { produce(id, ch) })
	}
	go func() { wg.Wait(); close(ch) }() // 所有发送方都结束了才关

	var got []string
	for v := range ch {
		got = append(got, v)
	}
	slices.Sort(got) // 到达顺序不固定
	fmt.Println(got)
}
```

```output
[M1-0 M1-1 M2-0 M2-1]
```

规则有三条：

1. **发送方关闭，接收方不关**。接收方不知道还有没有人要发，关早了会让对方 panic。
2. **多个发送方时，谁都不要自己关**，像上面那样等全部结束后由一处统一关。
3. **不关也不算泄漏**。channel 没人引用就会被回收；只有接收方靠「关闭」来结束时才必须关。

参数写成 `chan<- T`（只能发）或 `<-chan T`（只能收），违反约定会编译失败：

```go
// 编译失败
func consume(in <-chan string) {
	close(in)
}
```

```output
invalid operation: cannot close receive-only channel in (variable of type <-chan string)
```

## 三、行为总表

channel 有几种状态，每种状态下的三个操作结果都不同。先看结论：

| 状态 | 发送 | 接收 | 关闭 |
| --- | --- | --- | --- |
| `nil`（只声明没 `make`） | 一直阻塞 | 一直阻塞 | **panic** |
| 开着，没满也没空 | 成功 | 拿到值，`ok = true` | 成功 |
| 开着，空的 | 有空位就成功 | 阻塞 | 成功 |
| 开着，满了 | 阻塞 | 拿到值，`ok = true` | 成功 |
| 已关闭，还有剩余 | **panic** | 拿到剩余的值，`ok = true` | **panic** |
| 已关闭，已取空 | **panic** | 立即得到零值，`ok = false` | **panic** |

逐格跑一遍，100 毫秒没有结果就算阻塞：

```go
func try(op func() string) string {
	res := make(chan string, 1)
	go func() {
		defer func() {
			if r := recover(); r != nil {
				res <- fmt.Sprint("panic: ", r)
			}
		}()
		res <- op()
	}()
	select {
	case s := <-res:
		return s
	case <-time.After(100 * time.Millisecond):
		return "阻塞"
	}
}

func newCh(size, n int, closed bool) chan int { // 容量、已有几个、是否关闭
	ch := make(chan int, size)
	for range n {
		ch <- 7
	}
	if closed {
		close(ch)
	}
	return ch
}
```

```go
states := []struct {
	name string
	open func() chan int
}{
	{"nil", func() chan int { return nil }},
	{"没满也没空", func() chan int { return newCh(2, 1, false) }},
	{"空的", func() chan int { return newCh(2, 0, false) }},
	{"满了", func() chan int { return newCh(2, 2, false) }},
	{"已关闭有剩余", func() chan int { return newCh(2, 1, true) }},
	{"已关闭已取空", func() chan int { return newCh(2, 0, true) }},
}
for _, s := range states {
	send, recv, cl := s.open(), s.open(), s.open()
	fmt.Println(s.name)
	fmt.Println("  发送", try(func() string { send <- 1; return "成功" }))
	fmt.Println("  接收", try(func() string { v, ok := <-recv; return fmt.Sprint(v, " ", ok) }))
	fmt.Println("  关闭", try(func() string { close(cl); return "成功" }))
}
```

```output
nil
  发送 阻塞
  接收 阻塞
  关闭 panic: close of nil channel
没满也没空
  发送 成功
  接收 7 true
  关闭 成功
空的
  发送 成功
  接收 阻塞
  关闭 成功
满了
  发送 阻塞
  接收 7 true
  关闭 成功
已关闭有剩余
  发送 panic: send on closed channel
  接收 7 true
  关闭 panic: close of closed channel
已关闭已取空
  发送 panic: send on closed channel
  接收 0 false
  关闭 panic: close of closed channel
```

无缓冲的 channel 可以看成「既空又满」：对方没来之前，发送和接收都阻塞。零值不一定代表关闭，要分清就用 `v, ok := <-ch`。

## 四、select：同时等几件事

`select` 长得像 `switch`，每个分支是一次收或发，哪个能进行就走哪个。

**都就绪时随机选**，避免写在前面的分支一直占便宜。两个都装满的 channel 各取多少次：

```go
a, b := newCh(1000, 1000, false), newCh(1000, 1000, false)
fromA, fromB := 0, 0
for range 1000 {
	select {
	case <-a:
		fromA++
	case <-b:
		fromB++
	}
}
fmt.Println(fromA+fromB, fromA > 400, fromB > 400)
```

```output
1000 true true
```

**加 `default` 就不等，加 `time.After` 就有超时**。采集端宁可丢数据也不能卡住时，用前者：

```go
queue := make(chan int, 2)
dropped := 0
for v := range 5 {
	select {
	case queue <- v:
	default: // 满了，立刻走这里
		dropped++
	}
}
fmt.Println("入队", len(queue), "丢弃", dropped)

reply := make(chan string) // 设备一直不回
select {
case r := <-reply:
	fmt.Println(r)
case <-time.After(50 * time.Millisecond):
	fmt.Println("等了 50 ms，超时")
}
```

```output
入队 2 丢弃 3
等了 50 ms，超时
```

跨多层调用的超时和取消，用 [context](#/conc/context) 更合适。

**把变量设成 `nil`，就关掉了那个分支**。合并两路数据时，先结束的那一路会不停返回零值，正好用上「`nil` 一直阻塞」这条规则：

```go
func merge(a, b <-chan int) (sum int) {
	for a != nil || b != nil {
		select {
		case v, ok := <-a:
			if !ok {
				a = nil // 这个分支以后不会再被选中
				continue
			}
			sum += v
		case v, ok := <-b:
			if !ok {
				b = nil
				continue
			}
			sum += v
		}
	}
	return sum
}

func main() { fmt.Println(merge(newCh(1, 1, true), newCh(4, 4, true))) }
```

```output
35
```

7 + 4 × 7 = 35。如果改用两个布尔变量记录「结束了」，结果也对，但先关闭的那一路永远就绪，循环会空转，吃满一个 CPU 核。

## 五、里面长什么样

`make(chan T, n)` 得到一个指针，指向运行时的 `hchan`（`runtime/chan.go`）。所以 channel 传参不用再取地址，传的就是同一个。它由三部分组成：**一个环形缓冲、两个等待队列、一把锁**。

<figure class="fig">
<svg viewBox="0 0 760 226" class="dg" role="img" aria-label="图 2：容量 3 的 channel 已满">
<text class="tb" x="20" y="20" dominant-baseline="middle">hchan</text>
<rect class="b" x="20" y="34" width="170" height="26"/>
<text class="ts" x="105" y="47.5" text-anchor="middle" dominant-baseline="middle">qcount = 3（现有）</text>
<rect class="b" x="20" y="60" width="170" height="26"/>
<text class="ts" x="105" y="73.5" text-anchor="middle" dominant-baseline="middle">dataqsiz = 3（容量）</text>
<rect class="b1" x="20" y="86" width="170" height="26"/>
<text class="ts" x="105" y="99.5" text-anchor="middle" dominant-baseline="middle">buf</text>
<rect class="b" x="20" y="112" width="170" height="26"/>
<text class="ts" x="105" y="125.5" text-anchor="middle" dominant-baseline="middle">sendx = 1，recvx = 1</text>
<rect class="b" x="20" y="138" width="170" height="26"/>
<text class="ts" x="105" y="151.5" text-anchor="middle" dominant-baseline="middle">recvq（等着收）：空</text>
<rect class="b4" x="20" y="164" width="170" height="26"/>
<text class="ts" x="105" y="177.5" text-anchor="middle" dominant-baseline="middle">sendq（等着发）</text>
<rect class="b" x="20" y="190" width="170" height="26"/>
<text class="ts" x="105" y="203.5" text-anchor="middle" dominant-baseline="middle">lock、closed = 0 …</text>
<line class="l" x1="190" y1="99" x2="330" y2="82" marker-end="url(#arr)"/>
<rect class="b2" x="330" y="60" width="90" height="40"/>
<text class="tm" x="375" y="80.5" text-anchor="middle" dominant-baseline="middle">14</text>
<rect class="b2" x="420" y="60" width="90" height="40"/>
<text class="tm" x="465" y="80.5" text-anchor="middle" dominant-baseline="middle">12</text>
<rect class="b2" x="510" y="60" width="90" height="40"/>
<text class="tm" x="555" y="80.5" text-anchor="middle" dominant-baseline="middle">13</text>
<text class="ts" x="375" y="112" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="465" y="112" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="ts" x="555" y="112" text-anchor="middle" dominant-baseline="middle">2</text>
<line class="l" x1="465" y1="30" x2="465" y2="60" marker-end="url(#arr)"/>
<text class="ts" x="465" y="20" text-anchor="middle" dominant-baseline="middle">下一个取这里，也是下一个写这里</text>
<line class="l" x1="190" y1="177" x2="330" y2="177" marker-end="url(#arr)"/>
<rect class="b4" x="330" y="154" width="180" height="46" rx="8"/>
<text class="tb" x="420" y="168" text-anchor="middle" dominant-baseline="middle">G7</text>
<text class="ts" x="420" y="188" text-anchor="middle" dominant-baseline="middle">要发的值：15</text>
<text class="ts" x="530" y="170" dominant-baseline="middle">G7 已让出系统线程</text>
<text class="ts" x="530" y="188" dominant-baseline="middle">有人来收才会醒</text>
</svg>
<figcaption>图 2：容量 3 的 channel 已满，G7 带着 15 排在发送等待队列里；sendx 和 recvx 相等，要靠 qcount 区分满和空</figcaption>
</figure>

真正收发时都要先拿这把锁，channel 并不是无锁的。同样是计数，它比直接用 `Mutex` 慢 2～16 倍，数字见[锁与原子操作](#/conc/sync)。

和 Java 的阻塞队列对照：

| Java | Go |
| --- | --- |
| `SynchronousQueue` | `make(chan T)` |
| `ArrayBlockingQueue(n)` | `make(chan T, n)` |
| 不带容量的 `LinkedBlockingQueue` | 没有。容量必须写明 |
| `put` / `take` | `ch <- v` / `<-ch` |
| `offer(v)` 放不下返回 `false` | `select` 加 `default` |
| `poll(50, MILLISECONDS)` | `select` 加 `time.After` |
| 放一个「毒丸」表示结束 | `close(ch)`，所有接收方都会收到 |
| 同时等多个队列：没有 | `select` |

## 六、死锁检测，以及什么时候该用锁

所有 goroutine 都卡住时，运行时会直接终止程序：

```go
// 运行时出错
ch := make(chan float64)
ch <- 230.1 // 没有别人来收
fmt.Println(<-ch)
```

```output
fatal error: all goroutines are asleep - deadlock!

goroutine 1 [chan send]:
main.main()
...
```

这不是 panic，`recover` 接不住。但别指望它：只要还有一个 goroutine 能跑，比如 HTTP 服务在等连接，就不会触发，卡住的那些只是悄悄泄漏。

channel 不是锁的替代品。看你要做的是「交接」还是「共享」：

| 场景 | 用什么 |
| --- | --- |
| 把数据交给另一个 goroutine，之后自己不再碰 | channel |
| 通知结束、等待结果、限制并发数 | channel（或 `context`、`WaitGroup`） |
| 保护一个缓存、一份统计、一个连接表 | `sync.Mutex` |
| 单个计数器或开关 | `sync/atomic` |

专门开一个 goroutine，从 channel 收「加一」「查询」这类命令来维护一个 `map`，多半换成 `Mutex` 会更短也更快。

## 例子：推演环形缓冲

容量 3，按下面的顺序操作，`_` 表示空格子：

| 步骤 | 缓冲 [0] [1] [2] | sendx | recvx | qcount |
| --- | --- | --- | --- | --- |
| 发 11、发 12 | 11, 12, _ | 2 | 0 | 2 |
| 收，得到 **11** | _, 12, _ | 2 | 1 | 1 |
| 发 13 | _, 12, 13 | 3 → **0** | 1 | 2 |
| 发 14 | 14, 12, 13 | 1 | 1 | 3（满） |
| G7 发 15 | 不变，G7 进 sendq（图 2） | 1 | 1 | 3 |
| 收，得到 **12** | 14, **15**, 13 | 2 | 2 | 3 |

最后一步，接收方取走 12，顺手把 G7 的 15 放进刚空出来的 1 号格，再唤醒 G7。所以缓冲仍是满的，后面依次收到 13、14、15，先进先出没有乱：

```go
ch := make(chan int, 3)
ch <- 11
ch <- 12
fmt.Print(<-ch, " ")
ch <- 13
ch <- 14
go func() { ch <- 15 }() // G7
for range 4 {
	fmt.Print(<-ch, " ")
}
fmt.Println()
```

```output
11 12 13 14 15 
```

## 深化：直接交接，绕过缓冲

再看一个相反的情况：缓冲是空的，G2 先来接收，进了 `recvq`。这时 G1 发送 16，会先放进缓冲再让 G2 来拿吗？不会。`chansend` 拿到锁、确认没关闭之后，先看有没有人在等：

<figure class="fig">
<svg viewBox="0 0 760 196" class="dg" role="img" aria-label="图 3：有接收方在等时，发送方把 16 直接写进对方的变量，缓冲一格都没动">
<rect class="b1" x="20" y="60" width="180" height="56" rx="8"/>
<text class="tb" x="110" y="79" text-anchor="middle" dominant-baseline="middle">G1（发送方）</text>
<text class="ts" x="110" y="99" text-anchor="middle" dominant-baseline="middle">手里的值：16</text>
<rect class="b2" x="560" y="60" width="180" height="56" rx="8"/>
<text class="tb" x="650" y="79" text-anchor="middle" dominant-baseline="middle">G2（接收方）</text>
<text class="ts" x="650" y="99" text-anchor="middle" dominant-baseline="middle">变量 v = 16</text>
<line class="la" x1="200" y1="88" x2="560" y2="88" marker-end="url(#arr-a)"/>
<text class="ta" x="380" y="74" text-anchor="middle" dominant-baseline="middle">直接拷贝到 G2 的栈上</text>
<rect class="b" x="290" y="130" width="60" height="34"/>
<text class="tm" x="320" y="147.5" text-anchor="middle" dominant-baseline="middle">_</text>
<rect class="b" x="350" y="130" width="60" height="34"/>
<text class="tm" x="380" y="147.5" text-anchor="middle" dominant-baseline="middle">_</text>
<rect class="b" x="410" y="130" width="60" height="34"/>
<text class="tm" x="440" y="147.5" text-anchor="middle" dominant-baseline="middle">_</text>
<text class="ts" x="380" y="178" text-anchor="middle" dominant-baseline="middle">缓冲：qcount 一直是 0</text>
<text class="ts" x="110" y="134" text-anchor="middle" dominant-baseline="middle">② 把 G2 标为可运行</text>
<text class="ts" x="110" y="40" text-anchor="middle" dominant-baseline="middle">① 从 recvq 取出 G2</text>
<text class="ts" x="650" y="134" text-anchor="middle" dominant-baseline="middle">③ 醒来时 v 已经有值</text>
</svg>
<figcaption>图 3：有接收方在等时，发送方把 16 直接写进对方的变量，缓冲一格都没动</figcaption>
</figure>

好处有两个：少拷贝一次；G2 醒来后不用再抢锁，直接往下走。平时一个 goroutine 不会去写另一个的栈，这里能这么做，是因为 G2 正睡着，而且整个过程握着 channel 的锁。

三种发送路径按顺序判断：

1. 有人在等接收 → 直接交接，唤醒对方，不阻塞。
2. 缓冲有空位 → 放进去，不阻塞。
3. 都没有 → 把自己挂进 `sendq` 睡下，让出系统线程，等接收方来唤醒。

所以别拿 `len(ch) == 0` 判断「处理完了没有」：数据可能刚被直接交给接收方，还没处理。

## 常见坑

- **用 `len(ch)` 决定要不要发**：判断完到真正发送之间，状态可能已经变了。用 `select` 加 `default`。
- **在 `select` 里写 `break` 想跳出外层 `for`**：只跳出了 `select`。用 `return` 或带标签的 `break`。
- **`for` 循环里带空的 `default`**：没数据时会空转吃满 CPU。去掉 `default` 让它阻塞。
- **循环里每次 `time.After(time.Minute)`**：1.23 之前，没到时间的定时器不会被回收，循环越快占内存越多。旧版本上改用 `time.NewTimer` 并复用。
- **channel 里传指针，发完还继续改**：交接之后就不归你了，再改就是[数据竞争](#/conc/sync)。

## 自测题

> [!QUESTION] `ch := make(chan int, 1)` 发送返回后，能认为对方处理完了吗？
> 不能，只说明值进了缓冲区。无缓冲的也只能保证对方拿到了，不保证处理完。要等处理完，得让对方回一个信号，或者用 `WaitGroup`。

> [!QUESTION] 三个 goroutine 往同一个 channel 发数据，应该谁来关？
> 都不要自己关，先关的会让还在发的 panic。用 `WaitGroup` 等三个都结束，再由单独的一处 `close`。

> [!QUESTION] 从已关闭的 `chan int` 收到 0，怎么知道是真的 0 还是关闭了？
> 用 `v, ok := <-ch`。`ok` 为 `false` 表示已关闭并且取空；关闭前留在缓冲里的 0 会带着 `ok = true` 出来。

> [!QUESTION] 为什么关闭 channel 能当「广播」用？
> 从已关闭的 channel 接收永远立即返回，所以等在上面的所有 goroutine 会一起醒来。发送一个值只能叫醒一个。`ctx.Done()` 就是靠关闭来通知的。

> [!QUESTION] 容量 3 的 channel 已满，还有一个发送方在排队，这时来了一次接收，拿到的是排队的那个值吗？
> 不是，拿到的是缓冲里最早的那个。排队的值被放进刚空出来的格子，发送方随后被唤醒，缓冲仍然是满的。
