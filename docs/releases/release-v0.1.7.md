# v0.1.7 ACA 测试环境恢复发布（执行失败，需对账）

- 任务：`aca-cloud-deployment` / [#1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)；Dev；2026-12-18。目录 `C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`，分支 `agents/aca-actions-existing-env`。
- 输入：[需求 r17](../requirements/req-aca-cloud-deployment.md)、[已批准设计 r15.1](../design/design-aca-cloud-deployment.md#r15-1-recovery-job-history)、[独立 Test r15.1](../testing/test-aca-cloud-deployment.md#r151-恢复-job-历史独立复验2026-12-18)、[Dev 记录](../development/dev-aca-cloud-deployment.md)。Test 对本次历史修复的本地定向验证为 236 + 34 通过，5 项专用 MySQL 未运行；不代表真实迁移或发布准入。
- 版本 `v0.1.7` 的 Tag 在本轮查询时未被占用；创建前须重新核对。受信脚本 `B=f5b1a3429a5a9d4049471d213d351283f378a577` 已合入并通过 main CI；唯一 caller 的 [PR #30](https://github.com/JumpStarGroup/copilot_sandbox/pull/30) 已获独立批准并合入，候选 `C=213b5986b6fa598911130dfea4b29b642e903db8` 与远端 `main` 一致，其 [main push CI](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50243606177) 的 Backend checks、Web build 均通过。`C` 上的 caller 仍仅响应正式 `published` 事件，固定调用 `B`。
- 恢复专用 Entra 凭据与 GitHub `aca-test-bootstrap` Environment 的精确 subject 已按 `B` 更新并读回 Variable；Secret 只验证元数据，不可读取值。真实 Actions OIDC 交换、Job/日志 ACL、迁移与四 App 健康仍待实际运行验证。日常 `aca-test` 信任未改。

## 正式发布说明（窗口和候选 C 已确认）

```text
## Features
- None (restore the existing ACA test environment; no new application features).
## Fixes
- Accept old terminal migration Job executions with no Azure endTime only when their start precedes the original preflight; reject new or running unknown executions and preserve strict daily release checks.
## Migration and downtime
Recovery: v0.1.3
Mode: maintenance
Schema: 0004_pat_credential -> 0009_keepalive_rules
Window: 2026-12-18T06:15:00Z to 2026-12-18T11:15:00Z
- ACA test environment remains unavailable during recovery; verify the database gate, schema and four Apps before reopening. Conditional keepalive dispatch stays disabled unless separately approved.
```

用户于 14:52 +08:00 确认北京时间 2026-12-18 14:15–19:15（UTC 如上）。环境负责人仍需确认并持续维持旁路写入者隔离；窗口开启后才由非发起人的具名 reviewer 在 `aca-test-bootstrap` 进行**本次**审批并填写 `approve <run_id>/1`。此前 `v0.1.6` 的窗口及审批不自动迁移，失败运行不 Re-run，不编辑旧 Release 续权。

## 执行、停机与恢复

1. 在获准发布前重新确认 `v0.1.6` 已终止且无写恢复检查点、无新增 Job/数据库/App 副作用；读回当前检查点、完整 Job 历史及四 App 停止状态，核对无在途 Release、旧操作终态和旁路写入者隔离。若无法证明无副作用，停止，不创建新 Release。
2. 取得 PR #30 的受保护合并提交 `C` 与两项成功的 main push CI；用 `C`、新确认的 UTC 窗口与以上实际说明创建**正式** `v0.1.7` Release，核对 Tag→`C`。由独立 reviewer 审核当次摘要及现场，在窗口开启后批准一次；准备入口须剩至少 135 分钟，写入入口须剩至少 85 分钟。
3. Actions 先只读校验原证据和现场，上传恢复 artifact；再经逐阶段门禁执行新 preflight、封门、必要迁移和 API → worker → keepalive → web 更新。检查实际 schema、门禁、首页/API、四 App revision/digest 和最终水位；保存 Actions 与现场验证证据，交 Test 做部署后 Web 专项和回归。任何状态未知、执行记录新增或写入结果不明即停止对账，不重跑、不重置旧检查点或倒退 schema。

**只读现场复核**：`v0.1.7` Tag 未占用、无在途 Release。`v0.1.6` 执行恢复和上传 artifact 的步骤均被跳过；只读查看四 App 均为 `Stopped`，web 标签键仍只有原发布检查点，无恢复或日常水位；迁移 Job CLI 列表仍为原 6 条终态记录、2 条无结束时间。本次未启动服务、未查询数据库；这些读回不证明旁路写入者已隔离或旧业务操作已全部对账。

**正式发布已发起**：14:57 +08:00 用户明确授权创建 Release。已发布并读回[正式不可变 Release v0.1.7](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.7)，Tag 精确绑定 `C`，UTC 窗口与上述一致。[Actions 50244236678/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50244236678) 的只读候选检查成功，恢复 job 等待 `aca-test-bootstrap`。未代批，尚未开始 Azure 恢复、迁移或 App 更新。

**审批前待确认**：旁路隔离与现场对账、业务接受证据及 Test 发布审核。确认后由独立 reviewer 在当次 Environment 审批填写 `approve 50244236678/1`，并确保仍有至少 135 分钟供准备入口使用（北京时间最迟 17:00 进入准备，审批应提前留足调度时间）。

**15:30 后实际结果（取代上述等待审批状态）**：[运行 50244236678/1](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/50244236678) 已失败，错误 `recovery_complete/TypeError`；恢复检查点已到 `update-api`。ARM 只读显示本次 preflight、bootstrap、upgrade 三个 Job 成功，API 新 revision 已创建，四 App 均停止。当前数据库 schema、门闩和旁路写入者须另行对账。失败发生在有副作用后，**禁止 Re-run、另发自动恢复 Release、重置检查点或启动旧版**；需修复缺陷，并经 Architect 制定和人类批准适用于该现场的续接方案。详见[Dev 记录](../development/dev-aca-cloud-deployment.md)。
