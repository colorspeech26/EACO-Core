"""Exact fixed-aligned maximum-demand scope review for one whole bill.
Only a verified tariff with fixed demand intervals, explicit demand floor,
positive confirmed rate, and named rounding. No assumed jurisdiction,
ratchet, power-factor charge, or resource release. Raw utility import (not
facility IT or reconstructed GPU power) must cover the full statement.
"""
from fractions import Fraction as F
from decimal import Decimal as D
from .field_operations import ident,integer,dec,boolean
from .capacity_evidence import yes
from math import ceil
from time import time

def cents_nonnegative(q):
    # Defined half-up minor-unit rounding for nonnegative exact rational.
    n=q*100
    return (2*n.numerator+n.denominator)//(2*n.denominator)

def review(c,rows,blocks):
    if c['method']!='fixed_aligned_max_measured_with_explicit_floor' or c['rounding'] not in ('exact_kw','ceil_verified_kw_step') or c['invoice_minor_rounding']!='half_up_verified':raise ValueError('unsupported explicit demand billing method')
    for k in ('site_id','asset_config_id','meter_boundary_id','electricity_account_id','currency','accounting_basis','source_mode','contract_rate_evidence_id','official_demand_quantity_evidence_id','utility_import_meter_evidence_id','independent_demand_rule_review_evidence_id'):
        ident(c[k],k)
    if c['currency'] not in ('CNY','EUR','USD') or c['accounting_basis'] not in ('tax_exclusive','tax_inclusive') or c['source_mode'] not in ('synthetic_fixture','field_metered'):raise ValueError('unsupported explicit accounting basis/source')
    yes(c,'current_actual_contract_and_invoice_demand_rule_verified','fixed_window_alignment_and_clock_verified','complete_utility_import_meter_export_verified','floor_and_rate_and_rounding_verified','no_other_ratchet_or_nonlinear_demand_components_in_this_line_verified','single_authority_billed_demand_boundary_verified')
    lo=integer(c['period_start_s'],'period start');hi=integer(c['period_end_s'],'period end');step=integer(c['meter_interval_s'],'meter step',1);win=integer(c['demand_window_s'],'demand window',1)
    asof=integer(c['review_as_of_s'],'review as-of')
    if asof<hi or (c['source_mode']=='field_metered' and asof>int(time())+2):raise ValueError('actual demand review before period end or in future')
    if not lo<hi or step>60 or win%step or lo%win or hi%win or win>3600:raise ValueError('whole aligned meter/demand period required')
    if not isinstance(rows,list) or len(rows)!=(hi-lo)//step or len(rows)>200000:raise ValueError('complete whole bill meter required')
    floor=F(dec(c['official_verified_demand_floor_kw'],'demand floor'))
    rate=F(dec(c['official_confirmed_currency_per_kw'],'confirmed rate'))
    stepkw=F(dec(c['official_demand_kw_rounding_step'],'rounding step'))
    if rate<=0 or (c['rounding']=='exact_kw' and stepkw!=0) or (c['rounding']=='ceil_verified_kw_step' and stepkw<=0):raise ValueError('invalid demand rate or rounding')
    approved=F(dec(c['authority_billed_demand_kw'],'billed demand'))
    approved_minor=integer(c['authority_final_demand_charge_minor'],'actual demand line minor units')
    block_spans=sorted((integer(b['start_s'],'block start'),integer(b['end_s'],'block end')) for b in blocks)
    if not block_spans or any(not lo<=a<b<=hi for a,b in block_spans) or any(b[0]<a[1] for a,b in zip(block_spans,block_spans[1:])):raise ValueError('invalid or overlapping trial block spans')
    seen=set();outside=[];trial=[];allmax=[];n=win//step
    for i,r in enumerate(rows):
        for k in ('site_id','asset_config_id','meter_boundary_id','electricity_account_id','currency','accounting_basis','source_mode'):
            if r[k]!=c[k]:raise ValueError('demand import meter scope mismatch')
        if r['start_s']!=lo+i*step or r['end_s']!=lo+(i+1)*step:raise ValueError('incomplete utility import meter chronology')
        mid=ident(r['utility_import_meter_record_id'],'utility meter record ID')
        if mid in seen:raise ValueError('duplicate utility import meter record')
        seen.add(mid);yes(r,'actual_utility_import_meter_verified')
        q=integer(r['utility_import_wh'],'utility import Wh')
        if q>10**12:raise ValueError('utility import exceeds supported bound')
    for i in range(0,len(rows),n):
        a=lo+i*step;b=a+win
        kw=F(sum(r['utility_import_wh'] for r in rows[i:i+n])*3600,1000*win);allmax.append(kw)
        if any(s<b and a<e for s,e in block_spans):trial.append(kw)
        else:outside.append(kw)
    def billed(raw):
        q=max(floor,raw)
        return q if c['rounding']=='exact_kw' else ceil(q/stepkw)*stepkw
    actual=billed(max(allmax))
    if actual!=approved or cents_nonnegative(actual*rate)!=approved_minor:raise ValueError('actual billed demand quantity/amount inconsistent with complete meter and confirmed contract rule')
    # An unaffected verified outside baseline or fixed contractual floor
    # must dominate every observed window touched by either trial arm.
    # This proves a narrow observed accounting invariance, not general
    # counterfactual independence or a guarantee of future monthly demand.
    outside_raw=max(outside) if outside else F(0)
    outside_billed=billed(outside_raw)
    fixed_floor_dominates=billed(F(0))==actual
    outside_verified=boolean(c['outside_nontrial_meter_and_operation_invariant_verified'],'outside operation invariance')
    unaffected=(fixed_floor_dominates or (bool(outside) and outside_verified and outside_billed==actual))
    return {'status':'observed_demand_charge_invariant_to_trial_windows' if unaffected else 'nonadditive_demand_full_period_counterfactual_required',
        'meter_window_count':len(allmax),'outside_window_count':len(outside),'trial_touched_window_count':len(trial),'actual_billed_demand_kw':str(actual),'outside_or_floor_billed_demand_kw':str(outside_billed),
        'maximum_trial_touched_kw':str(max(trial) if trial else F(0)),'authority_final_demand_charge_minor':approved_minor,
        'observed_trial_independent_fixed_floor_or_outside_peak':unaffected,'notional_difference_if_trial_windows_removed_minor':approved_minor-cents_nonnegative(outside_billed*rate),'commercial_verified':False,
        'scope':'complete utility import and actual verified fixed-window demand rule; outside/floor peak can establish narrow observed invariance only. Deleting trial windows is not same-work counterfactual. No artificial allocation of peak charges, no proposed utility contract edits.'}
