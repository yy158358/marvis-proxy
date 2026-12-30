#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端产指纹模块的离线单测（不联网、不需要 token）。

只测纯逻辑：配置解析、workflow YAML 生成、binpack 打包、仓库名规范校验。
真跑 GitHub Actions 那种依赖外网的路径不在 CI 里测。
"""
import json
import os
import re
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from cap import qimei_cloud as qc


def t(name, fn):
    try:
        fn()
        print("[ok] %s" % name)
        return 0
    except AssertionError as e:
        print("[FAIL] %s -> %s" % (name, e))
        return 1
    except Exception as e:
        print("[FAIL] %s -> %s: %s" % (name, type(e).__name__, str(e)[:120]))
        return 1


def case_default_repo_empty():
    """DEFAULT_REPO 必须是空 —— 不能预置任何人的仓库。"""
    assert qc.DEFAULT_REPO == "", "DEFAULT_REPO 应为空，实际 %r" % qc.DEFAULT_REPO


def case_cfg_reads_token():
    cfg = qc._cfg({"qimei_gh_repo": "a/b", "qimei_gh_token": "T", "qimei_gh_wf": "w.yml"})
    assert cfg["repo"] == "a/b", cfg
    assert cfg["token"] == "T", cfg
    assert cfg["wf"] == "w.yml", cfg


def case_workflow_yaml_shape():
    w = qc.WORKFLOW_YML
    for k in ("workflow_dispatch", "runs-on: windows-latest", "bins-pack.tgz", "grab.py"):
        assert k in w, "workflow 里缺 %r" % k
    # 不能出现任何人的仓库名
    assert "yy158358" not in w, "workflow 里不该有具体仓库名"


def case_grab_py_shape():
    g = qc.GRAB_PY
    for k in ("beacon_wrapper.dll", "beacon_get_qimei", "Q36_RESULT="):
        assert k in g, "grab.py 里缺 %r" % k


def case_native_need_list():
    assert len(qc.NATIVE_NEED) == 5, qc.NATIVE_NEED
    for n in qc.NATIVE_NEED:
        assert n.endswith((".dll", ".node")), n


def case_build_binpack():
    """有原生库目录时应能打出合法 tar，且包含 grab.py。"""
    d = tempfile.mkdtemp(prefix="nb-")
    for n in qc.NATIVE_NEED:
        open(os.path.join(d, n), "wb").write(b"x" * 1024)
    out = os.path.join(d, "pack.tgz")
    path, missing = qc.build_binpack(out_path=out, native_dir=d)
    assert path, "打包失败 missing=%s" % missing
    with tarfile.open(path) as tf:
        names = tf.getnames()
    assert "grab.py" in names, names
    for n in qc.NATIVE_NEED:
        assert n in names, "包里缺 %s" % n


def case_find_local_native_returns_tuple():
    d, missing = qc.find_local_native()
    assert isinstance(d, str)
    assert isinstance(missing, list)


def case_status_without_token():
    st = qc.status({"qimei_gh_repo": "", "qimei_gh_token": ""})
    assert "ok" in st, st


def main():
    bad = 0
    bad += t("DEFAULT_REPO 为空（不预置他人仓库）", case_default_repo_empty)
    bad += t("配置解析", case_cfg_reads_token)
    bad += t("workflow YAML 形状（无硬编码仓库名）", case_workflow_yaml_shape)
    bad += t("grab.py 形状", case_grab_py_shape)
    bad += t("NATIVE_NEED 列表", case_native_need_list)
    bad += t("binpack 打包", case_build_binpack)
    bad += t("find_local_native 返回元组", case_find_local_native_returns_tuple)
    bad += t("无 token 时 status 不抛异常", case_status_without_token)
    print("\n==== 结果：%s ====" % ("全过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
