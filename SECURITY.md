# Security & Competition Data Privacy Policy

## Supported Versions

Security fixes and integrity patches are applied to the latest active release line:

| Version | Supported |
| --- | --- |
| `1.0.x` | Yes |
| `< 1.0.0` | No |

---

## Reporting a Security Vulnerability

**Please do not report security vulnerabilities through public GitHub Issues or Pull Requests.**

Instead, please use GitHub's **Private Vulnerability Reporting** channel:

- Open a private security advisory at:
  `https://github.com/fengf5723-arch/QIMEN/security/advisories/new`

Please include:

1. Affected QIMEN version or commit SHA, OS, and Python version.
2. Clear description of the vulnerability class (e.g., path traversal outside project root, command injection via LaTeX/Typst/YAML/CLI arguments, unsafe deserialization, or credential/data leakage).
3. Minimal sanitized reproduction steps or proof-of-concept (using synthetic data only).
4. Suggested mitigation if known.

### Response Timeline

- **Acknowledgment**: Within 72 hours.
- **Triage & Impact Assessment**: Within 7 business days.
- **Fix & Coordinated Disclosure**: Security fixes are released as a patch version with credit to the reporter (unless anonymity is requested).

---

## Security Architecture Guarantees

QIMEN is designed around conservative, local-first boundaries:

- **External Project Isolation**: Modeling projects, raw datasets, and build outputs live outside the repository/bundle root (`workspace/` and `work/` are gitignored and excluded from release artifacts).
- **Read-Only Raw Data**: `data/raw/` is treated as immutable; derived datasets and manifests are written to separate output paths.
- **Path-Safety Validation**: Packaging (`qimen delivery pack`), typesetting (`typeset_formal`, `conference`), and artifact indexing reject path traversal (`..`) and prevent writing release ZIPs over project roots.
- **No Silent Binary Downloads**: QIMEN inspects host-installed `xelatex`, `pdflatex`, `latexmk`, `perl`, `typst`, `MATLAB`, or `OriginPro` on demand and never silently downloads or executes third-party installers during CLI or agent runs.
- **Secret & Personal-Path Hygiene Gate**: `scripts/check_public_release.py` and `scripts/build_release.py` scan for `.env` files, private keys, API tokens, and personal user directory paths before packaging.

---

## Competition Data Privacy & Academic Compliance

If you use QIMEN during a live mathematical modeling contest (CUMCM, MCM/ICM, APMCM, MathorCup, Huawei Cup, etc.) or thesis work:

1. **Never upload active competition materials publicly**: Do not attach active contest problem PDFs, proprietary datasets, team control numbers, school names, or unpublished drafts to public GitHub Issues, Discussions, or Pull Requests.
2. **Sanitize bug reports**: Redact local file paths, team identifiers, and private numbers before pasting `qimen doctor --json` or stack traces.
3. **Follow official AI disclosure rules**: QIMEN provides `qimen delivery pack --emit-ai-tex` and structured trace logs (`qimen-trace.jsonl`) to help teams transparently document AI tool usage in accordance with each competition's current-year rules.

---

## 安全漏洞与竞赛数据隐私说明（中文摘要）

- **漏洞私密上报**：如发现路径穿越、命令注入、反序列化或敏感信息泄漏等安全问题，请勿在公开 Issue 中披露，请通过 GitHub Private Security Advisory（`https://github.com/fengf5723-arch/QIMEN/security/advisories/new`）私密提交。
- **赛题与隐私隔离**：活跃竞赛期间请勿将官方赛题附件、原始数据、未公开论文、参赛队号或个人路径提交到公开仓库或 Issue；提交报错日志前请先脱敏并使用合成数据复现。
- **AI 合规声明**：请严格遵守当年官方竞赛对 AI 工具的披露要求，可使用 `qimen delivery pack --emit-ai-tex` 如实整理独立匿名 AI 使用说明。
