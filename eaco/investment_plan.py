"""Private, read-only investment planning from explicit reference assumptions.

One joint minimum-rack MILP; one-hop dual-plane physical port necessary bound.
Not a capacity certificate, procurement approval, network design or commercial
claim. Field/signed actual business evidence uses the existing EACO workflow.
"""
from itertools import product
from math import prod, ceil, isfinite
import scipy
import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint

SCHEMA = "eaco-investment-reference-v1"
MAX_PATTERNS = 50_000

def _int(value, name, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{name}: integer in [{lo},{hi}] required")
    return value

def _str(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError(f"{name}: nonempty bounded identifier required")
    return value

def _keys(x, keys, label):
    if not isinstance(x,dict) or set(x)!=set(keys.split()):
        raise ValueError(f"{label}: invalid fields")

def _ceildiv(a,b):
    return (a+b-1)//b

def review(request):
    _keys(request,"schema source_mode case_id classes rack network site_it","request")
    if request["schema"]!=SCHEMA or request["source_mode"] not in ("planning_reference","synthetic_fixture"):
        raise ValueError("only explicit non-field planning reference or fixture supported")
    case_id=_str(request["case_id"],"case_id")
    cc=request["classes"]
    if not isinstance(cc,list) or not 1<=len(cc)<=8:
        raise ValueError("1–8 server classes required")
    classes=[]; seen=set()
    for c in cc:
        _keys(c,"class_id count accelerators_per_server reference_w height_u source_id","class")
        cid=_str(c["class_id"],"class_id")
        if cid in seen:raise ValueError("duplicate class_id")
        seen.add(cid)
        height=c["height_u"]
        if height is not None:_int(height,"height_u",1,100)
        classes.append((cid,_int(c["count"],"count",1,1_000_000),
            _int(c["accelerators_per_server"],"accelerators",1,1024),
            _int(c["reference_w"],"reference_w",1,1_000_000),height,
            _str(c["source_id"],"source_id")))
    rack=request["rack"]
    _keys(rack,"max_racks capacity_w reserve_w usable_u groups","rack")
    max_racks=_int(rack["max_racks"],"max_racks",1,1_000_000)
    capacity=_int(rack["capacity_w"],"capacity_w",1,1_000_000)
    reserve=_int(rack["reserve_w"],"reserve_w",0,capacity-1)
    effective=capacity-reserve
    u=rack["usable_u"]
    if u is not None:_int(u,"usable_u",1,100)
    use_height=u is not None and all(c[4] is not None for c in classes)
    if (u is not None or any(c[4] is not None for c in classes)) and not use_height:
        raise ValueError("height fields must be complete or all absent")
    gg=rack["groups"]
    if not isinstance(gg,list) or not gg or any(not isinstance(g,list) or not g or any(not isinstance(i,str) for i in g) for g in gg):
        raise ValueError("disjoint nonempty allowed co-location groups required")
    ids=[i for g in gg for i in g]
    if len(ids)!=len(set(ids)) or set(ids)!=seen:
        raise ValueError("groups must partition all class IDs exactly")
    network=request["network"]
    _keys(network,"topology planes leaf_count_per_plane leaf_ports_per_switch reserved_uplink_ports links_per_rack_per_plane","network")
    if network["topology"]!="distinct_tor_leaf_spine":
        raise ValueError("only explicit separate ToR–Leaf–Spine topology; other topology unassessed")
    planes=_int(network["planes"],"planes",2,4)
    leaves=network["leaf_count_per_plane"]
    if not isinstance(leaves,list) or len(leaves)!=planes:
        raise ValueError("exact independent leaf counts for each plane required")
    leaves=[_int(x,"leaf_count",1,1_000_000) for x in leaves]
    ports=_int(network["leaf_ports_per_switch"],"leaf_ports",2,4096)
    uplinks=_int(network["reserved_uplink_ports"],"reserved_uplink_ports",1,ports-1)
    links=_int(network["links_per_rack_per_plane"],"links_per_rack_per_plane",1,4096)
    downstream=ports-uplinks
    ncap=min(n*downstream//links for n in leaves)
    sit=request["site_it"]
    _keys(sit,"limit_w other_nonrack_budget_w","site_it")
    site_limit=_int(sit["limit_w"],"site_limit_w",1,10**12)
    other=sit["other_nonrack_budget_w"]
    if other is not None:_int(other,"other_nonrack_budget_w",0,10**12)
    count=[c[1] for c in classes]; watts=[c[3] for c in classes]
    base=sum(n*w for n,w in zip(count,watts))
    result={"schema":SCHEMA,"case_id":case_id,"source_mode":request["source_mode"],
      "reference_servers":sum(count),"reference_accelerators":sum(c[1]*c[2] for c in classes),
      "reference_server_power_w":base,"max_racks":max_racks,"rack_capacity_w":capacity,
      "uniform_rack_reserve_w":reserve,"effective_server_power_per_rack_w":effective,
      "height_constraint_enforced":use_height,"network_rack_necessary_upper":ncap,
      "site_it_limit_w":site_limit,"site_other_nonrack_budget_w":other,
      "commercial_verified":False,"field_verified":False,"production_control_authorized":False,
      "network_full_design_verified":False,"procurement_authorized":False,
      "scope":"Reference power and optional rack units; one-hop independent per-plane ports only; no thermal/peak/throughput/SLA/cost or field certification.",
      "input_source_ids":sorted({c[-1] for c in classes})}
    def ruled(reason):
        return {**result,"status":"ruled_out_under_declared_assumptions","reasons":[reason]}
    if any(w>effective for w in watts):
        return ruled("server_reference_power_exceeds_rack_budget")
    if use_height and any(c[4]>u for c in classes):
        return ruled("server_height_exceeds_rack_units")
    # Keep lower bounds separately; still solve the electrical minimum even if
    # declared port count is already impossible (decision-useful exact certificate).
    pat=[]; upper=0
    for g in gg:
        idx=[i for i,c in enumerate(classes) if c[0] in g]
        capacities=[min(count[i],effective//watts[i],u//classes[i][4] if use_height else count[i]) for i in idx]
        upper+=prod(c+1 for c in capacities)
        if upper>MAX_PATTERNS:
            return {**result,"status":"not_proven","reasons":["pattern_enumeration_budget"]}
        for q in product(*(range(v+1) for v in capacities)):
            if not any(q):continue
            if sum(n*watts[i] for i,n in zip(idx,q))>effective:continue
            if use_height and sum(n*classes[i][4] for i,n in zip(idx,q))>u:continue
            p=[0]*len(classes)
            for i,n in zip(idx,q):p[i]=n
            pat.append(tuple(p))
    if not pat:return ruled("no_admissible_rack_pattern")
    A=np.array(pat,dtype=np.int64).T
    r=milp(np.ones(len(pat)),integrality=np.ones(len(pat)),bounds=Bounds(0,np.inf),
        constraints=LinearConstraint(A,count,count),options={"time_limit":15.0,"mip_rel_gap":0.0})
    if not r.success or r.status!=0 or r.x is None:
        return {**result,"status":"not_proven","reasons":["minimum_rack_solver_not_certified"]}
    if not all(isfinite(float(x)) and abs(float(x)-round(float(x)))<1e-5 for x in r.x):
        return {**result,"status":"not_proven","reasons":["noninteger_solver_certificate"]}
    v=[round(float(x)) for x in r.x]
    n=sum(v)
    # exact Python integer certificate, avoid aggregate float/int64 overflow.
    if any(x<0 for x in v) or any(sum(x*p[i] for x,p in zip(v,pat))!=count[i] for i in range(len(count))):
        return {**result,"status":"not_proven","reasons":["count_conservation_failed"]}
    if not all(isinstance(z,(int,float,np.number)) and isfinite(float(z)) for z in (r.fun,r.mip_gap,r.mip_dual_bound)) or abs(r.fun-n)>1e-5 or abs(r.mip_gap)>1e-8 or abs(r.mip_dual_bound-n)>1e-5:
        return {**result,"status":"not_proven","reasons":["optimality_certificate_failed"]}
    patterns=[]
    for x,p in zip(v,pat):
        if not x:continue
        w=sum(a*b for a,b in zip(watts,p))
        hu=sum(q*c[4] for q,c in zip(p,classes)) if use_height else None
        if w>effective or (use_height and hu>u):raise RuntimeError("internal plan certificate invalid")
        patterns.append({"rack_count":x,"servers_per_rack":{c[0]:q for c,q in zip(classes,p) if q},
                         "reference_server_w_per_rack":w,"server_u_per_rack":hu})
    min_leaf=_ceildiv(n*links,downstream)
    budget=base+n*reserve
    rack_pass=n<=max_racks
    port_pass=n<=ncap
    reasons=[]
    if not rack_pass:reasons.append("minimum_racks_exceeds_declared_rack_count")
    if not port_pass:reasons.append("declared_per_plane_leaf_downlink_ports_insufficient")
    if budget>site_limit:reasons.append("servers_plus_declared_rack_reserve_exceed_site_it_limit")
    elif other is not None and budget+other>site_limit:reasons.append("including_other_nonrack_budget_exceeds_site_it_limit")
    unverified=[]
    if not use_height:unverified.append("rack_u_unverified")
    if other is None:unverified.append("other_nonrack_site_it_budget_unknown")
    unverified.extend(["full_network_design_and_sla_unverified","actual_peak_power_thermal_and_redundancy_unverified","customer_orders_and_costs_unverified"])
    result.update({"minimum_reference_racks":n,"rack_pattern_certificate":patterns,
       "solver":f"scipy {scipy.__version__} HiGHS","solver_mip_gap":float(r.mip_gap),"solver_dual_bound_racks":float(r.mip_dual_bound),
       "reference_rack_count_gate":rack_pass,"necessary_leaf_port_gate":port_pass,
       "minimum_leaf_switches_per_plane_necessary":min_leaf,
       "declared_leaf_switches_per_plane":leaves,
       "servers_and_reserved_active_rack_budget_w":budget,
       "remaining_after_servers_and_active_rack_reserve_w":site_limit-budget,
       "site_it_budget_gate":False if budget>site_limit else (None if other is None else budget+other<=site_limit),
       "reasons":reasons,"unverified_gates":unverified})
    result["status"]="ruled_out_under_declared_assumptions" if reasons else "conditional_reference_plan_only"
    return result
