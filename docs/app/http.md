---
level: 进阶
tags: [net/http, 路由, 中间件, 超时, 优雅退出]
summary: 只用标准库写一个能上线的 HTTP 服务：路由、JSON 校验、中间件、超时、优雅退出，以及客户端连接复用。
---

# HTTP 服务：路由、中间件与优雅退出

> [!ABSTRACT] 一句话版本
> - `net/http` 自带生产可用的服务器，核心只有一个接口 `Handler`；1.22 起路由支持方法和路径参数。
> - 服务端的几个超时**默认都是不限**，上线前必须自己设；退出用 `Shutdown`，等在途请求做完。
> - 客户端也没有默认超时；响应体要**读完并关闭**，连接才能复用。

## 一、Handler 与路由

Java 要有 Tomcat、Servlet、`DispatcherServlet` 才能收一个请求。Go 的标准库带了服务器，你只要实现 `Handler` 接口的一个方法：`ServeHTTP(w http.ResponseWriter, r *http.Request)`。普通函数用 `http.HandlerFunc` 转一下就满足它。

服务器为**每个连接开一个 goroutine**，处理函数里直接写阻塞代码就行，不用配线程池。路由用 `ServeMux`。下面的 `call` 借助 `httptest` 直接调用处理器，不占端口：

```go
func call(h http.Handler, method, target, body string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, target, strings.NewReader(body))
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	return w
}

func show(name string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, name, " id=", r.PathValue("id"), " rest=", r.PathValue("rest"))
	}
}

func main() {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /meters/{id}", show("单个"))
	mux.HandleFunc("GET /meters/latest", show("最新"))
	mux.HandleFunc("GET /files/{rest...}", show("文件"))
	mux.HandleFunc("GET /{$}", show("首页"))

	for _, req := range []string{"GET /meters/M1", "GET /meters/latest",
		"GET /files/2025/06.csv", "GET /", "GET /nope", "POST /meters/M1"} {
		method, path, _ := strings.Cut(req, " ")
		w := call(mux, method, path, "")
		fmt.Println(req, "→", w.Code, strings.TrimSpace(w.Body.String()))
	}
}
```

```output
GET /meters/M1 → 200 单个 id=M1 rest=
GET /meters/latest → 200 最新 id= rest=
GET /files/2025/06.csv → 200 文件 id= rest=2025/06.csv
GET / → 200 首页 id= rest=
GET /nope → 404 404 page not found
POST /meters/M1 → 405 Method Not Allowed
```

- `{id}` 匹配一段，`{rest...}` 匹配剩下的全部，`{$}` 表示到此为止。不写 `{$}` 的话，`/` 会兜住所有没匹配上的路径。
- 路径对、方法不对时自动返回 405 和 `Allow` 头；注册 `GET` 会顺带支持 `HEAD`。
- **更具体的优先**，和注册顺序无关，所以 `/meters/latest` 胜过 `/meters/{id}`。分不出谁更具体就是冲突，注册时直接 panic：

```go
// 运行时出错
mux := http.NewServeMux()
mux.HandleFunc("GET /meters/{id}", show("单个"))
mux.HandleFunc("GET /{kind}/latest", show("某类最新")) // /meters/latest 两边都匹配
```

```output
panic: pattern "GET /{kind}/latest" (registered at ...) conflicts with pattern "GET /meters/{id}" (registered at ...):
...
```

启动就崩，比上线后走错分支好查。

## 二、读 JSON 请求，统一错误响应

直接 `Decode` 请求体有三个漏洞：多大都收、字段拼错了没反应、不合理的值照单全收。把检查和错误响应集中写一次，处理函数只管返回 `error`：

```go
type apiError struct {
	Code int    `json:"code"`
	Msg  string `json:"msg"`
}

func (e *apiError) Error() string { return e.Msg }

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code) // 之后再改响应头和状态码都无效
	json.NewEncoder(w).Encode(v)
}
```

```go
// handle 相当于 @ControllerAdvice：错误都在这里变成响应。
func handle(f func(http.ResponseWriter, *http.Request) error) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		err := f(w, r)
		var ae *apiError
		if errors.As(err, &ae) {
			writeJSON(w, ae.Code, ae)
		} else if err != nil { // 细节只进日志，不给调用方看
			writeJSON(w, 500, apiError{500, "内部错误"})
		}
	}
}

func decode(w http.ResponseWriter, r *http.Request, dst any) error {
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 64)) // 真实服务按业务定，如 1 MB
	dec.DisallowUnknownFields()
	err := dec.Decode(dst)
	var big *http.MaxBytesError
	if errors.As(err, &big) {
		return &apiError{413, fmt.Sprintf("请求体超过 %d 字节", big.Limit)}
	} else if err != nil {
		return &apiError{400, err.Error()}
	}
	return nil
}
```

```go
type Reading struct {
	Voltage float64 `json:"voltage"`
	Kwh     float64 `json:"kwh"`
}

func save(w http.ResponseWriter, r *http.Request) error {
	var in Reading
	if err := decode(w, r, &in); err != nil {
		return err
	}
	switch { // 校验就是普通的 if，没有注解
	case in.Kwh < 0:
		return &apiError{422, "kwh 不能为负"}
	case in.Kwh > 99999:
		return errors.New("写库失败：连接 db-1 超时")
	}
	writeJSON(w, 201, in)
	return nil
}

func main() {
	for _, body := range []string{
		`{"voltage":230.1,"kwh":320}`,
		`{"voltage":230.1,"kwhh":320}`,
		`{"voltage":230.1,"kwh":-5}`,
		`{"voltage":230.1,"kwh":100000}`,
		`{"voltage":230.1,"kwh":320` + strings.Repeat(" ", 100) + `}`,
	} {
		w := call(handle(save), "POST", "/meters/M1/readings", body)
		fmt.Print(w.Code, " ", w.Body.String())
	}
}
```

```output
201 {"voltage":230.1,"kwh":320}
400 {"code":400,"msg":"json: unknown field \"kwhh\""}
422 {"code":422,"msg":"kwh 不能为负"}
500 {"code":500,"msg":"内部错误"}
413 {"code":413,"msg":"请求体超过 64 字节"}
```

字段拼成 `kwhh`，不加 `DisallowUnknownFields` 就会当成 0 度存进去。第四行的数据库错误没有泄露给调用方。JSON 标签的细节见[标准库精选](#/eng/stdlib)。

## 三、中间件：包一层函数

日志、鉴权、捕获 panic，Java 用 `Filter` 或拦截器。Go 里就是一个「收下 `Handler`，返回新 `Handler`」的函数：

```go
type Middleware func(http.Handler) http.Handler

func logged(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Println("日志：进", r.URL.Path)
		next.ServeHTTP(w, r)
		fmt.Println("日志：出") // 真实代码在这里用 slog 记耗时
	})
}

func recovered(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		defer func() {
			if v := recover(); v != nil {
				fmt.Println("恢复：", v)
				writeJSON(w, 500, apiError{500, "内部错误"})
			}
		}()
		next.ServeHTTP(w, r)
	})
}

func auth(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") == "" {
			writeJSON(w, 401, apiError{401, "未登录"})
			return // 不调用 next，请求到此为止
		}
		next.ServeHTTP(w, r)
	})
}
```

```go
// chain 让写在前面的包在最外层。
func chain(h http.Handler, ms ...Middleware) http.Handler {
	for _, m := range slices.Backward(ms) {
		h = m(h)
	}
	return h
}

func main() {
	var broken map[string]int
	h := chain(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Println("业务")
		if r.URL.Path == "/panic" {
			broken["M1"] = 1 // 往 nil map 里写会 panic
		}
	}), logged, recovered, auth)

	for _, path := range []string{"/ok", "/panic", "/anonymous"} {
		r, w := httptest.NewRequest("GET", path, nil), httptest.NewRecorder()
		if path != "/anonymous" {
			r.Header.Set("Authorization", "demo")
		}
		h.ServeHTTP(w, r)
		fmt.Println("状态码", w.Code)
	}
}
```

```output
日志：进 /ok
业务
日志：出
状态码 200
日志：进 /panic
业务
恢复： assignment to entry in nil map
日志：出
状态码 500
日志：进 /anonymous
日志：出
状态码 401
```

<figure class="fig">
<svg viewBox="0 0 760 232" class="dg" role="img" aria-label="图 1：logged 在最外层，所以 panic 被 recovered 变成 500 之后，它仍然能记到这次请求">
<rect class="bg" x="20" y="16" width="720" height="200" rx="10"/>
<text class="tb" x="36" y="36" dominant-baseline="middle">logged</text>
<rect class="bg" x="130" y="46" width="600" height="156" rx="10"/>
<text class="tb" x="146" y="66" dominant-baseline="middle">recovered</text>
<rect class="bg" x="270" y="76" width="450" height="112" rx="10"/>
<text class="tb" x="286" y="96" dominant-baseline="middle">auth</text>
<rect class="b2" x="470" y="100" width="200" height="66" rx="8"/>
<text class="tb" x="570" y="124" text-anchor="middle" dominant-baseline="middle">业务处理函数</text>
<text class="ts" x="570" y="144" text-anchor="middle" dominant-baseline="middle">/panic 在这里出错</text>
<line class="l" x1="40" y1="124" x2="470" y2="124" marker-end="url(#arr)"/>
<text class="ts" x="146" y="112" dominant-baseline="middle">进</text>
<text class="ts" x="36" y="112" dominant-baseline="middle">进</text>
<text class="ts" x="286" y="112" dominant-baseline="middle">有 Authorization 才往里走</text>
<line class="la" x1="470" y1="152" x2="200" y2="152" marker-end="url(#arr-a)"/>
<text class="ta" x="146" y="172" dominant-baseline="middle">接住 panic，写 500</text>
<line class="l" x1="200" y1="152" x2="130" y2="152"/>
<line class="l" x1="130" y1="152" x2="40" y2="152" marker-end="url(#arr)"/>
<text class="ts" x="36" y="172" dominant-baseline="middle">出</text>
</svg>
<figcaption>图 1：logged 在最外层，所以 panic 被 recovered 变成 500 之后，它仍然能记到这次请求</figcaption>
</figure>

> [!WARNING] 只能接住同一个 goroutine 里的 panic
> 处理函数里自己 `go func()` 开的 goroutine 如果 panic，中间件接不住，**整个进程都会退出**。原因见[错误处理](#/core/error)。

用 Cookie 登录的页面要防跨站请求伪造，1.25 起标准库自带：`http.NewCrossOriginProtection().Handler(mux)`，它按浏览器带的来源信息拒绝跨站写请求，不用在页面里埋令牌。

## 四、服务端超时必须自己设

`http.ListenAndServe(addr, mux)` 写起来最短，但所有超时都是 0，也就是不限。对方每隔几秒发一个字节，就能一直占住一个 goroutine 和一个文件句柄。要用 `http.Server`：

```go
// 示意
srv := &http.Server{
	Addr:              ":8080",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,
	ReadTimeout:       15 * time.Second,
	WriteTimeout:      30 * time.Second,
	IdleTimeout:       60 * time.Second,
}
```

<figure class="fig">
<svg viewBox="0 0 760 236" class="dg" role="img" aria-label="图 2：同一条连接上的一次请求，四个超时各管一段；处理函数的耗时算在 WriteTimeout 里">
<text class="tb" x="20" y="24" dominant-baseline="middle">连接上发生的事</text>
<rect class="b1" x="20" y="40" width="140" height="36"/>
<text class="ts" x="90" y="58.5" text-anchor="middle" dominant-baseline="middle">读请求头</text>
<rect class="b1" x="160" y="40" width="100" height="36"/>
<text class="ts" x="210" y="58.5" text-anchor="middle" dominant-baseline="middle">读请求体</text>
<rect class="b2" x="260" y="40" width="170" height="36"/>
<text class="ts" x="345" y="58.5" text-anchor="middle" dominant-baseline="middle">处理函数计算</text>
<rect class="b2" x="430" y="40" width="110" height="36"/>
<text class="ts" x="485" y="58.5" text-anchor="middle" dominant-baseline="middle">写响应</text>
<rect class="b" x="540" y="40" width="200" height="36"/>
<text class="ts" x="640" y="58.5" text-anchor="middle" dominant-baseline="middle">空闲，等下一个请求</text>
<line class="l" x1="20" y1="86" x2="20" y2="220"/>
<line class="l" x1="160" y1="86" x2="160" y2="220"/>
<line class="l" x1="260" y1="86" x2="260" y2="130"/>
<line class="l" x1="540" y1="86" x2="540" y2="220"/>
<line class="l" x1="740" y1="86" x2="740" y2="220"/>
<rect class="b3" x="20" y="96" width="140" height="26"/>
<text class="ts" x="90" y="109.5" text-anchor="middle" dominant-baseline="middle">ReadHeaderTimeout 5 s</text>
<rect class="b3" x="20" y="130" width="240" height="26"/>
<text class="ts" x="140" y="143.5" text-anchor="middle" dominant-baseline="middle">ReadTimeout 15 s</text>
<rect class="b3" x="160" y="164" width="380" height="26"/>
<text class="ts" x="350" y="177.5" text-anchor="middle" dominant-baseline="middle">WriteTimeout 30 s</text>
<rect class="b3" x="540" y="198" width="200" height="26"/>
<text class="ts" x="640" y="211.5" text-anchor="middle" dominant-baseline="middle">IdleTimeout 60 s</text>
</svg>
<figcaption>图 2：同一条连接上的一次请求，四个超时各管一段；处理函数的耗时算在 WriteTimeout 里</figcaption>
</figure>

- `ReadHeaderTimeout` 防慢速攻击，**至少要设这一个**。
- `WriteTimeout` 从读完请求头算起。到点后写响应会失败，但**处理函数不会被打断**，它还在跑。要让查询一起停，得在处理函数里用 `context.WithTimeout(r.Context(), …)` 往下传，见 [context](#/conc/context)。
- 下载大文件、流式推送的接口不适合全局 `WriteTimeout`，用 `http.NewResponseController(w).SetWriteDeadline` 单独放宽。

## 五、优雅退出

发布新版本时进程会收到 `SIGTERM`，直接退出的话，正在处理的请求就断了。`Shutdown` 先关闭监听和空闲连接，再等在途请求做完：

```go
func run(ctx context.Context, ln net.Listener, h http.Handler) error {
	srv := &http.Server{Handler: h, ReadHeaderTimeout: 5 * time.Second}
	failed := make(chan error, 1)
	go func() { failed <- srv.Serve(ln) }()
	select {
	case err := <-failed: // 启动就失败，不用等信号
		return err
	case <-ctx.Done():
	}
	// ctx 已经取消，等待时间要用新的 context 计
	wait, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	return srv.Shutdown(wait)
}
```

真的跑一次。用 `cancel()` 代替信号，在请求处理到一半时触发：

```go
func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt) // 线上再加 SIGTERM
	defer stop()
	ctx, cancel := context.WithCancel(ctx)

	started := make(chan struct{})
	h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		close(started)
		time.Sleep(300 * time.Millisecond) // 正在写库
		fmt.Fprint(w, "读数已保存")
	})
	ln, _ := net.Listen("tcp", "127.0.0.1:0")
	exited, reply := make(chan error, 1), make(chan string, 1)
	go func() { exited <- run(ctx, ln, h) }()
	go func() {
		resp, err := http.Get("http://" + ln.Addr().String())
		if err != nil {
			reply <- err.Error()
			return
		}
		defer resp.Body.Close()
		b, _ := io.ReadAll(resp.Body)
		reply <- string(b)
	}()

	<-started
	cancel() // 请求还在处理，退出信号来了
	fmt.Println("在途请求收到：", <-reply)
	fmt.Println("Shutdown 返回：", <-exited)
	_, err := net.DialTimeout("tcp", ln.Addr().String(), time.Second)
	fmt.Println("新连接被拒绝：", err != nil)
}
```

```output
在途请求收到： 读数已保存
Shutdown 返回： <nil>
新连接被拒绝： true
```

`Shutdown` 一调用，`Serve` 立刻返回 `ErrServerClosed`。如果 `main` 看到 `Serve` 返回就结束，等于没等，所以 `run` 以 `Shutdown` 的返回为准。WebSocket 这类被接管的连接它不管，要自己通知关闭。

## 六、要不要用框架

| 需求 | 标准库 | Gin 这类框架 | Spring MVC |
| --- | --- | --- | --- |
| 路由、路径参数 | 1.22 起自带 | 自带，还有路由分组 | `@GetMapping` |
| 参数绑定和校验 | 自己写 `decode` + `if` | 结构体标签绑定、校验 | `@Valid` |
| 中间件 | 函数包函数 | `c.Next()`，生态里现成的多 | `Filter`、拦截器 |
| 统一错误 | 自己写 `handle` | 在中间件里收集 | `@ControllerAdvice` |

我的经验：接口二三十个以内、或者写的是内部工具，标准库就够；接口很多、校验规则复杂、团队想统一写法，用框架省事。先用标准库也不亏，Gin 的引擎本身就是一个 `Handler`，中间件的思路也相通。

## 例子：十次请求建了几条连接

先说超时：`http.Get` 用的 `DefaultClient` **没有总超时**，对方不回就一直等。要自己建 `http.Client{Timeout: …}`，全局共用一个。

再看响应体怎么处理。让服务端数一数，顺序发 10 次请求共建了多少条连接：

```go
// countConns 启动一个测试服务器，返回地址、建连次数和关闭函数。
func countConns(h http.HandlerFunc) (string, *atomic.Int64, func()) {
	var n atomic.Int64
	srv := httptest.NewUnstartedServer(h)
	srv.Config.ConnState = func(_ net.Conn, s http.ConnState) {
		if s == http.StateNew {
			n.Add(1)
		}
	}
	srv.Start()
	return srv.URL, &n, srv.Close
}

func main() {
	finish := map[string]func(io.ReadCloser){
		"读完再关闭": func(b io.ReadCloser) { io.Copy(io.Discard, b); b.Close() },
		"没读就关闭": func(b io.ReadCloser) { b.Close() },
		"不读也不关": func(b io.ReadCloser) {},
	}
	for _, name := range []string{"读完再关闭", "没读就关闭", "不读也不关"} {
		url, conns, stop := countConns(func(w http.ResponseWriter, r *http.Request) {
			fmt.Fprint(w, `{"kwh":320}`)
		})
		tr := &http.Transport{}
		client := &http.Client{Timeout: 5 * time.Second, Transport: tr}
		for range 10 {
			resp, err := client.Get(url)
			if err != nil {
				panic(err)
			}
			finish[name](resp.Body)
		}
		fmt.Println(name, conns.Load())
		tr.CloseIdleConnections()
		stop()
	}
}
```

```output
读完再关闭 1
没读就关闭 10
不读也不关 10
```

| 做法 | 第 1 次请求后，连接去哪了 | 第 2 次请求 | 10 次合计 |
| --- | --- | --- | --- |
| 读完再关闭 | 放回空闲池 | 复用 | 1 |
| 没读就关闭 | 还有数据没读，只能断开 | 新建 | 10 |
| 不读也不关 | 被占着不还，**泄漏** | 新建 | 10 |

后两种次数一样，后果不同：第二种只是慢；第三种一直占着连接和后台 goroutine，设了 `Timeout` 才会到点释放，用 `http.Get` 就永远不放。从 1.27 起，`Close` 会自动读掉少量剩余内容，第二种情况会好很多，第三种照旧。

固定写法：拿到 `resp` 后马上 `defer resp.Body.Close()`，再读到底。只关心状态码时也要 `io.Copy(io.Discard, resp.Body)`。

## 深化：并发一高，为什么连接还是在不停新建

读完也关了，压测时连接仍在不停新建，多半是 `Transport.MaxIdleConnsPerHost`。它不设时取 `DefaultMaxIdleConnsPerHost`，值是 **2**：每个目标地址最多留 2 条空闲连接，多出来的用完就关。下面每轮 20 个请求同时在途，跑 5 轮：

```go
func rounds(idle int) int64 {
	var gate sync.WaitGroup
	url, conns, stop := countConns(func(w http.ResponseWriter, r *http.Request) {
		gate.Done()
		gate.Wait() // 20 个请求都到了才一起返回，保证同时占用 20 条连接
	})
	defer stop()
	tr := &http.Transport{MaxIdleConnsPerHost: idle} // 0 表示用默认值 2
	defer tr.CloseIdleConnections()
	client := &http.Client{Transport: tr, Timeout: 20 * time.Second}
	for range 5 {
		gate.Add(20)
		var wg sync.WaitGroup
		for range 20 {
			wg.Go(func() {
				resp, err := client.Get(url)
				if err != nil {
					panic(err)
				}
				io.Copy(io.Discard, resp.Body)
				resp.Body.Close()
			})
		}
		wg.Wait()
	}
	return conns.Load()
}

func main() { fmt.Println("默认：", rounds(0), " 设为 20：", rounds(20)) }
```

```output
默认： 92  设为 20： 20
```

第 1 轮建 20 条，结束后只留 2 条，下一轮就要补 18 条：20 + 18 × 4 = 92。留够 20 条之后不再新建。

调用固定的几个下游时，用 `http.DefaultTransport.(*http.Transport).Clone()` 复制一份默认配置，把 `MaxIdleConnsPerHost` 设到平时的并发数。它只管**空闲**连接留多少；想限制总连接数，用 `MaxConnsPerHost`（默认不限）。`DefaultTransport` 还有个 `MaxIdleConns`，值是 100，是所有目标地址合计的空闲上限。

## 常见坑

- **写完错误响应忘了 `return`**：`http.Error` 不会中断函数，后面的代码照样执行。再设一次状态码时，日志里会出现 `superfluous response.WriteHeader call`。
- **先写响应体再设响应头**：第一次 `Write` 就会自动发出 200 和响应头，之后改什么都没用。
- **把 `r.Context()` 传给后台任务**：处理函数一返回它就取消了，任务跟着中断。用 `context.WithoutCancel(r.Context())` 保留里面的值、去掉取消。
- **每次请求都 `&http.Client{Transport: &http.Transport{}}`**：连接池跟着 `Transport` 走，每次都新建等于没有连接池，空闲连接还会越积越多。
- **`Shutdown` 的等待时间比平台的强杀时间长**：容器平台到点直接杀进程，等了也白等。等待时间要设得比它短。

## 自测题

> [!QUESTION] 同时注册 `GET /meters/{id}` 和 `/meters/latest`（不带方法），会怎样？
> 启动时 panic。前者限定了方法但路径宽，后者路径窄但方法宽，谁也不比谁更具体，算冲突。给第二个也写上 `GET` 就行。

> [!QUESTION] 设了 `WriteTimeout: 5s`，处理函数里的查询要跑 60 秒，5 秒后这个查询会停吗？
> 不会。`WriteTimeout` 只让之后的写响应失败，处理函数继续跑满 60 秒。要用 `context.WithTimeout` 得到 5 秒的 ctx，传给查询。

> [!QUESTION] `chain(h, A, B, C)` 里 `B` 发现没权限直接返回，`A` 和 `C` 的代码会执行吗？
> `A` 在外层，前半段和后半段都会执行；`C` 在 `B` 里面，完全不会执行。

> [!QUESTION] 并发 20、跑 5 轮，`MaxIdleConnsPerHost` 设成 5，一共建多少条连接？
> 第 1 轮 20 条，之后每轮留 5 条、补 15 条：20 + 15 × 4 = 80。

> [!QUESTION] 为什么 `Shutdown` 要传一个新的 context，而不是收到信号后已经取消的那个？
> `Shutdown` 发现 ctx 已取消就会返回，不再等在途请求。新的 context 带自己的超时，用来限制最多等多久。
