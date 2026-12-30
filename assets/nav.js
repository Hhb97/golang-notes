// Go 笔记目录：入门 → 语言核心 → 并发 → 工程化 → 服务实战 → 原理与面试
window.NAV = [
  {
    id: 'start', title: '① 入门', desc: '写过 Java 怎么快速切到 Go：思路差异、工具链与语法',
    children: [
      { title: '开始之前', children: [
        { title: '学习路线：从 Java 到 Go', path: 'start/roadmap' },
        { title: '工具链：go 命令、模块与版本', path: 'start/toolchain' },
        { title: '语法速通：变量、控制流与函数', path: 'start/syntax' }
      ]}
    ]
  },
  {
    id: 'core', title: '② 语言核心', desc: '切片、map、字符串、指针、方法、接口、错误与泛型',
    children: [
      { title: '数据', children: [
        { title: '切片：底层数组与扩容', path: 'core/slice' },
        { title: 'map：用法、遍历与内部结构', path: 'core/map' },
        { title: '字符串、字节与 rune', path: 'core/string' },
        { title: '指针与值：到底拷贝了什么', path: 'core/pointer' }
      ]},
      { title: '类型与抽象', children: [
        { title: '结构体、方法与嵌入', path: 'core/struct' },
        { title: '接口：隐式实现与 nil 陷阱', path: 'core/interface' },
        { title: '错误处理：error、包装与 panic', path: 'core/error' },
        { title: '泛型：类型参数与约束', path: 'core/generics' }
      ]}
    ]
  },
  {
    id: 'conc', title: '③ 并发', desc: 'goroutine、channel、锁与 context，以及怎么组合才不泄漏',
    children: [
      { title: '并发基础', children: [
        { title: 'goroutine：启动、等待与泄漏', path: 'conc/goroutine' },
        { title: 'channel 与 select', path: 'conc/channel' },
        { title: '锁、原子操作与竞态检测', path: 'conc/sync' }
      ]},
      { title: '并发实战', children: [
        { title: 'context：超时与取消', path: 'conc/context' },
        { title: '并发模式：工作池、流水线与限流', path: 'conc/pattern' }
      ]}
    ]
  },
  {
    id: 'eng', title: '④ 工程化', desc: '项目结构、测试、标准库与性能分析',
    children: [
      { title: '写成能交付的代码', children: [
        { title: '项目结构、依赖注入与构建', path: 'eng/project' },
        { title: '测试：表格驱动、基准与模糊测试', path: 'eng/testing' },
        { title: '标准库精选：io、json、time 与 slog', path: 'eng/stdlib' },
        { title: '性能：先测量，再减少分配', path: 'eng/performance' }
      ]}
    ]
  },
  {
    id: 'app', title: '⑤ 服务实战', desc: '只用标准库写 HTTP 服务、访问数据库，做一个采集网关',
    children: [
      { title: '后端服务', children: [
        { title: 'HTTP 服务：路由、中间件与优雅退出', path: 'app/http' },
        { title: 'database/sql：连接池与事务', path: 'app/database' },
        { title: '项目：并发采集网关', path: 'app/collector' }
      ]}
    ]
  },
  {
    id: 'deep', title: '⑥ 原理与面试', desc: '调度器、内存分配与垃圾回收，以及面试高频题',
    children: [
      { title: '原理与复习', children: [
        { title: '调度器：GMP 怎么工作', path: 'deep/scheduler' },
        { title: '内存分配与垃圾回收', path: 'deep/gc' },
        { title: '面试高频题与答题思路', path: 'deep/interview' }
      ]}
    ]
  }
];
