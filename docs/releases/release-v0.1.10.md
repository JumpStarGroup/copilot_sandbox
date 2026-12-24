# v0.1.10 ACA 测试环境续接发布（Actions 最终核验失败，需安全收尾）

- 任务：`aca-cloud-deployment` / [Issue #1](https://github.com/JumpStarGroup/copilot_sandbox/issues/1)。
- 目录：`C:\source\copilot_sandbox.worktrees\wechat-acp-integration-copilot-sandbox`；分支 `agents/aca-actions-existing-env`。
- 输入：[需求 r17](../requirements/req-aca-cloud-deployment.md)、[已批准设计 r16.1](../design/design-aca-cloud-deployment.md#r16-1-reuse-inspect)、[QA-R16-04](../testing/test-aca-cloud-deployment.md)、[Dev 记录](../development/dev-aca-cloud-deployment.md)。
- 候选：main `ef41861eee487f4ef274535cf5e8d46cf6626f96`；PR #40 由 JumpXStar 独立批准合并，candidate CI `51007638216` 成功；caller 固定受信工作流 B6=`d921d53040e90f503c9307888eff099fcb3d427e`。Entra 与 GitHub `aca-test-bootstrap` subject 已读回匹配 B6。
- 正式 Release：[v0.1.10](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.10)，创建时间 `2026-12-22T08:22:24Z`，候选 SHA 与 main 一致。窗口 `2026-12-22T08:00:00Z–16:00:00Z`；60+25 分钟预算在创建前通过本地同源 parser 校验。
- 当次 `aca-test-bootstrap` 环境审批由 JumpXStar 完成；环境规则禁止发起者自批。
- 业务/环境负责人 DevOps-zhuang 于 2026-12-22 16:21 +08:00 确认系统从 12-21 至今未使用并授权 12-22 全天更新窗口，覆盖 r16.1 的 `2026-12-21T06:09:20Z` 连续隔离起点。DBA 依据为只读 Job `job-mysql-bootstrap-es9p5zi`（12-21 03:06:16Z，schema 0009、fenced、无 inflight、idle）及固定 inspect `h21ig94`（12-21 06:09:20Z，`schema_current/fenced`）；本次 reopen 在开门前再次验证数据库状态。

## 正式 Release 说明

```text
## Features
- None (continue the v0.1.7 ACA test environment recovery; no new application features).
## Fixes
- Resume the failed v0.1.7 recovery by adopting the verified inspect execution job-sandbox-first-migration-h21ig94 without starting a new inspect (#39, design r16.1).
- Retry idempotent ARM GET and Log Analytics queries at most once on network errors; writes are never retried (#39). Caller pinned to trusted workflow d921d53 (#40).
- Business acceptance: DevOps-zhuang (庄大侠, business owner) accepted this ACA test environment continuation update.
## Migration and downtime
Continuation: v0.1.7/50244236678/1
DBA verification: read-only job-mysql-bootstrap-es9p5zi 2026-12-21T03:06:16Z (0009, fenced, inflight empty, idle) + inspect h21ig94 06:09:20Z schema_current/fenced
External writer isolation: owner DevOps-zhuang confirmed system unused since 2026-12-21 (before 06:09:20Z) through now; isolation held until release completes
Mode: maintenance
Schema: 0004_pat_credential -> 0009_keepalive_rules
Window: 2026-12-22T08:00:00Z to 2026-12-22T16:00:00Z
- ACA test environment stays unavailable until the four Apps are verified; the final step reopens the release gate (one gate-row write, no DDL). Conditional keepalive dispatch stays disabled unless separately approved.
```

## 执行结果

- [Actions run 51009766448](https://github.com/JumpStarGroup/copilot_sandbox/actions/runs/51009766448)：
  - `Verify first Release candidate` 成功。
  - `Validate incident evidence and inspect with the failed run owner` 成功；复核复用固定 inspect `h21ig94`。
  - `Save one-time continuation evidence` 成功。
  - `Revalidate evidence and continue recovery` 失败，错误 `bootstrap_continuation_application_verification_failed`。工作流最终结论为 `failure`。
- 未重复 inspect，未执行 schema migration。唯一 reopen Job execution `job-sandbox-first-migration-rp1dmvj` 于 `2026-12-22T08:35:12Z` 成功；Log Analytics 中唯一回执于 `08:35:05Z` 精确为 `reopen / 50244236678-1-reopen / 0009_keepalive_rules -> 0009_keepalive_rules / opened / gate=open`。
- web 资源上的续接检查点目前为 `verify`，`release-checkpoint` 成功水位不存在。
- ARM 失败后读回：worker、keepalive、web 为本次 `r51009766448-a1` revision；API 保持原 `ca-sandbox-api--r50244236678-a1` revision。四个 active revision 当前均为 `Healthy/Provisioned`，副本运行；主页 HTTP 200、`/api/health` 为 `status=ok,database=ok`、`/healthz` HTTP 200。backend digest=`sha256:918604f4bd417dbc97af0a12b83b382e7d4d08e751293a20846af17399c5c395`，web digest=`sha256:57d41d819953cdcfb07f13e0727723c440b343dfdc692640047d12d0eb806a07`。

## 缺陷、风险与后续门禁

- 高概率根因是 web 按需扩缩容与最终单次健康检查的竞态，尚未捕获失败瞬间逐 App 快照。系统日志在 `2026-12-22T08:40:25Z` 记录 `ca-sandbox-web` 的正常 `KEDAScaleTargetDeactivated`。当前 `aca_release.py` 的 `ready()` 在 web 为零副本时探测 `/healthz` 后仍返回 `None`；`aca_bootstrap.py` final check 以一次性 `all(az.ready(...))` 验证，可能在 web scale-to-zero 时误判失败。当前手动只读探测会唤醒 web，不能代替失败时快照或自动化回归。
- 这是一次部分完成但正式失败的 Release：环境已 reopen，应用当前健康，Actions 失败，release watermark 未写。不得把当前健康状态描述为 Release 成功。
- **禁止**重跑 v0.1.10、自动创建 v0.1.11、改写检查点/标签、手动补写成功水位、关闭/重开数据库 gate 或回退应用。attempt=1 已消费，现场已有 `verify` 检查点和 open 回执。
- 需 Architect/Dev 设计并实现严格限制于此现场的安全收尾/恢复路径，同时修复 web scale-to-zero final-check 竞态；Test 独立验证后再走受保护 PR、信任/caller 更新及新审批。未获审核批准前不再写云端。
- Test 审核及发布后独立 Web 专项/回归：**待完成**；本记录不是 Test sign-off、业务验收补充或生产发布结论。
- Issue 阶段评论已同步并读回：[7944166478](https://github.com/JumpStarGroup/copilot_sandbox/issues/1#issuecomment-7944166478)。

## 收尾进展（2026-12-22 20:55 +08:00）

- 用户选择方案 1：先完成 v0.1.10 安全收尾，再单独开启功能开关。
- 收尾实现及竞态修复见 [PR #41](https://github.com/JumpStarGroup/copilot_sandbox/pull/41) 与[设计 r16.2 草案](../design/design-aca-cloud-deployment.md#r16-2-closeout)；本机真实环境只读预演通过，唯一拟写为与原 run 相同的 `verified` + `closed` 水位。
- 仍待：r16.2 批准、Test 独立验证、PR 合并与 CI、OIDC 切换、`v0.1.11` Closeout Release 及当次审批。在此之前 v0.1.10 仍为失败状态，现场保持不变。

## 收尾结果（2026-12-23）

- v0.1.11 收尾因 MySQL 夜间停机零写入失败；启动 MySQL 后 [v0.1.12](https://github.com/JumpStarGroup/copilot_sandbox/releases/tag/v0.1.12)（run 51230989000）成功，写入 `verified` 与 v0.1.10 `closed` 水位。**v0.1.10 续接正式完成。**
- 随后作为单独配置变更开启 PAT 更新与微信绑定开关（见 Dev 记录 2026-12-23 10:55）。Test 发布后独立 Web 专项/回归仍待完成。
