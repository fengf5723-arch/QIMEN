import hashlib
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from cumcm_lab.agent.context_selection import ContextSelection, Fragment
from cumcm_lab.agent.efficiency import CacheBlocked
from cumcm_lab.agent.efficiency import encoded

class ContextSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.state=dict(CURRENT_GOAL="RGV official stage two rule",CURRENT_BLOCKER="experiment provenance",
            CHANGED_FILES=["a.txt"],RELEVANT_DOMAIN="RGV",REQUIRED_EVIDENCE=["rule","provenance"],FORBIDDEN_AREAS=["protected"])
    def fragment(self,ident,**kwargs):
        p=self.root/(ident+".txt");p.write_text("official stage two rule\nexperiment provenance\n",encoding="utf-8")
        return Fragment(ident,p.name,hashlib.sha256(p.read_bytes()).hexdigest(),1,2,"RGV rule",**kwargs)
    def test_rank_and_missing_dependency_targeted_expansion_then_stop(self):
        a=self.fragment("a",provides=("rule",),upstream=("dep",),verified=True,active_module=True,domain="RGV")
        b=self.fragment("b",provides=("provenance",),verified=True)
        c=self.fragment("c",verified=True,active_module=True)
        dep=self.fragment("dep",historical=True,age_days=1000)
        old=self.fragment("old",historical=True,age_days=10000)
        s=ContextSelection(root=self.root,state=self.state,catalog=[old,dep,c,b,a])
        p=s.initial(limit=3); initial_bytes=len(encoded(p)); self.assertEqual(len(p["fragments"]),3)
        self.assertIn("dependency:dep",p["coverage_gaps"])
        verdict=s.verdict(sufficient=True,missing=[],reason="test host tries early acceptance")
        self.assertFalse(verdict["SUFFICIENT_CONTEXT"])
        p=s.expand();self.assertEqual([x["id"] for x in p["fragments"]],["dep"])
        self.assertEqual(s.metrics()["CONTEXT_BYTES"], initial_bytes+len(encoded(p)))
        self.assertTrue(s.verdict(sufficient=True,missing=[],reason="host checked provenance and all upstream rules")["SUFFICIENT_CONTEXT"])
        before=s.metrics();self.assertEqual(s.expand()["fragments"],[]);self.assertEqual(before,s.metrics())
        self.assertNotIn("old",s.loaded)
    def test_false_requires_specific_missing_and_only_retrieves_it(self):
        catalog=[self.fragment(x) for x in ("a","b","c")]+[self.fragment("needed",provides=("claim source",),historical=True)]
        state={**self.state,"REQUIRED_EVIDENCE":[]}
        s=ContextSelection(root=self.root,state=state,catalog=catalog);s.initial(limit=3)
        with self.assertRaises(ValueError):s.verdict(sufficient=False,missing=[],reason="uncertain")
        s.verdict(sufficient=False,missing=["claim source"],reason="claim source absent")
        self.assertEqual([x["id"] for x in s.expand()["fragments"]],["needed"])
    def test_forbidden_and_unknown_dependency_cannot_be_bypassed(self):
        a=self.fragment("a",provides=("rule","provenance"),upstream=("secret","unknown"))
        secret=replace(self.fragment("secret"),source="protected/secret.txt")
        s=ContextSelection(root=self.root,state=self.state,catalog=[a,secret])
        s.initial();v=s.verdict(sufficient=True,missing=[],reason="test")
        self.assertFalse(v["SUFFICIENT_CONTEXT"]); self.assertIn("dependency:unknown",v["MISSING_CONTEXT"])
        self.assertEqual(s.expand()["stop_reason"],"MISSING_CONTEXT_NOT_IN_ALLOWED_CATALOG")
        self.assertEqual(s.metrics()["FILES_READ"],1)
    def test_stale_source_rejected_and_budget_never_truncates(self):
        a=self.fragment("a",provides=("rule","provenance"))
        s=ContextSelection(root=self.root,state=self.state,catalog=[a]);s.initial()
        (self.root/a.source).write_text("changed")
        with self.assertRaises(CacheBlocked):s.verdict(sufficient=True,missing=[],reason="ready")
        with self.assertRaises(CacheBlocked):ContextSelection(root=self.root,state=self.state,catalog=[a]).initial()
        a=self.fragment("a")
        s=ContextSelection(root=self.root,state=self.state,catalog=[a],max_context_bytes=1)
        with self.assertRaises(CacheBlocked):s.initial()
        self.assertEqual(s.loaded,{})
    def test_ranking_exposes_all_criteria_and_state_is_copied(self):
        a=self.fragment("a",active_module=True,verified=True,domain="RGV")
        s=ContextSelection(root=self.root,state=self.state,catalog=[a]);self.state["FORBIDDEN_AREAS"].clear()
        self.assertEqual(s.state["FORBIDDEN_AREAS"],["protected"])
        self.assertEqual(set(s.ranking()[0]["features"]),{"goal_relevance_proxy","blocker_relation","required_evidence","dependency_relation","changed_file","recent","verified","active_module","domain","history_penalty"})

    def test_transitive_dependency_cycle_and_root_escape(self):
        a=self.fragment("a",provides=("rule","provenance"),upstream=("b",))
        b=self.fragment("b",upstream=("c",),historical=True)
        c=self.fragment("c",upstream=("a",),historical=True)
        escape=replace(self.fragment("escape"),source="../outside.txt",verified=True)
        s=ContextSelection(root=self.root,state=self.state,catalog=[a,b,c,escape])
        s.initial();self.assertEqual(set(s.loaded),{"a","b","c"})
        self.assertEqual(s.gaps(),[])
        self.assertTrue(s.verdict(sufficient=True,missing=[],reason="all cycle members present")["SUFFICIENT_CONTEXT"])

    def test_independent_oracle_catches_undeclared_dependency(self):
        a=self.fragment("a",provides=("rule","provenance"))
        s=ContextSelection(root=self.root,state=self.state,catalog=[a]);s.initial()
        self.assertEqual(s.gaps(),[])
        critical_oracle={"a","actual_critical_rule"}
        self.assertEqual(critical_oracle-set(s.loaded),{"actual_critical_rule"})
        verdict=s.verdict(sufficient=False,missing=["actual critical rule"],reason="host finds undeclared dependency")
        self.assertFalse(verdict["SUFFICIENT_CONTEXT"])

if __name__ == "__main__":unittest.main()
