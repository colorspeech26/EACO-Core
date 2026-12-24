"""Offline preregistered paired switchback M&V screen.

Equal-duration matched offered-work strata, immutable paired assignment list,
complete outcomes, both arms independently safe, actual nonoverlapping cost
attribution. Actual recognized contribution difference, not a pure electricity
saving when accepted output differs. Randomization inference sharp null only.
No trial execution or commercial certification.
"""
import json,hashlib,random
from decimal import Decimal as D
from .field_operations import ident,integer,boolean,dec
from .capacity_evidence import yes

def assignment_hash(plan):
    return hashlib.sha256(json.dumps(plan,separators=(',',':'),sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def minor(v,k):
    n=dec(v,k)*100
    if n!=n.to_integral_value() or n>10**12:raise ValueError(f'{k}: exact bounded minor-unit amount required')
    return int(n)
def _pvalue(diff,seed):
    # Under sharp null of zero effect and independently randomized pair
    # order, signed paired contribution differences are exchangeable.
    # No normal/independent-block p-value substituted.
    obs=sum(diff);n=len(diff)
    if n<=20:
        # DP counts signs exactly and is bounded by 2**20 possible worlds.
        a={0:1}
        for v in diff:
            b={}
            for s,k in a.items():
                b[s+v]=b.get(s+v,0)+k;b[s-v]=b.get(s-v,0)+k
            a=b
        return sum(k for s,k in a.items() if s>=obs)/(2**n),'exact_paired_sign_randomization',2**n
    rng=random.Random(seed);N=50000;ge=0
    for _ in range(N):
        ge+=sum(v if rng.getrandbits(1) else -v for v in diff)>=obs
    return (ge+1)/(N+1),'seeded_monte_carlo_plus_one',N
def evaluate(c,pairs,*,verified_grid_ledger=False):
    if c['source_mode'] not in ('synthetic_fixture','field_metered'):raise ValueError('explicit evidence source required')
    if c['currency'] not in ('CNY','EUR','USD') or c['accounting_basis'] not in ('tax_exclusive','tax_inclusive'):raise ValueError('explicit currency and accounting basis required')
    for k in ('site_id','asset_config_id','meter_boundary_id','service_contract_id','electricity_account_id','independent_review_id','preregistered_design_evidence_id','randomized_assignment_evidence_id','complete_observed_block_cost_attribution_evidence_id'):ident(c[k],k)
    yes(c,'assignment_independent_randomized_within_pairs_verified','preregistered_design_before_all_blocks_verified','all_planned_pairs_included_no_optional_stopping_verified','stable_asset_service_contract_and_meter_boundary_verified','complete_cost_components_exclusive_and_not_recounted_verified','washout_and_no_carryover_verified','offered_work_strata_and_quality_contract_fixed_verified','offered_cohort_preassigned_and_not_postselected_verified')
    metric=c['primary_metric']
    grid=metric=='realized_incremental_contribution_including_grid_per_equal_duration_block'
    if grid:
        # Only the detailed reconciler may call this explicit pathway.
        # The public aggregate review cannot supply an unaudited grid credit.
        if verified_grid_ledger is not True:raise ValueError('grid-inclusive primary metric requires detailed reconciled grid ledger')
        yes(c,'grid_inclusive_metric_preregistered_verified','grid_credit_penalty_excluded_from_electricity_bill_verified')
    elif metric!='realized_incremental_contribution_per_equal_duration_block' or verified_grid_ledger:raise ValueError('one explicit preregistered metric required')
    duration=integer(c['block_duration_s'],'block_duration_s',1);wash=integer(c['minimum_washout_s'],'minimum_washout_s',1)
    target=minor(c['minimum_observed_mean_contribution_increment'],'minimum effect')
    alpha=dec(c['preregistered_one_sided_alpha'],'preregistered alpha')
    if not D('0.001')<=alpha<=D('0.05'):raise ValueError('explicit bounded preregistered alpha')
    seed=integer(c['preregistered_monte_carlo_seed'],'random seed')
    plan=c['preregistered_pairs']
    if not isinstance(plan,list) or not 8<=len(plan)<=256 or not isinstance(pairs,list) or len(pairs)!=len(plan):raise ValueError('complete bounded preregistered pairs (8..256) required')
    if assignment_hash(plan)!=c['preregistered_assignment_sha256']:raise ValueError('preregistered assignment hash mismatch')
    pmap={}
    for p in plan:
        key=ident(p['pair_id'],'pair ID')
        if key in pmap or p['first_arm'] not in ('control','candidate'):raise ValueError('duplicate/invalid planned assignment')
        pmap[key]=p
    seen=set();blocks=[];financial_ids=set();work_ids=set()
    rows=[];fails=[]
    def block(b,pid):
        for k in ('site_id','asset_config_id','meter_boundary_id','service_contract_id','electricity_account_id','currency','accounting_basis','source_mode'):
            if b[k]!=c[k]:raise ValueError('mixed paired block envelope')
        lo=integer(b['start_s'],'block start');hi=integer(b['end_s'],'block end')
        if hi-lo!=duration:raise ValueError('unequal block durations')
        bid=ident(b['block_id'],'block ID')
        for k in ('unique_meter_record_evidence_id','unique_financial_attribution_record_id','unique_outcome_ledger_record_id','independent_safety_log_id','carryover_boundary_state_evidence_id','reconciled_actual_bill_evidence_id'):
            x=ident(b[k],k)
            if k.startswith('unique_'):
                if x in financial_ids:raise ValueError('duplicated block financial/meter/outcome evidence')
                financial_ids.add(x)
        if bid in {q[2] for q in blocks}:raise ValueError('duplicate block ID')
        blocks.append((lo,hi,bid))
        yes(b,'all_offered_outcomes_accounted_verified','actual_customer_work_quality_and_deadline_verified','actual_cost_and_revenue_attribution_exclusive_verified','actual_customer_revenue_and_bill_reconciliation_verified','carryover_boundary_state_matched_verified')
        safe=all(boolean(b[k],k) for k in ('independent_thermal_safety_pass','independent_electrical_safety_pass','equipment_action_budget_pass','primary_customer_sla_pass','primary_availability_and_no_unapproved_drop_pass'))
        costs=sum(minor(b[k],k) for k in ('actual_electricity_bill_allocated_nonoverlap','actual_other_variable_cost','actual_customer_penalties_and_credit'))
        revenue=minor(b['actual_recognized_customer_revenue'],'recognized revenue')
        grid_credit=grid_penalty=0
        if grid:
            yes(b,'actual_finalized_grid_credit_and_penalty_reconciled_verified')
            grid_credit=minor(b['actual_recognized_grid_credit'],'grid credit')
            grid_penalty=minor(b['actual_recognized_grid_penalty'],'grid penalty')
        e=dec(b['actual_facility_kwh'],'facility kWh');it=dec(b['actual_it_kwh'],'IT kWh')
        if it>e:raise ValueError('IT energy exceeds facility')
        strata={}
        for s in b['strata']:
            word=tuple(ident(s[k],k) for k in ('service_class','quality_contract_id','work_unit'))
            if word in strata:raise ValueError('duplicate service/quality/work unit stratum')
            evid=ident(s['unique_customer_outcome_attribution_id'],'customer outcome evidence')
            if evid in work_ids:raise ValueError('duplicate work or billing attribution')
            work_ids.add(evid)
            offered=dec(s['offered_work'],'offered');acc=dec(s['accepted_on_time_work'],'accepted');failed=dec(s['failed_late_or_cancelled_work'],'failed/late/cancelled');rejected=dec(s['rejected_work'],'rejected');openw=dec(s['unresolved_work'],'open')
            if offered!=acc+failed+rejected+openw:raise ValueError('complete work quantity accounting required')
            role=s['role']
            if role not in ('primary','optional'):raise ValueError('explicit primary or optional')
            if role=='primary' and (failed or rejected or openw):safe=False
            if role=='optional' and rejected and not boolean(s['customer_optional_rejection_permission_verified'],'rejection permission'):safe=False
            if not boolean(s['accepted_quality_verified'],'quality verified') and acc:safe=False
            if openw:safe=False
            strata[word]={'offered':offered,'accepted':acc,'role':role}
        if not strata:raise ValueError('offered-work strata required')
        return dict(start=lo,end=hi,arm=b['arm'],safe=safe,net=revenue-costs+grid_credit-grid_penalty,rev=revenue,cost=costs,energy=e,it=it,strata=strata,grid_credit=grid_credit,grid_penalty=grid_penalty)
    for pair in pairs:
        key=ident(pair['pair_id'],'pair ID')
        if key in seen or key not in pmap:raise ValueError('unplanned or duplicated pair')
        seen.add(key);p=pmap[key];a=block(pair['first'],key);b=block(pair['second'],key)
        if a['start']!=integer(p['first_start_s'],'preregistered first start') or b['start']!=integer(p['second_start_s'],'preregistered second start'):raise ValueError('observed window differs from preregistered time')
        if a['arm']!=p['first_arm'] or b['arm']==a['arm'] or b['arm'] not in ('candidate','control'):raise ValueError('observed order conflicts with randomized assignment')
        if b['start']-a['end']<wash:raise ValueError('paired carryover washout too short')
        if set(a['strata'])!=set(b['strata']):raise ValueError('different matched offered work strata')
        # Strict matched offered work. Equality is per identical service,
        # quality, unit and role; optional extra accepted output can differ.
        if any(a['strata'][k]['offered']!=b['strata'][k]['offered'] or a['strata'][k]['role']!=b['strata'][k]['role'] for k in a['strata']):raise ValueError('unequal matched offered work')
        cand,ref=(a,b) if a['arm']=='candidate' else (b,a)
        if not a['safe'] or not b['safe']:fails.append(key)
        rows.append(dict(pair_id=key,control_net_minor_units=ref['net'],candidate_net_minor_units=cand['net'],delta_minor_units=cand['net']-ref['net'],control_actual_facility_kwh=ref['energy'],candidate_actual_facility_kwh=cand['energy'],control_grid_credit_minor=ref['grid_credit'],candidate_grid_credit_minor=cand['grid_credit'],control_grid_penalty_minor=ref['grid_penalty'],candidate_grid_penalty_minor=cand['grid_penalty'],
                         accepted_work_by_stratum=[dict(service_class=k[0],quality_contract_id=k[1],work_unit=k[2],role=ref['strata'][k]['role'],control_accepted=ref['strata'][k]['accepted'],candidate_accepted=cand['strata'][k]['accepted']) for k in sorted(ref['strata'])]))
    a=sorted(blocks)
    if any(v[0]-u[1]<wash for u,v in zip(a,a[1:])):raise ValueError('cross-block overlap or insufficient washout')
    if seen!=set(pmap):raise ValueError('incomplete preregistered pair cohort')
    if fails:return {'status':'not_qualified','reason':'control or candidate safety, primary SLA, or complete customer outcome gate failed','failing_pair_ids':fails,'commercial_verified':False}
    diffs=[r['delta_minor_units'] for r in rows];mean=D(sum(diffs))/D(len(diffs)*100)
    prob,method,n=_pvalue(diffs,seed)
    passed=mean>=D(target)/100 and D(str(prob))<=alpha
    # Paired money is an observed contribution difference only; not a
    # confidence lower bound, energy saving, or real revenue certification.
    return {'status':'paired_switchback_statistical_review_only','source_mode':c['source_mode'],'primary_metric':metric,'complete_pairs':len(rows),'mean_observed_contribution_increment':mean,'p_one_sided_sharp_zero_effect_null':prob,'randomization_method':method,'randomization_draws':n,'observed_effect_and_preregistered_statistical_gate_pass':passed,'qualified_for_independent_field_review':passed and c['source_mode']=='field_metered','commercial_verified':False,'rows':rows,'scope':'supplied independently randomized within-pair assignment and fixed equal-duration matched offered work/strata. Both arms hard safety/quality gates. Actual recognized net contribution conditional on exclusive bill and outcome evidence. Sharp zero-effect randomization p-value, not confidence lower bound for arbitrary heterogeneous effects or pure energy savings. No trial execution or commercial certification.'}
