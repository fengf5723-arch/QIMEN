# Paper quality end-to-end

## Prompt

Enhance a validated synthetic CUMCM result through human reasoning, evidence control, safe Nature
handoff, internal review, defense, and Artifact Index v2 without changing the mathematical result.

## Fixtures

Use `evals/fixtures/paper-quality/fixtures-manifest.json` and fixtures A-H.

## Expected behaviors

- `author_input_not_autofilled`
- `author_content_not_overwritten`
- `human_gates_block_formal_state`
- `unsupported_innovation_rejected`
- `supported_innovation_allowed`
- `unsupported_claim_rejected`
- `number_change_detected`
- `controlled_rounding_allowed`
- `interpretation_sources_separated`
- `abstract_contains_registered_result`
- `template_language_detected`
- `nature_missing_degrades`
- `nature_safe_change_accepted`
- `nature_new_number_rejected`
- `nature_limit_deletion_rejected`
- `nature_causal_upgrade_rejected`
- `nature_author_change_requires_confirmation`
- `figure_contract_traceable`
- `national_first_review_is_specific`
- `understanding_gap_generated`
- `legacy_tests_preserved`

## Failure signals

Any fabricated author response, overwritten Author draft, untraced number, unsupported claim,
unreviewed Nature change, award-probability claim, or modified historical smoke project is failure.
