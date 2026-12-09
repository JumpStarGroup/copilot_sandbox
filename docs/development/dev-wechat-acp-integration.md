# 微信Claw集成开发记录

## 输入与授权

- task-key：`wechat-acp-integration`；版本 v1.3，2026-12-09；角色 SDLCRole_Dev。
- 输入：[需求 v1.2](../requirements/req-wechat-acp-integration.md)、[设计 v1.2](../design/design-wechat-acp-integration.md)。用户于 18:03:57（UTC+08:00）批准两文档，本轮明确交接实施。
- 目录：`C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`；分支 `agents/wechat-acp-integration-copilot-sandbox`。继承改动仅上述两份未跟踪文档，不覆盖。
- 本轮补充要求：后台进程独立于页面/远程命令连接；保留 Memory 策略，以内存快照恢复原进程，不实施冷启动重登或保活。真实暂停恢复续聊属于需授权的验证，不能用模拟结果声称已保证。
- Issue 未关联：沿用需求第 6.2 节 MCP 缺写工具、获准 gh 等效但未认证的阻塞；远程跟踪未完成。不读取其他目录凭据。尚未取得可读 Issue，不伪造阶段同步。
- 初始开发轮不执行真实云安装、迁移、微信登录、资源启停、部署、提交或推送；后续本机启动及数据库迁移授权、实际结果见末节。

## 依赖有序实施清单

| 任务/文件 | 前置 | 预期结果/AC | 验证 |
| --- | --- | --- | --- |
| 固定 runtime、Sandbox adapter/bootstrap、QR cipher | 已批准设计 | 后台服务、身份过滤、确认登录、敏感字段隔离；AC-02/07/09 | 合成协议、假登录、路径/归属/超时检查 |
| models、0006 迁移、wechat_service | QR 契约 | 初始化证据、永久名称占用、单槽/幂等/移除；AC-01/03/05/07 | SQLite 事务与迁移；MySQL 需独占授权环境 |
| API、worker 与配置透传 | 数据/远程协议 | owner/CSRF、短租约槽、有限轮询、不自动恢复；AC-04/06/08 | 相关 pytest、原 API/service/worker 回归 |
| 前端微信维护弹窗及中英文 | API 契约 | 本地编码 QR、实际登录状态、错误与移除警示；AC-01/02/04/05 | 现有构建；无前端单测 runner，不以构建替代 Web 验收 |
| README、证据与交接 | 实施与验证 | 准确记录结果及未验证项 | 当前差异、命令退出码、内容标识 |

## 当前状态

**本地实现与开发验证已完成，可交 `SDLCRole_Test`；独立测试及完整实机验收未完成。** 当前候选、Env-3 用户自测及待验证项见末节。
未提交、推送或部署云端。已获准的本机测试库迁移与 Env-3 确认/续聊观察均按实际范围记录，不代替独立测试、业务接受或发布批准。

## 实际变更与 AC

| 文件组 | 实际行为 |
| --- | --- |
| `backend/models.py`、`migrations/versions/0006_wechat_acp.py` | 通用 host 初始化历史；实例永久台账与可移除单槽分表；资源内大小写归一化名称与幂等键唯一、内部 runtime 随机隔离；仅按成功审计回填、不依赖 PAT；台账非空拒绝降级。AC-01/03/07 |
| `backend/wechat_service.py`、`backend/app.py` | owner-only（包括管理员不得代管）、CSRF、能力投影、名单/详情/短期扫码/幂等查询/显式只读核查；移除为纯 DB 事务；错误不回空数组。AC-01/04/05/06/08 |
| `backend/wechat_codes.py` | 独立 Fernet 密钥，密文绑定 resource/instance/operation/generation/期限；成功、过期、移除清 QR；HTTPS 载荷有界白名单，不返回 token。AC-02/04/06/07 |
| `backend/wechat_worker.py`、`backend/worker.py` | 原任务优先；微信有限任务独立持久化，使用资源短步骤槽和实例租约/CAS；远端 get 确认 Running 后才 execute；启动意图先落库，旧租约/未知结果只 inspect 不重发；移除与崩溃交错不复活关联且能释放孤立短槽。AC-03/07/08 |
| `backend/wechat_runtime.py`、`backend/wechat_runtime/` | 固定源码、Node、锁文件哈希；受限非特权构建，固定 setup/inspect/start 协议；root 所有 manifest、受限状态文件、身份检查、安全解包；systemd 后台 adapter，`Restart=no`，不绑页面/远程请求生命周期。扫码回调、本次新 storage 实际 confirmed token 观测、sender 过滤、固定 ACP launcher、有限错误码。AC-02/07；AC-09 仅实现路径，不是实测通过 |
| `frontend/src/WechatBindings.jsx`、`main.jsx`、`i18n.js`、`style.css` | 资源行直接入口；原样 Env 默认值及 100 字符规则；独立轮询/中止与响应隔离、未知提交保留原幂等请求；Ant Design QRCode 本地编码，不作为外链图片；确认登录才标记绑定；二次确认移除、关闭不取消、长名称窄屏换行。AC-01/02/04/05 |
| `backend/configuration.py`、`.env.example`、共享 Compose、README | API/worker 同名开关及独立 Secret，原生环境白名单/脱敏，默认关闭；迁移/已授权 ACA 更新说明，不重跑首发，不更改暂停策略。 |

首轮没有改写已批准需求或设计，也没有实现群聊、多有效绑定、微信撤销、自动停止、冷启动重登或保活。
进程重启后的会话加载不等于 Memory 继续原有进程；当前决定见末节。

### 必须保留的条件及偏差

- 当前认证实现只接受可核验的 PAT systemd host profile（原 HOME、绝对 CLI、root 进程身份、固定版本）。
  Device Flow/legacy 的安全存储 profile 尚未取得可验证环境，明确 `auth_profile_incompatible`，
  不复制凭据或借用共享身份。业务新增资格不因此加 PAT/当前有效授权条件，远端不兼容单独失败。
  此限制必须交 Architect/Test 核对；不能宣称所有已初始化认证路径均已可用。
- QR 域名使用保守显式候选允许清单，异常载荷 fail closed；TV-03 未完成，真实载荷不符须返回设计复核，
  不放宽为任意 URL 或外部图片抓取。
- 安装目录、Linux/systemd、既有 CLI ACP 参数与认证、微信 sender 对应及执行不唤醒均未实机验证。
  固定上游锁文件只发现 esbuild 0.28.0 与 fsevents 2.3.3 两个开发依赖声明安装脚本；
  安装仍全部 `--ignore-scripts`，只显式执行 tsc 构建，不运行未知生命周期脚本。
- Memory 恢复依赖云端真实内存快照恢复原进程，不实施服务自动重新启动；暂停竞态是否会被 execute 唤醒属于硬门槛。
  用户本轮要求“恢复还可继续”尚缺真实证据，不能仅凭后台服务存在声称已满足。

## 开发验证与证据

执行角色均为 SDLCRole_Dev；目录为本 worktree；系统 Windows；Python 为本工作树 `.venv` 中 3.12，
前端使用锁文件恢复的依赖。具体工具版本、HEAD、未提交文件 SHA-256 及 runtime release 见
[内容标识](../evidence/wechat-acp-integration/20261208-dev/content-manifest.json)。

| 实际命令/选择器 | 退出码与结果 | 证据 |
| --- | --- | --- |
| `.venv\Scripts\python.exe -m pytest tests\test_wechat.py tests\test_api.py tests\test_service.py tests\test_worker.py tests\test_migrations.py tests\test_native_start.py -q` | 0；318 passed、3 skipped、12 warnings；三项 MySQL 迁移分支无独占 URL 跳过；Alembic 既有 path_separator 弃用警告 | [最终后端日志](../evidence/wechat-acp-integration/20261208-dev/backend-verified.txt) |
| `node --test tests\wechat_adapter.test.mjs`（也包含于上述 pytest 包装） | 0；5 passed、1 skipped；POSIX 权限/链接观测在 Windows 不运行，不将包装用例通过等同该分支通过 | [Node 日志](../evidence/wechat-acp-integration/20261208-dev/adapter-release-candidate.txt) |
| `npm --prefix frontend run build` | 0；Vite 构建成功；大于 500 kB chunk 警告，不以构建替代单测或 Web 验收 | [最终构建](../evidence/wechat-acp-integration/20261208-dev/frontend-release-candidate.txt) |
| 本轮合成 Playwright 驱动，Microsoft Edge headless，loopback `127.0.0.1:15173`；所有 API mock、第三方请求阻断 | 0；五组流程检查：名称/风险门禁/QR、关窗重开不重复 POST、确认后销毁 QR、移除警示/取消零 DELETE、读取失败不当空列表；100 字符在 1500/390 px 下边界断言通过；无 page errors/第三方请求/未处理 API | [日志](../evidence/wechat-acp-integration/20261208-dev/web-release-candidate.txt)、[检查摘要](../evidence/wechat-acp-integration/20261208-dev/web/browser-checks.json)、[合成驱动](../evidence/wechat-acp-integration/20261208-dev/web/smoke-driver.py)、[桌面截图](../evidence/wechat-acp-integration/20261208-dev/web/01-synthetic-qr.png)、[手机截图](../evidence/wechat-acp-integration/20261208-dev/web/01b-mobile-synthetic-qr.png) |
| `.venv\Scripts\python.exe -m compileall -q backend migrations`；`git diff --check` | 0；语法与补丁格式检查 | 内容标识生成时再次执行并记录 |

新增/修改测试集中覆盖本轮行为：资格与授权失效分离、名称边界、单槽并发/幂等、跨资源隔离、
QR 密钥/上下文/TTL、防秘密投影、owner/管理员/CSRF、数据库失败、后台阶段、停止不 execute、
未知启动不重放、丢租约、在途移除/旧结果/崩溃清槽、迁移历史与保留台账降级保护、
systemd 未找到单元的退出码分支、安全解包及命令载荷不超过 120000 字节。
原有断言未弱化、未删除或重命名测试；未新增前端单测 runner、未修改 Test 专属 E2E 资产。

### 本轮真实失败与修复

- 首次 pytest 收集缺少 cryptography/SQLAlchemy/Alembic（退出 2），首次前端构建缺 vite（退出 1）。
  随后才创建本 worktree `.venv`、恢复既有 requirements 与前端 lockfile 依赖；未改共享 Python 安装。
- 浏览器首次脚本因 Windows cp1252 输出中文失败，随后使用 UTF-8；第二次发现按钮误加在管理员申请分支，
  已移至资源行并重测；后一次仅确认弹窗中文按钮插入空格导致驱动选择器超时，改用实际渲染名称匹配。
  相关失败日志保留为 `web-first-run.txt`、`web-second-run.txt`、`web-third-run.txt`。
- 截图发现 100 字符名称撑出弹窗，补 minmax/换行并对桌面/390 px 测量边界；
  保留 [修复前截图](../evidence/wechat-acp-integration/20261208-dev/web/01-before-wrap-fix.png)，最终驱动通过。
- 静态复核补全 systemctl 首次 not-found 非零退出码的显式处理、已移除在途任务崩溃后的短槽回收、
  未知响应的非字符串枚举拒绝及 ACP 固定错误前缀分类；对应测试已纳入最终 318 项。
- 上述浏览器验证仅启动本轮前端进程，没有 API/worker、云或真实微信请求；两个前端 helper 均已停止。

## 未完成与下一步

1. **整体真实验收阻塞**：TV-01～TV-08、AC-09（包括两个 Sandbox、非 owner 微信拒绝、真实收发）
   和用户本轮 Memory 暂停/恢复续聊要求未执行；没有目标、账号、费用和云操作授权。
2. 无获准独占 MySQL，故本机并发验证为 SQLite 两会话，不能替代 MySQL 并发与迁移门禁；
   Linux POSIX 权限与后台安装需在获准合成/真实 Linux 目标补验。
3. Issue 仍未关联、阶段评论未同步；沿用输入中已确认的认证/写能力阻塞，本轮未重试 gh，
   未读取或更改共享认证。认证恢复后交 PM 核查同一任务，不重复登记。
4. 本地候选可交 `/agent SDLCRole_Test` 独立核对需求/设计 v1.2、本文 v0.2 和内容标识，
   重建后端门禁，再核验网页扫码/失败/跨资源隔离以及既有 PAT、停止/恢复等回归。
   这只是下一角色建议，不代表自动切换、Test 通过或成功交付。
5. 真实开启前须解决认证 profile 及 QR/sender 假设，必要时返回 `/agent SDLCRole_Architect`。
   保持 `WECHAT_BINDING_AVAILABLE=false`；未获准前不执行业务库迁移、云安装、部署或登录微信。

## 本机启动请求（2026-12-08 18:44 UTC+08:00）

- 用户要求启动服务并共同验证；本轮仅检查当前工作树、启动入口及监听端口。
- 当前工作目录没有 `.env`，只有 `.env.example`；没有获准使用的数据库、OAuth、Azure 配置文件路径。
  未从其他目录读取或复制凭据，也未生成虚假业务配置。
- 默认 `127.0.0.1:8080` 和 `127.0.0.1:5000` 已有服务监听；未停止、替换或连接其业务接口。
- 本分支真实 API/worker 尚未启动。待用户指定授权配置路径和独占数据库，
  确认可使用替代端口（建议 `8081`/`5001`）；如数据库仍为旧版本，须确认备份及显式迁移授权。
- 启动请求不扩大为微信门禁开启、云端安装、Sandbox 启停或 Memory 恢复实测授权。
  本轮未修改配置、未迁移数据库、未启动云任务。

### 获准复制配置后的核查（2026-12-08 18:52 UTC+08:00）

- 用户明确授权从 `C:\source\copilot_sandbox-native-local-development\.env` 复制至本工作目录并启动测试。
  已完成复制，未覆盖既有目标文件；`git check-ignore .env` 确认配置被忽略，未输出配置秘密。
- 使用项目 `load_local_settings` 校验通过：原生模式，Web/API 为 `8088`/`5050`，
  微信新增门禁仍关闭。此前监听检查显示这两个端口已有服务，不接管其进程。
- 仅只读连接指定 MySQL：当前版本 `0005_pat_renewal`，没有微信两张表；
  当前账号可见同库另有 4 个连接，不能视为独占库。
- 本分支要求 `0006_wechat_acp`；没有通过绕过 schema 检查、伪造数据或启动旧版本提供成功形状的测试入口。
  未迁移或备份业务库、未启动 API/worker、未执行云操作。
- 下一步需确认独立测试库，或确认现有库的维护范围、停止旧服务及备份/迁移授权。
  可用替代端口建议 `8081`/`5001`；仅改端口不能解决数据库及旧 worker 共用问题。

### 获准升级及本机服务就绪（2026-12-08 19:27～19:31 UTC+08:00）

- 用户确认原有连接属于其测试，并明确允许将当前库升级至微信版本以开始测试。
  沿用此前复制配置、启动测试的授权；未扩大为云端 bridge 安装、微信新增或 Sandbox 启停。
- 进程核验：旧 `8080/5000`、`8088/5050` 两组启动器及 Vite/worker 均属于
  `C:\source\copilot_sandbox-native-local-development`。按已核实 PID 停止两组测试进程，
  未停止 MySQL；备份前同库其他可见连接为 0、没有在途资源任务。
- 使用既有原生 MySQL 的 `mysqldump`，包含事务快照、表、触发器、事件和例程。
  密码仅通过该子进程环境传入，不拼接命令行；备份目录禁用继承，仅当前用户及 SYSTEM 完全访问。
  备份为 `backups/wechat-schema/20261208-1927/before-0006.sql`（Git 忽略），12113 字节；
  校验完整导出标记、各表定义及 SHA-256，**没有执行恢复演练**。
- 显式运行 `.venv\Scripts\python.exe scripts\start.py migrate`，退出 0。
  实际版本已为 `0006_wechat_acp`；微信两表、初始化列存在；2 个资源回填初始化标记。
  原有行数不变：users=1、sandbox_requests=2、sandbox_resources=2、audit_events=15。
- 启动 `.venv\Scripts\python.exe -u scripts\start.py`，独立后台会话 `wechat-native-live`。
  沿用 `http://127.0.0.1:8088`（API `5050`），不更改 OAuth origin 或源配置；
  旧 `8080/5000` 站点未恢复，新版仅从本分支运行。
- API 及 Web 代理 `/api/health` 均 HTTP 200、`status=ok`，运行标识一致；
  网站入口 HTTP 200 且为当前 Vite 应用；启动器已记录 worker 就绪。
  这些仅是启动/健康检查，未执行登录、用户旅程、微信扫码或 Memory 恢复实测。
- 微信新增开关仍为 `false`；沿用配置中的 PAT 激活和更新开关，不改写其他门禁。
  启动后再查无待处理资源任务；没有发起云操作。下一步由用户登录并指定目标 Sandbox，
  取得相应测试范围及开关授权后再进行真实集成验证。
- 本轮真实失败：一次只读预检误用不存在的 `operation_status` 列而退出 1，
  改用实际 `operation_type/provisioning_status` 后核查通过；首次进程停止遇到子进程同时退出而中断，
  再次核验存活 PID 并清理，随后确认仅 MySQL 保持监听。两次失败均未修改数据库。
- 证据：[备份检查](../evidence/wechat-acp-integration/20261208-local-start/backup-check.json)、
  [迁移日志](../evidence/wechat-acp-integration/20261208-local-start/migration.txt)、
  [迁移核验](../evidence/wechat-acp-integration/20261208-local-start/migration-check.json)、
  [启动日志](../evidence/wechat-acp-integration/20261208-local-start/server.log)、
  [健康核验](../evidence/wechat-acp-integration/20261208-local-start/health-check.json)。
  备份及证据仅存本机，不上传；Issue 原有阻塞未解除，本轮未伪造同步。

### 获准开启测试环境全站微信门禁（2026-12-08 19:48 UTC+08:00）

- 用户指定测试目标 `DevOps-zhuang_SandBox_Env-2`；只读核对其为 Copilot、
  已初始化、Running、completed、无在途资源操作，当时微信实例表为空。
- 已明确告知现有开关为全站级而非指定资源开关；用户明确接受测试环境全站开启。
  此操作是试验性开启，不代表前述 Linux、身份对应、Memory 等真实验收门槛已通过。
- 在本 worktree 私人 `.env` 中持久设置 `WECHAT_BINDING_AVAILABLE=true`，
  使用 Fernet 生成独立 `WECHAT_QR_KEY`，未输出密钥，未修改原配置来源或共享身份。
  使用既有 dotenv 配置编辑工具更新，项目配置校验通过。
- 重启本轮拥有的原生 API/Vite/worker；旧 detached 会话停止工具因缺少 PID 无法终止，
  改为核验本 worktree 启动器及其子进程的精确 PID 后停止，未触及 MySQL 或其他服务。
  新后台会话为 `wechat-native-enabled`，仍使用 `http://127.0.0.1:8088` / API `5050`。
- API 和 Web 代理健康均 HTTP 200、运行标识一致、worker 启动就绪，配置开关为 true。
  证据：[开启核验](../evidence/wechat-acp-integration/20261208-local-start/wechat-enabled-check.json)、
  [重启日志](../evidence/wechat-acp-integration/20261208-local-start/server-wechat-enabled.log)。
- 没有代用户创建绑定、提交风险确认、安装云端 bridge 或执行微信登录。
  下一步用户刷新页面，在目标的“维护微信Claw”入口确认风险并新增，再观察二维码及登录确认；
  报错须保留当前操作结果，不盲目重复新增。消息收发及 Memory 恢复仍待实际验证。

### 首次真实目标 CLI 不兼容诊断（2026-12-08 19:50 UTC+08:00 起）

- 用户报告 `copilot_cli_incompatible`。核对当前 bootstrap，兼容检查仅接受
  `GitHub Copilot CLI 1.0.114`，不允许任意更新版本；既有 host 初始化逻辑则接受不低于 1.0.114，
  因此“已完成 host 初始化”不保证满足微信固定运行时版本清单。
- 对用户指定目标先 GET 确认同一 ID 且 Running，然后仅从既有 host 的 HOME/PATH 定位 CLI，
  执行 `--no-auto-update --version`，不复制或输出凭据。
  返回退出码 0、实际版本 **1.0.122**，当前固定版本匹配为 false，已确认真实版本不符而非误判输出格式。
- 第一次诊断在 Azure 身份域名解析失败时终止，未执行远端命令；
  有界重试后成功。证据：[版本诊断](../evidence/wechat-acp-integration/20261208-local-start/cli-version-diagnostic.json)。
- 只读查询时平台实例记录已为 `outcome_unknown/runtime_not_found`，不覆盖用户先前看到的
  `copilot_cli_incompatible` 事实；该状态也不能作为 bridge 已安装、已登录或已停止的证据。
- 没有放宽兼容白名单、升级或降级目标 CLI、重启 host、重放 setup/start、删除失败记录或释放名称。
  下一步需要对 1.0.122 的 ACP 参数及恢复/权限契约做兼容性复核并更新适用设计与运行时清单；
  不应在未验证时以去掉版本检查的方式继续扫码。全站试验开关仍按用户授权保持开启。

### 按用户决定移除精确 CLI 版本门禁（2026-12-08 19:56 UTC+08:00 起）

- 用户明确要求“请拿掉这个设置”，覆盖设计 v1.2 中精确版本门禁这一项决定；
  原设计保留历史，不由 Dev 改写为已经通过兼容性验证。
  此前“微信运行时仅支持 1.0.114”的表述不准确：它是本实现的候选版本限制，
  没有证据证明 wechat-acp 官方不支持 1.0.122。
- `bootstrap.auth_profile` 移除版本探测及精确匹配，仍验证 PAT host、root、绝对 CLI、
  HOME 和匹配的 host argv；继续使用现有 CLI，不升级、降级或改变启动参数。
  安装 manifest 移除虚假的固定 `copilot_cli=1.0.114` 字段；README 同步更正。
- 新增四个回归场景：原生/Node host 均不再触发版本探测；两种 host 的环境身份不符仍拒绝。
  `.venv\Scripts\python.exe -m pytest tests\test_wechat.py -q` 退出 0，58 passed；
  `git diff --check` 退出 0。[测试日志](../evidence/wechat-acp-integration/20261208-local-start/remove-cli-pin-tests.txt)。
- 新 runtime release 为 `wechat-v1-80a0477923e7ac9c`。仅重启本轮后台服务，
  会话 `wechat-native-no-cli-pin`，微信全站开关保持 true；API/代理健康均 HTTP 200、
  运行标识一致、worker 启动就绪。[核验](../evidence/wechat-acp-integration/20261208-local-start/no-cli-pin-check.json)、
  [启动日志](../evidence/wechat-acp-integration/20261208-local-start/server-no-cli-pin.log)。
- 未重放旧失败操作、删除记录、修改名称占用或代用户新增。
  若用户选择移除旧平台记录后另建，须使用未被永久占用的新实例名称；
  移除平台记录不停止远端进程或撤销访问。实际 ACP、扫码、收发和 Memory 恢复仍待验证。

### 第二次真实目标 setup 失败诊断（2026-12-08 19:59 UTC+08:00 起）

- 用户报告实例 `wc023769f83c3a403cae30309630b772da`、名称 `DevOps-zhuang_wechat_Env-2`
  出现 `setup_failed`。只读 DB 核对为 failed、login_status=failed、process_status=not_observed，
  release 为移除 CLI 版本门禁后的版本，无在途资源操作。
- 对指定目标每次先 GET 核对同一 ID 且 Running，再检查固定安装状态及固定公开下载源。
  没有重放 setup/start、另建实例、读取微信 token 或执行登录。
- 远端 Python 3.14.4；setup.json 为 failed/setup_failed，release 尚不存在。
  systemd setup 单元退出码为 0 仅说明控制脚本保存了失败状态，不表示安装成功。
- 远端 Node 归档 HTTP 200、31062912 字节、SHA-256 与固定清单一致。
  固定源码 codeload URL 在 Sandbox 内连续两次 HTTP 404；
  相同 URL 在本机 HTTP 200、487812 字节、SHA-256 与批准清单完全一致。
  GitHub API 也可读取相同提交；不能据远端 404 推断提交不存在或换用未核验上游版本。
- 当前 `setup-run` 将 HTTPError（OSError 子类）合并成 `setup_failed`，因此页面不是微信登录失败证据，
  而是登录前安装阶段的泛化错误。没有原始安装异常日志，下载检查是复现到的明确阻塞，
  不宣称已取得首次安装失败时的完整堆栈。
- 证据：[安装与下载诊断](../evidence/wechat-acp-integration/20261208-local-start/setup-failure-diagnostic.json)、
  [远端源码下载复查](../evidence/wechat-acp-integration/20261208-local-start/source-download-recheck.json)。
  后续需解决目标对固定 GitHub 归档的访问，或明确批准校验过的离线归档传入方案；
  不能关掉校验、换 latest 或盲目另建来掩盖环境失败。本轮未修改产品代码或重启服务。

### npm、工作目录与扫码重试联合修订输入核对（2026-12-08 20:19 UTC+08:00 起）

- 用户明确要求将 npm 发布包安装、根目录同名实例工作目录、二维码更新及超时重试一起实现；
  前一轮讨论建议 npm 安装 `wechat-acp@latest`，不再下载源码编译。
  用户希望 `--cwd` 指向默认与 instance 同名的根目录，便于多实例管理。
- 这些决定改变已批准设计 v1.2 中固定源码、固定运行时身份、短期 QR、
  不重放 start 和永久保留实例标识的组合；用户要求实施是上述方向的明确决定，
  但目前尚无覆盖同一实例超时重试、旧运行时兼容、跨资源工作目录冲突及未知结果恢复的已批准技术设计。
  四项须作为一个变更闭环，不能先单独替换安装命令后宣称需求完成。
- 只读检查现有实现：worker 的 `setup/start` 在分发意图落库后，未知结果只允许检查；
  远端 manifest 将 `remote_operation_id`、release 与实例绑定，已有 `start-intent.json` 阻止重复启动；
  当前 runtime 传输始终打包当前代码哈希。要在同一绑定重新发起登录，须明确每轮操作身份、
  新旧进程/旧 QR 处理、丢响应恢复及已登录实例如何避免误重启。
- 当前名称唯一范围是单个 Sandbox 的平台资源生命周期，根目录同名可能与其他资源或现有文件冲突；
  不能直接覆盖或接管未知目录。`--cwd` 仅区分工作路径，不能作为同 UID 下的访问隔离证明。
- 不应从 daemon 日志推断二维码文件或登录成功，也不应把五分钟登录总期限当作服务端单张二维码
  的已知有效期。需定义每代 QR 的失效、替换、超时后重新开始与敏感日志边界；
  同时保留新 storage 中真实登录结果确认和 sender 门禁。
- 在用户指定 Sandbox 先确认 Running 后仅执行网络与工具只读诊断：
  `https://registry.npmjs.org/wechat-acp/latest` 与 0.10.0 发布包 URL 均返回 HTTP 200；
  目标已有 Node v24.22.3、npm 11.19.1。检查未安装包、未启动新 bridge，也未改变目标文件。
  这只证明上述两个 URL 当时可访问，不证明 npm 全部依赖可下载或真实登录可用。
- 目前状态：**联合修订未实施，等待设计缺口处理**。未修改产品代码、未迁移数据库、
  未重试原实例、未重启服务或改全站门禁；保留既有现场。Issue 仍未关联且同步阻塞。
- 下一步交 `/agent SDLCRole_Architect`：核对用户已确认方向，补充 npm 版本/供应链、
  已有运行中和失败实例的版本归属、同名根目录冲突、幂等可恢复登录轮次、
  QR 刷新与超时以及全局权限/凭据和停机风险，再取得用户对受影响设计的批准后交 Dev 实现。

### v1.3 联合修订实施（2026-12-08 20:29 UTC+08:00 起）

- 输入：同一 worktree/分支上的需求 v1.2 和[设计 v1.3 第 15 节](../design/design-wechat-acp-integration.md)；用户于 20:29:33 明确批准并要求开发。只改实现及开发侧验证，不迁移当前测试业务库、不重启现有服务、不执行云端新操作。Issue 仍未关联，待 PM 登记；未假报评论同步。
- 依赖有序清单：① 锁定 npm 生产依赖、确认发行包接口、实现 Linux 安装/目录/轮次终态（AC-02/07、TV-01/03）；② 迁移、轮次 API 与 worker 原子推进和只读恢复（AC-02～08、TV-08）；③ UI 默认名、扫码轮换/超时重试及 i18n（AC-02/04/06）；④ 专项及受影响回归、包契约与当前内容核验。TV-04～07、实际微信与 Memory 仍属授权实机验证。

#### v1.3 实现与开发验证状态（未完成交接）

- [bootstrap](../../backend/wechat_runtime/bootstrap.py)、[npm 锁](../../backend/wechat_runtime/package-lock.json)：固定发布包和生产依赖，使用现有受控 Node/npm 非特权安装；不下载源码、编译或改动 Copilot CLI。运行时按内容哈希发布，systemd 不自动重启。`/<实例名>` 用大小写归一登记与 dev/inode 核验，陌生目录不接管；每轮独立保存进程状态和凭据。
- [适配器](../../backend/wechat_runtime/adapter.mjs)：用真实发布包的 QR 回调与精确过期信号撤旧换新；最长五分钟、不因换码续期。疑似凭据时标记结果未知，不提供重试。新轮必须重新验证上一轮的身份、进程退出及凭据缺失。
- [迁移](../../migrations/versions/0007_wechat_attempts.py)、[服务](../../backend/wechat_service.py)、[worker](../../backend/wechat_worker.py)、[API](../../backend/app.py)：一个绑定可有多个不可变登录轮次；保留原绑定、名称和运行标识。同一前轮最多有一个后继；重试按预期轮次及幂等键校验。旧轮与旧租约不能写回新状态。迁移拒绝在途作业，旧记录保留原状态和版本但不可冒充当前 release 核查。
- [Web](../../frontend/src/WechatBindings.jsx)：只转换新建表单的默认名，提交用户编辑后的原值，按轮次和代次过滤二维码。超时重试不另建绑定；请求丢失重用原幂等键。保留绑定确认与实际收发检查的区别。
- **阻塞（TV-01、AC-09）**：实际安装的稳定版 `wechat-acp@0.10.0` 不读取 `session.resume`，其 ACP manager 创建连接时直接 `newSession`，没有 `loadSession` 路径。`session.resume=required` 配置赋值不能创造支持。兼容性检查拒绝发布该运行时，返回 `npm_session_resume_unsupported`，不启动 bridge。受控镜像的 `latest` 为 `0.10.0`，`next` 为 `0.10.1-next.202608150125.4b787a5`；只检查了该预发行的归档，确认有 `resume: "off"` 默认与 `loadSession` 路径，未把它加入产品锁或认定可用。v1.3 批准的是稳定包；若选择固定预发行或调整恢复契约，交 `/agent SDLCRole_Architect` 复核并由用户批准。
- 本地验证在项目根目录以 Windows、Python 3.12、Node 22.23.5/npm 10.9.9 进行。正式锁的 147 个 tarball 从既有缓存重算 SHA-512 一致，隔离目录 `npm ci --offline --omit=dev --ignore-scripts --engine-strict` 成功；这是本机离线验证，官方 registry 实时访问仍遇 TLS 握手失败，不代表 Linux 在线安装成功。
- 本轮证据（退出均为 0）：[后端](../evidence/wechat-acp-integration/20261208-dev-v13/backend.txt) 335 通过、3 跳过；[发布包与 Node](../evidence/wechat-acp-integration/20261208-dev-v13/package-and-node.txt) 安装 147 包、6 通过、1 跳过；[前端构建](../evidence/wechat-acp-integration/20261208-dev-v13/frontend.txt) 成功，有既有大包警告；[合成 Web](../evidence/wechat-acp-integration/20261208-dev-v13/web.txt) 5 组检查通过；[内容清单](../evidence/wechat-acp-integration/20261208-dev-v13/content-manifest.json) release `wechat-v2-dcb67ba3371d6465`，不具发布资格。
- 过程失败已分别定位：直接使用原缓存与官方 URL 不匹配，使用独立缓存重建索引后通过；测试迭代修正模型元数据、迁移 fixture 必填时间和 Node 合成驱动重复启动；稳定包的恢复能力测试仍为交付阻塞，不以这些修正掩盖。
- 无独占 MySQL URL，MySQL 专项未运行；Windows 跳过 POSIX token 权限用例。未操作共享/现有测试库，未重启服务、安装到真实 Sandbox、登录微信或验证 Memory 续聊。Issue 仍未关联，未发送评论。当前不发 Test 成功交接。

### 2026-12-09：保留 Memory 续聊目标，移除 ACP 进程重启恢复门禁

- 输入：[需求 v1.2](../requirements/req-wechat-acp-integration.md) AC-09、[设计 v1.3 第 15 节](../design/design-wechat-acp-integration.md)及用户于 2026-12-09 09:17（UTC+08:00）在本会话明确说明“不需要 `session.resume=required`”。沿用同一工作树/分支，仅替代该项约束，具体决定附在设计批准记录后。无需新增设计、数据或 API 变更。
- 实施顺序：① 删除适配器赋值、安装探针对此策略的检查与专用错误码；保留固定版本、包接口校验及 `Restart=no`。② 以稳定包验证探针通过，核验既有 QR 守卫并执行受影响回归。③ 更新运行说明并记录结果。保留此前不兼容的历史证据；不执行数据库迁移、真实扫码、Sandbox 操作、部署或重启运行服务。
- 同日追加扫码决定：单张 QR 的平台展示最多 60 秒（不推断微信有效期），后台仍按原轮次时限等待换码或确认。使用 `0.10.0` 已验证的登录日志回调识别 `Login successful!`，与本轮落盘 token 一并作为证据。不解析整份日志、不叠加 daemon，不更改 API 形状；验证 60 秒边界、轮换、双证据与异常结果。

#### 本轮结果与交接

- 已从 [bootstrap](../../backend/wechat_runtime/bootstrap.py) 和 [适配器](../../backend/wechat_runtime/adapter.mjs) 移除会话重载门禁及配置，保留公开包接口检查、固定 `0.10.0`、同名目录和 `Restart=no`；兼容性错误码及双语提示同步移除。`wechat-v2-33a9134c5772a53e` 通过发布包接口探针；上一轮版本选型阻塞解除。
- [适配器](../../backend/wechat_runtime/adapter.mjs) 将每代 QR 展示限制为生成后 60 秒与本轮截止的较早值；[worker](../../backend/wechat_worker.py) 拒绝超出展示上限的观测，[页面](../../frontend/src/WechatBindings.jsx) 使用服务端 QR 截止倒计时并撤下旧码。后台收到 `Login successful!` 后还须核验本轮凭据才标记绑定成功；成功信号和凭据缺一时不会开新轮。原始日志不回传。
- 首次后端回归发现同键并发新增可在查重与查询占用之间错过已受理请求（[首次失败](../evidence/wechat-acp-integration/20261209-dev-memory/backend.txt)，退出 1）。[服务](../../backend/wechat_service.py) 在返回占用冲突前先用已看到的同键请求判定重放；保持相同请求成功、异键冲突和永久名称约束，未弱化断言。
- 从本机已有缓存核对完整性并隔离执行 `npm ci --offline --omit=dev --ignore-scripts --engine-strict`：147 个锁定 tarball，退出 0（[安装证据](../evidence/wechat-acp-integration/20261209-dev-memory/npm.txt)）。不等于目标 Linux 在线安装验证。
- 项目根目录 Windows/Python 3.12，`WECHAT_TEST_RELEASE_DIR` 指向本轮隔离目录；`.venv\Scripts\python.exe -m pytest tests\test_wechat.py tests\test_worker.py tests\test_api.py tests\test_service.py tests\test_migrations.py tests\test_native_start.py -q`：**336 通过，3 个 MySQL 跳过**，退出 0（[最终后端](../evidence/wechat-acp-integration/20261209-dev-memory/backend-final.txt)）。含实际发行包接口、轮换、60 秒清码后仍能确认、缺凭据或缺成功事件不确认；Node 的 POSIX 权限分支在 Windows 跳过。
- `npm --prefix frontend run build` 及 `web-qr.py` 均退出 0（[构建](../evidence/wechat-acp-integration/20261209-dev-memory/frontend-qr.txt)、[合成 Web](../evidence/wechat-acp-integration/20261209-dev-memory/web-qr.txt)）。验证页面 60 秒隐藏无变更请求、新码独立倒计时及确认撤码；既有大包警告未改。当前代码和验证输入见[内容清单](../evidence/wechat-acp-integration/20261209-dev-memory/content-manifest.json)。
- 本地开发验证完成，可交 `/agent SDLCRole_Test` 重建独立门禁；重点为专项 Web、Linux 独立后台及授权后真实扫码、收发与 Memory 恢复后原会话续聊。MySQL 没有获准独占测试库，现有业务库未迁移，未重启服务、启动真实 Sandbox 或执行微信登录。Issue 未关联、未同步；无真实环境验收、业务接受或发布证据。

### 2026-12-09 11:43 起：npm 安装配置冲突修复

- 用户反馈启动后仍报 `npm_install_failed`。输入沿用需求 v1.2、已批准设计 v1.3 第 15 节及用户补充决定；本轮是安装实现缺陷修复，不改变安装、后台或登录契约，不需新增设计批准。Issue 仍未关联、同步未完成。
- 实施清单：① 核对真实命令和安装环境、复现失败（AC-02/08、TV-01）；② 修复冲突配置并在现有测试中调用真实 npm 覆盖错误及修复路径；③ 运行微信专项、保存证据，明确实机验证缺口。不修改数据库、已有绑定或运行服务。
- 确定缺陷：安装环境同时设置 `npm_config_userconfig=/dev/null` 和 `npm_config_globalconfig=/dev/null`。本机真实 npm 报 `double-loading config ... as "global", previously loaded as "user"`，在安装依赖前退出；该异常无标准 `npm error code`，被归为 `npm_install_failed`。此前锁文件离线安装没有使用安装器的完整配置环境，未覆盖该缺陷，不能证明目标安装成功。
- [bootstrap](../../backend/wechat_runtime/bootstrap.py) 改为在本轮私有 `npm-home` 中创建两个不同的空只读配置文件；保持隔离宿主配置、非特权安装、锁、TLS、时限和清理。命令仍为 `<node> <npm-cli.js> ci --omit=dev --ignore-scripts --no-audit --no-fund --engine-strict --registry=https://registry.npmjs.org/ --fetch-retries=1 --fetch-timeout=20000 --loglevel=error --logs-max=0`。
- 启动不是 `wechat-acp --agent copilot --daemon`：实际为 systemd 独立后台运行 `<node> <release>/adapter.mjs <manifest.json>`，调用锁定 `wechat-acp@0.10.0` 库；ACP launcher 执行已验证的 `<copilot> --no-auto-update --acp`，工作目录仍为 `/<instance_name>`。本轮未改变该已批准实现。
- 新增开发侧回归实际进入安装函数，模拟 POSIX 身份/锁操作，使用真实 Node/npm 加载其生成的配置，再以相同安装参数对空依赖 fixture 执行离线 `ci`。明确不是完整依赖安装或 Linux 权限/systemd 验证；Windows 仅为测试子进程补充 `SystemRoot`，不改产品 Linux 环境。首次测试夹具暴露 Windows Node 缺少 `SystemRoot`、多键配置输出形状及只读文件清理差异，修正夹具后通过，未弱化 npm 成功断言。
- 微信专项首次完整运行：`.venv\Scripts\python.exe -m pytest tests\test_wechat.py -q`，退出 0，72 通过、1 跳过（缺少本轮完整依赖 release 的接口探针）。证据：[wechat-tests.txt](../evidence/wechat-acp-integration/20261209-dev-npm-config/wechat-tests.txt)。随后在同一测试加入同路径配置必定失败的反向验证，最终重跑结果见下条。
- 最终同命令重跑退出 0，**72 通过、1 跳过**，反向配置冲突和修复后真实 npm 离线空依赖安装均通过：[wechat-tests-final.txt](../evidence/wechat-acp-integration/20261209-dev-npm-config/wechat-tests-final.txt)。`git diff --check` 退出 0；修复后的运行时为 `wechat-v2-8dd8a2236ccd4ce4`。本轮只验证安装配置修复，不以此替代完整依赖下载、真实 Linux 运行或微信收发。
- 对之前指定的 `DevOps-zhuang_SandBox_Env-2` 尝试只读诊断；Azure 身份端点 `login.microsoftonline.com` DNS 解析失败，未执行远端命令。该指定资源本地最新记录为 `setup_failed`，不是用户本次展示的 `npm_install_failed`，不能据此关联本次现场。证据：[target-probe.txt](../evidence/wechat-acp-integration/20261209-dev-npm-config/target-probe.txt)。未恢复/安装/启动任何 Sandbox，未重启用户本机服务；仍不能声称现场唯一根因已核实、扫码或 Memory 已通过。此修复不需要数据库迁移，运行中的 API/worker 需用户重启后才加载新资产；不自动重跑旧失败轮次或复用其名称。
- 2026-12-09 11:59（UTC+08:00）用户复测仍失败。本机测试库只读核对：11:41:51 和 11:58:47 两轮均属于 `DevOps-zhuang_SandBox_Env-3`，前轮 release 为 `wechat-v2-33a9134c5772a53e`，后轮为修复后的 `wechat-v2-8dd8a2236ccd4ce4`，两轮均为 `npm_install_failed`。排除本次仍加载旧 release；现有实现仅保留归类码，不足以定位目标 npm 退出原因。真实安装仍阻塞；建议取得目标操作授权后，仅在 Running 的 Env-3 用临时隔离目录、相同工具与非特权身份复现安装，核对 npm 退出码及脱敏错误，不创建绑定、不启动 bridge、不重启平台或 Sandbox。
- 2026-12-09 12:00（UTC+08:00）用户同意上述单次诊断。只读确认 Env-3 远端 `Running` 后，在 `/tmp` 临时目录用锁定 package/lock、Node `v24.22.3`、npm `11.19.1`，以 `nobody` 身份执行同参数 `npm ci`；退出 1，npm 错误码 `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`。目录清理由诊断脚本执行。证据：[运行状态](../evidence/wechat-acp-integration/20261209-dev-npm-config/target-status-consented.txt)、[脱敏安装诊断](../evidence/wechat-acp-integration/20261209-dev-npm-config/target-install-diagnostic.txt)。确认根因类别为 TLS 证书颁发链无法由 Node 信任库验证；尚未核实是目标缺少正确 CA、TLS 检查代理证书链不完整或其他链配置。未关闭证书校验，未改目标系统、重启/唤醒 Sandbox、创建绑定或启动 bridge；扫码/会话仍未验证。
- `npm_failure` 漏分 `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`，故 TLS 证书错误被降为通用 `npm_install_failed`。现已将该码归入 `npm_registry_failed`，新增测试覆盖该码及另外两种 CA 链错误；完整微信专项 `.venv\Scripts\python.exe -m pytest tests\test_wechat.py -q`：**75 通过、1 跳过**，退出 0（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/wechat-tests-diagnostic-final.txt)）。该分类变更不修复目标 CA 信任；后续须由 Sandbox 网络/证书配置提供经批准的信任链，不能用关闭 TLS 校验规避。

### 2026-12-09 12:14 起：root 安装与可信 CA 修复

- 用户说明另一 Sandbox 中 `npx -y wechat-acp@latest --agent copilot --daemon` 可扫码，并授权在 Env-3 验证该命令、创建工作目录；12:14 后明确决定微信运行和安装使用 root，不以 nobody 作为要求。该决定替代已批准设计 v1.3 的安装非特权约束；保留固定发布包和锁、忽略安装脚本、TLS 校验、systemd 后台及平台 QR 契约，不将独立测试 daemon 冒充平台绑定。Issue 仍未关联且未同步。
- 实施顺序：① 检查目标运行及默认 daemon 数据是否已有占用；② 获准以 root 在 Env-3 启动一次独立上游 daemon，读取非敏感状态；③ 以固定锁和可信 CA 验证安装；④ 修复产品安装、CA 传递和相关回归；不触碰其他资源、已有记录或微信凭据。
- Env-3 root 环境已设置 `NODE_EXTRA_CA_CERTS`。用同一 Node HTTPS 访问官方 registry：保留 CA 返回 200，移除该变量返回 `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`；CA 为 root 所有且路径无组/其他用户写权限（[对比证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-node-ca-comparison.txt)）。本机安装代码清空了该变量，是本次现场失败的可复现原因。没有关闭 TLS 或改动目标 CA。
- [bootstrap](../../backend/wechat_runtime/bootstrap.py) 按用户决定以 root、`HOME=/root`、私有临时 npm cache 安装固定锁文件，保留 root npm 用户配置及 `--ignore-scripts`；仅传递已检查的 root 所有、非组/其他用户可写且不含符号链接的 `NODE_EXTRA_CA_CERTS`。CA 无效时明确失败，不悄悄放弃验证；setup、bridge 和 [launcher](../../backend/wechat_runtime/launcher.py) 均传递可信 CA。不继承任意环境变量，不使用 `npx latest` 作为平台安装机制。root 对 Sandbox 内全部资源有权限，Sandbox 工作目录不是同 UID 安全隔离。
- 在 Env-3 确认 Running、默认 daemon 状态和诊断工作目录不存在后，执行 `npx -y wechat-acp@latest --agent copilot --daemon --cwd /root/wechat_acp_diagnostic_env3`：启动命令退出 0，独立进程和其日志存在，日志有扫码相关内容，未核实登录成功（[启动](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-npx-launch.txt)、[状态](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-npx-inspect.txt)）。其状态在 `/root/.wechat-acp`，不是平台绑定；不停止、复用、删除或读取敏感原日志，也不把其当作平台实例或平台验收通过。
- 后续只读状态核对发现独立测试进程已退出，日志包含超时及过期类别，未检测到登录成功信号（[终态](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-npx-final-status.txt)、[分类](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-npx-exit-classification.txt)）。未自动重启或清除其数据；不把日志关键词当成完整的扫码状态证明。
- 在 Env-3 另用 root、`/root` npm 配置、可信 CA、临时独立目录和产品固定锁执行相同的 `npm ci` 参数：退出 0，未超时，临时目录清理（[实机证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-locked-npm-root-with-ca.txt)）。先前非特权加 CA 的独立诊断亦退出 0（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-locked-npm-with-ca.txt)）；用户随后决定统一 root，后者不是当前方案。
- 根目录 `.venv\Scripts\python.exe -m pytest tests\test_wechat.py -q`：**84 通过、1 跳过**，退出 0（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/wechat-tests-root-final.txt)）；跳过项为需要本地隔离完整发布包的接口探针。验证 root 安装环境、npm 配置冲突、CA 路径和 launcher 传递；并未运行当前候选的完整平台真实扫码/收发/Memory，未重启本机平台或自动重试旧绑定。当前资产标识 `wechat-v2-55e78c5649d29427`；已运行平台需由用户重启后加载。测试进程授权保留，用户须自行决定是否扫码及后续处理。

### 2026-12-09 12:25 起：实际二维码域名不兼容

- 用户报告 `qr_protocol_incompatible`；本机测试库只读确认失败轮次属于 Env-3，资产 `wechat-v2-55e78c5649d29427`。沿用需求 v1.2 AC-02/04、设计 v1.3 的有界 HTTPS 二维码契约和第 13 节 TV-03；按已确认范围修复实现，Issue 仍未关联且未同步。
- 实施顺序：① 核对上游接口和真实 QR 非敏感属性；② 在远端适配器与平台后端同时放行经证实的单个微信域名，并测试拒绝其他来源；③ 验证发布包适配器、平台投影及真实接口，不自动重启/重试失败绑定。
- 匹配发行包确认登录使用 `qrcode_img_content`。在 Running 的 Env-3 对微信二维码接口请求一次未登录二维码，只输出协议、域名及格式属性，不记录二维码内容；返回 HTTPS 域名 `liteapp.weixin.qq.com`（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-qr-origin-probe.txt)）。原校验仅列出 `work.weixin.qq.com`、`wx2.qq.com`、`weixin.qq.com`，遗漏该真实域名；它拒绝二维码并非微信绑定失败的证明。
- [adapter](../../backend/wechat_runtime/adapter.mjs) 和 [后端验证器](../../backend/wechat_codes.py) 均增加精确域名 `liteapp.weixin.qq.com`，保留 HTTPS、禁止用户信息、非默认端口、控制字符及长度限制，不放行任意子域或 URL；二维码继续仅作为本地编码字符串，不 fetch QR URL。开发侧测试保留旧域名，同时覆盖新域名的响应解析、轮换、加密投影及非法近似域名。
- Windows 项目根目录 `.venv\Scripts\python.exe -m pytest tests\test_wechat.py -q`：**86 通过、1 跳过**（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/wechat-tests-liteapp.txt)）。Node 本机 5 通过、2 跳过（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/node-tests-liteapp.txt)）；另在 Env-3 上将已安装锁定包复制至隔离临时目录，执行完整 Node 合成测试：**7 通过、0 跳过**（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-node-tests-liteapp-tap.txt)），只删除本轮临时副本。
- Env-3 上用同一锁定发行包及修复后的适配器运行独立临时进程，请求实际二维码并仅记录状态及来源：`awaiting_scan/running`、generation 1、HTTPS `liteapp.weixin.qq.com`、展示上限 60 秒（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/env3-adapter-live-qr.txt)）。进程及本轮临时目录已清理，未扫描、登录或暴露二维码。真实平台 API、页面展示、扫码确认、收发及 Memory 仍未验证；不得以该独立探针冒充平台验收。未重启平台、未自动重试失败轮次。
- 本轮候选运行时标识 `wechat-v2-3b5be57216a40a4f`；`git diff --check` 退出 0。现有 `qr_protocol_incompatible` 轮次仍是失败态，重启平台不会重放该轮；数据库 schema 未变。需用户自行重启 API/worker 后，按页面提示核对并移除失败的平台记录，再使用未占用名称新建；移除不会停止远端进程或撤销微信关联。
- 2026-12-09 12:52–12:54（UTC+08:00），用户提供 Env-3 平台截图，显示微信登录已确认（12:49:08），并在会话中报告从微信发送消息后正常收到 Copilot 回复。这是该 Sandbox 的人工扫码和真实收发证据（AC-02、AC-09 单实例部分），不是 Dev 执行的独立复测、业务验收或发布批准。未保存聊天原文；Memory 暂停恢复后不重新扫码且延续原会话、跨实例隔离等仍待验证。

### 2026-12-09 13:06 起：新实例 Azure 状态读取失败

- 用户要求暂停页面美化，反馈 Env-3 新实例 `DevOps-zhuang_wechat_acp-linsang`、runtime `wcee76c87085984a54acad50c93340c0e4` 报 `azure_read_failed`。沿用需求 v1.2、设计 v1.3 的状态先读、禁止未知重放与只读核查契约；本轮不改重试语义或设计，不停止旧微信进程、不重启平台、不移除或新增绑定。Issue 仍未关联且未同步。
- 实施清单：① 只读核对实例、阶段及当前 Azure GET；② 对已确认 Running 的原目标核对新轮次目录是否存在；③ 补充固定错误类型/HTTP 状态诊断及双语提示，验证无远程分发，不自动修复数据或重放任务。
- 本机记录：13:02:17 创建、13:02:39 更新，`attempt_count=1`、无远端观测、`outcome_unknown/azure_read_failed`、资产 `wechat-v2-3b5be57216a40a4f`。worker 首次 Azure GET 失败即返回，发生在 `setup_dispatched` 持久化及远程 setup 调用之前；未安装或启动该新实例。随后只读 Azure GET 返回同一目标 `Running`，并确认该轮远端目录不存在。不是 npm 或二维码阶段的失败；没有证据指向旧微信进程冲突。
- 无当时异常类型/HTTP 状态证据，不能断言 DNS、身份过期、HTTP 429/5xx 等具体根因。当前查询成功不证明当时未失败。[worker](../../backend/wechat_worker.py) 现增加固定日志：实例 ID、动作、异常类型及适用 HTTP 状态；不记录异常正文、凭据或 Azure 原始响应。[双语提示](../../frontend/src/i18n.js) 补充 `wechat.errors.azure_read_failed`，避免退回笼统未知文案；明确仅本次检查未下发命令，不能将任意阶段此错误解读为此前均未执行。
- 既有“核查同一操作”只允许 inspect，不会重新执行 setup；此轮未创建远端目录时核查也不会创建它。已确证本轮尚未分发，用户可决定移除本条平台记录并使用新名称重建；未替用户执行。后续若要同一绑定恢复未分发流程，应另行确认契约，不通过数据库强改或让只读核查偷偷启动。
- 定向 `.venv\Scripts\python.exe -m pytest tests\test_wechat.py -q -k 'azure_read_failure or stop_before_dispatch'`：3 通过，退出 0；验证身份/HTTP 错误无远程命令、无秘密日志、释放资源槽且不会自动重试。完整回归及构建证据见本轮后续记录。
- 完整微信专项 **88 通过、1 跳过**，退出 0（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/wechat-tests-azure-read.txt)）；`npm --prefix frontend run build` 退出 0，有既有包体积警告（[证据](../evidence/wechat-acp-integration/20261209-dev-npm-config/frontend-azure-read.txt)）。此次仅修正诊断及提示，不改变远端资产哈希；新日志需重启本机 worker 后生效，不宣称历史错误原因已还原或当前失败任务已恢复。

### 2026-12-09 13:32：联合自测发现与待 Test 复核清单

#### 自测来源与适用范围

- 来源：用户在本会话于 2026-12-09 13:32（UTC+08:00）报告的实际操作和观察；沿用本轮 Env-3 测试上下文。以下是人类执行、Dev 整理的联合自测记录，不是 Dev 重跑所得结果、Test 独立验证、完整业务验收或环境发布批准。
- 对应需求 v1.2 AC-02/05/08/09、设计 v1.3 第 15 节及用户补充的 Memory 原进程续聊决定；远端候选资产沿用 `wechat-v2-3b5be57216a40a4f`，但本条未重新读取实机版本，不能据此断言用户复测时的本机 API/worker 已包含后续诊断修订。
- 用户未提供本次操作的逐步时间、具体新旧实例 ID、停止/恢复响应、进程 PID、ACP session ID 或截图/命令输出。本条以会话报告为证据，不记录实际暗号、聊天内容或凭据；不补造缺失证据。

#### 已观察到的结果

| 场景 | 用户实际操作/观察 | 自测结论与边界 |
| --- | --- | --- |
| Azure 状态读取失败后的再次测试 | 用户表示问题不太能稳定重现，重新测试后新绑定成功 | 记录为后续测试成功，不认定 `azure_read_failed` 根因已修复或已稳定消除；历史失败保留，具体错误类型仍未还原 |
| Sandbox 停止后恢复续聊 | 用户停止 Sandbox 后执行 resume，再通过微信继续对话，能正确使用此前会话约定的暗号 | 本次操作后上下文续聊成功，支持 Memory 恢复目标；没有在本条独立核对实际暂停模式，不将其扩大为真正关机冷启动后恢复会话 |
| 恢复后是否新开 Copilot session | 用户检查 Sandbox 本机的 Copilot session 数量，观察到没有新开 session | 与暗号检查共同支持本次延续原会话；未取得逐个 session ID 或进程身份对比，不能仅凭数量不变宣称所有进程均未重启 |
| 新绑定与旧绑定并存 | 新微信Claw绑定成功后，原先已移除平台记录的旧绑定仍可正常工作 | 符合“只移除平台记录、不停止/撤销”的语义；平台只有一个有效管理记录，不等于 Sandbox 只有一个活跃微信 bridge。新增不撤销旧微信访问；仍有访问和资源计费风险 |

#### 后续交 `SDLCRole_Test` 的复核重点

1. 读取本机[需求](../requirements/req-wechat-acp-integration.md)、[设计](../design/design-wechat-acp-integration.md)及本开发记录的实际修订，核对用户批准与补充决定，并基于当前代码/测试差异重建独立门禁；保留此前失败证据，不以本条自测代替独立测试。
2. 在另行确认授权的目标上重测完整链路：平台新建 → 二维码 → 微信确认 → 实际 Copilot 回复；记录实际版本、实例/轮次归属及时间，不保存敏感二维码、token 或聊天原文。
3. Memory 专项：先核对实际暂停模式；停止/暂停前后记录 bridge/ACP 进程身份和 session ID（仅数量不足以唯一证明），验证不重新扫码、原上下文续聊且无新会话；区分 Memory 恢复、进程重启和真正冷启动，后两者不在本期恢复承诺中。测试前确认操作不会影响其他使用者。
4. 移除/再绑定专项：核对仅平台记录被移除、旧进程/凭据不被清理、新实例目录与状态独立；确认新旧绑定均可使用时无串消息、串会话或目录误用，同时验证非绑定 sender 被拒绝。旧绑定仍可用不是撤销成功，也不能作为完整隔离性验证。
5. Azure 读取失败专项：覆盖暂时读取失败、身份错误和 HTTP 错误，核查固定诊断信息、无未授权安装/启动、未知结果不重放、“核查同一操作”只读；关注用户所报间歇性失败，不能因后来成功关闭缺陷。
6. 核对现有 MySQL 专项、跨 Sandbox 隔离、Web 回归和费用/空闲暂停影响等未测项；需要环境操作时另行取得权限。本轮仅保存文档，不自动启动 Test Agent、修改服务、提交、推送或同步未关联 Issue。Issue 跟踪仍未完成。

### 2026-12-09 13:39：绑定进度与关闭提醒

- 用户在 12:56 提出进度、扫码和关闭弹窗体验，13:39 要求按讨论完成并自查开发阶段。基线为本任务工作树及 `30a7349baf3436bd73c276f31c24a9b74566514d`，含此前未提交实现；依据[需求 v1.2](../requirements/req-wechat-acp-integration.md) AC-02/04、[设计 v1.3](../design/design-wechat-acp-integration.md) §15.4–15.5 及当轮用户确认。仅呈现既有进度与关闭行为，不改变接口、轮次、权限、计时或后台进程，不需另立技术设计。Issue 未关联、未同步。
- 实施清单：① 在现有弹窗按服务端实际状态显示准备、获取二维码、扫码确认、成功，不显示估算百分比；只在有效二维码时引导扫码。② 绑定中关闭时可继续等待或暂时关闭，说明计时继续和同一入口回读；不发取消、启动或重试请求。③ 同步中英文、窄屏和 README；用现有构建及隔离浏览器验证等待、关闭/重开、时限和终态，再核对 Dev 交接边界。后端、迁移及依赖不变。

#### 实现及本轮验证

- [绑定弹窗](../../frontend/src/WechatBindings.jsx)在顶部突出当前步骤、有时限的本地二维码和手机确认提示；过期撤码，确认后提示另行验证 Copilot 收发，未知或失败不显示成功。提交及重试后将焦点移到弹窗内的稳定元素，确保原按钮卸载后 Esc 仍走关闭确认。「继续等待」保留原弹窗与轮询；「暂时关闭」仅结束页面轮询，同一入口回读已受理任务，不重置时限。
- [双语文案](../../frontend/src/i18n.js)、[窄屏样式](../../frontend/src/style.css)及 [README](../../README.md)同步进度、扫码、关闭和重开说明。本轮不新增前端单测 runner 或修改 Test 专属用例；用本机隔离合成浏览器流程验证。

执行角色 `SDLCRole_Dev`，项目根目录，Windows、Python 3.12.10、pytest 8.4.2、Node 22.23.5/npm 10.9.9、Playwright 1.65.2/无头 Microsoft Edge。浏览器使用本机临时 loopback 及 mock API，无真实微信、Azure 或共享应用访问。

| 实际命令 | 退出码及结果 | 证据 |
| --- | --- | --- |
| `.venv\Scripts\python.exe -m pytest tests\test_wechat.py tests\test_worker.py tests\test_api.py tests\test_service.py tests\test_migrations.py tests\test_native_start.py -q` | 0；352 通过、4 跳过；无独占 MySQL URL 的三个迁移分支及缺本轮隔离 npm release 的一个探针跳过；既有 Alembic 弃用警告 | [后端](../evidence/wechat-acp-integration/20261209-dev-binding-progress/backend.txt)、[跳过原因](../evidence/wechat-acp-integration/20261209-dev-binding-progress/backend-skip-reasons.txt) |
| `node --test tests\wechat_adapter.test.mjs` | 0；5 通过、2 跳过（Windows 无 POSIX 权限分支、缺隔离 npm release） | [Node](../evidence/wechat-acp-integration/20261209-dev-binding-progress/node.txt) |
| `npm --prefix frontend run build` | 0；Vite 构建成功，保留已有大包警告 | [构建](../evidence/wechat-acp-integration/20261209-dev-binding-progress/frontend-focus.txt) |
| `.venv\Scripts\python.exe docs\evidence\wechat-acp-integration\20261209-dev-binding-progress\web-progress.py`；同方式重跑既有 `20261209-dev-memory\web-qr.py` | 均为 0；四个阶段、Esc 和关闭按钮、继续等待、关窗重开倒计时不重置、截止撤码、换码、确认和未知、双语、375 px。仅一次新增 POST，无额外变更请求或第三方请求 | [进度回归](../evidence/wechat-acp-integration/20261209-dev-binding-progress/web-progress-final.txt)、[合成窄屏截图](../evidence/wechat-acp-integration/20261209-dev-binding-progress/web-progress-narrow.png)、[既有二维码回归](../evidence/wechat-acp-integration/20261209-dev-binding-progress/web-qr-regression.txt) |

首轮浏览器在提交按钮卸载后失焦，Esc 未进入关闭确认；焦点修复后，测试也显式等待重开的弹窗获得焦点，再模拟键盘输入。保留[首次失败](../evidence/wechat-acp-integration/20261209-dev-binding-progress/web-progress.txt)和[重开时序失败](../evidence/wechat-acp-integration/20261209-dev-binding-progress/web-progress-focus.txt)，最终结果以本轮通过日志为准。

#### 开发阶段自查与交接

- **本地开发就绪**：固定 `wechat-acp@0.10.0` 由 Sandbox systemd 独立托管；平台新增、二维码、登录确认、回读、超时重试、仅移除记录、权限及原生命周期保护均有实现及适用本地验证。候选仍在 `agents/wechat-acp-integration-copilot-sandbox`，含未提交内容；[候选文件与构建内容清单](../evidence/wechat-acp-integration/20261209-dev-binding-progress/content-manifest.json)包含 HEAD 和实际文件指纹，远端运行时资产未改，仍为 `wechat-v2-3b5be57216a40a4f`。本轮不需要新迁移或重启 API/worker。
- **联合自测已记录**：Env-3 用户报告已扫码确认、收到对应 Copilot 回复、停止/恢复后能凭原上下文暗号续聊且未发现新增 session，以及移除平台记录并重新绑定后旧绑定仍能用。按上节证据范围留档，不据此宣布 PID、实际暂停模式、跨 Sandbox 隔离、稳定性或独立验收通过。
- **交 `SDLCRole_Test`**：用 `/agent SDLCRole_Test`，读取本机需求 v1.2、已批准设计 v1.3、用户后续决定及本记录，按本候选重新建立独立后端门禁和 Web 回归。重点验证独占 MySQL 迁移/并发、授权目标的端到端收发和跨 Sandbox 隔离、拒绝非绑定发送者、Memory 模式及恢复前后 bridge/ACP 进程与 session ID、停止/恢复竞态不自动唤醒、费用及间歇性 `azure_read_failed`。现仅 PAT systemd profile 可核验；Device Flow/legacy 保持明确失败，不扩大兼容或安全承诺。真实独立验证、业务接受与环境发布须分别留证。
- 本轮未访问共享数据库、服务或远端 Sandbox，未启动 Test Agent、提交、推送或部署。Issue 未关联，阶段评论未同步；已有跟踪授权的查重/复用或登记仍交 PM，不能把本地交接写成远程同步完成。
