'''Cross-domain semantic checks for modeling-reasoning contracts.

These checks consume explicit semantic state. They do not infer correctness
from claim wording, model names, or attractive downstream metrics.
'''

from __future__ import annotations

from typing import Any


_TEMPORAL_SPLITS = frozenset(
    {
        'EXPANDING_WINDOW',
        'ROLLING_ORIGIN',
        'ROLLING_VALIDATION',
        'SLIDING_WINDOW',
        'TEMPORAL_HOLDOUT',
        'TIME_ORDERED_HOLDOUT',
    }
)
_LEAKING_FIT_SCOPES = frozenset(
    {'ALL_DATA', 'FULL_DATA', 'TRAIN_AND_TEST', 'WHOLE_DATASET'}
)


def _finding(code: str, severity: str, message: str) -> dict[str, str]:
    return {'code': code, 'severity': severity, 'message': message}


def semantic_quality_findings(
    contract: dict[str, Any], selected: dict[str, Any]
) -> list[dict[str, str]]:
    '''Return falsifiable semantic findings beyond structural schema checks.'''

    findings: list[dict[str, str]] = []
    data_design = contract.get('data_design', {})
    if not isinstance(data_design, dict):
        return findings

    if (
        data_design.get('structure') == 'TIME_SERIES'
        and data_design.get('split_strategy') not in _TEMPORAL_SPLITS
    ):
        findings.append(
            _finding(
                'MR_TEMPORAL_SPLIT_VIOLATION',
                'BLOCK',
                'time-series evidence must preserve temporal order',
            )
        )
    leakage_check = data_design.get('leakage_check', {})
    if isinstance(leakage_check, dict) and leakage_check.get('status') == 'FAILED':
        findings.append(
            _finding(
                'MR_TARGET_LEAKAGE',
                'BLOCK',
                'the declared data-leakage check failed',
            )
        )

    if data_design.get('preprocessing_fit_scope') in _LEAKING_FIT_SCOPES:
        findings.append(
            _finding(
                'MR_PREPROCESSING_LEAKAGE',
                'BLOCK',
                'learned preprocessing was fitted outside the training partition',
            )
        )

    metric = data_design.get('metric', {})
    if isinstance(metric, dict):
        reported = set(metric.get('reported_metrics', []))
        imbalance_aware = {
            'BALANCED_ACCURACY',
            'F1',
            'PR_AUC',
            'PRECISION',
            'RECALL',
            'ROC_AUC',
        }
        if (
            metric.get('class_balance') == 'IMBALANCED'
            and metric.get('primary') == 'ACCURACY'
            and reported.isdisjoint(imbalance_aware)
        ):
            findings.append(
                _finding(
                    'MR_METRIC_TASK_MISMATCH',
                    'BLOCK',
                    'imbalanced classification requires an imbalance-aware metric',
                )
            )

    extrapolation = data_design.get('extrapolation', {})
    if (
        isinstance(extrapolation, dict)
        and extrapolation.get('performed') is True
        and extrapolation.get('status')
        not in {'VALIDATED', 'EXTRAPOLATION_VALIDATED'}
    ):
        findings.append(
            _finding(
                'MR_EXTRAPOLATION_OUTSIDE_VALIDATED_SCOPE',
                'BLOCK',
                'out-of-domain extrapolation is not supported by validation evidence',
            )
        )

    missing_data = data_design.get('missing_data', {})
    if (
        isinstance(missing_data, dict)
        and missing_data.get('present') is True
        and missing_data.get('bias_assessed') is not True
    ):
        findings.append(
            _finding(
                'MR_MISSINGNESS_BIAS_UNRESOLVED',
                'NEEDS_HUMAN_DECISION',
                'material missingness requires an explicit bias assessment',
            )
        )

    sample_size = data_design.get('sample_size')
    feature_count = data_design.get('feature_count')
    complexity_control = data_design.get('complexity_control', {})
    if (
        isinstance(sample_size, int)
        and isinstance(feature_count, int)
        and sample_size < feature_count
        and selected.get('complexity') == 'COMPLEX'
        and isinstance(complexity_control, dict)
        and complexity_control.get('status') != 'CHECKED'
    ):
        findings.append(
            _finding(
                'MR_SAMPLE_COMPLEXITY_RISK',
                'NEEDS_HUMAN_DECISION',
                'model complexity exceeds the declared sample support without control evidence',
            )
        )

    identifiability = contract.get('identifiability', {})
    if (
        isinstance(identifiability, dict)
        and identifiability.get('status') == 'NON_IDENTIFIABLE'
        and identifiability.get('unique_parameter_claim') is True
    ):
        findings.append(
            _finding(
                'MR_IDENTIFIABILITY_CONTRADICTION',
                'BLOCK',
                'a non-identifiable model cannot support a unique parameter claim',
            )
        )
    if (
        isinstance(identifiability, dict)
        and identifiability.get('claim_type') == 'UNIQUE_PHYSICAL_SOURCE'
        and identifiability.get('unique_parameter_claim') is True
    ):
        assessment = identifiability.get('identification_assessment')
        source_supported = (
            isinstance(assessment, dict)
            and assessment.get('source_uniqueness') == 'UNIQUE_SUPPORTED'
            and assessment.get('alternative_mechanism_equivalence') == 'EXCLUDED'
            and assessment.get('structural_identifiability') == 'GLOBALLY_IDENTIFIABLE'
            and bool(assessment.get('evidence_refs'))
        )
        if not source_supported:
            findings.append(
                _finding(
                    'MR_UNIQUE_SOURCE_EVIDENCE_INSUFFICIENT',
                    'BLOCK',
                    'fit or observational association cannot identify a unique physical source without structural and rival-mechanism evidence',
                )
            )

    optimization = contract.get('optimization', {})
    if (
        isinstance(optimization, dict)
        and optimization.get('certificate') == 'PROVEN_GLOBAL_OPTIMUM'
    ):
        if optimization.get('method_class') not in {'EXACT', 'CERTIFYING'}:
            findings.append(
                _finding(
                    'MR_OPTIMALITY_CERTIFICATE_INFLATION',
                    'BLOCK',
                    'a global certificate requires an exact or certifying method',
                )
            )
        if optimization.get('engineering_feasibility') != 'VERIFIED':
            findings.append(
                _finding(
                    'MR_GLOBAL_CERTIFICATE_WITHOUT_FEASIBILITY',
                    'BLOCK',
                    'a global certificate cannot outrun independent feasibility evidence',
                )
            )
        if not optimization.get('evidence_refs'):
            findings.append(
                _finding(
                    'MR_OPTIMALITY_EVIDENCE_MISSING',
                    'BLOCK',
                    'a global certificate requires inspectable solver evidence',
                )
            )
        scope_certificate = optimization.get('scope_certificate')
        if not isinstance(scope_certificate, dict):
            findings.append(
                _finding(
                    'MR_OPTIMALITY_SCOPE_CERTIFICATE_MISSING',
                    'BLOCK',
                    'a global claim requires objective, domain and strictly-better-region certificates',
                )
            )
        else:
            required_scope_states = {
                'claim_state': 'PROVEN_GLOBAL_OPTIMUM',
                'objective_coverage': 'PASS',
                'domain_coverage': 'PASS',
                'strictly_better_region': 'PASS',
                'independent_feasibility': 'VERIFIED',
                'solver_certificate': 'PROVEN',
            }
            incomplete = any(
                scope_certificate.get(field) != expected
                for field, expected in required_scope_states.items()
            ) or not scope_certificate.get('evidence_refs')
            if incomplete:
                findings.append(
                    _finding(
                        'MR_OPTIMALITY_SCOPE_CERTIFICATE_INCOMPLETE',
                        'BLOCK',
                        'global optimality cannot outrun objective, decision-domain, or exclusion coverage',
                    )
                )

    baseline = contract.get('baseline', {})
    if isinstance(baseline, dict):
        if baseline.get('selected_outperforms') is True and not baseline.get(
            'evidence_refs'
        ):
            findings.append(
                _finding(
                    'MR_BASELINE_EVIDENCE_MISSING',
                    'NEEDS_HUMAN_DECISION',
                    'an outperform claim requires registered baseline evidence',
                )
            )
        if (
            selected.get('complexity') == 'COMPLEX'
            and baseline.get('selected_outperforms') is False
            and baseline.get('complexity_justified') is False
        ):
            findings.append(
                _finding(
                    'MR_COMPLEXITY_BENEFIT_CONTRADICTED',
                    'BLOCK',
                    'a losing complex model has no declared benefit over its baseline',
                )
            )

    robustness = contract.get('robustness', {})
    if isinstance(robustness, dict):
        structural = robustness.get('structural', {})
        if (
            isinstance(structural, dict)
            and structural.get('status') == 'FAILED'
            and structural.get('conclusion_changed') is True
            and robustness.get('claimed_scope') in {'COMPREHENSIVE', 'STRUCTURAL'}
        ):
            findings.append(
                _finding(
                    'MR_STRUCTURAL_ROBUSTNESS_CONTRADICTION',
                    'BLOCK',
                    'the robustness claim exceeds a failed structure-level check',
                )
            )

    validation = contract.get('validation', {})
    if isinstance(validation, dict) and not validation.get('falsification_paths'):
        findings.append(
            _finding(
                'MR_FALSIFICATION_PATH_MISSING',
                'REQUIRE_DISCLOSURE',
                'publishable reasoning must state at least one way the model could fail',
            )
        )

    if selected.get('model_class') == 'MECHANISTIC':
        methods = set(validation.get('methods', [])) if isinstance(validation, dict) else set()
        if 'CONSERVATION_CHECK' not in methods:
            findings.append(
                _finding(
                    'MR_MECHANISTIC_CONSERVATION_EVIDENCE_MISSING',
                    'REQUIRE_DISCLOSURE',
                    'a mechanistic model must expose its conservation check',
                )
            )

    objectives = contract.get('problem', {}).get('objectives', [])
    primary_objectives = [
        item
        for item in objectives
        if isinstance(item, dict) and item.get('priority') == 'PRIMARY'
    ]
    assumption_robustness = (
        robustness.get('assumption', {}) if isinstance(robustness, dict) else {}
    )
    if (
        len(primary_objectives) > 1
        and isinstance(assumption_robustness, dict)
        and (
            assumption_robustness.get('status') != 'PASSED'
            or not assumption_robustness.get('evidence_refs')
        )
    ):
        findings.append(
            _finding(
                'MR_MULTIOBJECTIVE_WEIGHT_SENSITIVITY_MISSING',
                'REQUIRE_DISCLOSURE',
                'a multi-objective collapse requires weight-sensitivity evidence',
            )
        )

    candidate_competition = contract.get('candidate_competition', {})
    if (
        isinstance(candidate_competition, dict)
        and candidate_competition.get('status') == 'STRUCTURALLY_DUPLICATE'
    ):
        findings.append(
            _finding(
                'MR_CANDIDATE_LAUNDERING',
                'NEEDS_HUMAN_DECISION',
                'renamed variants do not constitute independent candidate structures',
            )
        )

    for candidate in contract.get('candidate_models', []):
        if (
            isinstance(candidate, dict)
            and candidate.get('status') != 'SELECTED'
            and candidate.get('rejection_basis_status')
            in {'ARTIFICIAL', 'IRRELEVANT'}
        ):
            findings.append(
                _finding(
                    'MR_CANDIDATE_REJECTION_UNGROUNDED',
                    'NEEDS_HUMAN_DECISION',
                    'candidate rejection is explicitly unrelated to comparative evidence',
                )
            )
            break

    problem_types = set(contract.get('problem', {}).get('problem_types', []))
    if 'EVALUATION' in problem_types:
        assumptions = {
            item.get('assumption_id'): item
            for item in contract.get('assumptions', [])
            if isinstance(item, dict)
        }
        weighting_ids = {
            assumption_id
            for assumption_id, item in assumptions.items()
            if item.get('kind') == 'WEIGHTING_POLICY' and item.get('material') is True
        }
        if not weighting_ids.intersection(selected.get('assumption_ids', [])):
            findings.append(
                _finding(
                    'MR_WEIGHTING_POLICY_UNDECLARED',
                    'NEEDS_HUMAN_DECISION',
                    'evaluation weights must be a declared material assumption',
                )
            )

    experiment_binding = contract.get('experiment_binding', {})
    if (
        not isinstance(experiment_binding, dict)
        or experiment_binding.get('status') != 'BOUND'
    ):
        findings.append(
            _finding(
                'MR_EXPERIMENT_BINDING_MISSING',
                'REQUIRE_DISCLOSURE',
                'reasoning is not explicitly bound to a registered experiment',
            )
        )
    else:
        if experiment_binding.get('source_experiment') != contract.get(
            'source_experiment'
        ):
            findings.append(
                _finding(
                    'MR_EXPERIMENT_BINDING_MISMATCH',
                    'BLOCK',
                    'reasoning and experiment binding identify different runs',
                )
            )
        if not experiment_binding.get('evidence_refs'):
            findings.append(
                _finding(
                    'MR_EXPERIMENT_BINDING_EVIDENCE_MISSING',
                    'REQUIRE_DISCLOSURE',
                    'experiment binding requires an inspectable evidence reference',
                )
            )

    claim_semantics = contract.get('claim_semantics', {})
    if isinstance(claim_semantics, dict):
        causality = claim_semantics.get('causality', {})
        causal_levels = {
            'ASSOCIATIONAL': 0,
            'MECHANISTIC_ASSUMPTION': 1,
            'QUASI_CAUSAL': 2,
            'CAUSAL_IDENTIFIED': 3,
        }
        if isinstance(causality, dict):
            claim_status = causality.get('claim_status')
            evidence_status = causality.get('evidence_status')
            if (
                claim_status in causal_levels
                and evidence_status in causal_levels
                and causal_levels[claim_status] > causal_levels[evidence_status]
            ):
                findings.append(
                    _finding(
                        'MR_CAUSALITY_OVERCLAIM',
                        'BLOCK',
                        'causal claim status exceeds the declared identification evidence',
                    )
                )

        strength = claim_semantics.get('strength', {})
        strength_levels = {
            'HEURISTIC': 0,
            'EMPIRICAL': 1,
            'VALIDATED': 2,
            'ROBUST': 3,
            'PROVEN': 4,
        }
        if isinstance(strength, dict):
            claim_status = strength.get('claim_status')
            evidence_status = strength.get('evidence_status')
            if (
                claim_status in strength_levels
                and evidence_status in strength_levels
                and strength_levels[claim_status] > strength_levels[evidence_status]
            ):
                findings.append(
                    _finding(
                        'MR_CLAIM_EVIDENCE_STRENGTH_MISMATCH',
                        'BLOCK',
                        'claim strength exceeds the declared evidence strength',
                    )
                )

    return findings
