## 0.4.9 — 2027-01-01

**文本护栏 hello_swap + 工具文本降级 + 控制台多项修复与优化**

### 新增

- **文本护栏 hello_swap**：上游 2027-01-01 起对 `system` 的判据收紧——只放行内容恰好是 `Hello`（大小写不敏感、前后空白可有）；其它 system 文本、没有 system、把内容挪进 user 一律 403 `4100406`。`sanitize.json` 的 `policy` 改为 `["rewrite","hello_swap"]`：把全部 system 内容并进一条 user 消息（套 `【系统设定 · 请严格遵守】` 封套），只留一条 `system=Hello`。四条前缀规则（agent / claude / kimi / helpful-assistant）保留作回落。
- **护栏等级全局记忆**：`sanitize_plan` 新增 `__global__` 指纹，`recall` 取「本指纹等级」和「全局等级」的较大者，`remember` 只升不降；新 system 文本第一次就走对等级，不用先吃一次 403。`/admin/sanitize` 返回 `global_level`。
- **护栏探针**：`admin.guard_probe()` 发一条普通 system 的最小请求——200 说明上游放行，清空策略记忆（回 level 0，拿回 system 语义）；403 `4100406` 保持现状。`serve.py` 的清理线程按 `guard_probe_interval_seconds`（默认 1800，启动后 120s 首跑，`guard_probe_auto` 可关）定时跑；新增 `tools/guard_probe.py` CLI（`--system/--bisect/--matrix/--level/--role`）。
- **工具文本降级（恢复 Agent 工具调用）**：上游对非空 `tools` 字段一律 403 `4100406`。`inject_tools_text()` 把 tools 的 JSON Schema 文本插成紧跟 system 的 user 消息，模型按 `<tool_call>{...}</tool_call>`（或 DeepSeek DSML 标记）回文本，代理再拆回 `tool_calls`；`tools` / `tool_choice` / `parallel_tool_calls` 不再发上游。解析认 `<tool_call>`、DSML（全角/半角竖线都认、`string="false"` 按 JSON 解）、裸 JSON，另有 `### 工具名`+```json 代码块、`[工具] 名称`+行式参数两种兜底；流式用 `_stream_chunks_tools()` 门控 content（`unknown`→`text`/`tool`），文本真流式、工具调用攒到流尾发 `delta.tool_calls`；`/v1/messages` 在 tools 降级下先聚合再拆回。
- **模型页「置信度检测」独立按钮**：`POST /admin/models/trace` 立刻跑一轮模型指纹比对（不看 `qimei_trace_auto` 和间隔），槽位取上次探测「通」的那些，没有就按 models.json 全测；进度看 `/health` 的 `qimei_trace`。「重新探测」不再顺带触发置信度检测。
- **日志页出票后端热切**：`POST /admin/uskey/backend` 写 `config.uskey_backend` 并调 `uskey.set_backend()`，当前进程立即生效；页面「后端」卡片是自定义下拉菜单（点一下在下方展开，不用系统选择器），只列本机可用通道 + `auto`。
- **云端产指纹「使用说明」**：账号池页标题旁的「使用说明」弹窗分三段折叠——方式 A 设备码授权 4 步、方式 B 手动建 GitHub PAT 5 步（含 Contents / Workflows / Actions / Administration 权限说明）、「仓库怎么来」二选一。

### 修复

- **槽位探测 / 账号探活 / 模型置信度检测全 403 `4100406`**：这三条直连上游的请求没有 `system=Hello`（上游现在只放行这一种 system）。`chat.probe_slot`、`chat.probe`、`_qimei_trace_worker`、`tools/qimei_trace.py` 全部补上 → 槽位探测 9/9 通、置信度检测恢复正常。
- **请求体不是 JSON 对象时回 500**：`_body()` 只判「是不是合法 JSON」，`[]` / `"abc"` / `123` 也通过，下一层 `.get` 抛异常被兜成 500。现在非对象直接 400 `invalid_body`（OpenAI 与 Anthropic 两种错误体都按各自形状）。
- **账号 id 不是数字时回 500**：`POST /admin/accounts/<非数字>/<action>` 现在 400「账号 id 要是数字」。
- **控制台可读性**：`--ink-3`/`--ink-4` 加深（白底 3.16/2.15:1 → 5.6/4.9:1）；28 处 10px 小字提到 11px；表格时间列加 `tabular-nums`。
- **手机底栏 7 项 → 5 项**：概览 / 账号池 / 用量 / Agent / 「更多」；「更多」从居中弹窗改为**右下角小框**（从下升起、点外部或 Esc 关闭、路由变化收起、当前页高亮），主题色纸白底 + 荧光黄绿强调。
- **手机提示条断行**：概览设备提示的两个要点各占一行，冒号不再掉到行首。
- **密钥页「已启用」注释**重复数字 → 显示「全部启用」。
- **模型页槽位卡手机太占地方**：内边距/间距/字号收一档，「真实模型」与耗时并成一行（一屏从 1 张变 2 张）。
- **`qimei_cloud` 文案**：「可直接出票」→「可直接出 qimei36」（这一块是云端产指纹，不是 uskey 出票）；qimei_cloud.py 头部配置说明的默认仓库/workflow 名改成实情。
- **注释与实现对齐**：`core/pool.py`（4100404 风控会切号重试是「不自动换号」的例外；并发打满报 429 不是 503）、`serve.py` 文件头与 `require_admin`（监听地址看 config.host，不写死 127.0.0.1；admin_token 为空 = 完全不鉴权）、`api/admin.py` 路由规则文案、`api/keys.py`（粘性身份种子已随手动选号失效）、`cap/autoconfig.py`（qimei36 唯一存放位置是 config.json，appKey 才是 data/marvis_appkey.txt）、`cap/uskey.py`（pure 只是 Windows 首选）、`api/anthropic.py`（haiku 兜底槽位不在 models.json、会 404，改走 main-auto）、`core/risk.py`（`risk_rotate_channel` 仍在用，被删的是 `risk_rotate_qimei`/`risk_rotate_wait_sec`）、`api/openai.py` 头补 images 端点；删掉无人引用的 `cap/guard.MAX_LEVEL`。
- **uskey 移除 phone 通道**：它不读 qimei36（票内 qimei 与请求头对不上），`BACKENDS` / `_AUTO_ORDER` / `status()` / `mint()` 里的 phone 分支全删；POSIX 顺序变成 `local → pure → qemu → official`；README / deploy/README / THIRD-PARTY 同步。同时改正 qemu 的说明（只在 x86_64 Linux 上用 qemu-user 跑 aarch64 `mint_uk`）。

### 其它

- 新增单测：`tools/tests/guard_test.py`、`guard_probe_test.py`、`tool_text_test.py`、`input_validation_test.py`，并接进 CI；`config.json` 升级合并自动补 `guard_probe_auto` / `guard_probe_interval_seconds`。
- 之前一度加过的「紧凑工具文本」（`tool_text_compact`）已整体删除：它的排版会被模型当输出模板模仿（`### 工具名`、`[工具] 名称`），改为只用 JSON Schema 文本 + 上述两种兜底解析。

## 0.4.8 — 2026-12-31

**修复：云端换指纹没反应、pure 票内 Q36 与请求头不一致、Windows 找不到原生库、设备码授权点不了、1214 模板缺失**

### 修复

- **账号池详情 ⟳「云端换指纹」点了没反应**：`accounts.js` 里这个按钮原本没有点击监听（只有铅笔按钮有）。补上 → `POST /admin/accounts/<id>/rotate_qimei`；点击后立刻 toast「正在云端产指纹，约 30 秒…」、图标转圈，完成后再 toast 新指纹首尾几位。
- **pure 通道票内 qimei 与请求头不是同一个**：`_mint_pure` 原先票内优先用全局 `config.marvis_qimei36`；现在以调用方传入的 qimei（账号级、和请求头同一枚）优先，没传才回退全局 → 头票同值。
- **Windows 上找不到 Marvis 原生库**（装了客户端也报缺）：`autoconfig._marvis_app_dirs` 的扫描从「C–J 盘 `Program Files\Tencent\Marvis\Application\<ver>\win32-native`」扩到：全盘符 `Program Files` / `Program Files (x86)`、`%LOCALAPPDATA%`/`%APPDATA%`/`%ProgramData%` 下的安装位置、注册表卸载项（InstallLocation / DisplayIcon），并在候选根目录下最多下探 4 层找 `win32-native` 或直接含 `qimei.dll` 的目录；`qimei_cloud.find_local_native()` 改为复用这套。
- **GitHub 设备码授权按钮点不了**：老 `config.json` 没有 `github_oauth_client_id` → 前端按 `/admin/github/status` 的 `client_id` 把按钮禁用了（且静默）。`github_device` / `github_oauth` 加 `DEFAULT_CLIENT_ID` 兜底；真缺时页面会给出提示。
- **模型里没有新加的 1214**：`models.json` 里有 `deepseek-v4-flash-official`（DeepSeek-V4.1-Flash-1214 视觉），但 `models.example.json` 模板漏了 → 新装/升级补不到。已补进模板。
- **手机端「一键探测」结果气泡被底部导航挡住**：窄屏 `bottom: 18px` → `calc(72px + env(safe-area-inset-bottom, 0px))`。

### 新增

- **控制台「发现新版本」提醒**：启动时查一次 GitHub 最新 release（`/admin/update`，读 `releases/latest` 跟 `VERSION` 比），有新版本就在页头出现一个「发现新版本 vX.Y.Z」的胶囊，点开是 GitHub release 页。结果缓存在 `data/update_check.json`（成功 6 小时、失败 30 分钟退避），连不上 GitHub 就静默不显示。
- **GitHub 请求支持代理**（`cap/ghnet.py`）：设备码 / 网页授权 / 云端产指纹的 GitHub 请求统一走它，优先读 `config.json` 的 `github_proxy`，其次环境变量 `HTTPS_PROXY` / `HTTP_PROXY` / `ALL_PROXY`；直连 github.com 报 `WinError 10060` / `10054` 时错误文案会给出配代理的提示。不配代理时行为跟以前完全一样。

### 其它

- **`config.json` 升级改成增量合并**（`serve.py::_ensure_config`，与 models 同一套规则）：模板新增的键自动补、用户已有的值（含空串）不覆盖、用户删过的键记 `_removed` 不再补回、写前备份 `config.json.bak.<时间>`；只在模板键集合变化时写盘。
- 注释/文档改符合现状：`uskey_pure.py` 不是 PUBLIC_STUB 骨架（仓库里就是完整实现）；Windows 默认顺序 `pure` → `official`（official 票内 qimei 恒为本机值，只作兜底），POSIX 顺序不变（`local` → `pure` → …）；README 补 config 增量合并说明 + `github_proxy` 说明。
- 新增 `tools/tests/config_merge_test.py`（7 个用例）与 `tools/tests/update_check_test.py`（5 个用例），并接进 CI。

## 0.4.7 — 2026-12-31

**控制台 04D「Bento Lime」主题改版 + 模型指纹置信度**

### 控制台主题（改）

- 换 04D 主题：近白底 `#FAFAF9` + 顶部两团极淡黄绿光晕 + 3% 噪点；侧栏透明化。
- 白卡去掉 1px 描边，改用极轻阴影；圆角统一 16。主内容 `max-width: 1180`（左对齐）。
- 荧光黄绿只做点状强调（导航选中竖条/浅黄绿底、置信度胶囊）；主按钮黄绿底黑字，次按钮浅灰无边框。
- 字号收敛到 8 档（10 / 11.5 / 13 / 15 / 18 / 22 / 28 / 38），删掉不再使用的 Archivo 字体。
- 标题 32/600、小标签去大写；手机端导航改底部固定条（7 项等宽 13px，选中浅黄绿块），去掉 nav-chan 小方块。

### 模型页（改）

- bento 4 格统计 + 2 列槽位卡 +「模型清单」收进白卡；去掉「槽位」列（并入模型列）。
- 槽位卡显示指纹模型与「置信度」胶囊（<60% 标「存疑」并加琥珀竖条）。

### 新增

- `tools/qimei_trace.py`：模型指纹比对（官方 lmcore.js + WASM 重排 + 温度校准），探测槽位后自动跑、结果写入 `data/qimei-trace/detected.json`，`/v1/models` 带 `fingerprint` 字段。

### 修复

- `--danger` 变量未定义（图片失败态）、图表里硬编码旧配色、若干过时注释与死代码。

## 0.4.6 — 2026-12-30

**云端产指纹 + GitHub 设备码授权 + 加号自动分配**

### 云端产指纹（新）

- 新增 `cap/qimei_cloud.py`：账号详情里点指纹旁的 ⟳，会触发一次 GitHub Actions，由官方 SDK 在全新 runner 上注册一枚新 qimei36（约 27 秒），成功后自动写回该账号。
- 提取路径：优先读 workflow 日志里的 `Q36_RESULT=`，artifact 兜底。
- 新增「一键初始化」：自动建 workflow 文件、建 release、上传本机原生库打包（`bins-pack.tgz`）。仓库已存在且有 bins 时直接复用，换设备不需要重新上传。
- 新增「检查仓库」：只读查看仓库在不在、release 里有没有 bins、本机有没有原生库。
- 仓库名默认 `runtime-bins`，可自定义；写成 `用户名/仓库名` 时只接受自己的账号，不填任何人的仓库。

### GitHub 授权（新）

- `cap/github_device.py`：设备码流程，用户只输 8 位配对码，**不需要 client_secret**，因此 `client_id` 可以随项目分发。配对码在面板上用 30px 等宽字显示，并附可直接点的授权页链接（弹窗被拦也能手点）。
- `cap/github_oauth.py`：网页 OAuth，供部署者自己配了 `client_secret` 时使用；没配时前端只显示设备码授权。

### 加号指纹分配（改）

- `core/pool.py` 改为异步队列：加号立即返回，后台单线程串行产指纹，避免同时打多个 CI。
- 分配规则：**第一台设备**用本机 `config.marvis_qimei36`（秒回）；**第二台起**云端产新值；云端产到后写库，进度可查 `/admin/accounts/<id>/qimei_task`。
- 云端不可用时留空并回退全局值，不影响账号可用。

### 风控换通道重试（新）

- 上游回 `403 / 4100404` 时，先按**本机真正可用**的通道（`cap/uskey.usable_channels()`）依次跳过、换下一条重出票再试一次，不换指纹、不换号；换不出来才走原有的「切号 → 整池熔断」。
- 新增开关 `risk_rotate_channel`（默认 true）。
- 修一个连带 bug：`mint()` 原来在 `uskey_backend` 显式指定时只试那一条，`skip` 掉它就无票可用；现在 `skip` 非空时退回 `_AUTO_ORDER`。

### 出票通道顺序（改）

- Windows：`pure` → `official` → `local` → `qemu` → `phone`（纯 Python 优先，不依赖原生库）
- POSIX：`local` → `pure` → `qemu` → `phone` → `official`

### 控制台（改）

- 账号池新增「云端产指纹」面板：仓库 / Token 输入、GitHub 设备码授权、保存、一键初始化、检查仓库。手机端排版已修（按钮不再被压成竖排）。
- 指纹旁的 ⟳ 按钮改为青绿实底，与「填指纹」铅笔按钮同尺寸对齐、间距 20px。
- 首页提示文案精简为两条禁止事项。

### CI（新）

- `scripts` job 新增 6 项检测：Python 语法与关键模块导入、前端 JS 语法与模板嵌套、配置键完整性、隐私防线（真实指纹/令牌不得入库）、云端产指纹模块离线单测、风控换通道重试离线单测。
- 其中「JS 模板嵌套」与「隐私防线」两项是照着线上出过的问题加的：一次合并把模板字符串拼了两遍导致整页白屏，而 `node --check` 全绿；另有内嵌真实指纹与 MAC 的研究脚本差点一起推上去。

### 隐私

- 移除内嵌真实指纹与 MAC 的 `tools/qimei36_scan.py`、`tools/qimei36_vmos.py`（改为不分发）。
- `.gitignore` 补齐备份、逆向产物、一次性研究脚本、编译产物的排除。

## 0.4.5 — 2026-12-29

**Windows 改用官方调用方式出票（official 通道），指纹只认真值**

- 新增 `official` 出票通道：`cap/uskey_official.py` + 自写极简宿主 `tools/official_runtime/Official.exe`（6.5 KB，`FileVersion=1.60.3800.108`），按官方序列 `beacon_init → set_common_params → set_login_identity → get_uskey` 现算票。首次出票约 85 ms，稳态约 0.27 ms/票。
- 官方原生二进制（`beacon_napi.node` / `qimei.dll` / `qimei_napi.node` / VC++ 运行库）**不随仓库分发**，首次出票时自动从本机已安装的官方客户端复制到 `tools/official_runtime/win32-native/`（已在 .gitignore）。缺 VC 运行库会出票失败，随附后可恢复。
- 移除 `ctypes`（`beacon_wrapper.dll`）与 `node`（`beacon_napi.node` + node.exe）两条 Windows 通道：实测对生成器指纹均 403，且 node 通道在此类机器上恒不可用。
- `auto` 顺序按平台分：Windows = `official` → `pure`；POSIX = `local` → `qemu` → `phone` → `official` → `pure`。实测 official 不可用时会自动退到 pure（三账号探活仍 200）。
- **票内 qimei 是硬门槛**：解码 official 的 504 票证实票内两处 qimei 恒为 `config.marvis_qimei36`（与传入的 `A153`/`q36` 无关）；pure 通道票内嵌账号指纹必 403，票内真值 + 头部账号指纹才 200，请求头的一致性上游不校验。
- 设备画像全部从仓库里移除：`tools/official_common_params.json` 只留 5 个空字段（`A153`/`q36`/`login_openid`/`guid`/`timestamp`），pure 的两个票骨架清零机型/尾 16B/15B 常量——实测这些字段全空也能 200，上游只认 qimei36 真值。删除 `official_common_params` / `pure_ticket_profile` 两个配置项。
- 指纹来源收敛到「本机客户端 → config.json」：启动时 `cap/autoconfig` 扫客户端日志取真值并写回 `marvis_qimei36`（实测清空后重启能自动读回），源码/模板里不再有任何真实指纹或设备画像。
- 移除离线 qimei36 生成器及其配套（`tools/qimei36_gen.py` 等）：脚本申请的值只能放在请求头，不能进票内。

**控制台**

- 修复「总览的当前账号」与「账号池的使用中」不一致：总览原来取 `routing.last_hop`（最近一次请求落到的号），切号后会继续显示旧号；改为以在岗号为准（`accounts.current` → `routing.active_id` → `health.active_account`），`last_hop` 降级为副标题信息。钱包额度也随之对应在岗号。
- 账号名前面加 `#N` 序号，与账号池、使用记录里的编号对齐。
- 用量页：`/admin/usage` 新增 `last_at`，明细表头显示「数据截至 HH:MM:SS · 区间 N 次」——没有新请求时这个时间不动，能区分「页面没刷新」和「上游确实没新数据」。
- 用量页第六格「异常（失败 + 限流）」改成「预估金额」：`/admin/cost` 新增 `days` 参数（额度与请求数用同一个时间窗），金额由前端价目表乘算；失败/限流移到「请求」卡小字，金额卡小字只留「⚠ 按刊例价估算」，细节放悬停。

**工程整理**

- `run.bat` 去掉 `accept` 子命令，`run.sh` 去掉 `autostart` 子命令；`tools/` 只保留运行/CI 必需的脚本（`admin.py`、`backup_now.py`、`stats_snapshot.py`、`qimei36*.py/js`、`official_common_params.json`）与 `bionic_shim/`、`qemu/`、`official_runtime/`、`tests/`。
- 归档无引用模块 `cap/uskey_full.py`、`core/accpick.py` 与一批一次性工具/旧备份（可回滚）。
- 修 `qemu_mode` 取值为字符串 `"false"` 的老配置（代码侧加归一化，防布尔值 `.strip()` 崩溃）；`config.example.json` 补齐 `auth_fail_limit` / `image_queue_max` / `wire_base_url`，与运行配置 67 键对齐。
- 修 `tools/tests/models_merge_test.py` 三处写文件未指定 `encoding` 的问题（Windows 下按 GBK 落盘导致该测试必失败），现 6 项全过。
- `.gitignore` 增加 `dev/`、`riskcontrol/`、`maintenance/` 等本地研究目录，避免研究资料与旧指纹被推送。

## 0.4.4 — 2026-12-18

**风控自愈改顺序：换码 → 等 3 秒 → 切号 → 才熔断**

- 换设备码后先等 `risk_rotate_wait_sec`（默认 3 秒）再重试。以前是毫秒级立刻重打，上游刚判的风控还没过，等于白打一次还直接把池子拖进熔断。
- 换码后仍是 4100404 时，按 id 顺序切到池里下一个正常号（`risk_switch_account`，默认开）再试一次；池里没有别的正常号才整池暂停。切号会把并发名额从旧号挪到新号，不会把旧号名额漏在计数里。
- 出票失败不再静默退回随机 uskey：`cap/device.py` 抛 `MarvisExtError`，`api/openai.py` 转成 503 `uskey_ticket_failed` 并带明确原因。以前随机票必然 403 4100404，看起来像「被风控」其实是出票通道坏了。
- 删掉「补发 Ual-Access-MarvisExt 重试」分支：`send_marvis_ext` 默认 true 后，它与首发逐字节相同，只多敲一次上游。
- 一键探测三处补传账号级 `qimei36`（探活、加号后自动探活、槽位探测）。此前漏传会回退到全局码，全局码被风控时表现为「4/4 全 403」而真实对话正常。
- 流式响应不再复用上游连接：`cap/chat.py` 的 `_Resp` 加了 `stream` 标记，`stream()` 返回的响应 `close()` 时直接断开，不再尝试「吞掉剩余 64KB 再还池」。原来那步在上游挂起或客户端中途停止时会阻塞到 socket 超时（默认 180 秒），期间并发名额不归还——风控恢复后集中重试会被自己的僵尸连接顶成 429/503。代价是每个流式请求多一次 TLS 握手，实测 `connect_ms` 从 0 变成 70–160ms；非流式仍照旧复用。
- 控制台账号详情页改版：每个账号可单独探活（结果复用「一键探测」，点过之后打开详情直接看得到）；「最近探活」单独一行，成功显示绿色、失败显示朱红；字段改两列格子布局，手机上不用滚动就能看全字段和按钮。

## 0.4.3 — 2026-12-17

**风控自动换设备码**

- 账号被上游判定风控（403 / 4100404）时，除了暂停该账号，现在会自动生成一枚新的设备码写回账号并放行一次重试；同一个请求最多换一次，不会反复重试。开关是 `config.json` 的 `risk_rotate_qimei`（默认开）。
- 换码有时间预算：风控自愈最多等 12 秒、后台自动分配最多 45 秒，单次生成按剩余时间给超时，剩不到 1.5 秒就不再发起，避免用户请求卡在生成上。
- 账号详情页的「设备指纹」那一行末尾加了刷新图标，点一下立刻换一枚新设备码并重新探活；生成失败会提示原因，不会静默。
- 顺手修掉自查出来的三处问题：账号页的图标点击监听器原来每进一次页面就多挂一个（点一次会连换好几枚）；生成器没有总预算（最坏 45 秒全压在请求上）；换码没成功时日志仍写「换过设备码」的误导文案。

## 0.4.2 — 2026-12-17

**模型表**

- 顺序调整：`deepseek-v4-pro-external`（DeepSeek-V4.1-Flash 防降级）排到第一位成为默认模型，`main-auto`（DeepSeek-V4.1-Flash-1017，随机路由）退到第二位。
- 补数值：`hy4` 上下文 1M、单次输出 64K；`hy4-flash` 上下文从 192K 改为 1M（腾讯官方口径 Hy4 / Hy4 flash 均支持 1M 上下文）。`hy4` 的输出上限官方未公布，64K 取自第三方规格页，已在 `desc` 注明。
- 移除两个不可用槽位：`deepseek-v4-flash-external`（上游已返回 `4130001 无效模型id`）与 `memory-episode-rewrite`；原指向前者的 `claude-3-5-haiku` / `claude-3-haiku` 别名改指 `main-auto`。

## 0.4.1 — 2026-12-16（12-16 重打包）

**一键配置（接线）改成与官方客户端一致的语义**

- 漂移不再拦写入：配置被外部（客户端自身、编辑器、云同步）改过时，以前整文件 hash 对不上就报错要求 force，实际上永远过不去；现在只在结果里标记「被外部改过」并提示，照常写入，原文件另有备份。
- 写入失败会回滚：一次接线要改多个文件，中途任何一个写失败，已写的部分按备份倒序还原，不再留下半套配置。
- 新增预览：`POST /v1/wire/preview` 返回每个目标文件的 unified diff，与真正写入共用同一套规划逻辑，预览不会落盘。
- 还原不再写错 profile：`rollback` 以前按快照里记的绝对路径写回，换个 `home` 演练也会改到真实配置；现在把路径重定位到本次的 `home`。
- 归属规则：我们创建的文件在内容未被改动时，还原会删掉；被手改过的则转成用户文件并留备份，不再直接删。
- 网关地址不再写 `0.0.0.0`：`host` 配成 `0.0.0.0` 时对外报 `127.0.0.1`，也可用 `wire_base_url` 指定；以前会把客户端配置写成一个多数系统不认的地址。
- 面板确认换成页面内弹窗：手机浏览器/内嵌 WebView 里 `window.confirm` 可能静默返回 false，导致「仍然写入」永远走不到，只剩一行红字。
- `current` 能读出真实值：四个适配器各自实现 `current()`，`/v1/wire/agents` 不再永远返回 `model: null`，状态也不再误报「已接入」。
- 修重复写入：连续点「应用」会把 `marvis-proxy:` 路由块叠加多份；现在先删旧块再插入，重复执行文件字节不变。
- 修 YAML 结构：目标条目不存在时 `ensure_block()` 会写出两条同名 `- id: llm-pi-ai`，已修。
- 修凭据层级：凭据以前写在 `.credentials.yaml` 顶层，DSH 只认 `version: 1` 下的 `refs:` 段，写进去等于没写；现在按正确层级读写，并顺手清掉顶层残留。
- 思考档位从七档收到四档（`low/medium/high/max`）：代理侧本来就会把 `off`/`none` 抬到下限、`minimal` 折成 `low`、`xhigh` 折成 `max`，多余档位只会让界面更乱。
- `off` 档位写成 `null` 而不是空串：pi-ai 只允许 `off` 不带线值，空串会被判成非法配置（界面上表现为模型前面一个红点）。

**模型命名**

- 槽位 `hy3` 的主名从 `hy3` 改为 `hy4-flash`（该槽位实际落的模型一直是 `hy4-flash`），`hy3` 与 `hy3-native` 保留在 `alts` 里，老调用不受影响。

**观测**

- 上游返回 400 时多打一行 `[input] est=… msgs=… tools=… imgs=…`：`3000100 max input token error` 只说明超了、不说超多少，请求体积又没别处可查，这行给个量级估算。只写日志，不参与任何决策。
- 模板改名时同步删掉旧条目：`models.example.json` 里某个模型改名后（比如 `hy3` → `hy4-flash`），升级时不再只是把新名字补进去、把旧名字留着，而是直接删掉旧条目，模型列表不会出现两份同槽位的别名。判定要同时满足「旧名是上次模板带来的」「旧名不在新模板里」「新条目同槽位且两边 `alts` 对得上」，用户自建的别名和被主动删掉的条目都不受影响。旧名会记进 `_removed`，模板以后写回来也不会复活。

## 0.4.0 — 2026-12-15

**修复**

- `/v1/messages` 的流式用量不再失真：以前只用「输出字符数 ÷ 2」估输出、`prompt_tokens` 完全不传（记成 0），上游最后一包其实带了真实 usage。现在优先用真实值，拿不到才退回估算，输入按首帧估算兜底。
- 流式耗时单位修正：原来把 `time.time() - t0`（秒）当毫秒写进用量表，面板里显示成「2 毫秒」。现在统一换算成毫秒。
- 不再把正常结束误判成 502：`main-auto` 上游不发 `data: [DONE]`，最后一包带 `finish_reason`/`usage` 后直接关连接。以前会被当成断流——用量表记 502，Anthropic 客户端也收不到 `message_delta`/`message_stop`。现在流里出现过 `finish_reason` 或 `usage` 即视为正常结束，`/v1/chat/completions` 与 `/v1/messages` 两条路径都已修。

**CI**

- `ci.yml` 触发路径补上 `api/**`、`core/**`、`cap/**`、`console/static/js/**`：业务代码改动以前完全不跑 CI，现在会走完整的六路（脚本 / Windows / 镜像×2 / 原生×2）。

# 变更记录

按「对外可见的行为」记，不记内部重构细节。倒序。

## 0.3.9 — 2026-12-15 修复（未改版本号）

- **Anthropic 流式请求的用量不再写错**：`/v1/messages` 的流式落库以前只用「输出字符数 ÷ 2」估输出、`prompt_tokens` 完全不传（记成 0），而上游最后一包其实带了真实 usage。现在优先用真实值，拿不到才退回估算，输入按首帧估算值兜底。
- **耗时单位修正**：同一处把 `time.time() - t0`（秒）直接当毫秒传给了 `_record`，导致面板里流式请求的耗时显示成「2 毫秒」。现在统一换算成毫秒。
- **不再把正常结束误判成 502**：`main-auto` 这条上游不发 `data: [DONE]`，最后一包带 `finish_reason`/`usage` 后直接关连接。以前这会被当成断流：用量表记 502，Anthropic 客户端也收不到 `message_delta`/`message_stop`。现在只要流里出现过 `finish_reason` 或 `usage` 就按正常结束处理，两条路径（`/v1/chat/completions`、`/v1/messages`）都已修。

## 0.3.9 — 2026-12-14（12-15 重打包）

- 控制台账号卡片改版：身份行加「指纹」项（完整 36 位，账号没单独设置时显示「全局」）；右侧合并成一列按钮（停用/启用、切到此号、⋯ 详情）；新增「有效期 N 天」与过期提示；窄屏（≤720px）改单列、按钮落到底部，「使用中」移到卡片左下角。
- 修探活没用自己的指纹：`/admin/accounts/<id>/probe` 以前只传 `openid/access_token/guid/login_type`，探活会回退到全局 `qimei36`，看到的 200 不代表账号自己的指纹可用；现在把账号级指纹一起带上。
- 修日志写两遍：`run.sh` 在 stdout 后面接了日志过滤器并设置 `MARVIS_LOG_EXTERNAL=1`，程序自己又开一份文件，每行会写两次；现在看到这个变量就不再重复打开。
- 流式响应在 EOF 没收到 `[DONE]` 时按 502 处理：以前这种截断会被当成正常结束（`200` + 半截内容），现在判为上游异常、归还并发位，并让客户端知道没完成。

- 一个账号一枚设备指纹：加号（新号入库、旧号重新登录）时后台申请一枚新的 `qimei36` 写进该账号，生成失败或本机没有生成器就静默跳过、回退到 `config.marvis_qimei36`，不影响加号本身；加号后的探活会等指纹就位再发。
- 新增配置 `auto_qimei36`（默认 `true`），关掉就回到「所有账号共用全局指纹」的老行为。
- 新增 `tools/qimei36_gen.py`：不经官方客户端、只用标准库直接向注册接口申请一枚 `qimei36`，支持指定网卡地址、批量取、给账号批量分配（`--assign`），并把「画像 → 结果」记进 `tools/q36_log.tsv`。
- `tools/qimei36_fetch.py` 文档补充：没有官方客户端的环境可以直接用上面这个生成器，有客户端时仍优先从客户端里取真值。

## 0.3.8 — 2026-12-10

- 修 `/v1/messages` 的 token 口径：`input_tokens` 以前直接塞上游「含缓存的总量」，又单列 `cache_read_input_tokens`，按 Anthropic 规范相加的客户端会把输入算成两倍（实测真实 2031，客户端读到 3951）。现在 `input_tokens` 只算新增输入（2031−1920=111），另补 `cache_creation_input_tokens: 0`。
- 流式 `message_start` 的 `input_tokens` 估算分语种：以前一律「字符数 ÷ 2」，英文高估 2.2 倍；现在英文按 4.4 字符/token、中文按 1.5 字/token、JSON 按 3.5 字符/token，实测英文偏差 0.7%、中文 +14.9%。同上，`count_tokens` 一起变准。
- 流式 `message_delta` 额外带上真实 `input_tokens` / `cache_read_input_tokens`（非标准字段，客户端可据此校正首帧估算）。
- 修升级丢模型：以前 `models.json` 已存在就不会再看模板，新版本加的模型永远进不来；现在启动会比对模板指纹，把「你表里没有的」条目增量补进去（同名以你为准，你删过的记进 `_removed` 不再复活），写前备份 `models.json.bak.<时间>`。
- 顺带：改模型描述不再触发合并（指纹只算别名 name 集合）。
- 修 `role: "developer"` 被上游拒：OpenAI 新版用 `developer` 作为 `system` 的新名字，上游不认识，收到就回 400 `code 3000101 invalid parameter`（实测 `ms=0` 秒拒）。现在发之前逐条把 `developer` 降级成 `system`，其余角色与内容不动；命中时日志打一行 `[norm] developer -> system xN`。
- 上游 4xx 不再被包成 502「连接上游失败」：状态码、`code`、`param` 原样透传给客户端（同一个坏请求由 502 变成 `400 {"code":"3000101"}`），排查不用再靠猜。
- 修并发位双重归还：流式请求遇上游 4xx 时，原代码会 `release` 两次，账号并发计数被减成负数；现在改成一进一出（`_rel()` 只生效一次），`ApiError` 透传前也兜底归还。
- `400 shape` 日志补 `roles=` / `content=` / `tools=` / `max_tokens=`（只记形状不记内容），角色、内容类型这类问题一眼可见。
- 客户端同时传 `max_tokens` 与 `max_completion_tokens` 时统一只用前者，后者必定丢弃。

## 0.3.7 — 2026-12-10

- 仓库与发布包都不再带 `models.json`，只放 `models.example.json`；首次启动自动生成，升级不覆盖。想改模型表就改本机那份，不会再被发布包盖掉。
- README 顶部补充「可接入 Magpie」，并加一节接入说明：一键导入链接、`magpie import` 命令、手动填法。

## 0.3.6 — 2026-12-10

**协议面**

- `/v1/models` 增加 `ETag` / `If-None-Match` 304 协商缓存；新增 `/v1/models/<id>` 单模型详情，传别名时响应头回 `X-Marvis-Resolved-From`。
- `/v1` 的错误统一成结构化错误体：OpenAI 形状 `{"error":{message,type,code,param}}`，`/v1/messages*` 用 Anthropic 形状 `{"type":"error","error":{...}}`；500 只回「服务内部错误（request_id=…）」，细节留在日志。
- 未实现的端点（`/v1/embeddings`、`/v1/moderations`、`/v1/completions`、`/v1/audio/*`）返回 501 `not_implemented`，不再 404 让人误以为路径写错。
- 新增 OpenAI Responses 子集：`POST /v1/responses`（文本 / 工具 / 流式）与 `GET /v1/responses/<id>`。

**生图**

- 控制台「图片」页可直接生图：提示词 + 尺寸（默认「随机」，即不写尺寸由上游决定）、在途进度、取消、失败重试、再来一张、批量删除、全屏预览。
- 尺寸留空即随机，任务完成后回填上游实际返回的宽高；`size` 传 `random` / `auto` / `随机` 等价。
- 取消边界：`queued` 撤回不产生调用；`submitted` / `working` 只能本地放弃，用量记「结果未知」。

**运行期**

- 上游 HTTPS 连接复用（按账号分池、最多 3 条空闲、45 秒过期），省掉每次 80–150ms 的握手。
- 分段计时落库：`usage.pick_ms` / `connect_ms`，日志打一行 `[timing]`；`/health` 增加 `upstream_pool`。
- 关掉 Nagle（`Server.disable_nagle_algorithm`）。
- 版本号只认 `VERSION` 文件（`core/version.py`），不再各处写死。
- 模型表改为模板：发布包只带 `models.example.json`，首次启动自动生成 `models.json`，升级不覆盖。

**模型**

- 新增 `hy4`（视觉 + 推理）与 `deepseek-v4-pro`（slot `memory-episode-rewrite`）两个对外模型名，均可传别名。

**安全**

- 删掉 CI 里的真机 `qimei36` 默认值与开发者本机绝对路径，README/第三方声明补齐上游归属。

## 0.3.1 — 2026-12-02

**部署**

- 一条命令落地：`sh install.sh --systemd --qimei <36 位>`；`--check` 只体检、`--user <名>` 以专用用户运行、`--uninstall` 停服务并删单元（保留 `data/`、`logs/`）。
- 新增 `deploy/linux/make_tarball.sh`：打出可直接拷到 Linux 的包（`dist/marvis-proxy-<ver>.tar.gz`），包内已含 aarch64 垫片与 x86_64 用的静态 qemu + aarch64 glibc，**运行时不需要联网、不需要 apt、不需要 pip**。
- 新增 `config.example.json`：仓库不再携带真实配置（指纹、shim 路径、管理口令），首次启动按示例打底再被环境变量覆盖。
- 新增 `deploy/check.py`：一次体检出「依赖闭包 / 垫片目录 / qemu 能否真出一张票 / 配置路径 / 端口占用 / 指纹有没有填」，缺什么点名。
- 新增 `deploy/remote_test.sh`：陌生机器上一条命令跑完体检、冷启动与容器链路。
- 新增 `deploy/linux/setup_qemu.sh`（原在 `deploy/` 根下）：不随包分发 qemu 时从官方源现下。
- Docker：镜像不含 `config.json`；以非 root（uid 10001）运行；x86_64 容器启动即做出票自检，失败立刻退出。

**CI**

- 三个工作流合并为一个 `.github/workflows/ci.yml`，用矩阵跑「Docker × {x86_64, arm64}」与「原生 × {x86_64, arm64}」四条链路，断言各自应有的出票通道（`qemu` / `local`）。

**运行期**

- 设备指纹只存一处：`config.json` 的 `marvis_qimei36`（`data/qimei36.txt` 废弃，残留启动时自动迁入并删除）。
- 配置文件路径统一：`--config` / `MARVIS_CONFIG` / 仓库根，由同一处解析；脚本与服务不再各读一份。
- 账号池固定使用「在岗」那一个号，行为可预期（不再自动轮换/换号重试）。
- 日志不再重复写两遍（前台输出与 `logs/serve.log` 各自一份，不再叠加）。

**前端**

- 全站卡片化 + 卡片等高；账号池额度条拉通整行。
- 「Agent」板块：智能体工具卡片自带「一键配置 / 重新配置 / 还原」，一键写全部模型与思考强度。
- 模型页：槽位探测（真实模型名以响应体为准）、按槽位合并同名模型。
- 密钥页：弹窗新建，列表只显示掩码，需要时点「复制」。
- 账号序号按当前在池顺序显示（数据库 id 不再外露）。

## 0.3.0 — 2026-11-26

- 首个可公开的打包版本：文本/视觉对话、SSE 流式、`/v1/models`、`/v1/images/generations`、控制台七页、本地出票（aarch64 垫片）。
