"""GitHub Device Flow（设备码授权）：用户只输 8 位码，不用给密码，也不用回调地址。

流程：
  start()  → POST /login/device/code 拿 {device_code, user_code, verification_uri, interval}
  展示给用户：「打开 verification_uri，输入 user_code」
  poll()   → POST /login/oauth/access_token（grant_type=device_code）轮询，
             用户授权后返回 access_token

前置：OAuth App 里要勾上「Enable Device Flow」。
"""
import json
import os
import secrets
import time
import urllib.parse
import urllib.request

from cap import ghnet

DEVICE_CODE_URL = "https://github.com/login/device/code"
TOKEN_URL = "https://github.com/login/oauth/access_token"
SCOPES = "repo workflow"

# 作者注册的公共 OAuth App：Device Flow 只需要 client_id（公开标识，不需要 secret）。
# config.json 里没填（比如老版本生成的配置）时用这个兜底，开箱即用。
DEFAULT_CLIENT_ID = "Ov23lilUfbwhn8EQ3rsS"

# 进行中的轮询：sid -> {device_code, interval, expires_at, next_at, client_id, client_secret}
_SESSIONS = {}
_TTL = 1800.0


def _cfg(config=None):
    c = config or {}
    return {
        "client_id": (c.get("github_oauth_client_id") or os.environ.get("GITHUB_OAUTH_CLIENT_ID") or DEFAULT_CLIENT_ID).strip(),
        "client_secret": (c.get("github_oauth_client_secret") or os.environ.get("GITHUB_OAUTH_CLIENT_SECRET") or "").strip(),
        "scope": (c.get("github_oauth_scope") or SCOPES).strip(),
    }


def status(config=None):
    cfg = _cfg(config)
    ok = bool(cfg["client_id"])
    return {"ok": ok, "scope": cfg["scope"],
            "reason": "" if ok else "未配置 github_oauth_client_id（Device Flow 不需要 client_secret）"}


def _post(url, fields, timeout=60, config=None):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Accept", "application/json")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    # 走 ghnet：config.github_proxy / HTTPS_PROXY 配了代理就用代理（直连 github 常 10060/10054）
    with ghnet.urlopen(req, timeout=timeout, config=config) as r:
        return json.loads(r.read().decode() or "{}")


def start(config=None):
    """向 GitHub 申请设备码，返回给前端展示。"""
    cfg = _cfg(config)
    if not cfg["client_id"]:
        return {"ok": False, "reason": "未配置 github_oauth_client_id"}
    try:
        d = _post(DEVICE_CODE_URL, {"client_id": cfg["client_id"], "scope": cfg["scope"]},
                  timeout=60, config=config)
    except Exception as e:
        msg = str(e)
        return {"ok": False, "reason": "申请设备码失败：%s%s" % (msg[:160], ghnet.net_hint(msg))}
    if d.get("error"):
        return {"ok": False, "reason": "GitHub 返回：%s（OAuth App 里要勾选 Enable Device Flow）"
                % (d.get("error_description") or d.get("error"))}
    sid = secrets.token_urlsafe(12)
    now = time.time()
    _SESSIONS[sid] = {
        "device_code": d.get("device_code"),
        "interval": int(d.get("interval") or 5),
        "expires_at": now + float(d.get("expires_in") or 900),
        "next_at": now,
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
    }
    return {"ok": True, "sid": sid,
            "user_code": d.get("user_code"),
            "verification_uri": d.get("verification_uri") or "https://github.com/login/device",
            "expires_in": d.get("expires_in"),
            "interval": _SESSIONS[sid]["interval"]}


def poll(config=None, sid=""):
    """轮询一次。返回 {ok,state:'pending'|'done'|'expired', token?, login?}"""
    s = _SESSIONS.get(sid)
    if not s:
        return {"ok": False, "state": "expired", "reason": "会话不存在或已过期"}
    now = time.time()
    if now > s["expires_at"]:
        _SESSIONS.pop(sid, None)
        return {"ok": False, "state": "expired", "reason": "设备码已过期，请重新获取"}
    if now < s["next_at"]:
        return {"ok": True, "state": "pending", "retry_after": round(s["next_at"] - now, 1)}

    fields = {"client_id": s["client_id"], "device_code": s["device_code"],
              "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}
    if s.get("client_secret"):
        fields["client_secret"] = s["client_secret"]
    try:
        d = _post(TOKEN_URL, fields, config=config)
    except Exception as e:
        return {"ok": False, "state": "pending", "reason": "轮询失败：%s%s"
                % (str(e)[:120], ghnet.net_hint(str(e)))}

    err = d.get("error")
    if err == "authorization_pending":
        s["next_at"] = now + s["interval"]
        return {"ok": True, "state": "pending"}
    if err == "slow_down":
        s["interval"] = int(d.get("interval") or s["interval"] + 5)
        s["next_at"] = now + s["interval"]
        return {"ok": True, "state": "pending", "reason": "slow_down"}
    if err == "expired_token":
        _SESSIONS.pop(sid, None)
        return {"ok": False, "state": "expired", "reason": "设备码已过期"}
    if err == "access_denied":
        _SESSIONS.pop(sid, None)
        return {"ok": False, "state": "denied", "reason": "用户拒绝了授权"}
    if err:
        s["next_at"] = now + s["interval"]
        return {"ok": True, "state": "pending", "reason": err}

    tok = d.get("access_token") or ""
    if not tok:
        s["next_at"] = now + s["interval"]
        return {"ok": True, "state": "pending"}
    _SESSIONS.pop(sid, None)
    login = ""
    try:
        req = urllib.request.Request("https://api.github.com/user")
        req.add_header("Authorization", "Bearer " + tok)
        with ghnet.urlopen(req, timeout=20, config=config) as r:
            login = (json.loads(r.read().decode()) or {}).get("login") or ""
    except Exception:
        pass
    return {"ok": True, "state": "done", "token": tok, "login": login, "scopes": d.get("scope") or ""}


if __name__ == "__main__":
    print(json.dumps(status({}), ensure_ascii=False))
