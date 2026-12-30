---
level: 进阶
tags: [表格驱动, 基准测试, 模糊测试, synctest, httptest]
summary: 只用自带的 testing 包写表格驱动测试、假对象、基准和模糊测试，并用 synctest 瞬间测完带超时的代码。
---

# 测试：表格驱动、基准与模糊测试

> [!ABSTRACT] 一句话版本
> - 测试就是普通函数加 `if`，用**表格**列出输入和期望，用 `t.Run` 给每行起名字。
> - 依赖是小接口，**手写一个假对象**通常十行以内，用不着 Mockito。
> - 基准测试写 `for b.Loop()`；模糊测试替你找没想到的输入；带超时的代码用 `testing/synctest`，不用真等。

## 一、最小的测试

测试文件以 `_test.go` 结尾，和被测代码放在同一个目录，不会编译进正式程序。函数名是 `TestXxx`，参数是 `*testing.T`。

| JUnit 5 | Go |
| --- | --- |
| `@Test` | 函数名以 `Test` 开头 |
| `@ParameterizedTest` | 表格 + `t.Run` |
| `assertEquals(期望, 实际)` | `if got != want { t.Errorf(...) }` |
| `@AfterEach` | `t.Cleanup(func() { ... })` |
| `@TempDir` | `t.TempDir()` |
| Mockito | 手写假对象 |
| JMH、jqwik | 自带的 `Benchmark`、`Fuzz` |

标准库没有断言，失败信息由你自己写清楚。`t.Errorf` 记下失败**继续往下跑**，`t.Fatalf` 立刻结束当前测试。后面的检查还有意义就用前者；前提都不成立（比如 `err != nil`）就用后者。

## 二、表格驱动

被测的是两档电价：240 度以内 0.5 元，超出部分 0.6 元。第一版写错了：

```go
// 文件：billing/fee.go
package billing

func Fee(kwh float64) float64 {
	if kwh <= 240 {
		return kwh * 0.5
	}
	return kwh * 0.6 // 错：前 240 度也按 0.6 算了
}
```

```go
// 文件：billing/fee_test.go
package billing

import "testing"

func TestFee(t *testing.T) {
	tests := []struct {
		name string
		kwh  float64
		want float64
	}{
		{"没用电", 0, 0},
		{"刚好一档", 240, 120},
		{"跨档", 320, 168},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := Fee(tt.kwh); got != tt.want {
				t.Errorf("Fee(%v) = %v，想要 %v", tt.kwh, got, tt.want)
			}
		})
	}
}
```

```console
$ go test ./billing
--- FAIL: TestFee (...s)
    --- FAIL: TestFee/跨档 (...s)
        fee_test.go:19: Fee(320) = 192，想要 168
FAIL
FAIL	app/billing	...
FAIL
```

报告里直接看到是哪个用例、输入是什么、差在哪。改对之后只重跑这一条：

```go
// 文件：billing/fee.go
package billing

func Fee(kwh float64) float64 {
	return min(kwh, 240)*0.5 + max(kwh-240, 0)*0.6
}
```

```console
$ go test -run TestFee/跨档 ./billing
ok  	app/billing	...
```

检查逻辑不一样的用例，拆成几个测试函数，别往表里塞开关字段。浮点数一般要比较差值是否足够小，这里的数恰好没有误差才用 `!=`。

## 三、辅助函数和假对象

`*testing.T` 上有几个方法，专门管「准备」和「收尾」：

- `t.Helper()`：写在辅助函数第一行，失败时报**调用处**的行号。
- `t.Cleanup(f)`：测试结束后执行，后注册的先执行。辅助函数里用它代替 `defer`，因为 `defer` 在辅助函数返回时就跑了。
- `t.TempDir()`：给一个空目录，测试完自动删。
- `t.Context()`（1.24）：测试结束时自动取消，用来让后台 goroutine 退出。

<figure class="fig">
<svg viewBox="0 0 760 120" class="dg" role="img" aria-label="图 1：先取消 t.Context 让后台任务收工">
<rect class="b1" x="20" y="30" width="170" height="46" rx="8"/>
<text class="tb" x="105" y="44" text-anchor="middle" dominant-baseline="middle">测试函数在跑</text>
<text class="ts" x="105" y="64" text-anchor="middle" dominant-baseline="middle">注册 Cleanup A、B</text>
<line class="l" x1="190" y1="53" x2="226" y2="53" marker-end="url(#arr)"/>
<rect class="b3" x="226" y="30" width="160" height="46" rx="8"/>
<text class="tb" x="306" y="44" text-anchor="middle" dominant-baseline="middle">t.Context 取消</text>
<text class="ts" x="306" y="64" text-anchor="middle" dominant-baseline="middle">后台任务开始退出</text>
<line class="l" x1="386" y1="53" x2="422" y2="53" marker-end="url(#arr)"/>
<rect class="b2" x="422" y="30" width="140" height="46" rx="8"/>
<text class="tb" x="492" y="44" text-anchor="middle" dominant-baseline="middle">Cleanup B</text>
<text class="ts" x="492" y="64" text-anchor="middle" dominant-baseline="middle">等后台任务结束</text>
<line class="l" x1="562" y1="53" x2="598" y2="53" marker-end="url(#arr)"/>
<rect class="b2" x="598" y="30" width="142" height="46" rx="8"/>
<text class="tb" x="669" y="44" text-anchor="middle" dominant-baseline="middle">Cleanup A</text>
<text class="ts" x="669" y="64" text-anchor="middle" dominant-baseline="middle">关闭数据库</text>
<text class="ts" x="208" y="18" text-anchor="middle" dominant-baseline="middle">测试函数返回</text>
<text class="ta" x="580" y="100" text-anchor="middle" dominant-baseline="middle">后注册的先执行</text>
</svg>
<figcaption>图 1：先取消 t.Context 让后台任务收工，再按后进先出执行 Cleanup，所以能在 Cleanup 里等 goroutine 退出</figcaption>
</figure>

假对象靠的是小接口。下面的 `Sum` 只要求「能读一块表」，测试里就能随便换：

```go
// 文件：collect/collect.go
package collect

import (
	"context"
	"fmt"
	"time"
)

type Meter interface {
	Read(ctx context.Context, id string) (float64, error)
}

// Sum 依次读表求和，总时间超过 limit 就放弃。
func Sum(ctx context.Context, m Meter, limit time.Duration, ids ...string) (float64, error) {
	ctx, cancel := context.WithTimeout(ctx, limit)
	defer cancel()
	total := 0.0
	for _, id := range ids {
		v, err := m.Read(ctx, id)
		if err != nil {
			return 0, fmt.Errorf("读 %s：%w", id, err)
		}
		total += v
	}
	return total, nil
}
```

```go
// 文件：collect/collect_test.go
package collect

import (
	"context"
	"errors"
	"testing"
	"time"
)

type fakeMeter struct {
	kwh   map[string]float64
	delay time.Duration // 每次读表要多久
}

func (f fakeMeter) Read(ctx context.Context, id string) (float64, error) {
	select {
	case <-time.After(f.delay):
	case <-ctx.Done():
		return 0, ctx.Err()
	}
	v, ok := f.kwh[id]
	if !ok {
		return 0, errors.New("无响应")
	}
	return v, nil
}

func TestSum(t *testing.T) {
	m := fakeMeter{kwh: map[string]float64{"M1": 120, "M2": 200}}
	got, err := Sum(t.Context(), m, time.Second, "M1", "M2")
	if err != nil || got != 320 {
		t.Fatalf("Sum = %v, %v，想要 320", got, err)
	}
}
```

检查**结果**，不检查「`Read` 被调用了两次」，后一种一重构就碎。

HTTP 处理函数用 `httptest`，不用占端口：

```go
mux := http.NewServeMux()
mux.HandleFunc("GET /meters/{id}", func(w http.ResponseWriter, r *http.Request) {
	fmt.Fprint(w, r.PathValue("id"), " 230.5")
})
rec := httptest.NewRecorder()
mux.ServeHTTP(rec, httptest.NewRequest("GET", "/meters/M1", nil))
fmt.Println(rec.Code, rec.Body)
```

```output
200 M1 230.5
```

测**客户端**时，用 `httptest.NewServer` 起一个本地服务，把它的 `URL` 传进去。服务端写法见 [HTTP 服务](#/app/http)。

## 四、基准测试

```go
// 文件：wh/wh.go
package wh

import (
	"fmt"
	"strconv"
	"strings"
)

// Format 把瓦时写成千瓦时：12345 → "12.345"。负数表示光伏倒送。
func Format(wh int64) string {
	sign := ""
	if wh < 0 {
		sign, wh = "-", -wh
	}
	return fmt.Sprintf("%s%d.%03d", sign, wh/1000, wh%1000)
}

func Parse(s string) (int64, error) {
	whole, frac, _ := strings.Cut(s, ".")
	w, err1 := strconv.ParseInt(whole, 10, 64)
	f, err2 := strconv.ParseInt(frac, 10, 64)
	if err1 != nil || err2 != nil || len(frac) != 3 {
		return 0, fmt.Errorf("格式不对：%q", s)
	}
	if w < 0 {
		f = -f
	}
	return w*1000 + f, nil
}
```

```go
// 文件：wh/bench_test.go
package wh

import "testing"

func BenchmarkFormat(b *testing.B) {
	for b.Loop() { // 1.24 起；循环次数由框架决定
		Format(12345)
	}
}
```

```console
# 示意
$ go test -run '^$' -bench Format -benchmem ./wh
BenchmarkFormat-28    	12338506	       100.1 ns/op	      16 B/op	       2 allocs/op
```

从左到右读：

| 列 | 含义 |
| --- | --- |
| `-28`、第二列 | 当时的 `GOMAXPROCS`、实际循环次数 |
| `ns/op` | 每次操作的平均耗时，受机器和负载影响 |
| `B/op` | 每次操作在堆上分配多少字节 |
| `allocs/op` | 每次操作分配几次，**最稳定**，换机器也基本不变 |

`-run '^$'` 表示不跑普通测试。旧写法 `for i := 0; i < b.N; i++` 会重复执行准备代码，要手动 `b.ResetTimer()`；`b.Loop` 不用。怎么用基准指导优化，见[性能](#/eng/performance)。

## 五、覆盖率、竞态、乱序与缓存

| 参数 | 作用 | 什么时候用 |
| --- | --- | --- |
| `-cover` | 打印语句覆盖率；加 `-coverprofile=c.out` 可生成网页报告 | 找没测到的分支，不当考核指标 |
| `-race` | 检测数据竞争，明显变慢，需要 cgo | CI 每次都开，见[竞态检测](#/conc/sync) |
| `-shuffle=on` | 打乱执行顺序，并打印种子 | 找出互相依赖的测试 |
| `-count=1` | 不用缓存，强制重跑 | 测试依赖外部服务时 |

结果会缓存。代码、参数、读过的环境变量和模块内的文件都没变，就不再执行：

```console
$ go test -cover ./billing
ok  	app/billing	...	coverage: 100.0% of statements
$ go test -cover ./billing
ok  	app/billing	(cached)	coverage: 100.0% of statements
```

不同的包默认并行；同一个包里默认**一个接一个**，开头调 `t.Parallel()` 才并行。并行的测试不能改包级变量，也不能用 `t.Setenv`，后者会直接 panic。

## 例子：让模糊测试找出一个漏掉的边界

`Parse` 是 `Format` 的反操作。手写用例试过 0、12.345 和 -3.250，全对。模糊测试换个思路：不写期望值，只写**任何输入都该成立的规则**，这里是「写出去再读回来，还是原来的数」。

```go
// 文件：wh/fuzz_test.go
package wh

import "testing"

func FuzzRoundTrip(f *testing.F) {
	for _, wh := range []int32{0, 12345, -3250} { // 种子
		f.Add(wh)
	}
	f.Fuzz(func(t *testing.T, wh int32) {
		s := Format(int64(wh))
		got, err := Parse(s)
		if err != nil || got != int64(wh) {
			t.Errorf("%d 写成 %q，读回 %d，err=%v", wh, s, got, err)
		}
	})
}
```

平时 `go test` 只跑种子，能通过。加上 `-fuzz` 才会不断变换输入：

```console
$ go test -run RoundTrip ./wh
ok  	app/wh	...
```

```console
# 示意
$ go test -fuzz RoundTrip -fuzztime 20s ./wh
fuzz: elapsed: 0s, gathering baseline coverage: 3/3 completed, now fuzzing with 28 workers
--- FAIL: FuzzRoundTrip (0.20s)
    --- FAIL: FuzzRoundTrip (0.00s)
        fuzz_test.go:14: -35 写成 "-0.035"，读回 35，err=<nil>
    Failing input written to testdata/fuzz/FuzzRoundTrip/d2ed6c215bc7a055
```

本机不到一秒就找到了：负号丢了。手工推一遍，对比能通过的 -3250：

| 步骤 | -3250 | -35 |
| --- | --- | --- |
| `Format` | `"-3.250"` | `"-0.035"` |
| 小数点前 `ParseInt` | -3 | `"-0"` → **0** |
| `w < 0`？ | 是，`f` = -250 | **否**，`f` = 35 |
| `w*1000 + f` | -3000 - 250 = -3250 | 0 + 35 = **35** |

<figure class="fig">
<svg viewBox="0 0 760 170" class="dg" role="img" aria-label="图 2：整数没有负零，&quot;-0&quot; 解析后符号就没了，只有绝对值不到 1 千瓦时的倒送电量会出错">
<rect class="b1" x="20" y="30" width="130" height="40"/>
<text class="tm" x="85" y="50.5" text-anchor="middle" dominant-baseline="middle">&quot;-0.035&quot;</text>
<line class="l" x1="150" y1="42" x2="206" y2="34" marker-end="url(#arr)"/>
<line class="l" x1="150" y1="58" x2="206" y2="106" marker-end="url(#arr)"/>
<rect class="b3" x="206" y="16" width="110" height="36"/>
<text class="tm" x="261" y="34.5" text-anchor="middle" dominant-baseline="middle">&quot;-0&quot;</text>
<rect class="b" x="206" y="90" width="110" height="36"/>
<text class="tm" x="261" y="108.5" text-anchor="middle" dominant-baseline="middle">&quot;035&quot;</text>
<line class="l" x1="316" y1="34" x2="372" y2="34" marker-end="url(#arr)"/>
<line class="l" x1="316" y1="108" x2="372" y2="108" marker-end="url(#arr)"/>
<rect class="b4" x="372" y="14" width="150" height="40" rx="8"/>
<text class="tb" x="447" y="34.5" text-anchor="middle" dominant-baseline="middle">w = 0</text>
<rect class="b" x="372" y="88" width="150" height="40" rx="8"/>
<text class="tb" x="447" y="108.5" text-anchor="middle" dominant-baseline="middle">f = 35</text>
<line class="l" x1="522" y1="34" x2="590" y2="60" marker-end="url(#arr)"/>
<line class="l" x1="522" y1="108" x2="590" y2="82" marker-end="url(#arr)"/>
<rect class="b4" x="590" y="48" width="150" height="46" rx="8"/>
<text class="tb" x="665" y="62" text-anchor="middle" dominant-baseline="middle">得到 35</text>
<text class="ts" x="665" y="82" text-anchor="middle" dominant-baseline="middle">应该是 -35</text>
<text class="ta" x="372" y="72" dominant-baseline="middle">符号在这里丢失</text>
<text class="ts" x="20" y="152" dominant-baseline="middle">正确做法：先看文本有没有负号，去掉它再解析，最后统一取负</text>
</svg>
<figcaption>图 2：整数没有负零，"-0" 解析后符号就没了，只有绝对值不到 1 千瓦时的倒送电量会出错</figcaption>
</figure>

失败的输入存在 `testdata/fuzz/` 下，提交到 Git，以后普通的 `go test` 也会跑到。也可以写成一条普通用例，稳定复现：

```go
// 文件：wh/neg_test.go
package wh

import "testing"

func TestNegative(t *testing.T) {
	if got, _ := Parse("-0.035"); got != -35 {
		t.Errorf("读回 %d，想要 -35", got)
	}
}
```

```console
$ go test -run Negative ./wh
--- FAIL: TestNegative (...s)
    neg_test.go:8: 读回 35，想要 -35
FAIL
FAIL	app/wh	...
FAIL
```

修法是先处理负号；小数固定三位，去掉小数点就是瓦时：

```go
parse := func(s string) int {
	abs, neg := strings.CutPrefix(s, "-")
	wh, _ := strconv.Atoi(strings.Replace(abs, ".", "", 1)) // "0.035" → "0035" → 35
	if neg {
		wh = -wh
	}
	return wh
}
fmt.Println(parse("-3.250"), parse("-0.035"), parse("0.035"))
```

```output
-3250 -35 35
```

适合模糊测试的是解析、编解码这类**有简单规则**的函数。规则说不清的业务逻辑，用表格。

## 深化：带超时的代码怎么测

要确认 `Sum` 在 3 秒后放弃，直接测就得真等 3 秒，还会因为 CI 卡顿偶尔失败。1.25 正式加入的 `testing/synctest` 把测试放进一个「气泡」，里面的 `time` 用假时钟：

```go
// 文件：collect/timeout_test.go
package collect

import (
	"context"
	"errors"
	"testing"
	"testing/synctest"
	"time"
)

func TestSumTimeout(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		start := time.Now()
		slow := fakeMeter{kwh: map[string]float64{"M1": 120}, delay: 2 * time.Second}
		_, err := Sum(t.Context(), slow, 3*time.Second, "M1", "M1")
		if !errors.Is(err, context.DeadlineExceeded) {
			t.Errorf("err = %v，想要超时", err)
		}
		t.Log("假时钟走了", time.Since(start)) // 每次都正好 3s
	})
}
```

```console
$ go test -run SumTimeout -v ./collect
=== RUN   TestSumTimeout
    timeout_test.go:20: 假时钟走了 3s
--- PASS: TestSumTimeout (...s)
PASS
ok  	app/collect	...
```

<figure class="fig">
<svg viewBox="0 0 760 160" class="dg" role="img" aria-label="图 3：气泡里的 goroutine 全都卡住时，时钟直接跳到下一个会叫醒人的时刻，两次跳跃几乎不花真实时间">
<line class="l" x1="60" y1="80" x2="700" y2="80"/>
<circle class="b1" cx="60" cy="80" r="6"/>
<circle class="b1" cx="380" cy="80" r="6"/>
<circle class="bf" cx="540" cy="80" r="6"/>
<circle class="b" cx="700" cy="80" r="6"/>
<text class="tm" x="60" y="104" text-anchor="middle" dominant-baseline="middle">0s</text>
<text class="tm" x="380" y="104" text-anchor="middle" dominant-baseline="middle">2s</text>
<text class="tm" x="540" y="104" text-anchor="middle" dominant-baseline="middle">3s</text>
<text class="tm" x="700" y="104" text-anchor="middle" dominant-baseline="middle">4s</text>
<text class="ts" x="60" y="50" text-anchor="middle" dominant-baseline="middle">开始读第一块</text>
<text class="ts" x="380" y="50" text-anchor="middle" dominant-baseline="middle">第一块读完，读第二块</text>
<text class="ta" x="540" y="50" text-anchor="middle" dominant-baseline="middle">超时，返回</text>
<text class="ts" x="700" y="50" text-anchor="middle" dominant-baseline="middle">本该读完</text>
<line class="la" x1="72" y1="66" x2="368" y2="66" marker-end="url(#arr-a)"/>
<line class="la" x1="392" y1="66" x2="528" y2="66" marker-end="url(#arr-a)"/>
<text class="ts" x="60" y="138" dominant-baseline="middle">真实耗时：不到 0.1 秒</text>
</svg>
<figcaption>图 3：气泡里的 goroutine 全都卡住时，时钟直接跳到下一个会叫醒人的时刻，两次跳跃几乎不花真实时间</figcaption>
</figure>

时钟只在**所有 goroutine 都被气泡内部的事情挡住**时才走：`time.Sleep`、气泡里创建的 channel、`WaitGroup.Wait` 算；等锁、网络读写、系统调用不算，因为外面的事件也能叫醒它们。所以被测代码里不能有真的网络连接，要换成假对象或 `net.Pipe`。

## 常见坑

- **在测试开的 goroutine 里调 `t.Fatal`**：它只能结束自己所在的 goroutine，测试函数会继续跑。改用 `t.Error` 加 `return`。
- **测试包能过，单独跑一个却失败**：前面的测试改了包级变量。用 `-shuffle=on` 找出来，状态放进局部变量。
- **用 `time.Sleep` 等后台任务**：慢机器上不够，快机器上浪费。用 channel 通知，或者 `synctest.Wait()`。
- **`if err != nil` 后用 `t.Errorf`**：接着访问空结果就 panic 了，这里该用 `t.Fatalf`。
- **为了测试给每个结构体配接口**：只有访问网络、数据库这类外部依赖才需要换掉。

## 自测题

> [!QUESTION] `t.Errorf` 和 `t.Fatalf` 怎么选？
> 失败后后面的检查仍有意义用 `Errorf`，一次能看到多个问题；前提不成立（例如返回了错误、结果是空的）用 `Fatalf`，它会立刻结束当前测试函数。

> [!QUESTION] 辅助函数里打开了文件，为什么用 `t.Cleanup` 而不是 `defer` 关闭？
> `defer` 在辅助函数返回时就执行，测试拿到的是已经关闭的文件。`t.Cleanup` 等整个测试结束才执行，多个之间后注册的先执行。

> [!QUESTION] 第二次执行 `go test` 显示 `(cached)`，但数据库里的数据已经变了，怎么办？
> 缓存只看代码、参数、环境变量和模块内的文件，不知道数据库变了。加 `-count=1` 强制重跑。

> [!QUESTION] `Parse("-0.035")` 为什么得到 35？
> 小数点前是 `"-0"`，`ParseInt` 得到整数 0，符号丢了，`w < 0` 不成立，于是小数部分按正数加上去。要先处理负号再解析。

> [!QUESTION] `synctest` 里的代码在等一把锁，时钟会往前走吗？
> 不会。`Mutex` 可能被气泡外的 goroutine 解开，所以不算「确定卡住」，时钟停着不动。只有全部 goroutine 都卡在气泡内部的 channel、`Sleep`、`WaitGroup` 这类操作上才会走。
