# Copilot Sandbox Control — PoC

项目目标与验收范围见 [设计文档](docs/design.md)。平台运行时通过 Azure REST API 操作 ACA Sandbox，**运行时不依赖 Azure CLI**；下文的 Azure 部署脚本需要 Azure CLI。

Sandbox ID 展示／复制及新建 Labels 按 [双向关联技术设计](docs/design/design-environment-sandbox-correspondence.md) v1.3 第 13 节实现。2026-12-04 用户另行确认新建 Copilot Sandbox 显式请求默认 30 分钟 Memory 自动暂停，范围见 [PAT 更新关联需求 AC-09](docs/requirements/req-sandbox-pat-renewal.md#12-关联补充新建-copilot-sandbox-默认空闲-30-分钟暂停)。本机源码变更不代表已部署或已在 Azure 核验。

**使用入口**

- [原生本地整站开发](#native-local-start)：本机 Python、Vite 和 MySQL，不依赖 Docker。
- [本机 HTTP PoC 启动](#local-http-start)：在本机运行网站。
- [本机容器更新与数据库迁移](docs/development/local-container-update.md)：使用标准 Compose 命令构建、备份、迁移和重建，不新增更新脚本。
- [已有 ACA 测试环境增量发布](#aca-existing-release)：正式 GitHub Release、人工审批和按需迁移；启用条件见下文。
- [新 Azure 环境首次部署](#aca-new-environment)：统一入口，手动分阶段运行 Azure CLI，不依赖 GitHub Actions。
- [原 PoC 部署与诊断记录](#aca-prerequisites)：仅针对原资源；已有环境不要重跑首发。
- [Azure 只读权限检查](#azure-readonly-check)：仅检查 Sandbox Group 数据面，不是部署流程。

## 当前状态

本机完整平台支持 GitHub 登录、申请及管理员审批，并始终运行平台 worker，要求 Azure 身份、目标及镜像配置。PAT 激活和更新分别由 `.env` 开关控制；关闭 PAT 不会停止 worker 或取消此前已受理的任务。批准本身不等于已创建 Sandbox；激活和资源操作可能产生 Azure 费用。

**默认不启用真实激活**：Device Flow 正式门禁保持关闭；PAT 路径通过独立的 `PAT_ACTIVATION_AVAILABLE` 开关控制，默认为 `false`。平台已实测用新申请完成 PAT 提交、Sandbox 创建、CLI 自动升级、host 启动和客户端新建会话；凭据来源、隔离和恢复可靠性仍未验证，不得用于生产。此前一次恢复后重启 host 才恢复连接，另一次则无需重启。详情与限制见 [测试记录](docs/aca-copilot-sandbox-test-2026-11-22.md)。不要通过修改数据库绕过限制。

### 按 Copilot 出站活动条件保活（默认关闭）

实现范围见[已批准设计](docs/design/design-sandbox-conditional-keepalive.md)与[开发记录](docs/development/dev-sandbox-conditional-keepalive.md)。开启后自动纳入本平台登记且符合条件的新旧 Copilot Sandbox，不扫描同组平台外实例。默认每 180 秒观察最近 180 秒，管理员可设置各目标的 150–600 秒周期并查看 90 天派发历史。后台在检查和派发前核验归属与 `Running`，同轮最多执行一次固定 `date -u`，不暴露端口或恢复停止的实例。

「条件保活」的全局匹配规则只接受精确域名，可添加、启停及排序，保存后无需重启。默认仅启用 `api.enterprise.githubcopilot.com`、`api.business.githubcopilot.com`；遥测可手动启用。只有可靠 `allowed` 命中才具备派发资格；优先级只决定记录哪条证据，`denied` 不参与。判据不改变 Sandbox 的出站策略，命中不等于 Agent 正在工作，命令成功也不证明 ACA 已计入 `Active`。

下次检查、平台派发时间和历史筛选默认使用浏览器当前时区，可切换到 UTC；偏好只保存在当前浏览器。历史起止时间使用带偏移的 ISO 8601 格式，切换时区不改变已选的查询范围。此页面调整不改变后端 UTC 调度和存储，无需额外数据库迁移。

`CONDITIONAL_KEEPALIVE_ENABLED=false` 为默认值；禁用时不登记新计划、不派发命令，过期记录仍会清理。升级前按授权备份并停止旧保活副本，显式迁移至 `0009_keepalive_rules`，再更新匹配的 API、Web 和 worker；不要新旧保活进程混跑或用旧版继续派发来回退。原生与容器模式均复用普通 worker 的 `DATABASE_URL` 和 `AZURE_*`，无需额外账号；旧 `KEEPALIVE_AZURE_*` 被忽略，旧 `KEEPALIVE_DATABASE_URL` 不再支持。

[ACA 首发模板](infra/aca-first-apps.bicep)使用独立且无 ingress 的 keepalive App、独立托管身份和容器内 HTTP 就绪探针，默认不派发。启用派发前，须获准为该身份单独授予目标 Sandbox Group 所需数据面权限；下文 ACA-4 只授权 API 和 worker，不包含 keepalive。确认状态读取、egress/命令权限、目标镜像 `date` 可用性、不会唤醒已暂停目标、平台 Active 证据、容量和费用后，获准的测试环境方可开启。关闭派发后维护仍可写库，不能用功能开关替代停写。已有环境不要重跑首发模板。

### 微信Claw绑定（默认关闭，尚未通过真实环境验收）

已完成 Copilot host 初始化的所有者可在“我的 Sandbox”直接打开“维护微信Claw”。
新增要求已知 Running，不额外要求当前 Copilot 授权有效；实际 ACP 认证失败单独报告。
二维码由页面本地编码；后台收到 `wechat-acp` 的登录成功事件并核验本轮凭据后，才显示“已绑定（登录已确认）”。
这不代表消息收发可用。平台不抓取或上传 daemon 原始日志。
二维码仅接受明确允许的微信 HTTPS 域名，包括微信接口当前返回的 `liteapp.weixin.qq.com`。
默认实例名取 Env 名称，将首个独立的 `sandbox_env` 片段（不区分大小写）替换为 `wechat_acp`，支持修改。
同一 Sandbox 本期一个有效记录，名称不区分大小写且永久占用；工作目录为 Sandbox 内的 `/<实例名>`。

wechat-acp 运行在所属 Sandbox 的独立 systemd 后台单元，不属于网站/API/worker 进程，
关闭网页不会结束它。沿用 Memory 暂停策略，依赖快照恢复原 bridge 与 ACP 进程，
不要求进程重启后重新加载 ACP 会话，也不增加保活、自动唤醒或冷启动重登；
**真实 Memory 暂停恢复后进程、认证和续聊尚须验证，不能据本机测试保证可用**。
微信长轮询可能影响空闲暂停并产生费用。“移除”仅删除平台记录，不停止进程、不撤销微信访问，
不删除凭据，也不释放名称；移除后原微信可能仍可访问，恢复 Memory 后亦然。

弹窗按实际状态显示准备运行环境、获取二维码、扫码确认和绑定成功；成功指微信登录已确认，不代表 Copilot 收发已验证。
建议等待二维码出现并在微信内扫码确认。如需暂时关闭，可从同一 Sandbox 的「维护微信Claw」查看原任务和仍有效的二维码。
关闭弹窗不取消已受理的任务，也不暂停登录计时。单张二维码在页面最多展示 60 秒，不代表微信给该码的实际有效期；隐藏后后台仍继续等待换码或确认，单轮最多五分钟。
只有确认该轮超时、
远端进程已退出且没有登录凭据时，才可在同一绑定上手动重新获取二维码；安装失败或结果未知不会自动重登。

启用前须另行获准、备份、排空在途微信任务，显式迁移至 `0007_wechat_attempts` 或更新版本，再更新匹配的 API/worker/web。
API 和 worker 共享独立 Fernet Secret `WECHAT_QR_KEY`，不得复用其他签名/设备授权密钥；
`WECHAT_BINDING_AVAILABLE=false` 为默认值，审批模式不得新增。原生和 Compose 共用这些字段；
已有 ACA 环境需通过获准的更新流程向 API/worker 注入同名环境变量及 Secret，**不要重跑首次部署**。
平台镜像无需安装 Node，首次新增由 Sandbox 有界后台 setup 准备固定运行时。

当前候选锁定 npm 发布包 `wechat-acp@0.10.0` 和生产依赖，使用目标已有且兼容的 Node.js/npm
以 Sandbox root 身份执行 `npm ci --omit=dev --ignore-scripts`，使用 `/root` 的 npm 用户配置和
经校验的 `NODE_EXTRA_CA_CERTS`，不关闭 TLS 验证。不下载源码、不编译、不全局安装。
root 安装和运行可访问 Sandbox 内的全部文件和凭据，仅适用于已接受该权限风险的 Sandbox。
使用目标现有 Copilot CLI，不限制其精确版本，不使用 `npx latest`，也不自动升级原 CLI。
CLI 的 ACP 参数及真实 Memory 续聊仍须验证；不限制版本不代表所有版本兼容。
当前认证适配器仅实现可核验的 PAT systemd host profile；Device Flow/legacy 等路径不安全猜测，
明确返回不兼容。二维码域名允许清单、扫码身份与消息 sender 的对应、固定运行时 Linux 安装、
ACP 认证、执行不唤醒、真实双实例收发及 Memory 恢复均是实际开启前的门槛，尚未完成。
上游自动允许 ACP 权限，可能具有 Sandbox root/文件/网络能力，不能当作受限聊天机器人。

实现与验证边界见[开发记录](docs/development/dev-wechat-acp-integration.md)，
风险及真实环境条件见[批准设计](docs/design/design-wechat-acp-integration.md)。
保留占用台账；台账非空时迁移拒绝降级，回退网站不会撤销远端微信登录。

### PAT 路径（隔离 PoC）

激活弹窗的 PAT 输入框下方提供 [创建细粒度 PAT](https://github.com/settings/personal-access-tokens/new) 和 [GitHub 操作说明](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli#authenticating-with-a-personal-access-token)。资源所有者请选择与申请相同的 GitHub 个人账号，并添加 `Copilot Requests` 账号权限。

经授权后，申请人在网站输入本人具有 Copilot 权限的细粒度 PAT。浏览器将它 POST 给平台 API；API 使用自己的 Azure 身份向 Sandbox Group 创建单独命名的凭据，数据库和 worker 仅保存或使用凭据名称，不保存 PAT。worker 检查凭据状态，并使用 GitHub Copilot preset 和该名称创建 Sandbox，随后远程启动临时 systemd host。API 和 worker 是同一平台的独立进程：API 直接处理一次性 PAT，worker 从数据库领取不含 PAT 的任务。

只在受控测试环境并经确认后开启：先备份数据库、运行 Alembic 到最新版本，然后配置 API 和 worker 的 Azure 身份、同一目标 Group 及 worker 镜像，启动含 worker 的 Compose 部署，最后设置 `PAT_ACTIVATION_AVAILABLE=true`。API 因直传也需要 Azure 身份，扩大了持有该身份的进程范围；应由管理员按最小权限配置和评审。网站必须使用受信任的 HTTPS（本机 loopback HTTP 仅限本机测试），禁止代理、APM 或错误追踪记录请求体或凭据响应。不要把 PAT 发到聊天或保存到配置文件。`DEVICE_CODE_KEY` 不用于 PAT 路径。

凭据 `Ready` 仅表示 Azure 凭据资源就绪，平台不验证 PAT 对应账号、有效 Copilot 权限或唯一注入来源。host 的临时 systemd 单元使用当前镜像的 root/HOME，配置异常退出重启；初始运行检查失败时尝试停止该单元，但不保证冷启动自启、暂停恢复后的重连或长期稳定。服务状态不代表客户端可用：须由申请人以同账号在客户端发现 environment 并实际创建和继续会话，再人工确认。失败的 host 重试要求 Sandbox 已运行；若同名服务仍存在，须先人工核查，不能盲目替换。凭据创建超时或 API 中断后可能进入人工对账，不会自动重新提交；未确认前不能重复创建。超过十分钟的中断提交在读取激活状态时标记为需要对账。凭据及 Sandbox 删除后的凭据清理、撤销、自动恢复和多用户组级隔离均未实现或验证；测试结束须由管理员另行核查并经确认处理。

### 更新已有 Sandbox 的 PAT

“我的 Sandbox”对已完成 PAT host 初始化的本人资源提供“更新 PAT”弹窗。新 PAT 只经 API 提交给 ADC 原命名凭据的 PUT 接口，不存入数据库、worker 任务或远程命令；原 Sandbox ID、文件、凭据引用及 Memory 策略不变，不默认停止或重启。旧 PAT 过期不影响通过平台 Azure 身份提交替换。接口为本人专用 `POST/GET /api/v1/resources/<id>/pat`，管理员无代更新权限。

`PAT_RENEWAL_AVAILABLE` 默认 `false`，还须已有 `PAT_ACTIVATION_AVAILABLE=true` 且非审批模式。经环境授权后，先备份并执行 Alembic 至 `0005_pat_renewal` 或更新版本，再更新匹配的 API/worker，最后开启门禁；`compose.pat-local.yaml` 可透传此开关。迁移仅对具有 PAT 引用、`pat_ready` 与 host 初始化成功审计的历史资源回填资格，不把尚未初始化的旧资源误认为已激活。不能通过改数据库绕过资格，也不能混用不认识 `update_pat` 的旧 worker。

凭据就绪后，worker 在原 Sandbox 启动一次新的 Copilot CLI 模型列表检查（官方 SDK 的 stdio `auth.getStatus`/`models.list` 协议），不创建聊天会话、不发送生成提示；停止的目标会按既有策略恢复，可能产生费用。目标需有 Python 3 和支持 headless stdio 的 CLI；不兼容、鉴权错误、空列表或超时明确显示检查失败/未知，不用静态模型列表替代。凭据应用与模型列表检查分别显示，不代表原客户端会话已恢复或生成能力已验证。该 CLI 适配与 ADC 轮换仍须在指定真实目标验证，不宣称本机测试等于云端验收。

关闭弹窗不取消已受理任务。PUT 超时或 API 中断后不自动重发，新值也不能自动回滚为旧 PAT；状态会保留并要求管理员核查。模型检查失败仍保留“凭据已更新”的事实，默认不重复 PUT 或重启。PAT 只在网页密码框安全输入，不发送到聊天或 Issue。本机代码与构建不代表已迁移或部署。

平台在 host 启动前检查禁用自动更新时的 CLI 版本，低于 `1.0.114` 时尝试运行 `copilot update` 并再次检查。新申请已实测从 `1.0.105` 自动升级到 `1.0.114` 后启动 host，客户端新建会话收到回复。更新使用 CLI 当前渠道，是否为 stable 取决于 CLI 配置。更新失败或超时须人工对账，不能假定安装未发生；不要仅凭凭据就绪或 Sandbox 创建成功认定激活完成。

PAT host 通过初始运行检查后，worker 会记录服务单元标识、升级前后 CLI 版本和是否执行过更新；不记录原始 stdout/stderr 或 PAT。`update=no` 表示版本已满足要求，不能作为自动升级分支已执行的证据。

实际 Azure 订阅、个人 GitHub 账号、EMU、镜像、快照恢复及客户端兼容性仍需单独验证。网站登录 OAuth token 不等于 Copilot 授权。

目标 Sandbox Group 的共享 AI provider 凭据和托管身份也必须事先核查：Azure 文档说明它们可能供组内 Sandbox 使用。不能以共享 Copilot 凭据替代用户身份，也不能假设组级 Azure 身份不会被 Sandbox 内代码使用；隔离和最小权限未经验证前不得开放交付。参见 [provider 凭据](https://sandboxes.azure.com/docs/sandboxes/credentials)及 [Sandbox Group 身份](https://sandboxes.azure.com/docs/sandboxes/identity)。

模拟流程中，仅申请人可开始、查看或取消授权；取消或授权失败后已有 Sandbox 会保留，可能产生费用，可由所有者停止。恢复通常需要有效授权；为重新授权而保留的 Sandbox 可先在平台恢复，再由所有者重试激活。停止的 Sandbox 不会被 GitHub 客户端自动唤醒，用户必须先在平台恢复。

设备授权只向浏览器返回经校验的 GitHub 验证地址及一次性**用户码**，不向平台提交 GitHub token、密码或设备凭据。用户码短期以独立密钥加密保存，绑定资源和激活操作，成功、取消、到期等终态会清除；响应禁止缓存，平台日志和审计不主动记录用户码，Sandbox 内 CLI 自身日志仍需实测。若 worker 长时间不可用，已过期的密文会在状态读取时清除。密钥轮换期间的未完成激活需人工处理，不能盲目重复操作。

device flow 使用官方 Copilot CLI 应用，用户应核对 GitHub 页面实际展示的授权范围；该范围尚未实测，不能假定等同于仅访问公共仓库的细粒度 PAT。

`DEVICE_CODE_KEY` 在当前本机审批模式可留空；真实激活开发完成后，API 和 worker 需要共享一个独立的 Fernet 密钥，不得复用网站登录密钥。应通过受限的密钥管理系统配置，不要提交到版本库。已有本机 API 镜像时，可在私人终端运行 `docker compose -f compose.local-http.yaml run --rm --no-deps -T api python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 生成密钥，再自行填写 `.env`；不要把结果发到聊天或共享日志。CLI 授权账号与申请人的稳定 GitHub ID 目前未自动核验，页面会显示“身份未验证”；若观察到账号明确不一致，则中止激活。

Sandbox 内 CLI 进程组件使用隔离目录、去除环境中的 GitHub/Azure 凭据，并在登录前探测安全凭据存储；该探测需要可用的 `secret-tool` 和 Secret Service，仅安装命令并不足以证明密钥存储安全。检测到明文 token 时会停止并尝试移除刚生成的配置文件。这些保护及快照、系统密钥链和进程重启行为均尚未在目标镜像上验证，不能视作生产级安全保证。GitHub OAuth 授权也可能过期或被撤销。

停止请求受理后，worker 使用有限次数的 Azure 状态读取确认 `Stopped`，不会仅凭停止响应显示已停止。恢复受理后若未确认 `Running`，也会有限次数查询；无法确认时进入对账状态，而不重复发起变更。不会对已经停止的资源进行周期性探测；真实 ACA 查询行为仍需验证。

Sandbox 因空闲自动暂停等原因在平台外发生状态变化时，所有者或管理员可按需点击“刷新状态”，平台只调用 Azure 状态读取接口；读取失败会显示未知，不启动或停止资源。刷新后若资源运行中，需重新确认客户端连接。状态读取是否会影响目标 ACA 环境的暂停行为仍需真实验证。

管理员“审批队列”只显示待审批申请；“全部申请”保留批准、拒绝、撤回等全部历史，通过关联资源详情管理尚未创建或创建结果未知的记录。“全部 Sandbox”只查询核实有非空 Azure ID 的记录，包含明确标识的已删除历史，不表示实例当前仍可用。申请人候选输入独立查找，选择稳定用户 ID 后精确筛选；类型及各状态的筛选、排序在服务端全量执行后分页。VS Code 仅预留查询，不开放申请或创建。

管理员列表保留数组及旧默认分页/未过滤行为；新增 `X-Total-Count` 和 `Cache-Control: no-store`。新页面必须使用兼容 API，缺少总数头时明确失败，不降级为当前页筛选。列表读取不触发 Azure 探测或业务写入。

资源所有者和管理员在详情可查看完整 environment 名称、平台资源 ID，并复制已保存的 Azure Sandbox ID；未分配或待对账时不会用其他 ID 代替。已删除资源的 ID 仅供历史查询。查看和复制不查询 Azure。拥有 Azure 权限的管理员须先按部署记录确认目标 Sandbox Group，再在门户按 ID 或 Labels 查找并核对完整值；Labels 不能证明资源归属。

标准和 PAT preset 的新建请求在原 `platform-resource`、`platform-operation` 外，发送 `environment-name`（完整原名称）和 `type=copilot cli` 两个数据平面 Labels，不是 ARM Tags。既有资源不会被回填或修改，创建结果未知仍先对账；Azure 是否接受并保存这四个 Labels 待隔离环境核验。

创建结果不确定时，管理员可在“全部申请”的关联资源详情中提交**已通过 Azure 操作记录独立核实归属**的现有 Sandbox ID。worker 只在同一 Sandbox Group 内读取候选资源，核对 ID、平台资源标签、原创建操作标签以及稳定运行状态；匹配后关联资源并保留待初始化状态，不表示 host 已就绪。标签只是关联线索，不证明资源归属。此流程不会根据空列表或未找到结果认定资源不存在，也不会自动重试创建。停止、恢复、初始化或删除结果不确定时的管理员对账操作尚未实现，需保留状态并人工处理。

本机 Copilot CLI 1.0.113 将 `--environment-host` 报告为已改名的参数，并接受 `--host-environment`；Sandbox 中应以其实际 CLI 版本和镜像验证结果为准。

## 本地版本管理

先在本地检查，再决定是否创建首次提交及发布到 GitHub；不要提前添加远程地址或执行推送。在项目根目录运行以下只读命令：

```powershell
git status --short
git ls-files --others --exclude-standard
git check-ignore -v -- .env ".env copy"
git remote -v
```

`.gitignore` 忽略各级目录中的 `.env` 及其副本、环境配置变体、私钥和本地证书目录、依赖目录、缓存、构建产物、测试覆盖率、本地数据库、备份及日志。根目录的 `.env.example` 作为配置模板保留，只能填写占位值，不能放真实凭据；`frontend/package-lock.json` 应纳入版本管理，保证 `npm ci` 可复现。Docker 构建上下文也排除环境配置及其副本。

首次暂存前人工检查候选文件，特别是配置模板、源码和文档中是否含凭据或不宜分享的测试信息。忽略规则不是密钥扫描，也不能阻止 `git add -f` 强制添加；对已跟踪的文件同样不生效。今后如误提交凭据，应先撤销或轮换，再处理 Git 历史，不能仅补充忽略规则。

<a id="native-local-start"></a>

## 原生本地整站开发（无需 Docker）

本机两种模式使用**同一份 `.env`、同一套业务配置规则和同一个启动入口**：

| 配置 | 运行方式 |
| --- | --- |
| `RUN_MODE=native` | 本机 Python API、Node/Vite、平台 worker，连接已准备并运行的本机独占 MySQL；不调用 Docker。 |
| `RUN_MODE=container` | Docker Compose 运行 MySQL、API、worker、Nginx/Web。 |

`RUN_MODE` 是本机启动器的必填选项，不传给业务组件；缺失不代表 Azure 模式。
Azure 直接启动组件，从环境变量和 Secrets 注入配置，不读取本机 `.env`。
业务参数共用默认值和类型规则；数据库地址、身份和 Cookie 设置仍应匹配实际环境。

### 准备和配置

两种模式的本机启动器都使用 Python 3.12 和项目依赖；原生模式另需 Node.js、
前端依赖及已运行的本机 MySQL。已有依赖和配置时不要覆盖；缺失时在本 worktree 恢复：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 仅 native 需要本机前端依赖。
npm --prefix frontend ci
# 仅在 .env 不存在时复制，不能覆盖已有凭据。
Copy-Item .\.env.example .\.env
```

编辑私人 `.env`，字段见唯一模板 [`.env.example`](.env.example)：

- `RUN_MODE` 必须为 `native` 或 `container`。
- `DATABASE_URL` 显式选择独占库，账号密码中的特殊字符须 URL 编码。
  native 例如 `mysql+pymysql://开发账号:编码密码@127.0.0.1:3307/sandbox_native`；
  container 使用 `mysql+pymysql://开发账号:编码密码@mysql:3306/开发库`，
  并填写匹配的 `MYSQL_DATABASE`、`MYSQL_USER`、原始 `MYSQL_PASSWORD` 及独立
  `MYSQL_ROOT_PASSWORD`。后四项仅用于容器初始化，已有卷不会因修改配置而自动轮换密码。
- 填写两个独立且至少 32 字符的 `APP_SECRET`/`JWT_SECRET`、OAuth App 的
  `GITHUB_CLIENT_ID`/`GITHUB_CLIENT_SECRET` 和显式的 `ADMIN_GITHUB_LOGINS`。
  不再从模板默认授予某个个人账号管理员权限。
- 两种模式始终要求 Azure 目标、镜像及当前认证方式所需的身份字段。
  `client_secret` 使用租户/客户端 ID 和 secret；`managed_identity`
  不要求服务主体 secret，但运行环境必须实际提供可用的托管身份。
- `WEB_PORT` 默认 8080，`API_PORT` 默认 5000；
  `PUBLIC_BASE_URL` 留空时按 `http://127.0.0.1:<WEB_PORT>` 派生。
  显式 origin 必须与入口一致，`COOKIE_SECURE=false`；
  不覆盖冲突配置或偷偷换端口。OAuth 回调也须匹配，例如
  `http://127.0.0.1:8080/api/auth/callback`。
- 必填项缺失/空值报错；可选项缺失/空值使用默认或保持可选为空；
  非空非法值明确失败。dotenv 不插值终端变量，不继承终端中的应用凭据或 Compose 配置覆盖。
  TLS 开关和 CA 路径通过 `DATABASE_TLS_*` 配置；容器 CA 路径须在对应容器内可读。

先确认指定开发库和 Azure 目标已获授权、没有未知的历史任务。
**即使两个 PAT 开关关闭，常驻 worker 也可能处理已受理任务并产生 Azure 费用。**
container 还须确认当前 Docker context 和 Compose 项目是自己获准操作的本机环境。
启动及显式迁移保留终端中的 `DOCKER_*` 客户端设置（包括 context、host、
配置目录及 TLS）和 `COMPOSE_PROJECT_NAME`，不改用其他目标或项目；
未指定时沿用 Docker/Compose 自身默认选择。这些是客户端控制参数，不写入应用 `.env`，
不注入 API/worker/原生迁移组件。其他 `COMPOSE_*` 覆盖（如 `COMPOSE_FILE`、
`COMPOSE_PROFILES`、`COMPOSE_ENV_FILES`）仍被隔离，编排文件和业务配置由启动器明确提供。
配置非空不代表云权限或真实目标已验证。

### 显式迁移、启动与重启

首次使用独占开发库或有新迁移时，先备份并获准后执行迁移。普通启动不自动迁移、
建库或清库；container 的显式迁移会先准备该项目 MySQL，再运行迁移容器，但不启动 worker。

```powershell
.\.venv\Scripts\python.exe scripts\start.py migrate
.\.venv\Scripts\python.exe scripts\start.py
```

默认访问 `http://127.0.0.1:8080`。原生模式等待 API、Vite 代理和 worker 就绪后才报告
`Native portal ready`；容器模式使用支持 `--wait` 的 Compose v2 等待组件健康。
容器失败可能留下部分已启动服务，应核查该项目，不盲目删除容器或数据卷。

原生前端支持 HMR，后端关闭 debugger/reloader。修改 `.env` 或 Python 后，在自己启动的终端按
Ctrl+C 再执行启动命令；只清理本轮 API、前端和 worker，不停止本机 MySQL。
API 和原生 Vite 代理日志不输出 OAuth 查询参数。两种模式均仅监听本机 loopback，
不用于共享网络或生产，不代替部署代理、HTTPS 或生产策略。

### PAT 与旧配置迁移

PAT 默认关闭。将 `.env` 中 `PAT_ACTIVATION_AVAILABLE=true` 后正常启动即可开放 PAT 激活，
无需 `--pat`；启用更新再设置 `PAT_RENEWAL_AVAILABLE=true`。更新开启而激活关闭会明确报错。
`compose.pat-local.yaml` 不再强制覆盖配置；API/worker 使用匹配的代码和迁移，
更新资格、权限、未知结果及人工对账规则不变。PAT 只在网页密码框输入，不保存到配置或聊天。

旧 `.env.native` 不再被默认读取。先分别保留两份旧配置的私人备份，核对重复字段，
再把有效配置合并到 `.env` 并补上 `RUN_MODE`；有不同非空值时人工决定，不能覆盖部署凭据。
本 worktree 的一次性迁移已获准保留原 `.env.native` 和 `.env.before-unified-20261207`；
后续只维护 `.env`。配置及备份均被 Git/Docker 构建上下文排除，不能提交。

旧 `native`、`native-migrate`、`local-http` 命令仅保留带提示的兼容入口，并校验文件中的
`RUN_MODE`；不再强制审批模式。`--pat` 已删除，端口改在文件配置。
切换模式不自动替换 `DATABASE_URL`，也不搬运、合并或删除数据库数据。
目前同步的 PAT 模型检查仍采用协议式探针，“直接 CLI 检查”改造尚未完成；
本机启动、合成测试或容器健康均不能替代真实 PAT、OAuth、客户端连接和空闲暂停验收。

<a id="local-http-start"></a>

## 本机容器 HTTP 模式

设置 `RUN_MODE=container` 并配置匹配的容器数据库账号，使用上文相同的显式迁移和启动命令。
本机编排文件为 `compose.local-http.yaml`，已包含常驻 worker；不再需要另叠 PAT 文件来开启激活。
根目录 HTTPS Compose 和 ACA 部署仍是独立的显式部署路径，不由 `RUN_MODE` 自动选择。
MySQL 容器使用 named volume 持久化，不要为修复 schema 问题执行 `docker compose down -v`。

已有项目的 MySQL 正常运行、数据库 schema 已与当前源码一致时，可以直接使用标准 Compose
命令构建并更新应用；以下命令在 Linux Bash 和 Windows CMD 中通用，不要求 PowerShell。
项目名为 `copilot_sandbox`，执行前核对 Docker 目标、项目和容器配置：

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml up -d --build --no-deps --wait --wait-timeout 180 api worker keepalive web
```

**有新数据库迁移时，不能只执行上述命令。** 先构建新镜像，停止所有使用该库的应用和 worker，
备份后使用新 API 镜像运行 `alembic upgrade head`，再重建应用并验证健康；
完整步骤见[本机容器更新与数据库迁移](docs/development/local-container-update.md)。
直接 Compose 不按 `RUN_MODE` 分流，终端同名变量仍可覆盖配置文件，不具备 Python 启动器的环境隔离。
原生模式继续使用既有显式迁移和启动入口，不新增 `update` 命令。

Sandbox 创建明确失败且既有 PAT 凭据仍为 `Ready` 时，所有者可在核对 Azure 中是否已有对应 Sandbox 后使用同一凭据重试，无须再次提交 PAT。请求结果不确定时必须先对账，平台不会自动重试。新产生的创建错误会区分配置、Azure 身份和 HTTP 状态码；不记录 Azure 原始响应内容，旧错误不会自动补全诊断信息。

针对已取得用户同意的单个资源，可临时向 worker 指定 `AZURE_CREATE_DIAGNOSTIC_RESOURCE_ID`。该 worker 仅对该资源的下一次创建尝试，在收到 HTTP 400 时临时解析错误响应并仅保存固定的关键词类别；不保存正文。多类别或无法识别的响应只显示状态码，关键词不等于根因。此选项默认关闭，诊断后须移除配置并重新创建 worker；若 worker 在清除配置前重启，该选项会再次生效。

标准 Sandbox 创建使用 `AZURE_SANDBOX_DISK_IMAGE` 公共镜像名称；若使用 Sandbox Group 内私有镜像，设置 `AZURE_SANDBOX_DISK_IMAGE_PUBLIC=false` 并填入镜像 ID。`AZURE_SANDBOX_CPU` 和 `AZURE_SANDBOX_MEMORY` 必须同时填写或同时留空；留空时标准创建显式发送 `1000m`、`2048Mi`。标准创建默认空闲暂停 1800 秒并使用 Memory 模式。

PAT 创建保留 Copilot preset、凭据引用和标签，不发送上述镜像或规格，但与标准创建一样显式发送生命周期：`autoSuspendPolicy.enabled=true`、`interval=AZURE_SANDBOX_IDLE_SECONDS`（默认 `1800` 秒／30 分钟）、`mode=Memory`，并关闭自动删除。只影响更新代码后新建的资源，不修改已有 Sandbox；部署显式覆盖该秒数时仍遵循其配置。此前省略生命周期的实例实测为 300 秒，本轮不将历史成功当作新字段组合已在 Azure 验证；真实新建后须通过 GET 核对策略，并另验暂停及恢复行为。若 Azure 拒绝创建，不自动去掉 lifecycle 退回 5 分钟或重复创建；沿用现有失败／未知结果对账。

数据平面客户端目前只支持 `AZURE_SANDBOX_API_VERSION=2026-09-01-preview`，其他版本会在发出请求前被拒绝；不同版本的 REST 方法可能不同，不能直接套用旧版 SDK 的方法。参见 [Azure 数据平面规范](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/containerappssandbox.json)。

本机 PoC 的 `.env` 和自签名证书不是生产密钥管理方案。一次登录会使同一用户此前的其他会话失效；退出登录也会撤销该用户的全部现有会话。

反向代理对登录、Copilot 授权及激活接口做基础 IP 限流，访问日志不记录 URL 查询参数。OAuth 回调的代理错误日志被关闭以避免泄露授权码，失败仍会以 HTTP 状态码和不含查询参数的访问日志呈现；生产部署需要单独评审限流和日志策略。

<a id="aca-existing-release"></a>

## 已有 ACA 测试环境增量发布

启用后，从受保护 `main` 上通过 CI 的提交发布正式、不可变的 `vMAJOR.MINOR.PATCH` GitHub Release。只有正式 `published` 事件才进入发布审批。审批人不是发起人；批准后才由 Actions 构建和推送、按需迁移现有 MySQL，然后协调更新并核验 API、worker、keepalive、web 四个独立 App。`main` 合并只跑 CI，推 Tag、草稿、预发布及编辑说明不部署。发布的实际结果以 Actions 摘要和 Azure 读回为准，不以 Release 本身为准。

发布逻辑与 Release／候选 commit 之间的约定、发布前的只读预演，以及更新受信发布逻辑的标准流程（合入发布逻辑 → 改 Entra 联合凭据 → 改 GitHub Secret → 提 PR 改入口 SHA → PR 审核合入且 main CI 成功后只读预演 → 发 Release），见 [ACA 发布约定与标准操作手册](docs/development/aca-release-runbook.md)。App 团队只需 GitHub 权限即可判断是否需要发布并创建 Release；只读预演脚本 `scripts/azure/aca_release_rehearsal.py` 需要 Azure 只读权限，仅供 Infra 团队使用。

Release 说明模板（功能和修复没有变化时可写 `None`；schema 字段填写实际已审阅的 revision）：

```text
## Features
- 用户可见的功能变化
## Fixes
- 修复内容
## Migration and downtime
Mode: maintenance
Schema: 0008_conditional_keepalive -> 0009_keepalive_rules
Window: 2026-12-10T03:00:00Z to 2026-12-10T04:00:00Z
- 维护影响和适用前置条件，包括条件保活暂时停止。
```

schema 相同且新旧应用可短时共存时用 `Mode: rolling`，不关门、不停写、不执行 DDL；无法证明共存时先调整候选。有迁移用 `maintenance`，提前安排窗口并尽可能通知使用者。维护或重跑时，在 GitHub Environment 的 **Approve** 评论中填写 Actions 摘要提示的 `approve <run_id>/<attempt>`；Issue 评论不能代替。维护时先拒绝新的业务工作，等在途结束并封门，再确认所有 App 已停止、旧副本归零及旁路写入已隔离后迁移。验证实际 schema 和四 App 新版本后才开门；未知结果先对账。不额外备份，也不对 Sandbox 执行生命周期操作。

### 当前三 App 旧环境：首次也由 Actions 发布

[受信工作流](.github/workflows/aca-bootstrap-trusted.yml)仅处理 `v0.1.3` 的一次性恢复，从 `0004_pat_credential` 升至 `0009_keepalive_rules`；不是手动运行新环境首发脚本。已发布的 `v0.1.3` 在 `inspect` 读取回执时失败，固定在旧工作流 SHA；重跑旧运行不会加载修复。恢复只允许准确核对该旧检查点，不重置、覆盖或重放。用户已明确允许首次直接停止旧 API/worker，即使中断正在执行的操作；停止后数据库仍有未完成/未知工作时，先对账、不迁移。日常发布仍按上文排空协议执行。

### `v0.1.3` inspect 一次性接管（r15 已批准）

这是一条只适用于原 `v0.1.3`、run `49961704500`、attempt `1`、原 `inspect` 检查点的恢复路径，不是通用重跑功能。开发实现和独立验证完成前，不得启用或发布。旧 Tag、运行、artifact、原 `bootstrap-checkpoint` 保持原样；新流程使用单独的 `bootstrap-recovery-checkpoint`。完整范围与批准见[设计 r15](docs/design/design-aca-cloud-deployment.md#r15-simplified-inspect-recovery)。

1. 独立验证完成后，经授权的受保护 PR 合入实现，取得实际受信工作流 SHA `B`。管理员核对 `aca-test-bootstrap` 的具名独立 reviewer、防自批、禁止绕过及 `Tag: v*` 规则，配置下方日常发布参考表中的同名 Variable 和 12 个 Environment Secret，另配 `ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID`（专用 keepalive 托管身份的完整 ARM ID）。`ACA_RELEASE_OIDC_SUBJECT` 和 Azure 联合凭据必须精确绑定该 Environment、Release 事件和 `B`；不要使用仓库/组织 Secret 回退或宽泛备用信任。核验受限日志访问和现有 Job 安全模板，不能扩大权限以求通过。仅应用版本或窗口变化不需要重绑，受信工作流逻辑变化才需要更新。
2. 经另一个受保护 PR 将唯一 caller 固定到 `B` 并映射工作区 Secret，取得候选 `C`，核验 `C` 的 main push CI。选择未占用且高于 `v0.1.3` 的正式版本，例如 `v0.1.4`；Release 说明的 `Migration and downtime` 必须包含以下四行及停机影响，并包含完整的 `Features`、`Fixes`：

   ```text
   Recovery: v0.1.3
   Mode: maintenance
   Schema: 0004_pat_credential -> 0009_keepalive_rules
   Window: <获准的UTC起点> to <获准的UTC截止>
   ```

   UTC 时间格式为 `YYYY-MM-DDTHH:MM:SSZ`。正式 Release 的说明仍可编辑；本流程绑定发布事件中的原始说明，修改说明不会重新授权或触发部署。
3. 窗口开启后，独立 reviewer 在 `aca-test-bootstrap` **批准一次**，评论填 `approve <run_id>/<attempt>`。审批前确认并持续维持唯一获准写入路径，核查旧操作终态和全部旁路写入者；Azure tag 不是原子锁。审批后入口须至少剩 135 分钟，首次写恢复检查点前仍须至少剩 85 分钟，均不含排队。无足够时间即停止。
4. Actions 只读核验原 run、原清单、四 App 停止及零副本、keepalive 外壳、原 preflight、源码归档及原镜像 digest。在完整 Job 执行列表中准确匹配原预检；仅放行原预检前启动且现为终态的旧记录。Azure 提供结束时间时，必须验证该记录已在原预检前结束；未返回结束时间时，放行不代表已证明其结束时间。列表不完整、原预检缺失/重复或出现其他未知执行时停止。保存本次恢复 artifact 并重验；首次写入是恢复 `inspect`。执行新的 MySQL preflight，要求精确唯一回执及原、新两条成功预检；启动 preflight 和封门 Job 前分别复核历史，才封门、迁移并按 API → worker → keepalive → web 更新。仍有运行中工作或结果未知时停止；不能用预检快照代替旁路隔离。
5. 校验目标 schema、四 App digest/revision、首页/API 健康和门禁，再读回恢复 `verified` 与新版本水位。原失败 Release 仍是失败。成功后另经授权切换日常工作流并撤销恢复专属信任；日常条件保活开启仍需单独验证和授权。

### `v0.1.7/update-api` 一次性现场续接（r16 已批准）

本续接只针对失败的 `v0.1.7` run `50244236678/1`、原候选 `213b5986b6fa598911130dfea4b29b642e903db8`、恢复 artifact `17204141839` 和已到达 `update-api` 的检查点。不得 Re-run `v0.1.7`、清理或覆盖原检查点、重复运行 `upgrade`、重建数据库、降级 schema 或启动旧版。此流程不增加备份步骤，沿用 Azure PaaS MySQL 的平台备份能力。

实现使用独立 `bootstrap-continuation-checkpoint`，固定绑定原恢复检查点、artifact 摘要、新候选、发布说明和当前 run。通过新的正式递增 Release 的唯一标记进入：

```text
Continuation: v0.1.7/50244236678/1
DBA verification: <非敏感、可复核的实际库核验记录>
External writer isolation: <非敏感、可复核的隔离记录>
Mode: maintenance
Schema: 0004_pat_credential -> 0009_keepalive_rules
Window: <获准的UTC起点> to <获准的UTC截止>
```

`DBA verification` 必须来自获准 DBA 的只读核验，确认目标 schema、gate 为 fenced 且 owner 精确为 `50244236678:213b5986b6fa598911130dfea4b29b642e903db8`、in-flight 为空、应用级 idle 检查通过，并核对实际迁移结构；`External writer isolation` 必须证明所有旁路写入者持续隔离。记录只含核验结论、时间与非敏感证据标识，不含业务行、凭据或连接串。Environment reviewer 必须独立审阅这些实际证据；填写非空说明字段不等于验证通过。

先经受保护变更合入新受信控制版本，再用另一受保护变更把唯一 caller 固定到该受信 SHA；新 `main` CI、归档与原 v0.1.3/v0.1.7 应用构件等价、原 OCI digest、正式 Release 及本次独立 Environment 审批均须重新核验。旧失败 Release 和旧审批不复用。当前本机实现尚未因代码落盘而自动激活；在上述信任、审批、窗口及 DBA/环境条件全部满足前，不启动任何 Azure Job 或 App。

本地续接实现的准备入口要求至少剩余 60 分钟，首次后续写入前要求至少剩余 25 分钟；其他恢复流程仍为 135/85 分钟。各步骤继续检查剩余窗口，较短预算可能导致续接中途停止并需要人工对账；上述本地修改须经受保护流程后才会生效。

入口先核验原 v0.1.7 Release、artifact、三个成功迁移 Job 的精确命令/镜像/回执、原检查点、完整执行历史和 API 已写入的 revision/config。随后只读验证已由获批 v0.1.9 run `50740006307/1` 创建的唯一 inspect execution `job-sandbox-first-migration-h21ig94`：必须匹配旧 correlation `50244236678-1-inspect`、旧候选 SHA、原 Job 模板及唯一 `schema_current/fenced` 回执；不再次启动 Job、不迁移。确认一致后才写入新的独立检查点。之后启动现有 API revision，再按 worker → keepalive → web 更新并启动。四 App 就绪后，最后以旧 owner 的固定 `50244236678-1-reopen` 核验 idle 并开门；只在确认全部成功后写入新 `verified` 与日常水位。仅对 HTTP GET 和精确 Log Analytics query POST 的网络级未知结果有限重试一次；Job start、App 更新、检查点及任何其他写入均不重试。网络级未知结果的错误码附带方法、端点类别（`arm`/`logs`/`github`/`web`/`other`）、异常类型和尝试次数，例如 `request_outcome_unknown:POST:logs:TimeoutError:attempts=2`，不含路径或资源 ID。校验不符或写入结果未知时停止并对账。

续接使用 Azure 返回的完整执行名（包含 Job 名，不能只用末尾短后缀）核对原迁移执行及日志回执，并逐条读取历史执行模板的命令和参数。本次仅允许绑定已核验的 `job-sandbox-first-migration-h21ig94` inspect execution；其他既有 inspect/reopen correlation、重复执行或不匹配均拒绝。旧执行模板、命令或参数无法完整读取时也会停止，必须人工对账，不能改用 Re-run。

读取 API revision 时，ARM 不返回 App 模板中四项完整字段（revision 后缀、两个扩缩容周期和临时存储）。续接只重建这四项已核实的投影差异，仍要求原 API 基线指纹、当前 App 模板及目标 revision 模板精确匹配；显式不一致和其他配置漂移均阻断。迁移 Job 执行读回会把未设置的临时存储报告为空字符串，核对原执行资源时仅忽略该空值，CPU、内存和任何非空存储值仍须与 Job 模板一致。

核对原 v0.1.7 GitHub Actions 运行时，两个 reusable-workflow job 名必须精确包含 caller 前缀 `aca-test /`；API 返回名称或任务数量不匹配即停止，不使用模糊匹配。

### `v0.1.10/verify` 一次性收尾（r16.2，待批准）

v0.1.10 run `51009766448/1` 已执行唯一 reopen（`job-sandbox-first-migration-rp1dmvj`，回执 `opened/gate=open`）并更新四个 App，但最终核验与 web 按需缩容到零副本发生竞态，停在 `verify` 检查点，未写成功水位。收尾通过新的正式递增 Release 的唯一标记进入，不重跑 v0.1.10：

```text
Closeout: v0.1.10/51009766448/1
```

收尾只读核对原 v0.1.3/v0.1.7/v0.1.10 运行与 Release、续接 artifact `17526901717`、完整迁移 Job 历史（含 `h21ig94` inspect 与 `rp1dmvj` reopen 及其回执）、检查点必须恰为 `verify` 且无 `release-checkpoint`，并轮询四个 App 就绪（允许 web 从零副本唤醒）及首页/API/数据库探测；不启动 Job、不改 App 或数据库。全部通过后仅写一次 web 标签：续接检查点 `verified` 与 v0.1.10 run 的 `closed` 水位，内容与原 run 本应写入的完全相同。任一状态不符、未知或窗口不足均停止，不改写检查点。续接最终核验同样改为有界轮询。

**改期和失败**：不使用 Actions 的 Re-run。前次运行已终止且通过 Actions 阶段记录、现场和审计证据证明未尝试写恢复检查点、未启动新 Job、未写 Azure/数据库时，保留原记录，确认新窗口后用同一 `C` 发布下一个未占用的正式 Tag 并重新审批；不改 `B` 或 Azure 信任。若写入已发出、存在恢复水位或结果无法排除，停止并对账，不删 tag、不盲重跑、不 `stamp`、不降级数据库或启动不兼容旧镜像。

ARM 可能对没有 Secret 的应用返回 `configuration.secrets: null`，也可能对无附加端口的 ingress 返回 `additionalPortMappings: null`；检查将其分别视为无 Secret、无附加端口，不放宽迁移 Job、keepalive Secret 或附加外网端口限制。若摘要显示 `阶段/异常类别`，按该阶段对账，不提交原始 Azure 响应、凭据或异常详情。

`migration_log_workspace_access_denied` 表示配置的工作区拒绝了读取回执，不等于迁移 Job 没有执行；先检查目标工作区和已有条件化角色，再对账实际 Job、检查点与库结构。查询成功但回执尚未入库时，流程仍有界等待；重复回执或归属不符会阻断。

### 日常发布配置参考（已有四 App 基线，需要独立授权）

以下保留通用四 App 基线接入说明；**本次旧环境使用上节 Actions 首次流程，不执行这里的手工建门禁或零版本初始化步骤**。首次 Actions 已写真实 `closed` 水位后，不得用下面的零水位覆盖。

1. 先合入并审阅 [CI](.github/workflows/aca-release-ci.yml)和[受信发布工作流](.github/workflows/aca-release-trusted.yml)，保护 `main`、工作流及发布控制脚本，启用不可变 Release 和发布 Tag 保护。组织管理员确认 `aca-test` Environment 的 ID，配置独立具名 Required reviewers、禁止自批和管理员绕过，且只有 `Tag: v*` 策略。确认 rerun 会再次遇到 Environment 审批；不能证明本次审批时不登录 Azure。
2. 受信工作流 SHA 固定后，仅获准管理员为现有测试目标准备专用 Azure 联合身份。OIDC subject 的 `include_claim_keys` 按 `repo`、`context`、`event_name`、`job_workflow_ref` 顺序配置，准确绑定实际仓库 subject（转移后可能含不可变 ID）、`aca-test`、`release` 和受信工作流的完整 SHA；issuer 为 `https://token.actions.githubusercontent.com`、audience 为 `api://AzureADTokenExchange`。不创建不带工作流约束的凭据，不配 Azure client secret。该主体仅有目标 ACR 读/写、四 App 读/更新/停启及 revision/replica 读取、web 单资源标签写、指定 Job 的读/启动/执行读取权限。不授予 Sandbox 数据面、角色变更、秘密读取或资源组 Contributor。
3. 依照[设计 r12](docs/design/design-aca-cloud-deployment.md)核对四 App、网络、ACR、MySQL 和专用 Manual Job。在独立获准且已证实旧工作排空、全部写入者停止的准备窗口，由管理员对目标测试库一次性执行审阅过的[门禁建表 SQL](infra/aca-release-gate.sql)，校验两个 InnoDB 表及初始单例；不要把缺表当 `open`，不要重跑中断的脚本来覆盖状态。API、worker、keepalive 使用兼容当前 schema 的新构件，显式设置 `ACA_RELEASE_GATE_REQUIRED=true` 和一致的 `CONDITIONAL_KEEPALIVE_ENABLED`，并验证四 App 就绪；无证据时不启用。Job 只用独立迁移账号 Secret `migration-database-url` 及专用拉取身份，并行度、完成数均为 1、重试为 0、超时不超过 600 秒。验证 runner 到 ACR、ARM、web HTTPS 与 Job 到私网 MySQL 的连通性；Log Analytics 使用限定到目标 `ContainerAppConsoleLogs`、环境及 Job 的[表/行级 RBAC](https://learn.microsoft.com/en-us/azure/azure-monitor/logs/granular-rbac-log-analytics)，不以 KQL 过滤代替权限。
4. 在仓库 **Settings → Environments → `aca-test`** 下配置 1 个 Environment **Variable** 和 12 个 Environment **Secrets**。每项填原值，不添加 JSON、引号或换行。`ACA_RELEASE_TARGET` 旧 JSON 不再使用；不要填 `.env`、数据库密码、Azure client secret 或运行时密钥。

   | Environment 键 | 类型 | 填写内容 |
   | --- | --- | --- |
   | `ACA_RELEASE_GITHUB_ENVIRONMENT_ID` | Variable | GitHub `aca-test` 的数字 ID，不是 Azure ID。 |
   | `ACA_RELEASE_AZURE_CLIENT_ID` | Secret | 发布专用 Entra 应用的 Application/Client ID，不是对象 ID 或应用运行身份。 |
   | `ACA_RELEASE_AZURE_TENANT_ID` | Secret | 该 Entra 身份所属 Directory/Tenant ID。 |
   | `ACA_RELEASE_OIDC_SUBJECT` | Secret | Azure 联合凭据的精确 Subject，绑定本仓库、`environment:aca-test`、Release 事件和受信工作流完整 SHA；不能填 OIDC token 或 client secret。 |
   | `ACA_RELEASE_ACA_ENVIRONMENT_ID` | Secret | 现有 ACA Environment 的完整 `Microsoft.App/managedEnvironments` ARM ID。 |
   | `ACA_RELEASE_REGISTRY_ID` | Secret | 现有 ACR 的完整 `Microsoft.ContainerRegistry/registries` ARM ID，不是 `*.azurecr.io` 地址。 |
   | `ACA_RELEASE_MIGRATION_JOB_ID` | Secret | 现有专用迁移 Job 的完整 `Microsoft.App/jobs` ARM ID。 |
   | `ACA_RELEASE_LOG_WORKSPACE_ID` | Secret | 接收该 ACA Environment 日志的 Log Analytics **Workspace ID**（`customerId`，GUID），不是工作区 ARM 资源 ID 或共享密钥。 |
   | `ACA_RELEASE_API_ID` | Secret | API App 的完整 `Microsoft.App/containerApps` ARM ID。 |
   | `ACA_RELEASE_WORKER_ID` | Secret | worker App 的完整 `Microsoft.App/containerApps` ARM ID。 |
   | `ACA_RELEASE_KEEPALIVE_ID` | Secret | 独立 keepalive App 的完整 `Microsoft.App/containerApps` ARM ID，不是 worker ID。 |
   | `ACA_RELEASE_WEB_ID` | Secret | web App 的完整 `Microsoft.App/containerApps` ARM ID。 |
   | `ACA_RELEASE_MYSQL_HOST` | Secret | 已批准的 `*.mysql.database.azure.com` 主机名，不含用户名、密码或连接串。 |

   受信发布工作流只在 `aca-test` 的 `prepare` 和 `deploy` 使用环境配置；无 Environment 的候选 job 只检查模板逐名引用的同名 Secret 均为空，防止回退读取仓库或组织级项目。配置缺失或格式错误会停止并报告键名，不回显值，不兼容回退旧 JSON。更新配置前须确认没有待审批、进行中或待对账的发布。旧 JSON 若曾配置，应先停用发布、完成对账、删除旧 Secret，再切换受信 SHA 与对应 OIDC 信任；不要边审批/执行边逐项改值。正常发布不需要重填配置。

   未来测试和生产可在各自 Environment 中配置同一个 ACR 资源 ID，但只能共用 ACR **实例**，不能共用可写镜像仓库。生产必须使用独立仓库和身份；共享前由 Azure 管理员以仓库条件的 ABAC 权限验证测试身份不能写生产仓库。无法验证仓库级隔离时，使用独立 ACR。本期不启用生产入口、权限或部署。

   无旧发布状态时，由获准管理员对现有 web App 的 Azure tag `release-checkpoint` 使用 **Merge** 初始化 `2|closed|-|0|<已核对的main基线SHA>|0|0|0`。有 v1 状态时先按设计对账并保留原水位，不直接覆盖或视为 v2 已验证。审批后 Actions 从 Azure 读回四 App 的实际 digest 和健康基线，启动 Job 或更改应用前复核，无需手填 digest 或配置指纹。
5. 在单独获准的变更中，将[触发模板](.github/workflows/aca-release.yml.example)保存为 `.github/workflows/aca-release.yml`，替换 `REPLACE_WITH_REVIEWED_FULL_SHA` 为步骤 1 已合入且与 Azure 信任一致的 SHA，再由受保护 `main` 产生新的正式 Release。初次合入时无法引用自身尚不存在的 SHA，因此本仓库保留不活动的模板，**默认未启用实际部署**。变更受信发布逻辑时，重新审阅、切换到新 SHA 并撤销旧 Azure 信任；不把 Tag 或 `main` 引用当作信任锚点。

### 失败后恢复

同环境串行且不取消在途发布；发现过期版本、迁移失败或 Azure 状态未知会阻断。根据 Actions 显示的 run/attempt 和步骤，在 Azure 核对实际 Job 终态、MySQL 门闩与在途记录、schema（不能仅凭 Alembic 版本排除部分 DDL）和四 App 的镜像/revision 与健康。不要清除检查点、过期租约或不明记录来强行放行，也不要直接重放操作。

- 同候选可续跑时，管理员另获授权后仅将检查点阶段改为 `retryable`，保留已核对的版本、SHA、原 run/attempt 和已绑定的镜像清单哈希。在原 Release run 使用 **Re-run all jobs** 并重新审批；恢复使用原清单镜像，已完成的 schema 不再迁移。镜像清单保留 90 天，缺失或哈希不符时不重建冒充恢复。
- 已标记 `verified` 的同一候选重新审批后，只执行复验：使用候选镜像运行 `inspect` Job，只读确认实际 schema、必要表结构和门闩已打开，再检查四 App。任一证据缺失或不符均不报告成功；不重新迁移、开门、更新应用或改写检查点。
- 清单尚未绑定、无法安全续跑或决定结束候选时，先禁用发布写入、确认 Job/ARM 操作终态、排查部分 DDL，并恢复到与实际 schema 兼容、四 App 均就绪且门闩已核验打开的基线。获准管理员留存证据后才标 `closed`，保留版本水位、Release ID、SHA 和 run/attempt，移除本次清单哈希。下一次仅能发布更高的合规版本，Actions 从 Azure 重读基线；`verified` 仍以检查点中的 digest 为基准，不能自动采纳现场变更。
- App 回滚须先确认旧镜像兼容实际 schema，再独立批准。此流程不自动降级数据库、恢复 PaaS 备份或修复外部业务操作。发布替换不代表业务验收通过；云端需独立验证。

<a id="aca-new-environment"></a>

## 新 Azure 环境首次部署

使用 [统一入口](scripts/azure/First-AcaEnvironment.ps1) 在 Windows PowerShell 5.1 或 PowerShell 7 中逐阶段执行。`Plan` 和 `Verify` 只读；其余阶段需要对应环境的写入或 Job 执行授权。**不要把这套首发流程用于已有环境升级。**

先准备已登录的 Azure CLI、可用的 Bicep 和 `containerapp` 扩展，以及获准的公有 Azure 订阅、区域和预算。执行人需要相应的资源部署、ACR 构建、角色分配及 Job 启动权限；不启用 ACR 管理员账户。准备此环境专用的测试 Sandbox Group、获准镜像和 GitHub OAuth App；脚本不会创建或接管它们。从仓库根目录执行：

```powershell
Copy-Item .\infra\aca-new-target.example.json .\.azure\new-environment.target.json
Copy-Item .\infra\aca-first.settings.example.json .\.azure\new-environment.settings.json

# 先编辑 target JSON：订阅 UUID、Azure 区域、3–12 位小写字母/数字前缀（字母开头）。
$target = '.\.azure\new-environment.target.json'
$settings = '.\.azure\new-environment.settings.json'
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase Plan
```

不要用同一订阅和区域下已占用的前缀。脚本根据订阅、区域和前缀派生资源名称；每次执行都显式限定订阅，不修改 `az` 默认上下文。保持同一份目标 JSON，迁移候选创建后也保持同一份应用源码，直到 `Verify` 通过。

| 阶段 | 执行结果与放行条件 |
|---|---|
| `Plan` | 核对订阅、区域、资源提供程序、ACR 名称和 MySQL 规格；目标组已存在时仅列出资源。不能据此认定配额、策略、权限或域名已可用。 |
| `Infra` | 新建专用资源组，再由 Bicep 创建 VNet、ACR、日志工作区、ACA 环境和私网 MySQL；不创建 Key Vault、Job 或应用。先核对 ARM what-if，预期只有新建资源。完成后输出 OAuth 回调地址。若组织策略要求额外网络配置（例如 NSG），先由平台管理员评审，不要套用原 PoC 的特例。 |
| `PrepareBootstrap` | 构建并固定账号初始化镜像，创建 `job-mysql-bootstrap` 和独立身份，**不启动**。核对 what-if 和下表的三个安全提示。 |
| `Bootstrap` | 人工核对该 Job 的 Secrets 后加 `-ConfirmSecretsReady`；只执行一次账号初始化，不建业务表。 |
| `PrepareMigration` | 确认账号初始化成功后，构建后端和 Web 镜像并固定 digest，创建身份和 `job-sandbox-first-migration`；**不启动**。 |
| `Migrate` | 核对迁移 Job 自己的 Secret 后加 `-ConfirmSecretsReady`；空库建表并验证预期版本与表。 |
| `Deploy` | 先完成下述 OAuth 和 Group 准备，再传 `-SettingsFile $settings`。what-if 预期仅新建 API、worker、Web；使用已迁移候选，不重新构建或建表。 |
| `Verify` | 对同一首发候选只读核对 digest、活动健康 revision、Web 流量，以及 HTTPS 首页、`/healthz`、`/api/health` 和数据库状态。OAuth 登录和业务流程另行人工验收。 |

上一步明确成功后再执行下一条，**不要整段粘贴执行**：

```powershell
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase Infra
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase PrepareBootstrap
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase Bootstrap -ConfirmSecretsReady
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase PrepareMigration
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase Migrate -ConfirmSecretsReady
# 配置云端 OAuth 与 Sandbox Group 授权后：
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase Deploy -SettingsFile $settings
.\scripts\azure\First-AcaEnvironment.ps1 -TargetFile $target -Phase Verify
```

**OAuth 与 Group：** 用 `Infra` 打印的 HTTPS 网站地址和 `/api/auth/callback` 配置本环境专用的 GitHub OAuth App。填写 settings JSON 中的 OAuth Client ID、管理员 GitHub 登录名、目标测试 Sandbox Group 和镜像配置。`PrepareMigration` 创建身份后，由授权人员只在该 Group 上向 `id-sandbox-api`、`id-sandbox-worker` 授予 `Container Apps SandboxGroup Data Owner`；不要授给迁移或 Web 身份，也不要扩大到资源组或订阅。settings JSON 中的 Group 可以在单独的订阅；它不是首发资源组。

**密码与连接字符串：** `.env` 只用于本机，从不读取或上传。两份 JSON 都只放非秘密设置。仅在 Azure CLI **securestring 提示**中输入秘密；what-if 后若重复询问，填同一个值。URL 形如 `mysql+pymysql://<账号>:<密码>@<Infra 打印的 MySQL 主机>:3306/sandbox`，不要添加 TLS 查询参数；使用两个不同的长 URL 安全密码。数据库保持私网并强制 TLS。

| 阶段 | 安全提示及保存位置 |
|---|---|
| `Infra` | `administratorLoginPassword`：`sandboxadmin` 的新密码，由 MySQL 接收。 |
| `PrepareBootstrap` | `mysqlAdminPassword`（同上）、`appDatabaseUrl`（`sandbox_app`）、`migrationDatabaseUrl`（`sandbox_migrator`）：`job-mysql-bootstrap` 的三个原生 Secrets。 |
| `PrepareMigration` | `migrationDatabaseUrl`（同一个 `sandbox_migrator` URL）：**迁移 Job 自己的** `migration-database-url`，不是初始化 Job 里的同名 Secret。 |
| `Deploy` | `appDatabaseUrl`（同一个 `sandbox_app` URL，API 与 worker 各持有一份）；`appSecret`、`jwtSecret`（两个不同且至少 32 字符的新值）、`githubClientSecret`（本环境 OAuth App，后三项仅 API）。 |

**失败处理：** 若 ARM 预览出现非预期修改或删除，拒绝继续。`Infra` 在 what-if 之前已经创建资源组；拒绝或失败都可能留下部分状态。各准备阶段可能留下 ACR 镜像或身份；不要自动重跑、覆盖或清理。Job 一旦启动，即使脚本超时也先核对实际执行，不再次启动。若 ARM 首发已成功但公网检查失败，排查后只运行 `Verify`；已有应用时 `Deploy` 会拒绝覆盖。

本章不含 GitHub Actions、增量部署或回滚。真实订阅内首发仍需由获授权操作者验证。

<a id="aca-prerequisites"></a>

## 原 PoC：Azure 云端部署准备记录

本章及后续 ACA-1 至 ACA-5 记录原 PoC 的固定目标和人工恢复步骤，不适用于新环境。
原 PoC 已上线，不要重跑下列创建与初始化命令。新环境使用[统一入口](#aca-new-environment)。

### ACA 数据库 TLS 配置

云端 API、worker 和 Alembic 共享数据库 TLS 连接策略。使用
`mysql+pymysql://...`，并在三个进程中设置 `DATABASE_TLS_REQUIRED=true`；
使用系统 CA、验证证书及主机名，最低 TLS 1.2。如需要指定受信任的 CA
文件，设置 `DATABASE_TLS_CA_FILE` 为容器内可读路径。不要在连接 URL 中
添加 `ssl_*` 查询选项，也不要关闭服务器的 `require_secure_transport`。
CA 加载失败或配置不一致时明确启动失败。

TLS 模式的数据库连接/读取/写入超时分别为 5/10/10 秒；这是单次数据库
调用限制，不是 worker 阶段整体 deadline。未设置 TLS 开关时保留原本机
连接行为，不修改现有 Compose、数据库、运行镜像或服务。

详细实现和未完成项见 [云部署开发记录](docs/development/dev-aca-cloud-deployment.md)。
各阶段的真实验证证据以该记录为准；数据库 TLS/建表成功不代表网站、
安全升级控制协议或自动发布已验证。

### 第一批 ACA 基础资源（由人类执行）

[资源脚本](scripts/azure/New-AcaFoundation.ps1) 固定使用已确认的 Azure
订阅和 `southeastasia`，默认前缀 `sandbox`。先运行默认只读预检；
明确接受 ACR/日志/托管网络可能产生的费用后，才加 `-Create`：

```powershell
.\scripts\azure\New-AcaFoundation.ps1
.\scripts\azure\New-AcaFoundation.ps1 -Create
```

第一批只有独立资源组、ACR Basic、Log Analytics（30 天）、空 Key Vault、
全新 VNet/子网及 Consumption workload profile ACA Environment，创建模式
按需注册这些服务的 provider。不部署网站，不创建 MySQL、Sandbox Group、
应用身份或 RBAC，不写入秘密；MySQL 子网仅预留。日志通过 Azure Monitor
诊断设置路由到 Log Analytics，不读取或传递 workspace shared keys。
第一批曾创建空 Key Vault；2026-12-01 起按用户决定不再使用它，当前初始化
及后续应用秘密改用 ACA 原生 Secrets。不要重跑第一批脚本或删除已有 Vault。

不要并行运行或在失败后直接重跑。已有资源组/名称冲突或任何命令失败时脚本
停止，不覆盖现有资源、不自动删除部分创建的资源。若执行策略阻止脚本，
先按组织策略处理，不使用全局策略修改或 `ExecutionPolicy Bypass` 绕过。
预检通过不代表写权限、policy、配额或应用部署就绪；实际创建结果需另行核对。

### 第二批私网 MySQL（由人类执行）

第一批完成后，使用 [MySQL 资源脚本](scripts/azure/New-AcaMySql.ps1) 和
[Bicep 模板](infra/aca-mysql.bicep)，依次执行：

```powershell
.\scripts\azure\New-AcaMySql.ps1
.\scripts\azure\New-AcaMySql.ps1 -Create
```

规格为 MySQL 8.4/Burstable B1ms（1 vCore/2 GiB）、存储 20 GiB（服务最低值），
自动增长关闭、无 HA、本地备份保留 7 天；实际数据小于 5 GiB 不代表可配置
5 GiB 存储。Burstable 仅作低负载 PoC，CPU 积分耗尽会降速；磁盘满有风险，
容量增长需人工确认。数据库、存储、备份和私有 DNS 可能计费。

创建模式先委派本任务的空 MySQL 子网，再由 Azure CLI 安全提示输入至少
16 字符的管理员密码，并展示 Provider 级 ARM what-if，等待人类确认。
CLI 可能在确认 what-if 后再次提示输入密码；每次都输入同一完整密码，不留空。
密码输入不回显是正常现象。模板拒绝少于 16 字符的输入，不降低此要求。
密码只在私人终端输入并自行安全保存，不写参数文件、命令参数或聊天。
缺少 Bicep 时脚本停止，不安装或升级共享工具；按组织策略处理工具权限。

仅创建私有 DNS/本批 VNet 链接、私网 MySQL、空 `sandbox` 数据库和强制
secure transport，不开放公网、不创建应用业务/迁移账户、不运行 Alembic。
不要把管理员密码配置成应用 `DATABASE_URL`。本机通常无法直连私网数据库，
后续 SQL/账户/迁移/TLS 验证需从获准的 VNet 内执行。

已有目标资源或占用子网即停止，不覆盖未知配置。拒绝 what-if 或部署失败
可能保留已委派子网/部分资源；不要直接重跑或自动删除。成功信息仅证明管理面
配置回读，不代表 SQL 连通、TLS 握手、迁移或网站已验收。数据库业务账户/
迁移账户、ACA Secrets 和应用身份权限另行确认。

本任务已确认保留现有 `vnet-sandbox-sea-mysql-nsg-southeastasia`。子网带有
该 NSG 时必须显式使用选项；脚本逐次核验固定 ID、本任务标签、仅关联
MySQL 子网、Succeeded 且无自定义规则，不修改或删除 NSG。未知 NSG、
规则/关联变化或子网占用仍停止；选项不是通用绕过检查。

```powershell
.\scripts\azure\New-AcaMySql.ps1 -UseReviewedMysqlNsg
.\scripts\azure\New-AcaMySql.ps1 -UseReviewedMysqlNsg -Create
```

已存在正确 MySQL 委派时不重复更新子网；部署前再次核验委派和 NSG
关联未变。默认预检不创建任何资源，创建模式仍等待 ARM what-if 人类确认。

### 初始化 MySQL 账户（由人类执行）

服务器和空 `sandbox` 库已创建。初始化账户使用一次性 ACA Manual Job，从
现有 VNet 连接私网 MySQL；这一步只验证 TLS 并创建两个独立账户，不运行
Alembic、不部署或启动应用。公网保持关闭。

**不再使用 Key Vault，也不需要预先在任何 Vault 创建秘密。** 准备好下面
三项值并保存在自己的密码管理器中；执行 `-Prepare` 时在 Azure CLI 的隐藏
输入提示中填写，脚本会直接配置初始化 Job 的 ACA 原生 Secrets：

| CLI 安全提示参数 | ACA Secret 名称 | 输入的值 |
| --- | --- | --- |
| `mysqlAdminPassword` | `mysql-bootstrap-admin` | 创建 MySQL 时已有的管理员密码 |
| `appDatabaseUrl` | `mysql-app-database-url` | `mysql+pymysql://sandbox_app:<URL-safe-random-password>@mysql-sandbox-286c0155.mysql.database.azure.com:3306/sandbox` |
| `migrationDatabaseUrl` | `mysql-migration-database-url` | `mysql+pymysql://sandbox_migrator:<different-URL-safe-random-password>@mysql-sandbox-286c0155.mysql.database.azure.com:3306/sandbox` |

应用与迁移使用不同的长随机密码；为避免 URL 转义错误，可使用十六进制随机
值，例如在私人终端分别运行两次 `python -c "import secrets; print(secrets.token_hex(32))"`。
替换占位符时去掉 `< >`；两个账号尚未建立，由初始化 Job 使用这些密码创建。
两个连接串指向同一个 `sandbox` 库，迁移账号用于建表/改表，不是第二个数据库。
管理员密码须为原有值，不能随机替换。不要把秘密放进命令参数、文件、聊天或日志；
不要开启 Azure CLI debug 或终端录制。

先确保 MySQL 为 `Ready`（如果已停止，由获授权操作者启动后等待就绪）。
首次准备且初始化 Job/身份尚不存在时，在仓库根目录运行：

```powershell
.\scripts\azure\Initialize-AcaMySql.ps1
.\scripts\azure\Initialize-AcaMySql.ps1 -Prepare
```

`-Prepare` 先编译 [Job 模板](infra/aca-mysql-bootstrap.bicep)，在专用构建上下文
构建并推送隔离镜像，为一次性 Job 创建身份，仅授予该 ACR 的 `AcrPull`。
然后 CLI 请求上述三个 secureString 参数，显示仅资源 ID 的 what-if；应只有
`job-mysql-bootstrap` 新建。接受后创建 Manual Job，**不会启动**。
CLI 可能在 what-if 确认后再次请求秘密，每次输入同一完整值。拒绝或失败会保留
已构建镜像/身份/角色，不自动回退或重跑。操作者需有本批 ACR build、身份、
定范围 RBAC 和 ARM/Job 创建权限；不再要求 Key Vault 权限。

若确认部署后出现 `trigger:properties.configuration.triggerType was unexpected at this time.`，
这是旧脚本的 Windows `az.cmd` 查询兼容性问题，不代表部署失败。更新后的脚本
已避免该查询中的括号。**不要重跑 `-Prepare` 或重新填写秘密**；先无参数运行
`.\scripts\azure\Initialize-AcaMySql.ps1`。发现已有 Job 时，此模式只读核验
配置、镜像 digest、ACR 拉取权限和无执行历史，不创建资源、不启动 Job。
检查通过后才进入下面的单次运行；已有执行记录或配置不符时停止并核查。

准备完成后，脚本核验 Job 的原生秘密名称、`secretRef`、固定 digest 及执行限制，
不调用 `listSecrets`，不读回秘密值。确认填写正确且配置符合预期，再单次运行：

```powershell
.\scripts\azure\Initialize-AcaMySql.ps1 -Run -ConfirmSecretsReady
```

`-Prepare` 拒绝已有身份、Job 或镜像仓库；`-Run` 拒绝已有执行记录。
执行失败、超时或结果未知时
保留现场，**不要重跑**。成功只表示私网 DNS/TLS/账户连通验证通过；此脚本
不修改 schema。应用账户只有 `sandbox` 库 DML 权限；迁移账户的 DDL/DML
权限也限定在该库。现有 `alembic head` 尚未包含待实现的 worker 升级控制协议；
后文已获批准的首次部署可以迁移当前业务表，但不能据此宣称安全升级协议已完成。

**仅针对已核对的密码重复校验失败：** 若唯一执行的容器日志明确显示
`The application and migration credentials must be distinct.`，且执行的仍是
本仓库审核过的初始化镜像，此检查在连接数据库之前进行，没有执行账号 SQL。
由持有秘密的操作者在 `job-mysql-bootstrap` 的 Secrets 中修改
`mysql-migration-database-url`：只将 `sandbox_migrator` 的密码替换为另一个
独立生成并私下保存的 URL-safe 随机密码，保留用户名、主机、端口和库名。
保存后在同一个 Job 中手动启动**一次**，观察新执行；不要重跑 Prepare、
删除旧执行记录或反复调用 Run。此恢复仅适用于上述已确认的连接前失败；
其他错误、SQL 阶段失败或结果未知仍须先核查，不能据此重跑。

ACA Secrets 只属于所在的 App/Job，**不会在它们之间自动共享**。后续 API、
worker 各自配置相同的应用连接串，Alembic Job 单独配置迁移连接串，并用
`secretRef` 注入 `DATABASE_URL`；迁移 Job 不接收管理员密码。当前初始化
Job 使用 `MIGRATION_DATABASE_URL` 仅用于创建迁移账号，不代表 Alembic 已执行。

成功并复核证据后，由获授权操作者删除一次性初始化 Job，连同其原生秘密一起
移除；不要删除或丢失密码管理器中的两个长期账号连接串。脚本不自动执行清理。
初始化身份只用于镜像拉取，无 Key Vault 角色。已有 Vault 不再访问或修改。
ACA 的 `listSecrets` 权限可读出秘密，Job 启动权限也可能通过模板覆写使用秘密，
因此仍须限制管理和启动权限；参见 [ACA 秘密管理](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets)。

<a id="aca-first-deployment"></a>

## Azure Container Apps 首次部署

账号初始化成功后使用 [首次部署脚本](scripts/azure/Deploy-AcaFirst.ps1)。
用户已批准本轮先部署完整测试系统；后续安全升级、维护/drain 和 Actions 双审批
另行完成。**本脚本只允许首次创建，目标应用已存在就拒绝更新**。失败/超时
保留现场，不重跑 Prepare/Migrate、删除历史或用门户反复启动迁移。

本章步骤统一以 **ACA-1 至 ACA-5** 标识，不与本机启动的编号混用：

| 步骤 | 操作 | 完成标志 |
| --- | --- | --- |
| [ACA-1：准备镜像与建表 Job](#aca-step-1) | `-Prepare` | 两个镜像和迁移 Job 已创建，尚未执行 SQL |
| [ACA-2：创建业务表](#aca-step-2) | `-Migrate -ConfirmSecretsReady` | 输出 `First migration succeeded`，版本与表集合已验证 |
| [ACA-3：配置网站](#aca-step-3) | 填写非秘密 JSON，创建独立云端 OAuth App | 占位符已替换，OAuth Client ID 已填，Client Secret 已私存 |
| [ACA-4：授权测试 Sandbox Group](#aca-step-4) | 给 API/worker 身份授予精确 Group 权限 | 两个身份均有该测试 Group 的指定数据面角色 |
| [ACA-5：部署并验证网站](#aca-step-5) | `-Deploy -SettingsFile ...` | 四应用就绪，公网 HTTPS 首页与 API/数据库健康检查通过 |

**若你已看到建表成功输出，现在从 [ACA-3](#aca-step-3) 开始。**
先完成 **ACA-3 的普通配置/OAuth** 和 **ACA-4 的 Group 授权**，
再执行 **ACA-5 的部署命令**；ACA-5 本身就是部署，不是部署前置步骤。
不要再次运行 ACA-1、ACA-2 或账号初始化。

以下命令均在项目根目录执行。本批候选由 Windows PowerShell 5 构建，
请沿用原 Windows PowerShell 终端（`powershell.exe`），不要切换到 `pwsh`。
现有源码清单排序在两 shell 间有差异，换 shell 会被源码哈希门禁拒绝；
不要绕过或改写候选哈希。

<a id="aca-configuration"></a>

### 配置存放位置：本机 `.env` 不上传

`.env` 只供本机 Compose 使用。首发构建从允许列表复制源码到隔离临时目录，
不包含 `.env`/副本、Git、测试和证据；不会读取其中的值。云端普通参数来自
[独立 JSON 模板](infra/aca-first.settings.example.json)，秘密在 CLI 安全提示中
输入，模板将它们写到对应 App/Job 的 **ACA Secrets**，再用 `secretRef` 注入
容器。不是上传 `.env`，也不是自动复制初始化 Job 的秘密。

| 配置 | 云端使用者及位置 |
| --- | --- |
| `DATABASE_URL`（`sandbox_migrator`） | `job-sandbox-first-migration` 的 `migration-database-url` Secret；仅建表 Job 使用 |
| `DATABASE_URL`（`sandbox_app`） | API 与 worker 各自的 `app-database-url` Secret；部署时只输入一次，由模板分别配置 |
| `APP_SECRET`、`JWT_SECRET` | 仅 API 的 `app-secret`、`jwt-secret` Secrets；云端各生成独立的 32+ 字符随机值，不复用本机值 |
| `GITHUB_CLIENT_SECRET` | 仅 API 的 `github-client-secret` Secret；必须属于独立的云端 OAuth App |
| `GITHUB_CLIENT_ID`、`ADMIN_GITHUB_LOGINS` | JSON 的 `githubClientId`、`adminGithubLogins`；作为 API 普通环境变量 |
| 目标 Group 的订阅/资源组/组名/区域 | JSON 的 `sandboxSubscriptionId`、`sandboxResourceGroup`、`sandboxGroup`、`sandboxRegion`；注入 API/worker |
| 标准 Sandbox 的镜像、公共标记、CPU/内存、空闲时间 | JSON 对应 `sandboxDiskImage`、`sandboxDiskImagePublic`、`sandboxCpu`、`sandboxMemory`、`sandboxIdleSeconds`；注入 worker，CPU/内存必须同时设置或同时为空 |
| `PUBLIC_BASE_URL`、`COOKIE_SECURE` | 模板自动配置为 web 的 ACA HTTPS origin、`true`；不是本机 `127.0.0.1` |
| `AZURE_AUTH_MODE`、`AZURE_MANAGED_IDENTITY_CLIENT_ID` | 自动配置为 `managed_identity` 和该应用自己的身份；不使用本机 `AZURE_CLIENT_SECRET`/服务主体 |
| `DATABASE_TLS_REQUIRED` | API、worker、迁移 Job 固定为 `true`，系统 CA/主机名校验开启 |
| `APPROVAL_ONLY`、`PAT_ACTIVATION_AVAILABLE` | API 固定 `false`、`true`；保留现有 PAT 功能，Device Flow 不启用、不配置 `DEVICE_CODE_KEY` |
| MySQL root/admin 密码、本机 MYSQL_*、WEB_*、TLS 证书路径 | **不配置到云端应用**；网站证书由 ACA 管理，应用不使用数据库管理员 |

门户中可在**各应用/Job 的 Secrets** 查看秘密名称，在 **Containers → 环境变量**
查看普通值或 Secret 引用。`-Prepare` 成功后配置迁移 Job，`-Deploy` 成功后配置
四应用；仅生成脚本和模板不代表实际配置已写入 Azure。对应步骤成功执行后，
无须手动逐个重复录入。Secrets
不跨 App/Job 共享，也不随 revision 回退；修改连接串并不会修改 MySQL 账户密码。
网站上线后的配置/密码轮换属于受控更新，不要绕过当前首发脚本的拒绝更新保护。

<a id="aca-step-1"></a>

### ACA-1：准备镜像与建表 Job（不执行 SQL）

先运行默认只读模式，它会给出固定网站地址和 OAuth 回调地址：

```powershell
.\scripts\azure\Deploy-AcaFirst.ps1
.\scripts\azure\Deploy-AcaFirst.ps1 -Prepare
```

`-Prepare` 构建并固定 backend/web 两个 Linux/amd64 镜像，创建四个独立拉取身份，
仅授予本任务 ACR 的 AcrPull，再经 ResourceIdOnly what-if 创建手动迁移 Job。
提示 `migrationDatabaseUrl` 时输入自己保存的**最新** `sandbox_migrator` 连接串
（不是最初密码重复的旧值，不是 app/admin 连接串）。不要发给助手。
CLI 可能再次安全提示，每次输入同一完整值。当前只应新建一个迁移 Job，不启动应用。

<a id="aca-step-2"></a>

### ACA-2：创建业务表

```powershell
.\scripts\azure\Deploy-AcaFirst.ps1 -Migrate -ConfirmSecretsReady
```

迁移镜像先检查目标/账号/TLS、固定 revision 及空库（无表和视图），再执行
`0001_initial` 至 `0009_keepalive_rules`，验证当前版本和完整表集合。创建
`users`、`sandbox_requests`、`sandbox_resources`、`audit_events` 及
`alembic_version`。仅成功才继续；失败/未知不重试、不部署应用、不执行 downgrade。
该命令不是此前已成功的账号初始化 Job，**不要重新启动 `job-mysql-bootstrap`**。

成功后进入 [ACA-3](#aca-step-3)，不要再次迁移。失败则停止；
只有已核实的连接串解析错误才参考 [迁移连接串故障排查](#aca-invalid-url-recovery)，
不能直接重复命令。

<a id="aca-step-3"></a>

### ACA-3：配置网站（非秘密 JSON 与云端 OAuth）

#### ACA-3.1：创建并填写配置副本

```powershell
if (Test-Path .\.azure\first-deployment.settings.json) { throw '配置已存在，请编辑原文件，不要覆盖。' }
Copy-Item .\infra\aca-first.settings.example.json .\.azure\first-deployment.settings.json
```

只在目标文件不存在时复制，**不要覆盖自己的配置**。填写所有 `REPLACE_...`
占位符；它只能含模板里的普通参数，不要放数据库 URL、OAuth secret 或本机
`.env` 内容。该文件已加入 Git 忽略。`adminGithubLogins` 填管理员的 GitHub
登录名（不是显示名），多个登录名用逗号分隔；不要修改示例模板来保存个人配置。
`githubClientId` 在下一小节取得后填回副本。参数用途见 [配置存放位置](#aca-configuration)。

#### ACA-3.2：创建独立云端 OAuth App

在 GitHub 创建**独立云端 OAuth App**，不修改本机 OAuth App：

- 创建入口：[GitHub OAuth Apps](https://github.com/settings/developers) → **New OAuth App**。
- Homepage：`https://ca-sandbox-web.ambitiousglacier-78f02840.southeastasia.azurecontainerapps.io`
- Callback：`https://ca-sandbox-web.ambitiousglacier-78f02840.southeastasia.azurecontainerapps.io/api/auth/callback`
- Client ID 填 JSON；Client Secret 私存，部署时安全输入，不写 JSON。

以上域名必须与本次脚本默认预检输出一致；环境重建后不能沿用旧回调。

**完成标志：** 配置副本没有 `REPLACE_...` 占位符，Client ID 来自该云端 OAuth App，
Client Secret 已私存且未写入 JSON。然后进入 [ACA-4](#aca-step-4)，此时还不执行 Deploy。

<a id="aca-step-4"></a>

### ACA-4：为 API/worker 授予测试 Sandbox Group 权限

前置：完成 [ACA-3](#aca-step-3)，配置中的测试 Group 和区域已核对。

Prepare 只授予镜像拉取权限，**不会给网站自动授予 Sandbox 权限**。指定的 Group
必须是已批准的独立测试 Group，且与应用身份属于同一租户；不要填写本机正在使用的
共享 Group。由该测试 Group 的授权管理员核对后执行：

```powershell
$s = Get-Content .\.azure\first-deployment.settings.json -Raw | ConvertFrom-Json
$sandboxScope = "/subscriptions/$($s.sandboxSubscriptionId)/resourceGroups/$($s.sandboxResourceGroup)/providers/Microsoft.App/sandboxGroups/$($s.sandboxGroup)"
foreach ($role in @('api', 'worker')) {
    $principal = az identity show --name "id-sandbox-$role" --resource-group rg-sandbox-sea --subscription 66891254-8e6d-4508-8f5d-ff450c6f7194 --query principalId --output tsv
    if ($LASTEXITCODE -ne 0) { throw 'Identity lookup failed.' }
    az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal --role c24cf47c-5077-412d-a19c-45202126392c --scope $sandboxScope --subscription $s.sandboxSubscriptionId --only-show-errors --output none
    if ($LASTEXITCODE -ne 0) { throw 'Group role assignment failed; stop and inspect.' }
}
```

这是已实读验证的 `Container Apps SandboxGroup Data Owner`，覆盖该 Group 的
读写/删除/执行，包含凭据等能力，**不是细粒度最小定制角色**。只用于明确批准的
隔离 PoC Group，不扩大到资源组/订阅，不向不可信用户开放管理权。当前脚本要求
精确 Group 范围的该角色；需要自定义角色时先评审调整，不能授更大范围来绕过。
角色存在也不证明所有数据面操作或身份隔离均已实测。

**完成标志：** `id-sandbox-api`、`id-sandbox-worker` 均在配置中的精确测试 Group
范围具有上述角色；只有 ACR 的 AcrPull 不算完成。随后进入 [ACA-5](#aca-step-5)。

<a id="aca-step-5"></a>

### ACA-5：首次部署四应用并验证

**执行前确认：** ACA-2 已建表成功、[ACA-3](#aca-step-3) 的 JSON/OAuth
配置完成、[ACA-4](#aca-step-4) 的两身份 Group 授权完成。前置项未完成时不要执行。

本次保留两次已核验的连接前失败，Deploy 也须携带同一组执行编号：

```powershell
.\scripts\azure\Deploy-AcaFirst.ps1 -Deploy -SettingsFile .\.azure\first-deployment.settings.json -InvalidUrlFailureExecution job-sandbox-first-migration-p9o93ya,job-sandbox-first-migration-fmf3i6e
```

没有任何失败历史的全新首发才省略 `-InvalidUrlFailureExecution`。

脚本核验唯一成功迁移、相同工作树源码哈希和镜像 digest、四个 ACR 拉取身份及
两身份的精确测试 Group 权限。安全提示中依次按实际参数名填写：
`appDatabaseUrl`（长期 app 连接串）、`appSecret`、`jwtSecret`、
`githubClientSecret`；提示顺序以 CLI 为准，what-if 确认后可能重复。
两个签名秘密必须彼此独立且各至少 32 字符。
请用密码管理器分别生成并私存，不要贴到聊天或 Issue 中。

what-if 只能新增 `ca-sandbox-api`、`ca-sandbox-worker`、`ca-sandbox-web`；
确认后创建。web 外部 HTTPS、API 内部 HTTPS、worker 无入口且常驻单副本。
最后验证应用 revision 就绪、真实公网 HTTPS 首页与 `/api/health` 的数据库状态。
任何失败保留现场，不自动回退、覆盖或重跑；源码变化也必须重新核对候选。
若三应用已创建但只有 API 健康请求失败，先按
[web 到内部 API 的故障排查](#aca-web-tls-repair) 定位；不要重跑首次部署或重新输入秘密。

网站可访问不代表业务验收：还需人类验证云端 GitHub 登录、管理员/普通用户权限、
申请审批及获准单个 PAT/Sandbox/客户端会话。初版 worker 不使用旧 30 秒 heartbeat
作为 ACA liveness，避免长阶段误杀；真正 HTTP 健康及安全升级协议尚未交付。
代理不信任浏览器自带的转发链，限流按 Nginx 观察到的对端地址执行；ACA 代理
地址可能由多个用户共享，需要真实云端验收，不能宣称已经实现逐用户独立限流。
本脚本没有 Git 推送、PR、Actions 或后续版本升级入口，不修改现有本机服务。

<a id="aca-web-tls-repair"></a>

### 故障排查：三应用已创建，但 web 到 API 返回 502、426 或 ACA 404

**若公网首页和 `/api/health` 均已通过，且健康 JSON 中 API/数据库均为 `ok`，跳过本节。**
该脚本仅用于首发故障，不是例行更新入口。

先区分 ARM 创建成功与网站链路可用；API revision 健康不代表 web 的 HTTPS
上游校验通过。本次已确认静态首页/`healthz` 返回 200，`/api/health` 返回 502，
web 日志为 `upstream SSL certificate verify error`、错误码 20、
`unable to get local issuer certificate`。不是数据库迁移失败，不重新建表或填写密码。

ACA 当前平台证书链经过两个中间证书到可信根；Nginx
[`proxy_ssl_verify_depth`](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_ssl_verify_depth)
默认为 1。模板已补充深度 3，仍保持系统 CA、主机名/SNI 校验和 HTTPS，
不以 `proxy_ssl_verify off`、忽略证书或改明文 HTTP 绕过。

若首次修复显示 `Updated web revision is not ready`，不代表更新被回退：
先只读核对实际 revision，不能盲目重复 Apply。本次新 revision 后来已 Healthy/
100% 流量，原 502 消失，但 API 返回 426 `Upgrade Required`。
真实 ACA 入口对 HTTP/1.0 返回 426、HTTP/1.1 返回 200；Nginx 1.27 的
上游默认协议仍为 HTTP/1.0。模板现已显式设置 `proxy_http_version 1.1;`，
无需 WebSocket Upgrade 请求头。此协议修复需要一个新的 web 镜像，不能仅等待。

若首页和 `/healthz` 为 200，仅 `/api/health` 返回 ACA 的
`This Container App is stopped or does not exist`，先确认 API 的 revision 是否 Healthy。
本次 web/API 均 Healthy：web 原配置绕过容器 DNS，直接查询 `168.63.129.16`，
将内部 FQDN 解析到环境公网入口，得到同样的 404；从同一 web 容器使用容器 DNS
访问同一内部 FQDN，HTTPS 与证书校验均正常，返回 200 且 API/数据库均 `ok`。
镜像现通过 Nginx 官方入口从 `/etc/resolv.conf` 读取 DNS，不写死 resolver 地址；
内部 API 的 Host、SNI、HTTPS、证书验证和仅内部入口均保持不变。

**仅针对本次已核验的三个旧 web 镜像（首发、TLS 修复、HTTP/1.1 修复）**，
在原 Windows PowerShell 终端运行
[web TLS 修复脚本](scripts/azure/Repair-AcaWebTls.ps1)：

```powershell
.\scripts\azure\Repair-AcaWebTls.ps1
.\scripts\azure\Repair-AcaWebTls.ps1 -Apply
```

第一条只读核对；第二条才执行有费用可能的 ACR 构建和 web 更新。
脚本核验已知旧 web digest、revision 就绪状态、唯一容器、无 Secrets 和
指向本环境内部 API 的配置；仅从前端允许列表暂存并核验源码，不读取/上传
`.env`。构建新的 Linux/amd64 web 镜像并固定 digest，更新前再次核对目标未变，
只更新 `ca-sandbox-web` 的镜像/revision 及源码跟踪 tags，保留其余设置和原 tags。
不更新 API/worker、不运行迁移、不修改数据库、身份、角色或任何 Secret。
它不是通用升级入口，不解除首次部署脚本的拒绝更新保护。

更新仅提交一次，随后最多 60 轮只读核对，每轮间隔 5 秒（另加 Azure 读取耗时），
等待准确的新 digest/revision Healthy、latest=ready 且承接 100% 流量，再核验真实
公网 HTTPS 首页和 API/数据库健康 JSON；失败 revision、并发版本变化立即停止。
超时只表示尚未核验成功，更新可能仍在完成，不再构建/提交更新或自动回退；
保留实际 revision 和错误先诊断。API 健康返回 HTTP 错误时，脚本报告 revision 和状态码，
不打印 HTML 错误页。完整修复成功后，已知旧镜像的前置条件便不再成立，
不要重复执行。GitHub 登录和业务流程仍须另行验收。

本机可用 Nginx 镜像时，可显式运行真实 TLS 回归（无公开监听端口、无云端调用）：

```powershell
$env:ACA_NGINX_TEST_IMAGE = ((Get-Content .\frontend\Dockerfile.aca | Select-String '^FROM nginx:').Line -split ' ')[1]
docker pull $env:ACA_NGINX_TEST_IMAGE
python -m pytest -q -p no:cacheprovider tests\test_aca_first_deployment.py -k nginx_validates
```

测试使用合成多级证书和要求 HTTP/1.1 的上游，验证可信链成功、
缺少深度/错误主机名/不可信 CA 均失败，显式使用 HTTP/1.0 时返回 426，
并核验官方 Nginx 入口按容器的 `/etc/resolv.conf` 渲染配置。
测试结束后清理具名容器和合成证书。不设置该变量时只跳过这些 Docker 集成用例，
不以静态 `nginx -t` 代替 TLS 握手验证。

<a id="aca-invalid-url-recovery"></a>

### 故障排查：迁移连接串解析失败（非必做步骤）

**仅在 ACA-2 失败且已确认以下精确错误时使用；已建表成功则跳过本节，
从 [ACA-3](#aca-step-3) 继续，不要再启动迁移。**

若日志明确为 `First deployment configuration rejected: DATABASE_URL is not a valid MySQL URL.`，
程序在任何数据库连接/SQL 前退出。先在建表 Job 的 Secrets 中修正
`migration-database-url`：必须是完整的
`mysql+pymysql://sandbox_migrator:<真实密码>@mysql-sandbox-286c0155.mysql.database.azure.com:3306/sandbox`，
不带 `DATABASE_URL=`、外层引号、反引号或换行；密码中的 URL 保留字符需编码。
不要修改 MySQL 账户密码，不要将秘密发到聊天或 Issue。

**先确认资源，旧初始化 Job 的秘密不会自动更新建表 Job：**

| Job | Secret | 内容 |
| --- | --- | --- |
| `job-mysql-bootstrap` | `mysql-bootstrap-admin` | 管理员纯密码，只用于创建账号，不用于建表 |
| `job-mysql-bootstrap` | `mysql-migration-database-url` | 已初始化迁移账号的完整连接串 |
| `job-sandbox-first-migration` | `migration-database-url` | 本次建表实际读取的完整迁移连接串，值应与上一行相同 |

将自己私存的迁移连接串保存到 `job-sandbox-first-migration` 的
`migration-database-url`，等待 Azure 提示成功。脚本要求正确 Job 的更新时间
晚于各次失败，避免修改了旧 Job 却重跑新 Job；此检查不读取秘密，也不代表密码
已通过 SQL 验证。

保存后，以实际失败执行名显式申请恢复。以下是本任务已核验的两次连接前失败，
不是任意失败都能套用的编号：

```powershell
.\scripts\azure\Deploy-AcaFirst.ps1 -Migrate -ConfirmSecretsReady -InvalidUrlFailureExecution job-sandbox-first-migration-p9o93ya,job-sandbox-first-migration-fmf3i6e
```

此选项不是通用重跑开关：脚本逐条验证显式列出的 Failed 执行，
均须早于未排除执行、容器镜像/命令与当前候选相同，并从本任务 Log Analytics
核验各自唯一一条上述精确错误且镜像 digest 一致。证据只在内存验证，
不输出原始日志/秘密；缺日志、权限不足、证据超过七天、其他错误或未列出失败均停止。
失败历史不删除，已有成功/未知执行仍禁止再次启动；迁移仍自行拒绝非空库，
平台自动重试仍为 0。不会重新构建镜像、创建账号或修改本机数据库。

恢复迁移成功后进入 [ACA-3](#aca-step-3)，完成配置和 [ACA-4](#aca-step-4)
授权后，按 [ACA-5](#aca-step-5) 部署；Deploy 也须携带同一组失败编号，
重新核验证据，并要求除这些连接前失败之外恰好一个成功执行。

<a id="azure-readonly-check"></a>

## Azure 只读权限检查

本章仅提供数据面读取检查，与上面的云端部署步骤相互独立。

### Sandbox Group 数据面读取

配置 Azure 参数后，可在项目目录运行以下检查；不需要 Azure CLI。它使用短期容器获取数据平面令牌，只读取目标 Sandbox Group 的一页 Sandbox 列表，**不调用创建、启动、停止或删除接口**，也不启动持续运行的 worker。读取是否影响自动挂起仍需实测：

```powershell
docker compose -f compose.local-http.yaml -f compose.worker.yaml run --rm --no-deps -T --build worker python -m backend.worker --check-azure
```

Compose 文件仍要求 `DATABASE_URL`、镜像和目标 Azure 配置存在，但检查程序本身不连接数据库或使用 Sandbox 镜像。`--build` 需要能够访问 Docker 基础镜像仓库。Compose 若因 `.env` 格式错误而解析失败，错误可能包含配置值；不要把原始输出或密钥发到聊天中。`DEVICE_CODE_KEY` 不是此只读检查的前提。

成功只证明该列表读取成功，**不证明创建、执行命令或其他权限可用**。HTTP 403 表示请求被拒绝，可能涉及权限、目标 Group、端点或策略，不能仅凭 403 确认原因。请管理员核对 Group、服务主体**对象 ID**（不是应用 Client ID）及角色分配权限。微软文档列出了在具体 Sandbox Group 范围授予 `Container Apps SandboxGroup Data Owner` 的方式，但该内置角色覆盖组内多种数据和操作，包括 secrets，不能当作最小权限；应由管理员依据组织策略评估权限和范围，不要扩大到订阅。参见 [Sandbox Group 数据平面授权](https://sandboxes.azure.com/docs/sandboxes/sandbox-groups/)。

`executeShellCommand` 是等待命令结束后返回结果的接口。PAT 路径使用它启动临时 systemd host，不通过命令传递 PAT；不假定交互式终端或实时输出。调用方不得将密码、token 或用户码作为命令参数，也不得直接记录远程输出。

## IP 地址与本地测试证书

未来需要 LAN 访问时可使用原有 `compose.yaml` 的 HTTPS 模式：配置证书、私钥、HTTPS origin 和 `COOKIE_SECURE=true`，并按上面的启动命令去掉 `-f compose.local-http.yaml`。它必须配置证书和私钥；把 `COOKIE_SECURE` 改为 `false` 不能替代证书。LAN 测试设备必须信任证书，且证书的 SAN 必须包含浏览器实际使用的 IP。以下仅供受控 PoC 使用，请先将 `$ip` 改成宿主机的实际 LAN IP；仅在本机测试可用 `127.0.0.1`。示例会新建证书目录并限制其 Windows 访问权限，不会覆盖已有目录：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $openssl = 'C:\Program Files\Git\usr\bin\openssl.exe' # 若安装位置不同，请修改
    $ip = '192.168.1.10'
    $certDir = Join-Path (Get-Location) 'certs\sandbox-local'
    if (Test-Path -LiteralPath $certDir) {
        throw '证书目录已存在；请更换目录名，避免覆盖。'
    }
    New-Item -ItemType Directory -Path $certDir -ErrorAction Stop | Out-Null
    $acl = Get-Acl -LiteralPath $certDir -ErrorAction Stop
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($rule in @($acl.Access)) { $acl.RemoveAccessRuleSpecific($rule) }
    $inherit = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
    $sids = @([System.Security.Principal.WindowsIdentity]::GetCurrent().User,
              [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18'),
              [System.Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))
    foreach ($sid in $sids) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
            $sid, [System.Security.AccessControl.FileSystemRights]::FullControl,
            $inherit, [System.Security.AccessControl.PropagationFlags]::None,
            [System.Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $certDir -AclObject $acl -ErrorAction Stop
    $cert = Join-Path $certDir 'sandbox-local.crt'
    $key = Join-Path $certDir 'sandbox-local.key'
    & $openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 90 -quiet `
        -keyout $key -out $cert -subj '/CN=sandbox-local' `
        -addext "subjectAltName=IP:$ip" -addext 'extendedKeyUsage=serverAuth' `
        -addext 'basicConstraints=critical,CA:FALSE'
    if ($LASTEXITCODE -ne 0) { throw '测试证书生成失败。' }
}
```

以 LAN IP `192.168.1.10` 为例，使用实际项目路径填写：

```dotenv
WEB_BIND_ADDRESS=192.168.1.10
WEB_HTTPS_PORT=8443
TLS_CERT_FILE=C:\source\copilot_sandbox\certs\sandbox-local\sandbox-local.crt
TLS_KEY_FILE=C:\source\copilot_sandbox\certs\sandbox-local\sandbox-local.key
PUBLIC_BASE_URL=https://192.168.1.10:8443
COOKIE_SECURE=true
```

在 GitHub OAuth App 中将授权回调配置为 `https://192.168.1.10:8443/api/auth/callback`，与实际 `PUBLIC_BASE_URL` 和端口一致。客户端浏览器完成 GitHub 授权后会返回该地址，因此测试设备必须能访问宿主机的 IP 和端口。按组织安全策略让测试设备信任证书；只分发 `.crt`，**不要分发私钥**，也不要忽略浏览器的证书警告。私钥和配置应限制访问，测试结束后移除不再需要的信任。换 IP 后需重新签发证书并更新配置和回调。

## 数据备份与恢复

备份包含用户和业务信息，应存放于受限、加密的位置。以下示例把路径替换为已存在的受保护目录；Python 以二进制方式保存，避免 Windows PowerShell 重定向改变 SQL 编码：

```powershell
@'
import subprocess
with open(r"C:\secure-backups\sandbox.sql", "wb") as backup:
    subprocess.run(
        ["docker", "compose", "-f", "compose.local-http.yaml", "exec", "-T", "mysql", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysqldump --single-transaction --no-tablespaces -u "$MYSQL_USER" "$MYSQL_DATABASE"'],
        stdout=backup, check=True,
    )
'@ | python -
```

恢复会覆盖现有数据库内容。先确认备份及目标数据库，再停止对外访问和后台操作：

```powershell
docker compose -f compose.local-http.yaml stop web api
@'
import subprocess
with open(r"C:\secure-backups\sandbox.sql", "rb") as backup:
    subprocess.run(
        ["docker", "compose", "-f", "compose.local-http.yaml", "exec", "-T", "mysql", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysql -u "$MYSQL_USER" "$MYSQL_DATABASE"'],
        stdin=backup, check=True,
    )
'@ | python -
```

恢复旧快照后，必须先人工核对所有未完成操作和实际 Azure 资源，避免重复创建或删除，再重新开放操作。此示例不配置自动备份。

## 开发验证

### 四角色协作与开发规范

使用 [四角色工作流与开发规范](docs/PROJECT-WORKFLOW-ROLES-DEV-TEST.md) 执行需求、设计、开发和独立测试。正式 Custom Agent 仅保留 [.github/agents](.github/agents) 中的四个中文 `SDLCRole` 角色，兼容 Copilot CLI/harness，不依赖 VS Code 交接按钮。

在项目根目录运行 `copilot --agent SDLCRole_PM`，或在会话中用 `/agent` 选择角色。详细产物必须保存在本机 `docs`；授权“查重并登记/通过 Issue 跟踪本任务”后，PM 通过 GitHub MCP 搜索并核对候选，同一需求复用、无匹配时登记，再回写本机文档。四角色在规定节点读取最新 Issue，并通过 MCP 自动同步阶段评论。未提供编号不代表跳过登记；候选歧义、未关联或同步失败要明确报告，正文更新、关闭 Issue、标签、提交、推送、PR 和发布需对应授权。

### 应用验证命令

```powershell
python -m pip install -r requirements-test.txt
python -m playwright install chromium
python -m pytest -q -p no:cacheprovider
Set-Location frontend
npm ci
npm run build
```

只运行使用模拟 API 的浏览器测试时，不需要 Docker 或后端。若尚未安装前端依赖，先在项目根目录运行 `npm --prefix frontend ci`。再启动前端服务（前台运行，按 `Ctrl+C` 停止）：

```text
python scripts/start.py frontend
```

默认地址是 `http://127.0.0.1:5173`；端口已占用时不会自动换端口，可用 `frontend --port 5187` 显式选择。另开终端，将 `PORTAL_E2E_URL` 设为实际地址后运行测试：

```powershell
# Windows PowerShell
$env:PORTAL_E2E_URL = 'http://127.0.0.1:5173'
python -m pytest -q tests\e2e
```

```bash
# Linux
PORTAL_E2E_URL=http://127.0.0.1:5173 python3 -m pytest -q tests/e2e
```

设备授权和 host 测试使用模拟 CLI 进程、模拟 Sandbox 和模拟用户码，不操作本机已登录的 Copilot CLI；浏览器测试中的 API、Azure 和 GitHub 行为也是模拟，不代表真实账号或云服务集成已通过。

MySQL 集成测试需使用名称以 `sandbox_test_` 开头的独立、已迁移测试库，设置 `MYSQL_TEST_DATABASE_URL` 后运行 `python -m pytest -q tests\integration\test_mysql.py`。本地浏览器/API/MySQL 联合测试还需配置 `LIVE_PORTAL_URL`、`LIVE_TEST_JWT_SECRET` 与测试服务使用的 JWT 密钥一致；它使用合成会话，不启动 Azure worker，也不能代替真实 GitHub 登录和 ACA 验收。

MySQL 旧版数据迁移测试另需设置 `MYSQL_MIGRATION_TEST_DATABASE_URL`，指向名称以 `sandbox_test_` 开头的**空白、独立** MySQL 数据库；该测试会在库中创建表和测试记录，不能指向现有业务库。

PAT 历史激活资格回填的 MySQL 验证另需 `MYSQL_PAT_RENEWAL_TEST_DATABASE_URL`，指向另一份
`sandbox_test_` 开头的空白独占库；运行 `python -m pytest -q tests\test_migrations.py -k pat_renewal`。
不能与上述旧状态迁移测试共用同一库，两项测试分别创建其历史 schema 和记录。
