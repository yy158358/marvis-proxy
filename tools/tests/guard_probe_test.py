#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""护栏探针的离线单测（不联网）：200 → 清策略记忆；403 4100406 → 保持；其它 → 不判。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from api import admin  # noqa: E402


class _Row(dict):
    pass


class _Pool(object):
    def all(self):
        return [_Row(id=1, status="active", openid="o" * 12, access_token="t",
                     guid="g", login_type="6", qimei36="q" * 36)]

    def current_id(self):
        return 1


class _Store(object):
    def __init__(self):
        self.cleared = 0

    def x(self, sql, args=()):
        if sql.startswith("DELETE FROM sanitize_plan"):
            self.cleared += 1
            return 7
        return 1


def _run(monkeypatch_ret):
    """把 chat_cap.call 换成返回 monkeypatch_ret，跑一次 guard_probe。"""
    from cap import chat as chat_cap
    old = chat_cap.call
    def fake_call(acc, config, payload, timeout=None, ext=None, meta=None, skip_channels=()):
        return monkeypatch_ret
    chat_cap.call = fake_call
    try:
        store = _Store()
        ctx = {"pool": _Pool(), "config": {}, "store": store}
        r = admin.guard_probe(ctx)
        return r, store
    finally:
        chat_cap.call = old


def t_200_demotes():
    r, store = _run((200, {}, b'{"ok":true}', 12))
    assert r.get("demoted") is True, r
    assert store.cleared == 1, "应清空 sanitize_plan"
    print("      200 → demoted，清空策略记忆")


def t_403_4100406_keeps():
    r, store = _run((403, {}, b'{"code":4100406,"msg":"x"}', 12))
    assert r.get("blocked") is True and not r.get("demoted"), r
    assert store.cleared == 0
    print("      403 4100406 → blocked，不动记忆")


def t_other_no_verdict():
    r, store = _run((429, {}, b'{"code":429}', 12))
    assert not r.get("demoted") and not r.get("blocked"), r
    assert store.cleared == 0
    print("      其它状态码 → 不判")


def main():
    for fn in (t_200_demotes, t_403_4100406_keeps, t_other_no_verdict):
        fn()
    print("guard_probe_test: 全过")


if __name__ == "__main__":
    main()
