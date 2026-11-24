# ACA Sandbox Copilot 授权与环境测试记录

记录日期：2026-11-22，时间为中国标准时间。以下真实环境结果来自用户现场操作和反馈；本文和聊天中未记录或输出 PAT、token、验证码、环境变量值或原始敏感响应。助手曾为提取凭据状态在本地解析一次完整的 GET 响应，只输出 `Ready` 状态。这是有限的手工 PoC，不代表平台自动化交付或生产验收通过。

## 测试对象

| 对象 | Sandbox ID | 用途 |
|---|---|---|
| 既有 REST 创建实例 | `37b84531-1699-4d0a-b897-0c804ecf6967` | 无凭据的进程和恢复验证 |
| 门户 Copilot 实验模板实例 | `617abe19-303e-438d-9ecc-6d4fb8f4741b` | PAT、Copilot 用户、后台 host 和客户端连接验证 |
| REST Copilot preset 实例 | `ee2bc39f-fab0-42ce-aa63-30b87d3f8ce4` | REST 凭据引用及后续 host 验证 |

既有实例此前通过 REST 创建并验证 `Running` 和简单 `executeShellCommand`；使用的是创建时选择的公开 Copilot 镜像，不能当作门户实验模板。其自动暂停配置为 1800 秒、Memory，自动删除关闭。

第二个实例由用户在门户使用 Copilot 实验模板创建，并在可选的 GitHub Copilot Access 中自行提供细粒度 PAT。门户界面说明该实验模板会通过系统托管的出站规则注入凭据，并允许 `*.githubcopilot.com`；这些规则不由 API 返回，即使可见策略为 Deny all 仍有效。此行为不能直接归因于既有 REST 实例，也不能假设可移植或适用于生产。

## 既有实例：进程与手动恢复

- 用户确认系统为 Ubuntu 26.04.1 LTS，PID 1 为 systemd。`copilot-init.service` 是 `Type=oneshot`、`RemainAfterExit=yes`，状态为 `active/exited`、`MainPID=0`，不是常驻 host 的证据。
- 未找到 `secret-tool`、`gnome-keyring-daemon` 或 `libsecret`；`dbus-run-session` 可用。这只说明项目当前的 Secret Service 探针无法运行，不证明不存在其他安全凭据库。
- 版本观察有时间差：父会话曾记录 CLI 1.0.105；用户随后报告升级前看到 1.0.109，通过交互界面的 `/update stable` 后确认实际运行版本为 1.0.114。此前输入的 1.0.104 已由用户更正为笔误。
- 使用 systemd 临时服务运行无凭据进程，进程内保存随机测试标记。关闭启动终端后，另一终端可读取同一 PID 和标记并触发进程响应。
- 用户确认手动经历 `Stopped → Running` 后，PID 仍为 `10283`，进程内标记不变，响应次数从 3 增至 4。该次测试支持原进程内存被保留；它不是 Copilot host 或 GitHub 连接的验证。
- 未等待或验证 1800 秒空闲自动暂停。无凭据测试服务及其 `/run` 状态文件最后被有意保留，当前状态未再次核验；需要时经确认再清理。

## 实验模板实例：Copilot 与后台 host

### 授权与版本

- 用户报告 Copilot 请求成功，CLI 中 `/user show` 显示预期账号。记录中没有 token、账号名或授权码；未自动按稳定 GitHub ID 绑定平台申请人。
- 实例的初始 CLI 为 1.0.105，用户报告交互式 `/environment` 不可用；执行 `/update stable` 后，确认版本为 1.0.114，`/environment` 可用。
- 交互界面初始显示 `Accept remote connections: Off`、`Allow creating new sessions: Off`、`Require connection-bound authentication: On`，并提示退出当前 CLI 后访问结束。截图是启动后台 host 之前的状态。
- 此次结果证明用户报告的请求和账号检查成功，但不单独证明 PAT 的实际注入路径、CLI 使用的唯一凭据来源、其保存位置或隔离安全性。

### Host 与客户端

- 测试使用临时 systemd 服务 `copilot-poc-617abe19.service`，以当前用户及其配置目录运行 CLI，host 名称为 `aca-copilot-poc-617abe19`。启动参数采用 `--no-auto-update --host-environment`；这是对该实例 CLI 1.0.114 的一次实际验证，不能推断不同版本或其他参数等价。
- 操作步骤包含设置 `ahpEnvironment.allowCreatingNewSessions=true`；用户未单独提供配置命令的输出，但后续确认新会话能够创建。
- 服务启动后为 `active/running`，`MainPID=3156`。此测试将服务标准输出和标准错误设为 `null`，因此没有可用于确定故障原因的对应输出日志。
- 用户确认客户端能选中该 environment 并完成远程调用。关闭启动终端后，原会话仍可继续，新建会话也能成功聊天。尚未通过 Sandbox 内专属标记独立核验任务执行位置。
- 一次客户端截图显示回答出现在 `Task complete` 卡片而非聊天正文；根因未定位，不能断定是客户端显示问题或 host 问题。

### 手动 Stop / Resume 后

1. 用户手动停止并恢复该 Sandbox，平台显示 `Running`。客户端仍能看到环境、甚至显示在线，但新建会话和继续旧会话均失败；截图显示无法连接到 AHP host。
2. host 服务仍为 `active/running`，`MainPID=3156`、`NRestarts=0`，启动时间未变。该证据与原进程被保留一致，但不证明远程连接可用，也不能确定具体故障原因。
3. 经用户确认，仅重启该 host 服务一次。新 `MainPID=6487`、服务 `active/running`；用户确认新建会话和继续旧会话均恢复成功。

**结论：**本次恢复后需重新初始化 host 才恢复客户端可用；不能据一次测试认定所有恢复场景都需要重启，也不能把 Sandbox `Running`、服务 `active` 或客户端显示在线当作会话可用的证明。该服务为临时 systemd 单元，未验证冷启动自动运行或退出后的自动重启。

### 2026-11-23 跨夜恢复

用户报告当天恢复了昨日停止的模板实例；host 服务为 `active`，进程 PID 仍为 `6487`。未重启 host 的情况下，新建会话和继续旧会话都成功，但用户感觉连接较慢；恢复到成功的耗时未测量。与前一次恢复后失败的结果不同，不能断定是何种机制导致两次结果不同，也不能证明无重启恢复总能成功。

当日约 10:29，用户发现 environment 不可用，随后确认模板实例为 `Stopped`。门户显示此实例配置为 `Suspend after 5 minutes`、`Mode Disk and Memory`，与既有 REST 实例配置的 1800 秒不同。自动暂停可能解释这次停止，但尚未核实停止原因或空闲计时起点。

用户随后恢复该实例，报告 10:45:57 显示 `Running`，新建会话和继续旧会话均成功。测试计划要求先不重启 host，但用户未单独报告是否重启；首次连接成功的具体时间也未记录。该结果证明本次恢复后客户端会话可用，不证明停止由自动暂停触发或每次都能自动重连。

## 2026-11-23 REST PAT 凭据创建

- 用户选择已有的隔离测试 Group，并在私人终端隐藏输入细粒度 PAT；测试未向聊天提供 PAT。
- 用户报告针对 Group `sandbox-group-copilot` 的随机名称 `copilot-poc-8f551f8a064049c6b3c0e5a68fe59667`，凭据创建前名称检查通过；使用 `provider=GitHubCopilot`、`source.kind=Pat` 和 `parameterValues.token` 发送 REST `PUT`，返回 HTTP 200；随后同名 `GET` 返回 HTTP 200。
- 两个状态码表明接口接受请求且随后可读取到该凭据资源；用户在此步骤仅报告 HTTP 状态，未反馈凭据状态、实际 PAT 有效性或 Sandbox 使用结果。后续单独核查状态和 Sandbox 使用情况。
- 本次测试未创建或修改 Sandbox，也未将此凭据显式关联到实例；凭据是否可被同组其他实例使用仍未验证。测试凭据需要保留供用户检查，后续删除或撤销需另行确认。

### 凭据引用的 Copilot preset Sandbox

- 随后通过 REST 读取上述凭据的状态，仅当状态为 `Ready` 才继续；返回状态为 `Ready`。
- 使用 `presetSandboxType=GitHubCopilot`、`credentialRefs=[copilot-poc-8f551f8a064049c6b3c0e5a68fe59667]` 及测试标签 `purpose=copilot-pat-rest-poc-20261123` 创建 Sandbox。REST 返回 HTTP 201，Sandbox ID 为 `ee2bc39f-fab0-42ce-aa63-30b87d3f8ce4`，响应状态 `Running`。
- 用户随后恢复该 Sandbox，确认 `/user show` 显示预期账号，Copilot 测试消息收到回复；不能仅据此确定实际使用的凭据来源。
- 用户最初看到 CLI 版本 `1.0.105`，进入 Copilot 执行 `/user show` 并退出后又看到 `1.0.114`；尚未核实两次显示版本的具体方式或所对应的可执行文件。自动更新是一种可能，但原因未确认。
- 创建本身证明 REST 接受 preset 和凭据引用并创建资源；本次使用证明用户报告的账号检查和 Copilot 请求成功，但不单独证明指定 PAT 的实际注入路径。新实例的 environment 注册及客户端会话仍需进一步验证，不得仅凭 `Running` 判定会话可用。
- 该 Group 已创建 Group 级凭据；是否限制为显式引用该凭据的实例仍未通过对照实验验证。仅在隔离测试 Group 中使用，暂不推广到多用户生产场景。

### REST preset 实例：临时 host 启动

- 用户确认 `copilot --version` 为 `1.0.114` 并授权启动临时 host。远程执行上下文中的 CLI 也是 `1.0.114`，执行用户 UID 为 `0`，systemd 可用，拟使用的服务名未被占用。CLI 帮助文本未列出 `--host-environment`；此前同版本在门户模板实例中实测过该参数。
- 在确认 Sandbox 为 `Running` 后，执行了带 `--no-auto-update` 的 `copilot config ahpEnvironment.allowCreatingNewSessions true`，配置命令返回成功；新建会话是否真正可用仍需客户端验证。
- 创建临时 systemd 服务 `copilot-poc-ee2bc39f.service`，以 root 和远程执行上下文的 HOME、工作目录启动 `copilot --no-auto-update --host-environment aca-copilot-poc-ee2bc39f`。服务标准输出和标准错误设为 `null`，未记录 host 启动日志。
- 启动后服务为 `active/running`，`MainPID=2148`、`NRestarts=0`。启动命令返回后另一次只读检查仍为 `active/running`，PID 未变；这说明本次远程命令结束后进程仍在，不证明 GitHub 注册或客户端连接已成功。
- 随后只读查询的生命周期设置为启用自动暂停、间隔 `300` 秒、模式 `Memory`。暂停计时的实际触发条件未验证；没有修改该设置。
- 用户确认客户端能看到环境 `aca-copilot-poc-ee2bc39f` 且显示在线，新建会话收到回复；关闭 Sandbox 终端后，继续同一会话也收到回复。用户报告测试时 Sandbox 为 `Running`。
- 经用户同意在目标 Sandbox 创建了无敏感随机标记；用户在 VS Code 后台聊天的终端窗口中自行执行 `sha256sum`，反馈的摘要与目标标记一致。该结果表明该终端能访问目标标记，但不能证明 Copilot agent 自己调用工具时的执行位置，也不能排除共享文件系统。随后核对摘要并删除该标记，确认文件已不存在。
- 用户随后提供的 VS Code 截图显示，选中该 environment 的 Copilot 会话创建了一个 SVG 文件，并在工具步骤中运行 Python 检查，输出 `Valid SVG XML`。结合该 environment 的终端可访问目标标记，为远程会话的文件和命令能力提供了功能性证据；agent 工具本身未读取标记。
- 截图中的会话权限为 `Allow all`；按 VS Code 文档，此权限会跳过普通工具确认，因此未出现确认提示不表示命令未执行。截图另有 `Autopilot` 模式，它与权限级别是不同概念。
- 本次结果验证了该 REST 创建实例的客户端基本会话可用性及关闭终端后的继续使用，不能据此证明长期稳定性。临时服务未配置开机自启；故障自动重启、冷启动和 Sandbox 恢复后的连接可靠性均未验证。

### 本阶段范围

- 用户明确采用每人一个 Sandbox，当前不要求额外设计 Sandbox 级多用户隔离；不以此作为本次功能验证的阻塞条件，也不因此要求每人创建独立 Sandbox Group。
- 用户明确要求每个 Sandbox 使用其对应用户自己的 PAT，不采用一个 PAT 供所有 Sandbox 共用。当前预览 REST 的 `credentialRefs` 用于关联 Group 中的命名凭据，但是否仅注入所引用的凭据、以及 Group 默认凭据是否会覆盖它，尚未通过对照实验验证。
- GitHub environment 的账号归属与 Azure Group 级凭据的管理是不同问题；后续平台接入仍需避免用错用户凭据和暴露 PAT，但目前没有证据表明凭据已被其他用户读取或使用。

### 平台本地基线

- 用户决定暂不开展双账号对照测试，优先实现 PAT、Sandbox 创建和后台 host 的平台闭环。
- 在 Windows 本机运行 `python -m pytest tests\test_azure_sandboxes.py tests\test_worker.py tests\test_host_process.py -q`，结果为 84 通过、1 跳过；跳过的测试要求 POSIX 环境。
- 这些是改动前的模拟或本地基线测试，不验证后续的 PAT 提交、凭据引用或远程 host 自动化。

### 平台创建 HTTP 400 排查

- 带 `-2` 的申请使用已就绪的 PAT 凭据重试后，Azure 返回 HTTP 400；一次性受限诊断得到 `preset_invalid` 关键词类别。类别仅反映响应中的关键词，不能确定根因；诊断已关闭。
- 对照历史请求，先前成功的 REST 请求体只含 preset、凭据引用和标签；平台失败请求还包含镜像、资源和生命周期字段。用户选择先复用最简请求结构，再做真实验证；不能据此断定附加字段中哪一项导致失败。
- 先前成功实例使用 300 秒 Memory 空闲暂停且关闭自动删除。最简请求不指定这些设置，新实例实际生命周期需单独核查；30 分钟自动暂停尚未在该最简 PAT 路径验证。
- 平台调整为最简请求后，用户重试带 `-2` 的申请，创建成功，Sandbox ID `103b252a-a415-4ebb-a779-60dd452c61a1`；此实例读取到的设置为空闲 300 秒 Memory 暂停、自动删除关闭。host 初始化失败，平台记录 `host_initialization_failed`。
- 经用户同意执行只读检查：CLI 为 `1.0.105`，执行用户为 root，systemd 单元存在且当时处于 `activating/auto-restart`。早先成功的 host 使用 `1.0.114`，但目前不能断定旧版本就是失败原因；本次尚未检查客户端、升级 CLI 或重启服务。
- 经用户同意，读取服务退出状态为 1，自动重启计数为 31，随后只停止该临时 host 服务；复查状态为 `inactive`。Sandbox 本身未被停止。该退出码不足以确定失败原因。
- 用户在该 Sandbox 手工执行 `/update stable`，报告普通版本和 `--no-auto-update` 版本均为 `1.0.114`。经用户同意，仅在该现有 Sandbox 尝试一次 host 启动，启动检查显示服务 `active/running`；此结果尚未证明客户端可连接，平台记录仍为此前的初始化失败。
- 用户随后确认客户端能看到 `DevOps-zhuang_SandBox_Env-2` 并成功创建会话。这验证了手动升级后的本次连接；用户还反馈已验证非交互 `copilot update` 命令。该实例的失败状态对账、关闭终端后的持续运行及暂停恢复后的连接仍未验收。
- 用户同意重试另一条已有申请 `DevOps-zhuang_SandBox_Env`。平台新建 Sandbox `50037012-8aa8-4527-806f-d1dd185d2fe5`，记录创建和 host 初始化完成，用户确认客户端能看到该 environment 并成功创建会话。自动化在远程启动时检查 CLI 版本，低版本时会执行 `copilot update`；本次未记录初始版本或是否实际执行升级，不能据此声称已实测自动升级分支。该 Sandbox 实际为空闲 300 秒 Memory 暂停，自动删除关闭；暂停恢复后连接仍需验证。
- 用户在平台点击“确认已连接”后，平台持久化状态为 `completed / running / ready`；该状态反映人工确认，不代表后续持续在线或恢复后连接可靠。

### 新账号申请：自动升级与客户端会话

- 用户换用另一 GitHub 账号提交新申请；核查时该申请待激活，没有 PAT 凭据引用或 Sandbox。用户随后在平台提交 PAT 并激活，worker 完成 Sandbox 创建和后台 host 初始化。
- worker 的脱敏记录确认初始 CLI 为 `1.0.105`、执行了 `copilot update`，并以 `--no-auto-update --version` 核实升级后为 `1.0.114`，随后通过 host 初始运行检查。用户无需手动升级。
- 用户确认在客户端新建会话收到回复。核查时平台仍等待用户点击“确认已连接”。这次测试未验证平台自动匹配 PAT 账号、跨账号凭据隔离或暂停恢复后的连接。

### 平台恢复与 REST 对照

- 平台刷新状态后显示 `Stopped`，与 Azure 数据面 GET 一致；Azure 返回启用 300 秒 Memory 自动暂停。确认连接按钮在 Sandbox 停止时不显示。
- 用户通过平台点击一次“恢复”，worker 将结果标记为需要对账；随后 Azure 数据面 GET 仍为 `Stopped`。首次恢复的 HTTP 状态没有记录，原因未确定。
- 经用户同意，对同一实例发送一次 REST 恢复请求，HTTP 200，随后 GET 确认 `Running`。未重启 host，用户确认旧会话和新会话均收到回复。这验证了本次 REST 恢复后的连接，不代表平台按钮已通过验收。平台记录未被改写，仍需对账。

## 尚未验证与下一步

### 2026-11-23 收尾：11-24 从平台恢复继续

| 项目 | 已验证结果 |
|---|---|
| 新申请与交付 | 申请 #4 `junqianz_SandBox_Env` 使用另一 GitHub 账号从平台提交细粒度 PAT，成功创建 Sandbox。worker 实测执行 `copilot update`，从 `1.0.105` 升到 `1.0.114`，自动启动后台 host，客户端新建会话收到回复。 |
| 状态刷新 | Azure GET 确认 Sandbox 为 `Stopped`，与平台显示一致；实例配置为 300 秒 Memory 自动暂停。停止时隐藏「确认已连接」符合现有逻辑。 |
| 平台恢复与 REST 对照 | 平台「恢复」结果不确定，随后 Azure GET 仍为 `Stopped`，首次请求未记录 HTTP 状态。经确认仅对同一实例发出一次 REST 恢复：HTTP 200，GET 确认 `Running`，未重启 host，旧会话和新会话均收到回复。 |

**明日优先：**复用申请 #4，不重新申请、不重交 PAT。先只读查询 Azure 当前状态，再补上平台恢复结果不确定时的只读对账和脱敏诊断（HTTP 状态或传输错误类别，不记录响应正文）。只有 Azure 确认 `Running` 后才显示「待验证连接」，不自动重发恢复请求、不自动重启 host。验收以平台「恢复」按钮发起、Azure 状态与平台一致、旧会话和新会话收到回复、用户点击「确认已连接」为准。

收尾时未改写平台记录：申请 #4 仍为「需要对账」。`Running` 是 REST 恢复后当时的观测，不代表实例跨夜仍运行。不同账号的功能测试也不等于验证了凭据来源或跨账号隔离。

### 其他后续验证

1. **执行位置与身份：**VS Code 截图中的 agent 命令和所选环境终端中的标记读取共同支持本次远程功能验证；agent 命令未直接读取标记，因此不是严格的执行位置隔离证明。后续平台需明确申请人与目标 Sandbox、GitHub environment 的归属。
2. **凭据管理：**平台接入时确保用户提供的 PAT 不被记录或明文持久化，并将用户、凭据引用和 Sandbox 正确关联。Group 凭据的访问范围、撤销和实际使用来源尚未验证；这一问题不等同于本阶段要求 Sandbox 级隔离。
3. **恢复可靠性：**经确认后重复手动 Stop / Resume，记录恢复后首次连接所需时间、新旧会话结果和 host 是否重启；无重启持续不可用时，再经确认测试重启 host。分别测试 host 异常退出、冷启动和自动暂停，不以其中一种推断其他路径。不得用周期性检查意外唤醒主动停止的 Sandbox。
4. **平台接入设计：**评估在已确认 `Running` 后，以受支持的方式有限等待并验证客户端连接和新建会话；若持续不可用，再评估有界重试或按需重启 host，避免无条件重启造成不必要的会话中断。不能用 `active` 直接标记 Ready。需处理重复操作、失败、授权失效和用户主动停止等状态。自动恢复与检测接口尚未验证，不应假定已有实现。
5. **授权方案接入：**当前优先评估 REST PAT 凭据与 Copilot preset 路径；本次 PoC 尚不能单独证明指定 PAT 的实际注入路径。原设计的申请人本人浏览器 Device Flow 未在本次实例完成；`DEVICE_CODE_KEY` 用于短期加密验证码，不是 GitHub token。

正式 Device Flow 激活门禁保持关闭；PAT 路径采用默认关闭的独立测试开关。平台 PAT 创建到客户端会话已通过真实测试，但平台恢复、凭据隔离和生产级自动恢复尚未通过验收。创建、停止、恢复、删除云资源，以及修改服务或出站策略，仍需按各项操作另行确认。

## 参考资料

- [GitHub：CLI 认证与凭据优先级](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli)
- [GitHub：CLI 设置与自动更新](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-cli/customize-copilot/change-settings)
- [GitHub：创建自定义 environment](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)
- [VS Code：工具确认与权限](https://code.visualstudio.com/docs/agents/run/approvals)
- [Azure：Sandbox 生命周期](https://learn.microsoft.com/en-us/azure/container-apps/sandboxes-snapshots-state-management)
- [Azure：Sandbox Group provider 凭据](https://sandboxes.azure.com/docs/sandboxes/credentials)
- [Azure：Sandbox Group 托管身份](https://sandboxes.azure.com/docs/sandboxes/identity)
