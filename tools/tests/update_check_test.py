#!/usr/bin/env python3
"""更新提醒（/admin/update）的离线单测：版本号比较 + 缓存命中 + 失败退避。

不联网：全部用 data/update_check.json 的缓存喂 update_info()。
"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from api import admin  # noqa: E402


def _ctx(d):
    return {"data_dir": d, "config": {}}


def _write(d, obj):
    with open(os.path.join(d, "update_check.json"), "w", encoding="utf-8") as f:
        json.dump(obj, f)


def case_ver_key():
    """版本号按数字段比较：v0.4.10 > v0.4.9（不能按字符串比）。"""
    assert admin._ver_key("v0.4.10") > admin._ver_key("v0.4.9"), admin._ver_key("v0.4.10")
    assert admin._ver_key("0.4.8") == (0, 4, 8)
    assert admin._ver_key("") == (0,)


def case_same_version_no_update():
    d = tempfile.mkdtemp()
    _write(d, {"at": time.time(), "latest": "v" + admin.VERSION, "url": "u"})
    r = admin.update_info(_ctx(d))
    assert r["ok"] and r["has_update"] is False, r
    assert r["current"] == admin.VERSION, r


def case_newer_version_has_update():
    d = tempfile.mkdtemp()
    _write(d, {"at": time.time(), "latest": "v99.0.0", "url": "https://example/x"})
    r = admin.update_info(_ctx(d))
    assert r["ok"] and r["has_update"] is True, r
    assert r["latest"] == "v99.0.0" and r["url"] == "https://example/x", r


def case_stale_cache_after_fail_still_reports():
    """缓存过期但最近失败过：不打 GitHub，用旧缓存（stale=True）仍能提醒。"""
    d = tempfile.mkdtemp()
    _write(d, {"at": 0, "fail_at": time.time(), "err": "boom", "latest": "v99.0.0"})
    r = admin.update_info(_ctx(d))
    assert r["ok"] is True and r["stale"] is True and r["has_update"] is True, r


def case_fail_without_cache_no_update():
    """没缓存 + 刚失败过：不打 GitHub，直接返回 ok=False，前端静默。"""
    d = tempfile.mkdtemp()
    _write(d, {"at": 0, "fail_at": time.time(), "err": "timeout"})
    r = admin.update_info(_ctx(d))
    assert r["ok"] is False and r["has_update"] is False, r
    assert "timeout" in r["error"], r


CASES = [case_ver_key, case_same_version_no_update, case_newer_version_has_update,
         case_stale_cache_after_fail_still_reports, case_fail_without_cache_no_update]


def main():
    ok = bad = 0
    for fn in CASES:
        try:
            fn()
            ok += 1
            print("  ok   %s" % fn.__name__)
        except AssertionError as e:
            bad += 1
            print("  FAIL %s: %s" % (fn.__name__, e))
        except Exception as e:  # noqa: BLE001
            bad += 1
            print("  ERR  %s: %r" % (fn.__name__, e))
    print("\n%d ok, %d failed" % (ok, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
