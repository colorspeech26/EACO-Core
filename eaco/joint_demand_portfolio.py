"""Private offline shared maximum-demand charge joint compute/DR planner.

Reuse all E179 physical, account, cohort and event/recovery constraints.
Never credit unverified DR reductions against electrical/thermal capacity or
against maximum-demand charge. One conservative *shared* billing increment
cost across all selected options, on complete remaining approved demand
windows with same-baseline uncertainty. No actual order, power control,
utility tariff selection, settlement, or achieved savings.
"""
from collections import defaultdict
from decimal import Decimal as D
from fractions import Fraction as F
from math import ceil
from time import time
import numpy as np
from scipy.optimize import milp,Bounds,LinearConstraint
from scipy.sparse import hstack,vstack,coo_matrix
from .field_operations import ident,integer,dec,boolean
from .capacity_evidence import yes
from .joint_compute_flex import build as build_joint,_form as joint_form,_exact as joint_exact,_answer,_Wup,_Wlow,_fail,solve as legacy_solve
from .robust_demand_increment import bound
from .ratchet_portfolio_cost import total_cost_bound,tail_cost

LIMIT=2**40
def _cdiv(a,b):return -(-a//b)
def _limit(x,k):
    if type(x) is not int or abs(x)>LIMIT:raise ValueError('unsupported exact integer scale: '+k)
    return x

def build(c,compute,flex,compute_meter,demand,baseline_rows,*,modeled_ratchet=False):
    """Prepare strictly complete future period evidence and per-choice upper
    load contribution numerators on same certified utility import boundary.
    A full dispatch slot MUST fit inside one demand window; partial averages
    are never extrapolated to shorter windows. Outside the entire event +
    recovery window, independent proof of zero further effects is mandatory.
    """
    cc=compute['contract'];fc=flex['contract']
    for k in ('site_id','electricity_account_id','source_mode','currency','accounting_basis','asset_config_id','inventory_id','meter_boundary_id','capacity_reservation_epoch_id','observed_at_s'):
        if c[k]!=cc[k] or c[k]!=fc[k] or c[k]!=demand[k]:raise ValueError('shared demand scope mismatch: '+k)
    if demand['schema']!=('eaco-joint-demand-portfolio-ratchet-v1' if modeled_ratchet else 'eaco-joint-demand-portfolio-v1'):raise ValueError('explicit joint demand contract schema required')
    if demand['tariff_method'] not in ('exact_kw','ceil_verified_kw_step') or demand['invoice_minor_rounding']!='half_up_verified':raise ValueError('unsupported demand method/rounding')
    if demand['source_mode'] not in ('synthetic_fixture','field_reported') or demand['currency']!='CNY':raise ValueError('explicit CNY source')
    if demand['reference_baseline_id']!=fc['authority_baseline_id']:raise ValueError('same certified reference import baseline')
    for k in ('site_id','electricity_account_id','billing_period_id','current_contract_evidence_id','verified_baseline_envelopes_evidence_id','fixed_prior_peak_or_floor_evidence_id','incremental_import_envelopes_evidence_id','same_reference_import_meter_mapping_evidence_id','private_no_double_count_demand_cost_evidence_id','complete_recovery_zero_afterwards_evidence_id'):
        ident(demand[k],k)
    yes(demand,'same_whole_billing_period_fixed_window_rule_verified','actual_contract_rate_and_rounding_verified','all_unelapsed_demand_windows_covered_verified','common_counterfactual_baseline_verified','verified_physical_import_increment_upper_not_gpu_component_verified','prior_peak_includes_all_elapsed_complete_windows_verified','same_site_import_boundary_and_reference_verified','complete_same_reference_baseline_includes_existing_commitments_verified','complete_no_candidate_effect_after_recovery_verified','all_other_shared_costs_separate_and_excluded_from_demand_verified','minimum_flex_contribution_is_exclusive_before_shared_demand_verified','single_authority_billed_demand_boundary_verified')
    if modeled_ratchet:
        if demand['no_incremental_cross_period_ratchet_or_unmodeled_capacity_obligation_verified'] is not False:raise ValueError('modeled ratchet must explicitly declare current-period-only guard false')
        yes(demand,'all_incremental_cross_period_obligations_represented_by_linked_tail_adapter_verified')
    else:yes(demand,'no_incremental_cross_period_ratchet_or_unmodeled_capacity_obligation_verified')
    # No implicit extra charging: original cost inputs must have been
    # independently recalculated to exclude this exact shared demand line.
    for o in compute['options']:
        yes(o,'option_electricity_bill_upper_excludes_this_shared_demand_charge_verified')
    for g in flex['groups']:
        for o in g['options']:
            yes(o,'option_incremental_electricity_cost_excludes_this_shared_demand_charge_verified','event_positive_import_not_greater_than_reference_verified','recovery_upper_includes_site_utility_import_verified','no_additional_import_after_recovery_verified')
    for x in compute_meter:
        yes(x,'whole_utility_import_increment_upper_covered_by_this_profile_verified','no_additional_import_outside_complete_joint_window_verified')
    q=build_joint(c,compute,flex,compute_meter)
    if q.get('status')=='not_available':return q
    q['demand']=_prepare_component(q,c,demand,baseline_rows)
    if modeled_ratchet:q['demand']['requires_compiled_ratchet']=True
    return q

def _prepare_component(q,c,demand,baseline_rows,meter_profiles_w=None):
    """Common exact tariff/window arithmetic. With separate meter profiles
    supplied, never cap local positive import using a net site constraint.
    Caller must independently validate component scope and full profiles.
    """
    a=q['cp'];b=q['fopts'];f=q['fp']
    P=integer(demand['verified_prior_peak_or_floor_w'],'verified prior peak/floor')
    now=integer(c['observed_at_s'],'observation')
    if c['source_mode']=='field_reported' and now>int(time())+2:raise ValueError('field observation cannot be future dated')
    bill_start=integer(demand['billing_period_start_s'],'billing period start')
    start=integer(demand['remaining_window_start_s'],'remaining demand start')
    end=integer(demand['billing_period_end_s'],'billing period end')
    win=integer(demand['demand_window_s'],'demand window',1);dt=f['dt']
    if not bill_start<=start<=now<start+win or not start<=f['start']<f['rec']<=end or bill_start%win or start%win or end%win or end<=start or win>3600 or win%dt or f['start']%dt or len(a)+len(b)>16000:
        raise ValueError('complete aligned remaining billing windows; no partial dispatch interval allocation')
    if integer(demand['prior_peak_cutoff_s'],'prior peak cutoff')!=start or integer(demand['baseline_envelope_certified_at_s'],'baseline issue')>now or integer(demand['baseline_envelope_valid_through_s'],'baseline validity')<end or integer(demand['tariff_contract_valid_through_s'],'tariff validity')<end or integer(demand['import_increment_profiles_valid_through_s'],'import profile validity')<f['rec']:
        raise ValueError('demand prior peak cutoff or full-window evidence validity mismatch')
    if not isinstance(baseline_rows,list) or len(baseline_rows)!=(end-start)//win or len(baseline_rows)>10000:raise ValueError('complete bounded remaining demand windows required')
    L=[];U=[];seen_baseline=set()
    for i,r in enumerate(baseline_rows):
        rid=ident(r['baseline_interval_evidence_id'],'baseline interval evidence ID')
        if rid in seen_baseline:raise ValueError('duplicate baseline interval evidence')
        seen_baseline.add(rid)
        if integer(r['start_s'],'demand start')!=start+i*win:raise ValueError('demand window gap or reorder')
        for k in ('site_id','electricity_account_id','asset_config_id','inventory_id','meter_boundary_id','capacity_reservation_epoch_id','billing_period_id','reference_baseline_id','source_mode'):
            if r[k]!=demand[k]:raise ValueError('incompatible baseline scope: '+k)
        yes(r,'common_baseline_bounds_verified','same_utility_import_boundary_verified')
        L.append(r['baseline_import_lower_w']);U.append(r['baseline_import_upper_w'])
    base=bound(L,U,[0]*len(L),P);margins=base['epigraph_offset_w']
    # numerator per fixed demand window, divided by integer slots per
    # window; each prepared profile is upper integer W for its complete
    # dispatch interval. Each action zero elsewhere only on explicit
    # complete recovery evidence. One ceil across all chosen options.
    r=win//dt;rows=defaultdict(dict)
    if meter_profiles_w is None:
        # Single authority site meter: DR event positive import certified
        # zero; recovery is explicitly included. No negative credit.
        meter_profiles_w=[[_Wup(k) for k in x['meter']] for x in a]+[[0]*f['n']+[_Wup(k) for k in x['reb']] for x in b]
        use_site_caps=True
    else:
        # Separate billable component: a local import can rise while the
        # aggregate site falls. Never apply the site meter cap to it.
        use_site_caps=False
    if len(meter_profiles_w)!=len(a)+len(b) or any(len(v)!=f['n']+f['m'] for v in meter_profiles_w):raise ValueError('incomplete prepared demand profiles')
    for j,profile in enumerate(meter_profiles_w):
        for i,v in enumerate(profile):
            if type(v) is not int or v<0:raise ValueError('nonnegative integer W profile required')
            if v:rows[(f['start']+i*dt-start)//win][j]=rows[(f['start']+i*dt-start)//win].get(j,0)+v
    maxnumer=0;zmax=0;raw_zmax=0
    # Independent mathematical upper on each integer demand numerator.
    # Per-order/group alternatives are mutually exclusive. In the legacy
    # event rows, compute load cannot exceed event room (off) or certified
    # gross reduction cap minus target (on); recovered compute+rebound
    # never exceeds recovery room. These are EXISTING site meter rows;
    # neither imports nor DR enlarge independent GPU/thermal headroom.
    slot_limits=defaultdict(int)
    for k in range(f['n']):
        off=_Wlow(q['event_room'][k]);on=max(0,_Wlow(f['joint'][k])-_Wup(f['declared']))
        j=(f['start']+k*dt-start)//win
        slot_limits[j]+=on if q['required'] else max(off,on)
    for k in range(f['m']):
        j=(f['end']+k*dt-start)//win
        slot_limits[j]+=_Wlow(q['recovery_room'][k])
    for i,v in rows.items():
        if not 0<=i<len(L):raise ValueError('profile outside remaining month')
        maxnumer=max(maxnumer,sum(v.values()))
        for w in v.values():_limit(w,'demand profile numerator')
        _limit(r*margins[i],'demand margin')
        by_order=defaultdict(int);by_group=defaultdict(int)
        for j,w in v.items():
            if j<len(a):by_order[a[j]['oid']]=max(by_order[a[j]['oid']],w)
            else:by_group[b[j-len(a)]['group_id']]=max(by_group[b[j-len(a)]['group_id']],w)
        u=min(sum(v.values()),sum(by_order.values())+sum(by_group.values()))
        if use_site_caps:u=min(u,slot_limits[i])
        zmax=max(zmax,_cdiv(u,r)-margins[i]);raw_zmax=max(raw_zmax,_cdiv(sum(v.values()),r)-margins[i])
    # zmax may be proven zero over the entire legacy feasible set. Removing
    # a redundant epigraph is then exact, not silently dropping demand.
    zmax=max(0,zmax);raw_zmax=max(0,raw_zmax)
    # Variables z (integer W) and optional qstep (integer declared
    # quantity increment rounding step count), C (integer minor units).
    rate=F(dec(demand['confirmed_currency_per_kw'],'confirmed demand rate'))
    stepkw=F(dec(demand['confirmed_round_up_kw_step'],'demand rounding step'))
    if not 0<rate<=10**6 or stepkw>10**6 or (demand['tariff_method']=='exact_kw' and stepkw!=0) or (demand['tariff_method']=='ceil_verified_kw_step' and stepkw<=0):raise ValueError('invalid demand rate or step')
    if stepkw:
        wstep=stepkw*1000;qmax=ceil(F(zmax,1)/wstep);cost_rate=rate*stepkw*100;cmax=ceil(cost_rate*qmax)
        for v in (wstep.numerator,wstep.denominator,qmax):_limit(v,'demand rounding coefficient')
    else:wstep=None;qmax=0;cost_rate=rate/10;cmax=ceil(cost_rate*zmax)
    for v in (zmax,cmax,cost_rate.numerator,cost_rate.denominator,maxnumer):_limit(v,'demand objective bounds')
    return {'source':demand,'L':L,'U':U,'P':P,'r':r,'margins':margins,'rows':dict(rows),'zmax':zmax,'unpruned_zmax':raw_zmax,'qmax':qmax,'cmax':cmax,'wstep':wstep,'cost_rate':cost_rate,'rate':rate,'billing_windows':len(L),'active_demand_windows':len(rows),'billing_start_s':bill_start,'remaining_start_s':start,'end_s':end}

def demand_cost(d,selected,mode='shared'):
    """Exact cost for prepared binary choices. Always use no credit for
    negative changes, one round-up on each affected demand average. The
    'independent' mode is deliberately pessimistic same-constraints
    comparator (independent candidate high minus baseline low)."""
    if mode not in ('shared','independent'):raise ValueError('unknown demand cost mode')
    inc=[0]*d['billing_windows']
    for i,v in d['rows'].items():inc[i]=_cdiv(sum(w for j,w in v.items() if selected[j]),d['r'])
    x=bound(d['L'],d['U'],inc,d['P'])
    z=x['paired_nonnegative_peak_increment_upper_w'] if mode=='shared' else x['independent_upper_minus_lower_peak_upper_w']
    if mode=='independent':
        # No speculative cost for choosing no positive import action. In
        # contrast to the exact shared model, this comparator can charge
        # baseline uncertainty alone if any positive import is selected.
        if not any(inc):z=0
    q=ceil(F(z,1)/d['wstep']) if d['wstep'] else None
    cost=ceil(d['cost_rate']*(q if q is not None else z))
    if d.get('requires_compiled_ratchet') and 'ratchet' not in d:raise ValueError('complete ratchet tail not compiled')
    if 'ratchet' in d:
        if mode!='shared':raise ValueError('independent current-only comparator unsupported with contract tail')
        rx=tail_cost(d['ratchet'],z)
        x.update(current_period_demand_charge_increment_upper_minor=cost,full_contract_ratchet=rx)
        cost+=rx['future_billed_increment_cost_upper_minor']
    x.update(peak_increment_upper_w=z,rounded_demand_steps=q,shared_demand_charge_increment_upper_minor=cost,
             whole_site_incremental_import_upper_w_by_remaining_window=inc)
    return x

def _exact(q,selected,mode='shared'):
    a=q['cp'];b=q['fopts'];nc=len(a);N=nc+len(b)+1
    if len(selected)!=N or any(x not in (0,1) for x in selected):return None
    cs=[v for i,v in enumerate(a) if selected[i]];fs=[v for j,v in enumerate(b,nc) if selected[j]]
    ev=selected[-1]
    ex=joint_exact(q,cs,fs,ev)
    if ex is None:return None
    dx=demand_cost(q['demand'],selected,mode)
    before=ex['combined_conditional_net_minor'];after=before-dx['shared_demand_charge_increment_upper_minor']
    if after<q['min_total']:return None
    ex.update(combined_before_shared_demand_cost_minor=before,combined_conditional_net_minor=after,shared_demand_cost=dx)
    return cs,fs,ev,ex

def _form_components(q,components,fixed_event=None,objective_mode='combined',extra_rows=()):
    """Common bounded integer model, one epigraph and currency charge
    per separately billed component. Extra physical feeder constraints
    never relax any legacy row. All choices remain the same binary vars."""
    base=joint_form(q,fixed_event,'combined')
    if isinstance(base,dict):return base
    A,lo,hi,obj,_,_=base;N=len(obj);a=q['cp'];nc=len(a)
    M=N;indices=[];bounds=[]
    for d in components:
        if d.get('requires_compiled_ratchet') and 'ratchet' not in d:raise ValueError('complete ratchet tail not compiled')
        z=M;qs=z+1 if d['wstep'] else None;C=z+2 if qs is not None else z+1;M=C+1
        bounds.extend([d['zmax']]+([d['qmax']] if qs is not None else [])+[d['cmax']])
        tail=[]
        for t in d.get('ratchet',{}).get('tail_months',[]):
            tail.append(M);M+=1;bounds.append(t['cmax'])
        if tail:
            total=M;M+=1;bounds.append(total_cost_bound(d))
        else:total=C
        indices.append((z,qs,C,tail,total))
    mat=hstack([A,coo_matrix((len(lo),M-N))],format='csr')
    row=[];col=[];val=[];lower=[];upper=[]
    def add(v,l,u):
        k=len(lower);lower.append(l);upper.append(u)
        for j,w in v.items():
            _limit(int(w),'matrix coefficient')
            if w:row.append(k);col.append(j);val.append(float(w))
        if np.isfinite(l):_limit(int(l),'constraint lower')
        if np.isfinite(u):_limit(int(u),'constraint upper')
    for d,(z,qs,C,tail,total) in zip(components,indices):
        for i,vec in d['rows'].items():add({**vec,z:-d['r']},-np.inf,d['r']*d['margins'][i])
        if qs is not None:
            w=d['wstep'];add({z:w.denominator,qs:-w.numerator},-np.inf,0)
        rate=d['cost_rate'];add({qs if qs is not None else z:rate.numerator,C:-rate.denominator},-np.inf,0)
        if tail:
            for t,T in zip(d['ratchet']['tail_months'],tail):
                add({z:t['a'],T:-t['den']},-np.inf,t['b'])
            add({C:1,**{T:1 for T in tail},total:-1},0,0)
    for v,l,u in extra_rows:add(v,l,u)
    Cs=[i[4] for i in indices]
    gross=[int(v) for v in obj]
    add({**{i:v for i,v in enumerate(gross)},**{C:-1 for C in Cs}},q['min_total'],np.inf)
    cvec=gross+[0]*(M-N)
    for C in Cs:cvec[C]=-1
    # Primary pre-shared-demand business contribution, then complete
    # economic objective, with a bound on the secondary objective range.
    K=1+sum(abs(v) for v in gross)+sum(total_cost_bound(d) for d in components)
    if objective_mode=='compute_priority':
        for i,v in enumerate(gross[:nc]):cvec[i]+=K*v
    elif objective_mode=='flex_priority':
        for j,v in enumerate(gross[nc:],nc):cvec[j]+=K*v
    elif objective_mode!='combined':raise ValueError('objective mode')
    if sum(abs(v) for v in cvec)>LIMIT or sum(bounds)>LIMIT:return _fail('bounded integer joint demand objective not qualified')
    mat=vstack([mat,coo_matrix((val,(row,col)),shape=(len(lower),M))],format='csr')
    ub=np.r_[np.ones(N),bounds]
    return mat,np.r_[lo,lower],np.r_[hi,upper],np.array(cvec,dtype=float),np.asarray(ub,dtype=float),Cs,K

def _form(q,fixed_event=None,objective_mode='combined'):
    """Compatibility single component model."""
    model=_form_components(q,[q['demand']],fixed_event,objective_mode)
    if isinstance(model,dict):return model
    A,lo,hi,obj,ub,Cs,K=model
    return A,lo,hi,obj,ub,Cs[0],K

def _integer_matrix_valid(A,lo,hi,x):
    # Independent exact integer-row check rather than float solver tolerance.
    for i in range(A.shape[0]):
        v=0
        for k in range(A.indptr[i],A.indptr[i+1]):
            w=A.data[k]
            if not np.isfinite(w) or w!=round(w):return False
            v+=int(w)*int(x[A.indices[k]])
        if np.isfinite(lo[i]) and (lo[i]!=round(lo[i]) or v<int(lo[i])):return False
        if np.isfinite(hi[i]) and (hi[i]!=round(hi[i]) or v>int(hi[i])):return False
    return True

def _solve_direct(q,fixed_event=None,objective_mode='combined',max_seconds=15.):
    if q.get('status')=='not_available':return q
    model=_form(q,fixed_event,objective_mode)
    if isinstance(model,dict):return model
    A,lo,hi,obj,ub,C,K=model;N=len(q['cp'])+len(q['fopts'])+1
    r=milp(-obj,integrality=np.ones(len(obj)),bounds=Bounds(np.zeros(len(obj)),ub),constraints=LinearConstraint(A,lo,hi),options={'mip_rel_gap':0.,'time_limit':float(max_seconds)})
    if not r.success or r.status!=0:return _fail('optimal bounded shared-demand portfolio not established',solver_status=int(r.status))
    x=np.rint(r.x)
    if np.max(np.abs(x-r.x))>1e-6 or np.any(x<0) or np.any(x>ub) or not _integer_matrix_valid(A,lo,hi,x):return _fail('integer shared-demand matrix validation failed')
    y=[int(v) for v in x[:N]]
    v=_exact(q,y)
    if v is None:return _fail('exact decimal and rational portfolio feasibility failed')
    cs,fs,ev,ex=v
    if int(x[C])!=ex['shared_demand_cost']['shared_demand_charge_increment_upper_minor']:return _fail('independent exact rounded shared charge validation failed')
    exact=ex['combined_conditional_net_minor']
    if objective_mode=='compute_priority':exact+=K*ex['compute_net_minor']
    elif objective_mode=='flex_priority':exact+=K*ex['flex_conditional_net_minor']
    if abs(float(r.fun)+exact)>.25 or abs(float(r.mip_dual_bound)+exact)>.25 or not np.isfinite(r.mip_gap) or r.mip_gap>1e-9:return _fail('integer objective/bound mismatch')
    ans=_answer(q,cs,fs,ev,ex,objective_mode);ans['status']='conditional_joint_shared_demand_plan_only';ans['scope']=__doc__
    ans['billing_windows']=q['demand']['billing_windows'];ans['active_demand_windows']=q['demand']['active_demand_windows']
    ans['compute_and_flex_subtotals_before_shared_demand_not_separately_attributed']=True
    ans['demand_model_strategy']='joint_integer_epigraph'
    ans['certified_peak_increment_bound_w']=q['demand']['zmax']
    ans['unpruned_peak_increment_bound_w']=q['demand']['unpruned_zmax']
    return ans

def solve(q,fixed_event=None,objective_mode='combined',max_seconds=15.,strategy='auto'):
    if q.get('status')=='not_available':return q
    if strategy not in ('auto','direct'):raise ValueError('unsupported solver strategy')
    if q['demand'].get('requires_compiled_ratchet') and 'ratchet' not in q['demand']:raise ValueError('complete ratchet tail not compiled')
    if strategy=='auto' and q['demand']['zmax']==0:
        old=legacy_solve(q,fixed_event,objective_mode,max_seconds)
        if old.get('status')!='conditional_joint_plan_only':return old
        csid=set(old['compute']['selected_option_ids']);fsid=set(old['selected_flex_option_ids'])
        y=[int(x['id'] in csid) for x in q['cp']]+[int(x['option_id'] in fsid) for x in q['fopts']]+[int(old['event_selected'])]
        v=_exact(q,y)
        if v is None or v[3]['shared_demand_cost']['shared_demand_charge_increment_upper_minor']!=0 or v[3]['combined_conditional_net_minor']!=old['combined_conditional_net_minor']:
            return _fail('redundant shared epigraph proof validation failed')
        cs,fs,ev,ex=v
        ans=_answer(q,cs,fs,ev,ex,objective_mode);ans['status']='conditional_joint_shared_demand_plan_only';ans['scope']=__doc__
        ans.update(billing_windows=q['demand']['billing_windows'],active_demand_windows=q['demand']['active_demand_windows'],
                   compute_and_flex_subtotals_before_shared_demand_not_separately_attributed=True,demand_model_strategy='proved_zero_shared_epigraph',
                   certified_peak_increment_bound_w=0,unpruned_peak_increment_bound_w=q['demand']['unpruned_zmax'])
        return ans
    return _solve_direct(q,fixed_event,objective_mode,max_seconds)

def evaluate(c,compute,flex,compute_meter,demand,baseline_rows):
    q=build(c,compute,flex,compute_meter,demand,baseline_rows)
    if q.get('status')=='not_available':return q
    return solve(q)

def _required_joint_source_evidence(p):
    required={}
    def add(role,v):
        k=ident(v,'source evidence ID')
        if k in required and required[k]!=role:raise ValueError('evidence ID reused across incompatible planning source roles')
        required[k]=role
    c=p['contract'];cc=p['compute']['contract'];fc=p['flex']['contract']
    for k,role in {
        'joint_profile_certificate_id':'shared_safety_inventory','combined_cost_allocation_evidence_id':'exclusive_cost_allocation',
        'joint_meter_reference_evidence_id':'baseline_envelope','full_impacted_resource_crosswalk_id':'shared_safety_inventory',
        'commitment_ledger_crosswalk_evidence_id':'shared_safety_inventory','independent_review_id':'independent_review',
        'award_authority_evidence_id':'award_authority','combined_recovery_no_double_budget_certificate_id':'shared_safety_inventory'}.items():add(role,c[k])
    add('customer_contract',cc['complete_order_cohort_evidence_id'])
    add('shared_safety_inventory',cc['independent_joint_profile_envelope_id'])
    add('exclusive_cost_allocation',cc['cost_allocation_boundary_id'])
    add('award_authority',fc['award_agreement_id'])
    add('baseline_envelope',fc['authority_baseline_id'])
    for x in p['compute']['orders']:
        add('customer_contract',x['source_contract_id']);add('customer_contract',x['revenue_evidence_id'])
    for x in p['compute']['profiles']:
        for k in ('profile_evidence_id','joint_execution_evidence_id','acceptance_definition_evidence_id','deadline_evidence_id'):add('shared_safety_inventory',x[k])
    for x in p['compute']['options']:
        add('exclusive_cost_allocation',x['cost_evidence_id']);add('shared_safety_inventory',x['placement_evidence_id'])
    for x in p['compute_meter']:
        add('site_import_profile',x['meter_increment_upper_profile_id']);add('shared_safety_inventory',x['meter_profile_joint_safety_evidence_id'])
    for g in p['flex']['groups']:
        for x in g['options']:
            for k,role in (('profile_evidence_id','shared_safety_inventory'),('deadline_evidence_id','shared_safety_inventory'),('cost_evidence_id','exclusive_cost_allocation'),('recovery_evidence_id','site_import_profile'),('meter_response_evidence_id','site_import_profile')):add(role,x[k])


    return required

def required_source_evidence(p):
    """Minimum immutable source attachments for signed prospective demand
    review. IDs/locators are assertions, not a source authenticity check.
    The baseline fixed-window export must locate each complete interval."""
    required=_required_joint_source_evidence(p)
    def add(role,v):
        k=ident(v,'source evidence ID')
        if k in required and required[k]!=role:raise ValueError('evidence ID reused across incompatible planning source roles')
        required[k]=role
    d=p['demand']
    for k,role in {
        'current_contract_evidence_id':'demand_tariff','verified_baseline_envelopes_evidence_id':'baseline_envelope',
        'fixed_prior_peak_or_floor_evidence_id':'prior_peak_floor','incremental_import_envelopes_evidence_id':'site_import_profile',
        'same_reference_import_meter_mapping_evidence_id':'site_import_profile','private_no_double_count_demand_cost_evidence_id':'exclusive_cost_allocation',
        'complete_recovery_zero_afterwards_evidence_id':'site_import_profile'}.items():add(role,d[k])
    for row in p['baseline_rows']:add('baseline_envelope',row['baseline_interval_evidence_id'])
    return required

def signed_source_index_review(p,manifest):
    """Complete evidence attachment role, SHA and distinct record locator
    coverage. No semantic authenticity, safety or commercial validation."""
    return _source_index_review(required_source_evidence(p),p.get('demand_evidence_index'),manifest)

def _source_index_review(required,idx,manifest):
    files={f['path']:f for f in manifest['files'] if f['role']!='input_payload'}
    if not isinstance(idx,list) or not 1<=len(idx)<=100000:raise ValueError('complete signed planning evidence index required')
    seen=set();locs=set();paths=set()
    for x in idx:
        k=ident(x['evidence_id'],'evidence ID');path=ident(x['manifest_path'],'attachment path');loc=ident(x['record_locator'],'record locator')
        if k in seen or (path,loc) in locs or len(loc)>512:raise ValueError('duplicate planning reference or locator')
        v=files.get(path)
        if k not in required or v is None or v['role']!=required[k] or v['sha256']!=x['source_sha256']:raise ValueError('missing/mismatched demand source role or digest')
        seen.add(k);locs.add((path,loc));paths.add(path)
    if seen!=set(required):raise ValueError('incomplete signed demand planning source index')
    return {'status':'signed_planning_source_locator_coverage_only','complete_required_reference_count':len(required),'referenced_attachment_count':len(paths),'commercial_verified':False}

def _exact_box_lp_upper(model,seconds):
    """Integer upper certificate for a bounded *mixed* integer epigraph.
    Any nonnegative rational row multipliers y for Ax<=b provide
    b*y + sum(upper_j*max(0,c_j-(A^T*y)_j)). LP dual just suggests y;
    exact Python integer arithmetic verifies the inequality, not LP
    feasibility or floating feasibility. Thus sound for binary choices,
    bounded integer demand W, rounding count and minor currency units.
    """
    from scipy.optimize import linprog
    if isinstance(model,dict) or seconds<=0:return None
    A,lo,hi,obj,ub,_,_=model
    up=np.isfinite(hi);down=np.isfinite(lo)
    M=vstack([A[up],-A[down]],format='csr');rhs=np.r_[hi[up],-lo[down]]
    if any(v!=round(float(v)) for v in M.data) or any(v!=round(float(v)) for v in rhs) or any(v!=round(float(v)) for v in obj) or any(not np.isfinite(v) or v<0 or v!=round(float(v)) for v in ub):raise ValueError('exact generalized upper certificate requires bounded integer matrix')
    res=linprog(-obj,A_ub=M,b_ub=rhs,bounds=[(0,float(v)) for v in ub],method='highs',options={'time_limit':float(seconds)})
    if not res.success or res.status!=0:return None
    marg=np.asarray(res.ineqlin.marginals)
    if not np.all(np.isfinite(marg)):return None
    den=10**6;y=[max(0,int(round(float(-v)*den))) for v in marg]
    total=sum(int(v)*a for v,a in zip(rhs,y));reduced=[int(v)*den for v in obj]
    for i,a in enumerate(y):
        if not a:continue
        for k in range(M.indptr[i],M.indptr[i+1]):reduced[int(M.indices[k])]-=int(M.data[k])*a
    total+=sum(int(b)*max(0,a) for b,a in zip(ub,reduced))
    return total//den

def solve_split_shared(q,max_seconds=8.):
    """Experimental exact two branches; no default use. Fail closed if
    either branch cannot be proven infeasible or bounded by an exact
    integer upper certificate within whole budget. No approximate incumbent."""
    from time import monotonic
    from .joint_compute_flex import solve_split_prune
    t=monotonic()
    def left():return max_seconds-(monotonic()-t)
    if q.get('status')=='not_available':return q
    if q['demand'].get('requires_compiled_ratchet'):raise ValueError('experimental branching not validated for full contract ratchet')
    if q['required']:
        ans=solve(q,1,max_seconds=max(.01,left()))
        return ans if left()>=0 else _fail('full split demand budget exhausted',solver_status=1)
    if q['demand']['zmax']==0:
        old=solve_split_prune(q,max_seconds=max(.01,left()))
        if left()<0:return _fail('full split demand budget exhausted',solver_status=1)
        if old.get('status')!='conditional_joint_plan_only':return old
        csid=set(old['compute']['selected_option_ids']);fsid=set(old['selected_flex_option_ids'])
        y=[int(x['id'] in csid) for x in q['cp']]+[int(x['option_id'] in fsid) for x in q['fopts']]+[int(old['event_selected'])]
        v=_exact(q,y)
        if v is None or v[3]['combined_conditional_net_minor']!=old['combined_conditional_net_minor'] or v[3]['shared_demand_cost']['shared_demand_charge_increment_upper_minor']:return _fail('zero-demand legacy split certificate mismatch')
        cs,fs,ev,ex=v
        a=_answer(q,cs,fs,ev,ex);a.update(status='conditional_joint_shared_demand_plan_only',scope=__doc__,demand_model_strategy='experimental_zero_demand_legacy_split',branch_certificate=old.get('branch_certificate'),certified_peak_increment_bound_w=0,unpruned_peak_increment_bound_w=q['demand']['unpruned_zmax'],billing_windows=q['demand']['billing_windows'],active_demand_windows=q['demand']['active_demand_windows'],compute_and_flex_subtotals_before_shared_demand_not_separately_attributed=True)
        return a
    # Fixed event off first. If that exact feasible optimum is strong enough,
    # an independent exact generalized dual upper can avoid event-on MILP.
    a=solve(q,0,max_seconds=max(.01,min(left(),.42*max_seconds)),strategy='direct')
    ok=lambda v:v.get('status')=='conditional_joint_shared_demand_plan_only'
    ub1=_exact_box_lp_upper(_form(q,1),min(1.0,max(0.,left()*.2))) if ok(a) and left()>.05 else None
    if ok(a) and ub1 is not None and ub1<=a['combined_conditional_net_minor'] and left()>=0:
        a['branch_certificate']={'strategy':'exact_off_generalized_rational_upper_on','event_on_upper_bound_minor':ub1};return a
    if left()<=.05:return _fail('full split demand budget exhausted',solver_status=1)
    b=solve(q,1,max_seconds=max(.01,left()*.88),strategy='direct')
    if left()<0:return _fail('full split demand budget exhausted',solver_status=1)
    if ok(a) and (ok(b) or b.get('solver_status')==2):
        z=max((x for x in (a,b) if ok(x)),key=lambda x:x['combined_conditional_net_minor'])
        z['branch_certificate']={'strategy':'fixed_branches_certified'};return z
    if ok(b):
        if a.get('solver_status')==2:
            b['branch_certificate']={'strategy':'off_infeasible_on_exact'};return b
        ub0=_exact_box_lp_upper(_form(q,0),max(0.,left()*.9))
        if left()>=0 and ub0 is not None and ub0<=b['combined_conditional_net_minor']:
            b['branch_certificate']={'strategy':'exact_on_generalized_rational_upper_off','event_off_upper_bound_minor':ub0};return b
    return _fail('both shared demand branches not certified within budget',solver_status=1)
