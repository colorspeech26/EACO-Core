"""Read-only fixture adapter and independent public disclosure preflight."""
from pathlib import Path
import argparse,json
from eaco.evidence_attestation import load_json_bytes
from eaco.asset_entitlement import review,public_preflight

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("input",type=Path);a.add_argument("--public-disclosure",action="store_true");q=a.parse_args()
    if q.input.stat().st_size>64*1024*1024:raise ValueError("input too large")
    p=load_json_bytes(q.input.read_bytes())
    print(json.dumps((public_preflight if q.public_disclosure else review)(p),ensure_ascii=False,indent=2,default=str,allow_nan=False))
if __name__=="__main__":main()
