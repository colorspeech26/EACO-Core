"""Private reference-planning revenue dimension and accounting scope review.

Exact rational arithmetic, explicit display-rounding assumptions and linked
physical planning gate. Not a real invoice, market price, IRR or audit opinion.
"""
from fractions import Fraction as F
from .investment_plan import review as review_investment
SCHEMA="eaco-planning-economics-v1"
LIMIT=10**18

def exact_keys(obj,keys,name):
    if not isinstance(obj,dict) or set(obj)!=set(keys.split()):
        raise ValueError(f"{name}: invalid fields")
def integer(x,name,lo=0,hi=LIMIT):
    if type(x) is not int or not lo<=x<=hi:
        raise ValueError(f"{name}: bounded integer required")
    return x
def word(x,name):
    if not isinstance(x,str) or not x.strip() or len(x)>200:
        raise ValueError(f"{name}: bounded nonempty string required")
    return x
def frac(x):
    return {"numerator":x.numerator,"denominator":x.denominator}
def half_up(x,quantum):
    z=x/quantum+F(1,2)
    return z.numerator//z.denominator*quantum
def display_range(x,step,ceiling=None):
    """Unclipped lower-inclusive upper-exclusive nonnegative half-up range.

    At 100% the utilization domain has an included endpoint; handle separately
    when checking intersection. No claim that a particular source uses this rule.
    """
    half=F(step,2)
    return max(F(0),F(x)-half), F(x)+half if ceiling is None else min(F(ceiling),F(x)+half)
def matches(rate,basis,months,util_bp,util_step,reported,amount_step):
    base=F(rate)*basis*months
    nominal=base*util_bp/10000
    ul,uh=display_range(util_bp,util_step,10000)
    if base==0:
        ok=reported==0
        implied=None
    else:
        rl,rh=display_range(reported,amount_step)
        al,ah=base*ul/10000,base*uh/10000
        # Both intervals upper-exclusive, except utilization capped at 100%.
        ok=max(rl,al)<min(rh,ah) or (ah==base and F(util_bp)+F(util_step,2)>10000 and rl<=base<rh and ul<=10000)
        implied=frac(F(reported)*10000/base)
    return {"nominal_revenue_minor":frac(nominal),
            "nominal_rounded_revenue_minor":half_up(nominal,amount_step),
            "reported_minus_nominal_rounded_minor":reported-half_up(nominal,amount_step),
            "rounding_compatible":ok,"implied_utilization_bp":implied}
def review(request):
    exact_keys(request,"schema source_mode case_id capacity tariff periods tables electricity component investment_plan","request")
    if request["schema"]!=SCHEMA or request["source_mode"] not in ("planning_reference","synthetic_fixture"):
        raise ValueError("private non-field planning reference only")
    case=word(request["case_id"],"case_id")
    cap=request["capacity"]
    exact_keys(cap,"rack_count planned_it_w source_id","capacity")
    rack=integer(cap["rack_count"],"rack_count",1,1_000_000)
    power=integer(cap["planned_it_w"],"planned_it_w",1,10**12)
    word(cap["source_id"],"capacity source")
    tariff=request["tariff"]
    exact_keys(tariff,"declared_unit rate_minor_per_unit_month currency tax_basis source_id","tariff")
    unit=tariff["declared_unit"]
    if unit not in ("rack_month","kw_month"):raise ValueError("explicit rack-month or kW-month unit")
    rate=integer(tariff["rate_minor_per_unit_month"],"rate",1,10**12)
    if tariff["currency"]!="CNY" or tariff["tax_basis"] not in ("tax_excluded","tax_included","unknown"):
        raise ValueError("this planning input supports CNY minor units and explicit tax basis")
    word(tariff["source_id"],"tariff source")
    elec=request["electricity"]
    exact_keys(elec,"payer cost_scope source_id","electricity")
    payer=elec["payer"]
    if payer not in ("unknown","operator","tenant_direct","pass_through_mixed"):
        raise ValueError("explicit electricity payer")
    if elec["cost_scope"]!="same_planning_entity":raise ValueError("same planning entity cost scope required")
    if elec["source_id"] is not None:word(elec["source_id"],"electricity responsibility source")
    if payer!="unknown" and elec["source_id"] is None:raise ValueError("payer claim needs documented planning source")
    periods=request["periods"]
    if not isinstance(periods,list) or not 1<=len(periods)<=80:raise ValueError("bounded annual period list")
    seen=set(); annual={}; rows=[]; contradictions=[]; unverified=[]
    for p in periods:
        exact_keys(p,"period_id stage months utilization_bp utilization_step_bp utilization_kind reported_revenue_minor amount_step_minor reported_power_cost_minor forecast_energy_kwh forecast_energy_price_minor_per_kwh source_id","period")
        pid=integer(p["period_id"],"period",1,1000)
        if pid in seen:raise ValueError("duplicate period")
        seen.add(pid); source=word(p["source_id"],"period source")
        months=integer(p["months"],"months",1,12)
        u=integer(p["utilization_bp"],"utilization_bp",0,10000)
        step=integer(p["utilization_step_bp"],"utilization_step_bp",1,10000)
        if u%step:raise ValueError("utilization display precision mismatch")
        if p["stage"] not in ("construction","operation"):raise ValueError("explicit stage required")
        util=p["utilization_kind"]
        if util not in ("rack_occupancy","contracted_kw_share","operating_power_load","displayed_load_rate_unspecified"):
            raise ValueError("invalid utilization kind")
        reported=integer(p["reported_revenue_minor"],"reported revenue")
        quantum=integer(p["amount_step_minor"],"amount step",1,10**9)
        if reported%quantum:raise ValueError("reported amount display precision mismatch")
        annual[pid]=(reported,quantum,p["stage"])
        # Both dimensions evaluated only as conditional diagnostics. A matching
        # alternative does not establish a corrected contract or actual price.
        candidates={"rack_month":matches(rate,F(rack),months,u,step,reported,quantum),
                    "kw_month":matches(rate,F(power,1000),months,u,step,reported,quantum)}
        declared=candidates[unit]
        if not declared["rounding_compatible"]:
            contradictions.append({"period_id":pid,"reason":"reported_revenue_incompatible_with_declared_rate_dimension_even_under_display_rounding"})
        dimension_matches_util=(unit=="rack_month" and util=="rack_occupancy") or (unit=="kw_month" and util=="contracted_kw_share")
        if not dimension_matches_util:
            unverified.append({"period_id":pid,"reason":"utilization_kind_not_contractual_basis"})
        if p["stage"]=="construction" and reported:
            unverified.append({"period_id":pid,"reason":"revenue_during_construction_needs_partial_delivery_evidence"})
        cost=p["reported_power_cost_minor"]
        if cost is not None:integer(cost,"reported power cost")
        energy=p["forecast_energy_kwh"]; price=p["forecast_energy_price_minor_per_kwh"]
        if energy is not None:integer(energy,"forecast_energy_kwh")
        if price is not None:integer(price,"forecast energy price")
        if (energy is None)!=(price is None):raise ValueError("energy quantity and price must be supplied together or both unknown")
        conditional_energy_cost=None
        if energy is not None:conditional_energy_cost=energy*price
        power_cost_status="unresolved_payer_or_energy_cost"
        if payer=="operator":
            if conditional_energy_cost is not None and cost is not None:
                # Modelled energy cost only; demand and fixed grid components
                # are not inferred. A total power cost below this energy floor
                # is incompatible if margin exceeds rounding resolution.
                if cost+F(quantum,2)<=conditional_energy_cost and conditional_energy_cost>0:
                    power_cost_status="reported_power_cost_below_modelled_energy_floor"
                    contradictions.append({"period_id":pid,"reason":power_cost_status})
                else:power_cost_status="not_below_conditional_energy_floor"
            else:unverified.append({"period_id":pid,"reason":"operator_power_cost_inputs_incomplete"})
        elif payer=="tenant_direct":
            power_cost_status="tenant_direct_claim_needs_contract_and_scope"
            unverified.append({"period_id":pid,"reason":power_cost_status})
        else:unverified.append({"period_id":pid,"reason":power_cost_status})
        rows.append({"period_id":pid,"source_id":source,"stage":p["stage"],"utilization_kind":util,
          "reported_revenue_minor":reported,"reported_power_cost_minor":cost,"declared_rate_unit":unit,
          "declared_rate_matches_reported":declared["rounding_compatible"],"utilization_kind_matches_declared_unit":dimension_matches_util,
          "conditional_dimension_diagnostics":candidates,"power_cost_status":power_cost_status,
          "conditional_modelled_energy_cost_minor":conditional_energy_cost})
    tables=request["tables"]
    if not isinstance(tables,list) or not 1<=len(tables)<=10:raise ValueError("bounded summary tables")
    result_tables=[]; table_ids=set()
    for t in tables:
        exact_keys(t,"table_id source_id period_amounts displayed_total_minor total_step_minor","table")
        tid=word(t["table_id"],"table_id");word(t["source_id"],"table source")
        if tid in table_ids:raise ValueError("duplicate table")
        table_ids.add(tid)
        amounts=t["period_amounts"]
        if not isinstance(amounts,list) or not amounts:raise ValueError("period table rows required")
        ids=set(); total=0; row_step_sum=0
        for line in amounts:
            exact_keys(line,"period_id amount_minor amount_step_minor","table row")
            pid=integer(line["period_id"],"table period")
            if pid in ids or pid not in annual:raise ValueError("duplicate/unknown table period")
            ids.add(pid)
            x=integer(line["amount_minor"],"table row amount");q=integer(line["amount_step_minor"],"table row quantum",1,10**9)
            if x%q:raise ValueError("table row display mismatch")
            total+=x;row_step_sum+=q
            reference,aq,_=annual[pid]
            # Require overlapping rounding domains, not silently equate values.
            if abs(x-reference)>=F(q+aq,2) and x!=reference:
                contradictions.append({"table_id":tid,"period_id":pid,"reason":"table_row_incompatible_with_period_revenue"})
        declared_total=integer(t["displayed_total_minor"],"table total");tq=integer(t["total_step_minor"],"table total step",1,10**9)
        if declared_total%tq:raise ValueError("table total display mismatch")
        delta=total-declared_total
        rounded_possible=abs(delta)<F(row_step_sum+tq,2)
        if not rounded_possible:contradictions.append({"table_id":tid,"reason":"displayed_total_incompatible_with_its_own_rows"})
        omitted=[pid for pid in annual if pid not in ids]
        if omitted:unverified.append({"table_id":tid,"reason":"table_not_full_period_scope","periods":sorted(omitted)})
        construction_total=sum(annual[p][0] for p in ids if annual[p][2]=="construction")
        result_tables.append({"table_id":tid,"source_id":t["source_id"],"row_sum_minor":total,
            "displayed_total_minor":declared_total,"row_sum_minus_total_minor":delta,
            "compatible_under_rounding":rounded_possible,"missing_periods":sorted(omitted),
            "difference_equals_construction_period_revenue":delta!=0 and delta==construction_total})
    # Explicit bridge from the AI planning subset, never conflate with total.
    investment=request["investment_plan"]
    bridge=request["component"]
    exact_keys(bridge,"component_id other_racks other_it_w source_id","component")
    word(bridge["source_id"],"component bridge source")
    if not isinstance(investment,dict) or investment.get("case_id")!=bridge["component_id"] or investment.get("source_mode")!=request["source_mode"]:
        raise ValueError("investment component case/mode mismatch")
    iv=review_investment(investment)
    if iv["max_racks"]+integer(bridge["other_racks"],"other_racks",0,1_000_000)!=rack or iv["site_it_limit_w"]+integer(bridge["other_it_w"],"other_it_w",0,10**12)!=power:
        contradictions.append({"reason":"ai_component_and_other_scope_do_not_reconcile_to_total_capacity"})
    if iv["status"]=="ruled_out_under_declared_assumptions":
        contradictions.append({"reason":"linked_investment_reference_plan_ruled_out"})
    unverified.extend([{"reason":"planned_capacity_not_actual_contracted_capacity"},
      {"reason":"actual_contract_price_and_cost_responsibility_not_verified"},
      {"reason":"no_actual_customer_delivery_and_revenue_or_cost_verified"}])
    return {"schema":SCHEMA,"case_id":case,"source_mode":request["source_mode"],"currency":"CNY","tax_basis":tariff["tax_basis"],
        "declared_rate_unit":unit,"planning_total_racks":rack,"planning_total_it_w":power,
        "rounding_assumption":"nonnegative nearest-half-up display units; interval compatibility only, no determination of source formula",
        "period_diagnostics":rows,"table_checks":result_tables,"linked_investment":iv,
        "contradictions":contradictions,"unverified_gates":unverified,
        "status":"ruled_out_under_declared_assumptions" if contradictions else "conditional_planning_only",
        "commercial_verified":False,"field_verified":False,"actual_profit_verified":False,
        "irr_verified":False,"production_control_authorized":False,"procurement_authorized":False}
