"""An agent candidate has no formal submission authority."""
import json
import tempfile
import unittest
from pathlib import Path
from cumcm_lab.paper_agent.pipeline import classify_paper_level
from cumcm_lab.paper_agent.evidence_freshness import review_subject

class CompletionAuthorityTests(unittest.TestCase):
    def fixture(self, root, text):
        (root/"paper").mkdir(exist_ok=True); (root/"reviews").mkdir(exist_ok=True)
        (root/"paper/candidate.md").write_text(text)
        (root/"paper/render-report.json").write_text(json.dumps({"formal_typesetting":{"status":"SUCCESS"}}))
        (root/"reviews/review.json").write_text(json.dumps(dict(passed=True,math_ok=True,numeric_ok=True,evidence_ok=True,subject_snapshot=review_subject(root))))

    def test_report_signals_cannot_supply_delivery_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root,"x"*25000)
            for token in ("ordinary-approval","phase6-experiment-copy",""):
                self.assertEqual(classify_paper_level(root,"COMPLETED",{"delivery.staging":token}),"REVIEW_READY")
            final=root/"final/paper";final.mkdir(parents=True)
            # Deliberately invalid output bytes: never a positive formal proof.
            (final/"final.pdf").write_bytes(b"%PDF");(final/"final.docx").write_bytes(b"PK")
            self.assertNotEqual(classify_paper_level(root,"COMPLETED",{}),"SUBMISSION_READY")
            (final/"final.pdf").unlink()
            self.assertEqual(classify_paper_level(root,"COMPLETED",{}),"REVIEW_READY")
            (root/"paper/candidate.md").write_text("changed")
            self.assertEqual(classify_paper_level(root,"COMPLETED",{}),"DRAFT_READY")

    def test_length_does_not_upgrade_reviewed_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            levels=[]
            for text in ("Short bounded result.", "repetition "*3000):
                self.fixture(root,text)
                levels.append(classify_paper_level(root,"COMPLETED",{"delivery.staging":"approval"}))
            self.assertEqual(levels,["REVIEW_READY","REVIEW_READY"])
