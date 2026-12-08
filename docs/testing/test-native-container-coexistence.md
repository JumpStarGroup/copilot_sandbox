# 本机与容器模式共存验证

- 任务：`native-container-coexistence`；版本：v1.0；日期：2026-12-08。
- 目录：`C:\source\copilot_sandbox`；分支：`main`；输入提交：`baad0f0`，开始时工作树干净。
- 授权：本轮用户确认 `isolated-shared-mysql` 和 `local-only`。仅操作新建的独立测试项目、数据库、端口、合成身份与数据；不访问 GitHub，不重启现有四个容器，不读取业务数据，不执行真实 OAuth、PAT 或 Azure 操作。
- 输入：README、四角色工作流、SDLCRole_Test、原生需求 v0.5、设计和开发记录、既有独立测试报告。历史报告不代表本轮当前提交的验证结果。
- Issue：未关联；本轮明确仅本地工作，远程操作不适用。
- 当前状态：**双模式共存及基础业务专项通过；整体 Web 回归失败**。两项现有前端问题在容器生产构建和原生 Vite 均重现，不能宣称两种模式全部功能验证通过；本轮资源已清理，原服务未更新或重启。

## 本轮确认的范围

| 标识 | 验证目标 |
| --- | --- |
| M-01 | 区分已有容器自动重启、镜像构建、源码更新及环境配置生效时机。 |
| M-02 | 当前代码在独立 Compose 项目中构建并运行完整容器网站、API、worker 和 MySQL。 |
| M-03 | 原生完整网站、API 和 worker 通过 loopback 发布端口连接同一个容器 MySQL 实例，使用独立测试库和网站端口。 |
| M-04 | 两种模式同时就绪，分别验证数据库、版本与配置；合成会话覆盖页面、申请、审批、撤回、权限、CSRF 和退出，不将合成会话称作真实 OAuth。 |
| M-05 | 运行适用后端门禁、真实 API/MySQL 专项及既有 Web 回归；失败和未运行如实记录。 |
| M-06 | 只清理本轮资源，保留原服务、数据和私人配置；证据落本机。 |

不验证共用同一业务库、混合版本双 worker、真实登录/云激活、发布或生产部署；这些均不在本轮授权内。两种模式使用不同 origin；同一主机不同端口的 Cookie 不隔离，浏览器验证须使用独立上下文。

## 初始只读发现

- 原项目 `copilot_sandbox` 的四个容器在运行，`restart=unless-stopped`；Web/API 镜像构建于 2026-11-26，worker 镜像构建于 2026-11-23，不能代表 2026-12-08 的源码。
- 原网站及代理 `/api/health` 均返回 200，数据库健康；这只说明原运行版本可响应。
- 原 MySQL 没有发布宿主机端口；宿主机 3306 已有监听，未接管该服务。
- 新测试预选端口 13306、18080、18081、15000 均可绑定；实际启动仍须确认。
- 当前启动器 container 路径执行 `up -d --build --wait`，只重启 Docker/旧容器不会执行该入口；native 使用实际源码和 Vite。
- 本机启动器读取指定 dotenv 文件，不插值或继承终端业务配置；容器启动后保留创建时的配置。直接使用 Compose 命令不等于经过统一启动器。

## 运行与证据

证据根目录：[20261208-isolated](../evidence/native-container-coexistence/20261208-isolated/)。最终完整栈运行使用 `runtime-06`，原生前端定向复验位于 `native-failure-reproduction`；此前失败保留，不覆盖为成功。

### 后端门禁及共享解释器干扰

使用本机现有 Python 3.12.10 和既有依赖，未安装或改动全局包。按当前影响范围一次选择：

```powershell
python -m pytest -q -ra --tb=short -p no:cacheprovider `
  tests\test_native_start.py tests\test_api.py tests\test_service.py `
  tests\test_worker.py tests\test_migrations.py tests\test_resource_workflow.py
```

- 首次：`275 passed / 2 failed / 2 skipped`，退出 1。两个 PAT 更新错误路径期望 `unknown/failed`，实际观察到 `submitting`，保留 `backend-gate.log`。
- 本机额外安装了不属于项目依赖的 `pytest-flask` 插件。原测试和断言不变，定向禁用 `-p no:flask` 后两项通过；禁止所有第三方插件自动加载后同两项也通过。插件清单及两次复验均留证，不把原失败删除。
- 在隔离环境设置 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`，相同选择完整重跑：**277 passed / 2 skipped，49.06 秒，退出 0**；见 `backend-clean-plugins.log`、`backend-clean-result.json`。
- 两项跳过为未提供独占 MySQL 库；后续在本轮容器 MySQL 的额外独占空库执行完整 `tests\test_migrations.py`，最终运行 **12 passed，10.74 秒，退出 0**，没有跳过这两个 MySQL 场景。
- 本轮没有修改产品、后端测试或断言；未选择 ACA 部署、POSIX host 及真实 Azure 测试，不声明项目全量门禁通过。

### 双模式实际环境

| 项目 | 容器模式 | 原生模式 |
| --- | --- | --- |
| 网站 | `http://127.0.0.1:18080`，Nginx 静态生产构建 | `http://127.0.0.1:18081`，真实 Vite |
| API | 当前源码镜像，Gunicorn | 当前源码，Python/Werkzeug，`127.0.0.1:15000` |
| worker | 真实平台 worker，独立内部网络 | 真实平台 worker，本轮自有子进程 |
| MySQL 连接 | `mysql:3306/sandbox_test_container` | `127.0.0.1:13306/sandbox_test_native` |
| 迁移 | 显式 Alembic | 真实 `scripts\start.py migrate --env-file <本轮配置>` |
| 网站启动 | 当前 Compose HTTP 编排加测试专用 overlay，`up -d --build --wait` | 真实 `scripts\start.py --env-file <本轮配置>` |

MySQL 使用同一个本轮容器和持久卷，两种模式分别使用最小范围账号和不同数据库；读取的 `@@server_uuid` 相同，两库实际 revision 均为 `0005_pat_renewal`。测试结束后按授权清理，不转为持续开发数据库。

- 通过 API/代理健康与启动器自有 run header、worker 就绪日志确认 native，而非仅凭端口已开。
- 容器 MySQL/API/worker/Web 均经 Compose 健康检查通过；容器内 **21 个后端、迁移及 Alembic 配置文件 SHA256 与当前工作目录一致**。
- 本机 `npm --prefix frontend run build` 退出 0。容器实际提供的 **2 个 JS/CSS 资产逐字节哈希与本轮构建一致**，不是旧容器资产。
- 当前前端资产为 `index-V0O_1Wfa.js`、`index-BKo60deb.css`；原服务提供的资产名称不同。大于 500 kB 的构建警告保留，未更改阈值或打包配置。
- 两种模式的真实 Chromium 页面使用独立 BrowserContext、合成用户及签名会话，真实调用 API/MySQL，覆盖申请、撤回、管理员审批、列表、资源待激活状态、匿名 401、普通用户管理员接口 403、CSRF 拒绝、关闭激活的 503、退出及旧会话失效。
- 测试中审批只产生 `awaiting_activation` 资源，`operation_type` 为空；不提交 PAT、不创建 Azure 任务。Azure 目标及身份配置全部为合成值，不读取私人 `.env`。
- 既有三份 E2E 使用自己的 API mock，另行对两套实际前端执行；与上述真实 API/MySQL 专项分开计数，不把 mock 结果称为云功能通过。

### 失败与修正记录

| 运行 | 实际问题与处理 |
| --- | --- |
| 初次准备（证据根目录） | 测试助手没有把已归一化的 `PUBLIC_BASE_URL` 显式写入 Compose 配置，插值报错；未创建容器。补齐测试配置，不修改产品。 |
| `runtime-02` | 官方 PyPI 文件 CDN 在 Docker 构建内 TLS 握手失败，镜像未建成；已清理测试 MySQL/卷。 |
| `runtime-03` | 经独立 HTTPS 探测后，通过 Dockerfile 既有 `PIP_INDEX_URL` 参数在测试 overlay 选择清华 PyPI HTTPS 镜像，构建成功，未关闭证书校验；但把整个网络设为 internal 导致本机无法访问发布端口，原生迁移失败。改为仅隔离 worker 网络。 |
| `runtime-04` | 本机到 MySQL 的实际协议握手及原生迁移、12 项真实迁移测试通过；测试用 `synthetic-region` 不满足 worker 的区域格式校验，完整栈明确失败。助手打印构建输出另遇 GBK 编码问题；原始日志保留。修正合成输入和助手输出编码，未改应用校验。 |
| `runtime-05` | 双模式、schema、源码/资产核对已通过；新测试助手对带编号的导航按钮错误使用 exact 名称，浏览器定位超时。按实际导航及已有测试模式修正定位，不削弱业务断言。所有测试资源已清理。 |
| `runtime-06` | 使用修正后的助手重新从空卷执行；真实双模式业务专项通过。容器既有 Web 回归 63 通过、2 失败；停止后续完整原生回归，保存证据并清理本轮资源。 |
| `native-failure-reproduction` | 仅启动本轮自有原生 Vite，对相同两项现有 mock API 用例定向复验；两项以相同断言失败，退出 1。原生 Vite 已清理；未启动真实云操作或改产品。 |

### 最终验证结果

| 阶段 | 结果 | 证据 |
| --- | --- | --- |
| 相关后端门禁 | 277 passed / 2 skipped，退出 0；跳过的 MySQL 场景随后实际执行 | `backend-clean-plugins.log` |
| 真实 MySQL 迁移测试 | 12 passed，10.74 秒，退出 0 | `runtime-06/real-mysql-migrations.log` |
| 两种完整模式并行、同实例不同库、schema、源码/资产一致性 | 通过；原生 launcher 和 Compose 组件均实际就绪 | `runtime-06/runtime-result.json`、`container-ready.log`、`native-runtime.log`、`container-source-hashes.log` |
| 容器及原生真实浏览器业务专项 | 两种模式分别通过；真实 API/MySQL、合成身份 | `runtime-06/container-admin.png`、`container-owner.png`、`native-admin.png`、`native-owner.png`，及 `runtime-result.json` 中两个 `*-real-browser` 结果 |
| 容器既有 Web 回归：3 个文件、65 项 | **63 passed / 2 failed，396.39 秒，退出 1** | `runtime-06/container-web-regression.log`；每项有截图、DOM、browser.json 和 trace |
| 原生相同两项失败定向复验 | **2 failed，34.25 秒，退出 1** | `native-failure-reproduction/pytest.log`、`result.json` 及 `web/` |
| 原生完整 65 项回归 | 未运行：容器回归失败后不继续完整矩阵；仅对相同缺陷做定位性复验 | 不计通过 |
| 清理及原服务保护 | 通过；测试项目容器/卷/网络和自有 listener 均为 0，原服务镜像与 StartedAt 未变 | `runtime-06/owned-cleanup.log`、`original-before.log`、`original-after.log` 及最终清理检查 |

### 缺陷与分流

两项失败的浏览器证据均无页面 JS 异常、未 mock API 或外部访问；相同源码在两种前端形态下重现，不是容器旧镜像造成的本轮误判。**未修改产品、测试预期或断言，也没有将失败改为跳过。**

| 缺陷 | 预期 / 实际与定位 | 下一动作 |
| --- | --- | --- |
| M-B01 / P2：设备授权期间无法取消 | 既有 `test_cancel_device_authorization_warns_about_retained_sandbox` 在 `test_portal.py:318` 失败。点击取消并确认后，用户码仍显示。trace 只有初始激活 POST 和状态 GET，没有 `/activation/cancel` POST。激活状态轮询在 [main.jsx](../../frontend/src/main.jsx) 的 `loadActivation` 添加提交锁；同文件 `changeActivation`（约 675 行）在锁存在时直接返回，取消也被同一锁拦截。后端是否支持取消不能代替浏览器实际提交。 | 交 SDLCRole_Dev 区分重复提交锁与合法取消；保留后端取消阶段、未知结果及权限约束后复测。 |
| M-B02 / P2：关闭弹窗后无法重新查看激活进度 | 既有 `test_pat_submission_clear_close_navigate_reopen_tracks_without_replay` 在 `test_feedback_boundaries.py:35` 失败。PAT 被清除、已受理状态显示均符合预期，但返回资源页后“查看激活进度”按钮 disabled。[main.jsx](../../frontend/src/main.jsx) 的资源操作列（约 1017 行）把只读打开进度弹窗也套用 `resourceOperationBlocked`；该函数在 tracking、已有锁或操作 active 时返回 true，导致正在运行时反而打不开进度。trace 只有一次激活 POST，没有重放。 | 交 SDLCRole_Dev 允许只读查看进度，仍阻止重复激活/冲突写操作；不得通过删除防重入或弱化断言解决。 |

本轮只获准验证，不自动转开发、不修改产品或建立缺陷 Issue。修复后应先重新通过相关后端门禁，再复测两种模式的缺陷专项及适用 Web 回归；真实业务接受和发布仍需各自证据。

### 清理与变更边界

- 本轮独占 Compose 项目为 `cs_modes_57210efd`。已停止并移除其容器、MySQL 测试卷、两个测试网络及项目本地镜像；没有全局 prune 或清理他人资源。
- 原生启动器、Vite、worker 及定向复验 Vite 均按本轮自有 PID/进程树停止。13306、18080、18081、15000 无本轮残留 listener。
- 生成的临时数据库/应用密钥、dotenv 和 overlay 已删除；没有读取、覆盖或迁移使用者私人 `.env`，没有留下持久测试数据库。
- 原 `copilot_sandbox` 四容器的镜像 ID、StartedAt 在运行前后完全一致，现有网站未被本轮升级。
- 仓库唯一新增的受版本管理候选为本报告；运行证据位于已忽略的 `docs/evidence`。没有产品、后端测试、Web 测试或运行配置改动，没有 Git 提交/推送或 GitHub 操作。

### 可操作结论与边界

1. **自动启动不等于代码更新**。`restart: unless-stopped` 可恢复已有容器；`git pull`、Docker Desktop 启动、`docker restart` 都不会重建其镜像。当前统一启动器的 container 路径包含 `--build`，才会按当前上下文重建变更；通常不需要 `--no-cache`。
2. **环境变量并非完全无效，而是读取时机和入口不同**。统一启动器以指定 dotenv 文件为业务配置，不继承终端业务覆盖；直接使用 Compose 时还受 Compose 自身优先级规则影响。已有容器保留创建时的配置，修改文件后 `restart` 不会刷新它；须在正确项目/文件组合下重新执行 `up` 以重建配置有变化的服务。容器静态前端也不会因宿主机后来改了变量就重新打包。
3. **原生可以连接容器 MySQL，但当前默认 Compose 不发布数据库端口**。本轮在测试 overlay 中仅增加：

   ```yaml
   services:
     mysql:
       ports:
         - "127.0.0.1:13306:3306"
   ```

   容器仍用 `mysql:3306`；原生 `DATABASE_URL` 显式使用 `127.0.0.1:13306`。账号需获准访问相应独占数据库，数据库结构迁移必须显式执行。不要占用已在运行的本机 3306，也不要把密码或连接串复制到聊天。
4. **这不是启动器新增的自动混合模式**。本轮容器端显式组合现有 Compose 和测试 overlay；现有启动器固定选择 HTTP 编排，并有意隔离 `COMPOSE_FILE` 等终端覆盖，不会自动套用上述映射。若要永久提供一个命令启动的混合模式，需另行确认实现范围。
5. **共用 MySQL 实例不等于共用业务库**。同库运行意味着两套 worker 可能同时领取任务，还涉及迁移和版本兼容；本轮没有证明同库双 worker 安全。推荐不同独占库；同库则应另行明确单活/并发方案。
6. 同一主机不同端口不隔离 Cookie：本轮两入口均使用 `sandbox_session`，所以使用独立浏览器上下文。日常同时使用应分开浏览器 profile/隐私上下文，不能只靠不同端口分离登录态；真实 OAuth App 的回调还须分别与 origin 匹配。

真实 OAuth 登录、PAT 轮换、Azure 权限/资源操作、共用现有业务库、默认 PyPI CDN 网络恢复、完整发布门禁及生产验收均未运行或不在范围内。本轮不修改现有服务自动启动策略，不升级原四个容器，不部署或执行 Git/远程操作。
