from __future__ import annotations

import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from cumcm_lab.figures.editable_svg import build, render_scene, tag
from cumcm_lab.figures.figure_review import review
from cumcm_lab.figures.figure_workflow import load_intent, prepare, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("figure_examples", ROOT / "examples/figure-workflow/run_examples.py")
examples = importlib.util.module_from_spec(spec)
spec.loader.exec_module(examples)


class FigureWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import cairosvg  # Optional renderer also needs the native Cairo library.
        except (ImportError, OSError) as exc:
            raise unittest.SkipTest(f"SVG/PDF rendering unavailable: {exc}") from exc
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        if examples.run(cls.root / "samples") != 0:
            raise AssertionError("Actual three-case rendering failed")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def folder(self, case="B-mathematical"):
        return self.root / "samples" / case

    def test_three_cases_reach_paper_page_with_editable_source(self):
        for folder in (self.root / "samples").iterdir():
            if not folder.is_dir():
                continue
            for version in ("final", "edited"):
                result = folder / version
                report = read_json(result / "review.json")
                self.assertTrue(report["automated_passed"], report["findings"])
                self.assertEqual(report["visual_review"], "PENDING_RENDERED_INSPECTION")
                self.assertGreaterEqual(report["page"]["minimum_text_pt"], 7)
                self.assertGreater((result / "page.png").stat().st_size, 1000)
                svg = ET.parse(result / "figure.svg")
                self.assertTrue(svg.findall(".//" + tag("text")))
                self.assertFalse(svg.findall(".//" + tag("image")))

    def test_reference_cannot_supply_labels_geometry_or_results(self):
        folder = self.folder()
        reference = self.root / "hostile-reference.json"
        write_json(reference, {"description":"horizontal composition", "borrow":["layout"],
                               "objects":{"region":{"label":"FALSE SCIENCE"}}, "relations":{"fake":{}},
                               "results":[999]})
        a = prepare(folder / "intent.json", self.root / "without-reference")[0]
        b = prepare(folder / "intent.json", self.root / "with-reference", reference)[0]
        intent, science, _ = load_intent(folder / "intent.json")
        self.assertEqual(render_scene(intent, science, a), render_scene(intent, science, b))
        self.assertFalse(b["image_model_called"])

    def test_source_mutation_is_rejected_before_render(self):
        folder = self.root / "mutated-source"
        folder.mkdir()
        intent = read_json(self.folder() / "intent.json")
        write_json(folder / "science.json", {"objects":{}})
        write_json(folder / "intent.json", intent)
        with self.assertRaisesRegex(ValueError, "Scientific source changed"):
            load_intent(folder / "intent.json")

    def test_missing_declared_relation_is_rejected(self):
        folder = self.folder("C-composite")
        intent = read_json(folder / "intent.json")
        intent["required_relations"].pop()
        path = folder / "bad-intent.json"
        write_json(path, intent)
        with self.assertRaisesRegex(ValueError, "Required relations"):
            load_intent(path)

    def test_actual_label_move_and_arrow_edit_keep_science_data(self):
        folder = self.folder("C-composite")
        before = ET.parse(folder / "final/figure.svg")
        after = ET.parse(folder / "edited/figure.svg")
        def element(tree, key):
            return next(e for e in tree.iter() if e.get("id") == key)
        self.assertNotEqual(element(before,"arrow-differentiate").get("d"), element(after,"arrow-differentiate").get("d"))
        self.assertNotEqual(element(before,"shape-initial").get("x"), element(after,"shape-initial").get("x"))
        self.assertNotEqual("".join(element(before,"label-initial").itertext()), "".join(element(after,"label-initial").itertext()))
        original = read_json(folder / "final/science.json")
        changed = read_json(folder / "edited/science.json")
        self.assertEqual(original["objects"]["objective"]["data"], changed["objects"]["objective"]["data"])
        self.assertEqual(original["relations"], changed["relations"])

    def test_rebuild_is_deterministic_for_all_three_types(self):
        for name in ("A-overview", "B-mathematical", "C-composite"):
            folder = self.folder(name) / "final"
            intent, science, _ = load_intent(folder / "intent.json")
            concept = read_json(folder / "concept.json")
            self.assertEqual(render_scene(intent,science,concept), (folder / "figure.svg").read_text(encoding="utf-8"))

    def test_mathematical_triangle_has_equal_axes_and_exact_vertices(self):
        folder = self.folder() / "final"
        root = ET.parse(folder / "figure.svg")
        points = next(root.iter(tag("polygon"))).get("points")
        origin, right, upper = [[float(v) for v in pair.split(",")] for pair in points.split()]
        self.assertAlmostEqual(origin[1], right[1])
        self.assertAlmostEqual(origin[0], upper[0])
        self.assertAlmostEqual(right[0]-origin[0], origin[1]-upper[1], places=3)
        science = read_json(folder / "science.json")
        triangle = science["objects"]["region"]["primitives"][0]["points"]
        self.assertEqual(triangle, [[0,0],[1,0],[0,1]])
        self.assertEqual(max(x+2*y for x,y in triangle), 2)

    def test_actual_computation_matches_independent_closed_form(self):
        science = read_json(self.folder("C-composite") / "science.json")
        rows = science["computation"]["samples"]
        self.assertEqual(len(rows),13)
        for row in rows:
            self.assertAlmostEqual(row["objective"],25*(.36**row["iteration"]),places=12)
        overview = read_json(self.folder("A-overview") / "science.json")
        runs = overview["computation"]["trajectories"]
        self.assertLess(abs(runs["0.25"][-1]), abs(runs["0.25"][0]))
        self.assertGreater(abs(runs["1.25"][-1]), abs(runs["1.25"][0]))

    def test_rendered_chinese_and_subscripts_remain_extractable(self):
        import pymupdf
        with pymupdf.open(self.folder("C-composite") / "final/figure.pdf") as doc:
            content = "".join(doc[0].get_text().split())
            self.assertIn("真实运行结果",content)
            self.assertIn("迭代次数",content)
            self.assertIn("ₖ",content)
            self.assertNotIn("\ufffd",content)
        with pymupdf.open(self.folder("C-composite") / "final/page.pdf") as doc:
            content = "".join(doc[0].get_text().split())
            self.assertIn("0.6ᵏ", content)
            self.assertIn("(x−3)²", content)
            self.assertIn("x₀=8", content)

    def test_wrapping_a_raster_in_svg_does_not_pass(self):
        folder = self.root / "raster-test"
        source = self.folder()
        build(source / "intent.json",source / "selected-concept.json",folder)
        svg = folder / "figure.svg"
        root = ET.parse(svg).getroot()
        ET.SubElement(root,tag("image"),{"href":"data:image/png;base64,AA=="})
        svg.write_text(ET.tostring(root,encoding="unicode"),encoding="utf-8")
        report = review(source / "intent.json",folder)
        self.assertFalse(report["automated_passed"])
        self.assertIn("RASTER_CONTENT_UNSUPPORTED_IN_V1",report["findings"])

    def test_changed_relation_in_svg_is_rejected(self):
        folder = self.root / "arrow-test"
        source = self.folder("C-composite")
        build(source / "intent.json",source / "selected-concept.json",folder)
        svg = folder / "figure.svg"
        content=svg.read_text(encoding="utf-8").replace('data-target="gradient"','data-target="objective"',1)
        svg.write_text(content,encoding="utf-8")
        self.assertIn("SVG_DIFFERS_FROM_SCIENTIFIC_SOURCE_AND_COMPOSITION", review(source / "intent.json",folder)["findings"])

    def test_changed_current_intent_does_not_reuse_old_review(self):
        source = self.folder()
        intent = read_json(source / "intent.json")
        intent["reader_task"] = "Different scientific reading task"
        path=source / "changed-intent.json"
        write_json(path,intent)
        with self.assertRaisesRegex(ValueError,"current build intent"):
            review(path,source / "final")


if __name__ == "__main__":
    unittest.main()
