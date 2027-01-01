# -*- coding: utf-8 -*-
"""模型指纹检测：判定某个上游槽位实际是哪个模型（含 LDA + 重排 + 温度校准）。

为什么有这个工具
================
上游只回一个槽位名（`deepseek-v4.1-flash-router` / `-h20` / `-external` …），
不告诉你背后是哪个具体版本。要判断只能靠「数字指纹」：让模型生成一批 1–355 的
随机整数，与参考库里 90 个模型的数字序列比对。

算法整体来自 modeltool.cn 的开源核心（lm-detector / dubias，MIT），本工具不重写它，
而是**直接用它的 JS 跑**，所以 LDA 投影、WASM 重排、温度校准三步与网站完全一致：

    blocks() → transform() → LDA(429→90) → 最近参考距离 → baseline → 位置特征
             → blend → rerank(WASM) → softmax(tau)

自己用 Python 复刻这套容易在细节上跑偏（实测：只做余弦相似度时，同一个后端两次
测出的结论会自相矛盾），所以这里坚持调用原实现。

用法
====
    python3 tools/qimei_trace.py --list                     # 列出参考库里的 90 个模型
    python3 tools/qimei_trace.py --slot deepseek-v4.1-flash-h20
    python3 tools/qimei_trace.py --slot hy3 --account 9

首次运行会下载 3 个文件到 data/qimei-trace/（约 13.3 MB，之后复用）：
    lmcore.js     算法本体                 ← trace.html 里 <script src="js/vendor/lm-fingerprint-core.js">
    bank.json     90 个模型的元数据        ← trace.js 里 fetch("data/lm-fingerprint-bank.json")
    detector.bin  参考特征 + 参考数字       ← bank.json 的 detector_file 字段

三个地址都是 www.modeltool.cn 的页面静态资源（2026-12-30 抓，当时 lmcore.js 带
?v=20261219-rerank2，bank built_at 2026-12-21）。站方若改路径或换版本，下载会失败
（_ensure_files 抛 SystemExit → 调用方记一行日志并跳过，不影响其它功能）；那时去
trace.html 的源码里重找这三个引用即可。bank.json 自带 detector_bytes / detector_sha256
可用来自校验（13136748 / ba584f48…c6c0）。

依赖：node（生成题目与跑分析各调一次）；本工具本身只用标准库。
"""
import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BASE = "https://www.modeltool.cn"
CACHE = os.path.join(ROOT, "data", "qimei-trace")
# 来源（2026-12-30 从 modeltool.cn 页面源码里抓的，见文件头「首次运行会下载」段）：
#   trace.html 的 <script src=...lm-fingerprint-core.js>  → lmcore.js
#   trace.js 的 fetch("data/lm-fingerprint-bank.json")     → bank.json
#   bank.json 的 "detector_file": "data/lm-fingerprint-detector.bin" → detector.bin
FILES = {
    "lmcore.js": BASE + "/js/vendor/lm-fingerprint-core.js",
    "bank.json": BASE + "/data/lm-fingerprint-bank.json",
    "detector.bin": BASE + "/data/lm-fingerprint-detector.bin",
}


def _download(name, url, force=False):
    """按需下载（带缓存）。返回本地路径。"""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    if os.path.exists(path) and os.path.getsize(path) > 1000 and not force:
        return path
    import urllib.request
    print("  下载 %s …" % name, file=sys.stderr)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as r, open(path, "wb") as f:
        f.write(r.read())
    print("  %s  %d 字节" % (name, os.path.getsize(path)), file=sys.stderr)
    return path


def _ensure_files(force=False):
    paths = {}
    for name, url in FILES.items():
        try:
            paths[name] = _download(name, url, force)
        except Exception as e:
            raise SystemExit("下载 %s 失败：%r\n（内网/离线环境请手动放到 %s）" % (name, e, CACHE))
    return paths


def _node_bin():
    """找 node：与项目其它地方同一套查找（QIMEI_NODE → PATH → nvm / VS Code 自带 ...）。"""
    try:
        from core.nodebin import find_node
        return find_node()
    except Exception:
        import shutil
        return shutil.which("node") or ""


def _node(script, timeout=300):
    """跑一段 node 脚本（写临时文件再执行：-e 有长度限制，且报错不好定位）。"""
    node = _node_bin()
    if not node:
        raise SystemExit(
            "找不到 node：模型指纹检测的算法是官方 JS 实现（lmcore.js + WASM），需要 node。\n"
            "  装一个 node（或用环境变量 QIMEI_NODE 指向 node 可执行文件）；\n"
            "  项目其它地方也用 core.nodebin.find_node() 找 node（nvm / VS Code / tools/node 便携版都认）。\n"
            "  · 实在没有 node：改用网站的「手动检测」—— https://www.modeltool.cn/trace.html?mode=manual\n"
            "    网站会自己出题（3 道），拿去问模型，把回答贴回网站即可（不用本工具）")
    os.makedirs(CACHE, exist_ok=True)
    tmp = os.path.join(CACHE, "_run.cjs")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(script)
    try:
        p = subprocess.run([node, tmp], capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit("node 超时（%d 秒）" % timeout)
    return p.returncode, p.stdout, p.stderr


# --- node 脚本：加载算法 + 解码检测器 -------------------------------------
_PRELUDE = r"""
const fs=require('fs'), vm=require('vm');
const src=fs.readFileSync(%(core)s,'utf8');
const ctx={console,TextDecoder,TextEncoder,atob,WebAssembly,
           crypto:require('crypto').webcrypto};
ctx.globalThis=ctx; ctx.self=ctx; ctx.window=ctx;
vm.createContext(ctx); vm.runInContext(src,ctx);
const C=ctx.LMFingerprintCore;
const artifact=C.decodeDetector(new Uint8Array(fs.readFileSync(%(det)s)));
const bank=JSON.parse(fs.readFileSync(%(bank)s,'utf8'));
"""


def gen_challenges(paths, count=3):
    """生成标准题目（必须用官方生成器：题面措辞会影响数字分布）。"""
    script = _PRELUDE % {"core": json.dumps(paths["lmcore.js"]),
                         "det": json.dumps(paths["detector.bin"]),
                         "bank": json.dumps(paths["bank.json"])} + \
        "\nconst ch=C.generateChallenges(%d);\nconsole.log(JSON.stringify(ch));\n" % count
    rc, out, err = _node(script)
    if rc != 0:
        raise SystemExit("生成题目失败：%s" % (err or out)[:300])
    return json.loads(out)


def analyze(paths, probes):
    """probes: [{text, expected_count}] → 官方判定结果。"""
    payload = json.dumps(probes, ensure_ascii=False)
    tmp = os.path.join(CACHE, "_answers.json")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(payload)
    script = _PRELUDE % {"core": json.dumps(paths["lmcore.js"]),
                         "det": json.dumps(paths["detector.bin"]),
                         "bank": json.dumps(paths["bank.json"])} + \
        "\nconst outs=JSON.parse(fs.readFileSync(%s,'utf8'));\n" % json.dumps(tmp) + \
        "const r=C.analyzeSharedOutputs(outs, bank, artifact, {allowPartial:true});\n" \
        "console.log(JSON.stringify(r));\n"
    rc, out, err = _node(script, timeout=600)
    if rc != 0:
        raise SystemExit("分析失败：%s" % (err or out)[:300])
    return json.loads(out)


def load_account(config, account_id=None):
    import sqlite3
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
        raise SystemExit("找不到账号（用 --account 指定）")
    return dict(row)


def main():
    ap = argparse.ArgumentParser(description="模型指纹检测（官方算法）")
    ap.add_argument("--slot", help="要测的槽位名（如 deepseek-v4.1-flash-h20）")
    ap.add_argument("--account", type=int, help="用哪个账号的登录态（默认在岗号）")
    ap.add_argument("--list", action="store_true", help="列出参考库里的模型")
    ap.add_argument("--show", help="直接分析已有答案文件（JSON: [{text,expected_count}]）")
    ap.add_argument("--refresh", action="store_true", help="强制重新下载算法与参考库")
    a = ap.parse_args()

    paths = _ensure_files(a.refresh)

    if a.list:
        bank = json.load(open(paths["bank.json"], encoding="utf-8"))
        print("参考库 %d 个模型（built_at %s）\n" % (len(bank["models"]), bank["built_at"]))
        fam = {}
        for m in bank["models"]:
            fam.setdefault(m.get("family_name") or m.get("family") or "?", []).append(m["id"])
        for f, ids in fam.items():
            print("  %-12s %s" % (f, ", ".join(ids)))
        return 0

    if a.show:
        probes = json.load(open(a.show, encoding="utf-8"))
        r = analyze(paths, probes)
        _print_result("(来自 %s)" % a.show, r)
        return 0

    if not a.slot:
        ap.error("需要 --slot，或用 --list / --show")

    from cap import chat
    from cap import guard as guard_cap
    from core.cfgpath import config_file
    config = json.load(open(config_file(ROOT), encoding="utf-8"))
    account = load_account(config, a.account)

    chs = gen_challenges(paths, 3)
    print("槽位 %s   账号 #%s" % (a.slot, account["id"]))
    print("生成 3 道标准题（%s 个数字/题）\n" % "/".join(str(c["expected_count"]) for c in chs))

    probes = []
    for i, ch in enumerate(chs):
        payload = {"model": a.slot,
                   "messages": [{"role": "system", "content": guard_cap.HELLO_SYSTEM},
                                {"role": "user", "content": ch["prompt"]}],
                   "max_tokens": 32768, "stream": False}
        meta = chat.request_meta(a.slot)
        try:
            st, hdrs, raw, ms = chat.call(account, config, payload, 400, meta=meta)
            obj = json.loads(raw.decode("utf-8", "replace")) or {}
            txt = ((obj.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            probes.append({"text": txt, "expected_count": ch["expected_count"]})
            import re
            n = len([x for x in re.findall(r"-?\d+", txt) if 1 <= int(x) <= 355])
            print("  题%d: %d 字  有效数字 %d（需要 %d）%dms"
                  % (i + 1, len(txt), n, ch["expected_count"], ms))
        except Exception as e:
            probes.append({"text": "", "expected_count": ch["expected_count"]})
            print("  题%d 失败：%r" % (i + 1, e))
        time.sleep(2)

    r = analyze(paths, probes)
    _print_result(a.slot, r)

    out = os.path.join(ROOT, "data", "qimei-trace", "last_result.json")
    json.dump({"slot": a.slot, "at": time.strftime("%F %T"), "result": r},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\n  明细已写入 %s" % out)
    _remember(ROOT, a.slot, r)
    return 0


def _remember(root, slot, r):
    """把这一次的判定写进 data/qimei-trace/detected.json（模型清单会读它显示置信度）。"""
    if not (r.get("results") or []):
        return
    path = os.path.join(root, "data", "qimei-trace", "detected.json")
    try:
        cur = json.load(open(path, encoding="utf-8"))
    except Exception:
        cur = {}
    slots = cur.setdefault("slots", {})
    top = r["results"][0]
    slots[slot] = {"model": top.get("model"), "confidence": top.get("probability"),
                   "samples": r.get("used_outputs"), "at": time.strftime("%F %T")}
    cur["updated_at"] = time.strftime("%F %T")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        print("  已记入 %s" % path)
    except OSError as e:
        print("  写入 %s 失败（不影响本次结果）：%r" % (path, e))


def _print_result(label, r):
    print("\n=== %s ===" % label)
    seq = r.get("sequence") or {}
    print("  有效题数 %s  decision=%s  model_like=%s"
          % (r.get("used_outputs"), r.get("decision") or "-",
             seq.get("model_like") if seq else "-"))
    if r.get("decision") == "not_model":
        print("  判定：不像语言模型回答 —— %s"
              % ((r.get("evidence") or {}).get("reason") or "")[:120])
        print("  常见原因：改了题面措辞、用了程序生成数字、或让模型开了工具。")
        return
    if not r.get("results"):
        print("  没有排名结果")
        return
    print("  ★ 预测：%s（%s）" % (r.get("prediction"), (r.get("prediction_name") or "")))
    print("\n  %-32s %8s %8s" % ("模型", "分数", "置信度"))
    for x in r["results"][:10]:
        print("  %-32s %8.4f %7.2f%%"
              % (x.get("display_name") or x.get("model"),
                 x.get("score") or 0, 100 * (x.get("probability") or 0)))
    ds = [x for x in r["results"]
          if "deepseek" in str(x.get("model") or "").lower()][:4]
    if ds:
        print("\n  DeepSeek 系")
        for x in ds:
            print("  %-32s %8.4f %7.2f%%"
                  % (x.get("display_name") or x.get("model"),
                     x.get("score") or 0, 100 * (x.get("probability") or 0)))


if __name__ == "__main__":
    sys.exit(main())
