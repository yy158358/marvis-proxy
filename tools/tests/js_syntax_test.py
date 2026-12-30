#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""前端 JS 语法 + 模板字符串结构检查。

为什么要有两套检查：
  ① `node --check` 只做词法/语法解析，抓不到「模板字符串嵌套错位」——
     一次合并把 `<div class="acc-kv-list">${items.map(...` 拼了两遍，
     括号在语法上是配对的，node --check 全绿，但浏览器一解析就
     `SyntaxError: Missing } in template expression`，整页白屏。
  ② 所以额外查「同一行里重复出现同名标签开头」这种嵌套错位特征。
"""
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)

# 同一行里出现两次的模式：`<div class="X">${XXX.map(` —— 典型的嵌套错位
NEST_RE = re.compile(r'(<div class="([\w-]+)">\s*\$\{[^}]*\.map\()')


def main():
    files = sorted(glob.glob("console/static/js/**/*.js", recursive=True))
    if not files:
        print("[FAIL] console/static/js 下没有 js 文件")
        return 1
    bad = 0
    for f in files:
        r = subprocess.run(["node", "--check", f], capture_output=True, text=True)
        if r.returncode != 0:
            print("[FAIL] node --check %s\n%s" % (f, (r.stderr or "")[:300]))
            bad += 1
        else:
            print("[ok] %s" % f)

    # 嵌套错位检查：同一行内，同一个「<div class="X">${...map(」出现 >= 2 次
    for f in files:
        for i, line in enumerate(open(f, encoding="utf-8").read().split("\n"), 1):
            hits = NEST_RE.findall(line)
            if len(hits) >= 2:
                names = [h[1] for h in hits]
                if len(set(names)) < len(names):     # 有重名 → 真的嵌套错了
                    print("[FAIL] %s:%d 模板里同名标签嵌套 %d 次：%s"
                          % (f, i, len(names), names))
                    bad += 1
            # 另外：一行里 <div 与 </div> 数量差 >2 时提示
            opens = line.count("<div")
            closes = line.count("</div>")
            if opens and abs(opens - closes) > 2:
                print("[warn] %s:%d <div=%d </div>=%d 数量差较大，确认是否有意换行"
                      % (f, i, opens, closes))

    print("\n==== 结果：%s ====" % ("全过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
