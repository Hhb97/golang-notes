# Go Notes · 写给 Java 开发者的 Go 笔记

在线阅读：https://hhb97.github.io/golang-notes/

6 个阶段、26 篇笔记：入门、语言核心、并发、工程化、服务实战、原理与面试。每篇包含 SVG 图解、实际跑过的代码、逐步推演的例子、常见坑与自测题。纯静态，无构建步骤。

## 目录

| 路径 | 内容 |
| --- | --- |
| `docs/` | Markdown 正文，`docs/<分类>/<页面>.md` |
| `assets/nav.js` | 目录与阅读顺序 |
| `tools/` | 索引生成与校验脚本 |

## 本地预览

```bash
python -m http.server 8000      # 打开 http://localhost:8000
```

## 新增或修改笔记

1. 按 [WRITING_GUIDE.md](WRITING_GUIDE.md) 写 `docs/<路径>.md`，新页面在 `assets/nav.js` 登记；
2. 运行下面四条命令（CI 会运行后三条）；
3. 改了 `assets/` 下的文件，把 `index.html` 里的 `?v=` 加一。

```bash
python tools/build_index.py     # 重建搜索索引
python tools/check.py           # 页面结构、链接、索引是否最新
python tools/svgcheck.py docs   # 图解排版
python tools/check_code.py      # 逐页编译运行正文代码并核对输出（需要 Go 1.25，只用标准库）
```
