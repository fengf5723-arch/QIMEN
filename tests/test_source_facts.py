"""Failure-driven tests for question-scoped source-fact authority."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.cumcm_lab.semantics.source_facts import SourceFactBook, SourceFactError


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fact(
    *,
    question: str,
    key: str,
    value,
    source_hash: str,
    status: str = "FACT",
    page: int | None = 1,
    depends_on: list[str] | None = None,
) -> dict:
    return {
        "key": key,
        "value": value,
        "unit": "box/day",
        "scope": question,
        "source_file": "problem/source.txt",
        "source_file_sha256": source_hash,
        "source_page": page,
        "source_label": f"{question} parameter table",
        "extraction_confidence": "HIGH",
        "status": status,
        "depends_on": list(depends_on or []),
    }


def write_document(directory: Path, question: str, facts: list[dict], **extra) -> Path:
    payload = {"schema_version": 1, "question_id": question, "facts": facts, **extra}
    path = directory / f"{question}.yaml"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class SourceFactBookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "problem").mkdir()
        self.source = self.root / "problem" / "source.txt"
        self.source.write_text("official source", encoding="utf-8")
        self.directory = self.root / "analysis" / "source-facts"
        self.directory.mkdir(parents=True)
        self.source_hash = sha256(self.source)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_question_scope_is_stable_in_a_b_a_order(self) -> None:
        write_document(
            self.directory,
            "QA",
            [fact(question="QA", key="weather.sunny", value=[5, 7], source_hash=self.source_hash)],
        )
        write_document(
            self.directory,
            "QB",
            [fact(question="QB", key="weather.sunny", value=[3, 4], source_hash=self.source_hash)],
        )
        book = SourceFactBook.from_directory(self.directory, authority_root=self.root)

        first_a = book.value("QA", "weather.sunny", expected_status="FACT")
        value_b = book.value("QB", "weather.sunny", expected_status="FACT")
        second_a = book.value("QA", "weather.sunny", expected_status="FACT")

        self.assertEqual((first_a, value_b, second_a), ([5, 7], [3, 4], [5, 7]))
        first_a[0] = 999
        self.assertEqual(book.value("QA", "weather.sunny"), [5, 7])

    def test_source_file_hash_mismatch_is_rejected(self) -> None:
        write_document(
            self.directory,
            "Q1",
            [fact(question="Q1", key="initial.cash", value=10000, source_hash="0" * 64)],
        )
        with self.assertRaisesRegex(SourceFactError, "SHA-256 mismatch"):
            SourceFactBook.from_directory(self.directory, authority_root=self.root)

    def test_unknown_future_version_is_rejected(self) -> None:
        path = write_document(
            self.directory,
            "Q1",
            [fact(question="Q1", key="initial.cash", value=10000, source_hash=self.source_hash)],
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["schema_version"] = 2
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(SourceFactError, "unsupported"):
            SourceFactBook.from_directory(self.directory, authority_root=self.root)

    def test_fact_assumption_and_derived_cannot_be_mixed(self) -> None:
        facts = [
            fact(question="Q1", key="price.water", value=5, source_hash=self.source_hash),
            fact(
                question="Q1", key="weather.probability", value=[0.6, 0.3, 0.1],
                source_hash=self.source_hash, status="ASSUMPTION", page=None,
            ),
            fact(
                question="Q1", key="cost.water", value=210, source_hash=self.source_hash,
                status="DERIVED", page=None, depends_on=["Q1:price.water"],
            ),
        ]
        write_document(self.directory, "Q1", facts)
        book = SourceFactBook.from_directory(self.directory, authority_root=self.root)
        self.assertEqual(book.fact("Q1", "price.water").status, "FACT")
        self.assertEqual(book.fact("Q1", "weather.probability").status, "ASSUMPTION")
        self.assertEqual(book.fact("Q1", "cost.water").status, "DERIVED")
        with self.assertRaises(SourceFactError):
            book.value("Q1", "weather.probability", expected_status="FACT")

    def test_fact_requires_page_and_derived_requires_known_dependency(self) -> None:
        missing_page = fact(
            question="Q1", key="price.water", value=5,
            source_hash=self.source_hash, page=None,
        )
        write_document(self.directory, "Q1", [missing_page])
        with self.assertRaisesRegex(SourceFactError, "requires a page"):
            SourceFactBook.from_directory(self.directory, authority_root=self.root)

        for path in self.directory.iterdir():
            path.unlink()
        derived = fact(
            question="Q1", key="cost.water", value=210,
            source_hash=self.source_hash, status="DERIVED", page=None,
            depends_on=["Q1:missing.fact"],
        )
        write_document(self.directory, "Q1", [derived])
        with self.assertRaisesRegex(SourceFactError, "unknown dependency"):
            SourceFactBook.from_directory(self.directory, authority_root=self.root)

    def test_duplicate_question_document_is_rejected(self) -> None:
        item = fact(question="Q1", key="price.water", value=5, source_hash=self.source_hash)
        first = write_document(self.directory, "Q1", [item])
        second = self.directory / "Q1-copy.json"
        second.write_bytes(first.read_bytes())
        with self.assertRaisesRegex(SourceFactError, "duplicate document"):
            SourceFactBook.from_directory(self.directory, authority_root=self.root)

    def test_bound_document_hash_mismatch_is_rejected(self) -> None:
        write_document(
            self.directory,
            "Q1",
            [fact(question="Q1", key="price.water", value=5, source_hash=self.source_hash)],
            document_hash="0" * 64,
        )
        with self.assertRaisesRegex(SourceFactError, "document_hash mismatch"):
            SourceFactBook.from_directory(self.directory, authority_root=self.root)


if __name__ == "__main__":
    unittest.main()
