# Azure 部署计划

> Status: Approved
> 修订：r23。新环境 Azure CLI 首发入口已本地实现；新目标的 ARM what-if、资源创建和云端验证尚未运行。原 PoC 仍以 r22 的 cm6 测试为准；增量发布和 GitHub Actions 后置，整体未 Validated。

## 1. 项目与输入

- 模式：MODERNIZE，将本机 Docker Compose 平台迁移到 Azure Container Apps。
- 工作目录：`C:\source\copilot_sandbox`。
- 工作分支：`feat/aca-cloud-deployment`，基线提交 `790e13e`。
- 关联 Issue：[DevOps-zhuang/copilot_sandbox#1](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1)；由用户提交创建表单，已通过 MCP 核验开放状态及正文范围。
- 阶段同步：[需求整理与方案初稿评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7184796112)；MCP 返回评论 ID `7184796112`，本机已记录。
- r2 增量同步：[架构实现取舍评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7184847815)；MCP 返回评论 ID `7184847815`，本机已记录。
- r3 增量同步：[worker 维护机制评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185114807)；MCP 返回评论 ID `7185114807`，本机已记录。
- 需求：[云部署需求](../docs/requirements/req-aca-cloud-deployment.md)。
- 详细方案：[云部署方案初稿](../docs/design/design-aca-cloud-deployment.md)。详细阶段产物以本机 `docs` 为准，本文件维护 Azure 准备流程状态。

## 2. 已确认约束

| 项目 | 决定 |
| --- | --- |
| 环境定位 | 受控 PoC；少量用户、低并发 |
| 成本 | 优先低成本；月预算和具体 SKU 部署前确认 |
| Azure Subscription | 用户确认 ME-MngEnvMCAP185051-junqianz-1（66891254-8e6d-4508-8f5d-ff450c6f7194），只读核验 Enabled；不修改机器默认订阅 |
| Azure Location | 用户确认 southeastasia；已核对已创建 MySQL 的实际 SKU；后续资源配额未验证 |
| Sandbox Group | 使用独立测试 Group；实际订阅、区域、镜像和授权待确认 |
| 数据 | 云端新建空库，本机数据库、服务和既有 Sandbox 不动 |
| 功能 | 保留现有网站、PAT 激活和资源生命周期功能；不开放未验证的 Device Flow |
| 网站 | ACA 默认域名和平台 TLS；不上传网站证书；所有 GitHub 账号可登录，管理员审批资源申请 |
| 门禁 | PR 审批并合并 main，随后还需要 GitHub Environment 发布审批 |
| 发布更新 | 接受短维护窗口；暂停新的变更，drain 在途任务，显式迁移后更新；具体时限待设计 |
| drain / 超时 | 当前执行阶段最多等待 600 秒；超时失败并保持维护，人类核查/对账后明确恢复，不自动强杀接管 |
| 数据库鉴权 | 独立业务账户和迁移 DDL 账户，连接串存各自 App/Job 的 ACA 原生 Secrets，经 secretRef 注入；不再依赖 Key Vault |
| 首次启动 | 迁移、身份及配置前置检查完成后，直接启用完整现有功能，含 PAT 和 worker；不先部署审批-only 模式 |
| 本轮授权 | 已批准 r3；开发就绪检查后本地实现与验证、维护本机产物和 Issue 阶段评论；指定订阅仅只读 |

第一批基础资源、第二批 MySQL 由用户执行创建。助手仅获准本地工作与 Azure 只读核对；未获准代为执行 Azure 写入、Git 发布或仓库设置变更。

本轮 `az account show` 核验指定订阅成功；最初 `az account list-locations --subscription ...` 因该子命令不支持参数而失败，随后改用显式订阅路径的 ARM REST locations 只读请求核验成功，没有切换全局默认值。Microsoft.App 为 Registered，Environment/Apps/Jobs 支持 Southeast Asia；Microsoft.DBforMySQL 为 NotRegistered，Flexible Server 支持该区域。provider 未注册是资源创建前置项，不阻塞本地开发。本轮未验证费用或实际部署配额。

## 3. 组件与 Azure 映射

| 组件 | 当前技术 | 目标 |
| --- | --- | --- |
| web | React/Vite、Nginx | 外部 HTTPS 入口 ACA；容器内 HTTP |
| api | Flask/Gunicorn | 同一环境内的内部入口 ACA |
| worker | Python、数据库任务租约 | 无入口 ACA；初期常驻一个副本 |
| database | MySQL 8.4、SQLAlchemy/PyMySQL | Azure Database for MySQL Flexible Server；私网、TLS |
| migration | Alembic | 同一 ACA 环境内的 Manual Job |
| 镜像 | 现有两个 Dockerfile | ACR；不可变 SHA 标签和 digest |
| 基础服务 | 云端 IaC/Actions 部分准备 | VNet、Managed Identity、Log Analytics；已有 Key Vault 不再使用，不自动删除 |

各应用独立身份；网站承载平台的 ACA 环境与受管理的 Sandbox Group 是不同资源。

## 4. Recipe

### LeafySeaDragon 本地候选（2026-12-04）

- 仅替换 ACA web 的官方 NGINX 基础镜像为稳定版 1.30.8 并固定 OCI digest；保留现有入口、HTTP/1.1、容器 DNS 和上游 TLS 验证。不改变本机 Compose、API、worker、数据库或基础设施。
- 本地执行 Linux/amd64 镜像构建、NGINX 包版本及配置核验和现有 TLS/DNS 回归。用户要求继续实施本地候选，不等于为真实环境批准发布。
- 发布需采用获准的仅 web 更新流程（ACR 不可变候选及现有 ACA 的 revision 更新，不重跑首发）。独立验证、内部指引、API 504 基线、业务接受与环境批准仍待确认。本地结果不改变此计划的全局状态，也不证明告警闭环。

r3 的 Bicep + Azure CLI 方向保留；按本轮用户要求，第一批提供直接 Azure CLI 的 PowerShell 脚本，不依赖尚未生成的应用模板。基础设施首次创建与日常镜像发布分离，不引入 azd/Terraform；本机 Compose 保留。

### r5 第一批基础资源

脚本交付及验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185692919)，ID `7185692919`，不代表实际资源创建。

用户表单确认：前缀 `sandbox`；同意先创建独立资源组、ACR Basic、Log Analytics 30 天、Key Vault、全新 VNet/子网及 Consumption workload profile ACA Environment，接受可能的资源费用；MySQL、身份权限和应用随后单独操作。确认全新 VNet `10.42.0.0/16`、ACA 子网 `10.42.0.0/23`，MySQL 预留 `10.42.2.0/24`。

授权仅提供由用户执行的脚本；助手未获代执行云端写入许可。脚本创建模式按需注册这批服务 provider，不注册 MySQL，不创建应用/Job/Sandbox Group、不写秘密或 RBAC，不修改默认订阅或已有资源组；冲突和任何错误停止，无自动清理/重试。

- 脚本：[New-AcaFoundation.ps1](../scripts/azure/New-AcaFoundation.ps1)；默认只读预检，`-Create` 才创建。
- 日志采用 Azure Monitor destination + diagnostic settings 路由到本批 Log Analytics，不读取/传递 workspace shared keys。依据：[ACA 日志选项](https://learn.microsoft.com/en-us/azure/container-apps/log-options)。
- Workload profile 环境的 ACA 子网委派给 `Microsoft.App/environments`；这是支持 Consumption profile 的新式环境，不是旧 Consumption-only 环境。依据：[VNet 要求](https://learn.microsoft.com/en-us/azure/container-apps/custom-virtual-networks)。
- Key Vault 为空、RBAC 开启，无自动新授予权限；soft-delete 保留 90 天，尚未启用不可逆的 purge protection，存储真实秘密前须复核。MySQL 子网仅预留，不委派。
- 本轮只读 provider：App/Network/OperationalInsights/Insights Registered，ContainerRegistry/KeyVault NotRegistered；用户运行创建模式时注册。区域服务元数据不代表费用、写权限、policy 或配额已通过。

## 5. 执行清单

### r6 第二批数据库准备

本轮脚本交付与验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7186164997)，ID `7186164997`，真实 MySQL 创建仍等待用户运行。

用户在本轮表单回应“采纳你的意见，唯一的区别是书库存储可以小一点，我们当前是poc,数据不会超过5G”。采用 MySQL 8.4、Burstable Standard_B1ms（1 vCore/2 GiB），将提议的 32 GiB 降为服务最低 20 GiB，不误写成支持 5 GiB；关闭自动增长、HA 和跨区域备份，备份保留 7 天。费用未报价，无固定预算上限承诺。

- 新建私网 MySQL server 和空 `sandbox` 数据库；只委派已获准的空 MySQL 子网，创建本任务私有 DNS zone 并链接既有独立 VNet，不修改 ACA 子网。
- 注册 MySQL provider 属于用户脚本的创建模式；默认预检和助手调用只读。第二批不创建业务/迁移账户、身份、角色或 secret，不启用 Key Vault purge protection，不运行 Alembic 或应用。
- 使用本机 Bicep + Azure CLI；管理员密码为 secure 参数，由 Azure CLI 原生提示输入，不传进 argv、不写参数文件、不输出密码。运行时账户/迁移账户仍后续由隔离环境内 Job 完成，不把服务器管理员配置为应用账户。
- 创建命令先进行 ARM provider 级 what-if，展示 ResourceIdOnly，并等待用户确认；不使用 Complete 模式、`--yes` 或跳过检查。子网委派在数据库模板预检前执行；后续拒绝或失败时可能保留委派/部分新建资源，不自动回退。
- 已只读核验 ACA Environment Succeeded/Consumption、MySQL 子网空且未委派、Key Vault RBAC/90 天软删除且 purge protection 未开启；未因这些状态宣称应用、SQL/TLS连接或整个平台验收完成。
- 东南亚 capabilities 的 8.4/Burstable 包含 B1ms；storage minStorageSize=20480 MiB（20 GiB）。依据：[服务规格](https://learn.microsoft.com/en-us/azure/mysql/flexible-server/concepts-service-tiers-storage)、[私网及委派](https://learn.microsoft.com/en-us/azure/mysql/flexible-server/concepts-networking-vnet)、[ARM schema](https://learn.microsoft.com/en-us/azure/templates/microsoft.dbformysql/2024-12-30/flexibleservers)。

### r7 现有 NSG 保留批准

批准和脚本验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7248972109)，ID `7248972109`。

2026-11-29 只读核验 MySQL/DNS 尚未创建，MySQL 子网已委派并关联 `vnet-sandbox-sea-mysql-nsg-southeastasia`。该 NSG Succeeded、有本任务标签、仅关联 MySQL 子网，无自定义规则；默认规则允许 VNet 内通信/出站。活动日志仅核验创建时间与结果，未读取操作者身份，不以标签推定所有权。

人类表单确认“确认该 NSG 可用于本任务；保留并按上述方式调整脚本”。增加显式 `-UseReviewedMysqlNsg`：仅接受固定 NSG ID、task/project/environment 标签、唯一 MySQL 子网关联、Succeeded 且无自定义规则，其他 NSG/规则/占用仍停止；不删除、不修改规则、不绕过保护。已存在正确的 MySQL 委派不重复写入。真实建库仍由用户 `-Create` 执行。

### r8 第二批资源创建完成（管理面）

用户运行建库脚本并获 `Ready`。2026-11-30 只读复核 ARM 部署为 `Succeeded`，MySQL 8.4 / `Standard_B1ms` / 20 GiB、自动增长和 HA 关闭、备份保留 7 天且无跨区备份，公网关闭、`require_secure_transport=ON`。`sandbox` 数据库存在，私有 DNS 链接 `Completed`，MySQL 子网仍保留委派与已审核 NSG。目标资源组没有 Container Apps 或 Jobs。无需重跑建库脚本。

此节点仅验证资源和配置，不代表 ACA 内 DNS 解析、证书及主机名验证、SQL 登录或迁移通过。下一批待确认初始化 Job、独立的业务/迁移账户与最小权限、Key Vault 凭据及读取身份；不使用服务器管理员作为应用账户。

### 初始化准备（2026-11-30）

用户确认继续自行执行脚本、持有管理员密码，并同意存放真实密钥前启用 Key Vault purge protection；启用后不可关闭。助手仍不代为执行 Azure 写入。只读复核现有 Vault 的 RBAC 已启用、软删除保留 90 天，purge protection 尚未显示启用；尚未变更或存入密钥。用户另行确认接受将管理员密码临时存入 Key Vault 供初始化 Job 使用，成功后移除 Job 引用并删除该临时秘密；秘密在 90 天软删除期内仍可由有权主体恢复。具体初始化和失败恢复方案与脚本仍待完成。

用户随后执行启用操作并报告成功；2026-11-30 只读 `az keyvault show` 核实 `enablePurgeProtection=true`、RBAC 启用、保留 90 天。尚未上传秘密或初始化数据库。

计划使用同 ACA 环境的手动 Job 验证私网 DNS、证书/主机名、SQL 和分离账户权限，再使用候选后端镜像显式迁移。Job 的启动权限可能允许通过覆写执行模板访问该 Job 的秘密和可用身份；需限制主体、固定镜像并在准备好前停止。相关 worker 协议尚未实现、最终迁移版本及发布候选未冻结，本项不等于已获准部署应用。

### r10 初始化实现及权限调整

阶段更正评论：[Issue #1](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272729691)，ID `7272729691`；本次使用 gh CLI 而非规定的 GitHub MCP，流程偏差已在 Dev 记录说明。

新增 `infra/mysql-bootstrap` 独立小镜像、`scripts/azure/Initialize-AcaMySql.ps1` 及聚焦测试。初始化 Job 固定 digest、手动执行、零自动重试；只建 schema 级 DML 与迁移 DDL/DML 用户，强制系统 CA + TLS 1.2+ 验证。Job 专用身份仅获固定三项 Key Vault secret 的 Secrets User 和 ACR AcrPull；无需读取密钥值的管理面检查已就绪。

历史只读调用 `az keyvault secret list` 因缺少 `Microsoft.KeyVault/vaults/secrets/readMetadata/action` 返回 ForbiddenByRbac；助手未读取任何秘密值。该数据面权限不再是脚本前置条件：脚本不读取秘密 metadata/value，改用三个固定无版本 URI，并要求 `-Prepare` 和 `-Run` 都带 `-ConfirmSecretsReady`，由用户确认获授权操作者已创建且启用秘密。建议不要为执行脚本的主体额外授予 `Key Vault Secrets Officer`；如用户需要自行管理秘密，可由组织授权者按专用 Vault 范围授予。该角色会管理该 Vault 全部秘密。

调用者仍需具备本批 ACR build 与创建定范围 role assignment 等管理面权限；尚未核验这些权限。用户尚未确认三个秘密已创建，Job、身份、角色、镜像构建与 SQL 初始化均未执行。不要带确认开关运行 `-Prepare`，直到授权秘密操作者完成创建并确认。

本机验证：聚焦测试 18 passed；Python、PowerShell AST 通过；MySQL ARM GET 核对 server Ready/private 和强制 TLS ON。测试未调用 Azure 写入，未验证真实 VNet 内 DNS/TLS/SQL。`Status` 仍为 `Approved`，不标记 Validated。

### r11 ACA 原生 Secrets（本地实现完成）

2026-12-01 用户明确说明组织策略使 Key Vault 无法使用，要求测试系统使用 ACA Secrets 并继续实现；此决定替代 r10 的 Key Vault 方案，不重新申请同一变更授权。保留已确认订阅/区域及用户执行云端写入的边界。

1. 初始化脚本移除所有 Key Vault 查询、引用和 Secrets User 角色。专用身份只用于 ACR 镜像拉取。
2. 新增独立 Job Bicep：三项 `@secure()` 参数在用户本机执行 `-Prepare` 时由 Azure CLI 隐藏提示输入，直接成为 Job 的原生 Secrets；不传秘密 argv、不写明文参数文件、不输出秘密。ARM what-if 只显示资源 ID，用户确认后才部署 Job。
3. Job 环境变量只用 `secretRef`，继续固定 digest、Manual、并行/完成数 1、重试 0、300 秒 timeout。`-Run -ConfirmSecretsReady` 先核验原生秘密名称与引用及无执行历史，再单次启动；不调用 listSecrets。
4. ACA Secrets 按 App/Job 隔离，后续 API/worker 需各自配置相同的应用连接串，迁移 Job 单独配置迁移连接串；不会从初始化 Job 自动共享。管理员凭据只进入一次性 Job，成功后的清理由用户确认，不自动删除已有 Vault 或资源。
5. 本地验证包含模拟 Prepare/Run/失败保护、模板 secureString/secretRef、Bicep 编译与 PowerShell AST；云端组织策略及真实写权限以用户执行结果为准。实施前既有记录显示 MySQL Stopped；本轮实际只读预检及 ARM 再读取已为 Ready/public Disabled、TLS ON。助手没有执行启动或其他写入，不据此宣称 SQL 已验证。

本轮只修改秘密配置与直接相关文档/测试；不扩展到未完成的 worker 协议和应用部署。Bicep 编译及 32 项聚焦测试通过（含 secure 参数、原生 secretRef、无 Key Vault 调用、可见 what-if 与拒绝/失败停止）。`Status` 保持 `Approved`，不将局部脚本验证当作完整发布验证。未执行镜像构建、角色/Job 创建、秘密写入、SQL 或迁移。

已通过 GitHub MCP 同步：[实施与验证评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7299997749)，ID `7299997749`。

### r12 初始化 Job 已创建与查询恢复

用户执行 `-Prepare` 后返回 Windows 查询解析错误，不是 ARM 部署失败。只读复核 `mysql-bootstrap-first` Succeeded（`2026-12-01T05:02:33.877906+00:00`），`job-mysql-bootstrap` Succeeded/Manual，三个原生 Secrets 和 secretRef 正确，执行历史为空。过程中的 Failed/Schedule 观察不再代表当前状态。

实际 `az.cmd` 在条件块内转发 `%*`，无空格查询中的 `length(...)` 会被 cmd.exe 解析。先在原生条件块启动器复现，再将查询改为容器名称投影并由 PowerShell 严格校验单容器。无参数模式复用已有 Job 的完整运行前校验，返回前不启动 Job；README 明确已有资源不可重跑 Prepare。没有修改模板、读取秘密值或执行云端写入。

Windows PowerShell 5 与 PowerShell 7 的原生 `.cmd` 回归、原有 bootstrap/资源脚本及容器边界共 39 项通过。真实 Windows PowerShell 调用脚本无参数预检，已核验现有 Job、固定镜像 digest、ACR 拉取权限及无执行历史。下一步由用户单次执行 `-Run -ConfirmSecretsReady`，不重新准备或配置秘密。数据库账户/SQL/TLS 数据面、Alembic 和应用仍未验证；不把局部修复升级为整体 Validated。

已通过 GitHub MCP 同步：[修复与只读核验评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301519806)，ID `7301519806`。

### r13 首次初始化执行失败与受限恢复

用户运行 Run 后产生唯一执行 `job-mysql-bootstrap-272qnuc`，开始于 `2026-12-01T05:13:55+00:00`，状态 Failed；Job 本体 Succeeded/Manual、MySQL Ready/private。只读容器日志经固定消息允许列表筛选，确认错误为 `The application and migration credentials must be distinct.`；未打印原始日志或秘密值。

审核的初始化代码在任何数据库连接/SQL 之前校验两个连接串的密码独立性。本次失败尚未执行账号创建，可以由用户只修改现有 Job 的 `mysql-migration-database-url` 密码，保留其他连接字段并私下保存新值，然后手动启动同一 Job 一次。此恢复只针对该明确的连接前失败；不删除历史、不重跑 Prepare、不弱化 Run 的既有执行保护，其他或未知失败仍停止核查。

本轮只更新 README 和阶段记录；没有代码/模板变更、云端写入、秘密值读取或 SQL 验证。等待用户完成秘密配置修正及恢复执行后再核验新结果，不能据诊断宣称初始化或网站部署完成。

已通过 GitHub MCP 同步：[首次执行失败诊断](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301639638)，ID `7301639638`。

### r14 账号初始化与 TLS 验证完成

用户在门户手动恢复后，新执行 `job-mysql-bootstrap-5uwseeu` 为 Succeeded，`2026-12-01T05:21:00Z` 至 `05:21:27Z`，耗时 27 秒。助手只读核验执行列表及指定容器日志，命中固定成功消息 `Database TLS verified; application and migration accounts created and verified.`；两个命令退出码均为 0，未打印秘密或原始日志。

依据初始化实现，本次已验证从 ACA 私网连接 MySQL、TLS、两个 schema 级分离账号的创建/授权及各自 TLS 登录。此前密码重复阻塞已解除，旧失败记录保留。不要重复初始化或删除证据；连接串由用户长期私存，后续分别配置各 App/Job Secrets。一次性 Job 和管理员 Secret 的清理由获授权操作者另行执行，不自动删除。

本次未执行 Alembic、创建业务表或部署网站。worker/API 控制协议、最终候选及迁移、独立测试、环境发布和 Actions 闭环仍未完成，不将账号初始化成功当作整体 Validated。

已通过 GitHub MCP 同步：[初始化与 TLS 实测成功](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301731258)，ID `7301731258`。

### r15 已批准拆分首次上线

用户在本轮表单选择 `first-deployment`：先按当前 Alembic 迁移创建业务表并首次部署完整 API/worker/web，保留 PAT，仍不启用 Device Flow；自动升级维护/排空/恢复和 Actions 双审批在后续阶段实现。此明确决定替代 r3/r7 中“等待完整升级控制模型后才运行首次迁移”的阶段顺序，不代表取消后续验收要求。

实施顺序：固定当前源码候选并构建 web/backend digest；独立 Manual Job 用迁移账号经 TLS 验证空库、显式升级到 `0004_pat_credential` 并验证结果；确认成功和测试 Group 的两身份权限后首次创建三应用。首发脚本不得更新既有应用、自动重跑迁移、删除资源或读取/导入本机 `.env`。云端普通参数独立 JSON 配置，秘密在 CLI 安全提示输入至对应 ACA Secrets，不使用 Key Vault。

用户继续执行云端写入，助手仅本地实现/验证和 Azure 只读。API/worker 使用独立托管身份；仅在实际目标 Group 的权限由授权操作者配置并核验后开放完整功能。先实现和开发验证，不将其伪装成独立 Test、业务接受或云端发布完成。

已新增云端入口、两个 Bicep、专用 Nginx 镜像、非秘密 JSON 和三阶段首发脚本，README 包含完整配置分配/操作说明。模板已实际编译；两个 Linux 镜像和 Nginx 通过本机构建检查（backend 的默认公开源文件下载曾 TLS 握手失败，验证时显式使用既有 HTTPS 包源参数，无禁用证书校验，云端脚本未改包源）。Windows PowerShell 5 实际默认只读预检和源码哈希通过；最终双 shell 聚焦回归 96 passed、1 skipped / 88.93 秒，未配置专用 MySQL 集成测试库。现有目标应用数仍 0。

本轮实现与开发验证已通过 GitHub MCP 同步并读回：[dev-r12 交付评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7302526035)，ID `7302526035`。实际云端执行待用户，未提升整体发布状态。

### r16 首次迁移连接前失败的受限恢复

用户已运行 Prepare 和 Migrate。只读证据确认 `job-sandbox-first-migration-p9o93ya` Failed，唯一日志为 `First deployment configuration rejected: DATABASE_URL is not a valid MySQL URL.`，未进入连接/SQL。用户表单确认已在门户修正完整迁移连接串；助手未读 Secret 或执行任何写入。

脚本新增显式 `-InvalidUrlFailureExecution`，只排除一个已证实无 SQL 的最早 Failed 执行：先核对执行模板唯一容器的候选 digest/命令，再核对七天内精确执行/容器的唯一解析失败日志和 digest。Migrate 剩余必须无执行；Deploy 携带同参数且重新核验证据后剩余必须恰好一个成功。其他错误、缺证据、第二次失败和已有成功的再次迁移仍阻断，失败历史不删、无自动恢复。源代码构建允许列表未变，不需重建镜像。

PS5/PS7 首发测试 64 passed / 97.18 秒；实际 PS5 只读证据函数针对真实失败执行验证通过。恢复启动及真正业务建表仍待用户执行，不标记整体 Validated。

已通过 GitHub MCP 同步并读回：[dev-r13 失败诊断与恢复评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7303089667)，ID `7303089667`。

### r17 正确 Job/Secret 的修正与两次连接前失败恢复

第二次 `job-sandbox-first-migration-fmf3i6e` Failed，仍在 URL 解析前退出；此前新 Job 的最后修改早于两次执行。用户澄清核对的是旧 bootstrap Job 的 `mysql-migration-database-url`。已明确新 `job-sandbox-first-migration` 的 `migration-database-url` 应存相同的完整 migrator URL，不是 `mysql-bootstrap-admin` 管理员纯密码。用户保存到正确 Job 后，实际 lastModifiedAt 已变为 `2026-12-01T08:14:18.4487044Z`，未读取秘密。

恢复参数接受逐条验证的执行列表，Migrate 还核验正确 Job 在各次失败后保存；日期先统一 UTC，修正 PS7 日期对象隐式转字符串的时区误判。最终 74 passed / 118.30 秒；真实 PS5 默认预检、原候选/sourceHash/digest、两次失败精确证据和更新后保存核验通过，应用仍 0，未启动迁移。本批必须沿用构建时的 Windows PowerShell 5：现有 PS5/PS7 源码排序不同，但没有真实源码变动，不改写已构建候选哈希或绕过门禁。

已通过 GitHub MCP 同步并读回：[dev-r14 资源澄清与保存门禁评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7305254288)，ID `7305254288`。

### r18 真实云端业务建表成功

用户执行受限恢复后，`job-sandbox-first-migration-5yqyw8e` 为 Succeeded，`2026-12-01T08:36:28Z—08:37:03Z`，35 秒；持久日志精确成功消息匹配 1 次。已在云端执行至 `0004_pat_credential` 并验证完整业务表/版本表集合，旧两次失败保留。应用列表仍为空，不再迁移，下一步是普通配置、独立 OAuth、测试 Group 权限与携带两次历史编号的 Deploy；助手没有执行云端写入或读取秘密。网站、独立 Test、业务接受及 Actions 尚未验证，状态保持 Approved。

已通过 GitHub MCP 同步并读回：[dev-r15 真实业务建表成功](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7305862619)，ID `7305862619`。

### r19 三应用已创建，web 上游 TLS 修复待执行

用户已执行 Deploy；ARM Succeeded，三应用 Running/latest=ready，API Healthy；
真实静态首页/healthz 200、API 健康请求 502。直接 web 日志明确证书校验 code 20，
公网平台证书链验证和本机真实 Nginx 复现支持根因为默认深度 1 不足。
模板新增深度 3，保留系统 CA、HTTPS、主机名/SNI 校验；真实 TLS 正负例通过。

专用 `Repair-AcaWebTls.ps1` 默认只读，用户 `-Apply` 才构建仅前端允许列表镜像，
固定 digest、验证已诊断旧 web 候选未变，再只更新 web 镜像/revision 与源码 tags；
不动 API/worker、数据库、身份/RBAC 或 Secrets，不进行迁移或通用升级。
真实 PS5 只读目标核验通过；最终 16 passed / 22.20 秒，包含真实 TLS 和双 shell
修复边界。云端尚未应用修复，不标记整体 Validated，不代用户执行写入。

已通过 GitHub MCP 同步并读回：[dev-r17 web 上游 TLS 502](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7316433159)，ID `7316433159`。

### r20 web 修复实际已就绪，426 协议修复待执行

用户 ACR run cm4 成功后遭遇原脚本即时就绪检查错误；只读确认新 revision
`ca-sandbox-web--tlsdepth-5cf1453c141d-07c18a1a` 已 Healthy/100% 流量，
digest `sha256:6393f3a8766fb985cf733f5d256e63ce5b6ad99e78df070b03f11d16063babd5`。
首页 200，API 为 426 Upgrade Required，不再是 TLS 502。
同一 ACA healthz 的 HTTP/1.0 探针 426、HTTP/1.1 探针 200；
Nginx 1.27 上游默认 1.0，模板现显式指定 1.1。

专用修复入口仅增加上述已知 TLS-only digest，不解除其他保护；更新一次后最多
60 轮、5 秒间隔只读等待准确 revision/digest Healthy/latest=ready/100% 流量，
另加 Azure 读取耗时；失败、并发变化或超时明确停止，不再写入或自动回退。
真实 TLS/协议复现及双 shell 聚焦回归最终 27 passed / 41.67 秒；
真实 PS5 默认预检当前候选通过，助手未 Apply。云端协议修复待用户执行，
未验证业务链路或标记整体 Validated。

已通过 GitHub MCP 同步并读回：[dev-r18 就绪等待与 HTTP 协议修复](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7316795596)，ID `7316795596`。

### r21 cm5 代理 DNS 诊断与修复

cm5 web revision 与首发 API revision 均 Healthy，公网首页/healthz 200、API 404。
在当前 web 副本对比同一内部 FQDN：硬编码 DNS 返回公网入口并复现 404，
容器的 `/etc/resolv.conf` DNS 返回内部入口；从同一副本使用相同 HTTPS/Host/SNI/HTTP/1.1
验证得到 200、API 和数据库均 `ok`。模板使用官方 Nginx 入口的本地 DNS 注入，
保留既有内部安全边界；除已确认的 cm5 digest 外不放宽既有更新门禁。
本地 32 项聚焦测试以及真实 PS5 cm5 只读预检通过；仍待用户更新 web 并核验公网。

已通过 GitHub MCP 同步并读回：[dev-r19 cm5 代理 DNS 404](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7331103808)，ID `7331103808`。

### r22 首发链路复核与统一发布入口建议（待批准）

只读证据：ACR `cm6` Succeeded，与当前 web revision `ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda` 使用同一 digest。web Provisioned/Healthy/100% 流量，API/worker 仍是首发 revision。公网 HTTPS `/`、`/healthz`、`/api/health` 均 200，API JSON 的 `status`、`database` 均 `ok`。这只证明部署版本的技术链路可达，不代表 OAuth、PAT、实际 Sandbox、worker 升级或双审批已验收。复盘见[开发记录](../docs/development/dev-aca-cloud-deployment.md)。

**模式：MODIFY，复用现有 Azure 订阅、区域和 PoC 架构。** 保留 Bicep + Azure CLI，PowerShell 只做统一入口，不换 Terraform，不因采用 AZD 而重建环境。项目已有 Bicep、CLI 和受控迁移流程；采用 Azure 原生 ARM/ACR/ACA 原语比引入新编排框架更易接管。以下是阶段契约，不是现有命令或实施授权：

| 阶段 | 责任及写入边界 |
| --- | --- |
| `Plan`（默认） | 校验目标订阅/区域和资源 ID，列出实际状态、待变更组件与迁移计划，不写入。资源声明差异由有部署权限的 `Infra -WhatIf` 操作者预览，不把 ARM what-if 当成低权限读命令或运行时验证。 |
| `Infra` | Bicep 声明资源组、网络/DNS、日志、ACR、ACA 环境、私网 MySQL 及持久身份/授权；首轮先盘点并映射现有资源，对未接管的资源用 `existing` 引用。对显式接管的资源做 ARM incremental 和 what-if；预期外变更停止，不做删除、重建、放开公网或重置属性。 |
| `Bootstrap` | 只在确证未初始化时创建数据库账户，通过对应 App/Job 的 ACA Secrets 配置秘密引用；对已有环境只核验证据，不再执行 SQL。明确区分账户初始化、例行配置变更和密钥轮换。不读取/上传本机 `.env`，不使用 Key Vault，不在日常发布询问管理员密码。 |
| `Release` | 以固定提交及 ACR digests 为候选，只对必要应用发布 ACA revisions。Web-only 在兼容且 schema 不变时不触发迁移、不更新 API/worker；后端/迁移变更遵循现有维护与 drain 约束，待受控升级能力就绪才放开。应用首次声明与既有应用镜像更新分开；后者不重跑首发 Bicep、不覆盖 Secrets/配置，也不运行 `Infra`。 |
| `Verify` | 对照候选 digest/revision、实际流量、公网 HTML 与真实 API/数据库 JSON；另按授权执行 OAuth/业务验收。先在获批试验环境用同一候选覆盖容器 DNS、带 SNI 的 TLS、HTTP/1.1、数据库及启动，再进入目标环境更新，不能用模拟 App 或 ARM 绿灯替代。 |

发布记录包括 commit、digests、受影响组件、预期/实际 schema、migration execution、各 revision 与健康结果。同一环境串行且覆盖人工与 CI；中断后对照实际状态报告“未提交、已提交待观察、已完成或结果未知”，不自动重建、重跑迁移或回滚数据库。遇到迁移失败/结果未知或 drain 超过已批准的 600 秒上限，停止并保持维护待人工对账；此前后端更新不开放。首轮采用只读接管差异检查，第二轮验证 web-only 重复发布及中断，最后才完成后端升级和 GitHub Actions。Actions 调用同一个入口，main 受保护，PR CI 不持有云端身份，第二次 Environment 审批之后才 OIDC 登录、构建/推送及部署；基础设施与发布身份分开，实际仓库审批能力需要验证。

**准入条件：** 现有资源接管 what-if 不包含非预期动作；重复运行同一已成功候选时不重建、不重复迁移和不产生多余 revision；已提交未就绪可继续只读核对；web-only 不触碰 API/worker/MySQL/Secrets；后端路径的私网迁移、安全排空、失败停止和恢复以独立测试证据验收；未审批的 CI/Actions 无云端写入。本轮不生成新脚本、不修改 Azure 资源、不启用 Actions。

官方依据：[ARM 部署模式](https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deployment-modes)、[Bicep what-if](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deploy-what-if)、[ACA revisions](https://learn.microsoft.com/en-us/azure/container-apps/revisions)及[ACA GitHub Actions](https://learn.microsoft.com/en-us/azure/container-apps/github-actions)。ARM incremental 只保留未声明的资源，不保证保留已声明资源中省略的属性；正式接管不能直接把当前 PoC 当空环境部署。

已通过 GitHub MCP 同步并读回：[cm6 复盘和统一入口提案](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7331462353)，ID `7331462353`。

### Planning

#### r23 新环境首次部署（本地实施获准，云端执行另行批准）

2026-12-02 用户采纳 r22 的分阶段方向，明确优先整理 **Azure CLI 手工触发的新环境首发**，
把 GitHub Actions、增量升级和现有 PoC 的接管后置。此为 MODIFY：保留三应用、私网
MySQL、ACA 原生 Secrets、独立 OAuth/测试 Sandbox Group 及固定 digest。现网不改，
不创建真实测试资源、不批准任何订阅或区域的写入。未来操作者显式提供新部署的订阅、
区域、命名前缀，并在各写入阶段检查目标；只支持公有 Azure。沿用隔离 PoC 网络/规格，
不把现有 Sandbox Group、OAuth 或组织审批误当成可由脚本自动创建的资源。

实施：①统一新环境输入和名称派生，不用旧 PoC 作新入口默认值；②复用既有 Azure CLI/Bicep
创建、账户 Job、建表 Job 与三应用模板，令其目标一致并移除新环境的 Key Vault 依赖；
③入口提供只读预检和独立验证，以及受保护的资源创建/初始化/首发阶段，不自动重跑 SQL，
不覆盖已有应用；④用第二组虚拟目标、Bicep 编译、两种 PowerShell 和现有首发守卫验证。
所有密码仍通过用户的 Azure CLI secure prompt 输入，不读 `.env` 或查询秘密值。
目标新环境的 Azure Policy、配额和真实链路只能在另行授权的试验部署中验证。

- [x] 新增目标 JSON、统一阶段入口及 Bicep 基础设施模板；共享脚本和运行时接收新环境的目标。
- [x] 更新 README 的独立新环境操作入口与 Secret 对照；原 PoC 命令保留为历史记录。
- [ ] 在获准的新订阅/区域执行实际 ARM what-if 和新环境首发，再独立验证与业务验收。

- [x] 检查工作区和现有部署方式。
- [x] 收集 PoC、规模、成本、数据、网络访问及审批约束。
- [x] 选择三应用 ACA、私网 MySQL 和迁移 Job。
- [x] 保存需求与方案初稿。
- [ ] 核验 GitHub public 状态与 required reviewers 实际可用性。
- [ ] 逐节完成需求确认、技术方案审批及读者验证。
- [x] 人类确认实际 Azure 订阅和区域。
- [ ] 确认预算、测试 Group 和资源执行授权。
- [x] 人类批准 r3 需求及方案，授权开发就绪检查后本地实现。

### Execution（仅本地实现已授权）

- [x] 生成首次建表/三应用 IaC、云端 Nginx、首发脚本与配置说明。
- [x] 统一 API、worker、Alembic 的数据库 TLS 连接策略。
- [ ] 实现后续升级与 Actions。
- [ ] 依批准的方案 2.5 实现 HTTP 健康、持久维护/活动登记、唯一 owner/generation、任务续租和整体 deadline；同时覆盖 API PAT 直调。
- [ ] 配置 OIDC、运行时身份、最小权限、密钥注入和审批规则。
- [ ] 更新状态为 Ready for Validation。

### Validation / Deployment（首发代理链路已验证，后续升级待设计）

- [x] 调用 azure-validate，保存分批开发验证结果；整体发布的云端及业务门禁尚未通过。
- [ ] 技术验证、人类业务接受及环境执行批准分别留证。
- [ ] 调用 azure-deploy，手动部署隔离 PoC 并验证实际版本。
- [ ] 人类接受后，验证 GitHub Actions 审批及自动发布闭环。

## 6. 预检边界

基础资源脚本与应用发布分开；第一批名称/上下文预检不能代替完整 IaC、应用、写权限、policy、quota 或云端技术验证。用户执行创建模式时 Azure 可能拒绝某个资源；脚本保留失败和已创建资源，不自动清理。

## 7. Validation Proof

已验证资源管理面、真实账号初始化/TLS/建表及 cm6 公网首页和 API/数据库健康链路。真实 OAuth/PAT/Sandbox、独立测试、后端升级恢复、业务接受及 Actions 尚未验证，不得将本计划标记为 Validated。

| 检查 | 实际命令 | 结果 | 时间 |
| --- | --- | --- | --- |
| LeafySeaDragon 本地候选独立验证 | 后端 `tests/test_*.py`、实际 Linux/amd64 候选镜像运行检查、`python -m pytest ... tests/e2e`；完整命令见[独立测试报告](../docs/testing/test-leafyseadragon-aca-web.md) | 后端 434 通过、9 跳过；应用就绪与 Web 专项通过；必跑 Web 回归最终 63 通过、2 失败。技术不放行，计划保持 Approved，未部署 | 2026-12-04 |
| r23 Bicep 和本地首发回归 | `az bicep build --file <template> --stdout`；`python -m pytest -q --tb=short tests\test_aca_first_deployment.py tests\test_aca_mysql_init_script.py tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py` | Bicep 编译通过；主回归 153 passed、6 skipped（未启用真实 Nginx 测试）；新增 Deploy/Bootstrap 覆盖由后续筛选回归确认：18 passed、126 deselected。双 shell 模拟，不是新环境 ARM/数据面证据 | r23 |
| r23 新目标实际验证 | 未运行 `Infra` 或其他云端写入阶段 | 等待指定获准的新订阅/区域，核验 ARM what-if、策略/配额、运行时、OAuth 和业务接受；原 PoC 未变 | 待执行 |
| r22 cm6 实际部署版本与健康 | ACR `task show-run`、ACA `list`/`revision list`、正常证书校验的公网 HTTPS GET | cm6 Succeeded，digest 与 web revision 一致，Healthy/100%；首页/healthz/API 均 200，API 与数据库 `ok`，API/worker revision 未变；仅只读 | 2026-12-02 |
| r21 cm5 真实 DNS/路由对照 | app/revision GET、HTTPS 探针、从确切 web 副本内执行 DNS 和 TLS 校验开启的 curl | 两个 revision Healthy；固定 DNS→公网 404、容器 DNS→内网 200 且 API/数据库 `ok`；未写入 | 2026-12-02 |
| r21 DNS 渲染与 cm5 修复入口 | pytest `-k 'nginx_validates or web_tls_repair or inspect'`、Dockerfile 检查、真实 PS5 只读预检 | 修复前 3 failed；修复后 32 passed、72 deselected / 31.79 秒，Dockerfile 无警告，当前候选通过；未 Apply | 2026-12-02 |
| r20 真实 web 就绪与协议诊断 | app/revision GET、HTTPS health、curl --http1.0/--http1.1 healthz | 新 web Healthy/100% 流量，原即时检查过早；API 426，ACA HTTP/1.0→426、HTTP/1.1→200，API backend 未变；无写入 | 2026-12-01 |
| r20 HTTP/1.1 与有界就绪等待 | pytest `-k 'nginx_validates or web_tls_repair or inspect'`、启用真实 Nginx 1.27；真实 PS5 默认预检；Pylance syntax | 修复前 3 failed/4 passed；修复后 27 passed、72 deselected / 41.67 秒，双 shell 含异步成功/失败/超时/并发边界，无追加更新；真实当前候选只读通过，云端修复未 Apply | 2026-12-01 |
| r19 首发真实状态与 502 诊断 | deployment/app/revision GET、TLS 开启的 curl、固定诊断允许列表 web logs、仅公网入口证书握手 | ARM Succeeded、三应用就绪；首页 200/API 502，code 20；链有两中间证书，默认 Nginx 验证深度 1；无秘密读取或云端更新 | 2026-12-01 |
| r19 本地 TLS 修复与受限执行入口 | pytest `-k 'nginx_validates or web_tls_repair or inspect'`，启用本机 Nginx TLS 镜像；真实 PS5 修复脚本无参数 | 最终退出码 0，16 passed / 22.20 秒；可信多级链通过，错误名/CA/浅深度拒绝，PS5/7 web-only 边界通过；真实旧候选只读核验通过，尚未 Apply | 2026-12-01 |
| r18 实际云端业务建表 | 只读 execution list；Log Analytics 按固定成功消息统计；应用 list | 退出码 0；job-sandbox-first-migration-5yqyw8e Succeeded/35 秒，固定成功消息 1 次，0004_pat_credential 和完整表集合已验证；旧失败保留，应用仍 0，未部署网站 | 2026-12-01 |
| r17 第二次失败及正确 Job 保存 | execution/replica list、脱敏直接控制台日志、Job activity log/ARM GET、保留日志 | 第二次仍为连接前解析错误；确认先前核对的是 bootstrap；正确建表 Job 随后 Succeeded/lastModifiedAt 08:14:18Z，未读取秘密值或执行写入 | 2026-12-01 |
| r17 保存/多失败恢复门禁 | `python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py`；真实 Windows PowerShell 5 默认预检和只读候选/证据函数 | 最终退出码均 0，74 passed / 118.30 秒。首轮 PS7 日期对象时区缺陷 1 failed/73 passed 已修正；真实两次连接前失败和保存时间核验通过，无其他执行、目标应用 0，未迁移或部署 | 2026-12-01 |
| r16 首次迁移诊断 | Job/execution GET、replica list、失败后的 Log Analytics 查询 | 执行 Failed；旧副本清理后直接读日志不可用，保留控制台日志唯一 URL 解析错误；执行镜像/命令一致，无连接/SQL；未读秘密或重跑 | 2026-12-01 |
| r16 受限恢复开发验证 | `python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py`；真实 Windows PowerShell 5 仅执行证据校验函数 | 退出码均 0；64 passed / 97.18 秒，PS5/PS7 恢复及拒绝场景通过；真实失败证据校验通过，无 Azure 写入，未验证业务建表 | 2026-12-01 |
| r15 最终聚焦回归 | `python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py tests\test_aca_mysql_init_script.py tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py tests\test_migrations.py` | 退出码 0；96 passed、1 skipped / 88.93 秒；含 PS5/PS7 共 36 个隔离流程场景。未配置专用真实 MySQL 测试库，1 项按既有门禁跳过；不是云端建表证据 | 2026-12-01 |
| r15 首发模板编译 | `az bicep build --file infra\aca-first-migration.bicep --stdout`；同样编译 `aca-first-apps.bicep` | 退出码 0；实际编译 JSON 校验迁移重试/timeout/并行、三应用 ingress/identity/secret 分配；未运行 ARM what-if/部署 | 2026-12-01 |
| r15 实际 PS5 默认预检 | Windows PowerShell `-NoProfile -File .\scripts\azure\Deploy-AcaFirst.ps1` | 退出码 0；固定环境/域名、MySQL Ready/private/TLS、ACR admin 关闭，目标应用 0；不读 `.env`/秘密，无云端写入 | 2026-12-01 |
| r15 实际 PS5 源码哈希 | 解析脚本 AST，加载真实 `Get-SourceFiles` / `Get-SourceHash` 并执行 | 退出码 0；30 个允许列表文件且无 `.env`，源码哈希 `8c73ff0bd0c0daf5aad1f5cf2853978f0b170f467608402d2c9780875dce1092`，不是 HEAD 哈希 | 2026-12-01 |
| r15 PS5 JSON 缺陷与修复 | 双 shell 回归；真实 PS5 `[]` 管道/显式返回探针；修复 `Read-Az` 后复测 | 旧回归 6 failed、90 passed、1 skipped / 94.71 秒；证实空数组嵌套破坏执行/存在性/角色保护。显式 return 修复；PS5 全部 18 场景通过 / 28.83 秒；最终总回归通过见上 | 2026-12-01 |
| r15 两个实际 Linux 镜像 | 独立允许列表上下文 `docker build --platform linux/amd64`；`docker run --rm` 验证 backend 导入/Alembic head/系统 CA 与 web entrypoint envsubst / `nginx -t` | 最终均退出码 0。本机 backend 默认文件源曾 TLS handshake failure，显式用已有 `PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple` 参数完成验证；没有禁用 TLS 或更改生产包源。不能代替 ACR 云构建 | 2026-12-01 |
| r15 现场与秘密防护 | 源码/复制后二次哈希；`git check-ignore` 普通配置副本；`git diff --check`；具名清理本轮临时资源 | 哈希/忽略/whitespace 检查通过；保留其他任务和本机服务；未上传 `.env`，未读取秘密，无 Git 发布。临时镜像/容器/目录及 session 内 4 个辅助/日志文件已清理 | 2026-12-01 |
| r15 云端首发与业务验收 | 尚未由用户执行 Prepare / Migrate / Deploy | 未验证；须用户安全输入迁移/应用秘密、填写非秘密 JSON、配置独立 OAuth/测试 Group 权限；独立 Test/业务接受/环境发布不是本地开发通过的同义词 | 待执行 |
| 实际账号初始化成功 | 只读 execution list；指定成功执行 logs show（仅匹配固定成功消息） | 退出码 0；job-mysql-bootstrap-5uwseeu Succeeded/27 秒；两个账号创建、授权及 TLS 登录成功，未执行 Alembic 或发布应用 | 2026-12-01 |
| 首次 Job 失败诊断 | execution list、Job/MySQL ARM GET、replica list、指定执行 logs show（仅输出固定诊断） | 只读命令退出码 0；唯一执行 Failed，容器 Terminated/restartCount 0；明确为密码重复且连接前退出，未执行 SQL，等待用户修正秘密 | 2026-12-01 |
| Windows 初始化查询修复 | 三个聚焦 pytest 文件；PowerShell AST；真实 Windows PowerShell 无参数调用初始化脚本 | 退出码 0，39 passed/25.23 秒；PS5/PS7 原生 cmd 参数完整性通过；现有 Job 配置/digest/AcrPull/无执行历史只读核验通过，未启动 Job | 2026-12-01 |
| PowerShell 语法 | `Parser::ParseFile` 检查第一批脚本 | 无解析错误，退出码 0 | 2026-11-26 |
| 第一批只读预检 | `.\scripts\azure\New-AcaFoundation.ps1` | 退出码 0；指定订阅/区域一致、资源组不存在、ACR/KV 名称可用；provider 注册不齐，不证明写权限或配额 | 2026-11-26 |
| 隔离模拟：已有资源组 | 假 `az` 函数运行脚本 `-Create` | 停止，未调用注册或创建 | 2026-11-26 |
| 隔离模拟：ACR 创建失败 | 假 `az` 函数令 ACR 返回退出码 19 | 立即停止，未调用后续创建或删除；测试命令退出码 0 | 2026-11-26 |
| 应用构建 | 本轮仅资源脚本，未改应用 | 本轮不适用；完整应用发布仍待构建验证 | 不适用 |
| 真实资源创建及资源状态 | 未运行 `-Create` | 等待用户执行及实际结果，不算已创建 | 未运行 |
| 第一批部分实际状态 | 只读 `containerapp env show`、`network vnet subnet show`、`keyvault show` | ACA Succeeded/Consumption、空 MySQL 子网、KV RBAC/90 天软删除；非全面验收 | 2026-11-26 |
| 第二批 Bicep 与安全参数 | `az bicep build`；检查编译参数类型 | 退出码 0，密码 secureString，无真实密码 | 2026-11-26 |
| 第二批 PowerShell 与只读预检 | AST 检查；`.\scripts\azure\New-AcaMySql.ps1` | 无语法错误、默认预检退出码 0，未运行创建模式 | 2026-11-26 |
| 第二批隔离模拟故障/配置 | 假 `az` 运行 4 个场景 | 占用/部署失败停止，19 GiB 回读拒绝，20 GiB 私网/TLS 回读模拟成功；测试退出码 0，不代表真实数据库验证 | 2026-11-26 |
| 第二批 ARM/真实数据库 | 用户执行 `-Create` 时 Provider what-if + 确认；创建后管理面读回 | 助手未执行，等待真实结果；SQL/TLS/迁移另行验证 | 未运行 |
| 用户第二批创建尝试失败 | 用户终端 `-Create` 的 ARM 返回 `InvalidTemplate` | secure 参数值不足 minLength 16；不降低要求，真实建库未完成 | 2026-11-26 |
| 失败后只读核对 | 指定组/名称 `resource list`、子网 show、部署 list | 退出码 0，目标 MySQL/DNS/部署列表为空，子网已委派但无 IP 配置；无需清理，重试前仍跑预检 | 2026-11-26 |
| r7 NSG 及子网核验 | 指定 NSG/subnet show 与 NSG resource-id activity log | 本任务 NSG Succeeded、唯一子网、无自定义规则；人类随后确认可用；未改云端配置 | 2026-11-29 |
| r7 脚本开发验证 | `python -m pytest -q -p no:cacheprovider tests\test_azure_mysql_script.py` | 退出码 0，9 passed，6.28 秒；隔离假 az，非真实数据库验证 | 2026-11-29 |
| r7 脚本语法与实际预检 | AST 检查、`.\scripts\azure\New-AcaMySql.ps1 -UseReviewedMysqlNsg` | 无语法错误、只读预检退出码 0；没有执行创建模式 | 2026-11-29 |
| r8 用户真实创建及管理面复核 | `az deployment group show`、MySQL ARM GET、`az network private-dns link vnet show`，另核对目标子网及 App/Job 列表 | 退出码 0；ARM Succeeded、MySQL Ready、数据库存在、TLS 强制开启、DNS 链接完成、NSG 保留；App/Job 列表为空 | 2026-11-30 |
| Key Vault 保护启用与只读复核 | 用户执行 `az keyvault update --enable-purge-protection true`；助手执行 `az keyvault show` | 用户报告成功；只读结果保护 true、RBAC true、保留 90 天，退出码 0；未写入秘密 | 2026-11-30 |
| Bootstrap 实现测试 | `python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py` | 退出码 0，18 passed；合成/模拟 DB，未访问云端写接口 | 2026-11-30 |
| Bootstrap 本地语法 | Python AST + PowerShell Parser `Initialize-AcaMySql.ps1` | 两者均无语法错误；未运行构建或云端 Job | 2026-11-30 |
| Vault 数据面权限探测 | `az keyvault secret list ... --query ...` | 失败：ForbiddenByRbac，缺少 `secrets/readMetadata/action`；未返回秘密值。脚本已调整为不依赖此权限 | 2026-11-30 |
| r10 初始化脚本回归 | `python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py tests\test_aca_mysql_init_script.py` | 退出码 0，21 passed；含只读预检不请求 Key Vault secret data plane，以及 Prepare/Run 缺少显式确认时不调用 Azure | 2026-11-30 |
| r10 PowerShell 语法 | PowerShell Parser 解析 `scripts\azure\Initialize-AcaMySql.ps1` | 无解析错误 | 2026-11-30 |
| r10 实际只读预检 | `.\scripts\azure\Initialize-AcaMySql.ps1` | 退出码 0，目标与资源状态核验通过；脚本输出未查询 Key Vault secret metadata/value。没有执行 Prepare/Run 或 Azure 写操作 | 2026-11-30 |
| r10 whitespace 检查 | `git diff --check` | 退出码 0 | 2026-11-30 |
| MySQL TLS 配置读回 | `az mysql flexible-server parameter show ... require_secure_transport` | 成功，值 ON；管理面配置，不是 TLS 握手 | 2026-11-30 |
| r11 原生 Secrets 聚焦验证 | `python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_init_script.py tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py` | 最终退出码 0，32 passed，21.26 秒；含真实 Bicep 编译和隔离 Azure 模拟。补充模板测试曾因类型名称大小写误判失败，按 ARM 类型大小写不敏感修正后通过，详见 Dev 记录 | 2026-12-01 |
| r11 Bicep/参数与执行限制 | `az bicep build --file infra\aca-mysql-bootstrap.bicep --stdout`；本机解析编译 JSON | 仅创建一个 Job；三项必填 secureString、无秘密 outputs，原生 Secrets/secretRef、Manual/1/1/0/300s 校验通过；未创建 Azure 资源 | 2026-12-01 |
| r11 精确 CLI/语法检查 | 带显式订阅的 `az bicep version/build`；PowerShell Parser；`git diff --check` | 均退出码 0，未安装/升级工具；交互部署直连终端，what-if 不被输出捕获吞掉 | 2026-12-01 |
| r11 真实只读预检 | `.\scripts\azure\Initialize-AcaMySql.ps1`，再读取限定 MySQL ARM 状态 | 退出码 0；MySQL Ready、公网 Disabled、TLS 强制 ON；不访问 Key Vault 或 listSecrets。此结果更新早先 Stopped 记录，不证明 DNS/TLS/SQL 登录 | 2026-12-01 |

## 8. 拟生成文件与下一步

拟新增 `infra` 内的 Bicep、云端 Nginx 配置、发布辅助脚本、PR CI 和 main 发布 workflow；具体文件列表在技术方案批准后冻结。现有本机 Compose 不被云部署替换。

开发输入与任务清单：[Dev 记录](../docs/development/dev-aca-cloud-deployment.md)。云端手动创建、发布和后续 Actions 设置必须另行取得执行授权。r4 批准、上下文核验、条件就绪及数据库 TLS 实施/验证已同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185490337)，ID `7185490337`。数据库 TLS 相关测试 155 passed、1 skipped；其余准备未完成，不标记 Ready for Validation。
