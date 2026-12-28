# -*- coding: utf-8 -*-
"""出票通道验证 / 跨平台对比工具。

回答两个问题：这台机器上有哪几条出票通道能用？某条通道出的票上游认不认？

票是分族的，前 2 字节是模式位：
    ctypes（Windows beacon_wrapper.dll）  376 字节 / 504 字符  0AC0 D50C 2111
    local （Android libqimei.so + 垫片）   248 字节 / 332 字符  0820 D50C 2111
    phone / qemu（mint_uk）              200 字节 / 268 字符  0820 D50C 2111
所以「同一枚 qimei36、不同平台出票结果不同」是有物理基础的：票里带出票端的设备材料。

用法：
    python3 tools/uskey_channel_test.py --list                     # 各通道可用性
    python3 tools/uskey_channel_test.py --channel local            # 只出票，看长度与魔数
    python3 tools/uskey_channel_test.py --channel local --probe --account 9
    python3 tools/uskey_channel_test.py --channel ctypes --probe --account 9   # 需 Windows

--probe 会真实打一次上游对话（max_tokens=1），不写库、不改账号。
"""
import argparse
import base64
import json
import os
import sqlite3
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from cap import chat, uskey  # noqa: E402

#: 已知票头（前 6 字节）→ 出票端，取值来自本机与客户端实际出票的对照。
KNOWN_MAGIC = {
    "0ac0d50c2111": "PC / ctypes(DLL)",
    "0820d50c2111": "手机 / local(phone,qemu)",
}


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


def ticket_meta(ticket):
    """base64 票 → 长度 / 魔数 / 头部 24 字节。"""
    raw = b""
    try:
        raw = base64.b64decode(ticket + "=" * (-len(ticket) % 4))
    except Exception:
        pass
    head = raw[:6].hex()
    return {
        "chars": len(ticket),
        "bytes": len(raw),
        "head": head,
        "family": KNOWN_MAGIC.get(head, "未知（未在文档记录里）"),
        "first24": raw[:24].hex(),
    }


def mint_one(account, qimei, channel):
    """强设通道出一张票，返回 (ticket, err)。"""
    uskey.set_backend(channel)
    conv = "conv_" + uuid.uuid4().hex
    resp = "resp_" + uuid.uuid4().hex
    nonce = str(uuid.uuid4())
    bi = uskey.bus_info("main", conv, resp, "agent_chat", "main-auto", nonce,
                        account["openid"])
    try:
        t = uskey.mint(bi, guid=account["guid"] or "", openid=account["openid"],
                       login_type=str(account["login_type"] or "6"), qimei=qimei)
    except Exception as e:
        return "", repr(e)
    return t or "", "" if t else "通道没有返回票据（资产缺失或初始化失败）"


def main():
    ap = argparse.ArgumentParser(description="出票通道验证 / 跨平台对比")
    ap.add_argument("--list", action="store_true", help="只列各通道可用性")
    ap.add_argument("--channel", choices=("ctypes", "local", "qemu", "phone", "pure", "node", "auto"),
                    help="强制通道（拼错会被 argparse 拦下，不会走到 set_backend 里抛 ValueError）")
    ap.add_argument("--account", type=int, help="用哪个账号的 guid/openid（默认在岗号）")
    ap.add_argument("--qimei", help="指定 qimei36（默认用账号自己的）")
    ap.add_argument("--probe", action="store_true", help="用这张票打一发对话，看上游认不认")
    ap.add_argument("--rounds", type=int, default=2, help="--probe 时打几发，默认 2")
    a = ap.parse_args()

    config = load_config()
    st = uskey.status()
    print("出票后端：selected=%s  backend=%s" % (st.get("selected"), st.get("backend")))
    det = st.get("detail") or {}
    for name in ("ctypes", "local", "qemu", "phone", "pure", "node"):
        print("  %-7s %s" % (name, "✅ 可用" if det.get(name) else "❌ 不可用"))
    for key, label in (("pure_err", "pure"), ("local_err", "local")):
        if st.get(key):
            print("  %s 说明：%s" % (label, st[key]))
    ct_err = getattr(uskey, "_CTYPES_ERR", "") or ""
    if ct_err:
        print("  ctypes 说明：%s" % ct_err)
    if a.list or not a.channel:
        print("\n（用 --channel <名字> 实际出一张票；加 --probe 打一发对话）")
        return 0

    account = load_account(config, a.account)
    qimei = (a.qimei or account["qimei36"] or "").strip().lower()
    print("\n账号 #%s  qimei36=%s（段 %s）" % (account["id"], qimei or "(空:用全局)",
                                        qimei[24:28] if qimei else "-"))

    ticket, err = mint_one(account, qimei, a.channel)
    if not ticket:
        print("通道 %s 出票失败：%s" % (a.channel, err or "空票据"))
        return 2
    m = ticket_meta(ticket)
    print("出票成功：%d 字符 / %d 字节  魔数=%s  族=%s"
          % (m["chars"], m["bytes"], m["head"], m["family"]))
    print("  头部 24 字节：%s" % m["first24"])

    if not a.probe:
        uskey.set_backend(None)          # 恢复按配置走，别把强设留在进程里
        return 0

    print("\n用这张票打对话（%d 发）：" % a.rounds)
    cfg = dict(config)
    uskey.set_backend(a.channel)      # 强设已足够（backend() 优先看 _FORCED），不必写进 cfg
    acc = dict(account)
    acc["qimei36"] = qimei
    ok = 0
    for i in range(max(1, a.rounds)):
        r = chat.probe(acc, cfg, timeout=40)
        if r.get("status") == 200:
            ok += 1
        print("  #%d status=%s code=%s %sms %s"
              % (i + 1, r.get("status"), r.get("code"), r.get("ms"),
                 str(r.get("msg") or "")[:70]))
    print("\n结论：%s" % ("通道可用（%d/%d 通过）" % (ok, a.rounds) if ok == a.rounds
                        else "通道出的票未通过（%d/%d）" % (ok, a.rounds)))
    uskey.set_backend(None)
    return 0 if ok == a.rounds else 1


if __name__ == "__main__":
    sys.exit(main())
