# Asset entitlement and sellable capacity — joint review
## Business question
Installed or idle equipment is not necessarily legally available to sell. Framework quantities, nominal value, delivery, pending commencement, recall rights and return statuses cannot be converted into current saleable resources. v0.20 intersects physical device identity, operating entity, contractual rights, delivery evidence, observation time and full eligibility window with the existing inventory, commitments and order alternatives.

## Mechanism
- The new adapter is restricted to explicit synthetic fixtures; actual field rights need independent attestation, not public reports or caller-supplied flags.
- Every device needs a matching asset/inventory record, explicit entitlement chain evidence, confirmed active state, full-window exclusive use and sale rights, and independent no-recall/no-conflict evidence. Overlapping or fragmented grants, evidence learned after observation, incomplete register or insufficient horizon are refused.
- Add an unknown-ownership veto covering the full window for excluded devices, then call the original capacity_evidence and multiclass_offer. Preserve commitments and physical budget. This can only decrease conditional physical capacity; a mandatory order without a legal placement makes the joint solution unavailable.
- The independent public corporate cases A/B remain non-field preflight only. No physical asset crosswalk means NULL for current available inventory and contribution, not an invented number.
- Results are limited to declared assumptions and a single window; field-signed rights registers, multi-layer sublicensing, stitched time intervals and actual settlements are not provided.

## Executed software fixture
On the same invented fixture, the technical screen offers two conditional groups; ignoring entitlement gives three orders and a conditional CNY 15 lower-bound net. With two devices respectively awaiting commencement and without resale permission, the intersection permits one group and one mandatory order, conditional CNY 1 lower-bound net. With all four fictional rights confirmed, the original optimum returns; removing all rights rejects the mandatory obligation. Fourteen targeted tests verify software behavior, not actual revenue or refusal records. Public cases still provide no verified field-saleable capacity or recognized revenue.

```bash
python asset_entitlement_review.py pilot/asset_entitlement.fixture.json
python asset_entitlement_review.py --public-disclosure pilot/public_contract_disclosures/lease-A.json
python -m unittest discover -s tests -p test_asset_entitlement.py -v
```
Commercial validation not passed. Authorized actual site rights, asset register, delivery, customer acceptance and cost records remain unavailable.
