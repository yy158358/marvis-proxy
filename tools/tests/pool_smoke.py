# -*- coding: utf-8 -*-
"""账号池指纹逻辑的 smoke test：真值池分配 + 停用后的 rotate/wait 行为。

    python3 tools/tests/pool_smoke.py

不碰真实数据库：全部走内存 FakeStore + 临时 data_dir。
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from core.pool import Pool  # noqa: E402

Q_A = "a" * 36          # 账号 #1 已占
Q_G = "b" * 36          # 全局值
Q_FREE = "c" * 36       # 池里空闲的那枚
Q_TAKEN = "d" * 36      # 池里但已被账号占用

RESULTS = []


class FakeStore(object):
    """只实现 pool.py 用到的三个查询/写入。"""

    def __init__(self, accounts, fail_x=False, fail_q1=False):
        self.accounts = [dict(a) for a in accounts]
        self.fail_x = fail_x            # 模拟写库失败
        self.fail_q1 = fail_q1          # 模拟读库失败

    def q1(self, sql, params=()):
        if self.fail_q1:
            raise RuntimeError("database is locked")
        # _auto_qimei36 用它数「除自己外还有几个号」，决定走本机值还是云端
        if "COUNT(*)" in sql.upper():
            other = params[0] if params else None
            n = len([a for a in self.accounts if a["id"] != other])
            return {"n": n}
        if "FROM accounts WHERE id" in sql:
            for a in self.accounts:
                if a["id"] == params[0]:
                    return dict(a)
        return None

    def q(self, sql, params=()):
        if "SELECT qimei36 FROM accounts" in sql:
            return [{"qimei36": a.get("qimei36", "")} for a in self.accounts]
        return []

    def x(self, sql, params=()):
        if self.fail_x:
            raise RuntimeError("disk I/O error")
        if "UPDATE accounts SET qimei36" in sql:
            for a in self.accounts:
                if a["id"] == params[1]:
                    a["qimei36"] = params[0]
        return 1

    def conn(self):
        raise NotImplementedError("smoke test 不给连接")


def check(name, fn):
    try:
        fn()
        RESULTS.append((True, name))
        print("ok   %s" % name)
    except AssertionError as e:
        RESULTS.append((False, name))
        print("FAIL %s%s" % (name, ("  ← " + str(e)) if str(e) else ""))
    except Exception as e:
        RESULTS.append((False, name))
        print("FAIL %s  ← 异常 %r" % (name, e))


def make_pool(tmpdir, accounts, global_qimei=Q_G, auto=True):
    cfg = {"auto_qimei36": auto, "data_dir": tmpdir}
    if global_qimei:
        cfg["marvis_qimei36"] = global_qimei
    return Pool(FakeStore(accounts), cfg)


def write_pool(tmpdir, name, values):
    with open(os.path.join(tmpdir, name), "w", encoding="utf-8") as f:
        json.dump({"items": [{"qimei36": v} for v in values]}, f)


def main():
    with tempfile.TemporaryDirectory() as tmp:

        def t_rotate_returns_empty():
            p = make_pool(tmp, [{"id": 1, "qimei36": Q_A}])
            assert p.rotate_qimei36(1) == "", "rotate_qimei36 应返回空串"
            assert p.rotate_qimei36(999) == "", "不存在的账号也应返回空串而不是抛异常"

        def t_wait_reads_db():
            p = make_pool(tmp, [{"id": 1, "qimei36": Q_A}, {"id": 2, "qimei36": ""}])
            assert p.wait_qimei36(1) == Q_A, "应读到账号自己的指纹"
            assert p.wait_qimei36(2) == "", "空指纹应返回空串"
            assert p.wait_qimei36(123) == "", "不存在的账号应返回空串"

        def t_auto_keeps_existing():
            store_accounts = [{"id": 1, "qimei36": Q_A}]
            write_pool(tmp, "qimei36_pool_pc.json", [Q_FREE])
            p = make_pool(tmp, store_accounts)
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == Q_A, "重新登录不该换设备指纹"

        def t_auto_first_account_uses_local():
            """首台设备（池里没有别的号）→ 直接用本机全局指纹，秒回。"""
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}], global_qimei=Q_G)
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == Q_G, \
                "首号应直接拿本机全局值，实际 %r" % p.store.accounts[0]["qimei36"]

        def t_auto_second_account_goes_cloud():
            """已有别的号 → 不进池子，投递云端队列（异步）。"""
            p = make_pool(tmp, [{"id": 1, "qimei36": Q_A}, {"id": 2, "qimei36": ""}],
                          global_qimei=Q_G)
            p._auto_qimei36(2)
            # 立刻返回：账号 2 还是空，但已排进队列
            assert p.store.accounts[1]["qimei36"] == "", \
                "第二台应异步产，不该同步写值"
            st = p.qimei36_task(2)
            assert st.get("state") in ("pending", "idle", "done", "failed"), st

        def t_auto_first_without_local_goes_cloud():
            """首台设备但本机没配全局值 → 退回云端队列。"""
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}], global_qimei="")
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == "", \
                "本机无值时首号应保持为空并走云端"

        def t_auto_cloud_unavailable_no_crash():
            """云端通道不可用（没有 token/仓库）时不得抛异常，账号保持为空。"""
            p = make_pool(tmp, [{"id": 1, "qimei36": Q_A}, {"id": 2, "qimei36": ""}],
                          global_qimei=Q_G)
            p._auto_qimei36(2)          # 关键：不应抛出去
            assert p.store.accounts[1]["qimei36"] == "", "云端不可用时应留空"

        def t_auto_disabled():
            write_pool(tmp, "qimei36_pool_pc.json", [Q_FREE])
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}], auto=False)
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == "", "关掉开关就不该分配"

        def t_auto_swallows_store_error():
            """读/写库出错都不能把加号带崩（账号此时已入库）。

            写库失败 → 指纹没落库，账号保持为空（合理）。
            读库失败 → 数不到「已有几个号」，按首台设备处理、用本机全局值；
                       写进去也无害，关键是**不能抛异常**。
            """
            cfg = {"auto_qimei36": True, "data_dir": tmp, "marvis_qimei36": Q_G}
            # 写库失败：不该抛，保持为空
            st1 = FakeStore([{"id": 1, "qimei36": ""}], fail_x=True)
            Pool(st1, cfg)._auto_qimei36(1)
            assert st1.accounts[0]["qimei36"] == "", "写库失败时应保持为空"
            # 读库失败：不该抛；按首号降级用本机值（写入成功，不算错）
            st2 = FakeStore([{"id": 1, "qimei36": ""}], fail_q1=True)
            Pool(st2, cfg)._auto_qimei36(1)
            assert st2.accounts[0]["qimei36"] in ("", Q_G), \
                "读库失败时不该写入意外值，实际 %r" % st2.accounts[0]["qimei36"]

        def t_pool_value_shape():
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}])
            write_pool(tmp, "qimei36_pool_pc.json", [Q_FREE])
            got = p._pick_from_pool()
            assert got is not None, "有池文件时应挑得出值"
            q, src = got
            assert len(q) == 36 and all(c in "0123456789abcdef" for c in q), "值形状不对：%r" % q
            assert src == "qimei36_pool_pc.json", "应报告来源池文件名，实际 %r" % src

        for name, fn in [
            ("rotate_qimei36 恒返回空串", t_rotate_returns_empty),
            ("wait_qimei36 直接读库", t_wait_reads_db),
            ("_auto_qimei36 不覆盖已有指纹", t_auto_keeps_existing),
            ("_auto_qimei36 首号用本机全局值", t_auto_first_account_uses_local),
            ("_auto_qimei36 第二个起走云端队列", t_auto_second_account_goes_cloud),
            ("_auto_qimei36 首号无本机值走云端", t_auto_first_without_local_goes_cloud),
            ("_auto_qimei36 云端不可用不崩", t_auto_cloud_unavailable_no_crash),
            ("_auto_qimei36 关开关时不分配", t_auto_disabled),
            ("_auto_qimei36 读/写库失败不冒泡", t_auto_swallows_store_error),
            ("_pick_from_pool 值形状与来源", t_pool_value_shape),
        ]:
            check(name, fn)

    ok = sum(1 for r in RESULTS if r[0])
    bad = len(RESULTS) - ok
    print("\n%d ok, %d failed" % (ok, bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())