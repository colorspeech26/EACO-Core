"""Offline interval-constrained flexibility *candidate* planner for approved
contract parameters. Multiple-choice MILP: one action profile per exclusive
resource group, interval-wise conservative meter reduction, jointly certified
site bound, bounded recovery and upper incremental economic cost.
No orders, price submission, reservation writing, device or customer action.
The solver's result is a research/shadow recommendation only; no field
eligibility or payout is authenticated by this code.
"""
from decimal import Decimal as D
import numpy as np
from scipy.optimize import milp,Bounds,LinearConstraint
from .field_operations import dec,ident,integer,boolean
from .jiangsu_quick_response import MODE

def prepare(c,groups,commitments):
    if c['source_mode'] not in ('field_reported','synthetic_fixture','research_proxy'):raise ValueError('explicit source mode required')
    if c['currency']!='CNY' or c['rule_id']!='苏发改规发〔2026〕1号' or c['mode'] not in MODE:raise ValueError('approved Jiangsu contract required')
    for k in ('contract_id','event_id','meter_boundary_id','asset_config_id','authority_baseline_id','award_agreement_id','independent_joint_envelope_id','inventory_id','commitment_ledger_id','cost_basis_evidence_id','independent_review_id'):
        ident(c[k],k)
    now=integer(c['observed_at_s'],'observed_at_s');start=integer(c['start_s'],'start_s');end=integer(c['end_s'],'end_s');rec=integer(c['recovery_end_s'],'recovery_end_s');dt=integer(c['interval_s'],'interval_s',1)
    if not now<=start<end<=rec or end-start<1800 or dt>1800 or (end-start)%dt or (rec-end)%dt:raise ValueError('complete event/recovery interval grid required')
    n=(end-start)//dt;m=(rec-end)//dt
    if n>96 or m>96:raise ValueError('bounded interval grid required')
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if not datetime(2026,6,23).date()<=datetime.fromtimestamp(start,ZoneInfo('Asia/Shanghai')).date()<=datetime.fromtimestamp(end-1,ZoneInfo('Asia/Shanghai')).date()<=datetime(2029,7,13).date():raise ValueError('event outside published rule effective period')
    declared=dec(c['declared_kw'],'declared_kw');award=dec(c['actual_awarded_cny_per_kwh'],'actual_awarded_cny_per_kwh');minimum=dec(c['minimum_incremental_contribution_cny'],'minimum_incremental_contribution_cny')
    if declared<=0:raise ValueError('positive approved declaration required')
    _,capfactor,firstcap=MODE[c['mode']]
    if boolean(c['is_first_2026_declaration'],'is_first_2026_declaration'):
        if datetime.fromtimestamp(start,ZoneInfo('Asia/Shanghai')).year!=2026 or award>firstcap:raise ValueError('first-declaration price outside approved rule')
    else:ident(c['current_award_rule_evidence_id'],'current_award_rule_evidence_id')
    def vector(v,k,size):
        if not isinstance(v,list) or len(v)!=size:raise ValueError('incomplete interval vector: '+k)
        return [dec(x,k) for x in v]
    joint=vector(c['joint_meter_reduction_upper_limit_kw'],'joint capacity cap',n)
    recovery=vector(c['joint_rebound_max_extra_kw'],'joint rebound max',m)
    # Strict engineering target at least each interval declared, not
    # authority's tolerance threshold of average 90/80%.
    if any(v<declared for v in joint):return {'status':'not_available','reason':'joint certified physical reduction cap below strict target','commercial_verified':False}
    flags=['current_contract_and_award_verified','approved_baseline_verified','independent_joint_safety_verified','complete_inventory_verified','complete_commitment_ledger_verified','nonoverlap_and_additivity_verified','cost_components_mutually_exclusive_verified','no_deliberate_baseline_raising','customer_primary_priority_verified']
    for k in flags:
        if not boolean(c[k],k):return {'status':'not_available','reason':'missing required evidence: '+k,'commercial_verified':False}
    if not isinstance(groups,list) or not 1<=len(groups)<=64 or not isinstance(commitments,list) or len(commitments)>10000:raise ValueError('bounded group and commitment lists required')
    approved=c['approved_physical_resource_ids']
    if not isinstance(approved,list) or not approved or any(not isinstance(x,str) or not x.strip() for x in approved) or len(approved)!=len(set(approved)):raise ValueError('explicit unique approved physical inventory required')
    locked=set();seen=set()
    for r in commitments:
        cid=ident(r['commitment_id'],'commitment_id')
        if cid in seen:raise ValueError('duplicate commitment ID')
        seen.add(cid);ident(r['authority_evidence_id'],'authority_evidence_id')
        if not boolean(r['authority_status_verified'],'authority_status_verified'):return {'status':'not_available','reason':'unverified commitment status','commercial_verified':False}
        a=integer(r['start_s'],'commitment start');b=integer(r['recovery_end_s'],'commitment recovery end')
        if a>=b:raise ValueError('invalid commitment interval')
        ids=r['physical_resource_ids']
        if not isinstance(ids,list) or not ids or any(not isinstance(x,str) or not x.strip() for x in ids) or len(ids)!=len(set(ids)):raise ValueError('explicit commitment physical resources required')
        if r['status'] not in ('held','accepted','released','cancelled'):raise ValueError('unknown commitment status')
        if r['status'] in ('held','accepted') and a<rec and start<b:locked.update(ids)
    physical=set();gid=set();oid=set();opts=[];members=[];reasons=[]
    for g in groups:
        group=ident(g['group_id'],'group_id')
        if group in gid:raise ValueError('duplicate group ID')
        gid.add(group);ids=g['physical_resource_ids']
        if not isinstance(ids,list) or not ids or any(not isinstance(x,str) or not x.strip() for x in ids) or len(ids)!=len(set(ids)) or physical.intersection(ids):raise ValueError('overlapping or unknown physical resources')
        physical.update(ids)
        if g['meter_boundary_id']!=c['meter_boundary_id'] or g['asset_config_id']!=c['asset_config_id']:raise ValueError('group boundary mismatch')
        if not isinstance(g['options'],list) or not 1<=len(g['options'])<=32:raise ValueError('bounded options per group required')
        indexes=[]
        for o in g['options']:
            option=ident(o['option_id'],'option_id')
            if option in oid:raise ValueError('duplicate option ID')
            oid.add(option)
            for k in ('profile_evidence_id','deadline_evidence_id','cost_evidence_id','recovery_evidence_id','meter_response_evidence_id'):
                ident(o[k],k)
            # No partial credit from a non-field option inside field mode.
            if o['source_mode']!=c['source_mode']:raise ValueError('mixed evidence modes')
            issued=integer(o['certified_at_s'],'certified_at_s');until=integer(o['valid_through_s'],'valid_through_s')
            valid=issued<=now and until>=rec
            good=valid and all(boolean(o[k],k) for k in ('same_accepted_work_and_deadline_verified','independent_cooling_electrical_safety_verified','meter_response_and_recovery_bound_verified','cost_upper_verified','action_budget_verified'))
            if locked.intersection(ids):good=False
            red=vector(o['meter_reduction_lower_kw'],'meter reduction lower',n)
            red_upper=vector(o['meter_reduction_upper_kw'],'meter reduction upper',n)
            if any(a>b for a,b in zip(red,red_upper)):raise ValueError('reduction lower exceeds upper')
            reb=vector(o['rebound_extra_upper_kw'],'rebound upper',m)
            # incremental bill and opportunity/operating costs upper bound;
            # never claim a lower cost from unverified saved energy.
            costs=[dec(o[k],k) for k in ('incremental_electricity_bill_upper_cny','customer_contribution_loss_upper_cny','other_variable_and_execution_cost_upper_cny')]
            if not good:reasons.append({'option_id':option,'reason':'expired, unverified, or reserved resource'});continue
            if not any(red):continue
            indexes.append(len(opts))
            opts.append({'group_id':group,'option_id':option,'physical_resource_ids':tuple(ids),'red':red,'red_upper':red_upper,'reb':reb,'cost':sum(costs)})
        members.append(indexes)
    if physical!=set(approved):return {'status':'not_available','reason':'group inventory differs from approved resource list','commercial_verified':False}
    if not opts:return {'status':'not_available','reason':'no eligible unreserved options','excluded':reasons,'commercial_verified':False}
    return {'status':'prepared','opts':opts,'members':members,'reasons':reasons,'start':start,'end':end,'rec':rec,'dt':dt,'n':n,'m':m,'declared':declared,'award':award,'minimum':minimum,'capfactor':capfactor,'joint':joint,'recovery':recovery}

def propose(c,groups,commitments):
    p=prepare(c,groups,commitments)
    if p['status']!='prepared':return p
    opts=p['opts'];members=p['members'];reasons=p['reasons']
    start=p['start'];end=p['end'];n=p['n'];m=p['m'];declared=p['declared'];award=p['award'];minimum=p['minimum'];capfactor=p['capfactor'];joint=p['joint'];recovery=p['recovery']
    # MILP with per-interval reduced load, rebound, one option per group,
    # and recognizable kW <= min(avg lower and recognition cap). Quantities
    # checked again with original Decimal inputs; no tolerance-as-pass.
    N=len(opts);obj=np.r_[[float(x['cost']) for x in opts],-float(award*D(end-start)/3600)]
    rows=[];lower=[];upper=[]
    for i in range(n):
        rows.append([float(x['red'][i]) for x in opts]+[0.]);lower.append(float(declared));upper.append(np.inf)
        rows.append([float(x['red_upper'][i]) for x in opts]+[0.]);lower.append(0.);upper.append(float(joint[i]))
    for i in range(m):
        rows.append([float(x['reb'][i]) for x in opts]+[0.]);lower.append(0.);upper.append(float(recovery[i]))
    for ix in members:
        r=[0.]*(N+1)
        for i in ix:r[i]=1.
        rows.append(r);lower.append(0.);upper.append(1.)
    rows.append([-float(sum(x['red'])/n) for x in opts]+[1.]);lower.append(-np.inf);upper.append(0.)
    ub=np.r_[np.ones(N),float(declared*capfactor)]
    res=milp(obj,integrality=np.r_[np.ones(N),0],bounds=Bounds(np.zeros(N+1),ub),constraints=LinearConstraint(np.asarray(rows),lower,upper),options={'time_limit':5.,'mip_rel_gap':0.})
    if not res.success or res.status!=0:return {'status':'not_available','reason':'optimal feasible interval plan not established','solver_status':int(res.status),'excluded':reasons,'commercial_verified':False}
    selected=[x for i,x in enumerate(opts) if res.x[i]>.5]
    if len({x['group_id'] for x in selected})!=len(selected):raise RuntimeError('solver integer validation failed')
    red=[sum(x['red'][i] for x in selected) for i in range(n)]
    red_upper=[sum(x['red_upper'][i] for x in selected) for i in range(n)]
    reb=[sum(x['reb'][i] for x in selected) for i in range(m)]
    if any(v<declared for v in red) or any(v>j for v,j in zip(red_upper,joint)) or any(v>j for v,j in zip(reb,recovery)):
        return {'status':'not_available','reason':'exact decimal physical/rebound validation failed','commercial_verified':False}
    recognizable=min(declared*capfactor,sum(red)/n)
    credit=recognizable*D(end-start)/3600*award
    cost=sum(x['cost'] for x in selected);net=credit-cost
    if net<minimum:return {'status':'not_available','reason':'conservative conditional contribution below gate','estimated_credit_lower_cny_not_settlement':credit,'cost_upper_cny':cost,'conditional_net_lower_cny_not_realized':net,'commercial_verified':False}
    return {'status':'candidate_for_offline_review','source_mode':c['source_mode'],'selected_options':[x['option_id'] for x in selected],'meter_reduction_lower_kw':red,'meter_reduction_upper_kw':red_upper,'rebound_extra_upper_kw':reb,'strict_declared_kw':declared,'conditional_recognizable_kw':recognizable,'estimated_credit_lower_cny_not_settlement':credit,'cost_upper_cny':cost,'conditional_net_lower_cny_not_realized':net,'break_even_award_cny_per_kwh':cost/(recognizable*D(end-start)/3600),'commercial_verified':False,'qualified_for_independent_review':c['source_mode']=='field_reported','scope':'offline proposed arithmetic using independently supplied verified bounds and actual award; no market order, reservation, dispatch or payment; field authority and actual meter/settlement still mandatory'}
