# 本机容器更新与数据库 schema 迁移

- 任务：`local-update`；文档版本：v1.3；修订日期：2026-12-10。
- 依据：[需求及故障反馈 v0.6](../requirements/req-local-update.md)、[README](../../README.md) 和当前 Compose、Dockerfile、Alembic 配置。
- 本文维护标准命令，不新增更新脚本，不更改应用或迁移实现。本轮没有执行现有环境的停止、备份、迁移或重建。

## 1. 区分代码更新和数据库更新

| 操作 | 实际效果 |
| --- | --- |
| `docker compose build` | 用当前工作目录源码构建镜像；不会替换运行中的容器，也不会迁移数据库。 |
| `docker compose up -d --build` | 先构建，再创建或重建有变化的服务；不会自动执行 Alembic。 |
| `docker compose restart` | 重启原容器；不会换成新镜像，也不会重新读取配置文件。 |
| `alembic upgrade head` | 在指定业务库执行新镜像内已有的版本迁移；不升级 MySQL 软件版本。 |

获取源码是独立步骤；这里的“新镜像”指由当前工作目录构建，不表示命令会自动拉取 Git 代码。
构建缓存会正常检测源码变化，不需要例行使用 `--no-cache`。

如果仅有应用代码变化，数据库已经与候选版本匹配，按 README 中的 Compose 构建/启动命令即可。
如果包含新迁移，则按下列顺序执行：

**构建 → 停止写入 → 备份 → 迁移 → 核对版本 → 重建应用 → 验证健康。**

## 2. 执行前提与目标

- **Linux 默认使用 Bash，Windows 使用 CMD，不依赖 PowerShell。** 在仓库根目录执行；
  Docker Compose 须支持 `--wait`。下文公共 Docker 命令在 Bash/CMD 中相同，
  第 5 节仅选择对应平台的备份示例，不要混用变量语法。
- **本文是交互式逐条操作说明，不是可以整段粘贴的自动更新脚本。每执行一条命令，检查成功后才执行下一条；
  任一命令失败，留在终端查看错误并停止后续步骤。** 不再使用会关闭整个终端的 `|| exit 1`。
  CMD 可在命令后立即运行 `echo %ERRORLEVEL%`，Bash 可立即运行 `echo $?`；0 表示该命令成功，非 0 时不得继续。
  退出码须在其他命令改写它之前检查；成功后仍须人工核对实际目标和版本。
- 本文用于已有的本机 HTTP 项目，且其 MySQL 已经健康运行；不是首次创建数据库或 Azure 部署流程。
- 命令显式指定原项目名 `copilot_sandbox` 和 [compose.local-http.yaml](../../compose.local-http.yaml)。
  项目名决定默认容器、网络和卷归属，不能为“更新”而换一个新项目名。
  若实际项目名不同或有额外自定义编排文件，须统一调整下文所有命令，不能遗漏原有自定义设置。
  当前主编排已包含 worker、keepalive 和 PAT 配置透传，无须再叠加历史 worker/PAT 文件来开启这些能力。
- 自行确认 Docker context、`DOCKER_HOST` 等客户端设置确实指向获准的本机环境，不在此流程中切换目标。
- 私人配置应使用匹配的容器数据库地址、原业务库和账号；本次不要顺带改库名或轮换数据库密码。
  已有 MySQL 卷不会因修改 `MYSQL_*` 初始化参数而自动变更账号或密码。
- 显式填写与 `WEB_PORT` 匹配的 `PUBLIC_BASE_URL`，例如 `http://127.0.0.1:8080`，并设置本机 HTTP 所需的 `COOKIE_SECURE=false`。
  直接 Compose 不按 `RUN_MODE` 选择模式，也不提供启动器的配置规范化。
- **终端环境变量的优先级高于 `--env-file` 文件中的同名变量。**
  先核对当前会话中是否存在旧的数据库、Azure、PAT、端口等覆盖；`config --quiet` 只检查编排能否解析，不证明目标正确。
  不要把完整渲染后的配置、容器环境或凭据发到聊天和共享日志。
- 停止任何使用同一业务库的原生服务、其他 worker 或外部写入者。Compose `stop` 只管理本项目容器；
  它不等于业务任务已排空。先核对进行中的 Azure 操作和历史任务，准备好维护窗口。
- 保留升级前的代码版本、镜像标识和私人配置作为恢复依据；备份目录仅允许授权用户访问。
  下文 `backups` 及 SQL 文件已被 Git 忽略，但忽略规则不是访问控制或备份恢复验证。
- 每步成功后再继续。失败时不要直接跳到启动步骤；恢复 worker 后仍可能处理历史 Azure 任务并产生费用。

以下构建、迁移和启动应使用同一份源码、配置及镜像，不要在步骤之间再编辑代码、切换分支或更改目标。

## 3. 检查配置并构建新应用镜像

```sh
docker context show
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml config --quiet
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml ps
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml images
```

人工核对 `ps` 中的 MySQL 已健康运行，并私人留存 `images` 中的升级前镜像标识。
然后分别构建后端和前端镜像。**后端构建选择以下两种方式之一，不要先后重复执行；
如果此前默认 PyPI 下载已失败，直接使用下一小节的 HTTPS 包源命令。**

默认网络可正常访问 PyPI 时：

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml build api worker keepalive
```

后端成功后构建 Web：

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml build web
```

这些命令只构建应用镜像，不重建或拉取新版 MySQL。四个应用镜像都成功后才进入第 4 节。
`up --force-recreate` 不会自动把旧镜像更新为当前源码；新 API、worker、keepalive 和 Web 必须来自同一候选版本。

### Python 包下载出现 TLS 握手失败

若错误是构建中的 `pip install` 访问 `files.pythonhosted.org` 出现
`SSLV3_ALERT_HANDSHAKE_FAILURE`，说明当前构建网络到该下载端点的 TLS 握手失败，
不是数据库 schema 错误，也不是要求启用 SSLv3。仅凭此日志不能确定是代理、网络路径还是端点问题。

[backend/Dockerfile](../../backend/Dockerfile) 已支持 `ARG PIP_INDEX_URL`，无需修改 Dockerfile、
依赖清单或本机 pip 配置。可为这次 API/worker/keepalive 构建显式指定认可的 HTTPS 包源；
下例使用此前隔离验证成功的清华 PyPI 镜像，不代表当前网络已再次验证：

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml build --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple api worker keepalive
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml build web
```

不要使用 HTTP 包源、`--trusted-host` 或关闭证书校验来绕过此错误；如替代 HTTPS 源仍失败，
先检查 Docker Desktop 的网络、代理和组织 CA 配置，不继续停机或迁移。
该参数是构建参数，不能只在宿主机设置同名变量并假设 Compose 会自动传入构建。

多服务构建可能部分成功：例如 Web 镜像标签已更新，而后端镜像失败。
`build` 本身不会替换正在运行的容器；不要只更新成功的 Web 后就宣称整站已更新。
全部构建成功后再进入第 4 节；第 7 节直接使用已构建镜像，不额外添加 `--build`。

## 4. 停止本项目的应用，保留 MySQL

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml stop web worker api keepalive
```

再次确认其他使用该业务库的写入者也已停止。不要执行 `down -v` 或删除数据库卷。

## 5. 备份现有业务库

以下命令使用**运行中的 MySQL 容器原有账号和库名**，须与本次迁移的 `DATABASE_URL` 对应。
密码仅由容器内 shell 读取并传给 `mysqldump` 的环境，不拼入宿主机命令行。
先在 Linux 容器内生成 SQL，再复制到宿主机，避免宿主机文本重定向改变 SQL 编码。

### 5.1 Linux：Bash

在宿主机 Bash 中创建独立备份目录，然后进入 MySQL 容器 shell：

```bash
umask 077
mkdir -p "$PWD/backups/container-schema"
BACKUP_DIR=$(mktemp -d "$PWD/backups/container-schema/backup.XXXXXXXXXX")
DUMP_NAME="before-schema-${BACKUP_DIR##*/}.sql"
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml exec --env "BACKUP_NAME=$DUMP_NAME" mysql sh
```

进入容器后执行以下两行，`mysqldump` 结束后自动返回原 Bash。
返回后立即检查 `echo $?`，非 0 时停止，不继续复制或迁移：

```sh
umask 077
MYSQL_PWD="$MYSQL_PASSWORD" exec mysqldump --user="$MYSQL_USER" --single-transaction --quick --no-tablespaces --set-gtid-purged=OFF --result-file="/tmp/$BACKUP_NAME" --databases "$MYSQL_DATABASE"
```

返回原 Bash 后复制、检查文件非空并计算哈希，然后只清理本次容器内临时文件：

```bash
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml cp "mysql:/tmp/$DUMP_NAME" "$BACKUP_DIR/$DUMP_NAME"
test -s "$BACKUP_DIR/$DUMP_NAME" || { echo "ERROR: backup missing or empty; stop here." >&2; false; }
sha256sum "$BACKUP_DIR/$DUMP_NAME"
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml exec -T mysql rm -- "/tmp/$DUMP_NAME"
```

### 5.2 Windows：CMD

在 CMD 命令提示符窗口中逐条执行。随机目录名用于区分每次备份；如果目录已存在，停止而非复用。
开始备份前确认目录 ACL 仅允许授权用户访问。

```cmd
set "BACKUP_ID=%RANDOM%-%RANDOM%-%RANDOM%"
set "BACKUP_DIR=%CD%\backups\container-schema\%BACKUP_ID%"
set "DUMP_NAME=before-schema-%BACKUP_ID%.sql"
mkdir "%BACKUP_DIR%"
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml exec --env "BACKUP_NAME=%DUMP_NAME%" mysql sh
```

进入容器后执行以下两行；这里是 Linux shell，不是 CMD：

```sh
umask 077
MYSQL_PWD="$MYSQL_PASSWORD" exec mysqldump --user="$MYSQL_USER" --single-transaction --quick --no-tablespaces --set-gtid-purged=OFF --result-file="/tmp/$BACKUP_NAME" --databases "$MYSQL_DATABASE"
```

`mkdir` 如因目录已存在或权限问题失败，不得进入容器，先处理目录问题。
`mysqldump` 结束后自动返回原 CMD；立即检查 `echo %ERRORLEVEL%`，非 0 时停止。
成功后按下列顺序逐条检查；缺失或空备份的检查会返回非 0 并打印 ERROR，但不关闭当前 CMD：

```cmd
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml cp "mysql:/tmp/%DUMP_NAME%" "%BACKUP_DIR%\%DUMP_NAME%"
if not exist "%BACKUP_DIR%\%DUMP_NAME%" (echo ERROR: backup file missing; stop here. & cmd /c exit 1)
for %I in ("%BACKUP_DIR%\%DUMP_NAME%") do if %~zI LEQ 0 (echo ERROR: backup file empty; stop here. & cmd /c exit 1)
certutil -hashfile "%BACKUP_DIR%\%DUMP_NAME%" SHA256
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml exec -T mysql rm -- "/tmp/%DUMP_NAME%"
```

以上 `for %I` 用于交互式 CMD；如自行保存为 `.cmd` 文件，该行的 `%I`、`%~zI` 须分别写为 `%%I`、`%%~zI`。

### 5.3 备份检查边界

不要在备份与复制之间更换宿主机终端，否则会丢失路径变量。
这里的 `/tmp` 是 Linux MySQL 容器内路径；宿主机备份位于本次独立的 `backups` 子目录，
Linux 用 `/`，Windows 用 `\`。
备份包含表结构、业务数据和 Alembic 版本表，不清空或替换现有数据库。
成功退出、非空及文件哈希不等于已验证可恢复；重要数据应另在获准的独立 MySQL 实例或隔离环境演练恢复。
`--databases` 生成的 SQL 包含原库名及 `USE`，不能以为切换到同一实例的另一个默认库就可以安全导入。

## 6. 使用新 API 镜像迁移 schema

先查看该数据库的版本和新镜像的迁移目标：

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml run --rm --no-deps -T api python -m alembic current
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml run --rm --no-deps -T api python -m alembic heads
```

执行升级，并重新查看实际版本：

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml run --rm --no-deps -T api python -m alembic upgrade head
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml run --rm --no-deps -T api python -m alembic current
```

**人工确认升级后的 `current` 与同一新镜像的 `heads` 一致，再进入下一步。**
2026-12-10 本机源码的 head 为 `0009_keepalive_rules`；此前的 `0007_wechat_attempts` 需补齐
`0008_conditional_keepalive` 和 `0009_keepalive_rules`。`upgrade head` 自动按顺序执行缺失迁移，
这一步就是修改目标 MySQL 中的表结构及迁移所需数据，不需要另行手工改表，也不升级 MySQL 软件版本。
后续以候选镜像的实际 `heads` 为准，不硬编码这个版本。
数据库原本没有版本或版本落后时执行已有迁移；已经在目标 head 时再次升级通常没有待执行变更。
数据库版本高于候选代码、存在未知 revision 或多个 head 时，先核查版本关系，不强行降级。

为什么使用 `run` 而不是 `exec`：

- `build api` 已把当前 [migrations](../../migrations) 和 [alembic.ini](../../alembic.ini) 放进新 API 镜像。
- `run` 从该镜像创建一次性迁移容器；`exec` 只能进入运行中的旧容器，应用停止后也不能使用。
- 迁移通过 Compose 注入的 `DATABASE_URL` 连接**原 MySQL 和原数据卷**，不需要宿主机安装 Python 依赖。
- `--no-deps` 不启动 API、worker 或 MySQL 依赖；`--rm` 只清理本次一次性迁移容器，不删除数据库卷。
- 命令只执行仓库已有迁移，不在运行容器中使用 `revision --autogenerate` 临时生成或丢失迁移文件。

## 7. 重建应用并验证

```sh
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml up -d --no-deps --force-recreate --wait --wait-timeout 180 api worker keepalive web
docker compose -p copilot_sandbox --env-file .env -f compose.local-http.yaml ps
```

该步骤使用前面已构建的应用镜像，`--no-deps` 避免重新创建 MySQL。检查网站的 `/api/health`
以及登录、列表等适用业务；健康通过不代表 OAuth、PAT 或真实 Azure 操作已验收，不要为验收默认触发云端创建。
需要诊断时在私人终端查看对应服务日志，不上传含业务数据或凭据的原始日志。

## 8. 失败与恢复边界

- 构建失败：原应用尚未停止，先修复构建问题。
- 停止或备份失败：不迁移；保留错误、已有备份和当前服务状态，人工决定后续操作。
- 迁移失败：MySQL 部分 DDL 可能已经生效，不保证整体事务回滚；不要盲目重跑、启动旧应用、
  执行 `stamp head` 冒充成功或自动 `downgrade`。先核查失败 revision 和已执行 DDL，再决定修复或恢复。
- 重建或健康失败：可能已有部分应用或 worker 运行。核查已启动服务和任务，必要时在授权范围内重新停止应用，
  不删除 MySQL；已恢复的 worker 可能已经处理任务。
- 恢复旧镜像不等于数据库可回退。若确需恢复，须另行确认目标、授权及停写条件，
  使用匹配的旧应用和已核验备份，在独立 MySQL 实例或隔离环境验证后再制定恢复步骤；本文不直接向现有库导入或删库。

## 9. native 模式

native 不增加 `update`。源码已在工作目录中，依赖变化时才更新项目隔离环境的依赖；
先在原启动终端 Ctrl+C、确认所有写入者已停止并另行备份所选库，再执行既有入口：

Linux Bash（先激活项目虚拟环境）：

```bash
python scripts/start.py migrate
python scripts/start.py
```

Windows CMD：

```cmd
.venv\Scripts\python.exe scripts\start.py migrate
.venv\Scripts\python.exe scripts\start.py
```

这里是位置参数 `migrate`，不是 `--migrate`。该入口本身不会替你停止其他写入者或备份数据库。
