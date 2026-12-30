#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""隐私防线：仓库里不得出现真实设备指纹 / 访问令牌 / openid。

为什么要有：这个项目天然要跟真实 qimei36 打交道，一旦把实测值写进源码或
文档再推上公开仓库，等于把设备身份公开。CI 里挡住比事后清理便宜得多。

判定规则（宁可误报，不可漏报）：
  · 36 位 qimei36 形状的串，且不在已知的占位白名单里
  · ghp_ / gho_ / github_pat_ 开头的 token
  · mv_ 开头的 marvis access_token
  · 32 位大写 hex 且紧邻 openid 字样
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)

Q36 = re.compile(r'\b[0-9a-f]{24}[13]0[0-9a-f]{2}[0-9a-f]{8}\b', re.I)
TOK = re.compile(r'\b(ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|mv_[A-Za-z0-9]{20,})\b')
OPENID = re.compile(r'"?openid"?\s*[:=]\s*"?([0-9A-F]{32})"?', re.I)

# 占位/示例值。文档和测试里必须用「一眼就是假的」序列，这里统一放行：
#   · 全 0 / 纯 f / 全 x
#   · 以 0123456789abcdef 开头（递增序列）
#   · 以 a1b2c3d4e5f60718 开头（成对递增）
#   · 含 16 个以上连续 0
PLACEHOLDER_PREFIXES = ("0123456789abcdef", "a1b2c3d4e5f60718", "deadbeefdeadbeef")

def _is_placeholder(v):
    v = v.lower()
    if set(v) <= {"0"} or set(v) <= {"f"} or set(v) <= {"x"}:
        return True
    for pre in PLACEHOLDER_PREFIXES:
        if v.startswith(pre):
            return True
    if "0" * 16 in v:
        return True
    return False



SKIP_DIRS = ("data", "logs", "backups", "artifacts", "stats", "dev", "__pycache__", ".git")
SKIP_FILES = ("config.json",)


def tracked_files():
    """优先用 git 的清单（= 真的会被提交的），没有 git 就退化成遍历。"""
    try:
        r = subprocess.run(["git", "ls-files"], capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and r.stdout.strip():
            return [f for f in r.stdout.split("\n") if f.strip()]
    except Exception:
        pass
    out = []
    for base, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            p = os.path.relpath(os.path.join(base, f))
            if p.split(os.sep)[0] in SKIP_DIRS:
                continue
            out.append(p)
    return out


def main():
    files = tracked_files()
    bad = 0
    checked = 0
    for f in files:
        if any(f.split("/")[0] == d for d in SKIP_DIRS):
            continue
        if f in SKIP_FILES or f.startswith("config.json"):
            continue
        if not f.endswith((".py", ".js", ".json", ".md", ".yml", ".yaml", ".sh", ".bat", ".txt", ".css", ".html")):
            continue
        try:
            txt = open(f, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        checked += 1
        for m in Q36.finditer(txt):
            v = m.group(0)
            if _is_placeholder(v):
                continue
            print("[FAIL] %s: 疑似真实 qimei36  %s" % (f, v))
            bad += 1
        for m in TOK.finditer(txt):
            print("[FAIL] %s: 疑似真实令牌  %s…" % (f, m.group(0)[:14]))
            bad += 1
        for m in OPENID.finditer(txt):
            v = m.group(1)
            if v.upper() in ("0" * 32,) or v.isdigit():
                continue
            print("[FAIL] %s: 疑似真实 openid  %s…" % (f, v[:12]))
            bad += 1

    print("\n检查了 %d 个文件" % checked)
    print("==== 结果：%s ====" % ("干净" if bad == 0 else "%d 处疑似泄漏" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
