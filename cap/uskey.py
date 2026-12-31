# -*- coding: utf-8 -*-
"""uskey 票据（Ual-Access-MarvisExt.uskey）的产出。

## 这是什么

上游 `POST /v1/chat/completions` 校验请求头里的 `uskey`。它是一段由
Beacon SDK 依据**设备侧材料**与**本次请求上下文**算出的不透明票据
（base64 后约 504 字符），每次请求都要重新生成。

## 通道

1. **official（Windows，当前唯一实际可用的通道）**：`cap/uskey_official.py`。
   调用官方 Marvis 客户端的 beacon SDK（`beacon_napi.node` + `qimei.dll`）现算票。
   官方原生二进制不随仓库分发，首次使用时从本机官方客户端自动复制到
   `tools/official_runtime/win32-native/`（首次出票自动复制，不需要手工干预）。
   `Official.exe` 是我们自写的极简宿主，随仓库分发。
2. **pure**：`cap/uskey_pure.py`，纯 Python 实现，不加载 DLL、不需要 node。
   218 精简票内嵌的 qimei36 与请求头 MarvisExt.qimei36 用**同一枚**：即调用方传进来的
   qimei（账号级 qimei36，没传才退回全局 config.marvis_qimei36），头和票一致。
3. **local**：Android 的本机 `.so`（`cap/uskey_local.py` + `tools/bionic_shim/`），
   只在 POSIX 上可用。
4. **qemu**：x86_64 Linux 上用 qemu-user 跑 aarch64 的 local 垫片（`cap/uskey_qemu.py`）。
5. **phone**：手机上的 bionic 垫片单跑（`tools/bionic_shim/_mint_one.py`）。

（原 `ctypes`（beacon_wrapper.dll）与 `node`（beacon_napi.node + node.exe）两条
Windows 通道已移除：实测不可用。）

各通道缺资产时只会返回 ""，不抛异常。Windows 上默认（auto）优先 pure：票内 qimei 用
调用方传入的那枚、与请求头一致；official 的票内 qimei 恒为本机值（config.marvis_qimei36），
只作兜底。POSIX 上是 local → pure → qemu → phone → official。

## 用法

    from cap import uskey
    uskey.available()                        # 是否有任一出票通道就绪
    uskey.mint(bus_info, guid, openid, "6", qimei=qimei)  # 出票，失败返回 ""
    uskey.status()                           # 各通道探测结果（/health 用）
    uskey.set_backend("official")            # 强制指定（测试/诊断用）
"""
import json
import os
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ── 出票后端选择 ─────────────────────────────────────────────────────────────
# auto   : 按 _AUTO_ORDER 依次试，任一成功即用（默认）。
#          **默认优先 pure（纯 Python）**：official 出票时票内两处 qimei 恒为本机值
#          （config.marvis_qimei36 —— 官方 SDK 不认传进去的 A153/q36），会和请求头
#          MarvisExt.qimei36（账号级 qimei36）对不上；pure 的票内 qimei 就是调用方
#          传进来的那枚，头和票同一个值，而且零依赖（不需要原生库）。
#            Windows：pure → official → local → qemu → phone
#            POSIX  ：local → pure → qemu → phone → official
# official: 官方调用方式（Official.exe 常驻 worker）—— 票内 qimei 恒本机值，只作兜底
# pure   : 纯 Python（cap.uskey_pure），零依赖；默认首选
# local  : 本机 .so（Android 版 libqimei，见 cap/uskey_local.py）
# qemu   : x86_64 Linux 上用 qemu-user 跑 aarch64 的 local 垫片（cap/uskey_qemu.py）
# phone  : 手机 bionic 垫片单跑（tools/bionic_shim/_mint_one.py）
# 可用环境变量 MARVIS_USKEY_BACKEND 覆盖，也可用 config.json 的 uskey_backend 覆盖。
BACKENDS = ("auto", "official", "pure", "local", "phone", "qemu")
_BACKEND = "auto"
_FORCED = ""            # set_backend() 强设值，优先级最高
_PURE = None            # cap.uskey_pure，懒加载
_PURE_ERR = ""
_LOCAL = None           # cap.uskey_local，懒加载
_LOCAL_ERR = ""

# 各后端最近一次成败，给 /health 看
_LAST = {"official": None, "pure": None, "local": None, "qemu": None}

# auto 模式的通道顺序（mint() 与 status() 共用这一份）。按平台各排一份：
#   Windows 上 **pure 打头** —— 原因就是票内 qimei：
#     · official 出票：票内两处 qimei 恒为本机值 config.marvis_qimei36（官方 SDK 行为，
#       与传进 common 的 A153/q36 无关）→ 和请求头里账号自己的 qimei36 对不上；
#     · pure 出票：票内 qimei = 调用方传入的那枚（见 _mint_pure）→ 头票一致。
#   所以 Windows 上默认优先 pure，official 只当兜底。
#   POSIX 保持原顺序（local 真机 .so 票最接近客户端，pure 次之）。
#   想固定某一条就把 uskey_backend 设成通道名。
#   Windows：pure → official → local → qemu → phone（后三个 Windows 上恒不可用）
#   POSIX  ：local → pure → qemu → phone → official
if os.name == "nt":
    _AUTO_ORDER = ("pure", "official", "local", "qemu", "phone")
else:
    _AUTO_ORDER = ("local", "pure", "qemu", "phone", "official")

# 出票结果缓存（同一 bus_info+qimei 复用票）。只缓存成功的票。
_CACHE = {}
_CACHE_MAX = 64
_LOCK = threading.Lock()


def _qemu_mod():
    """惰性导入 cap/uskey_qemu.py（x86_64 Linux 的 qemu-user 通道）。"""
    global _QM
    try:
        return _QM
    except NameError:
        pass
    try:
        from cap import uskey_qemu as m
        _QM = m
        return m
    except Exception:
        _QM = None
        return None


def _qemu_ready():
    m = _qemu_mod()
    try:
        return bool(m and m.available())
    except Exception:
        return False


def _mint_qemu(bus_info, guid="", qimei=None):
    """qemu-user 通道出票（x86_64 宿主跑 aarch64 小程序）。失败返回 ""。"""
    m = _qemu_mod()
    if m is None:
        _note("qemu", False)
        return ""
    try:
        t = m.mint(bus_info, guid=guid or "", qimei=qimei)
        _note("qemu", bool(t))
        return t or ""
    except Exception:
        _note("qemu", False)
        return ""


def _phone_ready():
    """phone 通道是否可用：存在 tools/bionic_shim/_mint_one.py 且 /tmp/ukshim 里有垫片。"""
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return (os.path.exists(os.path.join(root, "tools", "bionic_shim", "_mint_one.py"))
                and os.path.isdir("/tmp/ukshim"))
    except Exception:
        return False


def _mint_phone(bus_info, openid="", guid=""):
    """手机文件夹里的 Python 出票：子进程跑 tools/bionic_shim/_mint_one.py（干净进程，避免符号冲突）。"""
    try:
        import subprocess, os as _os, sys as _sys
        root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
        script = _os.path.join(root, "tools", "bionic_shim", "_mint_one.py")
        env = dict(_os.environ)
        env["LD_LIBRARY_PATH"] = "/tmp/ukshim"
        pr = subprocess.run([_sys.executable, script, openid or "", guid or ""],
                            input=(bus_info or "").encode(), capture_output=True,
                            env=env, timeout=15)
        t = (pr.stdout or b"").decode(errors="ignore").strip()
        ok = len(t) > 100
        _note("phone", ok)
        return t if ok else ""
    except Exception:
        _note("phone", False)
        return ""


def _load_official():
    """官方调用方式通道模块（cap/uskey_official.py）。"""
    try:
        from cap import uskey_official as _uo
        return _uo
    except Exception:
        return None


def _official_ready():
    """official 通道是否就绪（宿主 exe + 模板 + 官方原生二进制）。"""
    mod = _load_official()
    if mod is None:
        return False
    try:
        return bool(mod.ready())
    except Exception:
        return False


def _mint_official(bus_info, guid="", openid="", qimei=None):
    """按官方 Marvis 客户端的调用序列出票：init → setCommonParams → setLoginIdentity → getUskey。

    宿主是自写的 Official.exe（FileVersion 1.60.3800.108，随仓库分发），由
    tools/official_runtime/win32-native/ 下的官方 beacon SDK 现算；票内进程名/宿主
    版本与官方一致，上游认可（HTTP 200）。失败返回 ""。

    注意：这里的票内两处 qimei 恒为本机值 config.marvis_qimei36（官方 SDK 不认传入的
    A153/q36），和请求头的账号 qimei36 对不上 —— 所以默认顺序把 pure 放前面，
    本通道只做兜底。
    """
    mod = _load_official()
    if mod is None or not mod.ready():
        _note("official", False)
        return ""
    try:
        t = mod.mint(bus_info, qimei=qimei, openid=openid, guid=guid)
    except Exception:
        t = ""
    _note("official", bool(t))
    return t or ""


def _load_pure():
    """懒加载纯 Python 出票模块。失败返回 None 并记下原因。

    若被换成 `PUBLIC_STUB = True` 的骨架（能导入但没实现），也按「不可用」处理，
    否则 status() 会误报 pure: True。
    """
    global _PURE, _PURE_ERR
    if _PURE is not None:
        return _PURE
    if _PURE_ERR:
        return None
    try:
        _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _root not in sys.path:
            sys.path.insert(0, _root)
        from cap import uskey_pure as _up
        if getattr(_up, "PUBLIC_STUB", False):
            _PURE_ERR = "公开骨架（未实现），pure 通道不可用"
            return None
        _PURE = _up
        return _PURE
    except Exception as e:
        _PURE_ERR = repr(e)
        return None


def _mint_pure(bus_info, qimei=None):
    """纯 Python 通道：不加载任何 DLL，也不需要 node。失败返回 ""。

    票内 qimei 与请求头 MarvisExt.qimei36 用同一个值：调用方传入的 qimei（账号级
    qimei36）优先；没传时才退回全局 config.marvis_qimei36（resolve_qimei36）。
    这样 pure 出的票和同一请求的头永远对得上。
    """
    mod = _load_pure()
    if mod is None:
        _note("pure", False)
        return ""
    try:
        # 218 字节官方精简格式（352 字符 / 240B payload）。
        # 票内 qimei 与请求头用同一枚：调用方传入的 qimei 优先，没传才退回全局默认。
        tq = qimei or None
        if not tq:
            try:
                tq = mod.resolve_qimei36() or None    # config.marvis_qimei36 / MARVIS_QIMEI36
            except Exception:
                tq = None
        if hasattr(mod, "mint_ticket_218"):
            t = mod.mint_ticket_218(bus_info, qimei36=tq)
        else:
            t = mod.mint_ticket(bus_info, qimei36=tq)
        _note("pure", bool(t))
        return t or ""
    except TypeError:
        # 旧版 pure 模块不认 qimei36：宁可报无票，也不拿错指纹的票充数
        _note("pure", False)
        return ""
    except Exception:
        _note("pure", False)
        return ""


def _load_local():
    """懒加载本机 .so 出票通道（Android 版 libqimei，见 cap/uskey_local.py）。

    这条通道是手机端专属：需要 POSIX + tools/bionic_shim 下那套 .so。
    在 Windows 上 import 会成功、available() 返回 False，
    所以两端共用同一份 cap/uskey.py 也不会互相干扰。
    """
    global _LOCAL, _LOCAL_ERR
    if _LOCAL is not None:
        return _LOCAL
    if _LOCAL_ERR:
        return None
    try:
        from cap import uskey_local as _ul
        _LOCAL = _ul
        return _LOCAL
    except Exception as e:
        _LOCAL_ERR = repr(e)
        return None


def _local_ready():
    """本机 .so 通道当前是否真能出票（资产齐 + qimei36 有值）。"""
    mod = _load_local()
    if mod is None:
        return False
    try:
        return bool(mod.available())
    except Exception:
        return False


def _mint_local(bus_info, guid="", qimei=None):
    """本机 .so 通道：Android 上用 libqimei 出票（332 字符）。失败返回 ""。"""
    mod = _load_local()
    if mod is None:
        _note("local", False)
        return ""
    try:
        t = mod.mint(bus_info, guid=guid or "", qimei=qimei)
        _note("local", bool(t))
        return t or ""
    except Exception:
        _note("local", False)
        return ""


def available():
    """任一出票通道就绪 → True。"""
    return bool(_official_ready() or _load_pure() is not None or _local_ready()
                or _phone_ready() or _qemu_ready())


def status():
    """出票后端状态。

    backend  = 实际会用的通道（按 selected 与各通道可用性算出来的，不是简写）
    selected = 配置值（auto / official / pure / local / phone / qemu）
    detail   = 各通道的探测结果，排障时看这里
    last     = 各通道最近一次出票成败
    """
    sel = backend()
    has_of = _official_ready()
    has_pu = _load_pure() is not None
    has_lo = _local_ready()
    has_ph = _phone_ready()
    has_qe = _qemu_ready()
    qe_detail = {}
    try:
        if _qemu_mod() is not None:
            qe_detail = _qemu_mod().status()
    except Exception:
        qe_detail = {}
    avail = {"official": has_of, "pure": has_pu, "local": has_lo,
             "phone": has_ph, "qemu": has_qe}
    if sel == "auto":
        eff = ""
        for name in _AUTO_ORDER:
            if avail[name]:
                eff = name
                break
    else:
        eff = sel if avail.get(sel) else ""
    return {"ok": any(avail.values()),
            "backend": eff,
            "selected": sel,
            "detail": avail,
            "qemu": qe_detail,
            "pure_err": _PURE_ERR,
            "local_err": _LOCAL_ERR,
            "last": {k: v for k, v in _LAST.items() if v is not None}}


def backend():
    """返回当前生效的出票后端。优先级：set_backend 强设 > 环境变量 > config.json > auto。"""
    global _BACKEND
    if _FORCED in BACKENDS:
        return _FORCED
    env = (os.environ.get("MARVIS_USKEY_BACKEND") or "").strip().lower()
    if env in BACKENDS:
        _BACKEND = env
        return env
    try:
        from core.cfgpath import config_file
        cfg_path = config_file(ROOT)
        if os.path.exists(cfg_path):
            with open(cfg_path, encoding="utf-8") as f:
                v = (json.load(f).get("uskey_backend") or "").strip().lower()
            if v in BACKENDS:
                _BACKEND = v
                return v
    except Exception:
        pass
    return _BACKEND if _BACKEND in BACKENDS else "auto"


def set_backend(name):
    """强行切换后端（测试/诊断用），优先级高于环境变量与 config.json。

    传 None 取消强设，恢复按配置走。
    """
    global _BACKEND, _FORCED
    if name is None:
        _FORCED = ""
        return backend()
    if name not in BACKENDS:
        raise ValueError("未知后端 %r，可选：%s" % (name, ", ".join(BACKENDS)))
    _FORCED = name
    _BACKEND = name
    return _BACKEND


def _note(name, ok):
    """记录某通道最近一次成败，供 /health 展示。"""
    _LAST[name] = bool(ok)


def mint(bus_info, guid="", openid="", login_type="6", timeout=10, qimei=None, skip=()):
    """按 bus_info 出一张票。失败返回 ""（调用方会报 503，不再退回随机 uskey）。

    backend=auto 时按模块级 _AUTO_ORDER 依次试（Windows：pure → official → …；
    POSIX：local → pure → …）；backend 显式指定时只走那一条。Windows 默认把 pure
    排第一：票内 qimei 与请求头同一个值（见 _mint_pure）；official 的票内 qimei
    恒为本机值，只作兜底。

    注意：出票依赖 bus_info / qimei，与 guid / openid / login_type 无关（实测），
    这三个参数保留只为兼容旧调用方。
    """
    if not bus_info:
        return ""
    bk = backend()
    skip = tuple(skip or ())
    # 缓存键带上实际后端与跳过集：热切 uskey_backend、或风控后跳过某通道重试时，
    # 同一 bus_info 不能拿回上一通道的旧票
    key = (bus_info, guid, openid, qimei or "", bk, skip)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        u = ""
        # 显式指定 backend 时只走那一条；但只要调用方给了 skip（= 风控后换通道重试），
        # 就必须退回 _AUTO_ORDER 才能换得动 —— 否则 skip 掉唯一通道就无票可用。
        order = _AUTO_ORDER if (bk == "auto" or skip) else (bk,)
        for name in order:
            if name in skip:
                continue
            if name == "official":
                u = _mint_official(bus_info, guid, openid, qimei)
            elif name == "qemu":
                u = _mint_qemu(bus_info, guid, qimei)
            elif name == "phone":
                u = _mint_phone(bus_info, openid, guid)
            elif name == "local":
                u = _mint_local(bus_info, guid, qimei)
            elif name == "pure":
                u = _mint_pure(bus_info, qimei=qimei)
            if u:
                break
        if not u:
            return ""
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = u
        return u



def usable_channels():
    """当前设备上真正能出票的通道名列表（按 _AUTO_ORDER 顺序）。

    用途：上游 403/4100404 时按这个列表依次跳过、换下一个通道重试。
    只返回实测可用的 —— 不会把 Android 上恒不可用的 official 也算进来。
    """
    try:
        det = (status() or {}).get("detail") or {}
    except Exception:
        det = {}
    return [n for n in _AUTO_ORDER if det.get(n)]


def bus_info(tag, conv, resp, scene, model, nonce, openid):
    """按客户端真实格式拼 bus_info（顺序固定，不要改）。"""
    return "&".join([
        "marvisAgentTag=%s" % (tag or "main"),
        "marvisConversationID=%s" % (conv or ""),
        "marvisResponseID=%s" % (resp or ""),
        "marvisScene=%s" % (scene or "agent_chat"),
        "model=%s" % (model or "main-auto"),
        "nonce=%s" % (nonce or ""),
        "originOpenID=%s" % (openid or ""),
    ])
