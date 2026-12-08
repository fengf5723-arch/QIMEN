"""Seed-only entry inside existing Modeling; unresolved math stays internal.

This entry reports bounded derivation honestly. Grammatical evidence extraction
is not a general semantic compiler. It never asks authors to fill a handoff.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
from .derivation import HumanSeed, DerivationLoop, FIELDS, GATES
from .structural_model import extract_domain_structure

def derive_from_seed(*, problem: str, seed: bytes, origin: str, project: Path,
                     run_id: str, expected_seed_hash=None, propose=None, scientific_check=None):
    frozen=HumanSeed.receive(seed,origin,expected_seed_hash)
    if not problem.strip():raise ValueError('OFFICIAL_PROBLEM_REQUIRED')
    if not run_id or Path(run_id).name!=run_id or run_id in ('.','..'):raise ValueError('INVALID_RUN_ID')
    run=Path(project)/'derivation-runs'/run_id
    run.mkdir(parents=True,exist_ok=False)
    (run/'HUMAN_SEED.bin').write_bytes(seed)
    sources={'problem':problem,'seed':seed.decode('utf-8')}
    deps={key:[] for key in set(FIELDS)|set(GATES.values())}
    loop=DerivationLoop(frozen,sources,deps)
    extraction=extract_domain_structure(problem)
    # Descriptive fields may be derived from verbatim evidence, never promoted
    # to mathematical closure just because they have nonempty source spans.
    source_hash=hashlib.sha256(problem.encode()).hexdigest()
    descriptions={'problem_core':problem,'entities':extraction.get('entities',[]),
                  'candidate_structures':extraction}
    for key,value in descriptions.items():
        candidate={'value':value,'provenance':'AI_FORMALIZATION','source':'problem',
            'reason':'Conservative extraction of problem evidence; not executable mathematical closure',
            'dependency':[],'units':{},'alternative_considered':['unverified domain-template inference'],
            'rejection_reason':'A structural prior cannot certify grounding','confidence':0.5,
            'unresolved_dependencies':[],'evidence':[{'source':'problem','source_hash':source_hash,'quote':problem}],
            'semantic_signature':'descriptive-source-extraction'}
        loop.derive(key,lambda packet,c=candidate:[c],lambda c:[])
    for key in GATES.values():
        loop.derive(key,propose or (lambda packet:[]),
                    scientific_check or (lambda c:['SCIENTIFIC_VALIDATOR_NOT_AVAILABLE']))
    card=loop.structure_card()
    report={'HUMAN_SEED_RECEIVED':True,'HUMAN_SEED_HASH_PRESERVED':hashlib.sha256((run/'HUMAN_SEED.bin').read_bytes()).hexdigest()==frozen.sha256,
        'seed_sha256':frozen.sha256,'seed_origin':origin,'STRUCTURE_CARD_AUTO_DERIVED':True,
        'STRUCTURE_READY':card['STRUCTURE_READY'],'HUMAN_REQUIRED':False,'HUMAN_INTERVENTION_COUNT':0,
        'HANDOFF_AUTO_GENERATED':False,'HANDOFF_READY':False,'MODEL_EXECUTABLE':False,
        'status':'SYSTEM_CAPABILITY_GAP','missing':list(GATES.values()),
        'reason':'No complete validated handoff was produced. Source-span extraction alone is not mathematical closure; an internal proposer and independent scientific checker must supply the unresolved nodes.',
        'run_directory':str(run)}
    for name,obj in [('STRUCTURE_CARD.json',card),('DERIVATION_TRACE.json',loop.events),('DERIVATION_STATUS.json',report)]:
        (run/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report
