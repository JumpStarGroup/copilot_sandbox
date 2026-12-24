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

#### 2026-12-16：`v0.1.1` 真实 runner 推翻空字符串注入假设

- [运行 `49741497657` attempt 4](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49741497657/job/153250550266)：候选 `6e581bc8b32da597a0c1efdb30aefb3506405f6a` 固定调用 `e3f7b137512932c29a3129d7d1dd73e70155d506`。候选检查通过；第一次审批后的 prepare 退出 1，complete 跳过。两个 Environment 各有 12 个配置键，runner 中环境 ID Variable 非空、12 个 Secret 全部为空。实际 caller 传的是字面 `''`；前轮静态测试没有验证 GitHub 托管 runner 的解析行为。
- 第一个报错键为 `ACA_RELEASE_AZURE_CLIENT_ID`，发生在 Azure 登录及写检查点前；无镜像清单 artifact，本次未构建镜像、创建外壳、停机或迁移。未读取或打印 Secret 值。
- 保留原 Release 和失败记录，暂停重跑。先获准在隔离 Environment 以合成 Secret 实测 GitHub 文档的逐名引用、缺项和无仓库/组织级回退；不授予 OIDC、不接触 Azure，不扩大 Secret 继承。验证通过并审阅后再处理正式候选，不把本地测试当作注入已修复。本轮未改工作流或远程配置。

#### 2026-12-16：授权的 GitHub runner 合成验证和修复清单

- 用户于 16:03 +08:00 授权创建、推送并执行临时验证资源。临时分支只含本轮合成工作流，不访问真实 Environment、Azure 或业务 Secret。
- [首次合成运行](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49749808295)：字面空值重现失败；非空字面值不会被 Environment 值覆盖；逐名引用成功取得各 Environment 的不同合成值，但 Environment 缺项时实际回退到同名仓库 Secret。两个字面值期望覆盖场景实际失败，保留失败记录。
- [有仓库同名值的守卫运行](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49750037123)：候选无 Environment job 可看到传入的合成仓库值，守卫有意失败、后续环境 job 跳过；其余七种探针均通过。移除本轮合成仓库 Secret 后，[仅环境 Secret 运行](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49750444833)的 **16/16 jobs 成功**，涵盖两个不同 Environment 值、缺项为空、字面值行为及候选无环境检查。
- 修复清单：①受信候选 job 在无 Environment 范围逐项检查 caller 传入值，任何非空仓库/组织同名值拒绝，禁止回退；②首次 caller 模板逐名使用 `secrets.<同名键>`，不继承全部 Secrets；③受保护 job 沿用已有严格缺项、格式和身份审批检查；④补充无环境及每键非空阻断测试、静态映射测试，运行现有发布回归；⑤固定新的未占用候选版本须人类确认后才部署。模板、脚本及受信 SHA 的实际上线仍需受保护 PR 和 Azure 信任切换，不修改当前已发布 run。
- 修复已保存在当前工作树：受信工作流在候选 job 注入同名值供 `assert_no_caller_release_secrets` 检查，首次 caller 模板逐名引用，同名非空立即阻断且不记录值；Environment 缺项仍由原解析器阻断。本地预设首次版本 `v0.1.2`（只读确认当时尚未占用），仍需人类确认候选及维护窗口，未创建 Release；当前正式 caller 未改，原 run 不能采用修复。
- 在 GitHub 托管 runner 使用与本机一致的脚本（SHA-256 `8214767e7807f0a45823e1b2ae142f2e92652202c30ca91f4efcd6fa3d8026a4`）：[全量配置运行](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49751836412) **6/6 jobs 通过**，分别在两个隔离环境以 12 个合成值通过实际配置解析器，并证明无 Secret 环境明确拒绝；[单键与实际守卫运行](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49751836234) **16/16 jobs 通过**。[仓库同名值的负向运行](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49751147648)按预期由真实 Python 守卫阻断四个候选 job，环境 job 均跳过。使用的是合成值和合成 Environment，不代表实际 Environment Secret 值或真实 OIDC 已核验。
- 开发验证：当前 Windows worktree，基线 `dccbdee4ffa20d482e74ea9f6c8a3fddb25720a3` 加未提交修改；`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py` 退出 0，**146 通过、5 跳过**（缺少五个独立 MySQL 测试库）、57 条既有 Alembic 弃用警告；日志、七次 runner 的脱敏作业结论及精确文件 SHA-256 见[本轮证据](../evidence/aca-cloud-deployment/dev-secret-probe-20261216/)。
- 本轮隔离运行已结束；核对资源标识后删除本轮三个临时 Environment、合成仓库 Secret、临时 GitHub 分支和本地工作树/分支，不修改正式 Environment、Azure 身份/权限或应用。尚未提交/推送正式补丁、独立 Test、更新 OIDC 或部署；正式发布仍阻塞。
- 已同步并读回 [#1 返修和 runner 验证评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7763934782)。

#### 2026-12-16：按授权提交首阶段修复 PR

- 用户于 16:33 +08:00 授权提交、推送正式修复并创建第一个 PR；合入前不切换受信 SHA、发布入口或 OIDC，不发布 `v0.1.2`。任务分支 `agents/aca-actions-existing-env` 快进到内容完全一致的 `main` 基线 `6e581bc8b32da597a0c1efdb30aefb3506405f6a` 后提交 `022be0dbcea2187ad67f504cfb0b79fc6418dc30`，已推送并确认远端提交。
- [PR #18](https://github.com/JumpStarGroup/copilot_sandbox/pull/18) 从任务分支到 `main`，仅包含受信工作流、首次 caller 模板、首次脚本、发布测试和 README；正式入口未改，本机 Dev 记录与证据未提交。代码、配置和测试与前轮验证内容的 SHA-256 一致，只有 README 说明措辞更新；`git diff --check` 通过。
- GitHub 确认 PR 已开放、等待审阅，[PR CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49754716158) 读回时 Web build 已通过、Backend checks 仍运行中。前轮本地与合成 runner 是开发证据，不代表正式环境身份、独立验收或发布成功。合入后读取 `main` 实际合入提交作为新受信 SHA，再办理下一阶段切换。
- 已同步并读回 [#1 的首阶段 PR 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7764270669)。

#### 2026-12-16：正式入口切换本地核对与提交

- [PR #18](https://github.com/JumpStarGroup/copilot_sandbox/pull/18) 已审阅并合入实际受信提交 `fdb77373df744159615f0395c7a353d0ade67387`；该提交的 [main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49755495759) 两项必需作业 `Backend checks`、`Web build` 均通过。`v0.1.2` 尚无 Tag；没有并行正式发布。
- 用户于 16:55 +08:00 要求检查其本地入口改动，无问题后提交。[正式入口](../../.github/workflows/aca-release.yml)逐行等于上述 `main` 受审模板替换成实际受信 SHA 的结果：保留唯一 `release: published` 入口、原权限和 12 项逐名映射。Entra 只读核对两环境的 issuer、audience、完整 subject 与新 SHA 全部精确对应，旧 bootstrap 凭据未出现；GitHub 两 Environment 各有 12 个键、Environment ID 正确、只允许 `Tag: v*`、防自批且禁止管理员绕过，两个 `ACA_RELEASE_OIDC_SUBJECT` 的更新晚于 PR 合入。只核验 GitHub Secret 元数据，不读取值，不代表真实 OIDC 交换已验证。
- Windows worktree 聚焦 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py` 退出 0，**134 通过**，39 条既有 Alembic 弃用警告；`git diff --check` 通过。任务分支快进到与本机修改前内容一致的 `main`，本地提交 `21055920477f9b862aa7e443e31b7df20fb17257` 仅含正式入口；未推送、未创建第二个 PR，未改 GitHub/Azure 配置，未发布或审批。下一步为第二阶段 PR，合入后的候选仍需独立核对 main push CI 和维护窗口。

#### 2026-12-16：正式入口切换 PR 已提交审阅

- 用户于 16:58 +08:00 授权推送并创建 PR。已推送任务分支提交 `21055920477f9b862aa7e443e31b7df20fb17257` 并读回远端，创建 [PR #19](https://github.com/JumpStarGroup/copilot_sandbox/pull/19)（到 `main`）。PR 仅包含正式入口，指向已合入的受信 SHA `fdb77373df744159615f0395c7a353d0ade67387`；本机开发记录未入 PR。
- PR 开放、待审阅，[PR CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49758812101) 读回时 `Backend checks`、`Web build` 均运行中。未合并、未改 OIDC 或环境配置、未创建 Release 或批准部署。待合入并核对实际候选的 main push CI 和维护窗口后，再由获准发布人触发 `v0.1.2`。
- 已同步并读回 [#1 的第二阶段 PR 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7764840312)。

#### 2026-12-17：`v0.1.2` 候选发布前只读核对

- [PR #19](https://github.com/JumpStarGroup/copilot_sandbox/pull/19) 于 09:28 +08:00 合入，候选 `d271da5366fb389f71696a2d3359c3a87b13e278` 为当前受保护 `main`；同一候选的 [main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49950962075) 的 `Backend checks`、`Web build` 均通过。正式入口与受审模板一致，仍固定受信 SHA `fdb77373df744159615f0395c7a353d0ade67387`；该脚本仅接受 `v0.1.2` 的 `0004_pat_credential -> 0009_keepalive_rules` 维护发布。无 `v0.1.2` Tag/Release，无并行发布；不可变 Release 和 `v*` Tag 创建、更新、删除保护已启用。
- 只读复核两个环境各 12 项配置键及 ID、两名具名 reviewer、防自批、禁止管理员绕过和唯一 `Tag: v*` 规则；无仓库或组织级发布同名 Secret。两条 Entra 联合凭据与实际受信 SHA、环境及 issuer/audience 精确匹配；未读取 Secret 值或实测 OIDC 交换。Azure 旧三 App `Running/Succeeded`，未见 keepalive App 或发布检查点；迁移 Job 为 Manual、1/1、retry 0、600 秒，使用 `migration` 和已配置的 `migration-database-url`，仅查到此前执行。
- 给出的 Release 正文示例已由 `release_gate.cutover` 实际解析通过；示例时段不是环境批准。下一动作是获准发布人确认候选、维护窗口及独立审批人后手动发布，先审批 `aca-test`，外壳停止并完成 Secret/临时权限收窄后才审批 `aca-test-bootstrap`。未创建/编辑 Release、Tag、审批或执行迁移；CI 和本轮只读检查不替代独立验收及真实发布验证。

#### 2026-12-17：`v0.1.2` 首次审批后 prepare 失败的只读对账

- [运行 49952752129 attempt 1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49952752129)候选检查成功，`aca-test` 已由独立 reviewer 以 `approve 49952752129/1` 批准；prepare 脚本退出 1，complete 跳过，artifact 数为 0。该运行固定的受信 SHA 为 `fdb77373df744159615f0395c7a353d0ade67387`；本机三份受信 Python 脚本与其一致。逐项 Secret 在 runner 日志中显示遮盖，而非此前的空值；遮盖不能证明值正确。
- 用本地 GitHub 凭据及实际审批元数据只读重放同版 `approval`，结果通过；这不等于验证了 runner 的权限或全部运行路径。实际维护说明解析通过。通用异常处理隐藏了原始异常类型及发生步骤，因此无法从现有日志确定根因、是否完成 OIDC 登录或发布身份实际读取了哪些资源；不将任何猜测作为修复结论。
- 只读检查：三旧 App 均为 `Running/Succeeded`，未见 keepalive App、`bootstrap-checkpoint` 或 `release-checkpoint`；迁移 Job 最近执行仍为 12 月 14 日。目标 ACR 最近构建及 backend/web 近期镜像标签未见该运行；目标资源组在运行附近的活动日志查询未见写入事件。所查范围内未发现发布写入，不等同于证明所有外部状态。GitHub 部署状态为 failure；未触发新运行、停站、迁移或修改 Azure/GitHub 配置。
- 需先设计并获准可复现的安全诊断，仅记录阶段和异常类别等脱敏证据，不能输出 Secret、令牌或业务配置；严格保持审批和云端写入门禁。当前固定受信 SHA 和不可变 Release 不能接收本地修改；不得盲目重跑、重建镜像或擅自创建新版本。维护窗口结束时间为 `2026-12-17T06:00:00Z`，后续需重新确认实际时间和授权。
- 已读取 #1；本次可发现的 GitHub MCP 工具未提供评论写入，阶段同步尚未完成，不宣称远程已同步。

#### 2026-12-17：隔离只读诊断定位到 ARM 空值处理

- 用户于 10:00 +08:00 授权实施隔离只读诊断。沿用当前任务分支、需求 r17 与已批准设计 r13；本轮不改产品脚本、工作流、云端配置或权限，不提交、不推送、不审批、不重跑。诊断命令为 Windows worktree 中的 `.venv\Scripts\python.exe -` 隔离进程、`az rest --method get` 与 `gh api` 只读查询；步骤、退出码和安全投影见[本轮诊断证据](../evidence/aca-cloud-deployment/dev-readonly-prepare-20261217/diagnostic-results.txt)。
- **根因**：`2025-01-01` ARM API 对既有 web App 实际返回 `properties.configuration.secrets: null`，不是缺键或空数组。`Azure.checked` 用 `get("secrets", [])` 后直接遍历；Python 仅在缺键时使用默认值，显式 `null` 成为 `None` 并抛出 `TypeError`。受信脚本通过 `prepare → keepalive_identity → legacy_app("web") → checked` 在预留检查点之前触发该缺陷；顶层将其显示为“证据缺失或格式错误”。同版代码使用实际 ARM GET 原样复现到 [aca_release.py:307](../../scripts/azure/aca_release.py#L307)，独立旧应用基线检查也复现同一异常。
- Entra 专用 bootstrap 服务主体在失败步骤 `01:45:18Z–01:45:30Z` 内有两条成功登录（`01:45:22Z`、`01:45:23Z`，结果码 `0`），支持失败发生在登录之后。首次两次 Graph CLI 查询未获得证据，改用单一 URL 参数的 Python 子进程执行后成功。未访问 runner token、GitHub Secret 值、业务 Secret 或数据库。
- **隔离反证**：本轮诊断只允许明确名单内的 ARM GET，用本机既有 Azure 会话获取响应，不运行发布身份认证，不执行写入路径。在内存中仅修正共享校验对 `null` 的处理后，从检查点查询到 ACR 校验的全部实际只读预检通过，在第一次写操作前结束；独立六例验证缺键、显式 `null`、合法元数据和三类非法形状/明文值。本轮第一次修正探针因 Python 子类仍绑定旧父类而失败；调整加载次序并确认新方法实际被调用后重测通过。
- 同一缺陷还可能出现在 [keepalive 外壳校验](../../scripts/azure/aca_bootstrap.py#L208)；已用合成 `null` 复现，并证明内存归一化只允许无 Secret 外壳通过首次检查，第二次仍严格要求 `app-database-url`。外壳尚未在 ACA 创建，不将合成形状当作实测外壳响应。正式修复须共用严格的元数据解析、补回归并区分脱敏的失败阶段；迁移 Job 的必需 Secret 不得放宽。当前结论不替代发布身份 RBAC、真实外壳、构建、数据库或完整发布验证。
- 原运行仍为 attempt 1、failure；保留不可变 Release，不重跑、不建新 Release。后续本地正式修复与远程审阅、受信 SHA/精确信任切换、维护窗口和发布分别确认。GitHub MCP 仍未提供 `add_issue_comment`，本阶段摘要未同步 #1。

#### 2026-12-17：`v0.1.3` 正式修复实施

- 10:08 +08:00 用户授权本地修复、回归、提交、推送与发布。工作树快进至 `d271da5366fb389f71696a2d3359c3a87b13e278`，保留已有未提交 Dev 记录。沿用已确认需求 r17 与已批准设计 r13；这是 ARM 兼容修复，不改变发布契约。
- 顺序：①统一 ARM `secrets` 元数据解析，保留迁移 Job 和第二次审批后的必需项检查（AC-08a、AC-09）；②覆盖真实 web 空值及外壳阶段，运行发布/迁移回归；③提交并推送修复，受信 SHA 合入后才切换入口及精确信任；④新候选 main CI、窗口及两次独立审批仍为前置条件。
- 已实现：共享的 `secret_metadata` 将 ARM 的显式 `null` 视为无 Secret，拒绝非法元数据及响应中的明文值；旧 web 与空 keepalive 外壳兼容，迁移 Job、第二次审批后的 keepalive 和两次独立审批均继续按原规则校验。首次脚本新增只含静态阶段和异常类别的诊断；只允许下一候选 `v0.1.3`，正式 caller 未改。
- 最终验证：Windows worktree，`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py` 退出 0，**150 通过、5 跳过**（无获准专用 MySQL 测试库），`git diff --check` 通过。用实际修复代码经现有 CLI 会话运行首次写入前的全部 Azure 预检，16 次白名单 ARM GET、退出 0，无写入；首次探针因本地白名单以大小写敏感方式比较 ARM ID 被阻断，改为按 ARM ID 大小写不敏感后复验通过。不是真实发布身份的独立环境验证。
- 已按授权提交并推送 `fcd78e4c8c424285cf117ee646805065cb96e814` 到 `agents/aca-actions-existing-env` 并读回远端，提交只含脚本、发布测试与 README。未创建或合并 PR、未切换 OIDC/Secrets、未发布 `v0.1.3` 或重跑 `v0.1.2`；PR 与 OIDC/Environment 配置仍需明确授权，维护窗口待人类确认。未同步 #1；发布和独立验证均未完成。

#### 2026-12-17：`v0.1.3` 首个 PR 与发布准备

- 10:15 +08:00 用户授权创建两阶段 PR、更新两条精确 OIDC 联合凭据和两个 Environment 对应配置。已创建并读回 [PR #21](https://github.com/JumpStarGroup/copilot_sandbox/pull/21)：等待独立审阅，`Backend checks`、`Web build` 均在运行；未合入。只读确认受保护 `main` 仍为 `d271da5366fb389f71696a2d3359c3a87b13e278`，`v0.1.3` Tag 未占用。
- 只读确认两个 Environment 均启用具名独立审批、防自批、禁止管理员绕过和唯一 `Tag: v*`；各有 12 项 Secret 配置，存在 `ACA_RELEASE_OIDC_SUBJECT`。同一 bootstrap 专用 Entra 应用中，每个环境精确匹配现用受信 SHA 的联合凭据各一条。第一 PR 合入后才以实际 `main` 合入 SHA 更新这两条凭据及对应的两个 `ACA_RELEASE_OIDC_SUBJECT`，核对无旧信任后创建仅切正式入口的第二 PR。未读取 Secret 值，未执行配置写入或发布。
- 建议维护窗口北京时间 2026-12-17 11:00–16:00（`Window: 2026-12-17T03:00:00Z to 2026-12-17T08:00:00Z`），待人类确认覆盖构建、两次审批、外壳安全录入 Secret 与迁移验证。若候选 CI 或人员不能及时就绪，重新确定窗口，不发布临近截止的不可变 Release。独立审阅、环境审批和 Azure 管理员配合不是本轮 Agent 授权的替代项。#1 阶段评论仍未同步。

#### 2026-12-17：`v0.1.3` 受信配置切换和入口 PR

- [PR #21](https://github.com/JumpStarGroup/copilot_sandbox/pull/21) 经独立审阅合入；PR 的两项检查成功。实际受保护 `main` 完整 SHA 为 `b2cb0e73c30c0362acd56450114e497209f2c62f`，任务分支在内容一致时快进。切换前确认无在途首次发布，`v0.1.3` Tag 未占用。
- 已按授权原位更新两条 Entra 联合凭据，读回两个 Environment 的 issuer、audience、固定路径和新 SHA 精确匹配，旧绑定不再存在；两处 GitHub Environment 仅更新 `ACA_RELEASE_OIDC_SUBJECT`，核对更新后的元数据时间，不读取 Secret 值。未改变审批规则、Tag 规则、Azure RBAC、其他变量或 Secrets；未执行 runner 的 OIDC 登录验证。
- [正式入口](../../.github/workflows/aca-release.yml)仅更新受信 SHA，其余与首次模板一致，逐名映射 12 项 Secret。`git diff --check`、模板比对与 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py` 通过（**138 passed**）。提交并推送 `41796c0a88ef4d47ef9e70e724fd73788c82c80e`，创建并读回 [PR #22](https://github.com/JumpStarGroup/copilot_sandbox/pull/22)，待独立审阅。未创建 Tag、Release、审批或执行部署。
- 下一关：#22 独立合入，核验该候选的 `main` push 两项 CI，不以 #21 或 #22 的 PR CI 代替；北京时间 11:00–16:00 仍是建议窗口，待人类确认后才发布。两次独立环境审批及外壳凭据安全录入照旧。#1 阶段评论未同步。

#### 2026-12-17：确认维护窗口，入口 PR 尚待合入

- 用户于 10:40:18 +08:00 确认当前至北京时间 12:00 为更新窗口（UTC 截止 `2026-12-17T04:00:00Z`），并报告入口步骤已完成。两次实际 GitHub 核验：[PR #22](https://github.com/JumpStarGroup/copilot_sandbox/pull/22) 已 `APPROVED`、PR 两项检查成功且 `CLEAN`，但仍为 `OPEN`、无合入提交；`main` 仍为 #21 的受信 SHA，不是 `v0.1.3` 的正式入口候选。未自行合并或创建 Release。
- Azure 只读复核：旧三 App 仍 `Running/Succeeded`，无 keepalive 或两类检查点；迁移 Job 最近执行仍为 12 月 14 日。不可变 Release 已启用，`v0.1.3` Tag 未占用。先由获准人员合入 #22，核验新候选 main push CI 两项成功及窗口余量，再发布并走两次独立审批。

#### 2026-12-17：`v0.1.3` 正式 Release 已发布，等待第一次审批

- [PR #22](https://github.com/JumpStarGroup/copilot_sandbox/pull/22) 已独立审批并实际合入受保护 `main`，实际候选 `d25acbad8e5725cf33b1c6820a4c4d691e19abb3` 的 [main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49961291214) 中 `Backend checks`、`Web build` 均成功。候选与受信 SHA 的差异仅正式 caller 的一行固定引用，两个 Environment 审批保护仍存在。
- 经先前发布授权及本轮确认的窗口，已于 10:43:45 +08:00 发布[不可变正式 Release `v0.1.3`](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.3)，读回 Tag 直指上述候选。发布说明经实际解析器验证，窗口为 `2026-12-17T02:40:18Z to 2026-12-17T04:00:00Z`；首次说明验证命令因本机标准输入编码失败，未执行发布，显式使用 UTF-8 后成功。
- [运行 49961704500](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49961704500) attempt 1 固定使用 `b2cb0e73c30c0362acd56450114e497209f2c62f`，已读回待审批 Environment 为 `aca-test`，评论 `approve 49961704500/1`。未执行审批；当前不是部署成功。第一次批准后需等待外壳就绪、安全录入 `app-database-url` 并完成约定权限核查，才可进行第二审批；窗口截止北京时间 12:00。#1 阶段评论未同步。

#### 2026-12-17：首次 prepare 成功，第二次审批前对账

- 10:49 +08:00 核对运行 `49961704500/1`：独立 `aca-test` 审批已记录 `approve 49961704500/1`，候选与 prepare 成功，`aca-bootstrap-images-1` artifact 未过期，`aca-test-bootstrap` 待审批。Azure 旧三 App 仍在运行；web 检查点为 `images`。keepalive 属于本 run，`Stopped/Succeeded`，无 ingress，唯一 revision 零副本；迁移 Job 尚无新执行。
- 两个尚未满足的前置条件：管理员须在 keepalive 外壳安全添加 `app-database-url`（只查元数据，未读取任何值）；bootstrap 发布服务主体在 keepalive 上没有单资源 `JumpStar Sandbox Bootstrap App Operator`，目前继承资源组的临时 App Creator 和 ACA Async Reader。应先仅补 keepalive 单资源角色、核验传播，再撤销临时 App Creator，保留 Async Reader。未执行 RBAC 写入、Secret 录入或第二次审批。
- 11:13 +08:00，用户报告 Portal 配置完成。只读复核：发布主体仅在 `ca-sandbox-keepalive` 上具有直接 App Operator；资源组级 Temporary App Creator 已撤销，ACA Async Reader 保留。外壳仍 `Stopped/Succeeded`、零副本、无 ingress，存在必需 Secret 名称（值未读取）；旧三 App 正常，web 检查点仍为 `images`，迁移 Job 无新执行。[运行 49961704500](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49961704500) attempt 1 只等待 `aca-test-bootstrap`。可由独立审批人确认维护条件及无并行写入后审批；尚未停站、迁移或验证新版本。

#### 2026-12-17：第二次审批后的 `http_403` 与停站对账

- [complete job](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49961704500/job/154000366024) 在 `03:18:03Z` 退出 1。两个 Environment 皆存在独立审批记录，运行已完成且没有重跑。Azure web 检查点归属本 run 且为 `inspect`，无日常水位；四 App 均 `Stopped/Succeeded`、所有 revision 零副本。临时下载同一运行的受信清单，在隔离目录比较后销毁：旧三 App 的镜像 digest 均等于原清单基线，keepalive digest 等于候选 backend。
- 确认只有一项本轮迁移 Job 执行，镜像与清单一致，固定命令 `python -m backend.cloud_release`、动作 `preflight`、关联 ID 和候选 SHA 均匹配，`03:17:28Z` 启动、`03:17:55Z` 结束、`Succeeded`。该动作只检查现有 `0004_pat_credential`、完整结构和所查空闲快照，不执行 Azure MySQL DDL 或创建门闩；未见 `bootstrap`、`upgrade` 或应用镜像更新。活动日志读回三 App stop、检查点写入和该唯一 Job 启动。成功快照不代表所有外部操作均已对账。
- 失败边界是 `inspect` 阶段的预检完成与受信回执读回；按失败时间和代码顺序优先排查发布身份的 Log Analytics 资源上下文查询，通用 `http_403` 无法证明具体请求或 RBAC 条件。日志工作区角色及条件仍存在，工作区要求工作区权限。现有操作者身份对目标工作区和资源上下文的精确回执查询均成功返回零行，未得到回执；不以操作者权限代替发布身份。Azure CLI 扩展未安装，改用现有 `az rest` 对 Log Analytics 发只读查询；未安装扩展、未写入日志设置或 IAM。
- `inspect` 状态不可盲重跑。优先请求环境负责人确认无并行发布、Job 或外部未决写入，并明确授权恢复旧三 App；恢复只启动原有 API → worker → web，keepalive 保持停止，保留检查点和失败证据，不启动迁移、不改 Secret 或权限。实际恢复和健康验证未执行。

#### 2026-12-17：保持停机，定位 `403` 至 Log Analytics 查询

- 用户于 11:27 +08:00 明确接受本维护窗口内继续停机，只读排查。[对账证据](../evidence/aca-cloud-deployment/dev-readonly-complete-20261217/diagnostic-results.txt)对应实际受信 SHA `b2cb0e73c30c0362acd56450114e497209f2c62f`。本轮以 Windows 上现有 CLI 会话执行 `az rest` ARM/Graph GET 和只读 Log Analytics POST，不使用发布身份 token，不写资源。
- **403 位置已定位**：仅有的预检 Job 在 `03:17:55Z` 成功结束；Entra 审计显示发布身份于 `03:18:02Z` 成功获取 Log Analytics API 凭据，紧接着 `03:18:03Z` runner 返回 `http_403`。受信脚本 `Azure.migration` 仅在读取 Job 的 `Succeeded` 后才调用 `job_result` 获取此凭据并 POST 资源上下文日志查询。届时没有迁移 DDL、没有封门；不是 OIDC 登录失败或 MySQL 预检失败。
- **实际回执已读回**：用当前操作者在工作区和 ACA 环境上下文均查得唯一预期回执 `legacy_snapshot_unfenced`，关联 `49961704500-1-preflight`，从 `0004_pat_credential` 到 `0009_keepalive_rules`。原样重放受信 KQL 成功；目标资源和 ABAC 的环境、Job、容器字段逐一相符。日志在 `03:22:31Z` 才入库，晚于 runner 的 `403`；缺行应触发等候，不会生成 `403`，因此摄取延迟不能解释此次拒绝。成功预检不代表未来写入或外部操作终态。
- **确切缺失权限尚未证明**：发布主体有工作区 `query/read` 与行/表受限 `tables/data/read`，但 ACA 环境直接角色只含 `managedEnvironments/join/action`，无资源上下文日志读取授权；同时 Log Analytics API 提供应用 `Data.Read` 角色，当前主体没有该应用角色。不能仅凭缺项断言任一为根因或应立即赋权。工作区未配置 `LAQueryLogs` 审计，受信脚本只保留 `http_403`；现有操作者成功不能代替发布身份验权。
- 推荐在另获授权的隔离只读探针做单变量对照：以等效受限身份分别请求现有资源端点、同一工作区端点，记录 HTTP 状态和安全错误码，并验证无关表和无关行不可读；仅按实测确认修复，不擅自添加宽泛 Reader、修改 ABAC、创建长期凭据或修改现有信任。即使日志访问修复，当前 `inspect` 也不接受重跑；先交环境负责人及独立验证确认恢复/续跑方案和实际维护窗口，保留失败检查点和证据。
- 03:29:44Z 最后读回四 App 仍停、`inspect` 未变、原运行仍是失败的 attempt 1。未恢复、未重跑、未改权限或数据库。MCP 未发现 `add_issue_comment`，本阶段本机结论未同步 #1。

#### 2026-12-17：隔离权限探针准备

- 用户于 11:36 +08:00 授权只读权限探针并询问能否跳过回执。预检回执是停站后证实源/目标版本、旧库结构及所查工作空闲的发布门禁，不应为绕过 `403` 忽略；实际预检通过不等于任意未来时刻依然空闲。
- 11:37 +08:00 复核运行仍为失败的 attempt 1，四 App 均停、`inspect` 和日常检查点未变。当前操作员为用户身份，不是发布服务主体；原 runner 已结束，不能用其短期 OIDC 身份复测。当前用户名下成功查询不能代替受限身份验权。
- 只读核对可对照的发布身份授权：目标 Log Analytics 工作区有一条直接条件化迁移日志角色，ACA Environment 有一条直接 join 角色；探针拟使用独立临时 Entra 应用/服务主体、单独 GitHub 分支和 Environment、精确 OIDC 联合凭据，并只复制该两条受限授权，分别查询同一只读回执的资源及工作区端点并检查越权拒绝。拟用标识 `aca-log-probe-49961704500` 的同名应用、分支和 Environment 均未发现；不代表有权操作任何其他资源。
- 本次授权覆盖只读探针；鉴于实施需新建远程身份、OIDC、临时角色分配及 GitHub 工作流/Environment，且此前承诺临时云端配置先逐项确认，具体创建及清理权限待用户确认。当前没有创建资源、赋权、触发工作流、改变任何现有信任或读取业务凭据。探针结果仍不等于原发布身份实测；`inspect` 状态不可重跑，恢复/续跑需单独方案和授权。

#### 2026-12-17：隔离探针完成并清理

- 用户随后授权创建及清理上述临时资源。独立无密码身份仅复制工作区条件化日志角色及 ACA Environment join 角色；临时 GitHub Environment 限定专用分支，OIDC 限定固定工作流 SHA。探针 [Actions 运行 49970386994](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/49970386994) 完成，仅为只读诊断，不代表发布成功。
- 同一受限身份查询预检回执：ACA 环境端点返回 `403 InsufficientAccessError / AuthorizationFailedError`；工作区端点返回 `200` 且唯一预期回执匹配。测试的其他日志行和另一日志表均返回零行；操作者正对照分别为 191 行和 38424 行。验证范围仅限本次谓词与表，不推断所有数据均不可读。
- 证据详见 [隔离探针结果](../evidence/aca-cloud-deployment/dev-readonly-complete-20261217/isolated-log-probe-results.txt)。结果证实该受限身份的端点授权差异，但未证明具体缺少哪个权限，也不是原发布身份完整有效权限的实测。建议评估在保留现有 ABAC 和回执校验前提下改为工作区上下文查询；不得跳过预检或直接重跑现有 `inspect`。
- 临时两条角色、OIDC、应用及服务主体、GitHub Environment 和 secrets、远程分支及本机专用工作树和分支均已删除并核验。过程中的更新输出解析和首次清理核验失败已在证据中如实记录并通过后续读回核实。未启动应用、修改检查点、访问数据库或重跑发布；最后一次停机状态仍以 11:37 的核对为准。恢复/续跑须先完成安全设计、审批及环境状态复核；MCP 未发现 `add_issue_comment`，本阶段尚未同步 #1。

#### 2026-12-17：日志回执修复与 `inspect` 恢复输入核对

- 用户于 11:59 +08:00 授权制定并实施修复与恢复方案，随后确认当天整个下午可更新。此为维护时间可用性，不是某候选的 Release 说明、两次 Environment 审批或外部写入者终态的证明。沿用 `agents/aca-actions-existing-env`（基线 `41796c0`）与 #1；MCP 已读取 Issue 与近期阶段评论，未提供评论写入工具。
- [需求 r17](../requirements/req-aca-cloud-deployment.md) AC-03a/08a/09/10a/11a/13 与[获批设计 r13](../design/design-aca-cloud-deployment.md)要求受限日志回执、固定清单、独立审批和失败关闭。日志改用已获准的同一工作区及同一行级角色，不增加权限，不改变回执及迁移门禁。r13 没有允许另一 run 接管 `inspect`；不可把本次一般授权或下午窗口视为已批准具体接管协议。

| 顺序 | 文件/任务 | 前置 | 预期及验证 |
| --- | --- | --- | --- |
| 1 | 发布脚本、两套受信工作流及 caller 模板 | 已完成隔离探针 | 显式配置工作区，精确查询环境/Job/容器/执行，拒绝无权限、错误回执或上级 Secret 回退；保留当前固定入口（AC-09/10a）。 |
| 2 | 发布测试、README 与运行证据 | 1 | 核验缺项、错误端点权限、空回执等待、唯一回执及当前流程不绕过门禁；执行现有发布/迁移回归（AC-03a/08a/10a/11a/13）。 |
| 3 | 本记录的 `inspect` 恢复方案 | 原运行、回执及本轮修复 | 明确不能直接重跑、重建冒充或改 tag 放行；为拟议接管列出实际对账、设计批准、独立验证与两次审批；本轮不改 Azure 状态（AC-08a/11a/13）。 |

**本地实现与验证（12:06 +08:00）**：共用脚本以 `ACA_RELEASE_LOG_WORKSPACE_ID`（工作区 `customerId`）查现有工作区。查询使用日志 `_ResourceId` 匹配获准的 ACA Environment 完整 ARM ID，并保留 Job、容器、执行和回执校验；403 明确报工作区权限拒绝，缺行有界等待，不回退资源端点。首次与日常模板逐名传入且候选 job 共享同名 Secret 回退守卫；bootstrap 新清单绑定工作区，原 `v0.1.3` 的旧清单不能当成新配置下的清单。正式 caller、固定 Tag、Azure RBAC 和 OIDC 未更改。

- [开发证据](../evidence/aca-cloud-deployment/dev-log-workspace-fix-20261217-1206/validation.txt)：现有 pytest 发布/迁移回归 **158 通过、5 跳过**（无获准专用 MySQL），YAML、Python 及 `git diff --check` 通过。初版 `EnvironmentName=ARM 名称` 在实测漏掉回执；修正按实测字段 `_ResourceId` 后，操作者通过最终生产函数查得唯一准确历史预检回执。未验证本轮真实发布身份、Environment 注入、新候选或独立 Test。
- 同轮只读确认四 App 均停、各 revision 零副本，原 `inspect` 与未过期 artifact 元数据匹配，无日常检查点。自故障步骤开始只看到一条匹配的 `preflight` 执行且已成功。没有读取 Secret 值或直接查写数据库；这些证据不能替代对外部写入者、当前 schema 和执行终态的正式对账。未发布、提交、推送、迁移或启动旧 App；#1 评论待同步。

**`inspect` 恢复提案（待 Architect 定稿和人类批准，不是执行指令）**

1. **重建对账包，不改现场。** 对照不可变 `v0.1.3`、run `49961704500/1`、原可信 SHA、已有 `inspect` 上的 manifest digest 与原始 ZIP 字节、候选及旧 App 指纹，验证现存 keepalive 外壳、专用身份及安全录入 Secret 的元数据。环境负责人核验全部 ARM/Job 终态、无并行写入者及旧操作外部结果；发现未知/异常立即停止。历史 `legacy_snapshot_unfenced` 只作为对账线索，不代替新鲜预检。
2. **推荐走新正式候选的一次性接管，不重新标记旧 Release。** 这是对 r13“同 run 续跑”的例外：旧 run 固定旧 SHA、窗口和审批，无法采纳修复。由 Architect 设计仅匹配上述旧 run、attempt、`inspect` 和证据的单次状态转换，以新候选 main CI、审阅后的固定 SHA 和精确 OIDC 作为新写入边界；旧 Tag、运行、清单及检查点原值保留为证据。复用同一串行组、唯一 caller 和两次独立审批；第一阶段只核对及产出真实新候选的固定镜像，不能重建冒充原 digest，不重新创建 keepalive 或改其 Secret；门禁/DDL 前不把检查点伪造为干净的 `images`。旧写入入口不得与新方案并存；实测挂起、过期、错候选、状态变更或审阅缺失会拒绝接管。
3. **第二次独立审批后才重新取证并升级。** 在明确起止 UTC 的窗口内，用已批准固定镜像执行新的只读 `preflight`，在实际 Job 终态和工作区唯一回执均有效、四 App 仍停且零副本、旧结构和缺少门禁表得到证实、无在途/旁路写入时，方可进入锁内封门和迁移。保留现有四 App 健康、开门和真实候选水位验证；任何门禁缺项、部分 DDL 或结果未知均停止，不重跑、不降级。
4. **单独审批的保底恢复。** 若无法及时完成接管设计及验证，人类可另行选择恢复旧站，但只有在确认无门禁/DDL、当前库与旧镜像兼容且旧操作已对账后才允许恢复旧三 App，keepalive 外壳仍停；这不是继续发布必须做的步骤。本轮用户未要求启动旧站。

本地日志修复可交 `SDLCRole_Test` 独立验证（启动 Job 前配置校验、工作区授权、隔离、真实回执和停机/恢复后的 Web smoke）；接管设计仍须交 `SDLCRole_Architect`，不得用本次本地通过替代。发布、PR、修改 Azure/GitHub 配置及恢复实际执行仍需对应授权和已批准候选。

#### 2026-12-17 18:28 +08:00：日志修复 PR #23 已合并

- 按用户 18:26 对本次日志修复的明确授权，在原任务分支提交 `ed7360ded48b0a9a1b4a003eff5b16f4eb8e7e24`、非强制推送并创建 [PR #23](https://github.com/JumpStarGroup/copilot_sandbox/pull/23)。PR 于 18:33 +08:00 合并，main 合并提交 `2447799994bf2eb6c5767c61371af4236fca7618`；PR CI 与合并后 main push 的 Backend checks、Web build 均成功（run `50031622545`、`50032618495`）。本机分支保留在原任务分支，已 fetch 并验证该合并提交包含当前分支内容；只保留本机开发记录未提交。
- 提交前核对七份实现/配置/测试 SHA-256 与验证证据一致，并复跑 `.venv\Scripts\python.exe -m pytest -q -rs tests\test_aca_release.py tests\test_migrations.py`：158 通过、5 跳过（专用 MySQL 未配置）、57 条既有 Alembic 弃用警告，退出 0。
- 合并不代表日志修复已启用：只读确认 main 正式 caller 仍固定在旧 bootstrap SHA `b2cb0e73...` 且未映射新工作区 Secret；`aca-test` 与 `aca-test-bootstrap` 均无 `ACA_RELEASE_LOG_WORKSPACE_ID`。仓库 OIDC subject 自定义结构仍在，但本机 Entra 应用只读查询返回 `TokenCreatedWithOutdatedPolicies`，本轮无法核实新 SHA 的联合信任。未更新 Environment、OIDC、caller、Release 或 Azure 状态。
- 既有 `v0.1.3` 事件即使重跑也仍使用旧 caller/受信 SHA；新代码亦绑定包含工作区 ID 的新 manifest，不能用旧 manifest 冒充新制品。bootstrap 只接受固定首次版本，且 prepare 明确阻断 `inspect`，所以该 PR 没有恢复能力。不得通过重新标记、清除/改写检查点或重跑来绕过。
- 下一步需 Architect 设计并批准一次性恢复/接管协议，Test 对当前内容独立验证，再按实际合并 SHA 更新 caller 与两处 Environment/OIDC 信任。旧的 `legacy_snapshot_unfenced` 不是当前空闲证明。若继续部署，另须新版本、当次双 Environment 审批、维护窗口及环境负责人对账。Issue #1 阶段评论暂不可同步：已发现的 GitHub MCP 工具没有 issue-comment 写能力；按项目规则未以 `gh` 替代。

#### 2026-12-17 19:35 +08:00：恢复执行前完成只读对账

- 用户于 19:31 明确授权执行修复；该授权不解除已批准设计的迁移门禁，不是新候选的双审批或生效时间窗口。[本轮对账证据](../evidence/aca-cloud-deployment/dev-inspect-reconcile-20261217-1935/validation.txt)：读取原 ZIP 字节并校验 `inspect` 清单哈希、候选、说明和原 attempt；四 App 仍停且零副本，原三 App 镜像和配置指纹匹配，keepalive 外壳符合原镜像和 Secret 名称。原指定 Job 此后仅有一条匹配的成功 `preflight`，未观察到 fence/upgrade；没有用历史回执断言当前 schema 或排除其他写入者。
- 用 Azure Monitor 诊断设置与按环境完整 ARM ID 的历史回执交叉确认目标工作区；本轮初次只读检查只匹配独立 console 类别，现场使用 `allLogs` 类别组，已通过读回和精确查询核验。两个 Environment 保持具名审核、防自批、防管理员绕过和仅 `v*` tag，工作区配置仍未录入。Entra 应用读取仍因 `TokenCreatedWithOutdatedPolicies` 拒绝，需在获准管理员会话重新认证后核验 OIDC；签发 CLI token 成功不代表 Graph 查询成功。未执行写入、改配置、启动 App 或 Job。
- **交 Architect 的具体缺口**：r13 的同 run 续跑不能采用新脚本，直接切 caller 指向 #23 合并 SHA 仍会拒绝接管。请只设计一次性从原 `v0.1.3` 的精确 `inspect` 证据接管，不删除原证据、不复制旧批准、不重置为 `images`、不新建 keepalive 外壳。为新候选绑定原失败证据与新固定镜像，验证唯一发布入口和外部写入者已隔离；在明确新窗口与当次两次独立审批后执行新鲜预检，成功才能封门并升级；状态不符、部分 DDL 或结果未知均停止。设计、独立验证与环境执行不混为同一批准；保留现有 caller、OIDC、原检查点和运行。#1 仍无可用 MCP 写入工具。

#### 2026-12-17 19:52 +08:00：r14 inspect 接管实现（进行中）

- 角色：`SDLCRole_Dev`。输入为 [需求 r17](../requirements/req-aca-cloud-deployment.md)、[已批准设计 r14](../design/design-aca-cloud-deployment.md#r14v013-的-inspect-一次性接管已批准)、项目工作流和 README；用户于 19:50:56 明确批准 r14，于 19:52:58 要求立即实施。沿用 `agents/aca-actions-existing-env`，基线 `HEAD=ed7360ded48b0a9a1b4a003eff5b16f4eb8e7e24`、`origin/main=2447799994bf2eb6c5767c61371af4236fca7618`；保留先前本机 Dev 记录改动。
- **依赖有序实施清单**：

| 顺序 | 文件/任务 | 前置 | 预期结果 / AC / 验证 |
| --- | --- | --- | --- |
| 1 | `scripts/azure/aca_bootstrap.py`：固定恢复候选、旧 run/checkpoint/manifest 验证、源码 archive 等价及复用镜像、恢复 artifact、重入失败关闭 | r14 已批准；保留旧首次流程语义 | 仅允许 `inspect` 一次性接管；原 checkpoint 不改；新阶段由独立 tag 绑定；AC-07a/08a/10a/10b/11a/13；定向单测 |
| 2 | `.github/workflows/aca-bootstrap-trusted.yml`：第一审批后只读准备/artifact；第二审批后重新核验证据并 preflight，再按 checkpoint 状态执行后续迁移/发布 | 1 | 错误阶段无写 Job/DB/App；新旧 artifact 和 attempt 绑定；AC-08a/09/11a；YAML/actionlint（若可用）及工作流静态测试 |
| 3 | `tests/test_aca_release.py`：覆盖旧检查点准确绑定、原 artifact digest/目标投影/notes、archive 内容差异、外壳原 run、tag 不覆盖、失败/取消/unknown 不重放、审批门禁及正确阶段顺序 | 1–2 | 不弱化既有首次 bootstrap 和日常发布断言；运行发布/迁移定向套件 |
| 4 | README 首次恢复说明及本记录 | 1–3 | 明确新流程及不可绕过项；链接检查、`git diff --check`、当前内容标识和真实验证结果 |

- 不创建任何 Azure/GitHub Environment 配置，不运行正式发布或 Job，不读取 Secret，不创建/修改/清理云资源，不改原 `bootstrap-checkpoint`，不迁移数据库。真实 Entra/OIDC 当前读取前置、真实 artifact/ACR/身份/审批以及 MySQL 专用验证仍按 r14 门禁另行执行。
- 当前状态：本机实现和 Dev 验证已完成，等待 SDLCRole_Test 独立验证；不等于已获云端启用。当前授权窗口截至 21:00，恢复完整工作流预算要求至少 50 分钟准备及 85 分钟执行，因此窗口内不能开始实际发布；需要新窗口时须重新确认并刷新固定候选。

#### r14 本机实现与 Dev 验证结果

- **实现**：
  - 受信候选收窄为固定恢复 Tag `v0.1.4`、迁移源/目标及本次授权 UTC 窗口；仅这个候选可进入恢复命令。
  - 第一次审批后的工作流只读核对固定原 run/attempt/candidate/trusted SHA/失败状态与唯一 attempt、immutable Release/Tag、原检查点和 ZIP SHA-256、旧 target 字段投影、三 App 基线/配置、keepalive 原 run/Secret 名称、Job 模板和唯一成功历史 preflight 回执；历史日志使用 run 时间范围及现有工作区身份。
  - 使用原候选与新候选相同 Git archive 允许根，逐项比较路径、类型、权限及内容 SHA-256；原 ACR backend/web digest 只读检查仓库存在性及 Linux/amd64，不构建、不推送、不创建新 App。上传绑定新 attempt、两份构件摘要及恢复 target 的不可变恢复 artifact。
  - 第二审批后的命令重新验证两次新 attempt 审批、所有原/新证据、窗口预算和现场；第一次 Azure 写入前写专用 `bootstrap-recovery-checkpoint=inspect`，原 `bootstrap-checkpoint` 必须始终逐字不变。状态严格按 `inspect → preflight → fence → upgrade → update-* / start-* → reopen → verify` 前置记录；未知/失败重跑均阻断。最终只在读回原 tag 与中间状态后写 `verified` 和新 Release `closed` 水位，保留无关 tag。
  - 修正共享 `job_result()` 支持受校验的有限历史时间区间，同时保留原两小时默认查询；更新 README 的接管步骤和窗口约束。
- **测试差异**：更新首次候选版本测试；新增源码归档内容/权限/时间戳、旧 target 投影、新旧 artifact 绑定、原运行/attempt/workflow/Tag 固定、历史 Job 命令/环境/回执、审批前无 Azure 访问、恢复 tag 顺序/保留、窗口预算及工作流 gate 测试。未削弱既有断言。
- **开发验证证据**：[最终验证日志](../evidence/aca-cloud-deployment/dev-r14-inspect-recovery-final-20261217/validation.txt)、[内容 SHA-256 清单](../evidence/aca-cloud-deployment/dev-r14-inspect-recovery-final-20261217/content-manifest.json)。分支 `agents/aca-actions-existing-env`，基线 HEAD `ed7360ded48b0a9a1b4a003eff5b16f4eb8e7e24` 加本地未提交改动。`.venv\Scripts\python.exe -m pytest -q -rs tests\test_aca_release.py tests\test_migrations.py`：**182 passed、5 skipped**，退出 0；5 项均缺获准独占 MySQL 测试库。现有 **57** 条 Alembic `path_separator` 弃用警告。`py_compile`（两个受影响 Python 模块及测试）和 `git diff --check` 均退出 0。Actionlint 与 YAML parser 本机不可用，未安装新工具；工作流静态结构由新增 pytest 覆盖，不声称完成 actionlint/schema 验证。
- **未执行/风险**：未调用正式 caller、未创建 Release、未审批/更新 Environment Secret/OIDC/caller、未获取新云端令牌、未启动 Job/App、未改任何 Azure tag/数据库/检查点。Test 尚未独立核验真实 GitHub runner、Environment 注入、OIDC、ACR、日志 ACL、MySQL 专用库及 Web 旅程；当前授权窗口也不足以满足完整 85 分钟执行预算。不得从本机测试推断云端可发布或数据库状态安全。
- **交 Test**：请 SDLCRole_Test 按已批准 r14 对当前未提交内容独立重建后端发布/迁移门禁，审阅工作流双审批与恢复阶段故障注入/重跑门禁，并按适用授权核验新候选的工作流与 Web smoke。通过后才可进行获准的 Environment/OIDC 配置；正式运行仍须新的充分窗口、两次当次审批、环境负责人对账及新鲜预检。Issue #1 开发阶段评论待同步。

#### 2026-12-17 20:13 +08:00：r14 独立验证缺陷返工

- 角色 `SDLCRole_Dev`；用户要求立即修复。沿用本节上方的分支、基线、[需求 r17](../requirements/req-aca-cloud-deployment.md)和已批准 r14；新增输入为[独立报告 test-r14.1](../testing/test-aca-cloud-deployment.md#r14-一次性接管独立验证2026-12-17-2007-0800)及已核对的 [#1 缺陷评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805523355)。两项均为实现与已批准设计不符，不改变设计、候选、窗口或审批。
- 实施顺序：① `aca_bootstrap.py` 使用当前 run 和精确 attempt 双读，拒绝历史 rerun 或固定候选/受信工作流变化（QA-R14-01，AC-07a/10a/13，实测 GitHub GET 与负例）；② 复用 `aca_release.py` 的 Job start/执行读回，传回实际执行 ID，在恢复路径中新预检和封门校验允许的精确执行清单（QA-R14-02，AC-03a/11a/13，终态额外执行、缺页与身份不符的内存回放）；③ 同步发布说明，重跑定向回归并交 Test 复验。日常发布、工作流、真实云端配置和数据库不改；新维护窗口待人类确认。
- **修复**：① `aca_bootstrap.py` 使用编号 attempt API 和当前运行 API，分别约束运行 ID、attempt、事件、状态、结论、候选 SHA 和唯一固定工作流；以编号 attempt 的时间范围核对历史回执（两个实际 API 的 `updated_at` 不同，未比较整份响应）。② 保留历史预检已验证的执行 ID；`aca_release.py` 的新 Job 执行入口复用既有读取和回执校验，返回同一个已验证的执行 ID，日常 `migration()` 仍只返回回执。新预检启动前要求仅有历史 ID；封门标记前及 `bootstrap` 请求前均要求原、新两个成功 ID，拒绝额外执行、分页不全、缺失、重复、身份替换或状态变化。只读复核不是原子锁，仍要求隔离旁路写入者。更新 [README 接管说明](../../README.md#v013-inspect-一次性接管r14-已批准)；不更改获批设计、现有工作流、数据库协议或测试报告。
- **验证**：从仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，Windows Python 3.12.10，进程清除外部数据库、GitHub 和云配置，以 SQLite/合成证据运行，退出 0，**196 passed、5 skipped**（未配置获准的专用空 MySQL 库），57 条既有 Alembic 弃用警告，[日志](../evidence/aca-cloud-deployment/dev-r14-qa-fix-20261217-2013/pytest-final.txt)。净增 14 个测试实例，覆盖额外成功/失败执行、分页、缺失/替换/重复 ID、历史变化、封门前竞态及仅两次已验证预检时的正例；保留现有断言。手动调用真实 `original_release_evidence()`，替换 GitHub transport 为 `gh api --method GET`，原 run、编号 attempt、不可变 Release、Tag 和原说明实测通过；用合成 checkpoint，不作为真实 Azure tag/构件证据。[只读记录](../evidence/aca-cloud-deployment/dev-r14-qa-fix-20261217-2013/github-contract.txt)、[静态检查](../evidence/aca-cloud-deployment/dev-r14-qa-fix-20261217-2013/static.txt)均退出 0。用[当前候选清单](../evidence/aca-cloud-deployment/dev-r14-qa-fix-20261217-2013/candidate.txt)区别前一轮失败内容。
- **交 Test**：两项缺陷在开发验证通过，尚须独立重验真实接口和额外 Job 阻断；真实 Azure Job/日志 ACL、OIDC、ACR、MySQL 和 Web 未测。原窗口总长 75 分 47 秒，不够 85 分钟执行预算，仍需获批新窗口、更新固定授权范围并重新验证。未提交、推送、创建 Release、修改云端配置/检查点、启动 Job/App 或写库。
- **Issue 同步**：按授权用 `gh` 追加并用 MCP 读回 [#1 修复及复验交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805655948)（ID `7805655948`）；未改正文、状态或标签。

#### 2026-12-17 20:23 +08:00：按用户决定延长 r14 操作窗口

- 用户于 20:21 +08:00 明确将窗口延至“12点”；按北京时间 2026-12-18 00:00 解读，原窗口起点保留 `2026-12-17T11:44:13Z`，新终点 `2026-12-17T16:00:00Z`。这是操作时段决定，不替代技术批准、独立 Test、两次当次环境审批、业务接受或部署后验证。
- **实施清单**：1) `scripts/azure/aca_bootstrap.py` 固定上限更新至新 UTC 截止、保持 50/85 分钟预算，验证超窗/足额边界及原始测试；2) `README.md`、本设计记录及本开发记录同步新授权范围，保留原始窗口历史；3) 更新最终内容指纹，提交 Test 独立复验。AC-07a/08a/09/10a/10b/11a/03a/13；本次不变更工作流调用 SHA、审批逻辑、目标/数据或普通发布语义。
- 云端入口仍未进入执行阶段：当前 caller 仍固定旧受信 SHA；新受信修复尚未按 r14 经过合并和 CI，GitHub Environment/OIDC 工作区信任仍未准备及核验。未授权或未完成这些保护之前不得创建/发布候选或启动 Azure Job。没有提交、推送、PR、Environment/OIDC 变更、发布、App/Job 启动、tag/checkpoint 或数据库写入。
- **开发验证**：从仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，Windows Python 3.12.10，进程清除外部 DB/Azure/GitHub 变量，退出 0，**196 passed、5 skipped**（专用空 MySQL 未配置），57 条既有 Alembic 弃用警告；日志为 [pytest](../evidence/aca-cloud-deployment/dev-r14-window-extension-20261217-2023/pytest.txt)。新增边界断言覆盖新截止精确通过、早于起点及晚于截止拒绝、窗口内候选允许。`py_compile`、`git diff --check`、改动关联段落链接及 README/代码 UTC 边界核验通过；[静态日志](../evidence/aca-cloud-deployment/dev-r14-window-extension-20261217-2023/static-final.txt)。一项未限定范围的历史全文链接探测命中既有开发文档对缺失旧证据的引用；未纳入本次范围，未改动。
- **当前工作树指纹**：[窗口更新候选清单](../evidence/aca-cloud-deployment/dev-r14-window-extension-20261217-2023/content-manifest.txt)。此改动尚未经过本轮独立 Test、受保护 PR、合并 SHA 和 main CI；旧 Test 结果不可作为当前完整内容的独立签署。用户延长至午夜后，恢复操作窗口理论长度 4 小时 15 分 47 秒；仍需实际审批排队与现场前置全部满足。
- **Issue 同步**：按授权用 `gh` 追加并核验 [#1 窗口延长及交 Test](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7805865265)（ID `7805865265`）；未新建 Issue 或改正文/状态/标签。

#### 2026-12-17：r14 已验证候选交 PR 审查

- 用户明确授权提交、推送当前已验证候选并创建受保护 PR；未授权本轮合并。提交前逐项核对 [Test 候选指纹](../evidence/aca-cloud-deployment/test-r14-window-extension-20261217-2028/candidate-sha256.txt)与当前文件一致，且 [Test 报告](../testing/test-aca-cloud-deployment.md#r14-窗口延长候选独立复验2026-12-17-2031-0800)最终哈希一致。独立验证为 196 passed、5 skipped 和 12 个合成恢复回放通过；跳过不代表真实 MySQL 已验证。
- 在原分支 `agents/aca-actions-existing-env` 提交并推送 `ae7a3ca1e9af48646c7aeda720ac74b69522da13`，远端读回一致；创建 [PR #24](https://github.com/JumpStarGroup/copilot_sandbox/pull/24)，目标 `main`。仅提交受信工作流、两个发布脚本、对应测试及 README；本机设计、Dev/Test 记录和被忽略的证据保留本地。正式 caller 未更改。
- PR 初次读回为 open、`REVIEW_REQUIRED`；GitHub `rules/branches/main` 返回至少 1 个批准及 `Backend checks`、`Web build` 为必需检查；两项 CI 初次读回均未完成。经典分支保护接口返回 404，使用有效规则集读取，未将 404 写为没有保护。
- 未合并、发布、修改 Environment/OIDC 或云资源，未启动 Job/App、写检查点或数据库。main 合并后的实际 SHA 和 push CI、工作区/信任配置、两次当次审批、现场对账、新鲜预检及真实迁移验证均未完成；不能以 PR 创建或本地验证代替。
- 已按授权同步并读回 [#1 PR 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7806326449)；最新读回 `Web build` 成功，`Backend checks` 仍在运行，仍需独立 PR 审核。

#### 2026-12-17 20:49 +08:00：PR #24 合并后配置与 Entra 阻塞

- 用户确认 PR #24 已合并并要求继续。只读核对 PR 为 `MERGED`；实际 main 合并 SHA `9e2376040151ee52971ce150a2aaf5f89211701b`，与 `origin/main` 一致。其 main push run `50056564794` 完成，Backend checks 与 Web build 均成功。
- 按用户此前授权，在配置前交叉核对 ACA Environment `cae-sandbox-sea` 的 diagnostic setting 唯一路由到 `log-sandbox-sea`，读回其 `customerId` 为 GUID 且与实际路由对应；未记录或输出该值。两个 Environment 各自的 `ACA_RELEASE_GITHUB_ENVIRONMENT_ID` 与 GitHub Environment ID 一致，且此前均缺少工作区 Secret。仅在 `aca-test`、`aca-test-bootstrap` 各新增 `ACA_RELEASE_LOG_WORKSPACE_ID`，随后仅以 Secret 元数据确认键存在，不读取值；未改其他 Secret/Variable、审批规则或 Azure 配置。首个 `gh secret set --body-file` 因本机 CLI 不支持该选项在发出请求前失败，未产生写入；改用无换行 stdin 后两个配置均成功并核验。
- GitHub OIDC subject customization 只读确认 `repo`、`context`、`event_name`、`job_workflow_ref` 四个 claim keys。Azure CLI `az ad app list --filter "startsWith(displayName, 'aca')"` 的只读 Microsoft Graph 请求返回 `InteractionRequired / TokenCreatedWithOutdatedPolicies`；因此无法核验目标 Entra app、现有 federated credentials 或精确新 SHA subject。未尝试替代身份、绕过 Conditional Access 或改写 `ACA_RELEASE_OIDC_SUBJECT`。
- 正式 caller `.github/workflows/aca-release.yml` 仍固定旧受信 SHA `b2cb0e73c30c0362acd56450114e497209f2c62f`，尚未映射新的工作区 Secret；由于新 SHA 联合信任尚未核验/更新，按 r14 顺序**不创建 caller PR、不发布 Release、不触发任何 Actions 部署**。未启动 Azure App/Job，未写 tag/checkpoint/数据库。用户授权的 Environments 工作区参数已完成；OIDC/新 SHA 信任及后续 caller 切换仍阻塞。
- 证据：[PR 合并、配置和阻塞核验](../evidence/aca-cloud-deployment/dev-r14-postmerge-config-20261217-2049/validation.txt)。Issue #1 正文及最新评论已用 MCP 重新读取；等待将本轮阶段结论同步。
- 下一步：请在获准的 Azure 身份会话中按既有 Conditional Access 流程完成交互式重新认证，并确认仍指向目标租户/订阅；**不要在聊天中提供任何凭据或 token**。Dev 随后只读核对确切 Entra 应用及两条现有 federated credentials，再按授权绑定本次 SHA 并设置两个 Environment 的 `ACA_RELEASE_OIDC_SUBJECT`。只有验证通过后才准备单独 caller PR；发布仍需其 main CI、双审批、现场对账及新鲜预检。

#### 2026-12-18：四小时窗口及 Azure 登录复核

- 用户于 09:57:45 +08:00 表示已执行 `az login`，并确认从现在起四小时可更新；按该消息时间记录窗口为北京时间 09:57:45 至 13:57:45，即 UTC `2026-12-18T01:57:45Z` 至 `2026-12-18T05:57:45Z`。按已批准 r14 更新固定窗口并重验，不更改设计的审批、预算和迁移条件。此决定不代替当次 Environment 审批。
- 输入为已确认[需求 r17](../requirements/req-aca-cloud-deployment.md)、已批准[r14 设计](../design/design-aca-cloud-deployment.md)和上轮 Test 报告；保留当前同任务分支及本机已有文档改动。前次合并 SHA `9e2376040151ee52971ce150a2aaf5f89211701b` 的有效窗口已过，不能作为新窗口的受信 SHA。
- 实施清单：① 更新受信脚本与 README 的精确窗口；② 在现有候选校验测试中以本次明确时间检查窗内和超界拒绝，保留 50/85 分钟预算测试；③ 独立于云端运行发布/迁移定向测试并记录当前候选；④ 交 Test 独立复验后，按对应授权走受保护 PR、合并后 CI，再配置真实合并 SHA 的 OIDC 信任及另一个 caller PR。
- 重新登录后的 `az account show` 返回订阅 Enabled；但只读 Graph `az ad app list` 仍返回 `InteractionRequired / TokenCreatedWithOutdatedPolicies`，不能确认 Entra 凭据或切换信任。按既有记录发布应用显示名为 `github-aca-test-bootstrap`；该历史名称不代替当前只读身份和凭据核验。需用户按组织 Conditional Access 流程重新完成面向 Microsoft Graph 的交互认证，不能绕过策略。
- 只读 GitHub 查询显示原 run artifact 元数据 `expired=false`、到期时间 `2027-03-17T02:43:48Z`；恢复 Release `v0.1.4` 查询返回 404，未证明同名 tag 空闲，也未重新验证 artifact 内容或当前 Azure 现场。未改 Azure/GitHub 配置、未发布、未启动 Job/App、未写检查点或数据库。
- 本地实施已完成：受信脚本与 README 更新为上述 UTC 窗口；现有候选校验测试直接使用该人类确认的具体时间，验证准确窗口通过、提前或超出 1 秒拒绝，保留窗内正例与既有预算测试。本次不修改获批设计、工作流、数据库协议或测试报告。
- 开发验证：仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，移除子进程 DB/Azure/GitHub 环境配置，退出 0、**196 passed、5 skipped**（未配置获准的专用空 MySQL 数据库），57 条既有 Alembic 弃用警告；详见[日志](../evidence/aca-cloud-deployment/dev-r14-window-20261218-0957/pytest.txt)。精确 UTC 窗口、50/85 分钟预算、语法、README 对照及 `git diff --check` 通过，见[静态检查](../evidence/aca-cloud-deployment/dev-r14-window-20261218-0957/static.txt)。实际未提交候选见[指纹](../evidence/aca-cloud-deployment/dev-r14-window-20261218-0957/candidate-sha256.txt)。
- 交 `SDLCRole_Test` 独立验证当前新窗口候选；窗口候选未提交、未独立复验，不代表可部署。Graph 条件访问阻塞未解决，两次当次审批、现场对账、真实 OIDC、原构件和新鲜预检等仍须按 r14 执行。未创建 PR、Release，未改云配置或数据库。
- 按既有授权同步并以 MCP 读回 [#1 窗口更新及阻塞评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7827586554)，未更改 Issue 正文、标签或状态。

#### 2026-12-18 10:10 +08:00：执行前复核

- 用户确认本次四小时窗口并要求立即执行；用户自己的终端已成功读取现有 bootstrap 发布应用，但当前 Dev 会话按提供的应用 ID 精确读取仍返回 `InteractionRequired / TokenCreatedWithOutdatedPolicies`（退出 1），尚未读到两条联合凭据。人类终端的应用读取不证明当前会话的 Graph 访问或实际发布 OIDC；不修改现用信任。
- 候选中五份相关文件与 Dev 清单一致；`git diff --check` 通过。在仓库根重跑同一发布/迁移定向命令，退出 0，196 通过、5 跳过（专用 MySQL 未配置），见[复跑日志](../evidence/aca-cloud-deployment/dev-r14-window-20261218-0957/pytest-readiness-1010.txt)。当前候选两阶段入口的[固定时钟回放](../evidence/aca-cloud-deployment/dev-r14-window-20261218-0957/budget-boundary-1010.txt) 8/8 通过：开始前和截止时均拒绝，剩余恰好 50/85 分钟接受，少一秒即在触达外部读取前拒绝。本批准窗口的第二阶段最迟须在北京时间 12:32:45 满足入口条件，不预留审批或 runner 调度余量。
- GitHub 只读复核：当前 main 仍为上一窗口的合并 SHA；本分支没有开放 PR；`v0.1.4` 远端 tag 尚不存在，近期四条正式发布运行均已终止（查询快照不是互斥或停写证据）。当前只完成 Dev 验证，独立 Test、受保护 PR 及新 SHA 信任仍待完成；未提交、推送、创建 PR、发 Release、跑正式 Job/App 或改检查点、数据库。
- 已按既有授权同步并读回 [#1 执行前复核评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7827801094)。

#### 2026-12-18 10:19 +08:00：用户选择先简化再恢复

- 用户明确选择“现在就简化，接受可能延期”，基于此前展示的方向：维护窗口由 Release 说明提供，不再写死在受信代码；一次 Environment 审批替代本次接管的两次审批；保留固定受信 SHA、迁移前停写/预检及失败停止。这是对简化方向和审批减少的业务决定，不是对尚未形成的具体安全设计、部署或当次运行的批准。
- 对照当前实现：`release_gate.cutover()` 已解析 Release 说明中的维护窗口并计算说明哈希，`Cutover.check_window()` 已检查窗口及预算；但 `aca_bootstrap.check_candidate()` 仍另外要求硬编码窗口且固定 `v0.1.4`，恢复流程、检查点与双环境凭据均依赖现行 r14。只删除硬编码或直接去掉一次审批不足以完成用户目标，也不能跳过对当次 run/attempt、Release 说明及候选的绑定。
- 需 Architect 在现有 r14 基础上确定并呈请人类批准受影响的最小变更：一处环境审批如何覆盖只读准备及首次副作用、审批后重新绑定 Release/窗口/候选、窗口耗尽或说明变化如何失败关闭、既有失败 run/原检查点如何保持只读且防重入。还须明确正式 Release 已发布后窗口失效时的重新安排方式，处理固定恢复 Tag 与新候选版本约束，避免再次要求改受信代码；不假设 Release 说明不可编辑，也不重用过期审批。保留 OIDC 固定 SHA 和最小权限、实际现场隔离、新鲜预检、迁移失败/结果未知停止。
- 已确认原固定窗口候选与[指纹](../evidence/aca-cloud-deployment/dev-r14-window-20261218-0957/candidate-sha256.txt)一致，按用户选择暂停交付并保留未提交改动及旧验证证据，不覆盖或伪称是简化实现。当前本机 Dev 会话 Graph 条件访问仍受阻，用户终端可读取发布应用；新简化方案仍须由获准管理员配置实际新 SHA 的信任，不能以本机订阅登录代替。
- 下一步交 `SDLCRole_Architect` 修订同一[设计](../design/design-aca-cloud-deployment.md)，只审批本次受影响契约，批准后 Dev 在同分支修改并验证；独立 Test 和 PR/环境授权分别按项目规则完成。当前未更改发布工作流或现有云端配置，未提交、创建 PR/Release、启动 Job/App 或写数据库。
- 已按既有授权同步并读回 [#1 简化与设计交接评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7827959779)。

#### 2026-12-18：r15 开发输入核对与实施清单

- 用户批准[设计 r15 §§0–4](../design/design-aca-cloud-deployment.md#r15-simplified-inspect-recovery)，并明确要求在原分支实施及交独立测试；[需求 r17](../requirements/req-aca-cloud-deployment.md)沿用。[#1 批准与交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828513236)已读回。当前 `agents/aca-actions-existing-env`、HEAD `ae7a3ca`，含已记录的未提交窗口候选及设计、Dev/Test 文档；历史证据保留，不以旧通过证明 r15。
- 实施清单（前一项完成后开展后一项）：① 恢复脚本校验发布事件说明、唯一恢复标志、动态窗口和较高版本，禁止 attempt 重跑（AC-07a/08a/11a；候选及重试测试）；② 合并成一个 `aca-test-bootstrap` job，先审核一次审批及 135 分钟，只读准备、上传 artifact，再检查完整证据及 85 分钟、各写入前重核授权和窗口（AC-03a/09/13；工作流及故障测试）；③ 保留旧检查点、原 digest、停写和双 preflight 历史及精确回执，任何未知状态阻断（AC-03a/10a/10b/11a；现有和新增故障测试）；④ 修订 README 的一次性恢复与改期操作，保留日常流程（AC-07a/10a/12；内容检查）；⑤ 执行发布/迁移定向测试与静态检查、保存本轮指纹和证据并交独立 Test。无需修改前端、后端业务 schema、迁移或依赖；真实 OIDC、专用 MySQL 和生产写入不属于本机模拟验证。
- 未获准创建 PR、更新 Azure/GitHub 配置或发布。当前不改正式 caller；合入新受信代码后再按授权配置真实 SHA 和单独切换 caller。
- **实施完成（仅本机）**：[受信工作流](../../.github/workflows/aca-bootstrap-trusted.yml)改为无 Azure 身份的 candidate 加单个 `aca-test-bootstrap` job，一次审批后按只读准备、上传恢复 artifact、重验并执行的顺序运行；[恢复脚本](../../scripts/azure/aca_bootstrap.py)将原始 Release 事件说明与实时说明绑定，要求唯一 `Recovery: v0.1.3`、较高的正式版本和动态窗口，拒绝重跑，入口要求 135 分钟、首次写入前重核 85 分钟、每次关键写入前重核候选/当次审批及窗口。保留原检查点和镜像、额外 Job 阻断、新鲜 preflight、封门/迁移及四 App 更新次序；首次检查点写入前额外重查停写与 Job 历史。日常工作流、正式 caller、业务数据库协议未改。
- [README](../../README.md#aca-existing-release)改为单次审批、说明格式、一次 SHA 配置和可证明无副作用的改期流程；旧 `r14` 固定窗口实现及双审批候选被本次获批设计替换，历史证据仍保留。调用方真实 Secret 映射和云端信任仍待后续获准配置。
- [发布测试](../../tests/test_aca_release.py)：将原唯一固定版本/窗口和双恢复 job 的断言替换为递增 Tag、事件说明及唯一恢复标志、单环境审批；新增重跑拒绝、135/85 分钟精确边界、说明/审批漂移、写前预算不足和 preflight 后窗口耗尽等故障场景。原双 preflight、额外执行、检查点与回执测试保留并适配新授权守卫。旧 Test 自有 `test-r14-20261217-2018/replay.py` 依赖已移除的固定版本常量及旧双阶段接口，未以旧结果替代当前候选独立验证；交 Test 重新建立本轮故障回放。
- **开发验证**：仓库根目录，Windows，本机 `.venv`，子进程移除 `MYSQL_*TEST_DATABASE_URL`、`DATABASE_URL`、Azure/GitHub 发布环境变量，执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出 0，**223 passed、5 skipped**（五项均需专用 MySQL），57 个既有 Alembic 弃用警告；[最终日志](../evidence/aca-cloud-deployment/dev-r15-20261218/pytest-current.txt)。此前同轮中间结果保留，不作为最终指纹的测试结果。
- 使用既有 Azure CLI Python 的 PyYAML 解析工作流并检查单 Environment、权限、artifact 顺序/ID 与 Python AST，`git diff --check` 退出 0，见[静态检查](../evidence/aca-cloud-deployment/dev-r15-20261218/workflow-static.txt)。`.venv` 不含 PyYAML 且未发现 `actionlint`；静态解析不等于 actionlint、真实托管 runner、Environment 审批或 OIDC 验证。最终实现及需求/设计输入的 [SHA-256](../evidence/aca-cloud-deployment/dev-r15-20261218/candidate-sha256.txt) 和[工作树](../evidence/aca-cloud-deployment/dev-r15-20261218/git-status.txt)已保存；HEAD 不代表含未提交修改的候选。
- **交独立 Test**：重新核对 r17/r15 和当前指纹，独立建立后端发布/迁移门禁、精准 135/85 分钟边界、Release 说明及审批漂移、同一 job artifact、旧证据/外部写入者与失败关闭回放；再按设计做适用的维护期不可达、恢复后首页/API 专项及 Web 回归。真实专用 MySQL、GitHub 托管 runner 的审批/secret/OIDC、受限日志访问、现场原 artifact/写入者和真实部署尚未验证；不得以本地结果宣称业务接受或发布成功。本轮未提交、推送、创建 PR/Release、修改云配置或写库。
- 已按既有授权同步并以 MCP 读回 [#1 输入核对](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828531870)及[实现验证与交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828678061)。

#### 2026-12-18 11:20 +08:00：r15 受保护合入准备

- 用户要求依次合入 r15、核验新 SHA 的 OIDC 信任、切换唯一 caller 并确认 `main` CI；正式 Release 和当次审批分别留给发布负责人及独立 reviewer。按 [Test 交接](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7828991179)，本次不等待额外的 5 项隔离 MySQL 测试；原停写、当次 preflight 和 schema 核验不变。
- 原分支核对 Dev 清单 **11/11** 个 SHA-256 匹配。仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，清除子进程外部数据库、GitHub 和云变量，退出 0：**223 通过、5 跳过、57 条既有警告**。使用既有 PyYAML 重跑 Test 的静态脚本，退出 0；`git diff --cached --check` 通过。
- 本机提交 `679d86c707da392f09343b47e476875fad36b363` 只包含工作流、恢复脚本、发布测试及 README；三个阶段文档保留本机。GitHub 已读回 `main` 受保护，仍为 `9e2376040151ee52971ce150a2aaf5f89211701b`，原分支远端仍为 `ae7a3ca`，没有此来源分支到 `main` 的开放 PR。未推送，无新受信 `B`，未修改 caller、GitHub Environment 或 Entra 联合凭据。下一步为确认本次候选推送和受保护 PR 授权，合入并核验精确 `B`，之后才能核验信任及切换入口。
- 上述状态已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829049277)。

#### 2026-12-18 11:22 +08:00：r15 第一阶段 PR 已打开

- 用户明确授权推送本次 r15 提交并创建受保护 PR。仅推送已验证的 `679d86c707da392f09343b47e476875fad36b363` 至原分支，远端读回精确匹配，tracking ahead/behind 为 `0/0`；本机阶段文档未提交或上传。
- [PR #25](https://github.com/JumpStarGroup/copilot_sandbox/pull/25) 指向受保护 `main`，创建后读回 `OPEN`、`REVIEW_REQUIRED`，当时尚无 CI 结果。第一阶段不切换 caller；待独立 PR 审核、必需 CI 和合入后读取实际 `B`，再核验新 SHA 的 OIDC 信任。未修改 Entra、未创建 Release、未部署。
- 进展已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829071387)。随后读回 [PR CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50216742869)：Backend checks 和 Web build 均在运行，仍需独立 PR 审核。

#### 2026-12-18 11:26 +08:00：PR #25 已合入，OIDC 对账发现旧绑定

- GitHub 读回 [PR #25](https://github.com/JumpStarGroup/copilot_sandbox/pull/25) 为 `MERGED`、`APPROVED`，head 匹配提交 `679d86c`；合并 SHA `B=60b9d4b67262e9c9468af1fa5880efc8cf9a32dd` 与受保护 `main` 相同。[该 SHA 的 main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50217147515) 首次核对 Web build 成功、Backend checks 在运行。此轮 CI 尚不是 caller 切换后候选 `C` 的 CI。
- Entra Graph 只读调用成功，不再出现旧记录中的条件访问错误。专用恢复应用 `github-aca-test-bootstrap` 中两条联合凭据仍绑定旧 SHA `b2cb0e73c30c0362acd56450114e497209f2c62f`，未发现绑定 `B` 的凭据；因此当前不能核验新 SHA 信任。GitHub `aca-test-bootstrap` 仍有独立 reviewer、防自批、禁管理员绕过和唯一 `Tag: v*` 规则；13 个预期 Secret 名称存在，包括日志工作区和 OIDC subject（未读取值）。读取时未见在途 Release 运行。
- 正式 caller 未改。下一步由获准管理员更新并核验 `aca-test-bootstrap` 的精确 Entra 联合凭据与对应 GitHub Environment subject，按 r15 撤除旧恢复专用信任，不触碰日常身份；再经第二个受保护 PR 固定 `B`、补传工作区 Secret，核验该 PR 合入后的 `main` CI。未执行配置写入、切换、创建 Release 或迁移。
- 已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829144000)；同步后复查 Backend checks 仍在运行。

#### 2026-12-18 11:31 +08:00：恢复 OIDC 已对齐，第二阶段 PR 已打开

- 用户明确授权更新并核验 `aca-test-bootstrap` 联合凭据与该 Environment 的 `ACA_RELEASE_OIDC_SUBJECT`，以及推送并创建第二个受保护 PR。写入前核对 [B 的 main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50217147515) 两项成功、无在途 Release、GitHub 使用不可变 repo subject 及原四项 claims、恢复 Environment ID 和 `Tag: v*` 规则符合预期。
- 原位更新专用恢复应用的 `aca-test-bootstrap-complete` 凭据；Graph 读回凭据 ID、issuer、audience、原环境与事件绑定不变，受信 SHA 精确等于 `B=60b9d4b67262e9c9468af1fa5880efc8cf9a32dd`，该条不再绑定旧 SHA。另一 `aca-test` 凭据保持不变，未修改日常身份或 RBAC。将同一 subject 通过标准输入写入 GitHub 恢复 Environment，成功读回该配置项更新时间 `2026-12-18T03:32:18Z`；GitHub 不提供值读回。验证的是配置，不是托管 runner 的实际令牌交换。
- 保留本机三份阶段文档，在原分支快进至 `B`，提交并推送 `9517949827f719d02263be3be91c8b57c3124143`。[PR #26](https://github.com/JumpStarGroup/copilot_sandbox/pull/26) 读回 `OPEN`、`REVIEW_REQUIRED`，只改唯一 caller 的固定 SHA 与工作区 Secret 映射。使用现有 PyYAML 对比 `B`、caller 和被调用 workflow，验证 `published` 触发不变、13 项 Secret 名称和逐名映射完全一致、无其他语义变化；`git diff --check` 通过。
- 等待独立 PR 审核、必需 CI 及受保护合入，之后核验候选 `C` 的 main push 两项 CI。正式 Release 与当次独立 Environment 审批留给发布负责人及 reviewer。本轮未创建 Release、申请 runner Azure 令牌、启动应用或迁移。
- 已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829245924)；[PR CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50217996130) 两项均已开始，尚无最终结果。

#### 2026-12-18 11:37 +08:00：PR #26 合入，核验正式发布候选

- [PR #26](https://github.com/JumpStarGroup/copilot_sandbox/pull/26) 读回 `MERGED`、`APPROVED`，head 匹配提交 `9517949`。合并 SHA `C=6a5133ff2bec83b4cb9e0f01cb9ff26851c6124d` 与受保护 `main` 相同；按 `C` 读回正式 caller 仍仅响应 `published`，固定 r15 受信 SHA `B`，已映射工作区 Secret。
- [候选 main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50218567475) 的 `event=push`、`headBranch=main`、`headSha=C` 均匹配。定时轮询结束时 Web build 成功、Backend checks 仍在运行；等待脚本退出 3 表示仍待结果，不是 CI 失败。两项通过前不得发布。
- 只读检查时 `v0.1.4` 未被 Tag 或 Release 占用，没有在途 Release 运行，旧运行的 `aca-bootstrap-images-1` artifact 元数据未过期且有 digest；未下载或验证 ZIP 内容。发布负责人应在候选 CI 通过后复核版本仍未占用，用精确 `C` 创建正式 Release，填写实际授权的 UTC 窗口及停机影响；独立 reviewer 随后在 `aca-test-bootstrap` 批准一次。未创建 Tag/Release、触发发布、迁移或写入 Azure。
- 已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829357462)。

#### 2026-12-18 11:48 +08:00：v0.1.4 在只读候选检查阶段失败

- [候选 main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50218567475) 最终整体成功，Backend checks 与 Web build 均通过，head 匹配 `C`。用户发布正式不可变 Release `v0.1.4` 后，[运行 50219860190](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50219860190) 在 `Verify Release, Tag, main and CI` 退出 1，实际错误 `maintenance_window_required`。GitHub 读回的 `Window:` 起止各缺末尾 `Z`；解析器要求两者为严格 UTC 时间戳。
- 恢复 job 被跳过且无执行步骤；按工作流，失败的候选 job 无 Azure 身份，**本次运行没有进入审批、Azure 写入、Job 或迁移**。保留失败 Release，不编辑旧说明触发生署，也不 Re-run。按 r15 改期规则核对当前现场与原执行历史后，发布负责人可用同一 `C`、新确认的 UTC 起止和下一未占用 Tag 启动新的正式发布。只读核对时 `v0.1.5` 尚无 Tag 或 Release。本轮未创建新 Tag/Release，未连接或写入 Azure，不宣称云端现场已复核。
- 已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829513413)。

#### 2026-12-18 11:58 +08:00：v0.1.5 失败定位：把早期历史误算为新增执行

- [运行 `50220301094/1`](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50220301094) 的 Release 候选检查成功，GitHub 读回 `aca-test-bootstrap` 已批准。实际恢复 job 于 `03:55:31Z` 开始只读准备，于 `03:55:59Z` 退出 1，错误为 `bootstrap_original_execution_history_incomplete`。受信脚本已通过审批、窗口及 Azure 登录并读到目标 Job；失败不是批准评论、窗口、Release 说明或 OIDC。上传恢复 artifact 和执行阶段均 `skipped`，此运行 artifact 数为 0。
- **根因由真实 ARM GET 和本机复现共同确认。** 以同一 API 版本 `2025-01-01` 读取目标 Job 执行列表，`value` 共 **6 条、无下一页**：原 `v0.1.3` 的成功 `preflight` 唯一且匹配原 run/attempt/commit，另外 5 条是更早的终态历史（12 月 14 日两次只读检查，12 月 1 日建库成功和两次连接前失败），并非本次新增执行。以同形无外部依赖的合成数据调用实际函数，成功复现 [`verify_original_preflight`](../../scripts/azure/aca_bootstrap.py#L482) 的 `bootstrap_original_execution_history_incomplete`；随后调用 [`assert_execution_history`](../../scripts/azure/aca_release.py#L419) 也复现 `migration_execution_history_changed`，因此只改入口判断会在首次写入前的后续门禁再失败。此前 Dev/Test 未把真实历史列表形状纳入发布验证。
- **现场与影响**：只读 ARM 核对 web 仍停止，仍有原 `49961704500` 的 `inspect`，无新恢复或日常水位；执行列表无本次 Job。恢复的首条写入仅在跳过的执行步骤中，因此本次没有写恢复检查点、启动新 Job、运行迁移或更新 App。另在本机用 Git archive 对比两份候选的固定镜像构建范围，63 项内容、类型和权限一致；这不是 ACR 或实际恢复成功的证据。
- **最小返工建议（待确认）**：删除“列表总数等于一或二”的现场假设，而不是删云端历史。只在一次性恢复路径对账当前 5 条已知早期终态记录的精确身份、状态和时间边界，与原成功预检及本次新执行分别核验；把同一完整历史核验用于只读准备、首次写入及后续 preflight/封门启动前检查。缺失分页、未知或新增执行、状态不符、时间不明、原回执缺失仍阻断；日常发布校验、当次预检和单次审批不变。需确认受影响的 r15 历史契约，再经 Dev 修复、真实列表形状回放和独立验证；在此之前不建议再发 Tag 或 Re-run。未修改产品代码、Azure 资源或信任，也未创建新 Release。
- 已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829687646)。

#### 2026-12-18 12:01 +08:00：历史检查简化返工输入核对

- 用户要求“不要验证的这么严格了，没有必要，请尽快实现”，明确希望简化此次历史检查。本轮沿用需求 r17、已批准设计 r15、`v0.1.5` 的真实失败及上节现场对账；不把 5 条早于原预检且已结束的旧记录当成新执行，不要求删除历史。
- **设计冲突，实施暂阻**：已批准 r15 §2 明确要求完整历史仅含原预检，封门前完整历史仅含原、新两条预检；用户已要求放宽，但尚未明确放宽后的判断规则。本次涉及迁移前安全门禁及恢复 artifact 契约，Dev 不能自行改写已批准设计或把“尽快实现”推定为对具体替代设计的批准。交 Architect 对历史契约作最小增量修订，并请人类批准具体边界；不重做无关设计。
- **建议的最小边界，供决定而非已获批准设计**：允许原预检开始以前已结束的历史执行；仍要求唯一匹配的原预检、完整列表和终态，并在准备后到封门前拦截新增或运行中的未知执行。保留停写、当前 MySQL preflight、迁移结果和单次审批；不要把“历史已结束”解释为任何未知写入均安全。历史时间不明、发生在原预检之后或已有额外写入时如何处理，需要 Architect 根据证据明确。
- **获准后的依赖有序实施清单**：① `aca_bootstrap.py` 修正原预检定位和恢复准备快照（AC-11a/13；用 6 条历史复现）；② 对照快照覆盖写入前与封门前调用链，保留日常发布行为及未知执行阻断（AC-03a/11a；故障注入）；③ 同步相关说明和开发测试，覆盖旧成功/失败、新增执行、运行中、缺页及结果未知；④ 执行现有发布/迁移测试并交独立 Test。无需重建镜像、改迁移 schema 或新增依赖。当前未更改产品代码、Azure、Git 或 Release。
- 已同步并读回 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7829738411)。

#### 2026-12-18 12:10 +08:00：按用户批准简化恢复 Job 历史判定

- **决定与输入**：用户明确批准“允许原预检前已结束的旧执行；拒绝原预检后新增的未知执行及仍在运行的未知执行”。沿用需求 r17、已批准设计 r15 §§0–4、v0.1.5 的真实 ARM 执行列表和上一节返工清单；此处记录用户批准的规则，不将其表述为 r15 原文。r15 §2 原有“历史仅含原/新预检”仍待 Architect 将本次批准正式纳入设计；实现虽可本机验证，但在设计记录复核前不据此宣称完整符合批准设计，也不创建新发布候选。
- **实施清单及结果**：
  1. `scripts/azure/aca_bootstrap.py`：从完整执行列表按原 run/attempt 的 preflight correlation 定位唯一原执行，验证其模板/回执并取 ARM `startTime` 作为历史边界；恢复准备、首次写检查点、后续 preflight 与 fence 启动前均用同一边界核验。
  2. `scripts/azure/aca_release.py`：通用历史校验新增可选 `allow_terminal_before`；仅在恢复流程显式提供边界时，才接受边界前且状态为终态的旧记录。仍拒绝不完整/分页列表、无效或重复 ID、边界后额外执行、非终态记录、缺失/无效时间及不成功的预期执行。默认不传边界，日常发布仍严格要求准确的预期执行集合。
  3. `tests/test_aca_release.py`：适配原预检返回的执行 ID 与时间边界；覆盖早期成功/失败历史放行，以及新增执行、运行中/时间无效历史、重复原预检和分页拒绝，并覆盖恢复调用链旧历史情形。
  4. `README.md`：更新一次性恢复路径的历史判定说明，保留其余发布、停写、审批及迁移门禁。
- **开发验证**：仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py tests\test_migrations.py`，退出 0：231 passed、5 skipped、57 warnings（Alembic `path_separator` 弃用警告）；5 项需专用 MySQL 的环境测试仍跳过，未改为通过。`git diff --check` 退出 0。使用清理 Azure、ARM、Actions、GitHub、MySQL 和数据库 URL 环境变量的本地进程；未连接云端、未运行数据库迁移。日志和内容哈希见 [本轮开发证据](../evidence/aca-cloud-deployment/dev-r15-history-20261218-1210/)。
- **内容与状态**：分支 `agents/aca-actions-existing-env`，基线 HEAD `9517949827f719d02263be3be91c8b57c3124143`，上述产品/测试/README 修改未提交；当前工作树还包含本任务此前已有的 design、Dev、Test 文档改动，均予保留。未修改 Azure/GitHub 配置，未提交、推送、创建 PR/Release、启动 Job、迁移或部署。
- **未完成及交接**：Test 既有独立回放替身仍按字符串接收 `verify_original_preflight` 结果，需由 Test 按其职责适配 tuple 接口并针对当前内容重建独立验证；5 项真实 MySQL 测试及真实云端/发布验证仍未执行。请 Architect 记录并核验用户批准对 r15 §2 的最小设计修订；在此之前仅交付本机开发验证结果，不宣称独立测试、云端恢复或发布完成。
- **Issue 同步**：已用 MCP 读取 #1 最新评论，当前最新为 ID `7829738411`。本次 MCP 工具集中未提供 `add_issue_comment` 或其他评论写入工具；未调用 `gh` 绕过既定路径，本轮阶段评论未同步，远程跟踪未完成。

#### 2026-12-18：按授权提交并打开受保护 PR #27

- 用户回复“直接执行！我已经都批准！”后，按原分支的受保护流程提交、推送修复并打开 [PR #27](https://github.com/JumpStarGroup/copilot_sandbox/pull/27)。核验 PR 的目标为 `main`，源提交为 `1634e876278f60cd8c980709c24562878241e1bf`，仍须独立审阅；首次核验时后端、Web CI 均在运行。未把此前未提交的角色文档纳入 PR。
- 最终候选使用 ARM `endTime` 证明旧执行确在原预检开始前结束；验证时间顺序，拒绝与原预检重叠、缺结束时间或缺原预检时间的记录。重新执行上述两份 pytest 文件：234 passed、5 skipped、57 warnings；三份 Python 文件编译及 `git diff --check` 通过。[当前候选证据](../evidence/aca-cloud-deployment/dev-r15-history-20261218-1231/)。
- 本次阶段更新已按既有备用授权通过 `gh` 追加到 [#1 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7830257455)。未改 Issue 正文、状态或标签。
- 合入后才可取得实际受信 SHA，并据此更新恢复 OIDC 的精确绑定，再通过第二个受保护 PR 切换正式入口。未修改入站信任或启动恢复；不得重跑 `v0.1.5`。设计归档与针对当前内容的独立复验仍未完成。

#### 2026-12-18 12:45 +08:00：PR #27 合入，恢复信任更新并提交 caller PR

- **合入与 CI**：[PR #27](https://github.com/JumpStarGroup/copilot_sandbox/pull/27) 已合并，merge commit 为 `f24f5041df938a295178e5de5be647b05e73e616`；该 SHA 的 `main` push CI [50226450807](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50226450807) 成功。更新前核对没有在途正式 Release。
- **恢复 OIDC**：仅原位更新 Azure 应用 `github-aca-test-bootstrap` 的 `aca-test-bootstrap-complete` 联合凭据 subject 至上述 SHA；读回 subject 精确匹配，issuer、audience 和其他 claims 保持不变。将 `aca-test-bootstrap` Environment 的同名 Secret 和 Variable 更新为同一 subject，Variable 精确读回；Secret 值不可由 GitHub 读回，只记录 Secret 存在和更新时间。此为配置读回，不等于真实 Actions OIDC 令牌交换；日常 `aca-test` 身份和信任未改。
- **caller PR**：仅将 `.github/workflows/aca-release.yml` 的固定 reusable workflow SHA 更新至 `f24f5041df938a295178e5de5be647b05e73e616`，提交 `7bac1dae1f18d2237ba18edee49164355821ef79` 并打开[受保护 PR #28](https://github.com/JumpStarGroup/copilot_sandbox/pull/28)。创建后状态 `OPEN`、`REVIEW_REQUIRED`；Backend checks 在运行、Web build 排队。仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py`：222 passed、39 warnings；`git diff --check` 通过。actionlint 本机未安装，未安装新工具；当前内容及日志见[候选证据](../evidence/aca-cloud-deployment/dev-r15-caller-20261218-1241/)。
- **边界**：PR #28 尚未获独立审核/CI，未合并；未实际触发 OIDC 令牌交换、Release、Job、迁移或部署。禁止重跑 `v0.1.5`。合入 PR #28 后还须核验新 `main` SHA 及其 CI，再由获授权发布负责人准备新的正式 Release、由独立 reviewer 审批。
- **Issue 同步**：已用 `gh` 追加并读回 [#1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7830528590)，记录 PR #27 合入、恢复信任读回和 PR #28 当前门禁；未修改正文、状态或标签。

#### 2026-12-18 12:59 +08:00：PR #28 合入并创建 v0.1.6

- [PR #28](https://github.com/JumpStarGroup/copilot_sandbox/pull/28) 已获批准并合入，merge SHA `81cee2a07c3ce3fad03a7862498e295b62c67a94`；`main` push CI [50228559701](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50228559701) 两项成功。
- 按新 SHA 创建并读回正式 Release [v0.1.6](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.6)，包含恢复历史规则修复，绑定 `81cee2a`；维护窗口 `2026-12-18T05:30:00Z` 至 `2026-12-18T10:30:00Z`。
- Release run [50229028661/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50229028661) 的只读候选 job 通过，恢复 job 正等待 `aca-test-bootstrap` Environment 独立 reviewer。2026-12-18 13:02 +08:00 核对时窗口尚未开启；reviewer 需在 13:30 +08:00 后批准一次并填写 `approve 50229028661/1`。目前无 Azure OIDC 令牌交换、Job、数据库迁移或 App 更新。
- 未重跑 `v0.1.5`。未改 Release 说明或维护窗口；恢复执行仍以实际独立审批为门禁。
- **Issue 同步**：已用 `gh` 追加并读回 [#1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7830818661)，记录 PR #28 合入、main CI、v0.1.6 创建及候选通过/等待独立审批；未改 Issue 正文、状态或标签。

#### 2026-12-18 13:15 +08:00：v0.1.6 窗口失败与真实历史字段复核

- [运行 50229028661/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50229028661) 的候选检查及独立 reviewer 审批通过；恢复准备于 `2026-12-18T05:04:09Z` 报 `maintenance_window_not_open`。本次 Release 由 Dev 创建时设置的窗口开始时间为 `05:30:00Z`；审批后实际执行早于开始时间。Dev 应承担窗口设置和沟通责任，不能归咎于审批评论。该失败发生在 `main()` 的 `plan.check_window()`，在实例化 Azure 客户端之前；恢复 artifact 上传和执行步骤均跳过，artifact 数为 0。该运行未申请 Azure OIDC token、写检查点、启动 Job、迁移或更新 App。
- **进一步发现真实历史不满足当前代码**：使用当前操作者对目标 Job 的 ARM API `2025-01-01` 只读查询，列表共 6 条且无分页；原 preflight 唯一且成功，另 5 条均为终态。两条 `2026-12-01` 的 `Failed` 执行有 `startTime` 但无 `endTime`；逐条 GET 结果也缺 `endTime`。当前 `assert_execution_history(..., allow_terminal_before=...)` 强制旧记录具备有效 `endTime`，因此即使解决窗口问题，现有已合并版本仍会在后续历史检查拒绝这两条记录。此前用带结束时间的合成夹具未覆盖真实缺字段形状，是 Dev 的验证缺口。
- 现场只读：四个 App 均为 `Stopped/Succeeded`，web tags 有原 `bootstrap-checkpoint`，无恢复或日常水位；查询到的 Job 执行总数仍为 6。未查询数据库、未触发 Job、未修改任何 Azure 资源。
- **下一步**：不要 Re-run v0.1.6，也不要仅调整窗口后直接发布新版本。请确认是否允许将“早于原预检开始且目前为终态、但 Azure 未返回结束时间的旧记录”也作为历史放行；这不能证明其在原预检开始前已经结束，属于对上次批准边界的进一步放宽。也可在能取得可靠历史终止时间时保留原边界。确认后 Dev 修复并针对真实缺字段场景验证，再按受保护流程更新受信 SHA、OIDC 与 caller。后续新 Release 的维护窗口和环境审批仍需分别确认。
- **Issue 同步**：已追加 [#1 失败及字段缺口评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7831092866)；未更改正文、状态或标签。

#### 2026-12-18 13:46 +08:00：获准兼容 Azure 未返回结束时间的历史

- **输入与实施清单（AC-03a/11a/13）**：用户在本对话回复“允许，请尽快处理！”，批准上一节所述例外。沿用需求 r17 与 r15 恢复流程；① 在 `aca_release.py` 的恢复专用历史分支，要求有效的开始时间严格早于原预检且状态为终态；只有 `endTime` 缺失或为 null 才跳过结束时间比较。已提供的结束时间仍必须有效且证明未重叠。无时间边界的严格路径、原/新预检校验及发布门禁不变。② 在 `test_aca_release.py` 验证缺字段和 null、无效结束时间和重叠，并以五条旧历史（两条失败缺结束时间）回放至封门启动。③ 同步使用说明并验证真实列表。
- **验证**：仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py tests\test_migrations.py`，退出 0：236 通过、5 项专用 MySQL 测试跳过、57 条既有警告。Azure ARM `2025-01-01` 只读 GET 的 6 条实际记录（2 条无结束时间），仅投影 ID、状态和时间，在本机调用新历史校验通过；同一列表在默认严格模式仍被拒绝。这不是实际恢复运行。`git diff --check` 通过。[证据](../evidence/aca-cloud-deployment/dev-r15-missing-end-20261218-1346/)。
- **状态**：分支 `agents/aca-actions-existing-env`，基线 `7bac1da`，当前 `origin/main` 为 `81cee2a`；修复尚未提交。不重跑 v0.1.6；待独立复验后按授权走受保护合入、OIDC 精确绑定、caller 切换和新 `main` CI，再准备新 Release。没有写 Azure、启动 Job、迁移或创建 Release。
- **Issue 同步**：已发布并读回 [#1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7831599478)。
- **13:54 授权后的提交与 PR**：仅提交通过验证的 README、发布脚本和开发侧测试，保留角色文档本机改动。提交 `92163c54d8a0f7dcdfbcdffc82aeeac6a849726a` 已推送至原分支并打开[受保护 PR #29](https://github.com/JumpStarGroup/copilot_sandbox/pull/29)；创建后核对 head 匹配、目标 `main` 受保护且需独立审核。提交前测试证据哈希匹配、两份 Python 文件编译及 `git diff --check` 通过。未合并、改 OIDC 或发布。
- **PR 同步**：已发布并读回 [#1 PR 评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7831734049)，当时后端和 Web CI 均在运行。

#### 2026-12-18 14:10 +08:00：PR #29 获准合并并通过 main CI

- 用户确认批准合并后，按仓库近期的 merge commit 方式合并 [PR #29](https://github.com/JumpStarGroup/copilot_sandbox/pull/29)。GitHub 读回 PR 为 `MERGED`，合并提交 `f5b1a3429a5a9d4049471d213d351283f378a577`，`main` 精确指向该 SHA。
- 合并后的 main push 工作流 [50237913868](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50237913868) 完成成功；`Backend checks` 与 `Web build` 均成功。
- 本机仍在 `agents/aca-actions-existing-env`，HEAD 为 PR head `92163c54d8a0f7dcdfbcdffc82aeeac6a849726a`；本任务的设计、Dev、Test 文档改动均保留在工作树，未提交或推送。
- **尚未完成的门禁**：合并和 CI 不等于独立 Test 对本次缺失 `endTime` 变更复验，也不代替 Architect 将用户批准的历史判定例外纳入设计记录。未更新 Entra 联合凭据、GitHub Environment、caller；未创建新 Release，未申请 OIDC token、启动 Job/App、迁移或写入数据库。需先完成相应角色复核及授权，再按既定顺序更新恢复专用信任并通过独立 caller PR。
- **Issue 同步**：当前可用 GitHub MCP 工具没有评论写入能力；未以 `gh` 绕过项目规定的 MCP 路径。本轮合并及 CI 阶段评论待同步。

#### 2026-12-18 14:19 +08:00：合并后 OIDC 现状只读核验

- `az account show` 返回当前 Azure CLI 会话 `Enabled`。只读定位到唯一专用应用 `github-aca-test-bootstrap`；其 `aca-test-bootstrap-complete` 联合凭据仍绑定旧 SHA `f24f5041df938a295178e5de5be647b05e73e616`，issuer/audience 保持既有值；未改动仍绑定旧 `b2cb0e73...` 的 `aca-test-prepare`。
- GitHub `aca-test-bootstrap` Environment 的 `ACA_RELEASE_OIDC_SUBJECT` Variable 仍绑定 `f24f5041...`；同名 Secret 只读元数据显示存在、更新时间为 `2026-12-18T04:46:34Z`，未读取 Secret 值。近 10 条 Actions 运行中无进行中的发布；失败的 `v0.1.6` 保留，未创建新 Release。
- 读回结果及命令摘要保存在[核验证据](../evidence/aca-cloud-deployment/dev-r15-postmerge-trust-20261218-1419/validation.txt)。此次仅只读核验，未改 Azure/GitHub 配置或申请 OIDC token。
- **停止于变更前门禁**：新 `main` SHA `f5b1a3429a5a9d4049471d213d351283f378a577` 的合并 CI 已通过，但当前获批设计 r15 仍规定严格完整历史检查，尚未记录用户批准的缺少 `endTime` 例外；当前 Test 报告也早于该代码修复，未独立复验。按设计和角色边界，在 Architect 完成设计修订、Test 独立验证前，不更新恢复信任、不切 caller、不创建 Release 或部署。
- **Issue 同步**：MCP 目前无评论写入工具；未用 `gh` 绕过既定路径，本次只读核验评论待同步。

#### 2026-12-18：r15.1 独立验证后准备恢复专用信任与 caller

- 用户要求尽快发布；输入为[设计 r15.1](../design/design-aca-cloud-deployment.md#r15-1-recovery-job-history)已补记的用户批准例外，以及[Test 独立复验](../testing/test-aca-cloud-deployment.md#r151-恢复-job-历史独立复验2026-12-18)：本地发布/迁移门禁 236 通过、5 项专用 MySQL 跳过，独立回放 34 通过。`main` 受信 SHA `B=f5b1a3429a5a9d4049471d213d351283f378a577`，其合并后 Backend/Web CI 均成功；不将上述结果当作真实云端发布或业务接受。
- **配置写入前核对**：Azure 订阅 Enabled；恢复专用应用的 `aca-test-bootstrap-complete` 凭据和 GitHub 恢复 Environment Variable 均仍固定旧 `f24f5041...`，同名 Secret 存在。仓库 OIDC 模板仍包含不可变 repo、context、event_name、job_workflow_ref；恢复 Environment 仍具名审核、防自批、防管理员绕过和分支策略。最近 30 条运行无在途 Release，`v0.1.6` 仍为失败的正式 Release。
- **精确更新及读回**：仅原位更新恢复凭据 subject 至 `B`，凭据 ID、issuer、唯一 audience 保持不变；更新 `aca-test-bootstrap` 同名 Environment Variable，读回全文与 Entra 完全一致；通过不带换行的标准输入更新同名 Secret，GitHub 只能读回其存在和 `2026-12-18T06:43:52Z` 的更新时间，**不能读取 Secret 值或据此宣称实际 OIDC 交换成功**。未碰日常 `aca-test` 身份、审批规则、RBAC 或其他 Secrets。
- **caller 实施与验证**：只将 `.github/workflows/aca-release.yml` 的唯一受信引用从 `f24f5041...` 改为 `B`；`published` 触发、权限及工作区等逐名 Secret 映射不变。本机清除数据库、Azure/GitHub 发布变量运行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py`，退出 0：**224 passed、39 条既有 Alembic 警告**。`git diff --check` 和暂存文件检查通过；[本轮配置与验证记录](../evidence/aca-cloud-deployment/dev-r15-caller-20261218/validation.txt)。
- 只暂存该 caller 文件，提交 `5bea0a1d718d7a2e722d12597fd3555dadc2b45a` 并非强制推送到同一任务分支；[PR #30](https://github.com/JumpStarGroup/copilot_sandbox/pull/30) 目标为受保护 `main`，只有 caller 文件的 1 行替换。首次读回 PR 为 `OPEN`、可合并，Web build 成功、Backend checks 仍在运行（[运行 50242480250](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50242480250)）。未获独立审核或合入；不能把本分支提交当作正式发布候选 `C`。
- 应用户发布准备请求建立[暂定 v0.1.7 清单](../releases/release-v0.1.7.md)；查询时 Tag 未占用。新维护窗口、现场对账、独立 reviewer 审批、Test 发布双证据审核与业务接受仍待确认。**未创建新 Release，未申请 OIDC 令牌、启动 Job/App、迁移或部署；不得重跑 v0.1.6。** Issue #1 本轮评论仍因 MCP 无评论写入工具而待同步。
- **14:48 读回**：[PR #30 CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50242480250) 两项均成功且与 head `5bea0a1` 匹配；PR 仍 `OPEN`，尚无独立审核。需 reviewer 批准并通过受保护路径合并；只有合入后的 `main` push CI 成功才可取得 `C` 并创建新正式 Release。
- **14:52 后复核**：用户确认北京时间 14:15–19:15；GitHub 随后读回 [PR #30](https://github.com/JumpStarGroup/copilot_sandbox/pull/30) 已合并，`main` 为 `C=213b5986b6fa598911130dfea4b29b642e903db8`，[main CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50243606177) 两项通过。`v0.1.6` 的恢复执行步骤跳过，四 App 仍停止，迁移 Job CLI 仍列出原六条终态；实际读回及待确认的现场隔离、业务接受、发布审核与当次审批见 [v0.1.7 清单](../releases/release-v0.1.7.md)。未创建 Tag 或 Release，未写入 Azure 或数据库；Issue #1 无 MCP 评论写入能力，未同步。
- **14:57 后发起 Release**：用户明确授权后创建 [v0.1.7](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.7)，读回正式、不可变，Tag 精确指向 `C`，说明包含已确认的 UTC 窗口。新 [Actions 50244236678/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50244236678) 只读候选检查已成功，恢复 job 等待 `aca-test-bootstrap`。本轮没有代批或写入 Azure/数据库。审批前仍须按[发布清单](../releases/release-v0.1.7.md)确认现场与审核；Issue #1 评论仍未同步。

#### 2026-12-18 15:30 后：v0.1.7 恢复失败，对账与返工

- **输入与现场**：用户报告 [Actions 50244236678/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50244236678) 失败。沿用需求 r17、已批准 r15/r15.1 和本机独立测试报告。恢复准备与 artifact 上传成功，执行阶段报告 `recovery_complete/TypeError`，没有堆栈。只读 ARM 结果显示恢复检查点 `update-api`，原 `inspect` 保留；四 App 均 `Stopped`，API 已有 `r50244236678-a1` 新 revision 和新 backend digest，worker/web 仍为旧 revision；不得以运行失败推定无副作用。
- 三个本次迁移 Job 的 ARM 执行模板与状态分别为 `preflight`、`bootstrap`、`upgrade`，均 `Succeeded`。代码只有在校验前一阶段回执后才推进到下一检查点，`update-api` 表明执行曾通过升级回执校验；但当前数据库 schema、门闩和其他写入者未直接复核，不能把状态或回执等同于当前数据库现场。不要 Re-run、新发恢复 Release、清除检查点或启动旧版本。
- **定位与实施清单（AC-03a/11a/13）**：① 只读 API 真实响应的 ingress `additionalPortMappings` 是 `null`，以该响应调用真实 `Azure.app("api")` 复现 `TypeError: 'NoneType' object is not iterable`；该错误与 Actions 的阶段/类型及 `update-api` 现场一致，日志未暴露堆栈，尚不能仅据此排除其他异常。② 在现有 `Azure.app` 接受 `null` 表示无附加端口，但继续拒绝外网映射或非列表/畸形数据，维护 API/web 两条路径及正常缺省语义；补充定向正反例。③ 执行开发回归与只读真实响应回放；保存证据并交独立 Test。④ 已进入迁移后的部分更新状态不符合 r15 的无副作用改期条件，须由 Architect 设计带检查点和实际库对账的一次性安全续接，并取得人类批准；本轮不据修复代码或 CI 推定可以继续部署。
- Issue #1 跟踪获准，但当前可用 MCP 缺评论写工具，阶段同步待完成；未改 Issue 正文、未重复发 Release、未进行云端写入。
- **本地修复与验证**：`scripts/azure/aca_release.py` 的 API/web ingress 校验将 Azure 返回的 `additionalPortMappings: null` 视为无附加端口；列表仍须每项为明确 `external=false` 的对象，外网端口、对象、布尔值或列表内畸形项明确拒绝。`tests/test_aca_release.py` 新增 API/web 共 16 个正反例；`README.md` 同步 Azure 响应约定。真实 API 只读响应在修复前复现 `TypeError`、修复后通过该校验；Actions 原日志无堆栈，不能宣称已独立证明线上异常的调用行。
- 在 Windows Python 3.12.10、仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，移除外部 DB、Azure 和 GitHub 发布环境变量，退出 0：**252 passed、5 skipped、57 warnings**；5 项专用 MySQL 未运行，57 条为既有 Alembic 警告。语法编译和 `git diff --check` 均通过；[最终测试日志](../evidence/aca-cloud-deployment/dev-v017-null-ports-20261218/pytest-final.txt)、[内容指纹](../evidence/aca-cloud-deployment/dev-v017-null-ports-20261218/candidate.txt)、[只读现场摘要](../evidence/aca-cloud-deployment/dev-v017-null-ports-20261218/reconciliation.txt)已保存。变更尚未提交或推送；保留三份既有角色文档及发布清单。
- **下一步**：请 `SDLCRole_Test` 独立验证当前内容；请 `SDLCRole_Architect` 针对已经执行 upgrade、检查点为 `update-api` 的现场设计受控续接及对账，再由人类批准。不得以局部修复、本地测试、Job 终态或已有审批直接重试／启动，亦不能将其当作发布成功。未执行新云端写入、数据库读取或迁移。

#### 2026-12-18 15:52 +08:00：按获批 r16 实施一次性现场续接

- **输入核对**：任务 `aca-cloud-deployment` / #1，分支 `agents/aca-actions-existing-env`，HEAD `5bea0a1d718d7a2e722d12597fd3555dadc2b45a`。需求 [r17](../requirements/req-aca-cloud-deployment.md) AC-03a/07a/08a/09/10a/10b/11a/12/13；[r16](../design/design-aca-cloud-deployment.md#r16-v017-continuation) 已由用户于 2026-12-18 15:50:52 +08:00 批准，范围仅为 v0.1.7 `update-api` 现场的一次性续接。保留工作树已有未提交文件；null 端口修复及其开发测试是前序 Dev 工作，不以其旧验证代替本轮验证。用户未授权提交、推送、PR、GitHub/Azure 配置变更、Release、Environment 审批、数据库访问或现场执行。
- **依赖有序实施清单（计划）**：
  1. `scripts/azure/aca_bootstrap.py`、`tests/test_aca_release.py`：新增独立续接标记/协议，只接收精确绑定的旧检查点、v0.1.7 run/attempt、恢复 artifact 和三条迁移执行；验证原始预检/镜像证据、当前 API 已配置 revision，先使用旧 owner 作一次只读 inspect，再从 API start 按 worker→keepalive→web 恢复并最后 reopen。所有未知状态及重复运行失败关闭；不调用 upgrade。AC-03a/10a/10b/11a/13；通过故障注入断言不发生前置写入或跨阶段重放。
  2. `backend/cloud_release.py`：检查是否需要改动续接命令。现有 `inspect`/`reopen` 已按 correlation 中 run 与 SHA 验证 gate owner；续接脚本固定使用旧 owner/correlation，不扩展后端命令或日常语义，故本轮不改 backend。
  3. `.github/workflows/aca-bootstrap-trusted.yml`、`scripts/azure/aca_bootstrap.py`：提供只接受正式递增 Release 和唯一 continuation 标记的一次性受信入口；保留当前 caller 固定 SHA，直至受保护信任更新另获授权。AC-07a/08a/09/11a/13；静态校验候选阶段无 Azure/OIDC 写权限、审批前无 Azure 身份、Environment 串行与 artifact 绑定。
  4. `README.md`、本记录：说明本机实现边界、开发验证、未验证环境条件及 Test 专项；不把实现写成发布/恢复已完成。运行发布/迁移门禁、静态工作流/语法检查及 `git diff --check`，保存本轮证据后交 SDLCRole_Test。
- **现场约束**：真实 schema、gate owner、idle/in-flight、外部写入者隔离与 Azure revision 仍未知。代码实现和本机合成测试不能替代 DBA/环境负责人核验；未运行新的恢复 Release、Job、迁移或 App 操作。
- **实现与逐文件变更**：
  - `scripts/azure/aca_bootstrap.py`：新增独立 continuation 检查点和单向状态转换；固定校验旧 v0.1.7 Release/tag/run、恢复 artifact、三条成功 Job 的模板/命令/回执、原恢复检查点及旧 API revision/template 投影。新入口先使用旧 owner 执行一次 `inspect`，写独立 artifact/checkpoint 后启动原 API revision，再按 worker → keepalive → web 更新，最终以旧 owner `reopen`；成功核验后才写 continuation `verified` 和新日常水位。旧检查点值保留；未知/重复状态失败关闭，不调用 `upgrade`。
  - `.github/workflows/aca-bootstrap-trusted.yml`：增加仅匹配正式 Release continuation mode 的受保护串行 Job，分成 inspect/artifact 与 complete 两步，传递并复核 inspect execution ID；原 recovery 路径和当前 caller pin 保持不变。
  - `scripts/azure/aca_release.py`：`ready()` 增加可选精确 revision 条件，以确认 API 使用已存在的指定 revision；其他调用保持原行为。`backend/cloud_release.py` 和迁移文件无需改动，旧 correlation 已实施 owner 校验。
  - `tests/test_aca_release.py`：增加 Release marker/attestation、检查点格式和不可重放写入、旧三条 Job 精确回执、API revision 保留、恢复顺序、未知状态停止及“不再 upgrade”场景；没有移除或放宽既有断言。
  - `README.md`：增加现场限制、非敏感 DBA/旁路隔离证据要求、一次性 Release 标记、恢复步骤及未激活/非部署授权说明。
- **开发验证**：仓库根执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出码 0，**273 passed、5 skipped、57 warnings**，15.65 秒。5 项均要求专用空 MySQL 数据库，按本任务边界未连接数据库；57 条为既有 Alembic `path_separator` 弃用警告。日志：[聚焦测试](../evidence/aca-cloud-deployment/dev-r16-continuation-20261218/pytest-focused.txt)。
- `scripts/azure/aca_bootstrap.py`、`scripts/azure/aca_release.py`、`tests/test_aca_release.py` Python 内存编译通过；`.github/workflows/aca-bootstrap-trusted.yml` 以 PyYAML 解析通过，确认根结构和 3 个 jobs；`git diff --check` 通过。PyYAML 仅安装在本机 `.venv` 用于补足缺失的 YAML 解析器，未修改依赖清单。首次解析因缺少 PyYAML 失败的记录保留在[初次静态检查](../evidence/aca-cloud-deployment/dev-r16-continuation-20261218/static-checks.txt)，替代解析通过的结果见[最终静态检查](../evidence/aca-cloud-deployment/dev-r16-continuation-20261218/static-checks-final.txt)；[差异检查](../evidence/aca-cloud-deployment/dev-r16-continuation-20261218/diff-check.txt)。
- **限制与交接**：这些是 Dev 本地合成/静态验证，不是独立 Test、真实数据库或 Azure 验证。DBA 对实际 schema/gate/idle 与旁路写入者隔离的证据仍须由具权限人员核验并由 Environment reviewer 独立审阅；代码只拒绝缺失/占位 Release 说明，不会把文字本身当成 DB 查询结果。现有 caller 仍固定旧受信 SHA，新受信 SHA 与 caller 切换需要另行授权；本机实现未激活。真实 Release、审批、Azure Job/App、数据库访问、提交和推送均未执行。请 `SDLCRole_Test` 独立验证当前内容后再交环境授权决策。
- **Issue 阶段同步**：按授权在 #1 发布实现与实际验证摘要，已读回确认评论 [7834487801](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7834487801)。评论未修改 Issue 正文、状态或标签。

#### 2026-12-18：QA-R16-01 返工输入与实施清单

- 用户要求立即修复[独立 Test 阻塞问题](../testing/test-aca-cloud-deployment.md)，沿用已确认需求 r17、已批准设计 r16 和当前分支，不改既有批准或操作实际环境。
- 先在续接专用历史检查中核验每条执行的完整参数：已有固定 inspect/reopen correlation 只能是本次明确绑定的 execution；缺少模板、参数或无法确认时停止。该检查应覆盖 inspect 发起前、后续状态边界及 reopen 前，不改变其他恢复路径既有历史兼容规则。AC-11a/13。
- 然后增加合成测试，验证两种固定 correlation 的旧执行、缺失证据及正常/已绑定执行；重跑发布和迁移门禁、静态检查，保留失败证据，再交 Test 独立复测。真实 DBA/隔离、受保护合入与环境发布审批仍须分别完成。
- **修复**：续接专用 `assert_continuation_history()` 对完整执行清单逐条按 ID 读取模板，检查所有容器命令/参数中的固定 inspect 和 reopen correlation；除本轮明确绑定的 execution 外一律拒绝，缺少模板、命令、参数、无法完整枚举或身份不符也拒绝。首次 inspect 前、首次续接检查点写入前及各阶段边界重查；reopen 启动还将精确执行集合交给原 Job 启动检查。普通 r15.1 历史判断及日常路径不变。读取与 Job 启动并非原子锁，仍需持续隔离旁路操作者。
- **测试变更**：为旧 inspect/reopen、参数中嵌入 correlation、已绑定 execution、重复 execution、缺模板/参数、空命令、分页不完整增加开发测试；合成 `continuation_prepare()` 验证旧 correlation 导致零 Job，另一场景验证 inspect 后发现重复时零检查点。没有删除或弱化原有断言。新增直接相关说明至 README；不修改独立 Test 报告或旧失败证据。
- **开发验证**：Windows 仓库根 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出 0，**287 passed、5 skipped、57 warnings**，13.95 秒，[日志](../evidence/aca-cloud-deployment/dev-r16-qa01-20261218-1635/pytest-final.txt)。5 项专用 MySQL 未运行，不计通过；57 条为既有 Alembic 弃用警告。Python 内存编译及 workflow YAML 解析退出 0，见[静态结果](../evidence/aca-cloud-deployment/dev-r16-qa01-20261218-1635/static-final.txt)。中间版本 [284 passed](../evidence/aca-cloud-deployment/dev-r16-qa01-20261218-1635/pytest-focused.txt) 不能代替最终版本验证。
- **未决与交接**：该修复仍须 `SDLCRole_Test` 独立复测；实际历史记录能否提供完整模板/命令/参数尚未验证，缺失时会阻塞而非猜测。未访问 Azure、MySQL 或执行 Job/App、Release；DBA/外部写入隔离和当次环境审批仍是执行前提。当前 caller 仍固定旧 SHA；提交、推送、PR 和信任/入口切换须另行授权。
- **Issue 同步未完成**：已读取 #1 最新 Dev 评论；当前 GitHub MCP 搜索 `add_issue_comment` 返回 0 个工具，按项目工作流未擅自改用备用写入路径。修复与测试结果先保存在本机，不称远程已同步。

#### 2026-12-18 17:27 +08:00：PR #31 合并后续接准备

- **受信版本 B2**：[PR #31](https://github.com/JumpStarGroup/copilot_sandbox/pull/31) 已合入 `main`，实际提交 `d321986768d118087940ebb4f3bb66d30ccef840`；GitHub API 读回它与已独立复测的 `7093377a3c122099bb36d68bf3dd070a380fe2c5` 的 Git tree 相同。适用 [r16 §2](../design/design-aca-cloud-deployment.md#r16-v017-continuation)，AC-03a/07a/08a/09/13。
- **发布前只读检查**：对 `v0.1.3`、`v0.1.7` 和与 B2 同树的已审 commit 按实际构建范围运行 `git archive`，63 项的路径、权限与内容一致。此结果不代替最终 caller 候选 C2 的验核。原恢复 artifact `17204141839` 元数据表明未过期，未下载或验证内容；`v0.1.8` Tag 查询无匹配，未保留或创建版本。
- **窗口已不足**：本轮 17:27 时距原截止 19:15 约 108 分钟，少于 r16 准备入口所需的 135 分钟；原窗口最晚 17:00 进入准备，旧窗口与审批不复用。即使 CI 通过也不发起 Release。
- **待办顺序与授权**：核对 [B2 的 main CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50266255648)，获准后配置并读回 `aca-test-bootstrap` 对 B2 的精确 OIDC 绑定，再以独立受保护 PR 固定唯一 caller（仍指旧 SHA）；合入后核对 C2 的 main CI 与构建归档。发布仍须新的足额窗口、人类接受与 Test 审核、DBA 只读证据和持续旁路隔离、明确的 Release 执行许可及当次独立 Environment 审批。没有修改 OIDC、caller、Release、Azure 或数据库，没有运行 Job 或重跑旧发布。此条尚未同步 Issue，当前 MCP 未提供评论写入工具。

#### 2026-12-18 17:29 后：新窗口、caller PR 与现场执行名缺陷

- 用户确认北京时间即刻至 22:00（截止 UTC `14:00:00Z`）。按 r16，最迟北京时间 19:45 进入准备、20:35 进入首次后续写入，仍须留足评审和调度。B2 的 [main CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50266255648) 两项通过。已原位将恢复专用 Entra 凭据及 `aca-test-bootstrap` 的同名 OIDC Variable/Secret 绑定到 B2：凭据与 Variable 精确读回，Secret `09:31:06Z` 更新元数据读回，值不可读取。另一凭据、日常身份、RBAC 和审批规则未改；未验证 runner 令牌交换。
- caller 单文件提交 `4d030cc7ffd25f8cf84c0d01c673992c33009d5a` 开为 [PR #32](https://github.com/JumpStarGroup/copilot_sandbox/pull/32)。静态 YAML 检查只变更固定 SHA，发布触发、权限与 13 个逐名 Secret 映射不变。**现场核验后该 PR 不得合并**：它指向存在下述缺陷的 B2，CI 不能证明现场可运行。
- **现场阻塞（AC-11a/13）**：只读 ARM 看到四 App 均停止、API 保留预期 revision，web 只有两份旧检查点，原恢复 ZIP 的 SHA-256 和压缩完整性通过。迁移 Job 的 9 条终态记录均有命令与参数；但实际执行全名为 `job-sandbox-first-migration-{si4fhsr,lqbrerq,6mlivhs}`，仅使用 `si4fhsr` 查询得到 `ContainerAppJobsExecutionNotFound`。B2 的三个短名在严格执行历史校验时无法匹配，不能用于启动续接。
- **本地最小修复**：使用该事故的三个确切全名，供 ARM 身份、日志回执及续接清单共同使用；不接受短名/后缀模糊匹配，不更改数据库门闩、审批、窗口或既有恢复路径。开发测试改用独立的真实全名 fixture、保留严格历史与回执校验，新增短名拒绝例。修复前定向用例 3 failed、1 passed；修复后 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py` 退出 0，288 passed、5 专用 MySQL skipped、57 既有 warnings。用现有校验器和仅 GET 的 ARM 适配重新核对真实历史，9 条执行、原始预检及三个失败 run 关联执行都精确匹配，无旧 inspect/reopen correlation；该快照不代表 runner 权限、DBA 核验或旁路隔离已通过。
- **下一道门禁**：停止 #32 的 B2 入口切换；本地修复须独立复核并经受保护合入，取得修复后的受信 SHA 和 main CI，再按相同范围重绑恢复专用 OIDC 并提交新的 caller 审核。未创建 Release、未连接数据库、未启动 Job/App、未改任何检查点；继续禁止重跑 v0.1.7。当前 MCP 无评论写入工具，本轮新增状态未同步 Issue。

#### 2026-12-18 17:38 后：修复 PR 已替换旧 caller PR

- 用户明确授权关闭 #32 并在同一任务分支提交仅含执行名修复的受保护 PR。[PR #32](https://github.com/JumpStarGroup/copilot_sandbox/pull/32) 已关闭、未合并，未删除分支。提交 `d2df62d748a348c33a78530ffcf73663d93ab0a5` 已非强制推送；[PR #33](https://github.com/JumpStarGroup/copilot_sandbox/pull/33) 相对 `main` 仅包含修复、回归用例与 README，caller 与 `main` 完全一致，本地 Dev 记录未暂存。
- Python 内存编译、`git diff --check` 及同一聚焦 pytest 复跑均退出 0（288 passed、5 专用 MySQL skipped、57 既有 warnings）。远程读回 #33 `OPEN/REVIEW_REQUIRED`，[PR CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50268220726) 初查两项排队；不是新的独立 Test 结论或发布准入。
- 待独立 Test 复核、受保护合入和实际合并 SHA 的 main CI 通过后，才能重绑 OIDC 并另行切换 caller。本轮未触碰 Azure/OIDC/数据库、未创建 Release、未重跑 v0.1.7；Issue 增量同步仍待可用的 MCP 写入工具。

#### 2026-12-18 17:49 后：#33 合并、B3 信任与 caller PR #34

- **修复合入和 main CI**：[PR #33](https://github.com/JumpStarGroup/copilot_sandbox/pull/33) 经独立 reviewer `JumpXStar` 批准后合并；B3=`f6aee631361ec277488515725e500d233d3bd6d8`，与 PR head tree 一致。[Main push CI run 50269901775](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50269901775) 的 Backend checks、Web build 均通过。另行的 `SDLCRole_Test` 独立报告尚未更新。
- **信任切换**：按已核验的 immutable repo ID subject，仅更新恢复专用 Entra 联合凭据和 `aca-test-bootstrap` 的 `ACA_RELEASE_OIDC_SUBJECT` Variable/Secret 到 B3；Entra 全量凭据集、Variable 与 Secret 更新元数据读回一致。Secret 值不可读取，未用 runner 获取 OIDC token；日常 `aca-test` 绑定、其他联合凭据、RBAC 和 Environment 审批策略未改。
- **构件和现场**：以原 `v0.1.3`、`v0.1.7` 和 B3 比较构建范围归档的路径/权限/内容仍一致；原恢复 artifact ZIP 的实际 SHA-256 精确匹配记录摘要且 ZIP 完整。只读 ARM 快照中 9 条历史 Job 完整，现有校验器已匹配原预检与三个完整执行名，未发现旧 inspect/reopen correlation；四 App 均停止，API revision 正确，未写入 App/Job/tag。没有 DBA 的 SQL 只读核验和环境负责人旁路写入隔离证明，故现场数据库 idle/结构/隔离仍未验证。
- **Caller 阶段**：唯一 caller SHA 更新提交 `dbe717a9aaaf53f304bc8dabeb9a4a34d710242f`，已开 [PR #34](https://github.com/JumpStarGroup/copilot_sandbox/pull/34)。PR 相对 B3 仅变更 `.github/workflows/aca-release.yml` 的受信 SHA；静态比较确认 `published` 触发、权限、concurrency、Environment 审批和 13 项 secret 映射不变。[PR CI run 50270662926](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50270662926) 的 Backend checks、Web build 均通过；PR 仍 `OPEN/REVIEW_REQUIRED`，未合并。
- **发布窗口与边界**：用户确认本次可更新窗口至北京时间 22:00（UTC `14:00:00Z`）；r16 要求最迟 19:45 开始准备、20:35 前首次后续写入。尚未创建 `v0.1.8` 或其他 Release，未启动 Azure Job/App、未访问 MySQL、未重跑 v0.1.7。PR #34 合入与 main CI、候选归档、实际 DBA/隔离证据和本次 Environment 独立审批仍是必要前置；未将窗口授权视为对这些证据的替代。
- **Issue**：已获准跟踪 #1；将在阶段事实保存后追加评论。当前 GitHub MCP 实例没有评论写入工具，使用已验证的 `gh issue comment` 等效路径。

#### 2026-12-18 17:59 后：caller PR #34 合入

- [PR #34](https://github.com/JumpStarGroup/copilot_sandbox/pull/34) 经独立 reviewer `JumpXStar` 批准后合入；候选 `C4=5f37a223bee9190e35126ae62b3bd2b1bd8dbced`，其 [main push CI run 50271379268](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50271379268) 的 Backend checks、Web build 均通过。`main` 唯一 `published` caller 现在固定调用 B3=`f6aee631361ec277488515725e500d233d3bd6d8`；恢复 Environment 和 Entra 专用联合凭据仍绑定 B3。
- 以最终 C4 再次核对 v0.1.3、v0.1.7、B3 的应用构建归档：63 项路径、权限与文件摘要完全一致。此为源码归档等价证据，不验证任何云端镜像或数据库状态。
- 发布条件仍缺获准 DBA 的只读记录（目标 schema、旧 owner 的 fenced gate、无 work inflight、应用级 idle 及实际结构核验）和环境负责人对所有旁路写入者持续隔离的证据；另需当次 `aca-test-bootstrap` 独立审批与部署后验证。不得以 ARM Job 历史、停止状态或既有批准替代。没有这些材料不创建正式 Release，不触发 continuation Job。
- 用户已确认维护时间至 22:00；按 r16 至少留 135 分钟准备及 85 分钟执行，必须在 19:45 前进入准备、20:35 前开始首次后续写操作，并保留排队余量。当前仍未创建 v0.1.8、未连接 MySQL、未启动 App/Job、未重跑 v0.1.7。
- **18:06 +08:00 复核**：用户要求在今晚 22:00 前立即更新。远端仍为 C4、main push CI 成功，无新正式 Release 或在途 Release；Issue #1 及现有阶段记录未见新增 DBA、旁路隔离或独立 Test 发布审核材料。本轮不将窗口和执行指示视为现场核验或独立审批。v0.1.7 已执行过迁移并到达 `update-api`，不适用“无副作用改期”；仍仅允许证据齐备后的 r16 一次性续接。未发 Release，未访问或修改 Azure/MySQL。
- **18:07 +08:00 发布授权**：用户明确要求发布并回复“都确认”。已记录用户的执行授权，不重复索取；现有 Issue 和独立报告中仍未找到可引用的 DBA 只读核验、持续隔离及覆盖当前候选的独立发布审核记录。等待记录位置或非敏感证据标识，不将用户授权写成核验结果；未创建 v0.1.8 或启动续接。
- **18:08 +08:00**：用户要求不等待本次独立测试报告并立即发 Release。此请求不提供 DBA 只读核验或旁路写入持续隔离证据，也不是当次 Environment 独立审批。现场条件仍未证实，不发正式 Release、不启动续接。

#### 2026-12-21 10:23 +08:00：通过 ACA 核验数据库的交接问题

- **问题与授权**：用户授权在今天 13:00 前通过 ACA 检查数据库，核验后发布 v0.1.8；若无法完成，要求写交接问题。当前用户确认的维护窗口为北京时间 2026-12-21 10:22 至 13:00（UTC `2026-12-21T02:22:00Z` 至 `2026-12-21T05:00:00Z`）；r16 要求最迟 10:45 进入准备、11:35 首次后续写入，排队另留余量。仅授权本任务目标与只读检查，不代表已获得 DBA 查询结果或本次独立审批。
- **本轮只读结果**：10:24–10:25 在已核对的目标订阅与资源组，通过 `az rest --method get` 和本地 `assert_continuation_history` 检查原迁移 Job；9 条执行匹配原预检与三个事件执行，未发现旧续接 inspect/reopen correlation。四 App 的 ARM `runningStatus` 均为 `Stopped`，API 当前最新 revision 与事故 revision 相符，web 仅见两份旧检查点键；本轮未核验副本数、完整 App 投影、数据库数据或外部写入者。原 recovery artifact 元数据未过期且摘要与设计记录一致；C4 main CI 两项成功，未见 v0.1.8 tag 或在途 Release。这些均为时间点快照，执行前必须重查。
- **具体阻塞**：现有 `backend.cloud_release inspect` 只能检查目标 schema 子集和门闩，不检查 `inflight` 或 `idle`，也不覆盖全部结构；批准的唯一续接 inspect 只能在新 Release 的 Environment 审批后执行一次。当前 ACA 原迁移 Job 默认命令是 `python -m backend.cloud_first migrate`，**不是只读命令**；直接启动原 Job 既可能执行迁移，也会新增历史执行，违反 r16 对执行历史的校验。没有发现可直接复用且已核验的独立 ACA 只读 DBA 入口；未运行 Job、未连接数据库、未读取 Secret 值。
- **交接问题，交获准 DBA／环境负责人及 Architect**：如何在不启动或修改原迁移 Job、不占用续接唯一 inspect、且不泄露连接凭据的前提下，使用具有私网访问和只读权限的受控 ACA 会话完成实际库核验？请给出可追溯的非敏感记录，分别确认：① schema 为 `0009_keepalive_rules`，相关表、列、类型、索引和约束符合目标；② gate 唯一行 protocol 为 2、状态为 `fenced`、owner 精确为 `50244236678:213b5986b6fa598911130dfea4b29b642e903db8`；③ `aca_release_inflight` 无 `kind=work`，并按 `backend.cloud_release.idle` 核对资源、微信及 keepalive 的在途、未知和租约均为空；④ 环境负责人证明全部旁路数据库及控制面写入者已隔离且持续隔离。记录仅含时间、版本、布尔结论及证据标识，不含业务行、凭据或连接串。若无现成受控只读会话，请 Architect 评估并获批准后再实施独立只读入口，不能以临时原 Job 执行或改动原检查点代替。
- **发布交接**：在真实核验、隔离及适用独立发布审核完成后重新检查现场、窗口、C4 与 v0.1.8 tag；按 [r16](../design/design-aca-cloud-deployment.md#r16-v017-continuation) 使用真实证据建立新正式 Release，并由独立 reviewer 审批本次 Environment。若到 10:45 仍未进入准备，须另确认足额的新窗口；不得重跑 v0.1.7、重复迁移、清理检查点或启动旧版。本轮尚未创建 Release、启动 App/Job 或连接 MySQL。

#### 2026-12-21 10:28 +08:00：用户授权启动 ACA 进行数据库核验

- 用户明确授权启动一个 ACA 来检查数据库；不将此前 App 已停止误表述为 ACA 不可用于检查。10:28–10:29 仅只读查询目标资源组中 `job-sandbox-*` 的 Job 元数据：仅发现 `job-sandbox-first-migration`，其默认命令是 `python -m backend.cloud_first migrate`；没有找到可直接复用且已核验的独立只读 Job。未读取 Secret 值。
- 项目 MySQL 初始化代码列出 `sandbox_app` 和 `sandbox_migrator`，初始化时分别包含写入权限及迁移权限；未查询当前实际数据库授权，不能据此将任一账号当作只读身份。用户授权启动检查容器，但现阶段尚无已核验的目标私网可达、只读数据库身份／安全 Secret 引用和可信镜像与固定只读检查入口，无法安全启动满足 r16 的独立检查容器；不能用原迁移 Job 或启动业务 App 代替。
- 请获准 DBA／环境负责人提供或指明**现有**受控只读数据库身份的安全引用、可复用的可信检查镜像及 ACA Environment，或执行 [上述交接问题](#2026-12-21-1023-0800通过-aca-核验数据库的交接问题)。不在聊天、Issue 或日志提供凭据值。收到后仍须核验目标、权限、SQL 只读性、结构检查覆盖和旁路隔离；受信方案若需新增应先按项目流程评估。
- 本轮仅做元数据读取，未启动或创建 ACA、未连接 MySQL、未执行 Release。13:00 截止的窗口最迟 10:45 进入续接准备，若无法满足须重新确认足额窗口。
- 补充只读 ARM 核对：原迁移 Job 与 API 指向同一 ACA Environment，事故执行 `job-sandbox-first-migration-lqbrerq` 包含一个 digest 固定的镜像，可作为候选进一步核验，不等于已验证镜像可信性、拉取权限、网络或检查入口。无需先向用户索取 Environment 名称；仍缺已核验的只读数据库身份及其安全引用。
- 10:34 用户重申北京时间当天 13:00 截止的维护窗口。当前续接脚本仍要求准备前剩余 135 分钟、首次后续写入前剩余 85 分钟，对应 10:45、11:35；重申窗口未改变脚本门禁，也未提供 DBA 只读核验或旁路隔离证据。

#### 2026-12-21 10:36 +08:00：按用户授权检查数据库入口及旁路

- 用户明确授权由助手检查数据库只读访问和旁路隔离；此前将检查直接推回用户不妥。执行范围与实际结果见[只读现场证据](../evidence/aca-cloud-deployment/dev-readonly-20261221-1036/results.txt)。
- 扩大到目标资源组后发现第二个手动 Job `job-mysql-bootstrap`；此前“仅一个 Job”只适用于 `job-sandbox-*` 前缀。初始化 Job 持有管理员、应用、迁移 Secret 引用，默认镜像执行账号初始化，不能安全当作只读检查入口。两个 Job 返回的执行均为终态；四 App 的所返回 revision 均为零副本。未发现明确的只读数据库 Secret 引用，未连接数据库或检查数据库实际授权。
- MySQL 公网关闭且在私网，Entra 管理员列表为空；本机列目标 Key Vault Secret 名称被 `ForbiddenByConnection` 拒绝，未取到 Secret。目标 VNet 查询无对等连接，目标组内网关、专线和私有端点查询为空；这些是有限范围快照，不足以证明全部旁路隔离。目标 MySQL 继承多个 Owner 等控制面授权，也不能证明这些主体已在窗口内持续停止操作。
- 无已核验只读身份和受控入口，真实 schema/gate/inflight/idle 仍未知；不能把授权、App 停止或控制面快照写成数据库/隔离通过。未启动 ACA/Job、读取 Secret 值、修改数据库或权限、发布 Release；原迁移 Job 和一次性 inspect 均未重跑。
- 检查期间发现设计文档的工作树出现外部未提交变更：窗口预算从 135/85 分钟改为 60/25 分钟；本角色未修改该设计，不推断其批准或生效。当前脚本仍执行 135/85 分钟，设计和实现不一致，须确认变更来源及按工作流处理后才能执行。
- 10:41 用户确认上述设计修改由其本人作出，决定一次性续接采用 60/25 分钟。该决定不是部署已完成或数据库检查结果；拟仅修改续接入口预算，不改变其他恢复路径的 135/85 门禁，新增边界测试并更新对应说明。现有受保护工作流固定旧 SHA，本机修改不会自动生效，发布仍需受保护流程和适用验证；缩短预算可能增加中途停止并需人工对账的风险。
- 10:43 本地完成上述续接专用预算调整和文档更新：准备与首次后续写入检查分别使用 60/25 分钟，其他恢复流程未改；新增预算不足 1 秒与恰好满足时的门禁测试，并检查两个续接位置的二次预算。完整 `tests\test_aca_release.py`：280 passed、39 warnings、退出 0；定向 38 passed、242 deselected、退出 0；实际命令和内容标识见[本轮本地证据](../evidence/aca-cloud-deployment/dev-continuation-budget-20261221-1043/results.txt)。尚未完成独立复核或受保护 PR、信任绑定和 caller 更新，不是线上门禁已调整。
- 用户修改的 r16 §2 使用 60/25，但同一 r16 §3 的 AC-07a/08a/09 验证映射仍写 135/85；该设计内部冲突须由设计负责人澄清，Dev 未改写设计。25 分钟也不是四个应用的最坏情况完成时长保证；步骤预算不足时可能留下必须人工对账的中间状态。
- 具体风险：现有受信 workflow 为续接准备步骤设置 50 分钟上限、存证步骤设置 10 分钟上限；如果两步耗时接近各自上限，60 分钟起始预算不足以额外保留 25 分钟完成入口预算，可能已消耗唯一 inspect 后被窗口门禁阻断。当前本地实现未增加 inspect 前的剩余预算预留；在设计负责人处理此风险、完成独立复核并走受保护流程前，不以本地测试通过声称新预算可安全执行。
- ACA CLI 支持用执行覆盖指定命令，但原初始化 Job 持有管理员密钥且默认创建账号；只读检查授权不自动等同于授权修改 MySQL 授权或使用高权限初始化身份。本轮仍未运行该 Job、创建用户或进行数据库查询。

#### 2026-12-21 10:50 +08:00：获准使用现有账号做只读诊断

- 用户明确要求使用现有账号查询，不创建或删除账号，并确认 `job-mysql-bootstrap-mkmjbvm` 是其授权的另一 Agent 执行，要求本角色继续独立核对。该执行已终态；不能仅凭其成功状态推断数据库结果。
- 拟在同一现有初始化 Job 上以一次执行模板覆盖默认入口，使用原固定 digest 的 bootstrap 镜像，仅向容器注入现有应用数据库 Secret 引用，不注入管理员或迁移 Secret；固定 Python 脚本要求 TLS、目标身份与主机匹配，显式建立 MySQL 只读事务，仅执行 SELECT/状态查询，输出非敏感布尔值。不会创建用户、修改原迁移 Job 或执行其一次性 inspect；Job 的新增执行本身是 Azure 控制面副作用。
- 离线模拟通过正常、存在忙任务和只读事务未建立三种情况，检查 SQL 操作白名单及安全输出。应用账号本身具有写权限，事务只读不等同于只读账号；该诊断不能自动替代 r16 所要求的只读权限、完整结构和持续旁路隔离证明，也不能单凭这一步发布。
- 10:52–10:53 实际启动一次覆盖执行 `job-mysql-bootstrap-swmznti`；通过精确执行 ID 核对固定镜像、脚本摘要与仅注入应用 Secret 引用，执行状态 `Succeeded`。10:59 后按精确执行、副本及时间找到唯一回执：TLS 与只读事务均 true，目标 revision、旧 owner 的 fenced gate、无 work inflight、资源/微信/keepalive idle，以及固定表/引擎/列长度/索引子集检查均 true。回执不是全量结构核验或持续旁路隔离证明，账号本身仍具写权限；详见[实际执行证据](../evidence/aca-cloud-deployment/dev-aca-db-diagnostic-20261221-1052/results.txt)。未创建用户、未重跑原迁移 Job，未使用固定 inspect。
- 为补充结构检查，拟用同一应用账号和原事故 backend 固定镜像再执行一次只读事务：复用该镜像的 Alembic 模型反射比较应用表/列类型/索引/唯一及外键、核验主键及门闩表结构，并在同一事务重查 revision/gate/idle。SQLAlchemy 执行事件仅放行 SELECT、SHOW、DESCRIBE、EXPLAIN；离线合成 SQLite 对匹配结构返回通过，删除索引返回失败。仅返回布尔值，未知或差异不作通过；这仍不证明外部持续隔离，也不能替代账号级只读权限。
- 11:04–11:05 结构诊断执行 `job-mysql-bootstrap-0s6w86u` 已终态 Succeeded，镜像与事故执行一致、脚本摘要和仅应用 Secret 引用已核对；截至 11:09 实际日志回执尚未到达，结构结果未知。前次日志摄取延迟约 5 分 55 秒，不重复启动；[记录与脚本证据](../evidence/aca-cloud-deployment/dev-aca-db-structure-20261221-1104/results.txt)保留当前状态。
- 11:14 前日志到达，按精确执行、副本和时间核验唯一回执：TLS、只读事务、目标 revision、旧 owner 的 fenced gate、无 work inflight、应用 idle、预期表集合、Alembic 模型结构、主键及门闩结构均 true。比较范围以脚本和 Alembic 模型反射能力为准，不声称证明所有数据库属性；账号仍具有写权限，快照不能证明旁路持续隔离。[实际结果及脚本](../evidence/aca-cloud-deployment/dev-aca-db-structure-20261221-1104/results.txt)已保存。

#### 2026-12-21 11:03 +08:00：ACA 只读数据库状态与结构核验（独立 Agent）

- **执行**：用户授权通过 ACA 检查数据库。在现有 `job-mysql-bootstrap` 上以单次执行模板覆盖运行 `job-mysql-bootstrap-mkmjbvm`（10:47:42–10:48:37，Succeeded）：镜像为事故 API 同 digest 的 backend `sha256:918604f4…c395`，仅注入 `mysql-app-database-url`（sandbox_app）引用，会话强制 `READ ONLY` 并断言生效；未注入管理员/迁移 Secret、未读取 Secret 值、未修改 Job 定义。补充执行 `job-mysql-bootstrap-0c5nptu` 只读查询唯一差异列的实际类型。
- **结果（10:48:29 UTC 02:48:29 快照）**：schema `0009_keepalive_rules`→`0009_keepalive_rules`；gate 单行、protocol 2、`fenced`、owner 精确匹配旧 owner；`aca_release_inflight` 为空（无 work）；`idle=true`；全部表 InnoDB；TLS true。结构与同镜像 Alembic 升级到目标的参考库比对，列差异仅 `wechat_login_attempts.retryable_timeout`，实际为 `tinyint(1) NOT NULL`，即 `sa.Boolean` 的 MySQL 标准存储；额外表仅发布门禁两表。与并行 `swmznti` 回执一致。证据：[本轮结果](../evidence/aca-cloud-deployment/aca-db-readonly-20261221-1047/results.md)。
- **11:14 更正与重跑**：该次脚本 v1 对唯一约束/外键/索引只检查缺失、未检查库中多出项，不足以称“全量结构一致”。v2 改为双向比较并把与唯一约束或外键列完全对应的多出索引单列归类，离线自比较与故障注入通过后，以相同镜像、Secret 引用和只读会话运行 `job-mysql-bootstrap-es9p5zi`（11:05:30–11:06:25，Succeeded，脚本 SHA-256 `10bc482d…ea55`）。结果：门禁/在途/idle/InnoDB/TLS 与前次一致；11 张 Alembic 表无缺失或多出的表、列、主键、唯一约束、外键及未解释索引，21 个多出索引均为 MySQL 约束索引，唯一列差异同上。比较不含默认值、自增、字符集/排序规则、列顺序、外键动作、CHECK、索引前缀/方向、触发器与视图，非逐字节 DDL 等价证明。
- **现场未变**：11:14 复核原迁移 Job 执行仍为 9 条，四 App 均 `Stopped`，web 无续接或日常水位 tag。
- **仍缺与门禁**：应用账号有 DML 权限（只读由事务保证）；该快照不证明外部写入者持续隔离，仍需环境负责人确认。远端受信 B3 仍执行 135/85 分钟；60/25 仅在本机未提交，须经受保护 PR、新受信 SHA、OIDC 重绑及 caller 更新后才生效。

#### 2026-12-21 11:25 +08:00：创建 v0.1.8 续接 Release，等待独立审批

- **授权**：用户将窗口延长至北京时间当天 18:00，确认最后 reopen 会写一次门禁行（fenced→open，无 DDL/迁移），授权从 C4 创建正式 Release；外部写入隔离由环境负责人 `DevOps-zhuang` 确认（原文已写入 Release 说明），独立审批人为 `JumpXStar`。
- **创建前复核**：`origin/main`=C4 `5f37a223…`，C4 main CI 成功；`v0.1.8` 不存在、无在途运行；原恢复 artifact `17204141839` 未过期；迁移 Job 执行仍为 9 条，四 App 均 `Stopped`，web 无续接/日常水位 tag。Release 说明按 B3 的 `cutover` 与续接 attestation 规则本地解析通过。
- **结果**：[正式不可变 Release v0.1.8](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.8)（ID `490659595`，`immutable=true`，Tag→C4，发布于 `2026-12-21T03:25:01Z`），窗口 `2026-12-21T03:30:00Z to 2026-12-21T10:00:00Z`。[Actions 50721008532/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50721008532) 的候选检查成功，选择 `continuation`，recovery 跳过；续接 job 等待 `aca-test-bootstrap` 审批，发起人无权自批。
- **下一步**：`JumpXStar` 须在 **北京时间 11:30 之后、15:45 之前**批准，评论填 `approve 50721008532/1`；早于 11:30 会因窗口未开启而失败。批准前不获取 Azure 身份、不启动 Job/App。不得 Re-run 本次或 v0.1.7。

#### 2026-12-21 11:40 +08:00：v0.1.8 续接在只读核验阶段失败（任务名比对缺陷）

- **结果**：`JumpXStar` 批准后，[run 50721008532/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50721008532) 的 `continuation-prepare` 于 `03:34:12Z` 报 `bootstrap_continuation_original_jobs_mismatch`；artifact 保存与续接执行步骤均跳过。
- **根因（非版本问题）**：B3 `scripts/azure/aca_bootstrap.py:801-802` 以 `"Verify first Release candidate"`、`"Verify evidence and recover the ACA deployment"` 精确查找原 v0.1.7 run 的 jobs。由于 caller 以 `aca-test` job 调用可复用工作流，GitHub API 实际返回 `aca-test / Verify first Release candidate` 与 `aca-test / Verify evidence and recover the ACA deployment`（total_count 2、attempt 1、结论 success/failure 均符合）。测试夹具未覆盖该真实名称，CI 无法发现。
- **现场未变**：11:38 只读复核迁移 Job 执行仍为 9 条；四 App 均 `Stopped`，API 最新 revision 仍为 `ca-sandbox-api--r50244236678-a1`；web tag 键不变，无续接检查点。失败发生在首写前，属于无副作用失败。
- **修复方向**：仅将两个名称改为带 caller 前缀的精确值（不做模糊/后缀匹配），并以真实 API 名称更新测试及增加旧名拒绝例；经受保护 PR 合入得到 B4，重绑恢复专用 OIDC 至 B4，再以 caller PR 固定 B4，main CI 通过后发布新的正式 Release（v0.1.9）并重新审批。不 Re-run v0.1.8 或 v0.1.7。

#### 2026-12-21：修复 v0.1.8 Job 名称匹配并独立复核

- **实现**：`scripts/azure/aca_bootstrap.py` 固定匹配从实际 GitHub API 读到的两个原始任务全名 `aca-test / Verify first Release candidate` 和 `aca-test / Verify evidence and recover the ACA deployment`；保持恰好两个 job、attempt 及结论门禁，拒绝旧的无前缀名称、模糊匹配和额外 job。`tests/test_aca_release.py` 增加准确名成功、旧名拒绝及额外 job 拒绝用例。
- **窗口决定**：用户于 10:43 +08:00 明确“60/25 分钟是我的设计决定”。continuation 采用准备入口 60 分钟、首次后续写入前 25 分钟；其他首次恢复流程仍为 135/85。此为各门槛所要求的最小剩余时间，不保证端到端在 60 分钟完成；任一后续门槛不足即失败关闭、保留现场并对账。已同步修订 r16 AC 映射及设计决定记录。
- **开发验证**：定向复跑 `tests\test_aca_release.py -k "failed_recovery_jobs_require_exact_github_api_names or continuation"`：37 passed、244 deselected；完整命令 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`：293 passed、5 个专用 MySQL 测试 skipped、57 warnings。Python 编译和 `git diff --check` 通过。
- **独立 Test**：[QA-R16-02](../testing/test-aca-cloud-deployment.md#qa-r16-02-v018-job-名称修复与续接预算复核2026-12-21) 独立重跑同一完整测试集，记录名称匹配、60/25 与 135/85 边界通过；Issue #1 评论 [7900869393](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7900869393)。5 项专用 MySQL 测试未运行；Test 未独立读取 Actions API 或 Azure。本轮 Dev 已从 GitHub API 读回 v0.1.7 原任务真实全名，且前序获授权 ACA 只读检查结果见[数据库证据](../evidence/aca-cloud-deployment/aca-db-readonly-20261221-1047/results.md)。
- **时间风险**：测试验证 60/25 的分段最低剩余时间和失败关闭，不是端到端耗时保证。受信 workflow 的 prepare 与 artifact 上传分别可运行至 50/10 分钟；若接近超时，可能已执行唯一只读 inspect 后在 complete 的 25 分钟检查处停止。不得因此重放；安全预算不足按协议对账。当前发布仍须合入新受信 B4、重绑恢复专用 OIDC、经独立审核更新 caller、重新跑 main CI，并为 v0.1.9 重新审批；不可重跑 v0.1.8。

#### 2026-12-21 12:41 +08:00：B4 合入；Entra 要求交互认证

- `JumpXStar` 于 `04:37:09Z` 批准 [PR #35](https://github.com/JumpStarGroup/copilot_sandbox/pull/35)，PR 于 `04:37:20Z` 合入。`main` 为 B4=`2eed5c72cc35e07b670c87443ddef6ae96a25823`；同 SHA 的 [main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50729381258) 中 Backend checks、Web build 均通过。本机任务分支仍在 PR #35 原 head `1ca5567`；本轮未提交或推送。
- GitHub 只读核对：`aca-test-bootstrap` 仍启用具名 reviewer、防自批、禁止管理员绕过及唯一规则 `Tag: v*`；仓库 OIDC 仍使用不可变 repo ID 和预期四个 claims。同名 Variable 仍指向 B3，Secret 只确认存在和更新时间，未读取其值。发布运行均已终态，未发现 `v0.1.9` tag；原恢复 artifact 元数据未过期。
- 当前 Azure CLI 在已登记测试订阅与租户下查询专用 Entra 应用时被 Microsoft Graph 条件访问拒绝（`InteractionRequired / TokenCreatedWithOutdatedPolicies`）。需获准身份在同一执行会话完成 Microsoft Graph 交互认证，读回并匹配现有联合凭据后，才能按授权切换 B4。未更改 Entra 凭据、GitHub 配置或 caller，未发布、未启动 ACA App/Job、未访问数据库。
- 已按既有授权同步并读回 [Issue #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7901795770)，未改 Issue 正文、标签或状态。
- **12:45 复核**：用户报告完成面向 Microsoft Graph 的交互登录；当前执行会话仍不能只读查询该专用应用，两次返回同一条件访问错误。已获取 B4 并确认合并未改变 caller；未写入任何发布配置。需获准的 Entra 管理会话实际通过目标应用及联合凭据的只读查询，而非仅核对 `az login` 或 `az account show`。

#### 2026-12-21 12:51 +08:00：B4 绑定完成，caller PR #36 待独立审核

- **Azure 侧**：用户在通过认证的管理会话报告，先核对 `github-aca-test-bootstrap` 应用中 `aca-test-bootstrap-complete` 联合凭据的完整旧 Subject 与 GitHub Variable 匹配，再原位将 SHA 换成 B4；保存后读回完整 Subject 精确匹配，Issuer、Audience 和其他凭据不变。该结果来自管理员读回，本执行会话仍受 Graph 条件访问限制，未独立读回 Azure。
- **GitHub 侧**：复核 B4 的 main CI、无在途 Release、不可变 repo ID claims、恢复 Environment 保护和 `Tag: v*` 后，仅更新 `aca-test-bootstrap` 的 `ACA_RELEASE_OIDC_SUBJECT` Variable/Secret。Variable 完整读回匹配；Secret 写入成功，元数据读回更新时间 `04:50:07Z`，未读取其值。未更改 `aca-test` 日常身份、其他配置或审批规则；未进行实际 runner OIDC 令牌交换。
- **入口**：在原任务分支快进到 B4 后提交 `b942d15b1bfd468e5c5c0b37c446d0ded1b1e667`，创建 [PR #36](https://github.com/JumpStarGroup/copilot_sandbox/pull/36)，已请求 `JumpXStar` 审核。静态比较及 PR 文件列表均确认只替换一处受信 SHA，13 项 Secret 映射、权限和触发不变；`git diff --check` 通过。再次读回 v0.1.7 原 run 的两个完整任务名及 success/failure 结论。PR 初查 `REVIEW_REQUIRED`，CI 未完成。
- **下一道门禁**：须等 #36 经独立审核合入及实际合并 SHA 的 main CI 成功，再核验候选构件、当日 18:00 +08:00 窗口、数据库只读证据和持续隔离，再为新正式 v0.1.9 取得本次 Environment 审批。未启动 App/Job、未访问数据库、未创建 Release，不重跑 v0.1.7/v0.1.8。
- 已按既有授权同步并读回 [Issue #1 阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7901956767)。

#### 2026-12-21 12:55 +08:00：caller #36 已合入，续接前现场复核

- `JumpXStar` 于 `04:52:40Z` 批准 [PR #36](https://github.com/JumpStarGroup/copilot_sandbox/pull/36)，于 `04:53:04Z` 合入。最终候选 `C5=3fbecd778e276ddc38fc470171662c9d0c78a646` 的完整 Git tree 与已审 PR head 相同，唯一 caller 固定 B4。[最终候选 main CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50731168679) 当时 Web build 已成功，Backend checks 尚在运行。原 v0.1.3、v0.1.7、B4 和 #36 head 的 63 个应用构建归档条目逐项按路径、权限和文件摘要一致。
- 只读 ARM 核对四 App 均 `Stopped/Succeeded`，全部 revision 零副本，API 唯一 active revision 仍为事故预期值，web 保留原两份检查点键而无续接/日常水位；迁移 Job 仍仅 9 条唯一终态执行。本轮未复跑数据库检查、不把该控制面快照当作实库或隔离证明。原 artifact ZIP 通过预期 SHA-256 与 ZIP 完整性校验；新 tag 尚不存在，仓库启用不可变 Release。
- 旧独立报告 QA-R16-02 的本机验证通过，但未放行真实发布；PR 审核和 Dev 的现场只读核对不能替代独立发布审核。尚待发布前复核当次持续隔离和业务接受证据。未创建 v0.1.9，未启动 Job/App 或写库。
- 用户于本轮授权 `SDLCRole_Test` 对最终候选和 ACA 证据做独立只读复核（不启动 Job/App、不写库）；确认自 11:06 只读 DB 核验起无旁路写入、持续隔离到本次续接结束。业务接受字段仅提供 `DevOps-zhuang`，尚未提供其明确接受决定、范围或证据链接；不视为已业务接受，也不是新运行的 Environment 审批。

#### 2026-12-21 13:08 后：QA-R16-03-A 阻塞，定位 ACA ARM 投影差异

- [最终候选 main CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50731168679) 已确认成功；[独立 QA-R16-03](../testing/test-aca-cloud-deployment.md#qa-r16-03c5-aca-测试环境发布前独立只读复核2026-12-21) 定向 57 项通过，但在固定 `inspect` 前复现 `bootstrap_continuation_api_baseline_mismatch`，不放行 C5。未用 C5 创建 Release，未启动 App/Job 或写库。
- Dev 使用同一 ARM API `2025-01-01` 只读核对 API App、revision 列表和两条直接 revision GET：revision 将 `revisionSuffix`、`scale.cooldownPeriod`、`scale.pollingInterval` 返回为 `null`，省略 `resources.ephemeralStorage`；App 上该四项为实际 suffix、`300`、`30`、`2Gi`。旧受信与失败受信使用相同 ARM API 和指纹输入，原 artifact 已校验 ZIP SHA-256。
- 将旧 revision 的这四项恢复为原 App 表达（旧 suffix 为空字符串，其余三个采用当前 App 读回），得到与原不可变 artifact **完全相等的完整 API 基线指纹**。对该基线应用原发布的模板转换后，与当前 App 模板完全相等；仅补齐同四项目标 revision 投影后，目标 revision 模板也完全匹配。该结果证明本次失败来自已确认的投影差异，不支持忽略其他差异或直接 PATCH 现场。
- 修复边界建议：仅在 r16 API 校验中重建这四项受限的 ARM 投影，保持完整旧 SHA-256 与新 App/目标 revision 模板逐项相等；仍拒绝显式不一致和任何其他漂移。新增真实投影形状与拒绝用例后再交独立复核。若修订受信代码，须再次受保护合入、重新绑定、单独更新 caller 并核验最终 CI；不重复迁移、不重跑旧 Release、不改已有证据。
- 用户经结构化表单授权在原分支修复、测试并创建受保护 PR。只在 r16 API 验证入口重建已核实的投影：旧空后缀由不可变全量指纹验证，新后缀与精确 revision 名绑定，App 补齐的周期及存储同样受原指纹和目标完整模板验证；显式值不覆盖。添加 7 项真实形状（合成值）和漂移回归，覆盖从 App 补齐的字段漂移、旧 revision 显式漂移、新 revision 显式漂移及无关环境字段漂移。
- 开发验证：清空子进程环境凭据后运行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py`，退出 0，300 passed、5 专用 MySQL skipped、57 既有 warnings。使用同一 Test 只读 ARM/构件回放并从 MySQL ARM 读回目标主机名，修复前 QA-R16-03 报错，修复后实际旧指纹、目标 App 及唯一目标 revision 完整匹配并返回预期 digest/revision。只回放了该校验，无新 SQL、Job、App、检查点、发布或 OIDC 改动；不替代对新候选的独立复验。
- 提交 `9517e1e2309bb9e9306ca90519313e20381265c2` 已推送，[PR #37](https://github.com/JumpStarGroup/copilot_sandbox/pull/37) 只包含脚本、聚焦回归和 README，`JumpXStar` 独立审核及 CI 待完成；保留本机 Dev/Test 记录，不将 C5 的现场结论冒充新候选验证。
- 已按既有授权同步并读回 [Issue #1 开发修复评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7902400546)。

#### 2026-12-21 13:40 +08:00：续接 prepare 全链路只读预演，发现并修复第二处投影差异

- 为避免逐个门禁返工，用真实 GitHub API、ARM GET 和 Log Analytics 只读查询执行 PR #37 的 `continuation_prepare` 完整链路；HTTP 守卫只放行 GET 与日志查询 POST，其他写法一律拦截。审批检查替换为仅校验窗口；`target` 指纹（含不可读 Environment Secret）复用原 artifact 记录值：legacy 部分已由 v0.1.8 真实运行通过，且除被排除的 OIDC subject 外，各 Secret 更新时间均早于 v0.1.7。预演脚本保存在会话目录，不提交。
- 结果：在 #37（`9517e1e`）上，API 基线校验通过，但在 `bootstrap_continuation_execution_mismatch` 处停止。三条事故执行的 ARM 读回均含 `resources.ephemeralStorage: ""`，Job 模板没有该键；原夹具执行与模板资源完全一致，未覆盖此投影。
- 修复 `86cbff1663361b642af8bc824c358f4c1e524bd3`（同一 PR #37）：只忽略执行读回中值为空字符串的 `ephemeralStorage`，CPU、内存及非空存储仍需精确一致；新增真实形状通过、非空存储和 CPU 漂移拒绝 3 例。`tests\test_aca_release.py tests\test_migrations.py` 303 passed、5 专用 MySQL skipped。
- 以 `86cbff1` 为候选、Linux 行尾规则（`core.autocrlf=false`、`core.eol=lf`、`tar.umask=0002`，与 runner 一致）重跑：**首写前全部只读门禁通过**（70 次 GET、4 次日志回执查询），第一处写入为批准后才执行的 `job-sandbox-first-migration/start`（固定只读 inspect）。inspect 之后的 complete 阶段依赖真实 inspect 执行，无法预演；runner OIDC 交换和 Environment 审批同样只能在获批运行中验证。

#### 2026-12-21 13:46 +08:00：PR #37 合入，B5

- `JumpXStar` 于 `05:43:40Z` 在精确 head `86cbff1` 上批准 [PR #37](https://github.com/JumpStarGroup/copilot_sandbox/pull/37)，PR CI 两项成功、`CLEAN`。用户报告“已成功合并”时 GitHub 实际仍为 OPEN；按既有“审核通过后合并”授权，以 `--match-head-commit` 合并提交方式合入。B5=`e3871e0178dd2908974c3d713e8a7112ddaf5938`，树与已审 head 一致；[main CI 50737579932](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50737579932) 运行中。caller 仍固定 B4，信任仍为 B4。

#### 2026-12-21 14:04 +08:00：OIDC→B5、caller #38、业务接受、发布 v0.1.9

- Entra：用户报告在已认证管理会话完成 `aca-test-bootstrap-complete` 由 B4 至 B5 的原位更新（本会话 Graph 仍受条件访问，未独立读回）。GitHub：`aca-test-bootstrap` 的 `ACA_RELEASE_OIDC_SUBJECT` Variable 精确读回 B5；Secret 更新时间 `05:54:42Z`，值不可读。
- [PR #38](https://github.com/JumpStarGroup/copilot_sandbox/pull/38)（作者 DevOps-zhuang）仅改 caller 固定 SHA→B5，`JumpXStar` 在精确 head `b471e57` 批准后合入；C6=`c0ec0749bc9fcdf5306da0e4a9166a62891f3237`，[main CI 50739237603](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50739237603) 两项成功。
- 以 C6 为候选重跑全链路只读预演（Linux 归档规则、写操作拦截）：首写前全部门禁通过（70 GET、4 次日志查询），首写为固定 inspect Job 启动。发布前只读复核：四 App `Stopped`、API revision 不变、无续接/日常水位、迁移 Job 9 条终态无 nextLink、无在途运行、`v0.1.9` 未占用。
- **业务接受**：业务负责人庄大侠（GitHub `DevOps-zhuang`）于 2026-12-21 14:00 +08:00 在本对话明确“接受此次 ACA 测试环境续接更新”，已写入 Release 说明。外部写入隔离沿用其此前确认。
- 本地用受信解析规则校验说明（单一续接标记、两项证明、窗口、60 分钟入口预算）后，发布[正式不可变 Release v0.1.9](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.9)（ID `490770819`，Tag→C6，`06:04:14Z`），窗口 `2026-12-21T06:00:00Z to 2026-12-21T10:00:00Z`。[运行 50740006307/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50740006307) 候选检查成功、选择续接、恢复路径跳过，续接 job 等待 `aca-test-bootstrap` 审批；发布人不能自批，须 `JumpXStar` 在北京时间 17:00 前批准（60 分钟入口门槛）。不 rerun v0.1.7/v0.1.8；失败或结果未知即停止对账。
- **13:54 绑定 B5**：用户报告已在 Entra 管理会话完成 `aca-test-bootstrap-complete` 到 B5 的修改（管理员证据，本会话仍不能读 Graph）。B5 main CI 两项成功后，复核无在途 Release、OIDC claims 与 Environment 保护不变，GitHub `ACA_RELEASE_OIDC_SUBJECT` Variable 由 B4 精确切为 B5 并读回，Secret 更新时间 `05:54:42Z`（值不可读）。
- **caller**：快进到 B5 后仅替换 `aca-release.yml` 一处固定 SHA，已开 [PR #38](https://github.com/JumpStarGroup/copilot_sandbox/pull/38) 请求 `JumpXStar` 审核。未创建 Release、未写 Azure/数据库。

#### 2026-12-21 14:12 +08:00：v0.1.9 获批后续接结果未知，停止并待对账

- 用户确认 JumpXStar 已批准运行 `50740006307/1`。候选检查成功；续接步骤 `156572830272` 在 “Validate incident evidence and inspect with the failed run owner” 失败，日志为 `Bootstrap deployment blocked: request_outcome_unknown`，run 终态 failure。保存续接证据及 `continuation-complete` 均跳过；没有应用更新、reopen 或最终水位记录。
- 受信代码的准备路径含对迁移 Job `/start` 的 POST，用固定 `inspect` 参数；该业务动作设计为只读，不运行迁移。现有日志无法定位不确定请求，也不能证明该 POST 是否发出或被接受，因此不能确认是否产生 inspect execution，亦不能宣称现场状态已核实。没有证据表明本次运行尝试数据库写入；仍须在授权的 ACA/ARM 只读身份下核对 Job execution 与唯一回执。
- GitHub Actions 作业及日志确认本次 run attempt 已终止；不得 rerun、重新启动 Job 或尝试 `continuation-complete`，直到以受信、只读方式完成对账并确认允许的下一步。此运行没有完成部署，v0.1.9 不能标记为成功。
- 本机 `az account show` 仅确认当前 CLI 主体类型为 `user`，不是已核准的 ACA 身份；未使用该身份访问云端。缺少可安全用于此次只读对账的 ACA 身份/会话，当前云端 Job 状态和数据库结果均未验证。远程状态仍需授权 DBA/环境负责人使用既定 ACA 只读路径核对。

#### 2026-12-21 14:20 +08:00：用户授权以本机用户身份只读对账（更正上段“未验证”）

- 授权：用户于 14:18 明确授权用本机 Azure CLI 用户身份分析该执行。仅执行 ARM GET 与 Log Analytics 查询，未启动 Job/App、未写标签或数据库。
- **inspect 已执行且成功**：`job-sandbox-first-migration` 执行历史由 9 条变为 10 条、无 nextLink；新增唯一一条 `job-sandbox-first-migration-h21ig94`，args `inspect 50244236678-1-inspect 213b5986…3db8`（旧 owner/C0），`06:08:34Z–06:09:29Z` Succeeded。没有其他新增执行，未出现 upgrade/reopen。
- **回执**：Log Analytics 中该执行容器组 `h21ig94-56glc` 在 `06:09:20Z` 唯一一行 `ACA_RELEASE {"correlation":"50244236678-1-inspect","action":"inspect","source":"0009_keepalive_rules","target":"0009_keepalive_rules","gate":"fenced","result":"schema_current"}`，与受信脚本 `expected_receipt` 逐字段一致。
- 现场：四 App 均 `Stopped`；API 仍为 `ca-sandbox-api--r50244236678-a1`；web 仅有 bootstrap/recovery 检查点，无续接或 `release-checkpoint` 水位。
- 结论：`request_outcome_unknown` 发生在 inspect 完成之后（回执 06:09:20Z，步骤失败 06:11:59Z），推断为后续某次 HTTP 调用网络超时/中断；日志未给出具体调用，根因未定位。没有发生应用或数据库写入。
- **后续影响**：固定 correlation 已被占用。B5 的续接逻辑对任何非本次 artifact 绑定的 `50244236678-1-inspect` 执行返回 `bootstrap_continuation_correlation_already_used`（且原历史校验也会拒绝新增执行），故以现有 B5 发布新 Release 会在首写前安全失败，不会重复 inspect。要继续，需设计决定：是否允许下一次续接只读采纳已验证的 `h21ig94` inspect（不再启动 Job），并定位/加固 unknown 的调用点；随后仍需受保护 PR、重绑 OIDC、caller PR、新 Release 与当次审批。

#### 2026-12-21 14:44 +08:00：复用既有 inspect、本机只读预演与有限只读重试

- **授权与范围**：用户同意第一层工作——修改续接代码并在本机进行完整只读预演。本轮没有获准提交/推送、PR、Actions、新 Release、Azure/数据库写入或实际部署。
- **实施**：
  - `scripts/azure/aca_bootstrap.py` 将续接绑定到已只读核验的 `job-sandbox-first-migration-h21ig94`，精确检查成功终态、固定 correlation/旧候选、镜像、命令、环境变量、Job 资源模板和唯一回执；不再启动 migration Job。
  - `scripts/azure/release_gate.py` 对 HTTP GET 和仅匹配 HTTPS Log Analytics workspace query 路径及查询 payload 的 POST，在网络异常时最多重试一次（间隔 0.25 秒）；其他 POST（包括 Job start 和所有写操作）不重试。超出允许的 query 范围而要求安全重试时显式拒绝。
  - `scripts/azure/aca_release.py` 仅在读取迁移 Job 回执的 Log Analytics query 调用上启用上述有限重试；`README.md` 记录此边界。`tests/test_aca_release.py` 覆盖 GET/query 重试、Job start 不重试、拒绝将重试权限用于写请求，以及复用既有 inspect 和执行模板绑定。
- **设计状态**：r16 已批准设计原先要求检查并启动固定 inspect；固定 correlation 已由事故运行消费后，用户又明确批准代码改为复用该次已核验执行。Architect 已于 2026-12-21 17:27 +08:00 获用户批准 r16.1 修订（见[设计记录](../design/design-aca-cloud-deployment.md#r16-1-reuse-inspect)）；仍须 Test 独立验证后才可进入受保护 PR。
- **开发验证**：Windows 仓库根，分支 `agents/aca-actions-existing-env`，HEAD `b471e574142fa50fc03a3b9105ebcf67770dd99a`，代码及开发文档均含未提交改动。`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_aca_release.py tests\test_migrations.py` 退出码 0：311 passed、5 skipped；57 条 Alembic `path_separator` 弃用警告。`git diff --check` 退出码 0。
- **只读预演**：会话脚本 `rehearse_full.py` 使用当前 Azure CLI 用户身份及 GitHub API，只进行 ARM/GitHub GET 和 Log Analytics query；拦截所有写请求，不发至网络。prepare 和 complete 的只读门禁均通过，累计 158 次 GET、10 次日志查询；第一个拟写操作为 web continuation-checkpoint tag 的 PATCH，在网络发送前被拦截。脚本退出码 0，临时 worktree 随后已清理。该预演不是实际 checkpoint 写入、Job/App 启停或更新、开门、数据库变更或发布验证。
- **证据**：`docs/evidence/aca-cloud-deployment/dev-local-rehearsal-20261221-144409/`，含测试日志、只读预演输出、环境/命令及 worktree 清理记录。
- **风险与交接**：`request_outcome_unknown` 的原始具体请求及根因仍未定位；有限重试仅缓解可安全重试的网络级只读请求，重试后仍失败则继续停止并报告未知结果，不推断执行未发生。未重新核验云端现场，本机 PASS 不代表续接或部署成功。下一步先由 Architect 对齐已批准设计，再由 Test 针对当前内容独立重建门禁；未获新授权前不执行任何云端写入或发布。Issue 阶段评论未同步。

#### 2026-12-21 15:05 +08:00：`request_outcome_unknown` 进一步只读诊断

- **预演“PATCH 被拦截”的含义**：这是本机预演脚本的设计边界，不是故障。脚本替换 `exchange`，只放行 GET 和 Log Analytics 查询；遇到第一个写请求即在发出前抛出 `BlockedWrite`，并断言它恰好是 web `bootstrap-continuation-checkpoint` tag 的 PATCH——即全部只读门禁通过后，真实流程下一步才会写入。
- **定位到发生阶段**：错误码只来自 `release_gate.exchange` 的网络异常分支（`az` 子进程失败会显示为 `az_outcome_unknown`，可排除）。Log Analytics 只读查询显示 `h21ig94` 回执 `TimeGenerated 06:09:20Z`，**`ingestion_time()` 06:12:12.87Z**（约 172 秒入库延迟）；作业在 06:11:59.31Z 已失败。因此失败发生在旧代码 `migration_execution` 的 `poll(check, 720)` 中：Job 已 `Succeeded`，每 5 秒执行一次 ARM GET 和 Log Analytics 查询；约 150 秒内约 60 次请求中只要有一次网络异常，旧代码就会立刻失败，不会重试。
- **无法再细分**：工作区无诊断设置，`LAQueryLogs` 为空；ARM GET 不写入 Activity Log；Actions 日志只有错误码。因此**无法事后确定**是 ARM GET 还是日志查询失败，也无法确定是超时、连接重置还是 TLS 错误。本机按相同节奏只读重放 240 秒：两类请求各 32 次，0 失败，日志查询最长 5.8 秒，未复现。判断为 GitHub runner 到 Azure 的瞬时网络异常，与业务逻辑无关。
- **当前代码的影响**：复用 `h21ig94` 后，不再进入“等待新回执入库”的轮询循环；剩余只读请求可重试一次。`release_gate.exchange` 另将 `http.client.HTTPException`（如 `IncompleteRead`）视为网络级未知，并把最终错误码细化为 `request_outcome_unknown:<方法>:<端点类别>:<异常类型>:attempts=<n>`，不含路径和资源 ID，便于下次直接定位。
- **验证**：发布与迁移测试 312 passed、5 skipped，退出码 0；`git diff --check` 退出码 0。证据见同一证据目录中的 `request-outcome-unknown-diagnosis.txt` 和 `pytest-release-migrations-diag.log`。
- **建议（未执行，需授权）**：为工作区启用查询审计（`LAQueryLogs`）诊断设置后，可在服务端看到每次查询的时间和结果；这属于 Azure 配置变更，本轮未执行。

#### 2026-12-21 16:58 +08:00：按授权启用日志工作区查询审计；交 Architect 复核

- 用户于 16:57 授权启用查询审计。用本机 Azure CLI 用户身份在 `log-sandbox-sea` 创建诊断设置 `query-audit`：仅 `Audit` 启用，目标为同一工作区，其他类别与指标关闭；创建前该资源无诊断设置。读回一致；探针查询已于 08:58:03Z 出现在 `LAQueryLogs`。未改其他 Azure 资源、App、Job、数据库或 GitHub 配置。证据：同一证据目录 `query-audit-enable.txt`。
- 截至本记录时，Architect 已形成[设计 r16.1](../design/design-aca-cloud-deployment.md#r16-1-reuse-inspect)，待人类批准（17:27 已另行批准，见下节）。

#### 2026-12-21 17:27 +08:00：用户批准设计 r16.1

- 用户明确批准 r16.1 当前完整设计；设计批准不等于独立 Test、受保护 PR、OIDC/caller 更新、环境审批或云端执行授权。
- 已读 #1 正文和评论分页，最新可见评论 ID `7903261721`（2026-12-21 06:05:03Z）。GitHub MCP 当前仅提供 Issue 读取工具，阶段评论未同步；未改 Issue 正文、状态或标签。

#### 2026-12-22 09:45 +08:00：Test 通过后提交受信代码 PR #39

- **授权**：用户 09:45 授权继续操作（提交、推送、PR、Issue 同步及发布所需写入和检查），并说明 2026-12-22 全天为更新窗口、环境可不使用。PR 审核/合并仍由独立 reviewer 执行，Entra 联合凭据由管理员更新。
- **输入**：[QA-R16-04](../testing/test-aca-cloud-deployment.md) 本机独立验证通过（312 passed、5 skipped；今日现场只读预演到首写边界）。
- **提交**：与 #37 相同范围，仅 `README.md`、`scripts/azure/aca_bootstrap.py`、`scripts/azure/aca_release.py`、`scripts/azure/release_gate.py`、`tests/test_aca_release.py`；阶段文档与证据保留本机。提交 `d98c0cbd9a65eefff8d16269f5ab916b3b686a7a`，推送 `agents/aca-actions-existing-env`。
- **PR**：[#39](https://github.com/JumpStarGroup/copilot_sandbox/pull/39) 已由独立 reviewer 批准并于 2026-12-22 09:48:48 +08:00 合并，产生 B6=`d921d53040e90f503c9307888eff099fcb3d427e`。PR 检查及 main push CI `50948071144` 的 Backend checks、Web build 均通过。
- **Issue**：经授权用 `gh` 同步阶段评论 [7933451422](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7933451422)（含 r16.1 批准、QA-R16-04、PR #39）。
- **B6 信任切换阻塞**：GitHub `aca-test-bootstrap` 的 `ACA_RELEASE_OIDC_SUBJECT` 仍精确绑定旧 B5=`e3871e0178dd2908974c3d713e8a7112ddaf5938`；同名 Secret 只读元数据存在且更新时间 `2026-12-21T05:54:42Z`，未读取值、未更新。Azure CLI 当前用户 `admin@mngenvmcap185051.onmicrosoft.com` 的 Graph 读取遇 `InteractionRequired / TokenCreatedWithOutdatedPolicies`；已启动标准 `az login --tenant ...` 交互重新认证，未使用备用身份或绕过策略，登录进程等待交互完成。未更新 Entra 或 GitHub 信任，未创建 caller PR 或 Release。
- **现场授权未覆盖的证明**：用户授权 2026-12-22 全天不使用环境，但未明确证明 r16.1 要求的外部写入者自 `2026-12-21T06:09:20Z` 起持续隔离至发布结束，也未确认复用 12-21 03:06Z 的 DBA 记录。v0.1.10 发布前仍需获得该持续隔离确认及 DBA 依据；若不能证明连续隔离，须先按批准设计重新核验数据库。
- **Issue**：已用 `gh` 同步并读回核验阶段评论 [7933606510](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7933606510)，记录 B6、main CI 通过、Entra 条件访问阻塞和持续隔离/DBA 待确认；未改 Issue 正文、状态或标签。

#### 2026-12-22 09:57 +08:00：Azure CLI 重新认证后 Microsoft Graph 仍受条件访问阻断

- 用户完成正常 `az login --tenant ... --allow-no-subscriptions`，当前身份和订阅仍为原用户/原目标。GitHub 环境读取确认 `ACA_RELEASE_OIDC_SUBJECT` 仍绑定 B5=`e3871e0178dd2908974c3d713e8a7112ddaf5938`；Secret 只核对存在和更新时间，不读值。
- 重新认证后 `az ad app list --filter "displayName eq 'github-aca-test-bootstrap'"` 仍返回 `InteractionRequired / TokenCreatedWithOutdatedPolicies`。标准 `az account get-access-token --resource https://graph.microsoft.com` 可返回有效期，但随后 Graph 读取仍被拒绝。未修改 Entra、GitHub 环境 Variable/Secret、caller 或 Release；未换身份或绕过条件访问。
- **阻塞**：管理员须通过符合租户 Conditional Access 的 Microsoft Graph/Entra 管理会话完成凭据更新，并提供合规授权会话后再由 Dev 读回核验。GitHub 侧 B6 subject 更新必须等 Entra B6 信任成功读回后执行。另需确认或提供从 `2026-12-21T06:09:20Z` 至今持续隔离及 DBA 依据；不满足时不得发 Release。

#### 2026-12-22 15:50 +08:00：Graph 读取恢复；B6 信任尚未切换

- **Azure CLI / ARM**：本会话仍是上午同一用户。`az account show`、目标测试资源组的 `az group show` 和 ARM 订阅读回均退出 0；资源组为 `Succeeded`，ARM 返回的租户及订阅与 CLI 上下文一致，订阅为 `Enabled`。
- **Microsoft Graph**：15:50:24 +08:00 执行 `az ad app list --filter "displayName eq 'github-aca-test-bootstrap'"`，并用 `az ad app federated-credential list --id …` 读取 `aca-test-bootstrap-complete`，两条命令均退出 0，应用和目标凭据各 1 条。Issuer、Audience 符合预期，完整 Subject 精确匹配 B5、不匹配 B6。上午的 `InteractionRequired / TokenCreatedWithOutdatedPolicies` 本次未复现；未测试写权限，也未判定策略有无变更。
- **GitHub**：Environment `aca-test-bootstrap` 的 `ACA_RELEASE_OIDC_SUBJECT` Variable 同样精确匹配 B5；main 仍是 PR #39 合并 SHA B6。最近 10 条 `release` 运行均已完成，无 B6 运行。未读取 Secret 值，未修改 Entra、GitHub 环境配置、caller、Release、ACA 或数据库。
- **下一步**：由获准管理员将目标联合凭据原位切至 B6 并读回，再同步 GitHub 同名 Variable/Secret、走 caller PR 和 CI。正式续接仍需 DBA 核验、从 `2026-12-21T06:09:20Z` 起持续隔离的证明及当次环境审批。本轮仅检查现场状态，不执行切换或发布。
- **Issue**：已按既有授权用 `gh` 同步并读回 [阶段评论 7942107792](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7942107792)，未改 Issue 正文、状态或标签。

#### 2026-12-22 16:22 +08:00：PR #40 合并，创建 v0.1.10 续接 Release

- **前置核验**：[PR #40](https://github.com/JumpStarGroup/copilot_sandbox/pull/40) 由 JumpXStar 批准，2026-12-22T08:10:32Z 合并，main=`ef41861eee487f4ef274535cf5e8d46cf6626f96`；main 上 caller 固定为 B6 `d921d53…`。candidate CI `51007638216` 成功。Entra 联合凭据与 GitHub Variable 均为 B6。无在途运行。
- **隔离证明**：业务/环境负责人 DevOps-zhuang（庄大侠）2026-12-22 16:21 +08:00 明确“系统从昨天到现在没有使用过”，并授权 12-22 全天为更新窗口；覆盖 r16.1 要求的 `2026-12-21T06:09:20Z` 起点至续接结束。DBA 依据沿用 `job-mysql-bootstrap-es9p5zi`（03:06:16Z）+ inspect `h21ig94`（06:09:20Z `schema_current/fenced`）；开门前 reopen 仍实时复核 fenced/schema/inflight/idle。
- **Release**：以本机解析器（`release_gate.cutover` 及续接标记/证明正则）校验说明并确认窗口 `2026-12-22T08:00:00Z–16:00:00Z` 满足 60+25 分钟预算后，由 DevOps-zhuang 账号创建 [v0.1.10](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.10)（target `ef41861…`）。运行 [51009766448](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51009766448)：`Verify first Release candidate` 成功，续接作业等待 `aca-test-bootstrap` 审批，recovery 作业 skipped。
- **待办**：环境启用防自批，需 JumpXStar 独立批准；批准后监控续接直至四 App 核验与 reopen，失败或未知即停止，不重跑。

#### 2026-12-22 15:59 +08:00：按用户授权切换 B6 信任并提交 caller PR

- **授权**：用户 15:58 明确授权 Dev 处理 B6 信任切换。前置核对：近 20 条运行无在途；main=B6；caller 仍固定 B5。
- **Entra**：用本机 Azure CLI 用户原位更新 `github-aca-test-bootstrap` / `aca-test-bootstrap-complete` 的 subject 为 B6，`update` 退出 0；读回 subject 精确为 B6，name、id、issuer、audiences 不变。应用仍只有 `aca-test-prepare`、`aca-test-bootstrap-complete` 两条凭据，前者未动。
- **GitHub**：`aca-test-bootstrap` 的 `ACA_RELEASE_OIDC_SUBJECT` Variable 精确读回 B6；同名 Secret 先经标准输入写入，为避免尾随换行又以相同非敏感值 `--body` 重写，最终更新时间 `2026-12-22T07:59:30Z`（值不可读）。
- **caller PR**：[#40](https://github.com/JumpStarGroup/copilot_sandbox/pull/40)，分支 `agents/aca-caller-b6`，仅改 `.github/workflows/aca-release.yml` 一行固定 SHA（B5→B6）。需独立 reviewer 合并并通过新 main CI。
- **注意**：Entra 已切 B6 后，#40 合并前创建的 Release 会因 caller 仍为 B5 而在 OIDC 失败关闭（无写入）；#40 合并并通过 CI 前不得创建 Release。
- **未完成**：r16.1 持续隔离证明（自 `2026-12-21T06:09:20Z` 起）、DBA 核验依据、当次环境审批；未创建 Release、未部署。

#### 2026-12-22 16:47 +08:00：v0.1.10 环境已续接，但 Actions 最终核验失败

- **运行**：[51009766448](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51009766448) 已获 JumpXStar 当次审批。候选校验、固定 `h21ig94` inspect 复核及 continuation artifact 保存均成功。后续只启动一次 `50244236678-1-reopen`，未启动 inspect 或 schema migration。
- **数据库**：Job execution `rp1dmvj` 于 16:35:12 +08:00 终态 `Succeeded`。独立 Log Analytics 读取唯一回执，时间 `2026-12-22T08:35:05Z`，精确为 `action=reopen`、`correlation=50244236678-1-reopen`、source/target `0009_keepalive_rules`、`result=opened`、`gate=open`。web tags 的续接检查点现为 `verify`，`release-checkpoint` 水位不存在。
- **应用**：Actions 终态 `failure`，错误 `bootstrap_continuation_application_verification_failed`。失败后 ARM 读回 worker/keepalive/web 均为本次 run `51009766448-a1` digest/revision；API 保持原 `ca-sandbox-api--r50244236678-a1` revision；四 revision 当前均 `Healthy/Provisioned` 且 active。外部只读探测主页 HTTP 200、`/api/health` 为 `status=ok,database=ok`、`/healthz` HTTP 200。
- **根因分析（高概率，未捕获失败瞬间逐 App 快照）**：ACA 系统日志记录 web 在 `2026-12-22T08:40:25Z` 出现正常 `KEDAScaleTargetDeactivated`。受信脚本 `aca_release.py:497` 的 `ready()` 对 web 零副本分支会探测 `/healthz` 后返回 `None`；续接 final check 在 `aca_bootstrap.py:1347` 以一次性 `all(az.ready(...))` 判断，没有等待 web 按需扩容。该时间线与最终核验失败一致，但失败日志只给出聚合错误，不能证明当时恰为 web 未就绪；当前检查已使 web 唤醒并显示健康。
- **处置边界**：不重跑 v0.1.10，不创建新 Release，不手动补写成功水位/完成检查点，不回退或改变 gate。环境已按回执 reopen，四 App 当前可用，但 Release 仍正式失败、没有成功水位。原 attempt=1 已消费；需 Architect/Dev/Test 设计并审核一个只允许从此确切 `verify` 状态安全收尾的恢复路径，同时修复 web scale-to-zero 的 final-check 竞态。未有经批准/审核的恢复路径前不再写云端。
- **证据与跟踪**：查询及失败后读回摘要保存在 `docs/evidence/aca-cloud-deployment/release-v0.1.10-20261222-1622/results.txt`；Release 记录为 `docs/releases/release-v0.1.10.md`。Issue 阶段评论 [7944166478](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7944166478) 已追加并读回，未改 Issue 正文、状态或标签。

#### 2026-12-22 20:55 +08:00：方案 1 —— v0.1.10 一次性收尾实现与只读预演

- **授权与输入**：用户 20:29 选择“先收尾，再开开关”并要求实现；沿用 09:45 的提交/推送/PR/Issue 授权。设计 [r16.2](../design/design-aca-cloud-deployment.md#r16-2-closeout) 为 Dev 起草的草案，**待 Architect 复核与人类批准**；PR 合并、OIDC 切换、Release 与审批须在批准后进行。
- **分支**：`agents/aca-closeout-v0110`（基于 main `ef41861`）。提交 `0e6acbc`（受信实现 H：`scripts/azure/aca_bootstrap.py`、`.github/workflows/aca-bootstrap-trusted.yml`、`tests/test_aca_release.py`、`README.md`）与 `850b171`（caller 仅改固定 SHA `d921d53`→`0e6acbc`）。[PR #41](https://github.com/JumpStarGroup/copilot_sandbox/pull/41)，须以 merge commit 合并。
- **实施清单**：

| 任务 | 文件 | 预期 | AC | 验证 |
| --- | --- | --- | --- | --- |
| closeout 候选识别 | `aca_bootstrap.py` `check_candidate` | 仅精确 `Closeout: v0.1.10/51009766448/1`、版本 > v0.1.10、无其他标记 | 11a/13 | 单测 5 例 |
| 收尾只读核验 + 单次写入 | `closeout`、`closeout_release_evidence`、`closeout_manifest`、`verify_closeout_reopen` | 状态不符/变化零写入；写入值与原 run 相同 | 10a/11a/13 | 单测 5+9 例；只读预演（目标指纹除外） |
| 最终核验轮询 | `verify_continuation_apps` | web 零副本唤醒后通过；不放宽条件 | 10b/11a | 单测；预演 web 唤醒 |
| 受信作业 | `aca-bootstrap-trusted.yml` `closeout` | Environment 审批，只 checkout 受信代码 | 07a/09 | 工作流结构测试 |
| 文档 | README、设计 r16.2 | 说明边界 | — | 内容检查 |

- **测试差异**：新增 `test_bootstrap_closeout_release_is_bound_to_the_exact_failed_continuation`（5）、`test_closeout_verifies_exact_state_waits_for_scale_to_zero_and_writes_once`（5）、`test_closeout_release_evidence_binds_the_failed_v0110_run`（9）；`test_recovery_workflow_has_readonly_first_gate_and_requires_uploaded_evidence` 增加 closeout 作业断言。无删除/跳过/弱化。
- **开发验证**：清除 ACA/Azure/GitHub/DB 环境变量后 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short -rs tests\test_aca_release.py tests\test_migrations.py` 退出 0：**331 passed、5 skipped**（专用 MySQL 未配置，不计通过）。`py_compile`、`git diff --check` 通过；提交内容为 LF。
- **真实环境只读预演（21:05 更正）**：`closeout_readonly_rehearsal.py` 以本机 Azure CLI 用户与 `gh` 令牌调用 `closeout()`，只放行 GET 与 Log Analytics 查询，Environment 审批替换为窗口检查，`finish_continuation` 被捕获不发送。**更正**：20:5x 的“全部门禁通过”（`readonly-rehearsal.log`，`fingerprint_reused=2`）把 `target_fingerprint` 替换为对任意 64 字符串都相等的桩，两处目标指纹门禁实际未比较，该结论作废。
  - **真实指纹**（`readonly-rehearsal-real-fingerprint.log`）：本机从 Azure 推导的目标配置在第一处 legacy 比较（`original_artifact`）即 `bootstrap_original_manifest_mismatch`，零写入。说明本机推导值不等于不可读的 Environment Secret 组合，**本机无法验证这两道门禁**。
  - **显式跳过两处指纹**（`REHEARSAL_SKIP_TARGET_FINGERPRINT=1`，`readonly-rehearsal-fingerprint-skipped.log`，输出标记 `SKIPPED_NOT_VERIFIED`）：其余门禁 `outcome=ok`，160 秒，55 ARM GET、20 GitHub GET、2 日志查询、5 次 HTTP 探测；唯一拟写为 `verify→verified` 与 `2|closed|v0.1.10|492470586|ef41861…|51009766448|1|1`。
  - **指纹门禁的间接依据（非直接验证）**：closeout 的两处比较是 `original_artifact` 的 legacy 指纹（与 v0.1.10 run 的 `continuation_prepare`/`continuation_complete` 相同代码）和续接 artifact `17526901717` 的 target（由 v0.1.10 run 用真实 Secret 计算，并在 complete 复验后推进到 `verify`）；v0.1.10 run 两步均越过这些检查。B6→H 未修改 `target_fingerprint`、`original_artifact` 或目标配置解析；参与指纹的 12 个 Secret 最后更新于 2026-12-16/17，唯一今天更新的 `ACA_RELEASE_OIDC_SUBJECT`（07:59:30Z）不参与指纹且早于 run 开始（08:25:19Z）。若此后 Secret 不变，实际运行应得到相同指纹；**是否通过只能由获批运行证明**，不匹配时零写入停止。
  - runner OIDC、真实审批与标签写入只能在获批运行中验证。
- **证据**：`docs/evidence/aca-cloud-deployment/dev-closeout-20261222-2033/`（`backend.log`、`closeout_readonly_rehearsal.py`、`readonly-rehearsal.log`〔桩版本，作废〕、`readonly-rehearsal-real-fingerprint.log`、`readonly-rehearsal-fingerprint-skipped.log`）。
- **未完成**：r16.2 人类批准；Test 独立验证；PR #41 独立审核并 merge commit 合并、main CI；Entra/GitHub subject 切换到 `0e6acbc`；正式 Release `v0.1.11`（Closeout 标记、窗口）与 JumpXStar 当次审批；收尾后另行开启 PAT 更新/微信绑定开关（单独配置变更与授权）。
- **Issue**：阶段评论 [7951359739](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7951359739) 已追加并读回；PR #41 两项检查通过。
- **Issue 更正**：预演结论更正已同步 [7951594258](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7951594258) 并读回；PR #41 描述已同步更正。

#### 2026-12-23 09:56 +08:00：用户批准 r16.2，开始执行收尾链路

- **批准**：用户明确“批准你的建议，请立即开始执行”。设计 r16.2 已标记批准（含同 PR 两提交 + merge commit）；Test 独立验证与 PR 审核并行。
- **当前**：[PR #41](https://github.com/JumpStarGroup/copilot_sandbox/pull/41) head `850b171` 两项检查成功，`REVIEW_REQUIRED`，待 JumpXStar 审核并以 **Create a merge commit** 合并。无在途运行。
- **后续顺序**：合并 → 核验 `0e6acbc` 在 main 历史且 main CI 成功 → 切换 Entra `aca-test-bootstrap-complete` 与 GitHub subject 至 `0e6acbc` 并读回 → 创建 `v0.1.11`（`Closeout: v0.1.10/51009766448/1`）→ JumpXStar 当次审批 → 监控并读回标签。

#### 2026-12-23 10:12 +08:00：PR #41 合并、信任切换至 H、创建 v0.1.11

- **合并**：PR #41 由 JumpXStar 批准，2026-12-23T02:05:49Z 以 merge commit 合并，main=`529a6f9d786112495f22fb785163a6c32c5df62f`（parents `ef41861` + `850b171`）；`0e6acbc` 在 main 历史中，main caller 固定 `0e6acbc`。main CI `51224682316` 的 Backend checks、Web build 均成功。
- **信任**：切换前 Entra 与 GitHub Variable 均为 B6 且一致；原位更新 `aca-test-bootstrap-complete` subject 为 H，读回 subject 精确匹配，id/issuer/audiences 不变，应用仍仅 `aca-test-prepare`、`aca-test-bootstrap-complete` 两条凭据（前者未动）。GitHub Variable 读回 H；同名 Secret 更新时间 `2026-12-23T02:09:41Z`（值不可读）。
- **Release**：说明经 main 解析器校验（唯一 Closeout 标记、无其他标记、窗口 `2026-12-23T02:00:00Z–10:00:00Z` 满足 45 分钟入口预算）后创建 [v0.1.11](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.11)（target `529a6f9`）。run [51225397977](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51225397977)：候选校验成功，closeout 作业等待 `aca-test-bootstrap` 审批，recovery/continuation 作业 skipped。
- **待办**：JumpXStar 当次审批（防自批）；之后监控并读回 `verified` 与 `release-checkpoint`。

#### 2026-12-23 10:46 +08:00：v0.1.11 收尾零写入失败（MySQL 夜间停机），启动 MySQL 后创建 v0.1.12

- **v0.1.11**：JumpXStar 10:20 批准（`approve 51225397977/1`）。收尾作业约 9 分钟后报 `bootstrap_continuation_application_verification_failed`。失败后读回：续接检查点仍为 `verify`，无 `release-checkpoint`，迁移 Job 无新执行，四 App revision 不变，资源组 20 分钟内无成功 ARM 写入，确认**零写入**。
- **根因**：api/worker/keepalive revision 为 `Activating`；worker、keepalive 副本 `Waiting/NotRunning`，已重启 110 次以上，每次 `require_current_schema` 报 `Database connection failed after bounded retries`；API 就绪探针超时 1027 次。MySQL `mysql-sandbox-286c0155` 为 `Stopped`，ARM 活动显示 UTC 12-22 16:27:36 由主体 `da847d8c-ee71-44de-b462-6775e7d649a7` 执行 `stop`（12-21 同一时刻也有一次；12-22 01:33Z 由 admin 用户手动 `start`），疑为夜间自动停机。该主体在本租户 Graph 中查不到，资源组内也没有托管身份。门禁按设计拦截，收尾代码无缺陷。昨天 16:47 读回的 revision “Healthy” 不代表容器就绪，今后应以副本 ready 为准。
- **处置**：本机 Azure CLI 用户执行 `az mysql flexible-server start`（退出 0，读回 `Ready`）。约 5 分钟后 api/worker/keepalive 均为 `RunningAtMaxScale` 且容器 ready；`/api/health` 为 `status=ok, database=ok`。
- **v0.1.12**：收尾代码不检查先前收尾运行，同一 `Closeout` 标记、更高版本即可再次执行，无需改代码。说明经 main 解析器校验后创建 [v0.1.12](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.12)（target `529a6f9`，窗口不变）。run [51230989000](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51230989000) 候选校验成功，只进入 closeout 作业，等待 JumpXStar 审批。
- **风险**：如不处理，夜间停机会在北京时间 00:27 左右再次发生；收尾须在此之前完成，之后需要由负责人决定是否保留该停机计划。

#### 2026-12-23 10:55 +08:00：v0.1.12 收尾成功；单独开启 PAT 更新与微信绑定开关

- **收尾**：JumpXStar 10:48 批准（`approve 51230989000/1`）；run [51230989000](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51230989000) 两项作业成功，约 1 分钟。读回 web 标签：续接检查点 `1|verified|v0.1.10|…|51009766448|1|…`，`release-checkpoint` = `2|closed|v0.1.10|492470586|ef41861…|51009766448|1|1`，与预演拟写值一致。迁移 Job 无新执行（最新仍为 `rp1dmvj`），四 App revision 未变，`/api/health` 为 ok/ok。v0.1.10 续接至此正式完成。
- **开关（用户 12-22 20:29 选择“先收尾，再开开关”的第二步）**：以单独配置变更方式执行，前置条件为 PAT 激活已开、`APPROVAL_ONLY=false`、schema 0009（满足 ≥0005 与 ≥0007），且微信功能此前关闭、没有在途微信任务。本机生成新随机 Fernet 密钥（不输出、不落盘、不复用其他 Secret），以 ACA Secret `wechat-qr-key` 写入 API 与 worker。API 设置 `PAT_RENEWAL_AVAILABLE=true`、`WECHAT_BINDING_AVAILABLE=true`、`WECHAT_QR_KEY=secretref:wechat-qr-key`；worker 设置后两项。生成新 revision `ca-sandbox-api--0000001`、`ca-sandbox-worker--0000001`，镜像 digest 不变，约 1 分钟后容器 ready；两者启动后无错误日志，`/api/health` ok/ok。keepalive/web 未改动。
- **边界**：开关已打开，不等于功能通过真实环境验收。README 列出的微信门槛（二维码域名、扫码身份对应、ACP 认证、真实收发、Memory 恢复）及 Sandbox root 权限风险仍需在测试中确认；PAT 更新的 ADC 轮换与模型检查也需在真实目标上验证。回退方法：把对应开关设为 `false`（保留 Secret），不要删除数据库记录。
- **夜间停库**：用户说明这是公司管理制度，本轮不处理，后续再讨论。

#### 2026-12-23 14:50 +08:00：启用条件保活，暴露 lease_owner 超长缺陷；已回滚并完成本地修复

- **授权**：用户 14:20 明确“授权你启用 keepalive 功能”。
- **最小权限**：keepalive 只调用读 Sandbox、读 `egressDecisions` 和 `executeShellCommand` 三个接口。内置 `Container Apps SandboxGroup Data Owner` 覆盖 secrets 等全部数据面，权限过大，因此新建自定义角色 `JumpStar Sandbox Keepalive Data Operator`（`fe47182a-c1b8-4a2f-b28f-ad7fb9589d06`）。数据面动作只有 `sandboxes/read`、`sandboxes/egressDecisions/read`、`sandboxes/egress-decisions/read`、`sandboxes/executeShellCommand/action`，可分配范围仅 `sandbox-group-copilot`。已分配给 keepalive 身份 `id-sandbox-keepalive`（principal `a22823c0-…`），分配 ID `b0b0b9c1-…`；读回该身份只有 AcrPull 和这个角色。API/worker 的既有授权没有改动。
- **启用**：按 keepalive → worker → API 顺序设置 `CONDITIONAL_KEEPALIVE_ENABLED=true`，生成新 revision（keepalive `--0000001`、worker `--0000002`、api `--0000002`），初始均就绪。
- **缺陷**：约 3 分钟后 keepalive 进入崩溃循环（未就绪，重启 5 次）。`_claim` 写入 `lease_owner` 时报 `pymysql DataError 1406: Data too long for column 'lease_owner'`。lease_owner 由“主机名-uuid-周期 uuid”拼成，ACA 主机名有 46 个字符，总长约 120，超过列宽 `String(100)`；短主机名和 SQLite 测试都不会触发。worker/微信 worker 直接使用“主机名-uuid”（约 80），不受影响。崩溃发生在第一个 UPDATE 上，没有派发任何命令。
- **回滚**：立即把三个 App 都设回 `false`（api `--0000003`、worker `--0000003`、keepalive `--0000002`），读回开关为 false，副本 ready、0 次重启。自定义角色分配保留，开关关闭时不会被使用。
- **修复（本地，未提交）**：`backend/keepalive.py` 的 `_claim` 按数据库列宽截断整个 `worker_id` 前缀，保留完整周期 UUID 以保证唯一；不是专门截短主机名。`tests/test_keepalive.py` 新增 `test_lease_owner_fits_column_for_long_container_hostnames`，用 ACA 实际主机名格式验证，撤掉修复时该测试失败。`.github/workflows/aca-release-ci.yml` 把 `tests\test_keepalive.py` 加入 CI；此前 CI 没跑 keepalive 测试。
- **验证**：`python -m pytest -q -p no:cacheprovider tests\test_api.py tests\test_worker.py tests\test_migrations.py tests\test_aca_release.py tests\test_keepalive.py` → 542 passed, 6 skipped，退出 0。排除 e2e 的全量运行中，`tests/test_aca_first_deployment.py` 的 PowerShell 用例和 `docs/evidence/.../test_recovery_history.py` 有失败，在不含本次修复的基线上同样失败，与本次改动无关。
- **待办**：PR 合并（独立 reviewer）→ 发布新版本（JumpXStar 审批）→ 重新开启三处开关 → 观察 keepalive 至少一轮无 warning → 用 Env-3 做真实验证（使用 Copilot 超过 30 分钟不暂停；空闲时仍会暂停；管理员页面可见派发记录）。

#### 2026-12-23 16:54 +08:00：按用户选择确认方案 A

- **输入核对**：用户明确选择方案 A 并授权立即实现。此为对 `_claim` 租约持有人字符串长度缺陷的局部修复，不改变租约语义、数据库结构或外部接口；不需要独立设计或迁移。实现、测试和 CI 文件已在当前工作区，继续核对并验证，不提交、不推送。
- **实施清单**：1) `backend/keepalive.py` 按 `String(100)` 的实际列宽限制 `worker_id` 前缀，完整保留本轮 UUID；2) `tests/test_keepalive.py` 使用 ACA 格式长主机名核对写入值不超过列宽且保留本轮 UUID；3) `.github/workflows/aca-release-ci.yml` 将 keepalive 测试加入发布 CI。
- **变更结果**：复核方案 A 已按上述清单实现；本轮没有增加数据库迁移，也没有改变调用、调度及所有权校验行为。旧记录中的“截断主机名前缀”已更正为“截断整个 `worker_id` 前缀”。
- **开发验证**：仓库根目录执行 `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short tests\test_api.py tests\test_worker.py tests\test_migrations.py tests\test_aca_release.py tests\test_keepalive.py`，退出码 0，542 passed、6 skipped、57 warnings（76.88 秒）。6 个跳过为既有条件跳过；本轮未运行完整 E2E。结果覆盖 CI 新增的 keepalive 测试及现有发布相关后端选择集，不替代独立 Test 门禁或真实 ACA 验证。
- **Issue 同步**：已读回核验 [阶段评论](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7986310720)；未修改 Issue 正文、标签或状态。
- **边界/后续**：当前仍是未提交本地改动；提交、推送、PR、发布和重新启用线上开关均不在本轮授权内。部署前需先由独立 reviewer 合并并通过 CI；之后另行授权发布与真实环境验证。

#### 2026-12-23 17:05 +08:00：PR #42（keepalive 修复 + 切换日常发布入口），日常信任已配置

- **授权**：用户 16:59 授权“提交、推送、创建 PR 或发布”，并表示发布完成后由其本人打开 ACA keepalive 开关。
- **分支与提交**：从 main `529a6f9` 新建 worktree `C:\source\copilot_sandbox.worktrees\keepalive-lease-fix`，分支 `agents/keepalive-lease-owner-length`，只放修复相关文件，本工作区其余文档改动未混入。提交 `7e59cc4`（keepalive 方案 A、回归测试、CI 加 keepalive 测试）与 `afac73a`（caller 切日常）。[PR #42](https://github.com/JumpStarGroup/copilot_sandbox/pull/42) 请求 `JumpXStar` 审核。
- **为什么要切换入口**：现 caller 只调用 `aca-bootstrap-trusted.yml`，该受信 workflow 仅有 recovery/continuation/closeout 三条一次性路径，没有日常发布；v0.1.10 收尾已完成（续接检查点 `verified`、水位 `2|closed|v0.1.10|…`），因此新代码只能走 README“日常发布配置参考”第 5 步的日常入口。`aca-release.yml` 由已测试模板生成，仅把 SHA 填为已审阅 main `529a6f9d786112495f22fb785163a6c32c5df62f`。
- **发布前只读核查**：`aca-test` 有具名 reviewer、禁止自批、禁止管理员绕过、仅 `v*` Tag；12 个 Secret 与 1 个 Variable 存在。四 App：api/worker/keepalive 为 backend `sha256:918604f4…`、`ACA_RELEASE_GATE_REQUIRED=true`、`CONDITIONAL_KEEPALIVE_ENABLED=false` 一致，min≥1；web `sha256:57d41d81…`、min 0；均 Running。发布身份（`github-aca-test-bootstrap`）具备四 App 读/写/启停、web tags、迁移 Job 读/启动/执行读、ACR pull/push、日志查询等角色。日常 `update` 以当前模板 PATCH 仅替换镜像，保留 PAT/微信/保活等环境变量。
- **信任配置**：Entra 应用 `github-aca-test-bootstrap` 新增联合凭据 `aca-test-release`，subject 精确为 `…:environment:aca-test:event_name:release:job_workflow_ref:JumpStarGroup/copilot_sandbox/.github/workflows/aca-release-trusted.yml@529a6f9…`，读回 issuer/audience 正确。确认无在途 release 运行后，以 `--body` 写入 `aca-test` 的 `ACA_RELEASE_OIDC_SUBJECT`（更新时间 `09:03:47Z`，值不可读）。旧 `aca-test-prepare`（bootstrap@b2cb0e73）暂保留，日常发布验证成功后再撤销。
- **验证**：worktree 中 `tests\test_keepalive.py` 36 passed/1 skipped；caller 模板测试 `-k "callers_pass or caller_scope"` 3 passed；原工作区 CI 选择集 542 passed/6 skipped。PR CI 运行中。
- **下一步**：JumpXStar 审核合并 → main CI 通过 → 创建 v0.1.13（`Mode: rolling`、`Schema: 0009_keepalive_rules -> 0009_keepalive_rules`）→ JumpXStar 批准 `aca-test` → 读回四 App 新 digest/revision 及健康 → 交用户开启 keepalive 开关。

#### 2026-12-24 12:20 +08:00：v0.1.13 结果；提炼发布约定、标准操作手册与只读预演工具（本地，未提交）

- **v0.1.13 结果（补记）**：[运行 51294771935](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51294771935) 由 JumpXStar 审批，两个 job 均 success；日常发布入口首次运行即成功。读回 `release-checkpoint=2|verified|v0.1.13|…`，四个 App 换为新 digest（backend `a17ff229…`，web `3da9c3dd…`）。用户随后将三处 `CONDITIONAL_KEEPALIVE_ENABLED` 改为 `true` 并自行测试，反馈功能正常。
- **用户决定（12-24 11:54）**：继续使用固定 SHA 的信任方案，不改架构；提炼发布逻辑与 Release／候选之间的约定，并把“合入发布逻辑 → 改 Entra 联合凭据 → 改 GitHub Secret → 提 PR 改入口 SHA → 合入后只读预演 → 发 Release”固化为标准操作手册。
- **实现**（worktree `C:\source\copilot_sandbox.worktrees\keepalive-lease-fix`，分支 `agents/aca-release-runbook`，基于 main `a37f4f5`，未提交）：
  - `docs/development/aca-release-runbook.md`：第 1 节按 Release/GitHub、信任链、构建、迁移 Job 接口、App 运行时、Azure 状态六组列出约定及对应检查和错误码，并给出改动分类；第 2 节为日常发布；第 3 节为更新发布逻辑的 0～8 步（含冻结、新增而不是原位修改联合凭据、`--body` 写 Secret、入口 PR 经独立审核合入且 main CI 成功后才做只读预演、回退和清理）；第 4 节为预演用法。
  - `scripts/azure/aca_release_rehearsal.py`：加载指定 SHA 的受信发布逻辑，用本机 az/gh 身份只读运行。检查信任链（T 在受保护 main 且 CI 成功、候选处 caller 的固定 SHA、Entra subject、Secret 元数据、环境保护）、候选约定（构建上下文、Dockerfile、迁移 CLI 动作、App 启动模块、门禁/就绪/健康标记），以及受信逻辑首次写入前的全部门禁（检查点 decision、Alembic head、Job 模板与空闲、四 App 基线与探针）。非 GET 及非日志查询的请求一律拦截。
  - `tests/test_aca_release_rehearsal.py`：3 个用例，覆盖迁移动作解析、caller 固定 SHA 解析、cutover 建议；`.github/workflows/aca-release-ci.yml` 加入该测试；README 发布章节链接手册。
- **验证**：CI 后端选择集 545 passed、6 skipped（80.61 秒）；`git diff --check` 通过。对线上做只读预演（T=`529a6f9`，C=`a37f4f5`，next v0.1.14）：18 项全部 PASS，只有 GET，建议 `Mode: rolling`，证据见 [rehearsal-v0.1.14.log](../evidence/aca-cloud-deployment/dev-release-runbook-20261224/rehearsal-v0.1.14.log)。负例 `--next-tag v0.1.12` 在 `stale_release` 失败，未发生 Azure 写入。
- **边界**：预演不覆盖审批、OIDC 令牌交换、镜像构建、迁移回执和滚动更新；Secret 值不可读，只能核对更新时间。提交、推送和 PR 待授权；旧 Entra 凭据 `aca-test-prepare`、`aca-test-bootstrap-complete` 待用户确认后撤销。

#### 2026-12-24 13:30 +08:00：手册补充“是否需要发布”的判断规则

- **用户要求**：把“只改打包范围以外的文件时，不需要发布”具体化写进手册。
- **依据**：`aca_release.py` 的 `archive_context` 打包范围为 `backend`、`migrations`、`alembic.ini`、`requirements.txt`、`frontend`、`infra/aca-release-gate.sql`；`backend/Dockerfile` 复制 requirements、backend、migrations、alembic.ini、gate SQL，`frontend/Dockerfile.aca` 只用 `frontend`；`.dockerignore` 排除 `tests` 等。
- **变更**：`docs/development/aca-release-runbook.md` 新增第 1.8 节：打包范围与镜像对应表；用 web 标签 `release-checkpoint` 第 5 段取得上次已验证 commit，并对打包范围做 `git diff --stat` 的判断命令；不需要发布的改动清单及注意事项（CI 文件名/job 名不能改、受信发布逻辑与入口须走第 3 节、infra 与 ACA 配置不靠发布生效）；反向清单（`backend/`、`frontend/` 下任何文件和依赖变化都需要发布）；说明现有机制不会自动跳过无变化发布。第 2 节增加第 0 步“先按 1.8 判断”。
- **验证**：在线上实测该命令：`release-checkpoint` 为 `verified|v0.1.13|…|a37f4f5`，等于当前 main，打包范围差异为空，即当前无需发布；本分支改动在打包范围内也为空。首版命令用带引号的 JMESPath，在 PowerShell 中报 `invalid jmespath_type`，已改为读取全部标签再用 PowerShell 取值，重跑通过。`git diff --check` 通过。
- **状态**：仍为本地未提交改动，等待提交/PR 授权。

#### 2026-12-24 13:40 +08:00：手册“是否需要发布”改为只依赖 GitHub

- **用户指出**：当前开发机能运行 `az` 是特例；以后业务开发机没有 Azure 权限，只通过 GitHub Actions 发布，手册不能要求客户端执行 `az`。上一版第 1.8 节的判断命令读取 Azure 标签，确实依赖 Azure 权限。
- **变更**：第 1.8 节改为用 `gh run list --workflow aca-release.yml --status success --limit 1` 取上次成功发布的 `headSha`，再对打包范围做 `git diff --stat`；补充网页方式；说明 v0.1.13 起每次成功运行即一次完整部署，更早的 bootstrap 运行不能作依据；Azure 标签仍是权威记录，仅供发布维护者核对。手册开头新增“角色与权限”表（业务开发者、审批人、发布维护者、Entra 管理员）。第 2 节：只读预演标为需要 Azure 只读权限的推荐项，无权限可跳过并说明如何填写 `Mode`／`Schema`；结果确认改为以 Actions 运行摘要为主。
- **验证**：实测 `gh` 命令返回 v0.1.13 的 `a37f4f5`，与 Azure 标签一致；打包范围差异为空。`git diff --check` 通过。
- **状态**：仍为本地未提交改动。

#### 2026-12-24 13:45 +08:00：手册明确 App 团队与 Infra 团队分工

- **用户要求**：强调 `aca_release_rehearsal.py` 只给有 Azure 权限的发布维护者（Infra 团队）使用，与负责业务开发的 App 团队区分。
- **变更**：`aca-release-runbook.md` 开头的角色说明改为 App 团队（只有 GitHub 权限，不运行 `az`）与 Infra 团队（Azure 只读权限；其中 Entra／平台管理员改联合凭据）；第 2 节第 2 步写明预演仅由 Infra 团队执行，App 团队自行填写 `Mode`／`Schema` 或请 Infra 代为预演；第 3 节注明整体由 Infra 团队执行；第 4 节标题改为“只读预演（仅限 Infra 团队）”并加使用者说明；第 1.8 节工具一行注明仅供 Infra 团队。`aca_release_rehearsal.py` 模块说明补充使用者；README 链接处补充同一说明。
- **验证**：`tests\test_aca_release_rehearsal.py` 3 passed；脚本 `--help` 正常；`git diff --check` 通过。仍为本地未提交改动。

#### 2026-12-24 13:50 +08:00：提交手册 PR #43；Entra 应用盘点

- **PR**：用户授权提交、推送并创建 PR。分支 `agents/aca-release-runbook`（基于 main `a37f4f5`），提交 `bd15962`，[PR #43](https://github.com/JumpStarGroup/copilot_sandbox/pull/43) 请求 `JumpXStar` 审核。只含手册、预演脚本及测试、CI 选择集和 README；暂存时核对不触及镜像打包范围、受信发布逻辑和入口文件。合并后无需发布。
- **Entra 应用只读盘点**（用户将自行撤销旧凭据，先讨论）：
  - `github-aca-test-bootstrap`（`b5d03678…`，12-16 创建）：发布身份。无 secret；联合凭据 `aca-test-prepare`（bootstrap@b2cb0e7，已不用）、`aca-test-bootstrap-complete`（bootstrap@0e6acbc，收尾已完成）、`aca-test-release`（日常发布，在用）；持有 11 个最小权限自定义角色分配。
  - `aca-test-bootstrap-complete` **应用**（`4a19e881…`，12-16 02:50 创建，比上者晚 3 分钟）：与上面的同名联合凭据不是一回事。它有服务主体，但**没有任何角色分配**、无 secret；唯一联合凭据绑定 `aca-bootstrap-trusted.yml@4c1fee2`（PR #13 合并、v0.1.0 调用的旧 SHA）。从未被 GitHub 配置引用（Secret 中的 client ID 指向 `b5d03678…`），推断为首次配置时误建的独立应用。无权限、无引用，可删除。
  - `copilot-sandbox-poc-worker`（`ce352f0f…`，11-22 创建）：本机原生开发的 Azure 服务主体，本机 `.env` 的 `AZURE_CLIENT_ID` 指向它；有一个 client secret（2027-05-21 到期）；在 `sandbox-group-copilot` 上有 `Container Apps SandboxGroup Data Owner`。ACA 线上的 API/worker 使用托管身份，不用它。属于当前机器的本地开发凭据，与“App 团队无 Azure 权限”的目标需另行规划。
  - `GitHub Enterprise Managed User`（`f0543e9c…`，10-23 创建）：GitHub EMU 的 SAML 单点登录应用，截图第 5 个未显示的应用；与本项目发布无关，**不能删除**。
  - `ExchangeOnlineApp-…`：与本项目无关。

#### 2026-12-24 13:57 +08:00：PR #43 合入；Entra 旧信任与误建应用已清理

- **PR #43**：`JumpXStar` 在已审 head `bd15962` 上批准，05:55:30Z 合入，main=`c2f9faf`；[main CI 51521892656](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51521892656) 的 Backend checks、Web build 均成功。入口仍固定 `aca-release-trusted.yml@529a6f9`，未改受信逻辑。按手册第 1.8 节，`a37f4f5..c2f9faf` 在打包范围内无差异，**无需发布**。
- **Entra（用户在 Portal 操作，本会话只读读回）**：
  - `github-aca-test-bootstrap`（`b5d03678…`）只剩联合凭据 `aca-test-release`，subject 精确为 `…:environment:aca-test:event_name:release:job_workflow_ref:…/aca-release-trusted.yml@529a6f9…`，issuer/audience 正确；`aca-test-prepare` 与 `aca-test-bootstrap-complete` 两条已删除。服务主体仍有 11 个角色分配，未改。
  - 误建应用 `aca-test-bootstrap-complete`（`4a19e881…`）已于 05:52:20Z 删除，位于“已删除的应用程序”，30 天内可恢复。
  - 现存应用：`github-aca-test-bootstrap`、`copilot-sandbox-poc-worker`（本机开发身份，保留待议）、`GitHub Enterprise Managed User`、`ExchangeOnlineApp-26-04-15-01`（与本项目无关）。
- GitHub `aca-test` 的 `ACA_RELEASE_OIDC_SUBJECT` 未改（更新时间仍为 12-23 09:03:47Z），与剩余凭据一致。bootstrap 流程已无法换取 Azure 令牌，符合设计第 231/250/279 行“收尾后撤销 bootstrap 信任”的要求。

#### 2026-12-24 14:10 +08:00：本地工作区整理，文档同步 PR #44

- **用户决定**（结构化表单）：阶段文档提交到 main（docs-only PR）；本地证据移到主仓库 `docs/evidence`；删除已合入 main 的本地分支；主仓库切回 main。
- 删除临时 worktree `keepalive-lease-fix`（无未提交改动，分支已在 main）。
- 主仓库 `C:\source\copilot_sandbox` 丢弃 `scripts/start.py` 的一行空行删除，切回 main 并快进到 `c2f9faf`；两个 stash 保留。
- 核对 main 上 4 份文档与本工作区基线 `850b171` 完全一致后，在主仓库分支 `agents/aca-docs-sync` 复制 5 份文档（仅新增 488 行），扫描未发现凭据样式内容，提交 `241c07d`，创建 [PR #44](https://github.com/JumpStarGroup/copilot_sandbox/pull/44) 请 `JumpXStar` 审核。只改 `docs/`，合并后无需发布。
- `docs/evidence/` 被 `.gitignore` 忽略：本工作区 53 个忽略项（422 个文件）以“不覆盖已有文件”方式复制到主仓库同路径，预检无冲突，逐文件 SHA-256 校验 422/422 一致后删除源。
- 删除已合入 main 的本地分支：`agents/aca-actions-existing-env`、`agents/aca-caller-b6`、`agents/wechat-acp-integration-copilot-sandbox`、`agents/wechat-acp-integration-sandbox`、`feat/sandbox-conditional-keepalive`、`feat/sandbox-pat-renewal`（此前已删 `agents/aca-release-runbook`、`agents/keepalive-lease-owner-length`）。远程分支未删除。
- 保留：本工作区（用户未选择删除）及其分支 `agents/aca-closeout-v0110`；`copilot_sandbox-native-local-development` 及 `feat/native-local-development`（含 4 个未跟踪旧证据目录）。
- **14:10 补充（完成所选清理）**：主仓库 `C:\source\copilot_sandbox` 最终切回 `main`（`c2f9faf`）。为删除仍被工作区占用、但已合入 main 的分支，将本工作区与 `copilot_sandbox-native-local-development` 改为 detached HEAD（工作区文件和未提交/未跟踪内容不变），随后删除本地分支 `agents/aca-closeout-v0110`、`feat/native-local-development`。剩余本地分支仅 `main` 与尚未合入的 PR #44 分支 `agents/aca-docs-sync`。两个工作区目录本身按用户选择保留。
