"""Read-only generic billed-demand ratchet analysis.

A current billed-peak increment may persist beyond the current billing
month. For a common future raw peak and floor, B[t]=max(raw[t],floor[t],
a*max(previous m B)); delta[t] <= a*max(previous m delta).
A finite-horizon geometric cap is NOT a lifetime cost or guaranteed
savings. AEP Ohio public illustration is a narrow schedule component,
not a user's tariff or an actual bill; no tariff adoption/contract action.
"""
from fractions import Fraction as F
from decimal import Decimal as D
from math import ceil
from .field_operations import integer,ident,dec
from .capacity_evidence import yes

def ohio_new_load_public_floor_kw(contract_kw):
    """Public illustrative schedule DCT New Load after ramp; single
    unaffiliated new load only; excluded existing, ramp, stacked,
    multicontract, other riders, special cases. Contract kW integer."""
    k=integer(contract_kw,'single illustrative contract kW',25001)
    if k<=75000:return F(15000)+F(85,100)*(k-25000)
    return min(F(57500)+k-75000,F(85,100)*k)

def _q(v,k):return F(dec(v,k))
def _out(x):return str(x)
def exact_path(history,p,q,future,alpha,lookback):
    """Exact common-future scenario in unrounded demand quantity.
    p/q are alternative current raw measured peak values, not billed
    values; history must be actual billed demands in oldest-to-newest order.
    future list includes current period then subsequent (raw, floor).
    """
    if not 1<=lookback<=36 or len(history)!=lookback or not 1<=len(future)<=120 or not 0<=alpha<1:raise ValueError('unsupported explicit ratchet horizon')
    if min([p,q]+list(history))<0 or any(a<0 or b<0 for a,b in future):raise ValueError('negative quantity')
    if q<p:raise ValueError('candidate incremental scenario must be nonnegative')
    h0=list(history);h1=list(history);out=[]
    for t,(raw,floor) in enumerate(future):
        b0=max(p if t==0 else raw,floor,alpha*max(h0[-lookback:]))
        b1=max(q if t==0 else raw,floor,alpha*max(h1[-lookback:]))
        delta=b1-b0
        if delta<0:raise ValueError('nonmonotone recurrence')
        h0.append(b0);h1.append(b1)
        out.append((b0,b1,delta))
    return out

def future_upper(current_billed_inc,alpha,lookback,horizon):
    """Lipschitz upper bound for subsequent months under same common future,
    unrounded billed quantity, no other incremental peak changes. Exact
    maximum path influence propagates with longest allowed window jumps.
    """
    if not 1<=lookback<=36 or not 1<=horizon<=120 or current_billed_inc<0 or not 0<=alpha<1:raise ValueError('ratchet bound inputs')
    vals=[current_billed_inc]
    for i in range(1,horizon):vals.append(alpha*max(vals[max(0,i-lookback):i]))
    return vals

def review(c,history,future):
    if c['schema']!='eaco-demand-ratchet-review-v1' or c['source_mode'] not in ('synthetic_fixture','public_tariff_illustration','field_reported'):raise ValueError('explicit ratchet evidence scope')
    if c['billing_quantity_rule']!='unrounded_max_raw_floor_fraction_of_prior_billed':raise ValueError('unsupported billed-demand rule; fixed/rounded/ramp rules require dedicated review')
    for k in ('billing_account_id','meter_boundary_id','asset_config_id','contract_rule_evidence_id','previous_billed_demand_export_id','common_future_floor_and_raw_scenario_evidence_id','review_scope_evidence_id'):ident(c[k],k)
    yes(c,'bill_rule_and_prior_billed_not_raw_history_verified','same_future_raw_peak_and_floor_counterfactual_verified','no_candidate_changes_after_current_month_verified','future_rate_scope_explicit_verified')
    m=integer(c['lookback_months'],'lookback',1);alpha=_q(c['ratchet_fraction'],'ratchet fraction')
    if not 1<=m<=36 or alpha>=1:raise ValueError('unsupported ratchet coefficient/window')
    if not isinstance(history,list) or len(history)!=m or not isinstance(future,list) or not 1<=len(future)<=120:raise ValueError('complete explicit prior and future demand history')
    ids=set();h=[]
    for i,x in enumerate(history):
        k=ident(x['billing_statement_record_id'],'prior billed statement')
        if k in ids or x['relative_month']!=i-m or x['billing_account_id']!=c['billing_account_id']:raise ValueError('prior billed statement duplicate, scope or continuity')
        ids.add(k);yes(x,'prior_billed_demand_verified');h.append(_q(x['billed_demand_kw'],'previous billed demand'))
    scenario=[];rates=[];rate_mode=c['rate_mode']
    if rate_mode not in ('demand_units_only','verified_rate_upper_scenario'):raise ValueError('explicit rate mode')
    for i,x in enumerate(future):
        if x['relative_month']!=i or x['billing_account_id']!=c['billing_account_id']:raise ValueError('future period scope or continuity')
        yes(x,'common_floor_and_raw_peak_scenario_verified')
        scenario.append((_q(x['common_future_raw_peak_kw'],'raw peak'),_q(x['contract_floor_kw'],'contract floor')))
        if rate_mode=='verified_rate_upper_scenario':
            ident(x['rate_evidence_id'],'rate evidence');yes(x,'same_rate_upper_for_both_scenarios_verified');rates.append(_q(x['conditional_currency_per_kw_upper'],'rate upper'))
    p=_q(c['baseline_current_raw_peak_kw'],'current raw peak');q=_q(c['candidate_current_raw_peak_kw'],'candidate raw peak')
    if scenario[0][0]!=p:raise ValueError('current scenario row must match explicit baseline raw peak')
    path=exact_path(h,p,q,scenario,alpha,m);cap=future_upper(path[0][2],alpha,m,len(path))
    if any(v[2]>u for v,u in zip(path,cap)):raise AssertionError('ratchet bound')
    rows=[dict(relative_month=i,baseline_billed_kw=_out(b0),candidate_billed_kw=_out(b1),delta_billed_kw=_out(z),conditional_increment_bound_kw=_out(cap[i])) for i,(b0,b1,z) in enumerate(path)]
    out=dict(status='conditional_ratchet_scenario_only',source_mode=c['source_mode'],commercial_verified=False,can_trade_or_actuate=False,rows=rows,
             current_billed_increment_kw=_out(path[0][2]),scenario_total_increment_kw_months=_out(sum(v[2] for v in path)),conservative_horizon_increment_kw_months_upper=_out(sum(cap)),months=len(path),future_after_horizon_not_accounted=True,scope=__doc__)
    if rates:
        if c['currency'] not in ('CNY','EUR','USD'):raise ValueError('explicit rate currency')
        out['currency']=c['currency']
        out['conditional_horizon_cost_upper_minor']=sum(ceil(a*b*100) for a,b in zip(cap,rates))
        out['scenario_conditional_cost_upper_minor']=sum(ceil(a*v[2]*100) for a,v in zip(rates,path))
    return out

def tight_future_upper(history,current_baseline_billed_upper,current_billed_increment_upper,future_common_lower,alpha,lookback):
    """Floor-aware tight single-current-shock propagation for unrounded
    max-ratchet rule and common future raw/floor. Past billed history fixed.

    Decompose future billed demand into max(C[t], w[t]*B[0]), where C[t]
    is the common history/future raw/floor influence and w[t] is the maximum
    attenuation path from current billed demand. Set common future raw to
    independently verified lower bounds; use the current baseline billed
    upper B and current increment upper delta. Then
       delta[t] <= max(C_lower[t], w[t]*(B+delta))
                    - max(C_lower[t], w[t]*B).
    This is exact over independent rectangular choices for B, delta and
    common future lower bounds if their corner is feasible. Otherwise a
    conservative bound. Not a lifetime exposure estimate unless complete
    contract horizon covered; no later candidate load changes.
    """
    if not 1<=lookback<=36 or len(history)!=lookback or not 1<=len(future_common_lower)<=120 or not 0<=alpha<1:raise ValueError('unsupported explicit ratchet horizon')
    B=current_baseline_billed_upper;delta=current_billed_increment_upper
    if min([B,delta]+list(history)+list(future_common_lower))<0:raise ValueError('negative quantity')
    # Index zero is the already billed current period, with no common path
    # through B when computing the independent common-path lower envelope.
    coeff=tail_epigraph(history,B,future_common_lower,alpha,lookback)
    out=[max(F(0),w*delta-off) for w,off in coeff]
    simple=future_upper(delta,alpha,lookback,len(future_common_lower))
    if any(v<0 or v>u for v,u in zip(out,simple)):raise AssertionError('floor-aware ratchet upper exceeds Lipschitz envelope')
    return out

def tail_epigraph(history,current_baseline_billed_upper,future_common_lower,alpha,lookback):
    # Independent common-path lower envelope. For decision-dependent billed
    # increment delta, each future increment upper = max(0,w*delta-offset).
    # All coefficients are exact rational. Can add an auxiliary monthly
    # demand cost epigraph, but only with verified full horizon and tariff.
    B=current_baseline_billed_upper
    if not 1<=lookback<=36 or len(history)!=lookback or not 1<=len(future_common_lower)<=120 or not 0<=alpha<1 or min([B]+list(history)+list(future_common_lower))<0:raise ValueError('invalid tail epigraph scope')
    C=list(history)+[F(0)];weights=future_upper(F(1),alpha,lookback,len(future_common_lower))
    coeff=[(F(1),F(0))]
    for i in range(1,len(future_common_lower)):
        common=max(future_common_lower[i],alpha*max(C[-lookback:]))
        w=weights[i];coeff.append((w,max(F(0),common-w*B)));C.append(common)
    return coeff

def tail_review(c,history,future):
    """Forward conditional cost exposure of a current billed-demand
    increment. Costs only if complete contractual tail reviewed and all
    prospective fee rates explicitly upper-bounded. This adapter does
    not represent rounding of billed kW or other cross-period riders."""
    if c['schema']!='eaco-demand-ratchet-tail-v1' or c['source_mode'] not in ('synthetic_fixture','public_tariff_illustration','field_reported'):raise ValueError('explicit ratchet tail source')
    if c['billing_quantity_rule']!='unrounded_max_raw_floor_fraction_of_prior_billed':raise ValueError('unsupported tail rule')
    for k in ('billing_account_id','meter_boundary_id','asset_config_id','contract_rule_evidence_id','previous_billed_demand_export_id','common_future_lower_envelope_evidence_id','current_increment_bound_evidence_id','remaining_contract_horizon_evidence_id'):ident(c[k],k)
    yes(c,'bill_rule_and_prior_billed_not_raw_history_verified','same_future_raw_peak_lower_and_floor_verified','current_billed_baseline_and_increment_upper_verified','no_candidate_changes_after_current_month_verified')
    m=integer(c['lookback_months'],'lookback',1);alpha=_q(c['ratchet_fraction'],'ratchet fraction')
    B=_q(c['current_baseline_billed_demand_upper_kw'],'current billed baseline upper');delta=_q(c['current_billed_increment_upper_kw'],'current billed increment upper')
    if not 1<=m<=36 or alpha>=1 or not isinstance(history,list) or len(history)!=m or not isinstance(future,list) or not 1<=len(future)<=120:raise ValueError('complete explicit horizon required')
    h=[];ids=set()
    for i,x in enumerate(history):
        k=ident(x['billing_statement_record_id'],'history record ID')
        if k in ids or x['relative_month']!=i-m or x['billing_account_id']!=c['billing_account_id']:raise ValueError('prior billed statement scope/continuity')
        ids.add(k);yes(x,'prior_billed_demand_verified');h.append(_q(x['billed_demand_kw'],'history billed demand'))
    C=[];rates=[];rate_mode=c['rate_mode']
    if rate_mode not in ('demand_units_only','verified_rate_upper_scenario'):raise ValueError('explicit tail rate scope')
    for i,x in enumerate(future):
        if x['relative_month']!=i or x['billing_account_id']!=c['billing_account_id']:raise ValueError('future period scope/continuity')
        yes(x,'common_floor_and_raw_peak_lower_verified')
        C.append(max(_q(x['common_future_raw_peak_lower_kw'],'future raw lower'),_q(x['contract_floor_kw'],'floor')))
        if rate_mode=='verified_rate_upper_scenario':
            ident(x['rate_evidence_id'],'rate evidence');yes(x,'same_rate_upper_for_both_scenarios_verified');rates.append(_q(x['conditional_currency_per_kw_upper'],'future verified upper rate'))
    if B<max(C[0],alpha*max(h)):raise ValueError('current baseline billed upper contradicts verified common floor/history')
    v=tight_future_upper(h,B,delta,C,alpha,m);simple=future_upper(delta,alpha,m,len(v))
    complete=c['complete_remaining_contract_and_tail_liability_covered_verified'] is True
    coeff=tail_epigraph(h,B,C,alpha,m)
    out=dict(status='conditional_ratchet_tail_bound_only',source_mode=c['source_mode'],commercial_verified=False,can_trade_or_actuate=False,
        months=len(v),complete_remaining_contract_horizon_verified=complete,finite_horizon_increment_kw_months_upper=_out(sum(v)),unconditional_geometric_finite_horizon_kw_months_upper=_out(sum(simple)),
        rows=[dict(relative_month=i,floor_aware_conditional_kw_upper=_out(a),geometric_conditional_kw_upper=_out(b),epigraph_weight=_out(coeff[i][0]),epigraph_offset_kw=_out(coeff[i][1])) for i,(a,b) in enumerate(zip(v,simple))],
        tail_after_horizon_not_accounted=not complete,scope='Same current-period bounded billed demand shock, confirmed common future lower load/floor, and exact unrounded max-ratchet formula. No actual tariff bill, future demand guarantee or realized benefit.')
    if rates:
        if c['currency'] not in ('CNY','EUR','USD'):raise ValueError('currency')
        out['currency']=c['currency']
        out['conditional_finite_horizon_cost_upper_minor']=sum(ceil(a*b*100) for a,b in zip(v,rates))
        out['conditional_full_contract_cost_upper_minor']=out['conditional_finite_horizon_cost_upper_minor'] if complete else None
    return out
