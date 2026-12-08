# Isolated Clean Replay

Clean Replay 只用于测试结构发现过程，不用于复现历史最优。执行前在宿主环境建立只含原题、原始数据
和明确允许 Skill 的物化目录；所有文件改用 `source-001.*` 形式，manifest 不记录源文件名。

可运行：

```text
python .agents/skills/qimen-insight/scripts/prepare_clean_replay.py --source-root <raw-input-root> --destination <new-empty-workspace> --allow problem:<relative-problem-file> --allow raw_data:<relative-data-file>
```

目录已含文件时脚本拒绝覆盖。输出包含 `REPLAY_VISIBLE_FILES`、`REPLAY_ALLOWED_HASHES`、
`REPLAY_DENIED_PATHS` 与 `CONTAMINATION_STATUS`。

仅物化目录时状态为 `PREPARED_NOT_ISOLATED`。只有运行器实际限制可读 workspace root 为该目录，并在
调用时明确传入 `--executor-isolation-confirmed`，才可标 `CLEAN`。如果父仓库、历史文件名、答案、
论文、review、innovation 或 prior-result 仍可见，必须标污染；不能靠“请勿打开”代替隔离。

Replay Agent 只枚举 manifest 的 visible files。仅明确教学模式输出不泄露预期答案的
Thinking Opportunity，在 `USER_INSIGHT_REQUIRED` 暂停该分支；普通协作可以提出 AI 候选和判别验证。
所有模式均不得把历史候选作为 prompt 或测试期待值。
