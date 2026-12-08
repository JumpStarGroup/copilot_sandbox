# 原生本地整站开发记录

- 任务：`native-local-development`；版本：v0.8（本机容器入口定向修复）；日期：2026-12-08；Issue 未关联，沿用本地授权；提交/合并申请以完整性条件满足为前提。
- 目录：`C:\source\copilot_sandbox-native-local-development`；分支：`feat/native-local-development`；main 基线：`fcec947`。
- 当前输入：[需求 v0.5](../requirements/req-native-local-development.md)、[已批准最小技术方案 v0.2](../design/design-native-local-development.md)、README、四角色规范及 SDLCRole_Dev 模板；下文 v0.5 及以前记录为历史依据。
- 用户 11:47:34 授权基于 main 新建工作分支/worktree并实现，之后明确批准最小技术方案与隔离开发验证；11:58:37 又要求先同步 PAT 最新修改，共同验证后交付 main。没有真实云操作或共享服务授权。
- 保留 `C:\source\copilot_sandbox` 的 PAT 分支及全部未提交内容；用 Git binary diff 导入 19 个已跟踪改动，再批量复制本任务新增代码/文档/历史证据，共 35 文件逐一比较 SHA256 相同。没有复制私人 `.env`、无关条件保活或旧原生需求文档；导入补丁临时文件已删除。
- 同步的 PAT 开发证据仅代表 12月4日历史内容，不作为本轮通过证明；直接 CLI 检查仍未完成。
- 创建 worktree 首次因 Windows 路径过长失败，Git 清理了失败目录；保留已创建分支，第二次仅对当前 Git 命令使用 `core.longpaths=true`，成功检出。不改共享/全局 Git 配置。

## 实施清单

| 任务 | 前置 | AC / 验证 |
| --- | --- | --- |
| 独立配置、native/native-migrate 入口 | 技术方案确认 | AC-01/03/04/05/06/08；定向启动测试 |
| API/Vite/worker 生命周期与安全日志 | 上项 | AC-02/07/08；就绪/失败/退出测试 |
| 配置模板、README、依赖清单 | 入口 | AC-09/10；前端构建及配置检查 |
| 开发验证与交接记录 | 实现 | 定向启动/API/迁移回归；保留未测项 |

## 验证状态

统一配置增补已有实现及开发侧定向验证；2026-12-08 候选复核发现阻塞，
**当前不能宣称完整实现或满足 main 提交/合并条件**，见 v0.7 节；
后续本机容器入口 C-01 已修复并通过 53 项开发侧启动回归，单独记录于 v0.8 节，
不覆盖旧失败证据，也不代表整个候选已通过独立门禁。
旧的默认审批/可选 worker/独立 `.env.native` 规则已被本轮确认需求替换。
没有真实 Azure 操作、真实 GitHub 登录、提交、推送或现有服务重启。
独立 Test、真实容器/MySQL 验证、既有 ACA 迁移门禁冲突和 PAT 历史待完成项仍需处理，
不以开发验证宣称 main 交付、真实验收或部署完成。

## 实现内容

- `scripts/start.py` 保留 `frontend`/`local-http`，新增 `native`、`native-migrate`；
  Windows 原生入口处理 SIGBREAK，确保入口进程退出前清理其 Vite/worker，而不是只结束 Python 父进程。
- `scripts/native.py` 读取独立 `.env.native`，校验 dotenv 语法、本机 MySQL/凭据、端口及门禁；
  不插值共享环境，不继承部署数据库、Azure/PAT/Flask/Vite 设置，前端不接收后端配置。
- 默认固定审批模式，PAT 激活与更新均关闭；显式 `--pat` 要求文件门禁及既有身份/目标设置，
  先核验 API/前端，再启动匹配 worker。复用当前同步的 PAT 业务，不更改其接口、资格或未知保护。
- API 使用现有 Flask 工厂/完整 schema 校验和本机 Werkzeug 服务线程；无 debugger/reloader。
  自有进程标识与真实 `/api/health` 通过 Vite 代理匹配后才报整站就绪；任一子进程失败终止本轮会话。
- 统一 loopback、网站 origin、API 代理及 OAuth 回调；API 访问日志删除查询参数，
  原生 Vite 错误日志脱敏，专用临时 envDir 不加载部署 `.env`。
- `.env.native.example` 是无秘密配置模板；`.gitignore` 仅放行模板，私人配置/venv/依赖继续忽略。
  `python-dotenv` 加入现有 requirements；README 包含准备、显式迁移、启动/退出、PAT 模式和验收边界。
- 新增 `tests/test_native_start.py`：配置隔离、非法/非本机库、显式 PAT、端口占用、迁移失败脱敏、
  原命令兼容、非本轮健康响应、OAuth 日志脱敏，以及真实 Vite/自有 API 服务的默认/模拟 worker/子进程失败清理。
- `tests/test_migrations.py` 为 PAT 回填增加真实 MySQL 参数场景，复用空白独占库校验，
  保留 SQLite 和旧状态迁移原断言；不弱化既有业务测试或修改 Test-owned Web E2E。

## 本轮验证与失败留证

| 阶段 | 实际结果 | 证据 |
| --- | --- | --- |
| 初始 API 测试收集 | 缺 `cryptography`，退出 2；未计通过 | 本会话工具输出 |
| 初始前端构建 | 缺 `vite`，退出 1；未计通过 | 本会话工具输出 |
| 缺失后依赖恢复 | 新 worktree 的 `.venv` 执行 `pip install -r requirements.txt`；前端按现有 lock 执行 `npm ci --no-audit --no-fund`，均退出 0，不改共享全局环境 | 本会话工具输出 |
| 联合后端第一次 | 282 passed / 1 failed / 9 skipped；新增 Flask fixture 的两个 lambda endpoint 重名，随后改为唯一名称，未削弱断言 | `backend-run-01.txt` |
| 原生定向复测 | 14 passed，退出 0；随后补充模拟 worker 与前端异常退出的真实进程场景 | `native-run-02.txt` |
| 中间联合回归 | 285 passed / 9 skipped，退出 0；当时未提供 MySQL 专用库，不冒充最终全环境结果 | `backend-run-03.txt` |
| 前端构建 | 退出 0，10.60s；保留大于 500kB bundle 警告，不扩大打包重构 | `frontend-build-01.txt` |
| 最终联合回归 | **289 passed / 8 skipped / 15 warnings，55.43s，退出 0**；包含原生启动、API、service、worker、host、迁移、Azure 客户端及真实 MySQL integration | `mysql-regressions-03.txt` |
| 最终真实整站烟测 | **退出 0**；原生 API 工厂、真实 Vite、本机 MySQL、显式迁移/schema、页面、OAuth 启动重定向、合成 JWT 用户的申请/审批/权限/CSRF/退出及默认 PAT 拒绝 | `native-mysql-smoke-03.json`、`native-mysql-check-03.txt` |

以上证据位于 [本轮目录](../evidence/native-local-development/20261206-development/)。
最终命令使用本 worktree 的 `.venv\Scripts\python.exe`：

```powershell
python -m pytest -q -ra --tb=short -p no:cacheprovider `
  tests\test_native_start.py tests\test_api.py tests\test_service.py `
  tests\test_worker.py tests\test_host_process.py tests\test_migrations.py `
  tests\test_azure_sandboxes.py tests\integration\test_mysql.py
npm --prefix frontend run build
```

最终 pytest 在本轮独占实例设置了 `MYSQL_TEST_DATABASE_URL`、
`MYSQL_MIGRATION_TEST_DATABASE_URL`、`MYSQL_PAT_RENEWAL_TEST_DATABASE_URL`，
分别使用已迁移测试库及两份独立空白迁移库；数据库连接串/秘密不写入证据。
8 项跳过均为 POSIX shell 场景在 Windows 不适用，不计通过；Alembic 旧配置弃用警告保留。

### 临时 MySQL 与退出核验

- 用户在本轮表单明确授权临时原生 MySQL、独占 loopback 端口/库及真实整站/迁移验证；
  未授权共享实例或真实 Azure。使用官方 MySQL 8.4.13 ZIP，校验 vendor MD5 后执行，不注册系统服务；
  MySQL X 入口关闭，启动前初始化独占账户/强密码，全部测试数据为合成。
- 第一次业务烟测与 MySQL 7 项定向回归通过，但退出助手把 TCP TIME_WAIT 当成端口仍被服务占用，
  整体退出 1。`native-mysql-smoke-01.json` 已明确更正为行为通过、退出核验失败，不作为最终成功。
- 第二次使用即时 TCP connect 判断仍在收尾的 MySQL monitor/child，退出核验仍失败；
  保留 `native-mysql-check-02.txt` 与 `mysql-regressions-02.txt`，没有覆盖为通过。
- 核对只读端口状态和官方 Windows monitor 行为后，最后使用 `--no-monitor`，
  跟踪本轮 PID 并有界确认实际 listener 消失，而不是要求 TCP TIME_WAIT 立即消失。最终整体退出 0。
  这是临时验证助手修正，不修改产品来绕过失败。
- 原生 API/Vite、模拟 worker、临时 MySQL 都已停止；私人初始化 SQL 和原生配置已移除，
  不留下运行中的网站或数据库。下载包只作为本轮私有依赖缓存，不发布或当成项目交付。

## 私人原生配置补齐（v0.3）

- 用户本轮要求核实数据库下载状态，并补齐 `.env.native` 中可确定的配置；未授权安装系统服务、
  启动数据库、建库/迁移或真实云操作。本轮仅操作当前 worktree 的私人配置及本开发记录。
- 已核实历史会话的私有缓存仍有 MySQL 8.4.13 Windows ZIP 和解压后的 `bin\mysqld.exe`。
  **下载/解压不等于持续开发环境已就绪**：本轮检测到 PATH 中 MySQL 命令 0 个、
  MySQL/MariaDB 系统服务 0 个、3306 监听 0 个、运行中的 `mysqld.exe` 进程 0 个。
  未接管缓存中的测试数据或复用历史临时凭据。
- 当前私人 `.env.native` 已生成两个独立的 64 字符随机 `APP_SECRET`/`JWT_SECRET`，
  配置 `PUBLIC_BASE_URL=http://127.0.0.1:8080`、`COOKIE_SECURE=false`、
  `DATABASE_TLS_REQUIRED=false`（仅限本机 loopback），保持两个 PAT 门禁关闭及既有 Azure 默认值。
  密钥不写入聊天、证据、模板或版本库；没有从部署 `.env` 复制配置。
- `DATABASE_URL` 保持空白并提供 URL 编码格式说明，待确认独占开发库/账号/密码/实际端口。
  `GITHUB_CLIENT_ID`、`GITHUB_CLIENT_SECRET`、`ADMIN_GITHUB_LOGINS` 由操作者填写；
  不根据模板或会话身份自动授予管理员权限。Azure 目标/凭据仍待填写，默认审批模式不需要它们。
- 实际配置检查退出 0：dotenv 语法、允许的配置键、独立密钥长度、本机设置和关闭门禁均通过；
  `git check-ignore -- .env.native` 退出 0。真实配置调用 `load_environment` 按预期明确报
  `DATABASE_URL is required in the native configuration.`，不将配置补齐冒充网站已启动。
- 本轮没有启动网站、数据库或 worker，没有建库或迁移，也没有重新运行整站验收。
  独占 MySQL 的持久准备及真实 OAuth 登录仍待完成。Issue 仍未关联，未执行远程同步。

## 独占 MySQL 连接拒绝排查（v0.4）

- 用户在 `127.0.0.1:3307` 登录时遇到 `ERROR 2003 / 10061`。
  本轮核实其用户本地目录 `CopilotSandbox\native-mysql` 已有程序及初始化系统表，
  但没有 MySQL 进程或 3307 监听；连接拒绝不是本轮观察到的密码错误。
- 初始化日志显示首次初始化成功，随后重复初始化因数据目录非空被拒绝；
  保留全部原数据，没有重新初始化、清空数据或重置任何密码。
- 已启动该实例的后台进程：MySQL 8.4.13，PID `90924`；
  独立数据目录、`--no-defaults`、`--no-monitor`、仅绑定 `127.0.0.1:3307`，
  关闭 MySQL X 入口，运行日志位于该实例目录的 `server.log`。
  没有注册 Windows 服务或接管其他数据库；数据库有意保留运行，供操作者继续登录配置。
- 实际验证退出 0：读取到 MySQL protocol-10/version 8.4.13 握手，
  唯一的 3307 监听仅为 loopback，所属进程程序路径与该独占实例一致。
  未验证 root 登录或应用业务，不把握手成功当作鉴权成功。
- 私人 `.env.native` 的数据库说明更新为 3307；`DATABASE_URL` 仍为空，
  专用开发库/账号待创建，OAuth/管理员配置也待填写。未执行迁移或启动网站/worker。
  临时 root 密码不写入本记录或远程评论；Issue 仍未关联，未执行远程同步。

## 操作者配置后的本机启动（v0.5）

- 用户声明私人 `.env.native` 已配置完成并授权启动本机环境；本轮未覆盖配置。
  先校验文件必填项、默认关闭 PAT/worker、独占数据库目标
  `sandbox_native`/专用账号/`127.0.0.1:3307`、数据库登录及 8080/5000 端口可用。
- 首次只读检查发现开发库为 0 张表，schema 未迁移，退出 2；没有绕过门禁启动。
  随后用户通过表单明确选择“允许迁移 sandbox_native 并启动本机网站”。
- 执行 `.\.venv\Scripts\python.exe scripts\start.py native-migrate`，退出 0；
  随后独立读取实际 `alembic_version` 并校验当前 schema，版本为 `0005_pat_renewal`。
  仅迁移本轮授权的空白开发库，没有删库、改账号或接触其他数据库。
- 执行 `.\.venv\Scripts\python.exe -u scripts\start.py native`，
  后台会话 `native-portal-8080` 有意保留运行供操作者使用；
  API PID `164252` 仅监听 `127.0.0.1:5000`，Vite PID `29720`
  仅监听 `127.0.0.1:8080`。启动日志确认 `Native portal ready`，
  默认审批模式、PAT 和 Azure worker 关闭。
- 本轮实际就绪检查退出 0：直接 API 与经 Vite 代理的 `/api/health`
  均返回 200/`ok`，`X-Copilot-Native-Run` 匹配；网站 HTML 返回 200，
  包含真实 Vite 应用入口。浏览器实际打开首页，显示中文页面和“使用 GitHub 登录”入口。
  未登录时 `/api/v1/me` 返回 401；另有 Ant Design `destroyOnClose` 弃用警告，
  未扩大范围修复已有警告。
- 尚未执行真实 GitHub 登录、申请/审批业务或 PAT/云验收，不将页面就绪当作这些业务通过。
  数据库与网站均保留运行；没有注册系统服务，重启机器后的自动启动未配置。
  Issue 仍未关联/未同步，本轮没有 Git 提交、推送或部署。

## 统一配置实施与开发验证（v0.6）

### 输入和授权

- 用户 2026-12-07 16:22 接受统一配置建议和需求，评审通过并要求开发；
  本轮表单批准最小设计及隔离验证，并同意备份模板 `.env` 后迁入原生配置。
- 同一分支 `feat/native-local-development`，基线 `fcec947` 加继承的 PAT/原生未提交改动；
  本轮内容同样未提交，不以 HEAD 代替当前产品版本。
  当前 55 个产品/测试/运行配置文件的 SHA256 清单为本轮证据目录的 `code-manifest.json`，
  不含私人配置；需求、设计、开发记录均已核实存在且非空。
- 用户已明确仅本地工作，不访问 GitHub；本轮没有注册 Issue、评论、提交或推送，
  没有重启现有服务、执行真实数据库迁移、访问真实 OAuth 或 Azure。

### 实施清单与文件

| 任务/文件 | 前置 | 实现及需求映射 |
| --- | --- | --- |
| `backend/configuration.py` | 人类确认需求、批准设计 | 统一默认值、布尔/正整数、必填/重复/未知键、PAT 依赖、身份/镜像校验；本机文件不插值；U-01/02/05/07/08。 |
| `scripts/start.py`、`scripts/native.py` | 配置契约 | 无子命令读取 `.env` 的 RUN_MODE；显式 migrate；移除 --pat；常驻 worker、组件最小环境、自有进程就绪/失败/退出；U-01/02/03/04/08/09。 |
| `backend/app.py`、`worker.py`、`azure_sandboxes.py`、`database.py` | 共享解析 | 使用一致默认值和类型规则；显式管理员；API 检查 PAT 依赖；worker/Azure 身份按认证方式检查；Azure 直接运行组件不要求 RUN_MODE。 |
| `compose.local-http.yaml`、`compose.shared.yaml`、`compose.worker.yaml`、`compose.pat-local.yaml` | 启动与运行时配置 | 完整本机栈包含 worker，配置驱动 PAT、透传 TLS、显式管理员；worker 等 API 健康，Web 等 API/worker 并检查页面和代理；启动器 --wait。 |
| `.env.example`、`.gitignore`、README | 上述实现 | 一份模板，移除旧原生模板放行；统一准备/迁移/启动及 Azure 边界，记录兼容变化和费用风险。 |
| `tests/test_native_start.py`、`tests/test_migrations.py` | 对应实现 | 保留端口、日志、失败清理和代理断言；改为配置驱动 PAT 和常驻 worker，增加两种分派、配置负例、组件隔离、模拟 Compose、worker 启动失败/运行中退出。迁移 fixture 显式指定测试管理员。 |
| 私人 `.env` 及备份 | 单独授权及冲突核查 | 历史 .env 仅为空模板；先保留 `.env.before-unified-20261207`，迁入原 `.env.native` 的全部值，仅增加 native/端口字段及更新说明。原文件不改、不删，不重生成密钥。 |

没有产品接口、模型或数据库迁移变更；没有改 Test-owned `tests/e2e`。
容器模式仍显式使用 `DATABASE_URL`，要求 `mysql:3306` 与初始化账号一致；
切换模式不自动替换地址或转移数据。普通启动不执行 Alembic；
Compose 显式迁移仅准备 MySQL 和迁移容器，不启动 worker。

### 实际命令、结果与证据

本轮工具输出的实际命令均位于当前 worktree，使用 `.venv\Scripts\python.exe`。
日志目录：[20261207-unified-config](../evidence/native-local-development/20261207-unified-config/)。

| 检查 | 结果 | 证据/说明 |
| --- | --- | --- |
| 首次定向：native_start、API、worker、migrations | 226 passed / 2 skipped / 9 warnings，67.54s，退出 0 | 初次工具输出；2 个真实 MySQL 迁移场景未提供专用空白库。 |
| 扩展：service、Azure、host、ACA 首发 | 202 passed / 3 failed / 14 skipped，248.58s，退出 1 | 首发版本锁冲突见下，不将整体标为通过。 |
| 最终定向及业务回归 | **318 passed / 10 skipped / 9 warnings，66.47s，退出 0** | `backend-regressions-02.txt`。 |
| ACA 三项失败定向留证 | 3 failed / 119 deselected，2.54s，退出 1 | `inherited-cloud-migration-failures.txt`。 |
| 配置、迁移原值和 CLI | 退出 0 | `configuration-check.json`；所有原字段值一致，统一配置合法，备份存在。`--help` 正常；Git 忽略三份私人文件。未输出秘密。 |
| `git diff --check`（本轮涉及的已跟踪代码/配置/README） | 退出 0 | 没有额外安装依赖；前端代码未变，本轮不重复构建前端。 |

最终命令：

```powershell
.\.venv\Scripts\python.exe -m pytest -q -ra -p no:cacheprovider --tb=short `
  tests\test_native_start.py tests\test_api.py tests\test_worker.py `
  tests\test_migrations.py tests\test_service.py tests\test_azure_sandboxes.py `
  tests\test_host_process.py
```

最终 10 项跳过为 2 个缺专用空白 MySQL 库的场景、8 个 Windows 不适用的 POSIX 场景，
不计为通过。9 项 Alembic 旧配置弃用警告保留。
原生生命周期验证确实运行本机 Vite、自有合成 Flask API 和模拟 worker，覆盖 PAT 开关两值、
worker 常驻、前端/worker 失败、无心跳启动失败及退出清理；不等于真实 Azure worker 验收。
Compose 调用和环境验证使用模拟命令，没有 Docker daemon 或真实 Azure 副作用。

### 失败与未验证边界

- 扩展回归中 `backend/cloud_first.py` 仍锁定 `0004_pat_credential`，
  继承的迁移脚本已包含 `0005_pat_renewal`；三项首发迁移测试在版本锁检查处失败，
  尚未执行本轮数据库连接/配置逻辑。已用 `git diff --quiet` 确认该入口和测试均未改动。
  没有改旧锁、降级当前迁移或削弱断言；后续 ACA 候选需单独评审，当前不能用于首发发布。
- 私人配置迁移前的一次只读探针未显式使用 UTF-8，读取历史中文模板时发生解码错误。
  当次没有复制文件；改为 UTF-8 后重新核对模板无差异才迁移，最终逐字段校验原值一致。
- README 首次大补丁因上下文不匹配失败，随后只读相关段落并重做成功，不保留双套活动启动说明。
- 当前没有 Docker 命令，未执行真实 Compose 渲染/构建/烟测；
  不安装或升级共享主机 Docker 来冒充验证。真实容器、专用 MySQL 门禁、真实 OAuth/PAT/云操作、
  客户端恢复和已有独立测试仍待授权及环境准备。
- 仅配置内容已迁入 `.env`，未重启当前真实平台；
  操作者后续需先停止旧实例、核对队列和目标/费用授权，再用统一命令启动。
  **PAT 关闭不等于 worker 无云副作用。**

### 下一步

开发实现及隔离回归已完成，独立 `SDLCRole_Test` 需重新建立后端门禁，
补真实容器与独占 MySQL，验证两种模式的 PAT 开/关页面、权限及失败提示和既有 Web 回归。
旧 ACA 首发冲突单独处理；未经授权不重启、操作云、发布或宣称真实业务验收通过。

## 候选完整性复核（v0.7，2026-12-08）

### 范围和当前结论

- 用户要求检查是否完整实现，完整后准备提交并申请合并 main，供同事下载测试。
  本轮先复核整个候选而非只看最后一轮配置改动；没有直接合并、部署或真实云执行授权。
- 当前分支仍为 `feat/native-local-development`，HEAD 为 `fcec947` 加未提交的 PAT、
  原生入口及统一配置改动。对比上轮 `code-manifest.json` 的 55 个产品/测试/运行配置文件，
  内容无变化，旧证据可作版本线索，但不替代本轮实际复验。
- 复核发现下列阻塞；暂不创建 Git 提交、推送分支或申请 main 合并，不把失败候选描述为就绪。
  未重启现有平台、未操作私人数据库或 Azure、未修改产品代码或私人配置。

### 确认的问题

| 标识 | 严重度 | 证据及影响 | 后续动作 |
| --- | --- | --- | --- |
| C-01 | P1 | `backend/configuration.py:171-176` 清除 `DOCKER_CONTEXT`、`DOCKER_HOST`、`COMPOSE_PROJECT_NAME`，`scripts/start.py:19` 用该环境执行 Compose。合成配置/mock 子进程复现：三个显式选择均未传到 Compose。操作者选择获准 daemon/context/project 后，启动/迁移可能改用不同默认目标。 | Dev 区分应用配置隔离与容器控制面参数，保留或显式核验获准目标/项目，增加对应回归；不在共享 daemon 上直接试错。 |
| C-02 | P1 | `backend/cloud_first.py:20/57` 锁定 `0004_pat_credential`，而本候选新增 `migrations/versions/0005_pat_renewal.py:6`。主线基线仅有 0001～0004；因此此前三项 ACA 首发测试失败虽继承自导入快照，**相对本次 main 候选仍属于回归，不能作为无关失败排除**。首发显式迁移在建库前即拒绝候选。 | 在保留候选版本审核、空库保护及明确迁移语义的前提下，评审并同步首发契约和测试；不能只删守卫或把三个测试跳过。 |
| C-03 | 未完成需求 | `docs/requirements/req-sandbox-pat-renewal.md:11` 明确记录用户要求直接 CLI 检查尚待替换；`backend/copilot_model_probe.py:61/72` 仍以 headless stdio JSON-RPC `models.list` 执行。没有直接 CLI 改造或目标等价性验收证据。 | 完成该已导入需求及验证，或取得明确范围调整；不能只改完成状态文字。 |
| C-04 | 验证缺口 | 真实容器烟测、当前版本独占 MySQL 门禁、独立 Web 专项/必跑回归和真实 PAT 目标验收未全部闭环。历史模拟结果、页面可访问及用户“初步测试通过”不自动等于这些门禁通过。 | 独立 Test 按后端门禁、应用核验、专项和回归顺序执行；环境缺失单独列阻塞，不计通过。 |

容器上下文复现和 55 文件版本一致性结果保存于
[`configuration-context-reproduction.json`](../evidence/native-local-development/20261208-candidate-check/configuration-context-reproduction.json)；
复现仅使用合成配置、临时目录和 mocked subprocess，无 Docker/网络副作用。
本轮针对已跟踪候选代码/配置的 `git diff --check` 退出 0，但格式通过不代表功能完整。

### 独立验证与交付

本轮独立 `SDLCRole_Test` 已完成根目录后端测试门禁及前端构建：

| 检查 | 实际结果 |
| --- | --- |
| 全部 13 个根目录后端测试文件，一次 pytest | **502 passed / 3 failed / 16 skipped，退出码 1**；三项 ACA 首发迁移回归再次复现。 |
| 前端生产构建 | **通过，退出码 0**；保留大包警告。构建不是 Web E2E。 |
| Docker 与真实容器烟测 | Docker 命令缺失，烟测阻塞；没有安装或操作共享 daemon。 |
| 独占 MySQL 迁移门禁 | 缺少两个专用空白测试库连接串，2 项跳过；不使用私人业务库代替。 |
| Web 专项和回归 | 后端门禁失败后未进入，不能计通过。 |

16 项跳过还包括 6 项未配置容器 Nginx 集成镜像和 8 项 Windows 不适用的 POSIX 场景。
独立输入/运行后哈希比较确认产品、测试和运行配置未变。
报告见 [`test-native-local-development.md`](../testing/test-native-local-development.md)，
运行日志位于 [20261208-candidate-check](../evidence/native-local-development/20261208-candidate-check/)。
未改断言、删守卫或跳过三项失败来制造通过；未执行 Git 提交、推送、PR 或部署。
**最终结论：未完整实现，独立技术门禁失败，暂缓 main 合并候选。**
C-01～C-03 修复/范围闭环并重新独立复验前，不按用户的条件授权执行提交和合并申请。

## 本机容器入口定向修复（v0.8，2026-12-08）

### 输入、授权及范围

- 用户于 11:10:21 明确区分两个问题：“首先本机容易入口缺陷，请修补”；
  Azure 应用变化后的自动化发布留待后续专门完善。本轮仅修复 C-01，
  不改 ACA 首发迁移、Azure 发布、PAT 业务或数据库结构，不把范围拆分当作 C-02 已修复。
- 适用 U-01/06/09 和已批准设计的配置隔离、明确目标及自有资源边界。
  这是恢复容器客户端选择的局部纠错，不新增运行模式或业务契约。
- 保留当前分支及既有未提交内容；不读改私人 `.env`，不重启网站、连接私人数据库、
  操作真实 Docker/Azure、安装 Docker、提交、推送或创建 PR。
  Issue 未关联，沿用已有本地工作限制，未访问或同步 GitHub。

### 实施及回归

| 步骤 | 前置 | 内容/状态 |
| --- | --- | --- |
| 增补回归 | C-01 复现及本轮修复授权 | 在既有 Compose 启动/迁移测试中加入默认、显式 context、TLS host 三组；修复前 4 failed / 3 passed / 46 deselected，失败均为显式目标未传递。 |
| 修复启动器 | 回归确认失败 | 仅 `scripts/start.py:run_container` 合并父进程 `DOCKER_*` 与 `COMPOSE_PROJECT_NAME`；保留 context 的配置目录和 host 的 TLS 设置，不重写 Docker 自身优先级。 |
| 保持隔离 | 启动器修改 | `base_environment` 和业务组件隔离保持不变；其他 `COMPOSE_*` 仍剔除，应用参数仍由已校验文件提供。README 说明客户端参数和应用配置的边界。 |
| 定向验证 | 上述修改 | 整个 `tests/test_native_start.py`：**53 passed，18.81 秒，退出码 0**，含 native 生命周期、显式迁移、Compose 失败不删资源及组件隔离；不以模拟测试宣称真实容器烟测通过。 |

测试覆盖两条容器执行路径的所有子调用，明确断言 `DOCKER_CONTEXT`/`DOCKER_CONFIG`
或 `DOCKER_HOST`/`DOCKER_TLS_VERIFY`/`DOCKER_CERT_PATH` 及项目名原值传递；
默认未指定时不人为生成目标。仍断言 `COMPOSE_FILE`、`COMPOSE_PROFILES`、
`COMPOSE_ENV_FILES` 不透传，终端 PAT 不覆盖文件；API/worker/native migration 不接收 Docker 参数。
本轮只进行开发侧验证，不修改既有独立 Test 报告或把其失败结论覆盖为通过。

验证命令（当前 HEAD `fcec947` 加本地候选及本次修复，不是已提交版本）：

```powershell
.\.venv\Scripts\python.exe -m pytest -q -ra --tb=short -p no:cacheprovider tests\test_native_start.py
```

完整输出见 [native-start-regressions.log](../evidence/native-local-development/20261208-container-entry-fix/native-start-regressions.log)。
本轮目标文件 `git diff --check` 退出 0。仅修改 Python 启动器、既有启动测试、README
和本开发记录；未改业务组件或前端，因此没有重复前端构建或全量后端套件。
真实 Docker 仍不可用，容器构建和整站烟测未执行；53 项通过中 Compose 为模拟调用，
native 生命周期使用真实 Vite、自有合成 API 及模拟 worker。
C-01 的开发侧修复完成；C-02～C-04 和整个候选的独立复验状态不因本次局部回归自动改变。
后续 Azure 自动化发布为用户明确留待另行完善的工作，本轮不实现或发布。

## 历史联合交付与剩余门禁（v0.5 及以前）

- 实际内容是 `main/fcec947` 加同步 PAT 快照和本轮原生改动，尚未提交；
  当前产品/测试哈希清单见 `code-manifest.txt`，不以 HEAD 冒充产品内容。
- 原生整站在真实本机 MySQL 验证可运行，不依赖 Docker。默认不开 PAT，真实登录需要操作者自己的 OAuth App；
  本轮只有 OAuth 启动重定向及合成 JWT 会话，不声称真实 GitHub 用户登录通过。
- PAT API/worker/迁移的联合自动化回归使用合成 Azure/CLI；真实 ADC 轮换、模型列表、
  客户端恢复和 30分钟暂停尚未验证。**同步的直接 CLI 检查要求仍未完成**，不将协议式探针视为已替换。
- 下一步手动交 SDLCRole_Test：独立重建后端/本机 MySQL门禁，然后维护并执行 PAT 更新按钮/弹窗、
  清空/关闭/重入、失败/未知、管理员边界、中英文及既有 Web 回归；本轮没有改其 `tests/e2e` 资产。
- 用户的“完成后一起推送 main”作为最终交付授权保留，但当前缺独立 Test、受影响 PAT 要求闭环及真实业务接受，
  因而没有提前提交、推送 main、创建/合并 PR 或部署。不把本开发记录当成自然人验收或发布审批。
- 原生需求 Issue 仍待登记/同步，现有 #4 对应的导入阶段也未写新评论；当前 MCP 没有写工具，
  不改用未经授权的等效路径、不伪造登记/阶段评论成功。
