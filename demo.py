"""Offline demo on bundled fixtures only. Does not read customer data."""
from pathlib import Path
import argparse,json
from dataclasses import asdict
from decimal import Decimal
from eaco import (investment_plan,planning_economics,capacity_evidence,
    service_capacity,multiclass_offer,standby_lease_review,joint_compute_flex,
    commercial_fit,commercial_ledger_review,lease_disclosure,asset_entitlement)
from eaco.evidence_attestation import load_json_bytes
ROOT=Path(__file__).resolve().parent
def read(name):return load_json_bytes((ROOT/'pilot'/name).read_bytes())
def args(name,keys):
    p=read(name+'.fixture.json')
    return [p[k] for k in keys.split()]
def run():
    p=read('service_capacity.fixture.json')
    ledger=read('commercial_ledger.fixture.json')
    return {
      'investment':investment_plan.review(read('investment_plan.fixture.json')),
      'economics':planning_economics.review(read('planning_economics.fixture.json')),
      'inference_capacity':service_capacity.solve([service_capacity.Profile(**x) for x in p['profiles']],p['demands'],**p['planning']),
      'exclusive_capacity':capacity_evidence.evaluate(*args('capacity_evidence','contract hosts devices commitments')),
      'asset_entitlement':asset_entitlement.review(read('asset_entitlement.fixture.json')),
      'standby':standby_lease_review.evaluate(*args('standby_lease','contract hosts devices commitments lease primary_intervals')),
      'orders':multiclass_offer.evaluate(*args('multiclass_offer','contract hosts devices commitments profiles orders options')),
      'compute_grid':joint_compute_flex.evaluate(*args('joint_compute_flex','contract compute flex compute_meter')),
      'fit_ruled_out':commercial_fit.evaluate(read('commercial_fit_ruled_out.fixture.json')),
      'fit_not_ruled_out':commercial_fit.evaluate(read('commercial_fit_not_ruled_out.fixture.json')),
      'reconcile':commercial_ledger_review.trial_reconcile(*[ledger[k] for k in ('trial_contract','pairs','ledger_contract','meter_rows','work_rows','documents')]),
      'public_lease_A':lease_disclosure.review(read('public_contract_disclosures/lease-A.json')),
      'public_lease_B':lease_disclosure.review(read('public_contract_disclosures/lease-B.json')),
    }
def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--summary',action='store_true');ns=a.parse_args()
    result=run()
    if ns.summary:
        result={k:{'status':v.get('status','see full output'),'commercial_verified':v.get('commercial_verified',False)} for k,v in result.items()}
    print(json.dumps(result,ensure_ascii=False,indent=2,default=str,allow_nan=False))
if __name__=='__main__':main()
