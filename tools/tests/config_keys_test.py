#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""config.example.json 必须覆盖代码里读到的配置键。

为什么要有：config.example.json 是用户拿到的模板。模板里少一个键，用户部署后
那段功能不会报错、只是静默不生效 —— 这类问题在运行期极难发现。
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)

# 只认「配置对象」上的读取：config.get(...) / cfg.get(...) / self.config.get(...)
PAT = re.compile(r'(?:self\.config|config|cfg|conf)\.get\(\s*["\']([a-z][a-z0-9_]{2,})["\']', re.I)
# 这些是请求体/响应体字典，不是配置
SKIP = {
    "access_token", "refresh_token", "openid", "guid", "appid", "login_type",
    "qimei36", "status", "ms", "msg", "code", "data", "error", "ok", "id",
    "note", "weight", "cooldown", "scope", "expires_in", "created_at",
    "refreshed_at", "config", "arguments", "call_id", "function", "existed",
    "active", "cooling", "expired", "backup", "at", "client_id",
    "client_secret", "appkey", "appkey_source", "external", "defaultModelSelection",
    "disable_parallel_tool_use", "type", "text", "sid", "token", "repo",
}


def collect_used():
    used = set()
    for base in ("cap", "core", "api"):
        for f in sorted(__import__("glob").glob(os.path.join(base, "*.py"))):
            try:
                txt = open(f, encoding="utf-8").read()
            except Exception:
                continue
            for m in PAT.finditer(txt):
                k = m.group(1)
                if k.lower() not in SKIP:
                    used.add(k)
    try:
        txt = open("serve.py", encoding="utf-8").read()
        for m in PAT.finditer(txt):
            k = m.group(1)
            if k.lower() not in SKIP:
                used.add(k)
    except Exception:
        pass
    return used


def main():
    ex = json.load(open("config.example.json", encoding="utf-8"))
    have = set(ex.keys())
    used = collect_used()
    missing = sorted(k for k in used if k not in have)
    if missing:
        print("[FAIL] config.example.json 缺 %d 个键：" % len(missing))
        for k in missing:
            print("   -", k)
        return 1
    print("[ok] config.example.json 覆盖了代码读到的 %d 个配置键" % len(used))
    # 顺便确认我们的新键都在
    ours = ["qimei_gh_repo", "qimei_gh_token", "qimei_gh_wf", "qimei_gh_stage",
            "qimei_cloud_timeout", "github_oauth_client_id", "github_oauth_client_secret",
            "github_oauth_redirect", "github_oauth_scope",
            "auto_qimei36", "auto_qimei36_cloud"]
    lack = [k for k in ours if k not in have]
    if lack:
        print("[FAIL] 缺失新功能键：", lack)
        return 1
    print("[ok] 云端产指纹 / GitHub 授权的 11 个键全部在模板里")
    return 0


if __name__ == "__main__":
    sys.exit(main())
