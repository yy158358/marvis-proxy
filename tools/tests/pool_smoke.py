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

        def t_auto_assigns_free():
            write_pool(tmp, "qimei36_pool_pc.json", [Q_TAKEN, Q_FREE])
            p = make_pool(tmp, [{"id": 1, "qimei36": Q_TAKEN}, {"id": 2, "qimei36": ""}])
            p._auto_qimei36(2)
            assert p.store.accounts[1]["qimei36"] == Q_FREE, "应跳过被占用的值，分到空闲那枚"

        def t_auto_skips_global():
            write_pool(tmp, "qimei36_pool_pc.json", [Q_G, Q_FREE])
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}], global_qimei=Q_G)
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == Q_FREE, "池里与全局同值的那枚不该再分给账号"

        def t_auto_empty_pool():
            write_pool(tmp, "qimei36_pool_pc.json", [Q_TAKEN])
            p = make_pool(tmp, [{"id": 1, "qimei36": Q_TAKEN}, {"id": 2, "qimei36": ""}])
            p._auto_qimei36(2)
            assert p.store.accounts[1]["qimei36"] == "", "池空时应留空，交给人工填"

        def t_auto_missing_pool():
            bad = os.path.join(tmp, "qimei36_pool_pc.json")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("{ 这不是 json")
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}])
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == "", "坏池文件应被忽略"
            os.remove(bad)
            p2 = make_pool(tmp, [{"id": 1, "qimei36": ""}])
            p2._auto_qimei36(1)
            assert p2.store.accounts[0]["qimei36"] == "", "缺池文件应被忽略"

        def t_auto_disabled():
            write_pool(tmp, "qimei36_pool_pc.json", [Q_FREE])
            p = make_pool(tmp, [{"id": 1, "qimei36": ""}], auto=False)
            p._auto_qimei36(1)
            assert p.store.accounts[0]["qimei36"] == "", "关掉开关就不该分配"

        def t_auto_swallows_store_error():
            write_pool(tmp, "qimei36_pool_pc.json", [Q_FREE])
            cfg = {"auto_qimei36": True, "data_dir": tmp, "marvis_qimei36": Q_G}
            for store, label in ((FakeStore([{"id": 1, "qimei36": ""}], fail_x=True), "写库失败"),
                                 (FakeStore([{"id": 1, "qimei36": ""}], fail_q1=True), "读库失败")):
                p = Pool(store, cfg)
                p._auto_qimei36(1)              # 关键：不应抛出去（账号此时已入库）
                assert store.accounts[0]["qimei36"] == "", "%s 时应保持为空" % label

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
            ("_auto_qimei36 从池里分空闲值", t_auto_assigns_free),
            ("_auto_qimei36 把全局值算作占用", t_auto_skips_global),
            ("_auto_qimei36 池空时留空", t_auto_empty_pool),
            ("_auto_qimei36 池文件缺失/损坏不崩", t_auto_missing_pool),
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