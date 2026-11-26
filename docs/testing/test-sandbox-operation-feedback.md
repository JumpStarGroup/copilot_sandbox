# Sandbox 操作反馈：独立 Test 报告

- 版本：v1.0；2026-11-26；状态：**失败，真实产品缺陷阻塞，已停止后续Web及必跑回归**。
- 任务：sandbox-operation-feedback；Issue 未关联，待同步（需求 v1.1 第12节已记录成功查重及 MCP 无写工具；本轮不重复登记、不用 gh/HTTP 绕过）。
- 目录：C:\source\copilot_sandbox；沿用 chore/agent-workflow-governance；继承所有未提交改动。
- 授权：用户2026-11-26 12:52“好的，手工验证通过，谢谢！接下来我们请测试Agent做专业的测试验收！”，及本轮明确隔离合成测试权限。手工反馈无逐项AC/制品标识，不是独立自动技术证据。
- 输入：工作流1.2/2/3/5、README、Test角色、需求v1.1（AC01–13）、设计v0.2第13/13.10、Dev记录7.2–7.4/8.3/9、部署verification.json。
- 本轮证据：docs/evidence/sandbox-operation-feedback/20261126-test-independent-1255/，逐轮追加，不覆盖旧失败；内容标识集中manifest。

## 范围、门禁和边界

1. 审查后端/产品与开发测试差异，独立执行8个现有后端文件全量；API/service为核心，资源工作流/worker/授权/host/Azure/迁移覆盖helper和序列化耦合风险。Dev258通过/9跳过仅比较。
2. 后端成功后才进行共享8080匿名只读版本核验及本轮loopback5189隔离Vite就绪验证；新headless Chromium，无用户cookies；全部API mock，未知请求拒绝。
3. 维护Test所有tests/e2e的v0.2 query/total fixture及专项；专项全通过后才能执行现有完整Web核心回归。产品/环境失败即停；不自动调用其他角色。
4. 不访问真实业务库/MySQL测试库、秘密或真实Azure/GitHub授权；不改产品、依赖、配置、开关或共享服务；不提交/推送/部署。

## 独立审查（进行中）

- Dev新增76个参数化案例：API58、service18。当前读取全量45已创建+9历史申请fixture、每字段每桶筛选、三页正反排序有序ID、精确申请人/字面候选、多选OR字段AND、未知和删除边界、非法参数、鉴权、SQL只读与短一致读事务。旧断言数/完整性与实际收集结果继续核验。
- 已知Web fixture过时（无总数/pending/created_only/详情），属于Test资产需迁移；无ID对账旅程从全部申请详情进入，不能删除原旅程。
- MySQL真实SQL一致性/计划、POSIX shell跳过不算通过；不擅自恢复依赖或跨环境执行。
- 最新双语authorizationAfterApproval仅源码/本地build，8080仍为此前镜像。两语必须在隔离服务RenderedDOM切换实测；不得说已在共享8080部署。

## 执行账本

- backend-gate-01：8文件全量（具体参数见started/result JSON），`python -m pytest -q -rs -p no:cacheprovider … --basetemp <本轮证据>/backend-tmp --junitxml <本轮证据>/backend-gate-01.xml`；C:\source\copilot_sandbox，Windows，临时SQLite合成数据，OAuth/Azure/CLI mock；剥离真实/集成数据库环境变量。
- 退出0，258 passed / 9 skipped，29.14秒；实际收集267项。与Dev258/9一致，但属于本轮独立运行。日志backend-gate-01.log/XML，开始/结束JSON均已保存。
- 跳过：host_process 7项（POSIX）、azure_sandboxes 1项（远程POSIX shell）、migrations 1项（独立MySQL库未授权）。未运行tests/integration（真实MySQL和live联合环境未授权）；这些不包含在通过中。
- 后端门禁结论：**通过（上述SQLite/mock范围）**。尚未执行Web；开始记录和门禁结论已本机保存，Issue待同步。
- environment-before / start-help / isolated-ready均退出0：5189可用，专属attached Vite6.4.6由本轮启动；实际root及transformed /src/main.jsx HTTP200，非固定等待。8080首页/health/assets200，3个匿名管理员接口401；JS/CSS/index哈希与部署verification一致，仍是index-W8lFh8_4.js而非最新文案build index-CORewEHF.js。镜像ID来自已提供部署证据，不声称本轮容器内核验。无登录或写入。
- backend-newcases-collect退出0：76/118 collected、42 deselected；API58/service18全部纳入门禁。原业务测试未编辑。
- web-special-01退出1：1 failed，45.66秒；两语精确RenderedDOM断言执行成功后，Test新导航selector误用exact（实际按钮含02序号）超时。DOM/截图/trace保留web-special-01，属于Test资产缺陷，不是产品；依真实DOM改为限定sidebar的非exact导航，并按已批准标签修正新fixture选项文案，不删断言。专项尚未通过，未运行回归。产品和后端输入未变，继续受影响专项重跑。
- web-special-02退出1：2 passed / 1 failed，18.84秒。Test新PAT门禁案例遗漏输入合成PAT，误把仅勾选确认当作满足门禁；现保留空输入禁用断言并填合成值再验证可用，不修改产品或放宽PAT规则。失败证据另存web-special-02；后续重跑，回归仍未开始。
- web-special-03退出1：4 passed / 1 failed，27.13秒。trace独立核对证明成功空数组mock缺Content-Type（Playwright对空json未自动添加），产品正确将非JSON视为读取失败；修复Test列表/释放延迟响应为显式application/json。原错误/元信息断言保留。分析时一次手写证据路径末尾误多下划线导致读检查退出1，后用实际glob定位trace，未重做请求或覆盖证据。
- web-special-04退出0：51 passed，327.87秒；**仅已完成的管理员/文案专项范围通过，整个专项仍进行中**。跨三页20种排序、53申请/45已创建资源、服务器total、精确候选/字面查找、OR+AND、未知桶/历史/vscode、pending首载/真空态、10种错误/total异常恢复、4种审批末页/未知写结果行为及4种开关中英DOM通过。AC01–06的关闭重开等原反馈边界仍待补验；必跑回归未开始。
- Web资产：新conftest强制隔离Chromium/5189 origin、拒绝未知API、保存每例DOM/截图/trace；mock_query独立实现v0.2分页/过滤；原test_portal fixture迁移pending/created_only/meta/资源详情、正确写响应，保留13条原旅程及对账入口迁移；专项和原反馈边界新增仅本次行为，不追coverage。无依赖安装或升级。
- web-feedback-01退出1：1 failed，9.78秒；Test新增断言未限定弹窗，行内/弹窗同时显示相同进度造成strict mode失败。真实DOM证明两个提示均存在；将断言限定activation-panel并按真实按钮“查看激活进度”定位，旧失败保留。仍未进入回归，产品输入未变。
- web-feedback-02退出1：1 failed，18.92秒；处理阶段按既有门禁完全移除PAT输入和提交按钮，Test错误要求已不存在输入的value为空。依据真实DOM改为输入不存在、无PAT文本/存储、无可用提交按钮；保持凭据清理和禁止重提的真实断言，不要求产品保留输入。进度查看必须可用的断言不变，继续实际重跑。

## AC覆盖

| AC | 本轮独立证据及结论 |
| --- | --- |
| AC01 | 后端刷新/工作流门禁通过；Web提交中/后台刷新持续等待未运行，不算通过 |
| AC02 | 三轴管理员显示/筛选/排序已实测；申请人刷新最近已知/未确认边界未运行，不算通过 |
| AC03 | 部分验证：PAT凭据检查行内与弹窗持续提示，未显示客户端已连接；提交清理已实测。完整创建/host/Device阶段未完成 |
| AC04 | 管理员读取失败与meta异常恢复通过；原刷新/激活读取失败/未知/恢复未运行 |
| AC05 | **失败：激活中关闭/浏览后“查看激活进度”禁用，无法重开**（D-01）；浏览本身可用、弹窗关闭成功 |
| AC06 | 原刷新成功/失败及激活各终态Web未运行；后端相关路径独立通过不替代Web |
| AC07 | 通过（隔离源码/mock范围）：PAT/Device两开关四组合中英提示及门禁；不把历史PAT归给Device，关闭时不可激活。共享部署最新局部文案未更新 |
| AC08 | 通过（隔离源码/mock范围）：首载MutationObserver未捕获空闪，真空队列、文字加载、审批状态/资源类型，失败/缺失或非法total/代理/JSON恢复 |
| AC09 | 通过（隔离源码/mock范围）：显式pending、批准/拒绝离队、409读回、未知写不自动重提、21条队列末页归位，历史/无ID资源fixture边界；不是真实审批写API |
| AC10 | 部分通过：45已创建跨三页，各列正反全量排序与有序ID/集合，服务器total、精确申请人及字面候选、多选OR/字段AND、三轴/类型未知桶。候选多页/乱序/撤权、后台刷新失败保留与禁分页、三轴所有值组合的Web验证未完成 |
| AC11 | 部分通过：全部申请53条含拒绝/撤回/无ID/创建未知/候选；created_only固定，仅45有ID资源含host失败/运行未知/删除历史。详情重试/对账/删除权限确认及精确双向定位未运行（保留既有旅程） |
| AC12 | 部分通过：真实mock类型显示/未知桶/vscode无匹配；无VS实例制造或创建写请求。完整既有申请创建回归未运行，不扩大成全AC通过 |
| AC13 | 部分通过：全部申请3页申请人/申请状态/类型/创建时间正反排序，拒绝/撤回/unknown/type过滤。全部申请精确申请人控件及关联定位专项未完成 |
| 最新12:41局部双语 | **通过（隔离源码RenderedDOM）**：四开关组合均逐字匹配中文和英文，切换html lang，8张两语截图。8080仍旧JS，未部署文本不能包含在共享服务或人类手工通过中 |

所有“通过”限定实际范围，不包含真实MySQL/POSIX、Azure/GitHub/Copilot客户端、生产、业务接受或正式发布。技术验收整体**失败**，不能交付全量sign-off。

## D-01 产品缺陷包（负责 SDLCRole_Dev；不自动调用）

- 严重度：S2 / Major，阻塞AC05；本轮唯一已确认真实产品缺陷。
- 版本：本轮当前未提交源码/后端输入，内容SHA256集中initial/final manifest；实际服务为本轮源码Vite6.4.6，127.0.0.1:5189，非8080制品。全API模拟，无真实PAT、JWT、账户或业务数据。
- 重现：新隔离headless Chromium → mock用户PAT可用 → 我的Sandbox → 激活 → 输入合成PAT并勾选同账号确认 → 开始激活 → mock返回operation_type=activate、operation_stage=pat_credential_check、operation_id=activation-operation、can_activate=true；弹窗/行显示“正在检查 PAT 凭据状态。” → 关闭弹窗 → 浏览我的申请 → 返回我的Sandbox。
- 预期：只读“查看激活进度”可用，能重新打开并GET实际状态；已有POST锁继续禁止重复提交，关闭不取消任务。
- 实际：资源行“查看激活进度”存在但disabled，无法重开；当前后台进度仍显示，PAT输入已移除且未存浏览器storage。并非无权限或服务未就绪，也不是mock错误：can_activate=true且返回正确完整资源快照。
- 证据：web-feedback-03.log/XML，web-feedback-03/tests_e2e_test_feedback_boundaries.py_test_pat_submission_clear_close_navigate_reopen_tracks_without_replay/{final.png,final-dom.html,browser.json,trace.zip}。实际断言失败`expect(progress).to_be_enabled()`，退出1，1 failed，15.16秒。
- 静态归因：frontend/src/main.jsx的resourceColumns把打开激活弹窗按钮也设为`disabled={busy || resourceOperationBlocked(item)}`；该helper对tracking/活动activate返回true，将查看与写入锁混为一体；全部申请的申请人激活进度入口也复用阻止条件。此项是定位线索，不替代实际DOM失败。
- 下一动作：Dev按已批准AC修复“只读查看”和“重复写入”的权限边界，保留提交锁；更新Dev记录。复测须重新独立后端门禁，再相关专项及全部必跑回归；不能沿用不同产品版本证据。不以force-click、改fixture成已完成、删断言或skip绕过。
- 已停止后续Web、未执行产品修复或调用其他角色。Issue未关联、无写工具，缺陷本机已登记；无远程bug编号/评论，不自动创建bug或关闭Issue。

## 实际数量与未运行

- 后端门禁1次：267收集，258通过、9跳过；新增76案例收集核验1次（76/118，42排除，仅collect不增加运行通过数）。
- Web执行7次：special-01/02/03/04及feedback-01/02/03；累计63次案例执行，57通过、6失败（含重复运行）。5次失败为已解释/修正Test资产，1次为真实产品D-01；不是63个唯一场景。
- 当前已独立执行52个不同专项场景：51个管理员/文案通过，1个关闭重开失败；无Web skip。**必跑回归0执行，13条既有测试函数保留但未运行**，因为专项产品失败，不得越级。
- 尚未执行：原资源刷新/Device/PAT重试链接/人工确认/停止恢复/删除/语言等完整核心旅程；详情重试/对账/权限/确认/双向关联，候选及列表乱序/撤权，资源读取失效和原刷新/激活错误恢复。不是不适用，也不算通过。
- 测试资产修正后未更改产品/后端输入；最终manifest保护比较与本轮服务清理结果将在结束章节留证。

## 待同步与结束条件

本机开始记录已保存；Issue编号/评论URL均无。门禁/专项/回归及缺陷结论按完成节点本机追加；远程缺口单列，不伪造QA sign-off。结束清理仅本轮attached服务及明确PID。

## 收尾与交付

- **整体结论：失败（D-01）；已按真实产品阻塞退出**。不再运行Web，不自动交其他角色，不提交/推送/部署，不建议发布。
- 服务：通过`python scripts/start.py frontend --port 5189`启动本轮attached资源`shellId=test-vite-5189`（未detach），用`stop_powershell`精确停止该资源进程树。`cleanup-check`退出0，socket connect_ex=10061确认5189不再监听；全部浏览器context/browser在fixture finally关闭。未停止任何共享服务；不以进程名杀进程。
- 保护：`finalize-check`退出0，`protected-input-check.json`确认本轮所有已列产品/后端测试/README/依赖/迁移/配置/Agent/输入文档SHA256变化数**0**。`.env`未读取/编辑；只读8080检查未登录、未写入。共享镜像/开关信息继承用户及部署证据，本轮未再次读取其秘密、库或容器环境。
- 测试完整性：`original-test-integrity.json`确认原API27/业务9函数AST原样保留（当前36/11函数，参数化展开76新增案例），E2E原13函数无删除；只按批准v0.2修改审批后历史断言、删除历史标识及无ID对账入口3条原旅程。尚未执行的迁移回归资产明确待复测，不冒充其已通过。
- 版本/日志：initial-manifest.json、final-manifest.json集中当前分支/HEAD+未提交列表/产品与测试SHA256；evidence-sha256.json集中证据哈希；execution-counts.json来自实际JUnit，D-01-trace-summary.json验证POST202恰好1次、cancel请求0次，返回can_activate=true仍无法打开只读进度。
- 命令目录均为C:\source\copilot_sandbox。技能helper先`--help`（退出0），未读源码；启动入口`frontend --help`退出0。HTTP就绪与清理均真实核验，无WinError10013环境阻塞，无依赖安装/升级。
- 必跑回归保留13条，因专项D-01未运行；没有skip或改预期以放行缺陷。Test资产5轮失败的修正理由和原证据均保留，不算产品缺陷；最终D-01没有通过或关闭结论。
- 待同步摘要：独立后端258通过/9跳过，管理员/双语专项51通过，AC05 D-01失败、回归未执行，版本和本机缺陷证据如上。Issue未关联且当前MCP无写工具，**本机交付已保存，远程登记/同步未完成**；未调用gh/HTTP替代，无评论URL或QA sign-off。
- 人类下一动作：将本报告D-01及证据交Dev修复并更新Dev记录，再明确发起复测；不自动切换`/agent`，不以本报告代替人类逐项业务接受或真实云/生产验收。

### 可复核执行账本

所有运行使用`python tests/e2e/run_evidence.py <name> -- <真实子命令>`保存started/result JSON与完整stdout/stderr；没有重定向吞退出码。后端子命令为：

`python -m pytest -q -rs -p no:cacheprovider tests/test_api.py tests/test_service.py tests/test_resource_workflow.py tests/test_worker.py tests/test_device_flow.py tests/test_host_process.py tests/test_azure_sandboxes.py tests/test_migrations.py --basetemp docs/evidence/sandbox-operation-feedback/20261126-test-independent-1255/backend-tmp --junitxml docs/evidence/sandbox-operation-feedback/20261126-test-independent-1255/backend-gate-01.xml`

Web每轮设`PORTAL_E2E_URL=http://127.0.0.1:5189`、`PORTAL_E2E_EVIDENCE=<本轮证据>/<name>`；真实子命令为`python -m pytest -q -p no:cacheprovider <下列文件> --maxfail=1 --tb=short --junitxml <本轮证据>/<name>.xml`。

| name | 文件/范围 | passed / failed / skipped | 退出码 | pytest秒 |
| --- | --- | --- | --- | --- |
| backend-gate-01 | 上述8文件全量 | 258 / 0 / 9 | 0 | 29.14 |
| web-special-01 | tests/e2e/test_operation_feedback.py | 0 / 1 / 0 | 1 | 45.66 |
| web-special-02 | 同上 | 2 / 1 / 0 | 1 | 18.84 |
| web-special-03 | 同上 | 4 / 1 / 0 | 1 | 27.13 |
| web-special-04 | 同上 | 51 / 0 / 0 | 0 | 327.87 |
| web-feedback-01 | tests/e2e/test_feedback_boundaries.py | 0 / 1 / 0 | 1 | 9.78 |
| web-feedback-02 | 同上 | 0 / 1 / 0 | 1 | 18.92 |
| web-feedback-03 | 同上（真实产品失败） | 0 / 1 / 0 | 1 | 15.16 |
| 必跑回归 | tests/e2e/test_portal.py，13函数 | 未执行，不填通过数 | 未执行 | — |

每轮<name>.log、<name>-started.json、<name>-result.json、XML及独立证据目录均存在；日志不能被后续通过覆盖。非pytest检查helper-help/environment-before/start-help/isolated-ready/backend-newcases-collect/cleanup-check/finalize-check各1次，均退出0；初始git/目录探索缺docs/testing的非终止错误、技能宽目录glob超时/拒绝及证据路径误写等只属发现工具问题，未规避权限、未算产品验证通过。
