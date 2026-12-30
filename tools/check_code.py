#!/usr/bin/env python3
"""代码校验：在仓库根目录运行 `python tools/check_code.py [页面路径 ...]`，例如 `core/slice`；不带参数检查全部。

正文就是程序。每个页面用一个临时目录，代码块按下面的规则处理：

- ```go      省略了 package 和 import 的片段：自动补全后编译运行。顶层的 func / type 声明会带到
             同页后面的代码块里，所以后面的例子可以直接用前面定义过的类型。
             第一行是 `// 示意` 的跳过；是 `// 编译失败` 的必须编译不过；是 `// 运行时出错` 的必须以
             非零状态退出；是 `// 文件：路径` 的写进示例模块，供 console 块使用。
- ```output  与上一个 go 块的输出逐行比对（可用 ... 省略不固定的部分）
- ```console 在示例模块里逐条执行 `$ ` 开头的 go / gofmt 命令并比对输出；第一行是 `# 示意` 的跳过，
             是 `# 需要 cgo` 的在没有 C 编译器时跳过。
"""
import concurrent.futures as cf
import doctest
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding='utf-8', errors='replace')

BLOCK = re.compile(r'^```(go|output|console)[^\n]*\n([\s\S]*?)^```', re.M)
EXE = '.exe' if os.name == 'nt' else ''
STD = {n.rsplit('/', 1)[-1]: n for n in '''bufio bytes cmp context embed errors expvar fmt io iter maps math os reflect
regexp runtime slices sort strconv strings sync time unicode unique unsafe weak testing net container/heap container/list
database/sql database/sql/driver encoding/binary encoding/csv encoding/hex encoding/json hash/crc32 io/fs log/slog math/bits
net/http net/http/httptest os/signal path/filepath runtime/debug runtime/metrics runtime/pprof sync/atomic testing/synctest
text/tabwriter unicode/utf8'''.split()}
STD['rand'] = 'math/rand/v2'
MARKS = ('// 示意', '// 编译失败', '// 运行时出错', '// 文件：')


def env():
    e = dict(os.environ, GOFLAGS='-mod=mod', GOTOOLCHAIN='local', GOPROXY='off', NO_COLOR='1')
    for k in ('GOMAXPROCS', 'GOGC', 'GOMEMLIMIT', 'GODEBUG'):
        e.pop(k, None)
    return e


def run(cmd, cwd, timeout=90, extra=None):
    r = subprocess.run(cmd, cwd=cwd, env=dict(env(), **(extra or {})), stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    return r.returncode, r.stdout.decode('utf-8', 'replace').replace('\r\n', '\n')


def split(body):
    """把片段拆成顶层声明和普通语句：[(是否声明, 名字, 文本)]"""
    lines, out, i, pending = body.split('\n'), [], 0, []
    while i < len(lines):
        ln = lines[i]
        m = re.match(r'(func|type|var|const|import)\b(?!\()', ln)
        if not m:
            if ln.startswith('//'):
                pending.append(ln)
            else:
                out += [(False, '', p) for p in pending] + [(False, '', ln)]
                pending = []
            i += 1
            continue
        j = i
        if re.search(r'[{(]$', ln.split(' //')[0].rstrip()) or (ln.rstrip().endswith('`')):
            j += 1
            while j < len(lines) and not re.match(r'[})`]', lines[j]):
                j += 1
        text = '\n'.join(pending + lines[i:j + 1])
        pending = []
        f = re.match(r'func \((?:\w+ )?\*?(\w+)(?:\[[^\]]*\])?\) (\w+)', ln)
        g = re.match(r'(func|type|var|const) (\w+)', ln)
        name = f'{f[1]}.{f[2]}' if f else g[2] if g else m[1] + ' ' + str(hash(text))
        out.append((m[1], name, text))
        i = j + 1
    return out + [(False, '', p) for p in pending]


def imports(code):
    bare = re.sub(r'"(?:\\.|[^"\\\n])*"|`[^`]*`|//[^\n]*', '""', code)
    names = sorted({m for m in re.findall(r'(?<![\w.)\]])([a-z]\w*)\.[A-Z]', bare) if m in STD}, key=STD.get)
    return ''.join(f'import "{STD[n]}"\n' for n in names)


def assemble(body, decls):
    """返回 (完整程序, 需要带到后面的声明)"""
    if re.search(r'^package ', body, re.M):
        return body, {}
    parts = split(body)
    has_main = any(n == 'main' for _, n, _ in parts)
    loose = any(not k and t.strip() and not t.startswith('//') for k, _, t in parts)
    top, main = {}, []
    for kind, name, text in parts:
        if kind and (has_main or not loose or kind in ('func', 'type')):
            top[name] = text
        elif has_main or not loose:
            continue
        else:
            main.append(text)
    merged = dict(decls)
    for k, t in top.items():
        if t.lstrip().startswith('type ') or '\ntype ' in t:          # 重新定义类型时，旧方法一并作废
            merged = {n: v for n, v in merged.items() if not n.startswith(k + '.')}
        merged[k] = t
    code = '\n\n'.join(merged.values())
    if not has_main:
        code += '\n\nfunc main() {\n' + '\n'.join(main) + '\n}\n'
    merged.pop('main', None)
    return 'package main\n\n' + imports(code) + '\n' + code, merged


def same(want, got):
    trim = lambda s: '\n'.join(x.rstrip() for x in s.strip('\n').split('\n')) + '\n'
    return doctest.OutputChecker().check_output(trim(want), trim(got), doctest.ELLIPSIS)


def check_page(text):
    """执行一页，返回 [(output 或 console 块的位置, 说明, 实际输出)]"""
    bad, snippets, blocks = [], [], []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        prog, app = pathlib.Path(tmp, 'prog'), pathlib.Path(tmp, 'app')
        for d in (prog, app):
            d.mkdir()
            (d / 'go.mod').write_text('module app\n\ngo 1.25.0\n', encoding='utf-8')
        decls = {}
        for m in BLOCK.finditer(text):
            lang, body = m.groups()
            where = f'第 {text.count(chr(10), 0, m.start()) + 1} 行的 {lang} 块'
            mark = next((k for k in MARKS if lang == 'go' and body.startswith(k)), '')
            b = dict(m=m, lang=lang, body=body, where=where, mark=mark)
            blocks.append(b)
            if lang == 'go' and mark in ('', '// 编译失败', '// 运行时出错'):
                code, keep = assemble(body, decls)
                if mark != '// 编译失败':
                    decls = keep or decls
                b['dir'] = f's{len(snippets):02d}'
                (prog / b['dir']).mkdir()
                (prog / b['dir'] / 'main.go').write_text(code, encoding='utf-8')
                snippets.append(b)
        good = ['./' + b['dir'] for b in snippets if b['mark'] != '// 编译失败']
        (prog / 'bin').mkdir()
        if good:
            run(['go', 'build', '-o', 'bin/', *good], prog, 170)
        last = None
        for b in blocks:
            lang, body, where = b['lang'], b['body'], b['where']
            if lang == 'go' and b['mark'] == '// 文件：':
                f = app / re.match(r'// 文件：(\S+)', body)[1]
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(body.split('\n', 1)[1] if f.name == 'go.mod' else body, encoding='utf-8')
                last = None
            elif lang == 'go' and b['mark'] == '// 示意':
                last = None
            elif lang == 'go':
                exe = prog / 'bin' / (b['dir'] + EXE)
                if b['mark'] == '// 编译失败' or not exe.exists():
                    rc, out = run(['go', 'build', '-o', os.devnull, './' + b['dir']], prog)
                    last = ''.join(re.sub(r'^.*?main\.go:\d+:\d+: ', '', x) + '\n'
                                   for x in out.splitlines() if not x.startswith('#'))
                    if (rc == 0) == (b['mark'] == '// 编译失败'):
                        bad.append((b['m'], where + ('本应编译失败' if rc == 0 else '编译失败'), out))
                else:
                    rc, last = run([str(exe)], prog)
                    if (rc != 0) != (b['mark'] == '// 运行时出错'):
                        bad.append((b['m'], where + f'退出码为 {rc}', last))
            elif lang == 'output':
                if last is None:
                    bad.append((b['m'], where + '前面没有可执行的 go 块', ''))
                elif not same(body, last):
                    bad.append((b['m'], where + '与实际输出不同', last))
            else:
                if body.startswith('# 示意'):
                    continue
                if body.startswith('# 需要 cgo') and not (shutil.which('gcc') or shutil.which('clang')):
                    continue
                got = body.split('\n', 1)[0] + '\n' if body.startswith('#') else ''
                for cmd in re.findall(r'^\$ (.+)$', body, re.M):
                    args, extra = shlex.split(cmd), {}
                    while '=' in args[0]:
                        k, v = args.pop(0).split('=', 1)
                        extra[k] = v
                    if args[0] not in ('go', 'gofmt'):
                        bad.append((b['m'], where + f'不支持的命令 {args[0]}', ''))
                        break
                    out = run(args, app, 120, extra)[1]
                    for p in {str(app.resolve()), str(app)}:
                        out = out.replace(p + os.sep, '')
                    got += f'$ {cmd}\n' + re.sub(r'(?<=\w)\\(?=\w)', '/', out)
                if not same(body, got):
                    bad.append((b['m'], where + '与实际输出不同', got))
    return bad


def job(item):
    key, md = item
    try:
        bad = check_page(md.read_text(encoding='utf-8').replace('\r\n', '\n'))
    except subprocess.TimeoutExpired as e:
        return f'{key}: 超时 {e.cmd}'
    return '\n'.join(f'{key}: {w}\n--- 正文\n{m[2]}--- 实际\n{got}' for m, w, got in bad)


def main():
    docs = pathlib.Path('docs').resolve()
    only = set(sys.argv[1:])
    items = [(p.relative_to(docs).as_posix()[:-3], p) for p in sorted(docs.rglob('*.md'))]
    items = [i for i in items if not only or i[0] in only]
    run(['go', 'build', 'std'], docs, 600)                  # 先编译好标准库，避免各页重复等待
    with cf.ThreadPoolExecutor(max(1, min(8, (os.cpu_count() or 2) // 2))) as ex:
        problems = [p for p in ex.map(job, items) if p]
    print('pages', len(items))
    print('\n'.join(problems) if problems else 'NO PROBLEMS')
    if problems and os.environ.get('GITHUB_ACTIONS'):
        for p in problems:
            print('::error title=check_code::' + p[:1500].replace('%', '%25').replace('\n', '%0A'))
    sys.exit(1 if problems else 0)


if __name__ == '__main__':
    main()
