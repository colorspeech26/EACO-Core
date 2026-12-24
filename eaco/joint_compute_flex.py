"""Offline joint compute-order and one contracted DR window arbitration.
No market order, nomination, dispatch, scheduling, release or equipment act.
Conservative fixed declared-kW credit (no extra recognition), whole-W grid,
integer cents, exact Decimal recheck. Independent joint profiles mandatory.
"""
from collections import defaultdict,Counter
from fractions import Fraction
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import numpy as np
from scipy.optimize import milp,linprog,Bounds,LinearConstraint
from scipy.sparse import coo_matrix,vstack
from .field_operations import dec,ident,integer,boolean
from .capacity_evidence import yes
from .multiclass_offer import prepare as prepare_compute,_validate,_summary
from .flex_offer import prepare as prepare_flex

def _fail(reason,**kw):
    return {'status':'not_available','reason':reason,'commercial_verified':False,'can_sell_or_reserve_automatically':False,**kw}
def _ceil(v):return int(v.to_integral_value(rounding=ROUND_CEILING))
def _floor(v):return int(v.to_integral_value(rounding=ROUND_FLOOR))
def _vec(v,n,k):
    if not isinstance(v,list) or len(v)!=n:raise ValueError('incomplete interval vector: '+k)
    return [dec(x,k) for x in v]
def _Wlow(x):return _floor(x*1000)
def _Wup(x):return _ceil(x*1000)
def build(c,compute,flex,compute_meter):
    cc=compute['contract'];fc=flex['contract']
    if c['source_mode'] not in ('synthetic_fixture','field_reported') or c['currency']!='CNY':raise ValueError('explicit compatible CNY scope required')
    for k in ('source_mode','currency','inventory_id','asset_config_id','meter_boundary_id','capacity_reservation_epoch_id'):
        if c[k]!=cc[k] or c[k]!=fc[k]:raise ValueError('mixed compute/flex epoch or scope: '+k)
    if c['accounting_basis'] not in ('tax_exclusive','tax_inclusive') or c['accounting_basis']!=cc['accounting_basis'] or c['accounting_basis']!=fc['accounting_basis']:raise ValueError('mixed price/accounting basis')
    if integer(cc['observed_at_s'],'compute timestamp')!=integer(fc['observed_at_s'],'flex timestamp') or c['observed_at_s']!=cc['observed_at_s']:raise ValueError('one explicit common observation timestamp')
    for k in ('joint_profile_certificate_id','combined_cost_allocation_evidence_id','joint_meter_reference_evidence_id','full_impacted_resource_crosswalk_id','commitment_ledger_crosswalk_evidence_id','independent_review_id','award_authority_evidence_id'):
        ident(c[k],k)
    yes(c,'same_approved_reference_baseline_without_new_orders_verified','joint_net_meter_load_and_response_nonoverlap_verified','whole_facility_incremental_compute_load_includes_auxiliary_verified','independent_combined_cooling_electrical_action_budget_verified','all_impacted_physical_resource_id_crosswalk_complete_verified','complete_current_commitment_crosswalk_verified','joint_cost_and_opportunity_loss_no_double_charge_verified','no_double_sale_or_deliberate_baseline_raising_verified','same_accounting_basis_and_tax_treatment_verified')
    required=boolean(c['event_already_binding'],'event_already_binding')
    if not required:yes(c,'authority_optional_participation_verified')
    if integer(cc['window_start_s'],'compute start')!=integer(fc['start_s'],'event start') or integer(cc['window_end_s'],'compute end')!=integer(fc['recovery_end_s'],'recovery end'):raise ValueError('compute window must cover complete event plus recovery')
    cp,orders,hosts,site,excluded=prepare_compute(cc,compute['hosts'],compute['devices'],compute['commitments'],compute['profiles'],compute['orders'],compute['options'])
    fp=prepare_flex(fc,flex['groups'],flex['commitments'])
    if fp['status']!='prepared':return _fail('flexibility evidence not prepared',flex_status=fp['reason'])
    n=fp['n'];m=fp['m'];L=n+m
    event_room=_vec(c['joint_event_additional_site_headroom_kw'],n,'event site headroom')
    recovery_room=_vec(c['joint_recovery_additional_site_headroom_kw'],m,'recovery site headroom')
    ident(c['combined_recovery_no_double_budget_certificate_id'],'recovery budget certificate')
    if not isinstance(compute_meter,list):raise ValueError('complete compute incremental meter profiles')
    all_cp_ids={o['option_id'] for o in compute['options']};meter={}
    for x in compute_meter:
        k=ident(x['compute_option_id'],'compute meter option')
        if k in meter or k not in all_cp_ids:raise ValueError('duplicate/unknown compute meter option')
        for q in ('meter_increment_upper_profile_id','meter_profile_joint_safety_evidence_id','reference_baseline_id'):ident(x[q],q)
        if x['reference_baseline_id']!=fc['authority_baseline_id'] or x['source_mode']!=c['source_mode']:raise ValueError('compute baseline/source mismatch')
        yes(x,'actual_interval_upper_increment_independently_certified','contains_all_site_auxiliary_on_same_boundary_verified','joint_response_compatibility_verified')
        meter[k]=_vec(x['upper_additional_meter_kw'],L,'compute meter upper')
    if set(meter)!=all_cp_ids:raise ValueError('compute meter profile coverage incomplete')
    # The meter impact may include facility auxiliary load above GPU host
    # profile. Never use DR relief to relax independent host/thermal budget.
    # Cross-screen both independent commitment ledgers, not only new options.
    # No assumption of authority to curtail already committed compute.
    compute_locked={k for r in compute['commitments']
                    if r['start_s']<fp['rec'] and fp['start']<r['end_s']
                    for k in r['physical_gpu_ids']}
    flex_locked={k for r in flex['commitments']
                 if r['status'] in ('held','accepted') and r['start_s']<fp['rec'] and fp['start']<r['recovery_end_s']
                 for k in r['physical_resource_ids']}
    cp=[{**x,'meter':meter[x['id']]} for x in cp if not set(x['ids'])&flex_locked]
    fopts=[x for x in fp['opts'] if not set(x['physical_resource_ids'])&compute_locked]
    # Shared IDs are explicitly canonical physical IDs. Every affected
    # compute device must be enumerated in any corresponding flex group.
    fopts=[{**x,'cost_minor':_ceil(x['cost']*100)} for x in fopts]
    declared=fp['declared']
    credit=_floor(declared*D(fp['end']-fp['start'])/3600*fp['award']*100)
    minimum_flex=_ceil(fp['minimum']*100)
    min_total=_ceil(dec(c['minimum_combined_contribution_cny'],'minimum joint contribution')*100)
    if credit>2**40 or sum(abs(x['net']) for x in cp)+sum(x['cost_minor'] for x in fopts)+credit>2**40:raise ValueError('objective magnitude too large')
    if len(cp)+len(fopts)>16000:raise ValueError('bounded candidate input')
    return dict(cp=cp,fp=fp,fopts=fopts,orders=orders,hosts=hosts,site=site,excluded=excluded,event_room=event_room,recovery_room=recovery_room,credit=credit,min_flex=minimum_flex,min_total=min_total,required=required)

def _exact(q,cs,fs,z):
    cp=q['cp'];f=q['fp'];n=f['n'];m=f['m']
    if not _validate(cs,q['orders'],q['hosts'],q['site']):return None
    if q['required'] and not z:return None
    if not z and fs:return None
    if len({x['group_id'] for x in fs})!=len(fs):return None
    compute_ids=set(k for x in cs for k in x['ids'])
    flex_ids=set(k for x in fs for k in x['physical_resource_ids'])
    if compute_ids&flex_ids:return None
    if len(flex_ids)!=sum(len(x['physical_resource_ids']) for x in fs):return None
    load=[sum((x['meter'][i] for x in cs),D(0)) for i in range(n+m)]
    red=[sum((x['red'][i] for x in fs),D(0)) for i in range(n)]
    gross_upper=[sum((x['red_upper'][i] for x in fs),D(0)) for i in range(n)]
    reb=[sum((x['reb'][i] for x in fs),D(0)) for i in range(m)]
    net_lower=[a-b for a,b in zip(red,load[:n])]
    recovery=[a+b for a,b in zip(reb,load[n:])]
    if z and any(x<f['declared'] for x in net_lower):return None
    if any(-x>r for x,r in zip(net_lower,q['event_room'])):return None
    if any(v>p for v,p in zip(gross_upper,f['joint'])):return None
    if any(v>p for v,p in zip(reb,f['recovery'])):return None
    if any(v>p for v,p in zip(recovery,q['recovery_room'])):return None
    flex_net=q['credit']*z-sum(x['cost_minor'] for x in fs)
    if z and flex_net<q['min_flex']:return None
    total=flex_net+sum(x['net'] for x in cs)
    if total<q['min_total']:return None
    return {'combined_conditional_net_minor':total,'compute_net_minor':sum(x['net'] for x in cs),'flex_conditional_net_minor':flex_net,'declared_credit_minor_lower_not_settlement':q['credit']*z,
            'compute_meter_increment_upper_kw':load,'gross_reduction_lower_kw':red,'gross_reduction_upper_kw':gross_upper,'net_reduction_lower_kw':net_lower,'combined_recovery_increment_upper_kw':recovery}

def _form(q,fixed_event=None,objective_mode="combined"):
    if q.get('status')=='not_available':return q
    a=q['cp'];b=q['fopts'];f=q['fp'];nc=len(a);nf=len(b);N=nc+nf+1;z=N-1;n=f['n'];m=f['m']
    row=[];col=[];val=[];lo=[];hi=[]
    def add(d,l,u):
        k=len(lo);lo.append(l);hi.append(u)
        for j,v in d.items():
            if v:row.append(k);col.append(j);val.append(float(v))
    # CPU, RAM, exact physical IDs, host/site upper budgets and required work.
    devices=defaultdict(dict);order=defaultdict(dict);host=defaultdict(lambda:defaultdict(dict));groups=defaultdict(dict)
    for i,x in enumerate(a):
        for k in x['ids']:devices[k][i]=1
        order[x['oid']][i]=1
        for k in ('cpu','ram','wp','wh'):host[x['host']][k][i]=x[k]
    for j,x in enumerate(b,nc):
        for k in x['physical_resource_ids']:devices[k][j]=1
        groups[x['group_id']][j]=1
    for d in devices.values():add(d,0,1)
    for k,x in q['orders'].items():add(order[k],int(x['required']),1)
    for hid,vals in host.items():
        for k,d in vals.items():add(d,0,q['hosts'][hid][k])
    for k in ('wp','wh'):add({i:x[k] for i,x in enumerate(a)},0,q['site'][k])
    for d in groups.values():add({**d,z:-1},-np.inf,0)
    if q['required'] and fixed_event==0:return _fail('binding event cannot be declined')
    if q['required'] or fixed_event is not None:add({z:1},1 if q['required'] else fixed_event,1 if q['required'] else fixed_event)
    # Event z=0: no response and compute load limited by certified headroom.
    # Event z=1: net reduction lower >= declared every interval. New compute
    # consumption explicitly offsets DR, even on different UUIDs.
    for i in range(n):
        er=_Wlow(q['event_room'][i]);tar=_Wup(f['declared'])
        d={j:-_Wup(x['meter'][i]) for j,x in enumerate(a)}
        d.update({nc+j:_Wlow(x['red'][i]) for j,x in enumerate(b)})
        add({**d,z:-(tar+er)},-er,np.inf)
        add({nc+j:_Wup(x['red_upper'][i]) for j,x in enumerate(b)},0,_Wlow(f['joint'][i]))
    for i in range(m):
        d={nc+j:_Wup(x['reb'][i]) for j,x in enumerate(b)}
        add(d,0,_Wlow(f['recovery'][i]))
        d.update({j:_Wup(x['meter'][n+i]) for j,x in enumerate(a)})
        add(d,0,_Wlow(q['recovery_room'][i]))
    add({**{nc+j:-x['cost_minor'] for j,x in enumerate(b)},z:q['credit']-q['min_flex']},0,np.inf)
    combined=[x['net'] for x in a]+[-x['cost_minor'] for x in b]+[q['credit']]
    add({i:v for i,v in enumerate(combined)},q['min_total'],np.inf)
    # Exact priority comparators: same complete constraints and alternatives,
    # no weaker feasibility test. Prioritize a business stream, then the
    # other. Bound scalarization by the full absolute other-stream range.
    cm=1+sum(abs(x['net']) for x in a)
    fm=1+sum(x['cost_minor'] for x in b)+q['credit']
    if objective_mode=='combined':coeff=combined
    elif objective_mode=='compute_priority':coeff=[x['net']*fm for x in a]+combined[nc:]
    elif objective_mode=='flex_priority':coeff=combined[:nc]+[v*cm for v in combined[nc:]]
    else:raise ValueError('unknown objective mode')
    if sum(abs(v) for v in coeff)>2**40:return _fail('bounded integer objective scale not qualified')
    objective=np.asarray(coeff,dtype=np.float64)
    if max((abs(x) for x in val),default=0)>2**40:raise ValueError('constraint scale exceeds bounded integer safety')
    A=coo_matrix((val,(row,col)),shape=(len(lo),N)).tocsr()
    return A,np.asarray(lo,dtype=float),np.asarray(hi,dtype=float),objective,cm,fm

def _answer(q,cs,fs,ev,ex,objective_mode='combined'):
    return {'status':'conditional_joint_plan_only','objective_mode':objective_mode,'event_selected':bool(ev),'compute':_summary(cs,q['orders']),'selected_flex_option_ids':[x['option_id'] for x in fs],**ex,'commercial_verified':False,'can_sell_or_reserve_automatically':False,'scope':'Fixed award-declared kW only; independently certified compute whole-facility load offsets DR meter reduction, disjoint UUIDs and exclusive shared budgets, recovery additive certified; no field settlement, market offer, order, dispatch or command.'}

def _solve_raw(q,fixed_event=None,objective_mode="combined",max_seconds=15.):
    model=_form(q,fixed_event,objective_mode)
    if isinstance(model,dict):return model,None
    A,lo,hi,objective,cm,fm=model
    a=q['cp'];b=q['fopts'];nc=len(a);N=len(objective);z=N-1
    r=milp(-objective,integrality=np.ones(N),bounds=Bounds(np.zeros(N),np.ones(N)),constraints=LinearConstraint(A,lo,hi),options={'mip_rel_gap':0.,'time_limit':float(max_seconds)})
    if not r.success or r.status!=0:return _fail('optimal bounded joint plan not established',solver_status=int(r.status)),None
    x=np.rint(r.x)
    if np.max(np.abs(x-r.x))>1e-6:return _fail('integer solution validation failed'),None
    cs=[v for i,v in enumerate(a) if x[i]];fs=[v for j,v in enumerate(b,nc) if x[j]]
    ev=int(x[z]);ex=_exact(q,cs,fs,ev)
    if ex is None:return _fail('exact decimal joint feasibility validation failed'),None
    verified_obj=ex['combined_conditional_net_minor'] if objective_mode=='combined' else (ex['compute_net_minor']*fm+ex['flex_conditional_net_minor'] if objective_mode=='compute_priority' else ex['compute_net_minor']+ex['flex_conditional_net_minor']*cm)
    if abs(float(r.fun)+verified_obj)>.25 or abs(float(r.mip_dual_bound)+verified_obj)>.25 or not np.isfinite(r.mip_gap) or r.mip_gap>1e-9:return _fail('exact decimal and integer objective validation failed'),None
    return _answer(q,cs,fs,ev,ex,objective_mode),(cs,fs,ev)
def solve(q,fixed_event=None,objective_mode='combined',max_seconds=15.):
    return _solve_raw(q,fixed_event,objective_mode,max_seconds)[0]

def _exact_lp_upper(A,lo,hi,objective,seconds):
    """Integer-cent Lagrangian upper-bound certificate for max c*x.
    Each row Ax<=b, any nonnegative rational multiplier y yields
    upper b*y + sum(max(0,c-A^T*y)), since 0<=x<=1. LP provides a candidate
    multiplier only. Exact Python integer calculation checks the upper;
    no floating feasibility or solver tolerance used to prune.
    """
    up=np.isfinite(hi);down=np.isfinite(lo)
    M=vstack([A[up],-A[down]],format='csr');rhs=np.r_[hi[up],-lo[down]]
    if any(v!=round(float(v)) for v in M.data) or any(v!=round(float(v)) for v in rhs) or any(v!=round(float(v)) for v in objective):raise ValueError('certificate requires integer coefficient matrix')
    if seconds<=0:return None,1
    r=linprog(-objective,A_ub=M,b_ub=rhs,bounds=(0,1),method='highs',options={'time_limit':float(seconds)})
    if not r.success or r.status!=0:return None,int(r.status)
    marg=np.asarray(r.ineqlin.marginals)
    if not np.all(np.isfinite(marg)):return None,4
    den=10**6
    y=[max(0,int(round(float(-v)*den))) for v in marg]
    total=sum(int(b)*v for b,v in zip(rhs,y))
    reduced=[int(c)*den for c in objective]
    for i,v in enumerate(y):
        if not v:continue
        for k in range(M.indptr[i],M.indptr[i+1]):reduced[int(M.indices[k])]-=int(M.data[k])*v
    total+=sum(max(0,v) for v in reduced)
    return total//den,0

def _event0_redundant(q):
    # Bound total metered increments with one alternative per order. Ignore
    # GPU/host exclusion for this upper: loosen rather than undercount.
    f=q['fp'];n=f['n'];m=f['m'];by=defaultdict(lambda:[0]*(n+m))
    for x in q['cp']:
        for i,v in enumerate(x['meter']):by[x['oid']][i]=max(by[x['oid']][i],_Wup(v))
    total=[sum(v[i] for v in by.values()) for i in range(n+m)]
    # Certified independent allocated electrical budgets are also constraints
    # of the compute subproblem. Bound each host's additional whole-meter
    # upper by the max exact ratio W_meter_upper / rounded_W_host_option
    # multiplied by that host's reserved electrical W; all integer/rational.
    # This never permits DR relief to create GPU headroom.
    for i in range(n+m):
        ratio=defaultdict(Fraction)
        for x in q['cp']:
            if x['wp']<=0:raise ValueError('positive option watt envelope required')
            r=Fraction(_Wup(x['meter'][i]),x['wp'])
            ratio[x['host']]=max(ratio[x['host']],r)
        bound=sum((rat*q['hosts'][hid]['wp'] for hid,rat in ratio.items()),Fraction(0))
        total[i]=min(total[i],bound)
    return all(v<=_Wlow(b) for v,b in zip(total,q['event_room']+q['recovery_room']))

def solve_split(q,max_seconds=15.):
    """Optional one-event disjunction. Exact certified branches, or an exact
    rational Lagrangian upper proving an unneeded branch cannot beat the
    known integer-cent incumbent. Fail closed if whole budget insufficient.
    """
    import time
    from .multiclass_offer import _solve as compute_solve
    if q.get('status')=='not_available':return q
    t=time.monotonic()
    def left():return max_seconds-(time.monotonic()-t)
    if q['required']:
        r=solve(q,1,max_seconds=max(.01,left()))
        return r if left()>=0 else _fail('whole split-solve wall-clock budget exhausted',solver_status=1)
    # Exact event-off under independently redundant meter limits, else full
    # fixed-0 model. No response revenue or flexibility option when absent.
    if _event0_redundant(q):
        s,status=compute_solve(q['cp'],q['orders'],q['hosts'],q['site'],secondary=False,time_limit=max(.01,min(left(),max_seconds*.48)))
        if s is None:b0=_fail('event-off exact branch not established',solver_status=status)
        else:
            ex=_exact(q,s,[],0)
            b0=_answer(q,s,[],0,ex) if ex is not None else _fail('event-off minimum contribution gate',solver_status=2)
    else:b0=solve(q,0,max_seconds=max(.01,min(left(),max_seconds*.48)))
    f1=_form(q,1)
    ub=None;lp_status=None
    if not isinstance(f1,dict) and left()>.1:
        ub,lp_status=_exact_lp_upper(*f1[:4],seconds=max(.01,min(2.,left()*.2)))
    incumbent=b0.get('combined_conditional_net_minor')
    if incumbent is not None and ub is not None and ub<=incumbent and left()>=0:
        b0['branch_certificate']={'strategy':'exact_off_and_integer_dual_bound_on','event_off_exact':True,'event_on_upper_bound_minor':ub,'wall_s':time.monotonic()-t}
        return b0
    if left()<=.05:return _fail('whole split-solve budget exhausted',solver_status=1)
    b1=solve(q,1,max_seconds=max(.01,left()))
    s0=b0.get('combined_conditional_net_minor');s1=b1.get('combined_conditional_net_minor')
    if left()<0:return _fail('whole split-solve wall-clock budget exhausted',solver_status=1)
    if s0 is not None and (s1 is not None or b1.get('solver_status')==2):
        best=b0 if s1 is None or s0>=s1 else b1
        best['branch_certificate']={'strategy':'two_fixed_branches','event_off_exact':True,'event_on_exact':s1 is not None,'event_on_infeasible_solver_status':s1 is None,'event_on_upper_bound_minor':ub,'wall_s':time.monotonic()-t}
        return best
    if s1 is not None and b0.get('solver_status')==2:
        b1['branch_certificate']={'strategy':'two_fixed_branches','event_off_infeasible_solver_status':True,'event_on_exact':True,'wall_s':time.monotonic()-t}
        return b1
    return _fail('both fixed event branches not certified within budget',solver_status=1,off_status=b0['status'],on_status=b1['status'],event_on_upper_bound_minor=ub)

def solve_split_prune(q,max_seconds=15.):
    """Integer upper bound for event-on + independent event-off incumbent
    can prove event-off is the only branch requiring exact optimization.
    Full remaining budget then spent on that branch. No candidate from a
    greedy incumbent if exact event-off optimum not independently certified.
    """
    import time
    from .multiclass_offer import _solve as compute_solve,_greedy
    if q.get('status')=='not_available':return q
    t=time.monotonic()
    def left():return max_seconds-(time.monotonic()-t)
    if q['required']:return solve_split(q,max_seconds)
    if not _event0_redundant(q):
        return solve_split(q,max(.01,left()))
    model=_form(q,1)
    if isinstance(model,dict):return solve_split(q,max(.01,left()))
    ub,lp_status=_exact_lp_upper(*model[:4],seconds=max(.01,min(2.,left()*.2)))
    inc=None
    if ub is not None and left()>.05:
        mandatory=[x for x in q['cp'] if q['orders'][x['oid']]['required']]
        s,status=compute_solve(mandatory,q['orders'],q['hosts'],q['site'],secondary=False,time_limit=max(.01,min(1.,left()*.1)))
        if s is not None:
            v=_greedy(s,q['cp'],q['orders'],q['hosts'],q['site'],key=lambda x:-x['net'])
            ex=_exact(q,v,[],0)
            if ex is not None:inc=ex['combined_conditional_net_minor']
    if ub is not None and inc is not None and ub<=inc and left()>.05:
        s,status=compute_solve(q['cp'],q['orders'],q['hosts'],q['site'],secondary=False,time_limit=max(.01,left()))
        if left()<0:return _fail('whole split-prune deadline exceeded',solver_status=1)
        if s is None:return _fail('exact off branch optimum not established after proof',solver_status=status,event_on_upper_bound_minor=ub)
        ex=_exact(q,s,[],0)
        if ex is None or ex['combined_conditional_net_minor']<inc:return _fail('exact off branch validation failed')
        r=_answer(q,s,[],0,ex)
        r['branch_certificate']={'strategy':'early_integer_dual_bound_and_feasible_incumbent','event_on_upper_bound_minor':ub,'off_feasible_incumbent_minor':inc,'event_off_exact':True,'wall_s':time.monotonic()-t}
        return r
    return solve_split(q,max(.01,left())) if left()>.05 else _fail('whole split-prune deadline exceeded',solver_status=1)

def evaluate(c,compute,flex,compute_meter):
    q=build(c,compute,flex,compute_meter)
    if q.get('status')=='not_available':return q
    r=solve(q)
    if r['status']=='conditional_joint_plan_only' and not q['required']:
        r['compute_only_comparator']=solve(q,0)
        r['event_binding_comparator']=solve(q,1)
    return r
