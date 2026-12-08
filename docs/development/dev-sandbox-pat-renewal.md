# 已激活 Sandbox 更新 PAT：开发记录

- 任务：sandbox-pat-renewal；Issue：[#4](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4)。
- 目录：`C:\source\copilot_sandbox`；分支：`feat/sandbox-pat-renewal`；基线：`fcec947` 加本轮未提交变更。
- 版本：v0.3；角色：SDLCRole_Dev；状态：18:07 新建 30 分钟策略补充已实现并完成本地开发验证；18:02 用户要求直接 CLI 检查，替换原协议式探针仍未完成，不能沿用 v0.2 的整体完成结论。
- 输入：需求 v0.7 第 12 节简单补充、PAT 设计 v0.3、README、四角色规范、Issue 正文与最新阶段评论。
- 人类批准：2026-12-04 17:45:57（UTC+08:00）用户接受精简方案并明确授权实施；真实输入与验收等用户回来后完成。保留现有任务分支，不提交、推送、部署或操作共享服务。
- 原有改动：本任务需求、设计和离线证据；产品代码无既有未提交修改。

## 实施清单

| 任务/文件 | 前置 | 预期与 AC | 验证 |
| --- | --- | --- | --- |
| models、0005 迁移、service | 无 | 历史激活资格、原名更新 CAS、应用/验证分别记账（AC-01/03/04/06） | 合成数据库及迁移 |
| app、Azure 客户端 | 上项 | owner-only/CSRF、存在性与绑定预检、单次 PUT、秘密保护、未知不重试（AC-01/02/03/07） | API/HTTP 测试 |
| worker、模型列表探针 | 上两项 | 原实例 Ready 轮询、必要 Memory resume、无生成的模型列表检查（AC-03/05/06/08） | 合成远端与 worker 测试 |
| main.jsx、i18n | 接口契约 | 个人按钮、独立密码弹窗、进度与失败、关闭清空（AC-01/02/04/06） | 现有前端 build；Web 交独立 Test |
| 配置、README、交付记录 | 实现 | 门禁默认关闭、迁移与真实验收边界 | 配置/文档核对 |
| 客户端公共 lifecycle payload、HTTP 测试、i18n、README | 18:07:28 明确实施授权 | 新建 PAT 默认 1800/Memory/不自动删除，旧资源与规格不变（AC-09） | 默认/显式间隔请求断言、标准创建回归、前端 build |

模型列表技术路径调查：GitHub 官方 `copilot-sdk` 的 Python 客户端通过新 CLI stdio JSON-RPC `auth.getStatus`、`models.list` 获取模型，不需要创建会话或发送提示。拟仅实现该只读适配，并有界结束本轮 CLI；旧 CLI 不支持时明确失败，不使用静态列表或聊天替代。目标镜像兼容性与实际 ADC 轮换仍须用户输入后验证。

## 已实现内容

- `backend/models.py`、`migrations/versions/0005_pat_renewal.py`：新增历史激活时间、凭据应用与模型检查状态/时间五项元数据，不存 PAT；只从原 PAT 引用与 host 成功审计回填历史资格，不伪造上次模型检查通过。
- `backend/service.py`：独立 `update_pat` CAS 与完成回写，保持原 ID/引用；拒绝未激活、删除、冲突、待对账与平台记录共享引用；旧 PAT 状态不影响已证明的历史资格。API 中断满十分钟后 worker 只标未知，不重新 PUT。
- `backend/app.py`：owner-only/CSRF/no-store 的 POST/GET `/api/v1/resources/<id>/pat`；提交前核对 Azure ID、平台关联标签、唯一引用及凭据存在；原名调用已有 PUT。明确失败可重新输入，写入未知阻止盲目重试；管理员不能代更新。列表/详情只读，不调用 Azure。
- `backend/worker.py`：独立凭据 Creating/Pending/Provisioning/Ready 轮询；更新已应用与检查结果分别记录；原实例停止时才为检查按既有 Memory resume，运行中不 stop/restart；失败保留已应用事实，不改原 ID/文件/策略，不复用首次 create。
- `backend/copilot_model_probe.py`、`backend/sandbox_host.py`：官方 SDK 所用只读模型列表协议适配；新临时上下文、新 CLI，禁用自动更新、用户指令与 builtin MCP，无聊天 session/prompt；有界执行并清理本轮进程，只输出固定结果。错误优先于残留列表，空列表/不兼容不得成功；不替换已有 host。
- `frontend/src/main.jsx`、`i18n.js`：仅个人资源行显示按钮；独立密码弹窗与账号/费用/中断告知、原 ID 展示、创建 PAT 指引；提交/关闭/导航/退出清空秘密；状态读取失败也清空并阻止提交。复用资源锁和未知结果跟踪，关闭后可重入查看；应用和检查结果分别显示。管理员无代更新/通用重试入口，旧 API 明确显示不兼容。
- `.env.example`、`compose.shared.yaml`、`compose.pat-local.yaml`、`README.md`：新增默认关闭的 `PAT_RENEWAL_AVAILABLE`、受现有 PAT/审批门禁约束、迁移与 API/worker 匹配要求及真实环境限制。没有改共享 `.env` 或运行服务。

## 开发验证与失败记录

使用本 session 已有私有 venv，不改共享 Python；依赖清单未变。最终命令在仓库根执行：

```powershell
& 'C:\Users\junqianz\.copilot\session-state\84651057-dea8-42b2-a37d-7fce5f215dec\files\pat-renewal-venv\Scripts\python.exe' -m pytest -q -ra -p no:cacheprovider tests\test_api.py tests\test_service.py tests\test_worker.py tests\test_host_process.py tests\test_migrations.py tests\test_azure_sandboxes.py
npm --prefix frontend run build
```

- 最终后端：退出 0，**268 passed，9 skipped，9 warnings，45.24s**。原始输出：[backend-tests-final.txt](../evidence/sandbox-pat-renewal/20261204-development/backend-tests-final.txt)。8 项旧 POSIX 场景因 Windows 跳过，1 项 MySQL 专用迁移测试因未提供独占测试库跳过，均不是通过；Alembic 配置弃用警告保留。使用合成 HTTP/CLI 与临时 SQLite，不是 ADC/GitHub 实测。
- 前一轮 267 passed 的输出另留 `backend-tests.txt`，不冒充最终内容。最初 257 passed 为本轮中间状态，未重复计入最终结果。
- 新增/扩展测试覆盖原名 PUT、运行/停止及历史过期资格、CSRF/owner/管理员拒绝、引用不符/共享/不存在、格式和秘密不持久化、写入未知与确定失败、冲突与 stale CAS、Creating 等待/API 中断、仅必要 resume、applied+failed/unknown、协议鉴权/空值/错误回退列表、迁移回填及 host 成功后才记录历史资格。没有删除或弱化原有断言。
- 首次前端 build 退出 1：本地缺 `vite`（该失败仅在此准确摘要，不伪装成完整原始日志）。实际缺失后才运行 `npm --prefix frontend ci --no-audit --no-fund`，按既有锁文件恢复本项目依赖，未加包、未改依赖清单或共享全局环境。
- 最终前端 build 退出 0（11.47s）；原始输出：[frontend-build.txt](../evidence/sandbox-pat-renewal/20261204-development/frontend-build.txt)。保留大于 500kB bundle 警告，不为本需求扩大打包重构。项目无前端单元测试 runner，不虚构单元测试通过。
- `git diff --check` 已运行退出 0；最终代码/测试/配置内容哈希留 `code-manifest.txt`，以未提交工作树为实际内容，不用 HEAD 冒充最新代码。

## 交接、风险与下一步

- 本地保存与构建不代表已更新正在运行的网站。没有迁移共享/实际数据库、重启或部署 API/worker，没有真实 ADC PUT/Copilot 请求、提交或推送；用户回来后自行在网页安全输入新 PAT，不在聊天中接收秘密。
- 部署/启用另需适用环境权限：备份和迁移、匹配的新 API/worker、开启 `PAT_RENEWAL_AVAILABLE`，不能让旧 worker 消费新任务。当前开关保持默认关闭，不擅自影响共享服务。
- 官方 SDK 协议形态已核对，目标镜像的 CLI headless/Python 兼容性、真实鉴权及轮换后模型列表效果仍未验证；不兼容必须明确报检查失败，不声称更新自动生效。平台原有 PoC 身份/Group 隔离限制仍存在，不能宣称生产就绪。
- 待手动交 `SDLCRole_Test`：先重建后端门禁，再维护/执行个人资源按钮、弹窗清空/重入、状态失败/未知、管理员边界与中英文的 Web 专项及既有回归；不自动启动角色、不改其 `tests/e2e` 资产。用户真实输入后的业务验证、客户端连接与发布批准分别留证。
- 开发开始同步：[评论 7407823734](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7407823734)；交接前已读取全部 7 条当时评论，完成同步：[评论 7408143429](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7408143429)，MCP 返回 ID `7408143429`。仅追加评论，未覆盖正文或修改标签/状态。

## 18:07 关联补充：新建默认空闲 30 分钟

- 人类确认及简单任务依据见需求 v0.7 第 12 节；沿用当前任务分支，保留所有既有 PAT 产品/测试改动；无新迁移/权限/远程操作。
- `backend/azure_sandboxes.py`：现有 lifecycle 构造移至共用 payload，PAT 分支也携带 interval（默认 1800）、Memory 和禁用自动删除；仍不带 sourcesRef/resources，标准创建字段不变。不增加创建后第二次写入或自动 fallback。
- `tests/test_azure_sandboxes.py`：已有 PAT 凭据/实例请求隔离测试参数化为默认间隔与显式 900 秒，完整断言 lifecycle 及无镜像/规格/明文 PAT；保留原标准请求与未知结果断言。
- `frontend/src/i18n.js`、`README.md`、`docs/design.md`：同步默认 30 分钟及部署覆盖、旧资源不变、CPU/镜像不覆盖、Azure GET 实值待验证的中英文说明；历史设计/云端证据保留，不覆写成新策略已通过。
- 本轮后端命令：同一私有 venv `python -m pytest -q -ra -p no:cacheprovider tests\test_azure_sandboxes.py tests\test_worker.py`，退出 0，**106 passed、1 skipped，19.18s**；跳过为既有 POSIX 场景在 Windows 不适用。输出 `docs/evidence/sandbox-pat-renewal/20261204-development/lifecycle-tests.txt`。这是 fake HTTP、合成 CLI/临时数据库，不代表真实创建或 30 分钟计时验收。
- 本轮 `npm --prefix frontend run build` 退出 0，10.57s；保留既有 bundle 大小警告，原始输出 `lifecycle-frontend-build.txt`。没有安装新包或改清单，没有新的应用迁移或服务启动；无前端单测 runner，不虚构 Web 验证。
- 本次内容清单已保存为 `lifecycle-code-manifest.txt`，`git diff --check` 退出 0；上一轮 `code-manifest.txt` 仅代表其当时快照。v0.2 的 268 passed/build 是上一轮记录，不冒充本次结果。
- 当前模型列表检查仍是原协议实现，18:02 的直接 CLI 要求待后续处理；本轮只完成用户最新批准的生命周期补充。实际 Azure 接受/保存、独立 Test、部署均未完成，没有操作已有实例或共享服务。
- 本轮范围/实施同步：[评论 7408315049](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7408315049)，返回 ID `7408315049`；验证完成同步：[评论 7408395570](https://github.com/DevOps-zhuang/copilot_sandbox/issues/4#issuecomment-7408395570)，MCP 返回 ID `7408395570`。同步前已核对最新阶段评论，仅追加评论，未修改正文、标签或状态。
