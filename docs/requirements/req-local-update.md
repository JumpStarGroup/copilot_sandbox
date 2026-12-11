# 本机更新：标准命令与文档需求

- 任务：`local-update`
- 版本：v0.6
- 修订日期：2026-12-10
- 阶段：文档范围已确认；原新增更新脚本方案取消
- 工作目录：`C:\source\copilot_sandbox`；分支：`main`
- Issue：未关联；沿用本轮仅本地工作授权，不访问 GitHub
- 输入：[项目工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[README](../../README.md)、本轮用户请求及反馈
- 当前变更基线：`baad0f0666fd1bea59dbba2bd4adf0c909bfce33`；工作区另有未跟踪的[双模式测试报告](../testing/test-native-container-coexistence.md)，不得覆盖或当作更新验证通过证据。

## 目标与已明确范围

用户最初要求固定更新脚本，随后确认 native 已有显式迁移和启动入口，不需要重复增加 update；container 优先使用 Docker Compose 原生命令。

2026-12-08 14:50 用户明确：“采用标准的命令，清晰的文档即可，而不是动不动就封装”，并要求进一步说明 container 模式的数据库 schema 更新。
该决定替代 v0.2 的双模式独立更新脚本范围；本轮不创建 `scripts/update.py`，不扩展 `scripts/start.py`，不修改 Compose、应用或迁移实现。

交付为 README 入口和[本机容器更新与数据库迁移说明](../development/local-container-update.md)，包含可重复使用的标准命令、数据库备份、显式 Alembic 迁移、版本和健康核验、失败边界。
获取远程源码仍是独立步骤；不能将当前工作目录未经远程核对地称为远程最新版本。

## 已确认的操作约定

### container

无 schema 变化时使用标准 Compose 构建、重建应用和健康等待。
有 schema 变化时明确说明：构建当前源码镜像，停止目标库全部写入者，备份，使用新 API 镜像执行 Alembic，
核对实际版本后重建应用并等待健康。保留现有 MySQL 容器和数据卷，不升级 MySQL 软件版本。
这些步骤由执行者逐步运行并检查，不再承诺新增程序负责自动编排。

### native

不新增 update；依赖变化时按需更新项目隔离环境。由用户先在原启动终端 Ctrl+C，
确认写入者停止并备份，然后使用 `scripts/start.py migrate` 和既有启动命令；实际参数为位置参数 `migrate`，不是 `--migrate`。
现有入口不自动备份或停止其他会话，不将原生前端构建新增为更新步骤。

原生数据库可位于本机 MySQL 或已经发布到 loopback 端口的容器 MySQL；仍须符合现有连接配置。此次不自动发布数据库端口、创建账号或搬运数据。

用户此前选择的 `manual-native-lifecycle` 继续适用；不增加自动停止/重启、跨终端进程接管或常驻进程管理。

## 安全、兼容与失败

- 命令实际执行会修改所选环境；本轮说明文档不等于已获准升级现有服务。
- 数据库更新仅指 Alembic schema 升级，不代表 MySQL 软件版本升级。
- 标准命令可重复使用；每次备份使用独立位置，不能覆盖上次可用备份。
- 明确给出退出码检查；备份失败不得迁移，迁移失败不得继续启动或宣称成功。MySQL DDL 不保证整体回滚。
- 不执行清库、删卷、自动 downgrade、静默回滚、自动 Git 操作或云资源操作。
- 备份含业务敏感数据，留在本机受控且被 Git 忽略的位置；不得把配置凭据放入日志或命令行输出。
- 明确直接 Compose 与 Python 启动器的区别：不按 `RUN_MODE` 分流、终端同名变量可以覆盖文件，不能声称保留了启动器的环境隔离。
- 停写的前提包括所有使用该业务库的应用和 worker 已停止；不同模式共存时推荐独立业务库，不声称已验证同库双 worker。
- container 恢复 worker 后可能处理历史 Azure 任务，必须明确提示。
- 保持现有启动、迁移入口行为；不顺手修复已记录的两项前端回归。

## 验收标准

| 标识 | 可验证结果 |
| --- | --- |
| AC-01 | 提供标准 Compose 命令与清晰文档，不新增更新脚本或子命令，不动态生成脚本。 |
| AC-02 | 文档区分构建、重建、重启和 schema 迁移；有迁移时说明完整顺序，不重建 MySQL 或删卷。 |
| AC-03 | native 仅引用既有显式迁移及启动入口，说明手动停止、备份及按需更新依赖，不承诺新增自动化。 |
| AC-04 | container 备份使用独立位置，先检查 dump 成功和非空再迁移，不使用 PowerShell 文本重定向保存 SQL。 |
| AC-05 | 各阶段给出失败停止规则，说明 MySQL DDL、部分服务启动及恢复限制，不伪造成功或自动回滚。 |
| AC-06 | 显式指定项目、配置和编排，说明目标核对、凭据保护及 Compose 环境变量优先级差异。 |
| AC-07 | README 链接到实际命令说明，核对本机迁移 head、CLI 参数和文档一致性；不把静态检查当作实际升级通过。 |

## 复杂度、确认及下一步

v0.2 的编排实现已取消。本轮仅说明仓库既有 Compose 和 Alembic 能力，不修改数据结构、执行器或产品行为，
按纯文档简单任务处理，无须为新增程序进行独立架构设计。数据库实际更新仍需环境和执行授权，本文不授予该权限。

- 确认来源：2026-12-08 14:50 用户本轮原文；仅重新确认受影响的方案，取消旧脚本开发范围。
- 产物：[README](../../README.md)、[标准命令说明 v1.3](../development/local-container-update.md)、本文 v0.6。
- 应用代码开发和后端/Web 测试：不适用；没有产品或运行配置变更。
- 文档检查：本轮已完成，见下节；未进行独立 Test，不宣称独立测试通过。
- 助手执行现有环境更新：未获授权；用户自行执行的构建反馈见下节，不能视为助手停机或迁移授权。业务接受及发布审批未发生。
- 下一步：交付纠正后的说明；用户重试构建成功后再继续停写、备份及迁移，不自动编排。

## 首版只读与静态核验（v1.0）

- `python -m alembic heads`：退出码 0，当前本机源码目标为 `0005_pat_renewal (head)`，不连接业务库。
- 本机 PowerShell `7.6.10`、Docker Compose `v5.8.1`；通过 CLI 帮助核对 `run --rm --no-deps -T`、
  `exec` 及 `up --no-deps --force-recreate --wait --wait-timeout` 参数。
- 使用 PowerShell Parser 解析 README 新增命令及操作说明的全部 PowerShell 代码块：8 个，无语法错误。
- 用合成配置及 `--env-file NUL` 执行只读 `docker compose config --format json`：
  服务为 `api/mysql/web/worker`，迁移目标与 worker 使用同一合成业务库；
  当前主编排与当前历史三文件组合的服务和卷配置一致。不读取私人配置，不调用容器生命周期操作或业务数据库。
- 本地文档链接检查 29 项，代码围栏配对；备份路径被现有 Git 规则忽略；`git diff --check` 退出码 0。
- 未构建镜像、备份真实数据、执行真实迁移或重建应用；这些静态检查不能作为实际环境升级或恢复演练通过证据。

## 执行反馈与文档纠正

- 2026-12-08 15:09，用户自行执行标准构建，API/worker 在下载 Python 包时遇到
  `files.pythonhosted.org` TLS 握手失败；日志中 Web 镜像已产出，整次构建仍非零退出。
  所贴步骤未进入停止、数据库备份、迁移或应用重建；不能据此认定这些阶段通过。
- v1.1 补充现有 `PIP_INDEX_URL` 构建参数的 HTTPS 包源重试命令，保留证书校验，
  明确多服务构建部分成功不等于运行容器已经更新。此前隔离测试的镜像源成功不是本轮重试成功证据。
- 用户实际进入 Windows PowerShell，而首版文档要求 PowerShell 7。
  备份说明改为显式进入容器 shell 执行 `mysqldump`，再返回原 PowerShell 复制备份，
  避免 Windows PowerShell 5.1 的嵌套引号透传问题；不增加封装或改变已有启动器。
- 此修订仅补充既有标准命令的故障处理和兼容说明，不增加产品、数据库或云端操作权限。
- v1.1 静态核验：真实 Windows PowerShell `5.1.26100.9711` 和 PowerShell `7.6.10`
  分别解析 README 新增命令与操作说明的 10 个 PowerShell 代码块，均无语法错误；
  Windows PowerShell 5.1 的原生进程传参探针确认 `BACKUP_NAME` 参数完整传递，未操作 Docker 容器。
- 使用合成配置和 `docker compose build --print --build-arg ... api worker`，
  确认 HTTPS 源参数传给两个构建目标，未实际构建、下载依赖或重启服务；`git diff --check` 退出码 0。
- 助手本轮未重新验证镜像源网络可用性，也未备份或迁移真实数据库；不能宣称用户重试构建已成功。

## Shell 示例范围修订

- 用户进一步明确命令可以使用 CMD/Bash，Linux 首选不是 PowerShell。
- v1.2 改为 Linux Bash 优先、Windows CMD 并列；公共 Compose 命令使用不含宿主机路径分隔符的编排文件名，
  两平台备份分别使用本机变量、独立目录、文件检查和哈希工具，不再要求 PowerShell。
- 仍仅提供标准命令与文档，不新增 `.sh`、`.cmd` 封装或更新执行器；容器内 `mysqldump` 和既有迁移流程不变。
- 文档明确 `|| exit 1` 会退出本次维护 shell，CMD 交互示例与批处理 `for` 百分号写法不同；
  不把 PowerShell、CMD 和 Bash 的语法混用。
- v1.2 核验：通过本机 Git Bash 的 `bash -n` 解析 12 个 Bash/sh 代码块；
  13 条不同公共 Docker 命令分别在 Bash 和真实 CMD 中以 Python 参数探针替代 Docker 执行，参数一致。
- 按 CMD 交互式逐行语义核验备份保护：非空文件通过，空文件及缺失文件退出码均为 1，且不进入后续清理；
  仅使用会话内自有合成文件，已清理。初次检查器曾因调用 CMD 的引号、环境键大小写及将多行折叠为一行失败，
  修正检查器后重验；未把检查器失败当作业务迁移失败，也未执行 Docker 生命周期操作。
- 本地链接检查 30 项，围栏配对、更新说明无 PowerShell 代码块；`git diff --check` 退出码 0。
  Git Bash 静态核验不等于已在 Linux 部署；未实际重试构建、备份真实数据、升级或恢复数据库。

## v1.3 文档纠正：保活升级及交互终端错误保留

- 2026-12-10 用户在 CMD 执行首版默认构建步骤后反馈终端以 1 退出。只读构建历史记录
  `0uf8jaxrc7e218z4updxdwm63` 显示 `pip install` 访问 `files.pythonhosted.org` 时 TLS 握手失败；
  context 和配置解析检查均返回 0。终端被关闭是 `|| exit 1` 的效果，不是地址错误证据。
- 同轮此前已核对：源码 head 为 `0009_keepalive_rules`，运行 API/worker 的迁移文件及业务库为 `0007_wechat_attempts`；
  新 keepalive 因 schema 不匹配重启。不能只构建 keepalive 或仅重建旧 API/worker 容器代替完整升级。
- 在独立分支 `docs/fix-container-update-guide` 纠正现有文档：构建、停写和重建清单包含 keepalive；
  更新目标版本；默认包源和替代 HTTPS 包源明确二选一；交互命令不再使用退出当前终端的失败后缀。
- 交互步骤明确逐条执行并立即检查 CMD/Bash 退出码，备份缺失/非空检查仍返回非 0 且显示错误，
  不再承诺整段粘贴自动编排。此变更不创建执行器、不弱化 schema 校验或迁移备份前提。
- 本轮只进行本地文档纠正及只读故障调查，不改变现有服务、数据库、Azure 模板或云资源，
  不提交、推送或同步 Issue；不覆盖历史验证及已记录失败。
- v1.3 文档检查：13 个 Bash/sh 代码块通过 `bash -n`；构建/停写/重建清单包含 keepalive，
  代码块无退出宿主机终端的 `|| exit` 后缀，35 项本地链接存在，围栏配对，`git diff --check` 退出码 0。
- 真实 CMD 合成检查：备份缺失、空文件均打印 ERROR 且返回 1，两个非空文件检查返回 0，
  四个场景均保留宿主机终端。仅使用本会话临时文件并清理，没有构建镜像、备份真实数据或执行迁移。
