"""云端产 qimei36：通过 GitHub Actions 让官方 SDK 注册一枚新的合法指纹。

用法：
    from cap import qimei_cloud
    q = qimei_cloud.mint(timeout=240)      # -> "xxxxxxxx...3000xxxxac1e" 或 ""
    st = qimei_cloud.status()              # -> 通道可用性

为什么要在云端产：
    官方 SDK（beacon_wrapper.dll / qimei.dll）只在 Windows 上跑，
    而它注册的设备身份与「本机特征」绑定。每次 workflow 都是全新 runner，
    服务端会把它当成一台新设备，签发一枚新的 qimei36。

配置（config.json 或环境变量）：
    qimei_gh_repo   你的仓库（用户名/仓库名），没有默认值，必须自己填
    qimei_gh_token  GitHub PAT（需要 repo + workflow 权限）；不填则用 gh CLI 的登录态
    qimei_gh_wf     默认 qimei-fast.yml
    qimei_gh_stage  默认 grab3
"""
import json
import os
import re
import subprocess
import time
import zipfile
import io

from cap import ghnet

Q36_RE = re.compile(r'[0-9a-f]{24}[13]0[0-9a-f]{2}[0-9a-f]{8}')

DEFAULT_REPO = ""                        # 必须由部署者填自己的仓库，不预置任何人的
DEFAULT_WF = "qimei-fast.yml"
DEFAULT_STAGE = "grab3"


def _cfg(config=None):
    c = config or {}
    return {
        "repo": (c.get("qimei_gh_repo") or os.environ.get("QIMEI_GH_REPO") or DEFAULT_REPO).strip(),
        "token": (c.get("qimei_gh_token") or os.environ.get("QIMEI_GH_TOKEN") or "").strip(),
        "wf": (c.get("qimei_gh_wf") or os.environ.get("QIMEI_GH_WF") or DEFAULT_WF).strip(),
        "stage": (c.get("qimei_gh_stage") or os.environ.get("QIMEI_GH_STAGE") or DEFAULT_STAGE).strip(),
        # GitHub 出站代理（国内直连 github.com 常 10060/10054）；也可以走 HTTPS_PROXY 环境变量
        "proxy": (c.get("github_proxy") or "").strip(),
    }


def _api(cfg, path, method="GET", body=None, raw=False):
    """调 GitHub API。有 token 走 HTTP；无 token 回退到 gh CLI（本地已登录时）。"""
    url = "https://api.github.com" + path
    if cfg["token"]:
        import urllib.request
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", "Bearer " + cfg["token"])
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Content-Type", "application/json")
        with ghnet.urlopen(req, timeout=30, config={"github_proxy": cfg["proxy"] if "proxy" in cfg else ""}) as r:
            buf = r.read()
            return buf if raw else json.loads(buf.decode("utf-8") or "{}")
    # gh CLI 回退
    cmd = ["gh", "api", path]
    if method != "GET":
        cmd += ["--method", method]
    if raw:
        cmd += ["-H", "Accept: application/vnd.github+json"]
    if body is not None:
        cmd += ["--input", "-"]
    if raw:
        p = subprocess.run(cmd, input=(json.dumps(body).encode() if body is not None else None),
                           capture_output=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError("gh api(raw) 失败: %s" % (p.stderr or b"")[:200])
        return p.stdout
    p = subprocess.run(cmd, input=json.dumps(body) if body is not None else None,
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError("gh api 失败: %s" % (p.stderr or p.stdout)[:200])
    return json.loads(p.stdout or "{}")


def status(config=None):
    cfg = _cfg(config)
    out = {"ok": False, "repo": cfg["repo"], "workflow": cfg["wf"],
           "auth": "token" if cfg["token"] else "gh-cli", "reason": ""}
    try:
        w = _api(cfg, "/repos/%s/actions/workflows/%s" % (cfg["repo"], cfg["wf"]))
        out["ok"] = True
        out["state"] = w.get("state")
    except Exception as e:
        out["reason"] = str(e)[:200]
    return out


def mint(config=None, timeout=180, poll=1.5, verbose=False):
    """触发一次 workflow，等它跑完，从 artifact / 日志里取出新产出的 qimei36。"""
    import datetime
    cfg = _cfg(config)
    repo = cfg["repo"]
    t0 = time.time()
    # 以「触发时刻」为界，只认之后创建的 run
    started_iso = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    def log(*a):
        if verbose:
            print("[cloud]", *a)

    _api(cfg, "/repos/%s/actions/workflows/%s/dispatches" % (repo, cfg["wf"]),
         method="POST", body={"ref": "main", "inputs": {"stage": cfg["stage"]}})
    log("dispatched at", started_iso)

    run_id = 0
    while time.time() - t0 < timeout:
        time.sleep(poll)
        try:
            runs = _api(cfg, "/repos/%s/actions/workflows/%s/runs?per_page=10" % (repo, cfg["wf"]))
        except Exception as e:
            log("list runs fail", e)
            continue
        for r in runs.get("workflow_runs") or []:
            created = r.get("created_at") or ""
            if created >= started_iso:
                run_id = r["id"]
                break
        if not run_id:
            log("no new run yet")
            continue
        st = _api(cfg, "/repos/%s/actions/runs/%d" % (repo, run_id))
        log("run", run_id, st.get("status"), st.get("conclusion"))
        if st.get("status") == "completed":
            q = _extract(cfg, run_id, verbose=verbose)
            log("extract ->", q or "(empty)")
            return q
    return ""


def _extract(cfg, run_id, verbose=False):
    repo = cfg["repo"]
    def log(*a):
        if verbose: print("[extract]", *a)
    # 0) 最快：日志里的 Q36_RESULT=xxx
    try:
        logs = _api(cfg, "/repos/%s/actions/runs/%d/logs" % (repo, run_id), raw=True)
        with zipfile.ZipFile(io.BytesIO(logs)) as z:
            for name in z.namelist():
                try:
                    txt = z.read(name).decode("utf-8", "replace")
                except Exception:
                    continue
                hits = re.findall(r'Q36_RESULT=([0-9a-f]{24}[13]0[0-9a-f]{2}[0-9a-f]{8})', txt)
                if hits:
                    log("Q36_RESULT ->", hits[-1])
                    return hits[-1]
    except Exception as e:
        log("Q36_RESULT path failed:", e)

    # 1) 其次读 artifact
    try:
        arts = _api(cfg, "/repos/%s/actions/runs/%d/artifacts" % (repo, run_id))
        alist = arts.get("artifacts") or []
        log("artifacts:", [(a["id"], a["name"]) for a in alist])
        for a in alist:
            buf = _api(cfg, "/repos/%s/actions/artifacts/%d/zip" % (repo, a["id"]), raw=True)
            log("zip bytes:", len(buf) if buf else 0)
            with zipfile.ZipFile(io.BytesIO(buf)) as z:
                for name in z.namelist():
                    try:
                        txt = z.read(name).decode("utf-8", "replace")
                    except Exception:
                        continue
                    for m in Q36_RE.findall(txt):
                        log("found in", name, "->", m)
                        return m
    except Exception as e:
        log("artifact path failed:", e)
    # 2) 回退：扫日志
    try:
        logs = _api(cfg, "/repos/%s/actions/runs/%d/logs" % (repo, run_id), raw=True)
        with zipfile.ZipFile(io.BytesIO(logs)) as z:
            for name in z.namelist():
                try:
                    txt = z.read(name).decode("utf-8", "replace")
                except Exception:
                    continue
                hits = re.findall(r'q36=([0-9a-f]{24}[13]0[0-9a-f]{2}[0-9a-f]{8}),\s*q36_len=36', txt)
                if hits:
                    return hits[-1]
    except Exception:
        pass
    return ""


if __name__ == "__main__":
    print(json.dumps(status(), ensure_ascii=False))


# ============================ 一键初始化 ============================
# 目标：用户只填「用户名 + token」，其余（仓库 / workflow / release / bins）全部自动建好。

WORKFLOW_YML = """name: qimei-fast
on:
  workflow_dispatch:
    inputs:
      stage:
        description: stage
        default: grab3

jobs:
  grab:
    runs-on: windows-latest
    steps:
      - name: grab
        shell: pwsh
        env:
          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          REPO: ${{ github.repository }}
        run: |
          gh release download v2-bins --repo $env:REPO --pattern bins-pack.tgz --dir . --clobber
          New-Item -ItemType Directory -Force -Path bins | Out-Null
          tar xzf bins-pack.tgz -C bins
          foreach ($f in @('msvcp140.dll','vcruntime140.dll','vcruntime140_1.dll','msvcp140_1.dll','msvcp140_2.dll','concrt140.dll')) {
            $s = Join-Path $env:SystemRoot ('System32\\' + $f)
            if (Test-Path $s) { Copy-Item $s bins\\ -Force }
          }
          python bins\\grab.py
"""

GRAB_PY = '''import ctypes, os, time
BIN = os.path.dirname(os.path.abspath(__file__))
os.add_dll_directory(BIN)
w = ctypes.CDLL(os.path.join(BIN, 'beacon_wrapper.dll'))
w.beacon_init.restype = ctypes.c_int
w.beacon_init.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
w.beacon_init(b'0WIN06Y06DKV1IUQ', b'1.0.0.0')
w.beacon_get_qimei.restype = ctypes.c_int
w.beacon_get_qimei.argtypes = [ctypes.c_char_p, ctypes.c_int]
buf = ctypes.create_string_buffer(256)
q = ''
for _ in range(40):
    time.sleep(0.2)
    ctypes.memset(buf, 0, 256)
    if w.beacon_get_qimei(buf, 256) == 36 and buf.value:
        q = buf.value.decode()
        break
print('Q36_RESULT=%s' % (q or '(none)'), flush=True)
'''

NATIVE_NEED = ["beacon_wrapper.dll", "beacon_napi.node", "beacon_sdk.dll",
               "qimei.dll", "qimei_napi.node"]

# 本机可能装有官方 Marvis 客户端的位置（只读，用于复制原生库）
_NATIVE_PROBE = [
    r"C:\Program Files\Tencent\Marvis\Application",
    r"C:\Program Files (x86)\Tencent\Marvis\Application",
    r"C:\Program Files\Tencent\MarvisData\Component\Marvis\Marvis\win32-native",
]


def find_local_native():
    """在本机找官方原生库目录（Windows 上装了 Marvis 客户端时才有）。返回 (dir, 缺失列表)。

    候选目录顺序：环境变量 → autoconfig._marvis_app_dirs()（各盘 Program Files、
    每用户安装、注册表、递归找 win32-native）→ 旧的 _NATIVE_PROBE 兜底。
    """
    cands = []

    def add(p):
        if p and os.path.isdir(p) and p not in cands:
            cands.append(p)

    for env in ("MARVIS_OFFICIAL_NATIVE", "MARVIS_NATIVE_DIR"):
        raw = (os.environ.get(env) or "").strip()
        if raw:
            for part in raw.split(os.pathsep):
                add(part.strip().strip('"'))
    try:
        from cap import autoconfig as _ac
        for p in _ac._marvis_app_dirs():
            add(p)
    except Exception:
        pass
    for base in _NATIVE_PROBE:
        if not os.path.isdir(base):
            continue
        # <base>\<ver>\win32-native
        try:
            for v in sorted(os.listdir(base), reverse=True):
                add(os.path.join(base, v, "win32-native"))
        except OSError:
            pass
        add(base)
    for d in cands:
        missing = [n for n in NATIVE_NEED if not os.path.isfile(os.path.join(d, n))]
        if not missing:
            return d, []
    return "", NATIVE_NEED


def build_binpack(out_path=None, native_dir=None):
    """把原生库 + grab.py 打成 bins-pack.tgz。没有原生库时返回 (\"\", 缺失列表)。"""
    import tarfile, io
    d = native_dir or find_local_native()[0]
    if not d:
        return "", NATIVE_NEED
    out = out_path or os.path.join(os.getcwd(), "bins-pack.tgz")
    with tarfile.open(out, "w:gz") as tf:
        for n in NATIVE_NEED:
            tf.add(os.path.join(d, n), arcname=n)
        data = GRAB_PY.encode()
        ti = tarfile.TarInfo("grab.py")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    return out, []


def setup(config=None, repo_name="runtime-bins", recreate=False, verbose=False,
          create_repo=False):
    """一键初始化：提交 workflow → 建 release → 上传 bins（仓库需已存在）。

    create_repo=True 时才尝试建仓库（那需要 token 带
    Account permissions → Administration:Read and write；多数 fine-grained PAT 没配，
    会 403，所以默认不建，让用户先手动建一个空私有仓库）。
    """
    cfg = _cfg(config)
    tok = cfg["token"]
    if not tok:
        return {"ok": False, "reason": "未配置 qimei_gh_token（一键初始化必须用 PAT，gh CLI 登录态权限不够）"}
    steps = []

    def log(s):
        steps.append(s)
        if verbose:
            print("[setup]", s)

    # 1) 取登录用户
    me = _api(cfg, "/user")
    owner = me.get("login") or ""
    if not owner:
        return {"ok": False, "reason": "token 无效：拿不到 /user", "steps": steps}
    log("账号：%s" % owner)

    # 支持三种写法：
    #   "runtime-bins"        → <登录用户>/runtime-bins（默认）
    #   "<自己>/my-bins"      → <自己>/my-bins
    #   "<别人>/xxx"          → 拒绝（token 只能操作自己的仓库）
    raw = (repo_name or "").strip().strip("/")
    if "/" in raw:
        own_part, name_part = raw.split("/", 1)
        if own_part.lower() != owner.lower():
            return {"ok": False, "steps": steps, "repo": raw,
                    "reason": "仓库属于 %s，但当前 token 是 %s 的账号 —— 只能用自己的仓库"
                              % (own_part, owner)}
        repo_name = name_part
    repo_name = repo_name or "runtime-bins"
    full = "%s/%s" % (owner, repo_name)
    # 2) 确认仓库存在（默认不自动创建，避免要求 Account 级 Administration 权限）
    exists = True
    try:
        _api(cfg, "/repos/%s" % full)
        log("仓库已存在：%s" % full)
    except Exception:
        exists = False

    if not exists:
        if not create_repo:
            return {"ok": False, "repo": full, "steps": steps, "need_repo": True,
                    "reason": "仓库 %s 不存在。请先在 GitHub 上建一个空的私有仓库（不要勾 README），"
                              "或者用带「Account permissions → Administration: Read and write」"
                              "的 token 再点一次自动创建。" % full}
        try:
            _api(cfg, "/user/repos", method="POST", body={
                "name": repo_name, "private": True, "auto_init": True,
                "description": "qimei36 cloud producer (generated by marvis-proxy)"})
            log("已创建私有仓库：%s" % full)
            time.sleep(2)
        except Exception as e:
            msg = str(e)
            if "403" in msg:
                return {"ok": False, "repo": full, "steps": steps, "need_account_admin": True,
                        "reason": "建仓库被拒绝（403）：这个 token 缺「Account permissions → "
                                  "Administration: Read and write」。改用「先手动建空仓库」的方式"
                                  "就不需要这个权限。"}
            return {"ok": False, "reason": "建仓库失败：%s" % msg[:160], "steps": steps}

    # 3) 提交 workflow + grab.py
    import base64 as _b64

    def put_file(path, content, msg):
        body = {"message": msg, "content": _b64.b64encode(content.encode()).decode()}
        try:
            cur = _api(cfg, "/repos/%s/contents/%s" % (full, path))
            body["sha"] = cur.get("sha")
        except Exception:
            pass
        _api(cfg, "/repos/%s/contents/%s" % (full, path), method="PUT", body=body)

    try:
        put_file(".github/workflows/qimei-fast.yml", WORKFLOW_YML, "ci: add fast producer")
        log("已提交 workflow")
    except Exception as e:
        msg = str(e)
        if "403" in msg or "404" in msg:
            return {"ok": False, "steps": steps, "need_repo_perms": True,
                    "reason": "提交 workflow 被拒绝：这个 token 对该仓库没有 "
                              "Contents: Read and write 权限（fine-grained token 要在 "
                              "Repository permissions → Contents 里开，并且 Repository access 要选中这个仓库）"}
        return {"ok": False, "reason": "提交 workflow 失败：%s" % msg[:160], "steps": steps}

    # 4) 先看 release 里是否已有 bins-pack.tgz —— 有就直接用，不需要本机原生库
    tag = "v2-bins"
    have_bins = False
    try:
        rel = _api(cfg, "/repos/%s/releases/tags/%s" % (full, tag))
        for a in rel.get("assets") or []:
            if a.get("name") == "bins-pack.tgz" and (a.get("size") or 0) > 1024 * 1024:
                have_bins = True
                log("release 里已有 bins-pack.tgz（%.1f MB），跳过上传" % ((a.get("size") or 0) / 1048576.0))
                break
    except Exception:
        pass

    if have_bins:
        return {"ok": True, "repo": full, "steps": steps, "missing_native": [],
                "bins_reused": True, "mode": "reused",
                "message": "仓库里已有原生库，云端产指纹可直接用（这台机器不需要原生库）"}

    # 5) 原生库打包
    pack, missing = build_binpack()
    if not pack:
        log("本机缺原生库：%s" % ",".join(missing))
        return {"ok": False, "repo": full, "steps": steps, "missing_native": missing,
                "mode": "need_native",
                "reason": "这台机器没有原生库，%s 的 release 里也没有 bins-pack.tgz。"
                          "请在装过 Marvis 客户端的那台机器上点一次「一键初始化」（会打包上传），"
                          "之后这台机器就能直接复用。" % full}
    log("已打包 bins：%s" % os.path.basename(pack))

    # 6) 建 release 并上传
    try:
        _api(cfg, "/repos/%s/releases/tags/%s" % (full, tag))
        log("release 已存在：%s" % tag)
    except Exception:
        try:
            _api(cfg, "/repos/%s/releases" % full, method="POST", body={
                "tag_name": tag, "name": "native bins", "body": "qimei native binaries for CI"})
            log("已创建 release：%s" % tag)
        except Exception as e:
            return {"ok": False, "reason": "建 release 失败：%s" % str(e)[:160], "steps": steps}

    # 上传（覆盖同名）
    try:
        rel = _api(cfg, "/repos/%s/releases/tags/%s" % (full, tag))
        for a in rel.get("assets") or []:
            if a.get("name") == "bins-pack.tgz":
                _api(cfg, "/repos/%s/releases/assets/%d" % (full, a["id"]), method="DELETE")
                log("已删除旧 bins-pack.tgz")
        upload_url = "https://uploads.github.com/repos/%s/releases/%d/assets?name=bins-pack.tgz" % (
            full, rel["id"])
        import urllib.request
        data = open(pack, "rb").read()
        req = urllib.request.Request(upload_url, data=data, method="POST")
        req.add_header("Authorization", "Bearer " + tok)
        req.add_header("Content-Type", "application/gzip")
        with ghnet.urlopen(req, timeout=180, config={"github_proxy": cfg["proxy"] if "proxy" in cfg else ""}) as r:
            r.read()
        log("已上传 bins-pack.tgz（%.1f MB）" % (len(data) / 1048576.0))
    except Exception as e:
        return {"ok": False, "reason": "上传 bins 失败：%s" % str(e)[:160], "steps": steps}

    return {"ok": True, "repo": full, "steps": steps, "missing_native": [],
            "bins_reused": False, "mode": "uploaded",
            "message": "已打包本机原生库并上传，之后任何设备都能复用"}

