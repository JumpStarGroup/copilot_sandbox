# 原生本地整站开发：最小技术方案

- 任务：`native-local-development`；版本：v0.2（统一配置增补已批准）；日期：2026-12-07；Issue 未关联，本轮按用户要求仅本地。
- 基线：`main` / `fcec947`；工作分支：`feat/native-local-development`。
- 输入：[已确认需求](../requirements/req-native-local-development.md)及用户直接开发授权。
- 状态：用户本轮表单明确“批准该方案，继续实现和隔离开发验证”。11:58:37 又授权先同步 PAT 分支最新修改再共同验证；不引入新的业务分层或改变已批准 PAT 接口/迁移语义。

## 实现边界

1. 保留 `scripts/start.py frontend`、`local-http`；新增 `native` 原生整站和 `native-migrate` 显式 Alembic 入口。
2. 使用 `python-dotenv` 读取独立 `.env.native`，不加载既有 `.env`；不插值共享环境中的秘密。数据库必须是 `mysql+pymysql` 与 loopback 主机，开发库由操作者准备。
3. 默认网站 `http://127.0.0.1:8080`、API `127.0.0.1:5000`，允许显式选择端口；派生网站 origin 和 Vite 代理，不依赖残留环境配置。OAuth 回调使用同一网站 origin。
4. API 使用现有 Flask 工厂及 Werkzeug 本机开发服务器，由入口进程持有服务线程，保留数据库/schema/权限门禁，关闭 debugger/reloader；仅前端 HMR。开发服务器不得用于测试环境部署或生产。
5. 默认强制审批模式并关闭 PAT，不启动 worker；显式 `--pat` 使用同步后的 PAT 激活/更新与独立 worker，要求原生配置明确开启相应 PAT 门禁和提供现有 Azure/镜像设置。不调用 Azure 预检 API；先核验 API/前端就绪，再启动可产生真实副作用的 worker。
6. 仅管理本轮启动的 API、Vite 和可选 worker；使用独立临时 heartbeat 与本轮子进程，避免 Windows `/tmp` 或共享 heartbeat。检查端口/进程/健康就绪，任何子进程失败终止本轮会话并清理；不启动或停止 MySQL。
7. API 访问日志去掉查询参数，原生 Vite 代理失败日志脱敏；前端不接收后端秘密。配置/启动错误不得输出秘密或伪造成功。
8. `native-migrate` 单独显式迁移，不由普通启动自动调用，不允许 schema fallback。文档要求指定独占开发库及已有数据先备份/获准。

## 验证与风险

- 新增定向启动测试覆盖独立配置、残留门禁、MySQL/origin/端口、无云默认模式、显式 PAT、就绪失败/退出清理和日志脱敏；原 API/迁移定向回归与前端构建。
- 真实 MySQL/OAuth/PAT 验收需要操作者提供独立目标及授权；不使用共享 `.env` 或已有数据库完成烟测。
- 文档区分合成服务器测试、真实应用/schema 测试与真实账号/云验证。开发完成后手动交独立 Test，不自动切换角色。
- 当前 MCP 无 Issue 写工具，登记/阶段评论保持待同步，不扩大 Git/云权限。

## 统一配置最小设计（v0.2）

### 输入与批准边界

- 用户于 2026-12-07 16:22 明确接受统一配置建议和需求文档，评审通过并要求开发实现。
  随后通过本轮表单明确“批准上述最小技术方案，继续开发和隔离验证”，
  并允许备份模板 `.env` 后迁入原生配置。本节为已批准实现边界；上文 v0.1 保留历史依据。
- 本轮仅在当前分支本地实施和隔离验证；不访问 GitHub、不操作真实 Azure、不重启现有服务，
  不迁移真实业务库、不提交或推送。云部署不作为本机容器模式启动器的执行目标。

### 配置、入口与组件

1. 一份私人 `.env` 和一份 `.env.example`。新增共享后端配置模块处理默认值、布尔值、
   正整数、PAT 依赖、CPU/内存配对、Azure 身份/目标及必要字段校验。
   本机配置严格解析，不插值或继承终端中的应用配置；重复键/未知键明确报错，不输出值。
2. `python scripts\start.py` 读取 `RUN_MODE=native|container`，缺失/非法报错；
   `python scripts\start.py migrate` 显式迁移所选模式。保留纯前端测试入口；
   旧本机模式命令仅作为带提示的兼容入口，必须与文件中的模式一致。
   删除 `--pat`；不保留审批模式作为完整启动路径。
3. 保留显式 `DATABASE_URL`，不改数据库目标、不自动迁移数据。native 仅允许本机 loopback；
   container 仅允许本机 Compose 的 `mysql:3306`，且连接串与 `MYSQL_DATABASE`、
   `MYSQL_USER`、`MYSQL_PASSWORD` 一致；容器初始化还要求非空 root 密码。
   已有卷的密码不会由配置文件自动轮换。
4. `WEB_PORT`（默认 8080）和 `API_PORT`（默认 5000）在文件配置；
   网站 origin 缺失时按本机 HTTP/WEB_PORT 派生，显式配置与入口冲突时报错而非覆盖。
   本机仅 loopback HTTP，Cookie 必须与之匹配。TLS/HTTPS 部署入口不由本轮扩展。
5. 本机两种完整模式始终启动 worker。PAT 两开关默认 false，按文件生效；
   更新开启而激活关闭时报错。Azure auth 默认 `client_secret`；
   身份字段按认证方式必填，目标和镜像始终必填。
   关闭 PAT 不取消历史任务；启动 worker 的真实目标/费用操作授权仍单独核对。
6. API/worker/迁移/前端分别只接收所需配置；worker 不接收网站签名/OAuth secret。
   前端沿用隔离 envDir 和 OAuth 查询日志脱敏。API、Vite、worker 全部就绪才报启动成功；
   任一自有子进程退出均清理本轮进程，绝不停止 MySQL 或接管已有服务。
7. Compose 本机 HTTP 栈包含 MySQL、API、worker、Web；PAT 叠加文件不再硬编码开启。
   启动器把已校验/归一化的环境传给 Compose，禁用其默认 `.env` 再次读取；
   `--wait` 检查服务健康。迁移独立，普通启动不自动迁移；失败明确报告可能残留的容器，
   不自动 `down`、删卷或影响其他项目。
8. Azure 直接运行 API/worker，不读取本机 `.env` 或 `RUN_MODE`；
   可复用相同默认值/基本类型规则，但不依赖本机模式和 Compose 初始化字段。
   不改 Bicep、身份授权或 ACA 发布行为。

### 空值、私人配置迁移与验证

- 必填项缺失/空值报错；可选项缺失/空值使用默认或保持可选为空；
  非空非法值报错，不回退。原密钥不重生成，日志不输出配置值或凭据。
- 本轮已只读核实现有 `.env` 与旧模板逐字节相同，没有已填凭据。
  获准后先保存受 Git 忽略的原 `.env` 备份，再把 `.env.native` 的原值完整保留迁到 `.env`，
  仅追加本机运行字段；不删除或改写原 `.env.native`，后续启动不再读取它。
  若实际迁移前任一文件变化或出现不同非空有效配置，立即停止并确认，不强行覆盖。
- 用合成配置覆盖两种模式、缺失 RUN_MODE、空值/非法值、PAT 门禁、身份必填和最小环境；
  用模拟 Compose 调用验证归一化输入及显式迁移，不对共享 Docker daemon 操作。
  真实 Vite/自有合成 API/模拟 worker 验证常驻、代理就绪、失败和退出；
  运行受影响 API/worker/数据库测试。没有 Docker 时明确记录未执行真实容器烟测。
- 本次不改数据模型、接口契约或数据库迁移；独立 Test、真实 OAuth/PAT/云验证及部署另行执行。
