# Sandbox 条件保活开发记录

## v0.8 页面时区（2026-12-10）

- 输入：用户于 20:09（UTC+08:00）确认实施页面优化，仅提供浏览器当前时区（默认）和 UTC，偏好仅存当前浏览器。以 [需求 v2.7](../requirements/req-sandbox-conditional-keepalive.md) AC-04 的管理员查询及[设计 v0.5](../design/design-sandbox-conditional-keepalive.md) 的 UTC 接口为基线；本轮仅前端展示和查询输入转换，不另修需求或设计。
- 工作目录 `C:\source\copilot_sandbox`，沿用 `feat/sandbox-conditional-keepalive` 与 v0.7 的既有未提交内容。已回读 [Issue #5](https://github.com/JumpStarGroup/copilot_sandbox/issues/5) 及最新交接。仅本地实现、隔离验证和原 Issue 阶段评论；不修改 Issue 正文、提交、推送、迁移、部署或操作现有服务。

| 任务 | 依赖 | AC / 预期与验证 |
| --- | --- | --- |
| 1. 页面时区、时间显示及筛选输入 | 用户确认 | AC-04：表格和筛选统一时区；本地记忆；正确解读无偏移的 UTC 响应，切换保留查询时刻，提交仍为 UTC。用跨日和夏令时合成数据验证。 |
| 2. 双语说明、构建和查询兼容核查 | 1 | AC-04：核验中英文控件、刷新记忆、筛选边界和错误反馈；不改接口、数据库或调度。 |

实现完成：`frontend/src/KeepaliveAdmin.jsx` 增加时区选择、浏览器本地偏好、表格和筛选转换；API 的无偏移时间按 UTC 解读，历史查询仍发送 UTC 且切换不重查。筛选保留带偏移的 ISO 文本格式，夏令时重复时刻以偏移区分；非法输入或偏好存储不可用时明确反馈。`frontend/src/i18n.js` 与 `README.md` 补充双语页面文案和使用说明。未修改需求、设计、后端或持久化结构；未增删产品测试或独立 E2E 用例。

开发验证（Windows 项目根目录；[本机证据](../evidence/sandbox-conditional-keepalive/dev-20261210-timezone/)）：

| 检查 | 实际结果与证据 |
| --- | --- |
| `npm --prefix frontend run build -- --outDir <本轮隔离目录>` | 退出 0，Vite 6.4.6；既有大包体积告警，无依赖变更。[构建日志](../evidence/sandbox-conditional-keepalive/dev-20261210-timezone/frontend-build-final.log)。 |
| `.venv\Scripts\python.exe <会话文件夹>\keepalive-timezone-smoke.py` | 退出 0，Edge 158 + Playwright，3 个合成场景：北京时间跨日、浏览器记忆与 UTC 查询不漂移；纽约夏令时重复时刻、非法日期和倒置范围；中文界面与浏览器禁用存储。通过 Playwright 拦截同源请求，未启动服务、接触实际账号或数据库。[浏览器日志](../evidence/sandbox-conditional-keepalive/dev-20261210-timezone/browser-final.log)。仓库无前端单测 runner，此为开发侧隔离浏览器检查。 |
| `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_api.py -k keepalive` | 退出 0，1 passed、106 deselected；回归授权、查询隔离和 UTC 校验。[API 日志](../evidence/sandbox-conditional-keepalive/dev-20261210-timezone/api-regression.log)。 |
| `git diff --check` 与本轮未跟踪文件的行尾检查 | 通过。 |

- 内容标识：[候选清单](../evidence/sandbox-conditional-keepalive/dev-20261210-timezone/candidate-sha256.txt)，SHA-256 `1cf68c5d87d835cec57adc53ac2a13b3cb1729b2da9a1f2e809b4b1cf7c823b6`；包含 HEAD `7bed73fcf5e6f77dfa9ce78ef3e9ea96523cab2f` 上的本轮与继承改动，[工作树状态](../evidence/sandbox-conditional-keepalive/dev-20261210-timezone/worktree-status.txt)。
- Issue：[开发就绪评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7585492132)和[开发验证与交接评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7585563697)均已回读核验；MCP 仅发现读工具，写入沿用同一 Issue 已有的 `gh` 等效路径。未修改 Issue 正文、状态或标签。
- 交 `SDLCRole_Test`：按本轮候选执行独立门禁；专项核验管理员时区选择、重载记忆、跨日及夏令时历史筛选、显示切换不影响结果，再回归页面规则和周期配置。未执行独立 Test 或真实环境验证、部署；不涉及新的数据库迁移。

## v0.7 全局有序域名规则（2026-12-10）

- 当前分支 `feat/sandbox-conditional-keepalive`，基线 `7bed73fcf5e6f77dfa9ce78ef3e9ea96523cab2f` 加继承的未提交存量纳入实现、测试及文档（见 v0.6）。本轮保留这些改动。
- 输入已核对：[需求 v2.7](../requirements/req-sandbox-conditional-keepalive.md)（2026-12-10 15:08，UTC+08:00 确认）、[设计 v0.5](../design/design-sandbox-conditional-keepalive.md)（同日 15:12:54 明确批准，批准前 SHA-256 `3bc1653e322767af48f63bdc39a7e7c6ea293f008ae6ee86d86c824e9dea87be`），已回读 [Issue #5 批准与交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7578335450)。Issue 原正文为历史方案。
- 授权：按用户 15:14:46 指令实施 AC-01、AC-07，并按交接回归 AC-02～06。本地实现、隔离验证及阶段评论，不执行真实迁移、Azure 调用、功能启用、部署或 Git 写入。
- 状态：本地实现及适用开发验证完成，待 `SDLCRole_Test` 独立验证。[Issue #5 开发就绪](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7578379241)与[开发验证和交接评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7578586871)已回读核验；未改 Issue 正文、标签或状态。

| 任务 | 依赖 | AC / 预期与验证 |
| --- | --- | --- |
| 1. 规则模型、增量迁移、规范化校验 | 已批准设计 | AC-01/04/07：默认收紧，保留旧证据与周期；用隔离迁移验证。 |
| 2. 匹配与派发守卫 | 1 | AC-01/02/06/07：仅 `allowed`、优先级、热生效，已有门禁不变；合成响应及隔离 MySQL 并发。 |
| 3. 管理员 API、审计和页面 | 1、2 | AC-03/04/07：权限、校验、冲突、顺序及历史证据；API 回归与前端构建。 |
| 4. 运行说明与开发验证记录 | 1～3 | AC-01～07：定向和影响面验证、明确未验证环境边界；不修改独立 Test 用例。 |

### 实现与测试差异

- `backend/keepalive_rules.py`、`backend/models.py`、`migrations/versions/0009_keepalive_rules.py`：全局规则版本与有序 JSON、精确域名校验、显式迁移种子；扩展域名长度、新派发保存规则版本，保留旧决策与逐实例周期。拒绝会丢弃规则设定的直接降级。
- `backend/keepalive.py`、`backend/azure_sandboxes.py`：仅比较当前目标窗口内的 `allowed`，按规则优先级选证据；空规则跳过，无法核验时不派发，覆盖不足不报无流量。规则锁与最终派发门禁串行化保存，资源/计划事务不跨网络。保活客户端单独设请求和身份连接/读取超时，不改变普通 worker 的默认值。
- `backend/app.py`、`frontend/src/KeepaliveAdmin.jsx`、`frontend/src/i18n.js`、`README.md`：管理员授权、CSRF、版本冲突与审计；启停、排序、添加精确域名、草稿及失败处理；历史展示域名、决策与版本，旧记录明确为版本未知。更新本机升级和回退提示。
- `tests/test_keepalive.py`、`tests/test_api.py`、`tests/test_migrations.py`：更新旧匹配断言以覆盖新规则；新增优先级、热生效、无启用域名、旧版本门禁、守卫故障、隔离 MySQL 共享锁及锁超时、管理员保存/权限/原子审计、增量迁移保留证据测试。既有微信迁移用例固定到所验证的 `0007_wechat_attempts`，保留原升级与降级拒绝断言，避免新版保活降级门禁抢先阻断；无测试删除或关闭。不修改独立 Test 的 E2E 资产。

### 开发验证与交接

Windows 项目根目录 `C:\source\copilot_sandbox`，HEAD 与未提交内容见下，应用测试使用合成记录与假 Azure。隔离 MySQL 使用本机 8.4.13 二进制的新数据目录、loopback 随机端口、独立临时账户和两个专用 `sandbox_test_` schema；未连接当前应用数据库，验证后进程与临时库均已清理。证据保留在 [dev-20261210-rules](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/)：

| 检查 | 实际结果与证据 |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q tests\test_keepalive.py tests\test_api.py tests\test_migrations.py tests\test_azure_sandboxes.py tests\test_service.py tests\test_worker.py tests\test_native_start.py tests\test_resource_workflow.py --tb=short` | 退出 0，365 passed、6 skipped（五个需独立 MySQL 的用例及 Windows 非 POSIX 用例）。[最终回归日志](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/regression-final.log)。初次定向回归发现微信历史降级测试跨到了新门禁，原始 [失败日志](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/targeted-01.log)保留。 |
| 隔离 MySQL：为锁测试库执行 `.venv\Scripts\python.exe -m alembic upgrade head`，再用该 Python 执行 `pytest -q --tb=short`，选择 `test_keepalive.py::test_mysql_global_rules_save_cannot_commit_across_inflight_dispatch` 和 `test_migrations.py::test_keepalive_rules_upgrade_preserves_old_decisions_and_intervals[mysql]` | 退出 0，2 passed（在前一回归中因未注入隔离库配置而跳过）。验证独立共享读可并发、写等待超时不提交、释放后可保存，以及 `0008` 向上迁移保留旧记录。[最终 MySQL 日志](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/mysql-04.log)；较早三次 Windows 进程/过期密码初始化失败证据保留。 |
| `npm --prefix frontend run build` | 退出 0，[构建日志](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/frontend-final.log)，既有大包体积告警。仓库无前端单测 runner，构建不等同于单元或 Web 测试。 |
| `git diff --check`、新增文件行尾空白检查、`.venv\Scripts\python.exe -m alembic heads` | 退出 0，唯一迁移头 `0009_keepalive_rules`；未运行真实环境迁移。 |

- 内容标识：[工作树状态](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/worktree-status.txt)与[代码及测试清单](../evidence/sandbox-conditional-keepalive/dev-20261210-rules/candidate-sha256.txt)（清单 SHA-256：`6d8eb132bfb2934221a3421bbc6a1a0796f6ffb10c11edd5711514395cff5d4e`）。包含未提交与继承内容，不用 HEAD 代替候选。
- 交 `SDLCRole_Test`：按本轮内容重建独立后端门禁，再核验管理员「条件保活」的默认值、新增域名、启停、排序、冲突重读、撤权、跨实例热更新和新旧历史记录；回归运行/停止、恢复、归属、固定命令和 90 天边界。未执行 Web E2E、真实 Azure API/命令、Active/不唤醒验证、容量/费用核验或应用环境部署；设计的数据库/Azure 非原子边界仍存在。

## v0.6 及以前的历史记录

- 任务：`sandbox-conditional-keepalive`；Issue：[#5](https://github.com/JumpStarGroup/copilot_sandbox/issues/5)；分支：`feat/sandbox-conditional-keepalive`；工作目录：`C:\source\copilot_sandbox`。
- v0.5，2026-12-09；状态：原范围已完成开发验证，新增范围已由用户确认，待需求与设计修订；基线 `7bed73fcf5e6f77dfa9ce78ef3e9ea96523cab2f`。继承的未跟踪文件：本任务需求与设计；未见其他产品改动。v0.2–v0.4 实施及证据保留为历史，共用身份配置见 v0.4。
- 输入：[需求 v2.5](../requirements/req-sandbox-conditional-keepalive.md)（用户 17:22 确认 AC-01 至 AC-05）；[设计 v0.3](../design/design-sandbox-conditional-keepalive.md)（用户 17:30 明确批准，原批准内容 SHA-256 `a64076dab4e9f1daddbbf034477b17cc971593c4a5c3f5035b1d68a45b33e1cd`）。Issue 的 [设计批准及交接评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7546599655)已读取；旧 Issue 正文为历史健康页方案，以本机确认需求和批准设计为准。
- 授权：本地实现及隔离验证；不调用真实 Azure、不运行真实 Sandbox 命令、不迁移共享/实际数据库、不部署、不提交或推送。真实权限、Active、不唤醒与容量验证是启用/上线门槛，不用本地模拟结果替代。

## 依赖有序实施清单

| 任务 / 文件 | 前置 | AC / 预期结果 | 验证 |
| --- | --- | --- | --- |
| 1. 数据面读取与严格匹配；`backend/azure_sandboxes.py`、保活模块 | 已批准设计 | AC-01/02；精确四域名、单条 allowed/denied、拒绝坏响应 | 合成响应单测、零误派发 |
| 2. 保活计划/尝试模型、增量迁移、生命周期登记与 stop/delete 门禁；`backend/models.py`、`migrations`、`backend/worker.py`、`backend/service.py` | 1 | AC-01/02/04/05；只登记新目标，事务安全，不回填 | SQLite 隔离单测、迁移静态/升级测试 |
| 3. 独立进程、租约/故障恢复、逐次记录与 90 天维护；`backend/keepalive.py`、配置、启动/部署模板 | 1、2 | AC-01/02/04/05；Running 双核对、固定 date -u、未知不重试、过期清理 | 假 Azure、合成时钟、多 worker 测试 |
| 4. 管理员后端和前端；`backend/app.py`、`frontend/src` | 2、3 | AC-03/04/05；配置 CAS、仅管理员查询、筛选分页、权限及失败提示 | API 权限/边界测试、前端构建及适用单测 |
| 5. 文档与开发验证记录；README/配置模板、本记录及证据 | 1–4 | AC-01～05 全覆盖、默认关闭、风险与未验证项明确 | 定向 pytest、迁移测试、前端构建、静态检查 |

产品/开发测试归 Dev；E2E 专属资产归 Test，不修改。

## 实施与测试差异

- `backend/azure_sandboxes.py`、`backend/keepalive.py`：新增独立进程及只读出站接口；逐实例领取有界租约，校验窗口内四个精确域名任一 `allowed`/`denied` 命中，先后两次校验目标身份、标签和 `Running`，仅一次固定 `date -u`。保守区分无匹配/不完整/失败/未知；命令意图先提交，未确认结果不重试；到期清理与派发门禁分离。
- `backend/models.py`、`migrations/versions/0008_conditional_keepalive.py`：新增计划、逐次记录与索引；不回填旧资源。`backend/worker.py`、`backend/service.py`：仅首次成功初始化登记，停止/删除失效旧代，恢复成功后重排下一轮。
- `backend/app.py`、`frontend/src/KeepaliveAdmin.jsx`、`frontend/src/main.jsx`、`frontend/src/i18n.js`：管理员专用配置 CAS 与筛选分页历史；区分读取失败和空记录；冲突时显示错误并刷新服务器值；无命令输出及原始出站内容。
- `backend/configuration.py`、`scripts/native.py`、`scripts/start.py`、各 Compose 文件、`.env.example`、`infra/aca-first-apps.bicep`、`infra/aca-keepalive.bicep`、`README.md`：默认关闭，独立进程/数据库账号/Azure 身份、无 ingress 的独立 ACA 模板；本地启用时拒绝复用普通 worker 的数据库用户名或 Azure client ID。模板不创建账号、不授予角色、不自动迁移或部署。
- 新增 `tests/test_keepalive.py`；扩展 `tests/test_api.py`、`tests/test_azure_sandboxes.py`、`tests/test_native_start.py`、`tests/test_worker.py`，覆盖匹配边界、Running 双门禁、租约与未知恢复、权限/配置/分页/保留期、身份隔离及生命周期。无删除、跳过或重命名既有用例；保留原测试分类。仓库暂无前端单元测试 runner，构建只验证可构建，不冒充前端单测。

## 开发验证与证据

在项目根目录执行，Windows `.venv\Scripts\python.exe` 使用既有 `requirements.txt` 依赖、临时 SQLite 和假 Azure；未连接真实 Sandbox 或共享数据库。仅本轮证据存于 [`../evidence/sandbox-conditional-keepalive/dev-20261209-final/`](../evidence/sandbox-conditional-keepalive/dev-20261209-final/)（本机忽略目录，不作为提交内容）：

| 命令 / 选择器 | 结果 | 本轮证据 |
| --- | --- | --- |
| `.venv\Scripts\python.exe -m pytest -q tests\test_keepalive.py tests\test_api.py tests\test_worker.py tests\test_azure_sandboxes.py tests\test_native_start.py` | 最终退出 0；294 passed，1 skipped | `pytest.txt` |
| `.venv\Scripts\python.exe -m pytest -q tests\test_migrations.py -k initial_migration` | 退出 0；1 passed，13 deselected；迁移到 head 后模型/结构一致 | `migration.txt` |
| `npm --prefix frontend run build` | 退出 0；有大包体积警告，不是单测 | `frontend-build.txt` |
| `az bicep build --file infra\aca-keepalive.bicep --stdout` 与 `az bicep build --file infra\aca-first-apps.bicep --stdout` | 各退出 0；仅离线编译，未部署 | `bicep-build.txt` |
| `git diff --check`、`.venv\Scripts\python.exe -m compileall -q backend scripts` | 各退出 0 | 命令行核验 |

扩展 ACA 部署静态测试执行 `.venv\Scripts\python.exe -m pytest -q tests\test_aca_first_deployment.py tests\test_aca_mysql_bootstrap.py tests\test_aca_mysql_init_script.py`：退出 1，144 passed、6 skipped、3 failed。失败均是 `backend/cloud_first.py` 将首次部署候选固定为 `0004_pat_credential`，而在**本轮开始前** HEAD 的迁移头已到 `0007_wechat_attempts`；非本次 `0008` 独有回归。该历史候选的升级与断言需要单独评审，未擅自重写固定的首部署版本；普通增量 `head` 迁移已如上验证。开发中新增配置断言曾两轮失败：一轮预期错误文案不匹配，另一轮揭示相同 Azure client ID 未拒绝；已增加独立身份检查并重跑上述最终定向集合通过，旧失败不用于证明成功。

最终未提交内容 SHA-256（关键文件）：`backend/keepalive.py` `819a960ea11f26ed0447937e21c185f148f64ddada62cd9f2aae1d14418f64cd`；`backend/configuration.py` `1733c25b6d45551a23cd16302aa682037896047a89240b10bc6224045d86c83e`；`frontend/src/KeepaliveAdmin.jsx` `4b404f0f760bd398f065df9ae60370ae60601b25291abf7e45860aafbfd1064b`；`migrations/versions/0008_conditional_keepalive.py` `c1944cc9ff6b872a5fd7a7a49c6a9810fbb18a6ea3d3a284f7e6e5630631d903`；`tests/test_keepalive.py` `944c7f6286d74b3a26ad04c7c72f83e03ed9ff7c146d25ac9b1638c68e79bb7c`；`tests/test_native_start.py` `834ef1d6bc24198be951a4fe5f386fe2a60d837209694f6713655f7927152599`。其余受影响代码、配置和测试仍为工作树未提交差异；Test 须对**实际交接版本**重建独立门禁。

## 剩余边界与 Test 交接

本地合成验证覆盖 AC-01～05 的实现分支，不代表真实 `egressDecisions` 结构/截断及延迟、Azure 自定义最小权限、私有网络策略、`date -u` 目标镜像可用、`executeShellCommand` 是否唤醒非运行实例、停止竞态或 ACA `Active` 已验证；SQL 与 Azure 不可原子化，最终状态核对之后仍有迟发窗口。真实环境身份、数据库最小授权/迁移、启用、执行及部署均需独立授权；若只能授予广泛 Data Owner 或发现会自动唤醒，则不得默认启用。

交 `SDLCRole_Test`：对照需求 v2.5/设计 v0.3 独立检查管理员配置/权限/历史及失败与空状态、四域名 × allowed/denied 单条命中、两次 Running 检查、90 天边界、进程故障恢复；检查上述基线迁移失败，不将固定首部署候选的现有失败误判为本功能通过或已解决。Web 专项应覆盖 150/600 保存回显、149/601/非整数阻止、配置冲突刷新、分页筛选及未授权访问；本轮未运行浏览器/E2E。独立 Test 与人类业务接受、实际环境活动证明及发布审批是不同门禁。

已将本地实现/验证/交 Test 摘要同步并回读核验至 [Issue #5 的 Dev 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7547270825)；未更改 Issue 正文、标签或状态。

## v0.3 本机数据库配置简化（2026-12-09）

- **输入与授权**：用户于 19:43（UTC+08:00）在获知保活进程会继承现有应用数据库权限后，明确要求本机复用 `DATABASE_URL`、移除 `KEEPALIVE_DATABASE_URL`。这是对原设计数据库身份隔离的本机例外，不是云端权限放宽；已批准设计原文、ACA 受限账号要求、独立 Azure 身份与默认关闭门禁不变。本轮只修改及验证本地候选，不启用保活、不连接实际数据库或 Azure。
- **实施清单**：① 先移除本机独立数据库 URL 校验及传递，让原生进程和本机 Compose 保活服务直接使用现有 `DATABASE_URL`；② 让标准本机启动在派发关闭时仍运行保活维护进程，保留 AC-05 的 90 天清理，迁移仍显式且不启动保活进程；③ 同步本机配置模板及 README，用定向配置、启动生命周期和保活测试验证共享数据库、Azure 身份隔离、默认不派发和清理。前端、数据库表结构及 ACA 模板不变。
- **实现与验证**：`backend/configuration.py`、`scripts/native.py`、`scripts/start.py`、`compose.local-http.yaml`、`compose.worker.yaml`、`.env.example` 与 README 已按上述清单更新；本机忽略的 `.env` 只移除旧空字段，派发仍关闭。Windows 项目根目录运行 `.venv\Scripts\python.exe -m pytest -q tests\test_native_start.py tests\test_keepalive.py`，退出 0，80 passed（[本轮日志](../evidence/sandbox-conditional-keepalive/dev-20261209-db-reuse/pytest.txt)）。使用合成配置、假 Azure、SQLite 与测试进程，验证开启和关闭时原生启动的数据库传递及进程清理、Azure 身份隔离、Compose 配置约定和保活单轮逻辑；本机 `.env` 只解析、未启动服务。`git diff --check` 退出 0；本机无 Docker CLI，未渲染或启动实际 Compose，也未运行真实 Azure/Active 验证。
- **当前内容标识**（SHA-256）：`backend/configuration.py` `23c1b45afe083ea67dddd41294c84763f65cef9faab5d01ef7ad19a1aa67b3db`；`scripts/native.py` `d05349c74b916f6727bc86b92271469ee907f03b58b56d2b78f116010524cc56`；`tests/test_native_start.py` `63d52121cf693874a349599f96355e68afe54e3f85f44251dcf2af7115074983`。Test 应基于当前差异重建独立门禁，并区分本机共用账号和 ACA 隔离账号，不将本轮本机验证视为生产启用批准。
- 已同步并回读核验 [Issue #5 本机配置简化评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7549925529)；未更改 Issue 正文、标签或状态。

## v0.4 共用数据库和 Azure 身份（2026-12-09）

- 用户 19:56 明确要求本地与云端均使用普通 worker 相同的数据库连接和 Azure 设置，保留两个独立进程；这是对 v0.3 独立身份设计的范围修订。共用身份使保活进程拥有应用账号全部数据库权限及 worker 身份全部 Azure 权限，不能单独撤销；不等于豁免部署环境安全审批。
- 实施清单：① 原生及 Compose 环境传递普通 worker 的数据库和 Azure 设置，去掉单独身份验证；旧配置只作兼容并提示忽略；② ACA worker 同一 Container App 的独立保活容器共用托管身份、数据库 Secret 和目标配置，不再创建独立保活 App；③ 更新模板、文档及定向测试，检查关闭派发时维护清理、真实环境仍不自动启用。本轮不启动、迁移或部署实际环境。
- 实施：`backend/configuration.py`、`scripts/native.py`、`compose.worker.yaml` 复用现有变量；本机 `.env` 中旧 `KEEPALIVE_AZURE_*` 不读取作为身份，启动时提示忽略且兼容保留原字段，不输出或修改凭据。`.env.example` 与 README 删除新身份配置。`infra/aca-first-apps.bicep` 将保活容器并入 worker App，使用同一托管身份及 `app-database-url`；删除未部署的本任务独立保活模板。数据表、真实资源、现有凭据及其他业务不变。
- 验证（Windows、项目根目录、合成配置和假 Azure；日志见 [本轮证据](../evidence/sandbox-conditional-keepalive/dev-20261209-shared-worker/)）：`.venv\Scripts\python.exe -m pytest -q tests\test_native_start.py tests\test_keepalive.py` 退出 0，82 passed；`.venv\Scripts\python.exe -m pytest -q tests\test_api.py tests\test_worker.py tests\test_azure_sandboxes.py` 退出 0，215 passed、1 skipped；`.venv\Scripts\python.exe -m pytest -q tests\test_aca_first_deployment.py -k 'compiled_apps_keep_ingress or compiled_worker_keepalive'` 退出 0，2 passed、121 deselected；Bicep 编译为该定向测试的一部分。初次 ACA 定向测试因断言误以为编译后保留 Bicep 标识 `identities` 而失败；已检查真实 ARM 表达式并改为比较两个容器的身份表达式，重跑通过。`git diff --check` 与 Python compileall 退出 0；本机 `.env` 只解析、验证两进程配置相同，未启动服务或连接数据库/Azure。Docker CLI 不可用，实际 Compose 未运行；未部署或核验真实 ACA/Active。
- 当前 SHA-256：`backend/configuration.py` `9f4f699932331cfd445c43eebc5d6fa5e3aeb416e81a14a5ffa54ee13fb81438`；`infra/aca-first-apps.bicep` `a3e239e93bd8f3948c44da8999e53fdca15ecf57d369bd531a4ebb7d6fb6728b`；`tests/test_native_start.py` `563071c7e74333a8dbd0395d6c7ff1c17ff7e17196bd174e14a3f0c0b4792ae3`；`tests/test_aca_first_deployment.py` `8577a795fa389ffb20a3331ef3a211c0bdd20095de98b099e53c944c4384ff61`。独立 Test 应对当前候选重建门禁；扩展云首部署基线三项失败、实际云验证及环境审批仍未解决。
- 已同步并回读核验 [Issue #5 共用 worker 身份评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7550304267)；未更改 Issue 正文、标签或状态。

## v0.5 范围变更输入核对（2026-12-09）

- 用户 20:12 明确指出执行命令方案不再需要植入网站，要求保活范围从新建 Sandbox 扩大至所有运行中的 Copilot Sandbox。原需求 v2.5、设计 v0.3 的“不回填、仅新建”约束与此冲突，不能继续用旧范围证明需求已完成。
- 用户 20:17（UTC+08:00）确认：“所有”只指**本平台登记的 Copilot Sandbox**，覆盖符合条件的已有和新建实例；同一 Sandbox Group 中由平台外创建的实例不在范围内，不需要添加平台外发现功能。
- 当前实现仍只登记首次 host 初始化完成的目标。交接重点：基于平台资源记录纳入已有实例；设计需明确计划补登与生命周期的衔接、归属核验和幂等，保留已有计划的周期与历史。运行状态双核验、四域名可靠命中及不主动恢复等规则不变。
- 状态：**范围已确认，待 PM 回写需求、Architect 修订并取得自然人批准**。此次确认不等于批准技术设计或授权环境操作；未改产品、查询真实 Azure 或对已有实例执行命令。
- 已同步并回读核验 [Issue #5 范围变更阻塞评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7550619008)和[范围确认评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7550723463)。

## v0.6 存量自动纳入（2026-12-09）

- 输入：[需求 v2.6](../requirements/req-sandbox-conditional-keepalive.md)、[设计 v0.4](../design/design-sandbox-conditional-keepalive.md)，用户 20:29:13 批准（[审批评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7551024904)），20:31 要求实施。沿用 `C:\source\copilot_sandbox`、`feat/sandbox-conditional-keepalive` 与既有工作树，仅开发和隔离验证。
- 实施顺序：① 保活进程按数据库登记关系有界补齐计划并复用运行/派发门禁（AC-01/02/06，合成多页、启停和归属用例）；② 复用资格规则展示管理员纳入状态及保存门禁（依赖①，AC-03/06，API 测试与前端构建）；③ 回归历史与清理（AC-04/05）及启动/lifecycle，更新 README。复用现有表和 worker 配置，不新增迁移或凭据。
- 实现：`backend/keepalive.py` 在启用时按资源主键分页（每页至多 100 条）补计划，轮次结束后间隔 30 秒重新从头扫描；资源行锁和计划主键防重复，并保留原初始化快速路径。出站检查与派发前仍分别核对远端 ID/标签及 Running，允许标签缺失但平台关联完整且远端 ID 相同的存量记录；不查询 Group 列表、不回填历史。`backend/app.py` 用现有管理员接口返回待纳入与归属异常，拒绝其周期保存；`frontend/src/KeepaliveAdmin.jsx` 和 `frontend/src/i18n.js` 增加对应中英文状态和刷新，`README.md` 更新范围与生效说明。
- 测试差异：扩展 `tests/test_keepalive.py`（开关、多页和重启、既有配置、无历史、旧标签与双核验冲突）、`tests/test_api.py`（待纳入、归属不明及写入拒绝），没有删除/跳过/弱化既有用例。
- 环境与证据：Windows 项目根目录 `.venv`、测试 SQLite 与假 Azure；日志见 [dev-20261209-inventory](../evidence/sandbox-conditional-keepalive/dev-20261209-inventory/)。初次影响面回归退出 1（329 通过、1 跳过、1 失败），新增 API 测试错误引用未定义的 engine；修正引用后定向 `tests\test_keepalive.py tests\test_api.py -k keepalive --tb=short` 退出 0（29 通过、105 未选），保留原始失败日志。`npm --prefix frontend run build` 退出 0，既有大包体积告警；项目无前端单测 runner。`git diff --check` 退出 0。
- 内容基线：HEAD `7bed73fcf5e6f77dfa9ce78ef3e9ea96523cab2f` 加本地未提交变更；SHA-256 短标识：`keepalive.py` `20ee44a7c2e2`、`app.py` `41c0d25963a0`、`KeepaliveAdmin.jsx` `039303949dd8`、`i18n.js` `049b83e9f4c2`、`test_keepalive.py` `534b45d6e6f1`、`test_api.py` `099af3bbc02d`。
- 最终回归：`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\test_keepalive.py tests\test_api.py tests\test_worker.py tests\test_service.py tests\test_native_start.py tests\test_azure_sandboxes.py`，退出 0，330 通过、1 跳过（[最终日志](../evidence/sandbox-conditional-keepalive/dev-20261209-inventory/pytest-final.txt)）。
- 本地开发验证完成，待 `SDLCRole_Test` 独立重建后端门禁，再核验管理员「条件保活」的存量配置、待纳入/异常、刷新、权限、配置冲突和历史；测试须包含平台外排除、运行/停止/恢复和无重复历史。未运行 Web E2E、真实 MySQL 并发、Azure 停止竞态/Active、目标规模或费用验证；这些不是开发侧通过证据，未开启功能或操作共享资源。
- 已同步并回读核验 [Issue #5 开发验证和 Test 交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/5#issuecomment-7551177332)。
