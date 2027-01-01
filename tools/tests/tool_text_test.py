#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent 工具文本降级的离线单测（不联网）。

2027-01-01 实测：上游对非空 `tools` 一律 403 4100406。这里测：
  ① tools 变 user 说明（注入位置在 system 之后、tool_choice=none 的提示）；
  ② 模型正文里的 <tool_call> 能拆成 OpenAI tool_calls（多个块、arguments 是 dict 或串）；
  ③ completion → SSE 行里有 tool_calls 增量、finish_reason=tool_calls、[DONE]。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from api import openai  # noqa: E402

TOOL = {"type": "function", "function": {
    "name": "get_weather", "description": "Get the weather for a city",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}


def t_inject():
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}]
    out = openai.inject_tools_text(msgs, [TOOL], "auto")
    assert [m["role"] for m in out] == ["system", "user", "user"], out
    assert "get_weather" in out[1]["content"] and "<tool_call>" in out[1]["content"]
    assert out[2]["content"] == "hi"
    out2 = openai.inject_tools_text(msgs, [TOOL], "none")
    assert "不要调用任何工具" in out2[1]["content"]
    print("      inject: 说明插在 system 后，tool_choice 生效")


def t_parse():
    text = '先看一下\n<tool_call>{"name":"get_weather","arguments":{"city":"北京"}}</tool_call>\n<tool_call>{"name":"get_weather","arguments":"{\\"city\\":\\"上海\\"}"}</tool_call>'
    calls, rest = openai._parse_tool_text(text)
    assert len(calls) == 2, calls
    assert calls[0]["name"] == "get_weather" and json.loads(calls[0]["arguments"])["city"] == "北京"
    assert calls[1]["arguments"] == '{"city":"上海"}'
    assert rest == "先看一下", repr(rest)
    calls0, rest0 = openai._parse_tool_text("直接回答")
    assert calls0 is None and rest0 == "直接回答"
    print("      parse: 2 个 <tool_call> 块都能拆，正文留前面的话")


def t_apply():
    obj = {"choices": [{"message": {"role": "assistant", "content":
            '<tool_call>{"name":"get_weather","arguments":{"city":"北京"}}</tool_call>'},
            "finish_reason": "stop"}]}
    assert openai.apply_tool_text_result(obj) is True
    ch = obj["choices"][0]
    assert ch["finish_reason"] == "tool_calls"
    tc = ch["message"]["tool_calls"][0]
    assert tc["type"] == "function" and tc["function"]["name"] == "get_weather"
    assert tc["id"].startswith("call_")
    assert ch["message"]["content"] is None
    # 没有 <tool_call> 的回复原样不动
    obj2 = {"choices": [{"message": {"role": "assistant", "content": "普通回答"}, "finish_reason": "stop"}]}
    assert openai.apply_tool_text_result(obj2) is False
    assert obj2["choices"][0]["message"]["content"] == "普通回答"
    print("      apply: 拆出 tool_calls，普通回复不受影响")


def t_sse():
    obj = {"id": "x", "model": "m", "choices": [{"message": {"role": "assistant", "content":
           '<tool_call>{"name":"get_weather","arguments":{"city":"北京"}}</tool_call>'},
           "finish_reason": "stop"}]}
    openai.apply_tool_text_result(obj)
    lines = openai.completion_to_sse(obj)
    blob = b"".join(lines).decode("utf-8", "replace")
    assert blob.count("data: ") == 4, blob
    assert '"tool_calls"' in blob and '"finish_reason": "tool_calls"' in blob
    assert blob.rstrip().endswith("[DONE]")
    print("      sse: tool_calls 增量 + finish + DONE")


def t_dsml():
    text = ('先看下\n<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="bash">\n'
            '<｜｜DSML｜｜ parameter name="command" string="true">ls -la</｜｜DSML｜｜ parameter>\n'
            '<｜｜DSML｜｜ parameter name="limit" string="false">5</｜｜DSML｜｜ parameter>\n'
            '</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>')
    calls, rest = openai._parse_tool_text(text)
    assert len(calls) == 1 and calls[0]["name"] == "bash", calls
    args = json.loads(calls[0]["arguments"])
    assert args["command"] == "ls -la" and args["limit"] == 5, args
    assert rest == "先看下", repr(rest)
    # 半角竖线 + 空正文也能拆
    half = '<||DSML|| calls><||DSML|| invoke name="bash"><||DSML|| parameter name="command" string="true">pwd</||DSML|| parameter></||DSML|| invoke></||DSML|| calls>'
    c2, r2 = openai._parse_tool_text(half)
    assert c2 and json.loads(c2[0]["arguments"])["command"] == "pwd" and r2 == "", (c2, r2)
    # 单竖线变体（实测模型会输出这种）
    one = '<｜DSML｜ calls>\n<｜DSML｜ invoke name="bash">\n<｜DSML｜ parameter name="command" string="true">ls</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>'
    c3, r3 = openai._parse_tool_text(one)
    assert c3 and json.loads(c3[0]["arguments"])["command"] == "ls" and r3 == "", (c3, r3)
    print("      dsml: 全角/半角竖线都能拆，string=false 会按 JSON 解")


def t_bare_json():
    """整条正文是裸 JSON 的工具调用也收下；普通回答里的 JSON 不误伤。"""
    calls, rest = openai._parse_tool_text('{"name":"get_weather","arguments":{"city":"北京"}}')
    assert calls and calls[0]["name"] == "get_weather" and rest == "", (calls, rest)
    calls2, rest2 = openai._parse_tool_text(
        '[{"name":"get_weather","arguments":{"city":"北京"}},'
        '{"name":"get_weather","arguments":{"city":"上海"}}]')
    assert calls2 and len(calls2) == 2 and rest2 == "", (calls2, rest2)
    c3, r3 = openai._parse_tool_text('这是回答 {"name":"x"} 不是工具调用')
    assert c3 is None and r3, (c3, r3)
    print("      bare json: 整条正文是 JSON 才当工具调用")


def t_md_fallback():
    """2027-01-01 新会话实测：模型偶尔写成 ### 工具名 + ```json 代码块，兜底认出来。"""
    text = ('我来查一下。\n\n### bash\n```json\n{"description": "查环境", "command": "pwd"}\n```\n\n'
            '### bash\n```json\n{"description": "第二条", "command": "ls"}\n```\n')
    openai._TOOL_TLS.names = ("bash",)
    try:
        calls, rest = openai._parse_tool_text(text)
        assert calls and len(calls) == 2, calls
        assert calls[0]["name"] == "bash"
        assert json.loads(calls[0]["arguments"])["command"] == "pwd"
        assert calls[1]["name"] == "bash" and json.loads(calls[1]["arguments"])["command"] == "ls"
        assert rest.strip() == "我来查一下。", repr(rest)
        # 不在本次 tools 里的标题不认（防止普通 markdown 被当工具调用）
        calls2, rest2 = openai._parse_tool_text('### 标题\n```json\n{"a":1}\n```')
        assert calls2 is None, calls2
        # 没有设置 names 时不认
        openai._TOOL_TLS.names = ()
        calls3, _ = openai._parse_tool_text(text)
        assert calls3 is None, calls3
        # _tool_mark_pos：识别 ### 工具名 位置
        openai._TOOL_TLS.names = ("bash",)
        assert openai._tool_mark_pos('先看看\n### bash\n```json') == 4
        assert openai._tool_mark_pos('普通文字') == -1
    finally:
        openai._TOOL_TLS.names = ()
    print("      md fallback: ### 工具名 + ```json 代码块可拆，标题不在 tools 里不误伤")


def t_bracket():
    """第三种写法：[工具] 名称 + 每行 `参数: 值`（2027-01-01 新会话实测）。"""
    text = ('我来实际查一下。\n\n[工具] bash\ndescription: 查 dsh 配置\n\n'
            'command: ls -la ~/.dsh | head -40\n\n'
            '[工具] bash\ndescription: 看进程\n\ncommand: ps aux | grep dsh\n')
    openai._TOOL_TLS.names = ("bash",)
    openai._TOOL_TLS.props = {"bash": {"description", "command"}}
    try:
        calls, rest = openai._parse_tool_text(text)
        assert calls and len(calls) == 2, calls
        a0 = json.loads(calls[0]["arguments"])
        assert a0["description"] == "查 dsh 配置", a0
        assert a0["command"] == "ls -la ~/.dsh | head -40", a0
        assert json.loads(calls[1]["arguments"])["command"] == "ps aux | grep dsh"
        assert rest.strip() == "我来实际查一下。", repr(rest)
        # 名字不在 tools 里 / 参数名对不上：不认
        openai._TOOL_TLS.names = ("read",)
        c2, _ = openai._parse_tool_text(text)
        assert c2 is None, c2
        openai._TOOL_TLS.names = ("bash",)
        openai._TOOL_TLS.props = {"bash": {"timeoutMs"}}
        c3, _ = openai._parse_tool_text(text)
        assert c3 is None, c3
        # _tool_mark_pos 能定位 [工具] 开头
        openai._TOOL_TLS.names = ("bash",)
        assert openai._tool_mark_pos('先查\n\n[工具] bash\ndescription: x') == 4
    finally:
        openai._TOOL_TLS.names = ()
        openai._TOOL_TLS.props = {}
    print("      bracket: [工具] 名称 + 参数行可拆，名/参数对不上不误伤")


def main():
    for fn in (t_inject, t_parse, t_apply, t_sse, t_dsml, t_bare_json,
               t_md_fallback, t_bracket):
        fn()
    print("tool_text_test: 全过")


if __name__ == "__main__":
    main()
