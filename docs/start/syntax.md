---
level: 基础
tags: [零值, 多返回值, defer, switch, 闭包]
summary: 用写 Java 的经验快速过一遍 Go 语法，重点讲零值、多返回值、defer 执行顺序和变量遮蔽。
---

# 语法速通：变量、控制流与函数

> [!ABSTRACT] 一句话版本
> - 类型写在名字后面；`:=` 声明并赋值，只能在函数里用。
> - 声明了就有**零值**，数字是 0，字符串是 `""`，不存在「未初始化」。
> - 只有 `for` 一种循环；`switch` 不会自动往下穿；`defer` 在函数返回前按**后进先出**执行。

## 一、变量与零值

```go
var kwh float64 // 零值 0
var name string // 零值 ""，不是 null
var online bool // 零值 false
limit := 80     // 自动推断为 int
var retry, timeout = 3, 5 * time.Second

const maxDevices = 247 // 常量，编译期确定
fmt.Printf("%v %q %v %d %d %v %d\n", kwh, name, online, limit, retry, timeout, maxDevices)
```

```output
0 "" false 80 3 5s 247
```

和 Java 对照：

| 点 | Java | Go |
| --- | --- | --- |
| 局部变量不赋值 | 编译错误 | 自动是零值 |
| 声明了不用 | 警告 | **编译错误** |
| 数字类型混算 | 自动提升 | **必须显式转换** |
| `String` 可以是 `null` | 是 | 不可能，最多是空串 |
| 可见性 | `public / private` | 首字母大写在包外可见，小写只在包内 |

不同数字类型不会自动转换，这一条开头会让人不习惯：

```go
// 编译失败
var raw uint16 = 2301
voltage := raw * 0.1
fmt.Println(voltage)
```

```output
0.1 (untyped float constant) truncated to uint16
```

`0.1` 是没有类型的常量，要跟着 `raw` 变成 `uint16`，可它有小数，于是报错。写成 `float64(raw) * 0.1` 就对了。

## 二、控制流

循环只有 `for`，但有四种写法：

```go
for i := 0; i < 3; i++ { // 经典写法
	fmt.Print(i, " ")
}
for i := range 3 { // 1.22 起：0 1 2
	fmt.Print(i, " ")
}
n := 100
for n > 10 { // 相当于 while
	n /= 3
}
fmt.Println("n =", n)

for i, v := range []float64{229.5, 231.0} { // 下标和值
	fmt.Println(i, v)
}
```

```output
0 1 2 0 1 2 n = 3
0 229.5
1 231
```

`for { ... }` 不写条件就是死循环，常见于后台任务。

`if` 可以带一条初始化语句，变量只在这个 `if` 里有效；`switch` 每个分支自动结束，不用写 `break`，而且分支可以是任意条件：

```go
grade := func(v float64) string {
	switch {
	case v < 198:
		return "欠压"
	case v > 235.4:
		return "过压"
	default:
		return "正常"
	}
}
for _, v := range []float64{190, 220, 240} {
	if g := grade(v); g != "正常" {
		fmt.Println(v, g)
	}
}
```

```output
190 欠压
240 过压
```

220 V 允许偏差是 +7%、-10%，也就是 198～235.4 V，边界就是这么来的。真需要往下穿时，显式写 `fallthrough`。

## 三、函数

函数可以返回多个值，最后一个通常是 `error` 或表示「有没有」的 `bool`：

```go
// parse 解析 "M1=230.5" 这样的一行。
func parse(line string) (id string, v float64, err error) {
	id, raw, ok := strings.Cut(line, "=")
	if !ok {
		return "", 0, fmt.Errorf("格式不对：%q", line)
	}
	v, err = strconv.ParseFloat(raw, 64)
	return id, v, err
}

func sum(nums ...float64) (total float64) { // 可变参数，函数里是切片
	for _, n := range nums {
		total += n
	}
	return total
}

func main() {
	for _, line := range []string{"M1=230.5", "M2", "M3=abc"} {
		id, v, err := parse(line)
		fmt.Println(id, v, err)
	}
	fmt.Println(sum(1, 2, 3.5), sum([]float64{4, 5}...))
}
```

```output
M1 230.5 <nil>
 0 格式不对："M2"
M3 0 strconv.ParseFloat: parsing "abc": invalid syntax
6.5 9
```

函数也是值，可以赋给变量、当参数传、从函数里返回。闭包抓的是**变量本身**，不是当时的值：

```go
counter := func() func() int {
	n := 0
	return func() int { n++; return n }
}
a, b := counter(), counter()
fmt.Println(a(), a(), a(), b())
```

```output
1 2 3 1
```

Java 的 Lambda 只能捕获事实上不变的局部变量，Go 没有这个限制，代价是并发时要自己小心，见 [goroutine](#/conc/goroutine)。

## 四、defer：离开函数前一定执行

`defer` 相当于 Java 的 `finally`，但写在打开资源的旁边，不容易漏：

```go
func work() {
	fmt.Println("打开连接")
	defer fmt.Println("关闭连接")
	fmt.Println("加锁")
	defer fmt.Println("解锁")
	fmt.Println("读数据")
}

func main() { work() }
```

```output
打开连接
加锁
读数据
解锁
关闭连接
```

<figure class="fig">
<svg viewBox="0 0 760 230" class="dg" role="img" aria-label="图 1：defer 像往栈里压东西，函数返回前从最上面开始执行，所以先解锁再关连接">
<text class="tb" x="20" y="24" dominant-baseline="middle">执行 work()</text>
<rect class="b" x="20" y="42" width="190" height="30"/>
<text class="ts" x="115" y="57.5" text-anchor="middle" dominant-baseline="middle">打开连接</text>
<rect class="b1" x="20" y="80" width="190" height="30"/>
<text class="ts" x="115" y="95.5" text-anchor="middle" dominant-baseline="middle">defer 关闭连接</text>
<rect class="b" x="20" y="118" width="190" height="30"/>
<text class="ts" x="115" y="133.5" text-anchor="middle" dominant-baseline="middle">加锁</text>
<rect class="b2" x="20" y="156" width="190" height="30"/>
<text class="ts" x="115" y="171.5" text-anchor="middle" dominant-baseline="middle">defer 解锁</text>
<rect class="b" x="20" y="194" width="190" height="30"/>
<text class="ts" x="115" y="209.5" text-anchor="middle" dominant-baseline="middle">读数据</text>
<text class="tb" x="300" y="24" dominant-baseline="middle">defer 栈</text>
<rect class="b2" x="300" y="118" width="160" height="34"/>
<text class="ts" x="380" y="135.5" text-anchor="middle" dominant-baseline="middle">解锁</text>
<rect class="b1" x="300" y="152" width="160" height="34"/>
<text class="ts" x="380" y="169.5" text-anchor="middle" dominant-baseline="middle">关闭连接</text>
<line class="ld" x1="210" y1="95" x2="300" y2="169" marker-end="url(#arr)"/>
<line class="ld" x1="210" y1="171" x2="300" y2="135" marker-end="url(#arr)"/>
<text class="tb" x="550" y="24" dominant-baseline="middle">返回前依次执行</text>
<rect class="b2" x="550" y="90" width="170" height="40" rx="8"/>
<text class="tb" x="635" y="110.5" text-anchor="middle" dominant-baseline="middle">1. 解锁</text>
<line class="l" x1="635" y1="130" x2="635" y2="158" marker-end="url(#arr)"/>
<rect class="b1" x="550" y="158" width="170" height="40" rx="8"/>
<text class="tb" x="635" y="178.5" text-anchor="middle" dominant-baseline="middle">2. 关闭连接</text>
<line class="la" x1="460" y1="135" x2="550" y2="110" marker-end="url(#arr-a)"/>
</svg>
<figcaption>图 1：defer 像往栈里压东西，函数返回前从最上面开始执行，所以先解锁再关连接</figcaption>
</figure>

记住三条规则：

1. **后进先出**，正好和获取资源的顺序相反。
2. **参数当场求值**：`defer fmt.Println(n)` 打印的是写下这行时的 `n`；想要最后的值，用 `defer func() { fmt.Println(n) }()`。
3. **按函数结束，不按代码块**：在循环里 `defer file.Close()`，要等整个函数返回才会关，文件多了会耗尽句柄。

## 例子：推演一段 defer 和返回值

有名字的返回值加上 `defer`，能在返回前修改结果。下面三个函数返回什么？

```go
func f1() int {
	n := 1
	defer func() { n = 9 }()
	return n
}

func f2() (n int) {
	n = 1
	defer func() { n = 9 }()
	return n
}

func f3() (n int) {
	defer func(v int) { n += v }(n)
	return 5
}

func main() { fmt.Println(f1(), f2(), f3()) }
```

```output
1 9 5
```

`return x` 其实是三步：先把 `x` 存进返回值，再执行 `defer`，最后真正返回。照着推一遍：

| 函数 | ① 存返回值 | ② 执行 defer | ③ 返回 |
| --- | --- | --- | --- |
| `f1` | 返回值（没有名字）= 1 | 改的是局部变量 `n`，和返回值无关 | **1** |
| `f2` | 返回值 `n` = 1 | 改的就是返回值，变成 9 | **9** |
| `f3` | 返回值 `n` = 5 | `v` 在 `defer` 那行就定了，当时 `n` 是 0，5 + 0 | **5** |

这个机制的正经用途是在 `defer` 里补上关闭文件时的错误，或者把 panic 转成 error，见[错误处理](#/core/error)。

## 深化：变量遮蔽

`:=` 在内层代码块里会声明一个**新变量**，哪怕外层有同名的：

```go
v, err := 0, error(nil)
if true {
	v, err := strconv.Atoi("42") // 两个都是新变量
	fmt.Println("内层", v, err)
}
fmt.Println("外层", v, err)
```

```output
内层 42 <nil>
外层 0 <nil>
```

<figure class="fig">
<svg viewBox="0 0 760 170" class="dg" role="img" aria-label="图 2：内层的 := 新建了一对同名变量，出了大括号就消失，外层的 v 从头到尾没变过">
<rect class="bg" x="20" y="16" width="720" height="138" rx="10"/>
<text class="tb" x="36" y="38" dominant-baseline="middle">函数作用域</text>
<rect class="b1" x="36" y="54" width="110" height="36"/>
<text class="tm" x="91" y="72.5" text-anchor="middle" dominant-baseline="middle">v = 0</text>
<rect class="b1" x="146" y="54" width="110" height="36"/>
<text class="tm" x="201" y="72.5" text-anchor="middle" dominant-baseline="middle">err = nil</text>
<rect class="bg" x="330" y="34" width="390" height="104" rx="10"/>
<text class="tb" x="346" y="56" dominant-baseline="middle">if 代码块</text>
<rect class="b3" x="346" y="72" width="110" height="36"/>
<text class="tm" x="401" y="90.5" text-anchor="middle" dominant-baseline="middle">v = 42</text>
<rect class="b3" x="456" y="72" width="110" height="36"/>
<text class="tm" x="511" y="90.5" text-anchor="middle" dominant-baseline="middle">err = nil</text>
<text class="ts" x="346" y="124" dominant-baseline="middle">离开大括号后消失</text>
<text class="ta" x="36" y="124" dominant-baseline="middle">打印「外层」时看到的仍是 0</text>
</svg>
<figcaption>图 2：内层的 := 新建了一对同名变量，出了大括号就消失，外层的 v 从头到尾没变过</figcaption>
</figure>

编译器不会提醒，因为内层变量确实被使用了。`:=` 的规则是「左边至少有一个新变量」，在**同一层**里旧变量会被复用；换了一层就全部新建。解决办法是内层改用 `=`，需要的话先用 `var` 声明。

这类问题最常出在 `err` 上：外层准备最后统一 `return err`，内层却用 `:=` 盖住了它，错误就这样丢了。

## 常见坑

- **`i++` 不是表达式**：不能写 `a[i++] = x`，也没有 `++i`。
- **没有三元运算符**：老实写 `if`，或者用内置的 `min`、`max`。
- **左大括号另起一行**：编译不过。编译器会在行尾自动补分号，`if x` 后面就断开了。
- **`switch` 里用 `break` 想跳出外层 `for`**：只会跳出 `switch`。要用带标签的 `break`，例如 `break loop`。
- **整数除法**：`3 / 2` 是 1。算平均值时先转 `float64`。

## 自测题

> [!QUESTION] `var raw uint16 = 2301`，为什么 `raw * 0.1` 编译不过，`raw * 2` 却可以？
> 没有类型的常量会转成另一个操作数的类型。`2` 能放进 `uint16`，`0.1` 有小数放不进去，所以报错。应该写 `float64(raw) * 0.1`。

> [!QUESTION] 下面打印什么：`for i := range 3 { defer fmt.Print(i, " ") }`？
> `2 1 0`。每次循环压入一个 defer，参数当场求值为 0、1、2；函数返回前后进先出，所以倒着打印。

> [!QUESTION] 一个函数循环处理 1 万个文件，每次 `os.Open` 后 `defer f.Close()`，会出什么问题？
> 所有 `Close` 都要等函数返回才执行，期间 1 万个文件一直开着，很可能触发「too many open files」。把循环体抽成一个函数，每次调用结束就关闭。

> [!QUESTION] 为什么 `f1` 里的 defer 改了 `n`，返回值却没变？
> `f1` 的返回值没有名字，`return n` 先把 1 复制到返回位置，之后 defer 改的是局部变量 `n`。只有返回值有名字时，defer 才能改到它。

> [!QUESTION] `x, err := a()` 之后又写 `y, err := b()`，第二个 `err` 是新变量吗？
> 在同一个代码块里不是。左边只要有一个新变量（`y`）就能用 `:=`，已存在的 `err` 会被直接赋值。写在内层代码块里才是新变量。
