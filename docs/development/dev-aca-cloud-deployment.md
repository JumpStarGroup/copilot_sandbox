# ACA 云部署开发记录

## 1. 输入、批准和当前范围

- 任务 `aca-cloud-deployment`，记录修订 dev-r21。
- Issue：[DevOps-zhuang/copilot_sandbox#1](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1)。
- 本轮批准、条件就绪及 TLS 实施/验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185490337)，ID `7185490337`。
- 目录 `C:\source\copilot_sandbox`；分支 `feat/aca-cloud-deployment`；产品基线 `790e13e`。
- 继承改动：当前工作树包含此前数据库 TLS 实施和另一任务 `environment-sandbox-correspondence` 的未提交产品/文档变更；全部保留，不 stash、不提交、不推送。基线提交不能代表当前构建源码，具体依据见 dev-r12 源码哈希。
- 输入：[需求](../requirements/req-aca-cloud-deployment.md)、[设计](../design/design-aca-cloud-deployment.md)、[Azure 计划](../../.azure/plan.md)、[工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[README](../../README.md)。
- 人类批准：最初批准 r3 需求和方案；最新首发范围依据为已保存的需求 r6、设计 r8、计划 r15 和用户 `first-deployment` 表单决定，详见 dev-r12。
- 用户已自行创建基础资源、私网 MySQL、业务表及三应用，并部署 web TLS 深度和 HTTP/1.1 修复；助手仅获本地实现/验证和 Azure 只读授权。
- 助手仍未获代执行 provider 注册、资源创建、Azure RBAC/密钥写入、部署、仓库规则修改、提交、推送、PR 或真实 Sandbox 操作的授权；本轮云端写入继续由用户执行。
- 当前结论：用户更新后的 cm6 web Healthy，承接 100% 流量；公网首页/healthz/API 200，API 和数据库均 `ok`，首发代理链路故障已解除。不重跑迁移/首发；统一发布入口待批准。没有独立 Test、业务接受、安全升级或 Actions 完成结论。

## 2. 最初开发输入核对（最新进展见末尾记录）

已读取 Issue 正文及前三条阶段评论；远程正文为登记时的摘要，最新本机 r3 和真实人类批准是输入依据，不擅自改 Issue 正文。已阅读 Dev/Architect 角色约定，按 Dev 输入核对及资产边界工作，不自动编排其他角色。

- 需求、设计和本地实现授权已明确；600 秒 drain、失败关闭、首次完整启动及本机不动构成验收基线。
- 真实预算、SKU 配额、独立 Sandbox Group、OAuth/密钥注入和云端审批是后续环境执行条件；合成数据/隔离本机测试不需要访问这些真实资源。
- 读者验证尚未完成，不宣称独立文档评审通过；独立 Test 在开发产物形成后另行进入。
- 本轮 Azure 只读结果：指定订阅 Enabled，southeastasia 可用；Microsoft.App Registered，managedEnvironments/containerApps/jobs 支持该区域；Microsoft.DBforMySQL NotRegistered，flexibleServers 支持该区域。不执行 register。
- 首个区域 CLI 命令因不支持 `--subscription` 失败，后续显式订阅 ARM REST 核验成功；未修改默认订阅。失败不能被记为第一次成功。
- GitHub 仓库读取仍为 PRIVATE；Environment required reviewers 实际能力未核验。可编写安全门禁和检查逻辑，不能宣称已配置发布审批。

核对结论：可开始独立的数据库 TLS 适配，不将“Azure 已准备好”当作发布许可。worker 控制协议相关任务不能整体声明就绪：设计第 2.5.2 明确要求正式冻结控制表/活动字段，第 2.5.6 仍要求设计真实整体调用预算；这些不是单纯 Azure 资源缺失。

相关设计缺口须回 Architect 补齐，只复核受影响内容，不重开 r3 已批准的业务范围或 600 秒/失败关闭决定：

1. 控制表、活动表、资源租约 generation 的完整字段、约束、统一锁顺序、DB 时间和事务边界，特别是 PAT 预留与最终写回。
2. 150 秒阶段预算如何覆盖身份 token 获取、连接/读取、host 多次调用，如何限制不可取消调用；超限后的健康/停止/写回策略不能靠线程还活着或扩大 timeout。
3. 辅助控制 Job 的初始化、drain、阶段转换及恢复命令输入/输出，release run ID/generation 和旧执行者/未知结果证据的具体校验方式；不能让恢复选项变成绕过对账的布尔开关。
4. 本机兼容入口、空库首次控制状态与允许版本的初始化顺序，维护中的 API 分类和响应/前端处理；冻结这些契约后才可生成依赖它们的 IaC 和发布脚本。

本轮先实现数据库 TLS 的已批准共享策略，不自批上述新增实现契约。云端 Nginx、worker/API 控制、IaC 和 Actions 尚未开始。

## 3. 依赖有序的实施清单

| 任务 | 文件/范围 | 前置 | 预期结果 / AC | 验证 |
| --- | --- | --- | --- | --- |
| D1 云端基础适配 | 数据库连接、API/worker/Alembic 调用；云端 Nginx 和 Dockerfile | 输入就绪 | 私网 TLS 一致、默认 ACA HTTPS 和内部代理，不改本机默认行为；AC-01/02/12 | TLS 连接参数聚焦测试、现有 API/迁移测试、前端构建、Nginx 配置检查 |
| D2 持久控制模型 | models、显式迁移、runtime 控制 helper | 输入就绪 | 环境控制、活动登记、owner/generation 及失败关闭；AC-03/06 | 模型/迁移一致性，CAS/维护/租约单元与专用 MySQL 并发 |
| D3 worker 生命周期 | worker、Azure 调用预算、只读 HTTP probes | D2 | 阶段续租、deadline、standby/drain、退出与失租对账；AC-05/06 | 现有 worker、超时/续租/信号/HTTP 健康聚焦测试 |
| D4 API 维护准入 | API 与公共业务写入/活动完成路径，必要前端错误反馈 | D2 | 维护期间不新增 PAT 直调或任务，旧活动落盘；AC-04/06/12 | API 权限/维护竞争、错误响应和 PAT 失败测试 |
| D5 本地基础设施产物 | Bicep、参数模板和控制/迁移 Job 运行入口 | D1、D2 | 可重复的三应用、私网 MySQL、ACR/Key Vault/身份/日志，默认不执行资源创建；AC-01/02/03/09 | 本地语法、静态参数/身份/入口核验；云端 what-if/配额另行授权 |
| D6 手动与 Actions 发布 | 发布辅助命令、PR CI 和 main 工作流、门禁检查 | D3、D4、D5 | 固定 SHA/digest、两道审批、600 秒 drain、迁移/revisions、失败关闭；AC-07 至 11 | 不访问 Azure 的命令序列/失败注入测试，workflow 静态检查 |
| D7 文档及开发交接 | README、当前 Dev/方案、真实验证证据 | D1 至 D6 | 区分本地实现、独立 Test、手动资源创建和发布；AC-12 | 相关最小测试集、构建/类型与链接检查；结果和未测项留证 |

## 4. 验证与交接状态

### 本轮数据库 TLS 实现及验证

- 逐文件变更：`backend/database.py` 增加共享 TLS 参数 helper；API、worker、Alembic 在线迁移使用该 helper；README 记录 TLS 开关、CA、超时与本机兼容边界。
- 测试变化：在 `tests/test_migrations.py` 增加 6 个聚焦用例（含参数化），覆盖系统 CA/证书和主机名验证、最低 TLS 1.2、保留本机默认模式、拒绝其他驱动及 URL 的 SSL 覆盖、配置错误和缺失 CA 显式失败。没有删除或弱化原断言。
- 真实命令：在仓库根目录执行 `python -m pytest -q -p no:cacheprovider tests\test_migrations.py tests\test_api.py tests\test_worker.py`，设置 `PYTHONDONTWRITEBYTECODE=1`，只在本轮子进程移除 TLS 配置及真实 MySQL 迁移测试 URL，避免访问共享数据库。
- 结果：退出码 0，155 passed、1 skipped，34.53 秒。跳过项是未指定专用 MySQL 数据库的迁移测试；跳过不算真实 MySQL 验证。
- 证据：[pytest-tls.txt](../evidence/aca-cloud-deployment/dev-tls-c5c6c388/pytest-tls.txt)。内容依据为 `790e13e` 加本轮未提交的产品/测试改动，不用 HEAD 冒充改动版本。
- 测试使用合成数据和临时 SQLite、模拟 Azure/OAuth；不证明真实 MySQL TLS 握手、ACA 或 Sandbox 验收。未安装依赖、启动新服务、操作共享服务或创建云资源。
- D1 仅数据库 TLS 子项完成；Nginx、D2 至 D7 未完成，不交独立 Test，不宣称整体部署开发完成。

未完成：其余实现与开发验证；之后再交独立 `SDLCRole_Test`。本记录不代表整体通过或已部署。本轮批准、条件就绪、任务清单与 TLS 结果已同步，实际评论 URL/ID 见元信息。

## 5. 第一批资源脚本（用户执行）

本轮阶段已同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7185692919)，ID `7185692919`。这是脚本交付，不是云端创建成功记录。

用户本轮要求提供 AZ 脚本由其执行，并在表单确认第一批范围、可能计费、前缀 `sandbox` 和独立网络地址。此前只读授权记录是历史阶段；本轮仍不授权助手执行云端写入。

- 新增 [New-AcaFoundation.ps1](../../scripts/azure/New-AcaFoundation.ps1) 和日志诊断 JSON；不依赖 worker 控制协议即可准备独立基础资源，不能借此宣称应用就绪。
- 范围：资源组、ACR Basic（admin 禁用）、Log Analytics（PerGB2018/30 天）、空 Key Vault（RBAC）、全新 VNet/ACA 委派子网/未委派 MySQL 预留子网、外部 ACA Environment（仅 Consumption profile）、日志路由。
- 默认只读；创建模式按需注册六个目标服务 provider。显式订阅不切换默认；已有资源组/全局名称冲突即停止，不复用未知共享资源；任何非零命令停止，不自动删掉部分创建资源。
- 不查询或输出共享密钥，无网站、MySQL、应用 Job、Sandbox Group、身份、secret 或 role assignment；没有执行真实资源创建。
- 本机 Azure CLI 2.93.0、containerapp 1.1.0b1；已对照本机命令 help 和官方网络/日志文档。一次 CLI version 的 JMESPath 引号写法失败，随后普通 JSON 查询成功；技能引用的部分 README 不存在，改读实际 environment/bicep/errors 文件及公开官方文档，不冒充不存在参考已读取。
- 验证：PowerShell AST 语法检查通过；实际默认只读预检退出码 0，资源组不存在、ACR/KV 名称可用。该次读取 ContainerRegistry 为 Registering、KeyVault 为 NotRegistered；仅记录实际观察，不推定其他操作者或把全部 provider 写成已注册。
- 隔离模拟 `az` 验证已有资源组停止且无写调用、ACR 创建退出码 19 后无后续创建或删除，两项通过，测试命令退出码 0。首次模拟测试因测试函数的 `$script:` 变量作用域失败（不是云端失败），改为本轮独立进程内命名变量后运行通过，保留失败记录，不将首次写成成功。
- 没有执行实际 `-Create`，真实写权限、policy、配额、资源状态以用户运行结果为准，整体 Azure 计划不标记 Validated。本轮仅基础资源脚本，应用构建不适用；此前应用未完成项仍在。
- 用户执行：先在仓库根目录运行 `.\scripts\azure\New-AcaFoundation.ps1`，核对名称；同意第一批创建后运行同一脚本加 `-Create`。预期资源组 `rg-sandbox-sea`、ACR `acrsandbox286c0155`、Key Vault `kv-sandbox-286c0155`。不要并行运行两次；中断/失败后不要重复创建或删除资源组，先核对本轮实际创建结果。

## 6. 第二批私网 MySQL（用户执行）

本轮脚本交付与验证已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7186164997)，ID `7186164997`；不是实际数据库创建成功证据。

用户要求继续创建资源；表单接受 B1ms PoC 配置，但要求存储更小且数据不超过 5G。按 regional capabilities 的最低 20480 MiB 和官方最低 20 GiB，将 32 GiB 调整为 20 GiB；不宣称能以 5 GiB 配置托管数据库。其余范围为 MySQL 8.4/B1ms、自动增长关闭、无 HA、备份 7 天且无 geo redundancy，费用不承诺上限。

- 本轮实际只读核验：ACA Environment `Succeeded` 且只有 Consumption profile；MySQL 预留子网 `10.42.2.0/24`、无委派/IP 配置；Key Vault RBAC true、soft-delete 90 天、purge protection 未开启。只核验这些字段，不把整个第一批所有配置或业务写成已验收。
- 新增 [New-AcaMySql.ps1](../../scripts/azure/New-AcaMySql.ps1) 和 [aca-mysql.bicep](../../infra/aca-mysql.bicep)。默认只读预检；用户 `-Create` 模式才注册 MySQL provider、委派已获准空子网、通过原生 CLI 交互密码和 Provider 级 what-if 确认部署本批 DNS/link/MySQL/空数据库/TLS 配置。
- 不触及 ACA 子网、其他 VNet 或共享数据；同名目标资源/占用/其他委派停止，不复用未知资源。无公网访问、没有业务账户/迁移账户/身份/RBAC/secret、没有 Alembic 或应用启动。MySQL 管理员不能作为后续应用数据库账户。
- secure 参数由 Azure CLI 原生提示输入，最少 16 字符，不写参数文件、不传 argv。what-if 使用 ResourceIdOnly、不显示资源完整负载；不使用 Complete/跳过验证/自动 yes。子网委派已执行而后续失败/拒绝时保留，明确不做自动回退。
- 真实本机检查：`az bicep build --file infra\aca-mysql.bicep --outfile <本轮 session 文件>`，退出码 0；编译产物密码参数为 secureString。PowerShell AST 检查无错误；实际 `.\scripts\azure\New-AcaMySql.ps1` 默认只读预检退出码 0，目标既有资源/空子网/8.4-B1ms capabilities 验证成功；此时读取 MySQL provider 为 Registered。
- 隔离假 `az` 测试 4 项，命令退出码 0：①占用子网在任何写入前停止；②部署退出码 19 后停止且无成功读回/回退/删除；③实际存储回读 19 GiB 被拒绝（要求精确 20 GiB）；④预期私网/TLS/20 GiB 配置的模拟完成，无密码 argv/secret 写入。假命令从不调用 Azure，不能当作真实建库或密码交互验证。
- 脚本成功后读回部署 Succeeded、MySQL Ready、SKU/存储/自动增长/HA/备份/私网/委派/DNS ID、secure transport ON 和数据库字符集；仍不能证明 VNet 内 SQL/TLS 握手、独立数据库账户、Alembic、业务或网站验收。
- 未执行真实 `-Create`，未输入/生成真实密码，未委派子网或部署模板；助手仍仅云端只读。真实 Provider what-if、配额/权限/policy、创建结果和 SQL 连通性等待用户运行，整体计划仍未标记 Validated。

### 用户执行失败：secure 参数长度（dev-r2）

用户在 what-if 显示 5 create/5 ignore 并确认 y 后，再次出现 securestring 输入提示，随后 ARM 返回 `InvalidTemplate`，明确指出 `administratorLoginPassword.minLength=16`。可以确定提交给本次验证的值少于 16 字符，不能据此推定用户输入方式或要求提供密码；不降低安全要求。

本轮只读查询退出码 0：目标 MySQL/DNS 资源列表为空，同名部署历史列表为空；MySQL 子网仍为 `10.42.2.0/24`，已委派 `Microsoft.DBforMySQL/flexibleServers`，无 IP 配置。此时可经过脚本默认预检后，由用户重试创建模式，不删除或撤销委派；脚本本来允许相同 MySQL 委派，仍阻断占用/其他委派/目标资源冲突。

补充脚本提示和 README：CLI 可能在 what-if 确认后再次请求 secure 参数，每次填写同一完整的 16–128 字符强密码，不能以空值沿用；终端不回显为正常。修改仅提示，不改变调用、资源、minLength、失败保护或密钥处理。没有读取/记录密码、执行重试或创建云资源。PowerShell AST 无错误，实际默认只读预检退出码 0；真实建库仍未完成。

本次失败、重试核对及提示修改已同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7186388828)，ID `7186388828`。

### 现有 NSG 核验及显式保留（dev-r3）

阶段同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7248972109)，ID `7248972109`；不是数据库创建成功证据。

2026-11-29 只读核对：指定资源组中 MySQL/DNS、Container Apps 和 Jobs 仍不存在，ACA Environment Succeeded/Consumption。MySQL 子网已委派，新增关联 `vnet-sandbox-sea-mysql-nsg-southeastasia`。NSG Succeeded、本任务标签、只关联 MySQL 子网，无自定义规则；默认规则允许 VNet 通信和出站。活动日志仅读取时间/操作/状态，显示 2026-11-26T09:14:01Z 创建成功，未读取操作者身份，不以标签推定资源归属。

人类明确确认“确认该 NSG 可用于本任务；保留并按上述方式调整脚本”。据此更新 [MySQL 脚本](../../scripts/azure/New-AcaMySql.ps1)：增加显式 `-UseReviewedMysqlNsg`，每次核验固定 ID、任务标签、Succeeded、唯一目标子网及无自定义规则。默认无选项仍拒绝 NSG；其他 ID、规则/关联变化、子网占用、其他委派仍停止，不删除或修改 NSG。已存在正确委派不重复执行 subnet update，部署前读回委派与 NSG 关联。

增加 [聚焦脚本测试](../../tests/test_azure_mysql_script.py)，通过独立 PowerShell 子进程的假 `az` 验证 9 个场景：无显式批准、未知 NSG、关联消失、自定义规则、共享关联、标签不符、占用拒绝；已批准配置接受并兼容 ARM ID 大小写；正确委派不重写且部署失败立即停止。假命令对任何未预期写入直接报错，不访问真实 Azure 或获取密码。

真实验证：仓库根目录 `python -m pytest -q -p no:cacheprovider tests\test_azure_mysql_script.py`，退出码 0、9 passed、6.28 秒；此前 7 场景版本 7 passed、5.47 秒，后续补充两项保护后以 9 场景结果为准。PowerShell AST 无解析错误，实际 `.\scripts\azure\New-AcaMySql.ps1 -UseReviewedMysqlNsg` 默认只读预检退出码 0。此为脚本开发验证，不是独立 Test、真实创建或数据库验收。

本次仅修改当前任务脚本/测试及相关文档；保留同分支其他任务的未提交产品和文档改动，没有提交、推送或运行现有服务。助手未执行 `-Create`、NSG 修改、子网更新或任何云端写入。下一步用户运行带选项的默认预检，然后 `-UseReviewedMysqlNsg -Create`，自行完成密码和 what-if 确认；真实 MySQL、账户、SQL/TLS/迁移及应用发布仍未完成。

### 用户创建成功及 Azure 只读复核（dev-r4）

阶段同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272114854)，ID `7272114854`。

2026-11-30 用户在 PowerShell 执行 `.\scripts\azure\New-AcaMySql.ps1 -UseReviewedMysqlNsg -Create`，报告 MySQL `Ready`。随后对指定资源组执行 `az deployment group show`、MySQL ARM GET、`az network private-dns link vnet show`、`az network vnet subnet show` 和限定类型的 `az resource list`，检查退出码均为 0。

- 部署 `mysql-sandbox-first` 为 `Succeeded`，ARM 记录时间 2026-11-30 07:16 UTC；MySQL `Ready`，实际版本 8.4、`Standard_B1ms`、20 GiB、无自动增长/HA/跨区域备份、保留备份 7 天。
- 公网访问关闭，私有 DNS 链接为 `Succeeded`/`Completed`，子网 MySQL 委派和已批准 NSG 关联保留。`require_secure_transport=ON`，`sandbox` 库存在，字符集 `utf8mb4`，排序规则 `utf8mb4_0900_ai_ci`。
- 第二批资源创建完成，不再运行 `-Create`。上述为管理面证据：没有读取密码、连接 SQL、验证 VNet 内 DNS/TLS 握手或执行 Alembic。资源组未发现 Container Apps 或 Jobs；本轮未修改任何 Azure 资源、产品或测试。
- 下一步：确认隔离 ACA 初始化 Job 及最小权限，从 VNet 内验证 DNS/TLS，配置独立业务/迁移账户与 Key Vault 凭据，再运行受控迁移 Job。应用适配与首次网站部署、独立测试和发布审批仍未完成。

### 初始化准备（dev-r5，2026-11-30）

- 阶段同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272219366)，ID `7272219366`。
- 临时秘密处理决定同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272243456)，ID `7272243456`。
- Vault 保护启用同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272395473)，ID `7272395473`。
- 用户要求说明并完成初始化，随后部署应用；确认由用户执行脚本、持有管理员密码、启用 Key Vault purge protection，并接受临时存放该密码供初始化 Job 使用，成功后移除引用并删除秘密。助手未获代执行云端写入授权。
- 用户启用保护后，助手只读 `az keyvault show` 验证 `enablePurgeProtection=true`、RBAC 已启用、软删除 90 天。永久删除保护不可关闭，删除后的秘密在保留期内仍可恢复。
- 本机 Alembic 当前包含 `0001_initial` 至 `0004_pat_credential`；当前 `head` 不能代表待完成的 worker 控制协议最终 schema。Job、身份、角色、账号、凭据、SQL/TLS 验证和迁移均尚未创建或执行。后续须基于经过核验的发布候选镜像运行迁移，不混入同分支其他未提交任务。
- 官方说明：[ACA Job](https://learn.microsoft.com/en-us/azure/container-apps/jobs) 可使用手动触发和同环境网络；[ACA secrets](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets) 支持托管身份读取 Key Vault，并说明 Job 启动权限可能通过覆盖执行模板取得 Job 密钥和身份，不能仅依靠隐藏 `listSecrets` 保密。初始化应限制可启动、修改 Job 的主体和镜像来源；迁移 Job 不获得管理员凭据或 Sandbox 权限。
- 首次只读探测 `az keyvault secret list` 返回 `ForbiddenByRbac`（`Microsoft.KeyVault/vaults/secrets/readMetadata/action`），没有读取任何秘密值；当前 Azure CLI 登录主体无法列出/管理该 Vault 的秘密。需由获授权管理员按组织流程授予该专用 Vault 的 `Key Vault Secrets Officer`；助手不代为加权或绕过。Azure CLI 核验该内置角色包含 `Microsoft.KeyVault/vaults/secrets/*`，故权限覆盖此 Vault 全部秘密。
- 已新增隔离的 bootstrap 容器和 PowerShell 编排脚本。容器只执行 TLS/账户初始化，不含 Alembic；创建 `sandbox_app`（DML）及 `sandbox_migrator`（schema 级 DDL/DML）用户，密码来自 Key Vault secret-backed 环境变量，不经命令行或 stdout。Job 使用用户分配身份，对三个固定秘密分别授予 Secrets User，对 ACR 授予 AcrPull；固定构建 digest，Manual、并行 1、自动重试 0；默认只读，`-Prepare` 创建但不启动，`-Run` 仅在无既有执行记录时运行一次。
- 失败、部分创建或执行结果未知时保留现场、停止，不自动重跑/清理。Job 启动权限能控制其秘密与身份，所以不得开放给不受信任主体。用户尚未创建三个 Key Vault secrets；本轮没有 ACR build、身份/RBAC/Job 创建、数据库登录或 SQL 写入。
- 开发验证：`python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py`，18 passed；Python AST 和 PowerShell AST 检查通过。实测 MySQL ARM 查询 Ready/private/host 与 require_secure_transport 查询，后者成功返回 ON；Key Vault secret list 的真实数据面访问被 RBAC 拒绝。没有真实 DNS/TLS/SQL 连接测试。
- 相关官方依据：[ACA Jobs 和权限风险](https://learn.microsoft.com/en-us/azure/container-apps/jobs)、[ACA Key Vault secret reference](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets)、[Key Vault Secrets Officer](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/security#key-vault-secrets-officer)、[MySQL 账户创建](https://learn.microsoft.com/en-us/azure/mysql/security/security-how-to-create-users)。本轮 Azure 专用 MCP 文档/schema 工具在 harness 中不可用；角色权限以本机 Azure CLI 实际读取到的 definition 核验，Job CLI 参数以安装扩展 help 核验。
- 该工作不运行 Alembic。当前 schema head 仍未含 worker 控制协议，需先完成已批准的产品实现及独立 Test；不使用当前 head 作为最终上线 schema。应用构建、业务验收、迁移和首次部署均未完成。

阶段同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272638085)，ID `7272638085`。

### 初始化权限路径修订（dev-r7）

- 上述 `az keyvault secret list` 的 Forbidden 只证明当前 CLI 主体不能读取秘密元数据；没有读取秘密值。它不要求把 `Key Vault Secrets Officer` 授给脚本操作者。
- `Initialize-AcaMySql.ps1` 不再调用 Key Vault secret list，也不读取秘密数据面。Job 改用三个固定的无版本 URI；Azure Container Apps 在 Job 启动时使用其专用身份读取最新版本。管理员需保持秘密稳定，直到单次 Job 完成。
- 增加 `-ConfirmSecretsReady` 显式门槛，`-Prepare` 与 `-Run` 均要求此参数；它是由用户确认授权秘密操作者已创建并启用三个固定名称的秘密，不是脚本自动核验结果。
- 推荐最小权限做法：由组织授权的 Key Vault 操作者创建/确认这三项秘密。只有用户需要自行管理秘密时，才考虑在专用 Vault 范围授予 `Key Vault Secrets Officer`；该角色可管理 Vault 中全部秘密，不涉及订阅级授权。
- 调用者仍需单独具备 ACR build 和为 Job 身份创建精确范围 role assignments 的管理面权限；当前尚未核验。尚未创建秘密或运行 `-Prepare`，也未做 Azure 写入、镜像构建、SQL 登录或迁移。
- 本地复核：`python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py tests\test_aca_mysql_init_script.py`，21 passed；PowerShell AST 检查通过；实际只读预检退出码 0，明确未查询 Key Vault 秘密 metadata/value。`git diff --check` 通过。上述未构建/推送镜像、未创建身份/角色/Job、未执行 SQL，不是独立 Test 或云端集成验证。计划保持 `Approved`，不能标记 `Validated`。
- 官方依据：[ACA Key Vault secret reference](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets) 支持托管身份读取 Key Vault；无版本 URI 指向最新版本。当前 Job 通过启动时读取，不应在一次性初始化期间轮换这些秘密。

阶段同步：[权限路径更正](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7272729691)，ID `7272729691`。该评论实际通过 `gh` CLI 发布，未按本机规定的 GitHub MCP 路径完成；记录此流程偏差，不再使用该回退路径。

### Azure 策略与现有资源只读复核（2026-12-01）

- 阶段同步：[只读核对评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7299740395)，ID `7299740395`。
- 只读检查范围为任务资源组、相关管理组策略集、Azure Policy 状态及近 30 天有限活动日志；未修改 Azure、未读取秘密、未创建或启动应用和 Job。资源组级 `az policy assignment list --include-inherited` 因本机 CLI 不支持该选项失败；去掉选项得到空列表并不能证明没有继承策略。随后直接读取根管理组的已知策略分配和策略集。
- Vault 公网 `Disabled` 的组织级 modify 已从活动日志确认；资源组资源清单未列出私有端点。ACR Basic 状态 Succeeded、公网 Enabled、admin 关闭；ACA Environment Succeeded、外部模式且公网 Enabled。这些是管理面配置，不证明镜像构建、拉取或网站公网访问成功。
- MySQL 管理面状态 `Stopped`、公网 Disabled，按当前只读观察必须由有权限人员启动后才能运行数据库初始化；`require_secure_transport` 本轮读取因 Stopped 返回 `ServerUnavailableForOperation`，2026-11-30 的 ON 是历史结果，不代表本轮已复核。私网 DNS/TLS/SQL 均未实测。
- Policy 状态中，ACR 私有链接、ACR 不限制网络及漏洞评估为 audit/auditIfNotExists 非合规；Key Vault 私有端点及诊断、MySQL TLS 版本及 Entra-only、两个子网 NSG 也有审计非合规。上述不是 deny 结果，策略状态可能滞后；实际子网列表显示两个子网均已关联 NSG，不以单次审计代替实时配置。
- MySQL 活动日志显示 Defender 的 `DeployIfNotExists` 曾对 MySQL 执行成功；这不是数据库登录或应用发布成功的证据，计费需按组织和实际配置另行核对。
- 根管理组 `MCAPSGovDenyPolicies` 的禁用资源类型列表为 Classic 类型，未列出 `Microsoft.App/containerApps` 和 `Microsoft.App/jobs`；另一根策略 `Block Azure RM Resource Creation` 的实际规则针对特定 Classic 资源并有资源组标签条件，不能仅凭显示名判断阻止 ACA。其他约束、实时 policy/权限/配额以及后续具体应用模板尚未完整验证，不能保证未来创建或公网入口成功。
- 创建初始化 Job 的现有脚本仍依赖 Key Vault；将凭据改为 ACA Secrets 只是待评估方案，并未获批准或实现。API/worker 维护协议、候选版本、迁移及 GitHub Environment 审批仍未完成验证。

### ACA 原生 Secrets 实施（dev-r8，2026-12-01）

- 新批准：用户明确要求因组织策略停止使用 Key Vault，测试系统改用 ACA Secrets 并继续实现。此决定覆盖先前的 Key Vault 密钥存储方案；批准仅限本地实现及验证，用户仍执行云端写入。不删除已有 Vault、不修改组织策略、不启动共享服务。
- 实施顺序：①更新既有需求/设计及 Azure 计划的秘密配置；②新增 secure 参数 Job Bicep，修改初始化脚本移除 Key Vault、定范围权限只留 ACR；③增加原生 Secrets/secretRef、零重试、单次执行及异常停止的模拟测试；④本地编译/测试/只读预检，保存真实证据并通过 MCP 同步 #1。
- 适用 AC：AC-02 私网 TLS、AC-03 初始化与迁移边界、AC-09 密钥不入源码/镜像/日志、AC-12 本机不动。账号及 SQL 逻辑不变，不重开 worker/业务范围。
- 输入已重新读取：工作流、README、需求、设计、最新开发记录与 #1；保留同分支其他未提交变更。实施前既有只读证据显示 MySQL Stopped；下述本轮实际预检更新为 Ready，未由助手执行启动。
- 开始实施同步：[评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7299858428)，ID `7299858428`，通过 GitHub MCP 追加，无正文/标签修改。
- 逐文件：新增 `infra/aca-mysql-bootstrap.bicep`，三个必填 `@secure()` 参数直接映射原生 Secrets，环境变量仅 `secretRef`；脚本删除 Vault 检查/绑定，只留 AcrPull。`-Prepare` 用原生 CLI 隐藏提示及仅资源 ID 的 what-if 创建但不启动，交互调用不捕获 stdout，避免吞掉审核提示；`-Run` 保留确认与单次执行门槛，核对原生秘密/环境、300 秒 timeout 与实际 `manualTriggerConfig` 并行/完成字段（修正旧 CLI 回读层级），不读回秘密值。
- 直接相关文档：需求 r5、设计 r7、Azure 计划 r11 和 README 更新为 ACA 原生 Secrets；明确 App/Job 间不能共享秘密、用户长期保存账号连接串、人工清理一次性 Job。初始化 SQL/TLS 与账号权限逻辑未变，未修改其他产品。
- 测试：扩展 `tests/test_aca_mysql_init_script.py`，模拟 Prepare/Run 成功、外部引用拒绝、重复/错误秘密、明文环境值拒绝、错误数据库、自动重试拒绝、既有执行阻止重跑、部署/执行失败停止及数据库 Stopped 保护；真实编译模板验证三个必填 secureString、无秘密 outputs、秘密只经 secretRef 注入。原有 bootstrap 与 MySQL 脚本测试保留。
- 最终验证：仓库根目录设置 `PYTHONDONTWRITEBYTECODE=1`，运行 `python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_init_script.py tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py`，退出码 0，32 passed，21.26 秒。中间先有 31 场景通过；新增编译测试后曾 1 failed/31 passed，原因为 Bicep 输出 `securestring` 而断言用 `secureString`，按 ARM 类型大小写不敏感修正，仍严格拒绝非 secure 类型；两次 32 场景回归均通过，最后一次含 what-if 可见性断言。
- 其他真实验证：`az bicep build --file infra\aca-mysql-bootstrap.bicep --stdout` 成功，核对仅一个 Job/无 outputs/三项 secure 参数及 Manual/1/1/0/300 秒；与脚本完全相同的显式订阅 Bicep version/build 命令成功，未安装/升级工具。PowerShell AST 和 `git diff --check` 均通过。
- 本轮真实只读 `.\scripts\azure\Initialize-AcaMySql.ps1` 退出码 0，不访问任何 Vault 或 listSecrets。限定 MySQL ARM 再读 state Ready/public Disabled，预检已核验 secure transport ON；这是管理面状态，不等于私网 DNS、TLS 握手或 SQL 登录。没有创建/启动应用或 Job、镜像构建/推送、身份/RBAC/秘密写入、SQL 或迁移。
- 当前结论：原生 Secrets 初始化设置本地实现及开发验证完成，等待用户执行 `-Prepare`，核对后单次 `-Run -ConfirmSecretsReady`；云端 policy/写权限、Job/SQL 集成和独立 Test 未验证。整体计划保持 Approved，非 Validated；应用/worker/Actions 的未完成项不因本轮改变。
- 实施/验证完成同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7299997749)，ID `7299997749`，通过 GitHub MCP 成功追加；本机已保存与 Issue 已同步分别留证。

### 用户准备成功后的 Windows 查询修复（dev-r9，2026-12-01）

- 用户 `-Prepare` 经两轮安全输入后返回 `trigger:properties.configuration.triggerType was unexpected at this time.`；截图中的三个 Secrets 并非缺失。只读复核 ARM 部署 `mysql-bootstrap-first` 为 Succeeded，记录时间 `2026-12-01T05:02:33.877906+00:00`；Job 为 Succeeded/Manual，秘密名称及三个 secretRef 正确，执行列表为空。部署过程中的 Failed/Schedule 观察已被此成功状态取代，不能据旧观察重建资源。
- 根因：`Get-BootstrapJob` 的无空格 JMESPath 中 `length(...)` 经 PowerShell 传给 Windows `az.cmd`，在启动器的条件块内被 cmd.exe 当成控制括号解析。原有 PowerShell function 假 `az` 不经过 `.cmd`，因此此前 32 项测试未覆盖真实调用边界。
- 先新增原生 `.cmd` 回归：直接转发参数的简化启动器两项均通过，不能复现；改为匹配实际启动器的条件块转发后，Windows PowerShell 5 复现相同错误，PowerShell 7 也失败。后一失败的诊断输出还触发 Python 默认 GBK 解码错误；新测试显式解码显示诊断，不放宽返回码或参数完整性断言。
- 最小实现：查询改为投影容器名称，由 PowerShell 校验数量；仍拒绝 null、空和多容器，不降低 Manual/1/1/0/300 秒、固定环境/身份/digest、秘密引用及目标校验。Bicep 和数据库 SQL 逻辑均未改变，无需重新部署或填写秘密。
- 无参数模式在发现已有 Job 时复用 Run 前全部核验，并在启动语句前明确返回；不新增云端写入模式。README 补充首次准备与已有 Job 恢复路径，明确禁止重跑 Prepare。
- 验证：设置 `PYTHONDONTWRITEBYTECODE=1`，执行 `python -m pytest -q -p no:cacheprovider tests\test_aca_mysql_init_script.py tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py`，最终退出码 0，39 passed，25.23 秒。含 Windows PowerShell 5 和 PowerShell 7 原生 `.cmd` 参数完整性回归、null/空/多容器拒绝，以及已有 Job 只读成功/既有执行阻止重跑；保留原测试。中间修复后 37 项通过，补齐容器边界后以 39 项为准。
- 使用真实安装的 `az.cmd` 与 `WindowsPowerShell\v1.0\powershell.exe -NoProfile -NonInteractive -Command '& .\scripts\azure\Initialize-AcaMySql.ps1'` 进行云端只读核验，退出码 0。完整 Job 配置、ACR 镜像 digest、精确 AcrPull 及无执行历史均通过；MySQL Ready/private/TLS ON 亦经预检。没有调用 listSecrets、读回秘密值或访问弃用的 Vault。
- PowerShell AST 检查通过。基线仍为 `790e13e` 加本机未提交改动，保留其他任务内容；未提交、推送、创建资源、启动 Job、连接 SQL、运行 Alembic 或部署应用。
- 下一步仅由用户执行 `.\scripts\azure\Initialize-AcaMySql.ps1 -Run -ConfirmSecretsReady` 一次。成功后再核对实际 Job/SQL/TLS 证据；失败或未知结果保留现场，不重跑。worker/API 控制协议、最终迁移、独立 Test、应用与 Actions 发布仍未完成；计划保持 Approved，非 Validated。
- Issue 阶段评论已通过 GitHub MCP 同步：[修复与只读核验](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301519806)，ID `7301519806`；不将本地修复当作云端账号初始化成功。

### 首次执行失败：两个账号密码相同（dev-r10，2026-12-01）

- 用户执行 `-Run -ConfirmSecretsReady` 后，执行 `job-mysql-bootstrap-272qnuc`（开始 `2026-12-01T05:13:55+00:00`）返回 Failed。本轮只读查询确认只有该一次执行；Job 本体仍 Succeeded/Manual，MySQL Ready，公网 Disabled。副本 `job-mysql-bootstrap-272qnuc-nhzr6` 的容器 Terminated、restartCount 0；副本 API 未返回 exitCode，不能伪造退出码。
- 通过真实 `az containerapp job logs show` 读取该执行的 `mysql-bootstrap` 容器日志，只输出固定允许列表诊断，不打印原始日志或任何凭据。日志获取退出码 0，11 行中识别到 traceback 与明确错误 `The application and migration credentials must be distinct.`。
- 对照 `infra/mysql-bootstrap/bootstrap.py`：`run()` 首先调用 `_settings()`，后者解析两个连接串并比较解码后的密码；相同则抛出上述错误。`_connect()` 和全部 CREATE USER/GRANT 位于其后，因此本次在连接数据库前退出，没有执行账号 SQL；这也不能证明真实网络/TLS/SQL 正常。
- 根因是秘密配置，不是本轮 Windows 查询修复，也不需要重新构建、部署 Job 或改数据库权限。未读取秘密值，不推测用户的具体输入内容，不要求在聊天或参数中提供密码。
- 恢复仅限本次已确认的连接前校验失败：用户在现有 Job 的 Secrets 中编辑 `mysql-migration-database-url`，保留 sandbox_migrator 用户、已批准主机、3306 和 sandbox，只改为独立随机密码并私下保存。秘密更新后由用户手动启动同一 Job 一次，保留旧失败记录并观察新执行；本机脚本继续拒绝已有执行记录，不增加通用重跑开关。
- README 增补上述受限恢复条件。无产品/脚本/模板变更，聚焦代码测试不重复运行；dev-r9 的 39 项通过不冒充本次真实 SQL 验证。助手没有修改 ACA Secrets、启动 Job、删除历史或连接数据库。
- 当前阻塞：等待用户修改迁移账号连接串中的密码并进行这一次已核对的恢复执行。成功后仍需核验新执行的账号/TLS 结果，后续迁移、worker/API 控制协议、独立测试及应用发布未完成。Azure 计划修订 r13，仍 Approved。
- 本机记录已保存，Issue 阶段评论已通过 GitHub MCP 同步：[首次执行失败诊断](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301639638)，ID `7301639638`。

### 用户恢复成功：账号初始化与 TLS 验证完成（dev-r11，2026-12-01）

- 用户提供门户成功截图；随后助手只读核对执行列表及该执行的容器日志。新执行 `job-mysql-bootstrap-5uwseeu` 为 Succeeded，开始 `2026-12-01T05:21:00Z`、结束 `2026-12-01T05:21:27Z`，耗时 27 秒。旧执行 `job-mysql-bootstrap-272qnuc` 的 Failed 记录保留，不将旧失败当作当前结果。
- 指定新执行的 `mysql-bootstrap` 日志只匹配固定成功消息，实际命中一次：`Database TLS verified; application and migration accounts created and verified.`。列表及日志命令退出码均为 0；未打印原始日志或凭据。
- 结合审核的初始化代码，确认本次 Job 已通过私网连接 MySQL、验证 TLS、创建并授权 `sandbox_app` 和 `sandbox_migrator`，并分别使用两账号完成 TLS 登录验证。此前密码重复的初始化阻塞已解除；这是该次实际 Job 的数据面证据，不是完整产品验收或独立 Test。
- 本次没有运行 Alembic 或创建业务表，没有部署 API/worker/web，也未验证网站或 Actions。后续仍需完成最终迁移/发布候选所需的 worker/API 控制协议、独立测试和发布门禁，不能直接把当前 head 当作最终发布迁移。
- 不再执行 Prepare/Run 或在门户重复启动该初始化 Job；保留当前成功/失败执行证据。两个长期连接串继续由用户私下保存，后续 App/迁移 Job 分别配置原生 Secrets，不能假设自动共享。一次性 Job/管理员 Secret 的清理需要对应执行授权，本轮不删除。
- 助手只做 Azure 只读核验并更新本机阶段记录，未读取秘密值、更新资源、启动 Job、连接 SQL、提交或发布。无代码变更，不重复运行 pytest。计划修订 r14，仍 Approved，非完整发布 Validated。
- 本机记录已保存，Issue 成功节点已通过 GitHub MCP 同步：[初始化与 TLS 实测成功](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301731258)，ID `7301731258`。

### 首次建表及三应用上线实施（dev-r12，2026-12-01，本地交付，云端待执行）

- 用户要求继续建表、部署并说明 `.env` 配置。核验 `.dockerignore`、实际 Dockerfile 和独立 bootstrap 构建上下文：本机 `.env` 未上传，也没有自动转换成 Azure 配置；目前只配置过初始化 Job 的三个原生 Secrets。
- 本轮表单明确批准 `first-deployment`：本轮先迁移现有 schema 和部署完整测试网站；升级维护/排空/恢复及 Actions 后续实施，首发脚本拒绝更新已有应用。输入需求 r6、设计 r8、计划 r15 已保存，用户继续执行云端写入。
- 实施依赖：①云端安全配置/建表入口与聚焦测试；②迁移 Job、三应用 Bicep、专用 Nginx 镜像/非秘密配置模板；③准备/迁移/首发脚本和失败保护测试；④配置分配与实际操作说明、编译/测试/构建及 Issue 同步。
- 保留当前分支和所有既有改动。首发候选需明确记录当前工作树的源码哈希及镜像 digest，不用 HEAD 冒充工作树版本；不读取实际 `.env` 或其副本。没有独立 Test 或云端部署成功结论。
- 实施开始已通过 GitHub MCP 同步：[阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7301975381)，ID `7301975381`。
- 逐文件实现：新增 `backend/cloud_first.py`，只供云端入口验证 app/migrator、指定服务器/库与必需 TLS；首建迁移拒绝任意表/视图，固定 `0004_pat_credential`，验证迁移头和表集合，SQL 错误仅报类型/数值错误码，不输出连接串。API 强制两个独立 32+ 字符签名秘密；本机启动入口及产品业务代码不改。
- 新增两个首发 Bicep：迁移 Job 只持迁移账号；API 持应用 URL/两签名秘密/云 OAuth secret，worker 只持应用 URL，web 无秘密。三应用独立身份，web external 8080、API internal 5000、worker 无入口且 1/1 副本；API/worker 同 backend digest。API 用数据库相关 readiness/startup，不用依赖故障 liveness；worker 不复用旧 30 秒 heartbeat，真正 HTTP 健康与升级控制明确后置。
- 新增 `frontend/Dockerfile.aca` 与 `nginx.aca.conf.template`，保留原本机 Dockerfile/Compose。环境变量仅替换 API_HOST，代理到 API 的真实内部 FQDN，系统 CA/SNI/主机名校验开启；HTTPS 头固定，OAuth 不记录查询参数/错误日志，不传播客户端自带的转发链。限流按实际对端地址，ACA 代理可能共享，未宣称逐用户独立限流已实测。
- 新增 `Deploy-AcaFirst.ps1`：无参数只读；Prepare 只允许新专用镜像仓库/身份/迁移 Job，允许列表复制 30 个当前源码文件至唯一临时目录、核验复制哈希、云构建 Linux/amd64 两镜像并固定 digest；Migrate 有秘密确认、无历史、零重试/有界等待和精确候选配置校验；Deploy 要求唯一成功迁移/未变源码/ACR digest/四身份拉取权限/目标 Group ID 与区域/两身份精确 Group 数据角色，拒绝任何已有目标应用。用户 what-if 后才部署，最后真实 HTTPS 首页/API 数据库健康检查；无自动回退、覆盖或 Git 操作。
- 新增非秘密 `aca-first.settings.example.json`，用户副本 `.azure/first-deployment.settings.json` 加入 Git 忽略。README 增补配置分配表、门户位置、安全输入与不共享规则、独立 OAuth/实际域名、明确测试 Group 范围授权和 Prepare/Migrate/Deploy 步骤。`Container Apps SandboxGroup Data Owner` 实读 GUID 为 `c24cf47c-5077-412d-a19c-45202126392c`，包括该组全部数据面/凭据操作，不冒称最小定制角色，不自动授予。
- 本机镜像验证的真实失败：最初 quiet 构建和随后完整诊断构建均在下载 Flask 元数据时失败；后一日志明确 `files.pythonhosted.org` TLS handshake failure。普通容器的 PyPI 索引读取成功，不代表该文件下载成功。没有禁用 TLS、使用 trusted-host 或修改依赖版本。
- 随后利用既有 Dockerfile 的 `PIP_INDEX_URL` 参数，以公开 HTTPS `https://pypi.tuna.tsinghua.edu.cn/simple` 完成仅本机 backend 验证构建，Linux 导入、Alembic revision 与系统 CA 信任库通过。生产首发脚本仍使用 ACR 默认包源，没有偷偷加入镜像源或失败回退。web 独立 Linux 构建及官方 entrypoint envsubst 后 `nginx -t` 通过。全部临时容器 `--rm`、唯一临时上下文和本轮镜像已清理，不触及本机运行服务或共享镜像。
- 真实 Windows PowerShell 5 默认预检退出码 0，现有目标应用 0；网站/回调为 `ca-sandbox-web.ambitiousglacier-78f02840.southeastasia.azurecontainerapps.io` 对应 HTTPS origin 与 `/api/auth/callback`。实际无 mock 的 PS5 源码允许列表/哈希也通过，30 文件，哈希 `8c73ff0bd0c0daf5aad1f5cf2853978f0b170f467608402d2c9780875dce1092`。未读取 `.env` 或执行 Azure 写入。
- 开发测试新增覆盖 URL 拒绝/错误不泄漏密码、TLS/账号隔离、真实临时 SQLite 首建/第二次拒绝/已有表视图拒绝、签名秘密独立性、编译后模板秘密/入口/身份形状，以及双 shell 的准备/迁移/发布、构建失败、既有制品/应用、旧执行/失败/未知结果、候选变更/命令篡改、ACR/Group 权限/区域/非秘密配置保护。既有测试保留。
- 双 shell 扩展时曾有 18 个 PS5 fixture 失败，均为 `Get-FileHash` 未发现；独立真实 PS5 的原生哈希调用正常。测试在覆盖 Utility 命令前显式加载 `Microsoft.PowerShell.Utility`，未修改产品以迎合 mock；针对两个 shell 的 inspect 场景复测均通过。完整最终回归结果待本轮命令返回后补录，不使用较早 22/64 项通过代替。
- 之后完整回归真实返回 6 failed、90 passed、1 skipped / 94.71 秒，揭示产品端 PS5 JSON 枚举兼容缺陷：函数末尾直接管道 `ConvertFrom-Json` 会把 `[]` 当作一个结果、把仓库名称数组嵌套，造成无历史被误判、缺角色错误不明确及已有镜像仓库保护失效。独立 PS5 最小探针证实直接返回 count=1、显式 `return (...)` count=0；`Read-Az` 已沿用初始化脚本的显式返回模式修复，不放宽任何保护。18 个 PS5 全流程场景复测全部通过 / 28.83 秒，PS7/全部部署回归仍等待最终结果。
- 最终回归：`python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py tests\test_aca_mysql_init_script.py tests\test_aca_mysql_bootstrap.py tests\test_azure_mysql_script.py tests\test_migrations.py`，退出码 0，**96 passed、1 skipped / 88.93 秒**。含两份首发 Bicep 实际编译、PS5/PS7 共 36 个隔离全流程场景。未配置获授权专用 MySQL 迁移测试库，故原真实 MySQL 集成用例按既有门禁跳过；临时 SQLite 首建测试不能替代云端 MySQL 建表验证。
- 最后真实 PS5 无参数预检再次通过，退出码 0，目标应用数仍 0，未读 `.env`。`git diff --check` 通过。仅本轮拥有的镜像、容器、暂存目录及 session 内 4 个临时构建辅助/日志文件已清理，没有清理全局 Docker 缓存或停止共享服务。
- 本轮尚未云端 ACR 构建、创建四身份/迁移 Job、运行 Alembic 或部署三应用。下一步由用户执行 README 的 Prepare → Migrate → 独立非秘密配置/OAuth/测试 Group 授权 → Deploy；秘密只在本机 CLI 安全提示输入，不发到 Issue/聊天。任何失败保留现场；独立 Test、业务验收、后续升级与 Actions 审批闭环仍待后续阶段。
- 本地交付及验证已通过 GitHub MCP 同步并读回核验：[dev-r12 交付评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7302526035)，ID `7302526035`。14 个本轮交付文件均已检查存在/非空、无行尾空白且有末尾换行；个人配置 Git 忽略生效。

### 首次迁移 URL 解析失败与受限恢复（dev-r13，2026-12-01）

- 输入：用户运行 `-Migrate -ConfirmSecretsReady` 返回 Failed。继续同分支/目录、需求 r6、设计 r8 首发范围，不修改应用镜像/迁移/本机 `.env`，云端写入仍由用户执行。
- 实际只读：Job `Succeeded`，执行 `job-sandbox-first-migration-p9o93ya` 从 `2026-12-01T06:21:42Z` 开始，状态 Failed；候选 sourceHash 仍为 `8c73ff0bd0c0daf5aad1f5cf2853978f0b170f467608402d2c9780875dce1092`，backend digest `sha256:f11f7cb0840f184864e105add038f871f77b0c8a8efb7aceb63bf53ba10bfa73`。
- 原副本已清理，replica list 为空、直接 logs show 失败；改读既有 Log Analytics，未重启 Job。最初查询旧 `_CL` 表 SemanticError，随后双引号被 `az.cmd` 转发影响的 KQL 也失败；按实际 `ContainerAppConsoleLogs` 表和单引号 KQL 查询成功。未绕过权限或开启 debug，原始日志仅在内存检查。
- 唯一控制台记录为固定消息 `First deployment configuration rejected: DATABASE_URL is not a valid MySQL URL.`。执行模板使用同一个已验证 backend digest、`python -m backend.cloud_first migrate`；Job 的 `DATABASE_URL` 正确引用原生 `migration-database-url`。依据该候选入口，此错误出现在连接/SQL 之前，不是 Alembic DDL 执行失败。不读取 Secret 值，因此不推断其具体错误字符。
- 用户通过表单确认已在门户修正完整迁移连接串，未提供秘密。助手未代为修改 Secret、MySQL 密码、启动执行或部署应用。
- 补齐脚本受限恢复：Migrate/Deploy 可显式传 `-InvalidUrlFailureExecution <执行名>`。验证失败存在且最早、执行唯一容器的候选镜像/命令，以及七天内该执行/容器唯一精确的解析失败日志与 digest；不输出原始日志，缺证据即停止。仅过滤这一条无 SQL 失败，其他既有执行/未知/第二失败仍按原门禁拒绝，已有成功禁止再次 Migrate；Deploy 仍要求剩余恰好一个成功。保留历史，不重新构建、不授新权限、不弱化空库验证或零自动重试。
- 开发验证：`python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py` 退出码 0，**64 passed / 97.18 秒**（PS5/PS7；新增恢复迁移/部署及缺证据、SQL 错误、不同镜像、第二失败、已有成功拒绝）。未改 backend/镜像/Bicep，未重跑无关测试或构建。
- 实际无 mock 的 Windows PowerShell 5 单独调用只读证据校验函数，针对真实执行验证成功，退出码 0；只核验证据，没有运行完整 Migrate 或调用 start。README 已补修正 Secret、恢复迁移及 Deploy 同参数步骤。后续业务建表、健康及登录仍以用户真实执行为准，不能用恢复校验冒充建表成功。
- 六个恢复交付文件存在/非空、末尾换行及 whitespace 检查通过；GitHub MCP 已同步并读回核验：[dev-r13 失败诊断与恢复评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7303089667)，ID `7303089667`。

### 第二次连接前失败：资源/Secret 名称澄清与保存核验（dev-r14，2026-12-01）

- 新执行 `job-sandbox-first-migration-fmf3i6e` 在 `2026-12-01T06:42:12Z` 开始，Failed；直接副本为 Terminated/restartCount 0，控制台仍为固定的 URL 解析失败消息。Log Analytics 最初尚未摄入，直接日志先定位，后续持久日志也已核验。MySQL Ready/private。此次同样未建立连接或执行 SQL。
- 初始只读 Job 活动记录显示最后成功 write 在 `06:19:07Z`，systemData.lastModifiedAt `06:18:48Z`，早于两次启动，没有中间修改成功证据。先前只依据人类“已保存”的确认、未核对是否落到正确资源便建议恢复，检查不足。
- 澄清表单中用户明确 `jobLocation=bootstrap`，核对的是 `mysql-migration-database-url`，并询问与 `mysql-bootstrap-admin` 的关系。已说明管理员纯密码不是建表凭据；旧初始化 Job 的完整 migrator URL 应由用户私下配置到新 `job-sandbox-first-migration` 的 `migration-database-url`，Secrets 不共享，不更换数据库密码。
- 用户随后确认正确 Job 保存。只读核验新 Job Succeeded，systemData.lastModifiedAt 已为 `2026-12-01T08:14:18.4487044Z`，存在原生 `migration-database-url`；未读取其值。管理面保存证据不等于密码/SQL 成功。
- 脚本紧密相关修复：恢复参数改为执行名数组，保留原单名兼容；逐条完整核验每次连接前错误后才过滤，未列出失败、其他错误或任何缺证据仍拒绝。Migrate 新增 Job 必须晚于各次失败保存的门禁，避免错误资源或未保存便重试；Deploy 携带同一组编号并重验证，仍要求剩余恰好一个成功。无自动重跑、历史删除、秘密读取或应用更新。
- 本轮首轮测试真实为 1 failed、73 passed / 114.19 秒：PS7 ConvertFrom-Json 把日期转为 DateTime，隐式字符串化丢失 UTC 后被当成本机 +08:00，保存门禁误放行。新增 `ConvertTo-UtcTimestamp` 正确处理 UTC/Unspecified 日期对象及字符串；不改测试断言，失败场景复测覆盖。
- 同时调查到 PS5/PS7 源码哈希不同并非文件变动：仅 `frontend\package.json` 和 `frontend\package-lock.json` 的 Sort-Object 顺序不同。PS5 仍为已部署候选 `8c73ff0bd0c0daf5aad1f5cf2853978f0b170f467608402d2c9780875dce1092`，PS7 为 `ae80478d22d0347f6c049b99d017800d0336d82e55cf953452ec0cdd87f6969b`。本轮保留已构建候选算法、不改写 hash、不重建镜像；README 明确本批须沿用 Windows PowerShell 5。跨 shell 的规范化哈希后续单独处理，不谎称两 shell 源码哈希相同。
- 最终 `python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py` 退出码 0，**74 passed / 118.30 秒**，PS5/PS7 覆盖正确保存、多失败恢复/部署和任一 SQL 错误仍拒绝。未修改应用源码、迁移或 Bicep，不重复构建或无关回归。
- 真实 Windows PowerShell 5：默认只读预检 → 当前源码哈希 → 完整候选配置/ACR digest → 两次失败模板/持久日志 → 正确 Job 保存时间 → 无其他执行，全部通过、退出码 0，目标应用 0。仅手动调用只读函数，没有运行 start 或迁移；没有读取 `.env`/Secret、云端写入、提交/推送或干预共享服务。下一步由用户沿用 PS5，传两次编号单次执行迁移，成功后再配置并部署网站。
- 六个交付文件保存及 whitespace 检查通过；GitHub MCP 已同步并读回核验：[dev-r14 资源澄清与保存门禁评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7305254288)，ID `7305254288`。

### 真实云端业务建表成功（dev-r15，2026-12-01）

- 用户在原 Windows PowerShell 终端运行 Migrate 并携带两次已核验的连接前失败编号，返回迁移成功；执行 `job-sandbox-first-migration-5yqyw8e` 已只读核验 Succeeded，`2026-12-01T08:36:28Z` 至 `08:37:03Z`，35 秒。旧两次 Failed 均保留，没有删除或复写历史。
- Log Analytics 对该执行副本只匹配固定成功消息 `First database migration succeeded at revision 0004_pat_credential.`，命中 1 次；查询退出码 0，未显示原始日志或秘密。依据对应固定镜像入口，已实际完成私网 TLS 连接、空库检查、显式 Alembic 升级、迁移头与完整表集合验证：`users`、`sandbox_requests`、`sandbox_resources`、`audit_events`、`alembic_version`。
- 应用 list 仍为空，网站尚未发布；不再次运行 Prepare、Migrate 或账号初始化。助手本轮仅只读核验与记录，未读取 `.env`/Secret 或执行云端写入；没有代码变更，不重复运行 pytest。
- 下一步按 README 填写非秘密配置副本（模板保持占位符；管理员填 GitHub login，不是显示名）、独立云端 OAuth、测试 Group 精确范围权限，再运行 Deploy 并携带原两次失败编号。四个应用秘密由用户在安全提示输入，不能从 Job 自动共享。独立 Test、真实登录/业务接受及后续 Actions 仍未完成。
- 配置副本 `.azure/first-deployment.settings.json` 当前尚不存在，仅检查存在性、未读任何配置值；README whitespace 检查通过。GitHub MCP 已同步并读回核验：[dev-r15 真实业务建表成功](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7305862619)，ID `7305862619`。

### README 部署导航与步骤纠正（dev-r16，2026-12-01）

- 用户指出此前“按 README 第 3～5 步完成 OAuth、Group 授权后再部署”无法定位。实际有两个问题：云端创建/部署内容误嵌套在“Azure 只读权限检查”下；“3～5”是深层局部编号，且第 5 步本身就是部署，不能算作部署前置条件。
- 本轮只修改 README 和本开发记录，沿用同一 Issue/分支，不改需求、脚本、模板、应用或权限策略，不重新审批已批准事项，不访问云端、不读取个人配置或秘密、不提交/推送。
- README 增加使用入口，将“部署准备”“首次部署”“只读检查”分为独立二级章节；首发使用唯一 ACA-1 至 ACA-5 标识、总览表和显式 ASCII 锚点。已建表用户直接从 ACA-3 开始，前置条件明确为 ACA-3（JSON/OAuth）和 ACA-4（Group 授权），之后才执行 ACA-5（部署）。
- ACA-3 拆为配置副本与独立 OAuth 两个小节，列出完成标志；ACA-4 增加精确目标/身份的完成标志；ACA-5 明确前置条件，并保留本次两个失败编号。受限恢复移到五步流程之后并标为非必做，删除恢复分支重复的 Deploy 命令，避免绕过配置直接部署。运行时无 CLI 依赖与部署脚本需要 CLI 的区别已澄清。
- 本地导航/内容核对通过：11 个唯一显式锚点、23 处片段链接均可解析，所有本机相对链接存在，围栏代码块闭合，AC建A 主步骤恰好五个且顺序正确；创/部署与只读章节分离，Deploy 命令只有一个权威位置，旧局部 `1.` 至 `5.` 标题已移除。对照真实脚本和示例 JSON 核对指令及配置职责，未执行文档中的命令。
- 按读者问题复核“已建表从哪里继续、OAuth 填哪里、给哪个身份授权、何时运行 Deploy、失败是否必做恢复”的路径；这是本机内容自查，不冒称独立读者测试。`git diff --check` 通过。纯文档修改，不运行应用测试/构建，不安装 Markdown 工具，不改变先前云端验证结论。
- 已通过 GitHub MCP 同步并读回核验：[dev-r16 README 部署导航纠正](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7315340672)，ID `7315340672`。

### 首发后的 Nginx 上游 TLS 链验证失败（dev-r17，2026-12-01）

- 用户已运行 Deploy，what-if 确认后三应用创建完毕，但最后公网 `/api/health` 返回 Nginx 502。助手继续遵守本地实现/云端只读边界，不读取 `.env`、真实配置或 Secret 值，不重新提示秘密，不启动任务或部署。
- 只读 ARM 证据：`sandbox-first-apps` Succeeded，时间 `2026-12-01T15:31:52.343091Z`。API `ca-sandbox-api--c4gth64`、worker `ca-sandbox-worker--aog4ixu`、web `ca-sandbox-web--81afjjv` 均 Succeeded/Running，latest=ready；API revision Healthy，API internal 5000、web external 8080、worker 无入口。backend 仍为首发 digest；web 为 `sha256:7044d23403eb6343b52aff1f63fd04eb30031c77044829c29d82a7125ed782fd`，API_HOST 为本环境真实内部 API FQDN。
- 真实公网 TLS 验证开启的探针：`/` 200、`/healthz` 200、`/api/health` 502；不是整体资源创建失败。持久日志尚未摄入，直接 web 日志按固定允许列表输出诊断：`upstream SSL certificate verify error`，code 20，`unable to get local issuer certificate`。未显示请求、查询参数或原始日志。
- 只读容器 exec 诊断两次均返回服务端 ClusterExecFailure（CLI 却退出 0），没有把它当作成功；不借此改容器或启动替代服务。随后仅对公网入口进行 API SNI 的 TLS 握手，不发送应用请求，观察四张证书链：leaf → Microsoft TLS G2 RSA CA OCSP 02 → Microsoft TLS RSA Root G2（交叉签名）→ DigiCert Global Root G2，OpenSSL 主机名/信任验证通过。Nginx 官方文档明确默认 proxy_ssl_verify_depth 为 1。
- 先新增真实 Nginx TLS 回归复现：合成根/两中间/leaf 链，未改模板时 1 failed、3 passed / 5.42 秒，可信链仍 502。生产模板仅新增 `proxy_ssl_verify_depth 3;` 后 4 passed / 4.37 秒；深度不足、错误主机名、不可信 CA 三个负例仍返回 502，不关闭任何验证。
- `Repair-AcaWebTls.ps1` 默认只读；用户 `-Apply` 才允许构建/更新。限定已诊断旧 web digest、单容器无 Secrets、同环境内部 API 和就绪 revision；前端允许列表暂存及二次哈希，构建一个新 Linux/amd64 镜像并固定 digest，更新前重新核对目标所有投影字段未变。只更新 web 镜像/revision 及源码 tags，保留原 tags；不动 API、worker、数据库、迁移、身份/RBAC 或 Secrets。失败不自动回退/重试，不作为通用安全升级入口。
- 原首发脚本仅修正无参数模式的提示：已有应用时不再建议从 Prepare/Migrate/Deploy 重跑。README 增加准确故障入口、范围/费用/不再首发说明和有条件的本机 TLS 测试命令。
- 最终聚焦验证：`ACA_NGINX_TEST_IMAGE` 指定本机 Nginx 1.27 digest 后，`python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py -k 'nginx_validates or web_tls_repair or inspect'`，退出码 0，**16 passed、72 deselected / 22.20 秒**。含 4 个真实多级 TLS 场景、PS5/PS7 修复成功/只读/其他候选拒绝/构建失败，以及已有应用 inspect。未运行无关应用回归。
- 真实 Windows PowerShell 5 默认调用修复脚本，核验实际目标及 API 通过、退出码 0；未传 Apply，未构建 ACR 镜像或更新云端。PowerShell Parser、Pylance 测试文件语法、whitespace 检查通过。测试只用已有 cryptography，无新增依赖；Nginx 基础镜像为 `sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10`。具名测试容器、合成证书/配置已由最终 fixture 清理，无公开端口，不干预共享服务/清理全局 Docker 缓存。
- 下一步由用户执行修复脚本 `-Apply`，再读取实际新 web revision/digest 和公网 API/数据库健康。当前云端仍是旧 web，不能宣称 502 已修复或网站已验收；无需重复迁移、首发部署或秘密输入。
- 已核验当前 Azure CLI 支持修复所需 image/revision-suffix/tags 参数，README 锚点检查通过。GitHub MCP 已同步并读回核验：[dev-r17 web 上游 TLS 502](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7316433159)，ID `7316433159`。

### web 更新就绪竞态与上游 HTTP/1.0 的 426（dev-r18，2026-12-01）

- 用户报告 ACR run `cm4` 在 48 秒后成功，脚本随后报 `Updated web revision is not ready`。助手未代执行更新、重试、回退或秘密操作，先只读实际状态，不把错误等同于更新未生效。
- 新 revision `ca-sandbox-web--tlsdepth-5cf1453c141d-07c18a1a`，创建时间 `2026-12-01T15:48:43Z`；实际 digest `sha256:6393f3a8766fb985cf733f5d256e63ce5b6ad99e78df070b03f11d16063babd5`，已 Provisioned/Healthy、1 副本、100% 流量，app Succeeded/Running/latest=ready。原脚本更新后仅 GET 一次即要求 ready，存在异步 rollout 竞态；不能再次运行旧脚本。
- 实际 HTTPS：首页/healthz 200，API 健康为 426，允许列表诊断确认 `Upgrade Required`，而非原 TLS 502。API 仍使用首发 backend digest、同一就绪 revision 和内部 HTTP ingress。对同一公网 ACA `/healthz` 的 TLS 开启探针，`curl --http1.0` 返回 426，`--http1.1` 返回 200；不绕过 API 的内部边界。
- 查阅 Nginx 官方 proxy_http_version 文档：1.29.7 前默认 1.0，本项目实际 Nginx 为 1.27.5。现有模板无该指令。真实 Nginx 测试增加要求 HTTP/1.1 的合成 TLS 上游后，可信链复现 426；双 shell 延迟就绪也复现原脚本错误。修复前聚焦命令结果 **3 failed、4 passed、92 deselected / 13.38 秒**，失败恰为可信链代理和 PS5/PS7 延迟就绪。
- 生产模板仅再加 `proxy_http_version 1.1;`，不加无关 WebSocket Upgrade 头，不关闭 TLS/CA/SNI 校验。专用修复脚本增加已核验的仅 TLS 深度镜像作为第二个精确允许候选，仍拒绝其他镜像/配置，更新前完整投影对比；不成为通用重跑入口。
- 更新仍仅提交一次，随后最多 60 轮、每轮间隔 5 秒只读核验（另加查询耗时）；要求新 digest、准确 revision、Succeeded/latest=ready、revision Provisioned/Healthy/100% 流量。失败/取消或并发版本变化停止；超时明确更新已提交、可能仍在完成，禁止盲目重复 Apply。就绪后才进行真实公网首页和 API/数据库验证，不以 Ready 代替应用链路可用。
- 最终聚焦验证：同一本机 Nginx 1.27 digest，`python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py -k 'nginx_validates or web_tls_repair or inspect'`，**27 passed、72 deselected / 41.67 秒**，退出码 0。含 5 个真实 TLS/HTTP 场景（正确 200、浅深度/错误名/不可信 CA 502、缺少 HTTP/1.1 为 426），双 shell 的延迟就绪、失败/超时/并发变化停止及原 web-only 保护；失败和超时不追加更新，不提前健康探测。
- Pylance 测试文件语法通过；真实 Windows PowerShell 5 默认调用修复脚本，核验当前 TLS-only 候选通过、退出码 0，仅只读，未构建/更新。未安装依赖、未启动本机网站、无公开测试端口，fixture 清理具名容器/合成证书。
- 下一步用户使用已更新脚本 `-Apply`，构建带 HTTP/1.1 的新 web 镜像；这是针对新定位 426 的修复，不是重复原更新。无需填写秘密或运行迁移/三应用首发。当前云端仍 426，尚未验证完整网站；本地通过不能标记云端恢复或整体 Validated。
- 最终 PowerShell Parser、README 锚点/产物非空、whitespace 和具名测试容器清理核验通过；GitHub MCP 已同步并读回：[dev-r18 就绪等待与 HTTP 协议修复](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7316795596)，ID `7316795596`。

### cm5 后 ACA 404：web 使用了错误的 DNS（dev-r19，2026-12-02）

- 用户报告 ACR `cm5` 构建成功（50 秒）；脚本等待两轮后进入 HTTPS API 健康探测并收到 ACA 404 HTML。实际 revision `ca-sandbox-web--tlsdepth-5650772efd23-04de8681`（digest `sha256:b786a4bbacdc2f9622767741c5de48c20a8a502194793c016c5c15b6c41bfc09`）及原 API revision `ca-sandbox-api--c4gth64` 均 Healthy/100% 流量；公网首页/healthz 200、API 健康 404。有限系统日志样本不含探针、拉取或入口失败标记；不能据此认定无历史错误。
- 对确切的运行中 web 副本，只读比较同一 API FQDN 的 DNS/HTTPS：容器 `/etc/resolv.conf` 的 `127.0.0.11` 返回环境内部地址 `100.100.0.210`，原 Nginx 固定 `168.63.129.16` 返回环境公网入口 `20.198.156.146`。从同一副本以相同 Host/SNI、HTTP/1.1、常规证书校验，仅切换目的地址，分别得到健康 JSON（200、API/数据库均 `ok`）和相同的 ACA 404。证明问题在 web 的 DNS 选择，不是 API 停止、TLS 或数据库错误；不把内网探针当成公网修复证据。
- 改为官方 Nginx 镜像入口从 `/etc/resolv.conf` 注入 `NGINX_LOCAL_RESOLVERS`，envsubst 仅渲染该变量和 `API_HOST`；保留 HTTPS、Host、SNI、系统 CA、验证深度 3 及 HTTP/1.1。无硬编码容器 DNS 或 IP，不改 API 的内部入口，也不改数据库、迁移、worker、RBAC 或 Secrets。
- 脚本仅将确认的 cm5 digest 加入既有候选名单；保留 web-only 构建、并发核验及有界等待。API 健康的 HTTP 错误只报告 revision 和状态码，不输出 HTML、不重复更新，非 HTTP 异常仍显式传播。
- 修复前新增 resolver 渲染与双 shell cm5 候选测试共 3 failed / 4.73 秒。修复后使用已有 Nginx 1.27 镜像执行 `python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py -k 'nginx_validates or web_tls_repair or inspect'`，**32 passed、72 deselected / 31.79 秒**，含真实 Nginx 入口渲染和 TLS/HTTP、PS5/PS7 web-only 与 404 诊断。Pylance/PowerShell 语法与 `docker buildx build --check -`（仅 Dockerfile，无仓库构建上下文）均通过；PS5 脚本默认只读确认实际 cm5 候选。
- 下一步由用户使用更新后的脚本 `-Apply`，仅构建及更新 web，并以实际公网 `/api/health` 及首页验证成功。助手未部署、不读秘密、未重跑建表；现存公网 404 尚未消除，整体不标记 Validated。
- GitHub MCP 已同步并读回：[dev-r19 cm5 代理 DNS 404](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7331103808)，ID `7331103808`。

### cm6 首发链路恢复与发布复盘（dev-r20，2026-12-02）

- 用户报告“更新后，看起来系统可以成功运行了”，并要求复盘、分析统一资源与应用更新模式。只读复核 ACR `cm6` Succeeded，输出 `sandbox-web@sha256:5a4d4dbba36a6b2df6685aedf1cddd068710ca0fd4d4ebe26c943f6128712026` 与实际 web revision `ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda` 一致；Provisioned/Healthy、1 副本、100% 流量。API/worker 仍为首发 revision。公网 HTTPS 首页返回 HTML 200，`/healthz` 200，`/api/health` JSON 200 且 `status=ok`、`database=ok`，无需再执行修复脚本。未验证真实登录、PAT、Sandbox 业务操作或安全升级；未写入 Azure、运行测试业务或改代码。

| 阶段 | 为什么反复 | 应前移的检查 |
| --- | --- | --- |
| 基础资源和配置 | Key Vault 受组织约束，Secrets 方案在资源建成后调整。ACA Secrets 按 App/Job 隔离属正常设计；我们没有先固定资源/Secret 对照与操作顺序，用户在旧 bootstrap Job 修改连接串不会影响实际迁移 Job。独立账号密码相同与两次 URL 解析失败均在连接前被拒绝。 | 首先核验组织策略/权限，固定配置映射；Bootstrap 验证凭据格式、账号隔离和 TLS，迁移前在正确 Job 校验引用、目标库及实际连接，不打印秘密。 |
| 脚本执行与恢复 | mock 未覆盖 `az.cmd` 参数转义、PowerShell JSON 枚举/时区/排序差异；真实资源已写入却可能因后续读回或一次就绪检查报错。首次建表“唯一成功/不重跑”的护栏有必要，但人手提供多条失败 ID 的恢复不适合作为例行发布。 | 固定工具链及机器字段规范，覆盖真实调用边界，按候选保存执行 ID、阶段和结果；已提交只读等待，状态未知先对账，不重复 SQL、不靠旧日志冒充成功。 |
| ACA 数据面 | 原 `502` 为 Nginx 上游 TLS 验证深度不足；补深度后才出现 `426`（默认 HTTP/1.0）；显式 1.1 后露出 ACA `404`（固定 DNS 查询返回公网入口）。同一 web 副本将相同内部域名经容器 DNS 解析并使用 TLS 证书校验，得到 200；cm6 公网链路随后通过。 | 真实 ACA 网络里对同一候选一次验证容器 DNS、HTTP 版本、TLS/SNI、代理路由和 DB；只跑 `nginx -t`、模拟上游、静态首页或 ARM Ready 都不能覆盖这条链路。 |
| 发布体验 | 分批创建资源、一次性初始化、首发候选和定点修复是不同任务，却没有共同的状态输出和已部署版本记录；README 编号及脚本报错也让人难以判断应从哪里继续。 | 单一入口、明确阶段、固定制品、可继续观察的状态和只读 Verify；一次性与例行更新分权限。 |

本次需要反复部署的主要原因不是 Azure 必须逐步试错，而是实现把云端数据面集成验证放在实际更新之后，并把管理面、revision 和业务健康混为一谈。r22 提案承接原 [技术设计](../design/design-aca-cloud-deployment.md) 的维护/排空与双审批约束，先做已有环境的无破坏接管及 web-only 验证，后做有迁移的后端发布，再接 Actions；方案及准入条件见 [Azure 计划](../../.azure/plan.md)，待批准，不自动进入实现。

已通过 GitHub MCP 同步并读回：[cm6 复盘和统一入口提案](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7331462353)，ID `7331462353`。

### 新环境 Azure CLI 首发入口（dev-r21 / 计划 r23）

- 用户批准先整理独立新环境的首次部署，不改现有 PoC、不执行云端写入，不实现增量更新和 GitHub Actions。以 [README 新环境入口](../../README.md#aca-new-environment) 为操作者手册。此前的定点修复和 ACA-1 至 ACA-5 仅保留作原 PoC 记录。
- [统一脚本](../../scripts/azure/First-AcaEnvironment.ps1) 使用显式的非秘密目标 JSON；名称按订阅、区域和前缀确定。`Plan` 只读检查，`Infra` 用 ARM 增量部署及交互 what-if 创建空目标的 [Bicep 基础设施](../../infra/aca-new-foundation.bicep)，不接管已有组。保留私网 MySQL/TLS、ACA Consumption 及日志，无 Key Vault。各后续阶段先核验目标基础设施部署记录，再复用原 Job 和应用脚本。
- Bootstrap 与迁移各有独立的准备/单次运行阶段；新环境不启用原 PoC 的特例恢复。API、worker 和迁移由 Bicep 注入非秘密 `MYSQL_HOST`，运行时独立对照 URL 的目标，不从秘密本身推断允许连接的主机。`.env` 不参与部署。镜像按同一源码候选固定 digest，`Verify` 不构建、不启动 Job、不重新部署。
- 本地验证：主回归 153 passed、6 skipped（需要运行中的 Docker 和指定本地 Nginx 镜像，未启动共享 Docker）；随后补充的 Deploy 和 Bootstrap 目标传递包含在筛选回归（18 passed、126 deselected）内。使用 Azure CLI 2.94.0 / Bicep 0.39.26 编译基础设施、账号 Job、建表 Job 和应用模板；PS5.1/PS7 覆盖两个合成目标、已有组拒绝、错误主机拒绝、禁止重跑迁移、只读验证及秘密参数传输边界。非秘密本地 JSON 的 Git 忽略检查通过。
- 未执行新环境的真实 ARM what-if、资源创建、ACR 构建、SQL、HTTPS/OAuth 或业务验收。真实地区可用性、组织策略、权限、配额和数据面行为仍需另行授权验证；失败保留现场，不自动重跑、回滚或删除。独立测试和环境发布审批仍是独立门禁。
- 已通过 GitHub MCP 同步并读回[本阶段 Issue 评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/1#issuecomment-7349147311)，未修改 Issue 正文或状态。

### LeafySeaDragon 告警：只读核查与阻塞（2026-12-04）

- 任务为保留 `ca-sandbox-web` 并修复告警；关联 IcM `917228059`、`917228066`。本次未获 GitHub Issue 查重登记或阶段同步授权，尚未关联本次告警的 Issue。工作目录 `C:\source\copilot_sandbox`，分支 `feat/aca-cloud-deployment`，基线 `8319e93`；需求文档已有无关未提交改动，予以保留。
- 2026-12-04 10:01–10:05 +08:00 显式指定订阅查询：目标位于 `rg-sandbox-sea`、`southeastasia`。web 为 Single revision 模式；唯一列出的 revision `ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda` 处于 active、Provisioned、Healthy，承接 100% 流量，副本显示 ready、重启次数 0。应用入口和题述 revision 入口分别与 Azure 显示的 app FQDN、revision FQDN 一致。
- web 只有 `web` 容器，无列出的 init container；镜像为 `acrsandbox286c0155.azurecr.io/sandbox-web@sha256:5a4d4dbba36a6b2df6685aedf1cddd068710ca0fd4d4ebe26c943f6128712026`，ACR 对应 tag `tlsdepth-388ee6f14ae5-c871bcda`。源文件 `frontend/Dockerfile.aca` 使用 `nginx:1.27-alpine`；历史记录曾测得 NGINX 1.27.5，但不等于已核验当前镜像的软件包完整版本。
- 应用 ingress 为 external、HTTPS 不允许明文，target port 8080、transport Http；源码模板监听 8080 且未配置 HTTP/2，代理上游使用 HTTP/1.1。源码不能证明运行中的完整 NGINX 配置，也不能据此判定 ACA 平台托管入口是否受影响。对 web 容器尝试执行只读 `nginx -v`，服务端返回 `ClusterExecFailure`（CLI 仍退出 0）；实际版本、软件包修订号及运行时配置未获得。
- 两个入口的 `/healthz` 返回 200；两个入口的 `/api/health` 均在约 31 秒后返回 504，应用入口再次探测仍为 504。API 应用显示 Running，但 `ca-sandbox-api--c4gth64` 副本两次显示 `ready=false`；不能将这些现象直接归因为 NGINX 漏洞或确定根因。业务功能、错误率和延迟基线未验证。Resource Health 查询返回 `UnsupportedResourceType`，不能据此推断资源健康。
- `https://aka.ms/leafySeaDragon` 返回登录页面，尚未获取最新内部指引；题述 1.30.7 / 1.31.9 修复目标及适用条件未独立核验。协调 Bridge 返回“Join conversation”页面，本次未进入会话或发送升级消息。现有 Azure 计划为 `Approved` 而非 `Validated`，且原环境升级/发布门禁尚未完成；不能将其视为本次变更的设计批准或发布许可。
- 未修改应用源码、镜像或 Azure 资源，未创建 revision、切换流量、停用 revision、发布或关闭告警。只读容器检查曾发起 exec 连接但失败；未运行容器内升级。没有新的构建、修复、不适用结论或 `ResourceCount = 0` 证据。
- 下一步：立即通过 WinterChimes Bridge 升级两个 IcM 的 2026-12-11 删除期限、指引访问受限和当前 API 504；由有权人员先诊断 API 就绪故障并确认业务基线。获取并核对内部指引、当前镜像完整包版本及实际 HTTP/2 配置后，形成经批准的修复候选、验证及安全回滚方案，取得独立技术验证、人类业务接受和指定环境发布审批，再发布并停用受影响 revision。部署后按指引登记、48 小时复核并确认 `ResourceCount = 0`，不能预先声称闭环。

#### 本地修复候选补充（2026-12-04）

- 使用 ACR 认证只读读取已部署 digest 的 Linux/amd64 镜像，核对 manifest digest 后读取镜像内 APK 安装数据库，确认 `nginx-1.27.5-r1`。未取得实际运行中的完整 HTTP/2 配置。web 控制台日志的有限样本含 3 条 `upstream timed out`，均发生在读取上游响应头时；504 根因仍未证实。
- [NGINX 官方公告](https://nginx.org/en/security_advisories.html)核对：相关公开 HTTP/2 公告及 resolver 公告的 stable 修复版本为 1.30.7，另有较新的 TLS 公告要求 1.30.8。将 [ACA 专用 Dockerfile](../../frontend/Dockerfile.aca) 固定在官方 `nginx:1.30.8-alpine` OCI index digest；不改代理配置、本机 Compose、API 或基础设施。公开公告不能替代 LeafySeaDragon 的内部适用/结案条件。
- 已从当前源码真实构建 Linux/amd64 web 候选，产物确认 `nginx/1.30.8`、`nginx-1.30.8-r1`，静态首页非空，官方入口渲染后的 `nginx -t` 通过。初次包版本取证命令未通过，改用 `apk list --installed nginx` 后通过。运行 `python -m pytest -q -p no:cacheprovider tests\test_aca_first_deployment.py -k 'nginx_validates or web_tls_repair'`，以相同 NGINX digest 验证，28 passed、94 deselected。HTTP/1.0 负例改为显式配置，因为新版默认已是 HTTP/1.1。候选临时本机镜像 tag 已清理。
- 不重跑首发、迁移或专用旧 TLS 修复命令。待内部指引及现有发布门禁满足，由有权限的执行人仅发布经验证的 web 候选，用 ACR digest 更新现有 app，记录 revision、业务健康及指标，确认旧 revision 未激活且旧专用入口不再服务；回滚仅使用已修补候选。未执行 ACR 发布、Azure 更新、告警登记或关闭；48 小时复核尚未开始。

#### API 恢复与运行时 HTTP/2 分层复核（2026-12-04）

- API 的 Startup 和 Readiness 探针均调用 `/api/health`；该端点执行数据库查询及 schema 检查。Azure 活动日志显示 MySQL 前一晚执行了停止操作；本轮首次读取为 `Starting`。10:12:25 +08:00 服务转为 `Ready` 后，两处公网 `/api/health` 实测均返回 200、`status=ok`、`database=ok`，同一 API 副本恢复为 `ready=true`，重启计数 0。本轮未启动、重启或修改资源。上述恢复与数据库就绪一致，不代表完整业务验收；发布与复查时应核对数据库运行窗口，避免将定时停机当成补丁回归。
- 对确切 web 副本重试 `nginx -T` 成功，输出仅提取协议相关指令：`listen 8080;` 与 `proxy_http_version 1.1;`，未见启用 HTTP/2 或 HTTP/3 的指令。对两个公网域名独立做证书与主机名校验的 TLS 握手，均协商 `TLSv1.3` 和 ALPN `h2`。这区分了 ACA 公网 TLS 入口与容器 NGINX，不证明托管入口使用 NGINX、受影响或已修复；应由协调方确认告警匹配层及闭环标准。
- 当前放行仍缺内部指引的适用/结案核对、独立验证与环境发布审批；未向 Bridge 发送升级消息。建议协调方确认两个 IcM 的 12 月 11 日期限、实际扫描归属和修复后复查要求。

#### 发布与告警交接清单（待批准，未执行）

1. **先协调**：请有权人员在 WinterChimes Bridge 引用 IcM `917228059`、`917228066`，提供已部署 digest/包修订号和入口分层证据，要求确认扫描匹配层、两项的删除期限、部署登记和复查路径。集成浏览器打开内部指引也返回组织登录页；未使用他人会话或代登录，未发送。按 12 月 11 日推进，目标 12 月 8 日前部署，不把复查等待当作延期。
2. **再放行**：记录批准的源提交、预期的不可变基础镜像、独立验证、业务接受、指定环境与执行人。发布前重读目标的 app/revision/digest、流量和健康基线，确认没有并发更改；在数据库可用窗口操作。仅构建及发布批准的 ACA web 源码，不附带未提交改动或秘密；在 ACR 核对构建记录、Linux/amd64 镜像的包修订和最终 digest。
3. **只更新现有 Web**：使用获准的 web-only 更新流程，以 ACR digest 创建新 revision；保留 Single 模式及既有入口、身份和代理配置。等新 digest 对应的 revision Provisioned/Healthy、ready 且承接 100% 流量，再核验公网首页、`/healthz`、`/api/health`、授权的关键业务场景及发布前后错误率/延迟。确认旧 revision 已不活跃且其专用入口不再返回旧应用，否则按批准流程处理，不删除 Container App。若新版本异常，优先使用已验证的修补镜像恢复；没有安全回滚候选时立即协调，不自动重新激活旧 digest。
4. **留证并结案**：登记修补包版本、最终镜像 digest、变更与 revision、上线时间和入口验证证据。部署满 48 小时后检查两个 IcM 的实际 `ResourceCount`，仅在适用条件全满足、确认均为 0 并按内部流程核准后关闭。结果未知或仍非 0 时保留事件并升级，不视为闭环。

#### 用户授权部署及预检（2026-12-04）

- 用户要求“把本地的这个 web 容器打包后推送到云端，重新部署”，并询问手动或 GitHub Actions。该请求授权本次指定目标的云端发布；不代表独立技术验证或业务接受已经完成，也不授权 Git 提交、推送或新建 Actions。现有增量发布和 Actions 尚未实现，选择 Azure CLI 手动 web-only 路径，不运行首发或迁移。
- 预检实际读取：目标仍为 Single revision 模式，`ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda` Healthy、100% 流量，仍使用 `sha256:5a4d4dbba36a6b2df6685aedf1cddd068710ca0fd4d4ebe26c943f6128712026`；MySQL Ready，应用与旧 revision 入口的首页、`/healthz`、`/api/health` 均 200，API 与数据库状态均为 `ok`。
- 使用当前 Dockerfile 中的 NGINX 1.30.8 固定 digest 作为 `ACA_NGINX_TEST_IMAGE`，执行 `python -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_first_deployment.py`，**122 passed / 197.80 秒**，退出码 0。这是开发侧验证，不是独立 Test、真实 OAuth/PAT/Sandbox 业务接受或云端发布验证。
- 阻塞：现有计划整体仍是 `Approved`、非 `Validated`；本次候选尚缺独立 Test 和人类业务接受记录。不得借本次通过的开发侧回归将整个计划标为 Validated，也不得将用户的发布指令记作业务接受。待独立测试和业务接受完成后，按 Azure 验证及部署门禁、确认的目标和执行权限继续；当前未推送镜像或更新 Azure。
- 已请求确认部署目标及授权 `SDLCRole_Test` 独立验证，交互返回用户当前不可用，未取得新的确认或角色授权；未以默认选项伪造人类决定。
- 已从版本库跟踪的前端构建文件及当前补丁建立隔离上下文，逐文件校验复制结果，并保留本机 `sandbox-web-leafy-candidate:local-c0d4ae5fb919`；本机镜像 ID `sha256:27c60f05fe2f2e0f29d8cecaf9a829d9fe762d8782d7ad2936346c55d1095bda`，Linux/amd64。实测 `nginx/1.30.8`、已装包 `nginx-1.30.8-r1`、静态首页非空，且官方入口渲染后的 `nginx -t` 通过。已清理临时构建目录；此 ID 不是 ACR 发布 digest，未执行云端写入。
- [独立 Test](../testing/test-leafyseadragon-aca-web.md) 已核对同一候选镜像 ID、NGINX 包、后端门禁及 Web 专项；必跑 Web 回归复测 63 通过、2 失败，结论不放行。D-01 为已知的 PAT 激活进度无法重新打开；D-02 为模拟 Device Flow 确认取消后前端未发送请求，旧镜像未平行验证 D-02。没有证据表明二者由本次 NGINX 升级引入。两项不并入 Web 镜像补丁而不经范围决策，未修改产品以规避门禁；发布授权仍有效，不代替技术放行或业务接受。未推送 ACR、未更新 ACA。

#### 镜像已推送 ACR，ACA 未切换（2026-12-04）

- 用户明确接受 D-01/D-02 不纳入此次 NGINX 补丁，授权推送并更新 ACA Web、移除旧 revision。此决定不改变独立报告的 2 项失败或技术不放行结论；未关闭、跳过或弱化断言。
- 约 14:06 +08:00 将已验证的 Linux/amd64 本地候选推送到 `acrsandbox286c0155.azurecr.io/sandbox-web:leafy-nginx1308-27c60f05fe2f-c9176cd8`；Docker push 返回的 OCI index digest，经 ACR `az acr manifest show-metadata` 独立读回，与本机镜像的 OCI descriptor 一致：`sha256:27c60f05fe2f2e0f29d8cecaf9a829d9fe762d8782d7ad2936346c55d1095bda`。初次脚本尾部清理因非空目录确认返回非零；已确认凭据文件先行移除，并定向清理余下临时目录。未重推镜像。
- ACA 只读复核仍为 `ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda` 及原 digest。计划未通过技术门禁，未创建新 revision、切换流量或停用旧 revision。Azure CLI 无单条 revision `delete` 命令；部署通过后按单修订模式核对旧版本自动停用与专用入口；不删除 Container App，不变更全局历史保留设置。告警复查计时尚未开始。
- 独立 Test 使用同一前端静态产物及旧版 `nginx-1.27.5-r1` 对照运行两个原用例，两项均在与 1.30.8 相同的断言处失败，证实并非本次 NGINX 升级新增。D-02 仅涉及未开启的模拟 Device Flow；D-01 仍涉及本环境启用的 PAT，独立测试继续不放行。参见[独立报告](../testing/test-leafyseadragon-aca-web.md)及[对照结果](../evidence/leafyseadragon-aca-web/20261204-legacy-1408/relay-02/comparison.json)。用户已接受此次不修这两项并批准发布，但现有发布门禁未通过，未更新 ACA。
- 14:16 +08:00，用户确认支持紧急发布并再次要求更新 ACA Web；不再重复申请部署授权。现有工作流未找到允许跳过独立技术放行的紧急条款；未收到可核验的紧急变更记录或更新后的独立放行结论。保持原始失败证据和计划状态，未修改 ACA。
- 用户随后明确确认“PAT显示的问题不是问题，不需要修复，明白吗？所以其根本不是blocker!”。独立 Test 按这一业务决定重新评估：本次 NGINX-only 补丁专项技术放行；Device Flow 不在正式开放范围；旧 AC-05 的断言与模拟 Device Flow 用例仍是实际失败，完整 Web 回归仍为 63 通过、2 失败，没有将它们改为通过，也未签署 ACA 整体发布门禁。详见[独立测试报告](../testing/test-leafyseadragon-aca-web.md)。用户决定与测试断言冲突留待原需求维护，不擅自编造替代契约。

#### 云端 ACA Web 补丁部署与部署后验证（2026-12-04 14:32–14:35 +08:00）

- 用户确认独立测试报告并指令立即更新 `ca-sandbox-web`（订阅 `66891254-8e6d-4508-8f5d-ff450c6f7194`、资源组 `rg-sandbox-sea`）。更新前只读核对 `ca-sandbox-web` 为 `Single` revision 模式、MySQL `Ready`。
- 仅更新 `ca-sandbox-web` 的 `web` 容器为已推送并核验的 ACR 不可变镜像 `acrsandbox286c0155.azurecr.io/sandbox-web@sha256:27c60f05fe2f2e0f29d8cecaf9a829d9fe762d8782d7ad2936346c55d1095bda`（tag `leafy-nginx1308-27c60f05fe2f-c9176cd8`），revision 后缀 `leafy-1308-c9176cd8`；未删除 Container App，未变更 API、worker、数据库、迁移、Secrets 或 ingress。
- 部署后状态核验：
  - 新 revision `ca-sandbox-web--leafy-1308-c9176cd8`：`active=true`、`Provisioned`、`Healthy`、`RunningAtMaxScale`、`replicas=1`、`trafficWeight=100`，`latestRevisionName == latestReadyRevisionName`。
  - 旧 revision `ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda`（以及更早历史 revision）：均已 `active=false`、`Stopped`、`replicas=0`、`trafficWeight=0`。当前唯一活跃 revision 为 `ca-sandbox-web--leafy-1308-c9176cd8`。
  - 云端新副本 `ca-sandbox-web--leafy-1308-c9176cd8-84b5959f94-lb2ks` 内只读实测：`nginx version: nginx/1.30.8`、`nginx-1.30.8-r1 x86_64 {nginx} [installed]`。
- 公网入口验证：
  - 应用入口 `https://ca-sandbox-web.ambitiousglacier-78f02840.southeastasia.azurecontainerapps.io`：`/` 200（414 B）、`/healthz` 200（3 B）、`/api/health` 200（`status=ok`、`database=ok`）。
  - 新 revision 入口 `https://ca-sandbox-web--leafy-1308-c9176cd8.ambitiousglacier-78f02840.southeastasia.azurecontainerapps.io`：`/` 200、`/healthz` 200、`/api/health` 200（`status=ok`、`database=ok`）。
  - 旧 revision 入口 `https://ca-sandbox-web--tlsdepth-388ee6f14ae5-c871bcda.ambitiousglacier-78f02840.southeastasia.azurecontainerapps.io`：`/`、`/healthz`、`/api/health` 均返回 **404**，不再提供旧版本服务。
- 后续告警闭环（待人类在内部系统操作）：请按 LeafySeaDragon 内部指引登记本次部署状态（镜像 digest、`nginx-1.30.8-r1`、revision `ca-sandbox-web--leafy-1308-c9176cd8` 及部署时间 2026-12-04 14:33 +08:00）；等待满 48 小时（2026-12-06 14:33 +08:00 后）复查确认 `ResourceCount = 0`，再按流程关闭 IcM `917228059` 和 `917228066`。注意：本地源码变更尚未提交到 Git 仓库，后续发布请确保基于包含本次 `frontend/Dockerfile.aca` 更新的代码，避免回退旧镜像。

### 2026-12-09：已有 ACA 环境 Actions 更新输入核对

- 用户确认首期只更新已有 ACA 测试环境，复用现有基础设施；数据库仅备份及 schema 迁移，不自动新建或重建 MySQL。用户希望通过 GitHub Actions 更新应用与数据库，并要求从微信集成分支新建独立分支。当前工作目录为本仓库 worktree，分支 `agents/aca-actions-existing-env`，基线 `47601d7`；微信集成分支已推送，本分支未推送。
- 输入为[需求 r7](../requirements/req-aca-cloud-deployment.md)、[设计 r8](../design/design-aca-cloud-deployment.md)及本条用户决定。r7 Release Tag 发布仍标记待确认；r8 批准的是新环境首发，非现有环境自动升级。需求中发布触发方式及设计中的维护控制字段、调用预算尚未冻结；不能把本次范围确认或历史首发批准当作 Actions 自动更新的技术设计批准。
- 开发状态：**阻塞于需求和适用设计输入**。现有 `aca-first-apps.bicep` 未注入微信开关/密钥，`cloud_first.py` 首发迁移固定旧版本；现有环境更新不能重跑首发。需要 PM 核对用户新增决定、确认发布触发，再由 Architect 冻结安全维护/排空、备份、私网迁移、失败对账、Actions 身份与审批设计并取得人类批准；之后 Dev 才能编写依赖有序实施清单和实现。已有环境安全条件不允许仅用停止 worker 或重跑首发代替 drain。
- 已只读核对关联 Issue #1 正文及最新一页评论；最近评论仍记载增量发布和 Actions 后置。本轮未找到 Issue 评论写工具，未同步新决定或阻塞状态；本地和远程跟踪分别记录，不宣称同步成功。
- 未创建或修改 Azure 资源、查询数据库数据、执行备份/迁移、修改产品代码、提交或推送本分支。测试、独立验收及环境发布均未执行；本轮仅记录输入核对，不以历史通过结果代替当前候选验证。

### 2026-12-09：正式 Release 增量发布实施（dev-r22）

- **输入已就绪**：[需求 r15](../requirements/req-aca-cloud-deployment.md)及八条已确认 AC、[设计 r9 A–F](../design/design-aca-cloud-deployment.md)，2026-12-09 17:07 +08:00 用户批准，见 [#1 批准评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7546034086)。已通过 MCP 读回正文和最新评论；正文是历史首发，按已批准现行文档实施。阶段评论沿用 `gh` 回退授权。
- **边界**：同一授权 worktree／分支 `agents/aca-actions-existing-env`，基线 `47601d7` 加既有未提交的需求、设计和历史开发记录。仅本地实现和隔离验证，不改 GitHub/Azure 设置，不连接真实库，不提交、推送、发 Release 或部署。

| 顺序 / 产物 | 前置 | 结果及验证 |
| --- | --- | --- |
| 1. `backend`、Alembic 的既有库入口 | r15/r9 | 检查谱系、锁定单连接、明确目标迁移、只读判断积压；测试当前/旧/未知 head、失败与首发回归（AC-03a、AC-12）。 |
| 2. GitHub 可信控制流和仓库 CI | r15/r9 | Release/Tag/合并 SHA/CI、Environment 与审批证明；先合入被调用工作流才能固定其 SHA，未固定时不启动（AC-07a、AC-08a、AC-09）。 |
| 3. Azure 发布编排 | 1、2 | 已有目标核对、检查点、镜像证据、按需迁移、三应用切换和健康读回，模拟 Azure/ACR/GitHub 的成功与失败路径（AC-03a、AC-10a、AC-10b、AC-11a、AC-12）。 |
| 4. 使用/恢复文档及开发验证 | 1–3 | 运行聚焦回归，记录实际证据与真实启用条件；无前端应用行为变更，复用原 web 镜像构建定义（AC-09、AC-10a）。 |

#### 实施结果与验收映射

| 变更 | 结果、验证和适用 AC |
| --- | --- |
| [候选 CI](../../.github/workflows/aca-release-ci.yml)、[触发模板](../../.github/workflows/aca-release.yml.example)、[受信发布工作流](../../.github/workflows/aca-release-trusted.yml)、[候选门禁](../../scripts/azure/release_gate.py) | `main` 合并只跑 CI；正式不可变 Release 固定到受保护 `main` 上有成功 CI 的 SHA。只读 job 展示候选、Release 说明和迁移约束；受保护 job 复核候选和独立审批，使用精确绑定到可信工作流的 OIDC。首次 caller 在实际可信 SHA 合入并另获启用授权前保持不活动（AC-07a、AC-08a、AC-09、AC-10a）。 |
| [已有环境编排](../../scripts/azure/aca_release.py) | 核对目标及配置指纹，隔离构建并读回两个镜像 digest，先落 Azure 检查点和不可覆盖的镜像清单，再执行现有迁移 Job 和三应用切换。支持滚动与获准维护窗口；逐个核验目标 revision、实际 digest、就绪及首页/API 数据库健康。失败保留现场；过期候选、未知结果和未对账重跑均阻断（AC-03a、AC-09、AC-10a、AC-10b、AC-11a、AC-12）。 |
| [已有库 Job 入口](../../backend/cloud_release.py)、[Alembic 连接复用](../../migrations/env.py) | 只读确认起讫 revision、基线必要表及在途任务；同 head 不执行 DDL，有变更才在专用连接获取 MySQL 锁、复核前置并升级到指定 head，随后读回。未新增/修改 schema revision，未改变 worker 调度、首发迁移入口、秘密或网络（AC-03a、AC-12）。 |
| [发布与恢复手册](../../README.md#aca-existing-release) | 说明 Release notes、人工审批、固定 SHA 启用、最小权限和对账恢复；不包含真实云数据。不另做备份，不触发 Sandbox 业务操作（AC-09、AC-10a、AC-11a、AC-12）。 |

#### 开发验证与内容标识

- 候选为当前分支 `agents/aca-actions-existing-env` 的 `47601d7a58c37b99f7ce5c39fb864e1482d44c3d` 加未提交内容，见[文件 SHA-256 清单](../evidence/aca-cloud-deployment/dev-release-r22/content-sha256.txt)。需求 r15、设计 r9 未在本轮 Dev 改写；确认与批准分别见 [#1 需求确认](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7545773492)、[#1 设计批准](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7546034086)。
- 新增 [35 项发布相关参数化及独立用例](../../tests/test_aca_release.py)，覆盖候选、审批/OIDC、较旧候选和对账、目标准备、部分更新/探测失败、清单绑定、迁移连接与重复 DDL 拒绝；[迁移测试](../../tests/test_migrations.py)补充 1 个专用 MySQL 集成用例，无删除、重命名或弱化原有断言。建议 Test 将增量发布和迁移纳入本项独立门禁，不替换现有核心集。
- 2026-12-09，`SDLCRole_Dev` 在当前 worktree 的 Windows Python 3.12.10 / pytest 8.4.2 环境执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py`：退出 **0**，**216 通过、4 跳过**，见[聚焦回归](../evidence/aca-cloud-deployment/dev-release-r22/pytest-focused.txt)。未提供隔离 MySQL，四项真实 MySQL 用例（含新增 `MYSQL_ACA_RELEASE_TEST_DATABASE_URL`）未运行。模拟 MySQL 锁/SQLite 不等于真实 DDL 与锁验证。
- [扩大测试](../evidence/aca-cloud-deployment/dev-release-r22/pytest.txt)加入 3 项历史首发用例，退出 **1**（215 通过、4 跳过、3 失败，早于最终代码）；同样 3 项在 `git archive HEAD` 隔离目录执行仍全部失败、退出 **1**，见[未修改基线复现](../evidence/aca-cloud-deployment/dev-release-r22/pytest-baseline.txt)。首发入口固定旧 revision，与当前迁移 head 不一致；保留失败和旧断言，不把首发修复并入本任务。
- Node 22.23.5 / npm 10.9.9 执行 `npm --prefix frontend run build -- --outDir <本轮会话临时目录> --emptyOutDir`：退出 **0**，首页产物非空，有现存 chunk 大小警告，见[Web 构建](../evidence/aca-cloud-deployment/dev-release-r22/web-build.txt)。未改前端交互，仓库无前端单元测试 runner；构建不算单元或 Web E2E。另验证[实际跟踪基线的构建上下文](../evidence/aca-cloud-deployment/dev-release-r22/build-context.txt)，未运行 Docker 构建、推送或真实 ACR 检查。
- [工作流静态检查](../evidence/aca-cloud-deployment/dev-release-r22/workflow-lint.txt)：`actionlint` 1.7.12，两个工作流及替换为合成完整 SHA 的 caller 模板退出 **0**。仅过滤此版本不识别的 GitHub.com `concurrency.queue` 字段报错（对照 [GitHub 并发语法](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)），没有过滤其他规则。Python AST、工作流内联 Python、README 导航链接和 `git diff --check` 通过；[检查点边界](../evidence/aca-cloud-deployment/dev-release-r22/checkpoint-check.txt)验证 18 个阶段可往返，最宽 237/256 字符，并检查全部 7 个新文件尾随空白。

#### 状态与 Test 交接

- 本地实现及聚焦开发验证完成，候选可交 `SDLCRole_Test` 重建独立后端门禁和静态检查。独立 Test 建议验证有/无迁移、失败/未知不推进、已迁移重跑不重复 DDL、三应用不匹配时不判成功；真 MySQL 只用可清理的独立库。环境获准启用后再核对正式 Release/拒绝/重跑的实际审批与审计、Azure Job 结果投影、镜像和 revision，并访问实际首页及 `/api/health`，不执行用户业务写操作。
- **发布尚未启用。** 首次需先合入受信流程，再单独审批和固定实际 SHA 启用 caller。启用前还须确认真实的 GitHub Environment 必审、禁止绕过与重跑审批、OIDC subject 和权限；核对现有 Azure Job/日志粒度、三应用配置及 runner 连通性，确认维护停启和 Job 结果可读。未执行 GitHub/Azure 配置、实库迁移、云端镜像操作、提交、推送、发 Release 或部署；独立技术验证、业务接受和环境发布批准分别待补。
- Issue 跟踪：已读回 [#1 开发就绪评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7546110975)；已按既有授权通过 `gh` 追加并读回 [#1 Dev 交付评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7546474564)（ID `7546474564`），未改 Issue 正文、状态或标签。

#### 用户要求的配置简化（待设计修订）

- 2026-12-09 23:09 +08:00，用户明确同意简化方向：取消 GitHub JSON 中四个应用/Job 的静态配置指纹及三个应用的人工基线 digest；固定 Azure/GitHub 身份、资源 allowlist 和审批安全边界保留。目标是在首次发布时从 Azure 读取实际应用配置与镜像作为基线；失败后仍须人工对账，关闭后以当时 Azure 实际镜像建立新基线，不再要求编辑 JSON。
- 该决定改变已批准 r9 的 `ACA_RELEASE_TARGET`、配置漂移检测及基线恢复契约。由 Architect 先更新并说明修订后设计，再据此改动代码、README 和测试；Dev 暂不删除校验或变更现有行为。本轮状态：**等待设计返修，未实施简化**。
- 阶段交接回 Architect；设计更新后由 Dev 承接实施，再交 Test 独立验证。已按授权向 [#1 同步本阶段决定](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555577529)并读回（ID `7555577529`）；未更改 Issue 正文、状态或标签。

### 2026-12-09：r10 发布配置简化（dev-r23）

- **输入已核对**：[需求 r15](../requirements/req-aca-cloud-deployment.md)和 [设计 r10](../design/design-aca-cloud-deployment.md)，沿用八条 AC。用户于 23:16 +08:00 对照待批准的 r10 明确要求“请按照修改确认后的设计文档，完成实现”；这是本轮开发的技术批准依据，不是环境启用许可。已读回 [#1 的 r10 草案](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555720676)及最新讨论，仍以本机需求为准。
- **边界**：同一 worktree／分支 `agents/aca-actions-existing-env`，基线 `47601d7` 加既有未提交 r9 实现和 r10 设计；保留原记录。仅做本地实现和隔离验证，按既有授权同步 #1 阶段评论；不改运行时业务、数据库迁移、GitHub/Azure 设置或发布入口，不提交、推送或部署。

| 顺序 / 文件 | 依赖 | 结果与验证 |
| --- | --- | --- |
| 1. `scripts/azure/aca_release.py`：九字段配置与关键条件 | r15、r10 | 去掉手工指纹，只检查固定资源、应用拓扑、Job 秘密引用/托管拉取身份等必要边界；合法非关键变化不拦截、不回写历史配置（AC-09、AC-12）。 |
| 2. 同一脚本：按检查点选择基线并复查 | 1 | 首次和关闭后取现场健康基线，提交原镜像清单后重查；已验证仍校对原 digest，续跑仍用原清单，未知/漂移阻断（AC-03a、AC-08a、AC-10a/10b、AC-11a）。 |
| 3. `tests/test_aca_release.py`、`README.md` | 1、2 | 补充成功与拒绝路径测试、重跑和审批回归；更新单一 Secret、启用和恢复操作说明。不新增前端、迁移或专用 runner（AC-07a、AC-08a、AC-09、AC-10a/10b、AC-11a、AC-12）。 |

#### 实施与验证

- [发布脚本](../../scripts/azure/aca_release.py)仅接受九字段目标配置，不再读取人工指纹或基线。保留完整资源 ID、环境归属、应用 revision/入口、Job 的专用秘密引用、托管拉取身份与执行条件校验。不再比较整份配置；发布仍只更新实时模板中的镜像及 revision 后缀。
- `closed` 在审批后读取三应用实际就绪镜像，走首页/API 健康检查并保留镜像清单 `base`；正式开始 Job 或 App 操作前重新核对。`verified` 仍以检查点中的 digest 为基准；`retryable` 校对模板和活动 revision，使用原清单的基线或候选镜像，允许已对账的维护停机。未知、无检查点、变化和不就绪均阻断对应路径。版本水位、检查点格式、迁移及审批机制不变。
- [配置说明](../../README.md#aca-existing-release)更新第一次启用、九字段装配和关闭后的恢复操作；正常发布不编辑 Secret，不将任一运行时凭据迁移到 GitHub。
- [发布测试](../../tests/test_aca_release.py)新增 14 项模拟用例，覆盖初始/关闭、镜像或就绪漂移、浮动标签/错误仓库、缺失检查点、原清单续跑和关键拓扑/Job 拒绝；保留原断言，无删除、重命名、分类或跳过规则调整。
- Windows Python 3.12.10，`SDLCRole_Dev`：中间版本单跑 `tests\test_aca_release.py`，退出 **0**、48 通过，见[聚焦日志](../evidence/aca-cloud-deployment/dev-release-r23/pytest-release.txt)。最终执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py`，退出 **0**、**230 通过、4 跳过**，见[最终回归](../evidence/aca-cloud-deployment/dev-release-r23/pytest-focused.txt)。为了不连接共享库，进程不配置这四项专用 MySQL 目标；未实测云数据库和真实 Azure/GitHub。
- [静态核对](../evidence/aca-cloud-deployment/dev-release-r23/static-check.txt)通过：Python AST、代码空白、README 九字段及链接、`git diff --check`。本轮没有改工作流 YAML 或前端，不重复跑 Web 构建；r22 的三个历史首发失败未重跑，不把旧结果当作本轮结论。当前候选为 `47601d7` 加未提交内容，见[精确文件 SHA-256](../evidence/aca-cloud-deployment/dev-release-r23/content-sha256.txt)。

#### 交接状态

- 本地实施和适用开发验证完成，待 `SDLCRole_Test` 针对当前内容重建独立门禁。先独立复核动态采样、清单重查、拒绝及续跑；获准真实环境后再核验审批前无 Azure 读取、实际三 App/Job 响应、日志权限，以及首页和 `/api/health`。不触发业务操作；业务接受、实际启用及发布另行批准。
- 已按既有授权用 `gh` 追加并读回 [#1 r10 开发就绪](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555811372)（ID `7555811372`）及 [Dev 交付](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7555954374)（ID `7555954374`）；未修改 Issue 正文、状态或标签。

### 2026-12-10：分项配置及未来多环境输入核对

- 用户要求把 `ACA_RELEASE_TARGET` JSON 调整为分别配置的键值，并考虑未来 Azure 测试与生产多套环境。当前[需求 r15](../requirements/req-aca-cloud-deployment.md)仅覆盖已有测试环境，明确排除生产部署；用户提及未来环境不视为本轮创建、配置或发布生产环境授权。
- [设计 r10](../design/design-aca-cloud-deployment.md) §C 明确要求单一 JSON，现有工作流、OIDC subject、并发组和审批绑定固定 `aca-test`。分项配置改变已批准的安全配置契约；未来多环境还需防止环境选择、身份、Secrets、审批、并发及发布检查点互相串用，不能由 Dev 擅自更改已批准设计。
- **阻塞：等待 Architect 修订及人类批准。** 建议当前仅实现 `aca-test` 的逐项 Environment 配置，并在设计中说明未来独立 Environment、身份、目标、审批和隔离边界；不预设新增生产发布入口或自动部署。审阅字段放 Secrets 还是 Variables、缺失时失败、保密输出及 JSON 到分项的迁移策略后，再实施、更新 README、做隔离测试。具体多环境触发方式和是否需要本次实现交 PM/用户确认。
- 本轮已读取工作流、README、需求及设计和 #1 近期评论；未读取或传输本机密钥值，未变更产品代码、远程环境、云资源、部署或 Git 状态。已按授权通过 `gh` 追加并读回 [#1 输入核对评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7585760863)（ID `7585760863`），未修改正文、状态或标签。

### 2026-12-10：r11 分项发布配置实施（Dev 验证完成，待独立 Test）

- **输入与批准**：[需求 r15](../requirements/req-aca-cloud-deployment.md)八条 AC 不变；[设计 r11](../design/design-aca-cloud-deployment.md)已由用户于 2026-12-10 20:31 +08:00 明确批准（“审批，请完成！”）。本期只发布到现有 `aca-test`；未来共享 ACR 仅保留隔离方案，不实现生产环境或生产入口。
- **基线与边界**：工作目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`，HEAD `47601d7a58c37b99f7ce5c39fb864e1482d44c3d` 加已有未提交工作。已确认分支和既有改动，全部保留；不读取 `.env`，不改 GitHub/Azure 设置、真实 Azure 资源或部署，不提交或推送。获准沿用 #1 阶段评论授权。

| 顺序 / 文件 | 依赖 | 预期结果、AC 与验证 |
| --- | --- | --- |
| 1. `scripts/azure/aca_release.py` | 已批准 r11 | 从 1 个 Environment Variable 和 10 个具名 Environment Secrets 组装原内部目标结构；缺失、空白、非法值均用固定键/错误码阻断且不回显输入；不读取旧 JSON、不绕过审批（AC-08a、AC-09、AC-12）。 |
| 2. `.github/workflows/aca-release-trusted.yml` | 1 | `prepare` 与 `deploy` 显式映射相同 11 项，仅在固定 `aca-test` 发布 job 使用；候选与 CI job 无配置值，触发、固定 SHA、审批和串行不变（AC-07a、AC-08a、AC-09）。 |
| 3. `tests/test_aca_release.py` | 1–2 | 将现有运行夹具切换为合成分项值；覆盖全量映射、缺失/空白/非法、旧 JSON 不回退、无秘密回显，并保留基线与续跑回归（AC-03a、AC-08a、AC-09、AC-10a/10b、AC-11a、AC-12）。 |
| 4. `README.md` 与本开发记录 | 1–3 | 替换过时九字段 JSON 配置指南，逐项说明变量/Secrets、未来共享 ACR 限制和非本期生产范围；保存实际验证、失败/跳过和交接风险。 |

- **实施进度**：配置解析、受信工作流两处步骤、发布测试和 README 已完成；最终受影响回归及适用静态检查完成，结果与限制见下方。独立 Test 尚未执行。
- **工具限制**：环境中未发现 `actionlint`，Python 环境也无 PyYAML，Ruby YAML parser 同样不可用；未安装依赖。已使用 Python AST/契约一致性/链接检查及 `git diff --check`，GitHub Actions 专用 YAML lint 未运行。
- 已按既有授权同步并读回 [#1 Dev r24 实施开始评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7586174116)（ID `7586174116`）；未修改 Issue 正文、状态或标签。

#### 实施与开发验证结果

- [发布脚本](../../scripts/azure/aca_release.py)在受保护步骤从 1 个 Environment Variable、10 个具名 Environment Secrets 组装原目标结构；逐项检查缺失、空白、ID/ARM 资源/主机名格式，错误仅报告固定键名，不显示值。移除 `ACA_RELEASE_TARGET` 读取，不设置隐式 JSON fallback；审批、OIDC 精确 subject、Azure 目标及现有检查点流程不变。
- [受信发布工作流](../../.github/workflows/aca-release-trusted.yml)仅在既有固定 `aca-test` 的 `prepare` 与 `deploy` 两步显式映射同一 11 键白名单；候选 job 和普通 CI 不消费这些配置。没有增加动态环境输入、生产 job、`secrets: inherit` 或仓库/组织层 fallback。
- [发布测试](../../tests/test_aca_release.py)使用合成配置，覆盖完整解析、11 个键逐一缺失、空白/非法格式、旧 JSON 不回退且无错误值回显、两步映射一致；原审批/OIDC、动态基线、续跑和迁移回归保持启用。无测试删除、跳过或断言弱化。
- [README 操作指引](../../README.md#aca-existing-release)已改为逐项配置说明，标明 Environment Variable/Secrets、值的含义、无活动运行时切换，以及未来共享 ACR 的权限隔离和本期不启用生产边界。
- Windows Python 3.12.10，在仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py`：退出 **0**，**251 通过、4 跳过**，见[聚焦回归日志](../evidence/aca-cloud-deployment/dev-release-r24/pytest-focused-final.txt)。四项均需用户未提供的专用空 MySQL 数据库；无 Azure、GitHub 或共享数据库连接。32 条 Alembic `path_separator` 弃用警告来自现有配置，未在本轮扩展修改。
- [静态检查证据](../evidence/aca-cloud-deployment/dev-release-r24/static-check.txt)显示：Python AST、11 键在脚本/README/两个发布步骤的一致性、旧 JSON 路径缺失、README/r11 设计的相对链接及 `git diff --check` 通过。当前环境没有 `actionlint`、PyYAML 或 Ruby YAML parser，故没有进行 GitHub Actions 专用 YAML lint；实际仓库 Action 执行、GitHub Environment 变量来源、OIDC 和 Azure 不代表通过。
- 证据保存在[本轮目录](../evidence/aca-cloud-deployment/dev-release-r24/)，含未提交内容的 SHA-256 清单见[本轮内容标识](../evidence/aca-cloud-deployment/dev-release-r24/content-sha256.txt)。未改 `.env`、业务前端、运行时 Secrets、数据库 schema、GitHub/Azure 设置；未提交、推送、发 Release、真实迁移或部署。

#### 状态与 Test 交接

- Dev 本地实现及适用开发验证完成，建议交 `SDLCRole_Test` 独立核对需求 r15、获批设计 r11、本开发记录和当前内容；针对分项配置/旧 JSON 拒绝/输出脱敏/双步骤映射建立独立门禁，并重建其后端核心测试证据。此项无产品 UI 行为变化，不启动 Web 服务；真实 Environment 变量/Secrets 来源、审批、OIDC、ACR/ACA 和健康探测均因无环境授权而未验证。
- 独立技术验证、业务接受、实际配置切换和发布仍未完成；本次设计批准不自动授予 GitHub/Azure 设置或部署权限。
- 已按既有授权同步并读回 [#1 Dev r24 交付评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7586267930)（ID `7586267930`）；未修改 Issue 正文、状态或标签。

### 2026-12-11：独立 keepalive ACA App 输入核对（待增量设计）

- **用户决定**：10:19 +08:00，用户明确 worker 与 keepalive 是两个独立 ACA App，可以独立部署和扩容；两者默认最少一个副本、常驻运行，web 按需弹性扩容。keepalive 服务向 ACA Sandbox 做条件保活，不对 ACA App 本身做保活。用户要求发布脚本支持独立 keepalive，并请求解释迁移门禁问题。未指定 API 的新扩缩容策略，不推定修改。
- **当前实际内容**：同一工作目录及分支 `agents/aca-actions-existing-env`，HEAD 已为 `4e8c00f57847979187b65bf66016b4243d80fa89`，保留已有未提交发布实现。`scripts/azure/aca_release.py` 的 `APPS` 仍为 api/worker/web，已验证检查点只编码 backend/web 两个 digest，准备与恢复流程没有 keepalive；`infra/aca-first-apps.bicep` 仍在 worker App 内定义 keepalive sidecar，并使用不适用于 ACA 的 exec 探针。用户的新拓扑是目标决定，不等于当前文件或真实 Azure 已完成调整。
- **概念澄清**：`minReplicas >= 1` 用于避免后台 ACA App 缩至零，不是业务健康证明，也不禁止经审批的迁移维护停机。健康探针用于故障检测，不用于给 ACA 或 Sandbox 保活。发布校验应区分无 ingress 的 worker/keepalive 与可按需扩容的 web，不能通过给后台进程开放公网入口或持续请求来维持运行。
- **迁移门禁缺口**：`backend/cloud_release.py` 能按候选迁移链识别 `0009_keepalive_rules`，但 `schema_path` 的已知表检查只涵盖核心/微信表；`idle` 只检查普通资源与微信在途状态，未覆盖 `sandbox_conditional_keepalives` 的租约和 `sandbox_keepalive_attempts` 的已准备/派发中或待对账执行。版本表相等不证明相关表/列及规则记录完整；schema 锁也不阻止未使用同一锁的保活进程派发或清理历史。关闭功能开关后保活进程仍执行历史维护，因此不能用 false 代替迁移排空和停止写入者。
- **设计缺口与待确认项**：现行需求 r15 和获批 r11 的范围是三 App 同候选发布；新增第四 App 及独立发布涉及 AC-10a/10b/11a/12、目标 allowlist、发布身份资源范围、镜像基线/检查点与清单兼容、迁移维护和恢复语义。独立 ACA App 不要求一定使用独立镜像，但若要求组件可分别发布不同版本，现有单 backend digest 检查点不能表达。需明确“不同 App 独立伸缩、正式 Release 仍协调更新四者”与“正式 Release 可选择组件、其余保留原版本”的发布粒度；共享 schema 变更仍须协调所有读写进程，不能承诺任意版本混用。
- **下一步**：业务发布粒度若有歧义先交 `SDLCRole_PM` 确认，由 `SDLCRole_Architect` 基于用户已明确的四 App 拓扑做最小增量设计并取得自然人批准；不重开已批准的 Release/OIDC/审批方案。设计须说明额外 Environment 资源配置（候选 `ACA_RELEASE_KEEPALIVE_ID`）、现有资源前置/缺失阻断、不自动建 App 或扩权、原状态和清单兼容、两后台 App 的独立就绪核验、动态 web 的冷启动/发布核验、保活在途排空与恢复。Dev 再更新发布脚本、对应工作流/测试/README；首发模板拓扑调整须在该设计中明确，不通过已有环境重跑首发来拆分 App。
- **本轮状态**：输入核对及说明，未修改产品实现、模板或已批准需求/设计，不称脚本已支持四 App；未读取 `.env`、真实 Azure/数据库，未启用功能、迁移、部署、提交或推送。本轮仅检查文档差异，不运行应用测试；r24 开发验证和前一轮诊断不作为四 App 实现证据。
- 已按既有授权同步并读回 [#1 独立 keepalive App 输入核对](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7607520345)（ID `7607520345`），未修改 Issue 正文、状态或标签。

#### 用户补充：四 App 协调发布及保活默认开启意向

- 2026-12-11 10:30 +08:00，用户明确选择 **A**：API、worker、keepalive、web 为四个独立 ACA App，独立伸缩，但一次正式 Release 协调更新并核验四者；不要求按组件选择发布。用户期望目标环境默认开启条件保活；这是后续需求/设计输入，不代表现有代码的 `false` 默认值或 Azure 实际配置已经改变，也不授权立即启用真实 Sandbox 操作。
- **迁移问题的性质**：当前缺口在发布编排/迁移前检查，不能据此认定条件保活业务逻辑本身已有故障。旧保活进程可能正在读写共享数据库或处理一次 Sandbox 命令；当前发布的 `idle` 只看普通资源和微信，不证明保活已安全排空。仅检查时刻为空也不能阻止随后领取新任务，设计需在阻止新工作、等待在途明确结束、停止并确认全部旧写入者、最后复核之后才迁移；未知结果必须对账。迁移窗口可能短暂停止条件保活，不保证 Sandbox 在该期间保持活跃，也不主动停止或恢复 Sandbox。
- **默认开启的前置条件**：按增量设计明确目标环境配置和启动顺序，在正常运行时检查新版本、数据库及目标身份/权限/网络就绪，且环境负责人接受既有 Azure 执行、费用、容量及不唤醒等风险后，再按对应环境权限启用；保留显式关闭与失败阻断能力。用户意向不改变其他环境或 `.env.example`，也不等于已完成真实环境验证。
- **状态**：发布粒度歧义已消除；仍需 Architect 基于该决定修订四 App 发布、维护和就绪设计并获自然人批准，之后 Dev 才可改实现。未更改产品代码、工作流、真实配置、数据库或云端状态。
- 已按既有授权同步并读回 [#1 四 App 协调发布及保活意向](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7607711185)（ID `7607711185`）。

#### 用户补充：迁移维护窗口与双重保护

- 2026-12-11 10:41 +08:00，用户明确升级期间尽量提前通知并保留维护窗口；有数据库迁移时，先阻止新任务、等待正在执行的任务结束，确认 worker 和 keepalive 不再写库，再升级数据库，最后启动新版本。通知是运维安排，不替代技术门禁；维护期间条件保活可能暂停。
- 交 Architect 纳入四 App 增量设计：明确如何无竞态阻止新任务、排空及确认所有相关写入者（包括 API 等其他潜在写入源）、迁移前最终复核、超时或结果未知的阻断和对账，以及迁移后按依赖恢复与验证；不假定仅停止两个后台 App 即能阻止全部写入。设计须区分有无迁移，不承诺所有发布都需要停机或可以零停机。
- 该决定为设计输入，不代表现有发布脚本已具备以上能力，不等于设计获批或授权实际部署。当前[首发模板](../../infra/aca-first-apps.bicep)仍将 keepalive 放在 worker App 中，须按后续获批设计调整，不对现有环境重跑首发模板。
- 已按既有授权同步并读回 [#1 迁移维护窗口](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7607898825)（ID `7607898825`）。

### 2026-12-11：r12 四 App 发布实现

- 输入：[r16 需求](../requirements/req-aca-cloud-deployment.md)、[获批 r12 设计](../design/design-aca-cloud-deployment.md)及 [#1 审批记录](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608202237)。用户于 11:11 +08:00 要求本地实现和验证；不配置真实 OIDC、Secrets、发布触发或 Azure 资源，不执行真实迁移/部署。沿用当前分支和未提交基线。
- 实施顺序：先接入 MySQL 持久门禁及业务活动登记和 schema 复核（AC-03a/11a）；再改四目标配置、Job 及切换、就绪、恢复（AC-07a/08a/09/10a/10b/11a/12）；最后对齐首发模板、操作说明和聚焦验证。独立 MySQL 和真实 Azure 的可验证性单独记录。
- [发布脚本](../../scripts/azure/aca_release.py)、[受信工作流](../../.github/workflows/aca-release-trusted.yml)两阶段新增 `ACA_RELEASE_KEEPALIVE_ID`，读取四个独立目标，仍只产两套镜像。v2 检查点/清单覆盖四 App，拒绝旧协议且不降低水位；发布检查审批绕过、后台探针、副本、保活配置一致性和 web 冷启动，不覆盖现场功能开关。
- [门禁](../../backend/aca_release_gate.py)与[一次性控制表](../../infra/aca-release-gate.sql)实现行锁内登记/关门；API、worker、keepalive 按获批协议加入。迁移 Job 复核实际保活结构、活动及锁；有迁移时封门、停四 App 并复核，升级后按依赖恢复且在开门前验证；无迁移不关门或执行 DDL。首发模板分离 keepalive，更新首发空库目标到匹配的 `0009_keepalive_rules`；不用于拆分已有环境。
- Windows Python 3，本地聚焦 `tests\test_aca_release.py tests\test_migrations.py tests\test_api.py tests\test_worker.py` 退出 0，**259 通过、5 跳过**（专用 MySQL 未提供），见[聚焦日志](../evidence/aca-cloud-deployment/dev-release-r25/pytest-focused.txt)。新增 API 封流测试与四 App 发布模块重跑 **74 通过**，见[门禁回归日志](../evidence/aca-cloud-deployment/dev-release-r25/pytest-release-and-api-gate.txt)。首发空库及编译模板定向重跑 **4 通过**，见[首发日志](../evidence/aca-cloud-deployment/dev-release-r25/pytest-first-targeted-final.txt)。初次模板断言没有按 Bicep 编译后的 `variables.copy` 读取，已修正断言并保留[失败日志](../evidence/aca-cloud-deployment/dev-release-r25/pytest-first-targeted.txt)。
- `git diff --check`、PowerShell AST 校验通过，当前文件内容见[哈希清单](../evidence/aca-cloud-deployment/dev-release-r25/content-sha256.txt)；未运行 Actions 专用 lint 或真实 Actions Release。应用侧 SQLite 和模拟 Azure 证据不等于验证了 MySQL 并发协议或 Azure 状态。实际启用前仍须专用 MySQL 测试、Test 独立验证、环境准备与审批、受信 GitHub SHA 及 OIDC/Secrets 的单独配置。当前未提交、未推送、未改真实环境。
- 含首发 PowerShell 模拟的宽回归中间运行退出 1，**373 通过、11 跳过、1 失败**；唯一失败为上述已修正并定向重跑通过的模板断言。未重跑完整宽集；额外 6 项跳过需本地 Nginx 测试镜像。当前状态：本地实现及最终聚焦验证已做；真实 MySQL 停写并发及 Azure 发布未验证，不能据此启用。
- 已按授权同步并读回 [#1 r12 本地实施状态](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608607157)（ID `7608607157`）。

### 2026-12-11：QA-R12-01 复验误报修复

- 用户于 12:50 +08:00 要求 Dev 修复[独立报告](../testing/test-aca-cloud-deployment.md)中的 QA-R12-01（AC-10a、AC-11a），输入为已确认的 [r16](../requirements/req-aca-cloud-deployment.md)、获批 [r12](../design/design-aca-cloud-deployment.md)和 [#1 缺陷证据](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7608944496)。沿用 `agents/aca-actions-existing-env` 和既有工作树，仅修改复验路径、对应回归和操作说明。
- 已有 `verified` 检查点的同候选仍走原审批。用检查点绑定的候选后端 digest 启动现有只读 `inspect` Job，并以本次 run/attempt 关联证据；要求运行时结构检查通过、实际与候选 head 都等于获批目标、门闩为 `open`，再做四 App 及入口复验。失败显式阻断；不执行迁移、开门、应用更新或检查点写入，不把健康探针当作恢复业务的证明。
- 在当前 Windows worktree 运行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py`：退出 0，**79 通过**，含 6 个新增复验场景（成功、`fenced`、`draining`、待迁移、目标不匹配、Job 结果未知），见[日志](../evidence/aca-cloud-deployment/dev-r12-qa01-20261211-1250/pytest-release.txt)。`git diff --check` 通过。未重跑未改动的真实 MySQL 整合、Azure 或 Web；结果转 Test 独立复测，不作为云端启用批准。未访问 `.env`，未配置 OIDC/Secrets、未提交、推送或部署。
- [修复内容指纹](../evidence/aca-cloud-deployment/dev-r12-qa01-20261211-1250/content-sha256.txt)已保存；按既有授权同步并读回 [#1 修复交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7610250245)（ID `7610250245`）。

### 2026-12-11：GitHub CI 候选交审

- 用户于 14:46 +08:00 授权筛选本次变更、在现有 `agents/aca-actions-existing-env` 分支提交、推送并创建 PR，不合并、不打标签、不部署。CI、受信可复用工作流、未启用的触发模板及其直接依赖的四 App 产品、测试、基础设施和需求/设计文档为拟提交范围；本机开发记录、独立测试报告和证据保留本地，其他未授权改动不纳入。
- 核对 `origin/main` 与当前 HEAD 均为 `4e8c00f57847979187b65bf66016b4243d80fa89`；暂存区初始为空，未发现同分支既有 PR。[独立 MySQL 验证](../testing/test-aca-cloud-deployment.md#隔离-mysql-与-azure-只读盘点2026-12-11-1418-0800)为 307 通过、0 跳过，候选文件指纹一致。仅补充 README：独立 keepalive 身份的 Sandbox Group 数据面权限须另行批准，现有 ACA-4 只覆盖 API/worker。
- 本轮本地按 CI 后端选择集执行，退出 0、266 通过、5 个专用 MySQL 用例跳过；完整 MySQL 验证见独立报告，不能将 CI 跳过称为实际执行。前端 Vite 构建退出 0，产物输出到本轮会话目录，保留既有 chunk 体积提示。独立 Web 专项和回归、旧环境切换、环境批准及真实发布仍未完成；PR 仅供 CI 和审阅，不作为合并或部署批准。
- 空库首发和四 App 编译模板定向验证 3 通过、退出 0。已按授权将 25 项直接相关文件提交为 `4b005f1ea6b47ea187b4953f9213b4b07604c08a` 并推送，创建 [草稿 PR #12](https://github.com/JumpStarGroup/copilot_sandbox/pull/12)；远程分支和 PR 的 head 已核对一致。原有本地 Dev/Test 记录未纳入提交，未纳入 `.env`、证据或生效的 Release 触发器。GitHub [CI run](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/48731435296) 已启动，首次读取 Web build 成功、Backend checks 仍在运行；未合并、打标签或部署。
- MCP 未发现评论写入工具；按已有 `gh` 等效路径授权追加并以 MCP 读回 [#1 草稿 PR 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7612615793)（ID `7612615793`），未更改 Issue 正文、标签或状态。
- GitHub 首轮 CI 实际结果：Web build 成功，Backend checks **失败**（19 失败、247 通过、5 跳过），失败为 Ubuntu SQLite `parser stack overflow`，不是本地结果通过。针对新引入的 CI 兼容性，保留全部测试与断言，后端 runner 改为 `windows-2022`，以固定完整 SHA 的 `actions/setup-python` 选择与本机独立验证一致的 Python 3.12.10；本机 SQLite 版本为 3.49.1，工作流会输出实际版本。仅工作流发生变化；PowerShell 脚本语法检查与发布模块 79 项测试通过。本机 `actionlint` 不在 PATH，未将其记为通过；待新 GitHub CI 实际验证。
- CI 环境修复已单独提交并推送，最新候选为 `a7479c14b09aa7a9bd7da2cf98142c7c6da76538`；[#12](https://github.com/JumpStarGroup/copilot_sandbox/pull/12) 仍为草稿。提交后首次读取尚无该 SHA 的检查结果，不能用前一版 Web 结果证明新候选；未启动 Release 或变更 Azure。
- CI 首轮失败及修复已按既有授权同步 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7612659812)，并以 MCP 读回。
- Windows CI 第二轮的 Web build 成功，但 Backend checks 在执行测试前因仓库既有深层证据路径超出 Git for Windows 默认长度而 checkout 失败（[run](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/48731832622)）。不改或删除历史证据，改为仅在 GitHub 托管 Windows runner 的 checkout 前启用 `core.longpaths`；未更改本机 Git 全局设置。新候选仍须实际运行 GitHub CI。
- 上述 checkout 修复已单独提交并推送，最新候选为 `3398e9f154276bbe6fcf2dbee9b5630ee4d02b9d`；提交后首次读取尚无该 SHA 的检查结果，不能将旧版检查结果当作新候选通过。
- GitHub 最新 [CI run](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/48731965752) 对上述最新 SHA 已完成：**Backend checks 成功（266 通过、5 个专用 MySQL 跳过）**，**Web build 成功**；runner 实测 SQLite 3.49.1。CI 有现存 Alembic 弃用警告及 checkout/setup-python 的 Node 20 被强制以 Node 24 运行的提示，未因此虚报失败或无警告。专用 MySQL 的 307 项结果仍以本机独立验证为准；Web 浏览器专项/回归和 Azure 环境切换尚未完成。
- 最新检查状态已同步并通过 MCP 读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7612727809)。

### 2026-12-11：开发侧 Web 回归执行

- 用户要求开始 Web 回归后，本角色在本地运行既有 `tests\e2e`，没有修改 Test 用例或产品代码；本次为 Dev 执行，**不是 `SDLCRole_Test` 独立技术结论**。候选为 `3398e9f154276bbe6fcf2dbee9b5630ee4d02b9d`，前端和 E2E 文件无额外未提交修改。
- 当前候选的 Vite 构建退出 0；在独立 loopback 端口启动仅提供该构建的静态服务，核对首页字节一致。浏览器测试由既有 fixture 拦截外部请求并模拟 API，未连接 Azure 或共享数据库。因当前 Playwright 缺少 Chromium，安装到本轮会话目录，完成后删除；静态服务已停止。
- 首轮运行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\e2e`：退出 1，22 通过、1 失败、43 个路径长度错误；保留[日志](../evidence/aca-cloud-deployment/dev-web-regression-20261211-1501/pytest.txt)。更换本轮独占的短证据路径后原命令全部重跑：退出 1，**63 通过、2 失败、0 跳过**，见[日志](../evidence/aca-cloud-deployment/dev-web-regression-20261211-1501/pytest-short-path.txt)和[315 项浏览器证据](../evidence/aca-cloud-deployment/dev-web-regression-20261211-1501/browser-evidence.zip)；短路径临时文件已清理。
- 两个失败分别为 PAT 进度按钮禁用（`test_pat_submission_clear_close_navigate_reopen_tracks_without_replay`）和模拟 Device Flow 确认取消后用户码未消失（`test_cancel_device_authorization_warns_about_retained_sandbox`）。其症状与[既有独立 Test 报告](../testing/test-leafyseadragon-aca-web.md)的 D-01/D-02 相同；该报告中用户曾明确 D-01 对当时 NGINX-only 补丁不构成阻塞、Device Flow 不对真实用户开放。该决定不能直接冒充本次四 App 发布的独立技术结论或业务接受；失败断言均保留，需 `SDLCRole_Test` 和人类按当前范围核对，不以构建或 CI 成功覆盖失败。
- 这些本地阶段记录和测试证据未纳入 PR；用户询问是否需要推送时，先只读核对工作树和 PR，不擅自提交、推送、合并或部署。
- 开发侧 Web 回归结果已同步并通过 MCP 读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7612994172)。

### 2026-12-11：合并后 GitHub 发布配置盘点

- 用户确认 [PR #12](https://github.com/JumpStarGroup/copilot_sandbox/pull/12) 已合并并要求继续检查 GitHub 端。依据[需求 r16](../requirements/req-aca-cloud-deployment.md)、[设计 r12](../design/design-aca-cloud-deployment.md)和 [#1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1) 最新阶段记录，本轮仅核对配置（AC-07a、AC-08a、AC-09），沿用当前分支，不读取 `.env`，不改仓库或 Azure 设置，不启用触发器、不发布或部署。
- `gh pr view`、`gh api` 和 `gh run view` 读回：#12 已合并，`main` 为 `b2e4ffe7729720ceb2a0e33bf17d092c42194f79`；[合并后 push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/48734555682) 的 Backend checks、Web build 均成功。合并树和 Actions 分别证实受信可复用工作流已存在，正式入口只有 `.example`，没有注册的正式 Release 触发器。
- `aca-test` 的 Environment API 确认两名审批者、禁止自批及管理员绕过，唯一部署规则为 `Tag: v*`；`ACA_RELEASE_GITHUB_ENVIRONMENT_ID` 值与 Environment ID 相符。Environment Secrets API 精确返回 0 条，[契约中的 11 个 Secret](../../README.md#aca-existing-release)全部缺失；仓库及对本仓库可见的组织级变量/Secrets 名单中也没有 `ACA_RELEASE_*`。OIDC subject 配置仍为 `use_default=true`，没有自定义 claims；Azure 联合凭据本轮未核验。
- `immutable-releases` API 确认不可变 Release 已开启；`v*` 的生效 Tag 规则分别限制创建、禁止更新及删除。主分支规则集要求至少一人审查且禁止绕过；经典分支保护查询返回 404（使用规则集），生效规则集中没有 `required_status_checks`。建议管理员将已注册的 Backend checks 和 Web build 设为 `main` 合并必需检查；受信发布门禁仍会另行校验正式候选的 `main` push CI。
- 本轮没有启动新测试。首次发布仍未就绪：沿用[上轮 Azure 只读证据](../testing/test-aca-cloud-deployment.md#隔离-mysql-与-azure-只读盘点2026-12-11-1418-0800)，独立 keepalive 未就绪，实际 schema、旧写入者安全排空、迁移 Job 适配与 v2 基线待确认。先另行批准 Azure 遗留切换与受信身份/Secrets 配置，再按同一完整 SHA 装配 OIDC 和正式入口；不以合并或 CI 成功代替真实审批、验证或部署。
- MCP 未提供评论写入工具；按已有 `gh` 等效路径授权追加，并以 MCP 读回[本轮 #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7613118129)。

### 2026-12-11：Azure 接入准备与合并门禁复核

- 用户要求尽快开始 Azure 配置。本轮按 r16/r12 在已授权测试资源组内先完成只读复核（AC-07a、AC-09、AC-10b、AC-03a），不把配置请求扩大为发布身份授权、付费资源创建、停机、Job 执行或数据库 DDL。
- GitHub `GET /rules/branches/main` 退出 0，现已返回 GitHub Actions 的 **Backend checks** 与 **Web build** 两项必需检查；一人 PR 审查保留。`aca-test` 的 Environment Secrets 仍为 0，仓库 OIDC subject 仍为默认配置。正式触发器不启用。
- `az containerapp list`、各 `revision list`、`az mysql flexible-server list`、`az acr list` 读回成功。现场仍只有 API、worker、web，均为 Single revision、固定 digest、一个健康活动副本；API/worker 未启用发布门闩，worker 无 `/readyz` 探针，web 副本固定 1/1 且无 `release-checkpoint`。MySQL 8.4 Ready，私网且禁用公共访问；此处 8.4 是服务器版本，不是业务 schema。现有 ACR 启用公共访问，管理员账户已禁用，未验证 runner 访问或推送权限。首轮 App 投影因 PowerShell/JMESPath 引号退出 2，改用单引号字面值重查成功。
- `az containerapp job list/show` 和 `execution list` 读回成功。既有迁移 Job 为 Manual、并行/完成数均为 1、重试 0、超时 600 秒；与三个 App 使用的目标 ACA Environment 及目标 ACR 对应，配置单一拉取身份、一个迁移 Secret 引用、一个迁移容器且无卷。持久模板仍为首发 `backend.cloud_first`；普通发布使用 `backend.cloud_release` 的单次覆盖，不从 Portal 启动首发模板。该 Job 是复用候选，实际库账号权限、镜像、结果关联及信任边界待验证，不基于静态配置创建重复 Job。最近列出的三次历史执行均已终止（两次失败、一次成功），不证明当前业务没有在途任务。
- **下一道门槛是获准的私网只读会话**：先读 `alembic_version.version_num`，随后按实际 revision 核对结构和已知写入者、在途状态。只读快照不当作停写证据；依 r12 §C.6，旧版没有门闩时须另行评审并批准遗留切换与安全退场办法。确认后才准备门禁、与实库相容的四 App 基线和 v2 检查点，再配置发布身份及 Secrets。未读 `.env` 或凭据值，未连 SQL，未修改 GitHub/Azure 设置或运行 Job。
- 按已有 `gh` 等效路径授权追加，并以 MCP 读回[本轮 #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7613577005)；本机记录 `git diff --check` 通过。

### 2026-12-14：实库版本读回与遗留切换判断

- 用户在现有 ACA Job 的一次性只读执行 `job-sandbox-first-migration-jdkpi33` 日志中读到 `SCHEMA_VERSION=0004_pat_credential`。Dev 使用 `az rest --method get` 仅查询该执行的状态和时间，退出 0，Azure 返回 `Succeeded`（09:57:09–09:57:41 +08:00）。用户提供的日志标记是版本证据；执行状态由 Dev 独立读回。未重新启动 Job，未读取完整日志或凭据。
- 当前 `main` 仍为 `b2e4ffe7729720ceb2a0e33bf17d092c42194f79`；对照 GitHub 文件清单，9 个本地迁移脚本的 Git blob 均一致。本地 `python -m alembic heads` 退出 0，唯一目标为 `0009_keepalive_rules`。迁移链为 `0004_pat_credential` → `0005_pat_renewal` → `0006_wechat_acp` → `0007_wechat_attempts` → `0008_conditional_keepalive` → `0009_keepalive_rules`。[隔离 MySQL 回归](../../tests/test_migrations.py#L260)已覆盖从该源版本迁移到目标的路径，但测试库有预置门闩，不代表现网旧进程可安全退场。
- AC-03a/AC-10b：采用当前构件时，需按[设计 r12 §C.6](../design/design-aca-cloud-deployment.md#c6-新协议首次启用前的准备不在常规-release-内)，在独立获准的一次性维护窗口内先升级结构、准备门闩与四 App 基线，不能由首个正式 Release 补齐。下一步先核对实库与 `0004` 的结构是否一致、是否残留后续迁移的列或表、门闩表状态及旧任务/租约/待对账情况；再确定封流、排空、停写和恢复的操作与证据。版本读回不能证明结构完整、没有部分 DDL 或当前无写入者。未执行新 SQL、DDL、停机、配置写入或部署。
- 按已有 `gh` 等效路径授权追加，并以 MCP 读回[本轮 #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7685251922)。

### 2026-12-14：现网只读预检结果

- 用户运行一次性 ACA Job 只读预检，执行 `job-sandbox-first-migration-sdae90b` 状态 `Succeeded`。用户提供结果后，Dev 从目标 ACA Environment 的 Log Analytics 只读查得唯一同执行标记，UTC `2026-12-14T02:15:30.3606405Z`：版本 `0004_pat_credential`；所查缺失表、缺失列、后续迁移表和列、门禁表均为空，待处理、租约、待对账计数均为 0。最初查询日志为空，稍后实际入库；未重复启动 Job。
- 这些检查只覆盖本轮指定的关键表列和三类业务状态，不证明全部 schema、索引、外部操作和其他写入者无异常，也不证明现在仍然空闲；旧应用未启用门闩。进入获准的维护窗口时须重新核对并独立证明已封流、在途结束、所有写入者停止；零计数或关闭开关不能替代证据。
- 下一步按已批准设计 §C.6，请环境负责人和 Architect 确定并评审一次性遗留切换方案、维护窗口、失败处置以及当前构件/迁移 Job 来源；在条件明确且分别取得所需授权后，才准备控制表、必要迁移与四 App 基线。`aca-test` OIDC、Secrets、入口启用和正式 Release 仍待单独处理。本轮未执行 DDL、停机、配置写入或部署。
- 按已有 `gh` 等效路径授权追加，并以 MCP 读回[本轮 #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694150364)。

### 2026-12-14：维护窗口获准，遗留停机门禁阻塞

- 用户于 17:40 +08:00 确认可“现在”安排维护窗口；记录为窗口时间可立即开始，不将其扩大解释为跳过停写门禁、迁移或切换批准。随后只读复核三个现有 App：API、worker、web 均 `Running`，各有一个副本；MySQL `Ready` 且 public access disabled。Job 历史执行均已终止，没有本轮新的 Job；此前的只读预检在 10:15 +08:00 结束，不能证明当前在途状态。
- 代码核对现有 worker 的主循环没有 SIGTERM/graceful-drain 处理；现网 API/worker 也没有 `ACA_RELEASE_GATE_REQUIRED=true`，MySQL 尚无 gate 表。直接停止 worker 可能在 Azure 外部副作用进行时中断进程，旧 API 仍可能接收请求；不能用当前不完整预检、关闭 keepalive、停止 web 或简单杀进程证明已经安全排空。
- **安全阻塞：没有已实现并批准的 legacy 封流/排空办法。** 本轮不停止任一 App，不关 ingress，不建表，不运行 Alembic，不启 keepalive，也不初始化检查点。必须先由 Architect/环境负责人确定一个明确、可核验的遗留停写切换方案及中断/恢复处理，验证现场已有工作结束，并取得对应执行授权；方案可行后再使用当前维护窗口。窗口获得批准不等于云端实际变更或发布验证通过。
- 按既有授权追加并以 MCP 读回[本轮 #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694187482)。

### 2026-12-14：用户授权停站并要求 Actions 更新

- 用户于 17:43 +08:00 明确表示目前没有真实用户，可以停服务进行更新，并要求**通过 GitHub Actions 更新，不能使用本地脚本直接部署**。本决定明确了允许停站和执行渠道，不假定无在途外部任务、不视为修改需求/设计及授权 Git 提交、推送或 PR；不跳过人工审批和独立验证。
- 远端 `main` 仍为 `b2e4ffe7729720ceb2a0e33bf17d092c42194f79`；只读查询注册的工作流仅有 CI 与 `workflow_call` 受信发布工作流，正式 Release 入口仍为未启用模板，没有可运行的一次性 legacy 切换 Actions。`aca-test` 的 Environment Secrets 当前 0 项，OIDC subject 仍为默认；不能从现状触发真实发布。
- 已批准的 r12 将真实 keepalive 创建/拆分及遗留切换排除在日常 Release 外，并要求单独的安全退场方案；用户新增“首次切换也必须由 Actions 执行”涉及独立触发、身份信任、资源创建和恢复，需要 Architect 修订、批准后 Dev 实施。当前仍缺实际四 App 基线及独立验证；不能通过直接改脚本、复用不匹配的 OIDC 或本地执行绕过。服务未停止，未触发 Actions、迁移或部署。
- 按既有授权追加并以 MCP 读回[本轮 #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694255653)。

### 2026-12-14：r17/r13 首次 Actions 接入——开发输入与清单

- 输入：[需求 r17](../requirements/req-aca-cloud-deployment.md)已由本对话用户确认一次性例外，[设计 r13](../design/design-aca-cloud-deployment.md)已于 17:56 +08:00 获批准；[#1 PM 交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694761945)已读取。用户于 18:03 要求尽快实施。沿用 `agents/aca-actions-existing-env`；当前 `HEAD=3398e9f154276bbe6fcf2dbee9b5630ee4d02b9d`，需求/设计/本 Dev 记录有继承的未提交修改，Test 报告未跟踪，均保留。工作树 `HEAD` 不代表含本地修改的完整内容。
- 授权：本轮开发及开发验证；已有 Issue 评论授权继续有效。未授权提交、推送、PR、修改 Azure/GitHub 设置或实际部署；不读取 `.env` 和任何云端运行时密钥。

| 任务/文件 | 前置依赖 | 预期结果 | 关联 AC | 验证 |
| --- | --- | --- | --- | --- |
| D1 `backend/cloud_release.py`、`tests/test_aca_release.py` | r17/r13 | 先实现可在无 gate 的 `0004` 库上运行的受限只读预检；版本、结构、部分 DDL、在途和 gate 状态异常明确阻断；结果仅是快照，不当作旧服务安全排空 | AC-03a/09/13 | 隔离 SQLite 迁移与错误注入、现有发布回归；不访问真实数据库 |
| D2 首次受信工作流、调用模板及身份校验 | D1，已批准 r13 | 正式 Release、固定工作流 SHA、独立审批/精确 OIDC；没有完成安全前置时不获得写操作的成功结果 | AC-07a/08a/09/13 | 事件、审批、身份、重跑和失败注入 |
| D3 一次性 Azure 编排、迁移及四 App 基线 | D1/D2，安全排空与环境互斥机制可执行 | 精确目标、旧写入者安全退场、零副本外壳、门禁/迁移、四 App、可对账检查点；不弱化日常发布 | AC-03a/10a/10b/11a/12/13 | 隔离状态机/竞态/部分 DDL/未知结果、真实能力另行授权验证 |
| D4 README、开发记录与交接 | D1–D3 | 操作步骤、实际测试/限制、独立 Test 范围 | AC-09/13 | 文档链接、静态检查、相关回归 |

- **输入风险**：r13 要求证明旧 API 所有在途请求可观测、入口阻断覆盖全部内部调用且旧 worker 的外部操作终结；现有旧版未启用门闩、无已验证 graceful drain，r13 将必要过渡机制另列设计/授权，尚未给出可自动核验的旧版证据协议。r13 同时要求真实 ARM 条件更新或经验证环境级锁；不能把当前非原子的 tag 读取后 Merge 当锁。先实现可独立验证的只读能力并调查可复用证据；无法闭合前，不编造完整工作流或绕过门禁。
- **本轮实际变更**：`backend/cloud_release.py` 增加 `preflight`，在目标库只读检查固定源/目标版本、门闩/已知后续对象、列/主键/外键/唯一约束/索引和数据库任务快照；参考 `0004` 结构由候选迁移在临时内存 SQLite 生成，不对目标执行 DDL。MySQL 表须为 InnoDB；结果 `legacy_snapshot_unfenced` 不表示停写或排空。`tests/test_aca_release.py` 新增 8 个预检场景，覆盖正常、忙碌、部分门闩/后续 DDL、缺索引、错误版本和 CLI 关联；`README.md` 明确旧环境 Actions 接入尚未完成及快照边界。没有启用或修改正式工作流。
- **验证**：系统 Python 运行聚焦测试首先因缺少 Alembic 在收集阶段失败，退出 2、未执行测试；未安装依赖，改用现有 `.venv`。仓库根目录设置 `PYTHONDONTWRITEBYTECODE=1` 并仅在子进程移除数据库 URL/TLS 与五个专用 MySQL 测试 URL 后，运行 `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出 0、**99 passed、5 skipped**，见[聚焦日志](../evidence/aca-cloud-deployment/dev-r13-20261214-1803/pytest-release-migrations.txt)。5 项均未配置获授权的专用空 MySQL；真实 MySQL 类型/索引映射和 Azure 不算已验证。`git diff --check` 通过。
- **内容标识**（SHA-256，均含未提交改动）：`backend/cloud_release.py` `1ccb2aab1b3da623e8967235987ce21f55af392aca50c204410e8bcbc648e6e5`；`tests/test_aca_release.py` `02a691576b09b89e594c5b27d429c934f08240d14a714a95750a2cc550ccc787`；`README.md` `fee891519cbe208c4f8796140034ea76498d2ef305e419bc8e3c6fac194b3cb3`。
- **最新用户意向与未完成**：用户强调可以停机维护、希望简化；是否接受先中断旧 API/worker 后对未知结果对账尚未明确，不把允许停站推定为允许中断外部操作。D2–D4 尚未完成，旧版可观测排空与环境原子互斥仍须解决；未停止服务、触发 Job、创建资源、迁移或部署，不交付为已完成或已通过独立测试。已通过授权路径追加并用 MCP 读回[开发进展评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7694955273)。

#### 18:10 用户明确采用直接停旧版方式

- 2026-12-14 18:10 +08:00，用户明确“允许直接停止旧 API 和 worker，即使可能中断正在执行的操作”。本轮按该最新人类决定实现首次接入的 **stop-first** 路径，替代先前首次切换要求旧版优雅排空的顺序；不将该决定扩大为允许忽略数据库中的未完成/结果未知记录，也不改动后续日常发布的排空协议。已确认的停机业务决定不再反复要求用户确认。
- 更新实施顺序：固定正式 Release/CI → 受保护审批、构建一次并绑定不可变清单 → Actions 建立无业务凭据、无 ingress 的 keepalive 外壳并确认停止/零副本 → 管理员在 Azure 安全注入新 App Secret → 第二受保护审批 → Actions 直接停止 web/API/worker 并读回全部旧 revision 零副本 → 私网只读预检 → 同一数据库连接持 advisory lock 初始化门禁并封闭 → 迁移 → 四 App 配置/启动/健康 → 开门、版本水位及收尾。任何未完成/未知工作、部分 DDL 或 Job 结果未知均停止，不盲重放。
- 同一环境自动发布入口使用与日常发布相同的 GitHub 并发组、禁止取消在途运行；维护审批需确认没有其他手工/自动发布者并行改动。Azure tag 是持久所有权/阶段证据，**不声称读后 Merge 是原子锁**；数据库初始化/DDL 另以真实 MySQL advisory lock 互斥。真实启用前仍须核验专用身份、唯一获准自动写入路径及环境独占条件。

#### stop-first 本地实现与开发验证

**当前状态**：D1–D4 的本地实现和下列适用开发验证完成；未提交、推送、创建 PR/Tag/Release、修改环境配置或执行 Azure 写操作。不是已上线、独立 Test 通过或业务接受。需求 r17/设计 r13 中旧版停机前排空的历史措辞，由上节最新用户决定在本次首次接入范围内覆盖；后续由对应上游角色维护一致化，不伪造其修订或批准。

| 实施项 | 实际文件/行为 | AC |
| --- | --- | --- |
| D1 私网预检与初始化 | `backend/cloud_release.py`：固定 `0004`/`0009`，目标只读结构/在途快照；`bootstrap` 仅 MySQL，获取与日常迁移相同的 advisory lock，重新预检后使用 canonical SQL 建门禁并 `drain → fence`。部分门禁、忙碌、锁失败明确停止 | AC-03a/09/13 |
| D2 首次受信入口 | `.github/workflows/aca-bootstrap-trusted.yml`、不活动的 `aca-release-bootstrap.yml.example`：仅正式 Release 调用、固定 SHA、CI、两个保护环境/精确 OIDC、第二阶段重核两次本 attempt 审批。与日常同一并发组，未启用 caller | AC-07a/08a/09/13 |
| D3 首次协调 | `scripts/azure/aca_bootstrap.py`：仅 `v0.1.0` maintenance；三 App 原配置指纹/镜像、目标/说明哈希与原 run 的不可变 artifact 绑定；Actions 创建/停止独立外壳，安全准备后直接停旧三 App，确认四 App 零旧副本，再预检/门禁/升级/四 App/开门/真实版本水位。旧 App 只 PATCH template，保留身份、Secret 和网络 | AC-03a/10a/10b/11a/12/13 |
| 共享代码与构建 | `release_gate.py` 复用第二环境审批；`aca_release.py` 参数化受信 OIDC、复用有完整 archive 哈希/ID 校验的清单下载、识别无 gate 的预检结果；默认日常行为不变。backend Dockerfile、Actions archive 和既有首发允许列表同时包含 canonical gate SQL，避免新 COPY 缺文件 | AC-09/11a/13 |
| D4 使用与恢复 | README 补齐 B→C 两次合入、两环境配置、两次审批、Azure 私密录入新 App Secret、直接停旧版、失败对账及成功后切日常。未预建门禁、写零水位或以本机首发脚本代替 Actions | AC-09/13 |

- **外壳实现边界**：固定 `python -c` sleep 命令，不启动任何业务模块、没有业务 Secret/env/ingress；创建时 Azure 可能短暂运行 sleep，Actions 随后明确 stop 并核对全部 revision 零副本，才允许管理员录入 Secret。不能将它描述为已实证“创建期间绝不启动任何代码”。设计 r13 该绝对措辞与此实现解释需 Architect 独立复核；隔离 ACA 创建/停止语义仍是启用前验证项，不自行视为已获额外批准。
- **配置与恢复**：同一 bootstrap client/tenant/资源/identity 在两环境一致，只有 GitHub Environment ID/精确 subject 不同；配置指纹拒绝审批间漂移。干净 `images` 可原 run 重审并沿用清单；`verified` 仅复验真实 schema/门禁/四 App。任一中途阶段不自动续跑，**不接受把首次检查点改成日常 `retryable` 来重放**；先独立对账并取得处置授权。默认关闭条件保活派发，不宣称 AC-12 开启派发已验收。
- **测试变更**：在既有 `tests/test_aca_release.py` 新增本轮 8 项预检、37 项首次编排/外壳/配置/身份/两次审批/清单防漂移/真实版本水位/锁与忙碌失败/构建上下文场景；既有审批用例扩展第二 Environment 增加 5 项。没有删除、跳过、重命名既有用例或削弱断言；不新增项目依赖或 runner。新编排使用合成 ARM/Job 注入；不是 Azure 实测。

**最终开发回归**（执行角色 Dev，仓库根目录，Python 3.12.10 / 现有 `.venv`）：

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py tests\test_aca_first_deployment.py::test_first_deployment_guards_and_isolated_source_context -k 'not test_first_deployment_guards_and_isolated_source_context or (prepare and valid)'
```

- 执行子进程设置 `PYTHONDONTWRITEBYTECODE=1`，移除 `DATABASE_URL`、`DATABASE_TLS_REQUIRED`、`MYSQL_HOST` 和现有五个专用迁移测试 URL，避免连接共享数据库。首次结果 **1 failed、142 passed、5 skipped**，退出 1：[原失败日志](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/pytest-release-migrations-context.txt)。失败为 Python 启动 Windows PowerShell 5 时继承 PowerShell 7 `PSModulePath`，错误加载 PS7 Utility 而找不到 `Get-FileHash`；直接 PS5 调用正常，去掉测试子进程继承的该变量后使用各宿主默认模块发现。没有修改共享机器、产品或测试断言迎合环境。
- 相同命令在仅当前验证进程额外移除 `PSModulePath` 后，退出 **0，143 passed、5 skipped、62 deselected，16.31 秒**；包含 PS5/PS7 两项真实脚本、模拟 Azure 的 prepare/source-context 测试。见[最终日志](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/pytest-release-migrations-context-host-default.txt)及[执行上下文](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/validation-context.txt)。5 项为没有获授权的专用空 MySQL；57 项是既有 Alembic `path_separator` warning。未启动 MySQL、Docker、网站或其他共享服务，未重用早前 Test 的专用服务启动授权。
- 新增的 bootstrap/第二环境相关子集曾实际运行 **46 passed**；最终以上完整相关回归覆盖其当前内容。早先 `99 passed` 只证明当时的预检版本，不用于证明当前首次编排。
- **工作流检查**：[记录](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/workflow-validation.txt)。机器无 actionlint，未改项目依赖；从官方 Release 下载并校验会话内 actionlint 1.7.12。首次检查发现 job 级 `env` 不能使用 `runner.temp`，已移至具体执行 step。当前两条受信工作流与首次 caller 模板（仅内存替换占位 SHA）检查退出 0。该版本 schema 尚不识别 [GitHub 官方已支持的 `concurrency.queue: max`](https://docs.github.com/actions/using-jobs/using-concurrency)，仅以精确错误匹配排除该兼容项；未移除队列保护，也不把结果称为无排除的完整 schema 校验。未配置 shellcheck/pyflakes，另以 Python AST 检查受影响代码和内联固定工作流解析代码。
- **静态/文档检查**：受影响 5 个 Python 文件与工作流内联 Python 语法通过。首次全历史 Dev 文档链接检查发现继承的 `../evidence/leafyseadragon-aca-web/20261204-legacy-1408/relay-02/comparison.json` 缺失，见[初次检查](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/static-validation.txt)；不伪造该旧证据、不越界补造或删除引用。本轮新增段及 README 本地链接[另行检查通过](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/static-validation-current-scope.txt)；`git diff --check` 通过。
- **当前内容依据**：`HEAD=3398e9f154276bbe6fcf2dbee9b5630ee4d02b9d` 加未提交内容；[代码/测试及输入 SHA-256 清单](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/content-manifest.json)由工具集中生成，包含首次工作流/模板等未跟踪产品文件，不能仅按 HEAD 重现本轮候选。

**下一步与未验证边界**：

1. Architect 复核最新首次 stop-first 决定、外壳“不启动业务”解释和独占维护权限/锁边界；PM/Architect 仅更新受影响上游记录，不重新要求用户批准已明确的中断决定。未完成真实互斥权限核验前，不启用。
2. 通过 `/agent SDLCRole_Test` 提交同一需求 r17、设计 r13、最新用户决定及本 Dev 记录/内容清单；Test 针对当前内容重建独立后端门禁，再做适用专项及 Web 回归，不能沿用 r12 报告或 Dev 合成结果当作独立通过。必测正常旧库 → stop-first → 初始化/迁移/四 App/真实水位、两次独立审批/精确 OIDC、旧副本非零/数据库忙碌、部分 DDL/日志延迟或未知 Job、配置漂移、中途失败不重放，以及日常发布回归。
3. 真实 MySQL 8.4 类型/索引反射、advisory lock 与完整 bootstrap SQL，实际 ACA 外壳/专用 identity ACR 拉取/stop 和全部 revision 归零、两套 OIDC/审批/RBAC/日志、真实四 App 健康均尚未验证。此前 Test 的 r12 本地 MySQL 通过不覆盖本次新代码；现有 Test 报告没有当前候选 Web 通过结论。本次未做前端产品修改，不以无关前端构建冒充 Web 测试。
4. 代码审阅、独立验证与分别授权后，按 README 合入固定 B、配置环境，再合入唯一 caller 得 C；对 C 的 CI 成功才发布 `v0.1.0`。当前 `.example` 不活动，不存在“现在已经可以直接触发并必然上线”的结论。部署后验证、业务接受与环境批准仍分别留证。

- **Issue 同步**：已按既有 `gh` 等效路径授权追加，并用 MCP 读回[用户直接停旧版决定](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7695246863)及[首次编排实现/开发验证/剩余边界](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7695830601)。未修改正文、标签或状态，未自动切换角色。

#### 2026-12-15：按授权核查并提交

- 用户要求检查后提交，并保留由用户手动发布正式 Release 的路径。本机核对前轮 12 个 SHA-256 指纹均匹配，暂存差异检查通过。使用现有 Python 3.12.10，在仓库根执行前轮命令并加入 `tests/test_api.py`、`tests/test_worker.py`、`tests/test_keepalive.py`；仅当前进程移除 `PSModulePath` 及数据库连接变量，退出 0，**353 passed、6 skipped、62 deselected**。六项跳过均缺专用 MySQL；见[提交前回归日志](../evidence/aca-cloud-deployment/dev-r13-stop-first-20261214-182950/precommit-backend.txt)。这不是 Azure 部署后验证。
- 本地提交 `67e1e00a24cf4f5eb611c5195db9fba61560c2c8`（`agents/aca-actions-existing-env`）仅含首次接入实现、工作流、不活动触发模板、相关测试与 README 共 10 个文件。继承的本机需求、设计、开发、Test 记录和本机证据均未纳入提交。未推送、创建 PR/Tag/Release、修改环境或部署。发布仍需先合入受信工作流，用实际合入 SHA 配置 OIDC 并固定唯一 caller；待包含 caller 的候选通过 main CI，用户再手动发布正式 `v0.1.0`。
- 本轮提交与回归已同步并用 MCP 读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7719510453)。

#### 2026-12-16：发布前复查及日志认证修复

- 用户要求继续检查，为推送和发布做准备；本轮仅检查、修复和本机验证，未授权推送/发布，未修改云端或启动 Job。基线为已提交 `67e1e00`，此前未提交的需求/设计/开发/Test 记录保留。
- 只读检查：GitHub `main` 为 `b2e4ffe7729720ceb2a0e33bf17d092c42194f79`；实际仅有 `aca-test` Environment，其 `v*` Tag 策略、具名审批、防自批、防管理员绕过存在，但其 Environment Secret 数量为 0；未列出 `aca-test-bootstrap`。仓库 OIDC 定制查询返回 404，不能将其当成已配置或断言不存在。首次 caller 仍为 `.example`，尚未启用。配置需由获准管理员完成。
- Azure 只读核对：原 API、worker、web 为 Running/Succeeded、latest=ready，容器镜像均按 digest 固定；worker 包含新 keepalive 所需六个非秘密设置名称。现有迁移 Job 为 Manual、单 `migration` 容器、parallelism/completion 1、retry 0、timeout 600 秒，并有名为 `migration-database-url` 的 Secret；未读取其值。新 keepalive App 查询失败，不据此证明一定不存在或已创建。上述不证明数据库当前状态、完整权限、四 App、发布身份或停机迁移通过。
- **发现并修复阻断问题**：原 `aca_release.py` 将日志 API 地址 `https://api.loganalytics.azure.com` 同时作为 token audience。在当前已登录用户/目标订阅只读验证：此 audience 取 token 返回 `invalid_resource`；`https://api.loganalytics.io` 成功，使用该 token 向原 `.azure.com` API 资源范围 POST 查询历史 Job 的名称/容器/计数成功返回 1 条，未读取日志正文或输出 token。若不修复，Actions 即使 Job 成功也无法获得日志终态证据，停在未知状态；这不是实际发布身份已授权的证明。现分离 endpoint 与 audience，无失败回退，并新增针对 Job 结果请求的测试；README 已说明。实际发布专用身份的取 token 和限定日志 RBAC 仍须验证。
- `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，Python 3.12.10、仓库根目录，移除当前子进程外部数据库变量及 `PSModulePath`，退出 0，**142 passed、5 skipped**（专用 MySQL 未配置）；[本轮日志](../evidence/aca-cloud-deployment/dev-review-20261216/pytest-release-migrations.txt)。初始无修复版本 141 passed/5 skipped；旧测试未发现真实 tenant audience 问题。`az monitor log-analytics query` 命令帮助曾因缺扩展尝试交互而失败，未安装扩展；后使用既有 `az` 和内存 token 对目标资源只读 POST 验证，未写入日志正文或凭据。
- 修复涉及 [发布脚本](../../scripts/azure/aca_release.py)、[发布测试](../../tests/test_aca_release.py) 和 [README](../../README.md)，当前**未提交**，不能仅推送 `67e1e00` 冒充含本轮修复。真实 MySQL bootstrap、Actions OIDC/审批、发布身份日志权限及独立验证仍未完成；停旧服务前也须复核现场。后续须先提交本轮修复并合入受信 SHA、配置两个 Environment/精确联合凭据、合入唯一 caller、确认候选 main CI；用户再发布正式 Release。
- 已按授权同步并读回 [#1 复查评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7756532133)；[本轮内容哈希](../evidence/aca-cloud-deployment/dev-review-20261216/content-manifest.json)包含未提交修复，不能只用 HEAD 代表。

#### 2026-12-16：授权提交修复并推送分支

- 用户确认授权提交日志认证修复并推送工作分支，同时询问 GitHub/Azure 配置与正式 Release 的先后顺序。提交前复核上轮 3 个修复文件哈希与测试结果一致；建立提交 `32ddc5cc28ceee4c7fb4b5e1c1b7d2be0aeed352`，包含受影响脚本、测试和 README，未提交继承的本机阶段文档。
- `git push origin agents/aca-actions-existing-env` 退出 0；以 `git ls-remote --heads` 读回远端该分支为 `32ddc5cc28ceee4c7fb4b5e1c1b7d2be0aeed352`。本次仅推送分支，未创建 PR、合并、发布 Release、修改 GitHub/Azure 配置或部署。远端提示默认分支存在 2 个 moderate Dependabot 告警，本轮未调查或修改。
- 顺序是：先通过受保护 PR 合入受信工作流取得实际合入 SHA `B`，管理员再完成两个 Environment、审批、bootstrap OIDC/权限及配置，并经后续 PR 使用 `B` 启用唯一 caller；候选 `C` 的 main CI 通过后，由用户发布正式 `v0.1.0`。当前并非已经可发布状态；真实 MySQL bootstrap 和发布身份日志权限仍待验证，审批/停站/实际发布另留证。
- 本次分支推送及配置顺序已同步并用 MCP 读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7756662820)。

#### 2026-12-16：用户配置两个 Environment，准备 OIDC

- 用户报告 `aca-test` 和 `aca-test-bootstrap` 已配置；只读 GitHub API 确认两个环境均存在，均有具名审批、防自批、防管理员绕过和唯一 `Tag: v*` 策略。只列配置键名：前者有 `ACA_RELEASE_GITHUB_ENVIRONMENT_ID` Variable、0 个 Environment Secrets；后者 0 个 Variable、0 个 Environment Secrets。未读取 Secret 值，运行所需配置仍未完成。
- 更正此前 OIDC 查询：先前的 404 来自错误路径 `/actions/permissions/oidc/customization/sub`，不能据此判断仓库设置。现在用正确的只读路径 `/actions/oidc/customization/sub` 得到 `use_default=true`、`use_immutable_subject=true`，实际返回的仓库前缀为 `repo:JumpStarGroup@130483036/copilot_sandbox@1469515858`。尚未更改模板；不假装首次工作流实际运行过或其 token 已验证。
- `main` 只读核对仍为 `4c1fee292330ebb2766610264563e8d05c07e167`。下一步由管理员建立独立 bootstrap Entra 应用及两条精确环境联合凭据，再按本任务设计配置仓库级 OIDC subject 模板及两个环境的参数。修改仓库模板影响同仓库其他使用 OIDC 的工作流，须在操作前确认影响；切勿泄露 token、连接串或 client secret。仅进行指导和只读检查，未修改 GitHub/Azure 配置、授权角色、发布或部署。
- OIDC 查询更正及配置现状已同步并通过 MCP 读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7757252216)。

#### 2026-12-16：核对 bootstrap 联合凭据

- 用户报告两条凭据已创建。当前 Azure CLI 登录目录中可读到唯一的 `github-aca-test-bootstrap` 应用注册；`az ad app federated-credential list --id <应用对象 ID>` 两次成功读回，均只有 `aca-test-prepare`，其 issuer、单一 audience 和 `aca-test` subject 全部精确匹配；未读回 `aca-test-bootstrap` 对应凭据。先在同一目录、同一应用注册中复核第二条已保存，不因用户报告或另一个应用中的条目认定两条已绑定。
- GitHub 当前仍为默认 OIDC 模板、启用不可变 subject。固定 `main` SHA 上只有两个 ACA 可复用工作流使用 OIDC，没有正式 Release 调用入口。两条凭据读回匹配后，由管理员配置仓库模板（保留不可变 subject），再配置两个 Environment 参数和 Azure 最小权限；真实 token 和发布未验证。未改动 GitHub/Azure 设置或发布。当前 MCP 未提供 Issue 评论写工具，本轮新增核对结果尚未同步 #1。

#### 2026-12-16：OIDC 读回通过，准备两个 Environment 参数及 Azure 角色

- 只读 `gh api` 确认仓库 `use_default=false`，保留 `use_immutable_subject=true`，claims 顺序为 `repo`、`context`、`event_name`、`job_workflow_ref`。`az ad app federated-credential list` 在同一个专用应用注册中读回两条精确匹配的 issuer、audience、subject。此结果只证明配置匹配，不证明真实 Actions token 已签发或可交换。
- `aca-test` 的 Environment Variable `ACA_RELEASE_GITHUB_ENVIRONMENT_ID` 已核对为 `30362233492`；`aca-test-bootstrap` 缺此 Variable，应填 `30940656199`。两处分别有 0 个 Secrets，应按 [README 首次发布配置](../../README.md#aca-existing-release) 配齐 12 个：各自复制精确联合凭据 subject，其余 11 项相同。`ACA_RELEASE_KEEPALIVE_ID` 填与 worker 同一资源组的预定 `ca-sandbox-keepalive` ARM ID，不手工创建 App。两处 `ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID` 填先行建立的独立 UAMI 的完整 ARM ID，不填 client 或 principal ID。
- 测试资源组只读清点确认新 App 和专用 keepalive UAMI 尚不存在；先由管理员创建 `id-sandbox-keepalive` 用户分配托管身份。发布身份是 `github-aca-test-bootstrap` 的企业应用服务主体，不是该 UAMI。在目标订阅和资源组范围内，查询未发现发布服务主体的已有可见角色分配。实际角色及继承范围仍须在发布前审查。

**Bootstrap 最小权限配置清单（管理员操作，尚未授权或实测）**

在测试资源组的 **Access control (IAM) → Add custom role** 从空白定义角色，`AssignableScopes` 指向 `rg-sandbox-sea`；该字段仅表示可分配范围，不是赋权。随后在下表的实际资源 **IAM → Add role assignment** 上向发布服务主体分配对应角色；不要把所有角色一次性分配在资源组。用 Azure provider 操作目录核对了表中的动作名称。

| 实际赋权作用域 | 自定义角色的 Actions（无通配符） |
| --- | --- |
| `ca-sandbox-api`、`ca-sandbox-worker`、`ca-sandbox-web` 各自；keepalive 创建后也在其自身资源上分配 | `Microsoft.App/containerApps/read`、`Microsoft.App/containerApps/write`、`Microsoft.App/containerApps/start/action`、`Microsoft.App/containerApps/stop/action`、`Microsoft.App/containerApps/revisions/read` |
| 仅 `ca-sandbox-web` | `Microsoft.Resources/tags/read`、`Microsoft.Resources/tags/write`，供发布检查点读回和 Merge |
| 仅 `job-sandbox-first-migration` | `Microsoft.App/jobs/read`、`Microsoft.App/jobs/start/action`、`Microsoft.App/jobs/executions/read`；不使用带 `listSecrets` 的 Jobs Operator/Contributor |
| 仅 `cae-sandbox-sea` | `Microsoft.App/managedEnvironments/read`、`Microsoft.App/managedEnvironments/join/action` |
| 仅 `id-sandbox-keepalive` | `Microsoft.ManagedIdentity/userAssignedIdentities/read`、`Microsoft.ManagedIdentity/userAssignedIdentities/assign/action`；不分配宽泛的内置 Managed Identity Operator |
| 仅 `acrsandbox286c0155` | `Microsoft.ContainerRegistry/registries/read`、`Microsoft.ContainerRegistry/registries/pull/read`、`Microsoft.ContainerRegistry/registries/push/write`；另给 **keepalive UAMI**（非发布主体）同 ACR 上的内置 `AcrPull` |
| `rg-sandbox-sea`，仅查询异步结果 | `Microsoft.App/locations/containerAppOperationStatuses/read`、`Microsoft.App/locations/containerAppOperationResults/read`、`Microsoft.App/locations/containerAppsJobOperationStatuses/read`、`Microsoft.App/locations/containerAppsJobOperationResults/read`；工作流实际收到的 ARM 轮询路径和授权仍须实测 |
| `rg-sandbox-sea`，首次外壳创建/停止完成前的临时角色，须由环境负责人确认范围 | `Microsoft.App/containerApps/read`、`Microsoft.App/containerApps/write`、`Microsoft.App/containerApps/stop/action`、`Microsoft.App/containerApps/revisions/read`；当外壳创建并停止后，在第二次审批前先补齐 keepalive 单资源角色、等传播并撤销这个资源组级临时角色。它覆盖组内全部 Container Apps，不能宣称只限将来的 App ID。 |

ACR 读回为 `LegacyRegistryPermissions`、管理员账号关闭；当前含 `sandbox-backend`、`sandbox-web` 和 `mysql-bootstrap`。上述 push 能力在 Registry 范围生效，不是仅两个仓库的 ABAC；仅在管理员认定该 Registry 为专用测试并接受实际影响面时分配。不为本次上线直接切换 ACR 模式，避免旧 App/迁移 Job 拉取权限失效。若要求强制仅两库可写，先单独审阅并验证 ACR ABAC 和现有拉取身份迁移。

**日志最小权限**：ACA 诊断设置只读确认流向 `log-sandbox-sea`；目前该工作区为 **Use resource or workspace permissions**。当前工作流用 resource-context 查询；按 [Microsoft Learn 的 resource-context 要求](https://learn.microsoft.com/en-us/azure/azure-monitor/logs/granular-rbac-log-analytics#im-accessing-my-logs-via-resource-context-can-my-condition-be-enforced)，须先由管理员评估既有日志使用者影响，再在工作区 **Properties → Access control mode** 改为 **Require workspace permissions**，否则不能宣称表/行条件生效。建自定义角色，`Actions` 仅 `Microsoft.OperationalInsights/workspaces/query/read`，`DataActions` 仅 `Microsoft.OperationalInsights/workspaces/tables/data/read`，只在该工作区分配给发布主体，同时填写下列条件（版本 `2.0`）：

```text
(
  !(ActionMatches{'Microsoft.OperationalInsights/workspaces/tables/data/read'})
  OR (
    @Resource[Microsoft.OperationalInsights/workspaces/tables:name] StringEquals 'ContainerAppConsoleLogs'
    AND @Resource[Microsoft.OperationalInsights/workspaces/tables/record:EnvironmentName<$key_case_sensitive$>] StringEquals 'ambitiousglacier-78f02840'
    AND @Resource[Microsoft.OperationalInsights/workspaces/tables/record:JobName<$key_case_sensitive$>] StringEquals 'job-sandbox-first-migration'
    AND @Resource[Microsoft.OperationalInsights/workspaces/tables/record:ContainerName<$key_case_sensitive$>] StringEquals 'migration'
  )
)
```

使用当前用户身份聚合近 7 天目标 Job 日志，确认 2 条记录的 `_ResourceId` 匹配目标 Environment 且 `EnvironmentName` 为上面的日志内部标识；用 Azure 资源名称 `cae-sandbox-sea` 作列值会匹配 0 条。未输出日志正文或 token。分配后须用发布身份验证目标历史记录可查询、非目标表和行不可读；KQL 自行过滤不能代替 RBAC。不给 Contributor、Owner、角色授权、`listSecrets`、MySQL 管理或 Sandbox 数据面权限；App 更新/Job start 仍是需要信任固定受信 workflow 的敏感权限。

本轮只读配置核验和本机记录，未创建托管身份、未配置 GitHub Secrets、未变更工作区或分配 Azure 角色；未启用 caller、启动迁移、停站或部署。Issue #1 阶段增量仍待具备合规评论写能力后同步。

#### 2026-12-16：按用户授权填写 GitHub Environment Secrets

- 用户于 11:41 +08:00 授权在 `aca-test`、`aca-test-bootstrap` 下创建所需 Secrets；不包括仓库级设置、Azure 授权、启用 caller 或部署。写入前读回：两个 Environment ID Variable 都已正确配置，OIDC 模板和两条联合凭据仍匹配；`aca-test` 无 Secret，`aca-test-bootstrap` 已有 `ACA_RELEASE_MIGRATION_JOB_ID`，保留其值，不覆盖。只读 Azure 清点确认独立 `id-sandbox-keepalive` 已存在，目标 App 尚未创建。
- 从授权 Azure 资源和 Entra 应用取配置标识，使用精确匹配的联合凭据主题，在对应 Environment 逐项创建缺失的 Secret，再读回键名和数量；不读取本机 `.env`、真实 Secrets、token 或数据库凭据。登录/迁移/权限仍须另行验证。
- 执行结果：首次 Entra 服务主体单项读取遇到连接中断，尚未写入；确认两个环境键名未变后，使用 Entra 服务主体列表核对与应用/目标 tenant 匹配。随后 `gh secret set --app actions --env <environment>` 通过标准输入写入，退出 0：`aca-test` 新增 12 项，`aca-test-bootstrap` 新增 11 项、保留先前的 `ACA_RELEASE_MIGRATION_JOB_ID`。以 `gh secret list --env <environment>` 按预期白名单读回，两处分别齐备 12/12。GitHub 不提供 Secret 值读回，未宣称核验已有值。未创建仓库级 Secret，未修改 Variable 或 Azure IAM，未触发部署；Issue #1 增量同步仍待评论写能力。

#### 2026-12-16：按用户授权配置 Azure 最小权限

- 用户于 11:55 +08:00 授权直接配置并核验 Azure 最小权限。只读预检显示当前操作者可在目标资源组建立角色定义和分配；发布主体与 keepalive UAMI 均无可见角色分配；主分支未启用 Release caller。仅实施可隔离的角色；先尝试在预定 keepalive App 的单资源 ID 分配，若 Azure 不支持，不自行扩大为资源组级 App 写权限。暂不授予覆盖整个 ACR 的推送权限，不切换 ACR 模式，不更改工作区访问模式；在工作区模式确认前，仅授予 ACA Environment `join/action`，不授予其 `read`。
- 使用 Azure ARM Role Definitions/Role Assignments REST API `2022-04-01` 创建后按相同资源作用域逐项读回。首次连接中断；另用 `az role assignment list` 对账，确认三 App 角色及 web tag 角色已持久化，复核后续建而未重复赋权。最终独立 Azure CLI 读回（退出 0）：8 个自定义角色定义均限定目标资源组可分配范围，未含通配符、`listSecrets`、角色写入或 Registry 推送；发布主体 10/10、keepalive UAMI 1/1 作用域与预计一致，无额外可见分配。
- 发布主体结果：三 App 的单资源操作角色、web tags、单个迁移 Job 启动/执行读回、ACA Environment join、keepalive UAMI read/assign、ACR 元数据只读、资源组内仅 ACA 异步状态读取、目标工作区条件化迁移日志。keepalive UAMI 仅获目标 ACR 的 `AcrPull`。Azure 已读回日志行/表条件（版本 `2.0`）；未改变访问模式或用真实发布身份验证条件执行。
- **尚未达到发布就绪**：预定 keepalive App 的单资源角色分配实际返回 HTTP 404 `ResourceNotFound`，不能预授；未自动扩大到资源组，需批准仅为首次创建/停下外壳的临时 App 权限。ACR 仍为 `LegacyRegistryPermissions`，发布主体的 Registry 级 `AcrPush` 需确认接受覆盖同 Registry 的 `mysql-bootstrap`。日志工作区仍为 `Use resource or workspace permissions`，切换为 `Require workspace permissions` 须确认既有读者影响，之后才验证发布身份目标访问和非目标阻断。三个运行中的 App 均读回 `Running/Succeeded`，未启动 Job、创建 App、启用 caller 或部署。Issue #1 增量同步仍待评论写能力。

#### 2026-12-16：用户批准并完成三项 Azure 权限调整

- 用户于 13:20 +08:00 明确批准：资源组临时 keepalive App 创建权限、整个测试 ACR 的发布推送范围、Log Analytics 工作区访问模式切换。变更前再次核对正式 caller 未启用；工作区继承权限含 33 项既有分配，未删除或变更其他主体的角色。
- 资源组临时角色现为 `JumpStar Sandbox Bootstrap Temporary App Creator`，仅 `Microsoft.App/containerApps/read`、`write`、`stop/action`、`revisions/read`；不含 `start/action`。初次准备时误将既有 App Operator（含 start）分配到组级，随后先建立并读回上述窄角色，再撤销该组级 App Operator，只在本任务本轮创建的身份/资源分配上调整。现有三 App 的单资源 App Operator 保留。
- Registry 自定义角色 `JumpStar Sandbox Bootstrap Registry Metadata` 更新为精确 `registries/read`、`pull/read`、`push/write`，范围是 `acrsandbox286c0155` 整个 Registry；保留 `LegacyRegistryPermissions` 和管理员账号关闭。该授权可影响 `mysql-bootstrap` 仓库，按用户明确批准执行；未切换 ACR ABAC。
- `log-sandbox-sea.features.enableLogAccessUsingOnlyResourcePermissions` 从 `true` 切换到 `false`（Require workspace permissions）。读回 `PerGB2018`、30 天保留、位置和 ingestion/query network access 均不变。发布主体工作区角色仍只含 `query/read` 与条件化 `tables/data/read`，条件限定 `ContainerAppConsoleLogs`、真实环境列值 `ambitiousglacier-78f02840`、迁移 Job 及 `migration` 容器；其余 32 项既有授权没有改动。模式变更对只依靠资源级日志读取的既有用户可能影响，尚未逐人实测访问。
- 最终 Azure CLI 读回确认发布主体的 11 项角色分配（10 项资源/工作区及异步读取范围，加 1 项限定资源组临时创建权限）与精确作用域一致；临时组级角色不含 start。keepalive UAMI 仅有目标 Registry 的 `AcrPull`。条件和角色定义读回通过。实际 Actions OIDC 令牌下的 RBAC、生效传播、迁移日志允许/拒绝查询仍未实测。
- 未创建 keepalive App、未启动 Job、未停站、未运行发布。三 App 仍为 `Running/Succeeded`；迁移 Job 列表只有此前的历史执行。临时组级权限须在 Actions 创建并停止 keepalive 外壳后、第二次审批前，先给已存在 App 配置单资源 App Operator 并撤销该组级临时角色；完成首次发布后按批准设计撤销 bootstrap 专属信任和不再需要的扩权。发布流程未启用，Issue #1 增量同步仍未完成。
- 已按获准 Issue #1 跟踪范围追加权限配置阶段评论并经 MCP 读回：[评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7760376141)。

#### 2026-12-16：`v0.1.0` 第一次审批后配置注入失败

- [运行 `49731310305` 的 attempt 1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49731310305)：不可变 Tag `v0.1.0` 指向 `8e0f38ecca04e9a268cacf4a8c40e45815214d70`，固定调用 `4c1fee292330ebb2766610264563e8d05c07e167`。候选通过，prepare 退出 1，complete 跳过。环境 ID Variable 非空，但准备步骤的 12 个 Secret 全部是空字符串；两环境各 12 个配置键早于发布存在，仓库及可用组织级无同前缀 Secret。只记录键名和是否为空，未读取或打印值。
- 根因：旧 caller 未传递 Secret；[GitHub 的可复用工作流契约](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#using-inputs-and-secrets-in-a-reusable-workflow)要求即使被调用 job 声明 `environment`，caller 也必须传入对应名称，否则解析为空。错误发生在脚本取 Azure OIDC token、写检查点、构建镜像前，与 Azure IAM 无关。Azure 只读对账：三 App 为 `Running/Succeeded`，无 keepalive App、无两类发布检查点、无本次迁移执行；Actions 无发布构件。
- 输入与实施清单（沿用[需求 r17](../requirements/req-aca-cloud-deployment.md)和[设计 r13](../design/design-aca-cloud-deployment.md)，AC-07a/08a/09/11a/13）：先在首次受信工作流声明必需 Secret 名单，再让首次 caller 模板按名传空字符串，只允许经批准的 Environment 提供值；保留 OIDC、两次审批、配置空值校验及原有检查点。用聚焦测试检查声明、caller 白名单与步骤所需键准确对应，再更新操作说明。普通发布当前不活动，切换前还需核验同一传递契约；本轮不改数据库、应用或日常发布逻辑。
- `v0.1.0` 的调用入口及受信 SHA 已固定，重跑仍使用旧入口。保留失败记录和 Tag，不覆盖 Release、不改检查点。只读确认 `v0.1.1` 未占用；改用该候选及维护窗口需人类确认，实际切换新的受信 SHA、两条精确 OIDC 凭据及其配置、启用 caller 和正式发布仍分别授权。未修改 GitHub 或 Azure 发布配置。
- 本地补丁已完成：[受信工作流](../../.github/workflows/aca-bootstrap-trusted.yml)声明 12 个必需名称，[首次模板](../../.github/workflows/aca-release-bootstrap.yml.example)逐名传空字符串，无 `secrets: inherit` 或仓库/组织 Secrets 值引用；现行 caller 和允许版本未动。[README](../../README.md#aca-existing-release)补充注入契约和不可变版本失败后的处置。新增一项[工作流契约回归](../../tests/test_aca_release.py)，核对 caller、被调用声明和实际三步骤使用的名单。
- 开发验证：当前 Windows worktree，基线 `a76d911` 加本地变更，`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py`，退出 0，**131 通过**（6.80 秒；39 条 Alembic `path_separator` 弃用警告）；`git diff --check` 通过。未验证 GitHub 托管 runner 实际注入、真实 OIDC 交换、独立 Test 或部署结果。状态：本地修复待审，发布仍阻塞，未切换受信 SHA。
- 已同步并读回 [#1 阻塞诊断评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7761357937)。
