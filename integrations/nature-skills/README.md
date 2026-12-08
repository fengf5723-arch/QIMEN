# Nature Skills integration

This adapter dynamically discovers installed Nature Skills, creates locked handoff packages,
and audits returned prose. It never modifies or copies Nature Skill source code and never claims
that a prepared handoff was actually invoked.

Runtime implementation lives in `cumcm_lab.paper_strategy`; these files are stable integration
entry points and contracts. Missing skills produce `NATURE_SKILL_UNAVAILABLE` while the internal
paper workflow remains usable.
