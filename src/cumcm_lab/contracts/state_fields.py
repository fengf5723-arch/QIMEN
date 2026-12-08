"""Machine-readable registry of the state names and state fields QIMEN owns.

A Skill document may only ask an agent to produce a name that appears here, and
only in the way this registry allows:

``derived``
    QIMEN computes the value from other state (a state transition, a classifier,
    a certifier).  Nobody sets it directly, so a document must describe the
    derivation instead of assigning the field.

``writable``
    A named QIMEN API accepts the value as an explicit input and validates its
    preconditions (a state machine transition target, a validated constructor or
    setter argument).  A document may ask for it, but only through that API.

``readonly``
    A constant, enum member or documentation label.  QIMEN exposes no API that
    takes it as an input, so a document may mention or report it but must not
    require an agent to set it.

The registry is data, not authority: it never redefines a state machine rule.
It only states, in one place, where each name is declared and which code path is
allowed to write it.  ``scripts/check_state_writeability.py`` verifies every
claim here against the real source tree and fails when a Skill text requires a
write that has no legal path.

Reference format used by ``definition``/``writer``: ``<repo-relative path>::<symbol>``.
Several references may be joined with ``"; "``; every one of them must resolve.
``<symbol>`` is a module-level name or ``Class.method``.  For ``.md``/``.json``
files the symbol part records the section that defines the name and is verified
by literal presence.
"""

from __future__ import annotations

from dataclasses import dataclass

KIND_DERIVED = "derived"
KIND_WRITABLE = "writable"
KIND_READONLY = "readonly"
KINDS: tuple[str, ...] = (KIND_DERIVED, KIND_WRITABLE, KIND_READONLY)

_MAX = "src/cumcm_lab/math_intuition"
_RA = "src/cumcm_lab/research_agent"
_PS = "src/cumcm_lab/paper_strategy"
_REASONING = "src/cumcm_lab/reasoning"

ROOTS_DEFINITION = "src/cumcm_lab/contracts/roots.py::ROOT_SEMANTICS"
RESEARCH_STATE_DEFINITION = f"{_RA}/types.py::ResearchState"
RESEARCH_TRANSITION = f"{_RA}/state_machine.py::ResearchStateMachine.transition"
PROJECT_STATE_DEFINITION = "src/cumcm_lab/experiments/state.py::STATE_ORDER"
PROJECT_TRANSITION = "src/cumcm_lab/experiments/state.py::advance_state"
ORCHESTRATOR_STATUS = f"{_RA}/orchestrator.py::should_enter_research_loop"
INSIGHT_STATE_DEFINITION = f"{_MAX}/human_insight.py::InsightWorkflowState"
INSIGHT_DOC = ".agents/skills/qimen-insight/references/refine-mode.md"
ROUTER_DOC = ".agents/skills/qimen-router/references/refine-mode.md"


@dataclass(frozen=True, slots=True)
class StateField:
    """One registered state name, its owner, its kind and its legal writer."""

    name: str
    owner: str
    kind: str
    writer: str
    doc: str
    definition: str = ""
    attribute: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        if not self.name or self.name.strip() != self.name or not self.name.isascii():
            raise ValueError(f"state field name must be a bare ASCII token: {self.name!r}")
        if self.name.upper() != self.name:
            raise ValueError(f"state field name must be upper case: {self.name!r}")
        if self.kind not in KINDS:
            raise ValueError(f"{self.name}: unknown kind {self.kind!r}")
        if not self.owner:
            raise ValueError(f"{self.name}: owner is required")
        if not self.definition:
            raise ValueError(f"{self.name}: definition is required")
        if not self.doc.strip():
            raise ValueError(f"{self.name}: doc is required")
        if self.kind in {KIND_DERIVED, KIND_WRITABLE} and not self.writer:
            raise ValueError(f"{self.name}: {self.kind} name requires an explicit writer")
        if self.kind == KIND_READONLY and self.writer:
            raise ValueError(
                f"{self.name}: a readonly name has no writer; explain the absence in doc"
            )

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "owner": self.owner,
            "kind": self.kind,
            "writer": self.writer,
            "definition": self.definition,
            "attribute": self.attribute,
            "doc": self.doc,
            "note": self.note,
        }


def _root(name: str, doc: str, *, owner: str = "src/cumcm_lab/contracts/roots.py") -> StateField:
    return StateField(
        name=name, owner=owner, kind=KIND_READONLY, writer="", doc=doc,
        definition=ROOTS_DEFINITION,
    )


def _research_state(name: str, doc: str = "") -> StateField:
    return StateField(
        name=name,
        owner=f"{_RA}/types.py",
        kind=KIND_WRITABLE,
        writer=RESEARCH_TRANSITION,
        doc=doc or "Research Agent local state; only a policy-checked transition enters it.",
        definition=RESEARCH_STATE_DEFINITION,
    )


def _project_state(name: str) -> StateField:
    return StateField(
        name=name,
        owner="src/cumcm_lab/experiments/state.py",
        kind=KIND_WRITABLE,
        writer=PROJECT_TRANSITION,
        doc=(
            "Project workflow state; advance_state() requires per-state evidence before it "
            "writes the transition."
        ),
        definition=PROJECT_STATE_DEFINITION,
    )


_RESEARCH_STATES: tuple[StateField, ...] = (
    _research_state("PROBLEM_INGEST"),
    _research_state("PROBLEM_ANALYSIS"),
    _research_state("MATH_ABSTRACTION"),
    _research_state("STRUCTURE_DISCOVERY"),
    _research_state(
        "USER_INSIGHT_REQUIRED",
        "Research state AND InsightWorkflowState; entered by ResearchStateMachine.transition "
        "or derived by expose_thinking_opportunity in teaching mode. Entering it is also what "
        "makes STOP_USER_REASONING_PATH true.",
    ),
    _research_state("MODEL_FORMALIZATION"),
    _research_state("MODEL_CLOSURE"),
    _research_state("EXPERIMENT_REQUIRED"),
    _research_state("EXPERIMENT_RUNNING"),
    _research_state("VALIDATION_REQUIRED"),
    _research_state("FIGURE_PLANNING"),
    _research_state("PAPER_DRAFT"),
    _research_state("PAPER_REVIEW"),
    _research_state("VISUAL_QA"),
    _research_state("DELIVERY_READY"),
    _research_state("BLOCKED"),
    _research_state("COMPLETE"),
)

_PROJECT_STATES: tuple[StateField, ...] = (
    _project_state("INTAKE"),
    _project_state("PROBLEM_PARSED"),
    _project_state("DATA_AUDITED"),
    _project_state("BASELINE_READY"),
    _project_state("MODEL_SELECTED"),
    _project_state("IMPLEMENTED"),
    _project_state("VALIDATED"),
    _project_state("PAPER_DRAFTED"),
    _project_state("REVIEWED"),
    _project_state("SUBMISSION_READY"),
)

_ROOTS: tuple[StateField, ...] = (
    _root(
        "REPO_ROOT",
        "Development repository root; optional and absent in a portable install.",
    ),
    _root(
        "BUNDLE_ROOT",
        "Resource root resolved by RuntimeRoots from an explicit context, the "
        "CUMCM_BUNDLE_ROOT environment variable or a portable bundle marker. Read-only "
        "for Skills: nothing may re-derive it from directory depth.",
    ),
    _root("SKILL_ROOT", "Directory of the Skill currently executing."),
    _root("PACKAGE_ROOT", "Installed cumcm_lab package directory."),
    _root(
        "PROJECT_ROOT",
        "The user's task project; owns scientific inputs, evidence and products.",
    ),
    _root("WORKSPACE_ROOT", "Scratch and diagnostic space; never a source of truth."),
    _root("OUTPUT_ROOT", "Write target for task products; never owns shared resources."),
    StateField(
        name="CUMCM_BUNDLE_ROOT",
        owner="src/cumcm_lab/runtime/origin.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Environment variable read by inspect_runtime_origin() to locate the bundle. It is "
            "an environment fact, never a value a Skill writes into a state record."
        ),
        definition="src/cumcm_lab/runtime/origin.py::inspect_runtime_origin",
    ),
)

_RESEARCH_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="STOP_USER_REASONING_PATH",
        owner=f"{_RA}/types.py",
        kind=KIND_DERIVED,
        writer=RESEARCH_TRANSITION,
        doc=(
            "StateSnapshot flag that stops the core innovation fork. Derived, never assigned: "
            "transition() writes stop_user_reasoning_path = (target is USER_INSIGHT_REQUIRED). "
            "The only legal way to make it true is to enter USER_INSIGHT_REQUIRED (in teaching "
            "mode that happens through expose_thinking_opportunity); a Skill must not set it."
        ),
        definition=f"{_RA}/types.py::StateSnapshot",
        attribute="stop_user_reasoning_path",
    ),
    StateField(
        name="RAW_USER_INSIGHT",
        owner=f"{_RA}/orchestrator.py",
        kind=KIND_DERIVED,
        writer=f"{_MAX}/human_insight.py::capture_raw_user_insight",
        doc=(
            "Missing-artifact token and InsightWorkflowState.RAW_USER_INSIGHT_CAPTURED marker. "
            "The raw user sentence is captured by capture_raw_user_insight() before any "
            "mathematical rewriting."
        ),
        definition=f"{_RA}/orchestrator.py::ResearchOrchestrator.route",
        attribute="raw_user_insight",
    ),
    StateField(
        name="TEST_FIXTURE",
        owner=f"{_RA}/state_machine.py",
        kind=KIND_DERIVED,
        writer=RESEARCH_TRANSITION,
        doc=(
            "Allowed insight_origin for automated smoke runs. Only the dry-run harness records "
            "it, and transition() rejects any other Agent-originated origin."
        ),
        definition=RESEARCH_TRANSITION,
        attribute="insight_origin",
    ),
)

_INSIGHT_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="THINKING_OPPORTUNITY",
        owner=f"{_MAX}/human_insight.py",
        kind=KIND_DERIVED,
        writer=f"{_MAX}/human_insight.py::expose_thinking_opportunity",
        doc=(
            "ThinkingOpportunity record. Derived by expose_thinking_opportunity(), which also "
            "enforces that all explanatory fields are present and, in teaching mode, that the "
            "question does not leak withheld answer terms."
        ),
        definition=f"{_MAX}/human_insight.py::ThinkingOpportunity",
        attribute="question_for_user",
    ),
    StateField(
        name="USER_JUDGMENT_REQUIRED",
        owner=f"{_MAX}/human_insight.py",
        kind=KIND_WRITABLE,
        writer=f"{_MAX}/human_insight.py::record_minimal_verification",
        doc=(
            "InsightWorkflowState entered only after a minimal verification ran; "
            "record_user_judgment() refuses to leave it without a human judgment."
        ),
        definition=INSIGHT_STATE_DEFINITION,
    ),
    StateField(
        name="USER_ORIGINATED",
        owner=f"{_MAX}/human_insight.py",
        kind=KIND_DERIVED,
        writer=f"{_MAX}/human_insight.py::capture_raw_user_insight",
        doc="InsightProvenance of the raw user sentence; recorded when the insight is captured.",
        definition=f"{_MAX}/human_insight.py::InsightProvenance",
        attribute="provenance",
    ),
    StateField(
        name="PAPER_CANDIDATE",
        owner=f"{_RA}/types.py",
        kind=KIND_DERIVED,
        writer=(
            f"{_MAX}/human_insight.py::record_user_judgment; "
            f"{_PS}/claim_ledger.py::_candidate_from_insight_artifact"
        ),
        doc=(
            "ClaimStatus/InsightStatus reached only after a human judgment or a Claim Ledger "
            "registration; it is never a free-standing label."
        ),
        definition=f"{_RA}/types.py::ClaimStatus",
    ),
)

_STRUCTURE_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="STRUCTURAL_INSIGHT",
        owner="src/cumcm_lab/innovation_reasoning.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/innovation_reasoning.py::build_structural_insight",
        doc=(
            "StructuralInsight note recorded before a model is frozen. Built from the probe "
            "records; missing probes are rejected instead of silently accepted."
        ),
        definition="src/cumcm_lab/innovation_reasoning.py::StructuralInsight",
    ),
    StateField(
        name="NO_USEFUL_STRUCTURE_FOUND",
        owner=f"{_MAX}/structure.py",
        kind=KIND_DERIVED,
        writer=(
            f"{_MAX}/structure.py::discover_structures; "
            "src/cumcm_lab/innovation_reasoning.py::build_structural_insight"
        ),
        doc=(
            "Verdict produced when every cheap probe reduced to the existing baseline; it is a "
            "finding, not a failure, and must not be used to force novelty."
        ),
        definition=f"{_MAX}/structure.py::discover_structures",
    ),
    StateField(
        name="STRUCTURE_PROBE_INCOMPLETE",
        owner=f"{_MAX}/structure.py",
        kind=KIND_DERIVED,
        writer=f"{_MAX}/structure.py::assess_structure_probe",
        doc="Advisory verdict for a probe record with missing parts; never a project gate.",
        definition=f"{_MAX}/structure.py::assess_structure_probe",
    ),
    StateField(
        name="STRUCTURE_DEPTH_INSUFFICIENT",
        owner=f"{_MAX}/structure.py",
        kind=KIND_DERIVED,
        writer=f"{_MAX}/structure.py::assess_structure_depth",
        doc="Advisory verdict for a structure consequence chain that is missing steps.",
        definition=f"{_MAX}/structure.py::assess_structure_depth",
    ),
    StateField(
        name="CONDITIONALLY_PROVED",
        owner=f"{_MAX}/guess_prove_verify.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "TheoreticalStatus vocabulary. It is a value inside a verified record, not a field "
            "an agent sets; only theoretical_status=... on the builder chooses it."
        ),
        definition=f"{_MAX}/guess_prove_verify.py::TheoreticalStatus",
    ),
    StateField(
        name="EMPIRICAL_ONLY",
        owner=f"{_MAX}/guess_prove_verify.py",
        kind=KIND_READONLY,
        writer="",
        doc="TheoreticalStatus vocabulary for a claim that only numerical checks support.",
        definition=f"{_MAX}/guess_prove_verify.py::TheoreticalStatus",
    ),
    StateField(
        name="NUMERICALLY_SUPPORTED",
        owner=f"{_MAX}/human_insight.py",
        kind=KIND_READONLY,
        writer="",
        doc="Derivation/relation vocabulary for numerical support without proof.",
        definition=f"{_MAX}/human_insight.py::DERIVATION_STATUSES",
    ),
    StateField(
        name="ANALYTICALLY_DERIVED",
        owner=INSIGHT_DOC,
        kind=KIND_READONLY,
        writer="",
        doc=(
            "PROOF STATUS label listed by the insight Skill. QIMEN has no machine-readable "
            "definition for it; TheoreticalStatus owns PROVED / CONDITIONALLY_PROVED / "
            "PLAUSIBLE / EMPIRICAL_ONLY."
        ),
        definition=INSIGHT_DOC,
        note="doc-only label: no code definition, no writer, must not be required as a write.",
    ),
    StateField(
        name="EMPIRICALLY_OBSERVED",
        owner=INSIGHT_DOC,
        kind=KIND_READONLY,
        writer="",
        doc=(
            "PROOF STATUS label listed by the insight Skill. QIMEN has no machine-readable "
            "definition for it; the closest owned status is EMPIRICAL_ONLY."
        ),
        definition=INSIGHT_DOC,
        note="doc-only label: no code definition, no writer, must not be required as a write.",
    ),
)

_FIGURE_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="NO_FIGURE_NEEDED",
        owner="src/cumcm_lab/figures/semantics.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/figures/semantics.py::assess_figure_value",
        doc=(
            "Figure value-test decision produced when none of the five value questions holds; "
            "the planner consumes it instead of padding the paper with figures."
        ),
        definition="src/cumcm_lab/figures/semantics.py::assess_figure_value",
    ),
    StateField(
        name="FIGURE_VERDICT",
        owner="src/cumcm_lab/visual_evidence/critic.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
        doc=(
            "FigureCritique record, validated by parse_visual_critic_response(); a critic "
            "response missing a required field is rejected rather than partially accepted."
        ),
        definition="src/cumcm_lab/visual_evidence/critic.py::FigureCritique",
    ),
    StateField(
        name="PAPER_VALUE",
        owner="src/cumcm_lab/visual_evidence/critic.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
        doc="Required visual-critic verdict field (HIGH/MEDIUM/LOW) parsed and range-checked.",
        definition="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
    ),
    StateField(
        name="AI_STYLE_RISK",
        owner="src/cumcm_lab/visual_evidence/critic.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
        doc="Required visual-critic verdict field (LOW/MEDIUM/HIGH) parsed by the critic.",
        definition="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
    ),
    StateField(
        name="EVIDENCE_CLARITY",
        owner="src/cumcm_lab/visual_evidence/critic.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
        doc="Required visual-critic verdict field: 0-100 clarity score, bounded by the parser.",
        definition="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
    ),
    StateField(
        name="EXEMPLAR_LEVEL",
        owner="src/cumcm_lab/visual_evidence/critic.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
        doc="Required visual-critic verdict field (BELOW/CLOSE/STRONG) parsed by the critic.",
        definition="src/cumcm_lab/visual_evidence/critic.py::parse_visual_critic_response",
    ),
    StateField(
        name="MAX_VISUAL_REPAIR_ROUNDS",
        owner="src/cumcm_lab/visual_evidence/critic.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Module constant bounding the repair loop; the repair entry point rejects any "
            "round budget above it."
        ),
        definition="src/cumcm_lab/visual_evidence/critic.py::MAX_VISUAL_REPAIR_ROUNDS",
    ),
    StateField(
        name="SEMANTIC_COLORS",
        owner="src/cumcm_lab/figures/style.py",
        kind=KIND_READONLY,
        writer="",
        doc="Figure palette constant shared by the renderer; documents may only refer to it.",
        definition="src/cumcm_lab/figures/style.py::SEMANTIC_COLORS",
    ),
)

_REASONING_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="HARD_CONSTRAINT",
        owner="src/cumcm_lab/semantics/requirements.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Requirement classification owned by REQUIREMENT_CLASSES. A Skill classifies a "
            "requirement with it; QIMEN exposes no state field an agent writes."
        ),
        definition="src/cumcm_lab/semantics/requirements.py::REQUIREMENT_CLASSES",
    ),
    StateField(
        name="SOFT_CONSTRAINT",
        owner="src/cumcm_lab/semantics/requirements.py",
        kind=KIND_READONLY,
        writer="",
        doc="Requirement classification owned by REQUIREMENT_CLASSES.",
        definition="src/cumcm_lab/semantics/requirements.py::REQUIREMENT_CLASSES",
    ),
    StateField(
        name="MODEL_CLASS_REVISION_REQUIRED",
        owner=f"{_REASONING}/gate.py",
        kind=KIND_DERIVED,
        writer=f"{_REASONING}/gate.py::promote_model_candidate",
        doc=(
            "Gate verdict for an unresolved rival pair; it blocks promotion until a human "
            "repair confirmation exists."
        ),
        definition=f"{_REASONING}/gate.py::promote_model_candidate",
    ),
    StateField(
        name="CLOSURE_FAILED",
        owner=f"{_RA}/orchestrator.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Caller-supplied model-status token consumed by the research routing; the router "
            "recognises it but no QIMEN producer writes it in 1.0.1."
        ),
        definition=ORCHESTRATOR_STATUS,
        note="recognised status without a producer: document it as an input, not as a write.",
    ),
    StateField(
        name="ASSUMPTION_UNBOUND",
        owner=f"{_RA}/orchestrator.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Caller-supplied model-status token consumed by the research routing; load-bearing "
            "assumptions missing from the mathematics are reported through it."
        ),
        definition=ORCHESTRATOR_STATUS,
    ),
    StateField(
        name="INCOMPLETE",
        owner=f"{_RA}/orchestrator.py",
        kind=KIND_READONLY,
        writer="",
        doc="Caller-supplied model-status token consumed by the research routing.",
        definition=ORCHESTRATOR_STATUS,
    ),
    StateField(
        name="DEGENERACY_INCONSISTENT",
        owner=f"{_RA}/model_closure.py",
        kind=KIND_DERIVED,
        writer=f"{_RA}/model_closure.py::ModelClosureEngine.close",
        doc=(
            "Closure blocker produced when a degeneracy check contradicts the reduced model; "
            "the closure engine records it as a blocker instead of completing."
        ),
        definition=f"{_RA}/model_closure.py::ModelClosureEngine",
    ),
    StateField(
        name="NUMERICAL_CONSISTENCY",
        owner=f"{_REASONING}/physical_consistency.py",
        kind=KIND_DERIVED,
        writer=f"{_REASONING}/physical_consistency.py::assess_model_agreement",
        doc="Consistency-check family produced by the physical-consistency checks.",
        definition=f"{_REASONING}/physical_consistency.py::assess_model_agreement",
    ),
    StateField(
        name="PHYSICAL_CONSISTENCY",
        owner=f"{_REASONING}/physical_consistency.py",
        kind=KIND_DERIVED,
        writer=(
            f"{_REASONING}/physical_consistency.py::check_dimension_balance; "
            f"{_REASONING}/physical_consistency.py::check_limiting_case"
        ),
        doc="Consistency-check family produced by the physical-consistency checks.",
        definition=f"{_REASONING}/physical_consistency.py::check_dimension_balance",
    ),
    StateField(
        name="STRUCTURAL_CONSISTENCY",
        owner=f"{_REASONING}/physical_consistency.py",
        kind=KIND_DERIVED,
        writer=f"{_REASONING}/physical_consistency.py::check_mass_matrix",
        doc="Consistency-check family produced by the physical-consistency checks.",
        definition=f"{_REASONING}/physical_consistency.py::check_mass_matrix",
    ),
    StateField(
        name="SEMANTIC_CONSISTENCY",
        owner=f"{_REASONING}/physical_consistency.py",
        kind=KIND_DERIVED,
        writer=f"{_REASONING}/physical_consistency.py::check_coordinate_contract",
        doc="Consistency-check family produced by the physical-consistency checks.",
        definition=f"{_REASONING}/physical_consistency.py::check_coordinate_contract",
    ),
)

_EVIDENCE_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="PROVEN_GLOBAL_OPTIMUM",
        owner="src/cumcm_lab/optimization/certification.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/optimization/certification.py::certify_optimization_claim",
        doc=(
            "Strong optimisation verdict produced only when coverage and an exhaustion or bound "
            "argument are both present."
        ),
        definition="src/cumcm_lab/optimization/certification.py::certify_optimization_claim",
    ),
    StateField(
        name="BEST_OBSERVED",
        owner="src/cumcm_lab/optimization/certification.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/optimization/certification.py::certify_optimization_claim",
        doc=(
            "Weak optimisation verdict for a best-so-far result inside a truncated search "
            "domain; it never upgrades to a global-optimality claim."
        ),
        definition="src/cumcm_lab/optimization/certification.py::certify_optimization_claim",
    ),
    StateField(
        name="CERTIFIED_FEASIBLE",
        owner="src/cumcm_lab/statistics/probabilistic_feasibility.py",
        kind=KIND_DERIVED,
        writer=(
            "src/cumcm_lab/statistics/probabilistic_feasibility.py::"
            "certify_probabilistic_feasibility"
        ),
        doc="Probabilistic feasibility verdict produced by the certification routine.",
        definition=(
            "src/cumcm_lab/statistics/probabilistic_feasibility.py::"
            "certify_probabilistic_feasibility"
        ),
    ),
    StateField(
        name="UNCERTAIN_BOUNDARY",
        owner="src/cumcm_lab/statistics/probabilistic_feasibility.py",
        kind=KIND_DERIVED,
        writer=(
            "src/cumcm_lab/statistics/probabilistic_feasibility.py::"
            "certify_probabilistic_feasibility"
        ),
        doc="Verdict for a boundary that the registered budget cannot certify either way.",
        definition=(
            "src/cumcm_lab/statistics/probabilistic_feasibility.py::"
            "certify_probabilistic_feasibility"
        ),
    ),
    StateField(
        name="DATA_LIMITED",
        owner="src/cumcm_lab/statistics/probabilistic_feasibility.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/statistics/probabilistic_feasibility.py::diagnose_evidence_gap",
        doc="Evidence-gap diagnosis: only more independent data can settle the question.",
        definition="src/cumcm_lab/statistics/probabilistic_feasibility.py::diagnose_evidence_gap",
    ),
    StateField(
        name="MODEL_LIMITED",
        owner="src/cumcm_lab/statistics/probabilistic_feasibility.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/statistics/probabilistic_feasibility.py::audit_downstream_dependency",
        doc="Evidence-gap diagnosis: the model itself limits the conclusion.",
        definition=(
            "src/cumcm_lab/statistics/probabilistic_feasibility.py::audit_downstream_dependency"
        ),
    ),
    StateField(
        name="STRUCTURALLY_UNIDENTIFIED",
        owner="src/cumcm_lab/statistics/probabilistic_feasibility.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/statistics/probabilistic_feasibility.py::diagnose_evidence_gap",
        doc="Evidence-gap diagnosis: the target regime was never observed.",
        definition="src/cumcm_lab/statistics/probabilistic_feasibility.py::diagnose_evidence_gap",
    ),
    StateField(
        name="UNTRACED_NUMBER",
        owner=f"{_PS}/number_lint.py",
        kind=KIND_DERIVED,
        writer=f"{_PS}/number_lint.py::lint_text_numbers",
        doc=(
            "Number-lint verdict for a paper number without a Claim Ledger binding; it blocks "
            "formal paper states."
        ),
        definition=f"{_PS}/number_lint.py::lint_text_numbers",
    ),
)

_PAPER_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="CANONICAL_PAPER_AUTHORITY",
        owner=f"{_PS}/authority.py",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Module constant naming Paper Strategy as the paper authority; documents may quote "
            "it but nothing writes it."
        ),
        definition=f"{_PS}/authority.py::CANONICAL_PAPER_AUTHORITY",
    ),
    StateField(
        name="BENCHMARK_TECHNICAL_PAPER",
        owner=f"{_PS}/artifact_profiles.py",
        kind=KIND_DERIVED,
        writer=f"{_PS}/artifact_profiles.py::paper_artifact_metadata",
        doc=(
            "Artifact profile for a benchmark technical paper; it never advances a formal "
            "paper state."
        ),
        definition=f"{_PS}/artifact_profiles.py::paper_artifact_metadata",
    ),
    StateField(
        name="NATURE_SKILL_UNAVAILABLE",
        owner=f"{_PS}/nature_adapter.py",
        kind=KIND_DERIVED,
        writer=f"{_PS}/nature_adapter.py::create_handoff",
        doc="Handoff status recorded when no Nature provider is installed; it is never claimed.",
        definition=f"{_PS}/nature_adapter.py::create_handoff",
    ),
    StateField(
        name="COMPLETE_PREVIEW_DRAFT",
        owner=".agents/skills/qimen-typesetter/scripts/preview_fast_draft.py",
        kind=KIND_DERIVED,
        writer=".agents/skills/qimen-typesetter/scripts/preview_fast_draft.py::preview",
        doc=(
            "Preview report status owned by the typesetter preview script; it is a preview "
            "view, never a formal paper state or a frozen index milestone."
        ),
        definition="schemas/paper-draft-index.schema.json",
    ),
    StateField(
        name="HISTORY_INDEX_UNAVAILABLE",
        owner=ROUTER_DOC,
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Fallback label the router reports when the history index is absent. QIMEN has no "
            "machine-readable definition for it, so no Skill may require it as a state write."
        ),
        definition=ROUTER_DOC,
        note="doc-only label: no code definition, no writer, must not be required as a write.",
    ),
    StateField(
        name="CROSS_MODEL_SAFE",
        owner=ROUTER_DOC,
        kind=KIND_READONLY,
        writer="",
        doc="Documentation annotation marking an entry boundary that is safe across models.",
        definition=ROUTER_DOC,
        note="documentation annotation, not a state field.",
    ),
    StateField(
        name="WHEN_RESEARCH_LOOP_ACTIVATES",
        owner=ROUTER_DOC,
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Documentation label for the activation rules; the implementation is "
            "cumcm_lab.research_agent.should_enter_research_loop."
        ),
        definition=ROUTER_DOC,
        note="documentation annotation, not a state field.",
    ),
    StateField(
        name="WHEN_ROUTINE_PIPELINE_IS_ENOUGH",
        owner=ROUTER_DOC,
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Documentation label for the routine-pipeline rules; the implementation is "
            "cumcm_lab.research_agent.should_enter_research_loop."
        ),
        definition=ROUTER_DOC,
        note="documentation annotation, not a state field.",
    ),
)

_CONTRACT_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="NEEDS_HUMAN",
        owner="src/cumcm_lab/contracts/handoff.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/contracts/handoff.py::verify_handoff",
        doc=(
            "Handoff verification outcome (HANDOFF_STATUS) recorded when the evidence cannot "
            "be verified without a human decision; the verifier writes it, no caller sets it."
        ),
        definition="src/cumcm_lab/contracts/handoff.py::HANDOFF_STATUS",
    ),
    StateField(
        name="HUMANIZER_SKILL_UNAVAILABLE",
        owner=".agents/skills/qimen-trust/references/refine-mode.md",
        kind=KIND_READONLY,
        writer="",
        doc=(
            "Label the trust Skill records when the optional post-freeze humanizer provider "
            "is absent. It mirrors NATURE_SKILL_UNAVAILABLE but QIMEN has no machine-readable "
            "definition for it yet; the owned provider vocabulary is "
            "cumcm_lab.contracts.capability.PROVIDER_STATUS."
        ),
        definition=".agents/skills/qimen-trust/references/refine-mode.md",
        note="doc-only label: no code definition, no writer, must not be required as a write.",
    ),
)

_WORKFLOW_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="PARTIAL_COMPLETION",
        owner="src/cumcm_lab/history/pipeline.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/history/pipeline.py::HistoryPipeline._pipeline_summary",
        doc=(
            "Build status recorded when a historical corpus run completes its outputs "
            "before full regression validation is recorded; computed by the pipeline."
        ),
        definition="src/cumcm_lab/history/pipeline.py::HistoryPipeline._pipeline_summary",
    ),
    StateField(
        name="REPLAY_VISIBLE_FILES",
        owner=f"{_MAX}/clean_replay.py",
        kind=KIND_DERIVED,
        writer=f"{_MAX}/clean_replay.py::prepare_clean_replay",
        doc=(
            "Clean-replay report field listing the files visible to a replayed run; the "
            "replay preparation computes it from the allowed hashes and denied paths."
        ),
        definition=f"{_MAX}/clean_replay.py::prepare_clean_replay",
    ),
)


_HOST_CONTEXT_FIELDS: tuple[StateField, ...] = (
    StateField(
        name="CURRENT_STATE_STALE",
        owner="src/cumcm_lab/contracts/context_state.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/contracts/context_state.py::check",
        definition="src/cumcm_lab/contracts/context_state.py::check",
        doc="Derived handoff snapshot integrity verdict; never an agent-writable scientific state.",
    ),
    *(StateField(
        name=name,
        owner="src/cumcm_lab/agent/context_selection.py",
        kind=KIND_WRITABLE,
        writer="src/cumcm_lab/agent/context_selection.py::ContextSelection.__init__",
        definition="src/cumcm_lab/agent/context_selection.py::STATE_FIELDS",
        doc="Host retrieval task metadata validated by ContextSelection; not a scientific project state or authorization.",
    ) for name in ("CURRENT_GOAL", "CURRENT_BLOCKER", "CHANGED_FILES", "RELEVANT_DOMAIN",
                   "REQUIRED_EVIDENCE", "FORBIDDEN_AREAS")),
    *(StateField(
        name=name,
        owner="src/cumcm_lab/agent/context_selection.py",
        kind=KIND_DERIVED,
        writer="src/cumcm_lab/agent/context_selection.py::ContextSelection.verdict",
        definition="src/cumcm_lab/agent/context_selection.py::ContextSelection.verdict",
        doc="Derived from the host verdict plus evidence/dependency coverage; cannot certify scientific truth or bypass Trust.",
    ) for name in ("SUFFICIENT_CONTEXT", "MISSING_CONTEXT")),
)


#: Every registered name, in catalogue order.
STATE_FIELDS: tuple[StateField, ...] = (
    *_RESEARCH_STATES,
    *_PROJECT_STATES,
    *_ROOTS,
    *_RESEARCH_FIELDS,
    *_INSIGHT_FIELDS,
    *_STRUCTURE_FIELDS,
    *_FIGURE_FIELDS,
    *_REASONING_FIELDS,
    *_EVIDENCE_FIELDS,
    *_PAPER_FIELDS,
    *_CONTRACT_FIELDS,
    *_WORKFLOW_FIELDS,
    *_HOST_CONTEXT_FIELDS,
)


def _indexed() -> dict[str, StateField]:
    index: dict[str, StateField] = {}
    for entry in STATE_FIELDS:
        if entry.name in index:
            raise ValueError(f"duplicate state field registration: {entry.name}")
        index[entry.name] = entry
    return index


#: Name -> registration.  Documents and checkers must look names up here.
STATE_FIELD_INDEX: dict[str, StateField] = _indexed()

#: Names that a document may mention but must never require an agent to write.
READONLY_NAMES: tuple[str, ...] = tuple(
    entry.name for entry in STATE_FIELDS if entry.kind == KIND_READONLY
)

#: Names whose value QIMEN derives; a document must describe the derivation.
DERIVED_NAMES: tuple[str, ...] = tuple(
    entry.name for entry in STATE_FIELDS if entry.kind == KIND_DERIVED
)

#: Names that only a validated QIMEN API may write.
WRITABLE_NAMES: tuple[str, ...] = tuple(
    entry.name for entry in STATE_FIELDS if entry.kind == KIND_WRITABLE
)


def lookup(name: str) -> StateField | None:
    """Return the registration for ``name`` or ``None`` when it is unregistered."""

    return STATE_FIELD_INDEX.get(name)


__all__ = [
    "DERIVED_NAMES",
    "KINDS",
    "KIND_DERIVED",
    "KIND_READONLY",
    "KIND_WRITABLE",
    "READONLY_NAMES",
    "STATE_FIELDS",
    "STATE_FIELD_INDEX",
    "StateField",
    "WRITABLE_NAMES",
    "lookup",
]
