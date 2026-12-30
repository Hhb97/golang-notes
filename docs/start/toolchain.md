---
level: 基础
tags: [go mod, go build, go.sum, 交叉编译]
summary: 用自带的 go 命令完成建模块、加依赖、格式化、检查、测试与交叉编译，并看懂 go.mod 和版本选择规则。
---

# 工具链：go 命令、模块与版本

> [!ABSTRACT] 一句话版本
> - 一个 `go` 命令管完编译、测试、依赖、格式化，不需要 Maven 和额外插件。
> - `go.mod` 写「我最低要哪个版本」，最终版本取**所有要求里最高的那个**，不会自动用最新版。
> - 交叉编译只要设两个环境变量：`GOOS=linux GOARCH=arm64 go build`。

## 一、日常就用这几条命令

| 命令 | 做什么 | 对应 Java 里的 |
| --- | --- | --- |
| `go mod init 模块名` | 新建模块，生成 `go.mod` | 新建 `pom.xml` |
| `go run .` | 编译到临时目录并运行 | `mvn exec:java` |
| `go build` | 编译出可执行文件 | `mvn package` |
| `go test ./...` | 跑当前模块所有包的测试 | `mvn test` |
| `go vet ./...` | 静态检查，找可疑写法 | SpotBugs |
| `gofmt -w .` | 统一格式，**没有可配置项** | Spotless |
| `go get 模块@版本` | 加依赖或改版本 | 改 `pom.xml` |
| `go mod tidy` | 按代码里的 `import` 补齐或删掉依赖 | 没有直接对应 |
| `go doc 包.名字` | 在终端看文档 | 查 Javadoc |

`./...` 表示「当前目录和所有子目录的包」，后面会反复出现。

安装 Go 之后不用配 `GOPATH`。下载的依赖放在模块缓存里（`go env GOMODCACHE` 可以看到位置），所有项目共用，内容只读。

## 二、从零建一个模块

模块是一组一起发版的包，根目录有一个 `go.mod`；**一个目录就是一个包**。下面建一个最小的例子：

```go
// 文件：go.mod
module example.com/meter

go 1.25.0
```

```go
// 文件：main.go
package main

import (
	"fmt"

	"example.com/meter/billing"
)

func main() {
	fmt.Printf("应缴 %.2f 元\n", billing.Fee(320))
}
```

```go
// 文件：billing/billing.go
// Package billing 计算阶梯电费。
package billing

// Fee 按两档计费：240 度以内每度 0.5 元，超出部分 0.6 元。
func Fee(kwh float64) float64 {
	if kwh <= 240 {
		return kwh * 0.5
	}
	return 240*0.5 + (kwh-240)*0.6
}
```

```console
$ go run .
应缴 168.00 元
$ go list ./...
example.com/meter
example.com/meter/billing
$ go doc ./billing Fee
package billing // import "example.com/meter/billing"

func Fee(kwh float64) float64
    Fee 按两档计费：240 度以内每度 0.5 元，超出部分 0.6 元。
```

手算核对：240 × 0.5 + 80 × 0.6 = 120 + 48 = 168。

`import` 写的是「模块名 + 目录」，不是文件名，也不是包名。Go 没有类路径扫描，**代码里写了 `import` 才会编译进去**，没用到的 `import` 会直接编译失败。

<figure class="fig">
<svg viewBox="0 0 760 214" class="dg" role="img" aria-label="图 1：import 路径由 go.mod 里的模块名加上目录拼成，包里的名字首字母大写才能被外面用到">
<rect class="bg" x="20" y="20" width="330" height="176" rx="10"/>
<text class="tb" x="36" y="42" dominant-baseline="middle">meter/（模块根目录）</text>
<rect class="b1" x="36" y="60" width="298" height="30"/>
<text class="ts" x="185" y="75.5" text-anchor="middle" dominant-baseline="middle">go.mod：module example.com/meter</text>
<rect class="b" x="36" y="100" width="298" height="30"/>
<text class="ts" x="185" y="115.5" text-anchor="middle" dominant-baseline="middle">main.go：package main</text>
<rect class="b2" x="36" y="146" width="298" height="36"/>
<text class="ts" x="185" y="164.5" text-anchor="middle" dominant-baseline="middle">billing/billing.go：package billing</text>
<rect class="b1" x="420" y="40" width="320" height="44" rx="8"/>
<text class="tb" x="580" y="53" text-anchor="middle" dominant-baseline="middle">example.com/meter</text>
<text class="ts" x="580" y="73" text-anchor="middle" dominant-baseline="middle">模块名，写在 go.mod 第一行</text>
<text class="tb" x="580" y="104" text-anchor="middle" dominant-baseline="middle">+</text>
<rect class="b2" x="420" y="120" width="150" height="44" rx="8"/>
<text class="tb" x="495" y="133" text-anchor="middle" dominant-baseline="middle">/billing</text>
<text class="ts" x="495" y="153" text-anchor="middle" dominant-baseline="middle">目录</text>
<rect class="b3" x="590" y="120" width="150" height="44" rx="8"/>
<text class="tb" x="665" y="133" text-anchor="middle" dominant-baseline="middle">.Fee</text>
<text class="ts" x="665" y="153" text-anchor="middle" dominant-baseline="middle">大写开头 = 公开</text>
<line class="ld" x1="334" y1="164" x2="420" y2="142" marker-end="url(#arr)"/>
</svg>
<figcaption>图 1：import 路径由 go.mod 里的模块名加上目录拼成，包里的名字首字母大写才能被外面用到</figcaption>
</figure>

## 三、依赖版本怎么定

执行 `go get github.com/xx/yy@v1.4.0` 之后，`go.mod` 会多一行 `require`，`go.sum` 会记下内容的哈希。两个文件都要提交到 Git：前者决定版本，后者保证别人下载到的内容和你一样。

版本冲突时，Maven 按「路径最近的优先」选，容易选到旧的。Go 用的是**最小版本选择**：把所有直接和间接的要求收集起来，每个模块取其中最高的那个。

<figure class="fig">
<svg viewBox="0 0 760 220" class="dg" role="img" aria-label="图 2：三处要求分别是 1.2、1.4、1.3，最终用 1.4；仓库里已经有 1.9 也不会自动用">
<rect class="b1" x="20" y="86" width="130" height="48" rx="8"/>
<text class="tb" x="85" y="101" text-anchor="middle" dominant-baseline="middle">你的模块</text>
<text class="ts" x="85" y="121" text-anchor="middle" dominant-baseline="middle">go.mod</text>
<rect class="b" x="230" y="20" width="150" height="44" rx="8"/>
<text class="tb" x="305" y="42.5" text-anchor="middle" dominant-baseline="middle">依赖 A</text>
<rect class="b" x="230" y="88" width="150" height="44" rx="8"/>
<text class="tb" x="305" y="110.5" text-anchor="middle" dominant-baseline="middle">依赖 B</text>
<line class="l" x1="150" y1="98" x2="230" y2="44" marker-end="url(#arr)"/>
<line class="l" x1="150" y1="110" x2="230" y2="110" marker-end="url(#arr)"/>
<rect class="b3" x="480" y="20" width="240" height="36" rx="8"/>
<text class="tb" x="600" y="38.5" text-anchor="middle" dominant-baseline="middle">modbus v1.4.0</text>
<rect class="b" x="480" y="92" width="240" height="36" rx="8"/>
<text class="tb" x="600" y="110.5" text-anchor="middle" dominant-baseline="middle">modbus v1.3.0</text>
<rect class="b" x="480" y="164" width="240" height="36" rx="8"/>
<text class="tb" x="600" y="182.5" text-anchor="middle" dominant-baseline="middle">modbus v1.2.0</text>
<line class="l" x1="380" y1="42" x2="480" y2="38" marker-end="url(#arr)"/>
<line class="l" x1="380" y1="110" x2="480" y2="110" marker-end="url(#arr)"/>
<line class="l" x1="150" y1="124" x2="480" y2="182" marker-end="url(#arr)"/>
<text class="ts" x="392" y="24" dominant-baseline="middle">A 要求</text>
<text class="ts" x="392" y="98" dominant-baseline="middle">B 要求</text>
<text class="ts" x="240" y="176" dominant-baseline="middle">你自己要求</text>
<text class="ta" x="600" y="72" text-anchor="middle" dominant-baseline="middle">取最高：1.4.0</text>
</svg>
<figcaption>图 2：三处要求分别是 1.2、1.4、1.3，最终用 1.4；仓库里已经有 1.9 也不会自动用</figcaption>
</figure>

这条规则带来两个好处：同一份 `go.mod` 今天和半年后构建出来的版本一样；升级一定是你主动做的，不会某天突然变。想升级时：

```bash
go get -u ./...              # 直接和间接依赖都升到最新的次版本
go get example.com/x@v1.5.2  # 指定版本
go mod why -m example.com/x  # 为什么会依赖它
go tool govulncheck ./...    # 查已知漏洞（先用 go get -tool golang.org/x/vuln/cmd/govulncheck 加进来）
```

> [!IMPORTANT] 大版本不同，路径也不同
> v2 及以上的模块，导入路径要带上大版本号，例如 `github.com/xx/yy/v2`。对 Go 来说 v1 和 v2 是两个不同的模块，可以同时存在，所以不会出现「升级大版本把别人弄坏」的情况。

国内下载慢，可以换模块代理：`go env -w GOPROXY=https://goproxy.cn,direct`。公司内部的私有仓库要另外设 `GOPRIVATE=git.example.com/*`，否则会去公共代理和校验服务器查询，既查不到，也会把内部路径泄露出去。

## 四、检查工具帮你挡住什么

编译通过不代表写对了。`go vet` 能发现一批「合法但可疑」的写法，`go test` 时会自动跑其中一部分：

```go
// 文件：check/check.go
package check

import "fmt"

// Report 的占位符和参数类型对不上。
func Report(id string, kwh float64) string {
	return fmt.Sprintf("%s 用电 %d 度", id, kwh)
}
```

```console
$ go build ./check
$ go vet ./check
# example.com/meter/check
check/check.go:8:32: fmt.Sprintf format %d has arg kwh of wrong type float64
```

`go build` 一声不吭，`go vet` 指出了问题。真运行起来，输出会是 `%!d(float64=...)` 这样的乱码。

建议把下面三条放进 CI：

```bash
test -z "$(gofmt -l .)"      # 有没格式化的文件就失败
go vet ./...
go test -race ./...          # 顺便检测数据竞争
```

## 例子：给网关交叉编译

开发机是 Windows，要部署到 ARM 架构的 Linux 网关。Java 靠 JVM 跨平台，Go 靠编译时指定目标：

```console
$ GOOS=linux GOARCH=arm64 go build -o gateway-arm64 .
$ go version -m gateway-arm64
gateway-arm64: go1.25...
	path	example.com/meter
	mod	example.com/meter	(devel)
	build	-buildmode=exe
	build	-compiler=gc
	build	CGO_ENABLED=0
	build	GOARCH=arm64
	build	GOOS=linux
...
```

编译出来的文件里记着模块名、依赖版本和编译参数，线上出问题时可以拿它反查「这个文件到底是哪次构建的」。在 Git 仓库里编译，还会带上提交编号（`vcs.revision`）。

常用组合：

| 目标 | 设置 | 说明 |
| --- | --- | --- |
| 普通服务器、容器 | `GOOS=linux GOARCH=amd64` | |
| ARM 网关、树莓派 4 | `GOOS=linux GOARCH=arm64` | |
| 32 位 ARM 设备 | `GOOS=linux GOARCH=arm GOARM=7` | `GOARM` 按芯片选 5、6、7 |
| 完全静态链接 | 再加 `CGO_ENABLED=0` | 才能放进 `scratch` 空镜像 |

发布时再加两个参数：`-ldflags="-s -w"` 去掉符号表和调试信息，`-trimpath` 去掉你电脑上的目录。同一个最小的 HTTP 服务，在 Go 1.25.1、linux/amd64 目标下实测：

| 编译参数 | 文件大小 |
| --- | --- |
| 默认 | 7.7 MB |
| `-ldflags="-s -w" -trimpath` | 5.3 MB |

去掉这些信息不影响 panic 时打印函数名和行号，但调试器用不了。

## 深化：go 和 toolchain 两行是什么意思

`go.mod` 里的 `go 1.25.0` 不是注释，它有两个作用：

1. **最低版本**：比它旧的 Go 拒绝编译这个模块。
2. **语言特性开关**：比如 1.22 起 `for` 每次循环用新变量，只对 `go.mod` 写了 1.22 以上的模块生效。老项目换了新编译器，行为不会悄悄变。

如果本机的 Go 比要求的旧，默认会**自动下载**合适的工具链来编译。这个行为由 `GOTOOLCHAIN` 控制：

```bash
go env GOTOOLCHAIN             # 默认 auto，允许自动下载
go env -w GOTOOLCHAIN=local    # 只用本机装的，版本不够就报错
```

封闭网络的构建机上建议设成 `local`，否则报的是「下载失败」，容易查错方向。

从 1.26 起，`go mod init` 默认写的版本会比当前工具链低一个大版本，目的是让新模块也能被还在维护的上一版 Go 使用。想用最新特性时，执行 `go get go@1.27.0` 主动调高。

## 常见坑

- **目录名和包名不一致**：合法，但 `import` 写的是目录，用的是包名，读代码的人会很困惑。保持一致。
- **两个包互相 `import`**：编译直接报 `import cycle not allowed`。把公共部分抽成第三个包，或者在使用方定义接口。
- **手改 `go.sum` 解决冲突**：不用改，删掉冲突的行再跑 `go mod tidy`。
- **`replace` 指到本地目录后忘了删**：你这里能编译，别人和 CI 都编译不过。临时联调用 `go work` 更合适，`go.work` 不提交。
- **`go install` 之后找不到命令**：可执行文件装在 `$(go env GOPATH)/bin`，要把它加到 `PATH`。

## 自测题

> [!QUESTION] 你的模块要求 `lib v1.2.0`，依赖 A 要求 `lib v1.5.0`，`lib` 最新是 v1.8.0，最终用哪个？
> v1.5.0。最小版本选择取所有要求里最高的那个，不会自动用没人要求的 v1.8.0。

> [!QUESTION] `go.sum` 能不能不提交？
> 不能。它记录每个依赖内容的哈希，缺了它，别人构建时没法确认下载到的内容和你用的是同一份；CI 默认也不允许自动修改，会直接报缺少条目。

> [!QUESTION] `go build` 通过了，为什么还要跑 `go vet`？
> 编译器只管语法和类型。`Sprintf` 的占位符写错、锁被拷贝、结构体标签拼错，在类型上都是合法的，要靠 `go vet` 发现。

> [!QUESTION] 编译好的程序放进 `scratch` 镜像，启动报「no such file or directory」，文件明明在，为什么？
> 多半是动态链接了 C 库，缺的是加载器而不是程序本身。用 `CGO_ENABLED=0` 重新编译成纯静态文件。访问 HTTPS 还需要另外拷入 CA 证书。

> [!QUESTION] 本机是 Go 1.25，项目 `go.mod` 写了 `go 1.27.0`，执行 `go build` 会怎样？
> 默认 `GOTOOLCHAIN=auto`，会自动下载 1.27.0 的工具链来编译。如果设成了 `local` 或者不能联网，就会报版本不够的错误。
