#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""风控换通道重试的离线单测（不联网）。

上游回 403/4100404 时，api 层会按「本机真正可用的通道」依次跳过、换下一个重出票
（不换指纹、不换号）。这里测三件最容易写错的事：
  ① usable_channels() 只列实测可用的，不把该平台上恒不可用的算进来
  ② mint(skip=...) 能跳过指定通道，从下一条出票
  ③ skip 让「显式 backend」也退回 _AUTO_ORDER —— 否则 skip 掉唯一通道就无票可用
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from cap import uskey


def t_usable_is_subset_of_order():
    usable = uskey.usable_channels()
    order = list(uskey._AUTO_ORDER)
    assert isinstance(usable, list), usable
    for n in usable:
        assert n in order, "%r 不在 _AUTO_ORDER 里" % n
    print("      可用通道: %s" % (usable or "(无)"))


def t_usable_excludes_platform_dead():
    """Android/Linux 上 official 恒不可用，不该出现在可用列表里。"""
    det = (uskey.status() or {}).get("detail") or {}
    usable = set(uskey.usable_channels())
    for name, ok in det.items():
        if not ok:
            assert name not in usable, "%r 实测不可用却进了 usable" % name


def t_skip_falls_back_to_auto_order():
    """关键回归：显式 backend + skip 时必须还能换通道。

    曾经写成 `for name in (_AUTO_ORDER if bk == "auto" else (bk,))`，
    config 里 uskey_backend=local 时 skip 掉 local 就无票可用，风控重试直接失败。
    """
    src = open("cap/uskey.py", encoding="utf-8").read()
    assert 'order = _AUTO_ORDER if (bk == "auto" or skip) else (bk,)' in src, \
        "mint() 里 skip 没有退回 _AUTO_ORDER，风控换通道会拿不到票"


def t_skip_signature_exists():
    import inspect
    sig = inspect.signature(uskey.mint)
    assert "skip" in sig.parameters, "mint() 缺 skip 参数"


def t_device_passthrough():
    """device.marvis_ext 必须把 skip_channels 透传给 mint。"""
    src = open("cap/device.py", encoding="utf-8").read()
    assert "skip_channels=()" in src, "marvis_ext 缺 skip_channels 参数"
    assert "skip=skip_channels" in src, "marvis_ext 没把 skip_channels 传给 mint"


def t_chat_passthrough():
    """chat.headers / call / stream / open_request 都要透传。"""
    src = open("cap/chat.py", encoding="utf-8").read()
    for fn in ("def headers(", "def call(", "def stream(", "def open_request("):
        i = src.find(fn)
        assert i > 0, "找不到 %s" % fn
        seg = src[i:src.find("\n\n", i)]
        assert "skip_channels" in seg, "%s 缺 skip_channels" % fn


def t_openai_has_channel_retry():
    """api 层要把「换通道」插在「切号」之前。"""
    src = open("api/openai.py", encoding="utf-8").read()
    assert "_try_next_channel" in src, "缺 _try_next_channel"
    assert "risk_rotate_channel" in src, "缺 risk_rotate_channel 开关"
    # 流式与非流式各有一处「先换通道、后切号」
    assert src.count("_try_next_channel(") >= 3, "调用点不足（定义 1 + 流式/非流式各 1）"


def main():
    cases = [
        ("usable_channels 是 _AUTO_ORDER 的子集", t_usable_is_subset_of_order),
        ("usable_channels 排除实测不可用的", t_usable_excludes_platform_dead),
        ("skip 时退回 _AUTO_ORDER（关键回归）", t_skip_falls_back_to_auto_order),
        ("mint 有 skip 参数", t_skip_signature_exists),
        ("device.marvis_ext 透传", t_device_passthrough),
        ("chat 四层透传", t_chat_passthrough),
        ("api 层换通道重试就位", t_openai_has_channel_retry),
    ]
    bad = 0
    for name, fn in cases:
        try:
            fn()
            print("[ok] %s" % name)
        except AssertionError as e:
            print("[FAIL] %s -> %s" % (name, e))
            bad += 1
        except Exception as e:
            print("[FAIL] %s -> %s: %s" % (name, type(e).__name__, str(e)[:100]))
            bad += 1
    print("\n==== 结果：%s ====" % ("全过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
