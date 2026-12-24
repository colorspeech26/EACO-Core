"""Exact box-robust *nonnegative* incremental maximum-demand bound.

Same uncertain baseline in both worlds, verified fixed prior demand/floor P.
For slots i, baseline b_i in [L_i,U_i], import increment d_i<=D_i.
Worst nonnegative peak change over a rectangular uncertainty set is
max(0, max_i(U_i+D_i-max(P,U_i,max_{j!=i} L_j))).
Equivalent linear epigraph z >= D_i - max(0,M_(-i)-U_i) for all i.
No inference of actual utility import, actual alternative customer work,
physical ability, tariff or authorization. Correlated errors only make the
box result an upper bound; negative changes never earn a speculative credit.
"""
from fractions import Fraction as F
from .field_operations import integer,ident,dec
from .capacity_evidence import yes
from math import ceil

def bound(lower_w,upper_w,increment_upper_w,prior_peak_w):
    if not isinstance(lower_w,(list,tuple)) or not isinstance(upper_w,(list,tuple)) or not isinstance(increment_upper_w,(list,tuple)) or not 1<=len(lower_w)<=200000 or len(lower_w)!=len(upper_w) or len(lower_w)!=len(increment_upper_w):raise ValueError('aligned bounded demand windows')
    P=integer(prior_peak_w,'prior certified peak/floor W')
    for l,u,d in zip(lower_w,upper_w,increment_upper_w):
        integer(l,'baseline lower W');integer(u,'baseline upper W')
        if type(d) is not int or l>u or max(l,u,abs(d),P)>10**12 or l+d<0:raise ValueError('invalid integer W envelopes')
    # Largest and second largest lower bounds O(n), including duplicates.
    i_max=max(range(len(lower_w)),key=lower_w.__getitem__)
    top=lower_w[i_max];second=max((v for i,v in enumerate(lower_w) if i!=i_max),default=0)
    margins=[max(0,max(P,second if i==i_max else top)-u) for i,u in enumerate(upper_w)]
    z=max([0]+[d-m for d,m in zip(increment_upper_w,margins)])
    coarse=max(0,max(P,max(u+d for u,d in zip(upper_w,increment_upper_w)))-max(P,top))
    if z>coarse:raise AssertionError('paired bound must not exceed independent envelope difference')
    return {'paired_nonnegative_peak_increment_upper_w':z,'independent_upper_minus_lower_peak_upper_w':coarse,'epigraph_offset_w':margins,'commercial_verified':False}

def review(c,rows):
    if c['tariff_method'] not in ('exact_kw','ceil_verified_kw_step'):raise ValueError('unsupported explicit maximum demand method')
    if c['source_mode'] not in ('synthetic_fixture','field_reported') or c['currency'] not in ('CNY','EUR','USD') or c['accounting_basis'] not in ('tax_exclusive','tax_inclusive'):raise ValueError('explicit source/currency')
    for k in ('site_id','meter_boundary_id','electricity_account_id','asset_config_id','inventory_id','billing_period_id','current_contract_evidence_id','verified_baseline_envelopes_evidence_id','fixed_prior_peak_or_floor_evidence_id','incremental_import_envelopes_evidence_id'):
        ident(c[k],k)
    yes(c,'same_whole_billing_period_fixed_window_rule_verified','actual_contract_rate_and_rounding_verified','all_unelapsed_demand_windows_covered_verified','common_counterfactual_baseline_verified','verified_physical_import_increment_upper_not_gpu_component_verified','single_authority_billed_demand_boundary_verified','no_incremental_cross_period_ratchet_or_unmodeled_capacity_obligation_verified')
    start=integer(c['remaining_window_start_s'],'remaining start');end=integer(c['billing_period_end_s'],'period end');step=integer(c['demand_window_s'],'demand window',1)
    if start%step or end%step or end<=start or not isinstance(rows,list) or len(rows)!=(end-start)//step:raise ValueError('complete remaining billing windows')
    L=[];U=[];D=[]
    for i,r in enumerate(rows):
        if integer(r['start_s'],'window start')!=start+i*step:raise ValueError('window gap/reordering')
        for k in ('site_id','meter_boundary_id','electricity_account_id','asset_config_id','inventory_id','billing_period_id','source_mode','currency','accounting_basis'):
            if r[k]!=c[k]:raise ValueError('window scope mismatch')
        yes(r,'common_baseline_bounds_verified','whole_site_import_increment_upper_verified')
        L.append(r['baseline_import_lower_w']);U.append(r['baseline_import_upper_w']);D.append(r['candidate_import_increment_upper_w'])
    x=bound(L,U,D,c['verified_prior_peak_or_floor_w']);z=x['paired_nonnegative_peak_increment_upper_w']
    rate=F(dec(c['confirmed_currency_per_kw'],'confirmed rate'))
    if rate<=0:raise ValueError('positive confirmed rate required')
    if c['tariff_method']=='ceil_verified_kw_step':
        delta_kw=F(dec(c['confirmed_round_up_kw_step'],'demand rounding step'))
        if delta_kw<=0:raise ValueError('positive verified step')
        # ceil(a+b)-ceil(a) <= ceil(b). Conservative with quantized billed W.
        billed_increment_kw=ceil(F(z,1000)/delta_kw)*delta_kw
    else:billed_increment_kw=F(z,1000)
    # Half-up difference of two charges <= ceil(exact positive difference).
    if c['invoice_minor_rounding']!='half_up_verified':raise ValueError('unsupported invoice rounding')
    x.update(status='conditional_shared_demand_increment_upper_only',source_mode=c['source_mode'],currency=c['currency'],billed_demand_increment_upper_kw=str(billed_increment_kw),conditional_demand_charge_increment_upper_minor=ceil(rate*billed_increment_kw*100),can_trade_or_actuate=False,scope=__doc__)
    return x
