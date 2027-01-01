#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""输入校验单测（离线，不起真实服务、不碰真库）。

2027-01-01 审查发现两处「合法 JSON 但形状不对」的输入漏到 AttributeError /
ValueError，被外层兜成 500「服务内部错误」：
  · POST /v1/chat/completions  body 是 [] / "abc" / 123（合法 JSON，但不是对象）
  · POST /admin/accounts/abc/use （账号 id 不是数字）

这里用 Handler 的桩实例（不绑定 socket）跑 do_POST，断言回来的是 400。
"""
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import serve  # noqa: E402

# CI 干净 checkout 里没有 models.json（本地文件、不进仓库），do_POST 开头会调
# refresh_models() 读它。这里换成桩，让测试不依赖工作区里的本地文件。
serve.refresh_models = lambda ctx: ctx.get("models")


def _handler(path, body=b"", admin_token=""):
    """极简 Handler 桩：只够 do_POST 走到解析 / 响应那一步，_json 换成记录器。"""
    h = serve.Handler.__new__(serve.Handler)
    h.path = path
    h.headers = {"Content-Length": str(len(body))}
    h.rfile = io.BytesIO(body)
    h._body_read = False
    # Handler.ctx 是只读 property（读 self.server.ctx），所以挂一个假 server
    h.server = types.SimpleNamespace(
        ctx={"config": {"admin_token": admin_token, "max_body_bytes": 1024},
             "models": None, "tasks": None})
    seen = []

    def _json(status, obj, extra_headers=None, cache="no-store"):
        seen.append((status, obj))
        return None

    h._json = _json
    return h, seen


def t_body_rejects_non_object():
    """合法 JSON 但不是对象 → 400 invalid_body；对象照常返回 dict。"""
    for raw in (b"[]", b'"abc"', b"123", b"true", b"null"):
        h, _ = _handler("/v1/chat/completions", raw)
        try:
            h._body()
        except serve.openai_api.ApiError as e:
            assert e.status == 400 and e.code == "invalid_body", (raw, e.status, e.code)
        else:
            raise AssertionError("应该拒掉：%r" % raw)
    h, _ = _handler("/v1/chat/completions", b'{"model":"x"}')
    assert isinstance(h._body(), dict), "对象应正常返回 dict"
    # 非法 JSON 仍然走原来的 bad_json
    h, _ = _handler("/v1/chat/completions", b"{bad")
    try:
        h._body()
    except serve.openai_api.ApiError as e:
        assert e.status == 400 and e.code == "bad_json", (e.status, e.code)
    else:
        raise AssertionError("非法 JSON 应 400")
    print("      _body: 非对象 → 400 invalid_body，非法 JSON → bad_json，对象正常")


def t_chat_non_object_400():
    """OpenAI 聊天入口收 [] → 400（不是 500）。"""
    h, seen = _handler("/v1/chat/completions", b"[]")
    h.do_POST()
    assert seen, "do_POST 没有回响应"
    status, obj = seen[-1]
    assert status == 400, (status, obj)
    assert obj["error"]["code"] == "invalid_body", obj
    assert "JSON 对象" in obj["error"]["message"], obj
    print("      /v1/chat/completions 非对象 body → 400 invalid_body")


def t_messages_non_object_400():
    """/v1/messages 收 [] → 400，错误体走 Anthropic 形状。"""
    h, seen = _handler("/v1/messages", b"[]")
    h.do_POST()
    assert seen, "do_POST 没有回响应"
    status, obj = seen[-1]
    assert status == 400, (status, obj)
    assert obj.get("type") == "error" and "JSON 对象" in obj["error"]["message"], obj
    print("      /v1/messages 非对象 body → 400（Anthropic 错误体）")


def t_admin_bad_account_id_400():
    """POST /admin/accounts/<非数字>/use → 400 带人话，不是 500。"""
    h, seen = _handler("/admin/accounts/abc/use")
    h.do_POST()
    assert seen, "do_POST 没有回响应"
    status, obj = seen[-1]
    assert status == 400, (status, obj)
    assert "账号 id 要是数字" in obj.get("error", ""), obj
    print("      /admin/accounts/abc/use → 400「账号 id 要是数字」")


def main():
    for fn in (t_body_rejects_non_object, t_chat_non_object_400,
               t_messages_non_object_400, t_admin_bad_account_id_400):
        fn()
    print("input_validation_test: 全过")


if __name__ == "__main__":
    main()
