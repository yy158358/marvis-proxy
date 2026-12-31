#!/usr/bin/env python3
"""config.json 模板合并的回归测试：补缺、不覆盖、记删除、幂等。

    python3 tools/tests/config_merge_test.py        # 0 = 全过
    python3 tools/tests/config_merge_test.py -v     # 顺带打印每次合并的日志

只碰临时目录，不动仓库里的 config.json / config.example.json。
"""

import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import serve  # noqa: E402

_TMP = []
VERBOSE = "-v" in sys.argv[1:]


def _dir():
    d = tempfile.mkdtemp(prefix="cfgmerge.")
    _TMP.append(d)
    return d


def _run(d, tpl, cur=None):
    """在目录 d 里放模板（和当前配置），跑一次 _ensure_config，返回合并后的配置。"""
    with open(os.path.join(d, "config.example.json"), "w", encoding="utf-8") as f:
        json.dump(tpl, f, ensure_ascii=False)
    if cur is not None:
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False)
    old_root = serve.ROOT
    old_env = os.environ.pop("MARVIS_CONFIG", None)
    serve.ROOT = d
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            serve._ensure_config()
    finally:
        serve.ROOT = old_root
        if old_env is not None:
            os.environ["MARVIS_CONFIG"] = old_env
    if VERBOSE:
        sys.stdout.write(buf.getvalue())
    with open(os.path.join(d, "config.json"), encoding="utf-8") as f:
        return json.load(f)


CASES = []


def case(fn):
    CASES.append(fn)
    return fn


@case
def fresh_file_is_created_from_template(d):
    """没有 config.json：按模板生成，并带上 _template / _known / _removed。"""
    out = _run(d, {"port": 8088, "host": "127.0.0.1"})
    assert out["port"] == 8088 and out["host"] == "127.0.0.1", out
    assert out.get("_template") and out.get("_known") == ["host", "port"], out
    assert out.get("_removed") == [], out


@case
def missing_key_is_added(d):
    """模板有、配置没有的键：补进去。"""
    tpl = {"port": 8088, "host": "127.0.0.1", "new_key": "v"}
    out = _run(d, tpl, {"port": 9999})
    assert out["new_key"] == "v", out
    assert out["port"] == 9999, "用户已有的值被覆盖了: %r" % out


@case
def existing_value_is_never_overwritten(d):
    """同名键用户改过（哪怕改成空串）：一律不动。"""
    tpl = {"port": 8088, "admin_token": "abc"}
    out = _run(d, tpl, {"port": 8088, "admin_token": ""})
    assert out["admin_token"] == "", out


@case
def user_removed_key_stays_removed(d):
    """用户删掉（且上次模板里有）的键：记进 _removed，升级不再补回来。"""
    tpl1 = {"a": 1, "b": 2, "c": 3}
    out = _run(d, tpl1, dict(tpl1))
    assert out.get("_removed") == []
    cur = dict(out)
    cur.pop("b")                              # 用户手动删了 b
    out2 = _run(d, tpl1, cur)
    assert "b" not in out2, out2
    assert out2.get("_removed") == ["b"], out2


@case
def template_new_key_is_added_but_removed_skipped(d):
    """模板加了新键 → 补进去；用户删过的那个仍然不回来。"""
    tpl1 = {"a": 1, "b": 2}
    cur = _run(d, tpl1, dict(tpl1))
    cur.pop("b")
    cur = _run(d, tpl1, cur)                  # b 进 _removed
    tpl2 = {"a": 1, "b": 2, "c": 3}
    out = _run(d, tpl2, cur)
    assert out.get("c") == 3, out
    assert "b" not in out, out
    assert out.get("_removed") == ["b"], out


@case
def second_run_is_idempotent(d):
    """模板没变时再跑一次：不重写、不产生备份。"""
    tpl = {"a": 1, "b": 2}
    _run(d, tpl, dict(tpl))
    path = os.path.join(d, "config.json")
    before = os.stat(path).st_mtime_ns
    bak_before = [n for n in os.listdir(d) if ".bak." in n]
    _run(d, tpl, None)                        # 不改 config.json，再跑
    assert os.stat(path).st_mtime_ns == before, "第二轮又写盘了"
    assert [n for n in os.listdir(d) if ".bak." in n] == bak_before, "第二轮又产生备份了"


@case
def backup_is_written_before_merge(d):
    """有改动时先落一份 config.json.bak.<时间戳>，内容就是合并前的。"""
    tpl = {"a": 1, "b": 2}
    _run(d, tpl, {"a": 1})
    baks = [n for n in os.listdir(d) if n.startswith("config.json.bak.")]
    assert len(baks) == 1, os.listdir(d)
    old = json.load(open(os.path.join(d, baks[0]), encoding="utf-8"))
    assert old == {"a": 1}, old


def main():
    ok = 0
    bad = 0
    for fn in CASES:
        d = _dir()
        try:
            fn(d)
            ok += 1
            print("  ok   %s" % fn.__name__)
        except AssertionError as e:
            bad += 1
            print("  FAIL %s: %s" % (fn.__name__, e))
        except Exception as e:  # noqa: BLE001
            bad += 1
            print("  ERR  %s: %r" % (fn.__name__, e))
    for d in _TMP:
        shutil.rmtree(d, ignore_errors=True)
    print("\n%d ok, %d failed" % (ok, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
