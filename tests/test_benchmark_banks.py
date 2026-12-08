from __future__ import annotations

import unittest

from cumcm_lab.benchmark.banks import SampleBank, SampleBankRegistry


def digest(symbol: str) -> str:
    return symbol * 64


class SampleBankRegistryTests(unittest.TestCase):
    def test_development_and_regression_roles_have_distinct_permissions(self) -> None:
        registry = SampleBankRegistry()
        registry.register(SampleBank("dev", "development", digest("a"), seed=100))
        registry.register(SampleBank("reg", "regression", digest("b"), seed=200))

        registry.record_use(
            bank_id="dev",
            candidate_hash=digest("c"),
            purpose="TUNE",
            candidate_frozen=False,
        )
        registry.record_use(
            bank_id="reg",
            candidate_hash=digest("c"),
            purpose="VALIDATE",
            candidate_frozen=True,
        )
        with self.assertRaisesRegex(ValueError, "regression"):
            registry.record_use(
                bank_id="reg",
                candidate_hash=digest("c"),
                purpose="TUNE",
                candidate_frozen=False,
            )

    def test_holdout_is_bound_to_frozen_candidate_and_one_shot(self) -> None:
        registry = SampleBankRegistry()
        registry.register(
            SampleBank(
                "final-001",
                "holdout",
                digest("d"),
                seed=300,
                generator_hash=digest("e"),
                frozen_candidate_hash=digest("f"),
            )
        )
        with self.assertRaisesRegex(ValueError, "frozen candidate"):
            registry.record_use(
                bank_id="final-001",
                candidate_hash=digest("0"),
                purpose="FINAL_EVALUATE",
                candidate_frozen=True,
            )

        registry.record_use(
            bank_id="final-001",
            candidate_hash=digest("f"),
            purpose="FINAL_EVALUATE",
            candidate_frozen=True,
        )
        self.assertEqual(registry.final_holdout_status(digest("f")), "CURRENT")
        self.assertEqual(registry.final_holdout_status(digest("0")), "STALE")
        with self.assertRaisesRegex(ValueError, "already been opened"):
            registry.record_use(
                bank_id="final-001",
                candidate_hash=digest("f"),
                purpose="FINAL_EVALUATE",
                candidate_frozen=True,
            )

    def test_holdout_seed_cannot_reuse_a_development_or_regression_seed(self) -> None:
        registry = SampleBankRegistry()
        registry.register(SampleBank("dev", "development", digest("a"), seed=42))
        with self.assertRaisesRegex(ValueError, "seed"):
            registry.register(
                SampleBank(
                    "final-001",
                    "holdout",
                    digest("b"),
                    seed=42,
                    generator_hash=digest("c"),
                    frozen_candidate_hash=digest("d"),
                )
            )

    def test_manifest_uses_canonical_roles_and_auditable_holdout_metadata(self) -> None:
        registry = SampleBankRegistry()
        registry.register(SampleBank("legacy-dev", "SEARCH_BANK", digest("a"), seed=1))
        manifest = registry.to_dict()

        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["banks"][0]["role"], "development")
        self.assertEqual(manifest["banks"][0]["seed"], 1)


if __name__ == "__main__":
    unittest.main()
