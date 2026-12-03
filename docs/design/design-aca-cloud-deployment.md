# 平台 ACA 云部署方案初稿

> 修订 r8，2026-12-01；任务 `aca-cloud-deployment`。用户明确批准先首次部署当前完整测试网站，后续再实现升级维护协议与 Actions；秘密使用 ACA Secrets，云端写入由用户执行。
> 状态：人类已批准 r3 方案，授权开发就绪检查后本地实现。后续代码、独立测试、读者验证、业务接受和环境执行均未因本批准而通过。

- 关联 Issue：[DevOps-zhuang/copilot_sandbox#1](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1)；用户已提交创建表单，MCP 已核验开放状态和正文。
- 阶段同步：[初稿阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7184796112)；MCP 返回评论 ID `7184796112`，本机已记录。
- r2 增量同步：[架构实现取舍评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7184847815)；MCP 返回评论 ID `7184847815`，本机已记录。
- r3 增量同步：[worker 维护机制评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185114807)；MCP 返回评论 ID `7185114807`，本机已记录。
- 工作目录：`C:\source\copilot_sandbox`；分支：`feat/aca-cloud-deployment`。
- 产品依据：`790e13e`；本轮只新增未提交文档，不运行共享服务。
- 输入：[需求及 AC](../requirements/req-aca-cloud-deployment.md)、[README](../../README.md)、[原设计](../design.md)、[工作流规范](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)。
- Azure 准备状态：[plan](../../.azure/plan.md)。本方案先供人类审阅，技术验证、人类业务接受及执行批准仍需分别取得。

### r4 批准来源和环境边界

本轮批准、条件就绪及 TLS 实施/验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185490337)，ID `7185490337`；仅数据库 TLS 子项实现并运行相关测试，worker 实现契约缺口见 Dev 记录。

用户明确选择“批准当前 r3 需求和方案：先完成开发就绪检查，再开始本地实现；暂不创建或部署云资源”。批准内容是 r3 需求/方案，包括第 2.5 节协议及候选参数作为待实测设计值，不代表参数已在 ACA 验证。

用户提供并在显示实际名称后确认订阅 `66891254-8e6d-4508-8f5d-ff450c6f7194`、区域 `southeastasia`；只读核验订阅 Enabled，ACA provider Registered，MySQL provider NotRegistered。当前没有已创建的平台资源；provider 注册、预算、资源创建、身份/RBAC 和部署另行授权。

本次是批准/上下文记录，历史“本轮仅分析”等文字描述对应 r0 至 r3 的实际阶段，不代表撤销 r4 的本地实现授权。Dev 记录见 [开发文档](../development/dev-aca-cloud-deployment.md)。

## 1. 范围与验收

这是将平台本身迁移到 ACA 的新增任务，不是重新创建用户的 Sandbox，也不是把本机 Compose 直接上传。

用户已选择：受控 PoC、低并发、三应用 ACA、托管 MySQL 私网、新建空库、保留本机环境、完整现有 PAT/资源功能、默认所有 GitHub 账号可登录、PR 和发布双审批。具体订阅、区域、SKU、预算及独立测试 Group 待确认。

用户已选择接受短维护窗口、独立数据库账户及首次完整功能启动。2026-12-01 用户因组织策略明确要求停止使用 Key Vault，改为 ACA 原生 Secrets 并继续实现；本增量覆盖旧密钥存储决定，其他业务范围和云端执行授权不变。

完整 AC 在需求中维护。本方案各节提供 AC 的技术实现方向，不以部署成功代替业务验收；当前未运行构建、应用测试、Azure 检查或云端真实验证。

## 2. ACA 架构（首个审阅章节）

### r8 首发阶段增量（已获本轮表单批准）

本轮只首次建表/创建应用，不执行版本更新。采用当前 `0004_pat_credential` 迁移；迁移 Job 先验证目标为指定私网 `sandbox`、账号为 `sandbox_migrator`、TLS 必需且库中无表/视图，才执行指定迁移并验证版本/表集合。失败或未知结果禁止自动重跑。此段替代第 2.4.1 对首次迁移等待完整维护模型的限制，第 2.5 后续更新协议仍待实现与验证。

三应用拓扑不变；API/worker 云端入口验证业务连接串只使用 `sandbox_app`，不接收数据库管理员或迁移密码。API 使用独立 OAuth App；web 域名从固定名称与既有 ACA environment defaultDomain 推导，API 接收该 HTTPS origin。web 使用专用 8080 Nginx 模板代理 API 内部 HTTPS，SNI/CA/主机名校验开启；不改本机 Dockerfile/Compose。API 只配置 readiness/startup 数据库健康检查，不以数据库暂时故障触发 liveness 重启。worker 固定单副本且不配置现有 30 秒 heartbeat 为 ACA 探针，避免长阶段误杀；后续真正 HTTP 健康与升级保护明确未交付。

首发脚本分准备、迁移、部署三个显式步骤。构建仅从允许列表复制源码到本轮临时上下文，不包含 `.env`、Git、证据或日志；源文件清单哈希与两个镜像 digest 记录在迁移 Job tags。部署必须再次匹配当前源码与成功迁移的 backend digest，并拒绝任意已存在目标应用。不同角色独立 ACR pull 身份，API/worker 的测试 Group 数据面角色需操作者显式授予至指定 Group，不能扩为资源组或订阅。

普通配置由专用非秘密 JSON 提供；四项应用秘密与迁移连接串分别经 secure 参数输入，不自动从初始化 Job 复制或读取秘密。现有 `.env` 不上传、不转换、不加载。所有云端写入仍由用户执行；首次部署成功不等于 Actions、安全更新、真实 PAT 操作或独立 Test 已完成。

首发故障补充（2026-12-01）：两次执行 `job-sandbox-first-migration-p9o93ya`、`job-sandbox-first-migration-fmf3i6e` 均在解析 URL 时退出，无连接或 SQL。第二次诊断确认此前用户核对的是旧初始化 Job，新建表 Job 并未保存；本轮已由用户保存到正确 Job 并只读核验更新时间变化。`mysql-bootstrap-admin` 是旧 Job 的管理员纯密码；旧 `mysql-migration-database-url` 与新 Job 的 `migration-database-url` 应存相同的迁移账号完整 URL，互不自动共享。

恢复不修改一般 SQL 失败门禁：显式 `-InvalidUrlFailureExecution` 可列出多个 Failed 执行，每条须早于未排除执行，并验证执行模板唯一容器、同候选 digest/命令及本任务 Log Analytics 最近七天该次执行唯一精确的解析前失败日志；缺证据或其他失败不排除。Migrate 还须验证正确 Job 已在各次失败之后保存，过滤这些已证实无 SQL 的执行后仍须无其他执行才单次启动；Deploy 重新核验证据后仍须恰好一个成功执行。PS5/PS7 的 JSON 时间先统一 UTC，避免丢失日期对象时区导致误放行。保留历史，不自动恢复、不扩大为 SQL/非空库重试，云端写入仍由用户执行。

### 2.1 已选择拓扑

```mermaid
flowchart LR
    User[用户浏览器] -->|HTTPS 默认域名| Edge[ACA 平台 TLS / ingress]
    Edge -->|HTTP 8080| Web[web: React / Nginx]
    Web -->|内部 HTTPS / 同源 API 代理| API[api: Flask / Gunicorn 5000]
    API -->|私网 TLS| DB[(MySQL Flexible Server)]
    Worker[worker: 无入口 / 常驻] -->|私网 TLS| DB
    Migration[Alembic Manual Job] -->|私网 TLS| DB
    API -->|运行时身份 / 凭据操作| Group[独立测试 Sandbox Group]
    Worker -->|运行时身份 / 资源操作| Group
    APIS[API scoped ACA Secrets] -.-> API
    WS[Worker scoped ACA Secrets] -.-> Worker
    MS[Migration scoped ACA Secrets] -.-> Migration
    Registry[ACR: SHA / digest] --> Web
    Registry --> API
    Registry --> Worker
    Registry --> Migration
```

- 一个带 VNet 的 ACA Environment，web external ingress；API internal ingress；worker 和迁移 Job 不开放 ingress。不得通过环境级路由意外暴露 API。
- ACA 子网与 MySQL 的私网接入子网分离，配置所需委派、路由与 private DNS；实际网络规格按区域和服务模式核验。
- 使用 Consumption workload profile 作为 PoC 候选，不先引入 Dedicated、Front Door、WAF 或多区域。MySQL、ACR、密钥和日志仍产生费用。
- 托管 MySQL 初选支持的 8.4，与本机大版本保持一致；具体小版本、SKU、容量和网络方案待验证。
- ACR 优先 Basic 和身份鉴权；是否采用私有端点需结合费用另行决策，不默认启用 ACR admin 密码。
- API、worker 使用现有同一个后端镜像，command 不同；迁移 Job 也使用本次发布同一 backend digest。
- PoC 建议 web/API 各至少一个副本以减少登录冷启动，最大副本数由预算和验证决定。worker 初期 `minReplicas=1`、`maxReplicas=1`，不采用未设计的 MySQL 队列自动伸缩。

用户已选择三个应用而不是 web+API 同一多容器应用，以保留职责和身份隔离；数据库选托管 MySQL，而不是在 ACA 上自托管数据库及持久化卷。不迁移到 PostgreSQL/Azure SQL，不引入新任务队列。

对应 AC-01、AC-02、AC-06、AC-12。

### 2.2 现有代码能复用的部分

| 现状 | 依据 | 处理 |
| --- | --- | --- |
| 后端已容器化且以非 root 用户运行 | [backend Dockerfile](../../backend/Dockerfile) | 复用 Flask/Gunicorn 镜像，按探针和依赖需要小改 |
| 前端已多阶段构建 | [frontend Dockerfile](../../frontend/Dockerfile) | 复用构建流程，加入专用云端 Nginx 配置 |
| API/worker 分离并持久化任务 | [worker](../../backend/worker.py) | 保持数据库任务模型；云端更新保护需补设计 |
| 已支持 ManagedIdentityCredential | [Azure client](../../backend/azure_sandboxes.py) | 显式配置 `AZURE_AUTH_MODE=managed_identity`，不迁移本机 Azure client secret |
| 启动要求 schema 当前 | [database](../../backend/database.py) | 保持拒绝旧 schema，先独立运行迁移 |
| OAuth 回调由 PUBLIC_BASE_URL 构建 | [API](../../backend/app.py) | 注入云端 HTTPS origin，配置独立 OAuth 应用 |
| 当前没有云端 IaC/Actions | 已查看仓库目录 | 本任务新增，不声称已有工作流可直接运行 |

### 2.3 必须适配：入口、代理及 OAuth

现有 [Nginx HTTPS 配置](../../frontend/nginx.conf) 监听 8443 并要求证书文件；[本机 HTTP 配置](../../frontend/nginx.local-http.conf) 虽监听 8080，但把 `X-Forwarded-Proto` 固定为 http。二者都不能原样作为云端配置。

建议新增云端配置，而不改本机模式：

- ACA 在默认域名终止 TLS，Nginx 容器仅监听 8080；外部 HTTP 重定向 HTTPS，不挂载网站证书。
- API 上游地址参数化，不能继续把 Compose 的 `api:5000` 当作云端内部入口地址。
- 内部 HTTPS 上游启用证书和主机名校验/SNI。请求 Host 必须符合内部 API ingress 路由；外部网站 origin 单独保留，不能盲目复用现有 `Host $http_host`。
- 正确处理可信代理的 HTTPS/客户端地址头，保留现有限流、安全头、路径路由及不记录 OAuth 查询参数的日志策略。不能信任任意客户端伪造的转发链。
- `PUBLIC_BASE_URL=https://<web-default-fqdn>`，`COOKIE_SECURE=true`。浏览器始终同源调用 `/api/`，不新增跨域 API。
- 单独配置云端 OAuth callback `https://<web-default-fqdn>/api/auth/callback`，保留本机 OAuth 配置。域名在 ACA 环境中稳定，删除重建前必须复核回调。

平台 HTTPS 不需要用户上传网站证书；内部上游和数据库的信任根/证书验证是另一回事，不能关闭。

### 2.4 数据库、密钥和身份

- 云端新建空库，API/worker 用最小业务数据库账户，迁移用单独 DDL 账户，连接串保存在各自 App/Job 的 ACA 原生 Secrets；不引入 Entra 数据库 token 刷新及连接池鉴权适配。不使用数据库管理员作为运行时用户。
- API、worker、[Alembic](../../migrations/env.py) 当前分别创建数据库 engine，必须使用一致的 TLS 参数、可信根及主机名验证策略。优先复用连接串/共享已有机制，必要时提取小型连接 helper；不靠关闭 `require_secure_transport` 绕过。
- 数据库私网不可从普通 GitHub hosted runner 直接访问。迁移 Job 位于 ACA 同一网络，通过 Azure 管理面启动并等待明确执行结果。
- DATABASE_URL、APP_SECRET、JWT_SECRET、GitHub OAuth secret 以及实际需要的 DEVICE_CODE_KEY 按最小需求存放在各自 ACA App/Job 原生 Secrets，通过 `secretRef` 注入；不再访问 Key Vault。worker 不获得网站 OAuth/JWT 密钥，迁移 Job 不获得管理员密码或 Sandbox 权限。秘密按资源隔离，API/worker 的同一应用连接串须分别配置，不能误以为环境级共享。
- 各应用的运行时身份、镜像拉取权限及 GitHub 发布身份分别设计；API 凭据操作、worker Sandbox 操作只授权到独立测试 Group 的必要数据面权限。
- 不给 CI/CD 默认授予订阅 Owner，不把管理面 Contributor 当作 Sandbox 数据面权限已验证。初次资源和 RBAC 配置需要指定人类执行授权。
- ACA Secrets 属于 App/Job 配置而不是某个 revision；轮换后须按平台规则重启/更新受影响版本并保持数据库密码一致，不能假定 revision 回退也能回退秘密。不自动读取/复制旧秘密。

#### 2.4.1 一次性数据库账户引导（r7 实施细节，尚未执行）

- MySQL 管理员只用于 ACA 环境内的一次性手动账户引导 Job。用户执行 `-Prepare` 时通过 Azure CLI 对 Bicep 的三个必填 `@secure()` 参数隐藏输入，直接配置 Job 原生 Secrets；不传秘密 argv、不写明文参数文件、不输出秘密。专用 user-assigned identity 仅获本任务 ACR 的 `AcrPull`，不再需要任何 Key Vault 权限、网络或引用。
- Secret 输入为管理员密码、应用 DATABASE_URL、迁移 DATABASE_URL。两个 URL 固定 `mysql+pymysql`、指定服务器 FQDN、3306 与 `sandbox`，并分别使用 `sandbox_app`、`sandbox_migrator`。密码独立生成、URL-safe；运行日志不输出配置。
- bootstrap 使用 digest 固定的隔离镜像、Manual Job、parallelism/completion count 1、retry 0、有限时长。它只验证强制 TLS（系统 CA、主机名、最低 TLS 1.2）、创建/验证账户，不运行 Alembic。部分 SQL DDL 失败时不自动重试；先人工核对账户和 grants。
- `sandbox_app` 只获 `sandbox.*` 的 SELECT/INSERT/UPDATE/DELETE；`sandbox_migrator` 只获该 schema 当前迁移所需 DDL/DML 权限，不授全局权限或 `WITH GRANT OPTION`。不修改公网配置。
- 原生秘密名称维持 `mysql-bootstrap-admin`、`mysql-app-database-url`、`mysql-migration-database-url`，分别经 `secretRef` 注入 `MYSQL_ADMIN_PASSWORD`、`DATABASE_URL`、`MIGRATION_DATABASE_URL`。密码由用户私下保存，不能从 Job 自动共享给后续 App/Job。
- `-Prepare` 只构建/创建，不运行 SQL；资源级 what-if 只显示 ID，用户确认后才部署 Job。安全提示可能重复，用户每次输入同一完整值。失败/拒绝后保留已有镜像、身份和部分资源，不自动回退或重跑。脚本不调用 `listSecrets`；GET 仅投影秘密名称/外部引用元数据、执行限制与环境变量绑定，并拒绝外部秘密引用或明文秘密环境变量。
- 用户确认准备时填写正确后才运行 `-Run -ConfirmSecretsReady`；核验固定镜像 digest、`manualTriggerConfig` 的并行/完成数、300 秒 timeout、0 retry 和无历史执行后单次启动。环境/SQL 未就绪、失败或结果未知时保持现场，不能把账号部分创建当作安全可重跑。
- 成功后人工复核并删除一次性 Job 及其秘密；应用/迁移 URL 长期保存在用户密码管理器，后续分别输入对应资源。旧 Vault 不再使用，不自动删除/清理。Job 的 `listSecrets` 权限能读取原生秘密，启动权限也可通过执行模板覆盖使用其秘密/身份，必须限制可信操作者；原生 Secrets 不是取消权限边界。
- 本地迁移头尚未包含已批准设计的完整 worker 维护控制模型。此 bootstrap 不运行 schema migration；仅在 API/worker 实现、独立测试和候选版本冻结后才运行最终 migration Job。

### 2.5 worker 健康、维护、租约及恢复

#### 2.5.1 本轮实际依据与修正

以下是基线代码和测试源码的静态事实，不是本轮运行验证：

| 事实 | 依据及影响 |
| --- | --- |
| heartbeat 在 `run_once()` 前才更新，现有检查超过 30 秒失败 | [worker](../../backend/worker.py#L1052)，不适合直接判断正常长阶段 |
| 默认任务租约为 120 秒，领取后未周期续租 | [领取与写回](../../backend/worker.py#L73)，写回要求 operation/owner/有效租约均匹配，过期结果会被拒绝 |
| 资源等待跨领取周期保存 `next_attempt_at` 和阶段 | [创建后检查](../../backend/worker.py#L608)、[生命周期检查](../../backend/worker.py#L1027)，不是一个 `run_once()` 内连续轮询几分钟 |
| host 初始化包含状态读取、CLI 更新和远程执行 | [初始化](../../backend/worker.py#L851)、[host](../../backend/sandbox_host.py#L18)，单阶段可能超过 heartbeat 窗口 |
| HTTP 设置 `(10, 60)` 连接/读取 timeout | [Azure client](../../backend/azure_sandboxes.py#L155)，不能把它等同于认证、连接、响应读取全过程的绝对时限 |
| `_in_flight` 崩溃恢复先进入对账，不重发 | [处理阶段](../../backend/worker.py#L268)，复用这一保护，不抹掉原操作标识 |
| API 自己直接创建 PAT 凭据 | [API](../../backend/app.py#L863)、[预留与完成](../../backend/service.py#L267)，只停 worker 不代表没有 Azure 在途调用 |
| “刷新状态”也会写任务表，部分 GET 会清理过期授权状态 | [刷新](../../backend/service.py#L554)、[授权状态 GET](../../backend/app.py#L783)，不能按 HTTP 方法判断维护期间是否只读 |

Pylance references 核验 `claim_next` 的生产调用位于 `SandboxWorker.run_once`；另有单元与 MySQL 并发测试调用。[现有测试](../../tests/test_worker.py#L739)覆盖过期 create 对账和并发领取，[失租测试](../../tests/test_worker.py#L1223)覆盖结果拒绝。它们不证明全局单消费者、长阶段续租或发布 drain 已实现，本轮未重跑。

因此修正 r2 的笼统表述：**drain 等待当前执行阶段落盘，而不是等完整申请/激活链路结束或清空队列。** 已保存的 `queued`、`awaiting_running`、`awaiting_stopped` 等安全检查点允许新版本恢复处理。

#### 2.5.2 推荐的最小控制协议（尚未实现）

保留 MySQL 队列，不引入 Redis、Celery 或另一个常驻管理服务。建议增加两类小型持久状态，具体表名和字段在正式技术设计中冻结：

1. **环境控制单行**：维护阶段、release run ID、允许消费的 backend release、当前 worker owner、单调递增 generation、owner 租约及最近状态时间。
2. **活动登记**：实际在途 worker 阶段和 API 直调，记录 owner/generation、原 resource/operation ID、开始时间、阶段 deadline 和状态；不保存 PAT、OAuth code、token、请求体或原始响应。

维护开关不是某个进程内布尔值，也不是容易随重启失效的环境变量。发布 Job 通过环境内受控辅助命令读写控制状态，GitHub runner 只访问 Azure 管理面；该命令使用 DML 权限，不能默认获取 migration DDL 或 Sandbox 数据面权限。

持久维护状态：

```text
RUNNING -> DRAINING -> QUIESCED -> MIGRATING -> STARTING -> RUNNING
                  \-> BLOCKED（超时/失租/结果未知/检查失败）
```

- 所有状态转换核验 release run ID 和 generation；旧 Job、旧 worker 或旧脚本不能恢复新一轮维护。
- 正常消费需要允许的 release、唯一 owner 及有效租约；无法读取/核验控制状态时停止领取，不以默认 RUNNING 放行。
- `DRAINING` 下原活动可完成当前阶段和写回，但不能领取下一阶段。
- `QUIESCED` 要求实际在途归零、结果落盘、没有未确认的调用或丢失 owner；不要求任务队列为空。
- 维护状态无自动到期解除。Actions 中断、超时、取消或人工网络中断后保持维护，避免 TTL 到期自行恢复变更。

**维护与领取必须使用同一数据库事务锁/CAS 协议。** 不能先读取开关、再在另一个无保护事务领取。控制行锁仅用于短事务：登记 API 活动、领取任务、切换维护、续租和完成阶段；绝不持有数据库行锁跨 Azure 网络请求。统一锁顺序，针对 MySQL 隔离级别、死锁与竞争添加专门验证。

正常任务登记、活动完成和资源阶段写回应事务一致；写回失败不能先宣布 drain 完成。发布时也读取持久状态，而不是仅信任 HTTP 200、某个内存计数或已到期 lease。

#### 2.5.3 HTTP 健康检查

ACA 支持 HTTP/TCP probes，**不支持 exec probes**。建议在 worker 同一进程提供最小只读 HTTP 健康端口，例如容器端口 8081；不启用 ingress、不经 web 代理、不增加对外管理接口。使用已有依赖或标准库，不为探针引入独立业务服务。

| 端点 | 成功条件 | 不代表什么 |
| --- | --- | --- |
| `GET /health/startup` | 初始化、schema/配置和控制协议校验完成 | 不代表已获得消费 owner |
| `GET /health/live` | 执行循环有正常进展，或处于有明确 deadline 的合法等待阶段；健康服务正常 | 健康线程还能响应不等于业务循环正常 |
| `GET /health/ready` | worker 能按协议运行、依赖状态新鲜；正常 standby/维护等待可以是 200 | 不代表此 replica 有权领取任务 |

失败返回 503；不重定向到 200。probe 响应只包含固定状态，不提供 resource ID、用户或密钥。健康检查不调用 Azure，不创建/停止/唤醒 Sandbox。

健康线程只读取共享状态快照，不通过“每隔几秒刷新文件”把卡死任务伪装成存活。执行线程在阶段开始、外部请求发送/返回、结果落盘处更新进度；受控等待记录 monotonic deadline。续租线程独立会话，但不能无限为超过 deadline 的工作续命。

- idle 状态缺少预期循环进展、阶段超过 deadline、健康服务不可用，应出现失败而非永远 200。
- 短数据库故障首先使 readiness 不可用并停止领取；已有阶段无法续租时按失租处理。不得用数据库探针故障直接将外部调用标为失败并重发。
- standby 或发布维护不是死锁/进程故障。正常保持 `live=200`，通过消费状态 `can_claim=false` 区分；不故意让新 worker readiness 失败以阻挡接管，避免 single revision rollout 等待互锁。
- 本机现有 `--healthcheck` 可以保留兼容入口，但必须读取同样真实的执行状态，不能另维护一个“成功形状”健康信号。现有本机环境本轮不重启。

#### 2.5.4 租约、唯一 owner 与 fencing

单个 replica 仍可能与旧 revision 短暂共存；任务级租约仅保护一项任务，也不能阻止两个 worker 同时领取不同任务。建议增加环境级唯一消费 owner，并保留资源任务租约：

- 领取需要 owner、generation、允许 release 和任务 CAS 同时成立。
- 后台续租核验上述身份及 deadline；已到期的 owner/任务不能自行复活。
- 每次新的外部副作用前重新核验并先持久化对应 `_in_flight` 阶段；阶段中发现失租就停止发起下一次调用。
- 写回/释放仍核验 owner、generation 和 operation ID；旧 worker 不能覆盖新结果。
- 只读轮询可以在确认旧执行者消失后恢复；结果不明的创建、停止/恢复、删除及 host 启动不能仅凭 lease 过期重发。

**数据库 fencing 无法撤回已经发给 Azure 的请求，也不能保证 Azure 外部副作用恰好一次。** 前一次请求可能仍在远端执行，甚至旧客户端恢复后才发出；没有证据表明 Azure 会强制校验本协议 generation。禁止把 DB 锁、续租或单副本描述为云端 exactly-once。

正常换版：旧 owner 明确释放、在途状态完成，发布方核验旧 revision/replica 已停止，然后才授权新版本消费。旧 owner 异常过期、身份冲突或旧实例状态不明：新 replica 可以健康 standby，但不自动抢占执行；保持 BLOCKED，告警并经人类核查/对账后明确转移 owner。

将来若要多消费者或自动失效接管，需要单独批准及外部幂等/恢复设计，不作为本次 PoC 捷径。

#### 2.5.5 drain 与关闭流程

用户本轮明确选择：**等待在途阶段最多 10 分钟，超时停止本次发布；保持维护，人工核查/对账后明确恢复。** 这是 drain 上限 600 秒，不是整个迁移/发布窗口上限。

建议发布步骤：

1. Environment 审批后登记唯一 release run ID，CAS 进入 `DRAINING`；API 拒绝新变更与新的 PAT 外部调用，worker 停止领取。授权状态清理 GET、刷新等有写入的入口也必须受控；仅真正只读列表可暂时保留。
2. 等待已登记 API/worker 当前阶段返回并落盘；queued/未来轮询保留。API 既有 PAT 调用结果由原 operation ID 完成，不取消请求后立即要求再次提交。
3. 持续核验持久活动和 owner 状态，最多 600 秒。需要对账、DB 不可核验或失租时不能因为计数为零/TTL 到期就通过。
4. 成功进入 `QUIESCED`，停止旧 worker，核验所有旧活动 revision 的实际 replica 为零；迁移前暂停 API 中所有业务写入，必要时完整停止旧 API。web 可展示静态维护页，不把 OAuth/业务 GET 当成天然只读。
5. 运行批准的 migration Job，核验明确 Succeeded/schema；发布固定 digest 的 web/API/worker。新 worker 可初始化并 standby，但维护尚未解除前不消费。
6. 确认实际镜像/协议/schema、唯一新 owner、健康和必要检查后，核验同一 release run ID/generation，再显式转回 `RUNNING`。不能在 shell `finally`/无条件清理中开放入口。

SIGTERM/SIGINT 处理与发布前置 drain 共用状态机：信号处理器只设置 stop flag，不在 handler 里做网络、DDL 或重新发操作；停止新领取，当前阶段受剩余时限约束，结果/未知标识落盘后释放 owner，再退出。异常退出应有失败状态，不能统一 exit 0。

SIGTERM 只是维护之外的最后保护，不是发布方故意在长任务中发信号的主要方案。SIGKILL/OOM/平台故障无法保证清理代码运行；保留已写 `_in_flight` 和活动登记，按未知结果恢复。

#### 2.5.6 阈值建议与验证约束

除 600 秒 drain 为用户决定外，下列均是**待批准、待实际验证的初始建议**，不是现有配置或性能承诺：

| 项目 | 候选 | 验证条件 |
| --- | --- | --- |
| 控制/依赖状态刷新 | 5 秒，快照超过 30 秒不得作为依赖正常证据 | 对正常循环、DB 断连和健康线程单独存活分别验证 |
| owner 和当前任务租约 | 120 秒，每 20 秒尝试续租 | 到期或 CAS 失败不续活；处理超过原 120 秒且仍在合法阶段 deadline 内不失租 |
| 当前执行阶段绝对 deadline | 初选 150 秒，发送调用及认证/读取共享剩余预算 | 按实测 host/网络修订；网络 read timeout 不能代替整体 deadline，超限停止副作用并进入受控故障 |
| ACA HTTP probes | period 10 秒、timeout 2 秒；startup 最多 10 次失败，liveness 3 次失败 | 精确检查失败计数、实际平台行为和合法长阶段不误判；ready 与 owner 权限独立 |
| ACA template 关闭宽限 | 初选 180 秒 | 实际 API/区域支持并读取验证，覆盖当前阶段结束和落盘；不是外部 Azure 调用完成保证 |
| 发布 drain | 最多 600 秒 | 超时发布失败、维护仍保持，未迁移或放开新消费 |

使用 monotonic 时间计算本机 elapsed/deadline，数据库时间及统一 UTC 策略计算分布式 lease，避免客户端时钟偏差和 MySQL timezone 转换造成假到期。需要设计真实的整体调用预算；不能启动一个不可取消的 Python 线程后谎称 deadline 到点即远端停止。若调用不能安全中断，超过预算保持未知结果、停止新执行，故障终止后也不自动接管重发。

官方 ARM `template.terminationGracePeriodSeconds` 默认 30 秒，属于实例关闭配置；不要与 probe 级别的同名 alpha 字段混用或把后者的范围当作前者支持保证。阶段 deadline、关闭宽限和 drain 是三个不同限制，不使用扩大单一 timeout 掩盖风险。

#### 2.5.7 超时对账与失败恢复

| 故障点 | 处理 |
| --- | --- |
| 尚未登记/发送外部请求 | 明确确认没有副作用后释放或保留原 queued，不创建新 operation ID |
| 请求已发送、响应未取得或未落盘 | 保留原 `_in_flight`、ID/阶段，标记结果未知；核查之前不重发 |
| 返回结果但失租/写回失败 | 原状态保留，告警；不能越过 generation 强写“完成” |
| API PAT `pat_credential_in_flight` 遗留 | 纳入发布核查，不等用户再次打开页面才发现；不保存/自动重新提交 PAT |
| drain 超过 600 秒或执行 Job 消失 | 当前发布失败，保持 BLOCKED/维护；不强杀后直接切新版本 |
| migration/新版本失败 | 不解除维护；仅在 schema/密钥/旧 digest 兼容、owner 安全且获得恢复决定后回退 |

只有“实际执行者已退出”和“旧外部请求结果已核实”分别成立才可恢复有副作用的执行。Azure 查不到资源不等于请求未发生；不以一次空列表或暂时 404 自动重新创建。

优先复用 `_needs_reconciliation`、现有 create 对账及持久阶段；停止/恢复/初始化/删除的通用管理员对账当前未实现，不假装已有自动接口。需要人工核查并记录恢复授权；扩展新的通用自动修复能力应另行定范围。

#### 2.5.8 对应实现和测试边界

本轮仅文档。后续最小相关改动预计涉及 [worker](../../backend/worker.py)、[models](../../backend/models.py)、[service](../../backend/service.py)、[API](../../backend/app.py)、显式迁移、云端探针与发布辅助命令；不改业务配额、授权门禁或引入新队列。

维护控制及唯一 owner 协议是新能力，须在第一次完整云端启动前就具备。原本机镜像/数据库本轮不操作；未来新版本本机迁移与兼容方案在正式设计中说明，不能让云端发布 Job 指向本机数据库。

后续验证至少包括：

1. 维护切换与 claim/API 活动登记的 MySQL 并发竞争：维护提交后无新的消费/直调准入。
2. 两个不同 revision、不同资源同时候选：至多一个 owner 能消费；standby 健康不会被错当消费授权。
3. 合法阶段超过原 120 秒：续租和结果有效；阶段超限/续租 CAS 失败时不再发新副作用、不复活过期租约。
4. drain 保留队列并完成当前阶段；600 秒超限、Job 中断、API PAT 遗留时发布失败且开关不自动恢复。
5. idle 卡死、合法长调用、健康线程单独活着、依赖短故障的 probes 状态区分。
6. SIGTERM、旧 replica 状态未知及 `_in_flight` 崩溃恢复：保持原操作并对账，外部 mutating call 不自动重复。
7. 新 schema/新版本失败与 stale release Job 恢复竞争：旧 run ID/generation 不得解除维护或覆盖状态。

复用现有失租/不重复创建测试，在原测试文件增加聚焦行为；MySQL 并发必须使用专用测试库，不能用 SQLite 并发结果替代托管 MySQL 证据。健康 HTTP、整体 deadline 和 ACA 关闭行为另行用授权环境验证，不通过真 PAT、真实费用或旧运行证据“补通过”。

对应 AC-03、AC-05、AC-06、AC-10 至 AC-12。阈值和协议仍待正式技术设计批准及独立验证。

### 2.6 范围内安全边界

所有 GitHub 账号可登录不代表可自动使用 Sandbox；保留管理员审批、所有者权限和 CSRF。完整迁移仅指当前实现的 PAT 路径和资源功能，当前 Device Flow 正式门禁仍关闭。

用户要求首次云端启动就启用完整现有功能：在先完成空库迁移、运行时权限及配置检查后，以 `APPROVAL_ONLY=false`、`PAT_ACTIVATION_AVAILABLE=true` 和常驻 worker 启动。`ACTIVATION_AVAILABLE` 的未验证 Device Flow 门禁仍关闭；首次发布不先采用审批-only 模式。

完整功能启用仍保留申请审批、所有者权限和指定测试 Group。首次启动与真实测试必须另行获准，PAT 仅由申请人在网站提交；不能因本轮选择而直接创建资源、自动批准申请或替用户提供 PAT。凭据不进入聊天、Actions、仓库或日志。

保持既有身份未自动核验、恢复、组级共享凭据等限制。公网 PoC 没有生产级准入/配额保证；以受控测试、预算及告警管理风险，不擅自改业务配额或宣称适合生产。

## 3. 手动验证（方向草案，待逐节完善）

### 3.1 准备与首次部署

1. 完成需求和技术方案审批；确认订阅名称/ID、区域、配额、资源清单、预算、独立测试 Group 与执行授权。
2. 建议 Bicep + Azure CLI：基础设施一次性受控创建；日常发布仅更新批准的应用版本。手动和 Actions 共用发布辅助逻辑，避免两套流程。
3. 本机后端测试、MySQL 8.4/TLS 集成、前端 build、云端代理和探针验证通过后，调用 azure-validate 并保存结果。
4. 构建 web/backend，固定 commit 和 digest，推送获准 ACR；创建网络、密钥引用、运行时身份及 migration Job。首次环境没有可回退的旧网站，启动顺序必须显式控制。
5. 在空库执行 Alembic Job，等待 Succeeded、核对 schema。不能只凭“Job 已提交”认定成功；失败或超时停止。
6. 用户选择首次启动完整功能：确认迁移成功、身份和密钥可用、独立 Group 正确后，启动 web/API/worker 并直接启用 PAT 路径。先检查实际版本、HTTPS、健康和 OAuth，再在同一次完整部署中验证申请、审批及获准单资源的 PAT/生命周期；若前置检查失败则不受理真实测试操作，按批准的维护/恢复策略处理。

本轮尚无 IaC/命令脚本，不提供可以直接创建付费资源的未经验证命令。

### 3.2 云端验收分层

| 层次 | 需要的实际证据 |
| --- | --- |
| 平台与网络 | 实际 web FQDN/TLS、API 外部访问拒绝、数据库公网拒绝、私网 DNS/TLS；实际运行镜像 digest |
| 数据库 | 空库迁移成功，当前 schema；部署期间不中断本机数据库；迁移失败阻断 |
| 网站 | 真实 GitHub OAuth、Secure Cookie/CSRF、申请与审批、所有者/管理员权限、双语和状态反馈 |
| worker | 常驻消费、正常长操作无误重启、drain、发布重叠/中断后的不重复变更与对账 |
| Sandbox | 获准单个资源的 PAT、创建、初始化、刷新、停止、恢复；实际客户端新建及继续会话 |
| 失败路径 | 审批拒绝、迁移失败/超时、探针失败、版本不匹配、发布失败和受控恢复 |

现有 [E2E fixture](../../tests/e2e/conftest.py) 限制到 `127.0.0.1:5189`，并拦截/模拟 API；它不能直接指向云端，也不能作为真实 OAuth/PAT/Sandbox 验收。保留原测试边界，另行设计明确授权的云端验收；不删除断言绕过。

业务验收记录与独立技术记录分开。资源删除和清理需要逐资源授权；测试失败不自动删除 Group 或共享资源。

对应 AC-01 至 AC-06、AC-12。

## 4. GitHub 自动发布（方向草案，待逐节完善）

### 4.1 触发与双审批

```text
PR -> 无云端发布身份的 CI -> PR 审批 -> 合并受保护 main
   -> 验证合并后的固定 SHA -> Environment 发布审批
   -> OIDC 登录 -> 构建/推送不可变镜像
   -> drain/必要备份 -> 显式迁移 Job -> 发布 revisions
   -> 实际版本及健康/功能检查 -> 成功或失败记录
```

- PR CI 触发 `pull_request`，发布触发 `push` 到 main；仅有 Approved review 或未合并 PR 不部署。
- `push: main` 本身也接收直接推送，**不是审批保证**。必须真正配置 main 的 PR reviews、required checks、更新后重新审批/最新变更审批、禁止绕过及强推。工作流 YAML 不能替代仓库保护设置。
- 发布 job 引用例如 `environment: azure-poc`，配置 Required reviewers、允许分支 main，以及可用的 prevent self-review / 禁止管理员 bypass。一次发布审批不是要求所有 listed reviewers 全部批准；若要多人全部签署需另行设计。
- 用户表示仓库已变 public，但查询仍为 PRIVATE。对 public 仓库可按官方能力设置 required reviewers；若仍是 private 且套餐不支持，则门禁阻塞，不能退化为直接发布或 `workflow_dispatch` 冒充人工审批。
- 公共仓库的 fork PR CI 不获得密钥或 Azure OIDC 发布权限；不使用 `pull_request_target` 检出不可信 PR 后执行其脚本。

对应 AC-07、AC-08。

### 4.2 身份与可重复发布

- 使用 GitHub OIDC + `azure/login`，发布 job 才获得 `id-token: write`；Azure 侧 federated credential 绑定目标仓库和 Environment。
- 不照抄旧的 `repo:<owner>/<repo>:environment:<name>` subject。当前 GitHub 对部分新仓库使用包含不可变 owner/repository ID 的格式，需核验真实 claim/配置；不输出 JWT 或 access token。
- 发布身份只获得镜像推送、指定应用更新和迁移 Job 的必要读取/启动/结果检查权限；初始 IaC/RBAC 不混在每次自动发布里。
- web/backend 以固定 commit SHA 标记并记录 digest，API/worker/迁移使用同一 backend digest；不部署 `latest`，不在审批后重新取浮动 main。
- 将 Action 固定到经核验的完整提交 SHA；PR 和合并后的内容都要验证，不能以 PR head 的旧证据替代合并版本。
- 未批准的 release job 不执行 ACR 推送、数据库迁移或应用更新。任何为发布新建的云端操作都在第二道门禁之后。

### 4.3 串行、失败与首次验证

- 同一环境的破坏性发布步骤必须串行；不设置取消运行中的迁移/部署。GitHub concurrency 可能合并待运行请求，需确认是只发布最新候选还是每个合并版本都发布。
- 等待每个 migration execution 和目标 revision 的明确完成状态。超时和失败必须失败结束，不吞错误、不 `continue-on-error` 伪造成功。
- 无需变更时的迁移也核对 schema；涉及不兼容变更采用批准的维护窗口和旧 worker drain。
- 部署结果记录 release commit、digests、job execution、revisions、环境 URL、审批记录和检查结论，不上传请求体、凭据、数据库内容或未脱敏运行证据。
- 第一次正式启用 Actions 前验证：未合并 PR、不通过 CI、拒绝发布审批、正确审批、发布失败、重跑和回退各自行为。
- 可按需提供手动触发同一固定 main 候选的入口，但仍经过相同 Environment 审批，且不得用任意 SHA 绕过 PR。

对应 AC-09 至 AC-11。

## 5. 恢复、风险及待决策

### 5.1 应用恢复不等于数据库恢复

PoC 初选 single revision mode，先追求明确、可验证的更新，而不引入复杂流量分配。新 revision 健康失败可以保留旧流量，但不能保证 web/API/worker 三应用原子更新。

每次发布记录上一组已知可用 digests、revisions、schema 和密钥兼容条件。恢复优先重新部署上一组固定 digest；只有 schema 与旧程序兼容时才能直接恢复应用。

- MySQL/Alembic 迁移不因为切回 ACA revision 自动回退。
- 优先兼容性扩展迁移；破坏性变更需要单独备份/恢复、停机和批准。
- 恢复数据库可能丢失迁移后新写入，必须先暂停写入、明确恢复点并取得批准。
- 已向 Sandbox 发出的变更不会随网站恢复撤销；仍按持久化状态和 Azure 实际结果对账，不能盲目重试创建。

### 5.2 主要风险和下一步

| 风险 | 处理/剩余决定 |
| --- | --- |
| GitHub public 声明与读取不一致 | 启用门禁前核验实际状态及设置，不能提前写“已配置审批” |
| worker 长任务、租约和 rollout | 见 2.5 的 HTTP 健康、600 秒 drain、持久控制/owner 和失败关闭方案；待正式设计批准与实际验证 |
| API、worker、迁移 TLS 不一致 | 统一连接策略并用实际托管 MySQL 验证 |
| PAT 和 Sandbox 身份/恢复限制 | 独立 Group、单资源获准验证，未验证项保留；不宣称生产安全 |
| 公网用户与费用 | 保留申请审批，确认预算/告警和受控验证范围，不擅自引入业务配额 |
| 新库与本机混淆 | 配置、身份、数据库和 Group 分离；本机不动 |
| 多应用非原子发布/不兼容迁移 | 维护窗口、固定版本清单及数据库恢复批准 |
| 可观测性泄露 | 首期使用脱敏平台/应用日志；App Insights/APM 如需启用需明确禁采请求体及敏感查询 |

本轮已细化第 2.5 节，用户已选择 600 秒 drain 和未知结果失败关闭；其余控制协议、探针/阶段/关闭阈值是建议，完整 AC 和方案仍待批准。下一步审阅该节并明确实现契约，再完善手动验证和发布脚本。读者验证尚未执行，本轮不自动进入实施或资源创建。r3 增量分析已通过 Issue 阶段评论同步。

### 5.3 官方能力依据

以下为 2026-11-26 查询的公开官方文档；区域、套餐、API 和 quota 仍需部署前复核。

- Source: [ACA ingress、TLS 和代理头](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview)。
- Source: [ACA HTTP/TCP probes，exec 不支持](https://learn.microsoft.com/en-us/azure/container-apps/health-probes)。
- Source: [ACA ARM template 和实例关闭宽限，2025-07-01](https://learn.microsoft.com/en-us/azure/templates/microsoft.app/2025-07-01/containerapps)。本轮核验到 template 字段默认 30 秒；实施时仍核对所选 API/区域，不能以 Q&A 或 probe 同名字段代替。
- Source: [ACA Jobs 与执行权限](https://learn.microsoft.com/en-us/azure/container-apps/jobs)。
- Source: [ACA revisions 和单/多 revision 模式](https://learn.microsoft.com/en-us/azure/container-apps/revisions)。
- Source: [ACA Managed Identity](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)。
- Source: [ACA GitHub Actions 发布](https://learn.microsoft.com/en-us/azure/container-apps/github-actions)。
- Source: [MySQL 版本支持，8.4 GA](https://learn.microsoft.com/en-us/azure/mysql/concepts-version-policy)。
- Source: [MySQL TLS 连接](https://learn.microsoft.com/en-us/azure/mysql/security/security-tls-how-to-connect)。
- Source: [GitHub Environment 审批、分支和可用性](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)。
- Source: [GitHub main 保护及 PR reviews](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)。
- Source: [GitHub OIDC 到 Azure 与新仓库 subject](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure)。

官方文档搜索专用服务本轮不可发现，以上能力通过官方站点直接读取核验；一次 MySQL 旧 URL 返回 404，随后改用有效的版本支持官方页面，不将失败查询当作无支持。
