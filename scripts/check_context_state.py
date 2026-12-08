"""Read-only check of generated current-state provenance; never auto-refresh."""
from pathlib import Path
import argparse
import json
import sys

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    args=parser.parse_args()
    sys.path.insert(0,str(args.root/"src"))
    from cumcm_lab.contracts.context_state import check
    result=check(args.root)
    print(json.dumps(result,ensure_ascii=False))
    return int(result["CURRENT_STATE_STALE"])

if __name__=="__main__":raise SystemExit(main())
