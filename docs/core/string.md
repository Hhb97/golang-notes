---
level: 基础
tags: [string, rune, UTF-8, strings.Builder, 字节解析]
summary: 字符串是只读的 UTF-8 字节，分清字节与 rune 才不会切出乱码，最后用标准库解析一帧带 CRC 的报文。
---

# 字符串、字节与 rune

> [!ABSTRACT] 一句话版本
> - `string` 是一段**只读字节**，通常是 UTF-8；`len(s)` 数的是字节，不是字数。
> - `s[i]` 取一个字节，`for range` 才会按字符（rune）解码。
> - 循环里拼接用 `strings.Builder`；处理报文用 `[]byte`，转成字符串会拷贝一份。

## 一、字符串就是一段字节

Java 的 `String` 对外是一串 `char`，每个 16 位（UTF-16）。Go 的 `string` 只有两个字段：指针和**字节数**，64 位平台上共 16 字节。源文件用 UTF-8 编码，所以字面量里的中文每个占 3 字节：

```go
s := "电表M1"
fmt.Println(len(s), utf8.RuneCountInString(s))
fmt.Printf("% X\n", s)
fmt.Println(s[0], s[1], s[6]) // 取到的是字节，打印出来是数字
fmt.Printf("%c %q\n", s[6], s[:3])
```

```output
8 4
E7 94 B5 E8 A1 A8 4D 31
231 148 77
M "电"
```

<figure class="fig">
<svg viewBox="0 0 760 160" class="dg" role="img" aria-label="图 1：「电表M1」是 4 个字符、8 个字节；下标落在字节上，s[1] 只是「电」的中间一块">
<text class="tb" x="20" y="32" dominant-baseline="middle">rune：4 个</text>
<rect class="b1" x="150" y="16" width="210" height="32"/>
<text class="ts" x="255" y="32.5" text-anchor="middle" dominant-baseline="middle">电 U+7535</text>
<rect class="b2" x="360" y="16" width="210" height="32"/>
<text class="ts" x="465" y="32.5" text-anchor="middle" dominant-baseline="middle">表 U+8868</text>
<rect class="b3" x="570" y="16" width="70" height="32"/>
<text class="ts" x="605" y="32.5" text-anchor="middle" dominant-baseline="middle">M</text>
<rect class="b3" x="640" y="16" width="70" height="32"/>
<text class="ts" x="675" y="32.5" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="tb" x="20" y="72" dominant-baseline="middle">字节：8 个</text>
<rect class="b1" x="150" y="56" width="70" height="32"/>
<text class="tm" x="185" y="72.5" text-anchor="middle" dominant-baseline="middle">E7</text>
<rect class="b1" x="220" y="56" width="70" height="32"/>
<text class="tm" x="255" y="72.5" text-anchor="middle" dominant-baseline="middle">94</text>
<rect class="b1" x="290" y="56" width="70" height="32"/>
<text class="tm" x="325" y="72.5" text-anchor="middle" dominant-baseline="middle">B5</text>
<rect class="b2" x="360" y="56" width="70" height="32"/>
<text class="tm" x="395" y="72.5" text-anchor="middle" dominant-baseline="middle">E8</text>
<rect class="b2" x="430" y="56" width="70" height="32"/>
<text class="tm" x="465" y="72.5" text-anchor="middle" dominant-baseline="middle">A1</text>
<rect class="b2" x="500" y="56" width="70" height="32"/>
<text class="tm" x="535" y="72.5" text-anchor="middle" dominant-baseline="middle">A8</text>
<rect class="b3" x="570" y="56" width="70" height="32"/>
<text class="tm" x="605" y="72.5" text-anchor="middle" dominant-baseline="middle">4D</text>
<rect class="b3" x="640" y="56" width="70" height="32"/>
<text class="tm" x="675" y="72.5" text-anchor="middle" dominant-baseline="middle">31</text>
<text class="tb" x="20" y="104" dominant-baseline="middle">下标</text>
<text class="ts" x="185" y="104" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="255" y="104" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="ts" x="325" y="104" text-anchor="middle" dominant-baseline="middle">2</text>
<text class="ts" x="395" y="104" text-anchor="middle" dominant-baseline="middle">3</text>
<text class="ts" x="465" y="104" text-anchor="middle" dominant-baseline="middle">4</text>
<text class="ts" x="535" y="104" text-anchor="middle" dominant-baseline="middle">5</text>
<text class="ts" x="605" y="104" text-anchor="middle" dominant-baseline="middle">6</text>
<text class="ts" x="675" y="104" text-anchor="middle" dominant-baseline="middle">7</text>
<line class="la" x1="255" y1="130" x2="255" y2="114" marker-end="url(#arr-a)"/>
<text class="ta" x="255" y="142" text-anchor="middle" dominant-baseline="middle">s[1] = 0x94 = 148</text>
</svg>
<figcaption>图 1：「电表M1」是 4 个字符、8 个字节；下标落在字节上，s[1] 只是「电」的中间一块</figcaption>
</figure>

三个类型要分清：

| 类型 | 实际是 | 用在哪 |
| --- | --- | --- |
| `byte` | `uint8` | 报文、文件、ASCII |
| `rune` | `int32`，一个 Unicode 码点 | 按字处理文本 |
| `string` | 只读的字节序列 | 存放和传递文本 |

字符串**不能原地修改**，`s[0] = 'x'` 编译不过。因为不可变，赋值、传参、取子串都只拷贝那 16 字节，数据共用一份，也可以放心给多个 goroutine 读。

和 Java 的长度对照一下，迁移代码时容易算错：

| 内容 | Java `length()` | Go `len` | rune 数 |
| --- | --- | --- | --- |
| `M1` | 2 | 2 | 2 |
| `电表` | 2 | 6 | 2 |
| `😀` | 2（一对代理项） | 4 | 1 |

数据库字段 `VARCHAR(20)` 按字符还是字节限制、接口文档写的「最长 20」指什么，先问清楚再选 `len` 还是 `utf8.RuneCountInString`。

## 二、按字符遍历

`for range` 遍历字符串时会边走边解码，给出**字符起始的字节下标**和 rune：

```go
for i, r := range "电表M1" {
	fmt.Print(i, ":", string(r), " ")
}
fmt.Println()

rs := []rune("电表M1") // 转成 rune 切片，可以按字取下标
fmt.Println(string(rs[1]), len(rs))
rs[0] = '水'
fmt.Println(string(rs))
```

```output
0:电 3:表 6:M 7:1 
表 4
水表M1
```

下标是 0、3、6、7，不连续。用 `for i := 0; i < len(s); i++` 拿到的是一个个字节，只适合处理 ASCII。

遇到不合法的字节，`range` 不报错，给出 `U+FFFD`（显示成 �）并前进一个字节。外部来的文本先用 `utf8.ValidString` 检查。老设备常用 GBK 编码，标准库不带转换，要用官方扩展库 `golang.org/x/text`。

> [!NOTE] rune 也不一定等于「一个字」
> 有些表情和带音标的字母由好几个 rune 组成。要按人眼看到的字来切，标准库做不到，需要第三方库。业务系统里按 rune 截断通常够用。

## 三、拼接与转换的代价

字符串不可变，所以 `s += x` 每次都要申请新内存，把旧内容整个抄一遍。`strings.Builder` 内部是一个会扩容的 `[]byte`，用法和 Java 的 `StringBuilder` 一样：

```go
var sb strings.Builder
sb.Grow(64) // 知道大概长度就先要够
for i, v := range []float64{230.1, 229.8, 231} {
	if i > 0 {
		sb.WriteByte(',')
	}
	fmt.Fprintf(&sb, "%.1f", v)
}
fmt.Println(sb.String(), sb.Len())
```

```output
230.1,229.8,231.0 17
```

把 6 字节的 `"230.1,"` 拼 1 万次，实测（Go 1.25.1、Windows、28 逻辑核，多次运行取最快的一次）：

| 写法 | 耗时 | 分配次数 | 分配总量 |
| --- | --- | --- | --- |
| `s += "230.1,"` | 约 29 ms | 约 1 万 | 325 MB |
| `strings.Builder` | 约 58 µs | 22 | 285 KB |
| `Builder` 先 `Grow(60000)` | 约 32 µs | 1 | 66 KB |

325 MB 可以估出来：第 k 次要申请 6k 字节，加起来是 6 × 10000 × 10001 ÷ 2 ≈ 300 MB，再加上按分配规格向上取整的部分。

不用因此处处写 Builder：**一条表达式里的 `a + "," + b` 只分配一次**，写起来最清楚；已经有一个切片就用 `strings.Join`。只有循环里反复 `+=` 才需要换。

`[]byte(s)` 和 `string(b)` 互转也要拷贝，因为一边可改、一边不可改，不能共用内存：

```go
b := []byte("M1")
s := string(b)
b[1] = '2'
fmt.Println(s, string(b))
```

```output
M1 M2
```

## 四、常用函数

解析一行文本，常用的就这几个：

```go
line := "  M1, 230.5 ,online "
parts := strings.Split(strings.TrimSpace(line), ",")
for i := range parts {
	parts[i] = strings.TrimSpace(parts[i])
}
fmt.Printf("%q\n", parts)

key, val, ok := strings.Cut("limit=80=x", "=") // 只在第一个等号处切开
fmt.Println(key, val, ok)

_, err := strconv.Atoi(" 80")
fmt.Println(err)
_, err = strconv.ParseInt("40000", 10, 16) // 十进制，按 16 位有符号数检查范围
fmt.Println(err)
n, _ := strconv.ParseUint("1F", 16, 8)
fmt.Println(n, strconv.Quote("电表\n"), strconv.FormatFloat(230.50, 'f', -1, 64))
```

```output
["M1" "230.5" "online"]
limit 80=x true
strconv.Atoi: parsing " 80": invalid syntax
strconv.ParseInt: parsing "40000": value out of range
31 "电表\n" 230.5
```

`strconv` 不会帮你去空格，超范围会返回错误而不是悄悄截断，这点和 Java 的 `parseInt` 一致。

| 需求 | Go | Java |
| --- | --- | --- |
| 包含、前缀 | `strings.Contains`、`HasPrefix` | `contains`、`startsWith` |
| 去掉前缀 | `strings.TrimPrefix`、`CutPrefix` | 手写 `substring` |
| 忽略大小写比较 | `strings.EqualFold` | `equalsIgnoreCase` |
| 比较内容 | `==` | `equals`，`==` 比的是引用 |
| 按空白切分 | `strings.Fields` | `split("\\s+")` |
| 大文本逐段处理 | `strings.SplitSeq`、`strings.Lines`（1.24 起） | `lines()` |
| 数字转文本 | `strconv.Itoa(80)` | `String.valueOf(80)` |

`strings.Trim(s, "ab")` 的第二个参数是**字符集合**，会把两头所有的 a 和 b 都去掉。要去掉固定的一段，用 `TrimPrefix` 或 `TrimSuffix`。

## 五、截断中文为什么会乱码

按字节切，可能正好切在一个汉字中间：

```go
// cutBytes 截到最多 n 个字节，不切断字符。
func cutBytes(s string, n int) string {
	if len(s) <= n {
		return s
	}
	for n > 0 && !utf8.RuneStart(s[n]) {
		n-- // 往回退到字符的开头
	}
	return s[:n]
}

func main() {
	s := "电表离线"
	fmt.Printf("%q 合法：%t\n", s[:4], utf8.ValidString(s[:4]))
	fmt.Println(cutBytes(s, 4), cutBytes(s, 7))
	fmt.Println(string([]rune(s)[:3])) // 按字数截
}
```

```output
"电\xe8" 合法：false
电 电表
电表离
```

`s[:4]` 拿到完整的「电」和「表」的第一个字节 `E8`，这个残片显示出来就是 �。按存储长度限制用 `cutBytes`，按字数限制用 `[]rune`。

判断依据是 UTF-8 的编码规则：汉字后两个字节都是 `10xxxxxx` 开头，`utf8.RuneStart` 看到这种字节就知道不是起点，最多退 3 次。

## 例子：解析一帧 Modbus RTU

设备回了一帧数据，日志里记成十六进制 `01 03 04 09 01 13 88 A5 39`。Modbus RTU 是电表常用的串口协议，这一帧含两个寄存器，第一个是电压（单位 0.1 V），第二个是频率（单位 0.01 Hz）。

<figure class="fig">
<svg viewBox="0 0 760 156" class="dg" role="img" aria-label="图 2：寄存器的值高字节在前，CRC 却是低字节在前，两种字节序同时出现在一帧里">
<rect class="b" x="65" y="36" width="70" height="38"/>
<text class="tm" x="100" y="55.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b" x="135" y="36" width="70" height="38"/>
<text class="tm" x="170" y="55.5" text-anchor="middle" dominant-baseline="middle">03</text>
<rect class="b" x="205" y="36" width="70" height="38"/>
<text class="tm" x="240" y="55.5" text-anchor="middle" dominant-baseline="middle">04</text>
<rect class="b1" x="275" y="36" width="70" height="38"/>
<text class="tm" x="310" y="55.5" text-anchor="middle" dominant-baseline="middle">09</text>
<rect class="b1" x="345" y="36" width="70" height="38"/>
<text class="tm" x="380" y="55.5" text-anchor="middle" dominant-baseline="middle">01</text>
<rect class="b2" x="415" y="36" width="70" height="38"/>
<text class="tm" x="450" y="55.5" text-anchor="middle" dominant-baseline="middle">13</text>
<rect class="b2" x="485" y="36" width="70" height="38"/>
<text class="tm" x="520" y="55.5" text-anchor="middle" dominant-baseline="middle">88</text>
<rect class="b3" x="555" y="36" width="70" height="38"/>
<text class="tm" x="590" y="55.5" text-anchor="middle" dominant-baseline="middle">A5</text>
<rect class="b3" x="625" y="36" width="70" height="38"/>
<text class="tm" x="660" y="55.5" text-anchor="middle" dominant-baseline="middle">39</text>
<text class="ts" x="100" y="20" text-anchor="middle" dominant-baseline="middle">0</text>
<text class="ts" x="170" y="20" text-anchor="middle" dominant-baseline="middle">1</text>
<text class="ts" x="240" y="20" text-anchor="middle" dominant-baseline="middle">2</text>
<text class="ts" x="310" y="20" text-anchor="middle" dominant-baseline="middle">3</text>
<text class="ts" x="380" y="20" text-anchor="middle" dominant-baseline="middle">4</text>
<text class="ts" x="450" y="20" text-anchor="middle" dominant-baseline="middle">5</text>
<text class="ts" x="520" y="20" text-anchor="middle" dominant-baseline="middle">6</text>
<text class="ts" x="590" y="20" text-anchor="middle" dominant-baseline="middle">7</text>
<text class="ts" x="660" y="20" text-anchor="middle" dominant-baseline="middle">8</text>
<text class="t" x="100" y="94" text-anchor="middle" dominant-baseline="middle">地址</text>
<text class="t" x="170" y="94" text-anchor="middle" dominant-baseline="middle">功能码</text>
<text class="t" x="240" y="94" text-anchor="middle" dominant-baseline="middle">字节数</text>
<text class="t" x="345" y="94" text-anchor="middle" dominant-baseline="middle">电压</text>
<text class="t" x="485" y="94" text-anchor="middle" dominant-baseline="middle">频率</text>
<text class="t" x="625" y="94" text-anchor="middle" dominant-baseline="middle">CRC</text>
<text class="ts" x="345" y="116" text-anchor="middle" dominant-baseline="middle">0x0901 = 2305</text>
<text class="ts" x="485" y="116" text-anchor="middle" dominant-baseline="middle">0x1388 = 5000</text>
<text class="ts" x="625" y="116" text-anchor="middle" dominant-baseline="middle">0x39A5</text>
<text class="ts" x="345" y="138" text-anchor="middle" dominant-baseline="middle">230.5 V</text>
<text class="ts" x="485" y="138" text-anchor="middle" dominant-baseline="middle">50.00 Hz</text>
<text class="ts" x="625" y="138" text-anchor="middle" dominant-baseline="middle">低字节先发</text>
</svg>
<figcaption>图 2：寄存器的值高字节在前，CRC 却是低字节在前，两种字节序同时出现在一帧里</figcaption>
</figure>

```go
// crc16 计算 Modbus RTU 的校验值：初值 0xFFFF，多项式 0xA001。
func crc16(data []byte) uint16 {
	crc := uint16(0xFFFF)
	for _, b := range data {
		crc ^= uint16(b)
		for range 8 {
			odd := crc&1 == 1
			crc >>= 1
			if odd {
				crc ^= 0xA001
			}
		}
	}
	return crc
}

func main() {
	fmt.Printf("%04X\n", crc16([]byte("123456789"))) // 公开的校验值是 4B37
	fmt.Printf("%04X\n", crc16([]byte{0x01, 0x03, 0x04, 0x09, 0x01, 0x13, 0x88}))
}
```

```output
4B37
39A5
```

手算第一个字节 `0x01`：先 `FFFF ^ 0001 = FFFE`，再做 8 次「右移一位，移出的是 1 就异或 A001」：

| 次数 | 移出的位 | 结果 | 次数 | 移出的位 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 1 | 0 | `7FFF` | 5 | 0 | `43FF` |
| 2 | 1 | `9FFE` | 6 | 1 | `81FE` |
| 3 | 0 | `4FFF` | 7 | 0 | `40FF` |
| 4 | 1 | `87FE` | 8 | 1 | `807E` |

7 个字节都做完得到 `39A5`，低字节先发，线上就是 `A5 39`，和报文结尾一致。完整的解析：

```go
func parse(line string) (volt, hz float64, err error) {
	f, err := hex.DecodeString(strings.ReplaceAll(line, " ", ""))
	if err != nil {
		return 0, 0, fmt.Errorf("不是十六进制：%w", err)
	}
	if len(f) != 9 || f[1] != 3 || f[2] != 4 {
		return 0, 0, fmt.Errorf("不是预期的帧，长度 %d", len(f))
	}
	want := binary.LittleEndian.Uint16(f[7:]) // CRC：低字节在前
	if got := crc16(f[:7]); got != want {
		return 0, 0, fmt.Errorf("CRC 不对：算出 %04X，收到 %04X", got, want)
	}
	volt = float64(binary.BigEndian.Uint16(f[3:])) / 10 // 寄存器：高字节在前
	hz = float64(binary.BigEndian.Uint16(f[5:])) / 100
	return volt, hz, nil
}

func main() {
	fmt.Println(parse("01 03 04 09 01 13 88 A5 39"))
	fmt.Println(parse("01 03 04 09 02 13 88 A5 39")) // 有一位传错了
	fmt.Println(parse("01 03 04 0"))
}
```

```output
230.5 50 <nil>
0 0 CRC 不对：算出 3955，收到 39A5
0 0 不是十六进制：encoding/hex: odd length hex string
```

顺序不能乱：**先查长度，再查 CRC，最后才取数**。`binary.BigEndian.Uint16` 在切片不足 2 字节时会 panic，长度检查就是防这个。在 Java 里这件事要用 `ByteBuffer`，还得小心 `byte` 有符号，写 `& 0xFF`；Go 的 `byte` 没有符号，不用操心。

## 深化：哪些转换其实不拷贝

「转换要拷贝」有例外。结果只是临时用一下时，编译器能证明没人会改它，就省掉这次分配。用 `testing.AllocsPerRun` 数一数：

```go
var keep string

func main() {
	key := bytes.Repeat([]byte("M"), 100)
	text := string(key)
	limits := map[string]int{text: 80}
	n := 0
	count := func(name string, f func()) {
		fmt.Println(name, testing.AllocsPerRun(100, f))
	}
	count("存进变量", func() { keep = string(key) })
	count("查 map", func() { n += limits[string(key)] })
	count("比较", func() {
		if string(key) == text {
			n++
		}
	})
	count("遍历 []byte(s)", func() {
		for _, b := range []byte(text) {
			n += int(b)
		}
	})
	count("取子串", func() { keep = text[:50] })
}
```

```output
存进变量 1
查 map 0
比较 0
遍历 []byte(s) 0
取子串 0
```

所以解析报文时，`m[string(b)]` 直接写就好，不用先转换再存成变量。另外，`Builder.String()` 也不拷贝，它直接把内部的字节当成字符串交出来。

子串不分配是因为共用内存，代价和[切片](#/core/slice)一样：从 1 MB 的文本里取 20 字节存进缓存，那 1 MB 就一直释放不了。这时用 `strings.Clone` 复制一份。Java 早期的 `substring` 也共用内存，后来改成了每次复制，Go 把选择留给你。

## 常见坑

- **`string(65)` 得到的是 `"A"`**：整数转字符串会当成码点，`go vet` 会提醒。要得到 `"65"`，用 `strconv.Itoa`。
- **用 `len` 校验「最多 20 个字」**：20 个汉字是 60 字节，会被误拒。用 `utf8.RuneCountInString`。
- **复制用过的 `strings.Builder`**：按值传给函数再写入会 panic。传指针 `*strings.Builder`。
- **把二进制数据当字符串打印**：日志里全是乱码。用 `%X` 或 `% X` 打印十六进制，用 `%q` 看清不可见字符。
- **CRC 或寄存器字节序写反**：值看着像随机数，程序却不报错。先拿一帧已知正确的报文写成测试，再接设备。

## 自测题

> [!QUESTION] `len("3相电")` 和它的 rune 数各是多少？
> 7 和 3。`3` 占 1 字节，两个汉字各 3 字节。

> [!QUESTION] `for i := range "表A"` 会得到哪些 `i`？
> 0 和 3。「表」占 0～2 三个字节，下一个字符 `A` 从下标 3 开始。

> [!QUESTION] 循环 1 万次 `s += x` 很慢，改成 Builder 为什么快几百倍？
> `+=` 每次都要新申请内存并抄一遍全部旧内容，总量随次数平方增长，实测分配了 325 MB。Builder 的缓冲区成倍扩容，只分配了 22 次，共 285 KB。

> [!QUESTION] 收到的两个字节是 `13 88`，用 `LittleEndian` 解出来是多少？对不对？
> 0x8813 = 34835，不对。Modbus 寄存器高字节在前，要用 `BigEndian`，得到 0x1388 = 5000，也就是 50.00 Hz。

> [!QUESTION] 短信内容限制 70 个字，用 `msg[:70]` 截断有什么问题？
> 截的是 70 字节，大约只有 23 个汉字，而且 70 不是 3 的倍数，纯中文时最后一个字会被切断成乱码。应该用 `[]rune(msg)[:70]`，并先判断长度够不够。
