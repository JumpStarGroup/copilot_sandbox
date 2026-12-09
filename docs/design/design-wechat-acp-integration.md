# Copilot Sandbox 微信Claw集成技术设计

## 1. 文档、依据与审批状态

| 项目 | 内容 |
| --- | --- |
| task-key | `wechat-acp-integration` |
| 文档版本 | v1.3，2026-12-08 |
| 当前阶段 | **第 15 节联合修订已批准并交 SDLCRole_Dev 实施** |
| 需求依据 | [req-wechat-acp-integration.md](../requirements/req-wechat-acp-integration.md) v1.2；AC-01～AC-09 |
| 业务确认来源 | 需求第 2 节记录的用户请求与结构化回答，包括后续 Env 默认名称、兼容规则及新增资格的明确决定；不是设计批准 |
| 工作目录 | `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox` |
| 分支 | `agents/wechat-acp-integration-copilot-sandbox` |
| 代码基线 | v1.2 历史基线 `30a7349baf3436bd73c276f31c24a9b74566514d`；v1.3 以当前分支未提交实现及[开发记录 v1.0](../development/dev-wechat-acp-integration.md)为调查输入，不覆盖已有改动 |
| 项目契约 | [工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md) 第 1.2、2、3、5、6 节；[README](../../README.md)；[Architect 角色](../../.github/agents/SDLCRole_Architect.agent.md)；[总体设计](../design.md) |
| 本轮授权 | 本 worktree 只读调查、本机技术设计；可只读调查指定公开上游；不修改需求、产品或测试，不安装依赖、启动服务、登录微信、执行迁移/云变更、提交、推送或 PR |
| Issue | **未关联，登记及阶段同步阻塞**；无 Issue/评论 URL |
| 审批 | v1.2 历史批准见第 14.2 节；v1.3 批准见第 15.7 节 |

Issue 状态沿用需求第 6.2 节：MCP 已完成两组查重并排除 #5/#2；没有写工具；用户授权等效 `gh` 写入，但实际创建退出码 4（未认证），未取得编号。用户已明确选择先继续本机设计、保留阻塞。本轮不重试登记、不探查其他配置或凭据、不伪造链接。能力恢复后由 PM 先核对是否已登记，再恢复同一任务一个 Issue 的登记、回写与设计评论。

第 2～14 节保留 v1.2 历史设计。第 15 节集中列出 v1.3 拟替代的契约，获批准后以第 15 节为准；未列出的权限、资源资格、单槽、仅移除记录、Memory 及安全约束继续沿用。草案不是现有功能或验证通过证据。

## 2. 已核实事实与技术结论

### 2.1 本仓库静态核查

| 已读取位置 | 事实及设计影响 |
| --- | --- |
| `backend/models.py` | SQLAlchemy；资源自身持久化 operation/stage/id、租约；无微信实体。`request_id` 一对一资源不应被复制成微信一对一结构 |
| `backend/app.py` | `serialize_resource` 分开生命周期、授权、PAT 历史；`owned_resource` 与允许管理员查看的路径不同；JWT Cookie、`X-CSRF-Token`；资源响应已有 `no-store` |
| `backend/service.py` | `has_resource_authorization` 支持 `authorized`、`pat_ready`，legacy 依赖用户有效授权；`has_pat_update_history` 仅限 PAT。资源变更以条件 UPDATE、事务和审计控制并发 |
| `backend/worker.py` | `claim_next` 条件领取、租约、防旧结果覆盖；`_initialize` 远端核对 Running，成功审计 `host_initialization_finished`；不能把资源 ID 或 Azure ID 存在视为激活完成 |
| `backend/azure_sandboxes.py` | `execute_command` 调 `POST .../executeShellCommand`，将 command/args 经 `shlex.join`；返回 exitCode/stdout/stderr，异常区分未知结果。不存在上游微信远程 API |
| `backend/sandbox_host.py`、`host_process.py`、`device_flow.py` | 已有 systemd host、脚本远程执行、隔离 HOME/环境等不同认证路径；PAT host 使用 root/HOME，Device Flow 有独立 HOME/安全存储约束，不能假设两种路径能用同一认证目录 |
| `backend/device_codes.py`、`configuration.py` | Fernet 加密短期用户码绑定资源/操作；配置白名单、API/worker 透传、脱敏必须显式扩展，不能只加 `.env` |
| `migrations/versions/0005_pat_renewal.py`、`database.py` | 当前迁移头 0005；PAT 通过历史 host 审计回填；启动只检查 schema，不自动迁移 |
| `frontend/src/main.jsx`、`i18n.js`、`style.css` | React/Ant Design；中英文；资源行独立按钮、弹窗、超时/结果未知反馈；没有前端单测 runner。构建不是浏览器验收 |
| `backend/Dockerfile`、Compose、`infra/aca-first-apps.bicep`、`scripts/start.py`、`scripts/native.py` | API/worker 用 Python 镜像，共享配置白名单；不应把 bridge 放进平台进程或让 API 长期托管扫码 |
| `tests/test_api.py`、`test_service.py`、`test_worker.py`、`test_azure_sandboxes.py`、`test_migrations.py`，`tests/integration`、`tests/e2e` | 可沿用模拟云端、专用 MySQL、Python Playwright；需增加本功能覆盖，不能将模拟结果当 AC-09 |

这是文件阅读/静态推断，不是执行证据。README 中既有云测试结论只作为历史背景，不是本任务测试结果。

### 2.2 上游固定版本与实际接口

2026-12-08 通过只读 GitHub MCP `get_commit(main)` 解析为：

- 仓库：<https://github.com/formulahendry/wechat-acp>
- **固定提交：`4b787a5893d879005a6f0a7ebcf9f29ac033a607`**；package version `0.10.0`。
- 本设计不安装 npm `latest`，不在运行时解析 main，不把同名 npm 包视为已核对的相同构建。
- [package.json](https://github.com/formulahendry/wechat-acp/blob/4b787a5893d879005a6f0a7ebcf9f29ac033a607/package.json)：MIT、ESM、Node >=20，导出 `dist/src/index.js`；`build=tsc`。锁文件 v3，184 个 package 条目（含根/开发依赖），有 integrity；不等于已做供应链漏洞审查。
- 本轮用 Python 标准库仅在内存下载、计算 SHA-256，未写归档或安装：

| 固定对象 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `https://codeload.github.com/formulahendry/wechat-acp/tar.gz/4b787a5893d879005a6f0a7ebcf9f29ac033a607` | 487812 | `335ea4425b714c80a030507ef73c84b086ec021d2cc247b621296db943df2791` |
| 该提交 `package-lock.json` | 87634 | `d7ac39f07decd7671ee3d71e59bd3b4e223bdb6ae701fbc920030a523129d1fd` |
| 该提交 `package.json` | 1472 | `1bdcfcf44c6fdc11716bdbce9fc16d13ceffec19ff7897b017efe5620121f32d` |

固定提交源码核查结果：

1. [index.ts](https://github.com/formulahendry/wechat-acp/blob/4b787a5893d879005a6f0a7ebcf9f29ac033a607/src/index.ts) 导出 `WeChatAcpBridge`、`defaultConfig` 等；不是 HTTP 管理服务。
2. [bridge.ts](https://github.com/formulahendry/wechat-acp/blob/4b787a5893d879005a6f0a7ebcf9f29ac033a607/src/bridge.ts) 的 `start({forceLogin?, renderQrUrl?})` 先登录再启动 SessionManager，并 **await 长轮询**；Promise resolve 不表示“刚刚登录成功”。没有公开 login-success/health 回调。
3. [auth.ts](https://github.com/formulahendry/wechat-acp/blob/4b787a5893d879005a6f0a7ebcf9f29ac033a607/src/weixin/auth.ts) 只在 `confirmed` 分支写 `token.json`，字段含 token、baseUrl、accountId、userId、savedAt；写入非原子。默认五分钟登录循环，二维码 expired 时最多刷新三次并再次回调；没有公开单次二维码绝对到期值。不能伪造“已扫码但未确认”状态。
4. [config.ts](https://github.com/formulahendry/wechat-acp/blob/4b787a5893d879005a6f0a7ebcf9f29ac033a607/src/config.ts) 中命名 instance 使用 `~/.wechat-acp/instances/<instance>`；上游允许 1～64 位及 `._-`，平台输入必须另按需求更严格校验。Copilot preset 实际是 `npx @github/copilot --acp --yolo --enable-all-github-mcp-tools`，不可直接照用。
5. [client.ts](https://github.com/formulahendry/wechat-acp/blob/4b787a5893d879005a6f0a7ebcf9f29ac033a607/src/acp/client.ts) 的 `requestPermission` 自动选择 allow；即使去掉 `--yolo` 也**不是人工确认模式**，且 client 提供文件访问能力。
6. bridge 是一个 bot 对多个微信用户、每用户独立 ACP session；公开 `handleMessage` 可以在适配器子类入口过滤。不能以 `maxConcurrentUsers=1` 代替身份访问控制。
7. `agent-manager.ts` 启动 agent 时合并 `process.env`，stderr 继承；只设置 `agent.env` 不足以清掉危险环境变量。`artifacts/server.ts` 会启动 127.0.0.1 随机端口的文件 MCP；这不是供平台调用的远程管理端口。
8. `monitor.ts` 会持续重试网络错误，token 失效甚至等待一小时；进程活着不能代表微信可用。`telemetry/index.ts` 支持 `WECHAT_ACP_TELEMETRY=0`；本方案禁用遥测并不调用其初始化。

### 2.3 调查边界

没有运行上游构建、Copilot ACP、Sandbox 登录、systemd 或微信消息；没有读取实际账号凭据。曾尝试公开 Azure execute/commands 文档路径，均 404，不作为语义证据；公开 GitHub REST main 查询 403，随后用已发现 schema 的只读 MCP 核实提交。不能据这些查询推断目标镜像、云执行不唤醒或身份字段映射已经成立。技术待验证清单见第 13 节。

## 3. 最小实现方案与跨层职责

### 3.1 方案选择

**平台持久化管理记录和有限的新增任务；bridge 及微信凭据留在所属 Azure Sandbox；worker 用已有 Azure 远程执行通道启动受控适配器和读取白名单状态文件。**

不新增平台常驻 Node 服务、公网 webhook、Sandbox 入站端口、消息代理或远程任意命令 API。不用 CLI daemon 的 stdout 日志解析扫码，也不 fork 上游实现一套微信协议。新增一个很薄的 ESM adapter：配置固定库、扫码回调、登录结果观测、入站身份过滤、安全状态文件和进程退出处理；它是 Dev 后续要实现的产品组件，本轮不编写。

数据流：

1. 所有者浏览器以对应 Env 的完整名称原样预填可修改名称 → Flask：提交名称、明确风险确认、幂等键。
2. Flask 事务：资格检查、永久名称占用、一个有效 binding 槽及任务意图落库；立即 202。
3. worker → Azure REST：先读资源状态，再执行固定 bootstrap/inspect；不调用 resume。
4. Sandbox 中 supervisor → adapter → 固定 wechat-acp library → 微信 iLink；ACP 子进程在同一 Sandbox 使用该资源既有认证路径。
5. adapter 将 QR 和最小状态原子写到受限文件；worker 只读该文件白名单，经验证后短期加密 QR 入库；浏览器轮询平台 API。
6. 真正微信消息、回复、登录 token **不经过平台数据库/API**。GitHub Copilot agent 对文件/命令的实际操作发生在 Sandbox。
7. 移除是平台本地数据库事务，不进入远程执行队列。

### 3.2 具体集成位置（建议新增文件，不表示已经存在）

| 层 | 位置与职责 |
| --- | --- |
| API | `backend/app.py`：资源序列化能力字段、owner-only 路由、错误及禁止缓存 |
| 领域/事务 | 新 `backend/wechat_service.py`：资格、名称、single 槽、幂等、移除、投影；`service.py` 复用授权及审计，协调资源操作占用，不塞入 PAT 资格 |
| ORM/迁移 | `backend/models.py`；新 `migrations/versions/0006_wechat_acp.py`，down_revision=`0005_pat_renewal` |
| worker | `backend/worker.py` 增加微信任务调度、短时资源操作协调、租约结果 CAS；新 `backend/wechat_runtime.py` 负责固定命令/返回协议，不吞原始异常输出 |
| Sandbox adapter | 新 `backend/wechat_runtime/adapter.mjs`、固定 bootstrap/inspect 脚本及版本 manifest；随 Python 包/镜像打包，不要求平台安装 Node |
| 短期加密 | 新 `backend/wechat_codes.py`，复用 Fernet 思路但不修改 DeviceCodeCipher 的 GitHub 用户码正则，不共用其密钥 |
| UI | `frontend/src/main.jsx` 独立微信维护状态、弹窗、轮询和未知结果核查；`i18n.js` 中英键；`style.css` 只补扫码与提示布局 |
| 配置/运行入口 | `.env.example`、`backend/configuration.py`、`compose.shared.yaml`、`compose.worker.yaml` 及实际启用的覆盖文件、`scripts/start.py`/`native.py`；云配置按实际部署入口透传同名开关及 Secret，不能重跑首次部署脚本 |
| 打包 | `backend/Dockerfile` 现有 COPY backend 可带适配器；显式校验所需资产存在、发布 manifest 与版本一致；不把 node_modules/云凭据加入平台镜像 |
| 验证 | 后端沿 `tests/test_*.py`、`tests/integration`；专项 Web 放 `tests/e2e`，责任按项目工作流 |

必要先后关系仅为：先落实协议/约束与安全适配器验证 → 迁移/事务/API/worker → UI/故障覆盖 → 获准真实环境核验。具体文件任务拆分由 Dev 维护，不另设计划审批。

## 4. 运行依赖、目录与进程

### 4.1 可复现依赖契约

- wechat-acp 固定第 2.2 节提交、归档及锁文件哈希。使用源码归档加锁文件 `npm ci`，不 `npm install wechat-acp@latest`；构建前核对归档/锁哈希，运行期不更新。
- 专用 Node 候选固定 **22.23.5 linux-x64**。本轮只读 [Node 官方校验清单](https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt) 实际返回该版本；最终下载使用不变路径 `https://nodejs.org/dist/v22.23.5/node-v22.23.5-linux-x64.tar.xz`，SHA-256=`cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8`。不用 latest 路径作为安装输入。仅 x86_64/glibc Linux 为首个受支持目标；其他架构明确 incompatible，不静默换版本。
- npm 使用该 Node 归档随附版本，Dev 在构建 manifest 记录其实际版本及所有资产哈希；不是复用镜像未知 npm。供应链审查需检查上游锁文件和生命周期脚本；依赖安装与 tsc 在隔离的构建目录、无 Copilot/微信/平台凭据环境执行，非特权 build 用户。构建依赖不留在运行目录。
- **不使用上游 Copilot preset 中的 npx/未固定包/`--yolo`/全量 GitHub MCP 开关。** 使用目标已激活的绝对 CLI 路径，适配器首版候选锁定现有已知基线 `1.0.114`，参数候选 `--no-auto-update --acp`；实际参数组合和 ACP 兼容属于 TV-02。版本不符时报 incompatible，不替用户升级/降级原 CLI。未来支持版本须更新显式兼容清单并复测。
- Adapter 记录平台 release id、adapter protocol v1、上游 SHA、Node 版本、CLI 实际版本及认证路径类型。发布时必须补齐 adapter/bootstrap 的构建哈希；本轮没有产品构建，不伪造其哈希。

### 4.2 固定目录与安装流程

建议 Sandbox 内：

| 路径 | 用途 |
| --- | --- |
| `/opt/copilot-platform/wechat-acp/releases/<runtime-release-id>/` | root 所有、运行用户只读；固定 Node、构建后的上游及 adapter、manifest |
| `/var/lib/copilot-platform/wechat-acp/<resource-uuid>/instances/<runtime-instance>/` | 专属实例控制目录，0700；manifest、状态、QR 临时文件，0600 |
| 上述实例目录的 `home/` | adapter 专用 HOME；`defaultConfig({instance: runtime-instance})` 的 token、sync/state 等在此 HOME 的 `.wechat-acp/instances/<runtime-instance>/`，不使用共享默认 storage |
| 上述实例目录的 `work/` | agent cwd；本期固定专属工作目录，不让浏览器提交路径/agent 命令。可访问的同 Sandbox 文件边界见第 9 节 |
| `/run/lock/copilot-platform-wechat-<runtime-instance>.lock` | 远程启动/检查互斥；不以 PID 文件独自证明身份 |

每次新增产生全新 home/storage，不加载其他 instance 的 token，不使用 `forceLogin` 覆盖既有登录。运行目录不能被微信消息参数、名称或未知 manifest 改写。检查路径为真实目录、拒绝符号链接及目录穿越。

**安装与登录分离：**首次目标没有匹配 runtime 时，bootstrap 启动一个唯一命名、最长十分钟的 setup systemd 单元，立即返回 setup_started；下载地址只允许固定官方 Node/codeload/锁文件登记的 npm registry，核对完整性后安全解包（拒绝绝对路径、越界链接）。构建完成原子 rename 发布 runtime；完成前不启动登录，不要求单次 Azure HTTP 调用等待 npm/tsc。失败保留分类结果；半成品不当可运行版本。安装命令只含非秘密版本和脚本，禁止环境注入平台秘密。

Dev 应限制下载/解包体积、磁盘消耗和命令时长；超限明确 setup_failed，不回退 latest。可在单独授权初始化阶段预装同一 runtime 以缩短等待，但本设计不要求另建镜像或新发布服务。安装过程的长期执行及目标权限属 TV-01。

### 4.3 认证与服务管理

1. 沿用现有 `systemd-run` 模式，单元 `platform-wechat-<runtime-instance>.service`，仅运行一个 adapter，不再叠加上游 `--daemon`。单元必须核对 ExecStart、instance/resource/operation manifest、MainPID 和实际命令身份。
2. 启动进程前 `umask 077`；stdout/stderr 不进 journald，adapter 的上游 log 回调为空/固定分类器；原始二维码 URL、token、消息、thought、工具输出及 CLI stderr 不留平台日志。
3. 从显式最小环境启动 adapter（不是合并执行器全环境）；`WECHAT_ACP_TELEMETRY=0`。剔除 Azure/GitHub/数据库/网站签名等平台凭据，不把 platform API/worker 凭据传到 Sandbox。
4. **微信 storage 与 Copilot 认证路径是两件事。** adapter HOME 固定为新目录；ACP launcher 针对既有激活路径，使用该资源的既有认证 HOME/安全存储入口启动原 CLI。PAT 不读取/复制 token；Device Flow 不绕过 Secret Service、不复制配置到新 HOME、不降级明文。路径、UID、DBus/安全存储必须由平台固定 profile 解析并远端核验，不接受前端指定。无法安全沿用时 fail closed，不能借别的用户或组共享 credential。
5. 首版不承诺非特权 ACP 可行。PAT host 已使用 root；若认证只能由 root 消费，ACP 将具有该 Sandbox root 能力，必须列为高风险批准及真实环境开启门槛。不能把不同 instance 的目录隔离夸大为同 Sandbox 的 OS 安全隔离。
6. unit `Restart=no`，不 enable boot 自启；login 超时由 adapter 退出，已完成登录后正常长轮询。意外退出不自动重登、不拉新二维码、不自动重启；平台不会因查看列表而重启它。避免上游 session-expired 的无限等待被宣称健康。
7. 登录成功后不定时做云端健康执行；bridge 内微信轮询是其自身行为。实例重启、冷恢复后自动可用及长期恢复不在本期承诺。
8. adapter 收到本机 supervisor 的正常终止才做其资源清理；**平台移除记录路由绝不发送 terminate/stop/revoke，也不删除凭据**。登录失败超时的自身退出不是“移除后停 bridge”。

## 5. 标识、数据模型与迁移

### 5.1 名称、隔离标识及 single/future-multi

- `instance_name`：默认原样取该资源的 `environment_name`，用户可修改；前端及后端按现有 `is_valid_environment_name` 规则校验：长度 1–100，fullmatch `[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*`。不 trim 后偷偷接受、不截断、不静默改名。`A`、`1`、`JunQianz_SandBox_Env` 合法；`_A`、`A-`、`A__B` 不合法。已占用时明确提示修改，不自动生成替代名。
- `name_key`：只为冲突检查使用 ASCII lowercase。**同一平台资源整个生命周期内，名称大小写不敏感且永久占用**；`A` 与 `a` 冲突，包括失败、过期、已移除记录对应的名称。不同 Sandbox 可都叫 `A`。UI 说明“移除后名称仍保留，请使用新名称”。
- `runtime_instance`：平台随机生成 `wc` + UUIDv4 去连字符小写 hex（34 位），独立于用户可见名称，符合上游 64 位规则；系统调用和上游命名 instance 使用此内部值，不直接用最长 100 位的用户输入拼路径/单元名。平台保留并展示两者的对应关系，不声称上游 CLI 名称与 Env 字面值相同。UUID 与唯一约束都冲突时重生，但不得重用旧标识。
- 全量作用域为 Azure Group/实际 Sandbox ID + 平台 resource UUID + runtime_instance；远端 manifest 同时保存归属，任何不匹配均拒绝覆盖。跨 Sandbox 只复制名称不能复制 token/home。
- 平台有效绑定是单独实体，不是把全局 bridge 设成 single：`resource 1:N instance-reservation`、`instance 0:1 visible-binding`；本期绑定槽固定 1。未来增加槽上限/移除 single 约束时不用重命名存量 runtime，也不用修改上游。
- “一个有效绑定”包括创建中、待扫码、失败待处置及结果未知的可见流程，避免两个创建流程同时进行；失败/过期后可移除记录再用**新名字、新 runtime**新增。被移除的旧 bridge 可能仍运行，所以 single **不等于同一 Sandbox 最多一个真实运行的 bot**。

### 5.2 建议 schema

沿现有 UUID 字符串、UTC 时间、显式字符串状态约定；不存聊天或微信 token。

**A. `sandbox_resources` 新增 `copilot_initialized_at DATETIME NULL`**

通用初始化历史，不等于 PAT 资格，也不等于当前健康。所有认证路径在 `_initialize` 成功事务中首次设置。见第 6 节资格。

**B. `wechat_instances`：不可直接复用的技术占用台账兼有限新增任务**

| 字段组 | 字段及约束 |
| --- | --- |
| 主键/归属 | `id VARCHAR(36) PK`；`resource_id FK sandbox_resources.id NOT NULL`；`azure_sandbox_id VARCHAR(255) NOT NULL`（创建时快照）；`created_by FK users.id NOT NULL` |
| 名称 | `instance_name VARCHAR(100) NOT NULL`；`name_key VARCHAR(100) NOT NULL`；`runtime_instance VARCHAR(34) NOT NULL UNIQUE` |
| 幂等 | `create_key VARCHAR(36) NOT NULL`；`request_digest VARCHAR(64) NOT NULL`（非秘密规范化请求 SHA-256）；`remote_operation_id VARCHAR(36) NOT NULL UNIQUE` |
| 工作 | `stage VARCHAR(40) NOT NULL`；`task_generation INTEGER NOT NULL`；`resource_step_operation_id VARCHAR(36) NULL`（当前短步骤与资源槽关联，不替换 immutable remote_operation_id）；`reconcile_deadline DATETIME NULL`；`next_attempt_at`、`lease_owner`、`lease_expires_at`、`attempt_count`，沿现有租约/CAS 模式 |
| 结果维度 | `login_status VARCHAR(24)`、`process_status VARCHAR(24)`、`last_observed_at`、`login_confirmed_at`；只表示最后一次实际观测 |
| 扫码 | `qr_ciphertext TEXT NULL`、`qr_generation INTEGER`、`qr_valid_until DATETIME NULL`、`login_deadline DATETIME NULL`、`onboarding_deadline DATETIME NOT NULL` |
| 版本/故障 | `runtime_release_id VARCHAR(100)`、`adapter_protocol INTEGER`、`last_error_code VARCHAR(80) NULL`、`outcome_status VARCHAR(24)`；不保存 raw stdout/stderr/异常串 |
| 移除/审计 | `detached_at`、`detached_by FK users.id NULL`；`created_at`、`updated_at`；保留最小名称/归属/操作事实，不保留二维码历史 |

索引：

- UNIQUE `(resource_id, name_key)`；name_key 已显式归一化，不依赖 MySQL 默认大小写/语言排序规则。
- UNIQUE `(resource_id, create_key)`；runtime_instance、remote_operation_id 各唯一。
- 任务索引 `(stage, next_attempt_at, lease_expires_at)`；资源查询 `(resource_id, created_at)`。
- 归属 FK **不级联删除台账**；现有资源删除为状态变更。若将来物理清理平台资源，需另案保留运行实例占用证据。

**C. `wechat_bindings`：实际可见关联记录**

- `id VARCHAR(36) PK`，固定等于同一 instance UUID，移除后仍能从台账核对原 bid；
- `resource_id FK NOT NULL`，`instance_id FK wechat_instances.id NOT NULL UNIQUE`；
- `slot INTEGER NOT NULL`，本期应用强制为 `1`；
- `created_at DATETIME NOT NULL`；
- UNIQUE `(resource_id, slot)`；实例与资源一致由服务层校验并纳入事务测试，不允许客户端提交 slot。

本期没有 `active` 真假混乱：binding 行存在即占一个平台槽，**不意味着登录成功**。移除物理删除 binding 行；instances 台账是为防重用/幂等保留的非敏感技术占用，不在有效列表假扮绑定。未来 multi 将 slot 分配扩展为多个整数并调整配额，实例表无须变成新结构。

### 5.3 事务与历史回填

新增事务按固定锁顺序 resource → instance → binding：锁资源（MySQL 行锁，辅以条件更新）、重新查资格和活动槽、插实例及 binding、审计，一起 commit；唯一冲突回滚并返回明确错误，不能先远程启动再补记录。

迁移前检查：实际头为 0005、无未知旧 worker、备份及恢复可用、审计可读、字符长度/排序规则兼容。新增两表与可空列，不触碰既有 ID/PAT/Memory/文件，也不执行云命令。

`copilot_initialized_at` 仅对 `sandbox_type=copilot`、非空 Azure ID、具有本资源 `host_initialization_finished` 审计的记录，取第一次事件时间回填；不要求 PAT，不从 readiness 手工确认或 Azure ID 猜测历史。没有证据保留 NULL，新增禁用并显示“缺少已完成激活的证据”，不能改 DB 绕过；若是真实历史缺失，后续需获准核验并设计补证方式，不假装所有旧资源都可绑定。

失败恢复：MySQL DDL 不保证整轮事务回滚，迁移脚本需可诊断，先核查实际表/列再恢复；不反复盲跑。已有扫码密文的库备份仍为敏感数据，按 README 受限加密存储。

## 6. 资格、权限与 HTTP 契约

### 6.1 资格分离

服务端统一判据，序列化只投影，不让前端推测：

- `activation_completed`：Copilot 类型、`copilot_initialized_at != NULL`。不依赖 `pat_update_eligible`、PAT 开关、readiness 人工确认；停止/暂停不擦掉历史。仅 Azure `Running` 不是初始化证据：创建或对账后可能 Running 但 provisioning 仍是 initializing/failed，host 尚未就绪。
- `can_manage_wechat`：当前用户为 owner，且 activation_completed 或存在本人该资源遗留可见 binding。管理员身份没有额外权限。对历史记录的读取/移除不要求资源 Running/当前 Copilot token 有效，避免被锁死。
- `can_add_wechat`：owner + activation_completed + Azure ID 非空 + 无有效 binding + 本资源不处于 deleted/删除中/待对账或新的激活操作中 + 原始 provisioning 为 `completed` 或初始化成功后因授权失效转为 `awaiting_reauthorization` + 已知 Running + 无冲突资源变更 + 新增门禁开启。不能仅以 Running 或当前授权状态推断 host 已初始化，也不以当前 `has_resource_authorization` 作为新增门禁；首次初始化失败的 `failed` 即使 Running 仍拒绝。保持历史初始化证据和当前 Azure 运行状态两个独立判据。
- 暂停或 Stopped 的资源仍可打开弹窗读/移除；新增返回 `sandbox_resume_required`。未知状态返回 `sandbox_state_unknown`，请先通过原入口刷新，不能自动恢复。
- worker 执行前再次 Azure `get` 核对同一 ID 且 Running；发现已停止/删除不发执行命令，不 resume。平台状态旧或 Azure 状态读取失败不能乐观继续。若授权已失效，仍可受理新增，但实际 Copilot ACP 认证失败应以独立可见错误结束该绑定流程，不标为消息可用、不自动代为重新授权。

建议资源响应加 `activation_completed`、`can_manage_wechat`、`can_add_wechat`、`wechat_add_block_reason`、`wechat_binding_count`；非 owner 管理员详情不返回微信状态、名称或 QR。不把新增失败写成原 Copilot 激活失败。

### 6.2 接口

所有路由先认证，再按 `owner_user_id` 限定资源查找；非 owner（包括管理员）统一 404，避免枚举。所有写请求复用 `authenticated` 的 CSRF 校验。新接口返回现有 `{error, message}` 形状和稳定错误码；不通过任意请求字段接收 token、命令、目录、bot id 或微信用户 id。

| 方法/路径（前缀 `/api/v1/resources/<rid>`） | 请求与响应 |
| --- | --- |
| `GET /wechat-bindings` | 只读平台 DB，200 `{items: [...], can_add, add_block_reason, removed_access_warning}`。正常无记录才 items=[]；数据库/鉴权/版本错误不得返回空数组 |
| `POST /wechat-bindings` | JSON `{instance_name, risk_acknowledged:true, risk_notice_version:"wechat-v1"}`；必填 `Idempotency-Key: <UUID>`；成功受理 202 `{binding_id, instance_id, operation_id, state:"queued"}`。同键同请求返回相同标识和当前状态，不再启动 |
| `GET /wechat-bindings/<bid>` | 200 最小绑定/实例结果，无二维码；已移除返回 404（已知创建幂等查询可查 removed 结果） |
| `GET /wechat-bindings/<bid>/login` | 只读平台缓存；等待时 200 `{login_status, qr_generation, qr_payload?, valid_until?, observed_at, outcome_status}`；不触发远程执行或恢复 |
| `GET /wechat-binding-requests/<create-key>` | owner-only 幂等结果查询，200 `{outcome:"accepted|removed", binding_id?, instance_id, operation_id}`；未找到 404 表示当前 DB 未受理，不能单独用它证明远端不存在 |
| `DELETE /wechat-bindings/<bid>` | JSON `{confirm_record_only:true, risk_notice_version:"wechat-remove-v1"}`；事务成功 200 `{outcome:"record_removed", bridge_revoked:false, name_reusable:false}`。同 owner 对已移除的已知 bid 重复请求返回相同终态；先验证台账归属 |
| `POST /wechat-bindings/<bid>/reconcile` | 显式请求核查**同一个** remote_operation_id；需 CSRF/owner。202 仅入只读对账任务；停止时 409，提示先手动恢复；不能启动 bridge 或生成新实例 |

列表条目白名单：binding id、instance_name、非秘密 runtime_instance（供识别）、阶段、login_status、process_status、login_confirmed_at、created_at、last_observed_at、last_error_code、outcome_status。**不返回 token.json、原始 accountId/userId、微信昵称/头像、sessionId、微信聊天、远程日志或完整配置。**

错误：400 `invalid_instance_name/invalid_idempotency_key/confirmation_required`；409 `binding_limit_reached/instance_name_reserved/idempotency_conflict/resource_busy/sandbox_resume_required/sandbox_state_unknown/activation_required`；503 `wechat_add_unavailable/runtime_incompatible/status_unavailable`（已受理后的兼容失败通常作为任务结果返回）；未知远程执行结果保留 accepted 操作并标 `outcome_unknown`，不能改成 200 bound。门禁仅关闭新增，已有记录仍能读/移除；对已受理任务按第 11 节安全收敛。

缓存头：全部微信接口及错误 `Cache-Control: no-store, private`、`Pragma: no-cache`、`Vary: Cookie`；扫码响应 `Referrer-Policy: no-referrer`。不生成可匿名访问的二维码 URL，不将 QR 放资源列表。反向代理/APM 必须禁采请求体、响应体和敏感远程输出。

## 7. 新增任务、扫码与状态机

### 7.1 分维度状态

| 维度 | 状态与语义 |
| --- | --- |
| 平台关联 | present / removed；以 binding 行存在为准 |
| 新增 stage | queued → preflight → setup_dispatched/setup_wait → start_dispatched → awaiting_scan → login_confirmed；分支为 failed/expired/outcome_unknown/abandoned |
| 登录 | not_started / waiting / confirmed / expired / failed / unknown；confirmed 是一次实际登录的历史，不是永久授权 |
| 进程 | not_observed / starting / running / exited / unknown；每次必须带 observed_at，暂停后不是“在线” |
| 消息收发 | 本期不自动发布健康承诺；页面统一“端到端收发未验证/请在微信测试”，真实 AC-09 单独留证，不从 confirmed 推导 |

绑定列表“已绑定”只能在 login_status=confirmed 时显示为“已绑定（登录已确认）”，附最后观测时间及“非实时在线状态”。record present、unit active、token 文件存在分别不能替代以上各维度。

### 7.2 worker 与现有资源操作互斥

不让 HTTP 或单个 worker 在 `bridge.start()` 上等待五分钟。

1. 微信任务持久化在 instances 表。`run_once` 调度现有资源任务与到期微信任务，既有停止/恢复/PAT/刷新优先，避免二维码轮询饿死原操作。
2. 每个需要 Azure execute 的短步骤，在实例租约之外，条件占用资源现有 operation 槽：`wechat_setup`、`wechat_start` 或 `wechat_observe`，全都小于现有字段长度；生成独立步骤 operation_id，同时保存为实例 resource_step_operation_id，事务内关联资源槽与实例。通过 resource 行锁/条件 UPDATE 保证旧生命周期任务和微信步骤不能同时被受理。不要一次占槽直到扫码结束。
3. API 短事务占槽后即 commit，远程操作前再读/校验资源与实例操作；网络期间不持 DB 行锁。命令有界、单次以 30 秒内返回为目标；长安装由远端 setup unit 承担。
4. 每次执行后 CAS 写回 stage/观察、清掉资源短时槽和租约；等待扫码的间隔只保留实例 next_attempt_at，**不占资源操作槽**。因此现有停止/恢复可在步骤间正常受理，只会遇到与其他异步变更一致的短时 busy。
5. 微信观察任务约每 5 秒一次，最多安装十分钟 + 登录五分钟 + 一分钟传输宽限；`onboarding_deadline` 从受理固定为最多 16 分钟，不因重试延长。仅受理中的新增/明确核查有此轮询，结束后不做周期性云端查询。
6. 每次观察先读 Azure 状态；Stopped/Stopping/未知时不 execute、不等待自动恢复，清 QR、释放资源槽，实例变 unknown 或 expired，显示先手动恢复；不改原资源的停止/恢复任务结果。用户恢复后可显式核查，不自动重启 bridge。
7. 租约续期/任务 generation 与既有 `_write` 相同约束；丢租约旧 worker 不写入新状态。崩溃留下 `*_dispatched` 进入仅检查分支，不重发启动；新操作类型必须有专用恢复分支，不沿用“资源生命周期未知”把原激活整体改坏。
8. 资源 slot 协调、远端每实例 flock 和确定性 unit/manifest 共同防止重复启动。云外自动暂停仍可能与执行竞态，不能用 DB 锁消除；启用前必须核验 TV-05 的“不自动唤醒”语义。

bootstrap/inspect 的载荷沿 `sandbox_host.py` 的固定脚本远程执行模式传入：worker 读取随版本打包的脚本/adapter，以有界 base64 数据交给固定 Python bootstrap，校验 release manifest 哈希再原子写入；base64 不是加密，只可包含非秘密程序资产及归属 ID。上游 npm 依赖不经此载荷传输，按第 4 节固定来源获取。适配器资产超过发布时规定的命令长度上限即拒绝发布，不能悄悄拆成可重放的任意文件上传接口。远程返回协议固定 `protocol=1`，使用 JSON 对象，包含 action、resource_id、instance_id、remote_operation_id、枚举 outcome/state 和可选当前 QR；每次资源短步骤的 operation_id 仅用于平台 CAS，不改变远端实例身份。

### 7.3 扫码采集和真实登录判据

- Adapter 在新建、已校验空 storage 中调用 `bridge.start({renderQrUrl})`，立即为 Promise 注册 rejection 处理，自己继续事件循环，不 await 它作为登录成功。
- QR 回调只将 URL 当作**待编码字符串**，生成递增 qr_generation，原子写受限 QR 状态文件；不能把它直接当 `<img src>` 或跳转链接。只接受有界（最多 4096 字节）、无控制字符的 HTTPS QR payload；具体微信域名模式需 TV-03 固定。若返回图片数据或其他 scheme，报协议不兼容，不偷偷外链/任意 fetch。
- UI 用现有 Ant Design 的 `QRCode` 本地编码该字符串，不请求外部二维码生成站点、不通过图片 URL 回源。不存在服务端任意 URL 抓取器。
- 单次二维码没有可信绝对到期值：平台保守缓存最多 **60 秒**，且不超过本次五分钟登录 deadline；字段叫 valid_until（平台展示有效上限），不是微信保证。上游刷新回调立即递增 generation 替换旧码。平台 60 秒后停止展示旧码，提示“二维码展示已过期，等待新码或本次登录结束”，不因仅移除缓存而重新启动登录。
- Adapter 只在该次新建 storage 的 token.json 从不存在变为可完整解析，且 token/accountId/userId/baseUrl/savedAt 均满足非空及本次时间窗/来源校验时，确认实际 `confirmed` 写入。上游非原子写期间有限短重读；读不完整不能当失败登录或成功。禁止将任何 token 字段写进状态或 stdout。
- 登录观测和首次消息门禁都在 Sandbox 内完成；一旦识别 confirmed，原子写 `login_confirmed_at`、清 QR 文件/内存，但保留 token.json。只有 token 文件证据，没有 ACP 收发证据时 process_status 仍以实际进程观测为准。
- 五分钟无有效登录或上游 start 抛错，adapter 有界退出；如果 deadline 附近 token 已写成功，以先完成的原子结果为准，不把已登录的 bridge 当“扫码超时”误杀。无法排除竞态时 outcome_unknown，不能重登/清 token。
- 没有公开 scanned 事件，因此只展示“等待扫码并在微信确认”，不通过解析敏感日志伪造“已扫码”精细进度。

### 7.4 QR 加密、状态文件和传输

- API/worker 共享独立 `WECHAT_QR_KEY`（Fernet），不复用 APP_SECRET/JWT_SECRET/DEVICE_CODE_KEY。密文 JSON 同时绑定 resource_id、instance_id、remote_operation_id、qr_generation、valid_until；解密验证全部字段及时间。
- 云端 inspect 固定脚本只回传 protocol、三重归属、generation、时间、枚举状态、有限错误码和当前 QR payload；总响应限 8 KiB，未知字段拒绝。不 `cat token.json`，不透传上游日志。执行 API 的 stdout 可能暂含 QR，执行层/HTTP debug/异常追踪必须禁采；worker 解析后尽快丢原串。
- 状态文件 0600、原子 rename、进程锁；inspect 必须防 symlink、校验 manifest、unit/PID 启动身份和固定路径。平台状态即便来自 Sandbox 也属于不可信输入，不能执行其内容。
- 密文仅在 waiting 有效期内保存；成功/失败/过期/移除、HTTP 读取到超期、worker 到期清理均清空 ciphertext。worker 不可用时 GET 也绝不回传超期 QR。库的定时清理仅操作 DB，不启动 Sandbox。
- key 轮换先禁止新增并结束/到期现有扫码，清除短期密文，再同步替换 API/worker Secret；不能解密则显示扫码读取不可用，不重新扫码覆盖未知任务。
- 浏览器 QR 只在组件内存，不进 URL、localStorage、错误日志或分析埋点；关闭、切资源、卸载、退出登录、401/403/404、到期均清除。Abort 只停止本地请求，不表示取消服务端任务。

## 8. 移除记录、永久占用及未知结果

### 8.1 精确的移除含义

弹窗必须二次确认，原文至少包含：

> 仅移除平台记录，不会停止 wechat-acp 或撤销微信关联，微信侧可能仍可访问此 Sandbox。已有进程、登录凭据和微信关联均保留；名称仍被占用，不能重新使用。移除后本平台不再显示该绑定，也不提供其停止或撤销功能。

DELETE 仅在一个平台事务内：验证 owner/bid → 锁 instance → 删除 binding → 记 detached_at/by → 清 QR 密文及展示状态 → 审计。**无 Azure get/execute/stop，无 bridge.stop，无 token 删除，无微信撤销调用**。停止的 Sandbox 同样可执行该事务。

技术台账保留最小名称、runtime、归属、幂等/移除结果，满足防覆盖与对账，不将“删除记录”偷换成保留一个可见有效绑定。UI 删除后列表不含该行，但保留通用警告“移除的实例可能仍能从微信访问”；这不是显示历史列表或新增管理功能。

### 8.2 与启动/回调的竞态

| 交错 | 必须的结果 |
| --- | --- |
| 在 worker 尚未持久化远程 start 意图前移除 | 标记 abandoned，后续 worker 看到无 binding 不启动；即便 setup 已在途可自行安装完成，也不再 dispatch start；名称仍占用，幂等结果 removed |
| 在 start 意图已提交、远程调用正在进行时移除 | 可能继续登录/运行；不得追加停止来补偿；移除警告适用“仍可能完成”。旧 worker 只可写技术台账，不重建 binding、不保存/回传 QR |
| 登录成功与删除同时发生 | 删除 binding 的终态优先于可见性；登录事实可留最小台账，但不得复活关联 |
| 同时再次新增同名/大小写变体 | 唯一名称约束拒绝；不查询不到有效 binding 就认为旧实例已释放 |
| 移除后用不同名字新增 | 允许新的唯一 runtime；新旧 bridge 可能同时运行和计费，页面先提示；不承诺同 bot 多处登录可共存 |
| DELETE 已提交但响应丢失 | GET 列表与同 bid 重复 DELETE 核查；按台账返回 record_removed，不向远端作任何补偿 |
| 旧浏览器/旧 worker 晚到结果 | 检查绑定仍存在、operation_id/generation/租约，拒绝旧 QR/写回；不能改变 removed |

移除后仅允许必要的本地台账收敛，不继续为该实例发新的远程观察任务；已在途远端操作无法撤回。不用“解绑成功”作结果文案，只写“平台记录已移除，微信访问未撤销”。

### 8.3 幂等及结果未知

- POST 前浏览器生成并保留本次 UUID（仅非秘密键可临时存在 sessionStorage）；提交中防双击。请求超时/断网后进入“提交结果未知”，先按相同键查询，不生成新 key 自动重试。
- 服务端先查同资源同键：同请求 digest 返回原结果，即使已经 removed 也返回 removed；不同 digest 返回 409。名称/风险确认版本必须纳入 digest。
- 远端启动前平台写 start_dispatched；远端先以 runtime 锁检查 manifest 和同名 unit，再原子写操作 manifest，后创建确定性 unit。相同操作可以被 inspect 识别，但未知结果时平台不直接重放 start。
- 网络超时、invalid stdout、worker 崩溃/丢租约、systemd 调用结果未知 → instance outcome_unknown，保留 binding 槽和永久名称，清 QR；原 Copilot 资源本身不因此被冒充删除/停止。
- 所有者显式 reconcile 只对同实例读归属、manifest、unit、结果文件；可以把确证的 confirmed/failed/exited 回填，但**不重新 start、不重新登录、不换目录**。同实例同时至多一个核查任务，受理时设置独立 reconcile_deadline=当前时间+60秒，只允许至多三次只读检查；不延长原 onboarding/login deadline，不显示原过期 QR。没有文件/没有 unit 也不能单独证明远端从未启动（可能被手工删改/磁盘恢复），仍保留占用。
- 需要重试用户流程时，所有者可移除记录并用新名新实例再试；不自动将“没查到”解释为释放。DB 备份恢复后要核对所有运行/占用台账与远端 manifest，再开放新增；遗失台账的资源禁止新增直到独立对账，不能靠随机 UUID 忽略用户名称复用风险。
- 没有停止/revoke 管理接口可由管理员代管；特权基础设施故障处置仍需单独授权，不把人工应急写成产品管理员权限。

## 9. 微信访问控制、ACP 权限与安全边界

### 9.1 平台 owner 与微信 sender 不是同一身份证明

平台通过 GitHub owner 权限限制谁能发起/看码/移除；微信扫码证明控制扫码账号，**不自动证明该微信账号就是 GitHub owner 本人**。二维码被转发/截屏可能授予他人微信访问，新增前要求所有者确认使用本人微信、不分享 QR。

建议最小安全策略：只允许本次登录 `token.json.userId` 对应的微信 sender，拒绝其他 sender 和群聊。Adapter 子类 override 公开 `handleMessage`，在调用 `super.handleMessage` **之前**校验 `message_type`、无 group、`from_user_id` 等于本次 confirmed 身份；未取得可验证身份则拒绝所有消息。不允许以第一个发消息的人为 owner，不用并发数控制冒充 ACL。

身份仅在 Sandbox 读取、固定到实例私有状态；平台不接收原始微信用户 ID。关闭 injectDir（置为 undefined），不开放 injection 队列；不提供动态切换任意 agent/命令的 Web 参数。Slash command 不得绕过外层 sender gate。

**TV-04：上游 ilink_user_id 与入站 from_user_id 是否严格同域、同值，必须真实核验。** 这是基于源码的建议策略，不是已获上游保证。无法验证就 fail closed 并保持功能门禁关闭；不得为了 AC-09 自动放开所有微信用户。若最终必须支持多个 sender 或不同绑定机制，回 Architect/PM 复核受影响风险。

### 9.2 自动允许权限的取舍

最小方案保留固定上游 ACP client 的自动允许行为，不新增交互权限审批系统，也不伪称去掉 `--yolo` 就安全：

- 默认不传 `--yolo`、不启用全部 GitHub MCP 工具，减少额外授权面；但**上游 permission request 仍自动 allow**，agent 可能读写文件、执行命令、联网、发送附件。
- sender gate 约束进入者，不限制该 sender 给 Copilot 的指令；prompt injection、微信账号泄露或恶意附件可利用同 Sandbox 认证和文件权限。root 情况风险更高。
- 不承诺 instance 间是安全沙箱；同一 Sandbox 原 CLI/agent 本来拥有的 OS、网络、组级托管身份能力不能由微信目录隔离解决。开启前核查 Azure Group 共享 provider/身份，避免桥接获得跨租户/跨用户权限。
- showThoughts/showDiffs/showImages/showAudio/showResources 默认 false，以减少中间输出，但显式回复/文件仍可发送，不作为 DLP。不得把私有源码、组织秘密或不宜进入微信的数据放入获准测试范围。
- token.json 是 Sandbox 内磁盘明文机密，使用 0700/0600、受限快照/备份和目标磁盘保护；不宣称应用层加密能解决 agent/root 本身可读的事实。移除保留凭据会持续保留风险。
- 高风险方案只在独立自然人明确接受第 14 节后才可进入获准实现；真实开启还需目标安全/费用授权及技术核验。若不接受，建议保持新增关闭，返回本角色设计“拒绝权限/受限权限”方案；这可能改变 Copilot 可执行体验，不能擅自替换后宣称需求不变。

## 10. 页面流程与兼容

### 10.1 直接入口与弹窗

“我的 Sandbox”资源行直接显示 **维护微信Claw**，不藏入通用维护菜单；用 `can_manage_wechat` 决定入口，不用 PAT 更新资格。管理员页不给他人入口；管理员管理自己资源时与普通 owner 相同。

打开只 GET 平台列表：

- loading、读取失败、真正无记录分开。失败显示重试读取，不出现“暂无绑定”和可点击新增。
- 列表每行显示输入名、运行标识（可折叠/复制）、登录状态、最后进程观测、创建及确认时间、移除按钮；最多一条但仍以列表模型实现。
- 顶部固定说明：“平台记录、微信登录、bridge 进程和实际收发是不同状态；本页不保证实时在线。停止后需先手动恢复。”
- 无记录且可新增：名称原样预填该资源完整 Env 名称，用户可修改；展示 Env 兼容规则、名称永久占用说明、自动权限/数据流/计费/扫码身份风险确认框。名称冲突须提示修改，不自动覆盖；未勾选不能提交。
- 点击新增：排队 → 首次准备运行环境 → 等待扫码并在微信确认；二维码旁显示平台展示有效期和本次登录截止。已成功后销毁二维码，显示“登录已确认，请在微信实际发消息验证”。
- 关闭弹窗提示“关闭不取消已受理任务”，不触发 DELETE；重开按 id/key 读取状态。不因关闭、刷新或 StrictMode 重挂载再 POST。
- 超时/错误：分别显示“扫码已过期”“环境不兼容”“结果未知，请核查，请勿重复新增”；核查是显式按钮，不在打开弹窗时自动云端探测。
- 停止时新增禁用并提示“请先在 Sandbox 列表手动恢复”；读取和移除按钮不因停止禁用。
- 移除用二次确认弹窗完整显示第 8 节警告；取消完全无写请求。成功后有效列表移除，但保留通用持续访问警示及名称不释放说明。

中文/英文均在现有 i18n 文件维护，不将服务端原始英文异常直接展示。新增稳定错误码映射，未知错误统一安全说明+重试读取；不显示 QR/token 内容作诊断。

### 10.2 请求隔离与既有行为

微信状态、提交锁、轮询定时器及 AbortController 不复用激活/PAT 表单秘密或反馈缓存。resource id + binding id + generation 绑定响应；切资源后晚到响应丢弃。轮询平台约 2 秒（等待时），结束/关闭停止；API 错误退避并明确读取失败，不能无限 spinner。

兼容旧页面：新增响应字段可选；旧页面继续激活、PAT、停/恢复，不发送微信请求。新页面面对没有能力字段/404 旧服务显示“当前版本不支持微信维护”，不靠 Azure ID 或 PAT 资格补推断。管理员数组/分页头、既有 API 响应保持不变。

旧网站会话继续使用原 JWT/CSRF，不要求全体登出；过期会话清 QR，重新登录后 owner 仍可读取平台记录。微信 ACP session 是新建独立 session，不共享原 environment 客户端会话；既有工作文件/host 不被替换。

## 11. 暂停恢复、费用、失败与恢复策略

| 情况 | 方案 |
| --- | --- |
| 新增前已停止 | API 409，worker 二次验证；不 resume |
| 安装/扫码中用户停止或自动暂停 | 有界步骤间允许原停止；不执行停止目标、不重启；当前任务 unknown/expired；已有登录可能在内存恢复后继续，不能承诺必停/必恢复 |
| 查看/移除 | 纯平台 DB，不查询 Azure、不执行云命令，不触发自动唤醒 |
| 用户手动恢复 | 原恢复逻辑不变；不添加微信初始化/保活步骤，不 enable 服务，不自动重登；记录显示历史登录、进程未知。若内存快照自然恢复 bridge 可继续运行，但未验证 |
| 微信 token 过期/网络故障 | 上游可能仍活着并退避；平台不将 running 称为可用；本期没有修复 token 的自动操作。owner 可移除后另起新名，但原凭据仍在 |
| 安装失败 | 分类 setup_failed；不显示二维码。只对可确认幂等的下载/构建暂存阶段做最多 3 次有界读取/重试；启动意图未知不重放 |
| API/worker 重启 | 从 DB 租约及远端 manifest 对账；不重新创建 binding；扫码密文过期不回传 |
| 云端 stdout 协议不符 | 丢弃敏感原串，outcome_unknown；绝不把 exitCode=0 单独当绑定成功 |
| 密钥缺失/不匹配 | 新增关闭，读取已存在非秘密列表/移除可用；二维码读取明确失败；不影响既有 PAT/device key |
| 空间/权限/Node/CLI/Secret Service 不兼容 | preflight/setup 明确失败，不自动改已有 HOME、CLI、PAT 或安全策略 |
| 资源被管理员按原功能删除 | 不新增微信代管权限；真实 Sandbox 删除与本功能 record-only 移除不同。台账仍留；微信状态 unknown，禁止新增 |
| 关闭新增开关 | 拒绝新受理；已有受理任务允许安全观测到终态，不重新 dispatch 未开始的安装/启动（标 abandoned/feature_disabled）；不停止既有 bridge |

费用：安装、扫码、微信长轮询及 ACP 会话会用 CPU/内存/出站和模型权益，可能影响 ACA 空闲判断或延长实际运行时长。**不改现有 1800 秒 Memory 自动暂停、不无条件保活、不改变 PAT 更新恢复策略**；没有“开启微信后永远在线”的承诺。移除不会减少后台开销或撤销凭据；owner 可按原入口停止整个 Sandbox，但恢复后旧 bridge 仍可能续行。此风险新增前与移除前都提示。

## 12. 迁移、发布与回滚设计（不授予执行权限）

### 12.1 新配置

- `WECHAT_BINDING_AVAILABLE=false`：新增门禁，独立于 PAT_ACTIVATION_AVAILABLE/PAT_RENEWAL_AVAILABLE；APPROVAL_ONLY 下不可受理新增。
- `WECHAT_QR_KEY`：API/worker 同一独立 Secret，启用新增必须有效；不写聊天、Issue 或构建参数。
- runtime-release、上游 SHA、哈希、Node/CLI allowlist 属随代码版本 manifest 的固定常量，不开放成任意下载 URL/任意命令配置。
- 同步更新 configuration 的 API_KEYS/WORKER_KEYS/DEFAULTS/校验/redact；Secret 只分发 API/worker，不传浏览器或 Sandbox。Compose/原生与已授权云环境保持同语义；普通启动仍不迁移。

### 12.2 最小维护窗口发布

1. 人类另行批准发布目标、账号、费用、候选和恢复权限；记录平台 API/worker/web 构建 digest、adapter release/hash、上游/Node/CLI 版本。候选仅本需求实现及必要迁移/配置/验证，不混入其他任务。
2. 关新增，维护窗口停止平台接收新变更并等待/收敛旧 worker 任务；备份 DB，记录所有实例台账/待对账操作。不能仅备份可见 bindings 而漏掉 instances。
3. 显式迁移至 0006，核对历史回填与索引；不执行云变更。MySQL/schema/配置错误先恢复，不启动半版本 worker。
4. 原子替换匹配 API/worker/web；禁止不认识新 operation 的旧 worker 混跑。无需额外 release 分支或复杂多版本共存。
5. 默认新增仍关闭，核验健康、owner/CSRF、列表/移除、原功能回归；在单独授权隔离 Sandbox 完成 TV 项及 AC-09、安全风险接受后，才按批准范围开启新增。
6. 监控分类指标：受理数、阶段延迟、QR 到期数、unknown 数、租约丢失、移除数和失败码；只使用非秘密操作标识。不得采集聊天、QR payload、raw 微信 ID、token 或原始远程日志。

### 12.3 回滚限制

- 先关闭新增；禁止将关闭开关解释为停止 bridge。已经运行的实例保持原状，移除操作仍然仅平台事务。
- 首选保留 0006 schema/占用台账回退到兼容的新构建；本仓库 schema 门禁比较精确 heads，**旧 0005 应用不能直接运行在 0006 上**，不能声称“多几张表没关系”。使用回滚候选必须实际验证 schema 契约。
- 如确需旧版：维护窗口停止 API/worker，先导出并保护全部技术台账与未完成任务，独立核查云实例；只有新表为空、无在途微信操作、无人依赖台账或已有经批准的等效占用保护时才可 downgrade。否则迁移 downgrade 应拒绝并人工处置，不 DROP 占用证据后重新开放新增。
- 删除平台表、恢复旧 DB、回滚平台构建都**不会撤销微信登录或停止远端 bridge**；不可逆/外部副作用不得“回滚成功”掩盖。禁止为回滚方便清 token 或 stop；任何停用/撤销需另获授权，属于需求本期之外。
- 远端 release 目录在使用中不得覆盖或清理；平台回滚不自动回滚 Node/CLI/bridge，也不替换已有 CLI。失去台账的资源保持新增关闭，先核查 manifest 和备份。

## 13. 验证映射与真实未验证项

### 13.1 AC 逐项映射（均为计划，不是通过证据）

| AC | 实现位置/设计节 | Dev 开发侧验证 | Test 独立适用验证 |
| --- | --- | --- | --- |
| AC-01 | app 序列化、通用 initialized_at/服务资格，第 5/6/10 节 | Copilot 类型与其他类型、PAT/device/legacy 有初始化证据/无证据、Running 但 provisioning 为 initializing/failed、已初始化后 awaiting_reauthorization、Azure ID 空/非空、删除/停止/权限矩阵；授权失效的 ACP 认证失败明确报告 | Web 直接按钮；未初始化 Running/他人/管理员绕过 API 新增均拒绝；不靠 PAT 资格或当前授权有效性推断初始化 |
| AC-02 | adapter、QR cipher、worker、弹窗，第 4/7/10 节 | Env 原样默认、用户修改、100 位合法/101 位拒绝；`A`、`1`、`a-b_c` 合法；空/中文/空格/换行/首尾或连续分隔符/Unicode 类似字母拒绝；名称冲突、非原子 token、callback 更新、五分钟边界 | Web 预填与编辑、合法/非法及冲突提示；等待/确认/过期/失败/关窗重开/刷新；没有真实 confirmed 不显示 bound；扫码图片无第三方外链 |
| AC-03 | 两表唯一约束、资源锁、runtime 标识，第 5/7 节 | 专用 MySQL 两会话并发新增、同键/异键、不同资源同名；schema 不限制资源仅一个 instance 台账 | Web 两标签页提交；跨资源响应延迟/晚到二维码不串；有效记录最多一条 |
| AC-04 | DB 只读列表/白名单，第 6/7/10 节 | 序列化秘密扫描、密文/TTL、数据库错误不回空数组、重启后读取 | Web 重开刷新持久化；500/坏 JSON/401 明确读取失败；浏览器网络/存储无 token/聊天 |
| AC-05 | 纯本地 DELETE，第 8 节 | spy 断言零 Azure/bridge stop/revoke/token 删除；提交丢响应与事务回滚；过期/停止均可删 | Web 警告全文、取消零请求、二次确认、成功移除不称已阻断；独立核对移除后云 bridge 未被平台停止（需授权） |
| AC-06 | owner-only 查询与 CSRF，第 6/9 节 | owner/管理员本人/管理员他人/第三方/登出/失效 session；QR、幂等查询、reconcile 全部覆盖 | Web/API 跨用户枚举与写入，缺 CSRF/错 CSRF；管理员页无代管入口 |
| AC-07 | 永久名称台账、远端 manifest/unit/flock，第 5/8 节 | 大小写冲突、已移除/过期/失败名称保留；并发移除/回调/启动；重放 POST；旧租约/旧 generation；manifest 不匹配拒绝 | 两页面操作，断网未知结果核查；移除再同名被拒、新名正常；跨实例 token 路径隔离 |
| AC-08 | 资源短槽/原 lifecycle、第 6/7/11 节 | 原 service/API/worker 用例回归；微信等待时停止可受理；停止后所有 GET/DELETE 零云执行；自动暂停竞态注入 | Web 激活、PAT、刷新、停止/恢复必跑回归；暂停期间列表/移除无恢复；不更改 Memory/费用设置 |
| AC-09 | 固定 runtime/owner sender/ACP，第 4/9 节 | mock iLink/CLI 只验证协议与过滤，不能满足 AC-09 | **单独授权真实 Sandbox** 扫码、本人微信发无敏感提示并收到对应 Copilot 回复；两个 Sandbox 独立测试防串绑/串消息；记录登录与端到端两套证据 |

适用新增后端测试可按现有命名增加 `tests/test_wechat_service.py`、`test_wechat_runtime.py`、`test_wechat_codes.py` 及 API/worker/迁移扩展；adapter 需用合成 QR、假 token 文件与假 ACP 子进程验证，不读取开发机已有登录。前端仍无 runner，Dev 做构建/协议核查，Test 用现有 Python Playwright 增加微信专项，不虚构 npm test。

必须故障注入：唯一约束抢占失败、commit 前/后进程崩溃、云端启动成功响应丢失、旧租约回写、二维码 generation 乱序/密文替换、token 半写/错误归属、二维码 TTL 与登录成功同刻、删除与扫码确认交错、暂停在 get/execute 之间发生、停止后的云执行探测、磁盘/目录链接攻击、反复入站非 owner、上游监控退避但进程仍活、DB 回滚丢台账。不能只测 happy path。

Test 顺序仍是适用后端/集成门禁 → 核验应用与版本 → 微信 Web 专项 → 项目必跑 Web 回归；真实环境依赖缺失必须记阻塞，不能拿 mock 代替。专用 MySQL 用 `sandbox_test_` 名称的获准独占库，不能使用业务库；角色与日志/截图/trace 存放按工作流 `docs/evidence/<task-key>/<run-id>/`，扫码证据遮盖 QR/个人信息，不上传 token/消息秘密。

### 13.2 技术待验证和分类

| 标识 | 本轮事实与待验证 | 条件归类/不满足处理 |
| --- | --- | --- |
| TV-01 | 固定源码/锁文件/Node 清单已核对；没有构建或目标安装证据。目标 glibc/架构、systemd、root/build UID、Python3、出网、磁盘、长安装单元行为未证实 | Dev 可合成验证安装状态机；真实开启前在授权目标验证，不兼容则明确失败，不影响 API/schema 开发 |
| TV-02 | 已有 host CLI 历史 1.0.114 不证明 ACP；`--no-auto-update --acp`、原认证 HOME/UID/Secret Service/PAT 注入、安全环境继承均未运行 | 适配器实现可用 fake CLI；真实执行及全部激活方式支持需验证。不能把 PAT 可用当 device/legacy 可用；不满足须回本角色调整，不能自动扩大认证复制 |
| TV-03 | renderQrUrl 确认存在；QR 实际 payload 域名/内容、刷新时序和 token 字段真实性未用微信核验 | 本地合成覆盖；真实开启门槛。实际格式超出契约须修订验证器，不任意 fetch |
| TV-04 | ilink_user_id/from_user_id 的实际对应关系未验证；源码支持前置过滤，但不是身份同源保证 | 安全发布阻塞；必须真实双账号/拒绝非 owner 验证，失败保持 deny-all；风险/行为变化返回设计复核 |
| TV-05 | executeShellCommand 在 Running→暂停竞态是否会唤醒、systemd/凭据在 Memory 暂停及恢复后行为未核实 | 不自动恢复为硬要求；开启前验证云语义。若 execute 会自动唤醒且无可靠禁止手段，需返回架构/PM，不可仅加一次 get 后宣称满足 |
| TV-06 | 上游自动 allow、token 明文、同 Sandbox OS 权限已由源码确认；未做漏洞/供应链/Group 共享身份安全评审 | 人类风险批准 + 真实目标安全核查；不因本地通过绕过 |
| TV-07 | 端到端收发、两 Sandbox 及多微信用户拒绝、移除后仍访问风险、费用/长轮询对自动暂停的影响均无实测 | AC-09/上线接受条件；须目标、账号、内容、费用与时间授权后验证 |
| TV-08 | 0006 schema/并发唯一约束/降级保护是设计，尚无迁移或 MySQL 执行 | Dev/Test 可在获准合成独占库完成，不是必须先给真实用户数据 |

**本轮未运行任何产品构建、后端测试、Web 测试、迁移或真实云测试；上述无一被标记通过。** 设计产物核查仅验证文件存在、非空、引用/覆盖/状态一致，不代替技术验证。

## 14. 批准范围、剩余条件与停止点

### 14.1 设计批准范围内的关键风险

1. **自动执行权限**：采用固定上游 client 自动允许 ACP 权限，去掉 preset 的 yolo/全量工具并不能变成人工审批；认证若须 root，微信入口具备同 Sandbox root/文件/网络能力。不接受时须修订权限方案，不默认开放。
2. **消息准入**：只允许本次扫码身份对应的 sender，且扫码账号与 GitHub owner 无自动实名关联；以实际身份字段验证为开启门槛，不用“一个 bot”推导“一个微信用户”。
3. **仅删记录的持续访问**：遵守已确认业务决定，不 stop/revoke/删凭据；名称在同资源生命周期内大小写不敏感、永久保留；移除后新名新增可能与旧 bridge 同时运行，持续访问与计费均可能存在。
4. **最小运行边界**：固定版本、专用目录、无自动重启/保活/恢复承诺；新增可能先花十分钟准备环境，扫码最长五分钟；原 CLI 版本或认证路径不兼容则明确失败，不自动改原环境。
5. **敏感数据**：平台只短期加密 QR，微信 token 留 Sandbox 受限明文文件且移除不清；同 Sandbox 文件能力不能宣称为 instance 级安全隔离。

以上属于 v1.2 设计批准范围，不等于真实环境实际开启时的风险接受。批准不能替代 TV-01～TV-08、真实账号/云费用授权或业务验收。用户若要求改变 single、删除语义、访问群体或权限体验，先复核受影响范围，不改写已批准需求迎合实现。

### 14.2 条件分类与下一步

- **设计批准门禁已满足**：用户明确批准本设计 v1.2；开发交接尚未启动。
- **可在实现阶段用合成环境完成**：schema/事务/状态机、幂等、权限/CSRF、适配器假上游、QR 加密/TTL、前端异常/回归；不要求本轮登录微信或先给生产凭据。
- **真实开启/验收前必须满足**：目标架构与认证/ACP兼容、sender 对应、执行不唤醒、实际收发隔离、安全/费用评审与授权。事实失败需要回本角色修订；不能把未证实假设发布给用户。
- **Issue 跟踪**：按需求文档第 6.2 节记录实际登记与同步结果；本机未发布路径不是 GitHub 链接。

审批记录：

| 文档版本 | 审批人 | 日期 | 范围 | 结论 | 真实来源 |
| --- | --- | --- | --- | --- | --- |
| v1.2 | 本会话用户 | 2026-12-08 18:03:57（UTC+08:00） | 需求及当前完整设计（含第 14.1 节设计风险边界） | **已批准** | 用户明确回复“批准需求和设计的 1.2版本！” |

v1.0 本机产物核查：2026-12-08 已用 Python 标准库检查当时文件存在非空、Markdown 本地文件引用全部存在、AC-01～AC-09 与 TV-01～TV-08 均有覆盖；当时 git status 仅显示需求和设计两个未跟踪文件，分支/HEAD 未变。v1.1 调整名称；v1.2 根据 worker 创建与初始化流程核实 Running 不等于已激活，更新资格及验证映射。本轮仅核对文档存在、引用的版本及资格文字；未运行产品测试，未暂存/提交。

v1.2 当时停止于设计批准；后续已实施和测试过的范围以开发记录为准。v1.3 交接条件见第 15.7 节。

## 15. v1.3 联合修订：npm 安装、同名目录、二维码轮换及登录重试

### 15.1 范围及已知事实

- 依据：[需求 v1.2](../requirements/req-wechat-acp-integration.md) AC-01～AC-09、[开发记录 v1.0](../development/dev-wechat-acp-integration.md) 联合修订节，以及用户于 2026-12-08（UTC+08:00）提出的方向及设计委托。用户确认四项一起修订，并明确补充默认实例名的 `sandbox_env` → `wechat_acp` 替换规则；该规则仅替代需求 v1.2 AC-02 的原样预填约定，需求文件保持历史不变，由 PM 后续同步。人类批准依据见第 15.7 节。第 2.2、3、4、5、6.2、7、8.3、10～13 节与本节冲突处由本节替代，不重开其余业务决定。
- 已有实机证据：目标源码归档 URL 返回 404；同一目标此前对 npm 元数据及 `0.10.0` 归档返回 200，且已有 Node `24.22.3` 和 npm `11.19.1`。这不证明所有依赖可下载或发布包可运行。本轮未在 Sandbox 执行命令；本机访问公有 npm registry 的元数据查询遇到 TLS 握手失败，不关闭 TLS 验证。
- 基于已核对的[上游 CLI](https://github.com/formulahendry/wechat-acp/blob/main/bin/wechat-acp.ts)与[登录实现](https://github.com/formulahendry/wechat-acp/blob/main/src/weixin/auth.ts)：CLI daemon 先派生进程，默认终端字符 QR 随 stdout 进入实例 `wechat-acp.log`，不是 PNG 或结构化文件；五分钟是整轮登录预算，不是每张码的服务端有效期。上述解释仍需用实际选定的 npm 发布包复核。

### 15.2 安装和进程

- **安装一次、按 release 复用**。直接安装 npm 已编译发布包到平台私有 release 目录，不下载 GitHub 源码、不编译 TypeScript、不全局安装、不在每次启动执行 `npx @latest`。Dev 从官方 registry 选定稳定发布包（首选 `0.10.0`，已知目标 URL 可达），将精确版本与生产依赖锁纳入候选；锁内校验 HTTPS 官方 registry、完整性值，安装使用 `npm ci --omit=dev --ignore-scripts`，不以可变 dist-tag 作为安装输入。验证 package exports、QR 回调、token 写入和 sender 拦截点；若发布包与预期接口不符，不回退源码编译或绕过检查，返回复核。
- 优先使用目标已安装的、满足发布包及依赖 `engines` 的 Node/npm。由受控启动环境解析绝对工具路径，记录 Node/npm 实际版本；工具缺失或不兼容明确失败，不顺手安装或升级系统工具。继续复用已核验的现有 Copilot CLI 和认证 profile，不使用内置 `copilot` preset 的动态 `npx`、`--yolo` 或全量工具参数，也不恢复精确 CLI 版本限制。
- 保留非特权、有时限和磁盘上限的安装及原子发布；安装失败按工具、registry 下载、锁/完整性、安装或接口检查返回稳定错误码，记录非敏感阶段和可验证状态码，不收集 npm 原始日志、QR 或凭据。缓存按包含锁和适配器的 release 身份复用，不就地更新已有 release。
- 薄适配器继续调用库接口捕获 QR、确认本轮 token 和过滤非绑定 sender。以 Linux systemd 单独监管，不叠加上游 `--daemon`，使安装/bridge PID、退出与状态可核对；关闭页面或平台不结束 bridge。保持 `Restart=no` 及既有 Memory 策略，依赖快照继续原 bridge 和 ACP 进程，不要求通过 `session.resume=required` 在进程重启后重载会话。仍不新增保活、自动唤醒或冷启动重登。凭据留在目标 Sandbox；保留原权限和真实验证边界。

### 15.3 实例工作目录与所有权

- 新增表单的默认实例名从完整 Env 名称生成：将首个由字符串边界或 `-`、`_` 分隔的 `sandbox_env` 片段按 ASCII 大小写不敏感匹配，替换为小写 `wechat_acp`，其余字符及大小写原样保留；无匹配则保留完整 Env 名称。如 `DevOps-zhuang_SandBox_Env-2` → `DevOps-zhuang_wechat_acp-2`。只改变新建预填值，用户仍可编辑；提交后服务端按原名称约束及永久占用规则校验，不二次替换、不自动改名，也不修改任何已有实例。同一绑定重试沿用已保存的名称。
- Sandbox 内 Copilot 默认工作目录为 `/<instance_name>`，与平台实例名称**原样同名**，设置 systemd 工作目录及 ACP `agent.cwd`（等价于 `--cwd`）；不使用上游 CLI 的 64 字符 `--instance` 规则限制平台现有 100 字符契约。程序、微信凭据及状态仍在原隔离根的 `<resource_id>/instances/<runtime_instance>/` 下，不放入工作目录。不同实例工作目录不重叠，但同 UID 下不是安全隔离。
- 继续由平台按资源永久保留大小写归一化名称。远端在本机 root 所有的命名登记区按小写名称互斥，登记资源 ID、runtime ID 和原样名称；在锁内独占创建工作目录并记录所有权证明。既有陌生目录/符号链接、大小写别名或同名异主均拒绝，不接管、不覆盖、不改名、不自动迁移数据；分别提示冲突。只可复用归属一致且路径仍是所登记目录的同一实例（验证归属记录及目录身份）；初始化中途只有登记或仅目录等不完整情况进入核查，不能按不存在重试。平台移除不删除目录或远端登记。

### 15.4 二维码与登录结果

- 从每次登录启动起计时，后台最多等待五分钟，且不越过该轮 onboarding deadline。每次上游 QR 回调递增本轮 `qr_generation`，原子替换受限状态文件中的 QR。继续校验格式、来源与操作归属，仅返回当前轮、当前代的加密短期 QR。按 2026-12-09 用户补充决定，`valid_until` 取生成后 60 秒与本轮 `login_deadline` 的较早值。前端只为实际展示的二维码倒计时；这是平台展示上限，不是微信对单码有效期的承诺。到时隐藏，但不终止、重启或延长后台登录；下一代二维码独立计时。
- 上游报告单码过期时，适配器立即清除旧码；平台在下一次成功观测时撤下旧码。验证发布包是否稳定提供结构化事件。若只有日志回调，允许对固定版本的过期信号作**精确分类**用于撤码，仅处理受控的登录事件，不解析日志文件、不将原文保存或显示；无法可靠判断时不得伪造过期事件，Dev 须给出明确的失效信号验证结果作为候选门槛。上游在同一五分钟内最多刷新三次，不延长 deadline。轮换期间显示“正在获取新二维码”。浏览器不保存 QR，关闭、到期、确认、失败、改轮或失去读取权限即清除；旧代、旧轮响应不能覆盖新状态。
- `confirmed` 要求受控的本轮登录日志回调收到精确的 `Login successful!`，再核验本轮专属存储中新落盘的有效 token。回调是同一上游会写入 daemon 日志的成功信号；不读取整份日志，不记录或传回原文、QR 或凭据到普通日志。仅日志、仅 token、`scaned`、进程存活或退出码 0 都不算成功。截止与确认竞态以本轮远端证据为准；只有部分登录证据、状态丢失或无法证明未确认，结果未知，不启动下一轮。

### 15.5 同一绑定的超时重试

- **明确超时才允许用户重试**。在同一 binding、runtime ID、名称和工作目录内，创建新的不可变登录轮次（新 UUID、独立单位名和状态/凭据存储），不用永久名称再建绑定、不复用旧启动意图。首次和重试共用一套轮次状态机；安装完成可复用同一 release。自动轮换单张 QR 不产生新轮次。页面仅在已证实超时可重试时提供“重新获取二维码”；已确认不自动重登，安装失败、未知或仍在运行只呈现原错误和核查操作。
- API 拟增 `POST /api/v1/resources/<resource_id>/wechat-bindings/<binding_id>/login-retries`：owner-only、CSRF、同现有 no-store，`Idempotency-Key` 为 UUID，body 指定 `expected_attempt_id`；成功 `202` 回传当前新轮次 ID 与状态。同键同请求返回既有结果，同键异请求或旧轮次/其他键并发冲突回 `409`；保留同键重试或读取当前轮次以区分网络丢响应。列表、详情及 `/login` 在原字段上增 `attempt_id` 和适用重试能力；旧客户端可只读且仍可移除，不能绕过新轮次约束。
- 现有实例表继续作为永久身份和槽关联来源；建议新增登录轮次表（尝试 ID、实例 FK、幂等键/摘要、前一轮 ID、release、阶段/时限、租约/CAS、远端观测）和实例当前轮次引用。将现有平台投影与当前轮次一并写入；历史轮次不保留 QR 密文或 token。事务锁定 resource → instance → attempt，原子校验当前轮已超时、无活跃租约、资源有资格及唯一重试槽，再创建新轮次并清旧 QR。竞争 DELETE 时遵循现有仅移除语义；尚未分发的重试不再推进，已分发不隐式停止。
- worker 在远端新轮启动前，核对相同实例和旧轮身份、旧轮持久 `login_timeout`、旧进程明确终止且无有效或疑似登录凭据；本地到时、systemd 查不到 PID、或者 `not_found` **均不是**可重试的充分证据。核对失败则明确禁止启动，保留旧状态且只读核查。首次及每轮用独立启动意图及资源短槽，意图已落地却丢响应时仅 `inspect` 同一轮，不重复 `start`。晚到结果只有匹配当前轮次与租约 CAS 才可写；QR 密文同时绑定资源、实例、轮次、generation 与期限。轮询和重试轮均有界，不自动开下一轮。

### 15.6 迁移、老实例和回退

- 本地备份并检查实例、有效槽、在途启动意图及 release 台账，再在短维护窗口阻止新接收、排空平台微信任务或明确标记未知；备份后应用新增迁移，匹配更新 API、worker、Web 后再开启。既有表记录及占用不丢，不改远端进程和目录。迁移把旧实例标记为 legacy，保留原 operation ID、release、状态及成功时间，清理在维护窗口已到期的 QR，不假造新轮次、版本或确认时间。
- 老实例继续显示最后可信观测和移除入口，不隐式换 npm release、重启、复用旧名或重新登录。本次旧 `setup_failed` **不是扫码超时**；现有失败实例可保留核查，或由用户明确仅移除记录后使用未占用的新名称按新方案创建。老运行时的远端核查只允许与原 manifest/release 匹配的只读协议；当前代码资源哈希不能冒充旧 release。没有可信旧协议或 release 无法定位时，明确显示“旧实例无法核查”，保留最后可信事实，禁止启动；不要求为了本期把旧启动器全部移植。
- 新轮次 restart/recovery 绑定受理时记录的 release；版本切换期间只允许以该 release 核查，找不到则未知，禁止当前资产替换重试。上线先验证在途处理与安装网络，再开放新建和重试。回退先关闭变更入口、排空或核查已分发任务，保留新旧进程、目录、凭据和永久台账；新轮次存在时不得无损地声称可降级，优先保留 schema 并前向修复。不执行自动清理或删除，实际恢复与发布均须另行授权。

### 15.7 验证与审批

| 范围 | Dev 合成验证 | Test / 授权环境验证 |
| --- | --- | --- |
| AC-01/08；TV-01/02 | mock npm 安装成功、工具不兼容、TLS/依赖失败、超时、已安装 release 复用；断言无源码编译、全局安装或 CLI 升降级 | 验证锁定发布包装到独立目录，启动使用现有 CLI；核对真实错误分类及原生命周期回归 |
| AC-02/04；TV-03 | 默认名覆盖大小写混合、无匹配、非独立片段、重复片段只替换首个；同轮多代替换、轮换间隙撤码、五分钟边界、超时/确认竞态、旧轮晚到；无真实 token 不显示成功 | Web：默认名替换、手动编辑后按原值提交、重试保留原名；轮换、刷新、关窗重开、截止隐藏、同绑定重试后新码；故障注入网络中断；授权后验证真实 QR 及 token 确认证据 |
| AC-03/05/06/07；TV-08 | MySQL 两事务并发重试、同键/异键、移除竞态、丢响应只核查、未知旧轮禁止重启；陌生目录/链接/大小写冲突 fail closed；空库及 legacy 数据迁移 | Web：两标签页重试、缺 CSRF/越权、旧记录继续显示和移除；Linux 同名工作目录、单实例单 bridge。核对日志无 QR/token，移除不停止 |
| AC-09；TV-04～07 | 仅用假上游验证 sender 门禁和 ACP 参数，不当作真实通过 | 指定目标、账号与费用授权后，真机验证双 Sandbox 收发、拒绝非绑定者、Memory 暂停/恢复续聊及执行不唤醒；既有安全门槛不因 npm 化解除 |

实现及独立验证可先使用合成数据；实际安装、扫码、Memory 验证及环境更新需要单独授权。本轮没有改产品代码、安装包、运行迁移或重启服务。Issue 仍未关联；本轮 MCP 语义复查仅返回 PAT 更新与保活任务，未找到本任务，未发现 MCP 写工具。`gh auth status` 当前退出 0，仅说明认证检查通过；登记交 PM 用既有授权重新核对并复用或登记一个 Issue，Architect 未写远端。

**批准记录：**本会话用户于 2026-12-08 20:29:33（UTC+08:00）回复“批准设计！请开始开发！”，批准 v1.3 第 15 节并明确交接开发。同一分支沿用需求 v1.2 及本节默认名补充决定、AC/TV 映射和环境边界；不包括迁移当前业务库、变更运行服务或执行真实云端安装与扫码。

**2026-12-09 09:17（UTC+08:00）用户补充决定：**不需要 `session.resume=required`。保留 Memory 暂停后通过原进程续聊的目标；不承诺 bridge 或 ACP 子进程退出重启后重新加载原会话，不将此能力作为安装门禁。固定稳定发布包，不切换预发行版。实际进程延续、微信/ACP 重连和续聊仍按 TV-04～07 在获准目标实测；本次不扩大环境授权。

**2026-12-09 用户补充扫码决定：**单码页面倒计时缩短至 60 秒，不冒充已知的微信有效期；用后台成功信号判断绑定。保留已批准的 systemd 后台托管，通过上游日志回调识别成功事件并核验本轮凭据；不引入独立日志采集或第二层 daemon。
