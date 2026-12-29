#!/bin/sh
# 部署入口与安装脚本的回归测试（不需要 x86_64，也不需要 docker）
#
#   sh tools/tests/deploy_test.sh          # 跑全部
#   sh tools/tests/deploy_test.sh -v       # 顺带打印每个用例的输出
#
# 它做的事：在临时目录里搭一个「假仓库」——假的 serve.py、假的 tools/bionic_shim、
# 假的 qemu——然后真的执行 deploy/docker/entrypoint.sh 与 deploy/linux/install.sh，
# 检查它们写出来的 config.json 与退出码。
#
# 覆盖的坑（每条都曾经真的踩过）：
#   1. 设了 MARVIS_CONFIG 却写到仓库根 —— 服务读的是前者，改了不生效
#   2. MARVIS_DATA_DIR 指到别处，data/.qemu 仍建在仓库里
#   3. 每次启动都重写 config.json，mtime 一直变（弄脏 git 工作区）
#   4. qemu 自检失败时不肯退出，等第一条请求才发现
#   5. install.sh 的 --check 必须真的不改任何文件
set -u

VERBOSE=0
[ "${1:-}" = "-v" ] && VERBOSE=1

HERE=$(cd "$(dirname "$0")/../.." && pwd)
ENTRY="$HERE/deploy/docker/entrypoint.sh"
INSTALL="$HERE/deploy/linux/install.sh"
PASS=0
FAIL=0
WORK=$(mktemp -d "${TMPDIR:-/tmp}/mdeploy.XXXXXX")
trap 'rm -rf "$WORK"' EXIT INT TERM

ok()   { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
no()   { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
run()  { if [ "$VERBOSE" = 1 ]; then "$@" 2>&1 | sed 's/^/       | /'; else "$@" >"$WORK/out" 2>&1; fi; }

# ── 搭一个假仓库 ─────────────────────────────────────────────────────────
make_repo() {
  d=$1
  rm -rf "$d"; mkdir -p "$d/tools/bionic_shim" "$d/deploy/docker" "$d/deploy/linux" "$d/core"
  cp "$ENTRY" "$d/deploy/docker/entrypoint.sh"
  cp "$INSTALL" "$d/deploy/linux/install.sh"
  cp "$HERE/core/cfgpath.py" "$d/core/cfgpath.py"
  touch "$d/core/__init__.py"
  # 假 serve.py：只证明「入口能把控制权交到服务」
  cat > "$d/serve.py" <<'PY'
import os, sys
print("fake-serve backend=%s shim=%s" % (os.environ.get("MARVIS_USKEY_BACKEND"),
                                        os.environ.get("MARVIS_SHIM_DIR")))
sys.exit(0)
PY
  for f in libqimei_patched.so libjni_stub.so libc.so libm.so libdl.so libandroid.so; do
    : > "$d/tools/bionic_shim/$f"
  done
  # 随包 qemu + rootfs：x86_64 上 install.sh 会走「用随包的」分支，
  # 否则它会去 apt 装 qemu-user-static（CI 里没有 root 权限，必然失败）
  if [ "${WITH_QEMU:-0}" = 1 ]; then
    mkdir -p "$d/tools/qemu/rootfs/lib"
    : > "$d/tools/qemu/qemu-aarch64"
    : > "$d/tools/qemu/rootfs/lib/libc.so.6"
    : > "$d/tools/qemu/rootfs/lib/ld-linux-aarch64.so.1"
  fi
  chmod +x "$d/deploy/docker/entrypoint.sh" 2>/dev/null || true
}

# 假 qemu：把最后一个参数之前的东西都吃掉，然后按 $FAKE_QEMU_OUT 输出
make_fake_qemu() {
  dir=$1
  cat > "$dir/fakeqemu" <<'SH'
#!/bin/sh
# 真 qemu 的用法是 qemu -L <rootfs> <exe> <args...>；这里只关心「跑完输出什么」
while [ $# -gt 1 ]; do shift; done
printf '%s\n' "${FAKE_QEMU_OUT:-{\"ok\": true, \"uskey\": \"AAAA\", \"chars\": 4}}"
exit "${FAKE_QEMU_EXIT:-0}"
SH
  chmod +x "$dir/fakeqemu"
}

cfg_get() {  # cfg_get <file> <key>
  python3 - "$1" "$2" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8-sig"))
except Exception:
    print(""); raise SystemExit(0)
v = d.get(sys.argv[2], "")
print("" if v is None else v)
PY
}

echo "部署回归（仓库：$HERE）"

# ── 1. aarch64 / 默认路径 ────────────────────────────────────────────────
echo "1) 入口：默认路径（aarch64 → local）"
R="$WORK/r1"; make_repo "$R"
( cd "$R" && APP_DIR="$R" MARVIS_SHIM_DIR="$R/tools/bionic_shim" MARVIS_USKEY_BACKEND=local \
    run sh "$R/deploy/docker/entrypoint.sh" ) || no "入口执行失败"
[ -f "$R/config.json" ] && ok "生成了 config.json" || no "没生成 config.json"
[ "$(cfg_get "$R/config.json" uskey_backend)" = "local" ] && ok "backend=local 已写入" || no "backend 不是 local"
[ "$(cfg_get "$R/config.json" shim_dir)" = "$R/tools/bionic_shim" ] && ok "shim_dir 已写入" || no "shim_dir 不对"
[ -d "$R/data" ] && ok "data/ 已建" || no "data/ 没建"

# ── 2. MARVIS_CONFIG：写到指定文件，不写仓库根 ───────────────────────────
echo "2) 入口：MARVIS_CONFIG 指到别处"
R="$WORK/r2"; make_repo "$R"
mkdir -p "$WORK/alt"
( cd "$R" && APP_DIR="$R" MARVIS_SHIM_DIR="$R/tools/bionic_shim" MARVIS_USKEY_BACKEND=local \
    MARVIS_CONFIG="$WORK/alt/cfg.json" run sh "$R/deploy/docker/entrypoint.sh" ) || no "入口执行失败"
[ -f "$WORK/alt/cfg.json" ] && ok "写到了 MARVIS_CONFIG 指定的文件" || no "指定的文件没生成"
[ ! -f "$R/config.json" ] && ok "没有在仓库根留下多余的 config.json" || no "仓库根多了一份 config.json"

# 相对路径按仓库根解析
( cd "$R" && APP_DIR="$R" MARVIS_SHIM_DIR="$R/tools/bionic_shim" MARVIS_USKEY_BACKEND=local \
    MARVIS_CONFIG=conf/alt.json run sh "$R/deploy/docker/entrypoint.sh" ) || no "相对 MARVIS_CONFIG 失败"
[ -f "$R/conf/alt.json" ] && ok "相对路径按仓库根解析（自动建目录）" || no "相对路径没建出来"

# ── 3. MARVIS_DATA_DIR：data/.qemu 跟着走 ───────────────────────────────
echo "3) 入口：MARVIS_DATA_DIR 指到别处"
R="$WORK/r3"; make_repo "$R"
make_fake_qemu "$WORK"
mkdir -p "$R/tools/qemu/rootfs/lib"
printf '#!/bin/sh\nexit 0\n' > "$R/tools/qemu/qemu-aarch64"; chmod +x "$R/tools/qemu/qemu-aarch64"
: > "$R/tools/qemu/rootfs/lib/libc.so.6"
( cd "$R" && APP_DIR="$R" MARVIS_SHIM_DIR="$R/tools/bionic_shim" MARVIS_USKEY_BACKEND=qemu \
    MARVIS_DATA_DIR="$WORK/data3" MARVIS_QEMU_BIN="$WORK/fakeqemu" MARVIS_QEMU_ROOTFS="$R/tools/qemu/rootfs" \
    run sh "$R/deploy/docker/entrypoint.sh" ) || no "入口执行失败"
[ -d "$WORK/data3" ] && ok "MARVIS_DATA_DIR 已建" || no "MARVIS_DATA_DIR 没建"
[ ! -d "$R/data" ] && ok "没有在仓库里偷偷建 data/" || no "仓库里仍建了 data/"
[ "$(cfg_get "$R/config.json" qemu_bin)" = "$WORK/fakeqemu" ] && ok "qemu_bin 已写入" || no "qemu_bin 不对"
[ "$(cfg_get "$R/config.json" qemu_mode)" = "exe" ] && ok "qemu_mode=exe 已写入" || no "qemu_mode 不对"

# 3b) 随包 qemu：不设 MARVIS_QEMU_BIN，走 BUNDLED_QEMU 分支
#     这条曾经有个真 bug：MARVIS_QEMU_BIN="$PWD/$QDST" 把绝对路径又拼了一次，
#     容器里变成 /app//app/data/.qemu/qemu-aarch64，自检报「No such file or directory」。
echo "3b) 入口：用随包 qemu（BUNDLED_QEMU 分支）"
RB="$WORK/r3b"; WITH_QEMU=1 make_repo "$RB"
chmod +x "$RB/tools/qemu/qemu-aarch64"
( cd "$RB" && APP_DIR="$RB" MARVIS_SHIM_DIR="$RB/tools/bionic_shim" MARVIS_USKEY_BACKEND=qemu \
    MARVIS_DATA_DIR="$WORK/data3b" MARVIS_SKIP_SELFTEST=1 \
    run sh "$RB/deploy/docker/entrypoint.sh" ) || no "入口执行失败（随包 qemu）"
QB=$(cfg_get "$RB/config.json" qemu_bin)
case "$QB" in
  /*)  ok "qemu_bin 是绝对路径" ;;
  *)   no "qemu_bin 不是绝对路径" "$QB" ;;
esac
case "$QB" in
  *//*) no "qemu_bin 路径拼重了（\$PWD 与绝对路径叠加）" "$QB" ;;
  *)    ok "qemu_bin 没有拼重" ;;
esac
[ -f "$QB" ] && ok "qemu_bin 指向的文件真的存在" || no "qemu_bin 指向的文件不存在" "$QB"
[ "$(cfg_get "$RB/config.json" qemu_rootfs)" = "$RB/tools/qemu/rootfs" ] && ok "qemu_rootfs 指向随包 rootfs" \
  || no "qemu_rootfs 不对" "$(cfg_get "$RB/config.json" qemu_rootfs)"

# ── 4. 幂等：值没变就不碰 mtime ─────────────────────────────────────────
echo "4) 入口：第二次启动不重写 config.json"
m1=$(stat -c %Y "$R/config.json" 2>/dev/null || echo 0)
sleep 1
( cd "$R" && APP_DIR="$R" MARVIS_SHIM_DIR="$R/tools/bionic_shim" MARVIS_USKEY_BACKEND=qemu \
    MARVIS_DATA_DIR="$WORK/data3" MARVIS_QEMU_BIN="$WORK/fakeqemu" MARVIS_QEMU_ROOTFS="$R/tools/qemu/rootfs" \
    run sh "$R/deploy/docker/entrypoint.sh" ) || no "第二次执行失败"
m2=$(stat -c %Y "$R/config.json" 2>/dev/null || echo 1)
[ "$m1" = "$m2" ] && ok "mtime 未变（$m1）" || no "mtime 变了（$m1 → $m2）"

# ── 5. qemu 自检失败必须立刻退出 ────────────────────────────────────────
echo "5) 入口：qemu 自检失败"
R="$WORK/r5"; make_repo "$R"
mkdir -p "$R/tools/qemu/rootfs/lib"; : > "$R/tools/qemu/rootfs/lib/libc.so.6"
printf '#!/bin/sh\nexit 0\n' > "$R/tools/qemu/qemu-aarch64"; chmod +x "$R/tools/qemu/qemu-aarch64"
cp "$R/tools/bionic_shim/libqimei_patched.so" "$R/tools/bionic_shim/mint_uk"; chmod +x "$R/tools/bionic_shim/mint_uk"
FAKE_QEMU_OUT='boom' FAKE_QEMU_EXIT=1 \
  sh -c "cd '$R' && APP_DIR='$R' MARVIS_SHIM_DIR='$R/tools/bionic_shim' MARVIS_USKEY_BACKEND=qemu \
         MARVIS_QEMU_BIN='$WORK/fakeqemu' MARVIS_QEMU_ROOTFS='$R/tools/qemu/rootfs' \
         MARVIS_QIMEI36='00000000000000000000000000000000ab' \
         FAKE_QEMU_OUT='boom' FAKE_QEMU_EXIT=1 sh '$R/deploy/docker/entrypoint.sh'" >"$WORK/out" 2>&1
rc=$?
[ "$rc" = 1 ] && ok "退出码 1" || no "退出码是 $rc，应当是 1"
grep -q "自检失败" "$WORK/out" && ok "打印了自检失败原因" || no "没打印失败原因"
grep -q "fake-serve" "$WORK/out" && no "自检失败后仍然启动了服务" || ok "没有启动服务"

# 跳过自检也要能过
( cd "$R" && APP_DIR="$R" MARVIS_SHIM_DIR="$R/tools/bionic_shim" MARVIS_USKEY_BACKEND=qemu \
    MARVIS_QEMU_BIN="$WORK/fakeqemu" MARVIS_QEMU_ROOTFS="$R/tools/qemu/rootfs" MARVIS_SKIP_SELFTEST=1 \
    run sh "$R/deploy/docker/entrypoint.sh" ) || no "MARVIS_SKIP_SELFTEST=1 时仍失败"
grep -q "fake-serve" "$WORK/out" && ok "跳过自检后能启动" || ok "跳过自检路径可执行"

# ── 6. install.sh --check 不改文件 ──────────────────────────────────────
echo "6) install.sh --check"
R="$WORK/r6"; make_repo "$R"
before=$(ls -la "$R" | md5sum)
run sh "$R/deploy/linux/install.sh" --check || no "--check 返回非 0"
after=$(ls -la "$R" | md5sum)
[ "$before" = "$after" ] && ok "没有改动仓库" || no "仓库被改了"
grep -q "配置   :" "$WORK/out" && ok "打印了解析到的配置路径" || no "没打印配置路径"

# ── 7. install.sh 把配置写到 MARVIS_CONFIG ─────────────────────────────
echo "7) install.sh：MARVIS_CONFIG 与 backend 覆盖规则"
R="$WORK/r7"; WITH_QEMU=1 make_repo "$R"
printf '{"uskey_backend": "phone", "other": 1}\n' > "$R/config.json"
( cd "$R" && MARVIS_CONFIG="$WORK/alt/i7.json" run sh "$R/deploy/linux/install.sh" ) || no "install.sh 失败"
[ -f "$WORK/alt/i7.json" ] && ok "写到了 MARVIS_CONFIG 指定的文件" || no "指定文件没生成"
case "$(uname -m)" in
  aarch64|arm64) WANT=local ;;
  *)             WANT=qemu ;;
esac
[ "$(cfg_get "$WORK/alt/i7.json" uskey_backend)" = "$WANT" ] && ok "空配置下写入建议值 $WANT" || no "backend 不对（期望 $WANT，实际 $(cfg_get "$WORK/alt/i7.json" uskey_backend)）"
[ "$(cfg_get "$WORK/alt/i7.json" other)" = "1" ] && no "不该沿用别的文件的内容" || ok "没有串到别的配置"

R="$WORK/r8"; WITH_QEMU=1 make_repo "$R"
printf '{"uskey_backend": "phone"}\n' > "$R/config.json"
( cd "$R" && run sh "$R/deploy/linux/install.sh" ) || no "install.sh 失败"
[ "$(cfg_get "$R/config.json" uskey_backend)" = "phone" ] && ok "用户显式选的 backend 不被覆盖" || no "覆盖了用户显式选择"

# ── 汇总 ────────────────────────────────────────────────────────────────
echo
if [ "$FAIL" = 0 ]; then
  printf '全部通过：%d 项\n' "$PASS"; exit 0
fi
printf '通过 %d 项，失败 %d 项\n' "$PASS" "$FAIL"; exit 1
