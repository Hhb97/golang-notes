---
level: 深入
tags: [pprof, 逃逸分析, 基准测试, sync.Pool, 伪共享]
summary: 用基准和 pprof 找到真正的热点，把一个汇总函数从 1.4 万次分配降到 8 次，并认识逃逸、对象池和伪共享。
---

# 性能：先测量，再减少分配

> [!ABSTRACT] 一句话版本
> - 顺序固定：**写基准 → pprof 找热点 → 只改一处 → 再测**。凭感觉改，多半改在不要紧的地方。
> - Go 服务里最常见的浪费是**堆分配**：它本身花时间，还让垃圾回收更频繁。先看 `allocs/op`，它最稳定。
> - 预分配、`strings.Builder`、`strconv` 这三样最划算；`sync.Pool` 和结构体对齐留到有数据证明需要时。

## 一、先测，再改

| 要回答的问题 | Go 自带的工具 | Java 里对应的 |
| --- | --- | --- |
| 这个函数一次多久、分配多少 | `go test -bench` | JMH |
| CPU 花在哪、谁在分配 | `pprof` | async-profiler |
| 某一刻各个 goroutine 在等什么 | `runtime/trace` | JFR |
| 按真实负载优化编译结果 | PGO | JIT 的运行时采样 |

Go 不用预热，但单次基准照样会抖。改之前和改之后各跑 10 遍，用官方的 `benchstat` 比较：

```bash
go test -run '^$' -bench . -benchmem -count=10 ./report > old.txt
# 改代码
go test -run '^$' -bench . -benchmem -count=10 ./report > new.txt
go run golang.org/x/perf/cmd/benchstat@latest old.txt new.txt
```

显示 `~` 说明差别没超过噪声，这次改动**不算有效**。

## 二、用 pprof 找热点

下面的函数汇总一天的读数，每行是「表号,时间,电量」。功能正确，写法也很常见：

```go
// 文件：report/slow.go
package report

import (
	"fmt"
	"maps"
	"slices"
	"strconv"
	"strings"
)

func Slow(text string) string {
	sum := map[string]float64{}
	for _, line := range strings.Split(text, "\n") {
		f := strings.Split(line, ",")
		v, err := strconv.ParseFloat(f[2], 64)
		if err != nil {
			continue
		}
		sum[f[0]] += v
	}
	out := ""
	for _, id := range slices.Sorted(maps.Keys(sum)) {
		out += fmt.Sprintf("%s=%.1f\n", id, sum[id])
	}
	return out
}
```

输入是 1000 块表、每块 10 条，共 1 万行。先采内存样本：

```console
# 示意
$ go test -run '^$' -bench Slow -memprofile mem.out ./report
$ go tool pprof -sample_index=alloc_space -top mem.out
Type: alloc_space
      flat  flat%   sum%        cum   cum%
 2686.45MB 87.92% 87.92%  3050.07MB 99.82%  app/report.Slow
  332.44MB 10.88% 98.80%   332.44MB 10.88%  strings.genSplit
       9MB  0.29% 99.09%    16.03MB  0.52%  fmt.Sprintf
$ go tool pprof -sample_index=alloc_space -list Slow mem.out
   255.01MB     15:  f := strings.Split(line, ",")
     2.59GB     24:  out += fmt.Sprintf("%s=%.1f\n", id, sum[id])
```

（删掉了无关的行）累计分配约 3 GB，其中 2.59 GB 出在拼接那一行。

- `flat` 是函数自己分配的，`cum` 连同它调用的函数一起算。先按 `flat` 找到函数，再用 `-list` 看到具体哪一行。
- 换成 `-sample_index=alloc_objects` 看**次数**，排第一的会变成 `strings.Split`。内存剖析有四种口径：`alloc_*` 是累计分配，查「为什么 GC 忙」；`inuse_*` 是还活着的，查「内存为什么不降」。
- CPU 用 `-cpuprofile cpu.out`。`go tool pprof -http=:8081 mem.out` 会打开网页，看火焰图更直观。

## 三、逃逸分析：变量放栈还是放堆

栈上的变量随函数返回一起消失，不花回收的钱。编译器在编译时决定放哪儿，结果可以直接打印：

```go
// 文件：esc/esc.go
package esc

import "fmt"

type Reading struct {
	ID string
	V  float64
}

func byPointer() *Reading {
	r := Reading{"M1", 230.5}
	return &r // 函数返回后还有人用
}

func local() float64 {
	r := &Reading{"M1", 230.5} // 取了地址，但没传出去
	return r.V
}

func show(v float64) { fmt.Println(v) } // 参数类型是 any
```

```console
$ go build -gcflags=-m ./esc
# app/esc
esc/esc.go:11:6: can inline byPointer
esc/esc.go:16:6: can inline local
esc/esc.go:21:6: can inline show
esc/esc.go:21:35: inlining call to fmt.Println
esc/esc.go:12:2: moved to heap: r
esc/esc.go:17:7: &Reading{...} does not escape
esc/esc.go:21:35: ... argument does not escape
esc/esc.go:21:36: v escapes to heap
```

`moved to heap` 和 `escapes to heap` 就是上堆，`does not escape` 留在栈上。看 `local` 就知道：**用了 `&` 不等于上堆**，关键是指针会不会活得比函数久。JVM 的逃逸分析在运行时由 JIT 做，平时看不到结果。

常见的上堆原因：返回局部变量的指针；放进 `any` 或接口（`fmt` 系列函数都是）；被活得更久的闭包捕获；指针存进 map 或 channel；大块内存。1.25 和 1.26 都让更多切片能留在栈上，升级编译器就有收益。

小结构体直接返回值。为了「省拷贝」改成返回指针，往往多出一次堆分配，见[指针与值](#/core/pointer)。

## 四、减少分配的几招

本机实测（Go 1.25.1、Windows、28 逻辑核，多轮中位数）：

| 场景 | 改之前 | 改之后 |
| --- | --- | --- |
| 追加 1000 个 `float64` | `append` 到空切片：12 次，25 KB | `make([]float64, 0, 1000)`：1 次，8 KB |
| 拼 1000 段 6 字节文本 | `+=`：999 次，3.2 MB | `strings.Builder` 加 `Grow`：1 次，6 KB |
| 数字转文本 | `fmt.Sprintf("%.1f")`：1 次，约 110 ns | `strconv.AppendFloat` 写进已有缓冲：0 次，约 64 ns |
| 每次攒 6 KB 报文 | 每次新建 `bytes.Buffer`：7 次，16 KB | `sync.Pool` 复用：0 次 |

前三招几乎没有代价，能预估大小就写上。为什么空切片要分配 12 次，见[切片](#/core/slice)。

`sync.Pool` 要谨慎一些。它适合**又大、又临时、又频繁**的对象：

```go
var bufPool = sync.Pool{New: func() any { return new(bytes.Buffer) }}

func encode(id string, v float64) string {
	buf := bufPool.Get().(*bytes.Buffer)
	defer bufPool.Put(buf)
	buf.Reset() // 里面可能还有上一次的内容
	fmt.Fprintf(buf, "%s=%.1f", id, v)
	return buf.String() // 拷贝一份再返回，不能把 buf.Bytes() 交出去
}

func main() { fmt.Println(encode("M1", 230.5), encode("M2", 231)) }
```

```output
M1=230.5 M2=231.0
```

放回去之后就不能再用，否则两个请求会写同一块内存，出现串数据。偶尔撑到几 MB 的缓冲别放回去，会一直占着内存。池里的东西随时可能被 GC 清掉，所以它**不能当连接池**。

## 五、线上采样

```go
// 示意
import _ "net/http/pprof" // 副作用：把 /debug/pprof/ 注册到 http.DefaultServeMux
go func() { log.Println(http.ListenAndServe("127.0.0.1:6060", nil)) }()
```

```bash
go tool pprof 'http://127.0.0.1:6060/debug/pprof/profile?seconds=30'   # CPU
go tool pprof http://127.0.0.1:6060/debug/pprof/heap                   # 内存
curl -o goroutines.txt 'http://127.0.0.1:6060/debug/pprof/goroutine?debug=1'
```

> [!CAUTION] 不要让 /debug/pprof/ 能从公网访问
> 它会暴露函数名、启动参数和 goroutine 堆栈，别人还能反复触发采样拖慢服务。单独监听本机端口，对外的服务用自己的 `http.NewServeMux()`，不要用默认的那个。

`pprof` 回答「时间花在哪」，回答不了「为什么卡了 200 毫秒却没用 CPU」。后者要看 `runtime/trace`，它记下每个 goroutine 的调度、阻塞和 GC。一直开着代价太大，1.25 加了 `trace.FlightRecorder`：只在内存里保留最近几秒，出现慢请求时再写到文件，用 `go tool trace` 打开。

```go
// 示意
fr := trace.NewFlightRecorder(trace.FlightRecorderConfig{MinAge: 5 * time.Second})
fr.Start() // 服务启动时开一次
// 某个请求超过 1 秒时
fr.WriteTo(file) // 写出最近几秒的记录
```

最后是 PGO：把线上采到的 CPU 样本存成 `default.pgo`，放在 `main` 包目录下，`go build` 会自动用它决定多内联哪些热点函数。官方给出的收益是 2%～14%，代码一行不用改，适合放在最后做。

## 例子：三轮把 1.4 万次分配降到 8 次

第二节的 `Slow`，每轮只改一处。基准的输入固定，18 轮取中位数：

| 版本 | 改了什么 | 耗时 | B/op | allocs/op |
| --- | --- | --- | --- | --- |
| 原始 | | 2.5 ms | 6,585 KB | 14,047 |
| 第 1 轮 | `out +=` 换成 `strings.Builder` | 1.25 ms | 860 KB | 12,051 |
| 第 2 轮 | 两处 `Split` 换成 `SplitSeq` 和 `Cut` | 0.90 ms | 215 KB | 2,050 |
| 第 3 轮 | 预分配，`Fprintf` 换成 `strconv` | 0.64 ms | 98 KB | 8 |

测试机有大小核，还跑着别的程序，单轮耗时能差一倍；分配次数每轮都一样，所以先看后两列。每一步省了多少，可以自己算出来：

**第 1 轮**：结果共 10,857 字节、1000 行，平均每行约 10.86 字节。`+=` 每次都新建一个字符串，把前面的全抄一遍：

<figure class="fig">
<svg viewBox="0 0 760 176" class="dg" role="img" aria-label="图 1：每次 += 都把已有内容整个再抄一遍，1000 次加起来约 5.4 MB，而最终结果只有 10.9 KB">
<text class="ts" x="20" y="30" dominant-baseline="middle">第 1 次</text>
<rect class="b1" x="90" y="18" width="12" height="24"/>
<text class="ts" x="112" y="30" dominant-baseline="middle">11 B</text>
<text class="ts" x="20" y="66" dominant-baseline="middle">第 2 次</text>
<rect class="b4" x="90" y="54" width="12" height="24"/>
<rect class="b1" x="102" y="54" width="12" height="24"/>
<text class="ts" x="124" y="66" dominant-baseline="middle">22 B</text>
<text class="ts" x="20" y="102" dominant-baseline="middle">第 3 次</text>
<rect class="b4" x="90" y="90" width="24" height="24"/>
<rect class="b1" x="114" y="90" width="12" height="24"/>
<text class="ts" x="136" y="102" dominant-baseline="middle">33 B</text>
<text class="tb" x="40" y="128" text-anchor="middle" dominant-baseline="middle">⋮</text>
<text class="ts" x="20" y="152" dominant-baseline="middle">第 1000 次</text>
<rect class="b4" x="90" y="140" width="480" height="24"/>
<text class="ts" x="330" y="152.5" text-anchor="middle" dominant-baseline="middle">抄一遍前 999 行</text>
<rect class="b1" x="570" y="140" width="12" height="24"/>
<text class="ts" x="594" y="152" dominant-baseline="middle">10,857 B</text>
<rect class="b4" x="420" y="18" width="20" height="20"/>
<text class="ts" x="448" y="28" dominant-baseline="middle">重复抄的旧内容</text>
<rect class="b1" x="580" y="18" width="20" height="20"/>
<text class="ts" x="608" y="28" dominant-baseline="middle">新加的一行</text>
<text class="ta" x="420" y="76" dominant-baseline="middle">10.86 × (1 + 2 + … + 1000) ≈ 5.4 MB</text>
</svg>
<figcaption>图 1：每次 += 都把已有内容整个再抄一遍，1000 次加起来约 5.4 MB，而最终结果只有 10.9 KB</figcaption>
</figure>

实测省了 5.7 MB，多出的部分主要是内存分配按规格向上取整。

**第 2 轮**：每行 `Split` 出 3 段，分配一个能放 3 个 `string` 的切片，3 × 16 = 48 字节，1 万行就是 480 KB、1 万次；外层按换行切又要 1 万 × 16 = 160 KB。合计约 640 KB，正好是 860 和 215 的差。`SplitSeq`（1.24）逐段给出子串，`Cut` 直接返回两段，都不用切片。

**第 3 轮**：`Fprintf` 每行有两个参数装进 `any`，1000 行就是 2000 次。

```go
// 文件：report/fast.go
package report

import (
	"maps"
	"slices"
	"strconv"
	"strings"
)

func Fast(text string) string {
	sum := make(map[string]float64, 1000)
	for line := range strings.SplitSeq(text, "\n") {
		id, rest, _ := strings.Cut(line, ",")
		_, kwh, _ := strings.Cut(rest, ",")
		v, err := strconv.ParseFloat(kwh, 64)
		if err != nil {
			continue
		}
		sum[id] += v
	}
	ids := slices.AppendSeq(make([]string, 0, len(sum)), maps.Keys(sum))
	slices.Sort(ids)
	buf := make([]byte, 0, len(ids)*16)
	for _, id := range ids {
		buf = append(buf, id...)
		buf = append(buf, '=')
		buf = strconv.AppendFloat(buf, sum[id], 'f', 1, 64)
		buf = append(buf, '\n')
	}
	return string(buf)
}
```

用测试盯住两个版本结果一致，顺手把分配次数也锁住：

```go
// 文件：report/report_test.go
package report

import (
	"fmt"
	"strings"
	"testing"
)

func input() string {
	var sb strings.Builder
	for h := range 10 {
		for m := range 1000 {
			fmt.Fprintf(&sb, "M%04d,%02d:00,%d.%d\n", m, h, m%7, h)
		}
	}
	return strings.TrimSuffix(sb.String(), "\n")
}

func TestFast(t *testing.T) {
	in := input()
	if Fast(in) != Slow(in) {
		t.Fatal("结果不一致")
	}
	if n := testing.AllocsPerRun(5, func() { Fast(in) }); n > 20 {
		t.Errorf("分配了 %v 次，超出预算", n)
	}
}

func BenchmarkSlow(b *testing.B) {
	in := input()
	for b.Loop() {
		Slow(in)
	}
}
```

```console
$ go test ./report
ok  	app/report	...
```

前两轮没让代码变难读，应该改。第 3 轮多了手工拼接，真在热点上才值得。

## 深化：两个不相干的变量互相拖慢

CPU 按**缓存行**搬内存，x86 上一行 64 字节。两个核各写各的变量，如果它们恰好在同一行，这一行就要在两个核之间来回传，叫**伪共享**：

<figure class="fig">
<svg viewBox="0 0 760 176" class="dg" role="img" aria-label="图 2：左边两个计数器挤在一行，任何一边写都让另一边的缓存失效；右边隔开 64 字节就互不影响">
<text class="tb" x="20" y="24" dominant-baseline="middle">挨在一起</text>
<rect class="b1" x="20" y="40" width="40" height="34"/>
<text class="tm" x="40" y="57.5" text-anchor="middle" dominant-baseline="middle">a</text>
<rect class="b2" x="60" y="40" width="40" height="34"/>
<text class="tm" x="80" y="57.5" text-anchor="middle" dominant-baseline="middle">b</text>
<rect class="b" x="100" y="40" width="40" height="34"/>
<rect class="b" x="140" y="40" width="40" height="34"/>
<rect class="b" x="180" y="40" width="40" height="34"/>
<rect class="b" x="220" y="40" width="40" height="34"/>
<rect class="b" x="260" y="40" width="40" height="34"/>
<rect class="b" x="300" y="40" width="40" height="34"/>
<text class="ts" x="190" y="94" dominant-baseline="middle">同一个缓存行（64 字节）</text>
<rect class="b" x="20" y="126" width="110" height="36" rx="8"/>
<text class="tb" x="75" y="144.5" text-anchor="middle" dominant-baseline="middle">核 1 写 a</text>
<rect class="b" x="160" y="126" width="110" height="36" rx="8"/>
<text class="tb" x="215" y="144.5" text-anchor="middle" dominant-baseline="middle">核 2 写 b</text>
<line class="l" x1="40" y1="126" x2="40" y2="76" marker-end="url(#arr)"/>
<line class="l" x1="176" y1="126" x2="84" y2="76" marker-end="url(#arr)"/>
<text class="tb" x="420" y="24" dominant-baseline="middle">中间填充 56 字节</text>
<rect class="b1" x="420" y="40" width="18" height="34"/>
<text class="tm" x="429" y="57.5" text-anchor="middle" dominant-baseline="middle">a</text>
<rect class="b" x="438" y="40" width="18" height="34"/>
<rect class="b" x="456" y="40" width="18" height="34"/>
<rect class="b" x="474" y="40" width="18" height="34"/>
<rect class="b" x="492" y="40" width="18" height="34"/>
<rect class="b" x="510" y="40" width="18" height="34"/>
<rect class="b" x="528" y="40" width="18" height="34"/>
<rect class="b" x="546" y="40" width="18" height="34"/>
<rect class="b2" x="584" y="40" width="18" height="34"/>
<text class="tm" x="593" y="57.5" text-anchor="middle" dominant-baseline="middle">b</text>
<rect class="b" x="602" y="40" width="18" height="34"/>
<rect class="b" x="620" y="40" width="18" height="34"/>
<rect class="b" x="638" y="40" width="18" height="34"/>
<rect class="b" x="656" y="40" width="18" height="34"/>
<rect class="b" x="674" y="40" width="18" height="34"/>
<rect class="b" x="692" y="40" width="18" height="34"/>
<rect class="b" x="710" y="40" width="18" height="34"/>
<text class="ts" x="450" y="94" dominant-baseline="middle">缓存行 1</text>
<text class="ts" x="614" y="94" dominant-baseline="middle">缓存行 2</text>
<rect class="b" x="420" y="126" width="110" height="36" rx="8"/>
<text class="tb" x="475" y="144.5" text-anchor="middle" dominant-baseline="middle">核 1 写 a</text>
<rect class="b" x="584" y="126" width="110" height="36" rx="8"/>
<text class="tb" x="639" y="144.5" text-anchor="middle" dominant-baseline="middle">核 2 写 b</text>
<line class="l" x1="429" y1="126" x2="429" y2="76" marker-end="url(#arr)"/>
<line class="l" x1="593" y1="126" x2="593" y2="76" marker-end="url(#arr)"/>
</svg>
<figcaption>图 2：左边两个计数器挤在一行，任何一边写都让另一边的缓存失效；右边隔开 64 字节就互不影响</figcaption>
</figure>

两个 goroutine 各对自己的 `atomic.Int64` 加 1000 万次，本机实测：

| 布局 | 平均每次加法 |
| --- | --- |
| `a`、`b` 相邻 | 约 19 ns |
| 中间加 `_ [56]byte` | 约 4.2 ns |

`-race` 不会报，因为没有数据竞争，只是慢。典型场景是把「每个工人一个计数器」放在同一个数组里。更简单的改法是每个 goroutine 用**局部变量**累加，最后汇总一次。

字段顺序还影响结构体大小，编译器不会重排：

```go
type loose struct {
	online bool // 后面补 7 字节，让 kwh 对齐
	kwh    float64
	alarm  bool // 又补 7 字节
}
type tight struct {
	kwh           float64
	online, alarm bool
}
fmt.Println(unsafe.Sizeof(loose{}), unsafe.Sizeof(tight{}))
```

```output
24 16
```

有几百万个实例常驻内存时才值得在意。

## 常见坑

- **基准测了个寂寞**：旧写法 `for i := 0; i < b.N; i++ { square(230.5) }` 本机显示 0.12 ns/op，不到一个时钟周期，说明计算被编译器整段删掉了。改用 `b.Loop()` 后是 0.66 ns/op，它会保住参数和返回值。
- **`b.Loop` 在 1.24、1.25 里会阻止循环体内的内联**：可能多出分配、测得偏慢，1.26 已修正。
- **只在自己电脑上测**：核数和 CPU 型号与线上不同，并发相关的结论可能相反。
- **先上 `sync.Pool`，后看数据**：先试预分配，不够再说。
- **盯着微秒级的函数，忽略几十毫秒的数据库查询**：先看整条请求的耗时分布。

## 自测题

> [!QUESTION] `flat` 很小但 `cum` 很大的函数，要优化它自己吗？
> 不用。时间或内存花在它调用的函数里，继续往下找 `flat` 大的那个；也可以看能不能少调用几次。

> [!QUESTION] `r := &Reading{...}` 一定分配在堆上吗？
> 不一定。编译器能证明指针不会活得比函数久，就放在栈上，`-gcflags=-m` 会显示 `does not escape`。返回它、放进接口或存进更长寿的对象才会上堆。

> [!QUESTION] 拼 2000 行、每行 11 字节，用 `+=` 大约一共要抄多少字节？
> 11 × (1 + 2 + … + 2000) ≈ 22 MB，而结果只有 22 KB。行数翻一倍，抄写量变成四倍。

> [!QUESTION] 从 `sync.Pool` 取出缓冲，写完返回 `buf.Bytes()`，再 `Put` 回去，有什么问题？
> 返回的切片和池里的缓冲是同一块内存，下一个请求取到后会覆盖它，前一个请求的数据就变了。要先拷贝，或者用 `buf.String()`。

> [!QUESTION] 优化后 `benchstat` 显示 `~`，但你跑的那次明明快了 5%，能提交吗？
> 不能当作性能改进。`~` 表示差别在波动范围内，那 5% 可能只是运气。增加次数、关掉其他程序再测，仍然是 `~` 就说明没有效果。
