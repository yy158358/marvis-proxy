<div align="center">

# 马维斯反代

**Marvis-proxy** — 把马维斯账号里的对话与文生图，封装成本机可用的 OpenAI / Anthropic 兼容接口，可一键接入 Magpie

[![Release](https://img.shields.io/github/v/release/yy158358/marvis-proxy?sort=semver&style=flat-square&color=1f6feb)](https://github.com/yy158358/marvis-proxy/releases) [![License: MIT](https://img.shields.io/badge/license-MIT-1f6feb?style=flat-square)](LICENSE) [![Python](https://img.shields.io/badge/python-3.8%2B-1f6feb?style=flat-square)](https://www.python.org/) [![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20Android%20%7C%20Docker-6e7781?style=flat-square)](https://github.com/yy158358/marvis-proxy#安装)

</div>

- 🖥 **平台** — Windows · Linux（x86_64 / aarch64）· Android（Termux / PRoot）· Docker；macOS 与 32 位 ARM 没有出票通道
- 🔌 **客户端** — 任何能填 Base URL + API Key 的 OpenAI / Anthropic 兼容客户端，以及脚本里的 `openai` / `anthropic` SDK
- 🧩 **网关** — 可作为 [Magpie](https://github.com/yetone/magpie) 的上游，Claude Code、Codex 等 Agent 统一选模型（见 [接入 Magpie](#接入-magpie)）
- 📦 **依赖** — 无。Python 3.8+ 标准库，拷过去就能跑，默认只监听 `127.0.0.1`
- 🔐 **数据** — 配置、账号、日志、生成的文件全在本机 SQLite，不外发
- 🔄 **指纹可换** — 账号详情点 ⟳，云端跑一次 CI 让官方 SDK 签发新 qimei36（约 27 秒），自动写回
- 🛡 **风控自愈** — 403/4100404 时先换出票通道，再切账号，都不行才整池熔断

> **使用范围**：本项目仅用于协议学习、研究与个人自用。请优先使用官方客户端，**不要使用主账号，不要共享账号，也不要用于商业转售**。

## 下载统计

<!-- stats-chart:start -->
![每日累计下载](https://quickchart.io/chart?c=%7B%22type%22%3A%22line%22%2C%22data%22%3A%7B%22labels%22%3A%5B%2212-12%22%2C%2212-13%22%2C%2212-14%22%2C%2212-15%22%2C%2212-16%22%2C%2212-17%22%2C%2212-18%22%2C%2212-19%22%2C%2212-20%22%2C%2212-21%22%2C%2212-22%22%2C%2212-23%22%2C%2212-24%22%2C%2212-25%22%2C%2212-26%22%2C%2212-27%22%2C%2212-28%22%2C%2212-29%22%2C%2212-30%22%5D%2C%22datasets%22%3A%5B%7B%22label%22%3A%22%E7%B4%AF%E8%AE%A1%E4%B8%8B%E8%BD%BD%22%2C%22data%22%3A%5B626%2C661%2C728%2C746%2C824%2C870%2C973%2C1014%2C1055%2C1069%2C1103%2C1158%2C1203%2C1234%2C1282%2C1318%2C1330%2C1366%2C1546%5D%2C%22borderColor%22%3A%22%231f6feb%22%2C%22backgroundColor%22%3A%22rgba%2831%2C111%2C235%2C0.12%29%22%2C%22fill%22%3Atrue%2C%22tension%22%3A0.3%2C%22borderWidth%22%3A2%2C%22pointRadius%22%3A2%7D%5D%7D%2C%22options%22%3A%7B%22legend%22%3A%7B%22display%22%3Afalse%7D%2C%22plugins%22%3A%7B%22datalabels%22%3A%7B%22display%22%3Afalse%7D%7D%2C%22scales%22%3A%7B%22yAxes%22%3A%5B%7B%22ticks%22%3A%7B%22beginAtZero%22%3Afalse%7D%7D%5D%7D%7D%7D&w=760&h=280&bkg=white&f=png)
<!-- stats-chart:end -->

## 界面

<p align="center"><img src="docs/screenshots/overview.png" width="880" alt="控制台概览"></p>

<table>
<tr>
<td><img src="docs/screenshots/accounts.png" width="430" alt="账号池"></td>
<td><img src="docs/screenshots/usage.png" width="430" alt="用量统计"></td>
</tr>
</table>

## 快速开始

1. **下载**：去 [Releases](https://github.com/yy158358/marvis-proxy/releases) 下对应平台的包——Windows 用 `zip`，Linux / Termux / Docker 用 `tar.gz`，解压。
2. **体检**：`python3 deploy/check.py`，显示「全部就绪」就能出票。
3. **启动**：`sh run.sh start`（Windows 用 `run.bat`，Linux 可 `sudo sh install.sh --systemd` 装服务）。
4. **接线**：打开 <http://127.0.0.1:8088/> → 账号池「＋加号」扫码登录 → 密钥「新建」拿 key → 填进任意兼容客户端。

<details>
<summary><b>请求示例：对话 / Anthropic / 文生图（点击展开）</b></summary>

```sh
# OpenAI 协议
curl http://127.0.0.1:8088/v1/chat/completions \
  -H "Authorization: Bearer mvk_你的key" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-1-flash-261017","messages":[{"role":"user","content":"你好"}]}'

# Anthropic 协议
curl http://127.0.0.1:8088/v1/messages \
  -H "x-api-key: mvk_你的key" \
  -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{"model":"claude-sonnet-4-5","max_tokens":256,"messages":[{"role":"user","content":"你好"}]}'

# 文生图
curl http://127.0.0.1:8088/v1/images/generations \
  -H "Authorization: Bearer mvk_你的key" \
  -H "Content-Type: application/json" \
  -d '{"prompt":"一只橘猫坐在窗台上，写实风格","size":"768x512","wait":true}'
```

`size` 可以写 `1024`（正方形，走白名单）或 `1024x768`（非正方形，每边 256–2048，长短边不超过 3:1）。
`wait: false` 时返回任务 id，用 `/v1/images/tasks/<id>` 查进度。

生成的图可以在控制台「图片」页按时间浏览、搜索、单张删除；保留天数由 `artifact_keep_days`（默认 30）决定。

OpenAI Responses 协议（新版 SDK / agent 会用它）：

```sh
curl http://127.0.0.1:8088/v1/responses \
  -H "Authorization: Bearer mvk_你的key" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-1-flash-261017","input":"用一句话介绍你自己","stream":true}'
```

支持 `input` 字符串或条目数组、`instructions`、`tools` / `tool_choice`、`text.format`、`previous_response_id`。
明确不支持的：`store` 落盘、`background`、音频 / 文件输入；`previous_response_id` 只存在进程内存里，重启即失效。

</details>

## 风控须知

上游按「设备指纹 + 登录态 + 出口 IP」三者关联判断，不是只看 key。下面五条决定了它能不能长期可用：

1. **一个 `qimei36` 只给一台机器用。** 多台同时用会互相踩，全部被拒（`403 / 4100404`）。
2. **最容易触发的三种情况**：刚登录的号、机房或共享出口 IP、突发高并发。被限后观察到的规律是 24 小时起步，再次发生约 48 小时。
3. **加号别贪快**：短时间内连加超过两个号会直接招来风控（新号一登录就 `403 / 4100404`，严重时整池暂停）。加完一个先观察十几分钟，确认能正常出话再加下一个。
4. **一旦命中 `403 / 4100404` 就停手**，别继续重试——继续打只会延长限制，还可能连带同号其它设备。
5. 本项目只做协议转换，**不提供任何绕过风控的手段**，也不保证账号可用性。

## 功能

| 能力 | 说明 |
|---|---|
| 对话 | `/v1/chat/completions`：流式与非流式、多轮、tools / function calling、推理字段 |
| Anthropic 兼容 | `/v1/messages`、`/v1/messages/count_tokens`，可直接接 Claude 风格客户端 |
| Responses 兼容 | `/v1/responses`：文本与 function calling 子集，流式事件齐全，`previous_response_id` 可在同进程内续接 |
| 模型清单 | `/v1/models`：对外名字、上下文与输出上限、能力标记 |
| 文生图 | `/v1/images/generations`：同步或异步，支持正方形与非正方形尺寸，结果落到本地文件 |
| 多账号池 | 加号、启用/禁用、并发上限、每号额度；同一时刻只用一个「在岗」号，不自动轮换 |
| 指纹自动分配 | 加号时首台设备用本机指纹、第二台起在云端产一枚新的；加号不阻塞，进度可查 |
| 云端换指纹 | 账号详情点 ⟳，在你自己的仓库跑一次 CI，官方 SDK 签发新 qimei36 并写回 |
| 风控换通道 | 上游 403/4100404 时按本机可用通道依次换下一条重出票（不换指纹、不换号） |
| 指纹自动分配 | 加号时首台设备用本机指纹、第二台起在云端产一枚新的；加号不阻塞，进度可查 |
| 云端换指纹 | 账号详情点 ⟳，在你自己的仓库跑一次 CI，官方 SDK 签发一枚新 qimei36（约 27 秒），自动写回 |
| 风控换通道 | 上游 `403/4100404` 时按本机可用通道依次换下一条重出票（不换指纹、不换号），仍不行才切号→熔断 |
| 用量统计 | 请求量、token、消耗点数、延迟分位，按天 / 模型 / 账号切分 |
| Web 控制台 | 概览、账号池、用量、图片、Agent（智能体 + 模型）、密钥、日志 |
| 文本护栏 | `sanitize.json` 里的规则，热加载，用来改写会被上游拒绝的固定句式 |
| 全本地 | 配置、数据库、日志、生成的文件都在本机，不外发 |


## 实现方式

| 层 | 位置 | 做什么 |
|---|---|---|
| &nbsp;入口&nbsp; | `serve.py` | 单进程 `ThreadingHTTPServer`，路由、鉴权、静态文件 |
| &nbsp;协议翻译&nbsp; | `api/` | OpenAI / Anthropic 请求 ↔ 上游请求，SSE 流式透传，错误码归一 |
| &nbsp;上游适配&nbsp; | `cap/` | 对话、生图、登录态、余额、出票通道（按平台选可用实现） |
| &nbsp;基础设施&nbsp; | `core/` | 账号池、SQLite 存储、任务队列、备份、配置路径 |
| &nbsp;控制台&nbsp; | `console/static/` | 普通 ES module + 一份 CSS，不打包、不构建、无依赖 |
| &nbsp;工具&nbsp; | `tools/` | 自检、备份、管理命令行、生图 MCP、移动端运行时资产 |
| &nbsp;部署&nbsp; | `deploy/` | `check.py` 体检、`linux/install.sh` 装服务、`docker/` 镜像、`remote_test.sh` 远端验证 |

几个实现上的取舍：

- **只用标准库**：`http.server` + `threading` + `sqlite3` + `urllib`，拷过去就能跑，不用建虚拟环境。
- **单进程多线程**：账号池在内存里排队，SQLite 用 WAL，写操作串行；没有 Redis / 消息队列。
- **流式直通**：上游 SSE 边收边转，不在中间攒整段，首字延迟基本等于上游首字延迟。
- **前端零构建**：改一行 CSS 刷新就生效，不需要 node / npm。
- **状态都在本地**：`data/marvis.db` 一张库管账号、用量、任务、密钥；备份就是拷这个文件。
- **出票不依赖客户端常驻**：arm64 与 x86_64 走随包垫片 / 随包 qemu，Windows 才需要官方客户端。


## 安装

需要 **Python 3.8+**，不装任何第三方包；另需要一个你自己已登录的账号（控制台里加号登录）。
能不能开箱跑起来，取决于本机有没有可用的**出票通道**：

| 平台 | 状态 | 出票通道 |
|---|---|---|
| Android（arm64，Termux / PRoot） | 开箱可用 | `local`，包内自带 `tools/bionic_shim/*.so` |
| Linux **aarch64** | 开箱可用 | `local`，同一套 .so |
| Linux **x86_64** | 可用，需内核允许执行异构 ELF | `qemu`，包内自带静态 qemu 与 aarch64 glibc |
| Docker（amd64 / arm64） | 可用 | 同上，镜像里已备好 |
| Windows x86_64 | 可用（需本机装过官方客户端） | `pure` 默认首选（纯 Python，零依赖；票内 qimei 与请求头同值）；`official`：从客户端自动复制官方原生二进制、由 `Official.exe` 常驻 worker 出票（票内 qimei 恒为本机值，只作兜底） |
| macOS / 32 位 ARM | **不支持** | 无可用通道 |

不确定自己这台行不行，先跑体检：

```sh
python3 deploy/check.py
```

结论「全部就绪」就能出票；报 `Exec format error` 说明这台机器（常见于容器沙箱）不允许执行异构 ELF，换真机或真 VM。

### Android（Termux / PRoot）

```sh
sh run.sh start
```

### Windows

先在机器上装好官方 Windows 客户端（首次出票会自动把它的 `win32-native` 官方原生文件复制到
`tools/official_runtime/win32-native/`，不随仓库分发）。本机设备指纹 `marvis_qimei36` 会在首次启动时
自动从本机客户端读取并写入 `config.json`（真值不写死、不入库），然后：

```bat
run.bat
```

### Linux

一条命令落地（体检 → 写配置 → 装成系统服务 → 起服务）：

```sh
sudo sh install.sh --check                          # 只体检，不改文件
sudo sh install.sh --systemd --qimei <36位十六进制>  # 装成服务并启动
```

`qimei36` 取自你自己的客户端（Windows 客户端的数据目录 / 安卓端的私有目录），填一次即可；
不填也能起服务、开控制台，但每条对话会被上游拒绝（`403 / 4100404`）。

不用 systemd 就直接 `sh run.sh start`——第一次跑会自动把 `shim_dir` / `qemu_bin` / `qemu_rootfs`
补进 `config.json`（x86_64 上顺手把随包 qemu 复制到 `data/.qemu/`），所以也可以先只填
`marvis_qimei36`，再直接 `sh run.sh start`。Docker 两条：

```sh
sudo mkdir -p data logs && sudo chown -R 10001:10001 data logs
MARVIS_QIMEI36=<36位十六进制> docker compose -f deploy/docker/docker-compose.yml up -d --build
```

部署细节与排障见 [`deploy/README.md`](deploy/README.md)。

### macOS

暂不支持。控制台能起来，但请求会在出票这步失败——没有可用通道。

启动后打开 <http://127.0.0.1:8088/>。首次启动会在 `data/` 下建库、按 `config.example.json` 生成配置。

常用命令：

| 命令 | 作用 |
|---|---|
| `run.bat` / `./run.sh start` | 前台启动（`Ctrl+C` 停） |
| `run.bat status` / `./run.sh status` | 看服务与账号池状态 |
| `run.bat stop` / `./run.sh stop` | 停掉后台进程 |
| `python3 deploy/check.py` | 体检：垫片、qemu、依赖闭包、配置、端口 |
| `python3 tools/admin.py key new --note 我的客户端` | 命令行建一把 key |


## 配置

`config.json` 每一项都有默认值，不填也能跑（首次启动按 `config.example.json` 生成）。
升级时模板新增的键会自动补进去，你已有的值（哪怕空串）不会被覆盖，你删过的键不会再被塞回来，写前备份成 `config.json.bak.<时间>`。常用的几项：

| 键 | 默认 | 说明 |
|---|---|---|
| `host` | `127.0.0.1` | 监听地址，局域网共享填 `0.0.0.0`（同时设 `admin_token`） |
| `port` | `8088` | 端口 |
| `data_dir` | `data` | 数据库、日志、生成文件的位置 |
| `admin_token` | `""` | 管理令牌；留空时本机免鉴权 |
| `marvis_qimei36` | `""` | 全局设备指纹（真值，由配置文件传入；源码/模板不写死）；某个账号的 `accounts.qimei36` 为空时回退到这里 |
| `auto_qimei36` | `true` | 加号时从真值池（`data/qimei36_pool_pc.json` / `qimei36_pool.json`）自动分配一枚未占用的真值；池空则留空回退全局值 |
| `uskey_backend` | `auto` | `auto` / `official` / `pure` / `local` / `qemu` / `phone`。`auto` 的顺序：Windows = `pure` → `official` → `local` → `qemu` → `phone`（默认先 `pure`：票内 qimei 就是传入的账号 qimei36，和请求头一致；`official` 的票内 qimei 恒为本机值 `config.marvis_qimei36`，只作兜底）；Linux/Android = `local` → `pure` → `qemu` → `phone` → `official` |
| `shim_dir` | `""` | 垫片目录，空 = 按候选顺序自动探测 |
| `active_account_id` | `null` | 在岗账号；`null` = 用编号最小的启用号 |
| `image_sizes` | `[512,768,1024,1280]` | 正方形生图允许的边长 |
| `image_prompt_hints` | `true` | 把尺寸与张数拼进提示词 |
| `usage_keep_days` | `90` | 用量明细保留天数 |

环境变量优先级高于配置文件：`MARVIS_QIMEI36`、`MARVIS_CONFIG`、`MARVIS_DATA_DIR`、`MARVIS_HOST`、`MARVIS_PORT`、`MARVIS_ADMIN_TOKEN`、`MARVIS_SHIM_DIR`、`MARVIS_USKEY_BACKEND`。

模型表 `models.json` 同样是首次启动自动生成（模板 `models.example.json`），之后升级不会覆盖；
新版本模板里新增的模型会在启动时自动补进你的表——同名的以你为准，你删过的不会被塞回来，写前备份成 `models.json.bak.<时间>`。


### 设备指纹（qimei36）

**必须用服务端签发过的真值。** 本地算出来的 36 位十六进制虽然格式合法，但上游只放行一两次
就 `403 / 4100404` —— 这正是早期离线生成器被删掉的原因。

真值有三条来路，**按推荐顺序**：

| 来源 | 做法 | 说明 |
|---|---|---|
| **云端产**（最省事） | 账号详情点 ⟳ | 在你自己的仓库跑一次 CI，官方 SDK 签发一枚（约 27 秒），自动写回。见 [云端换指纹](#云端换指纹) |
| **本机客户端** | 什么都不用做 | 首次启动 `serve.py` 会自动从本机已装的 Marvis 客户端读出真值，写进 `config.json` 的 `marvis_qimei36`（源码/模板里没有任何真实指纹） |
| **手动填** | 控制台「填指纹」或 `POST /admin/accounts/<id>/qimei` | 从其他真实设备取到的值 |

**两条边界要知道：**

- **`3000` 段（Windows 通道）和 `1000` 段（Android 通道）都能用**，服务端都认
- **票内那枚 qimei 才是硬门槛**：`official` 通道的票内恒为你本机真值，生成值只出现在请求头（而请求头不校验一致性）；`pure` 通道则是「票内填什么就是什么」，所以 pure 必须用真值

一台设备一枚，同一时间只能一台在用（见上文风控须知第 1 条）。

填之前可以验一下它此刻能不能用：

```sh
python3 tools/qimei36_check.py <qimei36>                       # 可用 / 新设备窗口 / 不可用
python3 tools/qimei36_check.py --pool data/qimei36_pool_pc.json
```

## 接入 Magpie

[Magpie](https://github.com/yetone/magpie) 是本机的 AI 网关（默认 `127.0.0.1:3425`）。在它里面添加一次本项目，Claude Code、Codex 这些 Agent 就能统一选模型。

### 一键导入

Magpie 官方的导入链接，打开后先展示要添加的内容，按「添加」才保存：

[→ 把 Marvis Proxy 添加到 Magpie](https://usemagpie.ai/import#name=Marvis%20Proxy&id=marvis-proxy&chat=http%3A%2F%2F127.0.0.1%3A8088%2Fv1&anthropic=http%3A%2F%2F127.0.0.1%3A8088&website=https%3A%2F%2Fgithub.com%2Fyy158358%2Fmarvis-proxy&icon=https%3A%2F%2Fcdn.jsdelivr.net%2Fgh%2Fyy158358%2Fmarvis-proxy%40main%2Fdocs%2Ficon.svg)

命令行也可以：

```sh
magpie import "magpie://import?name=Marvis%20Proxy&id=marvis-proxy&chat=http%3A%2F%2F127.0.0.1%3A8088%2Fv1&anthropic=http%3A%2F%2F127.0.0.1%3A8088&website=https%3A%2F%2Fgithub.com%2Fyy158358%2Fmarvis-proxy&icon=https%3A%2F%2Fcdn.jsdelivr.net%2Fgh%2Fyy158358%2Fmarvis-proxy%40main%2Fdocs%2Ficon.svg"
```

导入后 Magpie 会问你要 API Key，填控制台「密钥」页里新建的那把就行。

### 手动添加

| 字段 | 值 |
| --- | --- |
| OpenAI Chat Base URL | `http://127.0.0.1:8088/v1` |
| Anthropic URL | `http://127.0.0.1:8088` |
| Responses URL | 留空 |
| API Key | 控制台「密钥」里新建的那把 |

- 上面两种方式写的都是 `127.0.0.1:8088`：Magpie 和本项目在同一台机器上可直接用；不在同一台时，把 `config.json` 的 `host` 改成 `0.0.0.0`，再在 Magpie 里把地址改成对方的内网 IP。
- 本项目没有 `/v1/responses`，这一栏留空；只发 Responses 请求的客户端，交给 Magpie 转成 Chat 协议。
- 不要在 Magpie 里配多个 provider 自动轮换：上游按设备指纹判定，轮换会直接撞 `403`。


## 常见问题

**`403 / 4100404`（客户端通用错误：请求被风控拦截）**
设备指纹缺失或被上游判定异常。填好 `marvis_qimei36`；同一个指纹不要多台机器同时用（会互相踩）。
如果是 x86_64 且版本早于 0.3.3：那时 qemu 通道的指纹由 `libqimei_patched.so` 在模拟环境里自己推算，
和你填的不是同一个，出票成功也必然 403 —— 升级到 0.3.3 后改用你填的指纹。

**`/health` 里 `uskey.ok` 是 false**
出票通道没就绪。跑 `python3 deploy/check.py`，它会指出缺垫片、缺 glibc、还是缺指纹。

**控制台打不开 / 端口被占用**
换 `port`，或 `./run.sh stop` 之后重开；`./run.sh status` 会显示当前监听。

**`401` 缺少或无效的 API Key**
建过至少一把启用的 key 之后，`/v1/*` 就必须带 key。客户端里填 `Authorization: Bearer mvk_...`
（Anthropic 协议是 `x-api-key`）。

**容器里报 `Permission denied` 写 `data/`**
镜像以 uid 10001 运行，宿主机目录要同属主：`sudo chown -R 10001:10001 data logs`。

**x86_64 上报 `Exec format error`**
这台机器的内核不允许执行异构 ELF（常见于受限容器）。换真机 / 真 VM，或直接用 arm64。
判据：`cat /proc/sys/fs/binfmt_misc/status`，没有这个文件就是没挂 binfmt_misc。

**Android 上报 `failed to map segment` 或 `Permission denied`**
仓库放在 `/sdcard`（FUSE，noexec）。挪到 `/opt`、`$HOME` 这类真实文件系统再跑。

**一个号能一直用吗，多号怎么排**
服务端不轮换、不自动换号：所有请求都走控制台里「在用」的那个号。
推荐用法是**先用一个号，打满了或不可用了，再手动切到下一个**——多号来回切更容易被上游盯上。
某个号被限之后，观察到的规律是大约 24 小时起步、再次发生要 48 小时左右，中间偶有短暂窗口；这不是保证。

**生图很慢**
上游出图本身通常 50–80 秒，模型侧不设更短的超时；`wait: true` 会一直等到出图或超时（默认 480 秒）。
并发张数由 `image_workers` 控制。额度按张扣，失败也可能扣。

**生成的文件在哪**
`data/files/`，通过 `/files/<名字>` 访问；`artifact_keep_days` 到期自动清理。

**数据怎么备份**
`data/marvis.db` 就是全部状态；控制台「概览 → 备份」或 `python3 tools/backup_now.py` 会打一个带时间戳的包。
恢复时停服务、换回 db 再启动。


## 云端换指纹

**为什么必须云端产**：36 位真值只有服务端能签发，本地算出来的值上游只放行一两次就 `403 / 4100404`（这正是早期生成器被删掉的原因）；官方 SDK 只在 Windows 上跑，且设备身份与「本机特征」绑定。GitHub Actions 每次都是全新 runner = 一台新设备 = 一枚新指纹。

### 用起来长什么样

```
账号详情 → 指纹那一行
  0123456789abcdef0123456730001234ac1e    ✏️     ⟳
                                         填真值   云端换（约 27 秒）
```

点 ⟳ → 触发一次 CI → 服务端签发新真值 → 自动写回该账号 → 探活可验证 200。

**仓库完全是你自己的** —— 项目不预置任何人的仓库地址，`config.example.json` 里 `qimei_gh_repo` 是空字符串，必须自己填。

### 三种 GitHub 授权方式

| 方式 | 用户操作 | 需要 secret | 适合 |
|---|---|---|---|
| **设备码**（推荐，可随项目分发） | 点按钮，粘 8 位配对码，点 Authorize | ❌ | 所有部署者 |
| 网页 OAuth | 点按钮，弹窗里授权 | ✅（自己注册） | 有自己的 OAuth App |
| 手工 PAT | 自己建 token 填进去 | — | 不想开 OAuth |

**设备码为什么能分发**：只用 `client_id`（本就公开的标识），不需要 `client_secret`。作者注册一个 OAuth App 把 `client_id` 写进 `config.example.json`，所有用户开箱即用 —— 但拿到的 token 永远是**用户自己**的账号。

> 注册 OAuth App：`Application name` 随便填，Callback 填 `http://localhost:8088/admin/github/callback`，**务必勾 `Enable Device Flow`**，复制 `Client ID` 填进配置。设备码不读回调地址，用户改端口/改地址都不影响。

> **连不上 GitHub（`WinError 10060` 超时 / `10054` 连接被重置）**：说明这台机器需要走代理。在 `config.json` 加 `"github_proxy": "http://127.0.0.1:7890"`（或设环境变量 `HTTPS_PROXY`），重启服务后再点；设备码、网页授权、云端产指纹的 GitHub 请求都会走它。

### 仓库里最终要有两个东西

一键初始化会**自动**建好，不需要手动准备。想知道它往仓库里放了什么：

| 位置 | 内容 | 作用 |
|---|---|---|
| `.github/workflows/qimei-fast.yml` | `workflow_dispatch` 单 job（Windows runner） | 收到触发就在全新 runner 上跑官方 SDK，读出 qimei36 打到日志 |
| `Releases → tag v2-bins → bins-pack.tgz` | 约 5 MB 的 tar | CI 运行时下载解压，`grab.py` 调 SDK 并输出 `Q36_RESULT=` |

**bins-pack.tgz 里是哪 5 个文件**：`beacon_wrapper.dll`、`qimei.dll`、`beacon_napi.node`、`qimei_napi.node`、`beacon_sdk.dll`。它们从**本机已装的 Marvis 客户端**复制（`C:\Program Files\Tencent\Marvis\Application\<ver>\win32-native`，或 `MARVIS_OFFICIAL_NATIVE` 指向的目录）。

**准备条件只有三条**：

```
① 一个空的私有仓库（默认名 runtime-bins，可自定义；建议不要勾 README）
② 一台装过 Marvis 客户端的 Windows 机器 —— 提供那 5 个原生库
③ 一个能读写该仓库的 GitHub 授权（设备码即可，不需要建 PAT）
```

**换机器时**：仓库里已有 `bins-pack.tgz` 就不需要再装客户端 —— 点「检查仓库」看到「已有原生库 5.0 MB」，直接能用。

### 加号时的分配规则

```
加第一个号  → 直接用 config.marvis_qimei36（本机真值），秒回
加第二个起  → 投递后台队列，云端产新值（约 27 秒），加号立即返回
             进度：POST /admin/accounts/<id>/qimei_task
云端不可用  → 留空，回退全局值，账号照样能用
```

多个号同时加会排队串行，不会同时打多个 CI。

### 特性与限制

| 项 | 说明 |
|---|---|
| 耗时 | 平均 27 秒（最快 14 秒） |
| 段位 | `3000`（Windows 通道；Android 通道官方 SDK 不签发） |
| 额度 | 用你自己仓库的 Actions 免费额度（私有 2000 分钟/月 ≈ 1300 次） |
| 有效性 | 服务端签发的真值，实测同一枚连用 10 次不掉 |
| 跨天 | 长期有效性未验证，建议定期换 |

### 接口

```http
GET  /admin/qimei_cloud                   状态（仓库 / bins / 本机原生库 / 授权）
POST /admin/qimei_cloud/save              {repo, token}
POST /admin/qimei_cloud/init              {repo_name, token, create_repo}
POST /admin/accounts/{id}/rotate_qimei    云端产一枚并写回该账号
POST /admin/accounts/{id}/qimei_task      查后台产指纹进度
GET  /admin/github/status                 OAuth / 设备码是否就绪
POST /admin/github/device/start           申请 8 位配对码
POST /admin/github/device/poll            轮询授权结果
GET  /admin/github/login                  网页 OAuth 跳转（需配 client_secret）
```

---

## 风控换通道重试

上游回 `403 / 4100404` 时按这个顺序处理：

```
① 换出票通道   local → pure → qemu → phone（只在本机真正可用的通道之间轮换）
               不换指纹、不换号 —— 换通道出去的是同一枚 qimei36，
               若风控针对的是票的某个特征，换通道可能绕过去
② 换账号       按 id 顺序切到池里下一个正常号
③ 整池熔断     risk_pause_sec（默认 900 秒）
```

**开关**：`risk_rotate_channel`（默认 true）、`risk_switch_account`（默认 true）、`risk_pause_sec`。

**不会自动换指纹** —— 换指纹要云端产（约 27 秒），不适合放在请求路径上。

**两条使用铁律**（本页 [风控须知](#风控须知) 也提到）：

- **同一个指纹不要挂在多个账号下同时使用**
- **别连着加号** —— 短时间内加超过两个号同样会被风控

---

## 贡献

- 提 issue 请带上：平台、`/health` 输出、`python3 deploy/check.py` 的输出、相关日志片段（注意抹掉 key 与账号信息）。
- 改代码前先跑 `sh deploy/remote_test.sh`（体检 → 冷启动 → 容器/原生链路），绿了再提 PR。
- 不要提交 `data/`、`logs/`、`backups/`、`config.json`、任何账号凭据或本地缓存。
- 保持「只用标准库」这条线；引入第三方依赖的 PR 需要先讨论。

## 许可

MIT，见 [LICENSE](LICENSE)。随包二进制（静态 QEMU、aarch64 glibc）的许可与替代做法见 [THIRD-PARTY.md](THIRD-PARTY.md)。
使用前请自行确认你所在地区的法律和上游服务的用户协议是否允许；使用本项目产生的一切后果由使用者自负。
