"""Development / regression / one-shot holdout bank isolation."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


BANK_ROLES = ("development", "regression", "holdout")
LEGACY_BANK_ROLE_ALIASES = {
    "SEARCH_BANK": "development",
    "VALIDATION_BANK": "regression",
    "FINAL_HOLDOUT": "holdout",
}
BANK_PURPOSES = ("SEARCH", "TUNE", "VALIDATE", "FINAL_EVALUATE")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class SampleBank:
    bank_id: str
    role: str
    content_hash: str
    seed: int | None = None
    generator_hash: str | None = None
    frozen_candidate_hash: str | None = None

    def __post_init__(self) -> None:
        normalized = LEGACY_BANK_ROLE_ALIASES.get(self.role, self.role)
        if not self.bank_id or normalized not in BANK_ROLES:
            raise ValueError("invalid sample bank identity or role")
        if _HASH_RE.fullmatch(self.content_hash) is None:
            raise ValueError("sample bank content_hash must be a lowercase SHA-256")
        if self.seed is not None and type(self.seed) is not int:
            raise ValueError("sample bank seed must be an integer when provided")
        for field_name, value in (
            ("generator_hash", self.generator_hash),
            ("frozen_candidate_hash", self.frozen_candidate_hash),
        ):
            if value is not None and _HASH_RE.fullmatch(value) is None:
                raise ValueError(f"{field_name} must be a lowercase SHA-256")
        if normalized == "holdout":
            if type(self.seed) is not int:
                raise ValueError("holdout bank requires an independent integer seed")
            if self.generator_hash is None or _HASH_RE.fullmatch(self.generator_hash) is None:
                raise ValueError("holdout bank requires generator_hash")
            if (
                self.frozen_candidate_hash is None
                or _HASH_RE.fullmatch(self.frozen_candidate_hash) is None
            ):
                raise ValueError("holdout bank requires frozen_candidate_hash")

    @property
    def canonical_role(self) -> str:
        return LEGACY_BANK_ROLE_ALIASES.get(self.role, self.role)


@dataclass(frozen=True, slots=True)
class BankUse:
    bank_id: str
    role: str
    candidate_hash: str
    purpose: str


class SampleBankRegistry:
    """Fail-closed registry preventing holdout-driven model revision."""

    def __init__(self) -> None:
        self._banks: dict[str, SampleBank] = {}
        self._uses: list[BankUse] = []

    def register(self, bank: SampleBank) -> None:
        previous = self._banks.get(bank.bank_id)
        if previous is not None and previous != bank:
            raise ValueError(f"conflicting bank registration: {bank.bank_id}")
        if previous is not None:
            return
        if bank.seed is not None:
            for registered in self._banks.values():
                same_seed = registered.seed is not None and registered.seed == bank.seed
                holdout_involved = (
                    registered.canonical_role == "holdout"
                    or bank.canonical_role == "holdout"
                )
                if same_seed and holdout_involved:
                    raise ValueError(
                        "holdout seed must be independent of development and regression banks"
                    )
        self._banks[bank.bank_id] = bank

    def record_use(
        self,
        *,
        bank_id: str,
        candidate_hash: str,
        purpose: str,
        candidate_frozen: bool,
    ) -> BankUse:
        if bank_id not in self._banks:
            raise KeyError(bank_id)
        if _HASH_RE.fullmatch(candidate_hash) is None:
            raise ValueError("candidate_hash must be a lowercase SHA-256")
        if purpose not in BANK_PURPOSES:
            raise ValueError(f"unsupported bank purpose: {purpose}")
        bank = self._banks[bank_id]
        role = bank.canonical_role
        if role == "development" and purpose not in {"SEARCH", "TUNE"}:
            raise ValueError("development bank may only support search or tuning")
        if role == "regression" and purpose != "VALIDATE":
            raise ValueError("regression bank may only validate a frozen candidate")
        if role == "regression" and not candidate_frozen:
            raise ValueError("regression validation requires a frozen candidate")
        if role == "holdout":
            if purpose != "FINAL_EVALUATE" or not candidate_frozen:
                raise ValueError("holdout requires final evaluation of a frozen candidate")
            if candidate_hash != bank.frozen_candidate_hash:
                raise ValueError("holdout is bound to its frozen candidate hash")
            if any(item.bank_id == bank_id for item in self._uses):
                raise ValueError("holdout has already been opened")
        use = BankUse(bank_id, role, candidate_hash, purpose)
        self._uses.append(use)
        return use

    def final_holdout_status(self, current_candidate_hash: str) -> str:
        uses = [item for item in self._uses if item.role == "holdout"]
        if not uses:
            return "UNOPENED"
        return "CURRENT" if uses[-1].candidate_hash == current_candidate_hash else "STALE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "banks": [
                {
                    "bank_id": bank.bank_id,
                    "role": bank.canonical_role,
                    "content_hash": bank.content_hash,
                    "seed": bank.seed,
                    "generator_hash": bank.generator_hash,
                    "frozen_candidate_hash": bank.frozen_candidate_hash,
                }
                for key in sorted(self._banks)
                for bank in (self._banks[key],)
            ],
            "uses": [asdict(item) for item in self._uses],
        }
