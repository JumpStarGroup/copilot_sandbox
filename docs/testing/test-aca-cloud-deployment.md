# ACA 四 App 发布独立验证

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
