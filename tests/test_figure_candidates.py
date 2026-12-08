from __future__ import annotations

import copy
import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image
from cumcm_lab.figures.figure_candidates import import_candidates, select_candidate, fingerprint
from cumcm_lab.figures.figure_workflow import prepare, read_json, write_json
from cumcm_lab.figures.editable_svg import build, tag
from cumcm_lab.figures.figure_review import review
from cumcm_lab.figures.spec import sha256_file

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("v2_examples",ROOT/"examples/figure-workflow/run_examples.py")
examples=importlib.util.module_from_spec(spec)
spec.loader.exec_module(examples)


class VisualCandidateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        _,kind,science,layers=examples.case_sources()[1]
        write_json(self.root/"science.json",science)
        intent={"schema_version":1,"figure_id":"test-math","figure_type":kind,"message":science["title"],
                "reader_task":science["subtitle"],"original_idea":"test fixture","acceptance":["geometry","paper"],
                "required_objects":list(science["objects"]),"required_relations":[],
                "layout_hints":{"layers":layers},"page_target":{"width_mm":180,"minimum_text_pt":7},
                "science_source":{"path":"science.json","sha256":sha256_file(self.root/"science.json")}}
        write_json(self.root/"intent.json",intent)
        Image.new("RGB",(120,80),"white").save(self.root/"fixture.png")
        concepts=prepare(self.root/"intent.json",self.root/"legacy")
        self.records=[]
        for i,c in enumerate(concepts):
            self.records.append({"schema_version":2,"candidate_id":c["id"],"description":"test layout",
                "axis":c["reading_direction"],"reading_order":["region"],
                "module_regions":[{"id":"main","members":["region"]}],"visual_focus":"triangle",
                "suitable_for":["mathematical"],"borrow":["placement"],"untrusted":["all science"],
                "recommendation":"test fixture","origin":{"kind":"external-image","source":"unit-test bitmap; no image generation"},
                "inspection":{"reviewer":"test fixture","observations":"synthetic fixture only"},
                "image":{"path":"fixture.png","sha256":sha256_file(self.root/"fixture.png")},
                "layout":{k:c[k] for k in ("width","height","elements","relations")}})
        self.intent=intent
        self.science=science

    def imported(self,records=None,name="imported"):
        write_json(self.root/"input.json",{"schema_version":2,"figure_id":"test-math","candidates":records or self.records})
        return import_candidates(self.root/"intent.json",self.root/"input.json",self.root/name)

    def decision(self,catalog):
        return {"schema_version":2,"reviewer":"test","selected_id":"horizontal","reason":"fits paper",
                "comparison":[{"candidate_id":r["candidate_id"],"candidate_sha256":fingerprint(r),
                               "strengths":"clear","tradeoffs":"height","conclusion":"candidate"}
                              for r in catalog["candidates"]],
                "rejected":[{"candidate_id":"vertical","reason":"taller"}]}

    def selected(self):
        catalog=self.imported()
        write_json(self.root/"decision.json",self.decision(catalog))
        select_candidate(self.root/"intent.json",self.root/"imported/candidates.json",self.root/"decision.json",self.root/"selected")
        return self.root/"selected/concept.json"

    def test_image_metadata_selection_build_and_paper_roundtrip(self):
        try:
            import cairosvg  # A discoverable Python module does not prove the native DLL is present.
        except (ImportError, OSError) as exc:
            self.skipTest(f"SVG/PDF rendering unavailable: {exc}")
        concept=self.selected()
        build(self.root/"intent.json",concept,self.root/"build")
        result=review(self.root/"intent.json",self.root/"build")
        self.assertTrue(result["automated_passed"],result["findings"])
        self.assertEqual(result["visual_review"],"PENDING_RENDERED_INSPECTION")
        manifest=read_json(self.root/"build/build.json")
        self.assertIn("reference/assets/horizontal.png",manifest["inputs"])
        self.assertEqual(manifest["candidate"]["candidate_id"],"horizontal")
        root=ET.parse(self.root/"build/figure.svg")
        self.assertTrue(root.findall(".//"+tag("text")))
        self.assertFalse(root.findall(".//"+tag("image")))
        self.assertFalse(manifest["image_model_called"])
        self.assertEqual(manifest["candidate"]["element_origins"]["region"]["content"],"science.json#/objects/region")

    def test_missing_comparison_rejection_and_stale_record_fail(self):
        catalog=self.imported()
        base=self.decision(catalog)
        mutations=[]
        missing=copy.deepcopy(base); missing["comparison"].pop(); mutations.append(missing)
        missing=copy.deepcopy(base); missing["rejected"]=[]; mutations.append(missing)
        stale=copy.deepcopy(base); stale["comparison"][0]["candidate_sha256"]="0"*64; mutations.append(stale)
        for i,decision in enumerate(mutations):
            write_json(self.root/"decision.json",decision)
            with self.assertRaises(ValueError):
                select_candidate(self.root/"intent.json",self.root/"imported/candidates.json",self.root/"decision.json",self.root/f"invalid-{i}")

    def test_actual_candidate_layout_changes_svg_without_changing_science(self):
        catalog=self.imported()
        for i,chosen in enumerate(("horizontal","vertical")):
            decision=self.decision(catalog)
            decision["selected_id"]=chosen
            decision["rejected"]=[{"candidate_id":"vertical" if chosen=="horizontal" else "horizontal","reason":"other shape"}]
            write_json(self.root/"decision.json",decision)
            select_candidate(self.root/"intent.json",self.root/"imported/candidates.json",self.root/"decision.json",self.root/f"pick-{i}")
            build(self.root/"intent.json",self.root/f"pick-{i}/concept.json",self.root/f"build-{i}")
        self.assertNotEqual((self.root/"build-0/figure.svg").read_bytes(),(self.root/"build-1/figure.svg").read_bytes())
        self.assertEqual((self.root/"build-0/science.json").read_bytes(),(self.root/"build-1/science.json").read_bytes())
        for i in range(2):
            root=ET.parse(self.root/f"build-{i}/figure.svg")
            points=next(root.iter(tag("polygon"))).get("points")
            a,b,c=[[float(v) for v in pair.split(",")] for pair in points.split()]
            self.assertAlmostEqual(b[0]-a[0],a[1]-c[1],places=3)

    def test_tampered_pixels_rejected_on_build_and_review(self):
        try:
            import cairosvg  # A discoverable Python module does not prove the native DLL is present.
        except (ImportError, OSError) as exc:
            self.skipTest(f"SVG/PDF rendering unavailable: {exc}")
        concept=self.selected()
        asset=self.root/"selected/assets/horizontal.png"
        original=asset.read_bytes()
        asset.write_bytes(original+b"modified")
        with self.assertRaisesRegex(ValueError,"hash mismatch"):
            build(self.root/"intent.json",concept,self.root/"blocked")
        asset.write_bytes(original)
        build(self.root/"intent.json",concept,self.root/"build")
        asset=self.root/"build/reference/assets/horizontal.png"
        asset.write_bytes(original+b"changed")
        with self.assertRaisesRegex(ValueError,"hash mismatch"):
            review(self.root/"intent.json",self.root/"build")

    def test_future_version_science_injection_and_missing_inspection_rejected(self):
        for i,mutation in enumerate(("future","science","inspection","origin")):
            records=copy.deepcopy(self.records)
            if mutation=="future": records[0]["schema_version"]=3
            elif mutation=="science": records[0]["layout"]["objects"]={"region":{"label":"FALSE"}}
            elif mutation=="inspection": records[0].pop("inspection")
            else: records[0]["origin"]={"kind":"host-image-tool","source":"unsupported claim"}
            with self.assertRaises(ValueError):
                self.imported(records,f"bad-{i}")

    def test_selected_layout_cannot_drift_silently(self):
        concept_path=self.selected()
        concept=read_json(concept_path)
        concept["elements"]["region"][0]+=1
        write_json(concept_path,concept)
        with self.assertRaisesRegex(ValueError,"Selected layout changed"):
            build(self.root/"intent.json",concept_path,self.root/"blocked")

    def test_changed_science_requires_new_import_and_selection(self):
        concept_path=self.selected()
        science=copy.deepcopy(self.science)
        science["title"]="Changed displayed heading"
        write_json(self.root/"science.json",science)
        self.intent["science_source"]["sha256"]=sha256_file(self.root/"science.json")
        write_json(self.root/"intent.json",self.intent)
        with self.assertRaisesRegex(ValueError,"Stale"):
            build(self.root/"intent.json",concept_path,self.root/"blocked")

    def test_description_only_candidate_is_supported_without_image_claim(self):
        records=copy.deepcopy(self.records)
        for record in records:
            record.pop("image");record.pop("inspection")
            record["origin"]={"kind":"authored-description","source":"host layout"}
        catalog=self.imported(records)
        self.assertFalse(catalog["image_model_called_by_pipeline"])
        self.assertTrue(all("image" not in r for r in catalog["candidates"]))


if __name__=="__main__":
    unittest.main()
