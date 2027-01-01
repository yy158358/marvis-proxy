#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文本护栏的离线单测（不联网、不碰数据库、不碰真实上游）。

覆盖 2027-01-01 的升级：
  ① 四条前缀规则（AI agent / Claude / Kimi / helpful assistant）level 0 能改掉；
  ② level 1 的 hello_swap：全部 system 并进 user，只留一条 system=Hello；
  ③ 没有 system 的请求 level 1 也能补上 Hello；两条 system 合并成一条；
  ④ fingerprint 对无 system 请求给固定占位指纹；shape 摘要不含正文。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from cap import guard  # noqa: E402

CTX = {"root": ROOT}


def t_policy():
    cfg = guard.load_rules(CTX)
    assert cfg["policy"] == ["rewrite", "hello_swap"], cfg["policy"]
    assert guard.max_level(CTX) == 1, guard.max_level(CTX)
    print("      policy=%s max_level=%d" % (cfg["policy"], guard.max_level(CTX)))


def t_rewrite():
    cases = ["You are an AI agent powered by DeepSeek.",
             "You are Claude.",
             "You are Kimi.",
             "You are a helpful assistant."]
    for s in cases:
        out, rep = guard.apply([{"role": "system", "content": s},
                                {"role": "user", "content": "hi"}], 0, CTX)
        assert out[0]["content"] != s, (s, out[0]["content"])
        assert out[0]["content"].startswith("This assistant is"), out[0]["content"]
        assert "rewrite" in rep["actions"], rep
    print("      4 条前缀规则都改写了")


def t_hello_swap():
    msgs = [{"role": "system", "content": "You are an AI agent powered by DeepSeek."},
            {"role": "user", "content": "hi"}]
    out, rep = guard.apply(msgs, 1, CTX)
    assert out[0] == {"role": "system", "content": "Hello"}, out[0]
    assert out[1]["role"] == "user" and "AI agent" in out[1]["content"], out[1]
    assert out[2] == {"role": "user", "content": "hi"}, out[2]
    assert "hello_swap" in rep["actions"], rep
    print("      hello_swap: system->Hello, 原 system 进 user")


def t_no_system():
    out, _ = guard.apply([{"role": "user", "content": "hi"}], 1, CTX)
    assert out[0] == {"role": "system", "content": "Hello"}, out[0]
    assert out[1] == {"role": "user", "content": "hi"}, out[1]
    print("      无 system 也能补 Hello")


def t_two_system():
    out, _ = guard.apply([{"role": "system", "content": "a"},
                          {"role": "system", "content": "b"},
                          {"role": "user", "content": "hi"}], 1, CTX)
    assert [m["role"] for m in out].count("system") == 1, out
    assert out[0]["content"] == "Hello", out
    print("      两条 system 合并成一条 Hello")


def t_fp_shape():
    fp = guard.fingerprint([{"role": "user", "content": "hi"}])
    assert fp and fp.startswith("nosys-"), fp
    assert guard.fingerprint([{"role": "system", "content": "Hello"}]) != fp
    sh = guard.shape([{"role": "system", "content": "SECRET-TEXT"},
                      {"role": "user", "content": "hi"}], [{"type": "function"}])
    assert "SECRET-TEXT" not in sh and "tools=1" in sh, sh
    print("      fp=%s shape=%s" % (fp, sh))


class _FakeStore(object):
    """最小 store：存 sanitize_plan 行，够 recall/remember 用。"""

    def __init__(self):
        self.rows = {}

    def q1(self, sql, args=()):
        if "SELECT level, rule_ver FROM sanitize_plan" in sql:
            r = self.rows.get(args[0])
            if r is None:
                return None
            return {"level": r[0], "rule_ver": r[1]}
        return None

    def x(self, sql, args=()):
        if "INSERT INTO sanitize_plan" in sql:
            self.rows[args[0]] = (args[1], args[2])
        return 1


def t_global_level():
    """新指纹没有自己的记忆 → 读全局记忆（新对话不用先吃一次 403）。"""
    st = _FakeStore()
    ctx = {"root": ROOT, "store": st}
    guard.remember(ctx, "fp-a", 1)
    assert guard.GLOBAL_FP in st.rows, st.rows
    guard._PLAN.clear()
    assert guard.recall(ctx, "fp-never-seen") == 1, "新指纹应读到全局 level"
    print("      全局等级记忆：新指纹直接继承")


def t_global_level_capped():
    """全局记忆受当前 policy 上限约束（policy 改了不会读到超出的等级）。"""
    st = _FakeStore()
    ctx = {"root": ROOT, "store": st}
    st.rows[guard.GLOBAL_FP] = (99, __import__("os").path.getmtime(
        os.path.join(ROOT, "sanitize.json")))
    guard._PLAN.clear()
    assert guard.recall(ctx, "fp-x") == guard.max_level(ctx), guard.recall(ctx, "fp-x")
    print("      全局等级按 max_level 封顶")


def t_global_level_rule_ver():
    """规则文件版本对不上 → 全局记忆作废。"""
    st = _FakeStore()
    ctx = {"root": ROOT, "store": st}
    st.rows[guard.GLOBAL_FP] = (1, 1.0)      # 旧 rule_ver
    guard._PLAN.clear()
    assert guard.recall(ctx, "fp-y") == 0, "旧 rule_ver 的记忆应被作废"
    print("      规则版本变了 → 全局记忆作废")


def main():
    for fn in (t_policy, t_rewrite, t_hello_swap, t_no_system, t_two_system, t_fp_shape,
               t_global_level, t_global_level_capped, t_global_level_rule_ver):
        fn()
    print("guard_test: 全过")


if __name__ == "__main__":
    main()
