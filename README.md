<div align="center">

# 马维斯反代

**Marvis-proxy** — 把马维斯账号里的对话与文生图，封装成本机可用的 OpenAI / Anthropic 兼容接口

[![Release](https://img.shields.io/github/v/release/yy158358/marvis-proxy?sort=semver&style=flat-square&color=1f6feb)](https://github.com/yy158358/marvis-proxy/releases) [![License: MIT](https://img.shields.io/badge/license-MIT-1f6feb?style=flat-square)](LICENSE) [![Python](https://img.shields.io/badge/python-3.8%2B-1f6feb?style=flat-square)](https://www.python.org/) [![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20Android%20%7C%20Docker-6e7781?style=flat-square)](#安装)

</div>

> **使用范围**：本项目仅用于协议学习、研究与个人自用。请优先使用官方客户端，**不要使用主账号，不要共享账号，也不要用于商业转售**。

---

## 这是什么

一个纯 Python 的本地反代：把你自己的马维斯账号，变成 `http://127.0.0.1:8088/v1/...` 这样的 OpenAI / Anthropic 兼容接口，任何能填 Base URL + API Key 的客户端都能用。

**几个要点：**

- **零依赖** — Python 3.8+ 标准库，拷过去就能跑，默认只监听 `127.0.0.1`
- **全本地** — 配置、账号、日志、生成的图片都在本机 SQLite，不外发
- **四协议** — OpenAI `/v1/chat/completions`、Anthropic `/v1/messages`、`/v1/responses`、`/v1/images/generations`
- **多账号池** — 加号、并发上限、每号额度；同一时刻只用一个「在岗」号，不自动轮换（便于定位问题）
- **指纹可换** — 账号详情点 ⟳，云端跑一次 CI 让官方 SDK 签发新 qimei36（约 27 秒），自动写回
- **风控自愈** — 403/4100404 时先换出票通道，再切账号，都不行才整池熔断

| 平台 | 出票通道 | 开箱可用 |
|---|---|---|
| Android（arm64, Termux/PRoot） | `local`（包内自带垫片） | ✅ |
| Linux aarch64 | `local`（同一套垫片） | ✅ |
| Linux x86_64 | `qemu`（包内自带静态 qemu + aarch64 glibc） | ✅（需内核允许异构 ELF） |
| Docker amd64/arm64 | 同上，镜像已备好 | ✅ |
| Windows x86_64 | `official`（从本机官方客户端复制原生库） | ✅（需装过官方客户端） |
| macOS / 32 位 ARM | 无 | ❌ |

不确定就先体检：`python3 deploy/check.py` —— 显示「全部就绪」就能出票。

---

## 快速开始

```sh
# 1. 下载（Windows 用 zip，其余用 tar.gz）
#    https://github.com/yy158358/marvis-proxy/releases

# 2. 体检
python3 deploy/check.py

# 3. 启动
sh run.sh start          # Windows 用 run.bat
                         # Linux 可装成系统服务：sudo sh install.sh --systemd --qimei <36位十六进制>

# 4. 接线（打开浏览器）
#    http://127.0.0.1:8088/
#    账号池 → ＋加号 → 扫码登录
#    密钥   → 新建   → 拿到 mvk_xxx
#    填进任意 OpenAI / Anthropic 兼容客户端
```

### 请求示例

```sh
# OpenAI 协议
curl http://127.0.0.1:8088/v1/chat/completions \
  -H "Authorization: Bearer mvk_你的key" -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-1-flash-261017","messages":[{"role":"user","content":"你好"}]}'

# Anthropic 协议
curl http://127.0.0.1:8088/v1/messages \
  -H "x-api-key: mvk_你的key" -H "anthropic-version: 2023-06-01" -H "Content-Type: application/json" \
  -d '{"model":"claude-sonnet-4-5","max_tokens":256,"messages":[{"role":"user","content":"你好"}]}'

# 文生图
curl http://127.0.0.1:8088/v1/images/generations \
  -H "Authorization: Bearer mvk_你的key" -H "Content-Type: application/json" \
  -d '{"model":"hunyuan-image-3.0","prompt":"一只猫","size":"1024x1024"}'
```

### 各平台启动

| 平台 | 命令 |
|---|---|
| Android / Termux / PRoot | `sh run.sh start` |
| Windows | 先装官方客户端，然后 `run.bat` |
| Linux | `sudo sh install.sh --systemd` 或 `sh run.sh start` |
| Docker | `docker compose -f deploy/docker/docker-compose.yml up -d` |

**Windows 特别说明**：首次出票会把本机客户端的官方原生库复制到 `tools/official_runtime/win32-native/`（不随仓库分发）；`marvis_qimei36` 也会在首次启动时自动从客户端读出并写入 `config.json`。

---

## 出票通道

出票 = 拿到一张能通过上游校验的 `uskey` 票。四条通道，按平台各排一份顺序：

| 平台 | 顺序 |
|---|---|
| Windows | `pure` → `official` → `local` → `qemu` → `phone` |
| POSIX（Android/Linux/容器） | `local` → `pure` → `qemu` → `phone` → `official` |

- **`local`** — 跑本机 Android 版 `libqimei.so`（包内自带垫片 `.so`）
- **`pure`** — 纯 Python 实现，零依赖；需要有真值 qimei36
- **`qemu`** — x86_64 Linux 上用包内 qemu 跑 aarch64 垫片
- **`official`** — 官方原生库 + `Official.exe` 宿主（Windows）
- **`phone`** — 手机上单跑垫片

某条通道报错会自动换下一条（`uskey_backend=auto`）。想固定某条就设 `uskey_backend`。

---

## 云端换指纹

**为什么必须云端产**：36 位真值只有服务端能签发，本地算出来的值上游只放行一两次就 `403 / 4100404`；官方 SDK 只在 Windows 上跑，且设备身份与「本机特征」绑定。GitHub Actions 每次都是全新 runner = 一台新设备 = 一枚新指纹。

### 怎么用

```
账号详情 → 指纹那一行
  2d876ab562b0639ab03a9c9b100019d1ac18    ✏️     ⟳
                                         填真值   云端换（约 27 秒）
```

点 ⟳ → 触发一次 CI → 服务端签发新真值 → 自动写回 → 探活可验证 200。

**这个仓库完全是你自己的** —— 项目不预置任何人的仓库地址，`config.example.json` 里 `qimei_gh_repo` 是空字符串，必须自己填。

### 三种 GitHub 授权方式

| 方式 | 用户操作 | 需要 secret | 适合 |
|---|---|---|---|
| **设备码**（推荐，可随项目分发） | 点按钮，粘 8 位配对码，点 Authorize | ❌ | 所有部署者 |
| 网页 OAuth | 点按钮，弹窗里授权 | ✅（自己注册） | 有自己的 OAuth App |
| 手工 PAT | 自己建 token 填进去 | — | 不想开 OAuth |

**设备码为什么能分发**：只用 `client_id`（本就公开），不需要 `client_secret`。作者注册一个 OAuth App 把 `client_id` 写进 `config.example.json`，所有用户开箱即用 —— 但 token 永远是**用户自己**的账号。

> 注册 OAuth App：`Application name` 随便填，Callback 填 `http://localhost:8088/admin/github/callback`，**务必勾 `Enable Device Flow`**，复制 `Client ID` 填进配置。设备码不读回调地址，用户改端口/改地址都不影响。

### 仓库里最终要有两个东西

一键初始化会**自动**建好，不需要手动准备。如果你想知道它到底往仓库里放了什么：

| 位置 | 内容 | 作用 |
|---|---|---|
| `.github/workflows/qimei-fast.yml` | 一个 `workflow_dispatch` 的单 job（Windows runner） | 收到触发就在全新 runner 上跑官方 SDK，读出 qimei36 打到日志 |
| `Releases → tag v2-bins → bins-pack.tgz` | 约 5 MB 的 tar，里面是 5 个原生库 + `grab.py` | CI 运行时下载解压，`grab.py` 负责调 SDK 并输出 `Q36_RESULT=` |

**bins-pack.tgz 里具体是哪 5 个文件：**

```
beacon_wrapper.dll    qimei.dll    beacon_napi.node
qimei_napi.node       beacon_sdk.dll
```

它们从**本机已装的 Marvis 客户端**复制：`C:\Program Files\Tencent\Marvis\Application\<ver>\win32-native`，或 `MARVIS_OFFICIAL_NATIVE` 指向的目录。

**所以准备条件是：**

```
① 一个空的私有仓库（默认名 runtime-bins，可自定义；建议不要勾 README）
② 一台装过 Marvis 客户端的 Windows 机器 —— 用来提供那 5 个原生库
③ 一个能读写该仓库的 GitHub 授权（设备码授权即可，不需要建 PAT）
```

**换机器时**：只要仓库里已经有 `bins-pack.tgz`，新机器**不需要**再装 Marvis 客户端 —— 点「检查仓库」看到「已有原生库 5.0 MB」，直接就能用。

### 加号时的分配规则

```
加第一个号  → 直接用 config.marvis_qimei36（本机真值），秒回
加第二个起  → 投递后台队列，云端产新值（约 27 秒），加号立即返回
             进度：POST /admin/accounts/<id>/qimei_task
云端不可用  → 留空，回退全局值，账号照样能用
```

多个号同时加会排队串行，不会同时打多个 CI。

### 限制

| 项 | 说明 |
|---|---|
| 耗时 | 平均 27 秒（最快 14 秒） |
| 段位 | `3000`（Windows 通道；Android 通道官方 SDK 不签发） |
| 额度 | 用你自己仓库的 Actions 免费额度（私有 2000 分钟/月 ≈ 1300 次） |
| 有效性 | 服务端签发的真值，实测同一枚连用 10 次不掉 |
| 跨天 | 长期有效性未验证，建议定期换 |

---

## 风控与重试

上游回 `403 / 4100404` 时按这个顺序处理：

```
① 换出票通道   local → pure → qemu → phone（只在本机真正可用的通道之间轮换）
               不换指纹、不换号 —— 换通道出去的是同一枚 qimei36，
               若风控针对的是票的某个特征，换通道可能绕过去
② 换账号       按 id 顺序切到池里下一个正常号
③ 整池熔断     risk_pause_sec（默认 900 秒）
```

**注意**：不会自动换指纹 —— 那要云端产（约 27 秒），不适合放在请求路径上。

**两条使用铁律**：

- **同一个指纹不要挂在多个账号下同时使用** —— 多台同时用会被风控（403 / 4100404）
- **别连着加号** —— 短时间内加超过两个号同样会被风控

---

## 配置

`config.json`（从 `config.example.json` 复制）。常用项：

```json
{
  "port": 8088,
  "host": "127.0.0.1",
  "uskey_backend": "auto",          // auto / local / pure / qemu / official / phone
  "marvis_qimei36": "",             // 本机真值；首台设备加号时直接用它
  "auto_qimei36": true,             // 加号时自动分配指纹
  "auto_qimei36_cloud": true,       // 需要时云端产
  "risk_rotate_channel": true,      // 风控时换出票通道
  "risk_switch_account": true,      // 风控时切账号
  "risk_pause_sec": 900,            // 都不行时熔断多久
  "qimei_gh_repo": "",              // 云端产指纹用的仓库，如 "你的用户名/runtime-bins"
  "qimei_gh_token": "",             // 设备码授权后自动写入
  "github_oauth_client_id": "",     // OAuth App 的 Client ID（设备码只需这个）
  "github_oauth_client_secret": ""  // 保持空
}
```

**设备指纹**：`marvis_qimei36` 是本机真值，首次启动会尝试从本机客户端日志自动读出并写入。账号级指纹优先于它；账号留空就回退全局值。

---

## 主要接口

| 端点 | 说明 |
|---|---|
| `POST /v1/chat/completions` | OpenAI 对话（流式/非流式、多轮、tools、推理字段） |
| `POST /v1/messages` | Anthropic 对话 |
| `POST /v1/messages/count_tokens` | Anthropic token 计数 |
| `POST /v1/responses` | Responses 协议 |
| `POST /v1/images/generations` | 文生图（同步/异步） |
| `GET /v1/models` | 模型清单 |
| `GET /admin/accounts` | 账号池 |
| `POST /admin/accounts/{id}/{action}` | `use/probe/refresh/disable/enable/delete/note/qimei/rotate_qimei/qimei_task` |
| `POST /admin/qimei_cloud/{save,init}` | 云端产指纹配置与初始化 |
| `POST /admin/github/device/{start,poll}` | 设备码授权 |
| `GET /admin/usage` `/admin/cost` `/admin/keys` | 用量、花费、密钥 |
| `GET /health` | 健康检查 |

---

## 接入 Magpie

作为 [Magpie](https://github.com/yetone/magpie) 的上游，Claude Code、Codex 等 Agent 统一选模型：

```
Base URL : http://127.0.0.1:8088/v1
API Key  : mvk_你的key
```

---

## 常见问题

**Q：启动后控制台打不开 / 空白**
A：先看终端有没有报错；再看浏览器控制台。JS 报 `Missing } in template expression` 说明前端文件损坏，重下包。

**Q：加号后指纹一直空着**
A：看 `POST /admin/accounts/<id>/qimei_task` 的状态。`pending` = 云端还在产（约 27 秒）；`failed` = 云端通道不通，检查 `qimei_gh_repo` / token / 仓库里有没有 bins。

**Q：`Exec format error`**
A：这台机器不允许执行异构 ELF（常见于容器沙箱），换真机或真 VM。

**Q：403 / 4100404 一直不消**
A：先确认不是「同一指纹挂在多个账号」。排除后基本是出口 IP 或环境级风控，等熔断期过或换网络。

**Q：下载统计为什么不更新**
A：`stats.yml` 每天 09:20 跑一次，结果提交到 `stats/history.json`。如果那个文件被 `.gitignore` 掉了就永远不更新。

---

## 贡献

见 [CONTRIBUTING](docs/) 与 [SECURITY.md](SECURITY.md)。CI 覆盖：脚本语法、部署回归、账号池冒烟、Python 导入、前端 JS 模板嵌套、配置键完整性、隐私防线、云端模块单测、换通道单测，外加 docker/native × x86_64/arm64 四条链路。

## 许可

MIT，见 [LICENSE](LICENSE)。
