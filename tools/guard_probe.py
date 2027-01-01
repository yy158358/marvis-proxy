#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""护栏探针：找出到底哪段 system 文本会让上游回 403 / 4100406「非法请求」。

用法：
    python3 tools/guard_probe.py --system "You are an AI agent powered by DeepSeek."
    python3 tools/guard_probe.py --system-file sys.txt
    python3 tools/guard_probe.py --system-file sys.txt --bisect    # 二分出触发的最短前缀
    python3 tools/guard_probe.py --matrix                          # 动词 × 品牌 矩阵，反推规则
    python3 tools/guard_probe.py --system "..." --level 3          # 先按护栏 level3 处理再发
    python3 tools/guard_probe.py --system "..." --role user        # 同一句放 user 试试

注意：每次探测 = 一次真实上游请求（max_tokens=1，约 1–2 秒，扣一点额度）。
"""
import argparse
import json
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from cap import chat  # noqa: E402


def load_config():
    from core.cfgpath import config_file
    with open(config_file(ROOT), encoding="utf-8") as f:
        return json.load(f)


def load_account(config, account_id=None):
    data_dir = config.get("data_dir") or "data"
    if not os.path.isabs(data_dir):
        data_dir = os.path.join(ROOT, data_dir)
    db = sqlite3.connect(os.path.join(data_dir, "marvis.db"))
    db.row_factory = sqlite3.Row
    aid = account_id or config.get("active_account_id")
    sql = ("select id, openid, access_token, guid, login_type, qimei36 from accounts "
           "%s order by id limit 1" % ("where id=?" if aid else ""))
    row = db.execute(sql, (aid,) if aid else ()).fetchone()
    if row is None:
        raise SystemExit("找不到账号（用 --account 指定一个）")
    return dict(row)


def probe(account, config, system_text="", user_text="1",
          slot="main-auto", level=0, role="system", timeout=45):
    """发一发 max_tokens=1 的请求，返回 {status, code, msg, ms, actions}。"""
    msgs = []
    if system_text:
        if role == "system":
            msgs.append({"role": "system", "content": system_text})
        else:
            msgs.append({"role": role, "content": system_text})
    msgs.append({"role": "user", "content": user_text})
    actions = []
    if level:
        from cap import guard
        msgs, rep = guard.apply(msgs, level=level, ctx={"root": ROOT})
        actions = rep.get("actions") or []
    payload = {"model": slot, "messages": msgs, "max_tokens": 1, "stream": False}
    meta = chat.request_meta(slot)
    try:
        status, _hdrs, raw, ms = chat.call(account, config, payload, timeout, meta=meta)
    except Exception as e:  # noqa: BLE001
        return {"status": 0, "code": "", "msg": repr(e)[:120], "ms": 0, "actions": actions}
    code = msg = ""
    try:
        obj = json.loads((raw or b"").decode("utf-8", "replace")) or {}
        code = obj.get("code") or ""
        msg = (obj.get("msg") or obj.get("message") or "")[:120]
    except Exception:  # noqa: BLE001
        msg = (raw or b"")[:120].decode("utf-8", "replace")
    return {"status": status, "code": code, "msg": msg, "ms": ms, "actions": actions}


def blocked(r):
    return r["status"] == 403 and str(r["code"]) == "4100406"


def one_line(label, r):
    tag = "BLOCKED" if blocked(r) else ("ok" if r["status"] == 200 else "status=%s" % r["status"])
    return "%-7s %-9s %s" % (tag, ("%s %s" % (r["status"], r["code"])).strip(),
                             "%.0fms %s" % (r["ms"], label[:110]))


def do_bisect(account, config, text, args):
    """找触发 403 的最短前缀：假设「前缀越短越不触发」的单调性。"""
    r = probe(account, config, text, args.user, args.slot, args.level, args.role)
    print(one_line("整段 %d 字" % len(text), r))
    if not blocked(r):
        print("整段不触发，不用二分")
        return 0
    lo, hi, n = 1, len(text), 1
    while lo < hi:
        mid = (lo + hi) // 2
        n += 1
        r = probe(account, config, text[:mid], args.user, args.slot, args.level, args.role)
        if blocked(r):
            hi = mid
        else:
            lo = mid + 1
    print("\n最短触发前缀 = %d 字（共 %d 次探测）" % (lo, n))
    print("---- 前缀 ----")
    print(text[:lo])
    print("---- 前缀末尾 120 字 ----")
    print(repr(text[max(0, lo - 120):lo]))
    print("---- 后面紧跟 ----")
    print(repr(text[lo:lo + 120]))
    return 0


VERBS = ["powered by", "built by", "created by", "made by", "developed by",
         "served by", "backed by", "designed by", "trained by", "provided by"]
BRANDS = ["DeepSeek", "deepseek", "深度求索", "OpenAI", "ChatGPT", "Claude"]
TEMPLATES = [
    "You are an AI agent {v} {b}.",
    "You are an AI assistant {v} {b}.",
    "You are {b}.",
    "你是{b}开发的 AI 助手。",
]


def do_matrix(account, config, args):
    total, blk = 0, 0
    for tpl in TEMPLATES:
        for v in VERBS:
            for b in BRANDS:
                if "{v}" not in tpl and v != VERBS[0]:
                    continue
                text = tpl.format(v=v, b=b)
                r = probe(account, config, text, args.user, args.slot, args.level, args.role)
                total += 1
                if blocked(r):
                    blk += 1
                    print(one_line(text, r))
                time.sleep(0.3)
    print("\n矩阵 %d 发，命中 4100406 的 %d 发" % (total, blk))
    return 0


def main():
    ap = argparse.ArgumentParser(description="护栏探针（403 / 4100406 定位）")
    ap.add_argument("--system", help="system 文本（或 --system-file）")
    ap.add_argument("--system-file", help="system 文本文件")
    ap.add_argument("--user", default="1", help="user 文本，默认 '1'")
    ap.add_argument("--slot", default="main-auto")
    ap.add_argument("--account", type=int)
    ap.add_argument("--level", type=int, default=0, help="先按护栏 level 处理再发（0=只跑规则，1=按 policy 再走一步）")
    ap.add_argument("--role", default="system", choices=("system", "user", "assistant"),
                    help="这段文本放什么角色（默认 system）")
    ap.add_argument("--bisect", action="store_true", help="对 --system/--system-file 做前缀二分")
    ap.add_argument("--matrix", action="store_true", help="跑 动词×品牌×模板 矩阵")
    a = ap.parse_args()

    config = load_config()
    account = load_account(config, a.account)

    if a.matrix:
        return do_matrix(account, config, a)

    text = a.system
    if a.system_file:
        with open(a.system_file, encoding="utf-8") as f:
            text = f.read()
    if not text:
        text = "You are an AI agent powered by DeepSeek."

    if a.bisect:
        return do_bisect(account, config, text, a)

    r = probe(account, config, text, a.user, a.slot, a.level, a.role)
    print(one_line("role=%s level=%d" % (a.role, a.level), r))
    if r["actions"]:
        print("  护栏动作:", ",".join(r["actions"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
