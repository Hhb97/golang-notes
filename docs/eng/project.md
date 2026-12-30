---
level: 进阶
tags: [项目结构, internal, 依赖注入, 循环依赖, ldflags]
summary: 从一个文件长到多个包的过程：怎么分包、怎么拆循环依赖、怎么在 main 里手动组装，以及配置、版本号和镜像。
---

# 项目结构、依赖注入与构建

> [!ABSTRACT] 一句话版本
> - 先写一个文件，**有了明确理由再拆包**；按业务分包，不按 controller / service / dao 分层。
> - 依赖通过构造函数传，全部在 `main` 里组装，不需要容器。
> - `internal/` 由编译器把关；版本号、静态文件、平台差异都在编译时放进可执行文件。

## 一、从一个文件开始

一个几百行的采集工具，`go.mod` 加 `main.go` 就够了。文件长了先拆**文件**：同一个目录下的文件属于同一个包，互相直接用，不用 `import`。拆**包**会多出公开名字和导入关系，出现下面的情况再拆：

| 信号 | 怎么拆 |
| --- | --- |
| 一块逻辑能用一个名词说清，比如「计费」 | 独立成包 `billing` |
| 想隐藏细节，不让别处碰某个字段 | 独立成包，只公开几个函数 |
| 第二个可执行程序要用同一段代码 | `main` 放进 `cmd/`，公共部分成包 |
| 只是文件太长 | **不拆包**，拆文件 |

包名是调用处的前缀，所以写 `billing.New`，不写 `billing.NewBillingService`。`util`、`common`、`model` 这类名字说明不了内容，最后什么都往里塞。

## 二、cmd/ 和 internal/

中等规模的服务，两个目录就够用：

<figure class="fig">
<svg viewBox="0 0 760 236" class="dg" role="img" aria-label="图 1：internal 的上一级目录是 meter/，所以 meter/ 里的代码都能导入它，别的模块不行">
<rect class="bg" x="20" y="16" width="440" height="204" rx="10"/>
<text class="tb" x="36" y="36" dominant-baseline="middle">meter/（模块 example.com/meter）</text>
<rect class="b1" x="36" y="56" width="190" height="40"/>
<text class="ts" x="131" y="76.5" text-anchor="middle" dominant-baseline="middle">cmd/meterd/main.go</text>
<text class="ts" x="36" y="112" dominant-baseline="middle">每个可执行程序一个目录</text>
<rect class="bg" x="256" y="50" width="188" height="154" rx="10"/>
<text class="ts" x="270" y="66" dominant-baseline="middle">internal/</text>
<rect class="b2" x="270" y="80" width="160" height="34"/>
<text class="ts" x="350" y="97.5" text-anchor="middle" dominant-baseline="middle">billing/</text>
<rect class="b2" x="270" y="122" width="160" height="34"/>
<text class="ts" x="350" y="139.5" text-anchor="middle" dominant-baseline="middle">reading/</text>
<rect class="b2" x="270" y="164" width="160" height="34"/>
<text class="ts" x="350" y="181.5" text-anchor="middle" dominant-baseline="middle">config/</text>
<line class="l" x1="226" y1="76" x2="268" y2="94" marker-end="url(#arr)"/>
<text class="ts" x="36" y="140" dominant-baseline="middle">meter/ 里的代码：可以导入</text>
<rect class="b4" x="540" y="80" width="200" height="46" rx="8"/>
<text class="tb" x="640" y="94" text-anchor="middle" dominant-baseline="middle">example.com/other</text>
<text class="ts" x="640" y="114" text-anchor="middle" dominant-baseline="middle">别的模块</text>
<line class="ld" x1="540" y1="103" x2="432" y2="100" marker-end="url(#arr)"/>
<text class="ta" x="640" y="148" text-anchor="middle" dominant-baseline="middle">编译错误</text>
</svg>
<figcaption>图 1：internal 的上一级目录是 meter/，所以 meter/ 里的代码都能导入它，别的模块不行</figcaption>
</figure>

`cmd/` 只是习惯，`internal/` 是**编译器执行的规则**：路径里有 `internal` 的包，只有以 `internal` 上一级目录为根的代码才能导入。先建模块和一个计费包：

```go
// 文件：go.mod
module example.com/meter

go 1.25.0
```

```go
// 文件：internal/billing/billing.go
package billing

import "fmt"

// Usage 是计费需要的能力，由使用方定义，只有一个方法。
type Usage interface {
	Usage(id string) (float64, error)
}

type Service struct {
	usage Usage
	price float64
}

func New(u Usage, price float64) *Service { return &Service{usage: u, price: price} }

func (s *Service) Fee(id string) (float64, error) {
	kwh, err := s.usage.Usage(id)
	if err != nil {
		return 0, fmt.Errorf("计费 %s：%w", id, err)
	}
	return kwh * s.price, nil
}
```

再建一个外部模块，试着导入它：

```go
// 文件：other/go.mod
module example.com/other

go 1.25.0

require example.com/meter v0.0.0

replace example.com/meter => ../
```

```go
// 文件：other/main.go
package main

import "example.com/meter/internal/billing"

func main() { _ = billing.New(nil, 0.5) }
```

```console
$ go -C other build .
package example.com/other
	main.go:4:8: use of internal package example.com/meter/internal/billing not allowed
```

默认把包都放进 `internal/`。公开的包有人依赖后，改名就是破坏兼容；真有人要用再挪出来。

## 三、按业务分包，循环依赖怎么拆

照搬 `controller/`、`service/`、`dao/`，改一条计费规则要动三个包，互相调用的名字还都得公开。按业务分包时，`billing` 自己带着规则和存储，改动集中，内部细节可以小写。

另一个区别是 Go **禁止包之间循环导入**，Java 编译器不管这事。假设计费要查读数，读数展示时又想顺便算电费：

```go
// 文件：cyc/billing/billing.go
package billing

import "example.com/meter/cyc/reading"

func Fee(id string) float64 { return reading.Usage(id) * 0.5 }
```

```go
// 文件：cyc/reading/reading.go
package reading

import "example.com/meter/cyc/billing"

func Usage(id string) float64 { return 320 }

func Show(id string) { println(id, billing.Fee(id)) }
```

```console
$ go build ./cyc/billing
package example.com/meter/cyc/billing
	imports example.com/meter/cyc/reading from billing.go
	imports example.com/meter/cyc/billing from reading.go: import cycle not allowed
```

三种拆法，按顺序考虑：

1. **合并**：两个包总是一起改，本来就该是一个包。
2. **上移**：`Show` 同时需要读数和电费，把它挪到更上层，由上层分别调用两边。
3. **使用方定义接口**：`billing` 只声明「我要一个能查用量的东西」，不导入 `reading`，具体实现由 `main` 传进来。上面 `internal/billing` 里的 `Usage` 接口就是这么来的。

<figure class="fig">
<svg viewBox="0 0 760 196" class="dg" role="img" aria-label="图 2：左边互相导入，编译不过；右边两个包互不认识，只有 main 同时导入它们">
<text class="tb" x="20" y="24" dominant-baseline="middle">循环</text>
<rect class="b4" x="20" y="80" width="130" height="44" rx="8"/>
<text class="tb" x="85" y="102.5" text-anchor="middle" dominant-baseline="middle">billing</text>
<rect class="b4" x="220" y="80" width="130" height="44" rx="8"/>
<text class="tb" x="285" y="102.5" text-anchor="middle" dominant-baseline="middle">reading</text>
<line class="l" x1="150" y1="94" x2="220" y2="94" marker-end="url(#arr)"/>
<line class="l" x1="220" y1="112" x2="150" y2="112" marker-end="url(#arr)"/>
<text class="ts" x="185" y="76" text-anchor="middle" dominant-baseline="middle">Usage</text>
<text class="ts" x="185" y="132" text-anchor="middle" dominant-baseline="middle">Fee</text>
<text class="tb" x="420" y="24" dominant-baseline="middle">拆开后</text>
<rect class="b1" x="510" y="20" width="140" height="44" rx="8"/>
<text class="tb" x="580" y="42.5" text-anchor="middle" dominant-baseline="middle">cmd/meterd</text>
<rect class="b2" x="420" y="130" width="150" height="46" rx="8"/>
<text class="tb" x="495" y="144" text-anchor="middle" dominant-baseline="middle">billing</text>
<text class="ts" x="495" y="164" text-anchor="middle" dominant-baseline="middle">定义 Usage 接口</text>
<rect class="b2" x="600" y="130" width="140" height="46" rx="8"/>
<text class="tb" x="670" y="144" text-anchor="middle" dominant-baseline="middle">reading</text>
<text class="ts" x="670" y="164" text-anchor="middle" dominant-baseline="middle">实现 Usage 方法</text>
<line class="l" x1="550" y1="64" x2="505" y2="130" marker-end="url(#arr)"/>
<line class="l" x1="610" y1="64" x2="660" y2="130" marker-end="url(#arr)"/>
</svg>
<figcaption>图 2：左边互相导入，编译不过；右边两个包互不认识，只有 main 同时导入它们</figcaption>
</figure>

`reading` 不需要写「实现了某接口」，方法对得上就行，原因见[接口](#/core/interface)。

## 四、手动注入：在 main 里组装

```go
// 文件：internal/reading/reading.go
package reading

import "fmt"

type Store struct{ kwh map[string]float64 }

func NewStore(kwh map[string]float64) *Store { return &Store{kwh: kwh} }

func (s *Store) Usage(id string) (float64, error) {
	v, ok := s.kwh[id]
	if !ok {
		return 0, fmt.Errorf("没有电表 %s", id)
	}
	return v, nil
}
```

```go
// 文件：cmd/meterd/main.go
package main

import (
	"fmt"
	"io"
	"os"

	"example.com/meter/internal/billing"
	"example.com/meter/internal/config"
	"example.com/meter/internal/reading"
)

var version = "dev" // 编译时用 -ldflags 覆盖

func main() {
	if err := run(os.Args[1:], os.Getenv, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "启动失败：", err)
		os.Exit(1)
	}
}

func run(args []string, getenv func(string) string, out io.Writer) error {
	cfg, err := config.Load(args, getenv)
	if err != nil {
		return err
	}
	store := reading.NewStore(map[string]float64{"M1": 320})
	bill := billing.New(store, cfg.Price) // 依赖从参数进来，这就是注入
	fee, err := bill.Fee("M1")
	if err != nil {
		return err
	}
	fmt.Fprintf(out, "%s %s 单价 %.2f，M1 应缴 %.2f 元\n", version, mode, cfg.Price, fee)
	return nil
}
```

`main` 只负责退出码，真正的逻辑在 `run` 里。`os.Exit` 不会执行 `defer`，所以关闭数据库这类 `defer` 要写在 `run` 里；测试也可以直接调用 `run`，传假的环境变量。

| 点 | Spring 容器 | 在 main 里组装 |
| --- | --- | --- |
| 少了一个依赖 | 启动时报错 | **编译不过** |
| 谁依赖谁 | 看注解，靠 IDE 找 | 从上往下读 `run` |
| 换实现 | `@Profile`、`@Primary` | 传另一个参数 |
| 单例 | 默认就是 | 只 `New` 一次就是 |
| 事务、切面 | 代理自动加 | 自己写包装函数 |

组装代码一屏放不下时，按模块拆成几个 `newXxx` 函数。有上百个组件、又频繁增减时，才值得考虑代码生成类的注入工具。

## 五、配置：默认值、环境变量、参数

标准库够用。优先级从低到高是默认值、环境变量、命令行参数，**读完立刻校验，不合法就不启动**：

```go
// 文件：internal/config/config.go
package config

import (
	"cmp"
	"errors"
	"flag"
	"fmt"
	"strconv"
)

type Config struct{ Price float64 }

func Load(args []string, getenv func(string) string) (Config, error) {
	price, perr := strconv.ParseFloat(cmp.Or(getenv("METER_PRICE"), "0.5"), 64)

	var c Config
	fs := flag.NewFlagSet("meterd", flag.ContinueOnError)
	fs.Float64Var(&c.Price, "price", price, "每度单价（元）")
	if err := errors.Join(perr, fs.Parse(args)); err != nil {
		return Config{}, err
	}
	if c.Price <= 0 || c.Price > 10 {
		return Config{}, fmt.Errorf("单价 %v 不在 0～10 之间", c.Price)
	}
	return c, nil
}
```

`cmp.Or` 返回第一个非零值，正好表达「没设就用默认」。超时这类配置用 `fs.DurationVar`，直接认 `3s`、`500ms`。密码放环境变量或挂载的文件，不要做成命令行参数，否则 `ps` 能看到。

## 六、编译时能放进去的东西

**构建标签**决定一个文件参不参与编译。`_linux.go` 这样的文件名后缀自动生效，自定义标签写在文件开头：

```go
// 文件：cmd/meterd/mode.go
//go:build !sim

package main

const mode = "[真实串口]"
```

```go
// 文件：cmd/meterd/mode_sim.go
//go:build sim

package main

const mode = "[模拟设备]"
```

**版本号**用链接参数 `-X 包路径.变量=值` 写进去。两个一起试：

```console
$ go run -tags sim -ldflags "-X main.version=v1.4.2" ./cmd/meterd
v1.4.2 [模拟设备] 单价 0.50，M1 应缴 160.00 元
```

`-X` 只对没有初始值、或初始值是字符串常量的变量有效。变量名写错**不会报错**，只是没生效，CI 里最好跑一次核对。从 1.24 起，`go build` 会根据 Git 标签和提交自动填主模块版本，用 `debug.ReadBuildInfo()` 能读到，很多项目不再需要 `-X`。

**静态文件**用 `go:embed`，相当于把 `resources/` 打进 jar，但变量类型是普通的 `string`、`[]byte` 或 `embed.FS`：

```go
// 示意
//go:embed tariff.csv
var tariffCSV string // 编译时读入 tariff.csv 的内容，运行时不需要这个文件
```

路径相对于源文件所在目录，不能写 `..`；嵌入目录时，默认跳过 `.` 和 `_` 开头的文件，需要的话写 `all:目录名`。

最后是镜像。第一阶段编译，第二阶段只留可执行文件和 CA 证书：

```text
FROM golang:1.27 AS build
WORKDIR /src
# 先只拷依赖清单，依赖没变时这一层直接用缓存
COPY go.mod go.sum ./
RUN go mod download
COPY . .
ARG VERSION=dev
RUN CGO_ENABLED=0 go build -trimpath -tags timetzdata \
    -ldflags="-s -w -X main.version=$VERSION" -o /meterd ./cmd/meterd

FROM scratch
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=build /meterd /meterd
USER 65532:65532
ENTRYPOINT ["/meterd"]
```

`scratch` 是空镜像，没有时区数据，`-tags timetzdata` 会把它编译进去，体积增加约 450 KB。基础镜像要用还在维护的版本，它可以比 `go.mod` 里写的新。

## 例子：同一个程序，四种配置

M1 用电 320 度。先自己算每一行该输出什么，再看结果：

| 环境变量 `METER_PRICE` | 参数 `-price` | 生效的单价 | 应缴 |
| --- | --- | --- | --- |
| 没设 | 没传 | 0.5（默认值） | 320 × 0.5 = 160 |
| 0.55 | 没传 | 0.55 | 320 × 0.55 = 176 |
| 0.55 | 0.6 | 0.6（参数优先） | 320 × 0.6 = 192 |
| -1 | 没传 | 校验不通过 | 不启动 |

```console
$ go run ./cmd/meterd
dev [真实串口] 单价 0.50，M1 应缴 160.00 元
$ METER_PRICE=0.55 go run ./cmd/meterd
dev [真实串口] 单价 0.55，M1 应缴 176.00 元
$ METER_PRICE=0.55 go run ./cmd/meterd -price 0.6
dev [真实串口] 单价 0.60，M1 应缴 192.00 元
$ METER_PRICE=-1 go run ./cmd/meterd
启动失败： 单价 -1 不在 0～10 之间
exit status 1
```

参数能覆盖环境变量，是因为环境变量的值被当成了 `flag` 的默认值，没有写任何判断。

## 深化：init 为什么要少用

`init` 函数不用调用就会执行，看上去像 `static` 代码块。区别在时机：Java 的类第一次用到才初始化，Go 在 `main` 之前**把所有导入的包全部初始化完**。

```go
package main

import "fmt"

var total = base * 2 // 依赖 base，所以后算，和书写顺序无关

var base = load()

func load() int {
	fmt.Println("1. 包级变量")
	return 21
}

func init() { fmt.Println("2. init，total =", total) }

func main() { fmt.Println("3. main") }
```

```output
1. 包级变量
2. init，total = 42
3. main
```

多个包时，被导入的包先走完「包级变量 → `init`」，再轮到导入它的包，`main` 函数最后执行。互不依赖的包按导入路径排序，一个包里有多个文件时，`go` 命令按文件名顺序交给编译器。顺序是确定的，但靠它写逻辑，改个文件名就可能出问题。

在 `init` 里连数据库、读配置，麻烦有三个：没法返回错误，只能 panic；没法传参，测试换不了假对象；谁导入这个包谁就要连库。改成 `New(...) (*T, error)`，由 `main` 决定什么时候调。

适合放进 `init` 的，是不会失败、不依赖外部环境的登记，比如数据库驱动把自己注册到 `database/sql`。

## 常见坑

- **先建一堆空目录**：照模板抄来 `pkg/`、`api/`、`build/`，里面各一个文件。用到了再建。
- **接口和实现放一起**：`billing` 里定义 `Service` 接口再写 `serviceImpl`，调用方没得到任何好处。返回具体类型，接口留给使用方。
- **用包级变量当单例**：`var DB *sql.DB` 谁都能改，测试没法并行。放进结构体字段，从构造函数传。
- **`-X` 的包路径写错**：`main` 包固定写 `main.version`；其他包要写完整路径，如 `example.com/meter/internal/build.Version`。
- **构建标签写错位置**：`//go:build` 必须在 `package` 之前，`//` 后面不能有空格，否则只是普通注释，文件照样参与编译。

## 自测题

> [!QUESTION] `a/internal/x` 能被 `a/b/c` 导入吗？能被 `a2/d` 导入吗？
> 前者能，后者不能。规则看 `internal` 的上一级目录，这里是 `a/`，只有 `a/` 下面的代码可以导入。

> [!QUESTION] `order` 要调 `user` 查姓名，`user` 要调 `order` 查订单数，编译报循环导入，怎么改？
> 在 `order` 里定义只有一个方法的接口，例如 `type Names interface { Name(id string) string }`，不再导入 `user`，由 `main` 把 `user` 的实现传进去。如果订单数只在页面上展示，也可以挪到更上层分别调用两边。

> [!QUESTION] 为什么把逻辑写在 `run() error` 里，而不是直接写在 `main` 里？
> `os.Exit` 和 `log.Fatal` 会跳过所有 `defer`，写在 `run` 里能保证先释放资源再退出；同时测试可以直接调用 `run`，传入参数和假的环境变量。

> [!QUESTION] 执行 `go build -ldflags "-X main.Version=v2"`，程序打印的还是 `dev`，可能是什么原因？
> 变量名对不上（代码里是小写的 `version`），链接器不会提醒；或者变量的初始值来自函数调用，不是字符串常量，`-X` 对它无效。

> [!QUESTION] 环境变量设了 0.55，命令行传了 `-price 0.6`，例子里最终用哪个？为什么？
> 用 0.6。环境变量的值作为 `flag` 的默认值传入，命令行给了值就会覆盖默认值。
