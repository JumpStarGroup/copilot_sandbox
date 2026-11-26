# Copilot Environment：工作原理、VS Code 使用与方案选择

> 面向需要从另一台设备使用开发机上 Agent 的开发者与技术评估人员。
>
> 本文将 Copilot 客户端中的 Environment 与 VS Code 文档中的 **GitHub environments** 作为同一连接方案讨论；VS Code 的 Environment 选择器还包含 SSH、Dev Tunnels 等其他入口。这里的 Environment 不是 GitHub Actions 的部署 Environment。
>
> 修订日期：2026-11-25；版本：v1.0 文档调研稿。GitHub environments 仍处于 **Preview**，入口、可用客户端与能力可能变化，以实际版本、账号开通情况及组织策略为准。

## 1. Copilot Environment 的工作原理

### 1.1 把“交互界面”与“执行环境”分开

Copilot Environment 的核心是：**把已有机器上的 Agent 执行环境注册到 GitHub 账号，让受支持的客户端远程连接和使用它。**

| 组成 | 职责 |
| --- | --- |
| Host 机器 | 保存项目文件、开发工具和依赖，实际执行文件修改、构建、测试等操作。 |
| Agent Host | 运行 Agent harness 并管理会话的进程；会话属于 Host，而不是某个客户端窗口。 |
| Agent harness | 协调模型、上下文、工具和任务流程的运行实现，例如 Copilot harness。 |
| GitHub environments | 通过 GitHub 账号注册、发现已有 Host，使受支持的 Copilot 客户端可以访问。 |
| Client | 展示会话、发送请求、处理审批、查看结果，例如 VS Code Agents window 或 Copilot CLI。 |

“Copilot Environment Host”在本文中指**启用 GitHub Environment 共享的 Host**，不是一台由注册操作自动创建的云服务器。VS Code 的 Agent Host 是通用进程架构；GitHub 的自定义环境文档也介绍了由 Copilot CLI 启动的 Copilot host（`copilotd`）。

来源：[Agent Host architecture](https://code.visualstudio.com/docs/agents/concepts/agent-host)、[Creating a custom environment for agents](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)。

### 1.2 一次远程会话如何工作

1. **准备 Host**：已有开发机上准备项目、工具与依赖，并启动支持共享的 Agent Host。
2. **登录并注册**：在 Host 上使用 GitHub 身份启用 GitHub Environments，让这台机器成为该账号下可发现的环境。
3. **客户端发现并连接**：另一台设备以同一 GitHub 账号登录，选择环境并建立连接。能在列表中看到 Host，不等于已经连接成功。
4. **选择会话或项目**：继续 Host 上已有的受支持会话，或选择 Host 上的项目目录创建新会话。
5. **远程执行与反馈**：请求在 Host 上执行，客户端接收会话状态、输出与变更，并在需要时处理工具审批。

**连接不会把会话迁移到客户端，也不会自动复制项目、安装项目依赖或配置开发工具。** 文件修改和命令执行使用 Host 的环境；模型推理的位置则取决于所选模型服务，不能因为工具在 Host 上运行，就认为模型也在 Host 本地运行。

来源：[Run and manage remote agent sessions](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions)、[Agent Host architecture — Where sessions run](https://code.visualstudio.com/docs/agents/concepts/agent-host#_where-sessions-run)。

### 1.3 为什么可以跨界面继续会话

VS Code 的 Agent Host 使用独立进程管理会话，不再要求每个会话由一个编辑器窗口独占。多个受支持客户端可以观察和控制同一会话。

在 VS Code 的架构中：

- 本地通信使用进程间通信；远程通信使用 WebSocket 上的 AHP JSON-RPC。
- **Agent Host Protocol（AHP）** 是面向不同 Agent 实现的开放协议。Host 是会话状态的事实来源，客户端订阅状态快照及后续有序动作。
- 不同 Agent 运行实现通过适配器映射到公共会话模型；断线后客户端可以重新连接并获取状态。

这解释了“界面可以切换、执行仍在 Host”的架构基础，但不能由此推导出所有 Copilot 产品、所有 harness 或全部工具都完全互通。

来源：[Agent Host architecture — Process architecture](https://code.visualstudio.com/docs/agents/concepts/agent-host#_process-architecture)、[Agent Host Protocol](https://code.visualstudio.com/docs/agents/concepts/agent-host#_agent-host-protocol)。

### 1.4 生命周期与边界

- **Host 必须可用**：一般自管机器要保持在线、不休眠，并保持 Agent Host 或管理它的应用运行。注册 Environment 本身不会唤醒普通开发机。
- **关闭窗口不等于退出应用**：桌面 VS Code 管理的 Agent Host 可以在项目窗口关闭后继续执行，但仍需保持 VS Code 应用运行。
- **断开连接不等于停止任务**：客户端断开或关闭共享，不会自动取消 Host 上正在运行的任务；需要停止任务时，应在会话中单独操作。
- **客户端贡献的工具有依赖**：某些扩展、浏览器等工具由客户端提供，使用它们时相应客户端或窗口仍需保持连接。
- **不是所有历史会话都可共享**：Local harness 和旧 extension-host 架构会话不通过这种方式共享。
- **不是默认安全沙箱**：连接机制不自动提供系统级隔离。Agent 的实际访问范围取决于 Host 进程身份、工具权限、沙箱配置和组织策略。

来源：[Session lifetime and client dependencies](https://code.visualstudio.com/docs/agents/concepts/agent-host#_session-lifetime-and-client-dependencies)、[Remote agent sessions](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions)、[Secure development with AI in VS Code](https://code.visualstudio.com/docs/agents/run/security)。

## 2. 在 VS Code 中开启 Host，并从客户端 VS Code 连接使用

以下分为两台机器：**Host 是实际执行任务的开发机；Client 是用户当前操作的设备。** 本节介绍 GitHub Environments 路径，不是 Remote - SSH 登录路径。

### 2.1 前提条件

- Host 与 Client 使用具备所需 Copilot 权限、支持该功能的 VS Code；GitHub Environments 已对账号开放，组织策略允许使用。
- 两端使用**同一 GitHub 账号**。不是仅加入同一组织就可以互相访问。
- Host 上已准备好项目目录、开发工具、依赖与必要的服务权限。
- Host 上使用 Agent Host-backed 会话，建议以 Copilot harness 为起点；不要把旧 Local harness 会话当作可共享会话。
- Host 保持在线和运行。先确认启用共享的机器与账号正确，尤其是共享开发机。

来源：[GitHub environments](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_github-environments)、[Choose an agent harness](https://code.visualstudio.com/docs/agents/run/agent-harnesses)。

### 2.2 在 Host 的 VS Code 中开启共享

1. 在 Host 上打开 VS Code，登录用于注册环境的 GitHub 账号。
2. 打开 **Agents window**：
   - 点击 VS Code 标题栏的 **Open in Agents**；或
   - 打开命令面板，执行 **Chat: Open Agents window**。
   - 命令面板快捷键：Windows / Linux 为 `Ctrl+Shift+P`，macOS 为 `Cmd+Shift+P`。
3. 在 Agents window 标题栏中点击天线图标 **Remote Connections**。
4. 选择 **GitHub Environments**，完成界面要求的登录、确认与共享提示。此操作将当前 Host 注册为 GitHub Environment。
5. 确认共享已启用，记录界面显示的环境名称，供客户端选择；保持 Host 机器和管理 Agent Host 的应用运行。

也可以在普通编辑器窗口中、使用 **Agent Host-backed 会话**的 Chat view 输入区域找到 **Remote Connections**，选择 GitHub Environments 开启共享。这个按钮用于**共享执行 Agent 的机器**，不是把当前编辑器连接到另一台机器。

需要关闭共享时，在 Host 的同一 **Remote Connections** 菜单选择 **Off**。如需取消正在执行的任务，还要在会话中单独停止任务。

来源：[Open the Agents window](https://code.visualstudio.com/docs/agents/run/agents-window#_open-the-agents-window)、[Make a host available for remote access](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_make-a-host-available-for-remote-access)。

### 2.3 从 Client 的 VS Code 发现并连接 Host

1. 在 Client 上打开 VS Code，登录与 Host 注册时**相同的 GitHub 账号**。
2. 打开 **Agents window**。需要显示输入区域时，选择 **New Session**。
3. 在命令面板执行 **Agents: Manage Remote Environments**。
4. 确认 Host 出现在远程环境列表中，按名称选择正确机器并连接。首次发现不会自动完成首次连接，应明确执行连接动作。
5. 在新会话输入区域的 **Environment** 选择器中选择该远程环境，确认当前使用的是 Host，而不是 **This Computer**。

远程环境管理界面也可以从 Environment 选择器的 **Manage** 打开。当前官方文档列出的相关设置如下，默认均开启：

- `chat.remoteAgentHostsEnabled`
- `sessions.chat.experimental.environmentPicker`
- `sessions.chat.experimental.environmentPickerManageRemotes`

这些设置开启不代表账号已经获得 GitHub Environments 功能，也不能覆盖企业策略限制。菜单缺失时，应先核对版本、账号可用性与管理员策略，不套用其他版本的猜测入口。

来源：[GitHub environments](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_github-environments)、[Manage remote environments](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_manage-remote-environments-experimental)。

### 2.4 继续已有会话或创建新会话

**继续已有任务**

1. 连接拥有该任务的 Host。
2. 在 Agents window 的会话列表中找到并打开 Host 上已有的受支持会话。
3. 查看已有上下文，再发送后续要求或处理审批。

连接 Host 本身不会自动打开某个对话。要继续同一任务，应选择已有会话，而不是把原任务再次作为新提示提交。

**创建新任务**

1. 选择 **New Session**。
2. 在 **Environment** 中选择已连接的 Host。
3. 按提示选择 **Host 上的项目目录**，不是 Client 的本地目录。
4. 检查当前 harness、Agent、权限级别、Host 和项目目录。
5. 输入任务目标、约束与验证要求，提交后处理必要的工具审批。
6. 查看 Host 上的实际修改和测试结果，再决定是否集成；连接成功不代表变更已经验证。

**建议先做只读连接检查**

> 请只报告执行环境的操作系统和当前工作目录，不修改文件、不安装依赖、不启动服务。

确认返回结果属于目标 Host 和项目目录后，再提交修改任务。这比仅看到环境名称或收到一句回复更能确认执行位置。

来源：[Continue an existing remote session](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_continue-an-existing-remote-session)、[Start a remote session](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_start-a-remote-session)。

### 2.5 常见问题与使用边界

| 现象或需求 | 应检查的事项 |
| --- | --- |
| 看不到 Host | 核对两端 GitHub 账号、Host 共享状态、功能可用性和组织策略；在支持的界面使用重新发现操作。 |
| 显示 Disconnected | 核对机器是否在线、休眠，以及 Agent Host / 管理应用是否仍运行；选择 Host 并重新连接。 |
| 看不到原任务 | 检查当前 Host、会话过滤条件及会话 harness 是否受支持。 |
| 能看历史但不能继续执行 | 会话历史可见不等于 Host 在线或已经开启远程控制；核对实际连接与执行状态。 |
| 断线后继续任务 | 重新连接，再打开原会话；不要直接新建替代任务。 |
| 希望在完整编辑器中编辑、终端操作和调试远程项目 | 另行使用 Remote Development 打开远程工作区。Agents window 连接会话不等于自动打开完整远程编辑器工作区。 |

来源：[Host management](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_host-management)、[Use remote sessions in the Chat view](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_use-remote-sessions-in-the-chat-view)、[Steering a GitHub Copilot CLI session from another device](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/steer-remotely)。

## 3. Copilot CLI：Host 开启与客户端连接（操作步骤留空）

> 按本次要求，3.1 与 3.2 仅保留标题和待补位置，不填写命令或操作步骤。后续补充时，应按目标 CLI 版本核对参数、登录方式与支持的平台，并记录实机验证结果。

### 3.1 在 GitHub Copilot CLI 中开启 Copilot Environment Host

【留空，待补充】

### 3.2 在 GitHub Copilot CLI 中连接 Copilot Environment 并使用

【留空，待补充】

### 3.3 VS Code 与 Copilot CLI 可以互为客户端与 Host

**在功能已开放、版本兼容且会话受支持的前提下，VS Code 与 Copilot CLI 可以作为客户端连接对方共享的 Copilot Environment：**

- **VS Code Client → Copilot CLI Host**：CLI 在机器上启动并注册环境后，VS Code 通过 GitHub Environments 发现并连接，在该 Host 上创建或继续受支持的任务。
- **Copilot CLI Client → VS Code Host**：VS Code 开启 GitHub Environments 共享后，受支持的 CLI 客户端通过环境连接入口访问该 Host 的受支持会话。

两种方向都遵循**使用同一 GitHub 账号、执行留在 Host、客户端提供交互**的原则。这不是把两台机器的文件互相同步，也不是任意 harness、历史会话和全部操作都能被另一客户端接管。

还需区分三件事：**环境注册与连接、会话历史同步、特定会话远程控制**不是同一个状态；历史已同步并不代表会话可被远程操控。本节不把 CLI 的本地 IDE 集成入口当作远程 Environment 连接步骤。

来源：[Agent Host architecture — Where sessions run](https://code.visualstudio.com/docs/agents/concepts/agent-host#_where-sessions-run)、[Creating a custom environment for agents](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)、[GitHub environments](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_github-environments)、[Steering a GitHub Copilot CLI session from another device](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/steer-remotely)。

## 4. 方案特点与其他远程 Agent 方案

### 4.1 方案特点

**跨客户端、跨平台**

用户可以在受支持的 VS Code、Copilot CLI、浏览器或其他 Copilot 界面中连接同一 Host。交互设备与执行环境解耦，例如从 Windows 客户端使用 Linux 开发机上的工具和项目。这里的跨平台是客户端与 Host 不必使用相同操作系统，**不是承诺每一种 Host 实现在所有平台都可用**；GitHub 当前的 CLI 自定义环境指南具体覆盖 Linux 与 Codespaces。

**跨 Agent 的架构基础，但有兼容性边界**

Agent Host / AHP 面向多种 Agent 实现，VS Code 文档展示了 Copilot、Claude、Codex 的适配架构。因此，该架构不只围绕某一个模型或单一 Agent 实现设计。

但 GitHub Environment 的注册**不保证所有客户端支持相同 harness、会话、工具和操作**。跨客户端继续会话不等于更换该会话的 harness，也不意味着 Copilot CLI 可以接管任意 Claude / Codex 会话。不同 harness 的认证、授权与组织策略仍需分别核对。

**连接身份统一走 GitHub，不要求客户端提供底层 Host 系统账号**

对本文的 GitHub Environments 路径，环境注册和客户端发现 / 访问使用 GitHub 身份，客户端不需要为连接 Environment 另外输入 Host 的 SSH 用户名、密码或私钥。

这里的“不需要 Host 机器账号”是指**客户端的 Environment 连接认证**：Host 进程仍以操作系统账号运行，部署和维护仍需要适当的机器管理权限；仓库、数据库、云服务、其他模型供应商也可能需要各自的授权。它不是“所有权限都由 GitHub 代管”，也不是“加入同一 GitHub 组织即可共享他人环境”。

**开发环境留在 Host**

项目、依赖、工具和算力集中在 Host，客户端无需为同一远程任务重复搭建完整环境。相应地，Host 的更新、可用性、系统权限、资源费用与隔离由环境提供者负责；注册 Environment 不会自动提供这些保障。

来源：[Agent Host architecture](https://code.visualstudio.com/docs/agents/concepts/agent-host)、[GitHub environments](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_github-environments)、[Creating a custom environment for agents](https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment)、[Choose an agent harness](https://code.visualstudio.com/docs/agents/run/agent-harnesses)。

### 4.2 使用前需要了解的安全边界

- 开启 GitHub Environments 共享会让受支持的客户端访问 Host 的**会话、工具与工作区资源**，不只是当前对话。应只从可信设备和客户端连接，并保护注册账号。
- 会话动作会镜像到 GitHub，用于目录与历史存储；**对话内容不是端到端加密**。代码执行留在 Host，不代表对话和上下文不离开 Host。
- 使用适当的工具审批、最小权限凭据及适用的沙箱措施；不要为了远程使用默认开启全量自动批准。
- 关闭共享、断开客户端和停止任务是三个不同动作，都不会撤销已经发生的修改或外部操作。

来源：[Remote connections and GitHub environments — Security](https://code.visualstudio.com/docs/agents/run/security#_remote-connections-and-github-environments)。

### 4.3 如果核心需求只是“VS Code 中的远程 Agent”，可以考虑更多方案

GitHub Environments 适合需要 GitHub 身份发现和跨 Copilot 客户端连续使用的场景；如果主要在 VS Code 中使用远程 Agent，不必只选这一种连接方式。

以下是官方连接方案图：

![官方远程 Agent 连接方案：桌面 Agents window 可经 GitHub environments、SSH 或 dev tunnel 连接 Host；浏览器可经 GitHub environments 或 dev tunnel；其他 Copilot 客户端经 GitHub environments；另有 Cloud sessions 连接托管计算。](https://code.visualstudio.com/assets/docs/agents/remote-agent-sessions/remote-session-connections.svg)

来源：[Remote agent connection options（官方 SVG）](https://code.visualstudio.com/assets/docs/agents/remote-agent-sessions/remote-session-connections.svg)。

| 方案 | 适合的需求 | 身份与运行条件 | 主要边界 |
| --- | --- | --- | --- |
| **GitHub Environments** | 从另一设备继续任务，或跨受支持 Copilot 客户端使用自己的 Host。 | 注册已有 Host；客户端使用同一 GitHub 账号；Host 保持可用。 | Preview；不创建计算资源，不保证所有客户端能力相同。 |
| **SSH** | 桌面 VS Code Agents window 使用已有 SSH 开发服务器。 | 有服务器 SSH 访问权限；按提示完成 SSH 认证。 | 需要底层 SSH 访问身份；浏览器 Agents window 不直接连接 SSH。 |
| **Dev Tunnels** | 桌面 VS Code 或浏览器访问自管开发机。 | Host 上运行已认证的 dev tunnel；按隧道要求使用 GitHub 或 Microsoft 账号认证。 | Host 和隧道需要保持运行；不能开放匿名 Agent Host 访问。 |
| **Cloud sessions** | 不希望自己的开发机持续在线，使用托管计算运行任务。 | 账号获得服务访问权限，相关功能与组织策略允许；云端有独立工作区。 | 是独立的执行目标，不是注册自管 Host；不会自动搬走已有本机会话或未提交文件。 |

**需要完整远程编辑与调试时**，另行考虑 VS Code **Remote Development**，例如 Remote - SSH；在远程工作区中使用 Chat view，与在 Agents window 中连接已有远程会话是不同工作流。

已有 SSH、WSL 或 dev tunnel 连接也可以在支持的版本中将对应远程 Host **Share as GitHub Environment**，之后通过 GitHub 身份从其他设备继续会话。该共享不会把服务器搬到托管云端，也不免除首次配置与管理机器所需的权限。

简要选择建议：

- **强调跨 VS Code / CLI 等客户端、统一 GitHub 连接身份**：优先评估 GitHub Environments。
- **已有 SSH 开发服务器，主要使用桌面 VS Code**：优先评估 SSH。
- **需要从浏览器访问自管机器**：评估 GitHub Environments 或已认证的 Dev Tunnels。
- **不想维护持续在线的 Host**：评估 Cloud sessions 的可用性、费用与生命周期。
- **需要编辑器、终端和调试器一起远程工作**：评估 Remote Development，而不只连接 Agent 会话。

来源：[Choose how to connect](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_choose-how-to-connect)、[Share a remote as a GitHub environment](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_share-a-remote-as-a-github-environment)、[Use remote sessions in the Chat view](https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_use-remote-sessions-in-the-chat-view)。

### 4.4 文档依据与交付状态

- **任务标识**：`copilot-environment-guide`。
- **本机产物**：本文；工作目录为 `C:\source\copilot_sandbox`，沿用分支 `chore/agent-workflow-governance`。
- **授权范围**：整理公开官方资料并编写本机文档；未执行登录、开启共享、安装、部署、提交或推送。
- **关联 Issue**：未关联，Issue 跟踪未完成；本轮未获得 Issue 查重登记或同步授权，不声明远程交付已完成。
- **依据**：截至修订日期读取的 VS Code 与 GitHub 官方文档，以及用户指定的官方连接方案图；链接随正文列出。
- **验证范围**：公开资料核对、文档结构、CLI 留空与链接检查；未进行 Host / Client 实机互通测试，应用后端和 Web 测试不适用。
- **待补内容**：第 3.1、3.2 节 CLI 实际步骤；目标版本和平台的操作证据。本文不把其他项目 PoC 记录作为本次方案已验证的证据。
- **后续动作**：按用户反馈修订本文；补充 CLI 步骤、真实连接验证或 Issue 跟踪时，分别核对对应授权。不自动切换角色或进入产品开发。
