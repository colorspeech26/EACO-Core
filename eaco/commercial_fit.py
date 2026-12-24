"""Necessary-only commercial contribution ceiling for fixed-asset operation.

Not a commercial certification, counterfactual estimate, dispatch, quote,
trade, or accepted-work revenue. Every upper/lower bound is an externally
verified assertion for the same scope; the software checks arithmetic,
exclusive scopes and source binding, not independent document semantics.
"""
from collections import defaultdict
from .field_operations import ident,integer,boolean
LIMIT=10**30
SCOPE=('site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id','source_mode','legal_operating_entity_id','currency','accounting_basis')
PERIOD=('reference_start_s','reference_end_s','trial_start_s','trial_end_s','observed_at_s')
FLAGS=('complete_actual_reference_cost_scope_verified','same_fixed_asset_and_primary_work_quality_sla_no_erosion_verified',
       'complete_future_counterfactual_baseline_cost_upper_envelope_verified','all_incremental_receipt_entitlements_and_group_caps_cover_every_allowed_candidate_verified',
       'capacity_partitions_pairwise_disjoint_and_complete_verified','no_cross_ledger_credit_or_revenue_double_count_verified',
       'all_candidate_mandatory_cost_lowers_apply_for_entire_trial_verified','no_unmodeled_incremental_positive_receipt_verified')
DOCS={'reference_cost_scope_evidence_id':'fit_reference_scope','same_asset_primary_service_evidence_id':'fit_primary_service',
      'future_counterfactual_cost_envelope_evidence_id':'fit_future_baseline','incremental_entitlement_completeness_evidence_id':'fit_receipt_scope',
      'capacity_partition_evidence_id':'fit_capacity_partition','no_cross_ledger_double_count_evidence_id':'fit_accounting_scope',
      'mandatory_cost_scope_evidence_id':'fit_mandatory_scope','minimum_net_target_evidence_id':'fit_target'}
def amount(v,k,signed=False):
    if type(v) is not int or abs(v)>LIMIT or not signed and v<0:raise ValueError('unsupported exact integer minor-unit amount: '+k)
    return v
def yes(v,k):
    if not boolean(v[k],k):raise ValueError('independent commercial upper-bound scope unverified: '+k)
def nonempty_list(v,k,allow_empty=False,limit=20000):
    if not isinstance(v,list) or (not allow_empty and not v) or len(v)>limit:raise ValueError('bounded '+k+' list required')
    return v
def _add_document(req,i,role):
    i=ident(i,'source document reference')
    if i in req and req[i]!=role:raise ValueError('document identity reused across incompatible roles')
    req[i]=role
def contract(c):
    if c['schema']!='eaco-fixed-asset-commercial-fit-ceiling-v1' or c['source_mode'] not in ('synthetic_fixture','field_reported_unverified'):
        raise ValueError('explicit commercial fit scope required')
    for k in SCOPE[:-2]:ident(c[k],k)
    if c['currency'] not in ('CNY','EUR','USD') or c['accounting_basis'] not in ('tax_exclusive','tax_inclusive'):raise ValueError('one explicit currency/tax accounting basis, no conversion')
    a,b,t,u,now=[integer(c[k],k) for k in PERIOD]
    if not a<b<=now<=t<u or b-a!=u-t:raise ValueError('same complete reference and prospective trial interval length required')
    for k in FLAGS:yes(c,k)
    for k in DOCS:ident(c[k],k)
    if amount(c['minimum_net_increment_minor'],'target')<=0:raise ValueError('strict positive user/operator hurdle, no default percentage')
    amount(c['actual_reference_total_cost_minor'],'actual control total',True)
    stmts=nonempty_list(c['reference_statements'],'complete actual expense statement inventory',limit=4096)
    stmt={}
    for s in stmts:
        k=ident(s['statement_id'],'reference statement')
        if k in stmt:raise ValueError('duplicate actual expense statement')
        for q in ('account_id','statement_evidence_id'):ident(s[q],q)
        if s['legal_operating_entity_id']!=c['legal_operating_entity_id'] or s['currency']!=c['currency'] or s['accounting_basis']!=c['accounting_basis']:
            raise ValueError('reference statement legal/currency/tax scope mismatch')
        if s['reference_start_s']!=a or s['reference_end_s']!=b or type(s['reference_start_s']) is not int or type(s['reference_end_s']) is not int:
            raise ValueError('reference statement must cover complete fixed window')
        if not b<=integer(s['issued_at_s'],'actual statement issued at')<=now:raise ValueError('actual reference statement not available by observation')
        amount(s['actual_net_cost_minor'],'statement actual control total',True)
        yes(s,'actual_complete_statement_and_scope_independently_verified')
        stmt[k]=s
    if sum(s['actual_net_cost_minor'] for s in stmts)!=c['actual_reference_total_cost_minor']:
        raise ValueError('reference statement sums do not reconcile to actual control total')
    return stmt

def required_documents(p,rows):
    c=p['contract'];req={}
    for k,role in DOCS.items():_add_document(req,c[k],role)
    for s in c['reference_statements']:_add_document(req,s['statement_evidence_id'],'fit_actual_reference_statement')
    for r in rows['baseline']:
        _add_document(req,r['actual_line_evidence_id'],'fit_actual_reference_line')
        _add_document(req,r['bound_evidence_id'],'fit_removable_cost_bound')
    for g in p['receipt_groups']:
        _add_document(req,g['group_coverage_and_bound_evidence_id'],'fit_joint_receipt_bound')
    for r in rows['receipts']:
        _add_document(req,r['contract_entitlement_evidence_id'],'fit_actual_entitlement_contract')
        _add_document(req,r['capacity_and_amount_bound_evidence_id'],'fit_entitlement_upper_bound')
    for r in rows['mandatory']:
        _add_document(req,r['unavoidable_cost_lower_evidence_id'],'fit_unavoidable_cost_lower')
    return req

def evaluate(p):
    c=p['contract'];stmt=contract(c);records=p['rows']
    costs=nonempty_list(records['baseline'],'reference line')
    receipts=nonempty_list(records['receipts'],'potential incremental receipt',True)
    mandatory=nonempty_list(records['mandatory'],'unavoidable cost lower',True)
    groups=nonempty_list(p['receipt_groups'],'certified receipt group',True)
    if set(records)!= {'baseline','receipts','mandatory'}:raise ValueError('explicit complete cost and receipt inputs required')
    seen=set();economic=set();lines=set()
    def unique(r):
        x=ident(r['source_record_id'],'actual or bound source record')
        k=ident(r['economic_component_id'],'economic component')
        if x in seen or k in economic:raise ValueError('duplicate source or economic component across ledgers')
        seen.add(x);economic.add(k)
    subtotals=defaultdict(int);saving=0;future=0;cost_summary=[]
    for r in costs:
        unique(r);s=ident(r['statement_id'],'reference statement');l=ident(r['line_id'],'actual expense line')
        if s not in stmt or (s,l) in lines:raise ValueError('unknown or duplicate actual statement line')
        lines.add((s,l));ident(r['actual_line_evidence_id'],'actual reference line evidence');ident(r['bound_evidence_id'],'future/removal upper bound evidence')
        yes(r,'actual_line_value_and_no_double_count_independently_verified');yes(r,'future_same_scope_baseline_upper_and_removal_upper_independently_verified')
        a=amount(r['actual_reference_cost_minor'],'actual reference line',True)
        b=amount(r['future_counterfactual_cost_upper_minor'],'future counterfactual cost upper',True)
        u=amount(r['removable_cost_upper_minor'],'removable upper')
        if u>max(0,b):raise ValueError('removable upper exceeds independently bounded future expense')
        # Negative baseline credit cannot turn into positive cost-saving.
        # Additional credits, if legitimate, must appear exclusively in
        # receipt ledger and be covered by completeness proof.
        if a<0 and u:raise ValueError('reference credit not a removable expense; separate incremental receipt only')
        subtotals[s]+=a;saving+=u;future+=b
        cost_summary.append(dict(statement_id=s,line_id=l,actual_reference_minor=a,future_baseline_upper_minor=b,removable_upper_minor=u))
    if set(subtotals)!=set(stmt) or any(v!=stmt[k]['actual_net_cost_minor'] for k,v in subtotals.items()):
        raise ValueError('each reference statement actual line sum must reconcile exactly')
    # Groups are a complete independently certified partition of possible
    # receipts. A shared capacity slot can only appear in one group;
    # all contenders for it must be bounded by that group's certificate.
    gm={};slots=set()
    for g in groups:
        k=ident(g['group_id'],'receipt group')
        if k in gm:raise ValueError('duplicate group')
        if g['mode'] not in ('joint_upper','mutually_exclusive_all_or_nothing'):raise ValueError('unsupported receipt group semantics')
        yes(g,'group_includes_all_entitlements_and_joint_upper_valid_for_every_combination_verified')
        if g['mode']=='mutually_exclusive_all_or_nothing':yes(g,'at_most_one_positive_receipt_possible_verified')
        ident(g['group_coverage_and_bound_evidence_id'],'group coverage & bound evidence')
        amount(g['joint_receipt_upper_minor'],'group joint receipt upper')
        local=set()
        for x in nonempty_list(g['exclusive_capacity_slot_ids'],'independently mapped capacity slots'):
            x=ident(x,'capacity slot')
            if x in local or x in slots:raise ValueError('shared capacity slot cannot be counted across groups')
            local.add(x);slots.add(x)
        gm[k]=(g,local)
    by=defaultdict(list);used=defaultdict(set);entitlements=set()
    for r in receipts:
        unique(r);k=ident(r['group_id'],'receipt group')
        if k not in gm:raise ValueError('receipt missing certified group')
        eid=ident(r['entitlement_id'],'unique incremental contract entitlement')
        if eid in entitlements:raise ValueError('duplicate incremental contract entitlement')
        entitlements.add(eid)
        for q in ('contract_entitlement_evidence_id','capacity_and_amount_bound_evidence_id'):ident(r[q],q)
        yes(r,'actual_contract_rights_not_unaccepted_quote_verified');yes(r,'incremental_only_no_existing_receipt_or_reclassification_verified');yes(r,'verified_amount_upper_for_same_quality_deadline_and_capacity_scope')
        qslots=set()
        for x in nonempty_list(r['capacity_slot_ids'],'entitlement capacity mapping'):
            x=ident(x,'entitlement slot')
            if x in qslots or x not in gm[k][1]:raise ValueError('entitlement uses unknown or repeated capacity slot')
            qslots.add(x)
        used[k].update(qslots)
        u=amount(r['incremental_gross_receipt_upper_minor'],'entitlement receipt ceiling')
        x={'entitlement_id':eid,'declared_upper_minor':u,'effective_upper_minor':u,'receipt_kind':r['receipt_kind']}
        if r['receipt_kind']=='customer_additional_accepted_work':
            for field in ('service_quality_contract_id','work_unit'):ident(r[field],field)
            yes(r,'price_upper_includes_all_applicable_fee_and_rounding_effects_verified')
            q=amount(r['additional_accepted_work_upper_micro_units'],'accepted work upper micro-units')
            n=amount(r['contract_upper_price_minor_numerator_per_micro_unit'],'contract price numerator')
            d=amount(r['contract_upper_price_denominator'],'contract price denominator')
            if d==0:raise ValueError('zero price denominator')
            # Ceiling is conservative even when tariff rounds to integer
            # minor units. No claim that work or money will be accepted.
            computed=(q*n+d-1)//d
            x.update(work_upper_micro_units=q,work_unit=r['work_unit'],service_quality_contract_id=r['service_quality_contract_id'],
                     price_times_work_receipt_upper_minor=computed,effective_upper_minor=min(u,computed))
        elif r['receipt_kind']=='grid_flex_incremental_payment':
            ident(r['actual_program_entitlement_scope_id'],'grid entitlement scope')
            yes(r,'authority_program_eligibility_and_maximum_payment_scope_verified')
        else:raise ValueError('only additional customer work or authorized grid-flex receipt ceiling supported')
        by[k].append(x)
    if set(by)!=set(gm) or any(used[k]!=gm[k][1] for k in gm):raise ValueError('receipt group or capacity partition incomplete')
    receipt_upper=0;group_summary=[]
    for k,(g,_) in gm.items():
        vals=[x['effective_upper_minor'] for x in by[k]]
        uncapped=max(vals) if g['mode']=='mutually_exclusive_all_or_nothing' else sum(vals)
        joint=min(uncapped,g['joint_receipt_upper_minor'])
        receipt_upper+=joint
        group_summary.append(dict(group_id=k,mode=g['mode'],uncapped_aggregate_upper_minor=uncapped,
            independently_verified_joint_upper_minor=g['joint_receipt_upper_minor'],effective_group_upper_minor=joint,entitlements=by[k]))
    cost_lower=0
    for r in mandatory:
        unique(r);ident(r['unavoidable_cost_lower_evidence_id'],'mandatory incremental cost evidence')
        yes(r,'unavoidable_for_every_covered_trial_candidate_verified')
        cost_lower+=amount(r['minimum_incremental_cost_minor'],'mandatory incremental cost lower')
    # Every feasible candidate delta <= this optimistic ceiling.
    # No guarantee of simultaneous attainability between independent
    # bounds; their sum is deliberately optimistic, safe only for rejection.
    upper=saving+receipt_upper-cost_lower
    target=c['minimum_net_increment_minor']
    req=required_documents(p,records)
    if seen.intersection(req):raise ValueError('source record identity collides with independent document')
    return dict(status='conditionally_ruled_out_by_optimistic_ceiling' if upper<target else 'not_ruled_out_not_verified',
        source_mode=c['source_mode'],currency=c['currency'],accounting_basis=c['accounting_basis'],commercial_verified=False,pilot_authorized=False,
        can_sell_or_reserve_automatically=False,actual_reference_cost_minor=c['actual_reference_total_cost_minor'],
        future_counterfactual_cost_upper_minor=future,removable_cost_upper_minor=saving,incremental_gross_receipt_upper_minor=receipt_upper,
        unavoidable_incremental_cost_lower_minor=cost_lower,conditional_net_increment_upper_minor=upper,minimum_net_increment_minor=target,
        target_shortfall_minor=max(0,target-upper),target_not_ruled_out=upper>=target,
        cost_lines=cost_summary,receipt_groups=group_summary,
        scope='Necessary-only conditional ceiling for same fixed assets and unaltered primary service; not simultaneous attainable revenue, actual savings, customer acceptance, approved pilot or tariff/market action. External evidence truth, future bound completeness and joint entitlement scopes require independent review. Historical actual expense is not itself a future bound.')
