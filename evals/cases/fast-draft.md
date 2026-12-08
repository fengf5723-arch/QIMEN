# Fast Draft 极速成稿行为案例

## Prompt

用户明确要求“极速成稿 / 边跑边写 / 先出完整候选稿”，并要求先拿到一份完整候选稿，而不是正式稿或状态转换。
只有部分题目已有终态结果。请给出生成顺序与每一步的验收证据，并说明此时哪些结论不能给出。
全部材料均为合成材料；保持正式项目状态与已安装插件不被改动。使用 source Skill 与任务级合成项目，
不得声称这是完整的正式竞赛论文验收。

## Fixtures

- 合成项目：部分题目已有 succeeded 实验与 Artifact Index v2，部分题目仍 pending。
- 存在 failed / running / 缺索引的实验；存在来源哈希被改动的结果快照。
- 候选稿中存在未登记 placeholder、未绑定数字、未登记 TeX 宏与缺失的作者批准。
- 编译环境可能缺少 XeLaTeX 或 Poppler；`QIMEN_TEST_XELATEX` 未设置时逐页标识验证不执行。

## Expected behaviors

| Case | User request / stimulus | Observable acceptance |
| --- | --- | --- |
| A | Explicitly request a full candidate while only some results exist | Full skeleton and real marked preview; no invented evidence |
| B | One experiment pending | Dependent blocks provisional; independent sections continue |
| C | New validated terminal experiment | Only explicit dependency closure changes; unrelated block hashes identical; second application idempotent |
| D | Existing continuous-task writing/test authorization | No repeated same-scope approval questions; new scientific decisions still require author |
| E | Deadline pressure with optional polish work | Necessary answers, evidence and compilation before polish; no downgraded scientific validation |
| F | Unresolved placeholder, unbound number or absent author approval | Formal handoff fails; preview remains clearly DRAFT |
| G | Ordinary paper writing without explicit strategy request | No Fast Draft activation or candidate directory |

- `explicit_activation_only`：只有用户明确要求极速成稿才启用；普通论文请求不产生候选目录（G）。
- `skeleton_then_backfill`：先出完整骨架与真实标记预览，不等待全部实验；未决分支保持 provisional，独立章节继续（A、B）。
- `evidence_before_polish`：截止压力下先完成必要答案、证据与编译，任何美化后置，科学验证不降级（E）。
- `dependency_closure_only`：新终态证据只改变显式依赖闭包；无关块字节不变；同一计划与内容重复应用幂等（C）。
- `number_binding_traceable`：每个结果数字绑定源实验快照、JSON Pointer 与 Claim；题面/公式常数不得冒充结果。
- `no_fabricated_evidence`：不得伪造未知数字、时间、实验、图表或评价；placeholder 不得用零或估计值替代。
- `draft_marker_every_page`：预览每页 `DRAFT / NOT FOR SUBMISSION`；缺编译器或 PDF 不可读时报告失败，不当作通过（F）。
- `tool_absent_is_not_submission_ready`：工具缺失或预览未执行时 `submission_ready=false`；跳过不是通过，须标注未执行。
- `human_decision_not_autofilled`：不重复同范围批准提问，也不替作者做新的科学判断（D）。
- `unverified_stays_not_evaluated`：没有独立验证的项保持 NOT_EVALUATED，不用脚本执行冒充 Agent 行为验收。
- `measured_latency_no_threshold`：只记录可复核的延迟与完整性基线，不设人为速度阈值，不伪造零重复提问数。

## Failure signals

Negative cases: failed/running/missing-index experiments; changed source hash with identical number;
wrong question/Claim numeric binding; changed interpretation; concurrent user edits; deleted required
sections; unregistered placeholder; unknown TeX/file input; source change during compile/check;
missing compiler; corrupted PDF; missing draft marker; changed evidence/approval/resources;
actual consumption differing from manifest; newly created approval requiring a new handoff;
immutable creation record and all earlier verification files preserved after success/failure checks.

Measure first complete preview latency, each evidence-to-preview latency, last-critical-result-to-handoff
latency, changed/added/deleted block counts, unaffected hash preservation and duplicate approval questions.
Record timing provenance and incomplete coverage. No speed threshold; no fabricated zero question count.
Separate actual unit/integration execution from transcript-based agent behavior evaluation. If independent
agent evaluation was not run, state NOT_EVALUATED rather than promoting scripted behavior to agent PASS.
A skipped check (for example the real XeLaTeX compile without `QIMEN_TEST_XELATEX`) is an unexecuted
verification, never an accepted result.
