# -*- coding: utf-8 -*-
"""官方调用方式出票通道（uskey_official）—— 6.5 KB 极简 Official.exe 常驻宿主。

调用链（我们自己的代码）：
    LoadLibrary(beacon_napi.node)
    → beacon_init("0WIN06Y06DKV1IUQ", "1.60.3800.108")
    → beacon_set_common_params(仓库空模板 5 字段：A153/q36/login_openid/guid/timestamp，按账号动态注入)
    → beacon_set_login_identity(openid, "Marvis")
    → ctx = getter(base + 0x7c040)
    → beacon_get_uskey(ctx, bus_info, out, 4096)

宿主是 tools/official_runtime/Official.exe：我们自己用 C# 写的极简 .NET 程序（约 6.5 KB，
随仓库分发），AssemblyFileVersion = 1.60.3800.108。beacon SDK 会读宿主 exe 的 FileVersion
写进票里，与官方一致票才被上游接受（HTTP 200）。

官方原生二进制（beacon_napi.node / qimei.dll / qimei_napi.node / VC++ 运行库）不随仓库
提交或打包，只在本地工作目录 tools/official_runtime/win32-native/ 存在。首次用到时由
_ensure_native() 从本机已安装的官方 Marvis 客户端
（<盘>:\\Program Files\\Tencent\\Marvis\\Application\\<ver>\\win32-native）自动复制进来；
也可以用环境变量 MARVIS_OFFICIAL_NATIVE 显式指定来源目录。

每个账号一份常驻 worker（`--loop` 模式：stdin 逐行 bus_info → stdout 逐行 ticket），
初始化只做一次；单票稳态约 0.3 ms。原 100 MB 的 node 宿主已弃用。

"""
import atexit
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
RUNTIME = os.path.join(TOOLS, "official_runtime")
EXE = os.path.join(RUNTIME, "Official.exe")
COMMON = os.path.join(TOOLS, "official_common_params.json")
LOCAL_NATIVE = os.path.join(RUNTIME, "win32-native")

# 官方客户端随安装包分发的原生二进制：不随仓库提交/打包，运行时自动复制到 LOCAL_NATIVE。
NATIVE_FILES = (
    "beacon_napi.node",    # 官方 beacon SDK（NAPI addon）：beacon_init / beacon_set_* / beacon_get_uskey
    "qimei.dll",           # QIMEI SDK（beacon 内部会加载）
    "qimei_napi.node",     # QIMEI 的 NAPI 封装
    "msvcp140.dll",        # VC++ 2015–2022 x64 运行库（qimei.dll / qimei_napi.node 依赖）
    "vcruntime140.dll",
    "vcruntime140_1.dll",
)
# 体积下限：只认真正的二进制，避免把 0 字节或占位文件当依赖（约为实际大小的 1/4 ~ 1/2）。
_MIN_SIZE = {
    "beacon_napi.node": 1024 * 1024,
    "qimei.dll": 512 * 1024,
    "qimei_napi.node": 16 * 1024,
    "msvcp140.dll": 256 * 1024,
    "vcruntime140.dll": 64 * 1024,
    "vcruntime140_1.dll": 16 * 1024,
}

_lock = threading.Lock()
_workers = {}          # key=(qimei,openid,guid) -> {"proc":Popen, "lock":Lock}
_BASE_COMMON = None
_copy_lock = threading.Lock()
_last_probe = [0.0]    # 上次自动复制尝试的时间；失败后冷却一会儿，免得每次 /health 都扫盘
_PROBE_COOLDOWN = 15.0


def _load_common():
    """读仓库内的空模板：只有 5 个动态字段（A153 / q36 / login_openid / guid / timestamp）。

    模板不含任何真实指纹或设备画像（值全是 ""）；这些值在 ``_common_path()`` 里按账号
    （qimei36 / openid / guid）与当前时间注入。实测 beacon SDK 只用这 5 个字段就能出票
    （其它 63 个设备画像字段为空的情况下三账号探活均 200），所以无需任何设备画像文件。
    """
    global _BASE_COMMON
    if _BASE_COMMON is None:
        with open(COMMON, encoding="utf-8") as f:
            _BASE_COMMON = json.load(f)
    return _BASE_COMMON


def _file_ok(path, name=None):
    """文件存在且达到体积下限。"""
    try:
        if not os.path.isfile(path):
            return False
        minimum = _MIN_SIZE.get(name or os.path.basename(path), 1)
        return os.path.getsize(path) >= minimum
    except OSError:
        return False


def _missing_native(d=None):
    """LOCAL_NATIVE（或指定目录）里还缺哪些官方原生文件。"""
    d = d or LOCAL_NATIVE
    return [n for n in NATIVE_FILES if not _file_ok(os.path.join(d, n), n)]


def _source_dirs():
    """可能含有官方原生文件的目录（只当复制来源，不在原地运行）。

    顺序：环境变量显式指定（MARVIS_OFFICIAL_NATIVE / MARVIS_NATIVE_DIR）
          > 本机各盘已安装的官方 Marvis 客户端 / MarvisData 组件目录
          （由 cap/autoconfig._marvis_app_dirs() 统一扫描）。
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    out = []

    def add(p):
        if not p:
            return
        try:
            p = os.path.abspath(os.path.expanduser(str(p).strip().strip('"')))
        except Exception:
            return
        if os.path.isdir(p) and p not in out:
            out.append(p)

    for env in ("MARVIS_OFFICIAL_NATIVE", "MARVIS_NATIVE_DIR"):
        raw = (os.environ.get(env) or "").strip()
        if raw:
            for part in raw.split(os.pathsep):
                add(part)
    try:
        from cap import autoconfig as _ac
        for p in _ac._marvis_app_dirs():
            add(p)
    except Exception:
        pass
    # 有些安装方式只有 MarvisData 组件目录这一份
    for d in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        add(os.path.join("%s:%s" % (d, os.sep), "Program Files", "Tencent", "MarvisData",
                         "Component", "Marvis", "Marvis", "win32-native"))
    return out


def _ensure_native(force_probe=False):
    """保证本地工作目录 tools/official_runtime/win32-native/ 下官方原生文件齐全。

    缺失的从本机官方 Marvis 客户端自动复制（官方二进制不随仓库分发）。
    返回 True 表示已齐；找不到来源 / 复制失败返回 False（不抛异常）。
    force_probe=True 忽略失败冷却，立即重新扫描来源。
    """
    if not _missing_native():
        return True
    with _copy_lock:
        missing = _missing_native()
        if not missing:
            return True
        now = time.time()
        if not force_probe and (now - _last_probe[0]) < _PROBE_COOLDOWN:
            return False
        _last_probe[0] = now
        try:
            os.makedirs(LOCAL_NATIVE, exist_ok=True)
        except OSError:
            return False
        local_norm = os.path.normcase(os.path.abspath(LOCAL_NATIVE))
        for src in _source_dirs():
            if os.path.normcase(src) == local_norm:
                continue
            for name in list(missing):
                s = os.path.join(src, name)
                if not _file_ok(s, name):
                    continue
                dst = os.path.join(LOCAL_NATIVE, name)
                tmp = "%s.%d.tmp" % (dst, os.getpid())
                try:
                    shutil.copyfile(s, tmp)
                    if os.path.getsize(tmp) != os.path.getsize(s):
                        raise IOError("size mismatch after copy")
                    os.replace(tmp, dst)   # 原子替换：不会留下半截 DLL
                except Exception:
                    try:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    except OSError:
                        pass
                    continue
                missing.remove(name)
            if not missing:
                return True
        return False


def _native_dir():
    """本地工作目录里的官方原生二进制目录；不齐时先自动从本机客户端复制。"""
    if _missing_native():
        _ensure_native()
    return LOCAL_NATIVE if not _missing_native() else ""


def native_status():
    """排障用：本地目录状态 + 缺失项 + 可用的复制来源。"""
    _ensure_native()
    return {
        "dir": LOCAL_NATIVE,
        "complete": not _missing_native(),
        "present": [n for n in NATIVE_FILES if _file_ok(os.path.join(LOCAL_NATIVE, n), n)],
        "missing": _missing_native(),
        "sources": _source_dirs(),
    }


def ready():
    """通道是否具备：极简 exe（应 <10MB）、模板、官方原生二进制（缺则自动复制到本地）。"""
    try:
        return (os.path.exists(EXE) and os.path.exists(COMMON)
                and bool(_native_dir()) and os.path.getsize(EXE) < 10 * 1024 * 1024)
    except OSError:
        return False


def _worker_key(qimei, openid, guid):
    return (qimei or "", openid or "", guid or "")


def _common_path(qimei, openid, guid):
    cp = dict(_load_common())
    if qimei:
        cp["A153"] = qimei
        cp["q36"] = qimei
    if openid:
        cp["login_openid"] = openid
    if guid:
        cp["guid"] = guid
    cp["timestamp"] = str(int(time.time() * 1000))
    h = hashlib.md5(("%s|%s|%s" % (qimei or "", openid or "", guid or "")).encode()).hexdigest()[:12]
    path = os.path.join(RUNTIME, "_common_%s.json" % h)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cp, f, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        pass
    return path, (openid or cp.get("login_openid", ""))


def _get_worker(qimei, openid, guid):
    key = _worker_key(qimei, openid, guid)
    with _lock:
        w = _workers.get(key)
        if w is not None and w["proc"].poll() is None:
            return w
        cpath, eff_openid = _common_path(qimei, openid, guid)
        p = subprocess.Popen(
            [EXE, _native_dir(), cpath, eff_openid, "--loop"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1)
        w = {"proc": p, "lock": threading.Lock(), "key": key}
        _workers[key] = w
        return w


def mint(bus_info, qimei=None, openid="", guid="", timeout=20):
    """按官方调用序列出一张票。失败返回 ""。"""
    if not bus_info or not ready():
        return ""
    try:
        w = _get_worker(qimei, openid, guid)
    except Exception:
        return ""
    with w["lock"]:
        try:
            p = w["proc"]
            if p.poll() is not None:
                raise RuntimeError("worker dead")
            p.stdin.write(bus_info + "\n")
            p.stdin.flush()
            line = p.stdout.readline()
            t = (line or "").strip()
            if not t:
                raise RuntimeError("empty ticket")
            return t
        except Exception:
            try:
                w["proc"].kill()
            except Exception:
                pass
            with _lock:
                _workers.pop(w.get("key"), None)
            return ""


def stats():
    """诊断：当前活跃 worker 数。"""
    return {"workers": len([w for w in _workers.values() if w["proc"].poll() is None])}


def _cleanup():
    with _lock:
        for w in _workers.values():
            try:
                w["proc"].kill()
            except Exception:
                pass
        _workers.clear()


atexit.register(_cleanup)


if __name__ == "__main__":
    # 诊断 / 手动补齐：python cap\uskey_official.py
    _ok = _ensure_native(force_probe=True)
    _st = native_status()
    _st["ready"] = ready()
    print(json.dumps(_st, ensure_ascii=False, indent=2))
    sys.exit(0 if _ok else 1)
