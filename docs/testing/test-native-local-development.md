# 原生/统一配置候选交付独立技术门禁

- 任务：`native-local-development`；本轮：`20261208-candidate-check`；日期：2026-12-08。
- 报告版本：v1.0；结论：**失败，当前不满足完整实现及准备提交/main 合并申请的技术条件**。
- 授权：仅本机测试/构建及证据保存；不做额外静态代码审查，不修改产品、后端测试、运行配置或 Dev 文档。
- 目录：`C:\source\copilot_sandbox-native-local-development`；分支：`feat/native-local-development`；HEAD：`fcec9479ce7440c37104051b080cb64b0792d62f`，叠加继承 PAT renewal、原生及统一配置未提交改动；准确输入以本轮证据清单为准。
- 输入：项目工作流、README、需求 v0.5、最小设计 v0.2、Dev 记录（开始时 v0.6，交接时主代理更新至 v0.7）、`.github/agents/SDLCRole_Test.agent.md`、本轮用户授权及主代理提供的问题证据。引用 [Dev 记录](../development/dev-native-local-development.md)，未修改该文档。
- Issue：未关联；用户明确禁止访问 GitHub，本轮不读取、不写入远程，不提供远程 QA sign-off。
- 证据目录：`docs/evidence/native-local-development/20261208-candidate-check/`，不覆盖历史执行。

## 执行范围

1. 使用本 worktree `.venv\Scripts\python.exe`，由 PowerShell `Get-ChildItem` 获取 `tests` 根目录全部 `test_*.py`，一次 pytest，参数 `-q -ra --tb=short -p no:cacheprovider`。
2. 包含已知 ACA 首发迁移三项失败，必须独立复验，不引用历史结果代替。
3. 不递归选择 `tests/e2e` 或 `tests/integration`；不向测试填入私人 `.env` 凭据，不连接私人真实数据库，不启动真实 Azure worker，不操作现有服务。
4. 独立运行 `npm --prefix frontend run build`，仅代表打包检查。
5. 检查 Docker 命令可用性；未授权真实 Docker context 操作或共享 Docker 安装。
6. 后端失败/阻塞即停止后续应用核验、Web 专项和回归；不修复产品/断言，不将跳过或未运行算通过。

## 环境和版本依据

- Windows；Python **3.12.10**（本 worktree `.venv`）；Node **v22.23.5**；npm **10.9.9**；构建实际使用 Vite **6.4.6**。
- 后端执行时间：2026-12-08 10:43:40～10:49:28（+08:00）。前端独立打包与后端检查并行，不属于后续 Web 门禁。
- 进程仅保留 OS/工具路径所需环境；不继承应用凭据、`PYTEST_ADDOPTS`、私人数据库测试连接串或真实 Docker 集成选择。不读取私人 `.env` 填充测试。Azure CLI 编译关闭版本检查和遥测，仅执行测试既有本地编译及 mock 场景。
- API/业务/迁移使用测试自身的临时 SQLite、合成身份/凭据和模拟 Azure/CLI。原生生命周期用例运行真实 Vite、自有合成 Flask API 和模拟 worker，包含退出清理断言；未启动真实 Azure worker，未连接私人真实数据库，未启动/停止现有服务。
- 无依赖缺失，未安装或恢复依赖，未更改全局环境、产品、后端测试或运行配置。
- [environment.json](../evidence/native-local-development/20261208-candidate-check/environment.json) 保存分支、完整 HEAD、Git 状态、工具版本和 Docker 可用性。
- [input-manifest.json](../evidence/native-local-development/20261208-candidate-check/input-manifest.json) 保存 88 个非私人输入文件 SHA256；[post-run-manifest-comparison.json](../evidence/native-local-development/20261208-candidate-check/post-run-manifest-comparison.json) 核对运行后哈希：**产品、测试、运行配置无变化**，仅主代理按本轮说明更新 Dev 文档。HEAD 不能单独代表本次含未提交修改的候选。
- 主代理另在上下文复现证据中记录：55 个产品输入相对 12/7 清单未变；该历史比较来自主代理，不冒充本轮 Test 独立检查。

## 实际命令与结果

目录均为上述 worktree 根目录。根目录文件由 PowerShell 获取后，传入同一次 pytest；未使用递归目录选择：

```powershell
$testFiles = @(Get-ChildItem -LiteralPath tests -File -Filter 'test_*.py' |
  Sort-Object Name | ForEach-Object { Join-Path 'tests' $_.Name })
& .\.venv\Scripts\python.exe -m pytest -q -ra --tb=short -p no:cacheprovider @testFiles
npm --prefix frontend run build
Get-Command docker -ErrorAction SilentlyContinue
```

实际通过 Python 子进程包装器按上述参数执行、白名单隔离进程环境，并将合并 stdout/stderr 原样写入本轮日志；完整展开参数、选择清单、时间及原始退出码见 `backend-invocation.json`、`backend-result.json`、`frontend-build-result.json`。

| 检查 | 数量/实际结果 | 退出码 | 原始证据（均在本轮证据目录） |
| --- | --- | --- | --- |
| `tests` 根目录全部 13 个 `test_*.py`，一次 pytest | **521 项：502 passed / 3 failed / 16 skipped，12 warnings**；pytest 346.04 秒（包装器 348.297 秒） | **1** | `backend-pytest.log`、`backend-result.json` |
| 前端生产构建 | **通过**；3016 modules；Vite 18.04 秒（包装器 20.297 秒） | **0** | `frontend-build.log`、`frontend-build-result.json` |
| Docker 命令可用性 | `Get-Command` 无结果，`shutil.which("docker")` 为 null；**真实容器烟测阻塞** | 未启动 Docker 子进程，无 Docker 退出码 | `environment.json` |

前端 JS 主包 1,058.72 kB（gzip 332.79 kB），保留超过 500 kB 警告，未调整阈值或打包配置。后端 12 个警告均为 Alembic `path_separator` 缺失弃用警告（首发测试 3、迁移测试 9）。构建通过不等于页面、浏览器旅程或业务验收通过。

### 后端失败：C-02，候选相对 main 的迁移回归（P1）

复现：运行上表全量根目录测试，无真实 MySQL/Azure 依赖。三项失败均独立重现：

| 失败用例（`tests/test_aca_first_deployment.py`） | 失败位置 | 预期 / 实际 |
| --- | --- | --- |
| `test_first_migration_creates_current_schema_and_refuses_a_second_run` | `:219` → `backend/cloud_first.py:58` | 空白库首次迁移到当前 schema，二次运行被拒；实际首次即因候选 revision 守卫失败。 |
| `test_first_migration_refuses_existing_tables_before_alembic` | `:233`，断言 `:232` | 已有表应以 `not empty` 拒绝；实际先触发 revision 错误，预期异常信息不匹配。 |
| `test_first_migration_refuses_existing_views_before_alembic` | `:244`，断言 `:243` | 已有视图应以 `not empty` 拒绝；实际先触发 revision 错误，预期异常信息不匹配。 |

共同实际错误：`ConfigurationError: The first-deployment migration revision changed; review the candidate.`

本轮 Test 实际失败与主代理确认的版本原因一致：main 基线迁移仅至 `0004`，本候选新增 `0005_pat_renewal`，但首发入口 `backend/cloud_first.py:20/57` 仍锁 `0004_pat_credential`。**即使来自继承 PAT 快照，相对本次合并候选仍是回归，不能作为无关历史失败排除。** 原始堆栈保留于 `backend-pytest.log`；负责角色：`SDLCRole_Dev`。应在保留候选审核、空库保护与迁移语义的前提下修复并重跑，不能删守卫、删断言或跳过三项。

### 跳过与未运行（不计通过）

16 项 pytest 跳过均由既有测试条件产生，本轮未改断言或添加 skip：

| 数量 | 位置/原因 | 分类 |
| --- | --- | --- |
| 6 | `test_aca_first_deployment.py:127/139`：缺 `ACA_NGINX_TEST_IMAGE` | 真实 Nginx TLS 链/容器 DNS 集成未验证；Docker 命令亦缺失。 |
| 1 | `test_azure_sandboxes.py:299` | Windows 不适用的远端 POSIX shell 场景。 |
| 7 | `test_host_process.py:150/191`（2+5） | Windows 不适用的 POSIX shell 场景；不能据此宣称 POSIX 已通过。 |
| 2 | `test_migrations.py:108` | 未提供 `MYSQL_PAT_RENEWAL_TEST_DATABASE_URL` 和 `MYSQL_MIGRATION_TEST_DATABASE_URL` 对应空白独占 MySQL 库；未复用私人库。 |

- 后端门禁失败，**未进入**应用版本/接口/页面就绪核验、变更 Web 专项或必跑 Web 回归；没有额外启动网站、浏览器或 E2E 服务。
- `tests/e2e`、`tests/integration` 不在本轮根目录选择范围。真实容器、当前版本独占 MySQL、真实 OAuth/PAT/Azure、客户端恢复、30 分钟 Memory 暂停、Staging/生产均未验证。
- 未创建/修改 Web 测试资产，不将后端生命周期 fixture 或前端构建视为 Web E2E 通过。

## 核心覆盖与候选问题关联

本轮只执行/分析测试与构建，不另做静态代码审查。范围包括原生/统一配置、API、业务、worker、host、设备授权、Azure 客户端、迁移、ACA 首发及部署脚本测试，不只复跑 Dev 已通过子集。旧 AC-03/04/08 冲突部分按需求 U-01～U-09 替代。

| AC/规则 | 本轮证据与限制 |
| --- | --- |
| U-01/02/05/08，AC-01/05/07/08 | 根目录配置、分派、门禁、日志及生命周期测试执行；真实 Vite+合成 API+模拟 worker 不代表完整真实平台验收。 |
| U-03/04/07，AC-02/04 | API/业务/worker/权限场景为合成与 mock；真实页面、OAuth、Azure worker 未验证。 |
| U-06/09，AC-06 | 本轮遵守隔离/数据边界；SQLite 迁移已运行，两项真实 MySQL 迁移跳过；另关联 C-01 控制面目标问题。 |
| AC-09 | **未满足候选兼容门禁**：ACA 首发三项回归失败；真实 Compose 烟测阻塞。 |
| AC-10 / 联合 PAT 范围 | 自动化证据已保存，但需求完整性、Web 专项/回归、真实目标验收仍未闭环；不宣称完整实现。 |

与 Dev 历史“318 passed / 10 skipped”的差异：本轮扩为全部 13 个根目录测试，新增独立执行 ACA/部署脚本、设备授权和资源工作流等范围；结果是 502 通过、3 失败、16 跳过。新增 6 项容器 TLS/DNS 跳过，不是将失败改为跳过。历史三项失败被本轮真实复现，不沿用旧通过结论。

下表主代理发现仅作明确归属的交付关联，不冒充 Test 重复复现或新静态发现：

| 标识 | 严重度/状态 | 来源、影响和下一动作 |
| --- | --- | --- |
| C-01 | P1，候选阻塞 | 主代理提供 [configuration-context-reproduction.json](../evidence/native-local-development/20261208-candidate-check/configuration-context-reproduction.json)：合成/mock 探针中显式 `DOCKER_CONTEXT`、`DOCKER_HOST`、`COMPOSE_PROJECT_NAME` 全部未传入 Compose，可能操作不同默认 daemon/project。位置 `backend/configuration.py:171-176`、`scripts/start.py:19`。交 Dev 修复获准目标/项目传递及回归；Test 未操作真实 Docker 复现。 |
| C-02 | P1，独立测试失败 | 本报告三项真实失败和主代理基线比较共同支撑；交 Dev 修复首发迁移候选契约。 |
| C-03 | 未完成需求，候选阻塞 | 主代理及 Dev v0.7：`req-sandbox-pat-renewal.md:11` 要求直接 CLI 尚未完成，`copilot_model_probe.py:61/72` 仍用 headless stdio JSON-RPC。本轮测试/构建不能消除该需求差距；交 Dev 完成并验证，或取得明确范围调整。 |
| C-04 | 环境/验证缺口 | 本轮独立确认 Docker 缺失、2 项专用 MySQL 跳过、后端失败导致 Web 未运行。真实 PAT 目标及其余环境缺口参见 Dev v0.7；不得计入通过。 |

## 结论与交接

**本轮约定技术门禁：失败。** 前端打包单项通过不抵消后端失败及候选阻塞；当前不建议准备提交或申请 main 合并，不交 PM 作为已通过的人类验收材料。

- 本机报告及原始日志已保存；Issue 同步为**用户禁止、未执行**，不是同步成功或远程 sign-off。
- 后续手动 `/agent SDLCRole_Dev` 交付本报告、原始日志、C-01～C-04 和 Dev v0.7。仅交接建议，本轮未自动切换角色、未委派。
- 本轮仅检查，不自动修产品。产品/开发侧测试修改后需重新核对版本，重跑独立后端门禁；通过后才可在另行授权且隔离就绪的环境进行 Web 专项和必跑回归。
- 未执行 GitHub 访问、提交、推送、PR/合并、部署或发布审批。
