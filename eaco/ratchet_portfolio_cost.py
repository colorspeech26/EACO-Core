"""Private exact/conservative integer epigraph for verified full-horizon
unrounded billed-demand ratchets. All money in minor currency units, all
demand in W. No finite-horizon truncation, no guessed tariffs, no negative
credit, no production action.
"""
from fractions import Fraction as F
from decimal import Decimal as D
from math import ceil,lcm
from .field_operations import ident,integer,dec
from .capacity_evidence import yes
from .demand_ratchet_review import tail_epigraph

# Keep integer row activity below binary64 exact integer range. The final
# selected solution and original rational current/monthly costs are
# independently rechecked. This does not constitute a formal proof of
# HiGHS numerical optimality beyond its reported integer objective bound.
ACTIVITY_LIMIT=2**44
COEFF_LIMIT=2**36
TAIL_HEADER_ROLES={'contract_rule_evidence_id':'demand_tariff',
    'previous_billed_demand_export_id':'prior_peak_floor',
    'common_future_lower_envelope_evidence_id':'baseline_envelope',
    'remaining_contract_horizon_evidence_id':'demand_tariff',
    'all_candidate_effects_end_in_current_period_evidence_id':'site_import_profile',
    'complete_cost_exclusion_evidence_id':'exclusive_cost_allocation'}

def _frac(v,k):
    q=dec(v,k);t=q.as_tuple()
    if len(t.digits)>24 or abs(t.exponent)>12:raise ValueError('unsupported ratchet decimal precision: '+k)
    return F(q)
def _kw(v,k):
    x=_frac(v,k)*1000
    if x>2**40:raise ValueError('ratchet demand magnitude exceeds supported scale')
    return x

def _compile_month(weight,offset,rate_per_kw,zmax,max_extra):
    """Integer minor-unit cost epi: a*z - den*C <= b.
    Try an exact rational representation; otherwise approximate a>=exact
    and b<=exact on an explicitly bounded nonnegative W interval.
    At most max_extra minor units excess caused by coefficient rounding,
    independent of selected y. Reject if a safe scale is unavailable.
    """
    exact_a=F(rate_per_kw)*weight/10
    exact_b=F(rate_per_kw)*offset/10
    if exact_a*zmax<=exact_b:
        return dict(a=0,b=0,den=1,cmax=0,weight=weight,offset_w=offset,rate=rate_per_kw,exact_a=exact_a,exact_b=exact_b,rounding_extra_bound_minor=0,representation='proved_zero')
    def qualifies(a,b,den):
        cmax=ceil(max(F(0),F(a*zmax-b,den)))
        return 0<den<=COEFF_LIMIT and 0<=a<=COEFF_LIMIT and 0<=b<=2**40 and a*zmax+den*cmax<=ACTIVITY_LIMIT
    den=lcm(exact_a.denominator,exact_b.denominator)
    a=int(exact_a*den);b=int(exact_b*den)
    if qualifies(a,b,den):rep='exact_rational';extra=0
    else:
        rep='conservative_integer_coefficients'
        for power in range(12,-1,-1):
            den=10**power;a=ceil(exact_a*den);b=(exact_b*den).__floor__()
            if qualifies(a,b,den):break
        else:raise ValueError('ratchet epigraph cannot fit certified integer scale')
        extra=ceil((F(a,den)-exact_a)*zmax+(exact_b-F(b,den)))
        if extra>max_extra:raise ValueError('ratchet epigraph coefficient conservatism exceeds certified rounding budget')
    cmax=ceil(max(F(0),F(a*zmax-b,den)))
    return dict(a=a,b=b,den=den,cmax=cmax,weight=weight,offset_w=offset,rate=rate_per_kw,exact_a=exact_a,exact_b=exact_b,
                rounding_extra_bound_minor=extra,representation=rep)

def compile_tail(d,tc,history,future):
    """Bind the already prepared *actual billed component* and current
    fixed-window peak to actual prior billed history & a complete future
    contractual liability. Rate upper valid on every future month.
    Current peak/floor P must be exact integer W for this adapter.
    """
    src=d['source']
    if tc['schema']!='eaco-joint-full-ratchet-tail-v1' or tc['billing_quantity_rule']!='unrounded_max_raw_floor_fraction_of_prior_billed' or src['tariff_method']!='exact_kw' or d['wstep'] is not None:raise ValueError('explicit unrounded demand ratchet adapter required')
    for k in ('site_id','source_mode','currency','accounting_basis','asset_config_id','inventory_id','meter_boundary_id','electricity_account_id','capacity_reservation_epoch_id','reference_baseline_id','observed_at_s','billing_period_id'):
        if tc[k]!=src[k]:raise ValueError('ratchet component scope mismatch: '+k)
    for k in TAIL_HEADER_ROLES:ident(tc[k],k)
    yes(tc,'bill_rule_and_actual_prior_billed_not_raw_history_verified',
        'common_future_raw_peak_lower_and_floor_verified',
        'no_later_candidate_changes_after_current_billing_period_verified',
        'complete_remaining_contract_and_tail_liability_covered_verified',
        'all_future_rate_uppers_certified_for_both_scenarios_verified',
        'full_contract_current_and_future_demand_cost_excluded_from_original_option_costs_verified',
        'no_other_unmodeled_cross_period_or_capacity_obligations_verified',
        'actual_monthly_periods_and_continuity_verified',
        'unrounded_billed_demand_rule_verified_no_other_quantity_rounding',
        'current_peak_and_floor_exact_integer_w_verified')
    m=integer(tc['lookback_months'],'lookback',1);alpha=_frac(tc['ratchet_fraction'],'ratchet fraction')
    if not 1<=m<=36 or not 0<=alpha<1 or not isinstance(history,list) or len(history)!=m or not isinstance(future,list) or not 1<=len(future)<=120:raise ValueError('bounded complete ratchet horizon required')
    max_extra=integer(tc['maximum_coefficient_rounding_extra_minor_per_period'],'rounding extra cap')
    if max_extra>100:raise ValueError('coefficient approximation cap must be at most one currency unit per month')
    end_expected=integer(tc['verified_liability_end_s'],'complete liability end')
    if integer(tc['contract_and_rate_upper_evidence_valid_through_s'],'full contract evidence validity')<end_expected:raise ValueError('complete liability tariff evidence validity required')
    if integer(tc['source_certified_at_s'],'tail issue time')>src['observed_at_s']:raise ValueError('tail source issued after site observation')
    history_kw=[];ids=set();periods=set();prev=None
    def scope(x):
        for k in ('electricity_account_id','meter_boundary_id','source_mode','currency','accounting_basis'):
            if x[k]!=tc[k]:raise ValueError('ratchet period scope mismatch: '+k)
    def period(x):
        pid=ident(x['billing_period_id'],'billing period ID');a=integer(x['period_start_s'],'period start');b=integer(x['period_end_s'],'period end')
        if pid in periods or b<=a or (tc['source_mode']=='field_reported' and not 27*86400<=b-a<=32*86400):raise ValueError('invalid or duplicate monthly period')
        periods.add(pid);return a,b
    def unique(k):
        k=ident(k,'unique period record ID')
        if k in ids:raise ValueError('duplicate ratchet period record')
        ids.add(k)
    for i,x in enumerate(history):
        scope(x);a,b=period(x);unique(x['billing_statement_record_id'])
        if x['relative_month']!=i-m or (prev is not None and a!=prev):raise ValueError('prior billed history not consecutive')
        yes(x,'actual_prior_billed_demand_verified');history_kw.append(_kw(x['billed_demand_kw'],'actual prior billed demand'));prev=b
    if prev!=d['billing_start_s']:raise ValueError('prior bill history must end at current billed period start')
    common=[];rates=[];period_ids=[]
    for i,x in enumerate(future):
        scope(x);a,b=period(x);unique(x['rate_evidence_id']);unique(x['future_period_evidence_id'])
        if x['relative_month']!=i or a!=prev:raise ValueError('future liability period gap or reorder')
        yes(x,'common_floor_and_raw_peak_lower_verified','same_rate_upper_for_both_scenarios_verified')
        raw=_kw(x['common_future_raw_peak_lower_kw'],'future raw lower')
        floor=_kw(x['contract_floor_kw'],'contract floor')
        rate=_frac(x['conditional_currency_per_kw_upper'],'future verified upper rate')
        if rate>10**6:raise ValueError('future rate magnitude exceeds supported scale')
        if i==0:
            if x['billing_period_id']!=src['billing_period_id'] or b!=d['end_s'] or rate!=d['rate']:raise ValueError('current tariff row must match actual current component')
            elapsed=integer(tc['verified_elapsed_complete_window_peak_w'],'current elapsed actual peak')
            P=max(F(elapsed),floor,alpha*max(history_kw))
            if P.denominator!=1 or int(P)!=d['P']:raise ValueError('current component floor/elapsed peak/ratchet not exactly reconciled')
            if raw>max(elapsed,max(d['L'])):raise ValueError('current common raw lower contradicts supplied past/future lower envelope')
        common.append(max(raw,floor));rates.append(rate);period_ids.append(x['billing_period_id']);prev=b
    if prev!=end_expected:raise ValueError('unaccounted tail liability after supplied horizon')
    # B is derived from the exact same current-period billing envelope,
    # never independently supplied as a potentially understated value.
    B=F(max(d['P'],max(d['U'])))
    coeff=tail_epigraph(history_kw,B,common,alpha,m)
    compiled=[]
    for i,(w,off) in enumerate(coeff[1:],1):
        row=_compile_month(w,off,rates[i],d['zmax'],max_extra)
        row.update(relative_month=i,billing_period_id=period_ids[i]);compiled.append(row)
    return dict(months=len(future),current_baseline_billed_upper_w=B,complete_liability_end_s=end_expected,
                tail_months=compiled,tail_cost_max_minor=sum(x['cmax'] for x in compiled),
                rounding_extra_upper_minor=sum(x['rounding_extra_bound_minor'] for x in compiled))

def total_cost_bound(d):
    return d['cmax']+d.get('ratchet',{}).get('tail_cost_max_minor',0)

def tail_cost(r,z):
    if type(z) is not int or z<0:raise ValueError('nonnegative integer current billed increment upper')
    entries=[];total=0;exact_total=0
    for x in r['tail_months']:
        demand=max(F(0),x['weight']*z-x['offset_w'])
        original=ceil(demand*x['rate']/10)
        rounded=ceil(max(F(0),F(x['a']*z-x['b'],x['den'])))
        if rounded<original or rounded-original>x['rounding_extra_bound_minor'] or rounded>x['cmax']:raise ValueError('ratchet exact rational charge or rounding cap validation failed')
        total+=rounded;exact_total+=original
        entries.append(dict(relative_month=x['relative_month'],billing_period_id=x['billing_period_id'],
             conditional_billed_increment_upper_w=str(demand),exact_rational_charge_upper_minor=original,
             solver_charge_upper_minor=rounded,representation=x['representation'],
             coefficient_rounding_extra_upper_minor=x['rounding_extra_bound_minor']))
    return dict(complete_remaining_contract_and_tail_liability_covered_verified=True,months=r['months'],
         current_baseline_billed_upper_w=str(r['current_baseline_billed_upper_w']),
         verified_liability_end_s=r['complete_liability_end_s'],future_billed_increment_cost_upper_minor=total,
         exact_rational_future_cost_upper_minor=exact_total,coefficient_rounding_extra_upper_minor=r['rounding_extra_upper_minor'],rows=entries,
         conservative_full_liability_bound_not_actual_settlement=True)
