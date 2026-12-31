#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python 语法 + 关键模块导入检查（不联网、不碰真实数据）。

为什么要有：cap/qimei_cloud.py、cap/github_device.py、cap/github_oauth.py 是云端
与授权相关的新模块，写错时只有用户点到那一刻才炸。CI 里先导入一遍最便宜。
"""
import compileall
import importlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

MODULES = [
    "cap.uskey", "cap.uskey_official", "cap.uskey_pure", "cap.uskey_local",
    "cap.uskey_qemu", "cap.device", "cap.chat", "cap.autoconfig",
    "cap.qimei_cloud", "cap.github_device", "cap.github_oauth", "cap.ghnet",
    "core.pool", "core.store", "core.risk", "core.cfgpath",
    "api.admin", "api.openai", "api.keys",
]

def main():
    bad = 0
    # ① 全量编译（语法）
    ok = compileall.compile_dir(ROOT, quiet=2, force=True)
    if not ok:
        print("[FAIL] 有文件编译失败")
        bad += 1
    else:
        print("[ok] 全量语法编译通过")

    # ② 关键模块导入
    for m in MODULES:
        try:
            importlib.import_module(m)
            print("[ok] import %s" % m)
        except Exception as e:
            print("[FAIL] import %s -> %s: %s" % (m, type(e).__name__, str(e)[:120]))
            bad += 1

    print("\n==== 结果：%s ====" % ("全过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
