# -*- coding: utf-8 -*-
"""GitHub 出站请求的统一入口（github_device / github_oauth / qimei_cloud 共用）。

为什么要单独一个：urllib 默认只认「系统代理 / 环境变量」。国内网络直连 github.com
经常超时（WinError 10060）或被重置（WinError 10054），而浏览器能开往往是因为
浏览器自己配了代理。这里多给一条路：config.json 的 `github_proxy`
（或环境变量 HTTPS_PROXY / HTTP_PROXY / ALL_PROXY）。配了就走代理，没配就和
urllib.request.urlopen 一模一样。

只支持 http/https 代理（`http://127.0.0.1:7890` 这种）；socks 代理需要 PySocks，
这里不处理。
"""
import os
import urllib.request

_OPENER = None
_OPENER_KEY = ""


def proxy_of(config=None):
    """代理地址：config.github_proxy > HTTPS_PROXY > HTTP_PROXY > ALL_PROXY（大小写都认）。"""
    c = config or {}
    v = (c.get("github_proxy") or "").strip()
    if v:
        return v
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        v = (os.environ.get(k) or "").strip()
        if v:
            return v
    return ""


def urlopen(req, timeout=60, config=None):
    """和 urllib.request.urlopen 一样用；配了代理就走代理。"""
    px = proxy_of(config)
    if not px:
        return urllib.request.urlopen(req, timeout=timeout)
    global _OPENER, _OPENER_KEY
    if _OPENER is None or _OPENER_KEY != px:
        _OPENER = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": px, "https": px}))
        _OPENER_KEY = px
    return _OPENER.open(req, timeout=timeout)


def net_hint(msg):
    """把 Windows 的联网错误翻成一句人话（带怎么配代理）；不是网络错就返回 ""。"""
    m = str(msg or "")
    if "10060" in m:
        return ("（连不上 GitHub · 连接超时。网络连不通 github.com 时需代理：设环境变量 HTTPS_PROXY，"
                "或 config.json 里填 github_proxy 比如 http://127.0.0.1:7890，改完重启服务）")
    if "10054" in m:
        return ("（连不上 GitHub · 连接被重置。多为网络封锁：设环境变量 HTTPS_PROXY，"
                "或 config.json 里填 github_proxy 比如 http://127.0.0.1:7890，改完重启服务）")
    if "timed out" in m.lower() or "TimeoutError" in m:
        return ("（连不上 GitHub · 连接超时。网络连不通 github.com 时需代理：设环境变量 HTTPS_PROXY，"
                "或 config.json 里填 github_proxy 比如 http://127.0.0.1:7890，改完重启服务）")
    if "getaddrinfo" in m or "Name or service not known" in m or "Temporary failure in name resolution" in m:
        return "（DNS 解析不了 github.com：检查网络/DNS，或配代理 github_proxy）"
    return ""
