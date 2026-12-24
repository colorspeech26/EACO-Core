"""One-window conditional economic screening of independent customer orders.

Joint physical GPU identities, whole-host resources and independent reserved
site headroom, with explicit order alternatives. No time-sharing, borrowing
or preemption. Revenue/cost inputs are conditional contractual bounds,
not realized income or accounting. No admission, transaction or quote.
"""
from collections import defaultdict, Counter
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import time,warnings
import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import coo_matrix
from .field_operations import ident, integer, boolean, dec
from .capacity_evidence import yes, _validated_inventory

_PROFILE_KEYS=('offer_class_id','exact_gpu_model','gpu_per_group','cpu_cores_per_group','host_ram_mib_per_group','gpu_memory_mib_per_device','incremental_electrical_w_upper_per_group','incremental_heat_w_upper_per_group')
# Deliberately only whole watt planning. Exact raw inputs are independently
# checked as well. No solver feasibility tolerance may authorize a plan.
def _ceil(v):return int(v.to_integral_value(rounding=ROUND_CEILING))
def _floor(v):return int(v.to_integral_value(rounding=ROUND_FLOOR))
def _money(v,k):
    n=dec(v,k)*100
    if n!=n.to_integral_value() or n>1000000000:raise ValueError(f'{k}: exact bounded minor-unit amount required')
    return int(n)
def _number(v,k,lim=1000000000):
    v=integer(v,k)
    if v>lim:raise ValueError(f'{k}: bounded integer required')
    return v
def _result(reason,**kw):
    return {'status':'not_available','reason':reason,'commercial_verified':False,'can_sell_or_reserve_automatically':False,**kw}

def prepare(c,hosts,devices,commitments,profiles,orders,options):
    if c['source_mode'] not in ('synthetic_fixture','field_reported'):raise ValueError('explicit source mode required')
    if c['currency'] not in ('CNY','EUR','USD') or c['accounting_basis'] not in ('tax_inclusive','tax_exclusive'):raise ValueError('one explicit currency and tax basis required')
    for k in ('meter_boundary_id','complete_order_cohort_evidence_id','independent_joint_profile_envelope_id','cost_allocation_boundary_id'):ident(c[k],k)
    yes(c,'full_order_cohort_verified','all_required_obligations_included_verified','no_existing_commitment_revenue_recounted_verified','exclusive_candidate_costs_certified_additive_verified','independent_shared_resource_joint_envelope_verified')
    now=integer(c['observed_at_s'],'observed_at_s');start=integer(c['window_start_s'],'window_start_s');end=integer(c['window_end_s'],'window_end_s')
    if not now<=start<end<=now+86400*31:raise ValueError('positive common window required')
    if not isinstance(profiles,list) or not 1<=len(profiles)<=32:raise ValueError('bounded profiles')
    if not isinstance(orders,list) or not 1<=len(orders)<=10000:raise ValueError('bounded complete order cohort')
    if not isinstance(options,list) or len(options)>20000:raise ValueError('bounded alternatives')
    pmap={};base_hosts=None
    for p in profiles:
        key=ident(p['profile_id'],'profile_id')
        if key in pmap:raise ValueError('duplicate profile')
        for k in ('profile_evidence_id','joint_execution_evidence_id','acceptance_definition_evidence_id','work_unit','quality_contract_id','deadline_evidence_id'):ident(p[k],k)
        if integer(p['window_start_s'],'profile window start')!=start or integer(p['window_end_s'],'profile window end')!=end:raise ValueError('profile window mismatch')
        if p['source_mode']!=c['source_mode'] or p['asset_config_id']!=c['asset_config_id'] or p['inventory_id']!=c['inventory_id'] or p['capacity_reservation_epoch_id']!=c['capacity_reservation_epoch_id']:raise ValueError('profile envelope mismatch')
        # Expired/unverified profile is excluded from all alternatives, not silently trusted.
        cert=integer(p['certified_at_s'],'profile issued');valid=integer(p['valid_through_s'],'profile validity')
        q=dec(p['accepted_work_lower_per_group'],'accepted_work_lower_per_group')
        if q<=0:raise ValueError('positive accepted work lower bound required')
        flags=all(boolean(p[k],k) for k in ('independent_quality_and_latency_profile_verified','same_hardware_workload_and_window_verified','joint_execution_upper_bounds_verified','accepted_work_lower_and_sla_verified'))
        cc={**c,**{k:p[k] for k in _PROFILE_KEYS}}
        h,d,_=_validated_inventory(cc,hosts,devices,commitments)
        if base_hosts is None:base_hosts=h
        power=dec(p['incremental_electrical_w_upper_per_group'],'power upper');heat=dec(p['incremental_heat_w_upper_per_group'],'heat upper')
        cpu=_number(p['cpu_cores_per_group'],'CPU upper');ram=_number(p['host_ram_mib_per_group'],'RAM upper')
        if max(_ceil(power),_ceil(heat))>1000000000:raise ValueError('unsupported group power magnitude')
        pmap[key]={'raw':p,'dmap':d,'eligible':flags and cert<=now and valid>=end,'work':q,'power':power,'heat':heat,'cpu':cpu,'ram':ram}
    # All order alternatives compete over a single cohort, not duplicate sales.
    omap={}
    for o in orders:
        key=ident(o['order_id'],'order_id')
        if key in omap:raise ValueError('duplicate order ID')
        for k in ('source_contract_id','revenue_evidence_id','work_unit','quality_contract_id','offer_class_id','cohort_order_lineage_id'):ident(o[k],k)
        if o['source_mode']!=c['source_mode'] or o['currency']!=c['currency'] or o['accounting_basis']!=c['accounting_basis']:raise ValueError('order financial/source mismatch')
        if integer(o['window_start_s'],'order start')!=start or integer(o['window_end_s'],'order end')!=end:raise ValueError('order must use same complete window')
        yes(o,'distinct_customer_order_verified','fixed_real_contract_terms_verified','conditional_revenue_lower_verified','no_duplicate_protected_or_already_paid_work_verified')
        w=dec(o['required_accepted_work'],'required accepted work')
        if w<=0:raise ValueError('positive required accepted work')
        omap[key]={'raw':o,'required':boolean(o['required_obligation'],'required_obligation'),'work':w,'revenue':_money(o['conditional_revenue_lower'],'conditional_revenue_lower')}
    if len({v['raw']['cohort_order_lineage_id'] for v in omap.values()})!=len(omap):raise ValueError('duplicate customer order lineage')
    # Equal upper-bound obligations may use several valid alternative device
    # sets; exact physical IDs and one-per-order are constraints of the MILP.
    opts=[];reasons=[];seen=set()
    for x in options:
        key=ident(x['option_id'],'option_id')
        if key in seen:raise ValueError('duplicate option')
        seen.add(key)
        oid=ident(x['order_id'],'order_id');pid=ident(x['profile_id'],'profile_id')
        if oid not in omap or pid not in pmap:raise ValueError('unknown order or profile')
        o=omap[oid];p=pmap[pid];r=p['raw']
        if x['source_mode']!=c['source_mode'] or x['currency']!=c['currency'] or x['accounting_basis']!=c['accounting_basis'] or x['capacity_reservation_epoch_id']!=c['capacity_reservation_epoch_id']:raise ValueError('alternative envelope mismatch')
        for k in ('cost_evidence_id','placement_evidence_id'):ident(x[k],k)
        if any(o['raw'][k]!=r[k] for k in ('offer_class_id','work_unit','quality_contract_id')):raise ValueError('profile does not match order class, unit and quality')
        ids=x['physical_gpu_ids']
        if not isinstance(ids,list) or len(ids)!=integer(r['gpu_per_group'],'gpu count',1) or len(set(ids))!=len(ids):raise ValueError('explicit unique whole-device group required')
        if any(k not in p['dmap'] for k in ids):raise ValueError('unknown physical GPU')
        hosts_set={p['dmap'][k]['host'] for k in ids};domain_set={p['dmap'][k]['domain'] for k in ids}
        if len(hosts_set)!=1 or len(domain_set)!=1:raise ValueError('group must be same host and verified domain')
        host=next(iter(hosts_set))
        if x['host_id']!=host:raise ValueError('alternative host mismatch')
        cost=sum(_money(x[k],k) for k in ('electricity_bill_increment_upper','network_license_variable_cost_upper','other_execution_variable_cost_upper','customer_penalty_and_credit_upper'))
        valid=all(boolean(x[k],k) for k in ('complete_incremental_cost_upper_verified','placement_profile_and_deadline_verified','no_unaccounted_shared_cost_or_penalty_verified'))
        if not p['eligible'] or not valid or any(p['dmap'][k]['reason'] for k in ids) or p['work']<o['work']:
            reasons.append({'option_id':key,'reason':'unverified/expired profile or option, blocked device, or insufficient work bound'})
            continue
        opts.append({'id':key,'oid':oid,'pid':pid,'host':host,'ids':tuple(ids),'cpu':p['cpu'],'ram':p['ram'],'power':p['power'],'heat':p['heat'],'wp':_ceil(p['power']),'wh':_ceil(p['heat']),'revenue':o['revenue'],'cost':cost,'net':o['revenue']-cost})
    if sum(abs(o['net']) for o in opts)>2**40:raise ValueError('objective range too large')
    host_envelopes={hid:{'cpu':_number(v['cpu'],'hostCPU'),'ram':_number(v['ram'],'hostRAM'),'power':v['electrical'],'heat':v['heat'],'wp':_floor(v['electrical']),'wh':_floor(v['heat'])} for hid,v in base_hosts.items()}
    site={'power':dec(c['site_exclusive_increment_electrical_w_lower'],'site power lower'),'heat':dec(c['site_exclusive_increment_heat_w_lower'],'site heat lower')}
    site.update(wp=_floor(site['power']),wh=_floor(site['heat']))
    for v in [*host_envelopes.values(),site]:
        if max(v['wp'],v['wh'])>2**40:raise ValueError('power magnitude too large')
    return opts,omap,host_envelopes,site,reasons

def _validate(selected,orders,hosts,site,mandatory=True):
    ids=set();used=Counter();occ=defaultdict(Counter)
    if len({s['id'] for s in selected})!=len(selected):return False
    for s in selected:
        if ids.intersection(s['ids']):return False
        ids.update(s['ids']);used[s['oid']]+=1
        if used[s['oid']]>1:return False
        h=occ[s['host']]
        for k in ('cpu','ram','power','heat','wp','wh'):h[k]+=s[k]
    if mandatory and any(v['required'] and used[k]!=1 for k,v in orders.items()):return False
    if any(v[k]>hosts[hid][k] for hid,v in occ.items() for k in ('cpu','ram','power','heat','wp','wh')):return False
    if any(sum(v[k] for v in occ.values())>site[k] for k in ('power','heat','wp','wh')):return False
    return True

def _solve_monolithic(opts,orders,hosts,site,secondary=True,time_limit=15.,onepass=False,thread_limit=None):
    # Sparse resource rows: per device, order, host CPU/RAM/W/heat,
    # and shared site power/heat. Integer scales are exact in float64 within
    # bounded range; solution revalidated from original Decimal envelopes.
    if not opts:
        return ([],0) if _validate([],orders,hosts,site) else (None,2)
    N=len(opts);low=[];high=[];ii=[];jj=[];vv=[];groups=defaultdict(list)
    for i,x in enumerate(opts):
        for d in x['ids']:groups[('device',d)].append((i,1))
        groups[('order',x['oid'])].append((i,1))
        for k in ('cpu','ram','wp','wh'):groups[('host',x['host'],k)].append((i,x[k]))
        for k in ('wp','wh'):groups[('site',k)].append((i,x[k]))
    def add(entries,l,u):
        idx=len(low)
        low.append(l);high.append(u)
        for i,v in entries:
            if v:ii.append(idx);jj.append(i);vv.append(v)
    for o,v in orders.items():
        add(groups.get(('order',o),[]),int(v['required']),1)
    for key,entries in groups.items():
        if key[0]=='order':continue
        ub=1 if key[0]=='device' else hosts[key[1]][key[2]] if key[0]=='host' else site[key[1]]
        add(entries,0,ub)
    obj=np.array([-x['net'] for x in opts],dtype=np.float64)
    t0=time.monotonic()
    def solve(obj):
        A=coo_matrix((np.array(vv,dtype=np.float64),(ii,jj)),shape=(len(low),N)).tocsc()
        options={'time_limit':max(.05,time_limit-(time.monotonic()-t0)),'mip_rel_gap':0.}
        if thread_limit is not None:options['threads']=int(thread_limit)
        with warnings.catch_warnings():
            if thread_limit is not None:warnings.filterwarnings('ignore',message='Unrecognized options detected.*threads.*')
            return milp(obj,integrality=np.ones(N),bounds=Bounds(np.zeros(N),np.ones(N)),constraints=LinearConstraint(A,np.array(low,dtype=float),np.array(high,dtype=float)),options=options)
    def unpack(r):
        if not r.success or r.status!=0 or r.x is None:return None
        bits=np.rint(r.x)
        if np.max(abs(r.x-bits))>1e-7:return None
        selected=[x for b,x in zip(bits,opts) if b==1]
        return selected if _validate(selected,orders,hosts,site) else None
    # Safe integer lexicographic scalar: one cent dominates the entire
    # possible rounded-watt objective. Keep the sum of absolute coefficients
    # below 2**40 (exact float64 integer), otherwise use two-pass optimization.
    if secondary and onepass:
        per_order_max=defaultdict(int)
        for x in opts:per_order_max[x['oid']]=max(per_order_max[x['oid']],x['wp'])
        bound=min(site['wp'],sum(per_order_max.values()))
        M=bound+1
        coeff=[-x['net']*M+x['wp'] for x in opts]
        if sum(abs(v) for v in coeff)<=2**40:
            result=solve(np.asarray(coeff,dtype=np.float64))
            sel=unpack(result)
            if sel is None:return None,int(result.status)
            # Objective from selected integer bits is checked in minor units.
            exact=-sum(x['net'] for x in sel)*M+sum(x['wp'] for x in sel)
            # Integer objectives: solver's floating report can differ by
            # a few ulps for large coefficients. Both reported primal and
            # dual must agree within <1/4 of an integer objective unit.
            # This never relaxes physical Decimal feasibility.
            if not all(np.isfinite(v) and abs(float(v)-exact)<.25 for v in (result.fun,result.mip_dual_bound)):return None,4
            return sel,0
    r=solve(obj);sel=unpack(r)
    if sel is None:return None,int(r.status)
    if secondary:
        net=sum(x['net'] for x in sel)
        if time.monotonic()-t0>=time_limit:return None,1
        add([(i,x['net']) for i,x in enumerate(opts)],net,net)
        r2=solve(np.array([x['wp'] for x in opts],dtype=float));s2=unpack(r2)
        if s2 is None or sum(x['net'] for x in s2)!=net:return None,int(r2.status)
        sel=s2
    return sel,0

def _components(opts):
    """Connected candidate components by order and physical host.
    Physical device conflicts are contained in the host; independent host
    CPU/RAM/electric/thermal budgets are not shared across components.
    """
    parent={}
    def root(k):
        parent.setdefault(k,k)
        while parent[k]!=k:
            parent[k]=parent[parent[k]];k=parent[k]
        return k
    for x in opts:
        a=root(('host',x['host']));b=root(('order',x['oid']))
        if a!=b:parent[b]=a
    groups=defaultdict(list)
    for x in opts:groups[root(('host',x['host']))].append(x)
    return list(groups.values())

def _prune_identical_device_sets(opts):
    # Same customer order and exact physical IDs are interchangeable with
    # respect to exclusivity. Only resource/quality-qualified candidates
    # reach here, so dominance is valid across alternatives.
    groups=defaultdict(list)
    for x in opts:groups[x['oid'],tuple(sorted(x['ids']))].append(x)
    out=[]
    dims=('cpu','ram','power','heat','wp','wh')
    for gg in groups.values():
        for i,x in enumerate(gg):
            dominated=False
            for j,y in enumerate(gg):
                if i==j:continue
                if y['net']>=x['net'] and all(y[k]<=x[k] for k in dims):
                    strict=y['net']>x['net'] or any(y[k]<x[k] for k in dims)
                    if strict or y['id']<x['id']:
                        dominated=True;break
            if not dominated:out.append(x)
    return out

def _strategy(opts,hosts,site):
    # Development E165: many tiny components slow down a single presolved
    # MILP. E171: large independent zones benefit. Fixed structural switch,
    # never use historical cost, desired answer or unverified future data.
    if len(opts)<1000:return 'monolithic_lex'
    if any(sum(h[k] for h in hosts.values())>site[k] for k in ('power','heat','wp','wh')):return 'monolithic_lex'
    c=_components(opts);n=max((len(g) for g in c),default=0)
    return 'component_decomposition' if len(c)>=2 and n>=128 and n<=.65*len(opts) else 'monolithic_lex'

def _solve(opts,orders,hosts,site,secondary=True,time_limit=15.,method='adaptive'):
    if method=='two_stage':return _solve_monolithic(opts,orders,hosts,site,secondary,time_limit)
    if method=='onepass':return _solve_monolithic(opts,orders,hosts,site,secondary,time_limit,True)
    if method=='adaptive':
        # Exact components only on structurally independent larger pools.
        t0=time.monotonic();q=_prune_identical_device_sets(opts)
        if _strategy(q,hosts,site)=='component_decomposition':
            return _solve(q,orders,hosts,site,secondary,max(.05,time_limit-(time.monotonic()-t0)),method='decomposed')
        chosen,status=_solve_monolithic(q,orders,hosts,site,secondary,time_limit,True)
        remaining=time_limit-(time.monotonic()-t0)
        if chosen is None and status==4 and remaining>.05:
            chosen,status=_solve_monolithic(q,orders,hosts,site,secondary,remaining,False)
        return chosen,status
    if method!='decomposed':raise ValueError('unsupported explicit solver strategy')
    if not opts:return ([],0) if _validate([],orders,hosts,site) else (None,2)
    available_orders={x['oid'] for x in opts}
    if any(v['required'] and o not in available_orders for o,v in orders.items()):return None,2
    # Site caps must dominate the sum of exclusive host-level caps both on
    # the conservative grid and original Decimal inputs. Otherwise a shared
    # site resource couples all components; never decompose.
    if any(sum(h[k] for h in hosts.values())>site[k] for k in ('power','heat','wp','wh')):
        return _solve_monolithic(opts,orders,hosts,site,secondary,time_limit,True)
    opts2=_prune_identical_device_sets(opts)
    comps=_components(opts2)
    if len(comps)==1:return _solve_monolithic(opts2,orders,hosts,site,secondary,time_limit,True)
    t0=time.monotonic();chosen=[]
    for group in sorted(comps,key=lambda g:-len(g)):
        remaining=time_limit-(time.monotonic()-t0)
        if remaining<=0:return None,1
        oh={x['oid'] for x in group};hh={x['host'] for x in group}
        oo={k:orders[k] for k in oh};hm={k:hosts[k] for k in hh}
        sm={k:sum(h[k] for h in hm.values()) for k in ('power','heat','wp','wh')}
        selected,status=_solve_monolithic(group,oo,hm,sm,secondary,remaining,True)
        if selected is None:return None,status
        chosen.extend(selected)
    return (chosen,0) if _validate(chosen,orders,hosts,site) else (None,4)

def _greedy(base,opts,orders,hosts,site,key):
    s=list(base);ids=set();used=set();occ=defaultdict(Counter);site_used=Counter()
    dims=('cpu','ram','power','heat','wp','wh');joint=('power','heat','wp','wh')
    def reserve(x):
        ids.update(x['ids']);used.add(x['oid']);h=occ[x['host']]
        for k in dims:h[k]+=x[k]
        for k in joint:site_used[k]+=x[k]
    for x in base:reserve(x)
    for x in sorted((x for x in opts if not orders[x['oid']]['required'] and x['net']>0),key=key):
        if x['oid'] in used or ids.intersection(x['ids']):continue
        h=occ[x['host']]
        if any(h[k]+x[k]>hosts[x['host']][k] for k in dims):continue
        if any(site_used[k]+x[k]>site[k] for k in joint):continue
        reserve(x);s.append(x)
    if not _validate(s,orders,hosts,site):raise RuntimeError('greedy independent resource validation failed')
    return s

def _summary(s,orders):
    classes={}
    for x in s:
        o=orders[x['oid']]['raw'];k=o['offer_class_id']
        slot=classes.setdefault(k,{'selected_orders':0,'work_by_quality_and_unit':{},'net_minor_units':0})
        slot['selected_orders']+=1;slot['net_minor_units']+=x['net']
        unit=o['work_unit']+' | '+o['quality_contract_id']
        slot['work_by_quality_and_unit'][unit]=slot['work_by_quality_and_unit'].get(unit,D(0))+orders[x['oid']]['work']
    return {'selected_option_ids':[x['id'] for x in s],'selected_order_count':len(s),'revenue_lower':D(sum(x['revenue'] for x in s))/100,'cost_upper':D(sum(x['cost'] for x in s))/100,'conditional_net_lower_not_realized':D(sum(x['net'] for x in s))/100,'reserved_electrical_w_upper':sum(x['power'] for x in s),'reserved_heat_w_upper':sum(x['heat'] for x in s),'used_physical_gpu_count':sum(len(x['ids']) for x in s),'classes':classes}

def evaluate(c,hosts,devices,commitments,profiles,orders,options):
    opts,omap,hm,site,excluded=prepare(c,hosts,devices,commitments,profiles,orders,options)
    selected,status=_solve(opts,omap,hm,site)
    if selected is None:return _result('optimal joint feasible candidate not established',solver_status=status,excluded_options=excluded)
    # Strong baselines: exact mandatory-only reservation, then optional greedy
    # by contribution or contribution / power. Both must use identical
    # eligible options and exact budget checker. No forced low-margin orders
    # except the same mandatory commitments.
    mandatory=[o for o in opts if omap[o['oid']]['required']]
    base,status0=_solve(mandatory,omap,hm,site)
    baselines={}
    if base is not None:
        for name,key in [('mandatory_then_value',lambda x:(-x['net'],x['wp'],x['id'])),('mandatory_then_value_per_watt',lambda x:(-x['net']/max(1,x['wp']),-x['net'],x['id']))]:
            s=_greedy(base,opts,omap,hm,site,key)
            baselines[name]=_summary(s,omap)
    chosen=_summary(selected,omap)
    # Independent arithmetic and common-cohort checks (minor units exact).
    if not _validate(selected,omap,hm,site) or any(v['conditional_net_lower_not_realized']>chosen['conditional_net_lower_not_realized'] for v in baselines.values()):
        return _result('independent exact comparison failed')
    diag={'default_strategy':_strategy(_prune_identical_device_sets(opts),hm,site),'eligible_options':len(opts),'non_dominated_exact_device_set_options':len(_prune_identical_device_sets(opts)),'independent_host_order_components':len(_components(_prune_identical_device_sets(opts)))}
    return {'solver_diagnostics':diag,'status':'conditional_multiclass_screen_only','source_mode':c['source_mode'],'snapshot_epoch':c['capacity_reservation_epoch_id'],'currency':c['currency'],'accounting_basis':c['accounting_basis'],'selected':chosen,'qualified_comparator_screens':baselines,'excluded_options':excluded,'unselected_order_count':len(omap)-len(selected),'commercial_verified':False,'can_sell_or_reserve_automatically':False,'scope':'Same fixed window, explicit independent order/quality/work and monetary bounds. Exact whole-W conservative grid plus Decimal validation; lexicographic objective uses bounded integer coefficients or two-stage fallback; large independent host/order components use a fixed structural switch only when site budgets are provably redundant; small or coupled pools remain monolithic. Optimal only over supplied alternatives. No accepted work measured, no revenue realized or certified, no quote, admission, price, reservation, market action or thermal/GPU commands.'}
