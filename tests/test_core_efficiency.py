import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cumcm_lab.agent.efficiency import (ArtifactCache, CacheBlocked, artifact_ref,
    select_context, invalidated_nodes, reasoning_path)
from cumcm_lab.paper_agent.incremental import DEPENDENCIES

class EfficiencyTests(unittest.TestCase):
    def test_opt_in_keeps_delivery_human_gate(self):
        from cumcm_lab.paper_agent.pipeline import build_paper
        from tests.test_paper_fidelity_closeout import fixture
        pack, _ = fixture()
        with tempfile.TemporaryDirectory() as folder:
            result=build_paper(pack=pack, project=Path(folder), run_id="efficiency-test", efficiency_mode="FAST_MODE")
            self.assertEqual(result["state"], "NEEDS_HUMAN", result)
            self.assertIn("delivery.staging",str(result.get("human_required"))+result.get("stop_reason", ""))
            self.assertTrue((Path(result["run_dir"])/"efficiency/events.jsonl").is_file())

    def test_hash_streaming_and_per_refresh_input_identity(self):
        import hashlib
        import tracemalloc
        from cumcm_lab.agent.efficiency import file_hash
        from cumcm_lab.paper_agent.incremental import refresh_candidate
        from tests.test_figure_abstract_formal_integration import IncrementalProductionTests
        fixture = IncrementalProductionTests()
        self.addCleanup(fixture.doCleanups)
        root, freeze = fixture._fixture()
        large = root / "inputs/large.bin"
        expected = hashlib.sha256()
        with large.open("wb") as stream:
            for _ in range(256):
                chunk = b"x" * 65536
                stream.write(chunk); expected.update(chunk)
        tracemalloc.start()
        try:
            with patch.object(Path, "read_bytes", side_effect=AssertionError("whole-file read")):
                actual = file_hash(large)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(actual, expected.hexdigest())
        self.assertLess(peak, 3 * 1024 * 1024)
        with patch("cumcm_lab.paper_agent.incremental_cache.file_hash", wraps=file_hash) as hashed:
            refresh_candidate(root, mode="FAST_MODE")
            self.assertEqual(sum(Path(c.args[0]) == large for c in hashed.call_args_list), 1)
            before = fixture._load(root / "efficiency/paper.claims.json")["key"]
            with large.open("r+b") as stream:
                stream.write(b"y")
            hashed.reset_mock()
            refresh_candidate(root, mode="FAST_MODE")
            self.assertEqual(sum(Path(c.args[0]) == large for c in hashed.call_args_list), 1)
            self.assertNotEqual(before, fixture._load(root / "efficiency/paper.claims.json")["key"])

    def test_cache_reverification_identity_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = ArtifactCache(Path(folder)); calls=[]; checks=[]
            def run(inputs=(1,2), version="code1", provenance="source1"):
                return cache.call("experiment", inputs, version=version, provenance=provenance,
                    compute=lambda: calls.append(1) or {"value":3},
                    verify=lambda p: checks.append(1) or p=={"value":3})
            self.assertEqual(run(),run()); self.assertEqual(len(calls),1); self.assertEqual(len(checks),2)
            run(version="code2"); run(provenance="source2"); self.assertEqual(len(calls),3)
            path=next(Path(folder).rglob("*.json")); data=json.loads(path.read_text()); data["payload"]["value"]=4; path.write_text(json.dumps(data))
            with self.assertRaises(CacheBlocked):
                d=data["descriptor"]; run(tuple(d["inputs"]), d["version"], d["provenance"])

    def test_failed_result_not_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            cache=ArtifactCache(Path(folder))
            with self.assertRaises(CacheBlocked):
                cache.call("x",{},version="1",provenance="p",compute=lambda:{"status":"failed"},verify=lambda p:False)
            self.assertEqual(list(Path(folder).rglob("*.json")),[])

    def test_context_bound_to_source_and_constraints(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"a.txt"; p.write_text("section one\nsection two",encoding="utf-8")
            ref=artifact_ref(p,artifact_id="a",status="VERIFIED",provenance="user")
            context=select_context([ref],fragments={"a":"section two"},constraints=["retain limitations"])
            self.assertNotIn("section one",json.dumps(context)); self.assertIn("retain limitations",json.dumps(context))
            with self.assertRaises(CacheBlocked):
                select_context([ref],fragments={"a":"section two"},constraints=["mandatory"],max_bytes=1)
            p.write_text("changed")
            with self.assertRaises(CacheBlocked): select_context([ref],fragments={"a":"changed"},constraints=[])

    def test_dependency_closure_and_reasoning(self):
        result=invalidated_nodes(DEPENDENCIES,{"result"})
        self.assertIn("delivery",result); self.assertNotIn("experiment",result)
        result=invalidated_nodes(DEPENDENCIES,{"raw_insight"})
        self.assertIn("experiment",result); self.assertIn("review",result)
        self.assertEqual(reasoning_path([]),"FAST_PATH")
        self.assertEqual(reasoning_path(["MODEL_FORK"]),"DEEP_PATH")

    def test_nature_cache_reuses_verified_responses_and_revision_invalidates(self):
        from cumcm_lab.paper_agent.literature_live import run_nature_search, verify_doi
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            script=Path(folder)/"provider.py"; script.write_text("# provider revision 1")
            cache=ArtifactCache(Path(folder)/"cache")
            result=SimpleNamespace(returncode=0,stdout=json.dumps([{"doi":"10.1000/test","title":"Test"}]),stderr="")
            with patch("cumcm_lab.paper_agent.literature_live.nature_search_script",return_value=script), patch("cumcm_lab.paper_agent.literature_live.subprocess.run",return_value=result) as call:
                a=run_nature_search("specific claim",cache=cache,source_revision="r1")
                self.assertEqual(a,run_nature_search("specific claim",cache=cache,source_revision="r1"))
                self.assertEqual(call.call_count,1)
                run_nature_search("specific claim",cache=cache,source_revision="r2")
                self.assertEqual(call.call_count,2)
            class Response:
                def __enter__(self): return self
                def __exit__(self,*args): pass
                def read(self): return json.dumps({"message":{"title":["Test"]}}).encode()
            with patch("cumcm_lab.paper_agent.literature_live.urllib.request.urlopen",return_value=Response()) as call:
                self.assertTrue(verify_doi("10.1000/test",cache=cache,source_revision="r1")["verified"])
                verify_doi("10.1000/test",cache=cache,source_revision="r1")
                self.assertEqual(call.call_count,1)

if __name__ == "__main__": unittest.main()
