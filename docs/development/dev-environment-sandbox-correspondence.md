# Environment 与 Sandbox 对应关系：显示修正和需求分析

## 输入与范围

- 任务：`environment-sandbox-correspondence`；日期：2026-11-26；目录：`C:\source\copilot_sandbox`；分支：`chore/agent-workflow-governance`。
- 来源：用户指出页面交付提示与已验证事实不一致、连接指南指向创建说明，并要求直接修改这些显示；同时希望查看 Azure Sandbox ID、在 Azure 标记 environment，要求先分析双向对应需求。
- Issue：未关联；本任务的 Issue 查重、登记及写入授权尚待确认，远程跟踪未完成。
- 本次仅修改文案和链接；双向对应属于涉及 API 返回权限和外部资源标签的跨层需求，尚未取得设计批准，不修改后端或真实 Azure 资源。
- 文案／链接为局部修正，沿用现有响应字段和国际化，无独立设计必要。历史受控 PAT 成功记录与局限见[测试记录](../aca-copilot-sandbox-test-2026-11-22.md)和 [README](../../README.md)；用户的反馈不等于生产验收。

## 开发清单与结果

| 任务 | 依赖 | 结果 | 验证 |
| --- | --- | --- | --- |
| 更新顶部、交付和激活不可用提示 | 核对现有配置和验证事实 | 中英文区分当前配置与历史受控验证，保留费用和连接确认提示 | 构建和文案键检查 |
| 更新环境使用指南 | 用户提供的目标 URL | 指向 VS Code GitHub environments 使用说明 | 构建、链接检查 |
| 分析双向映射 | 读取资源模型、序列化和创建流程 | 下文列出当前能力与待确认事项 | 静态源码及公开文档核对 |

变更文件：`frontend/src/main.jsx`、`frontend/src/i18n.js`；未更改 API、worker、现有测试或数据库。页面仅根据现有 `activation_available` 和 `pat_activation_available` 展示信息，不改变激活门禁。

## 双向对应分析

- `sandbox_resources` 记录 `environment_name` 和 `azure_sandbox_id`，两者均有唯一约束；后者创建前或结果待核查时可能为空。资源详情展开区已有 Azure Sandbox ID，但普通用户的资源列表序列化未返回它；管理员资源列表才返回。不能将平台资源 `id` 冒充 Azure Sandbox ID。
- Azure 创建请求已经携带 `platform-resource` 和 `platform-operation` 标签；创建结果对账依赖这两个标签、候选 ID 与资源状态。新增标签须保留原字段及原核对逻辑；标签是查找线索，不是所有权证明。
- 建议设计讨论：仅向拥有该资源的申请人和授权管理员返回真实 Azure ID；列表或详情展示 ID，缺失时明确未分配／待核查，不额外调用 Azure。对其他用户继续拒绝访问，并覆盖列表、详情和操作响应的权限一致性。
- 新建 Sandbox 可考虑增加 `type` 和 `environment-name` 标签，值来自资源记录；现有 Azure 客户端将标签放进创建请求，标准和 PAT preset 路径都应验证。用户示例 `type=copilot cli`、带大写与下划线的 environment 名称是否符合当前预览 API 的标签约束尚未证实，不能擅自规范化后假称原名或未经验证地上线。
- Azure 官方[标签与选择器说明](https://sandboxes.azure.com/docs/sandboxes/sandbox/labels)支持创建标签并在门户搜索，但未在该页列出本项目使用的字符／长度限制；本轮未查询真实 Azure 或更改既有 Sandbox。
- 有待确认：ID 面向谁、显示位置及空值文案；标签键值的精确格式及是否包含可识别用户的信息；既有 Sandbox 是否回填、名称变更或删除时如何处理；跨 Group 唯一定位是否还需 Group 上下文；标签写入失败或创建结果未知时的处理。已存在资源不会因为后续仅改创建逻辑而自动获得标签。
- 推荐在确认需求和批准跨层设计后，覆盖授权隔离、空 ID、创建请求、标签兼容性、对账和既有资源兼容；真实 Azure 标签行为须在单独授权的隔离环境验证。

## 验证与状态

- Windows 项目根目录：`npm --prefix frontend run build`，退出码 0，3016 modules transformed；Vite 提示 JS chunk 超过 500 kB。
- Node 使用项目现有 i18n 对中英文各 6 个键检查，共 12 项通过，额外核对中文不再声称端到端尚未验证；`git diff --check` 退出码 0。
- 未运行浏览器 E2E、真实 Azure、部署或业务验收；当前共享服务没有重启，因此运行中页面不会自动反映此源码改动。Test 需独立验证文案、条件分支、语言和链接。

## 2026-11-26 会话范围拆分

- 用户明确要求当前会话只聚焦页面改善；Sandbox／environment 关联、管理员默认规格和 lifecycle 配置转到新会话讨论，不在当前会话实现。
- 当前并非全部写死：标准创建的 CPU、内存和空闲暂停秒数已通过 `AZURE_SANDBOX_CPU`、`AZURE_SANDBOX_MEMORY`、`AZURE_SANDBOX_IDLE_SECONDS` 提供进程环境配置，见 [Compose](../../compose.worker.yaml)。这不等于已有管理员页面配置能力。
- PAT preset 路径目前不发送这些规格／生命周期字段，沿用 Azure preset 默认设置；需在新会话核实可覆盖范围与实际效果，不能仅增加表单便宣称设置生效。
- 新会话建议由 `SDLCRole_PM` 先讨论：双向标识、标签和权限；管理员默认 CPU／内存／lifecycle；配置保存、校验、生效范围和审计；新建与已有资源的区别。需求确认和适用设计批准前不进入开发。
- 新会话需重新确认 Issue 授权、工作树资产边界和并行开发策略；本次“新开会话”请求不授予远程写入、分支切换或真实云操作权限。

## 2026-11-26 11:08 运行页面与激活异常核对

- 用户换账号后看不到 PAT 输入，显示设备授权且无法激活，同时仍显示旧交付提示。本轮仅只读诊断，没有修改配置、重启容器或发起激活。
- `docker inspect` 仅提取非敏感开关、创建时间和 Compose 文件标识：当前 `copilot_sandbox-api-1` 的 `APPROVAL_ONLY=true`、`PAT_ACTIVATION_AVAILABLE=false`，配置来自 `compose.local-http.yaml`，创建于 UTC 2026-11-26 01:51:34。因此当前服务是仅审批模式；返回给前端的 PAT 可用标志为 false，不是按登录账号单独设置的开关。
- Web 容器创建于 UTC 2026-11-23 08:45:16。直接读取 `http://127.0.0.1:8080` 的静态入口和引用制品 `/assets/index-DH7UypJY.js`：仍包含旧交付和旧激活不可用文案，不含本机新版交付文案。确认正在提供旧前端，不能靠源码构建成功宣称部署已更新。
- 当前 UI 在 PAT 不可用时使用 Device Login 分支和“设备授权状态”标签；后端正式 Device Flow 门禁仍关闭。该展示不能证明此账号必须走设备授权，或设备授权实际可用。
- 根因分开：PAT 入口缺失是当前 API 激活配置关闭；旧提示是旧 Web 制品未更新。现有证据不支持将其归因于换账号，也不证明当前新账号的 PAT／Azure 权限已验证。
- 待办：由获准执行者确认目标服务和既有 worker 待执行任务，再决定更新 Web 制品及是否恢复已获准的 PAT 部署配置。两项操作分别需要服务操作许可；恢复 PAT 会开放真实 Azure 请求和潜在费用，不自动执行。无需用户向聊天提供 PAT 或其他凭据。

## 2026-11-26 12:32 新会话 PM 范围确认

- 用户确认所有者及管理员可在详情查看／复制真实 Azure ID，新资源增加 environment／类型标签；保留 `.env` 部署入口，不新增管理员配置页面；自动暂停仅开放开关和秒数，保持 `Memory`、自动删除关闭；不修改已有 Sandbox，PAT 未验证的规格／lifecycle 覆盖明确说明限制。
- 正式需求与完整确认状态见[需求 `v0.1`](../requirements/req-environment-sandbox-correspondence.md)。此前页面修正及运行诊断保留为历史，不冒充本轮关联／配置功能已实现。
- 本任务已获仓库 Issue 查重、登记及阶段评论授权；MCP 两组搜索及开放／关闭 Issue 列表均无候选，但未发现创建／评论工具，尚未登记和关联。不擅自改用 `gh`，不写入虚构编号。
- Copilot preset 的规格当前由 Azure 决定，因为平台省略 `resources`；公开契约未证明模板固定大小，也未保证覆盖生效。实际覆盖为设计验证跟进，真实 Azure 试验需另行授权。
- 本轮仅 PM 文档整理，未改产品代码、部署文件或真实资源；下一角色为 `SDLCRole_Architect`，完整 AC 与标签格式待核对，设计／开发／环境批准仍需分别取得。

## 2026-11-26 12:45 Labels 术语补充

- 用户截图明确对应 Sandbox 门户的 `Labels (optional)`，不是 Azure ARM Tags；填写示例为 `environment-name=k`、`type=copilot cli`。
- [需求 `v0.2`](../requirements/req-environment-sandbox-correspondence.md) 已记录 Labels 对应 REST `labels`，environment 值使用资源的完整原名称，而非固定示例 `k`。
- 截图只说明门户填写方式，不作为保存成功、服务端兼容或 API 创建成功的证据；未改只读附件、产品代码或云资源。完整 AC 待确认，Issue 登记／评论仍因 MCP 写工具缺失未完成。
