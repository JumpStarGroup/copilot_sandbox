# 平台 ACA 云部署设计

## r13：首次遗留环境接入也通过 GitHub Actions（已批准）

### 0. 状态、范围与依据

- **状态**：r13，2026-12-14，`SDLCRole_Architect`；本版设计已获人类批准，一次性例外已获用户确认，PM 尚需将该业务补充记录至需求文档。原 r12 的批准和普通发布设计保留；r13 只在首次接入时补充本节，不修改 r16 已确认的日常发布触发、审批和目标。具体实施清单由 Dev 负责。
- **用户决定与批准依据**：2026-12-14 17:40 +08:00 同意立即安排可停站的维护窗口；17:43 明确当前无真实用户、可以停止服务，并要求通过 GitHub Actions 发布和更新，不用客户端直接执行部署脚本；随后请求补齐方案。2026-12-14 17:56 +08:00，本对话用户明确表示“批准设计！允许首次创建 keepalive App 等一次性例外！请告诉我具体步骤，我来创建！”，批准范围为本节 r13 内容并确认下述一次性业务例外。批准人以本对话用户为准，未提供姓名；这是设计批准和业务范围决定，不证明无在途操作，也不替代环境发布、资源级角色授权及 Git 提交/推送/PR 等分别需要的授权。窗口实施时间须在方案完成后重新确认有效。
- **已核实输入**：[需求 r16](../requirements/req-aca-cloud-deployment.md)、本文件 r12、[Dev 记录](../development/dev-aca-cloud-deployment.md#2026-12-14现网只读预检结果)、[Test 报告](../testing/test-aca-cloud-deployment.md)和 [#1 最新进展](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694255653)。2026-12-14 的 `main` 为 `b2e4ffe7729720ceb2a0e33bf17d092c42194f79`：正式入口未启用；现网是 API/worker/web 三 App、schema `0004_pat_credential`，目标迁移 head `0009_keepalive_rules`。10:15 +08:00 的只读预检未发现所查表列/在途异常，**不是当前状态或完整结构证明**。GitHub `aca-test` 仅有 Environment ID 变量、11 个发布 Secret 缺失，仓库 OIDC 仍是默认；运行时/订阅/RBAC 和日志能力须执行前再次核验。
- **业务补充已由用户确认，待 PM 回写**：为满足“首次也由 Actions 完成”，允许一次性接入流程在该测试环境创建**一个独立 keepalive App 及其必要专用身份/配置**、初始化两张门禁表、将既有 schema 迁移至候选 head、调整 worker 就绪探针和 web 扩缩容，完成后立即撤销其额外建资源权限；该一次性准备例外不改变 r16 的**普通 Release 不新建资源/不改 Secrets/网络**。首次 Release 就是候选版本，不另造“已发布但不部署”的假 Release；维护允许不可用，不额外备份，不操作用户 Sandbox 生命周期。该范围涉及真实基础设施与权限，交 PM 记录用户的业务确认；本节设计已获人类批准，二者均不是环境发布审批。
- 沿用工作目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`、分支 `agents/aca-actions-existing-env` 和 Issue #1；草案摘要及[批准状态](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694618341)均已同步并读回，保留未提交 Dev/Test 本机记录。本节未写产品代码、未修改 Azure/GitHub 设置或触发运行。

### 1. 两个阶段、同一种正式 Release 入口

| 阶段 | 入口与结果 | 硬边界 |
| --- | --- | --- |
| 一次性 bootstrap | 启用期间唯一的 `release: published` caller 固定调用**独立的受信 bootstrap 工作流完整 SHA**。只接受预先获准的一个正式版本和候选；校验 CI 后进入人工审批，运行一次性环境准备、迁移和四 App 发布。Actions 成功且读回四 App/数据库才标本次 Release 已部署。 | 与普通工作流不可同时接收同一事件；其他 Tag、草稿、预发布、普通 main 合并、单独 Tag、编辑说明和未审批 run 不部署。不能把普通发布的四 App 检查改成可缺省。 |
| 日常 release | bootstrap 成功并完成收尾后，按受保护 PR 将 caller 固定切到已审阅的 `aca-release-trusted.yml` 完整 SHA，撤销 bootstrap 联合信任和额外权限；之后更高版本正式 Release 走原 r12。 | 不重放首个 Release；新 Release 才触发日常发布。失败/未完成不切换 caller，不靠改 Tag、重建镜像或开放第二写入入口恢复。 |

首次建议版本 `v0.1.0`；由发布人先确认尚未占用并在受保护源码中固定，实际应按已存在版本单调递增，**不能覆盖已存在 Tag/不可变 Release**。受信代码预先固定唯一允许版本和迁移目标；候选 main commit 在 Release 事件中解析、绑定和反复校验，不能在先合入的受信代码中硬编码尚未生成的后续 commit。`Mode: maintenance`/窗口须与获准计划一致；只有指定唯一版本可执行 bootstrap。首次候选为**包含 bootstrap 实现并通过 main push CI 的合入提交**，不能把当前 `b2e4ffe…` 想象成已有 bootstrap 实现。Release 附注沿用 §B 的 Features/Fixes/Migration and downtime 和源/目标 schema、UTC 窗口；版本固定为一次性受信代码的预审设置，绝不允许发布者在输入中指定脚本、云端目标或任意命令。

2026-12-14 17:59 +08:00，用户报告已检查组织仓库的 Tags 页面，当前没有任何 Tag。沿用 `v0.1.0` 作为首次发布的拟用版本；这不是创建 Tag 或 Release 的授权。实际发布前须再次检查版本未占用，并核对 Tag 指向包含已启用首次发布入口且通过 main push CI 的候选提交。

**固定工作流的自引用顺序**：先在受保护 PR 合入 bootstrap **可复用工作流、脚本和不活动 caller 模板**，得完整 SHA `B`；CI 对将要发布的候选实际 push 成功。由获准管理员建立只信任 `B` 的临时联合凭据；再经独立 PR 将唯一 bootstrap caller 的 `uses` 固定为 `B`，确认该 caller 已在正式 Release 所指候选提交中且普通 caller 不存在/不活动。这个第二次合入得到候选 `C`；检查 `C` 的 main push CI，不把 `B` 的 CI 当作 `C` 的证据。先完成配置和候选审查，再发布指向 `C` 的唯一正式 Release。Bootstrap 的 Azure 权限来自固定 `B`，构建上下文来自 `C`；不从候选执行拿到 Azure token 的脚本。Bootstrap 完毕后另经 PR 固定普通 caller 的受信 SHA `R`，建立并核验仅信任 `R` 的日常凭据、撤掉 `B` 的凭据和 bootstrap caller 后方可日常发布。**不可在 Release 等待审批或运行期间更改任何 caller/信任/Secret**。

两种工作流使用同一个环境级并发组 `aca-test-release`、`cancel-in-progress: false`；排队不是 Azure 锁。切换期独立核查没有并行手动部署或其他写入路径；环境管理员限制人工改动并对账在途 ARM/Job。正常运行的序列化和版本水位仍按 §D，不因 bootstrap 增加长期分支。

### 2. 身份、审批和一次性配置

1. **GitHub 人工路径**：发布者在正式 Release 说明中提交变更、停机影响、`0004_pat_credential -> 0009_keepalive_rules`（或运行前重新核实后的精确源/目标）及 UTC 窗口。只读 candidate job 沿用 [`release_gate.py`](../../scripts/azure/release_gate.py) 的 Release ID、不可变 Tag、commit、受保护 main 祖先与该 commit 的可信 CI 实际 jobs 校验，并核对 bootstrap allowlist。`aca-test` 环境继续仅允许 `v*`，具名 reviewers、禁止自批及管理员绕过；批准前无 Azure token、构建/推送、Job 或云端变更。执行前及审批后重核候选、窗口和 `approve <run>/<attempt>`，重跑不能复用旧 attempt 的批准；部署后摘要公开 Tag/SHA、digest、阶段、schema 与结果，不公开资源 ID/主机名/业务数据。
2. **bootstrap 专用联合身份**：独立于日常发布身份，只接受 GitHub OIDC 的真实 subject（repo、`environment:aca-test`、`event_name:release`、固定 `job_workflow_ref@B`），issuer `https://token.actions.githubusercontent.com`、audience `api://AzureADTokenExchange`；按 §B 固定 Action/脚本，不用长期 client secret，不接收任意目标/SQL/镜像/命令。只在受保护 job 取 token，按本机白名单、资源类别、同订阅/Environment、执行回执再校验；审批/rerun 与 claim 格式先用隔离演练验证，不能伪造 token 证据。
3. **真实权限范围及例外**：已有三 App、迁移 Job、web tag、目标 ACR/日志按 §E 限于明确资源；一次性建立独立 keepalive App 时，Azure 可能要求资源组级 `Microsoft.App/containerApps/write`、Environment join 和托管身份 assign，**不能声称这些权限只作用于尚不存在的单一资源**。实施前由 Azure 管理员提供经审阅的自定义角色和最小作用域，限定测试资源组、许可类型及必要 join/assign；若 Azure 能用受验证的 Policy/条件限制名称，则实际验证拒绝其他目标，否则必须向环境负责人明确该更大影响面并获单独批准。Bootstrap 信任、角色权限有界且完成/失败处置后撤除；不得授予资源组 Contributor、身份授权管理、Sandbox 数据面、MySQL 管理或长期凭据。必要权限不足则阻断，不扩大权限自动重试。
4. **keepalive 身份和运行时数据库 Secret**：独立 keepalive 使用专用托管身份和仅目标 ACR 的拉取权限；实际 Sandbox Group 数据面权限及开启派发须另行审批和验证，初始化阶段默认 `CONDITIONAL_KEEPALIVE_ENABLED=false`，不发 Sandbox 命令。r16 期望最终获准后默认开启；尚未获准/未验证之前保持关闭，不得把关闭状态谎报为 AC-12 已通过。
5. **敏感值不进入 GitHub**：现有 API/worker 的 ACA Secrets 不复制到 runner、不调用其 `listSecrets`、不放 GitHub Secret 或日志。一次性流程先在获批目标创建**无 ingress、无业务 Secret 引用、零副本**的 keepalive 外壳，验证零副本且无运行中的创建操作；若不能证明零副本，停止并对账，不继续。环境管理员在 Azure Portal 的该新 App 内通过安全界面单独设置 `app-database-url`（同一已核验应用账号/目标，TLS；不发给助手、Issue、Actions 或放 `.env`），只设置 Secret 本身；随后通过受保护 job 的第二个人工审批继续，Actions 才引用该 Secret、注入门闩与配置并启动候选。外壳创建和最终启动均是 Actions 操作；Portal 安全注入是**一次性环境凭据准备，不是手工发布或本地部署**。需 Dev 在隔离 ACA 验证“无 ingress、最小副本 0、无触发器”外壳不会启动代码；不满足则停用此方案，不用无认证/模拟凭据凑就绪。第二审批可使用独立的受保护 Environment 或同等每次 run/attempt 可验证的 GitHub 原生保护；`aca-test` 仍受第一审批和唯一 `v*` 策略约束。实际两个 Environment 的 OIDC `context` 不同，**仅有获批云端写入的 job 可用 bootstrap 身份**，第二处发 token 时须单独按其真实 context 设精确联合凭据并验证，不能用匹配任意 Environment 的回退信任。审批者不得是发布者/触发者。
6. 后续按 §C.1 在 `aca-test` 配齐 1 个 Variable 和 11 个日常发布 Secrets；首期 bootstrap 如需不同身份/subject，使用单独的受保护 Environment secrets，固定字段且禁止仓库/组织同名回退；所有资源 ID 和主机名只从已获准专用配置取值，不在公开摘要中披露。GitHub Environment 设定、Azure RBAC/身份、Secret 录入、caller PR、Release、审批和实际部署均分别留存对应的人类授权；无需将数据库密码提供给 Actions。

### 3. 执行协议：可中断、可对账，不先中断在途业务

以下为计划，不是已执行证据；各 ARM/Job 前后要记录 run、attempt、固定候选 SHA、资源受限执行 ID、操作阶段和结果；只允许一个执行，结果不明即停止。**先准备再停站**：在任何停站前，审查四 App 候选镜像构建、digest、keepalive 外壳/身份/Secret 就绪、迁移 Job 模板与日志权限、源版本、受保护入口及维护预算；任何条件未满足时保持旧站在线。保留现有三 App 每个已核对 digest/revision、路由、scale 和非秘密配置的受限恢复证据；不导出 Secrets。

1. **初检与锁定**：先验证现场恰为获准的三 App、独立 keepalive 外壳未运行、所有 App 及 Job 同 Environment/订阅且目标互异；Job 原生 `migration-database-url`、单独 pull identity、Manual、1/1、重试 0、≤600 秒（复用现有 Job 的 execution-template 覆盖，不执行其默认 `cloud_first migrate`）。确认单一运行写入路径、所有客户端/管理员/定时任务和直连数据库者清单，保护其不并行启动；权限/清单不完整即阻断。执行阶段前在 web 资源单独 `bootstrap-checkpoint` tag 上条件创建（保留其他 tags、读回、拒绝预存不明值），保存协议、Release ID/Tag/SHA、原始 run/attempt、当前阶段与摘要哈希；固定的完整镜像清单和原有三 App 基线存于有校验哈希、原 run 绑定的不可变 Actions artifact。tag/清单只放脱敏标识和 digest，不放主机/业务记录/秘密；初检读取不到、并发变化、已有未知检查点均阻断。每次改变云端/Job 前先条件记录阶段并读回，回包未知按已发生处理。实施前须证明实际 ARM 写入可提供条件更新，或通过经验证的环境级锁与唯一写入权限实现同等互斥；单纯“读取后 Merge 再读回”不是原子锁，不能假定 tag API 支持 ETag。
2. **旧版封流和排空（不能由新门闩伪装）**：先依据旧版本真实部署 digest 对照受审源码和现网请求路径，识别所有写入口（含内部 API、OAuth 回调、后台/管理员和直接 MySQL 客户端），由环境负责人确认仅存在已控制的调用者；禁止发布期另行启动旧 Job 或并行部署。Actions 对已有入口应用受审的维护阻断措施，返回明确 503 或不可达，验证外部及每个内部调用路径不能接收新工作；**仅停止 web 不证明 API 停写**。旧 worker 在此期间保持运行以完成已经受理的任务；使用同环境一次性、固定镜像的受限只读 Job 复查 `0004` 结构/版本、普通 operation、全部租约和待对账，按真实旧版本逐类列出需要外部终态的操作，并以被核验的审计/服务证据或人工对账证明每项终结。计数为 0、用户说无使用者、单次快照、固定等待时间、租约过期均不能单独证明 API 同步外部请求/后台远端调用结束。
3. **具体失败门槛**：现有旧 API 不登记本设计的 `aca_release_inflight`，旧 worker 亦未证实 graceful drain。若无法证明确切旧 digest 对应代码可观察所有在途请求、入口阻断覆盖了直连且每个异步外部操作已结束，则在不杀任务、不迁移、不创建门闩条件下明确 `legacy_drain_unproven` 并结束；恢复入口/旧服务只在对应操作结果已核验后进行。**技术验证的缺口不得以“没有真实用户”或延时替代**。需要时另设计并先部署与 `0004` 兼容、可观测的过渡接入/排空机制；该额外开发与范围交 PM/人类确认，不在本草案假定已经存在。无人能证明则本次 bootstrap 不可执行。
4. **停机复核与门闩**：在独立证明排空后，Actions 依次停止 web、API、worker，逐一等待 ARM 终态，读取全部活动/历史 revision/replica 的完整分页，确认 `Stopped` 且旧副本均为零，拒绝遗漏字段、未知操作、非零副本或外部写入者未隔离。重新运行绑定本 attempt 的只读 Job 核对 `0004` 源结构、所有在途/租约/待对账和控制表缺失；对比获准镜像和目标；任一不符不做 DDL。仅全部满足后，由单次受信 Job 执行审阅的[门禁建表 SQL](../../infra/aca-release-gate.sql)，验证两表引擎和单例；MySQL DDL 隐式提交，任一结果未知/部分表不自动重建。SQL 初值为 `open`，此时只靠所有旧进程已停、外部写入者隔离和新进程未启动保证无业务写入；随后使用该次 run/候选 owner 执行 `drain → fence`，读回 `fenced`。在此之前新表本身不构成旧代码的停写证据。
5. **迁移并恢复**：启动固定候选 backend digest 的 `backend.cloud_release upgrade`，在同一 MySQL 连接内用 advisory lock 重核源/目标、`fenced` owner、结构和在途，执行到明确 `0009_keepalive_rules` 并读回迁移终态/必要结构。原始 `0005`/`0006` 包含回填，`0007` 清理旧二维码密文；无数据删除或迁移副作用的假设不得替代脚本审核。若迁移失败/结果未知或 DDL 部分成功，保持入口不可达且门闩关闭，先核查真实 Job 及实际结构，不能盲目重跑/`stamp`、自动降级 schema 或启动不兼容旧镜像。按 §D 独立授权对账或前向修复；Azure MySQL PaaS 恢复另获授权，不新增备份操作。
6. **四 App 基线**：只有迁移及结构复核成功，Actions 用固定 backend/web digest 定向更新 API、worker、keepalive、web（按 API → worker → keepalive → web 启动），不重跑首发模板/覆盖旧 Secrets。原 App 只改已审白名单：候选镜像/命令、API/worker 的 `ACA_RELEASE_GATE_REQUIRED=true`、三个组件一致的 keepalive 开关、worker 8081 `/readyz` startup/readiness、web HTTP 按需伸缩；保留其他身份、Secret、网络、外部 HTTPS、API 内部入口与日志。新 keepalive 使用先前 Azure 安全注入的 Secret 引用、独立身份、无 ingress、候选 backend digest、门闩与 `/readyz`；worker/keepalive 各 min≥1，web `max > min`、允许 min 0，API 保留现场策略。先验证处于 `fenced` 的健康行为和所有 revision/digest、配置、入口，最后由 Job 条件 `fenced → open` 并读回，验证首页与 `/api/health`、数据库及四 App；不探测/操作 Sandbox。不可证明就绪或路由归属则不报告成功，部分更新后的恢复按受限证据和实际 schema 对账。
7. **交给日常 Release**：确认 bootstrap 的候选 Release、四 App digest、revision、schema、门闩 `open` 及测试环境健康，才以现有 v2 `Checkpoint` 编码创建日常 `release-checkpoint` 的 `closed` 状态：记录真实首次 Release 的 Tag/ID/SHA 和 bootstrap run/attempt，保留其版本水位；现有解析器允许带真实候选的 `closed`，日常下一版本会重新读回健康基线。不得伪造日常 `verified`、用 `2|closed|-|0|…` 代替已有发布历史，或覆盖已有/未知检查点。先读回确认唯一受信 writer，再经 PR 切换 caller、撤销 bootstrap 信任/扩权；清除/保留 bootstrap tag 按已审计的收尾步骤执行，不改其他 Azure tags。正常更新沿用 §B–F。

**失败处理与兼容**：停站前失败，旧站不变；封流后、DDL 前若确认没有新建门闩/数据库写入，按证据恢复旧入口和 App；门闩创建或 DDL 一旦结果未知，则保留状态并对账，禁止自动重试或开启旧写入者。候选镜像只构建一次并以 digest 固定；恢复/重跑使用同一 run 绑定清单和新 attempt 的独立批准，清单缺失/哈希不符或旧任务结果不明即阻断；不可用历史测试结果代替真实终态。旧客户端维护期得到 503 或不可达，不能显示成功或自动重试非幂等请求；已有 Sandbox 不删除、不停止、不恢复，微信 Device Flow 等未启用功能不因上线自动开放。无需多版本共存，停站是本次明确允许的方式。

### 4. 验证、门槛和交接

| 验收/风险 | Dev 隔离验证与 Test 独立复核；均为计划 |
| --- | --- |
| AC-07a/08a/09 | 普通合并、单独 Tag、草稿、预发布、非唯一 bootstrap Tag、非 main/CI 失败均无 Azure 身份；审批前、拒绝、自批、管理员绕过、旧 attempt 和不同工作流/事件/Environment 的 OIDC 均被拒。验证第一次正式 Release 固定候选 SHA 和不可变 digest；同一事件只有一个 caller。第二次审批/真实 subject、repo 上级同名 Secret、bootstrap RBAC 越权和撤权须在获准隔离资源实测。 |
| AC-03a/11a | 合成 `0004`、测试 MySQL 及并发故障注入：零任务但 API 活动未证实、内部直连/旁路写入、旧 worker 仍执行、Job/ARM 未知、gate 部分 DDL、锁竞争、迁移部分 DDL、重复发布与两工作流并发；均阻断，不清租约/盲重放。验证 gate 的 owner、初始化和 `fence` 条件，重跑绑定原清单与重新审批。 |
| AC-10a/10b/12 | 证明四 App 相同候选 digest（backend 共用、web 单独）、后台真实就绪、web 冷启动及路由；维护中新请求 503/不可达且不假成功，恢复首页、`/api/health` 与正常操作（不触发用户 Sandbox）。比对 Secret/身份/网络和 scale 允许清单；确认一次性例外与日常发布禁止新建的区别。条件保活开启、关闭与保留配置另在获准 Sandbox 验证，未验证不标 AC-12 通过。 |
| 安全与发布 | 检查 caller 固定 SHA、trusted/candidate 分离、仅批准后取 token、固定镜像清单及脱敏输出；注入假凭据检查日志不泄漏。验证新 App 外壳真零副本、Azure Secret 不进入 GitHub，Job start/应用更新间接访问身份与密钥的风险和资源组级创建例外。验证 bootstrap checkpoint 到日常版本水位迁移、不可逆 DDL 故障恢复和旧镜像 schema 不兼容时保持停机。 |
| Web 与独立验证 | 浏览器专项覆盖维护入口、503/不可达与恢复后首页/API，再执行适用 Web 回归；既有 Dev 浏览器结果为 63 通过、2 失败，不能当作独立 Test 通过或将旧 NGINX-only 接受决定扩大。真实环境执行需指定人类审批、窗口、业务接受证据及部署后对应实际 SHA/digest 的验证。 |

**条件分类**：本设计的业务例外已由用户确认、r13 已获人类批准；PM 须将新增例外和确认来源回写需求后，Dev 才有完整业务输入。在途可观测性/零副本外壳和信任模型可先用合成数据与隔离资源验证。真实环境启动前另须明确维护窗口、候选及版本、真实旧工作终态/其他写入者、创建 keepalive 所需资源与身份权限及安全注入方式、日志访问和预算；未满足不阻碍本地开发，但不可对现网执行。实现后由 `SDLCRole_Test` 独立验证，再由人类决定接受与环境批准；设计批准不等于实现、独立验证、业务接受或环境发布审批。

**自查的实现缺口**：bootstrap 要实现并测试创建携带真实首次 Release 版本水位的 `closed` 检查点，覆盖下一版本、旧版本和同一版本的判定及现场基线读回；不能以零水位跳过保护。若现有 Azure/身份权限无法为创建中的 App 限名、无法在不中断请求时证明旧站排空，或不能证明外壳零运行，则明确阻断并由环境负责人处理，不能凭空给出“马上可部署”的结论。

## A. 当前方案：使用 GitHub Actions 更新已有 ACA 测试环境

- 任务：`aca-cloud-deployment`；修订：**r12，2026-12-11**；角色：`SDLCRole_Architect`；状态：**已获人类批准，可交 Dev 实施**。真实启用仍受 §C.6、§D 及 §E 的前置条件约束。批准来源见 §F。
- 输入：[需求 r16 及八条 AC](../requirements/req-aca-cloud-deployment.md#4-验收标准)、[#1 r16 变更记录](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7607936312)。本次对话用户于 **2026-12-11 10:48 +08:00** 明确“我确认了需求变更，请按照需求变更，完成最新的设计!”。这是 r16 需求确认，不是 r12 技术批准；Issue 正文仍为历史首发。本轮记录确认依据，不改写 PM 需求产物。
- 工作目录：`C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`；分支 `agents/aca-actions-existing-env`，调查基线 `4e8c00f` 加已有未提交发布实现，保留既有改动。遵循[工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)和 [README](../../README.md)。
- 正式 Release 经审批后，协调发布到已有 ACA 测试环境的 **web、API、worker、keepalive** 四个独立 App，按需迁移已有 Azure MySQL。范围不含创建/拆分真实 App、生产发布、数据库备份编排、重做调度或改变 Sandbox 生命周期。下半部分为历史首发设计，不继承其 `push: main`、手动发布入口或 §2.5 的旧 worker 协议。
- 关联 [Issue #1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)，已按授权用 MCP 读取正文与评论；MCP 未提供评论写入工具，已按既有授权用 `gh` 追加并读回核验 [r9 设计待批准评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7545894748)和[设计批准与 Dev 交接评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7546034086)（ID `7546034086`）。只追加评论，未改 Issue 正文、状态或标签。本轮不执行环境配置或发布。
- r10 依据：[用户确认的简化方向](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555577529)和 [Dev 记录](../development/dev-aca-cloud-deployment.md)。
- 已按既有授权用 `gh` 追加并读回 [r10 待批准评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555720676)（ID `7555720676`），未修改 Issue 正文、状态或标签。
- r11 历史依据：2026-12-10 20:20 +08:00 用户确认分项配置，20:27 要求考虑环境间共用 Registry；见 [#1 输入核对](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7585760863)。当时沿用 r15；r12 改用已确认的 r16。
- 已按既有授权用 `gh` 追加 [r11 待批准评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7586019401)（ID `7586019401`），并用 MCP 读回核对；未修改其他 Issue 字段。
- **批准依据**：用户于 2026-12-10 20:31 +08:00 明确批准 r11 并要求完成；该决定不授权生产发布、真实环境改动或部署。

## B. 候选、审批与镜像

`正式 Release → 只读校验并展示候选 → 独立人工审批 → 串行读回四个目标 → 构建并推送 → 只读判定是否需要迁移 → 有迁移才排空/停写/升级 → 更新并核验四个 App → 记录实际结果`

1. **候选固定。** 入口仅订阅 `release: published`。在任何 Environment job 之前，验证组织仓库、`refs/tags/...`、正式且非草稿、非预发布；按事件的 Release ID 读回当前 Release 与 Tag，将附注标签解析到 commit，并与事件的 `github.sha` 一致性校验。不能以 `target_commitish`、`Latest` 或当前 main 代替候选 SHA。正式版本约定 `vMAJOR.MINOR.PATCH`（三段十进制整数，各最多 10 位，不含前导零及预发布后缀），构建输入为 `Release ID + Tag + commit SHA`。启用不可变 Release 和发布 Tag 保护；Release 被删除、变为预发布或身份不匹配时阻断。单独推 Tag、合并、编辑说明均不是入口。
2. **审批看得见候选。** 只读 job 确认 SHA 是受保护 `main` 的祖先或当前提交，按白名单核对该 SHA 上指定可信 CI 工作流的成功结果，不以 PR head、同名外部检查或 `skipped`/`neutral` 替代。发布者在 Release 说明中填写用户可读的功能、修复及迁移/停机提示，可标记某类“无”；审批者在 Actions 核对该 Release、Tag、SHA、CI 和候选的迁移约束。没有独立审批，不能登录 Azure、构建发布镜像、写 ACR、启动 Job 或更新应用。Environment 使用中性名称（候选 `aca-test`），限制发布 Tag，配置 Required reviewers、禁止自批和绕过；无实际门禁则不启用。等待期间 main 前进不变更候选；批准后在任何 Azure 变更前再校验 Release 身份、Tag、CI 和审批关联。
3. **候选不决定云端权限。** Tag 内入口只调用以完整 SHA 固定的受保护可复用工作流；后者负责只读校验和受保护发布 job。Azure OIDC 的精确 subject 同时约束当前组织仓库、Environment、`event_name=release` 和 `job_workflow_ref` 的路径及固定 SHA；验实际 subject 格式和 issuer/audience，不信任只匹配仓库或 Environment 的回退凭据。切换可信工作流 SHA 时先另获授权变更信任，停用旧信任后再放行新版。发布编排、脚本及第三方 Actions 均用受审固定 SHA，不从候选检出的脚本获得 Azure 凭据；不接收可改目标、命令、工作流或权限的 caller 输入，不使用 `secrets: inherit`。只有受保护发布 job 可取 OIDC token，其他 job 仅有必要的 GitHub 读权限。
4. **审批后才产出镜像。** 在隔离 runner 从候选 SHA 检出允许列表构建上下文，复用 [后端 Dockerfile](../../backend/Dockerfile)和 [ACA web Dockerfile](../../frontend/Dockerfile.aca)，不读取 `.env`、本机仓库或已存凭据。候选构建指令只在容器构建环境运行，不挂载 runner 凭据、Docker socket 或宿主目录，不传 Azure/GitHub token。受信发布步骤以短期 ACR 权限推送且读回指定 ACR 的实际 `linux/amd64` digest；应用全用 `repository@sha256:…`。API、worker、keepalive 和迁移 Job 共用同一 backend 候选 digest，web 用另一个，四 App 不独立选择候选版本。禁止从浮动标签部署，禁止把相同版本悄悄改指另一 digest；发布动作开始后恢复必须使用原清单镜像，不重建替换。

## C. 目标、迁移与应用切换

### C.1 分项配置：沿用 r11，增加 keepalive 目标（r12）

在 GitHub 仓库 **Settings → Environments → `aca-test`** 内配置以下 12 项（1 个 Variable、11 个 Secrets）。GitHub Environment 数字 ID 可公开，填 **Environment variables**；其余标识和地址不向公开日志披露，填 **Environment secrets**。每个值填原文，不包 JSON 或额外引号。只有身份、固定信任或目标变更才更新；不为每次发布补填配置或基线。

| 键 | 放置位置 | 填什么 |
| --- | --- | --- |
| `ACA_RELEASE_GITHUB_ENVIRONMENT_ID` | Variable | GitHub `aca-test` 的数字 ID；由 Environment API/获准管理员确认，不是 Azure 资源 ID。 |
| `ACA_RELEASE_AZURE_CLIENT_ID` | Secret | 发布专用 Entra 身份的 Application/Client ID，不是对象 ID 或应用运行身份。 |
| `ACA_RELEASE_AZURE_TENANT_ID` | Secret | 上述发布身份的 Directory/Tenant ID。 |
| `ACA_RELEASE_OIDC_SUBJECT` | Secret | Azure 联合凭据的精确 Subject，须与实际 GitHub `sub` 一致，绑定仓库、`environment:aca-test`、`event_name:release` 及受信工作流路径和固定 SHA。不填 token 或 client secret。 |
| `ACA_RELEASE_ACA_ENVIRONMENT_ID` | Secret | 已有 ACA Environment 的完整 ARM ID，类型 `Microsoft.App/managedEnvironments`。 |
| `ACA_RELEASE_REGISTRY_ID` | Secret | 已有 Azure Container Registry 的完整 ARM ID，类型 `Microsoft.ContainerRegistry/registries`；不是 `*.azurecr.io`。 |
| `ACA_RELEASE_MIGRATION_JOB_ID` | Secret | 已有专用迁移 Job 的完整 ARM ID，类型 `Microsoft.App/jobs`。 |
| `ACA_RELEASE_API_ID` | Secret | API App 的完整 ARM ID，类型 `Microsoft.App/containerApps`。 |
| `ACA_RELEASE_WORKER_ID` | Secret | worker App 的完整 ARM ID，类型 `Microsoft.App/containerApps`。 |
| `ACA_RELEASE_KEEPALIVE_ID` | Secret | **独立 keepalive App** 的完整 ARM ID，类型 `Microsoft.App/containerApps`；不是 worker App 的 ID、其容器名或 Sandbox ID。 |
| `ACA_RELEASE_WEB_ID` | Secret | web App 的完整 ARM ID，类型 `Microsoft.App/containerApps`。 |
| `ACA_RELEASE_MYSQL_HOST` | Secret | 已批准的 `*.mysql.database.azure.com` 主机名，不填用户名、密码或连接串。 |

**读取和失败边界。** 仅[受信工作流](../../.github/workflows/aca-release-trusted.yml)固定 `environment: aca-test` 的发布 job，在 `prepare` 和 `deploy` 步骤显式映射同一白名单。候选验证、CI、构建上下文与其他 job 不消费这些值。不添加 caller 目标/环境参数，不用 `toJSON(secrets)`、`secrets: inherit`、自动发现、默认值或旧 JSON 回退。[发布脚本](../../scripts/azure/aca_release.py)检查四个互异且同订阅、同 ACA Environment 的目标；缺项、错误格式、角色不符或 worker 双容器均在发布改动前阻断，不自动创建或拆分 App。错误只报告固定键名/结果码。运行时凭据留在 Azure，不恢复人工配置指纹或基线 digest。

**作用域和切换。** `ACA_RELEASE_*` 预留给 Environment；管理员在启用、变更或迁移前确认仓库/组织级没有同名且对本仓库可见的变量或 Secrets。[GitHub 的同名 Secret 优先级](https://docs.github.com/en/actions/reference/security/secrets)不等于“只从 Environment 取值”：缺失时可能解析到上级值；运行时拿到值不能证明其来源。不要在上级做默认配置，也不为自检增加秘密清单读取权限。环境维护者与 Azure RBAC 仍须独立把关。尚未启用时直接配置分项，不需创建旧 JSON；若已为 r10 预填 JSON，确认无进行中或待对账的运行，停用旧入口，再由获准管理员录入并核对全部分项，切换 caller 固定 SHA 与对应联合信任，撤除旧 JSON 和旧信任后才启用。不要在审批排队、运行或对账期间逐项更新；避免新旧值混搭。不改检查点、镜像清单或数据库。切换不通过就保持停用，不用双读、覆盖或自动降级来放行。

### C.2 未来多环境与共用 Registry（本次不启用生产）

| 可共用 | 必须隔离 |
| --- | --- |
| 发布脚本/配置键名、候选代码及同一 ACR 实例（满足下述条件时）。如果选同一实例，在各自 Environment 下的 `ACA_RELEASE_REGISTRY_ID` 填**相同资源 ID**，各保存一份，不升级为仓库级默认值。 | GitHub Environment、数字 ID、独立审批与 OIDC 发布身份、Azure 权限、ACA 四应用/迁移 Job、MySQL 目标及维护状态和账号、运行时 Secrets、并发组及各自 web App 的 `release-checkpoint`。Tenant ID 等标识可相同，不代表主体、凭据或权限可共用。 |

- **只共用 ACR 实例，不共用可写镜像库。** 当前测试继续用既有 `sandbox-backend`、`sandbox-web`，不改镜像名称、基线或现存 ACR 权限。未来同一 ACR 里的生产应使用独立的库，例如 `prod/sandbox-backend`、`prod/sandbox-web`。按[微软 ACR 仓库级 ABAC](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-rbac-abac-repository-permissions)，共享 ACR 要在 Azure 侧用带仓库条件的 `Container Registry Repository Writer`（发布）和 `Container Registry Repository Reader`（运行时拉取）；仅靠前缀、SHA/digest 或工作流检查不构成权限隔离。共享前须核对两边及继承角色：测试发布身份不能写生产库或改 ACR 全局设置，生产只从批准的生产库拉取，不给测试全库 `AcrPush`，不为此开启 ACR 管理员账号。共享会连带限额、连通性、保留策略及故障影响；无法落实或验证隔离时，用独立 ACR，不降低权限门禁。ABAC 切换可能影响旧 `AcrPull`/`AcrPush`，属于后来单独评估的配置变更。
- **不由测试发布顺带做生产发布。** 当前 `release: published` 仍只选由受信代码固定的 `aca-test`；保留现有同订阅及 ACR/应用的校验，不为预留而增加生产 job、动态环境/镜像库输入、跨订阅支持或写权限。未来生产单独设计经授权的版本晋级（须验证候选通过测试的 digest 与证据、有独立审批、按 digest 发布，不照搬浮动 Tag 或允许测试主体写生产库）、封闭的环境路由及身份/状态隔离；生产触发方式与真实环境配置不在本次批准范围。

### C.3 四个 App 的拓扑、配置和就绪

| App | 期望运行契约 | 发布核验 |
| --- | --- | --- |
| API | 现有内部 ingress，扩缩容策略不变，唯一 `api` 容器。 | 目标 revision 就绪、现有内部路由指向该 revision；通过公开 web 代理的 `/api/health` 验证 API 和数据库。 |
| worker | 无 ingress，唯一 `worker` 容器，正常 `minReplicas >= 1`，容量单独管理。 | 目标 revision 就绪且至少一个健康运行副本；检查工作循环初始化、数据库/所需 schema 以及循环进展。 |
| keepalive | 无 ingress，唯一 `keepalive` 容器，正常 `minReplicas >= 1`，容量单独管理，以 `python -m backend.keepalive` 运行。 | 目标 revision 就绪且至少一个健康运行副本；检查初始化、schema 和规则可读。关闭派发时维护循环仍须健康。探针不对 Sandbox 发请求。 |
| web | 现有公开 HTTPS，唯一 `web` 容器，按 HTTP 需求伸缩，允许 `minReplicas=0`。 | 空闲缩零不等于失败。先校验目标模板/revision 和路由归属，再对既有入口作有限次数的无副作用 HTTP 请求唤起 web；在同一验证窗口确认候选 revision 健康并通过首页及代理 API 探测。未能证明路由归属、冷启动超时或只看到旧 revision 的成功响应均不通过。 |

- 所有 App 使用 Single revision；不把 Single revision 当作“没有重叠副本”的保证。使用实时模板定向 PATCH **image 和 revision suffix**，保留非目标配置；不回写 Bicep、旧模板、Secrets、入口、探针或 scale。读回 ARM 操作终态、实际容器镜像、活动且最新就绪 revision、运行和健康状态；API/web 再检查路由。检查失败则不标成功，不因非关键合法配置变化比较整份配置。
- 两个后台 App 采用 [ACA 支持的 HTTP Startup/Readiness 探针](https://learn.microsoft.com/en-us/azure/container-apps/health-probes)，仅探测容器端口（建议 `8081`，`GET /readyz`，200/503），不配置 ingress、不暴露额外端口路由。探针读进程内状态，不执行网络业务命令；以启动校验、最近一次成功的有界数据库/循环进展和已知在途阶段的截止时间判断，不能仅检查进程或 TCP 存活，也不因合法长任务未结束而误杀。不新增按业务延迟重启容器的 liveness 探针；须实测 ACA 探针与长任务阈值。维护暂停但进程、schema 及门禁健康时仍可报告就绪，供重新开门前验证；不可读、不合法或超时才报 503。
- **配置归属**：在目标测试环境获准启用时，由管理员将 API、worker、keepalive 中实际消费的 `CONDITIONAL_KEEPALIVE_ENABLED` 配置为一致的 `true`；显式关闭时一致为 `false`。受信发布验证受影响组件的显式值一致、并保留现场值，不每次覆盖；不修改 `.env.example`、应用通用默认值、其他功能开关或其他环境。开启前验证状态/egress/固定命令权限、容量、费用、不唤醒与有效保活证据；不在常规发布探测中执行 Sandbox 命令。keepalive 使用独立运行身份，限制至批准目标的必要操作与 ACR 拉取；现有 MySQL 运行账号及 Secret 引用由管理员按边界配置，不进入 GitHub。
- **模板与现网分开**：[首发 App 模板](../../infra/aca-first-apps.bicep)现有 worker sidecar、`exec` 探针与固定 web 副本不满足上述目标。Dev 对模板和配套首发入口/身份前置、输出和测试做最小一致性修订（worker 去掉 sidecar、单独 keepalive、ACA HTTP 探针、web 的 HTTP 弹性），本任务不执行首发。真实已有环境的拆分、身份/探针/scale 和开关配置是另获授权的定向准备，**不得对现存环境重跑首发**。切换时不允许 sidecar 与独立 keepalive 同时派发，旧版无法证明安全退场则不切换。

### C.4 数据库检查：版本号、实际结构与在途状态分别验证

1. 复用同环境的私网 ACA Manual Job，沿用专用 DDL 账号 Secret 引用和最小拉取身份、并行度/完成数 `1`、平台重试 `0`；只覆盖单次执行的候选镜像、固定子命令及参数。不能复用有管理员或 Sandbox 权限的 Job；不改持久 Job、网络、Secrets 或本机库。继续复用 [TLS 与 Alembic 连接入口](../../migrations/env.py)，不调用[空库首发迁移](../../backend/cloud_first.py)。
2. [已有库迁移入口](../../backend/cloud_release.py)的 `inspect` 只读验证库/账号/TLS、单一已知 Alembic 源/目标和祖先路径、按源 revision 应存在的结构。保留核心及微信现有检查和跨 `0007_wechat_attempts` 的在途保护，披露旧二维码失效影响。达到 `0008_conditional_keepalive` 时核对计划/尝试表及迁移声明的必要列、租约/状态/派发字段、主键和关键索引；达到 `0009_keepalive_rules` 时再核对规则表及其必要列、匹配域字段长度、尝试的 `rule_version` 和有效的单例规则记录（复用[规则解析](../../backend/keepalive_rules.py)，接受合法的管理员修改，不重置默认规则或改历史）。表提前出现、列或种子缺失、部分 DDL、多 head/空库/未知谱系均阻断，不 `stamp`。`upgrade` 后和重跑同 head 时采用同一探针，不以版本号替代结构验证。未来迁移由候选补齐其前置和关键后置结构检查。
3. 非空工作检查覆盖普通资源的未完成操作、预约/租约和对账状态，微信活跃阶段、关联操作、租约和未知状态，以及保活计划的持有/残留租约和保活尝试 `prepared`、`dispatching`、尚未对账的 `unknown`。未来的计划下次检查时间只是调度数据，不算在途；租约过期、历史保留期结束或未返回命令结果不算安全结束。迁移模式下停止清理在途证据；历史记录不能因为保留期或到期处理而在当前维护中变成可放行。只报告类别和状态码，不把业务对象或历史内容写入发布输出。
4. `upgrade` 须持现有按库隔离 MySQL advisory lock，使用同一连接重新检查预期 `source/target`、本次关闭状态、无在途及所有迁移前置，执行到明确目标，再验 schema。锁只协调迁移，不靠它约束业务写入，也不把 MySQL DDL 视为可事务回退。现有 `inspect`/`upgrade` 加固定 `drain`/`fence`/`reopen` 子命令，`fence` 未排空返回 `busy` 或 `reconciliation_required`，不改门闩；不再用旧 `idle` 结果直接放行。只接收受信生成的候选/预期 head 与 run/attempt 关联参数，不接受 SQL、连接串或任意命令。每次 Job 结果绑定 run/attempt、步骤序号、镜像和 ARM execution，要求控制面终态和唯一结构化结果相符；查不到、矛盾或超时即对账，不推断执行未发生。不扩大日志权限来补结果。

### C.5 迁移专用停写门禁：短事务登记、持久门闩、Azure 停机复核

当前 [worker](../../backend/worker.py)领任务后可能跨多轮等待外部结果；[keepalive](../../backend/keepalive.py)会认领计划、记录准备/派发，关闭功能后仍清理历史；[API](../../backend/app.py)连部分 GET（如 OAuth 回调）也可能写库。单次 `idle` 查询、停止 web、关闭功能开关或仅用 DDL 锁均不能证明安全。

**最小协调协议**：在同一个获准测试库内预置两张固定 InnoDB 控制表（`aca_release_gate` 单例和 `aca_release_inflight` 活动登记），仅用于这条 ACA 发布路径，不承载业务队列、不替换租约。门禁记录协议版本、`open | draining | fenced`、所属发布 run 和候选标识；活动记录只含随机内部 ID、组件/工作类别、UTC 起始时间。不存业务数据、凭据、命令参数；不做超期自动清除。受信 Job 以预期状态及拥有者条件推进并读回，普通发布仅使用已预置表，不在第一笔迁移前动态建表。当前启动入口无此能力；目标 API/两后台组件及候选需通过一个明确的 ACA 专用配置启用同版协议（建议 `ACA_RELEASE_GATE_REQUIRED=true`），检测缺表、错库、版本错或读写错误时不执行业务；原生与本机 Compose 不启用，不改其表集合/流程。Web 无数据库写入，不实现数据库门禁。

- **登记与关闭同一行串行化**：每项工作在任何副作用前，以短事务锁定 gate 单例、校验状态并插入活动记录，事务成功提交才执行。关闭动作也锁同一行；因此抢在关闭之前的工作有持久证据，之后的工作读到关门状态。活动登记在本地工作及最后写入结束后才释放；异步业务若交给现有持久队列，必须先完成队列提交并由对应在途检查继续覆盖。已登记步骤的后续数据库写入不靠事务长期持锁。进程崩溃、事务回包丢失、数据库断线或远端状态未知时不得依据超时删除记录或重放。普通/微信任务优先沿用既有对账机制；保活没有可复用的未知结果关闭入口。若能独立证明保活对应执行已终止且不存在待执行请求，获准人员才可在受限证据中留存依据，并在协调表写入精确关联该次尝试的终态确认，保留原业务 `unknown` 历史；`fence` 仅认可与该条记录匹配的确认。无法证明时保持阻断，不新增面向用户的对账接口。
- **覆盖位置**：API 在有副作用的请求/请求钩子之前登记（包括非写方法可能触发的更新），可统一包住业务请求；只豁免确认纯只读的健康路径。worker 以每次 `run_once` 的普通/微信领取与处理为边界；keepalive 覆盖扫描、每一轮领取派发及每个有界历史清理批次。若存在其他直接写库客户端/定时任务，必须有获准的隔离控制及停止证据；没有这项证据则不启用迁移。运行身份不增加 ARM 权限；受信发布身份不直连 MySQL，Job 使用既有库账号边界。
- **有迁移时序**：
  1. Release 说明继续声明 `Mode: maintenance`、准确的 `Schema` 起讫和 UTC `Window`；发布人尽量提前通知用户窗口及影响，不增加自动通知。审批人检查通知安排、候选、可用预算及已有按本次 attempt 的批准；进入窗口后才改门禁。候选不可信、预检发现其他写入者或预算不足时不启动停写。
  2. Job 把 `open` 置为本次 `draining`：API 不接收新的业务工作，keepalive 不再开始新轮次或清理批次；已登记的工作可完成，旧 worker 仅消费已受理的普通/微信任务及其后续阶段，不接入新业务。处理中任务不强制停止。窗口内若 web 仍可访问，API 对新请求返回 503 和固定 `maintenance_in_progress`，沿用现有前端错误呈现及语言约定，不提示提交成功或自动重试非幂等动作；web 停止后可能暂时不可达。Sandbox 条件保活可能中断，不主动停止或唤醒 Sandbox。
  3. **原子封门**：Job 在 gate 行锁内，用当前读确认同一拥有者、无活动登记，且 §C.4 的普通、微信、保活在途均结束；满足才同时提交 `fenced`。同一把行锁保护登记，故查询后不能再抢到任务。`draining` 期间有合法既有待处理任务时有界等待；出现无法对账的未知、超时或证据缺失则不强停、不迁移，保留可核查状态。不能仅靠返回 `idle` 放行。
  4. **物理停止与二次验证**：先停止 web，再停止 API、worker、keepalive。每次等待 ACA 操作终态，并读回 `Stopped` 和完整 revision/replica 证据，要求所有旧副本为零且无在途控制面写操作。缺字段、列表不完整、权限不足、意外重启或副本未归零，一律阻断；HTTP 503/副本恰好为零不能代替 `Stopped`。重读四 App、其他写入者隔离证据及 Job 状态，最后由 `upgrade` 在数据库连接内复核 `fenced`、登记/业务在途和迁移前置后才做 DDL。门闩持久化，runner/Job 重启或锁连接丢失不会恢复业务。
  5. **恢复**：明确确认迁移成功及目标 schema 后，保持门闩关闭，按 **API → worker → keepalive → web** 更新、启动及核验；闭门仅允许只读健康探测，验证四 App digest、revision、副本和既有入口。随后由 Job 对同一拥有者、目标 schema 和空闲状态做条件 `fenced → open` 并读回，再做首页、`/api/health`（HTTP 200，`status=ok`、`database=ok`）及四 App 最终复核，最后记 `verified`。窗口耗尽不继续发起新迁移/切换动作；已发起的动作等待终态或对账，不假定被窗口截止取消。
- **无迁移**：`inspect` 证实 schema 与结构匹配、门闩为 `open`，已审阅旧新 API/web 接口和后台任务版本可短时共存时，执行 `rolling`：按相同顺序更新，每步等目标就绪。跳过维护模式、门闩状态写入、停启和 DDL。不能证明共存则阻断候选，不借无 DDL 发布偷偷进入停写；调整候选或另提经确认的操作方案。`maintenance` 仅用于有迁移（已对账且迁移完成的同候选续跑除外）。API 健康与后台启动保留 schema head 守卫，不能将“仅新增列”当作旧镜像兼容证明。

### C.6 新协议首次启用前的准备（不在常规 Release 内）

- 先盘点已有拓扑、实际 schema、全部写入者、正在执行的操作及真实权限；首发模板不证明已部署状态。环境负责人比对获批后端构件、启动命令及有效配置，确认所有可运行的 API/worker/keepalive revision 均遵守同一门禁；单凭 Azure 健康、配置键或镜像地址无法证明旧进程配合排空。
- 真实启用须另获授权：在**已独立证实旧工作排空并停止全部写入者**的准备窗口，由管理员使用既有隔离 Job/账号，对现有库一次性建立、校验并初始化门禁控制表；它们不改变业务表或 Alembic head，不放入第一次受该门禁保护的迁移链。准备前明确 DDL 和验证步骤，若结果未知先检查两表/初始行，不能盲目再建或把缺表当 `open`。准备完成后用与现场业务 head 兼容的已审阅构件验证协议及四 App 基线。若实际 legacy 没有可证实的封流/排空手段（尤其仍有派发能力的 sidecar），**阻断真实接入**，由环境负责人先提交单独的遗留切换与验收方案；不以关闭开关、强杀旧任务或仅等待静默时长替代。没有此能力不妨碍 Dev 用合成目标开发验证。
- **不能用第一个正式 Release 补齐自己的前置条件。** 当前 keepalive 启动即检查 schema 和规则，即便派发关闭也须满足：若现场早于 `0009_keepalive_rules`，不能直接拿当前 keepalive 镜像建立健康基线再期待该 Release 补迁移。由环境负责人在上述独立授权的准备窗口，先用获准方式排空停止旧写入者，检查实际结构及必需迁移并完成相容基线的准备，或提供与现场 schema 兼容且支持门禁的已审阅四 App 基线；均须验证实际结果后才初始化 v2。常规 Release 不跳过第四 App 就绪或缺表检查，也不借机创建资源、执行未获准的遗留迁移或默认开启实际派发。

## D. 并发、重跑与恢复

- **环境一条写入链。** 受信工作流用与 Tag、SHA 无关的固定环境级 Actions 并发组，从进入审批队列到结果落档覆盖整个发布，`cancel-in-progress: false`。采用 `queue: max`；并发组不等于 FIFO、账本或 Azure 锁，队满被取消须显示为未发布，不补发任意 SHA。启用前证明并发作用域及无第二个发布写入路径；管理员不在运行期间并行改目标，紧急处置须先禁用该发布路径并确认所有在途 ARM 操作和 Job 的实际状态。
- **协议 v2，水位不变。** 沿用现有 web App 的单一 Azure tag `release-checkpoint`，只 merge 该键。v2 显式代表四 App 及维护门闩协议，保留候选版本/Release ID/SHA、run/attempt 与阶段，增加按 keepalive 停、更新、启的阶段和 `drain`、`fence`、`reopen` 等动作阶段。不再塞第三个候选 digest：`verified` 的两个槽仍是 backend/web，backend 映射 API、worker、keepalive；`verified` 的语义是**四者**均已核验。继续遵守 [Azure tag 256 字符上限](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/tag-resources#limitations)，实现时测试最大合法输入的整个值；超长/缺失/非法阶段均拒绝。数字版本和可信 `main` 祖先关系仍是门禁，不依赖队列顺序或 `Latest`。
- **v1 不自动晋级。** 首次无历史发布时，经授权的管理员根据实际四 App、协议、schema 和可信 `main` 基线设置 `2|closed|-|0|<已核实基线 SHA>|0|0|0`。有 v1 tag 时先停用旧受信入口并核对所有执行终态；v1 `verified` 只说明三 App 历史结果，v1 `retryable`/在途状态只用旧契约结案，不交给 v2 续跑。随后独立核对四 App 真实健康及兼容性，由获准管理员在留存原状态后写 v2 `closed`，保留已有最高候选版本、Release ID、SHA、原 run/attempt 水位；不将 v1 `verified` 改名为 v2 `verified`，不凭空补第四个 digest。v2 只接受符合新协议的清单与检查点。停用旧发布信任、迁移水位、启用固定新工作流 SHA 按顺序完成，不允许两个版本并行写入。
- **从 Azure 验基线**：独立审批后、`reserved` 前读回四 App 的模板及唯一活动/最新就绪 revision；镜像一致、为获准仓库中的 `@sha256:…`，并按 §C.3 核验就绪（web 零副本时允许有界冷启动探测）。API、worker、keepalive 的现场基线分别读，初次接入/对账后不假定三者历史 digest 相同，但须有证据证明这些版本能共用实际 schema 与门禁；首次/人工恢复还需独立结构与健康证据。`closed` 才能采纳现场基线；`verified` 必须与检查点两个 digest 映射的四角色一致，包括 keepalive，不自动接受健康但换过镜像的 App。
- **绑定不可覆盖清单**：以原 run/attempt 与校验哈希绑定清单 v2（含候选身份、切换模式与预期起讫 head、两个候选 digest、`base` 四角色的独立 digest）。不把 ARM ID、完整 revision、主机名或配置放入公开清单。构建后首次 Job 或 App 动作前再读四 App，与 `base` 及 §C.3 比较；发现变化阻断，不重新采样继续。`retryable` 只接受原清单各 App 的基线或候选镜像，能区分在维护中已停止与无故不健康；不使用三角色清单，不重建候选替换原镜像，不接受缺失或哈希不符的清单。
- **先留证再发请求**：先读回 `reserved`，每个 Job、门闩变更、停更启及最终核验前记录对应阶段，使用原 run、当前 attempt 和受信步骤关联 Azure 回执；门闩归属绑定原 run/候选，允许经对账的新 attempt 续跑。故障、取消或窗口结束不会自动开门或让后续候选越过检查点；只按实际证据标记完成、失败或未知。若开门成功但写 `verified` 前中断，先核对门闩实际打开、四 App、schema 和已发出动作终态；不能假定打开失败、重复开关门或重复迁移。公开输出不泄露活动记录。
- **同候选续跑**：获准管理员对账 Azure 执行、门闩归属、在途记录、schema/部分 DDL 和四 App 后才能设 `retryable`。在原 Release 上重新独立审批，使用原清单；先跑 `inspect`。若仍在原 schema 且有确证未执行 DDL，必须从相符的门闩状态继续并重验全部迁移前条件；若已到目标且实际结构通过、此前迁移终态有证据，跳过 DDL，在已核对的 `fenced` 状态只更新尚未到位的 App；如果现场已开门且四 App 已到位，只复验。未知 DDL、其他拥有者、旧 App 复活、镜像改变或部分更新后意外开门，一律阻断。维护续跑仅在原获准窗口内；窗口已过，不能改写不可变 Release 或假用旧审批，由环境负责人另获授权开启人工处置窗口。
- **人工处置与关闭**：迁移前若确证未做 DDL，可经授权以原基线恢复四 App 并复核门闩；若 DDL 已发出或结果未知，保持闭门，先查实际结构及执行结果，必要时前向修复。旧镜像只有在已验证兼容实际 schema、协议及运行依赖时才能人工恢复。MySQL PaaS 时间点恢复是另行授权的事件处置，不自动 downgrade、恢复数据库、重放任务或额外备份。Job/ARM、在途或未知记录、schema、四 App、门闩 `open` 及端到端健康均对账完毕后，获准管理员可将检查点设为 `closed`（保留版本、Release ID、SHA 及 run/attempt，去掉清单哈希，不记成功）。下一次从 Azure 重新读取基线，仅允许更高的合规候选；不回填 GitHub，不重置水位。

## E. 身份、结果和启用前条件

| 边界 | 契约 |
| --- | --- |
| GitHub → Azure | 审批后 OIDC 短期凭据，不配 Azure client secret。ACR 用现有专用 Registry 的 `AcrPush`，若现有 ACR 为共享且支持 ABAC，则仅对两个目标仓库授予 Repository Writer；若不能限界则不启用。不授予 ACR Tasks 管理、镜像删除、订阅/资源组 Contributor。ARM 只对四个明确 App 给必要读取、revision/replica 读回和定向更新、获准停/启，对 web 检查点加单资源 tag 权限，对现有迁移 Job 仅给必要读取、启动及执行结果读取。不给直接查 Secrets、改 Job、角色/身份授权、MySQL 管理或 Sandbox 数据面权限。 |
| 工作负载的间接权限 | ACA Job 的 `start` 支持覆盖执行模板；App 的更新也可替换执行代码。**不授予 `listSecrets` 不等于不能间接接触现有 Secrets/运行时身份**。故只有固定可信工作流可换取身份，容器模板/digest 和候选有明确审阅及 allowlist；Job 只允许访问迁移账号和 pull 身份，数据库凭据仍在 Azure，不传给 Actions。不能满足上述信任假设时不启用，不以 GitHub mask 或流程手册补偿权限缺口。 |
| 公开结果 | Release 说明回答“这个版本有什么”；Actions 结果回答“这个版本是否已部署”。以 GitHub 原生状态展示排队、等待审批或拒绝；运行后按白名单发布 Tag、SHA、run 链接、逻辑环境/组件名、镜像 digest（不带 ACR 地址）、公开安全的 revision suffix、schema 迁移/跳过状态、就绪/探测状态和失败/未知步骤。失败、待对账与 `verified` 不混用。Azure 中的完整 revision/应用 ID、Job execution、内部地址、配置差异和日志只在已有受限证据中查阅，用 run/attempt 关联；公开摘要、annotations、artifact、Release 和 Issue 不带这些值。工具 stdout/stderr 先隔离再投影允许字段，错误码明确但不回显原文。 |

**开发与真实启用分开。** r12 批准后，Dev 可先实现数据库门禁及其并发验证，再接入现有 Job/四 App 发布和恢复，最后对齐模板、说明和聚焦回归；不需要真实凭据。真实启用前需另获授权完成 §C.6 与 §D 的一次性准备、实测审批/rerun、OIDC、四 App RBAC、ACR/Job/日志范围、runner 连通性、窗口和探针。初始验证预算延续现有 Job 上限 600 秒、等待 Job 终态及可关联结果最多 12 分钟、单 App 动作等待最多 8 分钟；排空、停启、DDL、日志及最终核验须纳入本次批准窗口；滚动冷启动和长任务的适用预算由 Dev/Test 测量校验，不在窗口不足时开始写入。未运行真实 Azure 或数据库验证。独立技术验证、人类业务接受、实际启用和部署须分别留证。

## F. 验证映射与批准记录

| AC | 开发侧先验证（合成/隔离） | Test 的实际证据（获准环境） |
| --- | --- | --- |
| AC-07a | 测正式 Release、预发布、草稿、仅推 Tag、main 合并、编辑、移 Tag、非 main、CI 不通过；等待时推进 main 不改 SHA。 | 以发布事件和 Actions 记录确认只有合格正式 Release 进入门禁，候选 Tag/SHA 始终一致。 |
| AC-08a | 在 pending、reject、approve 三路径断言 OIDC/ACR/迁移/部署调用边界；模拟绕过和未批准 rerun。 | 经批准的人类操作对照 Environment 记录及 Azure/ACR 审计；待批和拒绝均无发布动作。 |
| AC-10b | 用 [发布测试](../../tests/test_aca_release.py)验证第四目标缺失/重复/sidecar 拒绝、任一 App 更新失败或旧 revision、错误 digest、后台无就绪副本均不成功；模拟 web 缩零到冷启动及超时。 | 从同一 Release 逐一核对四 App digest、revision、探针和独立伸缩设置；观察 web 空闲至零后首次访问，验证后台不依赖 web 流量常驻。 |
| AC-03a | 用隔离 MySQL 多连接注入“领任务与关门同时发生”、活动记录提交后进程中断、微信/保活未知、关门后新副本、仍有旧副本、窗口耗尽；验证有迁移的完整顺序、同 head 但缺表/列/规则阻断、部分 DDL 未推进 head 阻断，以及无迁移零停写/停启/DDL。 | 核对获准窗口与通知安排，针对隔离 schema 查证门闩、活动记录、所有旧写入者停止、源/目标结构和 Job 终态；竞态、未知和部分 DDL 用隔离或模拟环境，不破坏共享库。 |
| AC-10a | 比对摘要、候选和实际值；注入首页非 200、健康 JSON 不符、旧版本代理响应及新 revision 未完全就绪。 | 专项 Web smoke：正常首页和 `/api/health`、维护期新业务请求返回可识别的 503 或 web 暂不可达、开门后新版本恢复；核对 Release 摘要及四 App Azure 读回。用合成请求确认维护拒绝无副作用，不操作用户 Sandbox；另按工作流执行适用 Web 回归。 |
| AC-11a | 模拟并发/乱序、旧 v1 tag/清单、v2 长度上限、保活部分切换、关门/DDL/开门回包丢失、窗口过期、已迁移续跑及 `closed` 重读基线；验证不降水位、不重复 DDL/业务、不把未知当成功。 | 核对真实审批/串行、v1 到 v2 准备证据、按原清单的有效续跑及失败对账；危险故障隔离注入，不用历史报告替代。 |
| AC-09 | 验证非可信工作流/不同 repo、事件或 Environment 的 subject 不匹配；向工具错误和输出注入假凭据/内部地址测试脱敏。 | 核验实际信任与资源 RBAC、公开日志/产物及负向权限，不捕获或传播真实 token。 |
| AC-12 | 比对 PATCH/Job 白名单，验证目标错误阻断、keepalive 开/关均原样保留、不触发额外网络/Secret/资源创建或 Sandbox 生命周期；复核 Bicep 无 sidecar/exec、对应启动与权限前置。 | 对照四 App 配置与 Azure 审计，仅批准范围内的变更；条件保活正常开启、显式关闭仍具备维护健康、普通发布不覆盖该设置。真实派发效果及费用另获环境授权。 |

- **r12 已批准取舍**：用现有 MySQL 中的两张窄协调表证明排空，以 Azure 停机读回作第二道门禁；无需改业务队列、无需额外 Azure 资源或重跑首发。四 App 都读回才算成功，仍只产两套镜像。首个环境须单独准备并验证新协议；不满足现有 Job、拓扑或可证实的封流条件时，不启用真实发布。
- **r12 批准记录**：本次对话用户（未提供姓名）于 **2026-12-11 10:57 +08:00** 回复“批准设计，接下来我们配置起来！”，批准范围为刚交付的 r12 A–F、对应已确认的 r16 八条 AC。该决定不是独立技术验证、业务接受或指定环境的执行批准；不把配置意向当作创建资源、改 Azure/OIDC 权限、停启、DDL 或部署的授权。
- **Dev 交接**：沿用 §A 工作目录、分支及既有未提交内容。从 [r16 需求](../requirements/req-aca-cloud-deployment.md)、本设计 §C–F 和[现有开发记录](../development/dev-aca-cloud-deployment.md)承接，实现四 App 目标及探针、迁移/恢复门禁、配套模板/说明及聚焦测试，再交 Test 独立验证。现有工作树仍是三 App 发布实现，不将 r11 的说明当作 r12 启用指引。真实配置可先盘点；不在受信工作流定稿、固定 SHA 和四 App 基线等条件满足前启用触发、更换联合凭据或写 v2 检查点。
- **配置盘点**：2026-12-11 只读查询组织仓库 GitHub Environments，`aca-test` 单项返回 404，列表查询成功并返回 0 个环境；尚无可复用的 `aca-test`。管理员可先创建环境、设独立审批/禁止自批及绕过、限制发布 Tag；本轮未修改仓库环境，也未查询或变更 Azure。
- **批准同步**：已用获准的 `gh` 路径追加 [#1 r12 批准与 Dev 交接评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608202237)（ID `7608202237`），并用 MCP 读回。未修改 Issue 正文、状态或标签。
- **r12 静态自查与同步**：文档差异检查、当前章节本机链接目标、八条 AC 编号、12 个分项配置核对通过；按现有字段上限构造的 v2 `verified` 样例长 237 字符，最终仍须对实现编码做测试。已通过获准的 `gh` 路径追加 [#1 r12 设计待批准评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608151556)（ID `7608151556`），并用 MCP 读回。未修改 Issue 正文、状态或标签。
- **原批准记录（r9）**：审批人为本次对话用户（未提供姓名），2026-12-09 17:07 +08:00，对当时的 r9 A–F 给出“同意！可以进入实现阶段了吧？”，见 [r9 批准记录](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7546034086)。该批准不覆盖 r10 的基线及漂移取舍。
- **r10 补充验证**：AC-11a 验证初始化/人工关闭后均可从 Azure 读取基线，`verified` 的现场不符、版本水位回退、缺失/在途检查点、读回后变更及错误续跑均拒绝。AC-10a/10b 验证三应用活动 revision、digest、路由、健康及首页/API，不以单一入口代替三应用。AC-03a 验证现场就绪也不能替代 schema 检查，先前 DDL 未确认仍阻断。AC-09/12 验证九字段配置即可运行、非关键合法变动不阻断、目标/关键拓扑或 Job 边界变化阻断；检查公开清单投影和 PATCH/Job 无旁路写入。AC-07a/08a 保留事件与审批回归，在待批和拒绝路径断言不读取 Azure 基线。Dev 可用合成数据完成；Test 独立复测，真实配置和 Web smoke 只在另获授权后针对实际运行验证。
- **r10 原批准与交付（历史）**：用户于 2026-12-09 23:09 +08:00 同意简化方向，23:12 请求修订，23:16 明确要求按修改确认后的设计实施，见 [#1 开发就绪](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555811372)及 [Dev 交付](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555954374)。该版本使用单个 JSON，验证不算分项配置或四 App 证据。
- **r11 补充验证**：Dev 用合成值测试 11 项各自映射、两步一致、完整配置可进入旧目标校验，缺项/空值/格式错、只配旧 JSON、不同环境的 ID/subject/目标均在相应边界拒绝；向失败路径注入假值验证不输出原值（AC-08a、AC-09、AC-12）。检查工作流配置只注入固定测试发布步骤，普通 push/Release 路由和并发不变，没有生产或任意目标入口；聚焦回归保持原迁移/复验/续跑和三应用读回（AC-07a、AC-03a、AC-10a、AC-10b、AC-11a）。独立 Test 核验合成缺失/错配及审批门禁，获准启用时查真实 Environment 作用域与 OIDC，按原方案做三应用/Web smoke；仅在另行评估共用 ACR 时检验有效仓库权限、网络和保留边界，不向生产写入作本次验收。
- **r11 批准与交接（历史）**：用户于 2026-12-10 20:31 +08:00 批准 r11。Dev 已在本机按其 11 项测试环境配置契约更新受信工作流、发布脚本、聚焦测试和 README，见[开发记录](../development/dev-aca-cloud-deployment.md)。发布脚本仍为三 App，迁移检查尚无保活表结构及在途门禁；其验证不作为 r12 证据。r12 仍不启用生产。
- 公开能力依据：[Release 事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#release)、[不可变 Release](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)、[Environment 审批](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)、[可复用工作流的 OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows)、[并发组](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)、[ACA Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs)、[ACA Revisions](https://learn.microsoft.com/en-us/azure/container-apps/revisions)、[ACR 角色](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-rbac-built-in-roles-directory-reference)。

---

## 历史设计：r8 及以前（不用于已有环境增量发布）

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

> 历史记录。正式 Release 的增量发布以本文件 A–F 节为准，不采用本节的触发、权限或升级流程。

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

> 历史记录。本期增量发布的恢复、校验及启用约束见 D–F 节。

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
