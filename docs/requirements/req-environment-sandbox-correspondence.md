# Sandbox 与 environment 双向关联及部署默认配置

## 1. 元信息与确认状态

- 任务标识：`environment-sandbox-correspondence`。
- 工作目录：`C:\source\copilot_sandbox`；工作分支：`chore/agent-workflow-governance`。
- 版本：`v0.2`；修订日期：2026-11-26。本次仅补充用户截图中的 Labels 术语、键值示例及证据边界，不扩大功能范围。
- 当前阶段：PM 需求整理；业务范围已确认，Labels 术语和键值示例已由用户补充，完整 AC 仍待用户核对。设计批准、开发授权、独立验证、业务接受及发布批准均未取得。
- 确认来源：用户于 2026-11-26 12:32（UTC+08:00）的本会话回复，逐项确认关联展示、保留部署配置、有限 lifecycle 配置、不修改已有资源及 PAT 限制，并授权本仓库 Issue 查重与登记。
- 补充来源：用户于 2026-11-26 12:45（UTC+08:00）提供 Sandbox 门户 `Labels (optional)` 截图，展示 `environment-name=k`、`type=copilot cli`。截图仅作为术语和填写示例，不证明已经保存、Azure API 已接受或真实资源具备这些 Labels；只读附件未修改或上传。
- 关联 Issue：未关联；MCP 查重已完成，创建和阶段评论因工具缺失尚未执行。无实际 Issue 编号、URL 或评论标识，不声称登记成功。
- 远程授权：在 `DevOps-zhuang/copilot_sandbox` 查找、核对、复用或无匹配时新建一个 Issue，并同步阶段评论；不含正文覆盖、标签、负责人、关闭、Git 提交／推送、PR 或部署。尚未取得改用 `gh` 的等效路径授权。
- 本轮资产：PM 新建本需求文档，向已有开发记录追加关联入口；不改产品代码、测试、部署配置或实际 `.env`，不读取凭据，不操作共享服务、数据库或真实 Azure 资源。保留全部既有未提交改动。
- 下一角色：`SDLCRole_Architect`；先核对本文未决项及 Issue 跟踪状态，再设计跨层方案。角色切换不代表设计或开发批准。

## 2. 输入与背景价值

输入：[README](../../README.md)、[四角色工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[已有对应关系分析](../development/dev-environment-sandbox-correspondence.md)、[项目设计第 6 章](../design.md#6-aca-sandbox-交付与生命周期)、[受控 PAT 测试记录](../aca-copilot-sandbox-test-2026-11-22.md)、本会话的确认及能力问题。

目标用户是 Sandbox 所有者和平台管理员。用户在 Copilot 客户端看到 environment 后，需要在平台找到对应的真实 Azure Sandbox；管理员在 Azure Sandbox 门户排障时，也需要根据标签对应 environment。平台资源 ID、Azure Sandbox ID、environment 名称是不同标识，不能相互冒充，也不能作为身份与权限证明。

部署管理员需要知道 CPU、内存、自动暂停配置对哪条创建路径生效，避免以为修改部署文件就改变了全部 Sandbox，或将配置保存、资源创建、host 启动和客户端可用混为一谈。

本需求中的 environment 是 Copilot host 的发现／连接名称，不是 GitHub Actions 部署 environment；本轮不要求新增 GitHub environment 稳定外部 ID 或连接验证 API。

本需求所称“标签”具体指 Sandbox 数据平面的 **Labels**（REST 字段 `labels`），不是 Azure ARM 资源的 **Tags**。用户截图给出的键为 `environment-name`、`type`，类型值为 `copilot cli`；截图中的 `k` 是 environment 名称示例，实际应使用该资源交付所用的完整 environment 名称，不将所有资源固定为 `k`。

## 3. 已确认的业务范围

### 3.1 包含

1. Sandbox 所有者及授权管理员可在资源详情查看、复制真实 Azure Sandbox ID；其他用户仍不可访问该资源。
2. 新建 Sandbox 增加 environment 名称和资源类型标签，使 Azure 门户更容易反查对应关系；标准创建和 PAT preset 创建均纳入标签设计与验证。
3. 保留当前 `.env` 部署配置入口及当前目标 Group，不新增管理员网页持久化配置或用户规格选择。
4. lifecycle 可配置范围仅为自动暂停开关及空闲秒数；保持 `Memory` 和自动删除关闭，不新增有效期。
5. 已有 Sandbox 不自动修改、补标签、重建或应用新规格／策略。
6. PAT 覆盖能力未验证前，明确显示／说明镜像、规格和 lifecycle 配置的适用限制，不宣称统一生效。
7. 权限、敏感信息保护、现有创建对账与保留失败资源的规则不削弱。

### 3.2 不包含

- 管理员设置页面、配置数据库、配置中心、多 Group 管理或逐资源规格覆盖。
- 扩大 Azure 身份权限，替换用户 PAT、切换授权方式或开启真实激活入口。
- 已有资源批量回填、改规格、改 lifecycle、重新注册 environment、名称变更或自动清理。
- `Disk`／`None` 暂停模式、自动删除、资源有效期、工作内容保留方式变更。
- 仅因为 PAT 覆盖研究未完成就切换镜像／创建路径，或静默回退 Azure 默认值。
- 本轮真实 Azure 试验、费用操作、服务重启、环境发布及 Git 操作。

## 4. 当前能力与证据边界

核对基线：[创建客户端](../../backend/azure_sandboxes.py)、[worker](../../backend/worker.py)、[worker Compose](../../compose.worker.yaml)、[资源模型](../../backend/models.py)、[API 序列化](../../backend/app.py)。当前工作树含其他任务改动，静态核对不等于运行服务已更新。

| 能力 | 标准创建当前实现 | PAT preset 当前实现 |
| --- | --- | --- |
| 镜像 | 发送 `sourcesRef.diskImage`，支持部署指定公共或私有镜像 | 不发送镜像来源，交给 preset |
| CPU／内存 | 发送 `resources`；部署配置须成对，留空显式发送 `1000m`／`2048Mi` | 不发送 `resources`，修改部署规格不能改变此路径的新实例规格 |
| 自动暂停 | 显式启用；秒数默认 1800，可通过部署配置改变 | 不发送 lifecycle，历史实例读取到 300 秒，不能保证后续实例相同 |
| 暂停模式／删除 | 显式 `Memory`、关闭自动删除 | 由 Azure 决定；历史实例为 `Memory`、关闭自动删除 |
| 关联标签 | 已发送 `platform-resource`、`platform-operation` | 同样发送 |
| Azure ID | 数据库保存真实 ID；普通用户当前序列化不返回，管理员返回 | 同一资源序列化逻辑 |

当前不存在自动暂停开关配置能力，不能把本轮新增需求写成已实现。PAT 虽省略镜像、规格和生命周期字段，worker 仍要求镜像配置并校验规格成对、暂停秒数为正；配置可能阻止运行，却不改变 PAT 实例规格。

### 4.1 Copilot CPU／内存问题的结论

- 标准 Sandbox 可指定 CPU／内存；在标准 Sandbox 中运行 Copilot host，并不会在本项目代码中使这些规格配置失效。但当前受控 PAT 交付依赖 preset，不能据此承诺换成标准创建后 PAT、镜像和 host 行为等价。
- Azure `2026-09-01-preview` 创建契约同时定义 `presetSandboxType` 和 `resources`，后者允许省略以采用服务默认值；若发送 `resources`，要求同时提供 CPU、内存。契约未明确写出 GitHubCopilot preset 的固定规格或覆盖保证。
- 因此，现有证据只证明“本平台 PAT 路径目前未发送规格”，不能推出“Azure Copilot 模板不可配置”，也不能宣称“preset 自定义规格已经可用”。
- 历史失败请求同时加入镜像、规格和 lifecycle，出现 HTTP 400；之后最简 preset 请求成功。这不是逐字段对照试验，无法证明规格字段是失败原因。
- 关闭证据缺口的候选验证：获准后在隔离测试 Group，以最简 preset 请求为对照，仅增加 CPU／内存，保持不发送 `sourcesRef`，创建后 GET 比较实际 `resources`；lifecycle 另行单变量验证。创建成功但实际值未改变，不算覆盖成功。此处是设计跟进建议，不是当前云操作授权或已运行证据。

公开参考（2026-11-26 核对）：

- [Azure 创建指南](https://sandboxes.azure.com/docs/sandboxes/sandboxes)：标准创建的资源覆盖说明。
- [数据平面预览契约](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/containerappssandbox.json)：创建属性及 lifecycle 更新接口；此版本未列通用 Sandbox 标签更新或 CPU／内存调整接口。
- [标签与选择器](https://sandboxes.azure.com/docs/sandboxes/sandbox/labels)：门户按 ID、键和值做子串检索，不是多标签精确匹配或所有权证明。
- [生命周期](https://sandboxes.azure.com/docs/sandboxes/sandbox/lifecycle)：自动暂停／删除与停止／恢复的不同含义；公开存在策略更新能力，不代表本平台已接入。

补充 SDK 来源核对未完成：公共 GitHub API 目录请求遇到速率限制；GitHub MCP 读取 Azure-Samples 仓库目录被 SAML SSO 拒绝，未改用其他路径绕过。现有公开指南、契约及本机历史记录仍不足以确认 preset 的真实覆盖行为。

## 5. 规则、错误、权限、兼容与审计

- Azure ID 缺失时区分尚未分配与创建结果待核查，不展示平台 ID 代替，不提供空值复制。复制成功后才显示成功反馈；失败明确反馈。
- 展示来自已保存的资源关联，不为打开详情或复制而启动／停止资源。跨 Group 精确定位所需上下文及其可公开字段由 Architect 设计，不扩大到多 Group 管理。
- `labels["environment-name"]` 来自该资源交付所用名称，不擅自转小写、截断或改写后声称同名；Copilot 资源的 `labels["type"]` 使用用户示例 `copilot cli`。资源类型不能冒充用户身份；带空格值的服务端兼容性仍须验证，截图显示可填写不等于服务端已接受。
- 新标签须保留原创建／对账标签和核对逻辑。标签不兼容或创建失败须明确报错；结果未知先对账，不重复创建，不丢掉新标签后静默重试。
- 普通用户 API、管理员 API 及相关操作响应的 ID 权限保持一致；给所有者新增 ID 不同时开放管理员诊断、其他用户数据、PAT 或凭据引用。
- 保留现有所有者停止／恢复权限、管理员查看／异常处理／删除边界；增加可见标识不等于扩大操作权或授予 Azure 门户权限。
- `.env` 是平台部署输入，不是修改 Azure Group 默认策略。当前 worker 启动时读取配置；仅改文件不热更新既有进程，所需重新创建 worker 必须另行取得环境操作授权。
- 沿用启动配置读取模式的生效事实：新 worker 后续执行的标准创建尝试使用其启动配置，尚未执行的任务和创建重试可能受影响；不是从申请提交或审批时冻结配置。资源级配置快照不是本轮已确认新增范围。
- 已创建资源不会因默认配置变化而更新；PAT 未发送的字段不宣称生效。自动暂停关闭时不自动停止，空闲秒数及开关应按受支持格式校验，不能无提示地替换非法值。
- 部署配置变更的操作者、时间、非秘密前后值、目标范围及执行授权应由受控部署记录留证。手改 `.env` 当前不会自动产生应用审计；本轮不要求新增配置历史数据库或网页。
- 资源创建／失败／对账沿用现有安全审计，具体新增事件或安全元数据由 Architect 核对复用；不记录 `.env` 全文、PAT、token 或原始敏感响应，不将 Azure 列表读取权限当作全部操作权限。
- 中英文沿用项目国际化约定；新能力不得改变当前激活门禁、客户端连接确认或既有资源记录。

## 6. 稳定验收标准

以下 AC 沿用 `v0.1` 稳定标识，`v0.2` 仅根据截图明确 AC-03 的 Labels 键值，不宣称用户已逐项批准本表。PAT 实际规格覆盖不属于当前必须实现项，但必须准确说明限制。

| 标识 | 可测试结果与确认依据 |
| --- | --- |
| AC-01 | 所有者及授权管理员在资源详情看到已保存的真实 Azure Sandbox ID，可复制且结果与 ID 完全一致；第三方访问仍被拒绝。依据：用户确认第 1 项。 |
| AC-02 | 无 ID 时可辨认未分配或待核查，不以平台资源 ID 冒充，不复制空值；复制失败不显示成功。依据：第 1 项的边界细化，待核对。 |
| AC-03 | 新建标准及 PAT preset 请求在 `labels` 中含 `environment-name=<该资源完整 environment 名称>`、`type=copilot cli`，同时保留 `platform-resource`、`platform-operation`；名称不被静默改写，不固定为截图示例 `k`，不误写成 ARM Tags；Azure 实际 Labels 行为需单独授权验证。依据：用户确认第 1 项及 12:45 截图补充，完整 AC 待核对。 |
| AC-04 | 不新增管理员设置页面、配置数据库或用户选规格入口；继续使用当前部署入口及目标 Group。标准创建保留成对 CPU／内存配置与留空默认行为。依据：用户确认第 2 项及保留当前能力。 |
| AC-05 | 标准创建的自动暂停开关、秒数按部署输入生效；启用且未改秒数时保留 1800 秒，模式仍为 `Memory`、自动删除关闭；非法配置明确报错。PAT 未验证覆盖时遵循 AC-07。依据：用户确认第 3、4 项及兼容现有默认。 |
| AC-06 | 默认配置及新建标签逻辑变更不会对已有 Sandbox 补标签、改规格／lifecycle、重建、删除或唤醒；既有资源仍能按原权限查看和操作。依据：用户确认第 4 项。 |
| AC-07 | PAT 使用最简 preset 时明确告知 CPU／内存与 lifecycle 不受当前部署覆盖控制，不声称 1800 秒或配置规格已生效，也不声称模板固定大小；未核查的 Azure 实际值不冒充已确认值。依据：用户确认第 4 项及追加能力问题。 |
| AC-08 | 说明部署文件、worker 启动配置、后续创建尝试及已有资源的生效差异；保留受控变更留证和安全资源审计，不泄露秘密；创建未知结果仍先对账，不盲目重复请求。依据：配置生效／审计讨论的边界细化，待核对。 |

## 7. 未决项分类与复杂度

- **已澄清术语／示例**：用户截图明确为 Sandbox Labels，并展示 `environment-name` 与 `type=copilot cli`；实际名称取资源记录。若服务不兼容带空格类型值，应返回用户确认，不静默替换。
- **完整文档确认**：请用户核对 `v0.2` AC 的边界细化；不重问已经确认的 Labels 术语、页面配置、已有资源和 PAT 范围。
- **基线调查**：PAT preset CPU／内存及 lifecycle 覆盖待真实证据，不阻塞记录已确认的“先明确限制、不统一生效”范围。验证环境、费用和清理权限另行确认。
- **设计跟进**：API 字段脱敏与权限一致性、详情复制失败、标签兼容、暂停开关默认及非法值、对账／安全审计复用、生效范围说明。字段和内部实现由 Architect／Dev 决定，不要求用户选择数据库或接口。
- **远程跟踪**：查重无候选，但 MCP 创建／评论工具缺失。恢复工具或取得等效路径明确授权前无法完成 Issue 关联与阶段评论，不解释为无登记授权。
- **复杂度**：复杂。涉及跨前后端 API 返回权限、Azure 创建标签及生命周期请求、部署配置和失败／对账兼容，必须由 `SDLCRole_Architect` 设计并取得独立自然人批准，不能直接进入 Dev。

## 8. Issue 查重及登记待办

目标仓库 `DevOps-zhuang/copilot_sandbox`；2026-11-26，通过当前 GitHub MCP 执行：

| 操作 | 查询／范围 | 实际结果 |
| --- | --- | --- |
| `search_issues`，第 1 页，每页 10 | `Sandbox 与 Copilot environment 双向对应 Azure Sandbox ID 展示 复制 environment 类型 标签`；owner/repo 限定，无状态过滤 | `total_count=0`、`incomplete_results=false` |
| `search_issues`，第 1 页，每页 10 | `Copilot Sandbox 默认 CPU 内存 资源规格 lifecycle 自动暂停 配置 PAT preset .env`；同一仓库，无状态过滤 | `total_count=0`、`incomplete_results=false` |
| `list_issues`，每页 10 | 同一仓库，未指定 state，覆盖开放与关闭 | `totalCount=0`、`hasNextPage=false`，无候选正文或评论需进一步核对 |

工具发现两次均只返回读取／搜索能力，没有 `issue_write` 或 `add_issue_comment`。尚未发出创建请求，因而不存在创建结果未知或重试；本地无重复需求文档，本次新建本文件并沿用稳定任务标识。

待完成：恢复 MCP 写工具，或用户明确同意等效 `gh` 路径；先重读届时最新 Issue，若仍无匹配，创建一个标题为“Sandbox 与 environment 双向关联及部署默认配置”的 Issue，读取核验仓库／编号／正文，回写本文件，再同步阶段评论并保存实际评论 URL／标识。不重复登记先前页面反馈任务。

拟登记摘要：已确认第 3 节范围、AC-01 至 AC-08、本文相对路径、用户补充的 Sandbox Labels 术语及键值示例、完整 AC 待核对、PAT 能力待验证、复杂任务需 Architect；不发布截图、本机证据、秘密或个人账号资料。

## 9. 本轮验证与交接

- 实际完成：本机输入与受影响源码静态核对、公开文档／契约核对、MCP 查重；未运行应用测试、浏览器、真实云操作或部署。
- 当前只编辑需求及关联文档，应用后端／Web 测试不适用。
- 本轮文档检查：在 Windows 项目根目录使用 PowerShell 核验两份文档存在且非空，检查 14 个本机相对文件／标题链接，均成功；`git diff --check -- docs/development/dev-environment-sandbox-correspondence.md` 退出码 0。没有将静态文档检查称为独立技术验证或业务接受。
- 人类批准：第 3 节范围来自上述本会话回复；Labels 术语和键值示例来自 12:45 补充，完整 AC 仍待核对。设计批准、技术验证、业务接受和环境审批不能相互替代。
- 交接包：本需求 `v0.2`、第 2 节输入、当前工作目录／分支、第 7 节未决项及第 8 节跟踪缺口。当前没有本任务设计文件或已核验 Issue URL，不构造占位批准或远程链接。
- 手动交接：用户确认文档后使用 `/agent SDLCRole_Architect`；先完成剩余澄清及远程跟踪，再设计并请独立人类批准。PM 不自动编排、委派或操作运行环境。
