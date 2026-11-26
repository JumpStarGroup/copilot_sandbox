# Sandbox 刷新与激活等待反馈：开发记录

> 最新状态（2026-11-26）：AC-07 至 AC-13 产品实现及开发侧验证已完成，见第 7 节；供用户手工测试的本机候选部署已完成并核验，见第 8.3 节。第 1 至 5 节保留原 AC-01 至 AC-06 历史。Issue 已获授权但仍未登记/同步，独立 Test、业务接受及正式发布未完成。

## 1. 输入、范围与状态

- 任务：`sandbox-operation-feedback`
- 日期：2026-11-25
- 工作目录：`C:\source\copilot_sandbox`
- 工作分支：`chore/agent-workflow-governance`
- 基线：`385e913ba70bf16663c749b076d9646e11277317` 加本地未提交内容；工作区已有 Agent 模板、流程规范、参考文件和任务文档，均为继承改动，保留不回退。
- 需求：[req-sandbox-operation-feedback.md](../requirements/req-sandbox-operation-feedback.md) v0.4；AC-01 至 AC-06 于 2026-11-25 获用户确认。
- 设计：[design-sandbox-operation-feedback.md](../design/design-sandbox-operation-feedback.md) v0.1；用户于 2026-11-25 明确批准，并授权进入开发，记录见设计第 11 节。
- 当前状态：实现及开发验证完成，待交 SDLCRole_Test；独立 Web 验证、业务接受及发布未完成。
- Issue：未关联；用户仅授权查重，创建、关联登记、正文更新和阶段评论写入均未获准。无远程同步证据，不使用 `gh` 绕过。
- 工作范围：申请人“我的 Sandbox”与激活弹窗的刷新／激活反馈及三类状态说明。管理员页面、服务端状态规则、API、数据库、凭据处理、激活开关、停止／恢复／删除均不扩展。

## 2. 输入核对与开发就绪

- 已读取当前本机 Dev 角色、工作流、协作入口、README、已确认需求和已批准设计。
- 设计范围内无需独立数据库/API/worker/配置/迁移变化；这些资产不适用本轮实现。
- 设计批准及用户开发授权真实来源均为本次对话记录；未把角色切换或 Agent 建议当作批准。
- 尚无产品实现或测试执行证据；以下实施清单是工作项，不是已完成结果。
- 前端无单元测试 runner。Web E2E 专项及 fixture 归 Test，本轮 Dev 不修改 `tests/e2e`、不启动共享／真实云服务。

## 3. 依赖有序实施清单

| 任务／文件 | 前置依赖 | 预期结果 | 关联 AC | 验证方法 |
| --- | --- | --- | --- | --- |
| 建立资源级提交锁、操作反馈／观察状态及安全的状态判定；`frontend/src/main.jsx` | 已确认需求与批准设计 | 双击与迟到响应受控；`202` 不视为完成；未知结果只读核对、不重提；PAT `pat_credential_in_flight` 不被误判完成 | AC-01、03、04、05、06 | 构建；代码路径核对；既有后端相关测试 |
| 为申请人资源列表增加状态轴说明、行内刷新／激活反馈、未知／最近已知提示；`frontend/src/main.jsx`、`frontend/src/i18n.js`、`frontend/src/style.css` | 资源级状态和判定 | 仅申请人“我的 Sandbox”增强；三轴状态可辨，不显示虚构百分比／时间；管理员页面保持原行为 | AC-01、02、04、06 | 构建；变更位置及国际化 key 核对 |
| 为激活弹窗增加持续阶段、本人操作提示、暂时不可用反馈；关闭／重开不取消或重提，敏感用户码不进入持久状态；相同前端文件 | 状态判定与列表资源快照 | 真实阶段可辨；host 初始化不冒充客户端连接；错误、对账和用户操作终态停止正常 spinner | AC-03、04、05、06 | 构建；敏感字段处理与请求流核对；既有后端验证 |
| 完成开发验证并更新本记录 | 上述实现完成 | 保存实际文件变化、测试差异、命令、环境、退出码、结果数及未测项；不声称独立 QA 或接受 | AC-01 至 AC-06 | `npm --prefix frontend run build`；相关 pytest 选择器 |

### 不适用说明

- API、后端 service、worker、模型、迁移、Compose／Nginx 配置及依赖清单：批准设计明确不变，使用现有响应和逻辑。
- 开发侧前端单元测试：仓库无现有 runner，本次不新增工具；E2E 专项由 Test 负责。
- 独立 Playwright/Web 回归、真实 Azure／Copilot 客户端、发布和部署：不是 Dev 本阶段职责／授权。

## 4. 实施与验证记录

### 文件变更

- `frontend/src/main.jsx`：为申请人资源行和激活弹窗接入资源级提交／观察反馈；按服务端阶段呈现进度，保留未知结果和读取失败提示及显式重新读取入口；请求结果未知时不重提，资源操作期间阻止重复／冲突操作；刷新与激活请求使用 30 秒客户端等待截止，资源 GET 使用 `no-store` 并在视图离开时中止；激活提交发出后立即清除本地 PAT 输入；状态说明和新提示仅作用于申请人资源视图，管理员原有操作路径保持不变。
- `frontend/src/i18n.js`：新增状态轴、提交／读取失败／未知结果及可观察激活阶段的中英文文案。
- `frontend/src/style.css`：新增资源状态说明、行内错误和激活进度区域的局部样式。
- 未修改 API、后端、数据库、依赖清单及 `tests/e2e`；未进行真实 Azure／Copilot 操作。

### 测试差异

- 新增／修改／删除／跳过／重命名：无。
- 选择理由：仓库没有前端单元测试 runner；`tests/e2e` 属于 Test 角色。本轮未引入依赖或改动 E2E 资产。

### 实际命令与结果

- 工作目录：`C:\source\copilot_sandbox`；环境：Windows PowerShell。
- `npm --prefix frontend run build`：退出码 0；Vite 6.4.6 构建成功，3016 modules transformed。构建输出包含单个 JS chunk 超过 500 kB 的提示及 EnvHttpProxyAgent experimental 警告；未影响构建完成。
- `python -m pytest tests/test_api.py tests/test_resource_workflow.py tests/test_worker.py -k "activation or refresh" -q`：退出码 0；17 passed、86 deselected，用于覆盖相关 API、资源工作流及 worker 激活／刷新路径。
- `git diff --check`：退出码 0，无空白错误。交接时产品代码内容标识（`git hash-object`）：`frontend/src/main.jsx` `0883cd712154e6c496aa7482b5d0a105c4ca11fd`；`frontend/src/i18n.js` `ca12405f18139a5cc6d03b245c46603df913dd9d`；`frontend/src/style.css` `5f3b7859a8bc6d456902f89ebd6321808d612e10`。
- 未运行：Playwright/E2E、浏览器可访问性和视觉检查、全量 pytest、真实云或 Copilot 客户端验证；这些不是本轮 Dev 验证证据。

### 2026-11-26 开发复测：Web 环境阻塞

- 用户在本次对话要求“已经修改完成了？那我们测试下”；本轮执行开发复测，未声称已选择独立 Test runtime profile。
- 分支及三个产品文件的内容标识与上述交付记录一致；没有修改产品或 Test 所有的 E2E 资产。
- 后端命令：`python -m pytest -q -p no:cacheprovider tests\test_api.py tests\test_resource_workflow.py tests\test_worker.py -k "activation or refresh"`；退出码 0，17 passed、86 deselected，8.78 秒。
- 拟执行 Web 选择器：`tests\e2e\test_portal.py -k "activation or device or refresh" --maxfail=1 --tb=short`；使用合成 API，不连接真实 Azure、worker 或业务数据库。
- 首次使用 `webapp-testing` 的 `with_server.py` 启动 loopback 5187 临时前端，60 秒内就绪检测失败，退出码 1；日志：[web-targeted.log](../evidence/sandbox-operation-feedback/20261126-dev-retest/web-targeted.log)。
- 改用 PowerShell 工具启动本轮专属 Vite 服务，Vite 6.4.6 报告 `http://127.0.0.1:5187/` ready。随后 `Invoke-WebRequest` 在 10 秒后超时；不将启动提示视为 HTTP 就绪。
- 直接 loopback HTTP 核验明确返回 `PermissionError: [WinError 10013]`，套接字访问被 sandbox 策略拒绝。停止对该端点的其他工具或命令尝试；需用户调整 sandbox 对 `127.0.0.1:5187` 的本机连接权限后才能继续。
- 实际 Web 执行数量为 0：pytest 尚未启动，不算测试通过，也没有可归因于产品的浏览器失败证据。没有继续 Web 回归。
- 已通过 `stop_powershell` 停止本轮临时前端进程树；未停止或修改任何共享服务。
- 当前结论：后端开发复测通过；Web 验证环境阻塞，功能验收未完成。解除限制后先核验实际 HTTP 和页面就绪，再运行上述 Web 选择器；独立 Test 与业务接受仍须另行进行。

### 风险与未验证项

- 设计要求的真实页面可读性、键盘与屏幕阅读器交互，需要 Test 独立 Web 专项及人工视觉检查。
- 网络竞态、访问撤销和 mock 的外部系统行为不代表 Azure／GitHub 真实集成。
- Issue 未关联且无阶段写入授权；本地结果与远程跟踪缺口分开报告。
- 当前构建仍提示 JS chunk 超过 500 kB；本任务未扩大范围处理代码拆分。

## 5. 交付门槛

- 所有实施路径及开发验证完成；本记录已保存真实变更与验证结果。
- 不更新 Issue、不提交／推送、不创建 PR、不运行真实云操作。
- 如确需超出设计改变 API、状态机、数据或用户体验边界，先返回 Architect／PM，未确认前阻塞相应路径。
- Dev 完成后手动交 `SDLCRole_Test` 独立执行后端门禁、应用核验、变更 Web 专项与必跑 Web 回归；交接不代表 QA 通过、业务接受或发布批准。

### 开发交付

- 当前实现及上述开发侧验证交付 `SDLCRole_Test` 独立核验。
- 专项 Web 场景：申请人刷新时提交中／后台等待／失败及未知结果；三类状态说明与最近已知状态；激活阶段、PAT 清理、暂时读失败后重新读取；关闭／重开和导航不重复提交；管理员页面原操作回归。
- 未关联 Issue；本地阶段记录完成不代表 GitHub 阶段评论已同步。

## 6. 2026-11-26 AC-07 至 AC-13 开发输入与实施清单

- 本轮输入：需求 v1.1 第 10/11/12 节；设计 v0.2 第 13 节。批准及开发、登记授权引用设计 13.10：用户 2026-11-26 11:35 回复“配准，请进入开发阶段，并允许建立issue”。不重批、不编辑需求/设计/角色模板。
- 目录及实际分支仍为 `C:\source\copilot_sandbox` / `chore/agent-workflow-governance`。原第 1 至 5 节为历史；本轮状态为开发就绪、开始实施，不代表验证已通过。
- 继承改动：模板删除/新模板、规范及任务文档、README 与前端三个文件全部保留。开始读取时 README/main/i18n/style 的 git blob 标识依次为 `a6a0d6be61a17b69b2c1d23c0aa5df4563b90315`、`749e98e3c7892d4504575098d8b8da3b4a38bdc3`、`3656c6484a461dac3d7bd9b9fd766fb232a8699d`、`5f3b7859a8bc6d456902f89ebd6321808d612e10`；包含既有 PAT 链接及 AC-01 至 AC-06 反馈。
- Issue 未关联：沿用 PM 本轮成功查重与工具缺口，不重复登记目标。本轮定向工具发现仍仅返回读取/搜索，无 `issue_write` / `add_issue_comment` schema；无可读取的 Issue 编号，未调用写入、未用 gh 绕过。待同步就绪摘要：输入已批准，按以下依赖实施 AC-07 至 AC-13；跟踪未完成与本地实现分开报告。

| 任务/文件 | 前置依赖 | 预期结果 | AC | 验证 |
| --- | --- | --- | --- | --- |
| 有效授权时刻复用、查询状态投影与创建提示；backend/service.py | 已批准设计 13.3/13.5 | SQL/Python 使用同一时刻，未知桶不伪装正常，不写业务字段 | 10/11/12/13 | service 授权边界及投影测试 |
| 管理员白名单、全量 WHERE/COUNT/ORDER/PAGE、候选 API；backend/app.py | 上述投影 | 数组/旧默认兼容；总数/no-store；精确 ID；关联预加载无 N+1 | 08–13 | API 跨三页45条、非法参数、鉴权、只读测试 |
| 三菜单、独立条件、候选/排序/分页/详情定位；frontend/src/main.jsx | API 契约 | pending 队列，历史申请管理，已创建及删除历史；首载/错误/乱序/撤权明确；不改写权限 | 07–13 | 现有 build、代码路径核对；Web 交独立 Test |
| 中英成对局部控件说明及必要样式；frontend/src/i18n.js、style.css | UI 行为 | 沿用工业绿黑与 Ant Design；保留 PAT/Device/关闭门禁提示 | 07/08/10/12 | build、文案配对检查 |
| 就地测试及 README 管理入口增补；tests/test_api.py、test_service.py、README.md | 实现完成 | 45申请+45有ID资源，集合/有序列表，状态投影与兼容证据 | 07–13 | 最小 pytest + build；按耦合风险扩大既有后端门禁 |
| 本轮运行与内容清单留证；本记录及新 run-id | 验证完成或真实阻塞 | 真实命令/退出码/数量、失败/未测及手动交接 | 全部 | docs/evidence/sandbox-operation-feedback 新目录，不覆盖旧记录 |

不适用：模型/迁移/worker/配置/依赖无需变更；前端无单元 runner，不引入工具。`tests/e2e` 完全由 Test 拥有且本轮不修改；不启动额外 Web 或共享服务，不访问业务库/真实 Azure/账号凭据。独立 MySQL 库未获许可，列未测。旧页面截图只证明旧提示现象，不推断部署/缓存原因。

### 6.1 实施节点及初次验证（尚未交付）

- 已实现：同一请求时刻授权投影、固定枚举排序/未知桶、严格管理员参数及全量 COUNT/分页，数组与旧默认兼容；独立候选；前端三个菜单、服务器条件/排序、元信息强校验、关联详情/定位和删除历史提示。保留原反馈及 PAT 链接，不改模型/worker/配置/依赖或 E2E。
- 本轮证据目录：`docs/evidence/sandbox-operation-feedback/20261126-ac07-13-dev-1141/`。`initial-related.md` 保存新增测试前 42 passed / 退出 0 的真实运行。
- 首次新增专项：`targeted-01.log`，退出 1，73 passed、1 failed、42 deselected（8.72s）。失败是 N+1 测试强制要求恰好 3 条 SQL，但实际为 2 条（COUNT + 已预加载分页，鉴权用户被测试 Session identity map 命中）；已改为精确验证一个 COUNT/一个 LIMIT、至多一个鉴权 SELECT、全部为 SELECT，不削弱业务断言/只读目标。后续必须重跑。
- 首次前端构建底层 `npm --prefix frontend run build` 退出 0，3016 modules / 14.71s，chunk >500 kB 警告，见 `build-01.log`。留证脚本随后向 GBK 终端打印 Unicode 勾号失败，外层工具退出 1；构建成功与证据输出失败分开记录。已将留证脚本 stdout/stderr 设 UTF-8，保存旧日志并重跑。
- 待同步实现摘要：上述 AC-07 至 AC-13 本地主要实现已完成、专项断言/证据编码修正后待重跑；Issue 仍无编号/评论工具，未声称同步。

### 6.2 事务复核与修复（旧失败保留）

- 第一轮修正后专项 74 passed / 42 deselected（`targeted-02.log`），相关集 116 passed（`related-01.log`），扩大后端门禁 256 passed / 9 skipped（`backend-gate-01.log`），均退出 0；构建 `build-02.log` 退出 0。随后新增 SQLite 短一致读/并发快照测试、管理员详情未知桶、切菜单归零及严格大小写桶补丁；上述通过不用于证明这些最新变化。
- 最新专项 `targeted-03.log` 退出 1，73 passed / 1 failed / 44 deselected（17.58s）：候选读取后外部 fixture 写入被 SQLite 读锁阻塞。实际原因是测试 app context 延长了 Session 生命周期，新增的显式 BEGIN 只靠 context teardown 结束，不够“短读取事务”。产品修复：管理员查询响应完成（含错误）即 rollback 结束读快照，不提交任何偶然变化；COUNT/分页/序列化仍处于同一快照。这不是切 WAL 或忽略锁错误。测试独立 WAL 仅用于合成并发快照场景，不修改产品配置。
- `build-03.log` 退出 0，3016 modules / 15.01s，保留 >500 kB chunk 提示；前端未再变化。专项选择器已纳入新 `admin_pending` / `admin_count` 用例，接下来对最新内容重跑专项、相关集和门禁。

## 7. 本轮开发完成与手动交接（2026-11-26）

### 7.1 实际文件和功能

| 文件 | 本轮业务变更 / AC |
| --- | --- |
| `backend/service.py` | 既有授权 helper 可传固定请求时刻；复用同一 legacy/authorized/pat_ready 规则生成 SQL 有效交付/连接投影。管理员已知值严格大小写匹配、未知桶、固定业务顺序；非空白 ID SQL 判断与 Python strip 保持一致；只读创建提示区分候选/凭据/创建未知/核实创建/删除历史。AC-10/11/12/13 |
| `backend/app.py` | 两个管理员列表严格白名单/重复单值/空值/正整数/UUID/布尔/成对排序校验，先鉴权再全量过滤、COUNT、全量排序、分页；旧数组/默认 limit50 和默认顺序保留，旧未过滤资源仍可读。新增候选 API 独立字面子串查找与分页，稳定用户 ID 精确筛选；追加总数/no-store/owner ID/资源类型/创建提示与非敏感原值。关联预加载消除 N+1。COUNT/页/序列化共享短读取快照，响应完成（含错误）rollback 结束读事务；不写状态/操作/审计、不访问 Azure。管理员详情未知值也显式投影，不扩大写权限。AC-08–13 |
| `frontend/src/main.jsx` | pending 审批队列、全部历史申请、固定 created_only 的全部 Sandbox；每菜单独立条件，切菜单/筛选/排序归第一页，服务端总数驱动分页与越界重读。独立防抖候选输入/分页，选择主键后精确匹配；类型/三轴状态多选、服务端排序。首载文字+Spin、成功空态/无匹配、首次错误、同条件刷新失败保留最近成功页且禁止分页；meta 缺失/非法及代理/JSON 错误显式失败，无 rows.length fallback。代次/请求序号/取消防乱序，401/403 清空管理员缓存/候选/查询/表单；详情与审批回调绑定 ID。全部申请通过资源详情保留既有重试/对账/删除，精确双向定位清冲突筛选并显示可取消标签，无代申请人激活。保留原等待反馈/PAT 链接，修正过时不可用错误文案。AC-07–13 |
| `frontend/src/i18n.js`、`style.css` | 中英新控件/错误/三轴/类型/删除历史说明成对；已有工业绿黑、Ant Design 和局部反馈样式不重设计。VS Code 只预留查询。AC-07/08/10/11/12 |
| `tests/test_api.py` | 就地新增 58 个参数化行为案例：45 条批准申请+45 条有 ID 资源，另9条历史/无ID/候选/未知/凭据/创建记录（全部申请54条，已创建资源45条）；20页长逐页全量集合及有序列表核验，默认页2/3申请人/失败匹配、排序极值、并列、未知/空白、多选 OR+字段 AND、类型/状态各值、候选三页/精确ID改名/字面通配符、详情/定位、非法参数、鉴权、只读SQL上界、legacy展示一致、21条pending审批末页越界/409和历史保留、并发COUNT/分页快照。AC-08–13 |
| `tests/test_service.py` | 新增18个参数化行为案例，固定 UTC 时刻授权过期边界/主体不符/资源授权分支与 SQL/Python 三轴投影一致；创建提示真实事实及无写副作用。无旧断言删除/重命名/跳过/分类改变。AC-10/11 |
| `README.md` | 仅补三个管理员菜单、兼容元信息说明，并把无ID创建对账入口说明改为全部申请资源详情；保留继承 PAT 链接、工作流/启动命令等无关内容。 |

未改模型、数据库列/迁移、worker、Compose/Nginx/应用开关、package manifests/锁文件、依赖或 Test 所有的 `tests/e2e`。未安装依赖。现有后端鉴权/审批条件更新/审计/CSRF/PAT 门禁与状态机保持不变，VS Code 无申请/创建能力。

### 7.2 最新内容的实际开发验证

所有命令在 `C:\source\copilot_sandbox`、Windows PowerShell 执行；Python 3.12，SQLite tmp_path 合成数据，OAuth/Azure/CLI 使用既有模拟。通过本轮 `run_checks.py` 捕获真实子进程命令/退出码/stdout/stderr；日志不覆盖旧失败。不使用旧 HEAD/旧通过代替本地未提交内容。

| 实际命令 | 最新结果 | 证据（本 run-id 下） |
| --- | --- | --- |
| `python -m pytest -q -p no:cacheprovider tests\test_api.py tests\test_service.py -k "admin_query or admin_applicants or admin_projection or admin_creation or admin_pending or admin_count"` | 退出0，76 passed / 42 deselected，24.98s | `targeted-04.log` |
| `python -m pytest -q -p no:cacheprovider tests\test_api.py tests\test_service.py` | 退出0，118 passed，28.81s | `related-03.log` |
| `python -m pytest -q -rs -p no:cacheprovider tests\test_api.py tests\test_service.py tests\test_resource_workflow.py tests\test_worker.py tests\test_device_flow.py tests\test_host_process.py tests\test_azure_sandboxes.py tests\test_migrations.py` | 退出0，258 passed / 9 skipped，60.34s | `backend-gate-02.log` |
| `npm --prefix frontend run build` | 子进程/外层均退出0，Vite6.4.6 / 3016 modules / 34.50s；输出 `index-W8lFh8_4.js`、`index-DPIWo9c2.css` | `build-04.log` |
| `node --input-type=module -e …`（脚本中 `i18n` 项完整代码） | 退出0，299个中英文叶子键成对 | `i18n-keys-01.log` |
| `git --no-pager diff --check` | 退出0，无空白错误 | `diff-check-01.log`；最终文档补齐后再留 `diff-check-final.log` |

扩大门禁理由：本次修改复用了授权 helper，并影响资源详情/写响应序列化，因此追加既有资源工作流/worker/授权/host/Azure客户端/迁移测试；没有为核心集变绿删减旧断言。候选核心集为 API/service 加资源工作流/worker 授权相关，供 Test 独立复核，不替代 Test 门禁。

9条既有跳过不是通过：7条 `test_host_process.py` 需要 POSIX shell；1条 `test_azure_sandboxes.py` 的远程 Sandbox shell 场景需要 POSIX；1条 `test_migrations.py` 未提供已批准独立 MySQL 迁移测试库。后端门禁未包含 Web/E2E、独立 MySQL 集成或真实外部系统。

真实失败全部保留：专项第一次 SQL数量断言失败、第三次短读取事务锁失败，均已修复并以最新专项/相关/门禁重跑证明；首次构建底层成功但留证脚本 GBK 打印失败也已修复，后续外层退出0。详见6.1/6.2及对应旧日志。当前没有未解决的开发侧测试失败；chunk >500 kB 为现有构建警告，本轮不扩大为拆包优化。

### 7.3 内容与继承改动保护

- 基线 HEAD 仍为 `385e913ba70bf16663c749b076d9646e11277317`，分支未变；存在未提交修改，不声称已合并或发布。
- 集中内容清单/未提交列表由工具保存为本 run-id 的 `final-content-manifest.json`，含产品、测试、开发文档及构建文件的 git blob 标识；`protected-checkpoint.json` 保留本轮中途未拥有资产标识供比对。继承 README/main/i18n/style 起始标识见第6节。
- 全部手工编辑使用局部 apply_patch，没有 stash/回退/覆盖整文件；继承 PAT 输入帮助链接、AC-01–06 反馈、README工作流/启动说明及原样式仍在。需求/设计/角色模板/E2E/模型/worker/配置/迁移/依赖未由本轮编辑；最终保护核对及文档非空结果留在 `handoff-check.log`。
- 未新建/切换分支、未 commit/push/PR/部署/发布；未启动/停止额外 Web 或共享服务，未访问业务库/真实 Azure/GitHub 凭据，未委派子代理。

### 7.4 待同步摘要、风险与手动 Test 输入

- **Issue 仍未关联**：设计13.10与需求v1.1第12节已获登记/阶段评论授权，PM查重成功且无候选；本轮真实工具发现仍无 MCP 创建/评论能力。未尝试创建/评论、无编号/URL，也未 gh/HTTP 绕过。待同步就绪/实现摘要见第6节；待同步最终开发摘要为本节实现/76案例/118相关/258门禁及9跳过/构建与下述风险。工具恢复后由 PM 重新核对最新候选再登记，Dev 后续同步；本地通过不等于远程跟踪完整。
- **未测**：前端无单元 runner，仅 build，不引入工具；Web专属资产未修改、未运行，需 Test 按新 query/total/meta 更新独立 fixture 与专项。没有独立 MySQL 库许可，SQL CASE/外连接/排序/一致读在 MySQL 的真实一致性及查询计划未测；不访问业务库、不自动建库。真实 Azure/GitHub/Copilot 客户端、可访问性/视觉、运行制品/部署均未验证。历史 Web WinError10013 环境阻塞记录不覆盖，也不能视为本轮测试执行。
- **专项 Web**：首载延迟/失败绝无空态，成功空/无匹配；旧后端无meta/非法meta/非数组/代理响应显式错误；刷新失败保留页+非最新提示/错误期间禁分页；查询/页码/候选/会话乱序及撤权清理；pending批准/拒绝/409/未知POST不重提、末页归位；45跨页记录筛选及各列正反排序、独立候选精确ID/OR+AND；全部申请无ID/候选/未知创建详情的重试/对账/删除与精确双向定位；已创建host失败/运行未知/删除历史；vscode空查询不开放申请。交付提示核对PAT/Device四开关组合及中英文，不推断旧截图的部署/缓存原因。
- **既有 Web 回归保留**：申请人刷新/激活等待、PAT一次性输入清理与链接、浏览/关闭/重开、撤回、审批、创建对账（入口迁到全部申请详情，不删除用例）、人工确认、删除确认、语言切换。后端产品/开发测试已变化，Test 必须对最新内容重建独立后端门禁，再核验获准服务版本/就绪后做专项与必跑Web回归。
- **下一动作**：本轮开发完成即停止，不自动调用 Test。由人类手动 `/agent SDLCRole_Test`，提交本开发记录、需求v1.1第10–12节、设计v0.2第13节/13.10批准来源、新证据目录及当前内容清单。接收角色独立核对；交接不代表 QA通过、业务接受、合并或部署完成。

## 8. 2026-11-26 本机受控候选部署（用户手工测试）

- 授权来源：用户 2026-11-26 12:20 明确“请更新部署，以便我先来手工测试”；本轮进一步限定仅更新现有本机 Portal API/Web，允许短暂重启。不属于正式发布、独立 Test 通过或业务接受。
- 目录/分支：`C:\source\copilot_sandbox` / `chore/agent-workflow-governance`，HEAD仍为第7.3节基线，继承工作树不回退。本轮不编辑产品、配置、依赖、测试或 Agent，不改 `.env`。
- 输入：工作流、README、当前 Dev 角色、第7.2/7.3节、需求v1.1、设计v0.2第13/13.10节。产品/测试及受保护文件与上轮 `final-content-manifest.json` 全部一致；仅设计文档追加开发结果状态（当前 blob `f8e9bbe1200bd638fba67d878b055945b4716d5f`），批准技术方案不变。无需因源码变化重跑开发门禁；既有258通过/9跳过等证据仍仅是开发侧结果。
- 环境：本机 Docker Desktop，context `desktop-linux` / `npipe:////./pipe/dockerDesktopLinuxEngine`；Docker client/server 29.9.3，Compose v5.7.1。仅项目 `copilot_sandbox`，显式叠加 `compose.local-http.yaml`、`compose.worker.yaml`、`compose.pat-local.yaml`，不使用默认配置或 `scripts/start.py`。
- 本轮证据：`docs/evidence/sandbox-operation-feedback/20261126-deploy-1223/`，不覆盖历史失败。阶段：准备/待执行，不将镜像构建当作部署完成。
- 有序清单：①只读核对labels/配置期望与运行环境、源码锁和before快照；②保存旧API/Web本地恢复标签；③缓存构建仅api/web；④替换前复核容器/源码/配置和镜像tag无并发变化；⑤仅两服务no-deps更新并等待；⑥无登录/写入的HTTP健康、静态资源和实际制品哈希核验；⑦worker/mysql及全部配置保持不变核对并记录真实结论。
- 禁止边界：不操作其它项目、worker/mysql/卷，不迁移或访问业务库、不合成会话/写API/激活/真实Azure、不提交/推送/PR/新分支；健康接口可使用其既有schema检查，不额外查询业务数据。不安装宿主依赖，不上传秘密或完整inspect/config。
- 初始只读命令退出码：git/文档位置核对0；内容清单对比0；Docker/Compose及构建文件读检查整体1（额外检查的 `frontend/.dockerignore` 不存在，非构建失败；根 `.dockerignore` 已读取且排除 `.env*`）。后续构建保留所有真实退出码及警告。
- Issue仍未登记：沿用PM已记录查重和MCP无写/评论工具缺口，不重复登记、不gh/HTTP绕过、不声称已同步。仅维护本机阶段。
- 首次before核对退出1：留证工具错误要求所有容器都有三配置label，而只读复核证明MySQL原本仅标记 `compose.local-http.yaml`；API/Web/worker为三配置。该步尚未保存恢复tag或进行构建/替换。仅修正本轮证据工具对受保护MySQL的label核对，保留失败证据，不改变MySQL或部署配置。

### 8.1 实际执行与阻塞结论（12:26收尾）

- **结论：未完成/真实阻塞，已停止。** API pip依赖下载连续5次重试后TLS握手失败（`SSLV3_ALERT_HANDSHAKE_FAILURE`，`files.pythonhosted.org`，Flask3.0.3包元信息），API构建层退出1、Compose构建及留证工具整体退出1。不是源码测试失败，也不是本机loopback权限阻塞。没有更改包源、关闭TLS校验、更新pip/依赖或重试绕过。
- 实际构建（12:25:33–12:25:47，UTC+8），工作目录见上：
  `docker --context desktop-linux compose -p copilot_sandbox -f compose.local-http.yaml -f compose.worker.yaml -f compose.pat-local.yaml build api web`
  仅两个目标；API前置COPY缓存命中但pip层未命中；Web的npm ci/build及静态COPY全部缓存命中并完成镜像导出。完整脱敏输出及时间/退出码保存 `build-api-web.log` / `build-api-web-meta.json`。
- Web本地latest镜像现在是 `sha256:e8baee36e4581fedc2d5d8403a9154122f9476d4f6f3526f6c4eb96b3d4edc7c`（本轮构建制品，**未部署**）；API本地镜像仍为下表旧制品。API/Web配套候选未全部构建成功，所以未执行任何 `up`、force-recreate、restart、stop或恢复。
- before成功退出0（`before`）；prebuild无并发差异；构建退出1（`build`）；只读收尾退出0（`blocked-end`）。实际入口均为 `python docs/evidence/sandbox-operation-feedback/20261126-deploy-1223/deployment_check.py <action>`，完整子进程实现保存在同目录工具文件。before/after时间为12:25:23 / 12:26:15；首次工具失败证据保留 `failure-1795667106572836700.json`。

| 服务 | before = after 容器ID | before = after 运行imageID |
| --- | --- | --- |
| api | `bfdee80ae2a35724564985ef7b70b2a05c34a4acd5d189ce02f5281267dc8988` | `sha256:7d98d2b38b8b1ef6a0ae39043986d646e95dbc498c2aa63472c171e1b2d68907` |
| web | `ad86c306e2126a5f26501fa7b428d7b03198aaf4f68f24c6a49825b67ba38ed7` | `sha256:c4736105e29d56b843102ecb91ce931a598fd8589ed2d06e7638994401d303af` |
| worker | `98f3bb94d9563b95d11598adbd40054e216739985946f8496f00f38393263402` | `sha256:40d9bb66b069d97589f85c7f9528dda97699bd1f08da331887ac99d14ceebe5e` |
| mysql | `7b3356e097ab27101e05b1e9d4cbd6a6c6484306d4cc6788e74ccf716f5746f6` | `sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902` |

- `before.json`、`after-build-blocked.json`及`deployment-result.json`：四容器ID/imageID/started_at/完整环境digest/运行spec digest全部相同，源码及配置锁无变化，差异数量0。解析Compose的全配置SHA256前后均为 `2d9943471f68a83863c4afc0e356075a6c1d30d257e0eb121ecc2c091fe45415`；期望api/web环境与运行值一致。`.env`仅进程内读/哈希，未改、未打印；snapshot不保存完整配置或环境值。
- API开关仍为 `PAT_ACTIVATION_AVAILABLE=true`、`APPROVAL_ONLY=false`、`COOKIE_SECURE=false`，本轮没有新开放激活。worker环境digest前后均为 `a90e119d91b24e451b6c7f13ddfa706f3440fa745801a58391d7da5fe6d1d7f0`；mysql为 `75a782736b7e21d79509ef95cd2d510614baeb11ffc38c8cd288457328cefb23`。API、worker、mysql均healthy，Web无独立Docker健康检查但仍running。
- 端口和挂载保持原样：Web仅 `127.0.0.1:8080 -> 8080/tcp`，只读挂载原 `frontend/nginx.local-http.conf`；API/worker无挂载，无新增端口。MySQL原数据卷挂载仅由inspect核对，未操作。所有环境/命令/healthcheck/端口/挂载/重启策略digest保持不变；不访问业务库或执行迁移。
- 当前老服务合法loopback只读检查：`GET http://127.0.0.1:8080/api/health` 与 `GET /` 均HTTP200；未打印响应正文。该结果仅证明**原运行版本**仍可读，不能证明新候选已就绪。没有出现WinError10013，没有采用绕过连接限制的方法。
- 已保存恢复制品：上述旧API/Web imageID分别有本地专属tag `copilot_sandbox-api:rollback-20261126-deploy-1223`、`copilot_sandbox-web:rollback-20261126-deploy-1223`，tag指向旧imageID核验通过（`rollback-images.json`）。本轮无容器替换，因此无须恢复；不删除镜像/缓存，不push标签。
- 警告：API TLS下载重试及失败完整保留；pip新版提示未执行升级。Web本轮完全缓存命中，未重新打印Vite的chunk警告；第7.2节既有>500kB chunk风险仍存在，不宣称消失。

### 8.2 未完成项与用户下一决定

本节保留常规构建失败后的历史判断；同一授权内后续离线增量构建及实际部署结果见第 8.3 节，不再作为当前“未部署”结论。

- 本轮**没有**新部署imageID。替换前再次核对、Compose up等待、新API `/app/backend/app.py`/`service.py`对本机SHA256核验、部署Web index/JS/CSS HTTP200和制品映射、三菜单/旧文案语义检查、匿名管理员查询401均未执行：API构建失败，禁止将局部Web镜像构建或原页面200当作候选部署完成。
- 最新产品/开发测试仍与第7.3节manifest相同；本轮只编辑本记录和新增部署证据，源码对比详见 `candidate-content-check.json`。不重新运行无变化的开发测试，未新增/修改/删除/跳过测试。独立Test/Web/前端单元（无runner）/独立MySQL/真实客户端与业务接受仍待验证，本轮不委派或成功交接。
- 可访问原环境：**http://127.0.0.1:8080**，但手工测试不能据此认为本轮候选已经上线。PAT此前已启用，本轮没有扩大权限；提交PAT激活或其它资源操作可能产生真实Azure费用，请勿把PAT/令牌发到聊天，手工操作前另行核对授权。
- 需要用户决定：先修复Docker构建环境对包下载站点的TLS访问，再授权另一个有界重试；如改用可信包源/构建参数，需要明确批准，本轮不擅自改配置、绕过TLS或更换依赖。重新开始须复核源码、配置及所有容器当前状态，不能直接使用本轮旧快照覆盖并发更新。
- Issue登记/同步仍未完成；仅本机阻塞状态已保存，无远程同步URL。此次授权是候选环境手工验证准备，不是正式发布审批、业务接受或独立Test通过。保存本轮证据后停止，不开启后续自动工作。

### 8.3 同一授权内的离线增量构建与候选部署完成

- **当前结论：本机手工测试候选部署完成。** 访问 `http://127.0.0.1:8080`，已有标签页需重新加载，必要时 `Ctrl+F5`。仅更新 API/Web，未操作 worker、MySQL、数据卷、迁移或真实 Azure；不是独立 Test 通过、业务接受或正式发布。
- 常规下载 TLS 失败后，继续同一用户部署授权的一次替代方案：先验证不可变旧 API 镜像中的 `requirements.txt` 与当前文件 SHA256 完全相同，为 `0e8e710c535d39f47ccd6d504754ae509674c3e0bbbadfb823dbeb0fa3f4f340`；以无网络、只读的本轮临时容器确认 Flask/SQLAlchemy/PyJWT imports 正常，临时容器已自动移除。依赖、两个原 Dockerfile、迁移和 Alembic 定义均无变更。
- 使用已保存的旧 API 不可变镜像 `sha256:7d98d2b38b8b1ef6a0ae39043986d646e95dbc498c2aa63472c171e1b2d68907`，固定本地 tag `copilot_sandbox-api:base-20261126-deploy-offline-retry`，仅 COPY 当前 backend、migrations 和 alembic.ini，构建新制品。未在运行容器中热补丁、未关闭 TLS、未更换包源、未下载或改变依赖。常规全新依赖安装的 TLS 问题仍未解决，不把本次离线构建说成常规构建通过。
- 新增本轮证据目录 `docs/evidence/sandbox-operation-feedback/20261126-deploy-offline-retry/`，包含 `Dockerfile.api`、复用此前安全快照工具的 `deploy_retry.py`、`dependency-provenance.json`、before/after、构建与替换日志、`verification.json`。记录不可变基底、依赖及源码锁、构建文件、新镜像和旧恢复制品；旧失败目录不覆盖。

| 步骤 | 实际命令／结果 |
| --- | --- |
| 相同依赖探测 | 进程内对比本机及旧镜像要求文件；直接容器探测 imports 成功。第一次额外 image template 检查因缺少可选 `Entrypoint` 字段退出 1，不是镜像不存在；改用 JSON 可选字段核对后退出 0 |
| 准备及离线构建 | `python docs\evidence\sandbox-operation-feedback\20261126-deploy-offline-retry\deploy_retry.py prepare`，退出 0；底层 `docker --context desktop-linux build --pull=false -f docs\evidence\sandbox-operation-feedback\20261126-deploy-offline-retry\Dockerfile.api -t copilot_sandbox-api .` 退出 0 |
| 仅替换 API/Web | 沿用三个配置，`up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 120 api web`，底层退出 0，两服务实际替换、API healthy |
| 首次替换后核验 | 外层 `deploy` 退出 1：Web bind source 从 `c:\source\...` 变为 `C:\source\...`，原证据工具逐字 digest 误报配置变化；保留 `after.json`，没有盲目重启或回滚 |
| 最终仅核验 | `python docs\evidence\sandbox-operation-feedback\20261126-deploy-offline-retry\deploy_retry.py verify`，退出 0；未再次替换容器 |

最终核验不仅忽略大小写：确认 Web bind 类型、目标、只读标志均一致，源是同一个 Windows 路径；仅将新快照的源路径拼写恢复为旧拼写，重算**全部**运行 spec digest 与旧值完全一致，证明没有其他配置变化。差异解释保存于 `windows-bind-path-case.json`；环境、端口、挂载、命令、用户、健康检查和重启策略的实际含义未改。

| 实际运行制品 | 镜像 ID |
| --- | --- |
| API | `sha256:2621cbac7d4102df66641e5c32eb9e07a11d66fc6e1a1de4c70c17f031cde03e` |
| Web | `sha256:e8baee36e4581fedc2d5d8403a9154122f9476d4f6f3526f6c4eb96b3d4edc7c` |

- 替换前复核源码／配置锁、原容器和候选 tag，无并发差异；最终运行 imageID 与本地候选匹配，API 内实际 `app.py`／`service.py` SHA256 与本机候选逐字一致。未修改产品或开发测试，不拿旧版本健康当新版本通过。
- `/api/health`、首页、实际 JS/CSS 均 HTTP 200；首页及 JS/CSS 内容哈希与运行 Web 镜像文件相同。JS 为 `/assets/index-W8lFh8_4.js`，CSS 为 `/assets/index-DPIWo9c2.css`；实际 JS 包含三个管理员菜单并不含截图中的过时不可用提示。匿名访问三个管理员查询接口均 401，未合成登录、未调用写 API。
- worker/MySQL 容器 ID、imageID、环境及运行 spec digest、started_at 与 before 一致，均保持健康；Compose 配置及源码锁不变。API 仍为 `PAT_ACTIVATION_AVAILABLE=true`、`APPROVAL_ONLY=false`、`COOKIE_SECURE=false`，本轮没有新开启真实激活。
- 恢复仍可使用第 8.1 节保存的两个本地 rollback tag／旧 imageID，经环境重新核对和恢复授权后，仅回指 API/Web 并按相同 no-deps 方式重建；不得删除数据卷或操作 worker/MySQL。本轮未执行回滚，不删除旧制品或缓存。
- 尚未进行浏览器专项／回归、真实登录、客户端验证或人类业务接受；HTTP、静态包和权限门禁检查不替代这些验证。旧 chunk >500 kB 风险仍在。Issue 写工具缺口仍保留，不伪造同步。
- 用户可先手工核对三个菜单、加载／空态／失败、历史申请及实例边界、跨页筛选／排序和资源详情。PAT 已在原环境启用，点击激活或其他资源写操作可能调用真实 Azure 并产生费用；不得把 PAT／令牌发到聊天。

## 9. 2026-11-26 手工反馈：批准与激活提示文案

- 来源：用户于 12:41 指定申请页面 `div.ant-alert-message` 的确切中文，并要求中英文同步。此为局部文案修正，不改变审批／创建／授权流程、接口或开关，无新增独立设计需求。
- 沿用当前目录、分支和既有工作树；只修改[国际化](../../frontend/src/i18n.js)中 `authorizationAfterApproval` 的两个语言值，页面继续复用该键。
- 中文：`批准不会创建 Sandbox；批准后，申请人在激活时再完成 SandBox 创建和Copilot 授权`
- 英文：Approval does not create a Sandbox; after approval, the applicant completes Sandbox creation and Copilot authorization during activation.
- 最终验证：Node 通过现有 i18next 分别读取两种语言，中文与指定文本逐字匹配、英文与对应文案匹配，退出 0；`npm --prefix frontend run build` 退出 0，3016 modules，12.12 秒，最终 JS 为 `index-CORewEHF.js`；`git diff --check` 退出 0。仍有既有 chunk >500 kB 警告。未新增测试 runner，未运行无关后端测试或浏览器专项。
- 本轮未更新运行部署；第 8.3 节的镜像仍是此前手工测试版本，源码修改不等于浏览器页面已更新。Issue 工具缺口及独立 Test／业务接受状态不变。
