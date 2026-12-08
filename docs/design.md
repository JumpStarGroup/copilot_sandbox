# Copilot Sandbox 自助平台设计

> 状态：各章设计初稿均已由业务方审阅确认；本文仍包含技术验证事项和待决策项，不代表功能已经实现或通过验收。
>
> 读者：业务方、开发、测试与运维团队。第一阶段为 PoC。

> 本文最新激活流程是设计目标：当前审批后保存待激活记录，激活页面、状态机及 CLI/host 组件仅完成模拟验证；真实 ACA 远程衔接和授权尚未完成，激活入口保持关闭。

## 1. 背景、目标及第一阶段范围

> 章节状态：已由业务方确认初稿。

### 1.1 背景与痛点

开发人员已经通过 GitHub Copilot 在个人开发中获得效率提升。但开发任务大多运行在个人本机，对开发环境进行统一安全控制、多项工作并行，以及支持 Agent 按需长时间运行，都存在一定局限。

因此，项目希望结合 **Cloud Sandbox** 和 GitHub Copilot 的 **environment** 功能，为用户提供云端开发环境，让 Copilot Agent 在独立环境中协助开发，进一步提高 AI 使用效率。Sandbox 的隔离只是安全方案的一部分，具体权限、网络和数据保护仍需另行设计与验证。

目前，申请和创建这样的 Copilot 工作环境涉及较多 GitHub 和 Azure Container Apps (ACA) 操作，具有较高的技术门槛。人工处理还存在以下问题：

- 申请、创建和配置流程繁琐，用户难以自行完成。
- 缺少统一的管理员审批流程和可追溯的审批记录。
- Sandbox 停止或重新开启后，Copilot environment 的恢复和可用性需要额外处理。
- 用户和管理员缺少一个统一位置了解交付进度、资源状态和失败原因。

本项目拟建设 **Copilot Sandbox 自助平台**，以网站降低申请和使用门槛，同时保留审批、审计和管理员对资源的控制。

### 1.2 PoC 目标

第一阶段是概念验证（PoC），目标是验证以下端到端能力：

1. 用户通过 GitHub 登录并提交 Sandbox 申请；申请获批后，再完成本人 Copilot 授权。
2. 管理员批准或拒绝申请，平台保留审批记录供审计。
3. 申请批准后进入待激活状态；申请人点击激活时，平台通过 Azure REST API 创建 ACA Copilot Sandbox，引导本人在浏览器完成授权并初始化 Copilot environment。
4. 用户可查看自己的申请与资源状态，停止和恢复自己的 Sandbox，并在恢复后验证 environment 能否连接。
5. 管理员可查看资源和失败状态、处理异常并回收资源。
6. 分别验证个人 GitHub 账号与 Enterprise Managed User（EMU）账号使用本人的 Copilot 身份和权益完成上述流程。

平台应减少用户直接进行 ACA 管理操作的需要。**审批通过、资源创建和 environment 可用是不同状态**；不能仅凭进程存在就宣称交付成功。

### 1.3 第一阶段范围

| 类别 | 第一阶段范围 |
|---|---|
| 资源类型 | 仅开放 Copilot Sandbox 申请及自动交付；VS Code Sandbox 显示为“即将支持”，不可申请 |
| 用户 | PoC 阶段不额外限制 GitHub 账号所属 Enterprise；个人账号和 EMU 均需验证 |
| 审批与审计 | 可配置的管理员账号进行单人审批；保留审批记录 |
| 资源操作 | 用户查看、停止和恢复自己的 Sandbox；管理员可查看、处理异常和回收资源 |
| 工作内容 | 停止和恢复后需要保留用户工作内容；具体持久化方式须技术验证 |
| 使用方式 | 网站展示状态与本地客户端连接指引；用户从支持自定义 environment 的客户端连接 |
| 平台部署 | 本地 Docker Compose 运行网站、后端和 MySQL；Sandbox 创建在 Azure ACA |
| 界面语言 | 中文和英文 |

技术设计和实际验收必须覆盖 ACA Sandbox 与 Copilot host 的生命周期，详见第 6 章。Azure 订阅、区域、已有 Sandbox Group、镜像和规格应可配置。

### 1.4 暂不实现及后续事项

以下不属于第一阶段交付：

- VS Code Sandbox 的申请和自动创建。
- 邮件通知。
- 在网站内提供终端或 Copilot 对话界面。
- 平台自身的 Kubernetes 部署及 Azure Container Apps 云部署。
- 按指定 GitHub Enterprise 限制系统使用者。正式上线时，计划支持可配置的 Enterprise 准入；具体成员判断和权限机制后续设计。

以下事项尚未确定，需要在后续设计或实施前确认：

- 资源数量配额、规模及成本控制规则。
- Sandbox 删除后，用户工作内容是否保留及其保留方式。
- 各类 GitHub 授权、企业策略及自动就绪检测的技术可行性。

## 2. 用户角色与业务流程

> 章节状态：已由业务方确认初稿。具体页面、接口和状态字段将在后续章节设计。

### 2.1 角色

| 角色 | 职责与权限 |
|---|---|
| 普通用户 | 使用 GitHub 登录并完成本人的 Copilot 授权；提交、查看和撤回自己的待审批申请；查看、停止和恢复自己的 Sandbox |
| 管理员 | 由平台配置指定 GitHub 账号；查看全部申请及资源、审批申请、查看审批记录、处理失败重试，以及确认删除或回收资源 |

管理员也可以作为普通用户申请自己的 Sandbox。PoC 允许管理员审批自己的申请，但仍须保留审批记录。**停止和恢复操作仅限资源所有者**；管理员不能因为管理员身份而停止或恢复其他用户的 Sandbox。

用户只能查看和操作自己的申请及资源；管理员的额外权限用于审批、查看、失败处理和资源回收。账号身份、角色配置和权限校验的具体实现将在第 4、5 章设计。

### 2.2 申请与撤回

1. 用户通过 GitHub 登录平台；提交申请时无需先完成独立的 Copilot 授权。
2. 选择 Copilot Sandbox、填写申请用途并提交。第一阶段允许同一用户提交多份同类型申请，也允许存在多份待审批申请。
3. 用户在网站查看自己的申请状态、审批结果和拒绝原因。
4. 审批前，用户可以撤回自己的申请。平台保留撤回记录；已撤回申请不得创建 Sandbox。

撤回与审批如果并发发生，只能产生一个最终结果：申请被撤回，或者被审批，不能同时成立。申请状态和资源交付状态应分开展示。

### 2.3 审批与交付

1. 管理员查看申请用途及申请人信息。
2. 任一管理员即可批准或拒绝申请。批准时可修改建议的 environment 名称，批准意见可选；拒绝时必须填写原因。
3. 拒绝后，申请人可查看拒绝结果和原因；平台不为该申请创建 Sandbox。
4. 批准后，平台保存资源记录并显示“待激活”，不创建 Azure Sandbox，也不启动创建任务。
5. 申请人点击“激活”后，平台异步创建 Sandbox，并在浏览器引导申请人完成该类型的激活流程。Copilot Sandbox 优先使用 Sandbox 内 CLI 的 device flow；申请人无需登录或操作 Sandbox。
6. Copilot 授权成功后，平台继续启动 environment host 并检查连接状态。若授权失效，则保留批准结果并提示用户重新授权。批准、授权成功、host 启动和客户端连接成功是不同状态。
7. 创建或初始化失败时，保留已创建的资源和失败信息；管理员可根据实际状态处理和重试。创建结果不确定时，先对账，不能直接重复创建。

环境名称规则、创建及失败对账细节见第 6 章。

### 2.4 资源使用、恢复与就绪确认

**平台用于申请和管理资源，不是用户实际开展 Copilot 开发的工作界面。** 用户通过本平台申请 Sandbox；交付后，使用支持选择自定义 environment 的 Copilot CLI、VS Code 等 Copilot 工具连接并使用环境。各客户端的具体版本和连接能力须分别验证。VS Code 作为 Copilot 工具的使用入口，不等于第一阶段开放申请 VS Code Sandbox 资源。

1. 用户在平台查看自己资源的交付和运行状态，以及本地 Copilot 工具的连接指引。
2. 资源所有者可停止和恢复自己的 Sandbox；停止和恢复后需要保留用户工作内容。Sandbox 暂停后，用户需先在平台恢复，不能仅通过 GitHub 客户端选择 environment 自动唤醒 ACA Sandbox。
3. 恢复后，平台重新验证 Copilot host 的连接能力；不能因为进程存在就直接显示“就绪”。
4. 如果暂时无法自动验证实际连接，网站显示“待验证”。资源所有者或管理员可在实际连接成功后进行人工确认，平台记录确认人和时间。
5. 管理员可查看全部资源，对失败任务进行处理或重试；删除或回收资源前需要确认。删除失败时保留资源记录及失败状态。

人工确认的具体交互、证据要求和失效条件将在后续章节设计。Sandbox 停止后，后台检查不得意外唤醒用户主动停止的资源。

后续将针对如何通过 Copilot 工具连接和使用 environment 开展专门培训；培训安排不属于本章的系统功能设计。

### 2.5 审计与状态边界

- 审批记录至少关联申请，并包含操作者、决策、原因或意见及时间，供管理员查询。
- 用户撤回申请的记录需要保留；就绪的人工确认需要记录确认人和时间。
- 管理员审批自己的申请时，应能从记录中区分申请人和审批人，即使两者为同一账号。
- 管理员删除资源的操作及结果需要保留审计；删除失败不得提前显示为已删除。
- 平台展示申请审批状态、资源交付状态及失败信息时，不得把“已批准”或“进程已启动”显示成“已就绪”。

各事件的数据字段、权限边界、保存期限及状态转换将在第 5 章细化。

## 3. 总体架构与组件职责

> 章节状态：已由业务方确认初稿；外部服务能力和连接方式仍需验证。

### 3.1 架构概览

PoC 平台在本机以 Docker Compose 运行。用户申请的 Sandbox 是独立的 Azure Container Apps Sandbox，不是运行网站的容器。平台负责申请、审批、交付和管理；用户实际开发会话使用支持自定义 environment 的 Copilot 工具，不由本平台转发。

```mermaid
flowchart LR
    U[用户 / 管理员]
    B[浏览器]
    C[Copilot CLI / VS Code 等客户端]

    subgraph Platform["本机平台 · Docker Compose"]
        W["前端网站<br/>React + Ant Design"]
        A["业务 API<br/>Flask"]
        Q["后台 worker"]
        D[("MySQL<br/>业务数据 + 任务")]
    end

    G["GitHub<br/>登录 / Copilot environment 服务"]
    Z["Azure ACA Sandbox 数据平面<br/>REST API"]
    subgraph Cloud["Azure ACA Sandbox"]
        H["Copilot host"]
        F["用户工作空间"]
    end

    U --> B
    B --> W
    W --> A
    B -. GitHub 登录授权 .-> G
    A --> D
    A -. 身份验证 .-> G
    Q --> D
    Q -->|Azure REST API| Z
    Z --> Cloud
    H --> F
    H -. 注册及连接 .-> G
    U --> C
    C -. 连接用户 environment .-> G
```

图中 GitHub 连接表示逻辑关系，不规定 Copilot 客户端与 host 的底层网络传输路径；具体连接机制以 GitHub 实际能力为准。

### 3.2 组件职责

| 组件 | 职责 | 边界 |
|---|---|---|
| 前端网站 | 中英双语登录入口、申请、审批、状态、连接指引和审计页面 | 不直接持有 Azure 管理凭据；业务权限由后端强制校验 |
| Flask API | GitHub 登录接入、会话、用户与管理员权限、申请审批、资源信息和审计接口 | 将需要长时间运行的资源操作交给后台任务，不把审批成功当作交付成功 |
| MySQL | 保存用户、申请、审批审计、资源关联信息及嵌入资源记录的操作状态 | 业务状态和操作记录需要持久化；敏感凭据如何保护在第 4 章确定 |
| 后台 worker | 从 MySQL 领取持久化任务，调用 Azure REST API，记录创建、初始化、启停、验证及失败处理进度 | 不使用 Azure CLI；任务需支持失败对账和平台重启后的恢复 |
| GitHub | 提供网站登录所需的身份能力，以及 Copilot environment 使用所依赖的服务 | 网站登录与 Copilot host 授权是两个不同环节；实际授权和策略须验证 |
| Azure ACA Sandbox | 每个申请使用独立 Sandbox，承载该用户的 Copilot host 与工作空间 | 生命周期与平台本机容器独立；host 及工作内容归属于对应用户 |
| Copilot 客户端 | 用户通过支持该功能的 Copilot CLI、VS Code 等工具选择并连接 environment | 实际开发不在本平台网站中进行；客户端版本兼容性须验证 |

### 3.3 关键交互

1. **登录与授权**：浏览器与平台配合完成 GitHub 登录；申请批准后，用户另行完成本人 Copilot 授权，无需进入 Sandbox。两种授权的范围、保存和续期方式在第 4 章设计。
2. **申请与审批**：前端调用 Flask API；API 校验身份与权限，保存申请、审批和审计记录。
3. **交付任务**：审批通过后只保存待激活资源记录；申请人点击激活后，API 将交付任务持久化到 MySQL。独立 worker 领取任务，并通过 Azure Sandbox 数据平面 REST API 操作已配置的 Sandbox Group。
4. **host 初始化**：Sandbox 可操作后，按经验证的镜像和服务管理方案初始化用户的 Copilot host。Azure 平台身份和用户的 GitHub/Copilot 身份必须分开。
5. **使用与恢复**：用户在平台查看资源及连接指引，在 Copilot 工具中连接；平台按第 6 章处理启停、恢复、异常与就绪验证。
6. **人工确认**：自动就绪检测不可用时，由资源所有者或管理员实际连接后确认，并记录确认人和时间。

PoC 将待执行操作、领取租约和重试进度保存在 MySQL 的 Sandbox 资源记录中，不另建任务表或消息队列。操作领取、并发、重试、租约及 Azure 创建结果不确定时的对账规则在第 5、6 章细化；平台不能假设对外部 REST API 的一次调用一定只产生一次效果。

### 3.4 部署与安全边界

- **PoC**：前端、API、worker 和 MySQL 在本机以 Docker Compose 运行，连接真实 Azure ACA Sandbox。
- **后续部署**：PoC 验证后，计划将平台部署到 Azure，供外部用户访问。具体服务选型、HTTPS、网络入口、身份和安全配置另行评审，不视为第一阶段已经交付。
- **Azure 认证**：本机平台使用专用服务主体；未来 Azure 托管时支持托管身份。凭据通过部署配置提供，不依赖 Azure CLI。
- **用户认证**：用户使用自己的 GitHub/Copilot 身份。平台 Azure 身份不能替代用户身份或其 Copilot 权益。
- **凭据保护**：凭据不得写入镜像或日志；凭据存储、访问控制、轮换及快照中的敏感数据处理在第 4 章设计。
- **访问控制**：前端是否展示按钮不能作为权限依据；所有业务操作都需要由后端检查身份、角色和资源归属。
- **GitHub 范围**：PoC 先验证 `github.com` 的个人账号和 EMU；企业数据驻留域名（`.ghe.com`）支持留待后续设计。

### 3.5 待验证事项

- GitHub 登录方式及个人账号、EMU 的独立 Copilot host 授权和企业策略兼容性。
- Azure REST API 版本、凭据权限、资源创建和长时间操作的实际响应。
- 官方 Copilot 镜像、服务启动、授权加载和环境恢复方式。
- Copilot 客户端选择 environment 的实际能力，以及受支持的自动就绪验证方式。
- MySQL 任务领取、worker 重启恢复、并发审批和外部资源对账在真实部署中的行为。

## 4. GitHub 登录、Copilot 授权与安全

> 章节状态：已由业务方确认初稿。自动获取 Copilot 凭据、EMU 兼容性及密钥管理须技术验证和安全评审。

### 4.1 身份与授权边界

平台分别处理以下身份，不把它们视为同一个 token 或认证过程：

| 身份 | 用途 | 获取方式 |
|---|---|---|
| 网站 GitHub 身份 | 登录平台、识别申请人、判断管理员角色和资源归属 | 通过平台配置的 GitHub 授权应用登录；应用类型待验证 |
| 用户 Copilot 身份 | 让 Sandbox 内的 Copilot CLI 以用户本人身份使用 Copilot，并注册其 custom environment | 当前隔离 PoC 由申请人提交本人细粒度 PAT；Device Flow 保留为后续方案 |
| 平台 Azure 身份 | 由平台调用 Azure ACA Sandbox REST API 创建和管理资源 | PoC 使用独立配置的 Azure 服务主体；不得用 Azure CLI 登录代替平台身份 |

PoC 要求网站申请账号、Copilot 授权账号及未来连接 environment 的客户端账号相同。激活页面应明确提醒用户核对；自动比对稳定 GitHub ID 不是 PoC 的必需功能，未实施时必须如实标记“身份未验证”，不得当作已经匹配。平台自身的用户归属和管理员判权仍以网站登录的稳定 GitHub ID 为依据。

### 4.2 网站登录

1. 用户从平台发起 GitHub 授权，平台验证 OAuth `state`，通过授权回调获得网站所需的身份信息。
2. 平台读取并保存 GitHub 稳定用户 ID 和当前 login。稳定 ID 用于账户关联；login 更名后可更新，不改变账号归属。
3. OAuth access token 的范围限定于实现登录和读取已授权身份所必需的范围。网站登录获得的 token **不直接用于 Copilot CLI 或 Azure**。
4. 管理员通过部署配置指定 GitHub login，PoC 默认 `JunQianz_Microsoft`。管理员首次登录后，将配置的 login 绑定到稳定 GitHub ID；后续角色判断使用稳定 ID。login 更名、绑定变更和管理员配置更新应有明确管理流程及审计。

GitHub OAuth App 或 GitHub App 的选择，需评估个人账号与 EMU 的应用授权策略、所需权限和 callback 能力后确定。

### 4.3 Copilot CLI 授权与 token 获取

当前按用户决定优先测试 PAT：API 直接向 Azure 创建独立命名的 Group 凭据，worker 以引用创建 Sandbox 并启动后台 host。该路径默认关闭，平台不自动核验 GitHub 身份、凭据来源或客户端可用性。为排查创建 HTTP 400，历史 PAT 测试曾采用不含 lifecycle 的最简 preset 请求，实例实测为空闲 5 分钟暂停。2026-12-04 用户另行确认并授权后续新建显式携带部署空闲间隔（默认 1800 秒）的 Memory 自动暂停并禁用自动删除；镜像及 CPU／内存仍不覆盖，已有实例不变。代码已发送该策略不等于 Azure 已保存，真实新建后须 GET 核对；不自动去掉策略重试。平台按 CLI 当前更新渠道升级旧版 CLI，再核对 host 实际使用的版本；历史新申请已实测自动升级和客户端新建会话，暂停恢复及本轮新策略仍待真实验证。配置、权限和限制见 [README](../README.md#pat-路径隔离-poc)、[关联需求 AC-09](requirements/req-sandbox-pat-renewal.md#12-关联补充新建-copilot-sandbox-默认空闲-30-分钟暂停)及 [历史测试记录](aca-copilot-sandbox-test-2026-11-22.md)。

#### 后续方案：Sandbox 发起 device flow，网站引导授权

申请获批后，申请人在网站点击“激活”，平台创建该申请对应的 Sandbox，并触发其中官方 CLI 的 `copilot login --device-code`。网站向申请人展示经校验的 GitHub 验证地址、一次性用户码及其有效信息；申请人在浏览器完成授权，无需进入 Sandbox、复制 token 或向平台提交 token。CLI 在 Sandbox 内完成授权，平台随后启动 host 并检查状态。**平台不得收集 GitHub 密码，不得将普通网站登录 token 冒充、转换或推断成 Copilot CLI token。**

> Device Flow 实现状态：审批后产生“待激活”记录；所有者专属的激活页面、加密用户码、状态机、取消/超时处理及 CLI/host 进程组件已通过模拟测试。真实 ACA 远程进程衔接、密钥链及持久运行尚未完成集成和实测，因此 Device Flow 真实激活入口仍被禁用；填写 Azure 配置本身不会自动打开入口。

- ACA 命令执行客户端使用 `executeShellCommand` 和单个 shell 命令字符串，分别引用参数；非零退出、无效响应和不确定结果不会报告为成功。该接口在命令结束后返回输出，不能假定支持实时流或常驻进程。已在一个真实测试 Sandbox 验证简单无敏感输出的命令，但尚未接入激活驱动或验证真实授权。命令参数不得包含秘密，返回输出不得直接记录。
- 平台提供只读取 Sandbox 列表的 Azure 权限检查；读取成功不代表具有创建或执行权限。403 只表示请求被拒绝，不能单独确定其根因。角色授权应限定范围并评估数据权限，不能假设组级 Data Owner 是最小权限。
- 激活前显著提示：网站申请账号、GitHub Copilot 授权账号以及未来连接 environment 的客户端账号必须一致。
- 该流程是后续实现目标，不是当前已可用能力；需先验证目标镜像的 CLI 版本、非交互执行与用户码安全回传方式。现有 Azure 单次命令接口能否支持该流程须实测，不能假定其提供交互式终端或实时流。
- 仅资源所有者可启动、查看或重试对应授权；授权请求绑定申请、Sandbox、用户和有效期。验证地址必须经校验，不在日志中记录用户码、设备凭据或 token；设备凭据不得发送给浏览器。用户应核对自己发起的授权请求和 GitHub 显示的应用及权限。
- 暂存的用户码使用 API 与 worker 共享的独立密钥加密，密文绑定资源和操作 ID；授权成功、取消或过期后清除。API 禁止缓存并且不在列表或审计中返回用户码；已过期密文在状态读取时也会清除。密钥不可复用网站登录密钥，轮换时需处理在途授权。
- GitHub 授权页面所列权限须先验证；若超出已允许范围，应中止并重新评估，不能声称该流程天然等同于 public-only PAT。
- CLI 可能在无系统密钥链时回退到明文配置文件；应验证并配置可用的凭据保护，不能自动接受明文存储。停止、恢复和快照中的凭据隔离也须验证。
- Copilot 登录成功、身份匹配、host 注册和客户端连接分别记录；未做身份核验时显示“身份未验证”。如已明确发现授权账号与申请人不一致，停止激活并提示重新授权。PoC 中用户确认账号一致不能冒充平台自动核验。
- Copilot CLI 的交互式 `/user list` 可展示已登录账号；是否能以稳定、受支持且不泄露凭据的方式自动获取账号及其稳定 ID，留待验证和后续加强。

GitHub 文档列出 Copilot CLI 交互式 OAuth 与非交互式环境变量认证方式，并指出环境变量中的支持 token 可由 headless CLI 使用。当前公开支持类型包括：

| 凭据类型 | 官方文档状态 | 设计说明 |
|---|---|---|
| Copilot CLI OAuth token（`gho_`） | 支持 | 首选由 Sandbox 内 Copilot CLI 登录流程取得，平台不收集 token |
| 用户级 fine-grained PAT（`github_pat_`） | 支持 | GitHub 文档要求 token 属于用户个人账号，并授予 Copilot Requests 权限；Repository access 可仅选 public repositories |
| GitHub App user-to-server token（`ghu_`） | 支持 | 需验证应用配置、用户授权、Copilot host 注册和目标账号是否适用 |
| Classic PAT（`ghp_`） | 不支持 | 不接受 |

#### 后续研究：平台取得用户 token

GitHub Copilot SDK 的 [OAuth 设置文档](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/github-oauth)说明应用可在用户授权后使用 OAuth App 或 GitHub App 的用户 token 调用 SDK；这不等于已证明该 token 在本项目的 CLI custom environment 注册场景中可用。此路径不是当前首选；如后续采用，须另行验证实际授予权限、host 注册、凭据安全及生命周期，不能擅自增加私有仓库或组织权限。管理员不能代用户创建个人 PAT。

#### 备选方案：用户提交支持的 token

若上述自动授权方式均不可行，手动提交 token 仅作为需另行确认的备选方案，不是当前首选用户流程。若采用，用户在受保护的授权页面提交一个 Copilot CLI 支持的 token，由后端验证后供其 Sandbox 使用。流程：

1. 页面只接受文档明确支持的 token 类型；不回显完整 token，也不写浏览器持久化存储。
2. 后端通过获准的 GitHub 身份接口验证 token，并确认其所属稳定用户 ID 与当前登录用户一致。
3. 后端使用不泄露 token 的检查确认 Copilot CLI 所需权限和适用权益。仅验证 GitHub profile 可读不能证明 Copilot 权益或 custom environment 可用。
4. 验证失败时清除本次提交的敏感数据并返回明确错误，不创建 Sandbox。
5. 通过验证后才记录授权状态，并为关联的交付任务提供凭据。

对于支持 Repository access 选择的 token 授权方式，本 PoC 默认限定为 **public repositories**。自动 OAuth 流程可请求的权限取决于其受支持的 GitHub 应用及授权界面；须单独验证，并按最小权限配置，不得假设该流程提供与 fine-grained PAT 相同的仓库选择项。若之后需要私有仓库，应明确向用户征求额外授权、显示所请求的访问范围并通过安全评审；不得默默扩大默认范围。

### 4.4 账号、EMU 与管理员规则

- 网站、Copilot host 和客户端使用同一 GitHub 账号是用户责任和激活页面明确提示；PoC 不要求自动比对稳定 ID，未经比对时不能声称身份已验证。后续可研究自动验证，不允许通过修改 login 或请求内容更换平台资源所有者。
- 对个人账号和 EMU 分别进行真实授权、host 注册和客户端连接测试。账号类型不能仅通过用户名中的 `_` 或命名格式判定。
- EMU 用户能否使用某一种 token 取决于其 Enterprise Copilot 权益、身份提供方和企业策略；GitHub 文档指出 EMU 需要由 Enterprise 分配 Copilot Business 或 Copilot Enterprise 权益，不应假设个人 Copilot Pro/Free 可用。
- 管理员默认 login 为 `JunQianz_Microsoft`，管理员名单可通过部署配置变更。首次登录后绑定稳定 ID；login 更名或账号迁移时须通过受控管理流程更新，不可仅凭相似用户名继承管理员权限。

如果自动授权或回退 token 无法通过上述 EMU 检查，该账号显示为“暂不支持/需要管理员处理”，不得以共享管理员凭据替代用户身份。

### 4.5 token 安全、传递与生命周期

- 若 host 运行及 Sandbox 恢复确实需要平台保留用户凭据，token 后端加密保存；加密密钥不得放在 MySQL 中，具体密钥管理方式须安全评审。存储 token 仅限经授权的后台服务读取。
- 首选 device flow 不向平台传送或保存用户 token；Sandbox 内的凭据保存机制、持久性和隔离须实测与评审。平台仅记录必要的非敏感授权及身份核验状态；未核验时不填写经过验证的 Copilot 身份 ID。
- 任务向已关联的 Sandbox 提供凭据时，只使用 CLI 官方支持的环境变量（优先评估 `COPILOT_GITHUB_TOKEN`）；禁止把 token 拼入 shell 命令、命令行参数、资源名称、标签、URL 或可见日志。
- 不将用户 token 烘焙进镜像或跨用户快照。每一份 Sandbox 只能取得所属用户的凭据；对进程环境、内存快照、文件权限、远程执行请求和错误日志进行访问控制。
- 在内存快照模式下，token 可能仍驻留在 Copilot 进程或 Sandbox 内存中。停止、恢复、重授权和删除时，须评估旧凭据继续可用的窗口及清除方式；未确定前不可承诺立即撤销所有快照中的凭据。
- ACA 的 [AI provider 凭据](https://sandboxes.azure.com/docs/sandboxes/credentials)可按 Sandbox Group 配置并供组内 Sandbox 使用；[组级托管身份](https://sandboxes.azure.com/docs/sandboxes/identity)也可能被组内 Sandbox 使用。交付前须核查并验证隔离：不能将共享 provider 凭据当作用户本人授权，也不能让 Sandbox 内代码获得不必要的组级 Azure 权限。
- token 过期或撤销时，停止盲目重试并将资源标记为“需要重新授权”；授权更新后再恢复 host 验证。token 替换和加密密钥轮换须具备原子更新、失败恢复及审计。
- OAuth 凭据不能假定永久有效；用户、GitHub 或企业策略可能使其失效，须支持通过网站重新发起授权。
- 认证请求和任务日志不得记录 token、client secret、完整授权请求体或包含凭据的环境变量；错误应脱敏且仍明确报告失败原因类别。

### 4.6 网站会话安全

- OAuth `state` 必须随机生成、短期有效并与发起登录的浏览器会话绑定；回调后只接受匹配且未使用的 `state`。
- 网站登录会话使用安全、HttpOnly、合适 SameSite 设置的 Cookie；生产 HTTPS 场景启用 Secure。写操作另做 CSRF 防护。
- 登录后轮换会话标识，设置有效期和退出机制；后端每次请求校验账号及角色，不信任前端提供的用户 ID、管理员标记或资源归属。
- Copilot 授权凭据不得放入 JWT claim、前端存储、URL、页面 HTML 或浏览器日志。
- 对 OAuth callback、token 提交、授权变更和管理配置执行输入校验、限流、审计和秘密脱敏；审计记录不包含凭据本身。

### 4.7 验收和待验证事项

1. 网站 GitHub 登录只建立网站身份；其 token 不能被误用为 Azure 或 Copilot token。
2. 个人账号可通过 Sandbox 内 CLI 的 device flow 在浏览器完成授权，无需登录 Sandbox 或向平台提交 token。
3. EMU 按企业授权策略分别测试授权与 host 使用；自动身份比对不作为 PoC 必需项。如失败，明确显示受限原因且不回退到共享账号。
4. 激活页面明确提示三个账号须一致；未实施自动比对时标记身份未验证。已发现不一致时停止激活；稳定 ID 自动核验列为后续增强。
5. 不擅自扩大仓库或组织权限；验证 device flow 实际授权范围，不能假定其与 public-only PAT 相同。
6. token 不出现在浏览器持久化存储、数据库明文、日志、命令行参数、资源标签或通用镜像中。
7. 过期/撤销、重新授权、token 替换、加密密钥轮换及 Memory 恢复场景均不会显示虚假的授权或就绪状态。
8. `JunQianz_Microsoft` 管理员首次绑定后以稳定 ID 判权；login 更名、伪造用户名和未授权配置变更不能获得管理员权限。

官方参考：

- [Copilot CLI 身份验证及支持的 token](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli)
- [EMU 管理用户权限与限制](https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/understanding-iam-for-enterprises/abilities-and-restrictions-of-managed-user-accounts)

以上资料描述 GitHub 当前公开的 CLI token 和账号能力；它们不替代本项目对网站授权、Copilot environment 注册、EMU 企业策略和凭据生命周期的验证。

## 5. 申请、审批、资源及审计的数据模型与接口

> 章节状态：已由业务方确认初稿。字段、数据库约束和接口路径是设计建议；实现前还需核实技术限制。

### 5.1 数据建模原则

PoC 使用 MySQL 保存四类业务记录：平台用户、Sandbox 申请、Sandbox 资源和追加式审计事件。若经验证需要平台持有 Copilot 凭据，应加密保存；若使用 Sandbox 内 device flow，则平台不应为此收集 token。授权状态的用户级与资源级关联、过期和并发控制须随最终方案设计，不能假设一个用户级状态足以证明其所有 Sandbox 均已授权。后台 worker 状态放在 Sandbox 资源记录中，不另建任务表。

核心原则：

- **审批状态与资源状态分离**：申请批准只表示审批通过，不表示资源已交付或就绪。
- **先建平台资源记录，再调用 Azure**：管理员批准时，在同一数据库事务中更新申请、创建 Sandbox 资源记录并写入审计事件。此时 Azure Sandbox ID 可以为空。后台 worker 之后领取该资源上的待处理操作。
- **持久化且可恢复**：资源记录保存当前操作类型、阶段、attempt、租约和下一次执行时间。worker 崩溃后可通过过期租约重新领取并检查外部资源状态。
- **避免重复副作用**：操作认领使用原子条件更新或事务锁；对 Azure 创建结果不确定时暂停并对账，不直接再次调用创建 API。
- **身份标识**：平台外部身份使用 GitHub 稳定用户 ID；内部主键和公开 API 资源标识建议使用 UUID，不依赖可编辑的 GitHub login。
- **秘密最小化**：若需要由平台保存 token，须加密保存；响应、普通审计详情和日志不返回或复制凭据。
- **保留业务历史**：申请撤回、审批和资源删除不级联清除审计记录；审计保存期限待后续确定。

### 5.2 逻辑数据实体

以下为逻辑字段，不是最终 SQL DDL。

#### 用户（`users`）

| 字段 | 用途 |
|---|---|
| `id` | 平台内部 UUID |
| `github_user_id` | GitHub 稳定数字 ID，唯一；身份关联和所有者判定依据 |
| `github_login` | 当前 login；用于显示和生成默认环境名，不是权限依据 |
| `copilot_auth_status` | 未授权、验证中、有效、失效、需重新授权等授权状态 |
| `copilot_token_ciphertext` | 可空的用户级加密凭据；不保存明文 |
| `copilot_token_key_version` | 密钥版本/密钥引用等非秘密元数据 |
| `copilot_auth_type` | 经验证的 CLI 支持凭据类型 |
| `copilot_subject_id` | 从授权凭据验证出的身份 ID，用于与网站身份比较 |
| `copilot_token_expires_at` | 若授权机制提供到期时间则保存；不据此假定永不过期 |
| `copilot_token_verified_at` | 最近一次成功验证时间 |
| `created_at`, `updated_at` | 记录创建及更新时刻 |

上述用户级凭据字段是原设计中的可选预留，并非首选 device flow 要求。首选方案中的授权和身份核验状态须按 Sandbox 分别记录，不能把某个 Sandbox 的登录成功当作该用户其他 Sandbox 也已授权；最终字段和迁移方案待实现设计确定。

管理员名单由受保护的部署配置提供，PoC 默认值为 `JunQianz_Microsoft`。首次认证时将配置 login 绑定到稳定 GitHub ID，实际 administrator 判断依据稳定 ID；login 改名或变更配置必须经过受控流程，并写入审计事件。

#### Sandbox 申请（`sandbox_requests`）

| 字段 | 用途 |
|---|---|
| `id` | 申请 UUID |
| `user_id` | 申请人 |
| `sandbox_type` | 第一阶段固定为 `copilot`，为未来扩展保留 |
| `purpose` | 用户填写的申请用途 |
| `status` | `pending`、`approved`、`rejected` 或 `withdrawn` |
| `submitted_at` | 提交时间 |
| `decided_by` | 管理员 GitHub 用户 ID；管理员自批时可与申请人相同 |
| `decided_at` | 审批时间 |
| `decision_reason` | 拒绝时必填，批准意见可选 |
| `environment_name` | 批准时确定的环境名称 |
| `created_at`, `updated_at` | 记录时间 |

一份申请最多关联一个 Sandbox 平台资源记录。被撤回的申请保留以供审计，不创建资源；拒绝后的重新申请创建新的申请记录，不覆盖原记录。

#### Sandbox 资源（`sandbox_resources`）

每条资源记录对应一个申请及一份预期的独立 Azure Sandbox。记录在外部调用前创建。

| 字段 | 用途 |
|---|---|
| `id` | 平台 Sandbox UUID |
| `request_id` | 来源申请；唯一，确保一份申请不会绑定多份资源 |
| `owner_user_id` | 平台资源所有者 |
| `environment_name` | GitHub Copilot environment 名称；平台侧唯一性约束和 GitHub 实际唯一范围需验证 |
| `azure_sandbox_id` | ACA 返回的 ID；创建完成前可为空 |
| `provisioning_status` | 待激活、排队、创建、等待用户授权、初始化、等待重新授权、需对账、失败和完成等交付状态；具体枚举待实现设计确定 |
| `lifecycle_status` | `unknown`、`running`、`stopping`、`stopped`、`resuming`、`deleting`、`deleted` 等 ACA 生命周期状态 |
| `readiness_status` | `not_checked`、`checking`、`ready`、`manual_verification_required`、`not_ready` 等 host 连接状态 |
| `operation_type` / `operation_stage` | 当前需执行的创建、初始化、停止、恢复、重试或删除操作及阶段 |
| `operation_id` | 当前操作 UUID，供 worker 对账和识别重复请求 |
| `attempt_count` / `next_attempt_at` | 有界重试计数及调度时间 |
| `lease_owner` / `lease_expires_at` | worker 任务认领租约，进程崩溃后可重新领取 |
| `last_error_code` / `user_error_message` | 不含敏感内容的错误类别及给用户的简明原因 |
| `diagnostic_details` | 限管理员读取的脱敏诊断信息；不得保存 token 或完整敏感 API 请求 |
| 授权与身份核验状态 | 按 Sandbox 记录登录进度及身份是否验证；不得保存 token 或把未验证标记为已匹配，具体字段待实现设计确定 |
| `manual_readiness_by` / `manual_readiness_at` | 人工确认就绪的操作者及时间 |
| `created_at`, `updated_at` | 记录时间 |

实际 Sandbox 被删除后，资源记录和审计历史仍保留；用户工作内容在资源删除后的存留规则尚未定义。Azure ID 未知且创建结果不确定时，记录状态为 `needs_reconciliation` 并暂停再次创建。

**无独立任务表的权衡：** 这一方案减少 PoC 数据实体，但同一资源记录同时承载 Azure 资源和当前操作状态。worker 必须保证租约/原子认领、状态条件更新、平台重启恢复和超时对账均可靠。未来若一个资源需要并行或可查询的多条独立操作历史，再考虑拆分任务/操作表；本阶段每资源只允许一个活动操作。

#### 审计事件（`audit_events`）

| 字段 | 用途 |
|---|---|
| `id` | 审计事件 UUID/递增序号 |
| `actor_user_id` | 发起动作的用户；系统 worker 使用受控的 system actor 标识 |
| `target_type` / `target_id` | 申请、资源、账号或配置等被操作对象 |
| `action` | 申请提交/撤回、批准/拒绝、人工就绪确认、重试、启停、删除、配置变更等 |
| `reason` | 管理员原因或人工确认说明；按动作规则可选/必填 |
| `occurred_at` | 事件时间 |
| `safe_metadata` | 不含秘密的最小附加信息，例如状态变化和操作 ID |

审计事件采用追加式记录；普通管理界面不提供修改或删除入口。写入审计失败时，审批或关键状态变更应在同一数据库事务中回滚，避免操作成功但没有审计记录。审计保留期限和导出要求待定。

### 5.3 状态及事务边界

**申请状态：**

```text
pending ──→ approved
    │           │
    ├──→ rejected
    └──→ withdrawn
```

`approved` 不因交付失败而回退；需重新授权时保留批准结果。已 `rejected` 或 `withdrawn` 的申请不可被重复审批。拒绝后重新申请创建新的申请记录。

**资源状态分三轴记录：**

- `provisioning_status` 表示 Azure 创建和 host 初始化进度。
- `lifecycle_status` 表示 Azure Sandbox 实际运行、停止、恢复或删除状态。
- `readiness_status` 表示 Copilot host 的连接验证状态。

三者互不替代；例如 Sandbox 为 `running` 而 `readiness_status=manual_verification_required` 是合法状态。

批准事务应原子地完成：条件更新待审批申请、写入审批结果、创建待激活资源记录、写入审计事件。若任一环节失败，事务整体回滚。批准本身不排队或触发外部创建；仅在申请人发起激活并成功持久化任务后，worker 才可领取任务。

用户撤回和管理员审批并发时，用条件状态更新或行锁保证只有一个操作成功。worker 领取资源操作后记录租约和 `operation_id`；写入远程调用结果前再次核对当前操作未被更新或删除操作取代。

### 5.4 API 设计

业务 API 版本前缀建议为 `/api/v1`。以下路径和 HTTP 状态码为 PoC 设计草案；请求及响应 JSON 细节在实现前形成接口 schema。

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| `GET` | `/api/v1/me` | 已登录用户 | 返回本人稳定 ID、login、角色和授权状态，不返回凭据 |
| `GET` | `/api/v1/me/copilot-authorization` | 本人 | 原用户级授权接口草案；资源级授权状态及接口需重新设计 |
| `POST` | `/api/v1/me/copilot-authorization/flows` | 本人 | 原用户级授权接口草案；首选 device flow 按资源激活，具体接口需重新设计 |
| `POST` | `/api/v1/me/copilot-authorization/token` | 本人 | 非首选备选接口；仅在另行确认安全方案后考虑 |
| `DELETE` | `/api/v1/me/copilot-authorization` | 本人 | 原用户级凭据管理接口草案；Sandbox 内授权的移除和 GitHub 端撤销行为须另按授权机制设计 |
| `GET` | `/api/v1/requests` | 本人 | 分页查询自己的申请和对应交付摘要 |
| `POST` | `/api/v1/requests` | 已登录用户 | 提交用途申请；无需先完成 Copilot 授权，不接受客户端指定所有者或审批状态 |
| `GET` | `/api/v1/requests/{request_id}` | 申请所有者/管理员 | 查询申请详情；失败信息按角色脱敏 |
| `POST` | `/api/v1/requests/{request_id}/withdraw` | 申请所有者 | 撤回待审批申请，追加审计记录 |
| `GET` | `/api/v1/admin/requests` | 管理员 | 分页查询待审批和历史申请 |
| `POST` | `/api/v1/admin/requests/{request_id}/decision` | 管理员 | 批准或拒绝；可修改 environment 名称，拒绝必须提供原因 |
| `GET` | `/api/v1/resources` | 已登录用户 | 默认仅列出当前用户的资源；管理员可通过管理员专用接口查看全量资源 |
| `GET` | `/api/v1/resources/{resource_id}` | 资源所有者/管理员 | 查询状态、失败摘要、连接指引和当前操作 |
| `POST` | `/api/v1/resources/{resource_id}/activate` | 资源所有者 | 建议的激活接口：对待激活资源提交幂等交付任务；授权验证码读取与重试接口待设计 |
| `POST` | `/api/v1/resources/{resource_id}/stop` | 资源所有者 | 发起停止操作，返回异步操作状态 |
| `POST` | `/api/v1/resources/{resource_id}/resume` | 资源所有者 | 发起恢复和后续就绪验证 |
| `POST` | `/api/v1/resources/{resource_id}/refresh` | 资源所有者/管理员 | 按需读取 Azure 状态，不主动启动或停止 Sandbox |
| `POST` | `/api/v1/resources/{resource_id}/readiness-confirmation` | 资源所有者/管理员 | 人工确认连接结果，记录操作者和时间 |
| `GET` | `/api/v1/admin/resources` | 管理员 | 分页查看全部资源及脱敏诊断信息 |
| `POST` | `/api/v1/admin/resources/{resource_id}/reconcile-create` | 管理员 | 基于管理员独立核实的候选 ID，核对同组资源及原创建标签；不判断资源不存在或重复创建 |
| `POST` | `/api/v1/admin/resources/{resource_id}/retry` | 管理员 | 对账和检查通过后重试失败操作 |
| `DELETE` | `/api/v1/admin/resources/{resource_id}` | 管理员 | 二次确认后删除 Azure 资源，保留平台申请、资源和审计记录 |
| `GET` | `/api/v1/admin/audit-events` | 管理员 | 按时间、操作者、对象和动作分页查询审计事件 |

异步操作返回操作资源 ID 和当前状态；建议新建操作使用 `202 Accepted`。重复写入使用客户端幂等键或基于当前状态的条件更新；对同一申请批准、撤回或资源启停的重复调用，不得重复产生外部资源副作用。错误使用稳定错误码和明确状态码，不能将后端失败包装成成功响应。

### 5.5 响应与可见性

- 用户仅可访问本人申请、授权状态及资源；通过修改 UUID 访问他人数据应返回无权限/不存在，不泄露目标对象信息。
- 管理员接口每次请求都由后端基于稳定 GitHub ID 检查权限；前端隐藏按钮不作为安全边界。
- 用户看到简明失败原因、当前阶段和下一步；只有管理员能看脱敏诊断信息。
- API 不返回 GitHub/Copilot token、加密密文、Azure 服务主体凭据、内部秘密或完整认证头。
- 申请及资源列表使用稳定分页和排序；只返回视图必需字段，审计列表不暴露原始敏感请求。
- 人工就绪确认只记录确认操作者、时间和必要说明；确认动作不伪造自动健康检测数据。
- 删除 API 完成后资源状态可标记为 `deleted`，但平台资源记录、申请记录和审计记录仍保留。

### 5.6 待后续确定与验收

- GitHub login 长度/命名规则及 Copilot environment 唯一性范围。
- MySQL 最低版本、事务与租约实现方式、索引、迁移和备份策略。
- 申请、资源和审计的保存期限及删除后的工作内容策略。
- API 速率限制、分页上限和操作超时阈值。
- 通过真实 ACA 环境验证资源操作的异步行为，及 worker 超时后如何安全对账。

验收至少覆盖：跨用户访问隔离、管理员后端鉴权、并发审批和撤回互斥、写操作幂等、worker 重启恢复、Azure 创建超时不重复创建、人工确认有审计、敏感字段不出现在 API 响应和日志中。

## 6. ACA Sandbox 交付与生命周期

> 章节状态：已由业务方确认初稿；涉及的技术能力仍需真实环境验证。

### 6.1 目标与边界

每一份获得批准的 Copilot Sandbox 申请，目标是创建一个独立的 Azure Container Apps (ACA) Sandbox，归属于申请人，并在其中运行以申请人 GitHub 身份注册的 Copilot environment。用户从支持自定义 environment 的本地客户端连接；网站展示申请、交付及运行状态和连接指引。

**批准不等于可用。** 平台需要分别跟踪审批结果和资源交付状态。只有完成约定的连接验证，才能将 environment 标记为“就绪”。创建、初始化或验证未完成时，不得向用户展示“已就绪”。

本章中的自动恢复与就绪检测是**设计目标**，不是对现有实现或 Azure/GitHub 服务能力的保证。

### 6.2 已确认的规则

| 项目 | 第一阶段规则 |
|---|---|
| 资源隔离 | 一份申请对应一个独立 Sandbox，资源归属于申请人 |
| 资源平台 | 使用已有的 ACA Sandbox Group；调用 Azure **REST API**，不依赖 Azure CLI |
| 基础镜像 | 优先使用支持 systemd 的官方 Copilot 镜像；具体版本和初始化机制须验证 |
| 身份 | Copilot host 使用申请人的 GitHub 身份和 Copilot 权益；授权方式详见后续第 4 章 |
| environment 名称 | GitHub login 保留大小写，取第一个下划线前的部分，加 `_SandBox_Env`；后续资源追加 `-2`、`-3`，管理员可修改 |
| 空闲策略 | 默认空闲 30 分钟自动暂停，Suspend Mode 默认 Memory |
| 有效期 | 第一阶段不设置自动到期 |
| 用户操作 | 查看本人资源、停止和恢复；不能删除 |
| 管理员操作 | 查看资源状态、处理异常，确认后删除或回收 |
| 失败资源 | 创建部分成功时保留，以便排障；不自动删除 |
| 网络 | 默认允许出站，确保 GitHub 相关地址可访问；具体访问依赖须验证 |
| 通知 | 状态与告警优先显示在网站，本阶段不依赖邮件 |

订阅、区域、资源组、已有 Sandbox Group、镜像和规格由部署配置提供，不硬编码在代码中。平台调用 Azure 所用的身份与用户的 GitHub 身份是不同的凭据；具体权限和凭据管理将在第 4 章讨论。

### 6.3 交付流程

```text
管理员批准申请
  → 保存待激活资源记录，不创建 Azure Sandbox
  → 申请人在网站点击激活；平台提交持久化的交付任务
  → 调用 ACA Sandbox 数据平面 REST API 创建 Sandbox
  → 记录 Azure 资源标识并等待 Sandbox 可操作
  → Sandbox 内 CLI 发起 device flow；网站提示账号一致并展示一次性用户码
  → 申请人在浏览器完成授权；未自动核验身份时记录“身份未验证”
  → 初始化工作目录和 Copilot host 服务
  → 验证 host 在线及连接能力
  → 验证通过：标记就绪；无法验证：标记待验证；失败：显示失败阶段
```

设计要点：

1. **先保留审批结果。** 批准后等待用户激活；激活后才创建 Sandbox。未授权或授权失效时保留批准结果并等待用户授权。PoC 不以自动身份比对作为启动前提，但须显著提示账号一致，明确标记身份未验证，并在已发现账号不一致时停止激活。
2. **异步交付。** 网站不等待长时间 Azure 调用结束；后台任务的进度及失败结果需要持久化，以便平台重启后恢复处理或对账。
3. **资源关联。** 保存申请 ID、任务标识和 Azure 返回的 Sandbox ID；资源可使用非敏感的关联标识帮助排障和对账。具体标识方式与 API 行为须验证。
4. **审批与激活并发。** 对同一申请的重复或并发审批、激活不得产生多个有效交付任务或重复创建 Sandbox。
5. **授权不等于就绪。** 通过 GitHub 登录或取得 token，并不能单独证明 Copilot 权益、host 注册和客户端连接均有效。
6. **避免重复 host。** 初始化时需检查镜像是否已配置或运行 host，避免与新服务重复启动。

#### 名称处理

例如，`Junqianz_Microsoft` 的基础名称为 `Junqianz_SandBox_Env`；后续名称建议为 `Junqianz_SandBox_Env-2`、`Junqianz_SandBox_Env-3`。管理员批准时可修改名称。名称的合法字符、唯一性作用域、并发分配和冲突处理以实际 GitHub host 行为为准，须在真实交付前验证；名称本身不作为资源归属或权限判断依据。

### 6.4 运行、暂停与恢复

| 场景 | 目标行为 |
|---|---|
| Sandbox 冷启动 | 由镜像支持的服务管理机制启动 Copilot host；验证镜像实际支持情况后确定具体配置 |
| host 进程异常退出 | 服务管理机制有限重试；持续失败时在网站显示告警与可诊断状态 |
| 用户主动停止 | 停止资源；后台检查不得意外唤醒它 |
| 空闲自动暂停 | 按已配置的 30 分钟及 Memory 模式处理；实际空闲判定须在目标环境验证 |
| 用户恢复 Memory 快照 | 恢复已有内存和进程状态后，重新检查 host 的连接能力；不能因进程仍存在就直接标记就绪 |
| 恢复后授权失效 | 显示需要重新授权；不持续盲目重试 |

优先镜像中的 host 将由服务管理器以前台进程方式管理，而不是依赖临时终端中的 `nohup`。服务管理器能管理进程启动与退出，但不能单独证明 host 已向 GitHub 注册或用户可以连接。

用户已在本机成功执行 `copilot config ahpEnvironment.allowCreatingNewSessions true` 和 `copilot --no-auto-update --host-environment "JunQian_CLI_Env" --log-level debug`，输出显示 host 已启动并返回 environment ID；该证据不等于已在 ACA Linux 镜像中验证或已验证客户端连接。GitHub 当前的 [custom environment 文档](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)示例使用 `--environment-host`；实际实现须固定并验证 Sandbox 镜像内 CLI 版本和参数，不能假设两个参数可互换。

2026-11-22 的[手工测试](aca-copilot-sandbox-test-2026-11-22.md)中，门户 PAT 实验模板的 CLI 1.0.114 使用 `--host-environment` 启动后，客户端可以连接并新建会话；一次手动停止恢复后，原 host 进程仍在但客户端不可用，重启 host 后新旧会话恢复。次日另一次恢复后，用户报告无需重启即可继续旧会话和新建会话，但连接较慢。不能假设恢复后必定需要重启；需验证后再决定何时重启。此结果不证明 REST 创建路径、平台自动化恢复或凭据隔离已通过验证。

已确认：GitHub 客户端不能通过选择 environment 自动唤醒已暂停的 ACA Sandbox。暂停后用户须先在平台恢复 Sandbox；恢复后平台重新检查 host 连接。GitHub Codespaces 的自动唤醒能力不能套用于 ACA Sandbox。

Memory 快照可能包含进程内凭据和用户工作状态。快照、Sandbox、工作目录和日志的访问边界需要与用户归属一致；不将已包含用户授权状态的快照作为跨用户通用模板。工作区持久化范围和具体凭据保护机制仍需第 4 章及真实环境验证后确定。

### 6.5 就绪与连接验证

目标验证顺序：

1. 确认 Azure Sandbox 处于可运行状态。
2. 确认 Copilot host 服务已启动，并检查明确的启动错误。
3. 验证 environment 已可被支持的客户端发现和连接；自动身份比对未实现时单独标明“身份未验证”。
4. 按约定的验收方式验证能实际建立会话。

第 1、2 步只能证明基础资源或进程状态，**不能替代第 3、4 步**。受支持的自动化发现、连接和会话验证接口尚未确认：

- 若存在可验证的受支持接口，优先使用自动检查。
- 若暂时无法自动验证，显示“待验证”，由管理员或用户实际连接确认；不伪造自动成功结果。
- 手动确认的具体操作、记录方式和验证时效待后续章节设计。

恢复后、凭据变更后以及连接异常时，需要重新判断可用性。对停止中的 Sandbox，不应以执行远程命令的方式进行周期性探测；各类查询是否触发唤醒，需要结合实际 ACA API 验证。

### 6.6 失败、对账、删除与告警

| 情况 | 设计处理 |
|---|---|
| 授权失败或失效 | 保留批准结果及已创建的 Sandbox，等待用户通过网站重新授权 |
| REST 创建请求超时或结果不确定 | **停止自动重复创建并先对账**；确认没有已创建资源后，才允许再次创建 |
| 创建成功但初始化失败 | 保留 Sandbox 和关联标识，显示失败阶段；管理员排障或在明确状态后重试 |
| host 持续启动失败或连接验证失败 | 保留资源，显示失败或待验证状态，不显示就绪 |
| 管理员删除资源 | 网站要求二次确认；删除成功后保留申请及操作审计 |
| 删除失败 | 显示失败并保留资源记录与审计，不提前标记为已删除 |

对账不能仅凭一次空列表或请求超时就假定资源不存在；应结合 ACA API 的实际一致性、关联标识、返回结果及必要的人工确认确定后续动作。重试策略、超时阈值及管理员恢复操作在技术验证后细化。

对于创建结果不确定且尚无 Azure ID 的情况，管理员可先通过 Azure 操作记录独立核实资源归属，再提交候选 Sandbox ID。平台只读取同一 Sandbox Group 内的候选资源，并核对 ID、平台资源标签与原创建操作标签；标签用于关联，不构成归属证明。匹配后仍需初始化和验证 host，不自动创建替代资源。该有限对账能力不能证明资源不存在，也不能代替其他操作结果不确定时的人工处理；真实 Azure 行为仍须验证。

网站应展示失败或保留资源的状态，并提示持续运行、保留或恢复资源可能产生费用；具体计费以 Azure 实际规则为准。告警不依赖第一阶段未实现的邮件功能。

### 6.7 验收场景

以下需通过真实测试环境分别验证，不能仅以单元测试或模拟接口代替：

1. 个人账号与 EMU 账号各自完成授权、创建、注册和客户端连接；记录实际使用的测试账号。自动身份比对不作为 PoC 必需项，未实现时明确记录未验证。
2. 同一用户多次申请、不同用户名称基础部分冲突、管理员修改名称和并发审批按约定处理。
3. Sandbox 的默认 Memory 模式、30 分钟空闲暂停和用户主动停止行为符合配置。
4. Memory 恢复后验证连接；冷启动及 host 进程异常退出后按服务管理策略恢复或显示明确失败。
5. GitHub 授权失效、GitHub 网络不可达及 host 进程存在但连接失败时，不显示假就绪。
6. 创建超时但 Azure 可能已创建资源时，不重复创建；部分失败资源保留且可对账。
7. 后台检查不意外唤醒用户主动停止的 Sandbox。
8. 用户只能启停自己的资源；管理员删除需确认，失败可追踪，审计保留。
9. 网站显示资源状态、必要的费用提示和异常信息，不依赖邮件通知。

### 6.8 待验证和待后续章节决策

- GitHub 个人账号与 EMU 的应用授权、企业策略及 Copilot host 资格；用户凭据的获取、有效期、轮换和撤销。
- 官方 Copilot 镜像的实际版本、PID 1、已有服务、host 安装及自动启动机制。
- 目标 CLI 版本的 host 参数：CLI 1.0.114 在一次门户模板手工测试中验证了 `--host-environment`；[GitHub 当前指南](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)示例使用 `--environment-host`。其他版本和部署路径需各自验证，不能假设两者等价。
- 是否存在受支持的自动就绪和实际连接检测接口，以及如何识别用户授权失效。
- Azure REST API 版本、请求响应、异步操作、资源关联标识及结果不确定时的对账方式。
- ACA 的空闲判定、Memory 恢复后连接重建、探测对暂停或唤醒的影响。
- Azure 平台身份的最小权限、用户凭据保护、工作区持久化和跨用户隔离方案。
- GitHub 所需出站域名及企业网络限制；默认允许出站不代表已经验证目标环境连通。

参考资料：

- [ACA Sandboxes 概览与生命周期](https://learn.microsoft.com/en-us/azure/container-apps/sandboxes-overview)
- [ACA Sandbox 生命周期](https://sandboxes.azure.com/docs/sandboxes/sandbox/lifecycle)
- [ACA Sandbox 磁盘镜像](https://sandboxes.azure.com/docs/sandboxes/disk-images)
- [GitHub 自定义 environment 指南](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)
- [Copilot CLI 身份验证](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli)

## 7. 部署、配置、运维与异常处理

> 章节状态：已由业务方确认初稿。此处定义 PoC 运维目标，不代表项目已部署或已验证。

### 7.1 PoC 部署拓扑

PoC 使用 Docker Compose 部署在本机，当前仅允许本机访问；用户的 ACA Sandbox 仍由 Azure 承载。

| Compose 服务 | 职责 | 网络暴露 |
|---|---|---|
| `web` | 提供 React 静态资源；作为浏览器访问入口及 API 反向代理 | 本机 PoC 仅绑定 loopback HTTP；未来 LAN 使用 HTTPS |
| `api` | Flask 网站登录、申请、审批、资源和审计 API | 只接入 Compose 内部网络 |
| `worker` | 领取并执行 Sandbox 创建、初始化、启停、恢复验证和删除任务 | 只接入 Compose 内部网络；不提供公开管理端口 |
| `mysql` | 业务、授权密文、资源操作状态和审计持久化 | 只接入 Compose 内部网络；不对 LAN 公布数据库端口 |

`api` 和 `worker` 使用相同后端代码与配置，但以独立进程运行。PoC 先以单个 worker 实例运行；如需增加实例，必须依赖 MySQL 中已确认可靠的原子认领/租约机制。前端路由、OAuth callback 和 API 入口使用同一 origin。本机 PoC 暂用 `http://127.0.0.1:8080`；LAN 访问仍需要 HTTPS。

### 7.2 局域网 HTTPS 与访问边界

- 当前用户选择先仅在本机通过 HTTP 测试，不开放给其他 LAN 设备。需要多设备访问时，恢复受控 LAN HTTPS；仅把服务端口绑定到 LAN 并不自动构成安全隔离。
- HTTPS 使用自签名证书。证书应包含测试者实际使用的稳定 DNS 名称或 IP 地址作为 Subject Alternative Name；测试客户端须明确安装并信任该证书后再登录，不应通过忽略浏览器证书警告来规避信任验证。
- GitHub 授权应用的 callback 地址必须与实际访问的 HTTPS origin 完全匹配。TLS 信任链、名称匹配、Cookie Secure 属性和 OAuth callback 均须在 LAN 测试设备上验证。
- 局域网自签名证书仅用于 PoC。未来对外开放必须评估受信任公有/企业证书、域名、HTTPS 终止、入口防护、登录准入和生产会话策略；不复用“开放测试端口”的方案。

### 7.3 部署配置与凭据

订阅 ID、资源组、区域、Sandbox Group、磁盘镜像、CPU/内存、自动暂停策略和模板版本均作为部署配置，不硬编码在应用中。GitHub OAuth 应用设置、管理员 login、Azure 平台身份和数据库连接也由部署者配置。

- 本机 PoC 使用不入库的 `.env` 文件，由 Docker Compose 注入需要的服务。仓库只提供不含真实值的配置示例；`.env` 权限应限制到受信任的部署操作者。
- `.env` 只是 PoC 的本机配置方式，不是生产级密钥库；不将其打包进容器镜像、不提交版本控制、不通过截图或日志泄露。
- Azure 订阅及 ACA 配置采用可修改的运行时设置。平台调用 Azure Sandbox **REST API**，使用专用服务主体；不得依赖或调用 Azure CLI。
- GitHub OAuth client secret、Azure 服务主体凭据和用户 Copilot token 属于不同秘密，按第 4 章的身份及密钥边界分别保护。
- 启动前校验必需的非秘密配置和秘密是否存在，但错误信息只指出缺少的配置项名称，不输出其值。

配置项示例（仅名称，示例文件中的值必须为空或使用占位值）：

| 配置组 | 主要配置 |
|---|---|
| 服务 | `PUBLIC_BASE_URL`、`COOKIE_SECURE`、前端/API 入口设置 |
| 数据库 | MySQL 地址、数据库名、用户及密码 |
| GitHub 网站登录 | OAuth/App client ID、client secret、callback 配置 |
| 管理员 | 管理员 GitHub login allowlist |
| Azure 平台身份 | 认证类型；服务主体 tenant/client/secret，或未来 Azure 托管身份配置 |
| ACA Sandbox | 订阅 ID、资源组、区域、Sandbox Group、镜像和规格 |
| 用户 Copilot token 加密 | 与数据库分离的加密密钥或密钥服务引用、密钥版本 |

### 7.4 启动、迁移与数据持久化

1. MySQL 使用 Docker named volume 持久化；重建或更新应用容器不得清除数据库卷。
2. 采用显式数据库 schema migration。升级前应按需执行手动备份；应用启动不能悄悄把 schema 不兼容视为成功。
3. Compose 的服务启动顺序不代表依赖服务已完全可用。API/worker 在初始化数据库会话前应有有限重试和明确超时；仍失败时进程应报告失败并保持非就绪状态。
4. 持久化操作状态在 worker 运行前可恢复；worker 启动时扫描过期租约，并依据资源记录中的 operation ID 对账。
5. 本阶段提供数据库手动备份及恢复说明；不配置自动云备份。PoC 未制定审计/业务数据保留期限，需由部署者按测试数据敏感度管理本机备份。
6. 手动恢复数据库后，需先检查未完成的资源操作和 Azure Sandbox 实际状态，再开放用户操作，避免因恢复旧数据库快照而重复创建或删除资源。

### 7.5 健康检查、日志与日常运维

- **API 健康检查**：分别报告应用进程和 MySQL 依赖状态。依赖不可用时返回非成功状态，不把 Azure host 未就绪误报成 API 健康。
- **worker 健康检查**：单独检查 worker 心跳、最近成功认领任务的时间及过期租约；无任务时不得错误判定故障。
- **Sandbox 状态**：平台 UI 明确显示交付、ACA 生命周期和 host 就绪状态。平台 API/worker 健康不代表某个 Sandbox 已连接。
- **日志**：容器日志输出至 stdout/stderr；通过结构化的 request/operation/resource 标识关联事件。禁止记录授权 header、token、client secret、远程执行中的秘密、数据库凭据或未脱敏的 OAuth 请求体。
- **诊断**：用户看到简明原因和下一步，管理员看到脱敏诊断信息。失败及告警优先显示在网站，本阶段不依赖邮件。
- **费用提示**：显示 Sandbox 运行、保留或恢复可能产生 Azure 费用；准确计费取决于 Azure 定价和实际生命周期。
- **停止资源保护**：后台巡检不能用会触发 Sandbox 自动恢复的操作探测已停止 Sandbox；任何资源查询/执行的唤醒副作用必须在目标 ACA API 版本实测。
- **自动暂停**：标准 Sandbox 创建默认配置为 30 分钟空闲自动暂停、Memory 模式；PAT 测试路径暂由 Azure preset 决定，须核查实际设置。具体空闲判定和 host heartbeat 是否影响暂停须真实验证，不能依赖未验证的假设。

### 7.6 worker 错误处理与恢复

| 故障 | 处理 |
|---|---|
| MySQL 暂时不可用 | API/worker 有限退避重试；未成功时返回/记录失败，不丢弃任务或显示成功 |
| worker 崩溃 | 操作租约过期后由 worker 重新领取，先核对资源当前操作和 ACA 实际状态 |
| Azure 创建请求超时 | 标为结果不确定并停止创建重试；按 operation ID/标签/列表等经验证的方式对账，确认无资源后方可再次创建 |
| Azure `401`/`403` 或授权失败 | 标记平台集成错误，管理员检查服务主体权限/凭据；不在用户界面暴露认证细节 |
| Azure `429`/可重试服务故障 | 依策略有限退避；达到上限后保留失败状态和已有资源，提示管理员处理 |
| Sandbox 已创建、Copilot 初始化失败 | 保留资源及资源记录供排障；不得以重新创建代替初始化恢复 |
| 用户 Copilot token 过期/撤销 | 标记等待重新授权；停止用旧 token 无限重试 |
| 用户主动停止资源 | 不由后台健康轮询唤醒；只有用户发起恢复才进入恢复操作 |
| Azure 删除失败 | 保留平台资源记录和诊断状态，显示管理员错误；不得标记为已删除 |

错误重试次数、超时阈值及退避间隔为 PoC 配置项，默认应有限且有上限；任何创建重试必须先满足对账前置条件。

### 7.7 镜像与升级策略

- Sandbox 镜像、Copilot CLI/host 版本由管理员部署配置显式指定；版本和对应初始化逻辑需经验证后再用于新的资源。
- 不在后台自动升级现有 Sandbox 镜像或运行中的 Copilot host。
- 新版本先使用保留的测试 Sandbox 验证创建、启动、授权、注册、连接、停止及恢复，再更新默认模板。
- MySQL schema 变更通过迁移完成；平台应用升级与 Sandbox 镜像升级是不同变更，应分开回滚和审计。

### 7.8 PoC 后对外开放

PoC 后计划让外部用户访问，但托管服务暂不预设为 ACA 或 App Service，留待单独评估。正式开放前至少重新评审：HTTPS 及证书、受信任域名、Enterprise 用户准入、平台身份和最小 Azure 权限、托管密钥服务、备份与恢复、审计保存、速率限制、网络策略、告警渠道及成本治理。届时 Azure 托管平台身份可替代本机服务主体；不把开发用 `.env` 原样带入公开部署。

## 8. 验收标准、风险和待验证事项

> 章节状态：已由业务方确认初稿。本章是验收计划和风险登记，不表示真实云端、Copilot 或账号测试已经通过。

### 8.1 验收原则

- 区分单元/模拟测试、Docker Compose 集成测试和真实 GitHub/ACA 端到端测试；模拟成功不能当作真实集成成功。
- 对每项测试记录环境、账号类型、日期、使用的非敏感版本信息、结果和证据位置；不得记录 token、client secret 或完整认证响应。
- 分别记录个人 GitHub 账号和 EMU 的实测结果。**两者是否都必须通过才算 PoC 整体完成，尚待业务方决定**；在决定前不得把 EMU 未验证或失败描述为已支持。
- 申请获批、Sandbox Running、Copilot CLI 进程存在和客户端实际可连接必须分别报告。
- 采用“人工验证就绪”时，记录实际连接的确认人和时间，不得描述为自动健康检查结果。
- 创建失败、外部响应不确定、授权阻塞或企业策略限制都应明确记录；不把未完成状态标为成功。
- 真实 ACA Sandbox 是可计费资源；创建、停止、恢复和保留测试环境均纳入测试计划。**删除测试资源须另行确认**。

### 8.2 功能验收

| 编号 | 验收条件 | 证据 |
|---|---|---|
| F-01 | GitHub 登录后能根据稳定用户 ID 识别用户，login 仅用于展示；用户不能访问其他人的申请和资源 | API/Playwright 权限测试，GitHub 登录实测 |
| F-02 | 激活时提示网站、授权与客户端账号一致；账号未自动核验时如实标记，已发现不一致时停止激活 | 页面提示、授权状态及核验状态记录；无秘密值 |
| F-03 | 核验 device flow 的实际授权范围；不擅自扩大仓库或组织权限 | 授权流程截图/配置及范围验证 |
| F-04 | 用户可提交用途申请、查看本人申请和审批结果、撤回待审批申请 | 自动化 API/E2E 测试 |
| F-05 | 管理员可查看并批准/拒绝；拒绝必须有原因；批准可更改名称，管理员自批可审计 | 管理 API/UI 测试及追加审计记录 |
| F-06 | 撤回与审批并发时只有一个最终状态；批准后只保存待激活记录，用户激活后才异步调用 ACA；重复激活不重复创建 | 数据库事务/并发测试、任务状态及 ACA 调用记录 |
| F-07 | 名称规则支持 `_SandBox_Env` 以及后续序号，冲突时管理员可改名 | 单元和真实账号注册测试 |
| F-08 | 用户只能停止/恢复自己的 Sandbox；管理员可查看、重试和确认删除，删除失败不标为已删除 | API 访问控制测试及真实生命周期证据 |
| F-09 | 审批、撤回、操作重试、人工就绪、资源启停和删除均可查询审计 | 审计查询测试；记录操作者和时间 |
| F-10 | 普通用户只看到简明原因；管理员可以查看脱敏诊断；任何接口均不返回凭据 | 响应 schema、访问控制和日志扫描测试 |

### 8.3 真实集成与生命周期验收

| 编号 | 验收条件 | 证据 |
|---|---|---|
| I-01 | 平台以配置的服务身份，通过 ACA Sandbox REST API 完成创建、读取、启停、恢复和经确认后的删除操作；不要求 Azure CLI | 非秘密 API 请求元数据、状态变化和返回状态码 |
| I-02 | 个人账号与 EMU 分别验证 Copilot 授权、host 注册、environment 列表可发现及本地 Copilot 工具的实际连接 | 各自独立的测试记录；失败时注明具体策略阻塞 |
| I-03 | 用户通过网站完成 Sandbox 内 CLI device flow，不登录 Sandbox、不向平台提交 token；成功后自动启动 host | 授权及启动记录、客户端连接证据；不记录验证码或 token |
| I-04 | 冷启动能按已验证的镜像/服务机制恢复 host；Memory 停止/恢复保留用户工作内容并恢复 host 连接 | Sandbox 状态、受控日志、文件检查和客户端连接确认 |
| I-05 | host 进程退出后按约定有限重试；持续失败显示错误，不冒充就绪 | 故障注入结果及状态/日志 |
| I-06 | 用户主动停止后，平台健康检查、巡检和 UI 查询不意外唤醒 Sandbox | 停止前后 ACA 状态/费用状态及请求审查 |
| I-07 | Azure 创建响应丢失或超时后，平台先进入对账状态；确认不存在前不重复创建 | 模拟故障加真实测试环境对账证据 |
| I-08 | Sandbox 运行/host 连接无法自动检测时显示“人工验证就绪”；owner/admin 实际连接确认后记录操作者和时间 | UI 状态及对应审计事件 |
| I-09 | 空闲 30 分钟自动暂停、Memory 模式和用户在平台发起恢复的行为在实际配置上得到验证 | Sandbox lifecycle 配置及观察记录 |
| I-10 | 申请人工作区跨停止/恢复后存在；删除后的数据保留规则另行决定，不擅自推断 | 受控非敏感测试文件验证及未删除资源确认 |
| I-11 | 按计划创建的真实测试资源可多于一份并保留；未经另行确认不删除 | Sandbox ID、用途、所有者与保留状态清单 |

### 8.4 平台与运行验收

- Docker Compose 可按文档在本机使用 loopback HTTP 启动；未来 LAN 模式须验证受信任的 HTTPS。
- GitHub OAuth callback、浏览器会话 Cookie、`state` 校验和 CSRF 防护在本机真实验证；未来 LAN 模式另行验证。
- API、worker 与 MySQL 按 Compose 健康检查报告依赖状态；worker 进程重启后能从 MySQL 资源操作状态恢复，不使用内存队列丢任务。
- MySQL named volume 在普通容器重建后保留数据；完成一次手动备份和恢复验证，并在恢复后核对未完成 Azure 操作。
- schema migration 可在受控流程中执行并提供失败诊断；不在容器启动时静默破坏已有数据。
- 应用、反向代理和 worker 日志中不存在 OAuth token、Copilot token、Azure 凭据或未经脱敏的授权请求体。
- `.env` 和真实秘密没有进入 Git 跟踪、镜像层或分发的示例配置。
- 不进行邮件、网页终端、Kubernetes 或平台自身 ACA 部署验收，因为它们不在第一阶段范围内。

### 8.5 风险登记

| 风险 | 影响 | 缓解/处理 |
|---|---|---|
| 网站 OAuth access token 与 Copilot CLI token 并非同一种凭据 | 用户可登录但无法初始化 Copilot host | 优先验证 Sandbox 内 CLI device flow；其他方案需另行确认，不转换或冒充网站登录 token |
| Copilot 授权账号未自动与申请人比对 | 用户可能将 host 注册到其他账号，使该账号获得连接该 Sandbox 的机会 | 激活页显著提示账号一致；PoC 明确显示身份未验证并限制测试范围；后续验证自动比对，发现不一致时停止激活 |
| 多个 Sandbox 使用同一用户的 CLI OAuth 应用授权 | 多次授权或 token 撤销可能影响已有 Sandbox | 验证 GitHub token 数量限制及失效影响，记录每个 Sandbox 的授权状态并支持重新授权 |
| EMU 企业授权、Copilot 权益或 token 策略限制 | EMU 用户无法完成授权或 host 注册 | 单独与 EMU 实测；展示受限状态，不转用共享管理员凭据 |
| custom environment 要求、CLI 参数或镜像模板发生变化 | 新环境无法注册或现有环境失效 | 固定并记录已验证版本；自动化和手动连接回归测试；管理员控制版本升级 |
| Azure Sandbox Data Plane REST 处于预览版本或 API 行为改变 | 创建、恢复和对账流程中断 | 配置并记录 API 版本；REST 调用严格验证状态码/响应；真实 sandbox 验收后再发布 |
| REST 创建响应超时但资源已经存在 | 重试造成重复的计费 Sandbox | 持久化 operation ID 和资源记录；暂停创建重试并先对账 |
| 内存快照/进程环境包含用户 token | 快照访问或泄露可能延长凭据暴露窗口 | 每用户隔离；最小权限；不跨用户克隆；token 加密、授权撤销与快照保留窗口评审 |
| 自签名 LAN 证书未受信任或主机名不匹配 | OAuth callback、Cookie 或浏览器访问失败 | 在测试设备安装信任并验证 Subject Alternative Name；不靠关闭 TLS 校验规避 |
| 健康探测恢复已停止 Sandbox | 意外费用或违背用户停止意图 | 只对运行中的 Sandbox 执行不会唤醒的验证；真实验证查询副作用 |
| 空闲策略与 Copilot heartbeat/外部连接冲突 | 被提前暂停或无法按预期暂停 | 在目标 Sandbox 验证空闲检测、30 分钟设置和 Memory 恢复行为 |
| 本机 `.env` 或 Azure 服务主体权限过宽 | PoC 主机或凭据泄露影响 ACA 资源 | 不入库、限制文件权限，限定 Sandbox Group 最小权限；公开部署改用适当身份/密钥服务 |
| 项目允许多个资源但没有数量/成本上限 | Sandbox 数量及账单不可预期 | PoC 阶段监控并提醒，限额与正式成本治理待业务决策；测试资源保留，清理需另行确认 |
| 审计没有保留期限/备份策略 | 审计数据可能过度保留或丢失 | PoC 使用本机 named volume 和手动备份；正式上线前明确保留期限及备份恢复目标 |

### 8.6 待决策项和测试前置条件

1. 是否要求 EMU 测试必须成功，才能判定 PoC 整体通过；当前只要求分别测试和报告证据。
2. 真实测试订阅/已有 Sandbox Group 的访问权限、服务主体身份及其 Sandbox Group 最小权限。具体配置通过不入库的部署配置提供。
3. Sandbox 发起的 device flow 能否由网站安全引导、实际授权范围是什么，以及如何安全获取账号和验证稳定 ID；平台独立 OAuth 或手动提交 token 均仅为后续备选。
4. 实际 Copilot CLI/host 版本、官方镜像、环境启动方式和可用的自动就绪检测接口。
5. ACA API 版本、网络访问要求、创建对账方法、Memory snapshot 的数据/凭据边界。
6. 用户资源数量/成本上限、审计/业务数据保存期限、数据备份恢复目标以及 Sandbox 删除后的工作内容策略。
7. LAN HTTPS 自签名证书的签发、分发及测试设备信任流程。
8. PoC 完成后的平台 Azure 托管服务选型、外部用户入口和 Enterprise 成员准入方式。

本章完成后，PoC 结论应逐项列为“通过”“未通过”“未验证”或“受外部策略阻塞”，并附可核验但不含秘密的证据；不得把计划、模拟结果或进程存活当作实际功能验证。
