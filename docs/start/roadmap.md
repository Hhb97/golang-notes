---
level: 基础
tags: [学习路线, Java 对照, Go 版本, 入门]
summary: Go 和 Java 的思路差在哪，先学什么后学什么，用一个读电表的小程序看清 Go 代码长什么样。
---

# 学习路线：从 Java 到 Go

> [!ABSTRACT] 一句话版本
> - Go 的语法很小，一周能写；难的是换思路：**没有继承、没有异常、并发靠 goroutine**。
> - 编译出来是一个可执行文件，不用装运行环境，适合写网关、采集器、命令行工具和微服务。
> - 先学切片、接口、错误处理，再学并发。这三样没弄清就写并发，出了问题很难查。

## 一、Go 舍弃了什么

Go 的设计思路是「少」。很多你在 Java 里天天用的东西它没有，而且是故意没有：

| Java 的做法 | Go 的做法 | 在哪篇讲 |
| --- | --- | --- |
| `extends` 继承 | 没有继承，用嵌入做组合 | [结构体、方法与嵌入](#/core/struct) |
| `implements` 声明接口 | 方法对得上就算实现，不用声明 | [接口](#/core/interface) |
| `try / catch` | 函数多返回一个 `error`，当场判断 | [错误处理](#/core/error) |
| 线程池 + `CompletableFuture` | `go f()` 直接开，等待会自动让出线程 | [goroutine](#/conc/goroutine) |
| `synchronized`、`BlockingQueue` | `sync.Mutex`、`channel` | [channel](#/conc/channel) |
| `public / private` | 首字母大写就是公开 | [语法速通](#/start/syntax) |
| 注解 + 容器做依赖注入 | 构造函数里手动传 | [项目结构](#/eng/project) |
| Maven / Gradle | 自带的 `go` 命令 | [工具链](#/start/toolchain) |

反过来，有些东西你会觉得比 Java 底层：有指针（但不能做加减运算），结构体默认按值拷贝，切片会共享同一段内存。这些是新手出错最多的地方。

## 二、从源码到运行

<figure class="fig">
<svg viewBox="0 0 760 218" class="dg" role="img" aria-label="图 1：Java 先编译成字节码，再由 JVM 解释和即时编译；Go 直接编译成带运行时的机器码">
<text class="tb" x="20" y="24" dominant-baseline="middle">Java</text>
<rect class="b" x="20" y="40" width="130" height="46" rx="8"/>
<text class="tb" x="85" y="54" text-anchor="middle" dominant-baseline="middle">Meter.java</text>
<text class="ts" x="85" y="74" text-anchor="middle" dominant-baseline="middle">源码</text>
<line class="l" x1="150" y1="63" x2="200" y2="63" marker-end="url(#arr)"/>
<rect class="b1" x="200" y="40" width="150" height="46" rx="8"/>
<text class="tb" x="275" y="54" text-anchor="middle" dominant-baseline="middle">Meter.class</text>
<text class="ts" x="275" y="74" text-anchor="middle" dominant-baseline="middle">字节码</text>
<line class="l" x1="350" y1="63" x2="400" y2="63" marker-end="url(#arr)"/>
<rect class="b3" x="400" y="40" width="340" height="46" rx="8"/>
<text class="tb" x="570" y="54" text-anchor="middle" dominant-baseline="middle">JVM：解释执行 → 热点即时编译</text>
<text class="ts" x="570" y="74" text-anchor="middle" dominant-baseline="middle">目标机器上要先装好 JRE</text>
<text class="tb" x="20" y="122" dominant-baseline="middle">Go</text>
<rect class="b" x="20" y="138" width="130" height="46" rx="8"/>
<text class="tb" x="85" y="152" text-anchor="middle" dominant-baseline="middle">main.go</text>
<text class="ts" x="85" y="172" text-anchor="middle" dominant-baseline="middle">源码</text>
<line class="l" x1="150" y1="161" x2="200" y2="161" marker-end="url(#arr)"/>
<rect class="b2" x="200" y="138" width="320" height="46" rx="8"/>
<text class="tb" x="360" y="152" text-anchor="middle" dominant-baseline="middle">meter（一个可执行文件）</text>
<text class="ts" x="360" y="172" text-anchor="middle" dominant-baseline="middle">你的代码 + 依赖 + 运行时（调度器、GC）</text>
<line class="l" x1="520" y1="161" x2="570" y2="161" marker-end="url(#arr)"/>
<rect class="b2" x="570" y="138" width="170" height="46" rx="8"/>
<text class="tb" x="655" y="152" text-anchor="middle" dominant-baseline="middle">直接运行</text>
<text class="ts" x="655" y="172" text-anchor="middle" dominant-baseline="middle">目标机器不用装 Go</text>
</svg>
<figcaption>图 1：Java 先编译成字节码，再由 JVM 解释和即时编译；Go 直接编译成带运行时的机器码</figcaption>
</figure>

两条路线的差别直接决定了各自适合什么：

- **启动**：Go 进程启动就是机器码，没有类加载和预热，适合命令行工具、Serverless、频繁扩缩容的服务。
- **部署**：把一个文件拷过去就行，容器镜像可以从空镜像开始做。
- **峰值性能**：JVM 能根据运行时数据做激进优化，长时间运行的计算型服务不一定输给 Go。
- **生态**：企业级框架、报表、复杂 ORM，Java 明显更全。

所以不必问「哪个更好」。**网络程序、基础设施、采集端用 Go 很顺手；业务规则复杂、团队熟悉 Spring 的系统，留在 Java 更划算。**

## 三、第一个程序

下面这段代码并发读三块电表，其中一块会失败。先不求看懂每个细节，留意标了注释的四个地方：

```go
type Meter struct { // 只有数据，没有继承
	ID      string
	Voltage float64
}

func read(id string) (Meter, error) { // 错误是返回值的一部分
	if id == "M3" {
		return Meter{}, errors.New(id + " 无响应")
	}
	return Meter{ID: id, Voltage: 230.1}, nil
}

func main() {
	var wg sync.WaitGroup
	results := make([]string, 3)
	for i, id := range []string{"M1", "M2", "M3"} {
		wg.Go(func() { // 每块表开一个 goroutine（wg.Go 是 1.25 起的写法）
			m, err := read(id)
			if err != nil { // 当场处理，不会往上抛
				results[i] = "失败：" + err.Error()
				return
			}
			results[i] = fmt.Sprintf("%s %.1f V", m.ID, m.Voltage)
		})
	}
	wg.Wait()
	for _, r := range results {
		fmt.Println(r)
	}
}
```

```output
M1 230.1 V
M2 230.1 V
失败：M3 无响应
```

三个 goroutine 各写各的下标，互不干扰，所以不用加锁，输出顺序也固定。如果改成都往同一个 `map` 里写，程序会直接崩溃，原因见 [map](#/core/map)。

> [!NOTE] 本站的代码怎么读
> 为了突出重点，正文代码省略了 `package main` 和 `import`；没有 `main` 函数的片段，放进 `main` 里就能运行。同一页里前面定义过的类型和函数，后面会直接用。装上 `gopls` 的编辑器保存时会自动补 `import`。

## 四、按什么顺序学

<figure class="fig">
<svg viewBox="0 0 760 196" class="dg" role="img" aria-label="图 2：先把数据和错误处理弄清楚，再进并发，最后才是框架和原理">
<rect class="b1" x="20" y="30" width="160" height="56" rx="8"/>
<text class="tb" x="100" y="49" text-anchor="middle" dominant-baseline="middle">① 入门</text>
<text class="ts" x="100" y="69" text-anchor="middle" dominant-baseline="middle">语法、工具链</text>
<line class="l" x1="180" y1="58" x2="213" y2="58" marker-end="url(#arr)"/>
<rect class="b2" x="213" y="30" width="160" height="56" rx="8"/>
<text class="tb" x="293" y="49" text-anchor="middle" dominant-baseline="middle">② 语言核心</text>
<text class="ts" x="293" y="69" text-anchor="middle" dominant-baseline="middle">切片、接口、错误</text>
<line class="l" x1="373" y1="58" x2="406" y2="58" marker-end="url(#arr)"/>
<rect class="b3" x="406" y="30" width="160" height="56" rx="8"/>
<text class="tb" x="486" y="49" text-anchor="middle" dominant-baseline="middle">③ 并发</text>
<text class="ts" x="486" y="69" text-anchor="middle" dominant-baseline="middle">goroutine、context</text>
<rect class="b1" x="116" y="126" width="160" height="56" rx="8"/>
<text class="tb" x="196" y="145" text-anchor="middle" dominant-baseline="middle">④ 工程化</text>
<text class="ts" x="196" y="165" text-anchor="middle" dominant-baseline="middle">测试、性能</text>
<line class="l" x1="276" y1="154" x2="309" y2="154" marker-end="url(#arr)"/>
<rect class="b2" x="309" y="126" width="160" height="56" rx="8"/>
<text class="tb" x="389" y="145" text-anchor="middle" dominant-baseline="middle">⑤ 服务实战</text>
<text class="ts" x="389" y="165" text-anchor="middle" dominant-baseline="middle">HTTP、数据库</text>
<line class="l" x1="469" y1="154" x2="502" y2="154" marker-end="url(#arr)"/>
<rect class="b5" x="502" y="126" width="160" height="56" rx="8"/>
<text class="tb" x="582" y="145" text-anchor="middle" dominant-baseline="middle">⑥ 原理与面试</text>
<text class="ts" x="582" y="165" text-anchor="middle" dominant-baseline="middle">调度器、GC</text>
<line class="ld" x1="486" y1="86" x2="486" y2="106"/>
<line class="ld" x1="486" y1="106" x2="196" y2="106"/>
<line class="ld" x1="196" y1="106" x2="196" y2="126" marker-end="url(#arr)"/>
<text class="ts" x="582" y="58" dominant-baseline="middle">最容易跳过头两步直接学这里</text>
</svg>
<figcaption>图 2：先把数据和错误处理弄清楚，再进并发，最后才是框架和原理</figcaption>
</figure>

| 阶段 | 学到什么程度算过关 |
| --- | --- |
| ① 入门（1～2 天） | 能建模块、跑程序、跑测试，看得懂多返回值和 `defer` |
| ② 语言核心（1～2 周） | 说得清 `append` 什么时候影响原切片、`err != nil` 为什么会误判 |
| ③ 并发（1～2 周） | 写的每个 goroutine 都说得出它什么时候退出 |
| ④ 工程化（1 周） | 会写表格驱动测试，会用 pprof 找出分配最多的那一行 |
| ⑤ 服务实战（1～2 周） | 不用框架写出带超时、带优雅退出的接口 |
| ⑥ 原理（随时补） | 能用 GMP 解释「为什么开了一万个 goroutine 也没事」 |

## 例子：同一个需求，两种写法

需求：读一块表，读不到时返回上次的值，并记录原因。Java 里通常这么写：

```java
double voltage;
try {
    voltage = client.read(id);
} catch (IOException e) {
    log.warn("读取失败，使用上次的值", e);
    voltage = cache.getOrDefault(id, 0.0);
}
```

Go 里没有 `catch`，错误就是一个普通的值：

```go
cache := map[string]float64{"M3": 229.8}
fetch := func(id string) (float64, error) {
	return 0, errors.New("连接超时")
}

voltage, err := fetch("M3")
if err != nil {
	last, ok := cache["M3"] // ok 表示缓存里到底有没有
	fmt.Printf("读取失败（%v），上次的值：%v，有缓存：%t\n", err, last, ok)
	voltage = last
}
fmt.Println(voltage)
```

```output
读取失败（连接超时），上次的值：229.8，有缓存：true
229.8
```

逐步对照一遍：

| 步骤 | Java | Go |
| --- | --- | --- |
| 失败怎么传出来 | 抛异常，跳到 `catch` | 作为第二个返回值 |
| 不处理会怎样 | 受检异常编译不过；运行时异常一路往上抛 | **声明了却不用会编译不过**，但用 `_` 忽略或干脆不接收就没人提醒 |
| 缓存里没有 | `getOrDefault` 返回默认值，分不清有没有 | `ok` 明确告诉你 |

代码是啰嗦一些，好处是每个失败点都摆在眼前，读代码时不用猜哪一行会跳走。

## 深化：版本怎么选

Go 每年 2 月和 8 月各发一个大版本，**每个大版本维护到出了两个更新的大版本为止**，也就是大约一年。写这篇时最新的是 1.27，所以 1.26 和 1.27 有安全更新，1.25 及更早的已经没有了。

本站代码以 1.25 的语法为准逐页跑过，更新的特性会注明版本。近几个版本里，影响日常写法的主要是这些：

| 版本 | 变化 |
| --- | --- |
| 1.21 | 内置 `min`、`max`、`clear`；标准库 `slices`、`maps`、`log/slog` |
| 1.22 | `for` 每次循环用新变量；`for i := range 10`；`net/http` 路由支持方法和路径参数 |
| 1.23 | `for range` 可以遍历函数（迭代器）；没人引用的定时器能被回收 |
| 1.24 | `map` 换成 Swiss Table 实现；基准测试用 `b.Loop()`；JSON 标签 `omitzero` |
| 1.25 | `WaitGroup.Go`；`testing/synctest`；`GOMAXPROCS` 识别容器的 CPU 限额 |
| 1.26 | `new(表达式)`；`errors.AsType`；新的垃圾回收器默认启用；`go fix` 能自动改成新写法 |
| 1.27 | 方法可以有自己的类型参数；`encoding/json/v2`；goroutine 泄漏分析转正；标准库自带 `uuid` |

Go 1 有兼容承诺：老代码用新编译器基本都能直接编译运行，升级成本比 Java 大版本低得多。所以建议**跟着最新的两个版本走**，不要停在旧版本上。

## 常见坑

- **把 Java 的分层照搬过来**：每个类型配一个接口、一个 `Impl`、一个 `Factory`。Go 里接口由使用方按需定义，没有第二个实现就不用抽象。
- **看到 `if err != nil` 就想封装掉**：先接受它。该做的是给错误补充上下文，不是藏起来。
- **一上来就学 Gin、gRPC**：1.22 之后标准库的路由已经够用，先弄懂 `net/http`，再看框架省了什么。
- **照着旧教程写**：看到 `x := x`（在循环里重新声明）、`GOPATH` 工作区、`ioutil.ReadAll`，说明资料是几年前的。
- **以为有 GC 就不会泄漏**：goroutine 卡住不退出，它引用的内存就一直回收不了，这是 Go 服务最常见的泄漏。

## 自测题

> [!QUESTION] Go 编译出的文件为什么能直接拷到没装 Go 的机器上运行？
> 可执行文件里已经包含了你的代码、所有依赖，以及 Go 运行时（调度器、内存分配器、GC）。前提是操作系统和 CPU 架构与编译目标一致；用了 cgo 时还可能依赖系统的 C 库。

> [!QUESTION] 并发读三块表的例子里，三个 goroutine 同时写 `results`，为什么不用加锁？
> 每个 goroutine 只写自己的下标 `results[i]`，写的是不同的内存位置；主 goroutine 等 `wg.Wait()` 返回后才读，读写之间有明确的先后关系。

> [!QUESTION] Go 没有受检异常，忘了处理错误会怎样？
> `v, err := f()` 之后不使用 `err`，编译会报「declared and not used」。但如果写成 `v, _ := f()`，或者直接调用 `f()` 不接收返回值，编译器不会提醒，要靠代码审查和 `errcheck` 这类检查工具。

> [!QUESTION] 什么样的项目不建议从 Java 换到 Go？
> 业务规则复杂、重度依赖 Spring 生态（事务、安全、批处理、报表）的系统，换过来要自己补很多东西，收益却主要是启动快、占用小。团队熟悉度也是成本。

> [!QUESTION] 现在最新是 1.27，生产上还在用 1.24，有什么问题？
> 1.24 已经不在维护范围内，标准库（比如 `net/http`、`crypto/tls`）出了安全漏洞不会再给它发补丁。应该升到 1.26 或 1.27，兼容承诺让升级风险比较小，但仍要先跑一遍测试。
