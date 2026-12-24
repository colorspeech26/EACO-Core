"""Non-field asset lineage gate for the existing capacity/order solvers.

A framework quantity, delivered aggregate, nominal contract or public
disclosure is not a map to physical hardware or a legal resale grant.
Explicit synthetic per-device entitlement records test the conservative
intersection of legal window and bookable inventory. No field admission,
payment, allocation, rights verification, or commercial authorization.
"""
from collections import Counter, defaultdict
from .field_operations import ident,integer,boolean
from .capacity_evidence import evaluate as capacity_evaluate
from .multiclass_offer import evaluate as multiclass_evaluate
from .lease_disclosure import review as lease_review

SCHEMA="eaco-asset-entitlement-v1"
SCOPE=("site_id","asset_config_id","inventory_id","capacity_reservation_epoch_id")
FLAGS=("independent_title_and_grant_chain_verified","physical_serial_crosswalk_verified",
       "contract_current_active_and_rights_verified","full_window_exclusive_use_and_sale_verified",
       "no_recall_or_conflicting_upstream_reservation_verified")
STATES=("active_confirmed","framework_only","awaiting_commencement","terminated","returned","unknown")
RIGHTS=("owned_direct","lease_resale","no_resale","unknown")

def exact(o,keys):
    if not isinstance(o,dict) or set(o)!=set(keys):raise ValueError("unexpected or incomplete entitlement fields")

def scope_match(a,c):
    if any(a[k]!=c[k] for k in SCOPE):raise ValueError("entitlement inventory or epoch mismatch")

def add_rights_veto(c,devices,commitments,rights):
    """Return additional unknown-ownership vetoes, never remove original commitments."""
    exact(rights,("schema","source_mode",*SCOPE,"operating_entity_id","independent_rights_register_id",
                  "complete_rights_register_verified","rights_register_covers_through_s","grants"))
    if rights["schema"]!=SCHEMA or rights["source_mode"]!="synthetic_fixture" or c["source_mode"]!="synthetic_fixture":
        raise ValueError("this adapter is synthetic-only; public/field sources must not enter the solver")
    scope_match(rights,c)
    operator=ident(rights["operating_entity_id"],"operator")
    ident(rights["independent_rights_register_id"],"register")
    complete=boolean(rights["complete_rights_register_verified"],"complete rights register")
    now=integer(c["observed_at_s"],"observed");start=integer(c["window_start_s"],"start");end=integer(c["window_end_s"],"end")
    if not now<=start<end<=now+86400*31:raise ValueError("invalid interval")
    covers=integer(rights["rights_register_covers_through_s"],"rights horizon")>=end
    grants=rights["grants"]
    if not isinstance(devices,list) or not 1<=len(devices)<=200000 or not isinstance(grants,list) or len(grants)>400000:raise ValueError("bounded inventory and grants required")
    devmap={}
    for d in devices:
        k=ident(d["gpu_id"],"GPU identity")
        if k in devmap:raise ValueError("duplicate physical GPU")
        devmap[k]=d
    records=set();by=defaultdict(list)
    for row in grants:
        exact(row,("grant_record_id","source_mode",*SCOPE,"physical_gpu_id","device_inventory_record_id","grantor_entity_id","grantee_entity_id","upstream_contract_evidence_id","delivery_evidence_id","independent_rights_chain_evidence_id","right_kind","contract_state","known_at_s","valid_start_s","valid_end_s",*FLAGS))
        scope_match(row,c)
        if row["source_mode"]!="synthetic_fixture":raise ValueError("mixed source modes")
        rid=ident(row["grant_record_id"],"grant record")
        if rid in records:raise ValueError("duplicate grant record")
        records.add(rid)
        k=ident(row["physical_gpu_id"],"physical GPU")
        if k not in devmap:raise ValueError("grant not mapped to inventory")
        if row["device_inventory_record_id"]!=devmap[k]["device_inventory_record_id"]:raise ValueError("grant and device record mismatch")
        if row["right_kind"] not in RIGHTS or row["contract_state"] not in STATES:raise ValueError("invalid rights or state")
        for f in ("grantor_entity_id","grantee_entity_id","upstream_contract_evidence_id","delivery_evidence_id","independent_rights_chain_evidence_id"):ident(row[f],f)
        known=integer(row["known_at_s"],"known time");lo=integer(row["valid_start_s"],"grant start");hi=integer(row["valid_end_s"],"grant end")
        if lo>=hi:raise ValueError("invalid grant interval")
        flags=[boolean(row[f],f) for f in FLAGS]
        # All overlapping rows (even inactive/unknown) are kept as potential conflicts.
        if lo<end and hi>start:by[k].append((row,known,lo,hi,all(flags)))
    allowed=[];blocked=defaultdict(list)
    for k in devmap:
        rr=by[k]
        if not complete or not covers:reason="incomplete_entitlement_register_or_horizon"
        elif not rr:reason="missing_explicit_device_entitlement"
        elif len(rr)!=1:reason="overlapping_or_fragmented_entitlement_not_resolved"
        else:
            row,known,lo,hi,flags=rr[0]
            if known>now:reason="entitlement_not_known_at_observation"
            elif lo>start or hi<end:reason="entitlement_not_valid_for_whole_window"
            elif row["grantee_entity_id"]!=operator:reason="right_granted_to_other_entity"
            elif row["right_kind"] not in ("owned_direct","lease_resale"):reason="no_explicit_sale_right"
            elif row["contract_state"]!="active_confirmed":reason="contract_not_confirmed_active"
            elif not flags:reason="authority_crosswalk_delivery_or_conflict_unverified"
            else:reason=None
        if reason:blocked[reason].append(k)
        else:allowed.append(k)
    if not isinstance(commitments,list):raise ValueError("complete original commitments required")
    taken={ident(r["commitment_record_id"],"commitment record") for r in commitments}
    new=list(commitments)
    for ix,(reason,ids) in enumerate(sorted(blocked.items())):
        # Unique synthetic veto IDs, no modification or removal from original ledger.
        rid=f"rights-veto-v1-{ix}"
        if rid in taken:raise ValueError("reserved veto identity collides")
        new.append(dict(commitment_record_id=rid,inventory_id=c["inventory_id"],
             capacity_reservation_epoch_id=c["capacity_reservation_epoch_id"],kind="unknown_ownership",
             start_s=start,end_s=end,physical_gpu_ids=sorted(ids)))
    return new,dict(legal_window_eligible_devices=len(allowed),
        legal_window_excluded_devices=sum(map(len,blocked.values())),
        excluded_reasons={k:len(v) for k,v in sorted(blocked.items())},
        commercial_verified=False,can_sell_or_reserve_automatically=False)

def review(p):
    exact(p,("schema","source_mode","rights","capacity","offers"))
    if p["schema"]!=SCHEMA or p["source_mode"]!="synthetic_fixture":raise ValueError("only invented fixtures in booking adapter")
    x=p["capacity"];exact(x,("contract","hosts","devices","commitments"))
    c,h,d,orig=[x[k] for k in ("contract","hosts","devices","commitments")]
    revised,authority=add_rights_veto(c,d,orig,p["rights"])
    base=capacity_evaluate(c,h,d,orig);screen=capacity_evaluate(c,h,d,revised)
    if screen["conditional_single_class_groups"]>base["conditional_single_class_groups"]:raise RuntimeError("rights cannot increase availability")
    orders=None
    if p["offers"] is not None:
        o=p["offers"];exact(o,("contract","profiles","orders","options"))
        # Demand and financial scope may add keys; all physical fields must be identical.
        cc=o["contract"]
        for k,v in c.items():
            if k not in cc or cc[k]!=v:raise ValueError("multiclass and capacity physical scope mismatch")
        orders=multiclass_evaluate(cc,h,d,revised,o["profiles"],o["orders"],o["options"])
    return dict(status="conditional_rights_and_inventory_screen_only",authority=authority,
        technical_groups_before_legal_gate=base["conditional_single_class_groups"],
        legal_and_technical_groups_after_gate=screen["conditional_single_class_groups"],
        capacity=screen,multiclass=orders,commercial_verified=False,
        can_sell_or_reserve_automatically=False,
        scope="Synthetic one-window intersection; actual legal title, signatures, field data, taxes, income and all operational decisions remain unverified. No public aggregate may enter the asset solver.")

def public_preflight(disclosure):
    """Retain aggregate status but never invent physical lineage from quantities."""
    x=lease_review(disclosure)
    if x["source_mode"]!="public_disclosure":raise ValueError("expect a public disclosure")
    return dict(status="physical_crosswalk_missing",source_mode="public_disclosure",
        case_id=x["case_id"],reported_contract_status=x["reported_status"],
        reported_service_units=x["reported_service_units"],
        current_sellable_physical_gpus=None,conditional_sellable_groups=None,
        recognized_revenue_minor=None,actual_net_contribution_minor=None,
        commercial_verified=False,can_sell_or_reserve_automatically=False,
        reason="Aggregate public contract counts/rights do not establish device serial crosswalk, upstream entitlement and downstream allocated commitments, health or SLA.")
