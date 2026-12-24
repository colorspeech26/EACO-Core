"""Non-field capacity lease disclosure preflight, not an accounting opinion.

Separates signed nominal service amount, observed equipment delivery,
commencement, contract rights and reported cash. Never turns a public
disclosure into usable inventory, settled revenue, recall guarantees or an
actual contract decision. Existing signed field-ledger and standby gates
remain authoritative for any separately approved private review.
"""
from datetime import date
from fractions import Fraction as F
from urllib.parse import urlparse

SCHEMA="eaco-capacity-lease-disclosure-v1"
LIMIT=10**30
STATES=("signed","equipment_accepted","awaiting_commencement","service_active_reported","terminated","equipment_returned")
NEXT={
    None:{"signed"},
    "signed":{"equipment_accepted","awaiting_commencement","service_active_reported","terminated"},
    "equipment_accepted":{"equipment_accepted","awaiting_commencement","service_active_reported","terminated"},
    "awaiting_commencement":{"awaiting_commencement","service_active_reported","terminated"},
    "service_active_reported":{"service_active_reported","terminated"},
    "terminated":{"terminated","equipment_returned"},
    "equipment_returned":{"equipment_returned"},
}
def keys(o,names,label):
    if not isinstance(o,dict) or set(o)!=set(names.split()):raise ValueError(f"{label}: invalid fields")
def intx(v,label,lo=0,hi=LIMIT):
    if type(v) is not int or not lo<=v<=hi:raise ValueError(f"{label}: bounded integer required")
    return v
def word(v,label):
    if not isinstance(v,str) or not v.strip() or len(v)>200:raise ValueError(f"{label}: bounded identifier required")
    return v
def optional_amount(v,label):
    return None if v is None else intx(v,label)
def dt(v,label):
    if not isinstance(v,str):raise ValueError(f"{label}: ISO calendar date required")
    d=date.fromisoformat(v)
    if d.isoformat()!=v:raise ValueError(f"{label}: canonical date required")
    return d
def bounded_list(v,label,limit):
    if not isinstance(v,list) or len(v)>limit:raise ValueError(f"{label}: bounded list required")
    return v
def frac(v):
    return {"numerator":v.numerator,"denominator":v.denominator}

def review(request):
    keys(request,"schema source_mode case_id as_of sources terms observations cash_events","request")
    mode=request["source_mode"]
    if request["schema"]!=SCHEMA or mode not in ("public_disclosure","synthetic_fixture"):
        raise ValueError("non-field explicit disclosure or invented fixture only")
    case=word(request["case_id"],"case_id");as_of=dt(request["as_of"],"as_of")
    sources={}
    for s in bounded_list(request["sources"],"sources",128):
        keys(s,"source_id reported_at url","source")
        sid=word(s["source_id"],"source_id")
        if sid in sources:raise ValueError("duplicate source")
        rep=dt(s["reported_at"],"source reported_at")
        if rep>as_of:raise ValueError("source later than as_of")
        if mode=="public_disclosure":
            if not isinstance(s["url"],str) or len(s["url"])>300:raise ValueError("public HTTPS source reference required")
            u=urlparse(s["url"])
            if u.scheme!="https" or not u.hostname or u.username or u.password:raise ValueError("public HTTPS source reference required")
        elif s["url"] is not None:raise ValueError("invented fixture must not imply a public reference")
        sources[sid]=rep
    def src(sid):
        if not isinstance(sid,str) or sid not in sources:raise ValueError("unknown source reference")
        return sources[sid]
    t=request["terms"]
    keys(t,"term_months service_units unit service_fee_total_minor currency tax_basis billing_cycle_months first_cycle_fee_minor deposit_minor availability_target_bp resale_right provider_recall_right source_id unit_count_source_id","terms")
    term_date=src(t["source_id"]);months=intx(t["term_months"],"term_months",1,1200)
    units=intx(t["service_units"],"service_units",1,10**9);src(t["unit_count_source_id"])
    if t["unit"] not in ("server_set_month","server_month"):raise ValueError("typed monthly committed service unit required")
    if t["currency"]!="CNY" or t["tax_basis"] not in ("tax_inclusive","tax_exclusive","unknown"):
        raise ValueError("explicit CNY minor units and tax basis required")
    nominal=intx(t["service_fee_total_minor"],"service fee",1)
    cycle=t["billing_cycle_months"]
    if cycle is not None:intx(cycle,"billing_cycle_months",1,months)
    first=optional_amount(t["first_cycle_fee_minor"],"first-cycle fee")
    deposit=optional_amount(t["deposit_minor"],"deposit")
    if first is not None and (cycle is None or first>nominal):raise ValueError("first fee requires billing cycle scope and may not exceed original service total")
    target=t["availability_target_bp"]
    if target is not None:intx(target,"availability_target_bp",1,10000)
    for k in ("resale_right","provider_recall_right"):
        if t[k] not in ("reported_permitted","reported_prohibited","not_disclosed"):
            raise ValueError(f"{k}: explicit reported rights scope required")
    observation_ids=set(); state=None; facts=[];prev_date=None;start_known=None
    for o in bounded_list(request["observations"],"observations",512):
        keys(o,"observation_id fact source_id effective_date","observation")
        oid=word(o["observation_id"],"observation_id")
        if oid in observation_ids:raise ValueError("duplicate observation")
        observation_ids.add(oid)
        od=src(o["source_id"])
        if prev_date is not None and od<prev_date:raise ValueError("observations must follow report chronology")
        if state is None and od<term_date:raise ValueError("signed observation cannot predate terms statement in this input model")
        fact=o["fact"]
        if not isinstance(fact,str) or fact not in NEXT[state]:raise ValueError("invalid or contradictory reported state transition")
        effective=o["effective_date"]
        if effective is not None:
            e=dt(effective,"effective_date")
            if e>od:raise ValueError("fact effective date later than reported date")
            if fact=="service_active_reported":
                if start_known is not None and e!=start_known:raise ValueError("contradictory reported start dates")
                start_known=e
        if start_known is not None and fact in ("terminated","equipment_returned") and effective is not None and dt(effective,"termination/return effective_date")<start_known:
            raise ValueError("termination/return precedes reported start")
        state=fact;prev_date=od;facts.append(fact)
    if state is None:raise ValueError("signed status observation required")
    cash_ids=set();cash_fingerprints=set();received=refunded=0;cash_by_allocation={}
    for c in bounded_list(request["cash_events"],"cash_events",1024):
        keys(c,"cash_id direction amount_minor allocation source_id effective_date","cash event")
        cid=word(c["cash_id"],"cash_id")
        if cid in cash_ids:raise ValueError("duplicate cash event")
        cash_ids.add(cid);rdate=src(c["source_id"])
        if c["effective_date"] is not None and dt(c["effective_date"],"cash effective_date")>rdate:
            raise ValueError("cash dated after report")
        v=intx(c["amount_minor"],"cash amount",1)
        if c["direction"] not in ("receipt","refund") or c["allocation"] not in ("service_unspecified_period","performance_deposit","unallocated"):
            raise ValueError("cash direction/allocation required")
        fingerprint=(c["source_id"],c["effective_date"],c["direction"],v,c["allocation"])
        if fingerprint in cash_fingerprints:raise ValueError("indistinguishable duplicate cash disclosure; independent transaction identity needed")
        cash_fingerprints.add(fingerprint)
        if c["direction"]=="receipt":received+=v;sign=1
        else:refunded+=v;sign=-1
        cash_by_allocation[c["allocation"]]=cash_by_allocation.get(c["allocation"],0)+sign*v
    net=received-refunded if cash_ids else None
    initial=None if first is None or deposit is None else first+deposit
    checks=[]
    if initial is not None and cash_ids:
        checks.append("reported_cash_not_an_allocated_due_amount_do_not_infer_arrears")
    if state=="awaiting_commencement":
        checks.append("equipment_delivery_not_proof_of_service_start")
    if state in ("terminated","equipment_returned"):
        checks.append("terminated_contract_not_future_revenue_or_current_inventory")
    if t["resale_right"]=="reported_permitted":
        checks.append("resale_permission_not_current_unencumbered_physical_capacity")
    if t["provider_recall_right"]=="reported_permitted":
        checks.append("recall_permission_not_guaranteed_notice_restore_time")
    if start_known is None:checks.append("actual_commencement_date_unproven")
    # Arithmetic only, not a due schedule. A positive/negative comparison
    # cannot identify the type, timing or default of any receivable.
    return {"schema":SCHEMA,"case_id":case,"source_mode":mode,"as_of":as_of.isoformat(),
       "reported_status":state,"equipment_acceptance_reported":"equipment_accepted" in facts,
       "reported_commencement_date":start_known.isoformat() if start_known is not None else None,
       "equipment_return_reported":"equipment_returned" in facts,
       "nominal_original_service_total_minor":nominal,"service_unit":t["unit"],
       "reported_service_units":units,"original_term_months":months,
       "nominal_average_per_service_unit_month_minor":frac(F(nominal,months*units)),
       "currency":t["currency"],"tax_basis":t["tax_basis"],
       "reported_billing_cycle_months":cycle,"first_cycle_service_fee_minor":first,
       "deposit_outside_service_fee_minor":deposit,"initial_contractual_face_amount_minor":initial,
       "reported_receipts_minor":received if cash_ids else None,"reported_refunds_minor":refunded if cash_ids else None,
       "net_reported_cash_minor":net,"reported_net_cash_by_allocation_minor":cash_by_allocation,
       "reported_net_cash_minus_initial_face_arithmetic_only_minor":None if initial is None or net is None else net-initial,
       "availability_target_bp":target,"resale_right":t["resale_right"],"provider_recall_right":t["provider_recall_right"],
       "evidence_gaps":checks+["actual_accepted_service_periods_and_quality_unverified","actual_revenue_and_settlement_allocation_unverified",
           "actual_unique_asset_crosswalk_and_owner_permission_unverified","primary_workload_sla_and_restore_upper_envelope_unverified",
           "actual_electrical_thermal_and_incremental_costs_unverified"],
       "recognized_revenue_minor":None,"actual_net_contribution_minor":None,"current_unencumbered_saleable_units":None,
       "remaining_contract_value_minor":None,"actual_payment_due_minor":None,"actual_arrears_minor":None,
       "commercial_verified":False,"field_verified":False,"can_sell_or_reserve_automatically":False,
       "status":"non_field_evidence_preflight_only",
       "scope":"Nominal reference arithmetic and reported disclosure chronology/cash only; source assertions not bank-verified, no active lease authority, invoice, revenue recognition, forecast, legal advice or deployment."}
