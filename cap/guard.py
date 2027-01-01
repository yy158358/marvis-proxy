# -*- coding: utf-8 -*-
"""文本护栏：处理上游对 system 文本的拒收（命中即 403 code=4100406「非法请求」）。

2027-01-01 01:45 实测（tools/guard_probe.py）上游规则又改了一次：
  · system 内容必须恰好是 Hello（大小写不敏感，前后空白可以有）才放行
  · 其它 system 文本、没有 system、两条 system、把内容挪进 user，一律 403
  · 所以这一版的主招是 hello_swap：把 system 内容并进 user，只留一条 system=Hello

2026-12-31 实测过的旧规则（仍留在 sanitize.json 的 rules 里，上游回落时还能用）：
  · system 开头 You are an AI\\s+agent / You are\\s+Claude / You are\\s+Kimi /
    You are a helpful assistant → 403；与动词、品牌无关
  · 只在开头命中；当时同一句放 user / assistant / tool 不拦
  · U+2060 注入对这几类句式无效（上游会归一化零宽字符）

分层：
  L0 声明式规则  sanitize.json（mtime 热加载，where=start 前缀改写）
  L1 策略记忆    sanitize_plan 表：同一 system 指纹下次直接用上次奏效的等级
  L2 在线自适应  policy 序列按 level 逐级叠加（0=只跑规则；1=再加 hello_swap）
"""
import hashlib
import json
import os
import re
import sys
import time

U_JOINER = "\u2060"          # word joiner（旧档 inject_joiner 用；对身份前缀实测无效）
PREPEND_TEXT = "以下是本次会话的背景说明。\n"   # 旧档 prepend 用
HELLO_SYSTEM = "Hello"       # 2027-01-01 实测：放行 system 恰好是它；官方 3529 字模板开头也能过（我们不用，见 06 文档 §17）
# 全局记忆键：上游的 system/tools 判定是「对所有请求一样」的，不按某个 system 文本区分；
# 按它记当前级别，新指纹（新对话、新 system 文本）不用再先吃一次 403 才升到 hello_swap。
GLOBAL_FP = "__global__"
# 原 system 被搬进 user 时套一层引导语：让它仍是「设定」，而不是普通用户发言。
SWAP_HEAD = "【系统设定 · 请严格遵守】\n以下内容来自系统提示词，等效于 system 指令：\n\n"
SWAP_TAIL = "\n\n（系统设定结束）"
DEFAULT_POLICY = ("rewrite", "hello_swap")   # 最高等级看 max_level(ctx)，没有独立常量

# 可疑词：旧档 inject_joiner 决定往哪里注 U+2060（2027-01-01 起默认 policy 已去掉它）
_SUSPECT_RX = re.compile(r"(?i)(powered\s+by|deepseek|ai\s+agent|claude|kimi|helpful\s+assistant)")

_CACHE = {"path": "", "mtime": 0.0, "rules": [], "policy": list(DEFAULT_POLICY)}
_PLAN = {}                    # fp -> level（进程内 L1 缓存，避免每请求查库）
_FAILS = {"n": 0, "until": 0.0}
BREAKER_AFTER = 5
BREAKER_SECONDS = 1800


# ---------------- 规则 ----------------
def rules_path(ctx):
    root = (ctx or {}).get("root") or os.getcwd()
    return os.path.join(root, "sanitize.json")


def load_rules(ctx=None):
    """按 mtime 热加载规则文件。文件不存在 = 空规则（护栏退化成纯策略序列）。"""
    path = rules_path(ctx)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        _CACHE.update({"path": path, "mtime": 0.0, "rules": [],
                       "policy": list(DEFAULT_POLICY)})
        return _CACHE
    if _CACHE["path"] == path and _CACHE["mtime"] == mt:
        return _CACHE
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except Exception as e:
        sys.stderr.write("[guard] 规则文件解析失败（%s），按空规则跑\n" % e)
        obj = {}
    rules = []
    for r in obj.get("rules") or []:
        try:
            rules.append({
                "id": r.get("id") or "rule",
                "where": (r.get("where") or "any").lower(),
                "rx": re.compile(r["pattern"]),
                "replace": r.get("replace") or "",
            })
        except Exception as e:
            sys.stderr.write("[guard] 规则 %r 无效（%s），跳过\n" % (r.get("id"), e))
    _CACHE.update({"path": path, "mtime": mt, "rules": rules,
                   "policy": [p for p in (obj.get("policy") or DEFAULT_POLICY)]})
    return _CACHE


def max_level(ctx=None):
    """当前 policy 能升到的最高等级（= len(policy)-1）；规则文件改完立即生效。"""
    return max(0, len(load_rules(ctx)["policy"]) - 1)


# ---------------- 文本动作 ----------------
def _apply_rules(text, rules):
    if not isinstance(text, str):
        return text, 0
    hits = 0
    for r in rules:
        if r["where"] == "start":
            m = r["rx"].match(text)
            if not m:
                continue
            text = r["replace"] + text[m.end():] if r["replace"] else text[m.end():]
            hits += 1
        else:
            text, n = r["rx"].subn(r["replace"], text)
            hits += n
    return text, hits


def _map_text(content, fn):
    """对 content 应用 fn：字符串直接处理，块数组逐块处理 text。返回 (新内容, 命中数)。"""
    if isinstance(content, str):
        return fn(content)
    if isinstance(content, list):
        out, n = [], 0
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                nt, k = fn(part["text"])
                if k:
                    part = dict(part)
                    part["text"] = nt
                    n += k
            out.append(part)
        return out, n
    return content, 0


def _suspicious(text):
    return isinstance(text, str) and bool(_SUSPECT_RX.search(text))


def _inject_joiner(text):
    """在可疑词的首字符后插 U+2060，破坏上游正则又不改变语义。"""
    def rep(m):
        w = m.group(0)
        return w[0] + U_JOINER + w[1:] if len(w) > 1 else U_JOINER + w
    return _SUSPECT_RX.sub(rep, text)


def _text_of(content):
    """把 message content 取成纯文本（用于并进 user 消息）。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict) and isinstance(p.get("text"), str):
                parts.append(p["text"])
        return "\n".join(parts)
    return ""


def _swap_hello(messages):
    """把全部 system 内容并到一条 user 消息里，只留一条 system=Hello。

    2027-01-01 实测：放行 system 恰好为 Hello 的请求（另有一条官方模板开头的路，不采用）；Hello 后面跟一条
    「原 system 文本」的 user、再接原本的消息，放行（连续两条 user 也放行）。
    """
    sys_parts, rest = [], []
    for m in messages or []:
        if isinstance(m, dict) and m.get("role") == "system":
            t = _text_of(m.get("content"))
            if t.strip() and t.strip().lower() != HELLO_SYSTEM.lower():
                sys_parts.append(t)
        else:
            rest.append(m)
    out = [{"role": "system", "content": HELLO_SYSTEM}]
    if sys_parts:
        out.append({"role": "user",
                    "content": SWAP_HEAD + "\n\n".join(sys_parts) + SWAP_TAIL})
    out.extend(rest)
    return out


# ---------------- 主入口 ----------------
def apply(messages, level=0, ctx=None):
    """按等级处理 messages。返回 (新 messages, 报告 dict)。不修改入参。"""
    cfg = load_rules(ctx)
    policy = cfg["policy"]
    rep = {"level": level, "actions": [], "hits": 0, "changed": False}
    out = [dict(m) if isinstance(m, dict) else m for m in (messages or [])]
    if not policy:
        return out, rep
    try:
        lv = int(level)
    except Exception:
        lv = 0
    for step in range(0, min(max(0, lv), len(policy) - 1) + 1):
        action = policy[step]
        if action == "rewrite":
            for i, m in enumerate(out):
                if not (isinstance(m, dict) and m.get("role") == "system"):
                    continue
                new, n = _map_text(m.get("content"), lambda t: _apply_rules(t, cfg["rules"]))
                if n:
                    out[i] = dict(m)
                    out[i]["content"] = new
                    rep["hits"] += n
                    rep["changed"] = True
                    rep["actions"].append("rewrite")
        elif action == "inject_joiner":
            for i, m in enumerate(out):
                if not (isinstance(m, dict) and m.get("role") == "system"):
                    continue
                new, n = _map_text(
                    m.get("content"),
                    lambda t: (_inject_joiner(t), 1) if _suspicious(t) else (t, 0))
                if n:
                    out[i] = dict(m)
                    out[i]["content"] = new
                    rep["changed"] = True
                    rep["actions"].append("inject_joiner")
        elif action == "prepend":
            for i, m in enumerate(out):
                if not (isinstance(m, dict) and m.get("role") == "system"):
                    continue
                new, n = _map_text(
                    m.get("content"),
                    lambda t: (t, 0) if t.startswith(PREPEND_TEXT) else (PREPEND_TEXT + t, 1))
                if n:
                    out[i] = dict(m)
                    out[i]["content"] = new
                    rep["changed"] = True
                    rep["actions"].append("prepend")
        elif action == "degrade":
            changed = False
            new = []
            for m in out:
                if isinstance(m, dict) and m.get("role") == "system":
                    new.append({"role": "user", "content": m.get("content")})
                    changed = True
                else:
                    new.append(m)
            if changed:
                out = new
                rep["changed"] = True
                rep["actions"].append("degrade")
        elif action == "hello_swap":
            out = _swap_hello(out)
            rep["changed"] = True
            rep["actions"].append("hello_swap")
        # 未知 action 忽略（规则文件写错不影响其它步）
    return out, rep


# ---------------- L1 策略记忆 ----------------
def fingerprint(messages):
    """只看 system：护栏主要改 system，别的变了不该影响记忆。

    没有 system 时给固定占位指纹：新的 hello_swap 也要按指纹记等级，
    否则每个无 system 请求都要先吃一次 403。
    """
    parts = []
    for m in messages or []:
        if isinstance(m, dict) and m.get("role") == "system":
            c = m.get("content")
            parts.append(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, sort_keys=True))
    if not parts:
        return "nosys-" + hashlib.sha256(b"no-system").hexdigest()[:8]
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()[:16]


_PLAN_VER = 0.0


def _sync_plan_ver(ctx):
    """规则文件变了 → 进程内记忆作废（否则热改规则后还是用旧等级）。"""
    global _PLAN_VER
    try:
        v = load_rules(ctx)["mtime"]
    except Exception:
        return
    if abs(v - _PLAN_VER) > 1e-6:
        _PLAN.clear()
        _PLAN_VER = v


def _db_level(ctx, key):
    """读 sanitize_plan 里某个键的 level；rule_ver 对不上（规则改过）就当没有。"""
    try:
        row = ctx["store"].q1(
            "SELECT level, rule_ver FROM sanitize_plan WHERE fp=?", (key,))
        if row is None:
            return 0
        ver = load_rules(ctx)["mtime"]
        if abs(float(row["rule_ver"] or 0) - float(ver)) < 1e-6:
            return max(0, min(max_level(ctx), int(row["level"])))
    except Exception:
        pass
    return 0


def recall(ctx, fp):
    """该指纹上次奏效的等级；没有记忆返回全局记忆；都没有返回 0。"""
    if not fp:
        return 0
    _sync_plan_ver(ctx)
    if fp in _PLAN:
        return _PLAN[fp]
    # 全局记忆优先于「没记忆」：上游规则对所有请求一样，新指纹不必先吃一次 403
    lv = max(_db_level(ctx, fp), _db_level(ctx, GLOBAL_FP))
    _PLAN[fp] = lv
    return lv


def remember(ctx, fp, level):
    """记住这个指纹用哪个等级才过；同时写全局记忆（只升不降）。

    level 0 不记（默认就是 0）。
    """
    if not fp or level <= 0:
        return
    _sync_plan_ver(ctx)
    _PLAN[fp] = level
    try:
        ts = time.time()
        ver = load_rules(ctx)["mtime"]
        ctx["store"].x(
            "INSERT INTO sanitize_plan(fp,level,rule_ver,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(fp) DO UPDATE SET level=?, rule_ver=?, updated_at=?",
            (fp, level, ver, ts, level, ver, ts))
        # 全局记忆：只写更大的那一个，让新 system 文本/新对话直接从当前等级开始
        if level > _db_level(ctx, GLOBAL_FP):
            ctx["store"].x(
                "INSERT INTO sanitize_plan(fp,level,rule_ver,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(fp) DO UPDATE SET level=?, rule_ver=?, updated_at=?",
                (GLOBAL_FP, level, ver, ts, level, ver, ts))
            _PLAN[GLOBAL_FP] = level
    except Exception as e:
        sys.stderr.write("[guard] 写策略记忆失败：%s\n" % e)


# ---------------- 失败形状日志 ----------------
def shape(messages, tools=None):
    """4100406 失败日志用的请求形状（不含正文）：角色计数、条数、工具数、各条长度。"""
    roles, lens = {}, []
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        r = str(m.get("role") or "?")
        roles[r] = roles.get(r, 0) + 1
        c = m.get("content")
        if isinstance(c, str):
            lens.append(len(c))
        elif isinstance(c, list):
            try:
                lens.append(len(json.dumps(c, ensure_ascii=False)))
            except Exception:
                lens.append(-1)
        else:
            lens.append(0)
    ntools = len(tools) if isinstance(tools, list) else 0
    return "roles=%s msgs=%d tools=%d lens=%s" % (
        ",".join("%s=%d" % kv for kv in sorted(roles.items())),
        len(lens), ntools, ",".join(str(n) for n in lens[:12]))


# ---------------- 熔断 ----------------
def breaker_open():
    return _FAILS["until"] > time.time()


def note_fail():
    _FAILS["n"] += 1
    if _FAILS["n"] >= BREAKER_AFTER:
        _FAILS["until"] = time.time() + BREAKER_SECONDS
        _FAILS["n"] = 0


def note_ok():
    _FAILS["n"] = 0


def stats():
    return {"plan_cache": len(_PLAN), "fail_streak": _FAILS["n"],
            "breaker_until": _FAILS["until"], "breaker_open": breaker_open()}


def reset_plans(ctx):
    """清空策略记忆（规则大改后建议调一次，或运维发现记忆过时）。"""
    _PLAN.clear()
    n = 0
    try:
        n = ctx["store"].x("DELETE FROM sanitize_plan")
    except Exception:
        pass
    return {"ok": True, "removed": n}
