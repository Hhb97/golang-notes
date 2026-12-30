<div class="hero">
<div class="eyebrow">Go Notes · 写给 Java 开发者</div>
<h1>语法一周学会，坑要提前知道</h1>
<p>从切片、接口、错误处理，到 goroutine、context、pprof 和调度器。处处对照 Java，例子多用电表读数这类业务数据；代码在 Go 1.25 上逐页编译运行，输出由脚本核对。</p>
<div class="hero-actions">
<a class="btn btn-primary" href="#/start/roadmap">从学习路线开始</a>
<a class="btn btn-ghost" href="#/deep/interview">直接看面试题</a>
</div>
</div>

<div id="reviewBox"></div>
<div id="home-stats"></div>

## 学习地图

<figure class="fig">
<svg viewBox="0 0 760 232" class="dg" role="img" aria-label="图 1：六个阶段的推荐顺序，方块可点击；会写 Java 的话，前两个阶段重点看和 Java 不一样的地方">
<text class="ts" x="380" y="20" text-anchor="middle" dominant-baseline="middle">上排学语言，下排用它做服务、查问题</text>
<a href="#/start/roadmap">
<rect class="b1" x="40" y="40" width="200" height="60" rx="8"/>
<text class="tb" x="140" y="61" text-anchor="middle" dominant-baseline="middle">① 入门</text>
<text class="ts" x="140" y="81" text-anchor="middle" dominant-baseline="middle">工具链、语法</text>
</a>
<line class="l" x1="240" y1="70" x2="280" y2="70" marker-end="url(#arr)"/>
<a href="#/core/slice">
<rect class="b2" x="280" y="40" width="200" height="60" rx="8"/>
<text class="tb" x="380" y="61" text-anchor="middle" dominant-baseline="middle">② 语言核心</text>
<text class="ts" x="380" y="81" text-anchor="middle" dominant-baseline="middle">切片、接口、错误、泛型</text>
</a>
<line class="l" x1="480" y1="70" x2="520" y2="70" marker-end="url(#arr)"/>
<a href="#/conc/goroutine">
<rect class="b3" x="520" y="40" width="200" height="60" rx="8"/>
<text class="tb" x="620" y="61" text-anchor="middle" dominant-baseline="middle">③ 并发</text>
<text class="ts" x="620" y="81" text-anchor="middle" dominant-baseline="middle">goroutine、channel</text>
</a>
<line class="l" x1="620" y1="100" x2="620" y2="124"/>
<line class="l" x1="620" y1="124" x2="140" y2="124"/>
<line class="l" x1="140" y1="124" x2="140" y2="148" marker-end="url(#arr)"/>
<a href="#/eng/project">
<rect class="b1" x="40" y="148" width="200" height="60" rx="8"/>
<text class="tb" x="140" y="169" text-anchor="middle" dominant-baseline="middle">④ 工程化</text>
<text class="ts" x="140" y="189" text-anchor="middle" dominant-baseline="middle">结构、测试、性能</text>
</a>
<line class="l" x1="240" y1="178" x2="280" y2="178" marker-end="url(#arr)"/>
<a href="#/app/http">
<rect class="b2" x="280" y="148" width="200" height="60" rx="8"/>
<text class="tb" x="380" y="169" text-anchor="middle" dominant-baseline="middle">⑤ 服务实战</text>
<text class="ts" x="380" y="189" text-anchor="middle" dominant-baseline="middle">HTTP、数据库、采集网关</text>
</a>
<line class="l" x1="480" y1="178" x2="520" y2="178" marker-end="url(#arr)"/>
<a href="#/deep/scheduler">
<rect class="b5" x="520" y="148" width="200" height="60" rx="8"/>
<text class="tb" x="620" y="169" text-anchor="middle" dominant-baseline="middle">⑥ 原理与面试</text>
<text class="ts" x="620" y="189" text-anchor="middle" dominant-baseline="middle">GMP、GC、高频题</text>
</a>
</svg>
<figcaption>图 1：六个阶段的推荐顺序，方块可点击；会写 Java 的话，前两个阶段重点看和 Java 不一样的地方</figcaption>
</figure>

## 按目标选路线

| 你想做什么 | 怎么读 |
| --- | --- |
| **写过 Java，快速上手** | [学习路线](#/start/roadmap) → [语法速通](#/start/syntax) → [切片](#/core/slice) → [结构体与方法](#/core/struct) → [接口](#/core/interface) → [错误处理](#/core/error) |
| **写后端接口** | [工具链](#/start/toolchain) → [HTTP 服务](#/app/http) → [database/sql](#/app/database) → [测试](#/eng/testing) → [项目结构](#/eng/project) |
| **批量采集设备** | [goroutine](#/conc/goroutine) → [channel](#/conc/channel) → [context](#/conc/context) → [并发模式](#/conc/pattern) → [采集网关](#/app/collector) |
| **服务变慢、内存上涨** | [性能](#/eng/performance) → [goroutine 泄漏](#/conc/goroutine) → [垃圾回收](#/deep/gc) → [调度器](#/deep/scheduler) |
| **准备面试** | [切片](#/core/slice) → [map](#/core/map) → [接口](#/core/interface) → [channel](#/conc/channel) → [调度器](#/deep/scheduler) → [高频题](#/deep/interview) |

<div id="home-cats"></div>

## 每篇怎么用

- **先看「一句话版本」**，再跟着「例子」里的表格，自己推一遍每一步的结果。
- **代码省略了 `package main` 和 `import`**。没有 `main` 函数的片段，放进 `main` 里就能跑；同一页前面定义过的类型和函数，后面会直接用。标着「输出」的是实际运行结果。
- **版本**：以 Go 1.25 为准，1.26、1.27 的新写法会单独注明。
- **自测题**默认折叠，先自己答再展开；标记掌握程度后，会按 1 / 3 / 7 / 14 / 30 天安排复习，进度只存在本机浏览器。
- 快捷键：<kbd>Ctrl</kbd> + <kbd>K</kbd> 或 <kbd>/</kbd> 打开全文搜索。

相关笔记站：[Java 后端笔记](https://hhb97.github.io/java-notes/)、[计算机网络](https://hhb97.github.io/network-notes/)、[操作系统](https://hhb97.github.io/os-notes/)、[数据结构与算法](https://hhb97.github.io/dsa-notes/)、[能源物联网](https://hhb97.github.io/energy-iot-notes/)。
