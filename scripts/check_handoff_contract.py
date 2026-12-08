"""Check the Handoff Contract for code and schema self-consistency.

The Handoff Contract is producer-neutral by design: ``contracts/handoff.py``
defines the manifest, ``schemas/handoff-manifest.schema.json`` publishes it, and
every producer registers through the same ``register_producer`` /
``verify_handoff`` entry points.  This gate proves that those layers still
agree, and that no single producer has been hard-wired into the architecture.

Rules:

1. The schema file exists, is valid JSON, is accepted as a draft 2020-12 JSON
   Schema, and its ``required`` set equals exactly the keys ``build_handoff``
   writes -- one missing key and one extra key are both failures.
2. ``HANDOFF_STATUS`` equals the ``verification_status`` enum.
3. ``PURPOSE_GATE_OWNER`` covers every ``CONSUMPTION_PURPOSES`` entry and claims
   no purpose outside it.
4. Every capability in ``INTERNAL_PROVIDER_CAPABILITIES`` has a
   ``_CAPABILITY_DETAILS`` definition bound to the handoff contract, and no
   detail entry is orphaned.
5. Every registered producer (after importing the producer modules) resolves in
   the provider registry, declares its capability in that registry, and uses a
   capability that the capability vocabulary actually declares.
6. No source function binds handoff verification to a single producer.  Names
   such as ``verify_fast_draft_handoff`` are refused, because they make the
   architecture single-producer instead of producer-neutral.

The gate never guesses: anything it cannot read or resolve is reported as
``UNKNOWN`` and the run does not pass.  Exit codes: 0 pass, 1 fail, 2 unknown.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent

CHECK_SCHEMA_FILE = "schema_file"
CHECK_SCHEMA_VALIDITY = "schema_validity"
CHECK_REQUIRED_KEYS = "required_keys"
CHECK_STATUS_ENUM = "verification_status_enum"
CHECK_PURPOSES = "consumption_purposes"
CHECK_CAPABILITIES = "capability_details"
CHECK_PRODUCERS = "registered_producers"
CHECK_PRODUCER_NAMES = "producer_specific_names"

#: Modules whose import performs producer registration.  Registration is a side
#: effect of importing the producer, so the gate must import it before it can
#: judge whether the registry and the adapters agree.
PRODUCER_MODULES: tuple[str, ...] = ("cumcm_lab.paper_strategy.fast_draft",)

#: Source trees scanned for producer-specific handoff entry points.
SOURCE_ROOTS: tuple[str, ...] = ("src", "scripts", "integrations", ".agents/skills")

#: A producer-specific verifier is a name that binds a verification verb, the
#: word "handoff" and one producer identity together.
VERIFICATION_VERBS: tuple[str, ...] = (
    "verify",
    "revalidate",
    "validate",
    "check",
    "consume",
    "audit",
    "gate",
)

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_UNKNOWN = 2


def finding(code: str, detail: str) -> dict[str, str]:
    """Build one finding record."""

    return {"code": code, "detail": detail}


def outcome(check: str, findings: list[dict[str, str]], status: str | None = None) -> dict[str, Any]:
    """Wrap one check as a report entry, defaulting PASS/FAIL from findings."""

    resolved = status or ("FAIL" if findings else "PASS")
    return {
        "check": check,
        "status": resolved,
        "finding_count": len(findings),
        "findings": findings,
    }


def validate_json_schema(document: dict[str, Any]) -> list[dict[str, str]]:
    """Return findings when ``document`` is not a valid JSON Schema."""

    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError

    try:
        Draft202012Validator.check_schema(document)
    except SchemaError as exc:
        first_line = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        return [finding("HANDOFF_SCHEMA_INVALID", first_line)]
    return []


def load_schema(path: Path) -> tuple[dict[str, Any] | None, list[dict[str, str]] | None]:
    """Read the schema document; ``None`` findings means it was read."""

    if not path.is_file():
        return None, [finding("HANDOFF_SCHEMA_MISSING", path.as_posix())]
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [finding("HANDOFF_SCHEMA_UNREADABLE", f"{type(exc).__name__}: {exc}")]
    if not isinstance(document, dict):
        return None, [finding("HANDOFF_SCHEMA_NOT_OBJECT", path.as_posix())]
    return document, None


def required_key_findings(
    required: Iterable[str],
    produced: Iterable[str],
    properties: Iterable[str],
) -> list[dict[str, str]]:
    """Compare the schema ``required`` set with the keys the code writes."""

    required_set = set(required)
    produced_set = set(produced)
    property_set = set(properties)
    findings: list[dict[str, str]] = []
    for key in sorted(required_set - produced_set):
        findings.append(
            finding(
                "HANDOFF_REQUIRED_KEY_NOT_PRODUCED",
                f"schema requires {key!r} but build_handoff never writes it",
            )
        )
    for key in sorted(produced_set - required_set):
        findings.append(
            finding(
                "HANDOFF_PRODUCED_KEY_NOT_REQUIRED",
                f"build_handoff writes {key!r} but the schema does not require it",
            )
        )
    for key in sorted(produced_set - property_set):
        findings.append(
            finding(
                "HANDOFF_PRODUCED_KEY_NOT_DECLARED",
                f"build_handoff writes {key!r} but the schema has no property for it",
            )
        )
    return findings


def coverage_findings(
    declared: Iterable[str],
    covering: Iterable[str],
    missing_code: str,
    extra_code: str,
    label: str,
) -> list[dict[str, str]]:
    """Compare a declared vocabulary with the table that must cover it."""

    declared_set = set(declared)
    covering_set = set(covering)
    findings = [
        finding(missing_code, f"{label} {item!r} has no definition")
        for item in sorted(declared_set - covering_set)
    ]
    findings.extend(
        finding(extra_code, f"definition {item!r} is not declared by any {label}")
        for item in sorted(covering_set - declared_set)
    )
    return findings


def provider_token(provider_id: str) -> set[str]:
    """Return the name fragments that identify one producer in code."""

    base = provider_id
    if base.startswith("qimen-"):
        base = base[len("qimen-") :]
    base = base.split(".")[0]
    return {
        form
        for form in (base, base.replace("-", "_"), base.replace("-", ""), provider_id.replace("-", "_"))
        if len(form) >= 4
    }


def producer_specific_name_findings(sources: Iterable[Path], tokens: set[str]) -> list[dict[str, str]]:
    """Return source functions that hard-wire handoff verification to a producer."""

    findings: list[dict[str, str]] = []
    for path in sorted(sources):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            findings.append(
                finding("HANDOFF_SOURCE_UNREADABLE", f"{path.as_posix()}: {type(exc).__name__}: {exc}")
            )
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            lowered = node.name.lower()
            if "handoff" not in lowered:
                continue
            if not any(verb in lowered for verb in VERIFICATION_VERBS):
                continue
            matched = sorted(token for token in tokens if token in lowered)
            if matched:
                findings.append(
                    finding(
                        "HANDOFF_PRODUCER_SPECIFIC_VERIFIER",
                        f"{path.as_posix()}:{node.lineno} {node.name} binds the architecture "
                        f"to producer identity {matched[0]!r}; keep handoff verification producer-neutral",
                    )
                )
    return findings


def python_sources(root: Path) -> list[Path]:
    """Collect scannable Python sources, excluding caches."""

    sources: list[Path] = []
    for relative in SOURCE_ROOTS:
        base = root / relative
        if not base.is_dir():
            continue
        sources.extend(
            path for path in sorted(base.rglob("*.py")) if "__pycache__" not in path.parts
        )
    return sources


def import_contract(root: Path) -> tuple[Any | None, str]:
    """Import the contract module that belongs to ``root``."""

    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from _bootstrap import _has_bundle_markers, bootstrap_bundle
    except ImportError as exc:  # pragma: no cover - broken checkout
        return None, f"HANDOFF_BOOTSTRAP_UNAVAILABLE: {exc}"
    resolved_root = root.resolve()
    if not _has_bundle_markers(resolved_root) or not (
        resolved_root / "src" / "cumcm_lab" / "__init__.py"
    ).is_file():
        return None, f"HANDOFF_ROOT_NOT_BUNDLE: {resolved_root} is not an importable bundle"
    old_qimen = os.environ.get("QIMEN_BUNDLE_ROOT")
    old_cumcm = os.environ.get("CUMCM_BUNDLE_ROOT")
    os.environ["QIMEN_BUNDLE_ROOT"] = str(resolved_root)
    os.environ["CUMCM_BUNDLE_ROOT"] = str(resolved_root)
    try:
        bundle = bootstrap_bundle(resolved_root)
    except RuntimeError as exc:
        if old_qimen is None:
            os.environ.pop("QIMEN_BUNDLE_ROOT", None)
        else:
            os.environ["QIMEN_BUNDLE_ROOT"] = old_qimen
        if old_cumcm is None:
            os.environ.pop("CUMCM_BUNDLE_ROOT", None)
        else:
            os.environ["CUMCM_BUNDLE_ROOT"] = old_cumcm
        return None, str(exc)
    if bundle != resolved_root:
        return None, f"HANDOFF_ROOT_NOT_BUNDLE: {resolved_root} is not the importable bundle {bundle}"
    loaded = sys.modules.get("cumcm_lab")
    if loaded is not None:
        loaded_file = getattr(loaded, "__file__", None)
        if not loaded_file or not Path(loaded_file).resolve().is_relative_to(resolved_root):
            for mod_name in [
                key
                for key in list(sys.modules)
                if key == "cumcm_lab" or key.startswith("cumcm_lab.")
            ]:
                sys.modules.pop(mod_name, None)
    try:
        return importlib.import_module("cumcm_lab.contracts.handoff"), ""
    except Exception as exc:  # noqa: BLE001 - an unimportable contract is undecidable
        return None, f"HANDOFF_CONTRACT_IMPORT_FAILED: {type(exc).__name__}: {exc}"


def import_module(name: str) -> tuple[Any | None, str]:
    """Import an optional module, returning the reason it was unavailable.

    Import-time failures outside this gate's control are reported as an
    ``UNKNOWN`` reason instead of crashing the run; the exception type and
    message are always recorded, so nothing is swallowed silently.
    """

    try:
        return importlib.import_module(name), ""
    except Exception as exc:  # noqa: BLE001 - any import failure is undecidable
        return None, f"{name}: {type(exc).__name__}: {exc}"


def check_schema_layer(root: Path, contract: Any) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Run the schema-file and schema-validity checks."""

    schema_name = getattr(contract, "HANDOFF_SCHEMA", "handoff-manifest.schema.json")
    schema_path = root / "schemas" / schema_name
    checks: list[dict[str, Any]] = []
    document, errors = load_schema(schema_path)
    if errors is not None:
        checks.append(outcome(CHECK_SCHEMA_FILE, errors))
        checks.append(
            outcome(
                CHECK_SCHEMA_VALIDITY,
                [finding("HANDOFF_SCHEMA_UNDECIDABLE", f"cannot validate {schema_path.as_posix()}")],
                "UNKNOWN",
            )
        )
        return checks, None

    resource_findings: list[dict[str, str]] = []
    if contract is not None:
        try:
            resolved = contract.schema_root() / schema_name
        except (OSError, RuntimeError) as exc:
            # A resource-resolution failure is a finding, never a silent pass.
            resource_findings.append(
                finding("HANDOFF_SCHEMA_RESOURCE_UNRESOLVED", f"{type(exc).__name__}: {exc}")
            )
        else:
            if not resolved.is_file():
                resource_findings.append(
                    finding("HANDOFF_SCHEMA_RESOURCE_MISSING", resolved.as_posix())
                )
    checks.append(outcome(CHECK_SCHEMA_FILE, resource_findings))
    checks.append(outcome(CHECK_SCHEMA_VALIDITY, validate_json_schema(document)))
    return checks, document


def check_declared_keys(contract: Any, document: dict[str, Any]) -> dict[str, Any]:
    """Compare build_handoff output with the schema required/properties sets."""

    manifest = contract.build_handoff(
        producer="handoff-contract-probe",
        capability="probe.capability",
        task_id="handoff-contract-probe",
        claims=[],
        evidence=[],
        artifacts=[],
    )
    required = document.get("required")
    properties = document.get("properties")
    if not isinstance(required, list) or not all(isinstance(key, str) for key in required):
        return outcome(
            CHECK_REQUIRED_KEYS,
            [finding("HANDOFF_REQUIRED_UNDECIDABLE", "the schema declares no string 'required' array")],
            "UNKNOWN",
        )
    if not isinstance(properties, dict):
        return outcome(
            CHECK_REQUIRED_KEYS,
            [finding("HANDOFF_PROPERTIES_UNDECIDABLE", "the schema declares no 'properties' object")],
            "UNKNOWN",
        )
    findings = required_key_findings(required, manifest, properties)
    if document.get("additionalProperties") is not False:
        findings.append(
            finding(
                "HANDOFF_SCHEMA_ALLOWS_UNDECLARED_KEYS",
                "schema must set additionalProperties=false or undeclared keys pass silently",
            )
        )
    manifest_kind = properties.get("manifest_kind")
    expected_kind = manifest_kind.get("const") if isinstance(manifest_kind, dict) else None
    if expected_kind != manifest["manifest_kind"]:
        findings.append(
            finding(
                "HANDOFF_MANIFEST_KIND_DRIFT",
                f"schema const {expected_kind!r} != build_handoff value {manifest['manifest_kind']!r}",
            )
        )
    return outcome(CHECK_REQUIRED_KEYS, findings)


def check_status_enum(contract: Any, document: dict[str, Any]) -> dict[str, Any]:
    """Compare HANDOFF_STATUS with the published verification_status enum."""

    properties = document.get("properties")
    node = properties.get("verification_status") if isinstance(properties, dict) else None
    enum = node.get("enum") if isinstance(node, dict) else None
    if not isinstance(enum, list) or not enum or not all(isinstance(item, str) for item in enum):
        return outcome(
            CHECK_STATUS_ENUM,
            [finding("HANDOFF_STATUS_ENUM_UNDECIDABLE", "verification_status declares no string enum")],
            "UNKNOWN",
        )
    statuses = tuple(contract.HANDOFF_STATUS)
    findings = coverage_findings(
        statuses,
        enum,
        "HANDOFF_STATUS_NOT_PUBLISHED",
        "HANDOFF_STATUS_ENUM_UNDECLARED",
        "HANDOFF_STATUS value",
    )
    if len(set(statuses)) != len(statuses):
        findings.append(finding("HANDOFF_STATUS_DUPLICATED", "HANDOFF_STATUS repeats a value"))
    return outcome(CHECK_STATUS_ENUM, findings)


def check_purposes(contract: Any) -> dict[str, Any]:
    """Verify PURPOSE_GATE_OWNER covers CONSUMPTION_PURPOSES exactly."""

    purposes = tuple(contract.CONSUMPTION_PURPOSES)
    owners = dict(contract.PURPOSE_GATE_OWNER)
    findings = coverage_findings(
        purposes,
        owners,
        "HANDOFF_PURPOSE_WITHOUT_GATE_OWNER",
        "HANDOFF_GATE_OWNER_WITHOUT_PURPOSE",
        "consumption purpose",
    )
    for purpose, owner in sorted(owners.items()):
        if not isinstance(owner, str) or not owner.strip():
            findings.append(
                finding("HANDOFF_GATE_OWNER_EMPTY", f"purpose {purpose!r} claims an empty gate owner")
            )
    return outcome(CHECK_PURPOSES, findings)


def check_capabilities(contract: Any) -> dict[str, Any]:
    """Verify every declared internal capability has a capability definition."""

    producers, producers_error = import_module("cumcm_lab.contracts.producers")
    if producers is None:
        return outcome(
            CHECK_CAPABILITIES,
            [finding("HANDOFF_CAPABILITY_TABLE_UNREADABLE", producers_error)],
            "UNKNOWN",
        )
    declared = {
        capability
        for capabilities in producers.INTERNAL_PROVIDER_CAPABILITIES.values()
        for capability in capabilities
    }
    details = dict(producers._CAPABILITY_DETAILS)
    findings = coverage_findings(
        declared,
        details,
        "HANDOFF_CAPABILITY_UNDEFINED",
        "HANDOFF_CAPABILITY_DETAIL_ORPHANED",
        "declared capability",
    )
    contract_name = getattr(contract, "HANDOFF_SCHEMA", "handoff-manifest.schema.json")
    for name, detail in sorted(details.items()):
        if detail.contract != contract_name:
            findings.append(
                finding(
                    "HANDOFF_CAPABILITY_CONTRACT_DRIFT",
                    f"capability {name!r} binds contract {detail.contract!r} != {contract_name!r}",
                )
            )
    return outcome(CHECK_CAPABILITIES, findings)


def check_producers(contract: Any) -> dict[str, Any]:
    """Verify registered producers resolve in the provider registry."""

    import_errors: list[dict[str, str]] = []
    for module_name in PRODUCER_MODULES:
        _, error = import_module(module_name)
        if error:
            import_errors.append(finding("HANDOFF_PRODUCER_MODULE_UNREADABLE", error))
    if import_errors:
        return outcome(CHECK_PRODUCERS, import_errors, "UNKNOWN")

    registered = tuple(contract.registered_producers())
    if not registered:
        return outcome(
            CHECK_PRODUCERS,
            [
                finding(
                    "HANDOFF_PRODUCER_REGISTRATION_MISSING",
                    "importing " + ", ".join(PRODUCER_MODULES) + " registered no producer",
                )
            ],
        )

    capability_module, capability_error = import_module("cumcm_lab.contracts.capability")
    producers_module, producers_error = import_module("cumcm_lab.contracts.producers")
    if capability_module is None or producers_module is None:
        return outcome(
            CHECK_PRODUCERS,
            [finding("HANDOFF_PROVIDER_REGISTRY_UNREADABLE", capability_error or producers_error)],
            "UNKNOWN",
        )

    registry = capability_module.default_registry()
    vocabulary = set(producers_module.EXTERNAL_CAPABILITIES)
    for capabilities in producers_module.INTERNAL_PROVIDER_CAPABILITIES.values():
        vocabulary.update(capabilities)

    findings: list[dict[str, str]] = []
    for provider_id in registered:
        producer = contract.producer_for(provider_id)
        description = registry.describe(provider_id)
        if description is None:
            findings.append(
                finding(
                    "HANDOFF_PRODUCER_NOT_IN_REGISTRY",
                    f"registered producer {provider_id!r} is absent from the provider registry",
                )
            )
            continue
        if producer is not None and producer.capability not in description.capabilities:
            findings.append(
                finding(
                    "HANDOFF_PRODUCER_CAPABILITY_UNDECLARED",
                    f"{provider_id!r} handoff adapter claims {producer.capability!r}; "
                    f"the registry declares {list(description.capabilities)}",
                )
            )
        if producer is not None and producer.capability not in vocabulary:
            findings.append(
                finding(
                    "HANDOFF_PRODUCER_CAPABILITY_UNKNOWN",
                    f"{provider_id!r} claims capability {producer.capability!r} "
                    "that no capability table declares",
                )
            )
        if producer is not None and producer.provider_id != description.provider_id:
            findings.append(
                finding(
                    "HANDOFF_PRODUCER_IDENTITY_DRIFT",
                    f"{producer.provider_id!r} != registry identity {description.provider_id!r}",
                )
            )
    return outcome(CHECK_PRODUCERS, findings)


def check_producer_specific_names(root: Path, contract: Any) -> dict[str, Any]:
    """Refuse handoff entry points that name one producer."""

    tokens: set[str] = set()
    for provider_id in contract.registered_producers():
        tokens.update(provider_token(provider_id))
    producers_module, _ = import_module("cumcm_lab.contracts.producers")
    if producers_module is not None:
        for provider_id in producers_module.INTERNAL_PROVIDER_CAPABILITIES:
            tokens.update(provider_token(provider_id))

    sources = python_sources(root)
    if not sources:
        return outcome(
            CHECK_PRODUCER_NAMES,
            [finding("HANDOFF_SOURCES_UNDECIDABLE", f"no Python sources found under {root.as_posix()}")],
            "UNKNOWN",
        )
    if not tokens:
        return outcome(
            CHECK_PRODUCER_NAMES,
            [
                finding(
                    "HANDOFF_PRODUCER_TOKENS_UNDECIDABLE",
                    "no producer identity is registered, so producer-specific names cannot be judged",
                )
            ],
            "UNKNOWN",
        )
    return outcome(CHECK_PRODUCER_NAMES, producer_specific_name_findings(sources, tokens))


def run(root: Path) -> dict[str, Any]:
    """Run every handoff-contract check against ``root``."""

    contract, contract_error = import_contract(root)
    checks: list[dict[str, Any]] = []
    if contract is None:
        checks.append(
            outcome(
                CHECK_PRODUCERS,
                [finding("HANDOFF_CONTRACT_MODULE_UNREADABLE", contract_error)],
                "UNKNOWN",
            )
        )
    schema_checks, document = check_schema_layer(root, contract)
    checks.extend(schema_checks)
    if contract is not None and document is not None:
        checks.append(check_declared_keys(contract, document))
    else:
        checks.append(
            outcome(
                CHECK_REQUIRED_KEYS,
                [finding("HANDOFF_REQUIRED_KEYS_UNDECIDABLE", contract_error or "schema unreadable")],
                "UNKNOWN",
            )
        )
    if contract is not None and document is not None:
        checks.append(check_status_enum(contract, document))
    else:
        checks.append(
            outcome(
                CHECK_STATUS_ENUM,
                [finding("HANDOFF_STATUS_ENUM_UNDECIDABLE", contract_error or "schema unreadable")],
                "UNKNOWN",
            )
        )
    builders = (
        (CHECK_PURPOSES, check_purposes),
        (CHECK_CAPABILITIES, check_capabilities),
        (CHECK_PRODUCERS, check_producers),
    )
    for check_id, builder in builders:
        if contract is None:
            checks.append(
                outcome(
                    check_id,
                    [finding("HANDOFF_CONTRACT_MODULE_UNREADABLE", contract_error)],
                    "UNKNOWN",
                )
            )
            continue
        checks.append(builder(contract))
    if contract is None:
        checks.append(
            outcome(
                CHECK_PRODUCER_NAMES,
                [finding("HANDOFF_CONTRACT_MODULE_UNREADABLE", contract_error)],
                "UNKNOWN",
            )
        )
    else:
        checks.append(check_producer_specific_names(root, contract))

    findings = [entry for check in checks for entry in check["findings"]]
    statuses = {check["status"] for check in checks}
    if "FAIL" in statuses:
        status = "FAIL"
    elif "UNKNOWN" in statuses:
        status = "UNKNOWN"
    else:
        status = "PASS"
    return {
        "check": "handoff_contract",
        "root": root.as_posix(),
        "schema": f"schemas/{getattr(contract, 'HANDOFF_SCHEMA', 'handoff-manifest.schema.json')}",
        "checks": checks,
        "findings": findings,
        "finding_count": len(findings),
        "failed_checks": sum(1 for check in checks if check["status"] == "FAIL"),
        "unknown_checks": sum(1 for check in checks if check["status"] == "UNKNOWN"),
        "status": status,
        "passed": status == "PASS",
    }


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    """Run the gate and report every finding."""

    args = parse_args()
    report = run(args.root.resolve())
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    for check in report["checks"]:
        for item in check["findings"]:
            print(f"[{check['status']}] {item['code']} {item['detail']}")
    print(
        json.dumps(
            {
                "check": report["check"],
                "status": report["status"],
                "checks": len(report["checks"]),
                "failed_checks": report["failed_checks"],
                "unknown_checks": report["unknown_checks"],
                "finding_count": report["finding_count"],
                "passed": report["passed"],
            },
            ensure_ascii=False,
        )
    )
    if report["status"] == "PASS":
        return EXIT_PASS
    return EXIT_FAIL if report["status"] == "FAIL" else EXIT_UNKNOWN


if __name__ == "__main__":
    raise SystemExit(main())
