"""Read-only discrete inference capacity planning from owner-supplied,
independently reviewed per-node profiles. One service class per active node.
Exact on a conservative rounded grid; no cross-class output-unit aggregation,
no power-release credit from unmeasured changes, no runtime admission.
"""
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from math import isfinite
from dataclasses import dataclass

def d(x):
    if isinstance(x,bool):raise ValueError('boolean is not numeric')
    v=Decimal(str(x))
    if not v.is_finite() or v<0:raise ValueError('nonnegative finite bound required')
    return v

def flo(x,scale):return int((d(x)*scale).to_integral_value(rounding=ROUND_FLOOR))
def cei(x,scale):return int((d(x)*scale).to_integral_value(rounding=ROUND_CEILING))

@dataclass(frozen=True)
class Profile:
    service_class:str
    profile_id:str
    hardware_id:str
    work_unit:str
    capacity_lower_per_s:float
    component_or_facility_w_upper:float
    evidence_id:str
    latency_quality_gate:bool
    power_scope:str='component_measured'

def solve(profiles,demands,*,nodes,idle_w,limit_w,hardware_id,power_scope,capacity_scale=1000,max_states=50000):
    if type(nodes) is not int or not 1<=nodes<=128:raise ValueError('bounded positive integer node count required')
    if type(capacity_scale) is not int or capacity_scale<1 or type(max_states) is not int or max_states<1:raise ValueError('invalid numerical grid')
    if power_scope not in ('component_measured','whole_facility_increment_certified'):raise ValueError('explicit power scope required')
    idle=cei(idle_w,1);limit=flo(limit_w,1)
    if not isinstance(hardware_id,str) or not hardware_id:raise ValueError('hardware identity required')
    target={}
    units={}
    for name,val in demands.items():
        if not isinstance(name,str) or not name or not isinstance(val,dict):raise ValueError('each class requires separately typed demand')
        units[name]=val['work_unit'];target[name]=cei(val['required_per_s'],capacity_scale)
        if not isinstance(units[name],str) or not units[name] or target[name]<=0:raise ValueError('positive demand with unit required')
    if not target:raise ValueError('nonempty demand')
    seen=set();opts={k:[] for k in target}
    for p in profiles:
        if p.profile_id in seen or not isinstance(p.profile_id,str) or not p.profile_id:raise ValueError('duplicate or empty profile ID')
        seen.add(p.profile_id)
        if p.service_class not in target or p.hardware_id!=hardware_id or p.work_unit!=units[p.service_class] or p.power_scope!=power_scope:raise ValueError('class/unit/hardware/power scope mismatch')
        if type(p.latency_quality_gate) is not bool or not p.evidence_id:raise ValueError('explicit quality gate and evidence required')
        w=cei(p.component_or_facility_w_upper,1)
        if w<idle:raise ValueError('profile upper bound below installed idle budget; verify scope')
        q=flo(p.capacity_lower_per_s,capacity_scale)
        if p.latency_quality_gate and q>0:opts[p.service_class].append((p,q,w-idle))
    base=nodes*idle
    if base>limit:return {'status':'not_proven','reason':'idle_budget_exceeds_limit','commercial_verified':False}
    # For each class and number of nodes, retain nondominated (covered capacity,
    # reserved increment, profile counts). Saturate capacity at exact demand.
    plans={}
    for cls in sorted(target):
        goal=target[cls];states={0:(0,())};plans[cls]={}
        if not opts[cls]:return {'status':'not_proven','reason':'no_qualified_profile','service_class':cls,'commercial_verified':False}
        for n in range(1,nodes+1):
            nxt={}
            for q,(cost,choices) in states.items():
                for p,cap,inc in opts[cls]:
                    v=min(goal,q+cap);w=cost+inc
                    if w+base>limit:continue
                    cand=(w,choices+(p.profile_id,))
                    if v not in nxt or cand<nxt[v]:nxt[v]=cand
            if len(nxt)>max_states:return {'status':'not_proven','reason':'state_search_budget','commercial_verified':False}
            # More capacity with no greater cost dominates.
            best=10**30;states={}
            for q,(w,choices) in sorted(nxt.items(),reverse=True):
                if w<best:states[q]=(w,choices);best=w
            if goal in states:plans[cls][n]=states[goal]
            if not states:break
        if not plans[cls]:return {'status':'not_proven','reason':'no_discrete_class_plan','service_class':cls,'commercial_verified':False}
    comb={0:(0,{})}
    for cls,clplans in plans.items():
        nxt={}
        for used,(w,alloc) in comb.items():
            for n,(cost,choices) in clplans.items():
                nn=used+n;ww=w+cost
                if nn>nodes or ww+base>limit:continue
                if nn not in nxt or ww<nxt[nn][0]:nxt[nn]=(ww,{**alloc,cls:choices})
        comb=nxt
        if not comb:return {'status':'not_proven','reason':'joint_node_power_budget','commercial_verified':False}
    used,(inc,alloc)=min(comb.items(),key=lambda z:(z[1][0],z[0]))
    lookup={p.profile_id:p for p in profiles}
    out={}
    for cls,ids in alloc.items():
        counts={i:ids.count(i) for i in sorted(set(ids))}
        out[cls]={'node_count':len(ids),'profile_counts':counts,'work_unit':units[cls],'required_per_s':str(Decimal(target[cls])/capacity_scale),'reserved_capacity_lower_per_s':str(sum(Decimal(flo(lookup[i].capacity_lower_per_s,capacity_scale))/capacity_scale for i in ids)),'evidence_ids':sorted(set(lookup[i].evidence_id for i in ids))}
    return {'status':'discrete_plan_found','power_scope':power_scope,'installed_nodes':nodes,'active_nodes':used,'idle_nodes':nodes-used,'reserved_upper_w':base+inc,'limit_w':limit,'classes':out,'commercial_verified':False,'scope':'single service class per node, independent profile lower/upper certificates and conservative rounding; no production action or physical safety certification'}
