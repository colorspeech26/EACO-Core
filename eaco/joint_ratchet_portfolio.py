"""Private full-liability joint compute/DR tariff adapter.
One aggregate authority billed demand meter OR distinctly authority
confirmed separate meter components. Current-period shared maximization
and E179/E216 physical constraints retained. All supported cross-period
ratchet liabilities explicitly compiled before any solve. Never use a
finite illustrative horizon as a contract, nor an actual award or field
permission. No market bids, orders, device commands or settled savings.
"""
from .field_operations import ident
from .joint_demand_portfolio import (build as single_build,solve as single_solve,
    required_source_evidence as single_requirements,_source_index_review)
from .joint_separate_demand import (build as separate_build,solve as separate_solve,
    required_source_evidence as separate_requirements)
from .ratchet_portfolio_cost import compile_tail,TAIL_HEADER_ROLES
from .capacity_evidence import yes

def prepare(p):
    if p['schema']!='eaco-joint-full-contract-ratchet-v1':raise ValueError('explicit full contract ratchet wrapper required')
    kind=p['portfolio_method'];v=p['portfolio'];tails=p['tails']
    if kind not in ('single_authority_billed','separately_authority_billed'):raise ValueError('unsupported explicit billing scope')
    if not isinstance(tails,list) or not 1<=len(tails)<=32:raise ValueError('complete explicit bound ratchet component list')
    yes(p,'all_component_tail_liabilities_complete_no_other_unmodeled_cross_period_charges_verified')
    ref=ident(p['complete_cross_period_cost_scope_evidence_id'],'complete cross-period cost scope')
    by={}
    for x in tails:
        bid=ident(x['billed_component_id'],'linked billable component')
        if bid in by:raise ValueError('duplicate component tail')
        by[bid]=x
    if kind=='single_authority_billed':
        if set(by)!={'single-site-demand'}:raise ValueError('exactly one linked tail for single billed site')
        q=single_build(v['contract'],v['compute'],v['flex'],v['compute_meter'],v['demand'],v['baseline_rows'],modeled_ratchet=True)
        if q.get('status')=='not_available':return q,kind
        comp={'single-site-demand':q['demand']}
    else:
        q=separate_build(v['contract'],v['compute'],v['flex'],v['compute_meter'],v['billing'],v['meters'],modeled_ratchet_components=set(by))
        if q.get('status')=='not_available':return q,kind
        comp={x['billed_component_id']:x for x in q['components'] if x.get('requires_compiled_ratchet')}
    if set(comp)!=set(by):raise ValueError('incomplete linked tails for all declared ratchet components')
    # All per-component monthly records and authority evidence are
    # independently located. Do not silently duplicate a local bill record
    # or use another meter's history/rate. Crosswalk can be common.
    used=set()
    for bid,x in by.items():
        tc=x['tail_contract'];d=comp[bid]
        for k in ('contract_rule_evidence_id','previous_billed_demand_export_id','common_future_lower_envelope_evidence_id','remaining_contract_horizon_evidence_id','all_candidate_effects_end_in_current_period_evidence_id','complete_cost_exclusion_evidence_id'):
            i=ident(tc[k],k)
            if i in used:raise ValueError('duplicate local ratchet evidence reference')
            used.add(i)
        for h in x['history']:
            i=ident(h['billing_statement_record_id'],'history record evidence')
            if i in used:raise ValueError('duplicate local ratchet evidence reference')
            used.add(i)
        for f in x['future']:
            for k in ('rate_evidence_id','future_period_evidence_id'):
                i=ident(f[k],k)
                if i in used:raise ValueError('duplicate local ratchet evidence reference')
                used.add(i)
        d['ratchet']=compile_tail(d,tc,x['history'],x['future'])
    # Additional exclusion must apply to the entire liability including
    # current and future periods, not only to a current-month cost line.
    for o in v['compute']['options']:yes(o,'option_electricity_bill_upper_excludes_all_modeled_full_contract_demand_liabilities_verified')
    for g in v['flex']['groups']:
        for o in g['options']:yes(o,'option_incremental_electricity_cost_excludes_all_modeled_full_contract_demand_liabilities_verified')
    return q,kind

def solve(q,kind,fixed_event=None,objective_mode='combined',max_seconds=15.):
    if q.get('status')=='not_available':return q
    a=single_solve(q,fixed_event,objective_mode,max_seconds,strategy='direct') if kind=='single_authority_billed' else separate_solve(q,fixed_event,objective_mode,max_seconds)
    if a.get('status')=='not_available':return a
    a.update(status='conditional_joint_full_contract_ratchet_plan_only',portfolio_method=kind,
             scope=__doc__,commercial_verified=False,can_trade_or_actuate=False,
             full_contract_cost_is_conditional_upper_not_realized_invoice=True)
    return a

def evaluate(p):
    q,k=prepare(p);return solve(q,k)

def required_source_evidence(p):
    v=p['portfolio'];r=single_requirements(v) if p['portfolio_method']=='single_authority_billed' else separate_requirements(v)
    def add(role,k):
        k=ident(k,'source evidence ID')
        if k in r and r[k]!=role:raise ValueError('evidence ID reused across incompatible planning source roles')
        r[k]=role
    add('demand_tariff',p['complete_cross_period_cost_scope_evidence_id'])
    for x in p['tails']:
        for k,role in TAIL_HEADER_ROLES.items():add(role,x['tail_contract'][k])
        for h in x['history']:add('prior_peak_floor',h['billing_statement_record_id'])
        for f in x['future']:add('demand_tariff',f['rate_evidence_id']);add('baseline_envelope',f['future_period_evidence_id'])
    return r

def signed_source_index_review(p,manifest):
    return _source_index_review(required_source_evidence(p),p.get('demand_evidence_index'),manifest)
