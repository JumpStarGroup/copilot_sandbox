# 平台 ACA 云部署与审批后自动发布需求

## 1. 元信息与阶段

- 任务：`aca-cloud-deployment`；修订：r6，2026-12-01。本次按明确表单批准拆分首次上线与后续自动升级；云端秘密仍用 ACA Secrets，云端写入仍由用户执行。
- 关联 Issue：[DevOps-zhuang/copilot_sandbox#1](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1)；由用户提交创建表单，已通过 MCP 核验。
- 阶段同步：[初稿阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7184796112)；MCP 返回评论 ID `7184796112`，本机已记录。
- r2 增量同步：[架构实现取舍评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7184847815)；MCP 返回评论 ID `7184847815`，本机已记录。
- r3 增量同步：[worker 维护机制评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185114807)；MCP 返回评论 ID `7185114807`，本机已记录。
- 工作目录：`C:\source\copilot_sandbox`；分支：`feat/aca-cloud-deployment`。
- 输入版本：产品基线 `790e13e`；本轮仅新增未提交的方案文档。
- 阶段：用户明确批准 r3 需求及方案，进入开发输入核对。批准不代表实现、独立技术验证、业务接受或云端执行批准。
- 复杂度：复杂。涉及平台部署拓扑、网络、数据库连接、身份、迁移及发布门禁，需要独立技术设计批准。
- 本机输入：[README](../../README.md)、[原设计](../design.md)、[四角色规范](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)。
- 方案：[ACA 云部署初稿](../design/design-aca-cloud-deployment.md)；准备状态：[Azure 计划](../../.azure/plan.md)。

## 2. 背景与价值

现有网站在本机 Compose 运行，Azure 只承载被管理的 Sandbox。原设计明确不交付平台自身的 ACA 部署；本任务扩展这一范围，不表示原有功能或授权门禁已重新验收。

目标是先完成受控云端 PoC 和手动验收，再使审批合并到 main 的版本通过第二道发布审批自动部署，减少重复手工操作，同时保留可审计的版本、失败和恢复记录。

## 3. 本轮已确认决定

以下来源均为本轮用户表单回答，不等同于完整技术设计批准或部署许可。

| 项目 | 确认内容 |
| --- | --- |
| 任务跟踪 | 授权查重并登记：复用或新建一个 Issue，并同步阶段评论 |
| 产物 | 本机 docs 和 `.azure/plan.md`；采用逐节协作与读者验证 |
| 环境 | 受控 PoC，少量用户、低并发，优先低成本 |
| 功能 | 迁移完整现有功能，包括 PAT 激活和 Sandbox 生命周期 |
| 数据 | 新建空库；保留本机数据库不动 |
| HTTPS | 使用 ACA 默认域名及平台 TLS，无需单独配置网站证书 |
| 用户 | 默认所有 GitHub 账号可登录，在申请审批时控制资源交付 |
| 发布 | PR 审批并合并 main 后，还需要 GitHub Environment 发布审批 |
| 架构 | 三个 ACA：web、api、worker；托管 MySQL 私网连接和环境内迁移 Job |
| 云上下文 | 订阅、区域部署前确认；网站和数据库同区域，使用独立测试 Sandbox Group |
| 工作分支 | 授权从 main 创建 `feat/aca-cloud-deployment`；不提交、不推送 |
| 版本更新 | 接受短维护窗口，优先简单可靠；维护时限和 drain 实现尚待技术设计 |
| 数据库鉴权 | 独立业务账户、独立迁移 DDL 账户；2026-12-01 用户要求将连接串改存各自 App/Job 的 ACA 原生 Secrets，不再依赖 Key Vault |
| 首次启动 | 用户选择“首次启动就启用完整功能”；不先以审批-only 模式上线，完整现有功能含 PAT/worker，不扩展 Device Flow |
| drain 上限 | 用户选择等待在途执行阶段最多 10 分钟（600 秒），超时停止本次发布；不是整个发布窗口时长 |
| 未知结果恢复 | 用户选择保持维护、人工核查/对账后明确恢复；不强杀后自动接管、不因租约过期自动重发 |

用户表示仓库已改为 public，但本轮后续 `gh repo view` 仍返回 PRIVATE。记录两者差异，自动发布启用前必须读取并核验实际 public 状态及 Environment required reviewers，不能将声明代替配置证据。

## 4. 范围与非目标

### r6 首次上线阶段批准

2026-12-01 用户表单选择 `first-deployment`：本轮先用现有 Alembic 创建业务表，首次部署完整 API、worker、web，保留 PAT 功能，不启用 Device Flow。维护/排空/恢复和 GitHub Actions 双审批后续实现，不再作为首次空库迁移的前置；后续 AC-06 升级部分及 AC-07/08/11 不因此算通过或取消。

首发脚本必须拒绝更新已有应用或自动重跑有执行历史的迁移；不提供强制覆盖选项。已有执行失败/超时或部分部署须核对后人工处理。明确记录云端配置位置和每应用/Job 的配置分配，不读取、上传或自动转换本机 `.env`，不改动本机服务。授权仅本地实现、验证及跟踪，用户继续执行云端写入。

### 包含

- 云端网站、API、worker、新数据库、镜像仓库及必要网络/身份/密钥/日志。
- 云端 OAuth 回调、HTTPS Cookie、私网数据库 TLS、显式迁移、健康检查。
- 手动验证网站及真实 PAT/Sandbox 流程，并核验客户端会话。
- PR CI、main 保护和 GitHub Environment 第二道人工审批。
- 固定提交和镜像 digest 的发布、失败停止、应用恢复与数据库恢复边界。

### 不包含

- 本轮直接实现、部署、推送、设置仓库规则或修改 Azure RBAC。
- 迁移、删除或修改本机数据、共享服务和既有 Sandbox。
- 改用其他数据库、引入 Redis/Celery、开放 VS Code Sandbox 申请。
- 开放当前未验证的 Device Flow，自动替代用户 PAT 或共享用户身份。
- 自定义域名、上传网站 TLS 证书、多区域、生产级高可用承诺。
- 自动授予 Enterprise 用户准入限制、业务配额或自动清理失败 Sandbox。

## 5. 已批准的验收基线（r3）

| AC | 可核验标准 |
| --- | --- |
| AC-01 | web 使用 ACA 默认域名提供有效 HTTPS；容器不依赖网站证书挂载；云端 `PUBLIC_BASE_URL` 为该 HTTPS origin，Cookie Secure 开启；登录、CSRF 和权限行为保持一致。 |
| AC-02 | 只有 web 有公网入口；API 只能从授权的环境内路径访问，worker 无 ingress；数据库禁止公网连接，API/worker/迁移 Job 经私网和已校验证书的 TLS 连接。 |
| AC-03 | 云端数据库从空库显式迁移到当前 Alembic head；Job 的目标镜像和执行结果可追踪；失败或超时不启动候选发布，不修改本机数据库。 |
| AC-04 | GitHub 登录、申请、审批、管理员/所有者权限、双语界面和相关状态反馈通过云端验证；任意 GitHub 登录不代表资源已经获批或已经就绪。 |
| AC-05 | 在另行批准的独立 Group 内，以获准单个资源验证 PAT、创建、初始化、刷新、停止、恢复及客户端创建/继续会话；删除验证及残留清理由人类单独授权。未验证的身份隔离和恢复项明确保留，不宣称生产就绪。 |
| AC-06 | worker 不因无 HTTP 流量缩到零；长任务期间健康检查不错误重启；更新时不再领取新任务，处理中任务按设计完成或进入明确对账状态；旧新 worker 不因发布重叠重复执行外部变更。 |
| AC-07 | main 要求 PR 审批和必需 CI，不允许未审批的直接推送绕过；仅批准而未合并的 PR 不触发云端发布，PR CI 无云端发布身份。 |
| AC-08 | main 的发布 job 引用受保护的 GitHub Environment；未经发布审批不执行镜像推送、迁移或部署；拒绝审批不发布；Environment 仅允许 main 并按实际能力禁止自审批与绕过。 |
| AC-09 | 通过 OIDC 使用短期部署身份，不保存长期 Azure client secret；运行时身份与部署身份分离；应用密钥不进入源码、镜像、请求日志或 Actions 输出。 |
| AC-10 | 发布记录包含固定 commit SHA、web/backend 镜像 digest、迁移执行、ACA revisions 和部署后检查；失败运行必须失败结束。应用回退不自动倒退数据库；不兼容迁移有独立的备份、恢复及停机批准。 |
| AC-11 | 同一环境的发布串行，运行中的迁移/部署不被新提交直接取消；检查重跑、审批被拒、健康失败和恢复路径；手动验证与 Actions 使用相同受控发布逻辑。 |
| AC-12 | 现有本机运行配置及数据库保留；应用技术验证、人类业务接受和 Azure 环境批准分别留证；公开源码不等于公开密钥或运行证据。 |

### AC-06 细化草案

- AC-06a：维护提交后，worker 新领取和 API 新 PAT 直调不得通过准入；并发竞争用 MySQL 事务验证，不仅测试一个进程内开关。
- AC-06b：正常 drain 完成当前阶段并保存检查点，保留未完成队列；最多等待 600 秒，超时发布失败且维护不自行解除。
- AC-06c：新旧 revision 可以健康共存，但至多一个获得消费准入；单副本、HTTP 200 和租约过期均不能替代唯一 owner/结果核实。
- AC-06d：健康检查区分 idle 卡死、合法长阶段、依赖故障和 standby；探针不访问 Azure，不用续租线程心跳假装业务正常。
- AC-06e：合法长阶段有效续租，失租后不再发新副作用、不覆盖新 owner；请求已发送但结果未知时保留原 ID/阶段并对账，不重发创建、删除或 host 启动。
- AC-06f：Actions/SIGTERM/故障恢复明确留证，stale run ID/generation 不能开放维护；迁移前确认在途归零和旧执行者退出。

用户本轮明确批准 r3 需求及方案，以上构成开发验收基线；其中参数仍需真实验证，不声明现有实现或技术验证通过。技术细节见方案第 2.5 节。

## 6. 未决事项与授权

### 实施前

- 完整需求 AC 确认、独立技术设计批准；逐节审阅和读者验证尚未完成。
- 方案第 2.5 节提出的持久控制、活动登记、唯一 owner/generation、续租、整体 deadline 和 HTTP probes 的实现及验证契约。
- 基础设施工具、实际文件清单、迁移兼容策略、维护窗口时限和发布串行机制。
- 首次完整启动前置检查、真实操作入口开放与失败恢复条件；不把“启用完整功能”当作执行真实资源或部署的授权。
- 仓库 public 状态、main 规则和 required reviewers 实际能力。

### 云端操作前

- 订阅名称及 ID、区域与配额、资源命名、月预算和日志保留。
- 独立 Sandbox Group、镜像、运行时数据面权限和网络出站。
- 云端独立 OAuth 应用/回调、管理员列表和密钥安全注入方式。
- PR 审批者和发布审批者；首次资源创建、身份/RBAC、发布执行权限。

### 验收与恢复前

- 受控 PAT 测试资源、客户端版本、人工连接证据和数据恢复目标。
- 是否需要验证删除；测试残留清理逐资源授权，不默认删除资源组。

## 7. Issue 查重及交接

本轮通过 GitHub MCP 在 `DevOps-zhuang/copilot_sandbox` 按“Azure Container Apps 网站云端部署 GitHub Actions 自动发布 CI CD 审批”查找，返回零结果且 `incomplete_results=false`；另外列举开放及关闭 Issue，返回 `totalCount=0`、`hasNextPage=false`。当前已检查范围无复用候选，具备登记一个 Issue 的授权。

用户提交创建表单后，已登记 Issue #1；本轮通过 MCP 读取核验其开放状态、正文范围和空评论列表，并回写本机关联，没有另建 Issue 或更新正文。初稿阶段评论已同步，实际 URL/ID 见元信息。

后续再次读取仓库可见性仍返回 PRIVATE；public 状态与 Environment 发布审批能力继续作为启用前核验项。

下一动作是逐节审阅，不自动进入 Architect、Dev、Test 或发布。范围选择、方案批准和云端执行批准必须区分。

r2 三项新决定已保存本机并通过增量阶段评论同步，实际 URL/ID 见元信息；未覆盖既有 Issue 正文或历史评论。

r3 静态分析及用户 600 秒 drain/失败关闭决定已保存本机并同步增量阶段评论，实际 URL/ID 见元信息。

### r4 批准及开发范围

- 本轮批准、条件就绪及 TLS 实施/验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185490337)，ID `7185490337`。
- 批准来源：本轮用户表单选择“批准当前 r3 需求和方案：先完成开发就绪检查，再开始本地实现；暂不创建或部署云资源”。
- 实际目标：用户给出并在显示实际订阅名后确认订阅 `66891254-8e6d-4508-8f5d-ff450c6f7194` 和 `southeastasia`。
- 用户说明仅订阅/权限准备好；只读核验区域和 provider，不创建、登记 provider、修改 RBAC 或部署。预算和资源执行审批属于后续环境准备，不作为合成数据本地实现的阻塞。
- 完整方案的读者验证、独立技术测试、业务接受及云端执行仍需真实留证，不与需求/设计批准混同。
- Dev 输入核对和实现记录见 [Dev 文档](../development/dev-aca-cloud-deployment.md)。

### r5 密钥配置变更批准

- 来源：2026-12-01 用户明确说明组织策略使 Key Vault 无法继续使用，要求测试系统改为 ACA Secrets 并继续实现；覆盖旧密钥存储决定，不视为解除组织限制或授予云端写入权限。
- ACA 原生 Secrets 经 `secretRef` 注入进程；管理员凭据只进入一次性初始化 Job，API/worker 仅持有应用账号，迁移 Job 仅持有迁移账号。仍不得将秘密写进源码、镜像、明文参数文件、命令参数和日志。
- App/Job 之间的秘密不自动共享，分别配置；初始化成功后人工清理临时 Job 及其秘密，两个账号连接串需长期私下保存。失败/未知结果不盲目重跑，不自动删除 Vault 或修改组织策略。
- 适用 AC-02/03/09/12；私网 TLS、账号权限和其他业务/发布门禁不变。本轮实现与验证记录在既有 Dev 文档。
