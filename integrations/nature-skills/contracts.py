"""Public constants for the CUMCM-to-Nature handoff contract."""

LOCKED_CONTENT = (
    "facts",
    "numbers",
    "experiments",
    "citations",
    "claim_strength",
    "author_views",
    "limitations",
    "terminology",
)

ALLOWED_CHANGES = (
    "grammar",
    "sentence_concision",
    "meaning_preserving_structure",
    "terminology_consistency",
    "figure_layout",
)

PROHIBITED_CHANGES = (
    "new_numbers",
    "new_models",
    "new_conclusions",
    "deleted_limitations",
    "stronger_claims",
    "changed_author_views",
    "new_citations",
    "causal_upgrade",
)
