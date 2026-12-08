# One-Click Paper Agent

仅在用户明确要求一键成稿、或 CLI `qimen paper build` 时使用。不替代 Claim、实验、作者确认或提交门禁。

入口：

```text
qimen paper build --project <experiment-copy> --insight <file> --approve delivery.staging=<ref>
```

运行根为 `<project>/paper-run/<run_id>/`。用户原话写入 `insight/original.txt` 后不可覆盖。Nature 输出必须经 Handoff/Evidence，不得直接写入正式主张。已有正式论文只作对照，禁止整篇复制为输出。
