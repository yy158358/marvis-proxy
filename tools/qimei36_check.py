# -*- coding: utf-8 -*-
"""探测一枚 qimei36 在当前上游眼里能不能用（会不会 403 / 4100404）。

值的可用性与格式是否合法无关：脚本值注册一定成功但只放行 1~2 次，真值也可能被回收。
光看值分不出好坏，所以用真实对话链路（`cap.chat.probe`）连打几发再归类：

    可用       全部 200                    → 可以分配/长期使用
    新设备窗口 前 k 发 200，之后 403        → 只能救急，别配给账号
    不可用     第一发就 403                 → 回收中或从未被信任

不写库、不改账号、不触发 `serve.py` 的风控熔断。

用法：
    python3 tools/qimei36_check.py <qimei36> [更多...] [--account 9] [--rounds 3]
    python3 tools/qimei36_check.py --pool data/qimei36_pool_pc.json
"""
import argparse
import json
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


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
    sql = ("select id, openid, access_token, guid, login_type, qimei36, status from accounts "
           "%s order by id limit 1" % ("where id=?" if aid else ""))
    row = db.execute(sql, (aid,) if aid else ()).fetchone()
    if row is None:
        raise SystemExit("找不到账号（--account 指定一个可用的）")
    return dict(row)


def probe_one(account, config, q36, rounds=3, gap=1.5):
    from cap import chat
    acc = dict(account)
    acc["qimei36"] = q36
    seq = []
    for i in range(max(1, rounds)):
        t0 = time.time()
        try:
            r = chat.probe(acc, config, timeout=40)
        except Exception as e:
            r = {"ok": False, "status": 0, "code": "EXC", "ms": int((time.time() - t0) * 1000),
                 "msg": str(e)[:80]}
        seq.append(r)
        print("    #%d status=%s code=%s %sms %s"
              % (i + 1, r.get("status"), r.get("code"), r.get("ms"),
                 str(r.get("msg") or "")[:60]))
        if i + 1 < rounds:
            time.sleep(gap)
    ok = [x for x in seq if x.get("status") == 200]
    if len(ok) == len(seq):
        verdict = "可用"
    elif ok:
        verdict = "新设备窗口（%d 发后失效）" % len(ok)
    else:
        verdict = "不可用"
    return verdict, seq


def main():
    ap = argparse.ArgumentParser(description="探测 qimei36 的上游可用性")
    ap.add_argument("qimei36", nargs="*", help="要探测的值（36 位十六进制）")
    ap.add_argument("--pool", help="从池文件读 items[].qimei36")
    ap.add_argument("--account", type=int, help="用哪个账号探测（默认 active_account_id）")
    ap.add_argument("--rounds", type=int, default=3, help="每枚打几发，默认 3")
    ap.add_argument("--gap", type=float, default=1.5, help="两发之间的间隔秒数")
    a = ap.parse_args()

    targets = list(a.qimei36)
    if a.pool:
        d = json.load(open(a.pool, encoding="utf-8"))
        targets += [it["qimei36"] for it in d.get("items") or [] if it.get("qimei36")]
    if not targets:
        ap.error("至少给一个 qimei36，或用 --pool 指定池文件")

    config = load_config()
    account = load_account(config, a.account)
    if (account.get("status") or "active") != "active":
        # 停用/过期的号本来就打不通，别让它的失败被算到指纹头上
        print("⚠ 账号 #%s 当前状态是 %s（不是 active），探测结果会受账号本身影响\n"
              % (account["id"], account.get("status")))
    print("探测账号 #%s（%s…）  上游 %s  每枚 %d 发\n"
          % (account["id"], (account["guid"] or "")[:12],
             "yybadaccess.3g.qq.com", a.rounds))

    rows = []
    for q in targets:
        q = q.strip().lower()
        if len(q) != 36:
            print("%s  跳过（长度 %d）" % (q, len(q)))
            continue
        print("%s  段=%s" % (q, q[24:28]))
        verdict, seq = probe_one(account, config, q, a.rounds, a.gap)
        print("  → %s\n" % verdict)
        rows.append((q, verdict, seq))

    print("=== 汇总 ===")
    for q, v, seq in rows:
        codes = "/".join(str(x.get("status") or 0) for x in seq)
        print("  %s  段=%s  %-22s %s" % (q, q[24:28], v, codes))
    bad = [r for r in rows if r[1] != "可用"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
