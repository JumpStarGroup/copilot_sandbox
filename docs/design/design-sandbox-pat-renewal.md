# 已激活 Sandbox 更新 PAT：Memory 路径技术设计

## 1. 状态、输入与批准边界

- 任务：sandbox-pat-renewal；Issue：[#4](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4)。
- 目录：`C:\source\copilot_sandbox`；分支：`feat/sandbox-pat-renewal`；调查代码基线：`fcec947`，17:45:57 批准后产品实现与未提交内容见[开发记录](../development/dev-sandbox-pat-renewal.md)。
- 版本：v0.3，2026-12-04；角色：SDLCRole_Architect。
- 输入：[本机需求 v0.6](../requirements/req-sandbox-pat-renewal.md)、[项目工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[README](../../README.md)、[既有总体设计](../design.md)。
- 已确认：个人“我的 Sandbox”更新自己曾激活的资源；新 PAT 替换；保持原 ID/文件和 Memory 策略；允许必要中断；更新后获取 GitHub 的 Copilot 模型列表成功即为本功能检查通过，不额外发送聊天请求。确认来源为需求第 2 节，最新为 17:24、17:26。
- 实施请求：用户 17:14 明确要求实现及验证。当前设计此前不存在，不能把该请求倒填为本设计批准。
- 状态：v0.3 已获本会话用户 17:45:57 批准并进入本地开发。原名 ADC 更新路线明确，不以先证明内部加载机制作为本地实现前置；目标版本列表驱动与真实效果仍待云端验证，不代表独立 Test、业务接受或发布批准。
- 批准记录：2026-12-04 17:45:57（UTC+08:00），本会话用户明确“我接受你的方案，现在可以去实现了”，批准当前 v0.3 精简设计进入本地开发；用户回来后自行安全输入新 PAT 验证。上文待批准为修订时历史状态。此批准不包含部署、共享服务重启、提交或未指定目标的真实云操作。

## 2. 已核对事实与核心技术阻塞

| 项目 | 实际情况 | 设计影响 |
| --- | --- | --- |
| 首次 PAT 提交 | `backend/service.py` 的 `reserve_pat_activation` 拒绝已有 Azure ID | 新增独立更新路径，不能改首次创建逻辑使之误建资源。 |
| 首次 PAT 弹窗 | 会依据 `pat_credential_reusable` 跳过 PAT 输入 | 新增更新弹窗，不能把“可复用旧凭据”当成更新完成。 |
| API 归属 | `owned_resource` 以当前用户 ID 校验，不给管理员旁路 | 新接口复用；管理员不能更新他人 PAT。 |
| 凭据存储 | 数据库只有命名引用，不存 PAT；API 一次性将 PAT 发送 Azure | 新路径保持，不将 PAT 送入任务表或 shell 参数。 |
| REST 轮换 | 固定版本同名 PUT 明确为 upsert | 优先原名更新；先检查目标引用/归属与凭据存在，不能缺失时静默创建。 |
| worker | 复用资源上的 operation/lease；`_in_flight` 回收时进入对账 | 更新须是独立 operation，不复用 activate 的 queued→create 分支。 |
| host 初始化 | `start_pat_host` 仅接受同名 unit 不存在，否则退出 13 | 本轮默认不调用它或重启 host，保留首次初始化保护。 |
| Memory 恢复 | 保留进程内存；不等于新的 VM 冷启动 | 禁止为了通过测试切 Disk，禁止宣称 stop/resume 自动刷新了 PAT。 |
| 更新验证 | `Ready` 不证明 Copilot 列表可获取；用户明确采用 `/model` 取得 GitHub 模型列表的结果作为判据 | 在更新后新进程执行列表检查；不复用旧画面/预置列表，不再强制生成请求。 |

**真实效果待验证 R1：**按 17:40 技术决定，直接对原命名凭据调用 ADC API；不再要求先检查环境变量或独立证明内部加载过程。更新后由模型列表检查报告可用性。ADC 写入与列表检查可能分别成功/失败，必须保留这两个事实，不能以未证明的重载假设阻止所有本地实现，也不能假报真实效果通过。

**真实试验条件 R2：**尚无本轮明确指定的单个 Sandbox ID、所在 Group/环境以及安全的新 PAT 输入安排；不能从历史记录或共享机器配置自行选取目标。

R1/R2 是真实环境验证项，不是本地表单/API/CAS 与合成测试不能开展的理由。当前设计已由 17:45:57 独立于作者的人类决定批准，不把更早的 17:40 技术方向确认当作全文批准。

17:26 修订：用户采用黑盒模型列表判据，不要求额外证明 PAT 内部加载过程。R1 的业务验证结果以该次列表获取为准；仍须确认实际执行列表获取、错误不被回退内容掩盖。目标版本如何自动驱动交互式 `/model` 是技术实现项，不能未经验证就用 `copilot -p "/model"` 代替，也不能将其当作普通聊天发送。

## 3. 拟定用户交互

1. 仅 `page === "resources"` 的本人资源行增加“更新 PAT / Update PAT”。管理员可在自己的个人资源页操作自己资源；管理员“全部 Sandbox/全部申请”不加代更新按钮。
2. 资格来自服务端历史激活事实，不依赖旧 PAT 当前有效、手工就绪确认或网页是否仍显示 ready。无实例、未完成首次 PAT host 初始化、legacy/device-only 和已删除资源不符合本期资格。
3. 符合历史资格但正在操作的资源仍展示禁用按钮和当前进度；需要对账时解释原因，不提供盲目再提交。
4. 独立弹窗显示 environment、原 Sandbox ID、新 PAT 密码输入框及既有 GitHub 创建指引；说明“可能中断当前会话，保持原环境和 Memory 策略，更新后检查 Copilot 模型列表”，不为验证额外发起聊天请求。
5. 本人同账号确认和本次操作告知集中在提交处，不在已受理流程每个重启步骤再次询问。保持同账号身份尚未自动核验的真实提示。
6. 凭据输入仅保留组件内存，发送后立即清空；关闭、切资源或退出均清空。关闭窗口不取消已受理操作，重新进入读取实际状态。
7. 进度分为 ADC 凭据提交、凭据就绪、必要时按原 Memory 恢复、获取 Copilot 模型列表；不展示并未执行的“重载/重启成功”阶段。
8. “新凭据已应用”和“Copilot 模型列表检查通过”分别展示；失败/未知不得合并成绿色成功。此结果按用户判据表明本功能更新可用，不扩大为已验证生成或客户端旧会话恢复。
9. 旧 API 缺少更新能力字段时明确显示版本不支持，不从前端猜测资格；不回退到首次激活接口。

复用 `submitResourceOperation` 的资源级锁、提交标识和未知结果跟踪，新增 `update_pat` 操作映射；不能复用 activate 中基于旧凭据的跳过输入逻辑。中英文文案放入现有 `frontend/src/i18n.js`。

## 4. 接口与权限契约（拟定）

### 4.1 读取资源

沿用现有本人资源列表/详情，新增：

- `can_update_pat`：本人资源的历史资格、未删除、无冲突操作、非待对账且后端更新能力开放。
- `pat_update_available`：服务端当前环境是否已启用经验证的 Memory 更新路径。
- `pat_update_status`、`pat_verification_status`、`pat_updated_at`、`pat_verified_at`：只表达本次/上次更新与列表检查事实，不代表客户端当前已连接；响应明确 `pat_verification_method=model_list`。

管理员列表即使复用序列化，也不扩大写权限。不得返回 PAT、Azure credential 源材料或原始远程输出。

### 4.2 更新接口

`POST /api/v1/resources/<resource_id>/pat`

```json
{"confirmed": true, "pat": "<new fine-grained PAT>"}
```

- 复用 `@authenticated()`、CSRF、`owned_resource`、no-store 与 PAT 格式约束。
- 仅原资源所有者，未授权读取/写入沿用 404；管理员请求他人资源同样拒绝。
- 400：确认/输入错误；409：历史资格不符、操作冲突、引用缺失或待对账；503：更新能力未启用/配置无效/结果未知；502：可确定的 Azure 更新失败；202：凭据更新已受理并进入可查询流程。
- 202 返回资源投影及 operation ID，不返回 PAT。worker 无需也不能从数据库恢复 PAT。
- 独立 `PAT_RENEWAL_AVAILABLE` 默认 false，并受现有 PAT PoC 门禁和非 approval-only 限制。后端必须具备模型列表驱动才能开放；开启真实 ADC 写入仍需适用环境权限，关闭时明确 503。R1 不再额外要求证明内部加载过程。
- 前端按钮可对历史合格资源显示为禁用并解释当前环境未开放；正式验收 AC-01 需在已验证并开启能力的环境完成，不能以禁用按钮冒充交付。

`GET /api/v1/resources/<resource_id>/pat`

返回更新/验证状态、operation ID、可判定的脱敏错误和时间；只读业务状态，不探测 Azure、不返回秘密，使用 `Cache-Control: no-store`。状态读取失败与更新结果未知分开，前端不自动重发 POST。

## 5. 数据与历史资格

保留原 `pat_credential_name`，不改 Azure ID、environment、规格、Labels 或 lifecycle。拟新增 nullable/有显式默认值的状态元数据：

| 字段 | 目的 |
| --- | --- |
| `pat_activated_at` | 首次 PAT host 初始化完成的历史事实，不随过期或更新失败清空。 |
| `pat_update_status` | `not_started/submitting/applied/failed/unknown`；应用与列表检查分别记录。 |
| `pat_verification_status` | `not_run/pending/passed/failed/unknown`，每次更新提交时重置。 |
| `pat_updated_at` | 本次 Azure 更新材料已就绪的时间；不伪造为 GitHub 到期时间。 |
| `pat_verified_at` | 本次 Copilot 模型列表检查通过时间；失败/新一轮提交时清空。 |

复用 `operation_type=update_pat`、`operation_stage`、`operation_id`、lease 与 attempt 字段；不引入第二个任务队列。

历史数据回填仅限存在非空 Azure ID/凭据名称且有 `host_initialization_finished` 审计的资源，或迁移时可直接核对的已完成 PAT 激活记录；不能仅凭 `device_auth_status=pat_ready`，因为该值可在 host 初始化之前写入。无法证明的旧记录保持未核实，明确显示需核查，不能错误开启更新。

`pat_activated_at` 在首次 PAT host 初始化成功时设置，此后不因 PAT 过期消失。历史资源的“上次模型验证”不回填成功，老记录默认 not_run。

这些字段只记录最后一次更新事实；stop/resume 后的当前连接状态仍由原 readiness 及连接确认表达，不把过去的 `passed` 当作当前连接证明。

## 6. 事务、任务与并发

1. API 在内存验证输入和环境能力，CAS 预留原资源 `operation_type=update_pat` 及新 operation ID；重置验证结果和人工就绪，写脱敏审计。
2. API 直接处理一次性 PAT。预留为 `pat_update_credential_in_flight`，将 `next_attempt_at` 放到 API 超时对账阈值之后，避免 worker 与尚在执行的 API 同时修改远程资源。
3. API 在持有资源操作权后只读核对：原 Azure ID/平台关联、当前目标 Group、实例实际引用是否匹配原命名凭据；凭据必须存在。发现未知/多个冲突来源则明确拒绝，不改共享 provider 或新建替代。
4. 对原名执行一次 PUT。明确成功后 CAS 转 `pat_update_credential_check` 并置任务到期；明确失败保留资源及失败事实；超时/中断/响应异常标 unknown/待对账，不自动再次 PUT。
5. 进程在 in-flight 中断后，即使 lease 可重新领取，也只能对账，不能重发秘密操作。API 完成回写同样核对 operation ID/阶段，过期或被接管不得覆盖新状态。
6. 复用现有 worker 读取状态轮询的总预算，识别公开契约的 Creating、Pending、Provisioning 和 Ready；未知状态明确失败/需核查，不静默 ready。
7. stop/resume/refresh/delete/retry 与更新共享一个资源操作槽位，所有写入口保持 CAS，无 operation 时才能开始；管理员重试不能将 update_pat 送入 create/initialize 分支。
8. 更新失败不复用 `_failed` 中默认将 lifecycle 写 unknown 的分支；只在确实无法判定运行状态时写 unknown。已应用新凭据但验证失败必须保留 applied/failed 的两个事实。
9. 更新使旧人工 readiness 失效；列表检查通过后仍不自动设置客户端 `readiness_status=ready`，保留人工客户端确认。

## 7. ADC Credential API 原名更新：最小路径

17:40 用户明确只需调用 ADC Credential API 更新 PAT。主流程收敛为：

```text
原资源预留 → 引用/归属核对 → 原名 PUT → 凭据 Ready
  → 必要时按原 Memory 策略恢复至 Running
  → 新进程获取 GitHub 的 Copilot 模型列表
  → 分别保存应用、验证及客户端待确认状态
```

更新动作只使用现有数据平面连接及原 `pat_credential_name`：

```text
PUT .../sandboxGroups/{sandboxGroupName}/credentials/{credentialName}
    ?api-version=2026-09-01-preview
provider=GitHubCopilot
source.kind=Pat
source.parameterValues.token=<new PAT>
```

复用 `create_pat_credential` 已有的同名 PUT 传输，开发时可将其名称澄清为 upsert，并保持首次激活调用一致；不为了改名重写传输层。不增加另一套环境变量传递或内部加载探针。

运行中实例在 PUT 后直接进入列表检查；停止实例可先更新凭据，只有列表检查需要执行进程时才复用既有 Memory resume 和有界 Running 确认。不得为更新临时切换 Disk、停止正在运行实例或预先重启 host。

列表失败时保留“ADC 凭据已更新/模型列表检查失败”的结果，按错误类型反馈，不自动再次 PUT、清理登录、读取 PAT 值或 guest reboot。用户此前允许必要重启，但默认路径不需要据此新增 host 重启实现；若真实验证确认必须重启，届时只修订受影响步骤，不改 Memory 或重建资源。

禁止将 PAT 放进 executeShellCommand 参数、编码脚本、普通文件、日志或数据库；禁止更新 Group 共享默认凭据或为得到列表切换其他用户身份/BYOK。

## 8. Copilot 模型列表检查与秘密保护

- 使用目标 Sandbox 内新建的 CLI 进程，不复用正在运行的旧会话画面；执行真实 `/model` 或经目标版本验证的等价列表获取，不发送生成请求。
- 成功标准：本次从 GitHub 取得可识别、非空的 Copilot 模型列表，且本次获取没有鉴权或服务错误。沿用用户定义的更新检查口径，不另设模型生成门槛或要求用户解释内部加载机制。
- `/model` 在官方文档中是交互式命令；执行适配器须在目标版本验证输入/终端需求、结束方式和结果识别。当前 executeShellCommand 的文本命令接口并未证明可以自动提取交互列表；不能虚构 `copilot model list` 或未文档化接口。
- 实施细化：复用[官方 SDK Python 客户端](https://github.com/github/copilot-sdk/blob/main/python/copilot/client.py)的 headless stdio JSON-RPC `auth.getStatus`/`models.list`，不创建 session、不发送提示；协议帧使用 SDK 的 Content-Length 格式。每次新进程、新临时 HOME/配置/工作目录，不复用 SDK 内存缓存、用户配置或 BYOK；保留目标注入的 auth/proxy 环境且不读取/输出其值。40 秒有界执行并清理本轮子进程组，仅回传固定成功标记或错误码。目标不具备兼容 CLI/Python 或返回不明确时失败，不回退聊天/静态模型；当前仅合成协议测试，不冒充目标兼容性实测。
- 有界单次执行，初始预算建议不超过 45 秒以适配现有读取超时；不周期循环探测，也不为了验证发送聊天请求。超时为未知/失败而非成功。
- 在本轮空工作目录及隔离上下文运行，不读用户仓库、工具或插件，不更换为其他 GitHub 登录/BYOK 来得到结果。具体参数按目标镜像核对，不直接假定本机版本兼容。
- 鉴权报错、网络错误、空结果、只输出 banner、预置/错误回退列表均不得通过。列表获取错误应优先于屏幕上残留的模型名称；解析不能只搜索任意一个模型字符串。
- 原始 stdout/stderr 不进日志/数据库/前端，仅保存固定错误类别、operation ID、布尔结果与时间；API 返回 `model_list` 检查状态，不返回完整交互会话。
- 无效/过期新 PAT 的列表失败为必要测试反例，真实对照仅在获准测试目标执行。用户的“失效时会报错”作为验收预期记录，不伪造为本轮已实测；若目标版本实际行为不符则如实报告并只复核受影响判据，不静默增加生成请求。

公开 Azure-Samples 的 Copilot egress Transform 方案与当前 preset 命名 credential 路径不同，还使用了不同 token 类型约定。它仅表明存在其他代理注入模式，不能抄其 PAT 明文 egress 参数、classic PAT或宽工具权限来替代本项目契约。

## 9. 迁移、发布与恢复

- 在同一任务分支添加 `0005` 迁移及模型字段，使用现有 Alembic 链，不为此合并其他任务的迁移或分支。
- 迁移前停止受理更新并核对在途任务，按已授权环境备份；字段迁移和历史资格回填不触发 Azure。
- 新 API/worker 必须匹配 schema；旧 worker 不认识 update_pat，发布窗口必须核实没有旧 worker 消费后再启用，不能新旧混用。
- `PAT_RENEWAL_AVAILABLE` 默认关闭。目标环境的隔离/权限或列表驱动不具备时，不以本地 mock 通过为依据打开；不再要求额外环境变量检查或内部加载证据。
- 应用回滚不能恢复被 Azure 覆盖的旧 PAT；关闭能力先阻止新请求，保留更新/对账事实。不得降级 schema 丢失在途状态或自动回滚到可能已失效的旧 token。
- 前端构建与代码保存不表示已部署。真实发布、备份、数据库迁移和平台服务重启均需适用环境权限；本设计不执行它们。

## 10. 实施与验证映射

批准及技术阻塞消除后，由 Dev 在其开发记录拆分实际任务；不另设重复计划批准。

| AC | 拟修改位置 | 必要验证 |
| --- | --- | --- |
| AC-01 | models/迁移、service、app 资格与 owned_resource、main.jsx 本人资源行 | 历史激活/失败/停止/过期均正确；未激活、删除、第三方及管理员代更新拒绝；无管理员入口。 |
| AC-02 | 独立 PAT 更新弹窗、i18n、API 输入 | 密码输入与指引、清空、无回显；秘密不入响应/日志/审计/数据库/URL/浏览器存储。 |
| AC-03 | Azure 同名 PUT 与引用预检、worker 独立操作 | 原 ID/文件不变，无 create/delete/改引用；共享/缺失凭据明确阻止。 |
| AC-04 | service CAS、worker 租约/阶段、前端资源锁/轮询 | 并发更新与生命周期冲突、关闭重入、网络断开、API/worker 中断与 stale 完成不重复执行。 |
| AC-05 | 原名 ADC 更新、sandbox_host 列表检查 | 更新后新进程取得 GitHub 非空模型列表；无效新 PAT 报错、残留/回退列表不误报；不发送聊天请求、不预先重启，mock 与真实证据分离。 |
| AC-06 | 独立应用/列表检查状态、readiness | applied + failed/unknown 组合正确；CLI banner/进程存在不能误报；显示 model_list 检查范围，客户端确认保持独立。 |
| AC-07 | app/azure/worker 固定错误分类 | 403/404/429/5xx、Creating 超时、无效 JSON、凭据未知和命令超时；不自动 PUT 重试或吞错。 |
| AC-08 | Memory 路径与操作边界 | 不发送 lifecycle 修改，无 Disk 切换、无默认 stop/host 重启；停止目标仅为列表检查按既有方式恢复，原 ID/文件及配置保持。 |

Dev 定向执行 `tests/test_api.py`、`tests/test_service.py`、`tests/test_worker.py`、`tests/test_azure_sandboxes.py`、`tests/test_host_process.py`、`tests/test_migrations.py` 受影响选择器，并执行现有前端 build；仅增修本次行为的断言。

独立 Test 在后端门禁后维护 `tests/e2e`，专项覆盖本人入口、新 PAT 输入、进度/重入、applied 与验证失败、管理员/第三方边界和中英文；沿用 fixture 的隔离端口 5189、外网封锁与本轮新证据目录。不能把合成 API 的 Web 结果当作真实 PAT 生效。

真实验收还须指定单个可中断目标与安全输入，证明保持 Memory 和原文件/ID、旧 PAT 到期前更换及过期后恢复、新凭据来源、host 及实际客户端会话。没有外部证据的项目明确未验证，不能伪造“全部通过”。

## 11. 设计轮历史工作与当前交接

截至设计 v0.3 保存时仅完成需求收敛、代码/公开资料调查与设计草案；当时未写产品代码、运行新应用测试或操作 Azure。之后 17:45:57 获批进入开发，当前本地实现与开发验证见[开发记录 v0.2](../development/dev-sandbox-pat-renewal.md)，仍未部署或真实轮换。历史 9 项测试仅代表当时范围。

交接条件：

1. 已取得 17:45:57 对本设计 v0.3 的批准；17:26、17:40 仍分别只代表当时的判据与路线确认。
2. 批准后可按原名 ADC PUT 与列表检查实现本地功能和合成测试，不再以内部加载机制调查阻止所有编码；真实效果独立留证，失败明确反馈。
3. R2 的真实试验对象及安全输入由人类指定。不重复询问已解决的个人入口、是否切 Disk、是否允许中断，也不请求 PAT 明文。

实际文档检查：两份本机文件非空、相对文件链接有效、无尾随空白、AC-01 至 AC-08 均存在，退出码 0；仅文档检查，不是应用或真实环境验证。

Issue 同步：开始已读 #4 正文及全部 3 条当时评论；本机保存后通过 MCP 成功追加[设计草案及阻塞评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407174341)，返回 ID `7407174341`。仅评论，未覆盖历史正文或其他决定。

v0.2 修订来源：17:24、17:26 用户明确模型列表判据；调整 AC-05/06 对应交互与第 8 节，不再强制生成请求。尚未执行真实列表获取或新增应用测试；本轮同步前已读全部 4 条当时评论，MCP 已成功追加[模型列表验收判据评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407383745)，返回 ID `7407383745`。

v0.3 修订来源：17:40 用户明确 ADC Credential API 更新即可；移除默认内部加载检查和 host 重启步骤，原名 PUT 后按列表结果反馈。未执行真实 ADC 写入/列表获取或新增应用测试；同步前已读全部 5 条当时评论，MCP 已成功追加[ADC 原名更新决定评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407750056)，返回 ID `7407750056`。
