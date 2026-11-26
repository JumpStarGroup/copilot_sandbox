# Copilot Sandbox Control — PoC

项目目标与验收范围见 [设计文档](docs/design.md)。平台通过 Azure REST API 操作 ACA Sandbox，**不依赖 Azure CLI**。

## 当前状态

本机 HTTP 模式支持 GitHub 登录、申请及管理员审批，不要求 Azure 配置，也不启动 Azure worker。批准只保存“待激活”记录，不创建 Sandbox；申请人可在“我的申请”或“我的 Sandbox”查看激活页面及同账号提示。

**默认不启用真实激活**：Device Flow 正式门禁保持关闭；PAT 路径通过独立的 `PAT_ACTIVATION_AVAILABLE` 开关控制，默认为 `false`。平台已实测用新申请完成 PAT 提交、Sandbox 创建、CLI 自动升级、host 启动和客户端新建会话；凭据来源、隔离和恢复可靠性仍未验证，不得用于生产。此前一次恢复后重启 host 才恢复连接，另一次则无需重启。详情与限制见 [测试记录](docs/aca-copilot-sandbox-test-2026-11-22.md)。不要通过修改数据库绕过限制。

### PAT 路径（隔离 PoC）

激活弹窗的 PAT 输入框下方提供 [创建细粒度 PAT](https://github.com/settings/personal-access-tokens/new) 和 [GitHub 操作说明](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli#authenticating-with-a-personal-access-token)。资源所有者请选择与申请相同的 GitHub 个人账号，并添加 `Copilot Requests` 账号权限。

经授权后，申请人在网站输入本人具有 Copilot 权限的细粒度 PAT。浏览器将它 POST 给平台 API；API 使用自己的 Azure 身份向 Sandbox Group 创建单独命名的凭据，数据库和 worker 仅保存或使用凭据名称，不保存 PAT。worker 检查凭据状态，并使用 GitHub Copilot preset 和该名称创建 Sandbox，随后远程启动临时 systemd host。API 和 worker 是同一平台的独立进程：API 直接处理一次性 PAT，worker 从数据库领取不含 PAT 的任务。

只在受控测试环境并经确认后开启：先备份数据库、运行 Alembic 到最新版本，然后配置 API 和 worker 的 Azure 身份、同一目标 Group 及 worker 镜像，启动含 worker 的 Compose 部署，最后设置 `PAT_ACTIVATION_AVAILABLE=true`。API 因直传也需要 Azure 身份，扩大了持有该身份的进程范围；应由管理员按最小权限配置和评审。网站必须使用受信任的 HTTPS（本机 loopback HTTP 仅限本机测试），禁止代理、APM 或错误追踪记录请求体或凭据响应。不要把 PAT 发到聊天或保存到配置文件。`DEVICE_CODE_KEY` 不用于 PAT 路径。

凭据 `Ready` 仅表示 Azure 凭据资源就绪，平台不验证 PAT 对应账号、有效 Copilot 权限或唯一注入来源。host 的临时 systemd 单元使用当前镜像的 root/HOME，配置异常退出重启；初始运行检查失败时尝试停止该单元，但不保证冷启动自启、暂停恢复后的重连或长期稳定。服务状态不代表客户端可用：须由申请人以同账号在客户端发现 environment 并实际创建和继续会话，再人工确认。失败的 host 重试要求 Sandbox 已运行；若同名服务仍存在，须先人工核查，不能盲目替换。凭据创建超时或 API 中断后可能进入人工对账，不会自动重新提交；未确认前不能重复创建。超过十分钟的中断提交在读取激活状态时标记为需要对账。凭据及 Sandbox 删除后的凭据清理、撤销、自动恢复和多用户组级隔离均未实现或验证；测试结束须由管理员另行核查并经确认处理。

平台在 host 启动前检查禁用自动更新时的 CLI 版本，低于 `1.0.114` 时尝试运行 `copilot update` 并再次检查。新申请已实测从 `1.0.105` 自动升级到 `1.0.114` 后启动 host，客户端新建会话收到回复。更新使用 CLI 当前渠道，是否为 stable 取决于 CLI 配置。更新失败或超时须人工对账，不能假定安装未发生；不要仅凭凭据就绪或 Sandbox 创建成功认定激活完成。

PAT host 通过初始运行检查后，worker 会记录服务单元标识、升级前后 CLI 版本和是否执行过更新；不记录原始 stdout/stderr 或 PAT。`update=no` 表示版本已满足要求，不能作为自动升级分支已执行的证据。

实际 Azure 订阅、个人 GitHub 账号、EMU、镜像、快照恢复及客户端兼容性仍需单独验证。网站登录 OAuth token 不等于 Copilot 授权。

目标 Sandbox Group 的共享 AI provider 凭据和托管身份也必须事先核查：Azure 文档说明它们可能供组内 Sandbox 使用。不能以共享 Copilot 凭据替代用户身份，也不能假设组级 Azure 身份不会被 Sandbox 内代码使用；隔离和最小权限未经验证前不得开放交付。参见 [provider 凭据](https://sandboxes.azure.com/docs/sandboxes/credentials)及 [Sandbox Group 身份](https://sandboxes.azure.com/docs/sandboxes/identity)。

模拟流程中，仅申请人可开始、查看或取消授权；取消或授权失败后已有 Sandbox 会保留，可能产生费用，可由所有者停止。恢复通常需要有效授权；为重新授权而保留的 Sandbox 可先在平台恢复，再由所有者重试激活。停止的 Sandbox 不会被 GitHub 客户端自动唤醒，用户必须先在平台恢复。

设备授权只向浏览器返回经校验的 GitHub 验证地址及一次性**用户码**，不向平台提交 GitHub token、密码或设备凭据。用户码短期以独立密钥加密保存，绑定资源和激活操作，成功、取消、到期等终态会清除；响应禁止缓存，平台日志和审计不主动记录用户码，Sandbox 内 CLI 自身日志仍需实测。若 worker 长时间不可用，已过期的密文会在状态读取时清除。密钥轮换期间的未完成激活需人工处理，不能盲目重复操作。

device flow 使用官方 Copilot CLI 应用，用户应核对 GitHub 页面实际展示的授权范围；该范围尚未实测，不能假定等同于仅访问公共仓库的细粒度 PAT。

`DEVICE_CODE_KEY` 在当前本机审批模式可留空；真实激活开发完成后，API 和 worker 需要共享一个独立的 Fernet 密钥，不得复用网站登录密钥。应通过受限的密钥管理系统配置，不要提交到版本库。已有本机 API 镜像时，可在私人终端运行 `docker compose -f compose.local-http.yaml run --rm --no-deps -T api python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 生成密钥，再自行填写 `.env`；不要把结果发到聊天或共享日志。CLI 授权账号与申请人的稳定 GitHub ID 目前未自动核验，页面会显示“身份未验证”；若观察到账号明确不一致，则中止激活。

Sandbox 内 CLI 进程组件使用隔离目录、去除环境中的 GitHub/Azure 凭据，并在登录前探测安全凭据存储；该探测需要可用的 `secret-tool` 和 Secret Service，仅安装命令并不足以证明密钥存储安全。检测到明文 token 时会停止并尝试移除刚生成的配置文件。这些保护及快照、系统密钥链和进程重启行为均尚未在目标镜像上验证，不能视作生产级安全保证。GitHub OAuth 授权也可能过期或被撤销。

停止请求受理后，worker 使用有限次数的 Azure 状态读取确认 `Stopped`，不会仅凭停止响应显示已停止。恢复受理后若未确认 `Running`，也会有限次数查询；无法确认时进入对账状态，而不重复发起变更。不会对已经停止的资源进行周期性探测；真实 ACA 查询行为仍需验证。

Sandbox 因空闲自动暂停等原因在平台外发生状态变化时，所有者或管理员可按需点击“刷新状态”，平台只调用 Azure 状态读取接口；读取失败会显示未知，不启动或停止资源。刷新后若资源运行中，需重新确认客户端连接。状态读取是否会影响目标 ACA 环境的暂停行为仍需真实验证。

管理员“审批队列”只显示待审批申请；“全部申请”保留批准、拒绝、撤回等全部历史，通过关联资源详情管理尚未创建或创建结果未知的记录。“全部 Sandbox”只查询核实有非空 Azure ID 的记录，包含明确标识的已删除历史，不表示实例当前仍可用。申请人候选输入独立查找，选择稳定用户 ID 后精确筛选；类型及各状态的筛选、排序在服务端全量执行后分页。VS Code 仅预留查询，不开放申请或创建。

管理员列表保留数组及旧默认分页/未过滤行为；新增 `X-Total-Count` 和 `Cache-Control: no-store`。新页面必须使用兼容 API，缺少总数头时明确失败，不降级为当前页筛选。列表读取不触发 Azure 探测或业务写入。

创建结果不确定时，管理员可在“全部申请”的关联资源详情中提交**已通过 Azure 操作记录独立核实归属**的现有 Sandbox ID。worker 只在同一 Sandbox Group 内读取候选资源，核对 ID、平台资源标签、原创建操作标签以及稳定运行状态；匹配后关联资源并保留待初始化状态，不表示 host 已就绪。标签只是关联线索，不证明资源归属。此流程不会根据空列表或未找到结果认定资源不存在，也不会自动重试创建。停止、恢复、初始化或删除结果不确定时的管理员对账操作尚未实现，需保留状态并人工处理。

本机 Copilot CLI 1.0.113 将 `--environment-host` 报告为已改名的参数，并接受 `--host-environment`；Sandbox 中应以其实际 CLI 版本和镜像验证结果为准。

## 本地版本管理

先在本地检查，再决定是否创建首次提交及发布到 GitHub；不要提前添加远程地址或执行推送。在项目根目录运行以下只读命令：

```powershell
git status --short
git ls-files --others --exclude-standard
git check-ignore -v -- .env ".env copy"
git remote -v
```

`.gitignore` 忽略各级目录中的 `.env` 及其副本、环境配置变体、私钥和本地证书目录、依赖目录、缓存、构建产物、测试覆盖率、本地数据库、备份及日志。根目录的 `.env.example` 作为配置模板保留，只能填写占位值，不能放真实凭据；`frontend/package-lock.json` 应纳入版本管理，保证 `npm ci` 可复现。Docker 构建上下文也排除环境配置及其副本。

首次暂存前人工检查候选文件，特别是配置模板、源码和文档中是否含凭据或不宜分享的测试信息。忽略规则不是密钥扫描，也不能阻止 `git add -f` 强制添加；对已跟踪的文件同样不生效。今后如误提交凭据，应先撤销或轮换，再处理 Git 历史，不能仅补充忽略规则。

## 本机 HTTP PoC 启动

1. 在 GitHub 创建网站 OAuth 应用，回调地址设置为 `http://127.0.0.1:8080/api/auth/callback`。当前审批阶段不需要 Azure 服务主体或 Sandbox Group。
2. 如果 `.env` 不存在，复制 `.env.example` 为 `.env`；不要覆盖已有配置。填写配置并限制该文件的访问权限。`APP_SECRET` 和 `JWT_SECRET` 分别使用至少 32 个字符的独立随机秘密，可在本机分别运行两次 `python -c "import secrets; print(secrets.token_hex(32))"` 生成；`DATABASE_URL` 使用 `mysql+pymysql://用户:密码@mysql:3306/sandbox`，其中用户名和密码的特殊字符须进行 URL 百分号编码，并与 MySQL 配置一致。不要提交 `.env`、密钥或证书。
3. 本机 HTTP 不需要证书；`compose.local-http.yaml` 固定监听 `127.0.0.1:8080`，并固定使用 `PUBLIC_BASE_URL=http://127.0.0.1:8080`、`COOKIE_SECURE=false`。此模式不能供其他设备访问，不得通过代理或端口转发暴露到网络。
4. 在项目根目录运行 [启动脚本](scripts/start.py)（需要 Python 3 和支持 `up --wait` 的 Docker Compose v2）：

   ```text
   python scripts/start.py local-http
   ```

   Linux 上如果 Python 3 的命令名为 `python3`，将示例中的 `python` 换为 `python3`。脚本等待 MySQL 健康、执行 `alembic upgrade head`、启动 API 和 Web，并显示容器状态；任一步失败即停止，不启动 Azure worker。运行前确认当前 Docker context 和 Compose 项目是自己获准操作的本机环境；不要对共享实例运行此命令。

5. 本机浏览器访问 `http://127.0.0.1:8080`。同一台机器的其他用户或恶意程序仍可能访问本机服务；不要将此模式用于生产。

如默认 Python 包源在构建环境中不可访问，可先执行 `docker compose -f compose.local-http.yaml build --build-arg PIP_INDEX_URL=https://可信包源/simple api`。构建参数可能进入构建记录，URL 不得包含用户名、密码或 token。

MySQL 使用 named volume 持久化。数据库未迁移或 schema 版本不匹配时 API 和 worker 不会正常启动。已有早期原型数据库不能直接套用初始迁移：先备份并制定数据迁移方案，不要删除其卷。不要使用 `docker compose down -v`，除非明确决定删除数据库。

### 本机 PAT 测试模式

默认的 `compose.local-http.yaml` 固定为仅审批模式。经确认后，本机可叠加 `compose.worker.yaml` 和 `compose.pat-local.yaml`，启动 worker 并开放 PAT 激活；只监听本机 loopback，不得用于共享网络或生产。先检查数据库中没有待执行任务、完成受保护的数据库备份，并准备 API 和 worker 所需的 Azure 配置。迁移和重新部署会短暂中断现有服务：

```powershell
docker compose -f compose.local-http.yaml -f compose.worker.yaml -f compose.pat-local.yaml build api worker web
docker compose -f compose.local-http.yaml -f compose.worker.yaml -f compose.pat-local.yaml run --rm --no-deps api python -m alembic upgrade head
docker compose -f compose.local-http.yaml -f compose.worker.yaml -f compose.pat-local.yaml up -d
docker compose -f compose.local-http.yaml -f compose.worker.yaml -f compose.pat-local.yaml ps
```

配置缺失或迁移失败时不要继续开放入口。用户提交 PAT 后将调用真实 Azure 并可能产生费用；容器健康及页面可见不等于客户端会话已验收。不要将 PAT 或环境变量值粘贴到终端、日志或聊天。恢复仅审批模式前，也应先确认 worker 中没有正在执行的操作。

Sandbox 创建明确失败且既有 PAT 凭据仍为 `Ready` 时，所有者可在核对 Azure 中是否已有对应 Sandbox 后使用同一凭据重试，无须再次提交 PAT。请求结果不确定时必须先对账，平台不会自动重试。新产生的创建错误会区分配置、Azure 身份和 HTTP 状态码；不记录 Azure 原始响应内容，旧错误不会自动补全诊断信息。

针对已取得用户同意的单个资源，可临时向 worker 指定 `AZURE_CREATE_DIAGNOSTIC_RESOURCE_ID`。该 worker 仅对该资源的下一次创建尝试，在收到 HTTP 400 时临时解析错误响应并仅保存固定的关键词类别；不保存正文。多类别或无法识别的响应只显示状态码，关键词不等于根因。此选项默认关闭，诊断后须移除配置并重新创建 worker；若 worker 在清除配置前重启，该选项会再次生效。

标准 Sandbox 创建使用 `AZURE_SANDBOX_DISK_IMAGE` 公共镜像名称；若使用 Sandbox Group 内私有镜像，设置 `AZURE_SANDBOX_DISK_IMAGE_PUBLIC=false` 并填入镜像 ID。`AZURE_SANDBOX_CPU` 和 `AZURE_SANDBOX_MEMORY` 必须同时填写或同时留空；留空时标准创建显式发送 `1000m`、`2048Mi`。标准创建默认空闲暂停 1800 秒并使用 Memory 模式。

PAT 测试路径使用此前手工成功的最简 Copilot preset 请求，仅发送预设类型、凭据引用和标签，不发送上述镜像、规格或生命周期设置。本机平台调整后已有一次真实创建成功，但尚不能确定原 HTTP 400 的具体原因。实际设置由 Azure 决定，此前实例为空闲 300 秒后暂停且关闭自动删除；新实例不能假设设置相同，须在创建后核查。费用和恢复后客户端连接也需验证。

数据平面客户端目前只支持 `AZURE_SANDBOX_API_VERSION=2026-09-01-preview`，其他版本会在发出请求前被拒绝；不同版本的 REST 方法可能不同，不能直接套用旧版 SDK 的方法。参见 [Azure 数据平面规范](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/containerappssandbox.json)。

本机 PoC 的 `.env` 和自签名证书不是生产密钥管理方案。一次登录会使同一用户此前的其他会话失效；退出登录也会撤销该用户的全部现有会话。

反向代理对登录、Copilot 授权及激活接口做基础 IP 限流，访问日志不记录 URL 查询参数。OAuth 回调的代理错误日志被关闭以避免泄露授权码，失败仍会以 HTTP 状态码和不含查询参数的访问日志呈现；生产部署需要单独评审限流和日志策略。

## Azure 只读权限检查

配置 Azure 参数后，可在项目目录运行以下检查；不需要 Azure CLI。它使用短期容器获取数据平面令牌，只读取目标 Sandbox Group 的一页 Sandbox 列表，**不调用创建、启动、停止或删除接口**，也不启动持续运行的 worker。读取是否影响自动挂起仍需实测：

```powershell
docker compose -f compose.local-http.yaml -f compose.worker.yaml run --rm --no-deps -T --build worker python -m backend.worker --check-azure
```

Compose 文件仍要求 `DATABASE_URL`、镜像和目标 Azure 配置存在，但检查程序本身不连接数据库或使用 Sandbox 镜像。`--build` 需要能够访问 Docker 基础镜像仓库。Compose 若因 `.env` 格式错误而解析失败，错误可能包含配置值；不要把原始输出或密钥发到聊天中。`DEVICE_CODE_KEY` 不是此只读检查的前提。

成功只证明该列表读取成功，**不证明创建、执行命令或其他权限可用**。HTTP 403 表示请求被拒绝，可能涉及权限、目标 Group、端点或策略，不能仅凭 403 确认原因。请管理员核对 Group、服务主体**对象 ID**（不是应用 Client ID）及角色分配权限。微软文档列出了在具体 Sandbox Group 范围授予 `Container Apps SandboxGroup Data Owner` 的方式，但该内置角色覆盖组内多种数据和操作，包括 secrets，不能当作最小权限；应由管理员依据组织策略评估权限和范围，不要扩大到订阅。参见 [Sandbox Group 数据平面授权](https://sandboxes.azure.com/docs/sandboxes/sandbox-groups/)。

`executeShellCommand` 是等待命令结束后返回结果的接口。PAT 路径使用它启动临时 systemd host，不通过命令传递 PAT；不假定交互式终端或实时输出。调用方不得将密码、token 或用户码作为命令参数，也不得直接记录远程输出。

## IP 地址与本地测试证书

未来需要 LAN 访问时可使用原有 `compose.yaml` 的 HTTPS 模式：配置证书、私钥、HTTPS origin 和 `COOKIE_SECURE=true`，并按上面的启动命令去掉 `-f compose.local-http.yaml`。它必须配置证书和私钥；把 `COOKIE_SECURE` 改为 `false` 不能替代证书。LAN 测试设备必须信任证书，且证书的 SAN 必须包含浏览器实际使用的 IP。以下仅供受控 PoC 使用，请先将 `$ip` 改成宿主机的实际 LAN IP；仅在本机测试可用 `127.0.0.1`。示例会新建证书目录并限制其 Windows 访问权限，不会覆盖已有目录：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $openssl = 'C:\Program Files\Git\usr\bin\openssl.exe' # 若安装位置不同，请修改
    $ip = '192.168.1.10'
    $certDir = Join-Path (Get-Location) 'certs\sandbox-local'
    if (Test-Path -LiteralPath $certDir) {
        throw '证书目录已存在；请更换目录名，避免覆盖。'
    }
    New-Item -ItemType Directory -Path $certDir -ErrorAction Stop | Out-Null
    $acl = Get-Acl -LiteralPath $certDir -ErrorAction Stop
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($rule in @($acl.Access)) { $acl.RemoveAccessRuleSpecific($rule) }
    $inherit = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
    $sids = @([System.Security.Principal.WindowsIdentity]::GetCurrent().User,
              [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18'),
              [System.Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))
    foreach ($sid in $sids) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
            $sid, [System.Security.AccessControl.FileSystemRights]::FullControl,
            $inherit, [System.Security.AccessControl.PropagationFlags]::None,
            [System.Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $certDir -AclObject $acl -ErrorAction Stop
    $cert = Join-Path $certDir 'sandbox-local.crt'
    $key = Join-Path $certDir 'sandbox-local.key'
    & $openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 90 -quiet `
        -keyout $key -out $cert -subj '/CN=sandbox-local' `
        -addext "subjectAltName=IP:$ip" -addext 'extendedKeyUsage=serverAuth' `
        -addext 'basicConstraints=critical,CA:FALSE'
    if ($LASTEXITCODE -ne 0) { throw '测试证书生成失败。' }
}
```

以 LAN IP `192.168.1.10` 为例，使用实际项目路径填写：

```dotenv
WEB_BIND_ADDRESS=192.168.1.10
WEB_HTTPS_PORT=8443
TLS_CERT_FILE=C:\source\copilot_sandbox\certs\sandbox-local\sandbox-local.crt
TLS_KEY_FILE=C:\source\copilot_sandbox\certs\sandbox-local\sandbox-local.key
PUBLIC_BASE_URL=https://192.168.1.10:8443
COOKIE_SECURE=true
```

在 GitHub OAuth App 中将授权回调配置为 `https://192.168.1.10:8443/api/auth/callback`，与实际 `PUBLIC_BASE_URL` 和端口一致。客户端浏览器完成 GitHub 授权后会返回该地址，因此测试设备必须能访问宿主机的 IP 和端口。按组织安全策略让测试设备信任证书；只分发 `.crt`，**不要分发私钥**，也不要忽略浏览器的证书警告。私钥和配置应限制访问，测试结束后移除不再需要的信任。换 IP 后需重新签发证书并更新配置和回调。

## 数据备份与恢复

备份包含用户和业务信息，应存放于受限、加密的位置。以下示例把路径替换为已存在的受保护目录；Python 以二进制方式保存，避免 Windows PowerShell 重定向改变 SQL 编码：

```powershell
@'
import subprocess
with open(r"C:\secure-backups\sandbox.sql", "wb") as backup:
    subprocess.run(
        ["docker", "compose", "-f", "compose.local-http.yaml", "exec", "-T", "mysql", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysqldump --single-transaction --no-tablespaces -u "$MYSQL_USER" "$MYSQL_DATABASE"'],
        stdout=backup, check=True,
    )
'@ | python -
```

恢复会覆盖现有数据库内容。先确认备份及目标数据库，再停止对外访问和后台操作：

```powershell
docker compose -f compose.local-http.yaml stop web api
@'
import subprocess
with open(r"C:\secure-backups\sandbox.sql", "rb") as backup:
    subprocess.run(
        ["docker", "compose", "-f", "compose.local-http.yaml", "exec", "-T", "mysql", "sh", "-c",
         'MYSQL_PWD="$MYSQL_PASSWORD" mysql -u "$MYSQL_USER" "$MYSQL_DATABASE"'],
        stdin=backup, check=True,
    )
'@ | python -
```

恢复旧快照后，必须先人工核对所有未完成操作和实际 Azure 资源，避免重复创建或删除，再重新开放操作。此示例不配置自动备份。

## 开发验证

### 四角色协作与开发规范

使用 [四角色工作流与开发规范](docs/PROJECT-WORKFLOW-ROLES-DEV-TEST.md) 执行需求、设计、开发和独立测试。正式 Custom Agent 仅保留 [.github/agents](.github/agents) 中的四个中文 `SDLCRole` 角色，兼容 Copilot CLI/harness，不依赖 VS Code 交接按钮。

在项目根目录运行 `copilot --agent SDLCRole_PM`，或在会话中用 `/agent` 选择角色。详细产物必须保存在本机 `docs`；授权“查重并登记/通过 Issue 跟踪本任务”后，PM 通过 GitHub MCP 搜索并核对候选，同一需求复用、无匹配时登记，再回写本机文档。四角色在规定节点读取最新 Issue，并通过 MCP 自动同步阶段评论。未提供编号不代表跳过登记；候选歧义、未关联或同步失败要明确报告，正文更新、关闭 Issue、标签、提交、推送、PR 和发布需对应授权。

### 应用验证命令

```powershell
python -m pip install -r requirements-test.txt
python -m playwright install chromium
python -m pytest -q -p no:cacheprovider
Set-Location frontend
npm ci
npm run build
```

只运行使用模拟 API 的浏览器测试时，不需要 Docker 或后端。若尚未安装前端依赖，先在项目根目录运行 `npm --prefix frontend ci`。再启动前端服务（前台运行，按 `Ctrl+C` 停止）：

```text
python scripts/start.py frontend
```

默认地址是 `http://127.0.0.1:5173`；端口已占用时不会自动换端口，可用 `frontend --port 5187` 显式选择。另开终端，将 `PORTAL_E2E_URL` 设为实际地址后运行测试：

```powershell
# Windows PowerShell
$env:PORTAL_E2E_URL = 'http://127.0.0.1:5173'
python -m pytest -q tests\e2e
```

```bash
# Linux
PORTAL_E2E_URL=http://127.0.0.1:5173 python3 -m pytest -q tests/e2e
```

设备授权和 host 测试使用模拟 CLI 进程、模拟 Sandbox 和模拟用户码，不操作本机已登录的 Copilot CLI；浏览器测试中的 API、Azure 和 GitHub 行为也是模拟，不代表真实账号或云服务集成已通过。

MySQL 集成测试需使用名称以 `sandbox_test_` 开头的独立、已迁移测试库，设置 `MYSQL_TEST_DATABASE_URL` 后运行 `python -m pytest -q tests\integration\test_mysql.py`。本地浏览器/API/MySQL 联合测试还需配置 `LIVE_PORTAL_URL`、`LIVE_TEST_JWT_SECRET` 与测试服务使用的 JWT 密钥一致；它使用合成会话，不启动 Azure worker，也不能代替真实 GitHub 登录和 ACA 验收。

MySQL 旧版数据迁移测试另需设置 `MYSQL_MIGRATION_TEST_DATABASE_URL`，指向名称以 `sandbox_test_` 开头的**空白、独立** MySQL 数据库；该测试会在库中创建表和测试记录，不能指向现有业务库。
