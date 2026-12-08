# HISTORICAL_CORPUS_VALIDATED

- 通过：20
- 失败：0

| 检查 | 状态 | 详情 |
|---|---|---|
| manifest_entries | PASS | 66 |
| source_hashes | PASS | no missing/hash mismatch |
| archive_failures | PASS | [] |
| unreadable_damaged_missing | PASS | unreadable=0 damaged=0 missing=0 |
| official_problem_count | PASS | 129 |
| problem_year_coverage | PASS | missing=[] extra=[] |
| problem_schema | PASS |  |
| problem_artifact_contract | PASS |  |
| question_ids_and_counts | PASS | questions=445; errors=[] |
| year_summaries | PASS | missing=[] |
| attachment_profiles | PASS | profiles=1647 errors=[] |
| checkpoint_resume_contract | PASS | completed=3562 failed=0 pending=0 errors=[] |
| index_schema | PASS | counts={'problems.jsonl': 129, 'questions.jsonl': 445, 'attachments.jsonl': 1647}; errors=[] |
| five_candidates | PASS | 5 |
| isolated_evaluation | PASS | {"baseline_relevance": 1.0, "evidence_traceability": 1.0, "model_candidate_relevance": 1.0, "model_piling_rate": 0.0, "question_dependency_accuracy": 0.777778, "retrieval_precision": 0.0, "retrieval_recall": 0.751852, "task_identification_precision": 0.333333, "task_identification_recall": 0.851852, "unsupported_capability_precision": 0.44444399999999995, "validation_plan_coverage": 1.0} |
| privacy_paths | PASS | [] |
| history_unit_tests | PASS | passed=13 failed=0 errors=0 |
| full_regression | PASS | passed=230 failed=0 errors=0 |
| eight_skill_validation | PASS | {"generated_at": "2026-08-02T15:19:01+00:00", "passed": 8, "failed": 0, "results": [{"skill": "cumcm-router", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-problem-analysis", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-data-modeling", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-code-experiment", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-paper-review", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-paper-strategy", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-coach", "passed": true, "returncode": 0, "detail": "Skill is valid!"}, {"skill": "cumcm-topic-selection", "passed": true, "returncode": 0, "detail": "Skill is valid!"}]} |
| historical_smoke_read_only | PASS | {"generated_at": "2026-08-02T15:19:59+00:00", "passed": 7, "failed": 0, "results": [{"project": "prediction-phase2-smoke", "passed": true, "detail": "prediction-phase2-smoke:81:2f3241fd20f3"}, {"project": "optimization-phase3-smoke", "passed": true, "detail": "optimization-phase3-smoke:427:81bf55667f96"}, {"project": "evaluation-phase4-smoke", "passed": true, "detail": "evaluation-phase4-smoke:679:e0da4d374f9b"}, {"project": "statistics-phase5-smoke", "passed": true, "detail": "statistics-phase5-smoke:299:5a264e2fd983"}, {"project": "stabilization-v0.5.1-smoke", "passed": true, "detail": "stabilization-v0.5.1-smoke:318:63ca8ce06f74"}, {"project": "phase6-artifact-v2-smoke", "passed": true, "detail": "v2=36, tree=b5d182ebee49"}, {"project": "paper-quality-v0.6.0-smoke", "passed": true, "detail": "[OK] Five paper smokes passed; prediction:EXP-Q1-006, optimization:EXP-Q1-008, statistics:EXP-QA-003, nature-unsafe:EXP-Q1-005, missing-author:EXP-Q1-005; tree=14fa545cc78b"}], "read_only_contract": "validators compare smoke tree hashes before and after"} |
