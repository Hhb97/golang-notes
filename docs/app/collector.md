---
level: 进阶
tags: [项目, 并发采集, Modbus TCP, 超时重试, 优雅退出]
summary: 只用标准库写一个能跑通的采集网关：并发读四块模拟电表，处理超时、断线、重试和退出，并提供 HTTP 查询。
---

# 项目：并发采集网关

> [!ABSTRACT] 一句话版本
> - 每台设备一个 goroutine、一条自己的连接：慢设备只拖累自己，也不用处理连接共享。
> - 每次读都有上限，失败按「退避 + 随机」重试；并发名额只在真正读的时候占着。
> - 超时之后**必须关掉连接**，否则迟到的应答会被当成下一次的结果，读出来的数是错的。

## 一、要做什么

四块电表用 Modbus TCP 提供数据，网关定时读电压和电流，别的系统通过 HTTP 查最近一次的结果。难点不在正常情况，而在设备会出各种毛病：

| 设备 | 表现 | 期望结果 |
| --- | --- | --- |
| M1、M4 | 正常 | 一次成功 |
| M2 | 3 秒才应答，超过上限 500 ms | 试 3 次后记为失败，不影响别人 |
| M3 | 第一条连接收到请求就断 | 重连后第 2 次成功 |

Java 里大概会用 Netty，或者线程池加阻塞 IO。Go 里直接写阻塞代码：一个 goroutine 等网络时不占线程，几千台设备就开几千个。项目分三块：`modbus` 管报文，`sim` 是模拟设备，根目录是采集端。

## 二、报文：一问一答各长什么样

Modbus TCP 的报文分两段：7 字节的报文头（MBAP）和后面的功能码加数据。功能码 `03` 是读保持寄存器，每个寄存器 2 字节，高位在前。

<figure class="fig">
<svg viewBox="0 0 760 218" class="dg" role="img" aria-label="图 1：读 2 个寄存器的请求和应答；长度字段从单元号开始数，请求是 6，应答是 7">
<text class="tb" x="20" y="54" dominant-baseline="middle">请求</text>
<rect class="b1" x="130" y="38" width="46" height="32"/>
<text class="tm" x="153" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b1" x="176" y="38" width="46" height="32"/>
<text class="tm" x="199" y="54.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b" x="222" y="38" width="46" height="32"/>
<text class="tm" x="245" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b" x="268" y="38" width="46" height="32"/>
<text class="tm" x="291" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b3" x="314" y="38" width="46" height="32"/>
<text class="tm" x="337" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b3" x="360" y="38" width="46" height="32"/>
<text class="tm" x="383" y="54.5" text-anchor="middle" dominant-baseline="middle">06</text>
<rect class="b" x="406" y="38" width="46" height="32"/>
<text class="tm" x="429" y="54.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b5" x="452" y="38" width="46" height="32"/>
<text class="tm" x="475" y="54.5" text-anchor="middle" dominant-baseline="middle">03</text>
<rect class="b2" x="498" y="38" width="46" height="32"/>
<text class="tm" x="521" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b2" x="544" y="38" width="46" height="32"/>
<text class="tm" x="567" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b2" x="590" y="38" width="46" height="32"/>
<text class="tm" x="613" y="54.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b2" x="636" y="38" width="46" height="32"/>
<text class="tm" x="659" y="54.5" text-anchor="middle" dominant-baseline="middle">02</text>
<text class="ts" x="176" y="22" text-anchor="middle" dominant-baseline="middle">事务号</text>
<text class="ts" x="268" y="22" text-anchor="middle" dominant-baseline="middle">协议号</text>
<text class="ts" x="360" y="22" text-anchor="middle" dominant-baseline="middle">长度</text>
<text class="ts" x="429" y="22" text-anchor="middle" dominant-baseline="middle">单元</text>
<text class="ts" x="475" y="22" text-anchor="middle" dominant-baseline="middle">功能</text>
<text class="ts" x="544" y="22" text-anchor="middle" dominant-baseline="middle">起始地址</text>
<text class="ts" x="636" y="22" text-anchor="middle" dominant-baseline="middle">数量</text>
<text class="tb" x="20" y="144" dominant-baseline="middle">应答</text>
<rect class="b1" x="130" y="128" width="46" height="32"/>
<text class="tm" x="153" y="144.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b1" x="176" y="128" width="46" height="32"/>
<text class="tm" x="199" y="144.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b" x="222" y="128" width="46" height="32"/>
<text class="tm" x="245" y="144.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b" x="268" y="128" width="46" height="32"/>
<text class="tm" x="291" y="144.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b3" x="314" y="128" width="46" height="32"/>
<text class="tm" x="337" y="144.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b3" x="360" y="128" width="46" height="32"/>
<text class="tm" x="383" y="144.5" text-anchor="middle" dominant-baseline="middle">07</text>
<rect class="b" x="406" y="128" width="46" height="32"/>
<text class="tm" x="429" y="144.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b5" x="452" y="128" width="46" height="32"/>
<text class="tm" x="475" y="144.5" text-anchor="middle" dominant-baseline="middle">03</text>
<rect class="b" x="498" y="128" width="46" height="32"/>
<text class="tm" x="521" y="144.5" text-anchor="middle" dominant-baseline="middle">04</text>
<rect class="b2" x="544" y="128" width="46" height="32"/>
<text class="tm" x="567" y="144.5" text-anchor="middle" dominant-baseline="middle">08</text>
<rect class="b2" x="590" y="128" width="46" height="32"/>
<text class="tm" x="613" y="144.5" text-anchor="middle" dominant-baseline="middle">FD</text>
<rect class="b2" x="636" y="128" width="46" height="32"/>
<text class="tm" x="659" y="144.5" text-anchor="middle" dominant-baseline="middle">00</text>
<rect class="b2" x="682" y="128" width="46" height="32"/>
<text class="tm" x="705" y="144.5" text-anchor="middle" dominant-baseline="middle">7D</text>
<text class="ts" x="176" y="112" text-anchor="middle" dominant-baseline="middle">事务号</text>
<text class="ts" x="268" y="112" text-anchor="middle" dominant-baseline="middle">协议号</text>
<text class="ts" x="360" y="112" text-anchor="middle" dominant-baseline="middle">长度</text>
<text class="ts" x="429" y="112" text-anchor="middle" dominant-baseline="middle">单元</text>
<text class="ts" x="475" y="112" text-anchor="middle" dominant-baseline="middle">功能</text>
<text class="ts" x="521" y="112" text-anchor="middle" dominant-baseline="middle">字节数</text>
<text class="ts" x="590" y="112" text-anchor="middle" dominant-baseline="middle">寄存器 0</text>
<text class="ts" x="682" y="112" text-anchor="middle" dominant-baseline="middle">寄存器 1</text>
<line class="l" x1="130" y1="80" x2="406" y2="80"/>
<text class="ts" x="268" y="94" text-anchor="middle" dominant-baseline="middle">报文头前 6 字节</text>
<line class="l" x1="406" y1="170" x2="728" y2="170"/>
<text class="ta" x="567" y="190" text-anchor="middle" dominant-baseline="middle">长度字段数的是这 7 个字节</text>
</svg>
<figcaption>图 1：读 2 个寄存器的请求和应答；长度字段从单元号开始数，请求是 6，应答是 7</figcaption>
</figure>

```go
// 文件：modbus/modbus.go
// Package modbus 只实现 Modbus TCP 的功能码 03：读保持寄存器。
package modbus

import (
	"encoding/binary"
	"fmt"
	"io"
)

var be = binary.BigEndian // 协议规定高位在前

// Request 拼一条请求：从 addr 开始读 n 个寄存器。
func Request(tx uint16, unit byte, addr, n uint16) []byte {
	b := be.AppendUint16(nil, tx)
	b = append(b, 0, 0, 0, 6, unit, 3) // 协议号 0，后面还有 6 字节
	b = be.AppendUint16(b, addr)
	return be.AppendUint16(b, n)
}

// ReadFrame 先读 7 字节报文头，再按长度读完剩下的部分。
func ReadFrame(r io.Reader) (tx uint16, pdu []byte, err error) {
	var head [7]byte
	if _, err := io.ReadFull(r, head[:]); err != nil {
		return 0, nil, err
	}
	size := int(be.Uint16(head[4:])) - 1 // 长度字段包含单元号这 1 字节
	if size < 2 || size > 253 {
		return 0, nil, fmt.Errorf("长度字段不合理：%d", size+1)
	}
	pdu = make([]byte, size)
	_, err = io.ReadFull(r, pdu)
	return be.Uint16(head[:]), pdu, err
}
```

TCP 是字节流，一次 `Read` 可能只拿到半帧，所以用 `io.ReadFull` 先读满 7 字节，再按长度读剩下的。长度来自对方，**必须先检查范围再分配内存**：功能码加数据最多 253 字节。

```go
// 文件：modbus/client.go
package modbus

import (
	"fmt"
	"io"
)

// Read 发一次请求并等它的应答，返回 n 个寄存器的原始值。
func Read(rw io.ReadWriter, tx uint16, unit byte, addr, n uint16) ([]uint16, error) {
	if _, err := rw.Write(Request(tx, unit, addr, n)); err != nil {
		return nil, err
	}
	got, pdu, err := ReadFrame(rw)
	switch {
	case err != nil:
		return nil, err
	case got != tx:
		return nil, fmt.Errorf("事务号不匹配：发 %d 收 %d", tx, got)
	case pdu[0] == 0x83: // 功能码最高位置 1 表示异常应答
		return nil, fmt.Errorf("设备返回异常码 %d", pdu[1])
	case pdu[0] != 3 || len(pdu) != 2+2*int(n) || int(pdu[1]) != 2*int(n):
		return nil, fmt.Errorf("应答格式不对：% x", pdu)
	}
	regs := make([]uint16, n)
	for i := range regs {
		regs[i] = be.Uint16(pdu[2+2*i:])
	}
	return regs, nil
}
```

参数用 `io.ReadWriter` 而不是 `net.Conn`，测试时塞一个内存对象就行，见[接口](#/core/interface)。

## 三、模拟设备

```go
// 文件：sim/sim.go
// Package sim 模拟电表：寄存器 0 是电压 ×10，寄存器 1 是电流 ×100。
package sim

import (
	"encoding/binary"
	"io"
	"net"
	"time"
)

// Start 启动一台设备：delay 是应答延迟，前 drops 条连接收到请求就断开。
func Start(delay time.Duration, drops int) string {
	ln, _ := net.Listen("tcp", "127.0.0.1:0") // 只是模拟，省略错误处理
	go func() {
		for i := 0; ; i++ {
			conn, _ := ln.Accept()
			go serve(conn, delay, i < drops)
		}
	}()
	return ln.Addr().String()
}

func serve(conn net.Conn, delay time.Duration, drop bool) {
	defer conn.Close()
	regs, req := []uint16{2301, 125}, make([]byte, 12)
	for {
		if _, err := io.ReadFull(conn, req); err != nil || drop {
			return // 对方关了连接，或者模拟断线
		}
		time.Sleep(delay)
		addr, n := binary.BigEndian.Uint16(req[8:]), binary.BigEndian.Uint16(req[10:])
		out := []byte{req[0], req[1], 0, 0, 0, byte(3 + 2*n), req[6], 3, byte(2 * n)}
		for _, v := range regs[addr : addr+n] {
			out = binary.BigEndian.AppendUint16(out, v)
		}
		conn.Write(out)
	}
}
```

监听 `127.0.0.1:0` 表示让系统挑一个空闲端口，例子和测试都该这么写，不会撞端口。

## 四、采集端

骨架是「每台设备一个循环」。不用「每轮把所有设备派给工作池」的写法，因为那样要等最慢的一台读完，才能开始下一轮：

```go
// 文件：collector.go
package main

import (
	"context"
	"sync"
	"time"
)

type Collector struct {
	Meters   map[string]string // 编号 → 地址
	Interval time.Duration     // 采集周期
	Timeout  time.Duration     // 单次读的上限
	Tries    int               // 每个周期最多试几次
	Backoff  time.Duration     // 第一次重试前等多久，之后翻倍
	Slots    chan struct{}     // 容量就是并发上限
	Store    *Store
}

// Run 每台设备一个 goroutine；ctx 取消后，等它们全部退出才返回。
func (c *Collector) Run(ctx context.Context) {
	var wg sync.WaitGroup
	for meter, addr := range c.Meters {
		wg.Go(func() {
			l := &link{addr: addr}
			defer l.close()
			tick := time.NewTicker(c.Interval)
			defer tick.Stop()
			for ctx.Err() == nil {
				c.poll(ctx, meter, l)
				select {
				case <-tick.C:
				case <-ctx.Done():
				}
			}
		})
	}
	wg.Wait()
}
```

```go
// 文件：poll.go
package main

import (
	"context"
	"math/rand/v2"
)

// poll 采一次，失败就退避重试。
func (c *Collector) poll(ctx context.Context, meter string, l *link) {
	last, wait := Reading{Meter: meter}, c.Backoff
	for last.Tries < c.Tries {
		if last.Tries > 0 {
			sleep(ctx, wait/2+rand.N(wait/2)) // 一半固定一半随机
			wait *= 2
		}
		select {
		case c.Slots <- struct{}{}: // 拿到名额才去读
		case <-ctx.Done():
			return // 是我们要退出，不算设备故障
		}
		last.Tries++
		regs, err := l.read(ctx, c.Timeout)
		<-c.Slots // 退避前就还掉，不占着名额睡觉
		if err == nil {
			last.Voltage, last.Current = float64(regs[0])/10, float64(regs[1])/100
			last.Err = ""
			break
		}
		last.Err = err.Error()
	}
	if ctx.Err() == nil {
		c.Store.Put(last)
	}
}
```

```go
// 文件：link.go
package main

import (
	"app/modbus"
	"context"
	"fmt"
	"net"
	"time"
)

// link 是到一台设备的长连接，只归一个 goroutine 使用，所以不加锁。
type link struct {
	addr string
	conn net.Conn
	tx   uint16
}

func (l *link) read(ctx context.Context, timeout time.Duration) ([]uint16, error) {
	ctx, cancel := context.WithTimeout(ctx, timeout) // 建连接也算在内
	defer cancel()
	if l.conn == nil {
		conn, err := new(net.Dialer).DialContext(ctx, "tcp", l.addr)
		if err != nil {
			return nil, err
		}
		l.conn = conn
	}
	conn := l.conn // 超时或取消时，把截止时间设到过去，让阻塞的读写立刻返回
	defer context.AfterFunc(ctx, func() { conn.SetDeadline(time.Unix(1, 0)) })()
	l.tx++
	regs, err := modbus.Read(conn, l.tx, 1, 0, 2)
	if err != nil {
		l.close() // 出过错的连接不再用
		if ctx.Err() != nil {
			err = fmt.Errorf("%v 内没有应答", timeout)
		}
	}
	return regs, err
}
```

几个设计决定：

| 决定 | 理由 | 换一种会怎样 |
| --- | --- | --- |
| 一条连接只归一个 goroutine | 不加锁，应答不会串 | 共享连接要自己做配对，见深化 |
| `Slots` 限制同时读的数量 | 防止几千台一起建连接 | 句柄耗尽，交换机或网关被打满 |
| 退避前先还名额 | 睡觉不该占资源 | 坏设备一多，好设备也排不上队 |
| 退避时间一半是随机的 | 大家不会同一时刻重试 | 断电恢复后，所有设备同时来连 |
| 失败也写进 `Store` | 查询方能分清「没读到」和「读到 0」 | 旧数据冒充新数据 |
| 退出造成的失败不记 | 不是设备的问题 | 每次发版都出一批假告警 |

阻塞在 `conn.Read` 上的 goroutine 看不到 `ctx`，这是取消不生效最常见的原因。`link.read` 用 `context.AfterFunc` 把两者接起来：`ctx` 一到期或被取消，就把连接的截止时间改到过去，阻塞的读写立刻返回。

## 五、查询接口与运行

```go
// 文件：store.go
package main

import (
	"encoding/json"
	"maps"
	"net/http"
	"slices"
	"sync"
)

// Reading 是一块表最近一次采集的结果，失败也要记。
type Reading struct {
	Meter   string  `json:"meter"`
	Voltage float64 `json:"voltage,omitzero"`
	Current float64 `json:"current,omitzero"`
	Tries   int     `json:"tries"`
	Err     string  `json:"err,omitzero"`
}

type Store struct {
	mu   sync.RWMutex
	last map[string]Reading
}

func (s *Store) Put(r Reading) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.last[r.Meter] = r
}

func (s *Store) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	s.mu.RLock()
	all := []Reading{}
	for _, id := range slices.Sorted(maps.Keys(s.last)) {
		all = append(all, s.last[id])
	}
	s.mu.RUnlock() // 先放锁再写网络，慢客户端不会卡住采集
	json.NewEncoder(w).Encode(all)
}
```

```go
// 文件：helper.go
package main

import (
	"context"
	"encoding/json"
	"net/http"
	"time"
)

func (l *link) close() {
	if l.conn != nil {
		l.conn.Close()
		l.conn = nil
	}
}

func sleep(ctx context.Context, d time.Duration) {
	select {
	case <-time.After(d):
	case <-ctx.Done():
	}
}

// waitAll 反复查询接口，直到 n 块表都有结果。
func waitAll(url string, n int) []Reading {
	for {
		time.Sleep(50 * time.Millisecond)
		resp, err := http.Get(url)
		if err != nil {
			panic(err)
		}
		var all []Reading // 每次都用新的切片接，原因见常见坑
		json.NewDecoder(resp.Body).Decode(&all)
		resp.Body.Close()
		if len(all) == n {
			return all
		}
	}
}
```

```go
// 文件：main.go
package main

import (
	"app/sim"
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"time"
)

func main() {
	ctx, cancel := context.WithCancel(context.Background())
	c := &Collector{
		Meters: map[string]string{
			"M1": sim.Start(0, 0),
			"M2": sim.Start(3*time.Second, 0), // 太慢，每次都超时
			"M3": sim.Start(0, 1),             // 第一条连接会断
			"M4": sim.Start(0, 0),
		},
		Interval: time.Minute, Timeout: 500 * time.Millisecond,
		Tries: 3, Backoff: 100 * time.Millisecond,
		Slots: make(chan struct{}, 2),
		Store: &Store{last: map[string]Reading{}},
	}
	mux := http.NewServeMux()
	mux.Handle("GET /meters", c.Store)
	srv := httptest.NewServer(mux) // 线上换成带超时的 http.Server
	defer srv.Close()

	done := make(chan struct{})
	go func() { c.Run(ctx); close(done) }()
	for _, r := range waitAll(srv.URL+"/meters", len(c.Meters)) {
		fmt.Printf("%+v\n", r)
	}
	cancel() // 相当于收到退出信号
	<-done
	fmt.Println("采集端全部退出")
}
```

```console
$ go run .
{Meter:M1 Voltage:230.1 Current:1.25 Tries:1 Err:}
{Meter:M2 Voltage:0 Current:0 Tries:3 Err:500ms 内没有应答}
{Meter:M3 Voltage:230.1 Current:1.25 Tries:2 Err:}
{Meter:M4 Voltage:230.1 Current:1.25 Tries:1 Err:}
采集端全部退出
```

- M2 失败了，但 M1、M4 早就有结果；M3 断线后重连，`Tries` 是 2。
- `cancel()` 之后，四个 goroutine 都从 `select` 里醒来退出，`Run` 等齐了才返回。线上把 `cancel` 换成 `signal.NotifyContext`，HTTP 服务也要一起停，见[优雅退出](#/app/http)。
- 这里只存最近一次。要存历史就在 `Put` 旁边加一个带缓冲的 channel，由单独的 goroutine 批量写库，数据库用法见[database/sql](#/app/database)。

## 例子：把 M2 的时间线推一遍

在循环里加上计时打印，本机（Go 1.25.1、Windows、28 逻辑核）某一次运行的记录画出来是这样：

<figure class="fig">
<svg viewBox="0 0 760 212" class="dg" role="img" aria-label="图 2：并发上限是 2，M2 占住一个名额时，另外三块表轮流用剩下的那个，几毫秒就读完了">
<text class="tb" x="20" y="34" dominant-baseline="middle">M1、M4</text>
<rect class="b2" x="90" y="20" width="8" height="28"/>
<text class="ts" x="106" y="34" dominant-baseline="middle">3 ms 内读完</text>
<text class="tb" x="20" y="84" dominant-baseline="middle">M3</text>
<rect class="b4" x="90" y="70" width="8" height="28"/>
<rect class="b2" x="116" y="70" width="8" height="28"/>
<text class="ts" x="132" y="84" dominant-baseline="middle">第一次断线，72 ms 时重试成功</text>
<text class="tb" x="20" y="134" dominant-baseline="middle">M2</text>
<rect class="b3" x="90" y="120" width="181" height="28"/>
<text class="ts" x="180.5" y="134.5" text-anchor="middle" dominant-baseline="middle">第 1 次，等 500 ms</text>
<rect class="b3" x="301" y="120" width="180" height="28"/>
<text class="ts" x="391" y="134.5" text-anchor="middle" dominant-baseline="middle">第 2 次</text>
<rect class="b3" x="545" y="120" width="180" height="28"/>
<text class="ts" x="635" y="134.5" text-anchor="middle" dominant-baseline="middle">第 3 次</text>
<text class="ts" x="286" y="160" text-anchor="middle" dominant-baseline="middle">退避 83</text>
<text class="ts" x="513" y="160" text-anchor="middle" dominant-baseline="middle">退避 178</text>
<line class="l" x1="90" y1="180" x2="740" y2="180" marker-end="url(#arr)"/>
<text class="ts" x="90" y="196" dominant-baseline="middle">0</text>
<text class="ts" x="271" y="196" text-anchor="middle" dominant-baseline="middle">502 ms</text>
<text class="ts" x="481" y="196" text-anchor="middle" dominant-baseline="middle">1086 ms</text>
<text class="ts" x="716" y="196" text-anchor="middle" dominant-baseline="middle">1764 ms</text>
</svg>
<figcaption>图 2：并发上限是 2，M2 占住一个名额时，另外三块表轮流用剩下的那个，几毫秒就读完了</figcaption>
</figure>

M2 每一步的时间都能算出来（`Timeout` 500 ms、`Backoff` 100 ms、最多 3 次）：

| 步骤 | 计算 | 范围 | 这次实测 |
| --- | --- | --- | --- |
| 第 1 次读 | 等满上限 | 500 ms | 2 → 502 |
| 退避 | 50 + 随机 0～50 | 50～100 ms | 83 |
| 第 2 次读 | 等满上限 | 500 ms | 585 → 1086 |
| 退避，基数翻倍 | 100 + 随机 0～100 | 100～200 ms | 178 |
| 第 3 次读 | 等满上限 | 500 ms | 1264 → 1764 |
| 合计 | | 1.65～1.8 s | 1.76 s |

**采集周期必须大于这个合计**，否则一台坏设备永远在追赶自己的下一轮。

并发上限也能这样估。1000 台设备，正常的一次读 20 ms，其中 100 台离线，上限 50：正常的要 900 × 20 ÷ 50 = 360 ms，离线的要 100 × 3 × 500 ÷ 50 = 3000 ms。时间几乎都花在离线设备上，所以该先缩短它们的超时、或者连续失败后降低采集频率，而不是一味加大并发。

## 深化：超时之后为什么要关连接

超时只说明「我不等了」，设备并不知道，应答还是会发过来。下面让设备 500 ms 才应答，第一次只等 100 ms，**不关连接**接着发第二个请求：

```go
// 文件：late/main.go
package main

import (
	"fmt"
	"net"
	"time"

	"app/modbus"
	"app/sim"
)

func main() {
	addr := sim.Start(500*time.Millisecond, 0)
	conn, err := net.Dial("tcp", addr)
	if err != nil {
		panic(err)
	}
	conn.Write(modbus.Request(1, 1, 0, 1)) // 读电压，应该得到 2301
	conn.SetReadDeadline(time.Now().Add(100 * time.Millisecond))
	_, _, err = modbus.ReadFrame(conn)
	fmt.Println("第 1 次超时：", err != nil)

	conn.Write(modbus.Request(2, 1, 1, 1)) // 没关连接，接着读电流，应该得到 125
	conn.SetReadDeadline(time.Now().Add(10 * time.Second))
	tx, pdu, err := modbus.ReadFrame(conn)
	fmt.Printf("第 2 次收到：事务号=%d 数据=% x err=%v\n", tx, pdu, err)
	fmt.Println("当成电流就是", float64(int(pdu[2])<<8|int(pdu[3]))/100, "A")
}
```

```console
$ go run ./late
第 1 次超时： true
第 2 次收到：事务号=1 数据=03 02 08 fd err=<nil>
当成电流就是 23.01 A
```

<figure class="fig">
<svg viewBox="0 0 760 196" class="dg" role="img" aria-label="图 3：第 2 次读到的是第 1 次迟到的应答，2301 被当成电流，算出 23.01 A，真实值是 1.25 A">
<text class="tb" x="20" y="44" dominant-baseline="middle">采集端</text>
<text class="tb" x="20" y="154" dominant-baseline="middle">设备</text>
<line class="l" x1="90" y1="44" x2="740" y2="44"/>
<line class="l" x1="90" y1="154" x2="740" y2="154"/>
<line class="l" x1="110" y1="44" x2="130" y2="154" marker-end="url(#arr)"/>
<text class="ts" x="134" y="100" dominant-baseline="middle">请求 1：电压</text>
<rect class="b4" x="210" y="30" width="80" height="28"/>
<text class="ts" x="250" y="44.5" text-anchor="middle" dominant-baseline="middle">100 ms 超时</text>
<line class="l" x1="290" y1="44" x2="310" y2="154" marker-end="url(#arr)"/>
<text class="ts" x="314" y="100" dominant-baseline="middle">请求 2：电流</text>
<line class="la" x1="500" y1="154" x2="520" y2="44" marker-end="url(#arr-a)"/>
<text class="ta" x="524" y="100" dominant-baseline="middle">应答 1：2301</text>
<rect class="b4" x="480" y="14" width="80" height="30"/>
<text class="ts" x="520" y="29.5" text-anchor="middle" dominant-baseline="middle">误当电流</text>
<line class="ld" x1="690" y1="154" x2="710" y2="44" marker-end="url(#arr)"/>
<text class="ts" x="690" y="100" text-anchor="end" dominant-baseline="middle">应答 2：125</text>
<text class="ts" x="110" y="178" text-anchor="middle" dominant-baseline="middle">0 ms</text>
<text class="ts" x="500" y="178" text-anchor="middle" dominant-baseline="middle">500 ms</text>
<text class="ts" x="690" y="178" text-anchor="middle" dominant-baseline="middle">1000 ms</text>
</svg>
<figcaption>图 3：第 2 次读到的是第 1 次迟到的应答，2301 被当成电流，算出 23.01 A，真实值是 1.25 A</figcaption>
</figure>

更糟的是，从这里开始每一次都错位一格，而且不报错，只是数不对。处理办法有三种：

1. **关掉重连**：旧应答跟着旧连接一起作废。实现最简单，本项目用这个。代价是设备慢的时候会反复建连接。
2. **核对事务号**：收到的和发出的不一致就丢掉，继续读下一帧。`modbus.Read` 已经检查了，不一致会报错，相当于多一道保险。
3. **一条连接并发多个请求**：单独一个 goroutine 负责读，用 `map[uint16]chan` 按事务号把应答交给等待者。数据库驱动、RPC 框架常这么做，吞吐高，但要处理超时清理和连接断开时通知所有人。很多设备同一时刻只处理一个请求，做了也没用。

选哪种看协议：串口上的 Modbus RTU 没有事务号，只能靠「丢弃残留数据 + 等够间隔」。

## 常见坑

- **只给建连接设超时**：`DialTimeout` 管不到后面的读，设备接受连接后不说话，goroutine 就一直卡着。每次读写都要有上限。
- **截止时间设一次就不管了**：`SetDeadline` 是一个绝对时刻，不是「每次最多等多久」。长连接每次读之前都要重设。
- **解析 JSON 时复用旧切片**：`Decode(&all)` 会沿用旧元素的内存，新数据里省略的字段保留旧值。我写 `waitAll` 时就遇到了：M2 明明失败，却显示 230.1 V。每次用新变量接。
- **重试不分错误**：设备返回异常码 2（地址不存在），重试一百次也一样。超时和断线才值得重试，这个例子为了简短没有区分。
- **所有设备用整点对齐的定时器**：一到整点几千个请求同时发出。启动时给每台设备加一段随机延迟，把它们错开。

## 自测题

> [!QUESTION] 应答是 `00 05 00 00 00 05 01 03 02 09 1A`，读到的寄存器是多少？换算成电压呢？
> 长度 5 表示后面是单元号、功能码、字节数和 2 字节数据。`09 1A` = 9 × 256 + 26 = 2330，除以 10 是 233.0 V。

> [!QUESTION] 如果把 `<-c.Slots` 放到退避之后，会怎样？
> 坏设备睡觉时也占着名额。上限 2、有两台离线设备时，它们会在大部分时间里占满名额，正常设备要等很久才轮到。

> [!QUESTION] 为什么 `link` 里的 `conn` 和 `tx` 不加锁？
> 每个 `link` 在设备自己的 goroutine 里创建和使用，没有第二个 goroutine 读写它们。`AfterFunc` 的回调只调用 `conn.SetDeadline`，它本身是并发安全的。

> [!QUESTION] `Timeout` 1 秒、`Tries` 4、`Backoff` 200 ms，一轮最坏多久？
> 4 次读 4 秒，三次退避最多 200 + 400 + 800 = 1400 ms，合计 5.4 秒。采集周期要比它长。

> [!QUESTION] `ServeHTTP` 为什么先放读锁，再 `Encode` 给客户端？
> 写网络可能很慢。拿着读锁写，`Put` 要的写锁就等不到，一个慢客户端能让所有采集 goroutine 卡在写结果上。
