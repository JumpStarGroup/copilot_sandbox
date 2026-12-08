# 已激活 Sandbox 更新 PAT 与可用性验证

## 1. 元信息与当前状态

- 任务标识：sandbox-pat-renewal。
- 关联 Issue：[#4](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4)，已创建并通过 MCP 读取核验。
- 本机目录：`C:\source\copilot_sandbox`；当前任务分支：`feat/sandbox-pat-renewal`，已按用户授权从 `main` 创建并切换。原有未提交需求文件随工作树保留；未在 `main` 提交或继续修改。
- 版本：v0.7；修订日期：2026-12-04（UTC+08:00）。
- 角色及阶段：需求已确认；17:45:57 用户批准精简设计 v0.3 并授权本地实施，开发结果见[开发记录](../development/dev-sandbox-pat-renewal.md)。不是独立 Test、业务接受或真实云端验证。
- 输入：本会话用户描述、README、四角色工作流、现有 PAT 激活服务和前端、Azure 客户端。
- 适用标准：AC-01 至 AC-08；关联新建策略补充为第 12 节 AC-09。18:02 用户要求模型检查改用直接 CLI，现有协议式探针尚待替换，不将此前开发通过视为满足该新要求。

## 2. 背景、价值与确认来源

当前申请人通过 PAT 激活 Sandbox。PAT 到期后，缺少在平台更新已有 Sandbox 凭据的入口，影响原环境继续使用。目标是让所有者在过期前主动更换、过期后恢复使用，不重新申请或重建环境。

人类决定：

| 时间 | 来源与决定 |
| --- | --- |
| 2026-12-04 16:56 | 用户确认针对已激活的 Sandbox 提供更新按钮、弹出与首次 PAT 提交类似的界面，输入新 PAT，更新原 Sandbox 并继续使用；覆盖到期前及到期后。 |
| 2026-12-04 16:59 | 用户授权当前仓库查重并创建跟踪 Issue；再次限定为已激活资源，并提出更新后通过 Copilot 执行简单操作验证真正可用的目标。 |
| 2026-12-04 17:03 | 对上一轮“一次最小真实模型验证、可能消耗额度；必要恢复/重启先提示并由用户确认”的问题回复“可以哦”，并明确授权新建分支、在新分支验证，不在当前分支继续操作。已创建 `feat/sandbox-pat-renewal`。不将产品交互原则的同意扩大为当前共享环境的模型调用或重启授权。 |
| 2026-12-04 17:09 | 用户明确允许更新时按需停止/重启，更新后再启动，不要求实例一直运行或无缝切换。消除“必须不中断”的约束；不再重复询问能否中断。实际试验尚未指定具体 Sandbox/Group，不能据此选择任意现有资源操作。 |
| 2026-12-04 17:14 | 用户明确保持现有挂起方式，不改成 Disk；要求继续实现和验证，入口位于个人“我的 Sandbox”，仅本人更新自己曾激活的资源，不提供管理员代更新入口。记录实施请求，但尚无本任务当前技术设计的自然人批准，按项目门禁先完成设计。 |
| 2026-12-04 17:24、17:26 | 用户明确采用 Copilot `/model` 成功获取 GitHub 模型列表作为更新后的可用性判据，不要求重新检查 PAT 内部加载过程或额外发送聊天生成请求；其业务预期为旧 PAT 失效时模型列表请求报错，更新后能取到即视为续接成功。这是已确认验收口径，不冒充本轮已独立实测该预期。 |
| 2026-12-04 17:40 | 用户明确更新动作只需调用 ADC Credential API 更新 PAT。沿用原命名凭据做 PUT，不把环境变量检查、独立证明内部加载过程或预先重启作为更新的前置步骤；保留此前确认的模型列表验收。该技术决定不等于 ADC 实际轮换已验证，也不扩大为全部接口/迁移设计批准。 |
| 2026-12-04 17:45:57 | 用户明确接受当前方案、授权现在实现，完成后回来输入新 PAT 验证。批准精简设计 v0.3 进入本地开发；不是实际部署、共享服务重启、真实目标操作或业务验收通过。 |

口述中的 PTK、PPK、PADK 按前文确认统一记为 PAT；“3个box”不硬编码成数量或批量更新需求。本期按单个已有 Sandbox 操作，若实际要求同时更新多个资源，另行明确范围。

当前验证口径以 17:26 决定为准：更新后在目标 Sandbox 新进程中取得 GitHub 的 Copilot 模型列表即为本功能检查通过，不再强制聊天生成请求。17:03 的生成请求及其额度提示讨论为历史方案。用户于 17:09 允许必要中断，17:14 确认 Memory 不变；具体技术路径、真实试验对象与安全输入仍需明确。

## 3. 包含与不包含

### 包含

- 对已有、曾完成 PAT 激活且未删除的 Sandbox，由所有者发起更新 PAT；不能因为旧 PAT 过期而丢失更新入口。
- 在资源页面增加“更新 PAT”按钮，弹出新 PAT 输入界面；交互风格和 GitHub 创建 PAT 指引复用首次激活约定。
- 仅替换目标已有资源使用的凭据；保持原 Sandbox 身份与文件，不重新审批、申请、创建或删除 Sandbox。
- 展示提交、应用凭据、可用性验证及最终结果，区分每一阶段的真实证据。
- 在原目标 Sandbox 上通过 Copilot `/model` 获取 GitHub 模型列表作为本功能的更新可用性检查；不额外发起聊天生成请求，不以 Azure 凭据就绪或 host 存活代替列表获取结果。
- 支持明确失败、验证失败和结果未知的可解释反馈，保护凭据及其他用户资源。
- 允许在更新流程中按需停止/重启目标 Sandbox，应用后再启动并验证；不要求无中断，仍保留原实例与文件。
- 保持现有 Memory 挂起方式，不为更新临时或永久切到 Disk。仅个人“我的 Sandbox”提供更新入口；管理员仅能以普通所有者身份更新自己的资源。
- 更新动作仅调用 ADC Credential API，对原 `pat_credential_name` 提交新 PAT；不修改凭据引用、不读取 PAT 环境变量，也不预先停止或重启实例。需要运行状态才能执行列表检查时，按既有 Memory 方式恢复目标实例；这不是执行 ADC 更新的前置条件。

### 不包含

- 直接延长 GitHub 端旧 PAT 有效期、自动生成新 PAT或代用户修改 GitHub 设置。
- 新激活流程替代、Device Flow 开放、管理员代填他人 PAT或批量更新。
- 定时到期检测、到期提醒、定期后台模型探测。
- 更改 Sandbox 规格、Labels、生命周期策略、共享服务或部署环境。
- 自动删除旧凭据、重建环境、自动回滚到可能已失效的旧 PAT；凭据残留与恢复策略须由设计明确，执行仍需适用授权。
- 未指定目标的真实 Azure 操作、Copilot 调用和重启；平台共享服务重启、提交、推送、PR或部署。17:09 已原则同意目标 Sandbox 的必要中断，17:45:57 已批准当前设计并授权本地实施；真实试验仍须具体对象及网页安全输入。

## 4. 业务规则与失败边界

1. 更新的发起人为资源所有者；管理员现有查看权限不自动扩大为代更新权限。服务端必须验证归属，不能仅隐藏按钮。
2. 依据已存在的 Sandbox 与历史激活事实判断资格，不要求旧 PAT 当前有效。未激活、未创建、已删除的资源不能走更新已有资源路径。
3. 暂停或停止状态不等于失去历史激活资格。更新流程允许必要停止/重启/再启动，界面事先告知影响；不再以保持运行或无缝切换作为前置。更新目标之外的资源和平台服务不得受影响。
4. 输入新 PAT 的格式、细粒度 PAT 和 Copilot Requests 指引沿用既有项目约定。表单不读取、不回显旧 PAT；不将秘密写进 URL、日志、审计正文、数据库、浏览器持久存储或远程命令参数。
5. 不向用户要求 PAT 明文进入聊天或 Issue。凭据传输、权限与现有隔离 PoC 门禁保持，不能因新增更新功能宣称生产就绪。
6. 同一资源更新与停止、删除等冲突操作须串行或明确拒绝；重复点击、超时和返回页面不能隐式重复更新。结果不确定时明确待核查，不能假报成功或盲目重试。
7. “凭据已应用”和“Copilot 验证通过”是不同事实。凭据成功但调用失败，必须分别显示，不能错误宣称凭据未改变，或将整体标为可继续使用。
8. 更新后在目标 Sandbox 新建 Copilot 进程，按当前用户确认的判据获取 GitHub 模型列表；取得可识别的非空列表且该次获取无鉴权/服务错误时，本功能检查通过。不复用旧进程画面、预置模型名称或错误回退列表。无需额外请求生成回复，也不单独要求用户证明 PAT 内部如何加载。
9. 列表检查通过的含义为本次“更新后模型列表检查通过”，不扩大为客户端已连接、原会话已恢复或某个具体模型已完成生成；这些状态仍按既有事实显示。
10. 应用凭据失败、请求结果未知、Copilot 鉴权失败、网络/服务/额度错误和验证超时需要区分能确定的原因；不把所有失败笼统解释成 PAT 过期，不输出含秘密的原始响应。
11. 沿用已有中英文国际化和操作等待反馈；关闭弹窗不自动等价于取消已受理更新，重新进入能查看实际进度。
12. ADC 更新优先保持原命名引用，仅将新 PAT 发送凭据 API。不为更新添加环境变量读取、普通文件写入或自动 guest reboot；默认不重启 host。此前的必要重启许可仍有效，但不是常规必经步骤，更不能据此无依据增加重启操作。

## 5. 验收标准

| 标识 | 可验证结果 | 确认状态 |
| --- | --- | --- |
| AC-01 | 所有者在“我的 Sandbox”可针对单个已有且曾完成 PAT 激活的未删除 Sandbox 找到“更新 PAT”入口；旧 PAT 到期前和到期后均有更新路径。未激活、无实例和已删除资源不得误走更新路径，第三方直接请求被拒绝；管理员页面不提供代更新入口，管理员直接请求他人资源同样被拒绝。 | 17:14 明确个人入口与所有者边界；状态细分由设计明确。 |
| AC-02 | 点击按钮弹出新 PAT 输入界面及创建指引；不回显旧 PAT，空值/不支持格式有明确反馈，不记录或持久化 PAT 明文。 | 输入体验已确认；安全约束沿用项目。 |
| AC-03 | 对原 `pat_credential_name` 调用 ADC Credential API 更新 PAT；平台资源及 Azure Sandbox 身份不变，不重新申请、审批、创建或删除，不修改 credentialRefs，原文件保留，不改变其他资源凭据。 | 17:40 明确采用原名凭据 API 更新路径；真实效果待验证。 |
| AC-04 | 更新过程中持续显示真实进度和错误；重复提交与冲突操作受服务端约束，未知结果不得显示成功或自动重发。关闭后重新进入可查看已受理操作状态。 | 项目既有保护与反馈约束。 |
| AC-05 | 在更新后的原目标 Sandbox 新建 Copilot 进程执行 `/model` 或经目标版本验证等价的模型列表获取，成功取得来自 GitHub 的可识别非空列表且本次获取无错误，即视为本功能更新检查通过；不再强制发送聊天请求。不能以凭据 Ready、host 存活、CLI 版本、预置或旧进程列表代替。 | 17:24、17:26 明确确认模型列表判据；非交互驱动方式由设计验证。 |
| AC-06 | 分别表达凭据应用结果与“Copilot 模型列表检查通过/失败/未知”；列表请求报错、超时、空结果或无法确认成功时不得显示检查通过。未验证客户端连接或生成能力时不宣称这些已验证。 | 17:26 判据对应的状态表达，取代旧生成请求判据。 |
| AC-07 | 无效/已过期/被撤销的新 PAT、请求失败及结果未知均不得误报成功；能够确定的鉴权错误与网络/服务/额度问题区别反馈，无敏感信息泄漏，不丢失已有 Sandbox 或擅自回滚。 | 需求错误边界，待当前版本确认。 |
| AC-08 | 更新界面告知可能中断会话；用户提交该次更新后，流程可按需停止/重启所选 Sandbox，更新后再启动并验证，不要求一直运行。保持现有 Memory 挂起方式，不临时或永久改为 Disk，不改变 lifecycle 策略；不得操作目标之外资源或重建替代原实例；首次激活与更新流程之外的生命周期行为不变。 | 17:09 接受必要中断，17:14 明确不改 Disk；真实试验仍须明确具体目标。 |

验证应覆盖旧 PAT 过期前更换及到期后恢复两条核心路径；无效新凭据、列表获取失败、重复提交、资源归属和未知结果为关键反例。模拟测试与真实 Azure/Copilot 结果分别留证，不能互相代替。

## 6. 可用性验证建议与待定事项

### 已确认原则及待设计细节

- 已确认：更新后执行一次 Copilot 模型列表检查，不发送聊天提示、不自动循环探测；不以减少探测为由改变凭据与结果保护。
- 通过目标版本支持的 Copilot `/model` 或经验证等价方式获取列表，不访问仓库、不读用户文件、不执行生成命令；不得猜测未文档化接口。
- 界面分开显示“凭据已应用”“正在获取 Copilot 模型列表”“模型列表检查通过/失败/结果未知”；展示脱敏结果而非原始运行日志。
- 已确认：允许为更新停止/重启并在更新后再启动，界面告知影响；不要求无中断或原会话自动续接，不重复询问是否接受必要中断。

### 未决事项分类

| 类型 | 事项 | 是否阻塞 |
| --- | --- | --- |
| 业务决定（已解决） | 更新后成功取得 Copilot 的 GitHub 模型列表即通过本功能检查，不额外生成回复。 | 17:24、17:26 已明确，取代 17:03 的生成请求方案，无需重复询问。 |
| 业务决定（已解决） | 允许更新流程停止/重启/再启动，界面说明影响，保持 Memory；仅个人页所有者操作。 | 17:09、17:14 已明确；不再询问是否切 Disk、能否中断或是否增加管理员代更新。 |
| 技术决定（已明确） | ADC Credential API 原名 PUT 更新 PAT，不改绑定、不预先重启或读取环境变量。 | 17:40 已明确更新路径；不再将内部重载调查作为所有本地实现的前置阻塞，真实效果由列表检查留证。 |
| 基线调查/设计跟进 | 目标 CLI `/model` 的自动化驱动与明确成功/失败识别、获取是否来自 GitHub、超时及不复用旧登录结果。 | 技术实现项，不要求用户重新决定验收口径或证明内部加载过程。 |
| 设计跟进 | 更新资格和状态机、并发互斥、未知结果对账、失败后可继续操作边界、凭据生命周期与清理权限。 | 设计必须覆盖。 |
| 远程跟踪 | 查重后创建、读取核验、回写及阶段评论。 | 已完成首次登记和评论；本轮调查追加评论，见第 8 节。 |

## 7. 本机调查与复杂度

- README 的 PAT 路径目前为隔离 PoC；凭据 Ready 不验证 PAT 对应账号、Copilot 权限或唯一注入来源。恢复可靠性和组级隔离仍有未验证项。
- `backend/service.py` 的 `reserve_pat_activation` 拒绝已有 Azure Sandbox ID，因此不能把首次提交接口直接当作已有资源更新能力。
- `backend/azure_sandboxes.py` 当前提供 PAT 凭据创建、状态读取及创建 Sandbox 时的凭据引用；这些代码不证明已运行 Sandbox 更新凭据后会生效。
- `frontend/src/main.jsx` 已有 PAT 表单状态、激活状态读取及冲突/未知结果反馈，可研究复用交互，但本轮未修改产品实现。
- 本需求涉及凭据安全、已有云资源、API/worker/前端状态及 Copilot 模型列表检查，属于复杂跨层任务，需要 SDLCRole_Architect 设计和独立自然人批准，不能直接交 Dev。

## 8. 查重与同步记录

授权来源：2026-12-04 16:59，本会话用户同意在当前仓库创建 Issue。授权解释为首次查重、核对、复用或无匹配时登记一个 Issue及阶段评论；不覆盖正文修改、标签、状态、提交、推送、PR或部署。

通过 GitHub MCP 先核对当前身份，再在 `DevOps-zhuang/copilot_sandbox` 执行无 open/closed 状态限定的两组搜索：

| 查询 | 范围及结果 |
| --- | --- |
| `repo:DevOps-zhuang/copilot_sandbox 已激活 Sandbox PAT 过期 更新 凭据 轮换 重新授权 Copilot 可用性验证` | 第 1 页、每页 10；total_count=1、incomplete_results=false，仅 #2。 |
| `repo:DevOps-zhuang/copilot_sandbox PAT token renewal rotation expired credential update reauthorization 已有环境 凭据更新` | 第 1 页、每页 10；total_count=0、incomplete_results=false。 |

读取 #2 正文及全部 8 条返回评论；其范围是 environment/Sandbox 关联、Labels 及部署默认配置，明确不修改已有资源，不覆盖本轮凭据更新需求。仅作为相关背景，不复用或修改。在已完成的上述查询范围内未发现同一需求，拟登记一个独立 Issue；不宣称搜索能证明仓库中绝对不存在任何相关事项。

仓库 Issue 类型已读取；本轮不改标签、负责人、里程碑或其他 Issue。

创建与核验：通过 MCP `issue_write(method: create)` 创建 #4，类型 Feature；随后 `issue_read(method: get)` 核对仓库、编号、URL、正文与 open 状态一致，已回写本机。未修改其他 Issue 或本 Issue 正文、标签、负责人和状态。

阶段评论：写入前已读取 #4 评论，返回为空；MCP 已成功同步 [PM 阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7406755905)，返回 ID `7406755905`。同步内容含 v0.1 路径、核心范围、AC、待确认建议、复杂度与下一动作。

v0.2 调查同步：已重新读取 #4 正文及现有 1 条评论，未见其他范围变更。本轮只追加评论，保留正文中 v0.1 的历史上下文；不将其旧分支或待确认描述当作当前状态。MCP 已成功同步[新分支调查评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7406907385)，返回 ID `7406907385`，含分支、17:03 决定、复现/测试结果、公开依据、风险及下一阶段。

v0.3 调查同步：已读取 #4 正文及现有 2 条评论，记录 17:09 新决定和下述补充验证；本机保存后已通过 MCP 同步[允许中断与补充验证评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7406969773)，返回 ID `7406969773`。未覆盖旧正文或批准记录。

v0.4：记录 17:14 的 Memory 不变、个人入口及实施请求；技术设计见 `docs/design/design-sandbox-pat-renewal.md` v0.1。已读取 #4 正文与全部 3 条评论，没有已批准的同任务设计；本机保存后通过 MCP 同步[范围收敛与设计阻塞评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407174341)，返回 ID `7407174341`。未改正文、标签或状态。

v0.5：根据 17:24、17:26 决定仅修订 AC-05/06 及相关验证规则，设计同步至 v0.2；不再强制生成请求。第 10/11 节保留各轮当时的调查和旧验收讨论，仅为历史，不覆盖当前第 4/5/6 节口径。同步前已读全部 4 条当时评论，MCP 已成功追加[模型列表验收判据评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407383745)，返回 ID `7407383745`。

v0.6：按 17:40 决定收敛为 ADC Credential API 原名更新，不增加环境变量检查或默认重启；设计同步至 v0.3。旧章节中的“独立内部加载证据必须先解决”不再是当前本地实现门槛，真实成功仍须模型列表检查；同步前已读全部 5 条当时评论，MCP 已成功追加[ADC 原名更新决定评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407750056)，返回 ID `7407750056`。

## 9. 交接状态

- 已完成：核心需求及验证交互原则确认、MCP 查重和登记、任务分支创建、本机需求维护、本地既有接口限制复现与公开契约调查。
- 未完成：Memory 条件下真实更新后的模型列表获取、客户端恢复验证；正式设计与独立自然人批准；本轮未实现功能或部署。
- 当前动作：17:45:57 已批准设计 v0.3 并完成本地实现和开发验证，见[开发记录 v0.2](../development/dev-sandbox-pat-renewal.md)。待独立 Test、适用环境的迁移/启用授权，以及用户回来在指定目标网页输入新 PAT 后的真实验证；不重复索要已取得的开发批准，不自动编排角色。

## 10. 新分支本地验证与技术可行性边界

### 10.1 本轮实际范围与版本

- 用户授权新建分支后，执行 `git switch -c feat/sandbox-pat-renewal` 成功，确认分支已切换。
- 代码基线：`fcec947`；验证时产品代码无修改，只有本任务未提交文档及生成证据。不代表更新功能已实现。
- 本机 `copilot --no-auto-update --version` 返回 `GitHub Copilot CLI 1.0.120.`，帮助与版本读取均退出 0。该版本不是 Azure Sandbox 内版本。
- 未读取本机 `.env` 内容，未访问真实 Azure/GitHub 业务凭据，未调用模型，未启动服务或操作其他用户资源。

### 10.2 公开资料与契约核验

以下为 2026-12-04 只读取得的公开资料，不是目标环境实测：

1. [Azure provider credentials 指南](https://sandboxes.azure.com/docs/sandboxes/credentials)：轮换会替换旧 token；启动时已加载 token 的运行中 Sandbox 不自动重启，需要 restart 或 recreate 以获取新 token。该指南描述组级 provider connection，不能直接当作本项目独立命名 credentialRefs 的完整行为证明；但足以否定“保存凭据就必然热生效”的假设。重建不符合 AC-03，不能自动作为退路。
2. [项目固定 2026-09-01-preview REST 定义](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/containerappssandbox.json)：`CredentialsOperations_PutCredential` 明确为创建或更新，同名凭据存在则更新，预期 200；因此可调查以原 `pat_credential_name` 做原名更新的候选路径，而非无依据地新建凭据后改引用。
3. 同一 REST 定义中，单实例 `/sandboxes/{id}` 只有 GET/DELETE；`credentialRefs` 存在于创建请求与返回资源。本次检查该文件未发现 `/restart` 路径。不能捏造 PATCH 凭据引用或 restart 接口；这也不等于其他版本永远不支持。
4. stop 的契约是保存状态快照，resume 是从快照恢复。[生命周期指南](https://sandboxes.azure.com/docs/sandboxes/sandbox/lifecycle)说明可能包含内存快照。因此 stop/resume 不等于已验证的冷重启，不能假定其清除了旧进程凭据。
5. [GitHub 非交互调用指南](https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/run-cli-programmatically)与本机 CLI 帮助均支持 `-p/--prompt`，本机还支持 `--output-format json`、`--no-custom-instructions` 和工具限制选项。只证明存在非交互入口，不证明目标镜像版本、模型权限、凭据来源或真实请求可用。真实验证不得照抄文档中的宽权限示例。

优先需要技术验证：命名凭据同名更新后，目标实例究竟通过何种受支持机制重新加载；仅重启 Copilot host 是否足够；若 Memory 恢复保留了旧环境变量，如何不重建资源而安全生效。确认前不承诺热更新、无中断或单纯 stop/resume 即可恢复。

命名凭据属于 Group 作用域，更新前还需核实与目标资源的归属及引用唯一性；不能修改共享 provider 凭据来替代个人身份。PUT 是 upsert，凭据缺失和归属不明必须明确处理，不把“请求可创建”误写成更新验证通过。

### 10.3 当前问题的本地复现

执行一次 inline Python 合成验证，不新增产品或测试脚本：

- 使用 `sqlite:///:memory:`、本轮构造的所有者、已批准申请和已完成 PAT 激活资源，无网络或外部数据库。
- 分别构造 `lifecycle_status=running` 与 `stopped` 的已有资源，均有 Azure ID、原凭据名称、`device_auth_status=pat_ready`、`provisioning_status=completed`。
- 两例调用 `reserve_pat_activation` 均抛出 `ConflictError: The resource is not available for PAT activation.`；原 Azure ID/凭据名称/操作字段保持不变，审计表无新增。
- 退出码 0，两个合成案例均复现当前更新入口缺失。未模拟 PAT 真正过期或 Azure 轮换，不能据此声称过期恢复已通过。
- 原始输出保存在 `docs/evidence/sandbox-pat-renewal/20261204-local-feasibility/existing-sandbox-reproduction.txt`。

### 10.4 定向测试与失败记录

首轮使用系统 Python 执行下列测试，收集阶段因缺少 `requests`、`cryptography` 失败，3 个收集错误，退出码 4；不是行为断言失败，也不记为通过。失败摘要留在 `docs/evidence/sandbox-pat-renewal/20261204-local-feasibility/initial-collection-failure.txt`。

在确认实际依赖缺失后，仅在本轮 session 的 `files\pat-renewal-venv` 创建私有虚拟环境，以项目现有 `requirements.txt` 安装依赖；未修改共享 Python 环境或依赖清单，不安装浏览器。

在项目根目录，用该虚拟环境 Python 执行：

```powershell
python -m pytest -q -p no:cacheprovider `
  tests\test_azure_sandboxes.py::test_pat_credential_and_sandbox_reference_are_sent_separately `
  tests\test_azure_sandboxes.py::test_pat_credential_timeout_is_ambiguous_without_revealing_token `
  tests\test_host_process.py::test_pat_remote_host_uses_transient_systemd_without_credentials `
  tests\test_host_process.py::test_pat_host_logs_only_validated_version_evidence `
  tests\test_api.py::test_pat_activation_is_owner_only_csrf_protected_and_never_persisted `
  tests\test_api.py::test_pat_credential_uncertain_result_requires_reconciliation `
  tests\test_api.py::test_pat_host_retry_reuses_existing_sandbox_without_resubmitting_pat
```

实际结果：退出码 0，`9 passed in 3.02s`。完整输出：`docs/evidence/sandbox-pat-renewal/20261204-local-feasibility/baseline-pytest.txt`。这些是已有 mock HTTP/CLI 与临时 SQLite 测试，只证明首次 PAT 激活、秘密保护、未知结果及已有 host 重试的既有边界；不覆盖新更新功能或真实云端生效。不将本轮 PM 基线调查记作独立 Test 阶段。

### 10.5 结论与后续条件

当前问题已在本地复现，公开 REST 支持同名凭据更新，CLI 有非交互验证入口。但“保留原 Sandbox 更新后确实使用新 PAT 完成 Copilot 请求”尚未证明，不能宣称端到端可行或已修复。

正式设计需要给出可验证的重新加载路径、最小模型调用权限和凭据来源证据；若确需真实试验，另行明确获准的单个资源/隔离 Group、所有者同意、凭据安全输入途径、费用和允许的恢复/重启范围。不要求用户把 PAT 交给聊天，也不以本轮分支授权代替这些执行条件。

## 11. 允许中断后的补充验证（17:09 起）

### 11.1 已解决的业务限制

用户已明确接受更新过程停止、重启及再启动，不需要一直运行。因此方案可以优先研究“停止或重启 → 加载更新后的原名凭据 → 启动 → 一次真实 Copilot 验证”，但技术上必须区分暂停恢复、host 进程重启和实例冷启动，不能把允许中断当成重新加载已验证。

### 11.2 本轮新增实际验证

- 保持分支 `feat/sandbox-pat-renewal`、代码基线 `fcec947`，未修改产品代码。
- 用已有 `AzureSandboxClient` 和纯内存 Fake HTTP，先后对同一合成凭据名提交不同合成 PAT。断言两次均为同一个 `/credentials/{name}` 的 PUT，第二次携带新值，无 Sandbox 创建/删除/重启、引用重绑定或重定向请求。
- 执行退出码 0，输出保存在 `docs/evidence/sandbox-pat-renewal/20261204-local-feasibility/same-name-rotation-transport.txt`。这是一次离线请求形态验证，不是 Azure 接受、隔离、真实重载或推理通过。
- 再核对[官方 PUT 示例](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/examples/CredentialsOperations_PutCredential.json)，其 200 示例可返回 `state=Creating`；因此成功 HTTP 状态仍不等于凭据已应用或 Copilot 可用。
- 读取[官方快照指南](https://sandboxes.azure.com/docs/sandboxes/snapshots)及固定 REST 版本相关路径：指南的显式快照恢复是创建新 Sandbox，不是原实例冷重启；不能用它规避“不重建、保留原 ID”的 AC-03。该 REST 定义的 `SandboxSuspendMode` 包含 Memory/Disk/None，但枚举存在不证明指定 PAT 实例通过 stop/resume 会重新注入凭据，也不授权擅自改其 lifecycle。
- 未重跑上一轮 9 项测试，不把旧结果写作本轮新执行；本轮无产品代码变化。

### 11.3 真实验证阻塞与执行边界

当前没有明确一个允许操作的 Azure Sandbox ID、所在 Sandbox Group/环境以及新 PAT 的安全输入途径。共享机器上已有登录、配置或历史测试资源不等于获准目标，不自动读取秘密、枚举或重启未知实例。

下一步需要用户指定一个可中断的目标（平台资源 ID 或 Azure Sandbox ID，及对应 Group/环境）；只询问目标和安全输入安排，不再重复询问是否可以重启。PAT 不进入聊天、Issue、命令参数或普通证据日志。允许中断不包含删除重建、跨资源修改凭据或重启平台网站。

在目标及凭据条件具备后，还需基于已支持的操作验证原 ID/文件标记保留、新凭据来源、运行与一次真实模型响应，并分别记录更新、加载、host/客户端可用性事实。若没有受支持的原实例重载机制，停止并报告技术阻塞，不能擅自执行 guest reboot、重建或修改生命周期来碰运气。

## 12. 关联补充：新建 Copilot Sandbox 默认空闲 30 分钟暂停

- 来源与授权：2026-12-04 18:06:19 用户提出同一分支一起实现关联需求；18:07:28 明确批准上一轮展示的具体生命周期请求并要求直接实现。仅本地代码与验证，不包含部署或真实创建。
- AC-09：以后新建的 PAT Copilot Sandbox 在首次创建请求中显式发送自动暂停启用、间隔默认 `1800` 秒、模式 `Memory` 及自动删除禁用；使用已有 `AZURE_SANDBOX_IDLE_SECONDS` 部署覆盖，不忽略显式自定义间隔。保留 preset、凭据引用及 Labels，不发送镜像或 CPU／内存覆盖；标准创建行为不变，已有实例不追溯修改。
- 这描述空闲自动暂停，不是寿命/到期删除；不新增策略编辑页面或已有资源修改 API。PAT 更新旧实例仍不改变其生命周期，前文对应约束不变。
- 根因：worker 已传默认 1800，但 PAT 客户端分支省略了 lifecycle。固定 REST 的创建模型支持该字段；此前已确认 preset 可传 lifecycle 的能力输入仍不冒充本轮云端实测。
- 简单任务判定：只将现有标准创建的生命周期 payload 移到两条创建分支共同处，复用现有参数/校验、配置及失败对账；无新数据库字段、迁移、权限或任务阶段，直接相关测试和双语说明同步。不增加独立架构设计/审批循环；18:07:28 已批准该具体最小方案。
- 验证：默认 1800 和显式自定义间隔都检查完整 PAT 创建 JSON，同时覆盖不发送 resources/sourcesRef、不泄漏 PAT；重跑标准路径及创建失败/未知不重试。真实验收须在获准新建后 GET 确认策略；本机 payload 测试不等于 Azure 保存或实际 30 分钟计时通过。
- 同一关联任务继续通过 #4 阶段评论跟踪，不改 #2 的历史“暂缓 lifecycle”决定或其正文；本轮新决定取代该历史限定对后续新建行为的约束，不修改既有资源。
