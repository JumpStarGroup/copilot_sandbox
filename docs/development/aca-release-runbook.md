# ACA 测试环境发布：约定与标准操作手册

- 适用范围：已有 ACA 测试环境的日常发布入口，即 [`aca-release.yml`](../../.github/workflows/aca-release.yml) 固定调用 [`aca-release-trusted.yml`](../../.github/workflows/aca-release-trusted.yml)。一次性 bootstrap 流程已退役，不在本文范围。
- 基线（2026-12-24）：发布逻辑 `T=529a6f9d786112495f22fb785163a6c32c5df62f`，Entra 联合凭据 `aca-test-release`；最近一次成功发布为 v0.1.13（候选 `a37f4f5`）。
- 原则：发布逻辑（受信代码）和被发布的应用（候选 commit）可以不是同一版本，只要遵守第 1 节的约定。普通业务发布不需要改动发布逻辑；只有约定变化或发布逻辑本身需要修改时，才执行第 3 节的流程。
- **角色与权限**：Azure 操作只由 GitHub Actions 的发布身份执行。团队按权限分为两类：
  - **App 团队**：负责业务代码开发，只有 GitHub 权限，开发机**不需要也不应有 Azure 权限**，不在本机运行 `az`。
  - **Infra 团队**（发布维护者）：有目标环境的 Azure 只读权限，负责只读预演、发布后在 Azure 读回结果，以及第 3 节的发布逻辑更新；其中有 Entra 应用管理权限的成员（平台管理员）负责修改联合凭据。

  | 角色 | 需要的权限 | 适用章节 |
  | --- | --- | --- |
  | App 团队（业务开发） | GitHub 仓库读写（PR） | 第 1 节约定、第 1.8 节“是否需要发布”、第 2 节创建 Release |
  | `aca-test` 审批人 | GitHub Environment reviewer | 第 2 节审批 |
  | Infra 团队（发布维护者） | GitHub，另需 Azure 只读权限（本机 `az`） | **第 4 节只读预演（仅限 Infra 团队）**、发布后在 Azure 读回、第 3 节整体执行 |
  | Infra 团队中的 Entra／平台管理员 | Entra 应用管理权限 | 第 3 节第 2 步、第 8 步 |

  第 2 节的只读预演是推荐项而不是必需项：App 团队没有 Azure 权限，跳过即可，由 Actions 在审批后执行同样的检查，不满足时在第一次写入前停止。

## 1. 发布逻辑与 Release／候选 commit 之间的约定

“谁检查”一栏列出强制检查的位置：`gate` 指 [`release_gate.py`](../../scripts/azure/release_gate.py)，`release` 指 [`aca_release.py`](../../scripts/azure/aca_release.py)，`预演` 指只读预演脚本 [`aca_release_rehearsal.py`](../../scripts/azure/aca_release_rehearsal.py)。

### 1.1 Release 与 GitHub

| 约定 | 谁检查／失败错误码 |
| --- | --- |
| Tag 为 `vMAJOR.MINOR.PATCH`；必须是正式发布的 Release（非草稿、非预发布）；仓库启用不可变 Release | gate：`not_a_formal_release`、`release_changed_or_mutable` |
| 说明包含非空的 `## Features`、`## Fixes`、`## Migration and downtime` 三段；最后一段恰好一行 `Mode: rolling\|maintenance` 和一行 `Schema: <源> -> <目标>`；`maintenance` 还需要一行 `Window: <UTC>Z to <UTC>Z` | gate：`release_notes_incomplete`、`cutover_details_missing`、`maintenance_window_required`；schema 变化而模式为 `rolling` 时报 `migration_requires_maintenance` |
| Tag 指向的 commit 等于本次运行的 commit，且在受保护的 `main` 上 | gate：`tag_commit_mismatch`、`candidate_not_on_protected_main` |
| 候选 commit 在 `main` 上有成功的 `aca-release-ci.yml` push 运行，且其中 `Backend checks`、`Web build` 两个 job 成功（**改 CI 文件名或这两个 job 名都会阻断发布**） | gate：`main_ci_missing`、`main_ci_not_successful`、`main_ci_job_not_successful` |
| 版本号大于上次发布的版本；候选 commit 是上次发布 commit 的后代 | release：`stale_release`、`stale_release_commit` |
| `aca-test` 环境：恰好一条具名审批规则、禁止自批、禁止管理员绕过、只允许 `v*` Tag；审批人不是发起人；`maintenance` 模式或重跑时，审批评论必须填 `approve <run>/<attempt>` | gate：`environment_protection_missing`、`environment_tag_policy_missing`、`independent_approval_not_proven` |

### 1.2 信任链

| 约定 | 谁检查／失败错误码 |
| --- | --- |
| 入口文件中 `uses: …/aca-release-trusted.yml@<T>` 的完整 SHA、Entra 联合凭据 subject 末尾的 SHA、`aca-test` 的 Secret `ACA_RELEASE_OIDC_SUBJECT`，三处一致 | Entra 拒绝换取令牌；release：`oidc_claim_mismatch`；预演：caller pin、Entra federated credential |
| subject 格式：`repo:JumpStarGroup@<组织ID>/copilot_sandbox@<仓库ID>:environment:aca-test:event_name:release:job_workflow_ref:JumpStarGroup/copilot_sandbox/.github/workflows/aca-release-trusted.yml@<T>` | 同上 |
| `T` 在受保护的 `main` 上，并有成功的 main push CI | 预演 |

### 1.3 候选源码与构建

| 约定 | 谁检查／失败错误码 |
| --- | --- |
| 构建上下文只取 `backend`、`migrations`、`alembic.ini`、`requirements.txt`、`frontend`、`infra/aca-release-gate.sql`；其中不能含 `.env*`、`.git`、`.npmrc`、`node_modules`、`certs`、`*.pem`、`*.key` | release：`invalid_build_context_entry`；预演 |
| 镜像由 `backend/Dockerfile`、`frontend/Dockerfile.aca` 构建，平台为 `linux/amd64`，推送到 `sandbox-backend`、`sandbox-web` 仓库；api、worker、keepalive 和迁移 Job 共用同一个 backend 镜像 | release：`invalid_registry_platform`；预演：Dockerfiles present |

### 1.4 迁移 Job 接口（发布逻辑 ↔ backend 镜像）

| 约定 | 谁检查／失败错误码 |
| --- | --- |
| 命令为 `python -m backend.cloud_release <action> <correlation> <sha> [expected]`，`action` 至少支持 `inspect/drain/fence/upgrade/reopen`；`correlation` 格式为 `<run>-<attempt>-<action>[n]` | 预演：migration CLI actions；运行时 Job 失败 |
| 读取环境变量 `DATABASE_URL`（取自 Secret `migration-database-url`）、`DATABASE_TLS_REQUIRED=true`、`MYSQL_HOST` | release：`unsafe_migration_container` |
| 标准输出恰好一行 `ACA_RELEASE {json}`，字段为 `action/correlation/source/target/result/gate`；`gate` 取值 `open/draining/fenced` | release：`migration_evidence_invalid`、`migration_evidence_conflict` |
| Alembic 只有一个 head；门禁表 `aca_release_gate`／`aca_release_inflight` 协议 2 | 镜像内检查：`invalid_schema_heads`；预演：Alembic heads |
| Job 本身：手动触发、重试 0 次、超时 ≤600 秒、并行度 1、只挂 `migration-database-url` 一个 Secret、拉取镜像用用户分配身份；运行前没有在途执行 | release：`unsafe_migration_job`、`migration_job_in_flight_or_unknown` |

### 1.5 App 运行时（发布只替换镜像，其他配置原样保留）

| 约定 | 谁检查／失败错误码 |
| --- | --- |
| 四个 App 名称固定；每个 App 只有一个容器，容器名为 `api/worker/keepalive/web`；`activeRevisionsMode=Single` | release：`<app>_topology_changed` |
| 启动命令写在 App 模板里，不在镜像里：api、worker 为 `python -m backend.cloud_first api\|worker`，keepalive 为 `python -m backend.keepalive`。**候选不能删除或改名这些模块** | 预演：App entrypoints |
| api、worker、keepalive 设置 `ACA_RELEASE_GATE_REQUIRED=true`；三处 `CONDITIONAL_KEEPALIVE_ENABLED` 取值一致且只能是 `true` 或 `false` | release：`<app>_release_configuration_missing`、`keepalive_configuration_mismatch` |
| worker、keepalive：没有 ingress，最少 1 个副本，在 `:8081/readyz` 有 Startup 和 Readiness 探针；api：内部 ingress，探针为 `/api/health`；web：外部 ingress、不允许 HTTP、最大副本数大于最小副本数 | release：`<app>_readiness_probe_missing`、`<app>_topology_changed` |
| 首页返回 200；`/api/health` 返回 `status=ok`、`database=ok`（**MySQL 停机时会在这里失败**） | release：`api_or_database_unhealthy` |
| **应用如果需要新的环境变量、Secret、命令、探针或 App，日常发布不会配置**，必须在发布之前作为单独获批的配置变更完成（例如本次的 `WECHAT_QR_KEY`） | 无自动检查，发布前人工确认 |

### 1.6 Azure 发布状态

| 约定 | 谁检查／失败错误码 |
| --- | --- |
| web App 的标签 `release-checkpoint` 格式为 `2\|stage\|tag\|release\|sha\|run\|manifest_attempt\|attempt[\|digest…]`；必须是 `verified` 或 `closed` 状态才能开始新的发布 | release：`checkpoint_missing_or_invalid`、`reconciliation_required` |
| 上次 `verified` 的镜像 digest 等于四个 App 的当前镜像（发布外不能换镜像） | release：`<app>_baseline_changed` |
| ACR 关闭管理员账号 | release：`registry_target_mismatch` |

### 1.7 改动分类

| 应用改动 | 需要做什么 |
| --- | --- |
| 业务代码、前端、依赖、测试 | 直接发 Release（`rolling`） |
| 新增 Alembic 迁移 | 发 Release（`maintenance`，填写 `Schema` 和 `Window`）；预演会给出建议的这几行 |
| 新增环境变量、Secret、App 配置 | 先单独获批修改 ACA 配置，再发 Release |
| 改 Dockerfile 路径、构建目录、迁移 CLI、启动模块、探针、CI 文件名或 job 名，或新增 App | **先改发布逻辑**（第 3 节），或者让候选保持兼容 |
| 发布逻辑本身有 bug 或需要新功能；Azure／GitHub 平台变化（API 版本、返回格式、Actions 运行时版本等） | 第 3 节 |

### 1.8 是否需要发布：按“镜像打包范围”判断

发布的唯一作用是把新镜像部署到四个 App。镜像只由下面这些路径构建（见 `aca_release.py` 的 `archive_context`、`backend/Dockerfile`、`frontend/Dockerfile.aca`）：

| 打包范围 | 进入哪个镜像 |
| --- | --- |
| `backend/`、`migrations/`、`alembic.ini`、`requirements.txt`、`infra/aca-release-gate.sql` | backend 镜像（api、worker、keepalive、迁移 Job 共用） |
| `frontend/`（含 `nginx.aca.conf.template`、`package.json`／`package-lock.json`） | web 镜像 |

**判断方法**（只需要 GitHub 权限，不需要 Azure）：比较“上次成功发布的 commit”和“当前 main”在打包范围内有没有差异。上次成功发布的 commit 就是发布入口 `aca-release.yml` 最近一次成功运行的 `headSha`（即该 Release Tag 指向的 commit）。

```powershell
$last = gh run list -R JumpStarGroup/copilot_sandbox --workflow aca-release.yml --status success --limit 1 --json headSha --jq '.[0].headSha'
git fetch origin main
git diff --stat $last origin/main -- backend migrations alembic.ini requirements.txt frontend infra/aca-release-gate.sql
```

网页方式：打开仓库 **Actions → 左侧发布入口 workflow**，筛选 `success`，最上面一条的 Tag／commit 即上次成功发布；再在 PR 或 `compare/<该Tag>...main` 页面查看改动文件是否落在打包范围内。

- **输出为空**：线上镜像已包含 main 上全部应用代码，**不需要发布**。合入 main 即完成。
- **有输出**：需要发 Release 才能生效；可以立即发，也可以攒到下一次一起发。

说明：
- 从 v0.1.13 起，发布入口只走日常发布，每次成功运行都对应一次完整部署并在 Azure 写入 `verified`。更早的 bootstrap 运行（如 v0.1.12 收尾）成功但没有部署新镜像，不能作为依据。
- 权威记录在 Azure：web App 标签 `release-checkpoint` 的第 5 段。Infra 团队可以用 `az` 读回核对；两者不一致说明有发布外的变更，发布本身也会以 `<app>_baseline_changed` 停止。App 团队不需要做这一步。

**只改打包范围以外的文件，不需要发布**。常见情况：

| 改动 | 为什么不需要发布 | 注意 |
| --- | --- | --- |
| `docs/`、`README.md`、其他 Markdown | 不进镜像 | 无 |
| `tests/`（含 `tests/e2e`） | 不进镜像，`.dockerignore` 也排除 `tests` | 仍须通过 CI，否则以后的候选无法发布 |
| `scripts/azure/aca_release_rehearsal.py` 等本机工具 | 只在本机运行，不进镜像 | 预演脚本仅供 Infra 团队使用（第 4 节） |
| `compose*.yaml`、`.env.example`、本机启动脚本 | 只用于本机或容器化本地部署 | 无 |
| `infra/*.bicep` 及首发脚本 | 日常发布不使用 | 修改已有环境须另行获批，不能靠发布生效 |
| `.github/workflows/aca-release-ci.yml` | 不进镜像 | 文件名和 `Backend checks`、`Web build` 两个 job 名属于第 1.1 节约定，**不能改名** |
| 受信发布逻辑：`aca-release-trusted.yml`、`scripts/azure/aca_release.py`、`release_gate.py` | 不进镜像；而且入口固定 SHA，合入后**也不会自动生效** | 要生效须走第 3 节 |
| 入口 `.github/workflows/aca-release.yml` | 不进镜像 | 只能按第 3 节第 4 步修改 |

**反过来，以下改动即使不改业务行为，也会进入镜像，生效需要发布**：`backend/`、`frontend/` 下的任何文件（包括注释、README），以及 `requirements.txt`、`package-lock.json` 的依赖变化。另外，打包范围外但会影响线上的配置（ACA 环境变量、Secret、App 配置），既不进镜像也不能靠发布生效，须按第 1.5 节单独获批修改。

**说明**：现有发布机制不会自动跳过“无变化”的发布。只要发正式 Release，两个镜像都会重新构建，四个 App 都会生成新 revision 并重启；即使打包内容相同，由于基础镜像 `python:3.12-slim`、`node:22-alpine` 未固定 digest，镜像也可能不同。因此“是否需要发布”须在发布前按本节人工判断。

## 2. 日常发布（发布逻辑不变）

0. 按第 1.8 节判断是否需要发布；打包范围内没有差异时不发 Release。
1. 候选已合入 `main`，main push CI 成功。
2. **只读预演**（推荐，耗时约 1 分钟；**仅由 Infra 团队执行**，需要 Azure 只读权限），命令见第 4 节。必须全部 PASS，并采用输出中建议的 `Mode`／`Schema` 行。App 团队不运行预演：`Mode`／`Schema` 按第 1.1 节自行填写（未新增 Alembic 迁移时为 `rolling` 且前后 revision 相同），或请 Infra 团队代为预演；Actions 审批后会做同样的检查。
3. 创建正式 Release，说明按第 1.1 节的模板填写，Tag 指向候选 commit。
4. 请非发起人在 `aca-test` 审批；`maintenance` 模式需在审批评论中填写 Actions 摘要给出的 `approve <run>/<attempt>`。
5. 运行成功后确认结果：所有人都可在 Actions 运行摘要中看到四个 App 的镜像 digest／revision、数据库迁移结果、首页和 `/api/health` 是否通过；Infra 团队可另在 Azure 读回 `release-checkpoint=verified|<tag>`。失败或结果未知时按 README「失败后恢复」处理，**不要直接重跑**。

## 3. 标准流程：更新发布逻辑 T

本节由 **Infra 团队**执行（第 2、8 步需要其中的 Entra／平台管理员）。App 团队可以提交发布逻辑的代码 PR，但不执行本节的 Azure、Entra 和预演步骤。

以下 `T_old` 是当前固定的 SHA，`T_new` 是新的发布逻辑 SHA。

0. **准备**：确认这次确实需要改发布逻辑（见第 1.7 节）；整个变更期间冻结发布，不创建新的 Release。确认没有待审批或运行中的 release 运行：`gh run list --event release --limit 5`。
1. **合入发布逻辑**：发布逻辑 PR 只改受信文件（`aca-release-trusted.yml`、`scripts/azure/aca_release.py`、`release_gate.py` 及其测试），**不改入口文件**；经独立审核后合入。`T_new` 取合入后 `main` 上包含这些改动的 commit（建议直接用合并后的 main HEAD），并确认它的 main push CI 成功。
   - 可选的提前预演：`--trusted-sha T_new`。此时 caller pin 一项必然失败，因为入口还没改，其余检查结果仍有参考价值。
2. **改 Entra 联合凭据**（需要 Entra 管理会话；公司条件访问策略可能要求交互式认证）：**新增**一条凭据，例如名为 `aca-test-release-<T_new 前 7 位>`，subject 按第 1.2 节格式填写 `T_new`。issuer 为 `https://token.actions.githubusercontent.com`，audience 为 `api://AzureADTokenExchange`。暂时**保留**旧凭据，方便回退。
   ```powershell
   az ad app federated-credential create --id <github-aca-test-bootstrap 的 appId> --parameters "@fic.json"
   az ad app federated-credential list --id <appId> -o table   # 读回 subject
   ```
3. **改 GitHub Secret**：用 `--body` 写入，避免管道附带换行。从这一步到第 5 步入口 PR 合入期间，误发的 Release 会因 `oidc_claim_mismatch` 安全失败，不会写入 Azure，但仍应保持冻结。
   ```powershell
   gh secret set ACA_RELEASE_OIDC_SUBJECT -R JumpStarGroup/copilot_sandbox -e aca-test --body "<新 subject>"
   ```
4. **提 PR 改入口 SHA**：只把 `aca-release.yml` 中的 `T_old` 换成 `T_new`，内容必须和 [`aca-release.yml.example`](../../.github/workflows/aca-release.yml.example) 只差 SHA 这一处。
5. **审核并合入入口 PR**：由非作者的独立 reviewer 批准并合入。合入后的 main HEAD 就是候选 `C`，必须等 `C` 的 main push CI（`Backend checks`、`Web build`）成功。**PR 未合入或 CI 未成功时，不进入第 6 步。**
6. **合入后只读预演**：仅在第 5 步完成后运行 `--trusted-sha T_new --candidate-sha C`，必须全部 PASS；caller pin 一项此时应显示 `C` 上的入口固定为 `T_new`。把输出保存到 `docs/evidence/<task>/<run-id>/`。有任何 FAIL 时不发 Release，先处理或回退。
7. **发 Release** 并完成审批，按第 2 节第 3～5 步执行，Tag 指向第 6 步预演过的 `C`。
8. **清理**：发布成功后删除旧的联合凭据（`az ad app federated-credential delete --id <appId> --federated-credential-id <旧名称>`），并在开发记录和 Issue 中写明 `T_old → T_new`、凭据名、预演结果和发布 run。

**回退**：第 7 步之前任何一步出问题，把 Secret 改回旧 subject、入口改回 `T_old`（旧凭据还在），按回退处理，不要强行发布。第 7 步发布失败时，先按 README「失败后恢复」对账，确认没有未知写入后再决定是修复还是回退。

## 4. 只读预演（仅限 Infra 团队）

> **使用者**：[`aca_release_rehearsal.py`](../../scripts/azure/aca_release_rehearsal.py) 只给 **Infra 团队**（有目标环境 Azure 只读权限的发布维护者）使用。它需要本机 `az login` 读取 ACA、Entra 和 Log Analytics。**App 团队不需要、也不应为了运行它申请 Azure 权限**；App 团队按第 1.8 节、第 2 节只用 GitHub 完成发布判断和创建 Release。

预演用本机 Azure CLI 用户和 `gh` 身份运行，只发 GET 请求和 Log Analytics 查询，其他请求一律拦截并判为失败。它会加载指定 SHA 的发布逻辑，依次检查信任链、候选约定，以及发布逻辑在首次写入（`reserved` 检查点）之前的全部门禁。审批、OIDC 令牌交换、镜像构建、迁移回执和滚动更新只有在真实发布中才会运行；预演通过不代表这些环节也会成功。

```powershell
git worktree add --detach $env:TEMP\aca-trusted <T>
python scripts\azure\aca_release_rehearsal.py --trusted-dir $env:TEMP\aca-trusted --trusted-sha <T> --next-tag <vX.Y.Z> [--candidate-sha <C>]
git worktree remove $env:TEMP\aca-trusted
```

- 需要：Python 环境装有 `requirements.txt`（Alembic）；`az login` 的账号能读取目标资源组、Entra 应用和 Log Analytics；`gh auth login` 能读取仓库和环境。
- `--candidate-sha` 默认取受保护 `main` 的 HEAD。web 缩到零副本时，预演会访问 `/healthz` 把它唤醒。
- 2026-12-24 基线运行：`T=529a6f9`、`C=a37f4f5`、`--next-tag v0.1.14`，18 项全部 PASS，只发出 GET 请求（约 30 个，web 是否需要唤醒会影响数量），建议 `Mode: rolling`。用 `--next-tag v0.1.12` 运行时，按预期在 `stale_release` 处失败。
