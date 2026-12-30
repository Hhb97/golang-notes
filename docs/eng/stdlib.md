---
level: 进阶
tags: [io.Reader, encoding/json, time, slog, os.Root]
summary: 挑出后端每天用到的标准库：用 io 接口拼流式处理，避开 json 和 time 的坑，用 slog 打结构化日志。
---

# 标准库精选：io、json、time 与 slog

> [!ABSTRACT] 一句话版本
> - `io.Reader` 和 `io.Writer` 各只有一个方法，文件、网络、压缩、哈希都能**一层套一层**，数据不用全部读进内存。
> - `encoding/json` 有几条默认行为很容易踩：小写字段不输出、数字进 `any` 变 `float64`、`nil` 切片输出 `null`。
> - 时间加一天用 `AddDate`，不是 `Add(24*time.Hour)`；日志用自带的 `log/slog`。

## 一、io：两个接口拼出一切

```go
// 示意
type Reader interface {
	Read(p []byte) (n int, err error)
}
type Writer interface {
	Write(p []byte) (n int, err error)
}
```

相当于 Java 的 `InputStream`、`OutputStream`，也是装饰器的用法，只是接口小得多。下面从一段数据里最多读 18 字节，边读边留一份底，再按行切开：

```go
src := strings.NewReader("M1,230.5\nM2,231.0\nM3,229.8\n")
var copied strings.Builder
r := io.TeeReader(io.LimitReader(src, 18), &copied) // 读到什么就抄一份给 copied
sc := bufio.NewScanner(r)
for sc.Scan() {
	id, v, _ := strings.Cut(sc.Text(), ",")
	fmt.Println(id, "→", v)
}
fmt.Println("错误：", sc.Err(), "留底字节数：", copied.Len())
```

```output
M1 → 230.5
M2 → 231.0
错误： <nil> 留底字节数： 18
```

<figure class="fig">
<svg viewBox="0 0 760 196" class="dg" role="img" aria-label="图 1：最右边的 Scanner 要数据，请求一层层往左传；每行 9 字节，限额 18 字节正好放过两行">
<rect class="b" x="20" y="40" width="150" height="46" rx="8"/>
<text class="tb" x="95" y="54" text-anchor="middle" dominant-baseline="middle">strings.Reader</text>
<text class="ts" x="95" y="74" text-anchor="middle" dominant-baseline="middle">共 27 字节</text>
<rect class="b1" x="210" y="40" width="150" height="46" rx="8"/>
<text class="tb" x="285" y="54" text-anchor="middle" dominant-baseline="middle">LimitReader</text>
<text class="ts" x="285" y="74" text-anchor="middle" dominant-baseline="middle">最多放过 18 字节</text>
<rect class="b3" x="400" y="40" width="150" height="46" rx="8"/>
<text class="tb" x="475" y="54" text-anchor="middle" dominant-baseline="middle">TeeReader</text>
<text class="ts" x="475" y="74" text-anchor="middle" dominant-baseline="middle">顺手抄一份</text>
<rect class="b2" x="590" y="40" width="150" height="46" rx="8"/>
<text class="tb" x="665" y="54" text-anchor="middle" dominant-baseline="middle">Scanner</text>
<text class="ts" x="665" y="74" text-anchor="middle" dominant-baseline="middle">按换行切</text>
<line class="l" x1="170" y1="63" x2="210" y2="63" marker-end="url(#arr)"/>
<line class="l" x1="360" y1="63" x2="400" y2="63" marker-end="url(#arr)"/>
<line class="l" x1="550" y1="63" x2="590" y2="63" marker-end="url(#arr)"/>
<rect class="b5" x="400" y="126" width="150" height="46" rx="8"/>
<text class="tb" x="475" y="140" text-anchor="middle" dominant-baseline="middle">copied</text>
<text class="ts" x="475" y="160" text-anchor="middle" dominant-baseline="middle">18 字节</text>
<line class="l" x1="475" y1="86" x2="475" y2="126" marker-end="url(#arr)"/>
<rect class="b2" x="20" y="126" width="106" height="30"/>
<text class="tm" x="73" y="141.5" text-anchor="middle" dominant-baseline="middle">M1 230.5</text>
<rect class="b2" x="126" y="126" width="106" height="30"/>
<text class="tm" x="179" y="141.5" text-anchor="middle" dominant-baseline="middle">M2 231.0</text>
<rect class="b4" x="232" y="126" width="106" height="30"/>
<text class="tm" x="285" y="141.5" text-anchor="middle" dominant-baseline="middle">M3 229.8</text>
<text class="ts" x="20" y="176" dominant-baseline="middle">前两行读到了，第三行被 LimitReader 挡住</text>
</svg>
<figcaption>图 1：最右边的 Scanner 要数据，请求一层层往左传；每行 9 字节，限额 18 字节正好放过两行</figcaption>
</figure>

常用的几个：

| 要做什么 | 用什么 | 注意 |
| --- | --- | --- |
| 从一头倒到另一头 | `io.Copy(dst, src)` | 默认用 32 KB 缓冲，不会整个读进来 |
| 按行读 | `bufio.Scanner` | 一行超过 64 KB 会报错停下，用 `sc.Buffer` 调大 |
| 零碎地写 | `bufio.NewWriter` | 最后必须 `Flush`，否则丢尾巴 |
| 限制大小 | `io.LimitReader` | 到量就当作结束，**不报错** |
| 全部读进内存 | `io.ReadAll` | 只用在确定很小的数据上 |

自己写 `Read` 循环时记住：可能**同时**返回 `n > 0` 和 `io.EOF`，要先处理这 `n` 个字节再看错误。能用上面的现成工具就别手写。

## 二、encoding/json 的默认行为

```go
type Reading struct {
	ID    string    `json:"id"`
	kwh   float64   // 小写开头，json 包看不见
	Tags  []string  `json:"tags"`
	Phase int       `json:"phase,omitempty"`
	At    time.Time `json:"at,omitempty"`
	Fixed time.Time `json:"fixed,omitzero"`
}

func main() {
	b, err := json.Marshal(Reading{ID: "M1", kwh: 320})
	fmt.Println(string(b), err)
	b, _ = json.Marshal(Reading{ID: "M1", Tags: []string{}, Phase: 1})
	fmt.Println(string(b))
}
```

```output
{"id":"M1","tags":null,"at":"0001-01-01T00:00:00Z"} <nil>
{"id":"M1","tags":[],"phase":1,"at":"0001-01-01T00:00:00Z"}
```

对着输出看四件事：

1. `kwh` 没了，也没有任何报错。反射只能访问公开字段。
2. `Tags` 是 `nil` 切片，输出 `null`；空切片才输出 `[]`。前端直接遍历 `null` 会出错。
3. `Phase` 是 0，被 `omitempty` 去掉了。如果 0 是有意义的值，就不能这么写，要用指针 `*int` 区分「没有」和「是 0」。
4. `omitempty` 对结构体不起作用，零值时间照样输出。1.24 加的 `omitzero` 按「是不是零值」判断，`time.Time` 该用它。

解码的坑更隐蔽：

```go
var m map[string]any
json.Unmarshal([]byte(`{"seq": 9007199254740993}`), &m)
fmt.Printf("%T %.0f\n", m["seq"], m["seq"]) // 末位变了

var r struct {
	Seq int64   `json:"seq"`
	Kwh float64 `json:"kwh"`
}
fmt.Println(json.Unmarshal([]byte(`{"seq": 9007199254740993, "KWH": 1.5}`), &r), r)

dec := json.NewDecoder(strings.NewReader(`{"seq": 1, "kwhh": 1.5}`))
dec.DisallowUnknownFields() // 默认会悄悄忽略拼错的字段
fmt.Println(dec.Decode(&r))
```

```output
float64 9007199254740992
<nil> {9007199254740993 1.5}
json: unknown field "kwhh"
```

进 `any` 的数字一律变 `float64`，只能精确表示到 2 的 53 次方，雪花 ID 会错。**定义结构体**就没有这个问题；实在要用 `any`，先调 `dec.UseNumber()`。另外字段名匹配不区分大小写，`KWH` 也填进去了。

> [!NOTE] 1.27 的 encoding/json/v2
> 新包默认更严格：重复的字段名、非法 UTF-8 都报错，字段名区分大小写，`nil` 切片输出 `[]`。原来的 `encoding/json` 继续支持，行为不变，1.27 起底层换成了 v2 的实现，解码明显更快。

```go
// 示意
// 需要 Go 1.27，导入 "encoding/json/v2"
b, err := json.Marshal(v, json.OmitZeroStructFields(true)) // 选项直接当参数传
err = json.UnmarshalRead(req.Body, &v, json.RejectUnknownMembers(true))
```

## 三、time：布局、时区和单调时钟

格式不写 `yyyy-MM-dd`，而是把一个**固定的参考时间**写成你要的样子：`2006-01-02 15:04:05`，按美式顺序正好是 1 月 2 日 3 点 4 分 5 秒 06 年。

```go
cst := time.FixedZone("CST", 8*3600)
t, err := time.ParseInLocation("2006-01-02 15:04", "2025-06-01 00:15", cst)
fmt.Println(t.Format(time.RFC3339), err)

u := t.UTC()
fmt.Println(u.Format("2006-01-02 15:04"), t.Equal(u), t == u)

_, err = time.Parse("yyyy-MM-dd", "2025-06-01")
fmt.Println(err)
fmt.Println(t.Truncate(24 * time.Hour).Format(time.RFC3339)) // 不是当天零点
```

```output
2025-06-01T00:15:00+08:00 <nil>
2025-05-31 16:15 true false
parsing time "2025-06-01" as "yyyy-MM-dd": cannot parse "2025-06-01" as "yyyy-MM-dd"
2025-05-31T08:00:00+08:00
```

- 比较用 `Equal`。`==` 会连时区指针一起比，同一时刻也可能是 `false`。
- `time.Parse` 遇到没带时区的文本按 UTC 算，本地时间要用 `ParseInLocation`。
- `Truncate(24*time.Hour)` 按 UTC 对齐，东八区得到的是早上 8 点。取当天零点用 `time.Date(年, 月, 日, 0, ...)`。
- `time.Now()` 里同时带着墙上时钟和单调时钟，`time.Since(start)` 用后者，**校时不会让耗时变成负数**。Java 里要自己记得用 `System.nanoTime()`。
- `Duration` 就是纳秒数。`time.Sleep(5)` 是 5 纳秒；变量要写 `time.Duration(n) * time.Second`。

`Timer` 和 `Ticker` 从 1.23 起没人引用就能回收，`Reset` 之后也不会再收到旧的一次，循环里的 `time.After` 不再是泄漏。配合 `select` 的用法见 [channel](#/conc/channel)。

## 四、slog：结构化日志

标准库从 1.21 起自带，不用再选日志框架：

```go
var level slog.LevelVar // 默认 Info，可以运行时改
lg := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{
	Level: &level,
	ReplaceAttr: func(groups []string, a slog.Attr) slog.Attr {
		if a.Key == slog.TimeKey && len(groups) == 0 {
			return slog.Attr{} // 演示时去掉时间，让输出固定
		}
		return a
	},
})).With("gateway", "GW-01") // 之后每条都带上

lg.Info("读表完成", "meter", "M1", "kwh", 1.5)
lg.Debug("看不到这条")
level.Set(slog.LevelDebug)
lg.Debug("收到报文", slog.Group("frame", "len", 8, "crc", "ok"))
lg.Info("少写了值", "meter")
```

```output
{"level":"INFO","msg":"读表完成","gateway":"GW-01","meter":"M1","kwh":1.5}
{"level":"DEBUG","msg":"收到报文","gateway":"GW-01","frame":{"len":8,"crc":"ok"}}
{"level":"INFO","msg":"少写了值","gateway":"GW-01","!BADKEY":"meter"}
```

| SLF4J + Logback | slog |
| --- | --- |
| `log.info("读表 {} 完成", id)` | `lg.Info("读表完成", "meter", id)`，值是单独字段 |
| MDC（线程变量） | `lg.With(...)` 得到新的 logger 往下传 |
| `logback.xml` | 在 `main` 里用代码配 |
| Appender | `Handler` 接口 |

键值必须成对，少一个就出现 `!BADKEY`，`go vet` 能查出来。请求编号放在 `context` 里的话，要自己写一个 `Handler` 从 `ctx` 取，`InfoContext` 默认并不会打印它。

## 五、文件与正则

处理用户给的文件名，以前要自己防 `../`。1.24 的 `os.Root` 把操作**限制在一个目录里**，符号链接也逃不出去：

```go
dir, _ := os.MkdirTemp("", "demo")
defer os.RemoveAll(dir)
root, err := os.OpenRoot(dir)
if err != nil {
	panic(err)
}
defer root.Close()
fmt.Println(root.WriteFile("m1.csv", []byte("230.5"), 0o644)) // 1.25 起
_, err = root.Open("../secret.txt")
fmt.Println(err)

_, err = regexp.Compile(`(\d)\1`) // 反向引用
fmt.Println(err)
```

```output
<nil>
openat ../secret.txt: path escapes from parent
error parsing regexp: invalid escape sequence: `\1`
```

拼路径用 `filepath.Join`，它按操作系统选分隔符；URL 和 `embed.FS` 里固定用 `/`，要用 `path.Join`。

`regexp` 用的是 RE2 语法，**保证耗时和输入长度成线性**，不会被恶意输入拖死，代价是不支持反向引用和 `(?=...)` 这类环视。正则在循环外编译一次：包级变量配 `regexp.MustCompile`。简单的切分、前缀判断，用 `strings` 更快也更好读。

切片和 map 的排序、查找、取键，用 `slices` 和 `maps`，见[切片](#/core/slice)和 [map](#/core/map)。

## 例子：流式汇总 JSON Lines 读数

一行一条 JSON，文件可能有几个 GB。要求按表汇总电量，坏行跳过并报出行号：

```go
func summarize(r io.Reader, w io.Writer) error {
	sum := map[string]float64{}
	sc := bufio.NewScanner(r)
	for n := 1; sc.Scan(); n++ {
		var rec struct {
			ID  string  `json:"id"`
			Kwh float64 `json:"kwh"`
		}
		if err := json.Unmarshal(sc.Bytes(), &rec); err != nil {
			fmt.Printf("第 %d 行跳过：%v\n", n, err)
			continue
		}
		sum[rec.ID] += rec.Kwh
	}
	if err := sc.Err(); err != nil { // 读取中断或某行太长
		return err
	}
	out := csv.NewWriter(w)
	for _, id := range slices.Sorted(maps.Keys(sum)) {
		out.Write([]string{id, strconv.FormatFloat(sum[id], 'f', 1, 64)})
	}
	out.Flush()
	return out.Error()
}

func main() {
	in := `{"id":"M1","kwh":1.5}
{"id":"M2","kwh":2}
{"id":"M1","kwh":"坏"}
{"id":"M1","kwh":2.5}`
	fmt.Println(summarize(strings.NewReader(in), os.Stdout))
}
```

```output
第 3 行跳过：...
M1,4.0
M2,2.0
<nil>
```

| 行 | 解析结果 | `sum` 变成 |
| --- | --- | --- |
| 1 | M1，1.5 | M1=1.5 |
| 2 | M2，2 | M1=1.5，M2=2 |
| 3 | `kwh` 是字符串，类型不对，跳过 | 不变 |
| 4 | M1，2.5 | M1=**4.0**，M2=2 |

内存里只有当前一行和汇总表，和文件多大无关。`summarize` 收的是接口，测试传字符串，线上传文件或请求体，函数不用改。

也可以直接用 `json.NewDecoder(r)` 反复 `Decode`，它会自己找下一个值。区别是遇到**语法错误**后没法继续，要容忍坏行就先按行切。

## 深化：加一天不等于加 24 小时

欧洲用夏令时的地方，2025 年 3 月 30 日凌晨 2 点直接跳到 3 点，这一天只有 23 小时。每 15 分钟一个读数，那天就只有 92 个点：

```go
package main

import (
	"fmt"
	"time"
	_ "time/tzdata" // 把时区数据编译进来，不依赖系统
)

func main() {
	loc, err := time.LoadLocation("Europe/Berlin")
	if err != nil {
		panic(err)
	}
	noon := time.Date(2025, 3, 29, 12, 0, 0, 0, loc)
	fmt.Println("Add 24h ", noon.Add(24*time.Hour).Format("01-02 15:04"))
	fmt.Println("AddDate ", noon.AddDate(0, 0, 1).Format("01-02 15:04"))
	for _, d := range []int{29, 30} {
		from := time.Date(2025, 3, d, 0, 0, 0, 0, loc)
		to := from.AddDate(0, 0, 1)
		fmt.Println(from.Format("01-02"), to.Sub(from), int(to.Sub(from)/(15*time.Minute)), "个点")
	}
}
```

```output
Add 24h  03-30 13:00
AddDate  03-30 12:00
03-29 24h0m0s 96 个点
03-30 23h0m0s 92 个点
```

<figure class="fig">
<svg viewBox="0 0 760 150" class="dg" role="img" aria-label="图 2：3 月 30 日的 2 点到 3 点不存在，从 0 点到次日 0 点实际只过了 23 小时">
<rect class="b1" x="20" y="40" width="90" height="34"/>
<text class="tm" x="65" y="57.5" text-anchor="middle" dominant-baseline="middle">0:00</text>
<rect class="b1" x="110" y="40" width="90" height="34"/>
<text class="tm" x="155" y="57.5" text-anchor="middle" dominant-baseline="middle">1:00</text>
<rect class="b4" x="200" y="40" width="90" height="34"/>
<text class="tm" x="245" y="57.5" text-anchor="middle" dominant-baseline="middle">跳过</text>
<rect class="b1" x="290" y="40" width="90" height="34"/>
<text class="tm" x="335" y="57.5" text-anchor="middle" dominant-baseline="middle">3:00</text>
<rect class="b1" x="380" y="40" width="90" height="34"/>
<text class="tm" x="425" y="57.5" text-anchor="middle" dominant-baseline="middle">4:00</text>
<rect class="b1" x="470" y="40" width="90" height="34"/>
<text class="tm" x="515" y="57.5" text-anchor="middle" dominant-baseline="middle">…</text>
<rect class="b1" x="560" y="40" width="90" height="34"/>
<text class="tm" x="605" y="57.5" text-anchor="middle" dominant-baseline="middle">22:00</text>
<rect class="b1" x="650" y="40" width="90" height="34"/>
<text class="tm" x="695" y="57.5" text-anchor="middle" dominant-baseline="middle">23:00</text>
<text class="ts" x="206" y="30" dominant-baseline="middle">2:00～3:00</text>
<text class="ts" x="65" y="92" text-anchor="middle" dominant-baseline="middle">第 1 小时</text>
<text class="ts" x="155" y="92" text-anchor="middle" dominant-baseline="middle">第 2 小时</text>
<text class="ts" x="335" y="92" text-anchor="middle" dominant-baseline="middle">第 3 小时</text>
<text class="ts" x="425" y="92" text-anchor="middle" dominant-baseline="middle">第 4 小时</text>
<text class="ts" x="605" y="92" text-anchor="middle" dominant-baseline="middle">第 22 小时</text>
<text class="ts" x="695" y="92" text-anchor="middle" dominant-baseline="middle">第 23 小时</text>
<text class="ta" x="20" y="126" dominant-baseline="middle">共 23 小时 × 4 = 92 个点；写死 96 个点的程序会认为丢了 4 个读数</text>
</svg>
<figcaption>图 2：3 月 30 日的 2 点到 3 点不存在，从 0 点到次日 0 点实际只过了 23 小时</figcaption>
</figure>

`Add` 加的是经过的时间，`AddDate` 加的是日历上的日期。「明天同一时刻」「下个账期」用 `AddDate`，超时、间隔用 `Add`。对应 Java 里 `plus(Duration)` 和 `plusDays` 在 `ZonedDateTime` 上的区别。

存储和传输统一用 UTC，只在展示和按天切分时转成当地时区。精简镜像没有时区数据，`LoadLocation` 会失败，要么像上面那样导入 `time/tzdata`，要么编译时加 `-tags timetzdata`。

## 常见坑

- **响应体不关**：`http.Get` 成功后要 `defer resp.Body.Close()`，否则连接回收不了。
- **`bufio.Writer` 忘了 `Flush`**：文件末尾少一截，而且不报错。`csv.Writer` 同理，还要看 `Error()`。
- **给 `Unmarshal` 传值而不是指针**：返回错误，但很多人没检查。
- **月底加一个月**：1 月 31 日 `AddDate(0, 1, 0)` 得到 3 月 3 日（平年），不像 Java 会停在 2 月 28 日。算账期先取当月 1 号再加。
- **日志里直接打整个结构体**：密码、令牌一起打出去。给类型实现 `LogValue() slog.Value`，只返回能公开的字段。

## 自测题

> [!QUESTION] 为什么 `json.Marshal` 出来少了一个字段，又没有报错？
> 字段名是小写开头，`json` 包通过反射访问不到，直接忽略。要改成大写，再用标签指定输出的名字。

> [!QUESTION] 接口返回的列表有时是 `null` 有时是 `[]`，怎么统一？
> `nil` 切片输出 `null`，长度为 0 的非 `nil` 切片输出 `[]`。返回前初始化成 `[]T{}` 或 `make([]T, 0)`。

> [!QUESTION] `noon.Add(24*time.Hour)` 为什么得到第二天 13:00？
> 那天凌晨跳过了 1 小时。从 29 日 12:00 起经过 24 小时，钟面多走一格，所以是 30 日 13:00。要「第二天同一时刻」用 `AddDate(0, 0, 1)`。

> [!QUESTION] `io.LimitReader(body, 1<<20)` 之后解析 JSON 报「unexpected EOF」，可能是什么原因？
> 数据超过 1 MB 被截断了，`LimitReader` 到量只返回 `EOF`，不会说「超限」。HTTP 服务里用 `http.MaxBytesReader`，超限会返回明确的错误。

> [!QUESTION] 例子里的 `summarize` 处理 10 GB 文件要多少内存？
> 取决于最长的一行和电表数量，不取决于文件大小：`Scanner` 复用一块缓冲（单行上限默认 64 KB），加上每块表一个 map 条目。
