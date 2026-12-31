"""GitHub OAuth 登录：让用户用自己账号授权，自动拿到他自己的 token。

流程：
  1) start()   生成授权 URL（带 state 防 CSRF），前端跳过去
  2) GitHub 回调 → finish(code, state) 换 access_token
  3) token 写进 config.json 的 qimei_gh_token，后续产指纹就用它

需要的 scope：repo（建仓库/提交文件/release）+ workflow（提交 workflow 文件）
注意：OAuth App 的 client_id / client_secret 由部署者注册；token 永远属于授权用户本人。
"""
import json
import os
import secrets
import time
import urllib.parse
import urllib.request

from cap import ghnet

AUTHORIZE = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
SCOPES = "repo workflow"

# state 临时表：state -> 过期时间（单进程内存，够用）
_STATES = {}
STATE_TTL = 600.0


def _default_client_id():
    """和 github_device 共用的公共 client_id 兜底（老配置没这一项时也能用设备码授权）。"""
    try:
        from cap.github_device import DEFAULT_CLIENT_ID
        return DEFAULT_CLIENT_ID
    except Exception:
        return ""


def _cfg(config=None):
    c = config or {}
    return {
        "client_id": (c.get("github_oauth_client_id") or os.environ.get("GITHUB_OAUTH_CLIENT_ID")
                      or _default_client_id()).strip(),
        "client_secret": (c.get("github_oauth_client_secret") or os.environ.get("GITHUB_OAUTH_CLIENT_SECRET") or "").strip(),
        "redirect": (c.get("github_oauth_redirect") or "http://localhost:8088/admin/github/callback").strip(),
        "scope": (c.get("github_oauth_scope") or SCOPES).strip(),
    }


def status(config=None):
    cfg = _cfg(config)
    return {"ok": bool(cfg["client_id"] and cfg["client_secret"]),
            "client_id": cfg["client_id"][:8] + "…" if cfg["client_id"] else "",
            "redirect": cfg["redirect"], "scope": cfg["scope"],
            "reason": "" if (cfg["client_id"] and cfg["client_secret"]) else "未配置 github_oauth_client_id / client_secret"}


def _gc():
    now = time.time()
    for k in [k for k, v in _STATES.items() if v < now]:
        _STATES.pop(k, None)


def start(config=None):
    """返回 GitHub 授权地址（前端直接跳转）。"""
    cfg = _cfg(config)
    if not cfg["client_id"]:
        raise RuntimeError("未配置 github_oauth_client_id")
    _gc()
    state = secrets.token_urlsafe(16)
    _STATES[state] = time.time() + STATE_TTL
    q = urllib.parse.urlencode({
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect"],
        "scope": cfg["scope"],
        "state": state,
        "allow_signup": "true",
    })
    return AUTHORIZE + "?" + q, state


def finish(config=None, code="", state=""):
    """用回调里的 code 换 token，返回 {ok, token, login, scopes}。"""
    cfg = _cfg(config)
    if not (cfg["client_id"] and cfg["client_secret"]):
        return {"ok": False, "reason": "未配置 OAuth client_id / client_secret"}
    exp = _STATES.pop(state, 0)
    if not exp or exp < time.time():
        return {"ok": False, "reason": "state 无效或已过期（请重新点登录）"}
    if not code:
        return {"ok": False, "reason": "回调里没有 code"}
    body = urllib.parse.urlencode({
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "code": code,
        "redirect_uri": cfg["redirect"],
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST")
    req.add_header("Accept", "application/json")
    try:
        with ghnet.urlopen(req, timeout=30, config=config) as r:
            data = json.loads(r.read().decode())
    except Exception as e:
        msg = str(e)
        return {"ok": False, "reason": "换取 token 失败：%s%s" % (msg[:160], ghnet.net_hint(msg))}
    if data.get("error"):
        return {"ok": False, "reason": "GitHub 返回错误：%s (%s)"
                % (data.get("error_description") or data.get("error"), data.get("error_uri") or "")}
    tok = data.get("access_token") or ""
    if not tok:
        return {"ok": False, "reason": "没拿到 access_token：%s" % json.dumps(data)[:160]}
    scope = data.get("scope") or ""
    # 查登录名
    login = ""
    try:
        ureq = urllib.request.Request("https://api.github.com/user")
        ureq.add_header("Authorization", "Bearer " + tok)
        with ghnet.urlopen(ureq, timeout=20, config=config) as r:
            login = (json.loads(r.read().decode()) or {}).get("login") or ""
    except Exception:
        pass
    return {"ok": True, "token": tok, "login": login, "scopes": scope}


if __name__ == "__main__":
    print(json.dumps(status(), ensure_ascii=False))
