# Sandbox 与 environment 双向关联及部署默认配置：技术设计

## 1. 元信息、依据与状态

- 任务：`environment-sandbox-correspondence`；角色：`SDLCRole_Architect`。
- 版本：`v1.3`；日期：2026-11-26（UTC+08:00）；状态：第 13 节限定的双向对应范围已获人类批准，批准依据集中记录于第 13.1 节；待手动交 `SDLCRole_Dev`。第 5、11、12 节的 lifecycle 新能力及验证不进入本轮开发，未实现产品代码。
- 工作目录：`C:\source\copilot_sandbox`；沿用授权分支 `feat/aca-cloud-deployment`，不切换或另建分支。
- 关联 Issue：[#2](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2)（OPEN）；[PM 确认／交接评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2#issuecomment-7185967163)。
- 需求依据：[需求 v1.0](../requirements/req-environment-sandbox-correspondence.md)，保留已确认 v0.2 的全部范围与 AC-01 至 AC-08。需求确认人是本会话用户，来源为 2026-11-26 15:38 的完整确认及 PM 本机记录；本轮“完成设计”请求不是设计批准或开发授权。
- 项目契约：[四角色工作流](../PROJECT-WORKFLOW-ROLES-DEV-TEST.md)、[README](../../README.md)、[项目设计](../design.md)、[存档计划](../plan.md)。存档计划不作为覆盖当前需求的依据。
- 输入补充：[既有对应关系分析及页面修正](../development/dev-environment-sandbox-correspondence.md)、[受控 PAT 历史记录](../aca-copilot-sandbox-test-2026-11-22.md)。
- 静态实现基线：提交 `790e13e7f07d5d92d3bd86a17a089699d799bcb1` **加当前未提交工作树**，不能把提交 SHA 当作全部本机内容。已有 ACA 云部署等改动保持不动。
- 远程范围：沿用需求中 12:32 的跟踪授权及 15:49 的 `gh` 等效同步授权；仅 #2 阶段评论，不改正文、标签、负责人或状态，不提交、推送、创建 PR 或部署。
- 资产边界：首轮维护本设计与 README 的设计入口；v1.1 仅补充本设计调查，不改需求 AC、产品代码、测试、部署配置、真实 `.env`、数据库或 Azure 资源。
- 设计批准记录：见第 13.1 节，仅适用于本设计 v1.3 第 13 节限定范围；#1 的批准不适用于本任务。技术验证、业务接受、环境批准分别待取得。

### 1.1 开始阶段核验

以下为首轮 v1.0 开始阶段记录；21:13 的重新核对和 v1.1 同步见第 11.5 节。

已使用 GitHub MCP `issue_read(get)` 和 `issue_read(get_comments)` 读取 #2，正文、需求状态及 AC 与本机一致。MCP 评论输出在 Labels 示例处不完整，随后按既有等效路径授权用 `gh issue view 2` 取得完整评论；没有把截断输出当成 PM 改变范围。当前共一条 PM 评论，无新增范围冲突。

工具发现仍未提供 MCP 写评论能力；设计保存后的阶段评论采用已获准的 `gh`，实际结果在第 10 节维护，不新建设计 Issue。

## 2. 设计决定与证据边界

**当前范围覆盖说明（22:07）：**本轮只实施第 3、4、6 节的标识对应及相关安全／验证，不新增自动暂停开关，不改 CPU／内存／lifecycle 请求或配置。下文此前设计的配置改动及研究保留为后续背景，不作为本轮实施清单；准确范围见第 13 节。

采用最小跨层改动：资源公共序列化增加真实 Azure ID 与现有创建状态投影；现有详情区增加复制和空值反馈；worker 的共同创建入口增加两个 Labels；标准创建增加自动暂停布尔输入；PAT 请求仍保持最简 preset。

**不引入**数据库迁移、Group／配置快照字段、管理员设置页面、规格表单、通用标签更新接口、后台巡检或批量回填。配置值不是 Azure 已应用值，Azure ID 不是连接验证或所有权证据。

| 已静态核对事实 | 现有位置 | 本设计处理 |
| --- | --- | --- |
| 资源已保存唯一 `environment_name` 和可空唯一 `azure_sandbox_id` | [模型](../../backend/models.py) | 复用，数据结构不变 |
| 详情允许所有者／管理员；资源列表限定所有者；第三方详情返回 404 | [API](../../backend/app.py) | 查询和操作权限不变，仅增加合法响应字段 |
| 管理员序列化有 ID，所有者列表／操作响应没有；详情区已有 ID 行但无复制 | [API](../../backend/app.py)、[页面](../../frontend/src/main.jsx) | 修正共同序列化，复用一个详情渲染位置 |
| `sandbox_creation_status` 已区分 not_created／creating／unknown／created／deleted | [业务投影](../../backend/service.py) | 复用于资源公共响应，不另建 ID 状态机 |
| 两条路径共用 `_create`，已有平台资源／操作 Labels；标准客户端发送规格和 lifecycle | [worker](../../backend/worker.py)、[Azure 客户端](../../backend/azure_sandboxes.py) | 同一入口补 Labels，仅标准请求增加暂停开关 |
| PAT preset 只发送 preset、credentialRefs 和 labels，仍校验共有 worker 输入 | [Azure 客户端](../../backend/azure_sandboxes.py) | 不改变创建路径或放宽启动校验，明确限制 |
| 创建未知结果、失租写回及人工候选对账已有保护 | [worker](../../backend/worker.py)、[业务层](../../backend/service.py) | 保留原事务、租约和对账规则 |
| 配置在 worker 启动读取；现有进程循环中不重读 `.env` | [启动入口](../../backend/worker.py)、[worker Compose](../../compose.worker.yaml) | 不新增热更新或申请时配置冻结 |

### 2.1 公开契约核对

2026-11-26 本轮只读核对：

- [Labels 文档](https://sandboxes.azure.com/docs/sandboxes/sandbox/labels)：创建时设置 Labels；门户搜索为 ID／键／值的子串匹配，不是多标签精确所有权校验。
- [Lifecycle 文档](https://sandboxes.azure.com/docs/sandboxes/sandbox/lifecycle)：描述空闲策略及启停；不作为本平台已接入已有资源更新的证据。
- [创建指南](https://sandboxes.azure.com/docs/sandboxes/sandboxes)：通用 `auto_suspend_seconds` 缺省值为 300；不能把平台标准分支的显式 1800 当作 Azure 通用默认，也不能把 300 认定为 Copilot preset 独有或不可修改的限制。21:13 复核及调整接口见第 11 节。
- [2026-09-01-preview REST 契约](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/containerappssandbox.json)：`SandboxAutoSuspendPolicy.enabled` 为必需 boolean，`interval` 为 int32，`mode` 非必需；`SandboxResources` 要求 CPU／memory 同时存在。

契约形状允许以下标准创建请求，不证明目标服务接受所有值。Labels 的完整大小写／下划线名称及 `copilot cli` 空格值需要实际 POST 后 GET 验证。PAT 覆盖 CPU／内存或 lifecycle 的能力仍未实测；本轮不尝试关闭该证据缺口，也不推断 preset 固定规格。

## 3. 标识、数据流及 API

### 3.1 三种标识和 Group 定位

| 标识 | 来源／用途 | 禁止用途 |
| --- | --- | --- |
| 平台资源 `id` | 数据库 UUID，API 路径、平台资源 Labels | 不能冒充 Azure ID |
| `azure_sandbox_id` | 创建有效响应或经现有对账确认后保存的外部 ID | 不拼接成 ARM ID，不视为资源仍存在或全 Azure 全局唯一 |
| `environment_name` | 审批保存的完整名称，同时传给 Copilot host 和创建 Labels | 不作为授权、稳定 GitHub environment 外部 ID 或连接证据 |

本轮保留**单一受控目标 Group**。浏览器只返回上述已保存标识，不新增订阅、资源组、管理端点、凭据引用或动态 Group 字段；当前配置不能冒充每个旧资源的创建来源。

定位流程：平台详情复制 Azure ID → 由有 Azure 访问权的管理员按受控部署记录确认目标 Group → 在该 Group 门户检索并打开候选详情 → 逐项核对 ID 和 Labels。所有者看见 ID 不等于获授 Azure 门户权限；不自行向陌生 Group 发请求。已有记录无 Group 快照，若部署目标曾改变，按历史部署记录人工定位，不能用当前 Group 推定历史归属；改变目标 Group 不在本轮授权范围。

### 3.2 共同序列化契约

在现有 `serialize_resource` 公共部分增加：

| 字段 | 类型与含义 |
| --- | --- |
| `azure_sandbox_id` | `string \| null`；有效非空保存值原样返回，不改大小写、不截断、不 trim 后伪称原值 |
| `sandbox_creation_status` | 复用 `sandbox_creation_status(item)`：`not_created / creating / unknown / created / deleted`，反映已保存关联及创建过程，不代表实时 Azure 状态 |

示例仅为合成数据，其他既有字段省略：

```json
{
  "id": "00000000-0000-0000-0000-000000000010",
  "environment_name": "Example_SandBox_Env",
  "azure_sandbox_id": "sandbox-example",
  "sandbox_creation_status": "created"
}
```

管理员分支不再重复赋 ID，仍独占 `diagnostic_details`、`failed_operation_type`、owner／raw 管理字段。`serialize_request` 继续返回原申请结构；其管理员创建状态投影仍复用同一业务函数，不追加嵌套资源或复制另一套状态判断。

可空历史数据：`None` 是正常未关联；纯空白非空字段属于异常数据，不提供复制，响应 ID 为 null，服务端记录不含原值的结构异常 warning（仅平台资源 ID／固定原因），不写回数据库。`sandbox_creation_status` 仍以现有业务函数为准，不因未分配 ID 宣称创建失败。未知创建结果取 `unknown`；PAT 凭据提交未知但尚未进入 Sandbox 创建，不谎称已创建，现有交付错误／待对账提示并列保留。

### 3.3 端点与权限一致性

| 现有端点 | ID／创建状态覆盖 | 权限保持 |
| --- | --- | --- |
| `GET /api/v1/resources` | 所有合法列表项 | 只列当前用户拥有的资源；管理员自己的列表也不等于全部资源 |
| `GET /api/v1/resources/<id>` | 公共字段及合法管理员诊断 | 所有者／管理员；第三方或不存在均 404，未登录 401 |
| `GET /api/v1/admin/resources` | 公共字段兼容管理员字段 | 管理员；保留服务端筛选、数组形状及 `X-Total-Count` |
| activation POST／cancel、stop／resume | 复用公共资源响应 | 原所有者、CSRF、门禁及状态约束；管理员不能据此启停他人资源 |
| readiness-confirmation／refresh、管理员 retry／reconcile-create／DELETE | 复用公共响应 | 保持各自所有者／管理员权限及原状态、确认和 CSRF 校验 |
| `GET .../activation` | 保留专用授权状态响应，不新增 ID 字段 | 仅所有者；不是另一个资源详情接口，不扩大管理员读用户码权限 |

所有实际返回资源对象的调用点保持共同字段一致，不为某条操作漏掉 ID 而改权限。给资源列表、详情及资源操作响应设置 `Cache-Control: no-store`、`Vary: Cookie`；保留现有管理员列表及 activation 的更严格缓存规则，包含错误响应。浏览器不在 localStorage／sessionStorage 保存 ID 关联或诊断。

详情、资源列表读取以及复制只用已保存数据，**不调用 Azure、不排队、不写业务状态**。不要将此保证扩大到既有授权状态 GET，它有过期状态清理逻辑，本轮不改。

## 4. 新建 Labels、错误和一致性

### 4.1 标签构造位置

在 `SandboxWorker._create` 的共同入口、调用 `client.create` 前构造固定四键，不允许浏览器传任意 Labels：

```json
{
  "platform-resource": "<resource.id>",
  "platform-operation": "<claim.operation_id>",
  "environment-name": "<resource.environment_name 原值>",
  "type": "copilot cli"
}
```

`type` 仅针对当前实际支持创建的 Copilot 资源，不为 VS Code 或未知历史类型猜测类型映射；不新增该类资源的创建能力。environment 与 host 使用同一资源字段；沿用已有命名字符及 100 字符校验，支持大写、下划线和后缀，不能另行 lower／编码／截断，也不固定为截图的 `k`。发现记录名称不符合既有 host 约束时，在远程请求前以现有配置失败路径明示，不能临时改名。

使用数据平面 JSON `labels`，不是 `tags`。标准和 PAT 均经过这一个入口，客户端原样转发四键，不要求新增标签 helper 或新模块。

### 4.2 成功、失败及未知结果

- 标准和 PAT 各只执行现有一次 POST；201 且有效 ID 沿用原保存、状态检查和初始化流程；此时只证明取得 ID，不证明四个 Labels 已在 Azure 持久化或 host／客户端就绪。
- Labels／配置被服务拒绝：沿用 `AzureSandboxHttpError` → `azure_create_http_<status>`、用户安全错误和 `operation_failed`。只有现有显式诊断授权才附固定类别；不为新标签自动开启原响应解析／日志。
- 配置或记录校验不合法：沿用 `azure_create_invalid_configuration` 和失败审计，不发起 POST。启动级非法输入则非零退出并指明配置键，不输出值或 `.env`。
- 超时、5xx、异常成功响应／无有效 ID：沿用 `AmbiguousCreateError` → `needs_reconciliation`、`operation_outcome_unknown`。不删除新标签后再试、不切标准／preset、不重发创建。
- worker 崩溃、失租或数据库未保存结果：保留 `create_in_flight` 恢复与 operation／owner／有效租约写回条件；旧结果不能覆盖新操作，不为 Labels 引入第二次写或延长事务。
- 正常创建不额外增加 GET 验标签的任务阶段，以免把读取失败变成丢失已创建资源。真实验证在获准的独立环境由测试执行，记录期望／实际四键；不以构造请求单测代替 Azure 保存证据。

### 4.3 对账及旧资源

保留管理员候选 ID 的独立归属确认、同 Group GET、ID 完全匹配、原 `platform-resource`／`platform-operation` 匹配、Running／Stopped 状态及数据库唯一约束。**不把新两个 Labels 加入强制对账条件**：旧资源没有这些标签仍可按原规则关联；即便新标签匹配也不能绕过归属确认。关联后仍待初始化，不伪称交付完成。

批准但尚未创建、尚未执行的任务和明确失败后的获准创建重试，属于后续创建尝试，使用新 Labels／启动配置；已取得 ID 的资源恢复、刷新或初始化重试不重新创建、不补标签、不修改规格或 lifecycle。管理员删除仍是独立显式操作，新逻辑不触发删除。

## 5. 部署输入与标准 lifecycle 请求

### 5.1 配置及校验

只增加一个非秘密配置键，并贯穿 `.env.example` → worker Compose → `main` → `SandboxWorker` → `SandboxClient` Protocol／Azure 客户端，更新相关 fake 调用契约。既有 CPU／内存、镜像和 Group 配置不重构。

| 输入 | 缺省与合法格式 | 生效 |
| --- | --- | --- |
| `AZURE_SANDBOX_AUTO_SUSPEND_ENABLED`（新增） | 未设置默认 `true`；按现有布尔解析风格大小写不敏感，仅 true／false；显式空值、空白、1／0、yes／no 均报错 | 标准创建请求的 `autoSuspendPolicy.enabled` |
| `AZURE_SANDBOX_IDLE_SECONDS`（既有） | 未设置默认 1800；保留十进制整数解析，范围 1 至 2147483647；空值、非整数、0、负数、int32 溢出报错 | 启用时为空闲秒数；关闭时保留合法值但不启用计时 |
| `AZURE_SANDBOX_CPU`／`AZURE_SANDBOX_MEMORY` | 保留成对配置，两者留空时标准请求显式使用 `1000m`／`2048Mi`，不把部分配置补成默认 | 仅标准请求 `resources` |
| `AZURE_SANDBOX_DISK_IMAGE`／`..._PUBLIC` | 保持现有必填与公共／私有镜像规则 | 仅标准请求 `sourcesRef.diskImage` |

Protocol／客户端／worker 新参数采用 `auto_suspend_enabled: bool = True`；秒数仍为 `auto_suspend_seconds: int = 1800`。直接 Python 调用同样校验，布尔参数须为 bool、秒数须为 int 且不能把 bool 当作整数。构造器和客户端遵循同一范围，非法值不无提示转为默认。

Compose 对新增开关使用 `${AZURE_SANDBOX_AUTO_SUSPEND_ENABLED-true}`，对既有秒数改为 `${AZURE_SANDBOX_IDLE_SECONDS-1800}`：仅**未设置**用默认，显式空值透传让 worker 报错；不能使用 `:-` 掩盖非法空值。CPU／内存的既有空值默认保持。文档注明此空值收紧是非法配置校验，不是默认行为变化。

普通 worker 启动在领取任务／发出 Azure 变更前校验开关与秒数并明确非零失败；构造器／客户端再次防止直接调用绕过。`--healthcheck`、`--check-azure` 保留原用途，不借配置校验启动持续 worker 或创建资源。

### 5.2 标准创建发送形状

默认及关闭两种情况均显式发送 `Memory`、合法 interval、关闭自动删除，不额外设置自动删除触发器／时间或 Sandbox 有效期：

```json
{
  "lifecycle": {
    "autoSuspendPolicy": {
      "enabled": false,
      "interval": 1800,
      "mode": "Memory"
    },
    "autoDeletePolicy": { "enabled": false }
  }
}
```

启用时 `enabled=true`，interval 使用配置；关闭时配置秒数仍需合法，但不表示会按该秒数暂停，也不调用 stop／resume。若目标服务不接受关闭时保留 interval／Memory 的形状，保留明确失败，返回 Architect 复核请求形状；不静默省略模式、切换 Disk／None 或更改业务范围。

### 5.3 PAT 和生效时点

这里的 1800 是**平台标准创建的显式默认**，不是当前 PAT 实例设置。当前最简 PAT 请求没有 lifecycle，既有实测实例为 300 秒，与 Azure 创建指南的通用默认一致；“不受当前部署覆盖控制”描述的是本平台实现，不是 Azure 禁止修改。创建时显式覆盖和事后修改的契约及待验证项见第 11 节。

PAT 仍只发送 `labels`、`presetSandboxType=GitHubCopilot`、`credentialRefs`，**不发送** `sourcesRef`、`resources`、`lifecycle`。共有启动校验依然适用，不移除镜像要求或允许 PAT 绕过非法输入；worker 启动可记录一次固定 warning，说明 PAT preset 忽略镜像／规格／lifecycle 覆盖，不输出凭据名或配置全文。

`.env` 文件变化 → 经单独环境授权重建 worker → 新进程后续实际创建尝试使用启动值。不是热加载，不从申请或批准时冻结，排队任务及明确失败后重试可能受影响。已创建资源不受影响，PAT 未发送字段不生效。标准请求中的期望配置也不等于已 GET 核查的实际配置，前端不展示当前全局默认冒充单个资源参数。

不提供管理员网页配置或配置历史数据库。部署者在受控记录保存操作者／时间、构建版本、非秘密前后值、目标 Group、受影响队列及执行批准；没有该记录不伪造应用审计。

## 6. 前端交互及中英文

在现有 `resourceDetails` 复用渲染处完成，覆盖“我的 Sandbox”展开、管理员“全部 Sandbox”展开、“全部申请”关联资源弹窗；不增加新页面或列表列。显示 environment 完整名称、平台资源 ID（明确标题）与 Azure ID，避免管理员弹窗离开列表后丢失定位上下文。

| 状态／交互 | 页面行为 |
| --- | --- |
| ID 为非空字符串 | 以 `<code>` 显示原值，长值可换行；独立按钮“复制 Azure Sandbox ID”，复制精确字符串，不含标题、空格或省略号 |
| null + not_created | 显示“尚未分配 Azure Sandbox ID；查看交付状态”，无复制按钮 |
| null + creating | 显示“正在创建，尚未取得 Azure Sandbox ID”，无复制按钮，不宣称失败 |
| null + unknown | 显示“创建结果待核查；请管理员先对账”，无复制按钮，不使用平台 ID 或候选 ID 代替 |
| 有 ID + deleted | 显示“已删除资源的历史 Azure ID”，可复制历史标识，不承诺当前实例存在或能连接 |
| 有 ID +其他失败／unknown lifecycle | 仍展示已保存 ID；交付错误、最后已知运行状态和连接确认分别保留，不清空真实关联 |
| 旧 API 缺少新字段／状态未识别 | 明示“关联信息不可用／请更新 API 后重读”，不能把 undefined 当成正常未分配；保留原其他信息及操作权限，不从平台 ID 推导 |

复制采用浏览器 `navigator.clipboard.writeText`，在用户点击事件中调用、`await` 成功才 `message.success`；API 缺失、非安全上下文或权限拒绝时 `message.error`（“复制失败，请手动选择上方 ID”）。不使用静默 `execCommand` 回退、不弹平台操作“已受理”。单次复制期间禁用对应按钮以免多次反馈，完成／失败恢复；键盘可操作且可见名称由 i18n 提供。

不设置 HTML 字符串，名称／ID 按 React 文本转义；不将 ID 写进外部链接查询或浏览器控制台。复制内容来自当前展示数据，不调用 Azure 或业务 API。旧状态读取失败仍按现有提示显示最后已知记录，不宣称实时。

PAT 限制作为详情中的**条件说明**常驻：“使用 PAT preset 创建的 Sandbox，其镜像、CPU／内存与自动暂停不由当前部署配置覆盖；实际值由 Azure 决定，未核查不作承诺。”不能根据今天的 PAT 开关推断旧资源的创建方式；不新增 `creation_mode` 字段或靠凭据引用推导。PAT 激活入口开放时，在已有费用／同账号提示旁再次展示该说明；不改开关或激活确认逻辑。

替换现有 PAT 顶部提示中以历史 5 分钟实例暗示当前设置的部分，明确“历史一次观察不代表本实例”。保留实际账号、连接、费用风险和既有显示修正，Device Flow 不据此开放。所有新增标题、状态、复制结果及限制键均在 [i18n](../../frontend/src/i18n.js) 提供中文／英文；英文分别表达 unassigned／creation in progress／outcome unknown／historical ID，不依赖错误原文翻译。

详情补充定位短提示：“ID 是已保存关联，不代表当前可用；Azure 门户访问及目标 Group 由管理员确认。”不显示未核查规格／1800 秒／自动删除实际状态，不增加用户可编辑规格字段。

## 7. 安全、审计、兼容及恢复

- 网站会话、稳定用户 ID、现有管理员绑定和 CSRF 不变；标识只在已授权资源响应出现。测试第三方列表不含他人项、详情／操作不泄露 ID 或诊断；管理员查看不扩大本人 PAT 授权或他人启停能力。
- Azure Labels 含 environment 名称，可能间接识别账号；只沿用已确认字段，不另加 login、GitHub ID、PAT、token、邮箱或凭据名。读 Group／Labels 的人可能看到名称，不能宣称标签具有隔离效果。
- 复用 `sandbox_created`、`operation_failed`、`operation_needs_reconciliation`、`create_reconciliation_matched` 等原审计，与资源状态在原事务内保存。不新增复制／读取审计、不改审计 API、不记录原 Azure 响应。配置留证是受控部署记录，不冒充现有 `AuditEntry.safe_metadata` 已自动记录。
- 数据模型与 Alembic 不变，无 backfill／迁移／schema 版本变化；历史 ID 原样可见，新标签缺失不影响旧对账。旧客户端可忽略追加字段；新客户端遇旧 API 明示字段不可用，不假报 AC-01 已满足。
- 网站会话和 Copilot host 不因本变更重建；不重新注册 environment、不改变同账号确认、授权门禁、stop／resume、保留失败资源或就绪确认。UI 构建不能证明运行中的共享 Web 已更新。
- 与 [ACA 云部署设计](design-aca-cloud-deployment.md)共用 worker 及 API 文件，但不实现其 heartbeat／续租／维护协议。Dev 整合前重读工作树，有冲突返回角色确认；不得覆盖已有数据库 TLS 等改动。运行环境更新须满足其实际适用维护条件，不能把未实现协议当作安全 drain。

### 7.1 未来候选及执行／回滚条件（非部署授权）

候选仅包含本任务 API 序列化、前端／i18n、创建 Labels、worker／客户端开关、配置模板和直接测试／说明；由 Dev 用确切提交加未提交清单或镜像 digest 留证，不用本设计基线代表未来构建，也不整包发布当前分支无关改动。

发布前须取得设计批准、开发授权、相关开发验证、Test 独立后端门禁／专项及必跑 Web 回归、业务接受、目标环境和服务执行批准；真实 Labels／标准暂停行为需在获准隔离 Group 实测。PAT 覆盖研究不是本次实现必需，但共享身份、费用及真实激活既有安全限制继续有效。

短维护窗口即可：由获准执行者确认并阻断新资源写入，核对 API PAT 在途与 worker 阶段，暂停领取并等待明确结束，结果未知先对账；备份及记录非秘密配置 → 校验候选输入 → 更新 API／worker → 核验健康及字段 → 更新 Web → 核对实际制品、合法账号权限和只读展示 → 再按批准开放操作。本任务无迁移，不自行重启任何服务，也不要求额外 release 分支。

可观测性：启动校验失败的非零退出、固定 PAT 限制 warning、既有操作失败／未知审计和错误码、资源详情／复制失败反馈。不开启请求体／Azure 原响应日志，不因健康通过认定客户端可用。

回滚：在同等维护／在途核对条件下恢复已记录的上一候选制品与非秘密配置。旧 worker 不识别新增开关，会恢复标准自动暂停开启；如果本次已明确选择关闭，必须告知其对**后续创建尝试**的差异并确认，不直接开放队列。旧 API 搭配新 Web 有字段不可用提示，可再回滚 Web。数据库无需恢复／降级。已创建资源的四键 Labels、规格或策略不会因平台回滚撤销；无自动补偿／删除，要修改真实资源需单独授权。

## 8. 实现依赖与 AC 验证映射

必要先后关系：先定义公共响应及开关契约 → Dev 在对应模块完成序列化／配置／创建入口和关联 fake → 前端按契约更新详情与双语 → 开发最小验证 → Test 独立门禁后进行专项及既有 Web 回归。API 与 worker 核心改动可独立实施；不另建 Planner 或逐日计划，具体清单由 Dev 维护已有开发记录。

| AC | 实现位置 | Dev 聚焦验证（尚未运行） | Test 专项／真实证据（尚未运行） |
| --- | --- | --- | --- |
| AC-01 | API 公共序列化；详情区 | 所有者／管理员列表、详情和资源操作响应 ID 原值一致；第三方 404／401／403 按原权限，列表不泄漏；诊断仅管理员 | 三个详情入口及中英文，真实剪贴板读取等于完整合成 ID，第三方访问联测 |
| AC-02 | 创建状态投影；复制处理 | null／纯空白 warning；not_created／creating／unknown／deleted 不误判，读取无 Azure 调用或业务写入 | 未分配、创建中、对账及历史 ID；剪贴板拒绝／缺失只报失败且可手选；旧 API 缺字段明示不可用 |
| AC-03 | worker `_create`；两条客户端 payload | 标准／PAT 四键完全相等；含大写、下划线、100 字符及后缀名称；保留平台键；无 tags；标签失败、超时只有一次 POST，原对账接受旧二键 | 获准后 POST→GET 比较四键，门户完整值核对；HTTP 201／截图／模拟请求不是保存证据 |
| AC-04 | 启动与原规格／Group入口 | CPU／内存成对、默认 1000m／2048Mi，PAT 仍省略；无模型迁移或新配置服务 | 无新增设置页／规格输入，原申请与筛选入口保持 |
| AC-05 | 新开关贯穿；标准 lifecycle | 缺省 true／1800、false、自定义秒数；关闭不 stop；true／false 大小写、非法／空值、1 与 int32 上界、0／负数／溢出／bool 类型；非法配置不领取／POST | 获准后核查 GET 的 enabled／interval／Memory／delete disabled，并验证空闲暂停开关；不以 GET 形状或短时未暂停代替阈值证据 |
| AC-06 | 无已有资源更新路径 | 已有有 ID 的运行／停止资源，在配置变化、读取／初始化重试中不调用 create／策略更新／补标签／stop／resume／delete；显式原启停操作仍有效 | 原资源详情、删除历史、原停止／恢复和连接确认回归；不触发真实资源变更 |
| AC-07 | PAT payload／详情及激活说明 | 即使共有配置有自定义值，PAT exact payload 仍无 sourcesRef／resources／lifecycle；不改门禁或凭据处理 | PAT 开关开／关及未知历史路径均无配置生效承诺、无固定大小断言；双语不显示本实例已核查参数 |
| AC-08 | 启动／事务／审计；README | 同一进程不重读输入；新进程排队任务／明确失败后重试使用新值；在途崩溃／失租／对账保留原规则；日志无合成秘密 | 生效说明与实际分支一致，未知创建不自动重放；部署审核核对非秘密变更记录及实际制品 |

后端尽量扩展 [API 测试](../../tests/test_api.py)、[worker 测试](../../tests/test_worker.py)、[Azure 客户端测试](../../tests/test_azure_sandboxes.py)及涉及原重试／对账权限的 [业务工作流测试](../../tests/test_resource_workflow.py)，不新增测试框架。客户端验证 exact 请求形状，worker 验证名称和调用路径，两者不能相互替代。

建议 Dev 最小覆盖命令（由 Dev 按实际变更选择，**本轮未运行**）：

```powershell
python -m pytest -q -p no:cacheprovider tests\test_api.py tests\test_worker.py tests\test_azure_sandboxes.py tests\test_resource_workflow.py
npm --prefix frontend run build
```

前端没有单元 runner，构建不冒充复制行为验证。Test 在现有 [Web 专项](../../tests/e2e/test_operation_feedback.py)／[Web 回归](../../tests/e2e/test_portal.py)附近增加少量针对性用例，拥有 E2E 资产；Dev 不代替 Test 修改或弱化独立断言。

当前 [E2E fixture](../../tests/e2e/conftest.py)固定获准隔离端口 5189、合成 API 和外网封锁，且证据目录必须新建；README 通用 5173 示例不能直接保证适用。Test 先确认本轮授权服务／端口并为本任务设置唯一 `PORTAL_E2E_EVIDENCE`，不能复用旧证据或擅自解除隔离；剪贴板只向拥有的浏览器上下文授予必要权限，拒绝分支用故障注入，不读用户系统剪贴板。浏览器剪贴板 API 缺失时验证失败反馈，不跳过断言。

真实暂停阈值验证记录启用值 N、实际活动停止时间、观察时钟与服务允许延迟；启用在 N 附近按明确允许偏差进入 Stopped，关闭至少覆盖同一对照窗口并确认 enabled=false。目标环境延迟、GET 是否算活动以及费用／清理权限由获准测试方案预先明确，不编造秒级保证；不能因为不停轮询或窗口太短得出关闭有效。PAT 实际覆盖的单变量实验独立于此交付，无授权不运行。

## 9. 门禁、未验证项与读者检查

| 分类 | 当前结论／动作 |
| --- | --- |
| 必须在设计中明确 | 公共 ID／权限、空值、Labels 原值、关闭请求形状、严格配置、PAT 限制、已有资源及对账兼容已给出，不再询问已确认范围 |
| 开发前门禁 | 双向对应的本地实施请求及限定设计批准已取得，依据见第 13／13.1 节；待手动交 Dev 核对输入并实施，无需再次批准同一范围。lifecycle 及规格试验不是本轮编码前置条件 |
| 可用合成数据完成 | API 权限、剪贴板边界、payload、启动非法输入、排队／重试／失租、旧数据和审计保护，由 Dev／Test 各自留真实证据 |
| 真实环境／发布前 | 标签空格值和完整名称接受／保存；标准开／关 lifecycle 实际效果；目标 Group、身份、安全、费用、维护和恢复范围需专项授权 |
| 不阻塞当前有限实现 | PAT 可覆盖规格／lifecycle 的研究；当前选择省略并明确限制，不等验证而擅自扩大字段 |
| 失败需回角色 | 服务不接受 type 空格或原名称，返回 PM 确认受影响业务值；关闭请求形状技术问题返回 Architect；未批准前不得静默改 AC |

读者自查问题：如何从 environment 找到真实 ID 和正确 Group？无 ID 是否一定失败？第三方／管理员能做什么？四键在哪条路径写入？关暂停时发送什么、哪些值非法？为什么 PAT 不使用部署规格？排队／重试／旧资源何时生效？创建超时与平台回滚怎样避免重复／改变既有资源？各问题的答案分别位于第 3 至 8 节，不需开发猜测。

本轮已做架构自查，未提供独立读者代理能力，**不声称独立读者测试或技术验证通过**。人类审批时可用仅含本设计的独立会话核对上述问题；不是让外部服务接收源码、凭据或运行证据，也不替代独立自然人审批。

## 10. 本轮验证、同步与后续交接

以下验证／评论为首轮 v1.0 记录；v1.1 调查新增的实际检查与同步见第 11.5 节，后续门禁以当前版本为准。

- 已完成：本机需求／工作流／实现／测试静态调查，#2 正文及完整 PM 评论核对，公开 Labels／lifecycle／指定 REST 定义只读核对；本机设计保存。
- 文档检查：Windows 项目根目录 PowerShell 检查设计及 README 存在且非空，38 个本机相对文件路径有效（设计 28、README 10），设计 AC-01 至 AC-08 共 8/8 映射行齐全、无尾随空白；`git diff --check -- README.md` 退出码 0。仅文档检查，不是运行功能或独立测试证据。
- 应用 pytest／构建／浏览器、数据库迁移、真实 Azure 和部署：均未运行；本轮仅设计文档，应用运行验证不适用，不能借旧证据宣称通过。
- Issue 设计待审批评论：`gh issue comment 2 --body-file -` 退出码 0，实际[设计 v1.0 阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2#issuecomment-7186179469)，标识 `7186179469`，写入时间 2026-11-26 16:05:44（UTC+08:00）。使用 MCP `get_comments` 及 `gh issue view` 再读核验 #2 OPEN、评论总数 2、本轮 URL 唯一匹配，版本／AC／验证／待审批及后续条件完整，核验命令退出码 0。未改 Issue 正文或状态，未发布本机详细设计，不提供猜测的 GitHub 文件链接。
- 下一步：先确认第 11 节是否需要把“新建 PAT Copilot 也应用部署暂停策略”纳入需求；需要时由 PM 更新受影响 AC，再由 Architect 修订。无论是否扩展，当前设计 v1.1 的自然人批准、审批来源和本地开发授权仍待取得。
- 获批准且无开发阻塞后，才通过 CLI `/agent SDLCRole_Dev` 递交本设计、需求 v1.0、项目契约、当前目录／分支、实际评论 URL、批准来源及第 9 节执行条件；本轮不自动切换角色或启动 Dev。

## 11. 2026-11-26 21:13：300／1800 秒及 Copilot lifecycle 调查

### 11.1 问题与结论

用户报告当前通过平台建立的 Copilot Sandbox 为 300 秒，并质疑 AC-05／06／07 是否统一。现有 AC 按“标准”与“PAT preset”分支解释并无数值冲突，但先前描述没有把**平台标准默认、Azure 通用默认、实际实例配置及预期覆盖能力**足够突出地区分；只给 PAT 限制提示，也没有实现“让当前实际交付的 Copilot Sandbox 按部署默认暂停”的能力。若这才是期望结果，应修订范围，不能把警示文案当作该能力已经交付。

- 当前平台已实测交付的 PAT Copilot 实例，其 `lifecycle.autoSuspendPolicy.interval` 为 300；[历史测试记录](../aca-copilot-sandbox-test-2026-11-22.md)对多个实例有明确只读核查，不只是门户示例。21:13 用户再次确认这一观察，本轮未重新访问真实实例。
- [Azure 创建指南](https://sandboxes.azure.com/docs/sandboxes/sandboxes)当前通用默认表也列 `auto_suspend_seconds=300`，不是只在 Copilot 模板页出现。
- [创建客户端](../../backend/azure_sandboxes.py)在有 `credential_name` 的 PAT 分支只发送 preset、凭据引用及 labels，worker 虽传 `auto_suspend_seconds`，该值没有进入此分支的 HTTP JSON；没有在创建后调用 lifecycle 修改接口。
- 1800 来自平台标准分支主动发送的 interval。使用 Copilot preset 与省略策略有关，但**不能证明 300 是 preset 独有、固定或不可覆盖**；最合理解释是当前请求没有覆盖，沿用了服务／preset 缺省解析的策略。服务内部具体选择算法未公开，本轮不伪造确切实现原因。
- 300／1800 是空闲自动暂停间隔，不是资源寿命、自动删除时间或 host 连接超时；常驻 host 不足以证明服务认可它一直“活跃”。配置读取不能证明每次正好 300 秒停止，计时触发条件和状态转换仍须实测。

### 11.2 创建时可以指定吗

本轮核对 [2026-09-01-preview 创建契约](https://github.com/Azure/azure-rest-api-specs/blob/main/specification/app/data-plane/ContainerApps/preview/2026-09-01-preview/containerappssandbox.json)：

- 创建操作 `AzureSandboxes_Create` 为 Sandbox Group 的 `/sandboxes` POST。
- `CreateSandboxContent` 同时包含可选 `presetSandboxType`、`credentialRefs` 和 `lifecycle`；本定义没有声明 preset 与 lifecycle 互斥。
- `lifecycle` 引用 `SandboxLifecyclePolicy`，其中 `autoSuspendPolicy` 和 `autoDeletePolicy` **都必需**。interval 是 int32、mode 可取 Memory；不是只增加一个任意秒数字段。

因此**契约提供创建时指定的路径**，候选请求是在现有成功的最简 preset 上只增加：

```json
{
  "lifecycle": {
    "autoSuspendPolicy": {
      "enabled": true,
      "interval": 1800,
      "mode": "Memory"
    },
    "autoDeletePolicy": { "enabled": false }
  }
}
```

上例是追加字段，不是完整创建请求；仍保留 preset／凭据引用／标签，**不要同时追加镜像和 CPU／内存**，以免再次混合变量。历史 HTTP 400 同时涉及镜像、资源、lifecycle，不能据此认定 lifecycle 被拒绝。通用 schema 不排除组合，也不能代替目标区域、API 版本和 GitHubCopilot preset 的真实接受及实际生效验证。

经独立云操作授权后，以最简 preset 为对照，再只增加上述 lifecycle；201 后 GET 核对 enabled、interval、mode 和 autoDeletePolicy，不能只看成功状态码。若显式配置被忽略，也不算覆盖成功；未知创建结果保留原对账，不删除字段盲目重试。

### 11.3 创建后可以调整吗

**Azure 提供明确的独立策略设置路径，并非需要重建 Sandbox。**

- [生命周期指南](https://sandboxes.azure.com/docs/sandboxes/sandbox/lifecycle)明确列出门户中选中 Sandbox → Lifecycle → 设置空闲秒数 → Save。
- 指定 REST 版本提供 `SandboxLifecycleOperations_PostSandboxLifecycle`：

```text
POST https://management.<region>.azuredevcompute.io/subscriptions/<subscriptionId>/resourceGroups/<resourceGroupName>/sandboxGroups/<sandboxGroupName>/sandboxes/<id>/lifecycle?api-version=2026-09-01-preview
```

- 请求 body 直接是 `SandboxLifecyclePolicy`：发送上例中 **lifecycle 对象内部的两项策略**，不是再包一层 `lifecycle`，也不是 ARM PATCH／PUT。契约预期 200 返回 Sandbox；随后仍需 GET 确认实际策略。
- 这是修改指定 Sandbox 的策略，不是修改 Group 默认值，不替換 PAT、镜像、CPU／内存或 environment。服务文档与契约未注明仅标准资源可用，但目标 Copilot preset 的修改效果仍需实测；不能把“存在接口”写成“本平台已经支持／实测通过”。
- 本平台 Azure 客户端、worker 及管理员页面当前均未接入策略修改，现有 stop／resume 和 refresh 也不会完成此事。设置策略是否影响当前空闲计时或要求特定状态，公开依据尚不明确，不能自动恢复停止的实例来试。
- 生命周期策略是完整对象，两项都必须检查，不照搬公开示例中的自动删除开启值；本需求仍要求 Memory 与自动删除关闭。延长空闲间隔会增加可能的运行费用，单独修改真实资源需操作和费用授权。

### 11.4 候选实现及推荐（不是当前已批准设计）

1. **新建时一次设置**：验证 preset + lifecycle 可接受且实际值一致后，PAT 与标准创建都显式使用部署开关／秒数；一次请求，失败面最小。优先验证这一技术路径，不凭此前混合字段 HTTP 400 排除它。
2. **最简 preset 创建后再设置**：若创建组合不被服务支持，可选先保存新 Azure ID，再 POST 该新资源的 lifecycle，GET 核实后才启动 host／进入交付。该独立接口的公开依据明确，但增加部分成功、重启恢复和并发处理，不能作为失败后偷偷启用的回退。
3. **对指定已有资源按需修改**：门户或未来平台显式管理员操作，只在授权后作用于选定 ID，不进行默认值变化后的全量同步。此功能是独立范围，不能凭本轮询问自动加入或直接操作已有资源。

若目标是“部署的暂停配置也控制以后通过平台新建的 Copilot Sandbox”，推荐先授权隔离验证第 1 项，必要时明确选择第 2 项；不建议止步于 AC-07 的限制说明，也不为 lifecycle 改善重建旧资源或放弃当前凭据路径。第 1／2 项是**新资源交付过程**，与“不把默认变化追溯应用到既有资源”可兼容，但会实质改变现有 AC-07，须 PM 确認后修订设计。

采用第 2 项必须补足的风险控制：ID 一旦取得立即持久化，之后策略失败不得重做创建；保存期望策略及阶段，避免重启后拿新全局配置覆盖原意图；超时／结果未知先 GET 对账，不能凭超时重发或误标完成；未确认策略时保留真实资源并明确交付阻塞，不静默保留 300 后称已按 1800 交付；对同一资源串行化修改，阻止旧结果覆盖新意图。新建期间若实例已暂停，按明确授权处理恢复，不在详情读取时唤醒。新增持久化字段／阶段是否必要以及范围由后续正式设计确定，本补充不预先批准迁移。

建议交 PM 的受影响 AC 表述（**提议，未改需求**）：

- AC-05：经选定并验证的路径，对后续新建标准／PAT Copilot 资源应用部署暂停开关／秒数；默认目标 1800、Memory、自动删除关闭，实际策略核实后才视为应用成功。
- AC-06：部署默认变化不追溯修改此前已存在资源；为本次新资源完成交付所需的一次策略设置与旧资源批量调整区分。
- AC-07：尚未验证支持前准确呈现 300 秒实测及实现限制；若采用新的覆盖路径，明确失败／未知时保留资源并阻止伪完成。CPU／内存覆盖单独保留未验证限制，不能因 lifecycle 可调整而声称规格也可调整。

### 11.5 本轮验证和跟踪

- 静态重读现有需求、设计、客户端、worker、历史实测记录及 #2 正文／评论；仅公开 GET 核对创建指南、生命周期指南及指定 REST 创建／修改定义。未通过其他途径访问此前受 SSO 限制的 SDK 仓库，通用 SDK 文档候选地址返回 404，不作为证据。
- Windows 项目根目录运行 `python -m pytest -q -p no:cacheprovider tests\test_azure_sandboxes.py::test_pat_credential_and_sandbox_reference_are_sent_separately tests\test_azure_sandboxes.py::test_create_uses_post_and_does_not_retry_timeout`，退出码 0，**2 passed in 1.50s**。这两个现有模拟 HTTP 测试分别验证 PAT 省略自定义参数、标准请求显式 1800；不是 Azure 创建／策略覆盖／空闲计时的真实验证。
- 本轮没有新建／改策略／恢复真实 Sandbox、读取部署秘密、重启服务、改产品代码或修改需求 AC，也没有取得设计批准或开发授权。当前代码仍含其他任务未提交改动，测试结果仅对应本机运行时工作树。
- 本设计 v1.1 非空，30 个本机相对文件路径检查成功、原 8/8 AC 映射行保留、无尾随空白，PowerShell 检查退出码 0。`gh issue comment 2 --body-file -` 退出码 0，实际[调查阶段评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2#issuecomment-7193139267)，标识 `7193139267`，时间 2026-11-26 21:17:33（UTC+08:00）；MCP `get_comments` 与 `gh issue view` 均读取核验，#2 OPEN、评论总数 3，本轮 URL 唯一匹配，版本／通用默认／修改契约／AC／测试及待确认条件完整，核验退出码 0。
- 下一步是人类确认是否扩展“以后新建 Copilot 也应用部署暂停配置”及隔离验证授权，或保留当前范围。范围变化经 `/agent SDLCRole_PM` 返回确认，不把技术可行性分析当作批准。

## 12. 2026-11-26 22:00：用户确认 preset 字段能力及独立核验

- 实际来源：用户于 22:00:32（UTC+08:00）回复“经过确认，针对 copilot 这个 preset，在 Azure Sandbox 中建立的时候支持传入 lifecycle，不支持传入规格大小；也请验证”。记录为**用户确认的能力输入**，不伪造其测试时间、区域、请求体、实例 ID、响应或独立验证通过。
- 本轮重新只读核对指定预览 REST 定义：`CreateSandboxContent` 同时定义 `presetSandboxType`、`lifecycle`、`resources`；`PresetSandboxType` 包含 `GitHubCopilot`，但 enum 描述和通用创建定义没有列出此 preset 禁用 `resources` 的服务端规则。公开创建指南的规格覆盖示例属于标准创建，不能用于反驳或证明 Copilot preset 的限制。
- 两次针对性公开搜索和 Microsoft Learn 概览未取得明确的 Copilot 字段组合限制来源。搜索中的“从 snapshot 创建不能改变规格”是另一条路径，不能移作 Copilot preset 证据。**因此当前独立核验只到契约层，不能宣布两个服务行为均已实测验证。**
- [当前客户端](../../backend/azure_sandboxes.py)仍对 PAT preset 同时省略 lifecycle 和 resources。本轮不重跑旧的模拟省略测试来冒充新增 lifecycle 的真实验证，也不修改产品代码或测试资产。前轮两个模拟测试只是旧实现基线。

### 12.1 设计影响（待需求修订）

后续建议以“Copilot preset 创建时传 lifecycle、不传 resources／sourcesRef”为主路径，CPU／内存配置仍只作用于标准创建；不能继续把暂停策略与规格限制捆绑为同一能力。保留一次创建及原结果未知对账，不因已支持创建时设置而引入无必要的两阶段补设或自动 fallback。

未显式传 lifecycle 时历史实例为 300，显式传入部署目标 1800 时必须核实实际值；支持传参不等于当前平台已发送、已部署或已经通过计时验收。旧资源仍不追溯修改。PM 需将此能力输入用于受影响 AC-05／07 的范围修订，Architect 再更新正式创建契约；本轮不自行覆盖已批准需求或把用户能力确认写成设计批准。

### 12.2 最小独立验证及授权条件

可先复核用户提供的**脱敏请求与响应**：API 版本／区域、成功请求中完整 lifecycle、返回和随后 GET 的策略；失败对照仅增加合法 `resources.cpu`／`resources.memory`，包含安全的 HTTP 状态及字段相关错误码／脱敏原因。不索取 PAT、token、Authorization header 或凭据正文。只有门户禁用规格输入，不能证明 REST 服务拒绝规格字段。

需要本轮独立发请求时，先明确获准订阅／区域／隔离 Group、既有凭据引用（名称即可）、运行身份及权限、最多两次创建可能的费用、异常资源保留和本轮清理权限：

1. A：`GitHubCopilot` + 同一既有凭据引用 + 唯一测试 Labels + lifecycle（启用、1800、Memory、自动删除关闭），不加 sourcesRef／resources。POST 一次，201 后 GET 比对实际四项策略；记录实际规格作为对照。
2. B：与 A 相同，只增加一组成对且格式合法、与 A 实际值不同的 CPU／内存。只有字段相关的明确拒绝才支持“服务不接受规格覆盖”；单纯 HTTP 400、配额／身份错误、仅门户不可编辑均不足。若返回成功且规格不变，记录为“接受请求但未应用覆盖”；若成功且实际规格改变，应如实报告与确认输入冲突，而不是坚持原结论。
3. 不启动 Copilot host、不新建或轮换凭据、不操作既有 Sandbox。不因预期 B 失败就假定不会产生资源；成功须记录 ID，未知创建结果先对账，不自动重发。只按实际获准范围核查和清理本轮资源，清理失败明确保留。

当前未提供上述独立环境／费用／清理范围，也未提供本次确认的请求／响应证据，真实验证待明确；不是工具执行失败或沙箱拒绝，不能伪造权限拒绝。

### 12.3 本轮检查和同步

本轮已读取 #2 最新评论、工作树及上述公开资料；只维护设计，需求／代码／服务不变。PowerShell 检查设计存在且非空、31 个本机相对路径有效、无尾随空白，退出码 0。`gh issue comment 2 --body-file -` 退出码 0，实际[能力确认／验证待补评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2#issuecomment-7194202317)，标识 `7194202317`，时间 2026-11-26 22:02:54（UTC+08:00）；MCP `get_comments` 及 `gh issue view` 读取核验 #2 OPEN、评论总数 4、本轮 URL 唯一匹配，版本／能力来源／独立核对限制／条件和下一步完整，核验退出码 0。真实创建与资源拒绝对照尚未运行。

## 13. 2026-11-26 22:07：双向对应优先交付范围

- 人类决定来源：本会话用户 22:07:36（UTC+08:00）要求“现在先保留默认的 lifecycle，后续再支持定制 lifecycle；按照当前设计，先完成 environment name 和 sandbox ID 的双向对应实现”。这是实际范围及本地实施请求，不扩大为此前设计全文批准、部署／云创建或 Git 操作授权。
- “保持默认”指保持**当前各创建路径的行为**：PAT 仍不发送 lifecycle，既有实测为 300；标准仍按当前代码发送配置／1800 缺省。不把两条路径统一成 300 或 1800，不新增开关、不改部署输入、规格或镜像。
- 本轮实现：所有者／管理员合法资源响应返回已保存真实 Azure ID；现有详情显示完整 environment 名称和 Azure ID，精确复制及空值／创建未知／复制失败反馈；两条新建路径共同增加 `environment-name=<资源完整原名称>`、`type=copilot cli`，保留原两个平台 Labels，原对账与权限不变。
- 对应 AC：AC-01／02／03 为功能交付；AC-06／08 的旧资源不变、权限／审计及未知结果保护仍必须满足。AC-04 的现有部署入口保持；AC-05 的新增暂停定制后置，AC-07 仅保留当前适用限制，不新增覆盖或规格验证。稳定 AC 不删除／重编号，需求正文变更归 PM，Architect 不覆盖其已确认记录。
- 不包含：已有资源回填标签／重建、外部 environment 注册或改名、lifecycle 定制／修改／真实试验、规格覆盖试验、共享服务重启、部署或真实 Azure 创建。Azure Labels 的服务接受与保存证据仍需独立环境授权，不能把本地 payload 测试称为已在 Azure 生效。
- Dev 输入：本需求 v1.0、本设计 v1.3 第 3／4／6 节及本节范围、#2、目录 `C:\source\copilot_sandbox`、分支 `feat/aca-cloud-deployment`，保留已有 ACA 云部署等无关改动。复用现有模型，无数据库迁移；只实现公共序列化、详情／双语和共同创建 Labels。
- Dev 验证：定向 API 所有者／管理员／第三方及诊断隔离、worker 两条创建路径四键原值、客户端 payload、原二键对账兼容及创建未知不重试；前端构建／翻译键检查不代替复制和 UI 行为验证，后续 Test 独立验证三个详情入口／复制失败／旧资源回归。
- 当前仍是 `SDLCRole_Architect`，不能写产品代码或用代理绕过角色边界；本轮产品实现尚未开始。限定范围批准已取得，见第 13.1 节；手动 `/agent SDLCRole_Dev` 后提交本节交接输入并开始已请求的本地实施，无需再次批准同一设计或重启 lifecycle 能力研究／云试验。
- 本轮只做范围交接记录：PowerShell 核验本设计保存且非空、第 13 节范围存在、无尾随空白，退出码 0；`gh issue comment 2` 退出码 0，[范围交接评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2#issuecomment-7194355153)，标识 `7194355153`，时间 2026-11-26 22:09:22（UTC+08:00），随后 `gh issue view` 核验 #2 OPEN、评论共 5 条、本轮 URL 唯一匹配及范围／未实现状态完整，退出码 0。不将文档和同步记为实现完成。

### 13.1 限定设计批准及 Dev 交接

- 审批人：本会话用户（自然人，不虚构姓名；非编写设计的 Agent）。
- 日期及来源：2026-11-26 22:16:23（UTC+08:00，本会话消息时间）；用户指向本设计并明确回复“批准设计 v1.3 第 13 节限定的双向对应范围”。
- 批准对象与结论：`v1.3` 第 13 节限定范围**已批准**，实施细节按该节引用的第 3／4／6 节执行；本轮仅更新批准和交接元信息，不改变设计行为或提高版本号。不扩大为全文批准，lifecycle 定制、规格覆盖和第 11／12 节云试验仍后置。
- 开发条件：结合第 13 节已有本地实施请求，限定范围的设计批准门禁已满足，当前无必须通过真实云试验才能编码的阻塞。Dev 仍须读取本机需求／设计、#2 最新讨论及既有开发记录，沿用当前目录和分支，保留无关改动；不要求 PM 先重写需求正文才能开始已限定的实现。
- 权限与剩余事项：设计批准不是技术验证、业务接受或环境审批，不授权部署、共享服务重启、真实 Azure 创建／清理、提交／推送或 PR。Dev 完成定向开发验证后交 Test 独立 Web 验证；Azure Labels 接受和保存仍需另行授权核验。
- 交接输入：第 13 节列明的本机文档／AC、#2、工作目录／分支及验证范围，批准来源为本节；通过 `/agent SDLCRole_Dev` 手动切换并提交本地实施指令，不自动启动其他角色。
- 本轮文档检查：批准记录及 README 已保存，均非空；批准时间／原话／限定范围／未实现状态检查成功，41 个本机文件／目录链接有效、无尾随空白，`git diff --check -- README.md` 退出码 0。首轮校验将既有目录链接误限定为文件而失败，修正校验后退出码 0，未修改该目录。产品实现和应用验证未开始，不以文档检查代替功能证据。
- Issue 同步：本轮发现 MCP 仍无写评论工具，沿用已授权 `gh` 等效路径；`gh issue comment 2 --body-file -` 退出码 0，实际[限定设计批准／Dev 交接评论](https://github.com/DevOps-zhuang/copilot_sandbox/issues/2#issuecomment-7194618712)，标识 `7194618712`，写入时间 2026-11-26 22:19:01（UTC+08:00）。MCP `get_comments` 第 2 页、每页 5 条读取本轮评论，随后 `gh issue view` 核验 #2 OPEN、评论共 6 条、本轮 URL 唯一匹配、批准范围及未实现状态完整，核验退出码 0；未改正文、标签或状态。
