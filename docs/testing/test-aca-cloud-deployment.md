# ACA 四 App 发布独立验证

## QA-R16-04：r16.1 复用 inspect 与只读重试的本机独立验证（2026-12-22）

- **结论：本机技术门禁通过，可进入受保护 PR 流程；这不是发布放行。** 范围：r16.1 当前未提交实现（复用 `job-sandbox-first-migration-h21ig94`、只读请求单次重试、错误码细化）。未提交、未推送、无 Azure/数据库写入、未运行 Actions/Release、未运行 Web（四 App 仍停止，Web 阶段待实际部署后执行）。
- **输入**：[设计 r16.1](../design/design-aca-cloud-deployment.md#r16-1-reuse-inspect)（用户 2026-12-21 17:27 +08:00 批准）、[Dev 14:44/15:05/16:58 记录](../development/dev-aca-cloud-deployment.md)、需求 r17。分支 `agents/aca-actions-existing-env`，HEAD `b471e57` 加未提交改动；内容 SHA-256 见证据 `context.txt`。
- **后端门禁**：清除 DB/Azure/GitHub/发布环境变量后执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出码 0：**312 passed、5 skipped**（5 项需专用 MySQL，未获准使用，不计通过）。与 Dev 结果一致。
- **独立审查**：prepare 与 complete 都调用 `verify_continuation_inspect`，执行 ID 硬编码为 `h21ig94` 并核对镜像/命令/参数/环境/资源/唯一回执；`assert_continuation_history` 只允许该 inspect 和随后本次 reopen 的固定 correlation，其他执行均拒绝。complete 的每个写前边界仍复核窗口、检查点和历史。`exchange` 仅对 GET 与精确 Log Analytics query 重试一次，Job start/PATCH/tags 永不重试，写请求申请重试即 `unsafe_retry_scope`；错误码不含路径或资源 ID。受信工作流 `steps.inspect.outputs.inspect_execution → TRUSTED_INSPECT_EXECUTION` 衔接不变。未发现缺陷。
- **今日现场只读预演**（本机 Azure CLI 用户身份，只放行 GET/日志查询，拦截一切写请求）：
  - 用 v0.1.9 原说明：入口即 `maintenance_window_not_open`，验证过期窗口被阻断。
  - 仅在本机把窗口替换为 `2026-12-22T01:00:00Z to 2026-12-22T15:59:00Z`：prepare 与 complete 全部只读门禁通过，158 次 GET、10 次日志查询；首个写请求为 web 续接检查点 PATCH，发送前拦截；退出码 0，临时 worktree 已清理。说明 Job 历史、四 App 停止状态、API revision 和检查点与昨天对账结果一致，没有新增执行或漂移。
  - 查询审计已记录本次预演查询（`LAQueryLogs` 已入库 4 条、全部 200，余下仍在入库）。
- **未验证/风险**：真实 runner 的 OIDC 交换、写入阶段（检查点、四 App 启动/更新、reopen、最终水位）及 Web 专项/回归只能在获批的实际运行中验证。r16.1 要求的 `External writer isolation` 证明须覆盖**自 2026-12-21T06:09:20Z 起持续至本次续接结束**，这是人工门禁，本报告不能证明；`DBA verification` 需按 r16 §1.4 重新提供。reopen 是开门前唯一实时数据库复核。
- **证据**：`docs/evidence/aca-cloud-deployment/test-r161-20261222-0928/`（`context.txt`、`backend.log`、`readonly-rehearsal-expired-window.log`、`readonly-rehearsal.log`）。
- **Issue**：当前 MCP 无评论写入工具，#1 未同步。

## QA-R16-03：C5 ACA 测试环境发布前独立只读复核（2026-12-21）

- **结论：现场技术门禁失败，发布放行阻塞。** C5 的候选来源、主线 CI、定向本机测试与真实旧任务名验证通过；但 B4 对目标 API 的旧基线指纹校验在实际 ARM GET 投影上可重现失败。未取得本次 Environment 审批或实际业务接受。保留现场，不使用 C5 创建新 Release，不 Re-run v0.1.7/v0.1.8。
- **任务与输入**：`SDLCRole_Test`；沿用 `aca-cloud-deployment` / [Issue #1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)，Windows 仓库根 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`。复核[项目工作流 §1.2](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[README](../../README.md#aca-existing-release)、[已确认需求 r17 §5](../requirements/req-aca-cloud-deployment.md#5-确认与下一步)、[设计 r16](../design/design-aca-cloud-deployment.md#r16-v017-continuation)（用户 2026-12-18 15:50:52 +08:00 批准实施，2026-12-21 10:43 +08:00 确认 60/25 设计决定）、[Dev 记录本轮末段](../development/dev-aca-cloud-deployment.md)、本报告 QA-R16-02 和 [11:06 DB v2 证据](../evidence/aca-cloud-deployment/aca-db-readonly-20261221-1047/results.md)。已读 #1 正文及分页相关交付；正文是历史草案。`docs/releases/release-v0.1.7.md` 是旧失败记录，本轮不改；未发现最终候选适用的 Dev 独立发布清单，现有候选/信任/现场交付见 Dev 末段。精确内容标识、改动、命令与输出见[本轮证据](../evidence/aca-cloud-deployment/test-aca-c5-20261221-1300-0800/results.md)，Dev 文档未提交改动完整保留。
- **授权边界**：用户本轮表单仅授权本机隔离验证、GitHub 与指定 ACA 测试组既有证据只读复核，以及 #1 阶段评论；不启动 App/Job、不执行新的数据库查询或写库，不读 Secret 值、不改产品或云端配置，不创建 Release、不审批、不迁移、不重跑。原窗口上限为 2026-12-21 北京时间 18:00；该时间和用户确认的持续隔离均不是发布授权。

### 已核验内容与 AC

| AC | 本轮独立结果及边界 |
| --- | --- |
| AC-07a/08a/09 | [PR #35](https://github.com/JumpStarGroup/copilot_sandbox/pull/35) 合入 B4=`2eed5c72cc35e07b670c87443ddef6ae96a25823`；[PR #36](https://github.com/JumpStarGroup/copilot_sandbox/pull/36) head `b942d15b1bfd468e5c5c0b37c446d0ded1b1e667` 由非作者 `JumpXStar` 审核并合入 C5=`3fbecd778e276ddc38fc470171662c9d0c78a646`，两者 Git tree 相同。C5 唯一正式 `published` caller 变化为固定 B4；[最终 `main` CI 50731168679/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50731168679) 确为 C5 push，已终结成功，`Backend checks` 与 `Web build` 均成功。读回 `aca-test-bootstrap` 具名 reviewer、防自批、禁管理员绕过及唯一 `Tag: v*`，这些是配置而非本次审批。Entra Graph 条件访问限制本会话；管理员在获准管理会话的精确 B4 凭据读回是**管理员证据**，非 Test 直读。Test 独立精确匹配 GitHub Variable 全文，核验 13 项 Secret 元数据，未读值。未发生真实 runner OIDC 签发/交换，未用操作者 ARM 权限代替 runner 身份。 |
| AC-11a/13 | 旧 [50244236678/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50244236678) 是 C0 的失败 `release`，恰好两个 API jobs：`aca-test / Verify first Release candidate`（成功）和 `aca-test / Verify evidence and recover the ACA deployment`（失败）。本地 B4 精确接受这两个全名、拒绝缺前缀和额外任务；核对 v0.1.8 在名字校验处失败，后续存证/执行跳过，与现场无续接水位、无固定旧 correlation 的 ARM 读回一致。C5 定向门禁退出 0，**57 passed、224 deselected**；不把 QA-R16-02 的 5 个专用 MySQL 未运行计为通过。已核验两个旧 artifact 的实际 ZIP、候选/说明/旧检查点绑定及五份应用归档等价，不只是 artifact 元数据。原迁移 Job 的 9 条唯一终态历史逐条读回，原预检及三个事故执行完整名、参数与镜像匹配；原唯一日志回执的当次受信核验未执行。 |
| AC-03a/11a/13 | 最新既有 DB v2 快照 **11:06:16 +08:00**，其执行在 ARM 为成功、事故同 digest、仅应用库 Secret 引用。既有 TLS 只读事务回执记录目标 `0009_keepalive_rules`、单一 protocol 2 `fenced`、旧 owner `50244236678:213b5986b6fa598911130dfea4b29b642e903db8` 精确匹配，无 in-flight work、应用 `idle=true`。11 张 Alembic 表的约定结构双向比对成立；Boolean/tinyint 和 21 个 MySQL 约束索引已有解释。该检查不覆盖默认值、自增、排序规则、CHECK、外键动作、索引方向/前缀、触发器及视图，不是逐字节 DDL 等价。原账号可 DML，显式只读事务不是账号级只读权限；执行前仍需授权 DBA/Environment reviewer 确认符合 r16 的 DBA 证据路径，或由设计负责人确认受信等效路径（本轮不再查库）。当前表单独立提供**环境隔离确认**：自 11:06 核验起无旁路写入、持续隔离至本次续接结束；ARM 与 DB 快照不独立证明持续隔离。如改期或隔离/证据有效性不明，必须重新确认，不沿用旧窗口。 |
| AC-10a/10b/12/13 | 四 App ARM 元数据均 `Stopped/Succeeded`、所有 revision 零副本；API 唯一 active/latest/ready 为原事故 revision，旧两份检查点匹配且无新水位，worker/web 指纹与 keepalive 外壳通过本轮检查。**API 实际配置校验失败**，见缺陷。ACR ARM 仅证实已有目标注册表及 admin 禁用，不证明 OCI digest 存在、平台或实际 runner 拉取；已停止并非服务就绪。未进行任何应用启动、健康探测、部署专项/必跑 Web 回归或部署后验证。 |

### 窗口处置和阻塞缺陷

- **QA-R16-02 的设计文字冲突已解除**：r16 §2 与 §3 一致，B4 定向边界通过。一次性续接 prepare 入口至少剩 **60 分钟**；代码在固定 `inspect` 前、complete 入口和首个续接检查点写前复核至少 **25 分钟**。其他首次恢复仍为 **135/85 分钟**。这不是 60 分钟端到端保证。prepare/上传证据/complete 的 step 上限分别为 50/10/85 分钟，另有调度、读回、各 App 就绪与开门/收尾耗时；即使在 25 分钟边界合法，唯一 inspect 可能已消耗，complete 仍会因余量不足停止。若仍以 18:00 +08:00 为截止，**17:00/17:35 只是 60/25 的数学边界，不是建议启动/审批时间**。须由获授权的负责人给出各段真实余量，覆盖重验、唯一 inspect、存证、四 App、reopen/验证和收尾，确认同一获准窗口内足够且无并发；不能只按最低门槛排程。过期、漂移、未知结果或预算不足必须停止推进并人工对账；尤其 inspect 已启动、任何写入已发出、reopen 或其结果不明时，不重放、不清理检查点、不自动开/关门或回退。
- **QA-R16-03-A（阻塞；AC-10a/10b/11a/13；退 Dev）**：在 C5/B4 下，用 [Test 只读复现](../evidence/aca-cloud-deployment/test-aca-c5-20261221-1300-0800/verify-api-baseline.py) 读回已校验 artifact 和指定 App/revisions，按实际 B4 逻辑用现有 API App 的配置/身份和旧 digest 对应的 revision 模板重建原 API 指纹。**预期**匹配原 artifact，再准确比较目标 revision 与 App 当前模板、方可进入固定 inspect；**实际**两次只读重建均不匹配，调用 `verify_failed_api_revision` 返回 `bootstrap_continuation_api_baseline_mismatch`，脚本退出 1。目标 revision 与 App 模板也观察到 `ephemeralStorage`、`revisionSuffix`、`cooldownPeriod`、`pollingInterval` 字段差异。尚不能断言旧指纹失败唯一根因或这些字段可安全忽略；也不能用 `Healthy`、名称或镜像摘要代替精确配置校验。此门禁在 inspect 前，未启动或消耗固定 inspect。由 Dev 对账 ARM 投影和已审基线、增加真实投影形状与漂移拒绝回归，若需改变校验契约由 Architect 确认；不改旧 artifact/检查点，不通过弱化断言或 PATCH 现场绕过。若改受信代码，重新取得受保护合入 SHA、精确绑定、caller 候选和该候选 `main` CI，独立复测后才重审。

### 技术放行条件、未执行项与交接

1. **未满足**：关闭 QA-R16-03-A，并在实际批准候选和仍有效的 ACA 只读投影上独立复测精确基线与目标模板；补齐对应 Dev 发布/对账清单及适用证据。若候选或受信 SHA 变化，重新验证身份、归档等价和 main CI，不能沿用 C5 放行。
2. **当次需重新核验**：由环境负责人和获准 reviewer 确认充分分段余量、持续隔离及 DBA 证据有效性；复核原两份检查点、无新增/不明 Job 与在途 Release、旧回执和原 OCI digests/平台。只有另行明确授权后才允许新正式不可变 Release 固定到实际合格候选；重新读回当次说明、Tag、run/attempt。由非发起人按 `aca-test-bootstrap` 对该运行单独审批（`approve <run_id>/1`）；本轮未有该 Release 或审批，PR 审核、历史审批、隔离确认和 Issue 评论均不能替代。获准运行须先验证实际 runner OIDC 与既有权限，再按 r16 固定旧 owner 执行唯一受控 `inspect`，不重复迁移；四 App 与实际目标就绪通过后才允许一次 `reopen`，按状态收尾。已失效的窗口或未知/部分结果先对账，不 Re-run。
3. **业务接受未满足**：表单只填负责人 `DevOps-zhuang`，无实际接受决定、接受范围、证据链接；不视为接受，不能建议发布。由有权人类明确作出并留证；本轮不自动发起 PM 验收。应用就绪、专项/回归、实际版本 smoke、固定 inspect/reopen、新 SQL、迁移均未执行；非授权或现场失败，不计为通过。没有生产结论、部署完成结论或技术 sign-off。
4. **手动交接**：通过 `/agent SDLCRole_Dev` 交 API 缺陷和证据；如须调整设计投影或 DBA 证据条件，交 `/agent SDLCRole_Architect`。业务接受缺口交由人类，明确请求时可由 `/agent SDLCRole_PM` 协助。
5. **远程同步已完成**：本机报告和证据先保存，再通过已获准等效 `gh issue comment` 追加并经 GET 读回核验 [Issue #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7902215594)（`7902215594`）；未改正文、状态或标签，没有远程 QA sign-off。

## QA-R16-02：v0.1.8 Job 名称修复与续接预算复核（2026-12-21）

- **任务/输入**：`aca-cloud-deployment` / [Issue #1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)，角色 `SDLCRole_Test`；工作目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`。复核已确认需求 r17（`docs/requirements/req-aca-cloud-deployment.md`）、已批准设计 r16（`docs/design/design-aca-cloud-deployment.md`）、Dev 当前记录 `docs/development/dev-aca-cloud-deployment.md`、README 与项目工作流。用户明确授权 Issue #1 跟踪。#1 正文及最新评论已读取；评论 `7900365654` 记载 60/25 分钟两处实现及设计 §2/§3 冲突，`7900337550` 记载准备 50 分钟与存证 10 分钟的 workflow 上限及可能耗尽预算。Dev 记录最新记录 v0.1.8 run `50721008532/1` 因 job 名称不匹配在 `continuation-prepare` 失败；该现场事实未由本轮独立访问 Actions 验证。
- **候选/差异**：HEAD `dbe717a9aaaf53f304bc8dabeb9a4a34d710242f`，未提交且未暂存；工作树还包含 README、设计、Dev 文档改动。本轮受测产品/测试内容是未提交的 `scripts/azure/aca_bootstrap.py` 与 `tests/test_aca_release.py`；具体 SHA-256、完整状态及命令记录见[本轮执行清单](../evidence/aca-cloud-deployment/test-aca-continuation-20261221-1143-0800/run.json)。测试前后受测文件 SHA 一致。Test 未修改产品代码、后端测试、云端配置或 Release。
- **独立后端门禁：本机通过**。仓库根执行用户指定命令 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，以不继承 Azure/GitHub/ACA/数据库凭据的最小环境运行；退出 0，**293 passed、5 skipped、57 warnings，10.01 秒**。5 项均要求独立空 MySQL 测试库，因本轮未获准/未配置而跳过，不计通过；57 条为 Alembic `path_separator` 弃用警告。完整日志见[pytest.txt](../evidence/aca-cloud-deployment/test-aca-continuation-20261221-1143-0800/pytest.txt)。
- **名称修复（本地代码范围通过）**：实现现在只接受两个完整名称 `aca-test / Verify first Release candidate` 和 `aca-test / Verify evidence and recover the ACA deployment`，并要求恰好两个 job；单测接受这组 API 格式名称，分别拒绝缺 `aca-test /` 前缀的旧名称以及 3 个 job。完整套件及聚焦复跑均通过；聚焦命令结果为 **25 passed、273 deselected，退出 0**，见[聚焦日志](../evidence/aca-cloud-deployment/test-aca-continuation-20261221-1143-0800/focused-regression.txt)。这证明本地精确匹配/拒绝逻辑，未独立读取 v0.1.8 Actions 实际 API 响应或现场状态。
- **预算复核**：本地 continuation 专用常量为准备 `60*60` 秒、首次后续写入前 `25*60` 秒；通用 recovery 常量仍为 `135*60`/`85*60` 秒。`continuation_prepare`、`continuation_complete` 的检查位置与授权检查受测；参数化边界测试验证不足 1 秒拒绝、恰好达到阈值才继续，既有 recovery 测试验证 135/85 未被改成更低门槛。聚焦复跑包含精确 job 名称、continuation 边界及 recovery 预算测试。
- **预算残余阻塞（AC-11a/13；交 Architect 澄清、Dev 处理）**：这些测试准确验证各入口的单独剩余时间下限，但不证明两阶段加起来可在 60 分钟窗口中完成。当前受信 workflow 对 continuation 准备/存证分别设 50/10 分钟超时；准备后、唯一 inspect 完成及 artifact 存证后，`continuation_complete` 仍要求剩余 25 分钟。若前置步骤接近超时，可能已执行唯一 inspect 而后续安全门禁停止，须人工对账；不是测试漏掉一次单纯边界，而是端到端时间预算/安全预留未被验证。另，设计 r16 §2 已写 60/25，§3 AC-07a/08a/09 映射仍写 135/85，设计文本内部不一致。应由 Architect 澄清批准契约、由 Dev/设计责任方决定是否增加 inspect 前后的安全预留或调整步骤预算；本轮不改实现或设计。
- **额外静态检查**：受测 Python 文件 AST 解析通过；`git diff --check` 退出 0。结果见[静态检查记录](../evidence/aca-cloud-deployment/test-aca-continuation-20261221-1143-0800/static-checks.txt)。报告、日志与清单均为本机证据，未提交。
- **结论：阻塞，不放行真实续接或部署。** 本地 job-name 修复和单项预算门禁通过；但预算端到端风险及设计冲突尚未解决，当前授权也未覆盖 Azure/Actions 现场核验或云端操作。未读取/改动 GitHub/Azure 配置，未访问数据库，未运行 Job/App、Release 或 Web E2E。不能独立确认真实现场安全、当前审批/信任/窗口及外部写入者隔离；按门禁不进入应用就绪、Web 专项/回归或发布步骤。5 个真实 MySQL 测试及线上 Actions/API 名称、实际部署版本、四 App、DBA/隔离证据均未由本轮验证。禁止将本机测试通过等同于现场安全、业务验收或发布批准。
- **远程同步**：本机报告及证据先保存；按用户授权使用 `gh issue comment` 向 #1 追加并读回核验[本阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7900869393)（ID `7900869393`）。远程状态为已同步；评论明确本地通过与整体阻塞的边界。

## QA-R16-01 返工独立复测（2026-12-18 16:41 +08:00）

- `SDLCRole_Test`；关联 [#1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)，沿用 `agents/aca-actions-existing-env` 当前 Windows 工作树。依据[需求 r17](../requirements/req-aca-cloud-deployment.md) AC-11a/13、用户于 15:50:52 +08:00 批准的[设计 r16](../design/design-aca-cloud-deployment.md#r16-v017-continuation)、[Dev 返工记录](../development/dev-aca-cloud-deployment.md)及本报告原缺陷。已读取 Issue 正文及最新评论；修复依据为本机 Dev 记录。仅授权本机独立验证，真实发布和 DBA 核验不在本轮。
- **结论：QA-R16-01 本地定向独立复测通过；发布现场未验证。** 本机 HEAD `5bea0a1d718d7a2e722d12597fd3555dadc2b45a` 加未提交候选；6 项 Dev 交付文件 SHA-256 逐项一致，`git diff --check` 通过，见[候选证据](../evidence/aca-cloud-deployment/test-r16-qa01-20261218-1641/candidate.txt)。未修改产品、Dev 资产或 Web 测试。
- **后端门禁**：从仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，移除子进程中的 DB/Azure/GitHub/发布配置，退出 0，**287 通过、5 跳过、57 条既有 Alembic 弃用警告**。[日志](../evidence/aca-cloud-deployment/test-r16-qa01-20261218-1641/backend.txt)。选择发布及迁移套件覆盖受影响续接以及既有发布路径；没有获准使用专用 MySQL，5 项未运行、不计通过。
- **独立合成回放**：同一仓库根用 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short docs\evidence\aca-cloud-deployment\test-r16-qa01-20261218-1641\replay.py`，退出 0，**6 通过**。[脚本](../evidence/aca-cloud-deployment/test-r16-qa01-20261218-1641/replay.py)、[结果](../evidence/aca-cloud-deployment/test-r16-qa01-20261218-1641/replay-final.txt)。首次因 Test 自有脚本语法错误无法收集，已修正并完整重跑，[首次日志](../evidence/aca-cloud-deployment/test-r16-qa01-20261218-1641/replay.txt)不计产品失败。
- **AC-11a/13**：模拟列表只返回状态与时间，以单条执行 GET 提供模板；实际续接准备及真实历史/启动门禁路径拦截原 preflight 前的固定 inspect、固定 reopen 和不可读模板，均为零 POST；无关早期终态记录可通过并到达模拟 `/start`，排除测试仅证明一律拒绝。后续只允许已绑定 inspect，额外同 correlation 的历史记录仍被拒绝。审查确认新校验接入首个检查点前及各阶段边界，reopen 启动还沿用精确执行集合校验，日常历史规则未改变。
- **未执行及交接**：未接触 Azure、MySQL、Environment、Release 或 App；未启动 Web，续接专项及回归依赖获准实际部署候选，本轮未运行，不是业务接受或发布批准。真实执行模板若缺字段会安全停止；连续读回不是原子锁。交发布负责人另行取得受保护合入与信任/入口切换授权、核验实际现场及 DBA/外部写入隔离，确认窗口与独立审批后再发布新正式 Release；不要 Re-run v0.1.7。当前 MCP 无评论写入工具，#1 复测结果尚未同步。

## r16：v0.1.7 `update-api` 一次性续接独立验证（2026-12-18）

- **结论：阻塞，不签署本地候选通过，也不进入后续云端/Web 阶段。** 发现 QA-R16-01：旧迁移 Job 历史允许规则可能接受已执行过的固定续接 `inspect` correlation，之后又发出同一 correlation 的新 inspect，违反 r16 明确的“不重放”门禁。
- **输入与批准**：任务 `aca-cloud-deployment` / [#1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)；已确认[需求 r17](../requirements/req-aca-cloud-deployment.md)、用户于 2026-12-18 15:50:52 +08:00 批准的[设计 r16](../design/design-aca-cloud-deployment.md#r16-v017-continuation)、最新[Dev 实施与验证记录](../development/dev-aca-cloud-deployment.md)及 Issue Dev 阶段评论 [7834487801](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7834487801)。本轮未将 Dev 的测试结果视为独立证据。
- **候选及授权范围**：工作目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`，HEAD `5bea0a1d718d7a2e722d12597fd3555dadc2b45a` 加本地未提交改动。仅独立检查当前代码、在本机合成环境重跑后端门禁并静态解析 workflow。无 Azure/数据库/发布执行授权；不读取 `.env`，不连接 MySQL，不启动服务、Job 或 App，不改产品代码或开发侧测试。
- **独立后端门禁：本机测试通过，但不足以解除阻塞。** 仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出码 0，**273 passed、5 skipped、57 warnings**，14.47 秒。[独立日志](../evidence/aca-cloud-deployment/test-r16-continuation-20261218-1618/backend-gate.txt)。5 项均要求专用空 MySQL 测试库，未运行、不计通过；57 条为既有 Alembic `path_separator` 弃用警告。相关 Python 内存编译、workflow YAML 解析（3 jobs）及 `git diff --check` 通过，见[静态检查](../evidence/aca-cloud-deployment/test-r16-continuation-20261218-1618/static-checks.txt)和[差异检查](../evidence/aca-cloud-deployment/test-r16-continuation-20261218-1618/diff-check.txt)。
- **QA-R16-01（阻塞；AC-11a/13；退 SDLCRole_Dev）— continuation 未排除原始 preflight 之前出现过的固定 inspect/reopen correlation。**
  - [续接证据校验](../../scripts/azure/aca_bootstrap.py#L944)在初次准备时以固定旧 owner inspect 之前调用 `verify_original_preflight()`，随后校验旧 Job 历史；[原始 preflight 校验](../../scripts/azure/aca_bootstrap.py#L625)将 `additional_expected` 交给[通用历史门禁](../../scripts/azure/aca_release.py#L430)，并允许截止原 preflight 开始时间前的额外终态 Job。该门禁对额外记录只检查终态及时间，不读取它的容器命令、参数或 correlation。
  - **独立最小复现**：构造四条预期成功执行及一条早于 cutoff 的失败执行，额外执行 template 带有精确参数 `inspect 50244236678-1-inspect 213b5986b6fa598911130dfea4b29b642e903db8`；实际 `assert_execution_history()` 未报错并接受该记录。[Test 自有回放脚本](../evidence/aca-cloud-deployment/test-r16-continuation-20261218-1618/prior-inspect-replay.py)、[结果](../evidence/aca-cloud-deployment/test-r16-continuation-20261218-1618/prior-inspect-replay-confirmed.txt)。这仅为合成输入，不声称现场曾发生该执行。
  - 因为初次准备没有传入预期 inspect execution ID，该额外执行会被当作许可的早期旧历史；后续仍可用同一固定 correlation 创建新的 inspect Job。由此无法满足 r16“历史中不存在此前同 correlation inspect/reopen，重复或结果未知即停止”。设计要求在任何开始 continuation inspect 前发现其精确旧 correlation 并 fail closed，不得放宽 r15.1 对旧历史的通用兼容规则，也不得触碰数据库门闩/恢复水位来掩盖问题。
- **其余覆盖与未运行项**：新 Release marker、检查点格式/转换、API 旧 revision 保留、App 恢复顺序及不调用 `upgrade` 已由后端测试覆盖；未发现 workflow YAML 解析错误。真实 Release/CI、Environment/OIDC、Azure Job/App 状态、实际数据库 schema/gate/idle、DBA 与外部写入者隔离证明均未核验；5 项 MySQL 整合测试未运行。因后端门禁发现阻塞，按流程不进入应用环境核验或 Web 专项/回归；不把未运行记为通过。
- **证据与变更边界**：本轮证据位于 `docs/evidence/aca-cloud-deployment/test-r16-continuation-20261218-1618/`。Test 未修改产品、后端业务测试或 Dev 资产，只新增本报告本节和本轮合成回放/日志；需 Dev 修复并更新开发记录后，Test 再核对修复输入并独立复测。
- **远程跟踪未完成**：开始前已读取 #1 正文及最新 Dev 评论。本轮发现的 MCP 实例提供 Issue 读取工具但未发现 `add_issue_comment`；依项目工作流不擅自改用 gh。QA-R16-01 与阻塞结论已先保存本机，尚未同步远程；未新建 Issue 或修改 Issue 正文、状态和标签。

## r15.1 恢复 Job 历史独立复验（2026-12-18）

- `SDLCRole_Test`，关联 [Issue #1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)；本轮仅获准本机隔离后端门禁、合成回放和 Issue 跟踪，不执行真实发布。
- **输入与批准**：[需求 r17](../requirements/req-aca-cloud-deployment.md) AC-03a/11a/13、[设计 r15.1](../design/design-aca-cloud-deployment.md#r15-1-recovery-job-history)（用户批准兼容缺失 `endTime` 的旧终态，Architect 已补记）、[Dev 交付及差异](../development/dev-aca-cloud-deployment.md)。Issue 正文为初始范围；使用本机已确认 AC 与后续评论核对，不以 CI、Dev 旧结果或真实列表的 Dev 回放代替独立执行。
- **候选核验**：原工作目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`。本机 HEAD／PR #29 head `92163c54d8a0f7dcdfbcdffc82aeeac6a849726a` 与 `main` merge `f5b1a3429a5a9d4049471d213d351283f378a577` 三者 tree 同为 `07f803a1d1e20e95401c8c44b828eee38e06e104`。合并相对第一父提交仅改 README、发布脚本和发布测试；审查确认严格默认、检查点与预检/封门调用未移除。执行前后核对 tree、工作树差异及受测文件 SHA-256，只有三个既存角色文档有跟踪变动；门禁归档的受测脚本、测试及 SQL 再逐项与 merge blob 字节比对。
- **后端门禁：本地定向通过**。仓库根执行 `.venv\Scripts\python.exe docs/evidence/aca-cloud-deployment/test-r15-1-20261218-1432/run.py gate gate-snapshot-scoped --snapshot`；子进程在同一候选的临时 Git 归档执行 `pytest -q -p no:cacheprovider --tb=short -rs tests/test_aca_release.py tests/test_migrations.py`，退出 0，**236 通过、5 跳过、57 条 Alembic 弃用警告**。[日志与版本指纹](../evidence/aca-cloud-deployment/test-r15-1-20261218-1432/gate-snapshot-scoped.txt)。该选择覆盖发布/恢复及迁移既有影响面，不选无关 API、worker 或 UI 套件。子进程按环境变量白名单启动，不继承外部 DB、Azure、GitHub 或审批变量；临时用户/凭据目录、Python 网络调用审计拦截、门禁仅允许精确的两条本机 Git 命令；未读取项目 `.env` 或连接共享 DB。5 项专用 MySQL 无授权连接，未运行、不计通过。
- **门禁执行差异**：[首次](../evidence/aca-cloud-deployment/test-r15-1-20261218-1432/gate.txt)被 Test 的拦截器禁止夹具所需的本机 Git 查询；精确放行后，[工作树重跑](../evidence/aca-cloud-deployment/test-r15-1-20261218-1432/gate-rerun.txt)仅剩字节断言失败（归档 LF、Windows 工作树 CRLF，`git ls-files --eol` 证实）。首次全树归档还遇到与任务无关的旧证据路径超出 Windows 路径上限（WinError 206），未执行 pytest；缩小临时归档到门禁输入后全量通过。未更改原文件、Git 配置或开发侧夹具。Windows 字节比较可移植性问题交 Dev 知悉，不是本定向修复的阻塞性产品缺陷。
- **Test 自有回放：34 通过，0 跳过，退出 0**。在原工作目录执行 `.venv\Scripts\python.exe docs/evidence/aca-cloud-deployment/test-r15-1-20261218-1432/run.py replay`，[日志](../evidence/aca-cloud-deployment/test-r15-1-20261218-1432/replay.txt)、[用例](../evidence/aca-cloud-deployment/test-r15-1-20261218-1432/test_recovery_history.py)。复用上一轮 Test 的合成候选和检查点结构；保留真实历史校验、原预检校验、检查点读回、Job 启动和回执处理代码，仅替换外部边界及本轮非目标的审批/制品/现场输入，在模拟 ARM `/start` 捕获封门请求，不执行封门或升级。

| AC | 本轮独立结果 |
| --- | --- |
| AC-13 | 6 条合成历史（唯一原成功预检，5 条旧终态、其中 2 条省略 `endTime`）允许只读准备；加入唯一新成功预检及绑定回执后允许到达模拟封门。显式 `null`、`endTime == startTime < cutoff` 放行；原／新预检缺失、重复、非成功，或回执错配、重复、缺失均阻断。 |
| AC-03a / AC-11a | 拒绝开始时间缺失／空／无效／等于或晚于原预检开始，结束时间空／无效／早于自身开始／等于或晚于 cutoff，以及非终态、空状态、未完整分页。未知新增在首次 `inspect` 写前注入时，断言零检查点、零 Job；在预检启动前、预检完成后、封门启动前分别注入，断言相应 Job 和升级未启动，按实际阶段保留已写检查点，原检查点和日常水位不变。默认严格路径拒绝同样的合法旧历史，仅精确预期集合通过。 |

- **结论：本轮本地定向独立通过**（236 + 34 = **270 通过**，另有 5 项真实 MySQL 跳过）；未发现本修复范围内阻塞性产品缺陷。完整真实环境验证仍未完成：专用 MySQL、真实 Environment/OIDC、Azure Job/App、实际迁移、应用就绪与云端 Web 专项／回归均未运行；无应用 UI/API 或 schema 变更，不新增本地 Web 测试，不启动任何服务。无生产验证、发布准入或业务接受结论。未提交、推送、改配置、请求部署权限或发 Release。
- **Issue 同步未完成**：MCP 已读取 [#1 正文](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)、[用户确认的 Dev 记录](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7831599478)、[PR #29 Dev 交付](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7831734049)及[既有 Test 窗口更正](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828942411)。当前工具无 `add_issue_comment`，旧轮次 `gh` 记录不能核实本轮备用授权；未调用 `gh`、未发布评论。后端门禁与回放结论已先落本机，待可用且授权的同步路径。
- **落盘核验**：报告原有未提交内容原样保留，本轮仅在顶部追加。`git diff --check` 与 `git diff --cached --check` 均退出 0，无暂存变更；原有设计与 Dev 文档未编辑。两份最终运行日志非空，证据目录按仓库规则本机忽略。

## r15 简化恢复独立验证（2026-12-18，本地通过；完整验证阻塞）

### 11:18 用户要求推进 ACA 测试环境发布

- 用户明确要求本次不等待额外的隔离 MySQL 测试，尽快推进 Azure ACA 测试环境发布。记录为 **5 项未运行，用户要求不作为本次排期前置**，不改写为通过，不取消发布流程内的停写确认、当次 MySQL `preflight`、迁移结果和 schema 核验。已有本地测试和回放结论不变，真实审批/OIDC、迁移及 Web 尚未验证。
- **发布交接**：本机候选仍未提交，现有发布入口仍固定旧受信 SHA；直接创建 Release 不会运行 r15。交 `SDLCRole_Dev` 按 [r15 启用顺序](../design/design-aca-cloud-deployment.md#3-一次启用改期和应用版本不再重绑)推进：经授权合入受信候选，取得并核验新 SHA，核对精确 OIDC 信任，再切换唯一 caller 并核验 `main` CI。随后由获准发布负责人创建正式 Release，由独立 reviewer 审批一次。Test 本轮未执行发布、迁移或云端写入。
- 交接结论已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828991179)。

### 11:15 后复核：更正窗口问题定级

- 用户明确表示发布窗口可调整、无需反复作为重点。Test 重新核对 r15：135 分钟是准备入口的最低检查值，不是“一定完成”的承诺；执行入口和写入前另有 85 分钟检查，预算不够会安全停止。因此此前把 135 与步骤超时之和的差异定为**高等级缺陷并据此判定本地候选失败不恰当，予以撤回**。原记录保留以便审计，不代表当前结论。
- 145 分钟是三个步骤的超时上限之和，并非预期耗时；审批、排队、checkout 和其他开销仍需在实际维护窗口中预留。job 自身 150 分钟超时独立于外部维护窗口：过慢可能取消运行，若已发出写入则必须按既有协议对账；不声称调整窗口就能消除此风险。现有 135/85 分钟门禁、失败关闭及一次审批不变，也不要求仅为这一时间差重走设计和开发。
- **当前结论**：已执行的本地合成/SQLite 后端验证、独立回放及静态检查通过；**完整独立技术验证仍阻塞**，因为 5 项真实 MySQL 测试跳过，且真实 Environment/OIDC、实际迁移和适用 Web 验证尚未执行。需环境负责人提供隔离的专用空 MySQL 测试库及明确运行授权；通过相关后端门禁后才能继续应用就绪和 Web 阶段。此更正不等于业务接受、窗口确认、Git 授权或部署批准。
- 用户所指的[旧环境配置记录](../evidence/aca-cloud-deployment/dev-r14-postmerge-config-20261217-2049/validation.txt)是 2026-12-17 的历史证据，显示当时 caller 仍固定旧 SHA、Graph 因条件访问未读/改联合凭据；不能作为 r15 新 SHA 已获信任或当前现场已就绪的证据。
- 同步状态：更正已追加并精确读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828942411)（ID `7828942411`）；未修改先前评论或删除失败证据。

- **角色/任务**：`SDLCRole_Test`，`aca-cloud-deployment` / #1；工作目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`，HEAD `ae7a3ca1e9af48646c7aeda720ac74b69522da13` 加未提交候选。
- **输入**：已确认[需求 r17](../requirements/req-aca-cloud-deployment.md)、用户于 2026-12-18 10:51:49 +08:00 批准的[设计 r15 §§0–4](../design/design-aca-cloud-deployment.md#r15-simplified-inspect-recovery)、Dev 的[交付记录](../development/dev-aca-cloud-deployment.md)和[r15 候选清单](../evidence/aca-cloud-deployment/dev-r15-20261218/candidate-sha256.txt)。开始复核时清单中 11 个代码/输入文件的 SHA-256 均与工作树逐项相符；因此本轮从同一个本地候选开始，不以 Dev 测试结果代替独立执行。
- **授权与范围**：用户要求立即独立验证。仅执行本机合成/SQLite 检查、静态分析和文档一致性检查；不访问 Azure、GitHub Actions/Environment 运行现场、Azure OIDC、远端 MySQL 或生产数据；GitHub 仅用于同步授权的 Issue 阶段记录。不启动 App/Job，不提交、推送、创建 PR/Release 或改云配置。AC-07a/08a/09/03a/10a/10b/11a/12/13 中可本机验证的发布候选、审批绑定、窗口、恢复检查点及失败关闭先走独立后端门禁；缺真实 MySQL 时停止后续需要它的发布结论。维护期 UI/Web 真实环境专项、真实审批、OIDC、实际资源及业务验收不以本机检查代替。
- **本地报告及证据**：本文件持续维护；本轮独立脚本/日志保存在 `docs/evidence/aca-cloud-deployment/test-r15-20261218-1103/`。真实 Azure/GitHub/数据库环境未执行，不以本地结果代替发布准入。

### 原始验证记录（窗口缺陷定级与失败结论已被上方更正）

- **后端门禁：本地通过**。仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rA tests\test_aca_release.py tests\test_migrations.py`，退出 0：**223 passed、5 skipped、57 warnings**；5 个 skip 是无专用 MySQL 的环境测试。进程清除 Azure/ARM/Actions/GitHub/MySQL/数据库 URL 环境变量，使用合成配置与 SQLite。[实际日志](../evidence/aca-cloud-deployment/test-r15-20261218-1103/backend-regression.txt)
- **Test 自有故障回放：通过**。从仓库根用 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rA docs\evidence\aca-cloud-deployment\test-r15-20261218-1103\replay.py`，最终退出 0，**29 passed**。覆盖 Release marker/版本/schema/说明绑定、审批身份与 Environment/attempt、135/85 分钟边界，以及额外 Job、审批失效、preflight 未知结果和窗口过期时停止；仅替身模拟 GitHub/Azure/artifact 等接口，未发生云端调用。[最终日志](../evidence/aca-cloud-deployment/test-r15-20261218-1103/pytest-replay-attempt2.txt)。首次运行的 4 个失败为 Test 替身/预期异常构造错误，修正 Test 自有脚本后全量重跑；原始结果保留在 `pytest-replay.txt`，不计为产品缺陷。
- **工作流静态结构：通过，但预算存在缺陷**。用机器已有 Azure CLI Python 内的 PyYAML 解析工作流，核对候选 job 无 Environment/OIDC 写权限、单一 `aca-test-bootstrap`、依赖与权限、artifact 上传/输出绑定、README 窗口说明及受影响 Python 语法。[静态结果](../evidence/aca-cloud-deployment/test-r15-20261218-1103/workflow-static-final.txt)。未运行 actionlint/托管 runner，亦未验证真实审批/OIDC。
- **QA-R15-01（高，退 Architect；设计定案后由 Dev 修复）— 135 分钟入口门槛不足以兑现获批的执行预算，AC-03a/13**。设计 r15 §2 和 README 规定准备入口至少剩 135 分钟，并解释为“50 分钟准备 + 85 分钟执行”。实际受信 workflow 在准备后还须完成最长 10 分钟的 artifact 上传；三个步骤上限依次为 **50 + 10 + 85 = 145 分钟**。若入口检查刚好剩 135 分钟、准备和上传均用满各自上限，执行入口只剩 75 分钟；`recovery-complete` 的 85 分钟预算检查会在首次恢复检查点写入前安全停止。因此该设计承诺的 135 分钟窗口并不保证一次完成；现行 150 分钟 job 上限也只留 5 分钟给 checkout/启动等开销。应由 Architect 明确可执行预算（至少覆盖三个有界步骤及作业前置耗时），或批准调整步骤预算/流程；随后 Dev 同步实现、文档和边界测试。本轮未越权修改产品/设计文件。
- **结论：失败，不签署 r15 发布候选通过，不进入环境/Web/发布阶段**。本地合成门禁和故障回放通过，但 QA-R15-01 尚未解决；5 个 MySQL 测试跳过。未连接 Azure、真实 GitHub Environment/OIDC、专用 MySQL 或生产数据；未启动应用/Job、迁移或部署；AC-07a/08a/09/10a/10b/11a/12/13 的真实环境验收、维护期 Web 专项和业务接受仍未完成。没有提交、推送或创建 PR/Release。
- **工作树检查**：`git diff --check` 退出 0；[检查日志](../evidence/aca-cloud-deployment/test-r15-20261218-1103/git-diff-check-final.txt)。本轮 Test 仅新增/更新本报告及 `docs/evidence/.../test-r15-20261218-1103/` 下专属脚本和日志，未修改产品工作流、应用代码或 Dev 测试。
- **Issue 同步**：开始评论 ID `7828723424` 已精确读回；本轮失败结论及 QA-R15-01 已同步并精确读回 [#1 独立验证评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828789949)（ID `7828789949`）。未新建 Issue 或改正文/标签/状态。

- 角色：`SDLCRole_Test`；轮次：2026-12-11 / r12；结论：**失败，不进入 Web 阶段**。工作目录：`C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`；分支 `agents/aca-actions-existing-env`，基线 `4e8c00f` 加本地候选，见[候选哈希](../evidence/aca-cloud-deployment/test-r12-20261211-1137/content-sha256.txt)。
- 输入：[需求 r16](../requirements/req-aca-cloud-deployment.md)、[获批设计 r12](../design/design-aca-cloud-deployment.md)、[Dev 记录](../development/dev-aca-cloud-deployment.md)、[#1 批准](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608202237)及[开发交付](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608607157)。用户于 11:37 +08:00 请求独立验证及 GitHub 保护盘点；不修改仓库设置、不连接共享数据库、不执行真实发布。

## 后端门禁发现

- **QA-R12-01（高，退 Dev）：已验证候选的重跑在数据库门闩关闭时仍报 `Verified`**（AC-10a、AC-11a）。最小独立复现：向 [Publish.finish](../../scripts/azure/aca_release.py#L703) 提供 `verified` 检查点和四个健康候选 revision，将实际门闩模拟为 `fenced`，调用 `verify_only=True`。实际只探测首页/API 健康与四个 revision，未查询数据库门闩或候选 schema，仍输出 `Verified`；[复现输出](../evidence/aca-cloud-deployment/test-r12-20261211-1137/verified-fenced.txt)。健康探针可在闭门期间通过是设计要求，所以不能代替业务已开放的证据。预期：同候选只读复验确认门闩为 `open`、实际 schema 及结构符合目标；不可确认则阻断，不重复迁移、开门或更新 App。不要把本轮复现视为真实 Azure 故障。
- 代码核对覆盖正式 Release/审批、四目标、迁移/保活、恢复及范围限制（八条 AC）；Dev 文件哈希清单逐项比较无差异。当前没有可授权使用的专用空 MySQL；不使用本机共享数据库。未启动应用、专项 Web 或回归：后端门禁失败，且真实环境尚无发布配置授权。
- 在仓库根使用 Windows 项目虚拟环境执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py tests\test_keepalive.py`，退出 0，**295 通过、6 跳过**（专用 MySQL 未配置），见[独立日志](../evidence/aca-cloud-deployment/test-r12-20261211-1137/pytest.txt)。套件退出 0 不覆盖上述独立复现。Dev 修复并更新开发记录后，重新跑后端门禁、隔离 MySQL 和适用的专项及回归。真实 Actions、Azure、业务接受与环境批准均未验证。

## GitHub 只读盘点

| 项目 | 实际读回 | 后续 |
| --- | --- | --- |
| `aca-test` | 两名具名用户、禁止自审和管理员绕过、唯一 `Tag: v*`；环境 ID 变量与实际 ID `30362233492` 一致。 | 保留；真实审批与 rerun 尚未验证。 |
| `main` / 规则集 | API 返回 `protected=false`，有效分支规则与仓库/上级可见规则集列表均为空。 | 要求 PR 及独立审查、保护工作流/发布控制脚本、禁止强推/删除；CI 注册后把 `Backend checks`、`Web build` 加为必需。 |
| 发布 Tags | 未读到规则集；`aca-test` 的 Tag 规则仅限部署入口，不保护 Git Tag。 | 设 `v*` Tag ruleset，限制创建者及禁止修改、删除；保留最小必要的授权发布路径。 |
| 不可变 Release | `enabled=false`。 | 管理员开启；运行时会拒绝非 immutable 候选。 |
| Actions / CI | Actions 已启用，仓库允许所有 Actions；远程工作流 API 仅列 Dependency Graph，项目 CI 尚未注册。 | 先经授权让 CI 文件合入并产生检查，随后验证必需检查生效；受信发布工作流待审阅固定 SHA，不启用正式触发。 |

未改设置或写入 Azure；OIDC、Secrets、发布触发不属于本轮。

阶段结果已同步并读回 [#1 独立验证评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608944496)（ID `7608944496`）；未新建 Issue 或改状态。

## QA-R12-01 独立复测（2026-12-11 13:45 +08:00）

- `SDLCRole_Test` 按本轮请求仅做本地复测，不访问 GitHub 或 Azure，不读取 `.env`。沿用上述工作目录和分支；输入仍为 10:48 确认的需求 r16、10:57 批准的设计 r12，增加 [Dev 修复记录](../development/dev-aca-cloud-deployment.md#2026-12-11qa-r12-01-复验误报修复)。本节为本报告第二轮，保留上轮失败和 GitHub 历史快照。
- 范围：先复核修复文件指纹与上轮基线，独立从发布入口回放原误报场景（AC-10a、AC-11a），再重跑原后端门禁。不连接任何未经授权的数据库，不使用旧证据替代新结果。
- **QA-R12-01（高）在合成场景中不再复现；本地自动化复测通过，完整技术验证阻塞。** [候选指纹](../evidence/aca-cloud-deployment/test-r12-qa01-20261211-1345/content-sha256.txt)记录 HEAD 和实际本地文件；上轮 21 项指纹中，修复的发布脚本、发布测试、README 与 Dev 最新清单一致，其余 18 项与上轮一致。
- 从仓库根执行 `.venv\Scripts\python.exe docs\evidence\aca-cloud-deployment\test-r12-qa01-20261211-1345\replay.py`，退出 0，[5 个独立回放场景](../evidence/aca-cloud-deployment/test-r12-qa01-20261211-1345/replay.txt)全部符合预期。调用实际 `deploy` 入口、保留真实检查点决策，仅替换外部依赖：本次 attempt `7`（非检查点的 `2`）绑定候选镜像执行 `inspect`；`fenced`、`draining` 和 schema 待升级均在入口探测前阻断；门闩已打开但 keepalive 未就绪也不输出 `Verified`；只有 schema 当前、门闩打开且四 App 就绪才成功。测试替身不提供迁移写操作、应用更新或检查点写入接口，未发生此类调用。不视为真实 ACA Job 或 GitHub 重跑验证。
- 从仓库根重跑上轮同一命令 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py tests\test_keepalive.py`；Windows 项目虚拟环境、SQLite 临时库及合成 Azure 数据，子进程移除外部数据库和云环境变量。退出 0，**301 通过、6 跳过**（新增 6 项修复用例；跳过仍为专用 MySQL），见[独立日志](../evidence/aca-cloud-deployment/test-r12-qa01-20261211-1345/pytest.txt)。`git diff --check` 通过。
- 余下门禁：尚无获准的独立 MySQL 空库和已迁移测试库，未验证 AC-03a/AC-11a 的真实停写竞态、InnoDB 迁移锁和恢复。不越级启动应用或运行 Web 专项和回归；真实 Actions 审批/rerun、Azure 与业务验收也未执行。请环境负责人提供隔离库及执行授权，再补齐后端门禁和适用 Web 验证；本轮不出具完整技术通过或发布批准。不改产品或既有测试，不提交、推送、部署，按本轮本地范围未同步 Issue。

## 后续环境准备（2026-12-11 14:05 +08:00）

- 用户授权本机独占 MySQL 测试库及 Azure 测试环境只读盘点。通过进程和端口确认本机已有原生 MySQL 监听 `127.0.0.1:3307`，有活动连接；未获得专用测试账号的安全注入方式，未读取 `.env`，未连接、创建库、停止或修改该服务。
- `az account show`（当前上下文及已登记的测试订阅）均返回需先 `az login`，Azure 控制面盘点未执行。已知测试站点公开首页及 `/api/health` 均返回 HTTP 200，后者为 `status=ok`、`database=ok`；这不证明实际部署版本、四 App、迁移状态或旧进程可排空。待登录并确认目标后继续。未做任何 Azure 修改、迁移或部署；完整技术门禁仍阻塞。

## 隔离 MySQL 与 Azure 只读盘点（2026-12-11 14:18 +08:00）

- 用户批准启动本轮专用本机 MySQL 实例和测试库，并已登录 Azure。基于上节批准范围使用 Windows MySQL 8.4.13，七个独占合成数据库；后续运行禁用 MySQL X 插件，SQL 仅绑定 `127.0.0.1`。进程和数据库已清理，原有 MySQL 进程保留。候选文件与[上轮指纹](../evidence/aca-cloud-deployment/test-r12-qa01-20261211-1345/content-sha256.txt)一致。
- **安全偏差与处理**：第一次尝试启动时，MySQL X 插件意外监听 `::` 的 `33060`，与仅本机监听的授权不符；认证未成功、测试未开始。父进程结束后子进程残留，已按实际 PID 停止并删除本轮目录；由于私有临时日志已清理，无法证明该短暂监听期间没有连接。后两次运行明确禁用该插件、SQL 仅绑定 loopback，均正常关闭并清理。原始失败记录见[首次运行](../evidence/aca-cloud-deployment/test-r12-mysql-20261211-1418/run.txt)，不将首次失败写成通过。
- **后端相关门禁通过**：从仓库根执行本轮 [隔离执行器](../evidence/aca-cloud-deployment/test-r12-mysql-20261211-1418/isolated_mysql.py)，它独立初始化 MySQL、迁移一份保活测试库，运行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py tests\test_keepalive.py`；最终[日志](../evidence/aca-cloud-deployment/test-r12-mysql-20261211-1418/pytest-with-race.txt)退出 0、**307 通过、0 跳过**。包括真实 MySQL 增量迁移锁、封门排空、迁移重开及保活规则并发锁；仅为本地隔离库，不代表 Azure 实库迁移通过。
- **独立并发回放**：[竞态脚本](../evidence/aca-cloud-deployment/test-r12-mysql-20261211-1418/gate_race.py)在 InnoDB 实际确认两条会话等待门闩锁，四轮让真实 `admit` 与 `drain` 竞争；四轮均为先登记，`fence` 确认 busy，完成登记后才可封门。[结果](../evidence/aca-cloud-deployment/test-r12-mysql-20261211-1418/gate-race.txt)退出 0；本次并发运行未观察到 drain 抢先，关门后拒绝新登记由上述 MySQL 门禁用例覆盖，不把未观察到的竞争顺序写成竞态实测。
- **Azure 只读发现**：[拓扑证据](../evidence/aca-cloud-deployment/test-r12-mysql-20261211-1418/azure-readonly.txt)中 `rg-sandbox-sea` 有 API、worker、web 三个运行中独立 App，均各有一个容器；未发现独立 keepalive App。三个 App 当前最小/最大副本均为 1，web 目前并非缩零配置。API 和 worker 当前镜像 digest 相同；各活动 revision 显示 Healthy。MySQL 8.4 服务器状态 Ready。仅发现 `job-mysql-bootstrap` 和 `job-sandbox-first-migration` 两个 Manual Job；后者并行度/完成数为 1、重试 0、超时 600 秒，但这些属性不证明其符合增量发布 Job 的镜像、账号和协议契约。web App 当前标签未列出 `release-checkpoint`。未读取应用密钥、数据库内容或 schema，未运行任何 Azure Job，未写入云资源。旧环境排空能力、其他写入者、schema 版本及构件兼容性仍未知。
- **剩余阶段与分流**：后端相关门禁通过不等于全量 AC、Web、业务接受或发布通过。需获准启动仅本机的独立 Web/API 测试服务，验证实际就绪后运行专项和必跑回归；真实环境缺独立 keepalive 及 v2 基线，转 `SDLCRole_Architect`/`SDLCRole_Dev` 制定并评审遗留切换方案，不能靠首个 Release 建立自己的前置条件。Azure 身份/OIDC、Secrets、GitHub 合入和部署均未执行。

## r14 一次性接管独立验证（2026-12-17 20:07 +08:00）

- 角色 `SDLCRole_Test`；任务 `aca-cloud-deployment`；本节修订 `test-r14.1`，**独立后端门禁失败，不进入应用就绪、Web 专项或回归，不配置发布信任**。工作目录及分支沿用本报告开头；[候选指纹](../evidence/aca-cloud-deployment/test-r14-20261217-2007/candidate.txt)记录 HEAD 和实际文件内容，Dev 清单 7/7 一致。未改产品、现有测试或工作流。
- 输入：[确认的需求 r17](../requirements/req-aca-cloud-deployment.md)、[批准的 r14 设计](../design/design-aca-cloud-deployment.md)、[Dev 交付记录](../development/dev-aca-cloud-deployment.md)，以及已用 MCP 核对的 [#1 设计批准](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805007441)和 [Dev 交付评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805379864)。用户于 20:07 请求立即独立验证；沿用 #1 跟踪和补发阶段评论授权，不执行 Azure 写入、正式发布、Environments/OIDC 变更或数据库操作。
- 验证范围：AC-07a/08a/09/10a/10b/11a/03a/13 的当前后端及工作流增量，AC-12 仅查日常发布回归影响。先审查实际差异、重跑本地测试、开展合成故障回放及只读核对 GitHub 接口；后端门禁未通过前不进入应用就绪、Web 专项或回归。

| 阶段 | 方法与证据 | 结果 |
| --- | --- | --- |
| 发布、迁移本地回归 | 从仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`。Windows Python 3.12.10，进程清除外部数据库、云和 GitHub 变量，使用合成数据/SQLite；[独立日志](../evidence/aca-cloud-deployment/test-r14-20261217-2007/pytest.txt)。本次未改业务应用，专项回归选择发布/迁移套件而非无关业务文件。 | 退出 0，182 通过、5 跳过（未提供本轮授权的专用空 MySQL 库），57 条既有 Alembic 弃用警告；不覆盖下列缺陷。 |
| 工作流与语法 | [静态日志](../evidence/aca-cloud-deployment/test-r14-20261217-2007/workflow-static.txt)：用机器已有 Azure CLI Python 内的 PyYAML 解析，不执行 Azure CLI，核对候选无 Environment/`id-token` 权限、两级依赖和权限、上传产物输出绑定、模板 13 项映射，校验内联脚本及受影响 Python 文件语法。`git diff --check` 退出 0。 | 退出 0；当前正式 caller 仍固定旧 SHA、不含工作区 Secret，符合第一步不切换的要求。不是 actionlint、真实 runner 或审批测试。 |
| GitHub 只读契约 | [接口对照](../evidence/aca-cloud-deployment/test-r14-20261217-2007/github-contract.txt)、[Release 与 artifact 元数据](../evidence/aca-cloud-deployment/test-r14-20261217-2007/github-release-artifact.txt)。同一 `gh` 身份只执行 GET，输出精简元数据；未下载构件或复用历史通过结论。 | 原 Release 为不可变正式版本，原 artifact 元数据为唯一未过期且提供 digest；尝试列表端点返回 404，当前运行和精确 attempt 均读到。 |
| 独立故障回放 | `.venv\Scripts\python.exe docs\evidence\aca-cloud-deployment\test-r14-20261217-2007\replay.py`，[脚本](../evidence/aca-cloud-deployment/test-r14-20261217-2007/replay.py)、[结果](../evidence/aca-cloud-deployment/test-r14-20261217-2007/replay.txt)。调用真实 `recovery_complete`、恢复 tag 状态转换和 `assert_job_idle`，在内存替换外部依赖，最远触达模拟封门，不运行 Azure、DDL 或服务。 | 退出 1，6 个符合、2 个失败。原 tag 始终不变；回执未知/不符、App 重启和未知运行中的额外 Job 阻断；两种额外终态 Job 未阻断。 |

### 阻塞缺陷与交接

1. **QA-R14-01（阻塞，退 `SDLCRole_Dev`；AC-07a/10a/13）**：[原运行证据校验](../../scripts/azure/aca_bootstrap.py#L408)请求 `GET /actions/runs/49961704500/attempts?per_page=100`，实际 404；同凭据查 `GET /actions/runs/49961704500` 和 `.../attempts/1` 均成功，确认 `run_attempt=1`、完成且失败、release 事件及固定工作流。实际代码把 404 转为 `http_404`，第一审批后的准备无法产生恢复 artifact；[现有用例](../../tests/test_aca_release.py#L343)为不存在的接口构造了成功响应。预期仍拒绝原 run 重跑、状态或引用变化；建议用当前运行的 `run_attempt` 和编号尝试读回交叉验证，对真实 API 合同重写测试，不忽略 404。
2. **QA-R14-02（阻塞，退 `SDLCRole_Dev`；AC-03a/11a/13）**：[新鲜 preflight 后的封门入口](../../scripts/azure/aca_bootstrap.py#L696)只查 [Job 是否空闲](../../scripts/azure/aca_release.py#L412)，接受所有终态。模拟在历史验证结束后、新预检成功返回前多出一条非本轮 `Succeeded` 或 `Failed` 执行，实际均写入模拟 `fence` 并请求模拟 `bootstrap`；预期在任何封门/数据库写请求前阻断，失败终态也不能证明没有副作用。建议绑定新 preflight 的精确执行 ID，并在封门前复核完整分页清单中只有经核验的原、新两条执行；保留现有全部旁路写入隔离要求，勿把读回当成原子锁。该缺陷是合成回放，不代表现场出现额外 Job 或已经改库。
3. **执行窗口独立阻塞**：固定审批窗口最长 `4547s`（75 分 47 秒），完整恢复阶段要求 `5100s`（85 分钟）；[回放](../evidence/aca-cloud-deployment/test-r14-20261217-2007/replay.txt)按整个窗口最早时刻验证也明确拒绝，甚至不开始读检查点。新窗口需经用户/环境负责人确认，给准备 50 分钟、恢复 85 分钟和审批/排队留余量；更新固定窗口和候选后必须独立复测，不靠改 Release 说明延长。

- **未执行**：真实 Environment/OIDC、新工作区 ACL、ACR digest/平台、Azure Job 历史执行模板现场复核、专用 MySQL、Web 和实际部署均未验证，AC-10b/12 的真实四 App 与日常发布行为不得标为通过。未提交、推送、切换 caller、创建 Release、修改云端配置或检查点、启动 Job/App、触碰数据库。业务接受与环境批准不由本报告代替。
- **下一动作**：用 `/agent SDLCRole_Dev` 交上述两项缺陷，与环境负责人并行安排新窗口；修复后在同一任务分支复验 GitHub 合同、额外执行阻断与后端门禁，再开展获准的适用后续验证。
- **Issue 同步**：MCP 未发现评论写入工具；按已有授权用 `gh` 追加并通过 MCP 读回 [#1 独立验证失败及缺陷评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805523355)（ID `7805523355`），未新建 Issue 或改状态。

## r14 修复独立复验（2026-12-17 20:18 +08:00）

- 角色 `SDLCRole_Test`；输入为同一确认需求 r17、已批准设计 r14、Dev 20:13 返工记录和当前分支内容；分支/基线不变，修复后 SHA-256 指纹见本节[候选清单](../evidence/aca-cloud-deployment/test-r14-20261217-2018/candidate-final.txt)。只执行本地测试、合成故障回放及实际 GitHub 只读 GET；不修改产品/测试、配置 GitHub/Azure Environment、不启动 Job/App、不访问或写入数据库。
- **QA-R14-01：独立复验通过**。由 Test 自有脚本实际调用 `original_release_evidence()`，仅替换其 HTTP 传输为 `gh api --method GET`，核对原正式/immutable Release、Tag commit、原候选及固定 workflow SHA、原编号 attempt 和当前 run 一致，schema/maintenance 说明符合。真实 API 顺序/结果及边界见[只读 GitHub 证据](../evidence/aca-cloud-deployment/test-r14-20261217-2018/github-contract-rerun.txt)。Azure checkpoint digest 使用合成值，未读取真实 checkpoint 或 artifact 内容；不据此声称云端原清单验证通过。
- **QA-R14-02：独立故障复验通过**。Test-owned [黑盒回放](../evidence/aca-cloud-deployment/test-r14-20261217-2018/replay.py)直接调用真实 `recovery_complete()`、`migration_execution()`、执行历史校验和恢复 checkpoint 写入逻辑；只替换 GitHub/ARM/artifact/ACR/日志响应，没有调用外部服务。12 场景：精确两预检基线可到模拟 bootstrap 请求；多出已成功/失败/运行中执行、历史缺页、执行 ID 替换、preflight 后额外执行、晚到执行、读回模板变化、错误 start ID、未知或错误回执均未启动 bootstrap。原 `bootstrap-checkpoint` 和无关 tag 保持不变。晚到执行发生在预写 `fence` 检查点后，因此留下 `fence` 未确认状态并拒绝 Job start；须人工对账，不得重入。最终 12 项结果见[回放日志](../evidence/aca-cloud-deployment/test-r14-20261217-2018/replay-final.txt)；此前测试夹具自身的构造/断言错误日志保留在同目录其他 `replay-attempt*.txt`，最终脚本修正后整体退出 0。
- **独立后端回归通过（本地范围）**：仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，Python 3.12.10；本轮进程移除数据库、Azure、GitHub 环境变量，使用 SQLite/合成 fixtures。退出 0，**196 passed、5 skipped**；5 个 skip 全是未配置专用空 MySQL 库；57 条既有 Alembic `path_separator` 弃用警告。[Test 独立日志](../evidence/aca-cloud-deployment/test-r14-20261217-2018/pytest.txt)。
- [静态检查证据](../evidence/aca-cloud-deployment/test-r14-20261217-2018/static.txt)：Python 编译及 `git diff --check` 退出 0。前述工作流 YAML/双审批静态解析仍适用于相同且未修改的 workflow；未运行 actionlint/托管 runner。
- **结论边界**：先前的两项实现缺陷在当前本机候选中已独立通过；这不是云端发布准入或完整技术/AC 验收。GitHub artifact 的真实 ZIP 字节、Azure Job 模板/执行历史/日志 ACL、OIDC/环境审批、ACR 镜像、隔离 MySQL、四 App、web/API 及 AC-10b/12 尚未验证；不得启动这些步骤来追窗口。
- **部署继续阻塞**：r14 写死的授权窗口最长 75 分 47 秒，短于恢复阶段 85 分钟；截至本轮复验时，原窗口虽尚未到截止时刻，但剩余时间也不足 85 分钟。不得改 Release 说明或沿用旧窗口；须由人类重新确认足额的新窗口，并按批准流程更新候选窗口、受信 SHA、CI 和独立复验。本轮未变更或启动任何云资源/Job/数据库。
- **Issue 同步**：按既有授权用 `gh` 追加并通过 MCP 读回 [#1 Test 独立复验评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805757091)（ID `7805757091`）；未新建 Issue 或修改正文、状态、标签。

### 2026-12-17 20:21 +08:00：用户延长维护窗口

- 用户在本对话表示“窗口时间已经延长到12点，也请抓紧时间”。结合原窗口和当前时区，暂按**北京时间 2026-12-18 00:00**（`2026-12-17T16:00:00Z`）理解为截止，若用户所指不同须纠正；这是维护时段决定，不是两次 Environment 审批或人类业务接受。
- 当前[受信脚本](../../scripts/azure/aca_bootstrap.py)仍固定截止 `2026-12-17T13:00:00Z`。既有本地 196 项通过仅适用于原内容，不能代替固定窗口修改后的独立复验。请 `SDLCRole_Dev` 在同一任务分支更新受信候选的固定授权窗口和相关记录，完成开发验证后交 Test 复测；不得仅改 Release 说明或弱化 50/85 分钟预算。
- 截至本记录，真实 OIDC/日志 ACL、Job、ACR、隔离 MySQL、Web 和实际部署仍未验证；受保护 PR、main CI、实际新受信 SHA、两次当次审批、现场对账及新鲜预检等仍须按 r14 逐项满足。未配置 Environment/OIDC、提交、推送、发布、启动 App/Job、写检查点或数据库；已按授权同步并读回 [#1 窗口记录](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805789367)。

## r14 窗口延长候选独立复验（2026-12-17 20:31 +08:00）

- 角色 `SDLCRole_Test`；任务 `aca-cloud-deployment`；工作目录与分支沿用本报告开头，当前 `HEAD` 为 `ed7360ded48b0a9a1b4a003eff5b16f4eb8e7e24`，本地候选含未提交改动，文件指纹见[候选清单](../evidence/aca-cloud-deployment/test-r14-window-extension-20261217-2028/candidate-sha256.txt)。输入为已确认[需求 r17](../requirements/req-aca-cloud-deployment.md)、已批准[r14 设计](../design/design-aca-cloud-deployment.md)、Dev 20:23 窗口更新记录及已核对的 [#1 窗口决定和 Dev 交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805865265)。未修改产品代码、开发侧测试或工作流。
- 本轮范围限于窗口扩展候选：确认受信代码仍固定原始开始时间 `2026-12-17T11:44:13Z`，上限为 `2026-12-17T16:00:00Z`；50 分钟准备、85 分钟执行预算未被放宽。预算合计 135 分钟，授权窗总长 4 小时 15 分 47 秒，余量 2 小时 47 秒。与窗口直接相关的 AC-03a/AC-13 仅就本地时间及预算门禁验证，不代表整条 AC 或真实迁移安全通过。

| 阶段 | 方法与证据 | 结果 |
| --- | --- | --- |
| 发布及迁移后端门禁 | 仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`；Windows 项目 Python 3.12.10。执行进程移除 `AZURE_*`、`GITHUB_*`、`ACA_*`、`MYSQL_*`、`DATABASE_URL`、`SQLALCHEMY_*` 环境变量；未读取 `.env` 或连接数据库。完整输出见[日志](../evidence/aca-cloud-deployment/test-r14-window-extension-20261217-2028/pytest.txt)。 | 退出码 0，**196 passed、5 skipped**，57 条既有 Alembic `path_separator` 弃用警告。5 项均因未提供授权的专用空 MySQL 数据库而跳过；不视为真实 MySQL 迁移验证。 |
| 恢复流程故障回放 | 使用本机现存 Test 自有脚本 `.venv\Scripts\python.exe docs\evidence\aca-cloud-deployment\test-r14-20261217-2018\replay.py`，实际调用当前 `aca_bootstrap.py` 的恢复逻辑，以合成 GitHub/ARM/Job/回执替身执行；结果见[日志](../evidence/aca-cloud-deployment/test-r14-window-extension-20261217-2028/replay.txt)。 | 退出码 0，12/12 场景符合预期。精确基线仅到达**模拟** bootstrap 请求；多出成功/失败/运行中执行、历史缺页、执行 ID 或模板变化、晚到执行及未知/错误回执均阻断后续启动。没有调用 Azure、真实 Job、数据库或检查点。 |
| 窗口、预算与静态检查 | 直接读取运行时常量并断言精确 UTC 起止、预算常量及总时长；对受影响 Python 文件执行 `compile()`；核对 README、设计、Dev 记录的 UTC 截止并运行 `git diff --check`。见[静态日志](../evidence/aca-cloud-deployment/test-r14-window-extension-20261217-2028/static.txt)。 | 退出码 0。精确截止可被候选时间范围包含；既有 50/85 分钟预算不变。窗口边界的正/负例还由上述 196 项测试覆盖。 |
| 工作流与外部环境 | 本次窗口变更未改工作流；沿用 20:18 报告中对同一受信工作流双 Environment/权限结构的静态审查。本轮未运行托管 runner/actionlint，未检查真实 Environment 审批、OIDC、日志 ACL、ACR、GitHub artifact ZIP 或 Azure 资源。 | 仅能说明本轮时间改动未触及工作流；不构成真实审批或云端发布验证。 |

- **本轮结论：通过（仅窗口扩展候选的本地独立验证）**。窗口边界和 50/85 分钟预算符合 r14；本机发布/迁移门禁及 12 项合成恢复回放通过。指纹和执行证据集中见[本轮证据目录](../evidence/aca-cloud-deployment/test-r14-window-extension-20261217-2028/)。
- **整体升级仍阻塞，不能据本轮批准发布或迁移**：当前候选仍未经过受保护 PR 合并、合并后 main CI 及获得新受信 SHA；Environment/工作区/OIDC 配置与两次具名审批尚未核验，原始 artifact/ACR digest 和现场写入者隔离也未独立复核。专用 MySQL、真实迁移、四 App、Web/API 就绪及部署后验收未运行；AC-07a/08a/09/10a/10b/11a/12/13 的完整真实验收未完成。**没有启动 Azure、Actions 发布、Job/App、数据库或检查点操作**；没有提交或推送。
- 本轮按既有授权继续跟踪 #1；先保存本地报告，再通过 `gh` 补充并用 MCP 读回核验 [独立验证阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7806017042)（ID `7806017042`）。未创建 Issue、修改正文/状态/标签或请求业务接受。下一步：保留窗口更新后的受信候选，按获准的受保护 PR/main CI、工作区/OIDC、当次审批和现场预检门禁推进；迁移仍只能在全部门禁重新核验通过后执行。
