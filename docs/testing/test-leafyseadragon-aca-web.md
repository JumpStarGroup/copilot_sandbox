# LeafySeaDragon ACA web-only 补丁：独立技术验证

- 任务：`leafyseadragon-aca-web`；报告 r1，2026-12-04；独立 Test：**失败，不技术放行**。
- 最新复核 r3（2026-12-04 14:27 +08:00）：**仅 NGINX-only 补丁专项技术放行；完整 Web 回归仍失败，不签署 ACA 整体发布门禁。** r1/r2 原结果及当时结论保留，见文末适用性复核。
- 目录：`C:\source\copilot_sandbox`；沿用 `feat/aca-cloud-deployment`。本轮告警未关联 GitHub Issue，用户明确未授权跟踪，未读取或同步 Issue。
- 授权：本轮用户指定 `rg-sandbox-sea/ca-sandbox-web`（`southeastasia`，订阅 `66891254-8e6d-4508-8f5d-ff450c6f7194`）与本机候选，授权隔离、合成数据的独立技术验证。不得修产品、云写入、提交、业务接受或发布批准。
- 输入：[工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[README](../../README.md)、[项目计划](../plan.md)、[原设计](../design.md)、[ACA 需求](../requirements/req-aca-cloud-deployment.md)、[ACA 设计](../design/design-aca-cloud-deployment.md)、[Azure 计划](../../.azure/plan.md)、[Dev 交付](../development/dev-aca-cloud-deployment.md#leafyseadragon-告警只读核查与阻塞2026-12-04)（第 348 行起）。
- 本轮证据：[20261204-independent-1137](../evidence/leafyseadragon-aca-web/20261204-independent-1137/)；版本、命令和执行结果在证据中集中记录。

## 开始核对与门禁选择

- Dev 最近记录是本机候选准备完成，未将该候选推送到 ACR 或更新 Azure；之前的 122 项由 Dev 运行，不算本轮独立结果。用户要求部署与技术签核、业务接受、指定环境发布审批是不同事实；`.azure/plan.md` 为 `Approved`、非 `Validated`。
- 当前相对 `HEAD` 的唯一产品差异为 `frontend/Dockerfile.aca`：Nginx 官方 base 改为固定 1.30.8 index digest。应用、代理模板、API、worker、迁移、基础设施及依赖未改。开发侧测试只将 TLS 上游 HTTP/1.0 负例由删除指令改为显式配置：新版默认 HTTP/1.1，原预期 `426` 及其他失败断言均保留。工作树另有原有文档改动，保留。
- 后端门禁选择全部 `tests/test_*.py`：完整覆盖 Dev 的 ACA 脚本边界/Bicep/TLS/DNS，以及 API、鉴权、服务、资源与 worker 的既有核心兼容性；不执行 `tests/integration` 的真实数据库/网站联测，不复用真实库。门禁完成前不启动 Web。
- 适用标准：本次候选标识、运行时版本、HTTP/8080 就绪、SPA/静态资源、内部 HTTPS 代理与现有浏览器行为；映射至原 AC-01/02/04/10/12 的可本机验证部分。未批准的 Tag 增量、首次部署/迁移、真实 PAT/Sandbox、告警扫描闭环不由本轮本机验证代替。

## 后端门禁：通过（本轮适用范围）

- 在仓库根执行本轮 `run-gate.py`；实际 `python -m pytest -q -rs -p no:cacheprovider --tb=short --basetemp <本轮临时目录> --junitxml <本轮证据>/backend-gate.xml <12 个顶层测试模块>`，详见 `backend-gate-start.json`。Windows / Python 3.12.10 / pytest 8.2.2；临时 SQLite、合成 Azure/OAuth/CLI、已有本机 Bicep 编译器（独立 CLI 配置），NGINX 为 Docker Desktop 中锁定的 Linux/amd64 基础制品。没有加载业务、实库或集成环境变量。
- **443 项：434 通过，9 跳过，0 失败，退出 0，269.51 秒。** 其中 `test_aca_first_deployment.py` 122/122，与 Dev 数量一致；6 条真实隔离 TLS/DNS（200、3 种 502、HTTP/1.0 的 426、官方入口 resolver）、22 条 web-only 修复模拟守卫全通过。其余适用核心包括 API 95、Service 28、资源工作流 15、Worker 59，全部实跑通过。
- 跳过 8 条 POSIX shell（Windows 不适用），1 条需要独立空白 MySQL 库；未运行 `tests/integration`。这些都不计入通过范围。Docker 测试具名、`--network none`、无发布端口；结束后没有新增 TLS 容器遗留，临时目录已移除。证据 `backend-gate.{log,xml}`、`backend-gate-result.json`、`local-images.json`。
- Web Test 资产适配：`tests/e2e/conftest.py` 将原先锁死 5189 的 origin 改为本轮 Docker 分配的显式 `http://127.0.0.1:<端口>`；浏览器仍拒绝所有其他 origin，API mock 与业务断言不变。没有修改开发侧测试或产品。既有回归范围为 `tests/e2e` 全部三个测试模块（核心旅程、管理员/错误、历史 PAT 进度边界），不因历史 D-01 已知失败而删除或跳过。

## 本机应用就绪与 Web

- 就绪第 1 轮（`run-web.py`，退出 1）： 54317 上 `/healthz` 实际返回 200、3 字节，官方入口完成启动；Test 探针额外假定 `Content-Type: text/plain`，实际继承 NGINX 缺省 `application/octet-stream`，仓库健康检查契约不要求 MIME。未进入专项或回归；保留证据根目录 `web-{result,probes}.json`、`web-commands.jsonl` 及容器日志。修正仅限本轮探针，继续要求精确 `200`、`ok\n` 和安全响应头；静态页面、资产与 API 仍按类型验证。该轮两容器、专属网络和临时证书目录均已清理。复测前重新比较输入指纹，仅允许上述 E2E 隔离 fixture 变化；新证据写入 `web-02/`。
- 第 2 轮在仓库根执行 `python docs/evidence/leafyseadragon-aca-web/20261204-independent-1137/run-web.py web-02`。仅启动本轮具名候选与合成 HTTPS 上游；Docker 专属 bridge、关闭 IP masquerade、随机分配 `127.0.0.1:62906 -> 8080`，上游未发布端口。以指定 ID 启动，`--pull never`，只读挂载合成 CA 覆盖容器测试的信任文件；未修改或提交镜像，不使用真实证书、配置或账户。
- **就绪通过**：实际首页、`/healthz`、经 HTTPS 代理的 `/api/health` 均 200，合成健康 JSON 精确匹配；Linux/amd64 镜像 ID 与交付一致，基础层前缀与 pinned base 一致。运行进程为 `nginx/1.30.8`、已装 `nginx-1.30.8-r1`。启动后 `nginx -T` 退出 0，容器模板 SHA-256 匹配源码；实际 `listen 8080`，`resolver 127.0.0.11`，上游 HTTP/1.1、SNI、证书与主机名校验开启，证书深度 3；未见开启 HTTP/2/3 的指令。见 `web-02/web-readiness.json` 和 `local-images.json`。
- **Web 专项通过**：检验同一候选首页/SPA 回退一致、实际 JS/CSS 200 与 MIME、安全响应头、HTTPS 上游的 Host/协议/请求头检查、合成 503 → 健康 200、401/403/404 和 `no-store`、合成 callback 400 且 access log 不含查询标记。Headless Chromium 148.0.7778.96 实际加载打包 JS/CSS，渲染匿名入口、登录链接和中英切换，只 GET 自有 origin，不点击 GitHub 登录，无浏览器异常；权限 HTTP 检查为合成应答转发，真实鉴权规则由后端测试覆盖。见 `web-02/special-browser.json`、双语截图、trace 和 HTTP 探针证据。
- 专项完成后才开始 Web 回归：`python -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp <本轮临时目录> --junitxml <本轮证据>/web-02/web-regression.xml tests/e2e`。同一候选静态文件和同一 loopback origin，业务 API 由 Playwright mock；并非真实 OAuth/PAT/数据库或云端业务。具体命令及开始时间见 `web-02/web-regression-start.json`。
- **首轮完整 Web 回归失败**：65 项，62 通过、3 失败、0 跳过，退出 1，285.95 秒。管理员及错误/语言专项的既有回归 51/51，核心 `test_portal.py` 11/13，历史反馈边界 0/1。日志/JUnit、65 个 trace 及对应 DOM/截图已保存；65 个浏览器日志无围栏逃逸、未模拟 API 或页面异常。三项失败分别为 D-01、T-01 和 D-02（后两项见下）；真实失败在本机登记，不等待全绿。
- **T-01，Test 资产**：`test_simulated_device_activation_displays_only_trusted_one_time_code` 在“host 已初始化”严格定位遇到两个匹配，trace 已有 `authorized/completed` 且合成码已清空。两处分别位于同一弹窗的 `.activation-progress` 和完成后的下一步说明；最终将完成提示限定至后者（`.activation-panel > .ant-alert`），保留原可见性、身份及码清除断言。`web-02/T01-locator-summary.json`、原 DOM 和 trace 保留。
- `web-03/` 复测：隔离就绪及专项通过；Web 回归收集退出 2（3 个模块收集报错，0 例执行，1.09 秒）。本轮 Test 误以为 Device 受理 fixture 缺 `operation_id`，实际已存在，新增的重复关键字导致 `SyntaxError`。已删除这一重复项，fixture 恢复原样；初轮 D-02 trace 已证实 202 实际带有效 `operation_id`。本轮保留失败日志/JUnit；仅修 Test 定位，复核产品与后端未变后在 `web-04/` 复测全量。
- **最终复测 `web-04/`：就绪与专项通过，必跑回归失败。** 8 个 E2E Python 文件语法预检通过；同一候选重新隔离启动在 `127.0.0.1:50698`。按上述命令在仓库根执行全量 `tests/e2e`，退出 **1**，65 项中 **63 通过、2 失败、0 跳过**，321.10 秒。管理员回归 51/51，核心 `test_portal.py` 12/13，历史反馈边界 0/1。T-01 修正后实际通过；D-01、D-02 再次复现。65 份浏览器 trace 已保存，浏览器日志未记录其他 origin、未 mock API 或页面异常。证据 `web-04/web-regression.{log,xml}`、`web-04/web-result.json`、`final-execution-check.json`。

## AC 覆盖与外部限制

| 标准 | 本轮证据与未验证范围 |
| --- | --- |
| AC-01 / AC-02 | 本机实际 8080/SPA、容器 DNS 及 HTTPS 代理专项、负例及代理配置通过；没有核验 ACA 公网 TLS、平台层 HTTP/2、实际 VNet DNS、内部 API 网络边界或云 Cookie。 |
| AC-04 | 后端 API/权限通过；匿名落地页、中英、错误/恢复专项使用合成上游；Web 核心旅程结果另列。本轮不访问真实用户数据，不完成真实登录或业务接受。 |
| AC-10 / AC-12 | 已复核本机候选身份和运行版本；本机 image ID 不是 ACR manifest digest，不能据此认定已部署。保留现有本机 Compose/库和共享服务，技术验证与人类业务接受及环境发布批准分开。 |
| AC-03/05/06/07/08/09/11、r7 提案 | 不执行真实 SQL/迁移、PAT/Sandbox/worker、副作用操作、发布或 Actions；已有相关模拟守卫不代表真实环境通过。 |

本轮只验证已交付的本机制品。Dev 的最后版本记录仍是未推送/未更新目标；本轮无 ACR digest、目标新 revision、流量或真实入口就绪证据，不宣称云端已/未发生后续变化。没有访问云端、真实登录、内部告警/Bridge 或 GitHub；不验证告警扫描匹配层、平台修复状态和 48 小时 `ResourceCount = 0`。

## 缺陷包：D-01（既有产品缺陷在候选上复现）

- 严重度 **S2 / Major**，负责 `SDLCRole_Dev`。对应 [Sandbox 操作反馈 AC-05](../requirements/req-sandbox-operation-feedback.md)；参见[历史独立报告](test-sandbox-operation-feedback.md)。此轮在实际候选静态包复现；产品 diff 仅 Nginx base，未发现该缺陷由补丁新增的证据。
- 复现：本轮候选页面，合成 PAT/会话 → “我的 Sandbox” → 提交激活得到 `202`，状态 `activate/pat_credential_check` → 关闭激活弹窗 → 转到“我的申请”再返回 → 查看进度。全程无真实凭据/云调用。
- 预期：能够重新打开只读进度查看；保持禁止重复提交，关闭不取消后台任务。实际：行仍显示“正在检查 PAT 凭据状态”，但“查看激活进度”按钮为 `disabled`。trace 证明 GET 200 返回 `can_activate=true`，仅一次激活 POST 202、零 cancel，指向 UI 将只读查看与写入锁绑定，并非后台未受理或权限不足。
- 版本与证据：同一候选 ID 见 `web-02/web-readiness.json`；用例 `tests/e2e/test_feedback_boundaries.py::test_pat_submission_clear_close_navigate_reopen_tracks_without_replay`，`web-02/D01-trace-summary.json` 引用原始 trace 与校验值，同一用例目录保留 `final-dom.html`、`final.png` 和 `browser.json`。静态线索 `frontend/src/main.jsx` 的 `resourceOperationBlocked` 与资源列查看按钮的 `disabled` 条件。
- 不绕过断言、不修产品。Dev 交接：分离只读入口与写入锁并保留权限及禁止重提/禁止误取消的规则；新候选和最新 Dev 记录到位后，重新独立执行后端门禁、Web 专项及全量适用回归。

## 缺陷包：D-02（模拟 Device Flow 取消）

- 严重度 **S2 / Major（模拟 Device Flow 范围）**，负责 `SDLCRole_Dev`。已关闭的真实 Device Flow 不因此被启用；未发现由 nginx 替换引入的证据。
- 同一候选、全合成会话，以 Device 模式激活、等一次性测试码显示 → 点击“取消激活” → 确认将保留已有 Sandbox。预期：发出一次有权限的取消请求、清除用户码并按返回状态显示取消进度/终态。实际：UI 确认后没有 `/activation/cancel` POST，GET 仍是 `device_poll/awaiting_user`，`can_cancel=true` 且合成码仍在 DOM。
- 证据：`web-02/D02-trace-summary.json` 及 `test_cancel_device_authorization_warns_about_retained_sandbox` 用例 trace/DOM。初次实际受理响应已含稳定合成 `operation_id`；产品未发送取消请求，所以未进入合成取消应答分支。静态线索是 `changeActivation("/cancel")` 与 `submitResourceOperation` 共用激活提交锁，`loadActivation` 在活动期间加锁，处理确认时可能在发请求前直接返回。将此区别于 D-01 的只读查看问题，交 Dev 核对显式取消与禁止重复激活的边界。

## 结论、资源清理与交接

- **不技术放行指定候选。** 本地镜像身份、平台/包版本、后端适用门禁、应用就绪与 Web 专项独立通过；必跑回归因 D-01 和 D-02 两项产品行为失败。最终 trace 复核：D-01 进度入口仍禁用、激活仅一个 POST；D-02 确认后仍然没有取消 POST，合成用户码仍显示。未在旧镜像平行运行 D-02，不将该故障归因于 Nginx 升级。不得用局部通过覆盖依然失败的门禁。
- 四轮 Web 容器和专属网络均按本轮创建 ID 清理，TLS/SQLite/证书临时目录均已移除，Windows TCP 监听表确认四个随机端口均释放。本机候选及 pinned base 保留，没有清理共享服务、镜像或数据。见 `backend-gate-result.json`、各轮 `web-result.json`、`final-tcp-listeners.json`。
- 开始与收尾比对 86 个受保护输入：HEAD、分支未变；唯一内容变化是 Test 拥有的 `tests/e2e/conftest.py` 和 `tests/e2e/test_portal.py`（隔离 origin 与精确定位）。产品、后端测试、Dev 文档和发布配置指纹不变；`git diff --check` 退出 0。见 `input-{initial,final}.json`、`final-input-check.json`。未提交或推送。
- **交 Dev**：用 `/agent SDLCRole_Dev` 并提供本报告和 D-01/D-02 原测试、两轮 trace 与 `final-execution-check.json`。处理后更新 Dev 记录、交付新候选，由 Test 重新独立复核；未自动切换角色。没有交 PM 作业务接受，没有发布审批或发布建议。`.azure/plan.md` 仍 `Approved`、非 `Validated`，云端实际制品及告警闭环未验证。
- Issue：本轮未授权，不读取、不创建、不评论或同步；没有远程 QA sign-off。未访问或写入云端，没有接触业务数据或真实秘密。本机报告和证据留于上述目录。

## 2026-12-04 14:08 +08:00 有界复核（r2，追加）

### 发布门禁与人类决定

- 本次用户明确接受 D-01/D-02 **不纳入此次 NGINX-only 补丁**，并批准向前述目标发布；仅授权 Test 做本地对照及技术判断，不授权本轮执行发布。按用户原意和 [Dev「镜像已推送 ACR，ACA 未切换」补记](../development/dev-aca-cloud-deployment.md#镜像已推送-acraca-未切换2026-12-04)记录范围决定和发布授权，不补造逐项业务验收或技术签核。用户与 Dev 记录同一 ACR OCI digest `sha256:27c60f05fe2f2e0f29d8cecaf9a829d9fe762d8782d7ad2936346c55d1095bda`，尚未部署。Test 仅在本机按 ACR digest 引用核对 Docker 的 `RepoDigests`、平台和已测镜像标识；未远程查询 ACR/ACA。
- 已先核对 [工作流 §1.2、§5–6](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)（失败不越级；独立技术、人类接受和环境批准分别留证）、[Test 发布证据核验](../../.github/agents/SDLCRole_Test.agent.md#发布证据核验)（缺少有效证据或存在阻塞缺陷时不得建议发布）、[ACA AC-10/12](../requirements/req-aca-cloud-deployment.md#5-已批准的验收基线r3)（失败不得记成功、分开留证）、[Azure 计划的 LeafySeaDragon 条款及 §7](../../.azure/plan.md#7-validation-proof)（计划仍 `Approved`、非 `Validated`）。README 的既有 TLS 修复入口只用于特定首发故障，不是例行更新或豁免入口。未发现禁止所有已知缺陷随任何发行的笼统条款，也未发现本补丁可豁免**适用的失败回归/阻塞缺陷**的条款。未批准的 r7 Tag 提案不当作本次已生效门禁。
- 配置与恢复范围：本事项只替换 Web 镜像，API/worker、schema、Secrets 和基础设施不在变更内，不运行首发或迁移。Dev 清单要求发布后以实际 digest/revision、健康及流量验真；异常应由获准人员使用已验证的修补制品恢复，不把 1.27 实验基线当回滚候选。本轮不核验线上实况、恢复、告警扫描或 48 小时结果，不改变计划状态。

### 对照执行及证据

- [本轮独立证据](../evidence/leafyseadragon-aca-web/20261204-legacy-1408/)；同分支/HEAD 比较上一轮的 86 份输入，只有 Dev 交付与 Azure 计划记录变化；产品、后端和 E2E 两个原始断言及 fixture 的内容指纹均相同，本轮运行中输入无变化。复用已完成的 `1.30.8-r1` 后端及 `web-04` 证据；本轮仅做两个聚焦失败的对照，不重新声称执行后端/全量回归。
- 旧基线：本机 `nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10` 与 [Dev r17](../development/dev-aca-cloud-deployment.md#首发后的-nginx-上游-tls-链验证失败dev-r172026-12-01) 记录的旧测试基础 digest 一致。独立运行确认 `linux/amd64`、`nginx/1.27.5`、APK `nginx-1.27.5-r1`，与 Dev 记录的旧部署包修订一致。本机没有历史 ACA 全镜像，不访问 ACR 获取；这是可信的**旧基础版本＋同一候选静态产物**对照，不是对历史部署整镜像的复跑。
- 不构建新前端：从本机按 ACR digest 定位的候选的**未启动容器**复制完整静态树和代理模板，只读挂载到旧 Nginx。4 个静态文件逐一 SHA-256 匹配，模板匹配上轮候选。旧 Nginx `nginx -t` 退出 0；实际 `/healthz`、HTML、打包 JS/CSS 均 200，响应类型、长度及 SHA-256 全部与 `1.30.8` 的 `web-04` 一致。见 `relay-02/inputs.json`、`legacy-runtime.json`、`http-parity.json`。
- 第一次执行 `python .../run-legacy.py`：Docker 的 `--internal` 网络未提供宿主映射（`docker port` 退出 1），就绪阶段停止、未运行用例；证据根目录 `run-result.json` 保留。第二次执行 `python .../run-legacy.py --static-relay`：仍为本轮 Docker 内部网络、容器无发布端口；宿主在随机 `127.0.0.1:56137` 仅转发白名单静态 GET 到旧容器回环，零 API 转发。Playwright 沿用原同源围栏和合成 API，无业务服务、真实账号、数据或秘密。
- 第二次于 `C:\source\copilot_sandbox` 执行 `python -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp <隔离临时目录> --junitxml <本轮证据>/relay-02/legacy.xml`，选择上文 D-01 和 D-02 的两个原 node ID（完整命令见 `relay-02/test-start.json`）。**0 通过、2 失败、0 跳过，退出 1，37.33 秒**。对照摘要见 `relay-02/comparison.json`，保留原始 JUnit、日志、DOM、截图和 trace；未修改、跳过或弱化断言。

| 用例 | 旧 Nginx 1.27.5-r1，同一静态包 | Nginx 1.30.8-r1（既有 `web-04`） | 实质影响 |
| --- | --- | --- | --- |
| D-01 PAT 激活进度 | `to_be_enabled()` 失败；进度按钮禁用，激活 POST 202 恰好 1 次 | 同一断言和 DOM 行为 | 本地对照不支持由本次 Nginx 升级引入。缺陷对保留的 PAT 路径仍适用，用户无法重新打开进行中状态，不把失败视为已豁免。 |
| D-02 Device Flow 取消 | `to_have_count(0)` 失败；确认后无取消 POST，合成用户码仍显示 | 同一断言和请求行为 | 本地对照不支持由本次升级引入；是模拟 Device Flow 的已知问题，不证明当前可用 PAT 路径的取消存在同一故障。仍保留必跑回归原失败。 |

### 可用性、清理及结论

- **Device Flow 不对真实用户开放（源码/交付配置口径）**：`backend/app.py` 正式运行的 `ACTIVATION_AVAILABLE=False`，非测试模式禁止启用；无可用 Device 授权路径时相应激活返回 `activation_unavailable`。D-02 依赖 mock 开启该能力，未触发真实流程。**PAT 独立且适用**：本机默认 PAT 关闭，但 [ACA 部署模板](../../infra/aca-first-apps.bicep) 和 README 云配置为 `APPROVAL_ONLY=false`、`PAT_ACTIVATION_AVAILABLE=true`；web-only 不改变这些 API 设置。原后端门禁的 Device 拒绝及 PAT 所有者/CSRF 用例通过（此次只核对原 JUnit）。未读取实际 ACA 配置或验证真实 PAT 业务。
- **技术结论仍为不放行（失败）。** 对两项症状，本轮证实换回可信 1.27 底座也会失败，没有观察到 Nginx 变更导致的新增行为；但 D-01 仍是启用路径的 S2 阻塞，必跑回归的原结论仍为 63 通过、2 失败。人类接受暂不修这两项并批准发布，不等于适用技术门禁已经通过；没有可据以放行的规则例外。本轮证据交 `SDLCRole_Dev`，不自动切换角色、不建议部署。
- 两次复核均仅清理本轮具名容器、内部网络及临时目录；第二次回环端口已释放、本机候选保留。历史失败证据不覆盖。未改产品、测试断言或云资源，未登录云端、未运行 GitHub 操作或 Git 提交。

## 2026-12-04 14:27 +08:00 验收适用性复核（r3，追加）

### 人类决定及与旧 AC 的关系

- 来源为本轮用户消息；其中原话：**“PAT显示的问题不是问题，不需要修复，明白吗？所以其根本不是blocker!”** 结合本轮明确指定 D-01/D-02 的上下文，这是对 **D-01 已观察到的 PAT 进度入口行为** 的业务决定：接受该行为，不作为此 NGINX-only 补丁的发布阻塞。它比 r2 的“本次暂不修这两个问题”更明确。用户另确认 Device Flow 尚未开发完成、不可用于正式环境，并批准本次紧急发布；此前紧急发布授权也见 Dev 交付末尾的 14:16 记录。上述是人类决定，不由 Test 签署或推定其他业务验收。
- **D-01：本补丁不阻塞，原断言仍失败。** [原 Sandbox 操作反馈需求 §4 AC-05](../requirements/req-sandbox-operation-feedback.md) 写明“重新进入时能够查看实际状态”；原专题测试据此断言进行中的“查看激活进度”按钮可重新打开。候选和 1.27 对照均见行内处理提示、但该按钮禁用；原 `to_be_enabled()` 失败仍成立。PAT 功能仍适用，不能把整个 PAT 或 AC-05 标为不适用。最新决定足以确定**这个已知行为在本补丁不阻塞**，不等于已通过旧 AC，也不足以改写通用 AC、规定必须/不得开哪个弹窗、确认行内提示是替代契约，或放宽不取消、不重提及权限规则。受影响的需求/测试口径如需长期统一，交 `SDLCRole_PM` 按原需求流程留档，不为此次放行弱化测试。
- **D-02：对本补丁正式可用范围不适用，模拟用例仍失败。** 正式 API 源码固定 `ACTIVATION_AVAILABLE=False`，非测试模式禁止启用；部署模板保留独立 PAT 开关且 `APPROVAL_ONLY=false`。两版对照都在 mock 开启 Device Flow 后确认取消却未发出取消 POST，合成用户码仍显示。该问题保留在将来启用 Device Flow 时处理，不外推为真实 PAT 取消失败，也不声称此用例已跳过或通过。未查询实际云端开关。

### 独立证据及分范围结论

- 本轮为只读证据和适用性复核，**未重跑测试**。在仓库根比对上一轮 86 份输入，变化仅为既有 Dev/Azure 计划记录；分支、HEAD、产品、开发测试和 E2E 哈希与原运行一致。`docker --context desktop-linux image inspect` 退出 0，仅本机确认同一 ACR digest 引用对应原测 `linux/amd64` 制品；`git diff --check` 退出 0。版本、原始 JUnit/日志哈希及开关核验见[本轮复核记录](../evidence/leafyseadragon-aca-web/20261204-applicability-1427/evidence-review.json)，不构成新的 ACR 远程验证。
- **通过／仅补丁专项技术放行**：限同一 `sha256:27c60f05fe2f2e0f29d8cecaf9a829d9fe762d8782d7ad2936346c55d1095bda`、Linux/amd64 的 Web-only NGINX `1.30.8-r1` 候选，沿用已有独立证据：锁定镜像及包版本、容器实际启动和配置、首页和静态包、容器 DNS、上游 HTTP/1.1 与 TLS/SNI 校验、隔离健康及错误/恢复探针；后端门禁 434 通过、9 跳过。旧版同静态包对照表明 D-01/D-02 两个症状不是本次升版新增；基于以上分别判定的验收适用性，两项不再阻断**这个专项**，不是通过紧急授权豁免原断言。
- **失败／完整 Web 回归**：候选原始记录 **63 通过、2 失败、0 跳过，退出 1**；旧版聚焦对照 **0 通过、2 失败、0 跳过，退出 1**。报告 r1/r2、原断言、JUnit、日志和 trace 全部保留。不签署“必跑回归全绿”，不将此前测试或后续 ACA 部署过程的失败记为成功。
- **不签署 ACA 整体发布门禁**：按工作流 §1.2/§6、ACA AC-10/12 和 Azure 计划分别留证。未核验当前实际 ACA revision/digest、流量、真实公网 TLS/内部 API 和数据库就绪、OAuth/PAT/Sandbox 端到端、运维恢复或 LeafySeaDragon 告警复查；不推定已部署，不改 `Approved` / `Validated` 状态。若正式执行流程要求完整回归通过或其他前置，本报告不替代这些条件。
- 已交付本机结论供发布执行负责人及 PM 使用，不代人执行或批准发布。无新增服务、云/GitHub 操作、产品/测试修改或 Git 提交。
