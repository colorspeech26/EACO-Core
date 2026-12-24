"""Contract-level offer evaluation. Explicit primary tail and optional terms.
Revenue is not fabricated: only use provided service price and marginal costs.
No inference from physical GPU-hour utilization to paid customer work.
"""
from dataclasses import dataclass
from math import isfinite
@dataclass(frozen=True)
class AdmissionSLA:
    primary_p99_limit_s:float
    primary_max_limit_s:float|None
    optional_p95_limit_s:float
    optional_max_limit_s:float
    def __post_init__(self):
        if any(not isfinite(x) or x<0 for x in (self.primary_p99_limit_s,self.optional_p95_limit_s,self.optional_max_limit_s)) or (self.primary_max_limit_s is not None and (not isfinite(self.primary_max_limit_s) or self.primary_max_limit_s<0)):raise ValueError('bad SLA')
def qualified(row,c):
    p=row['optional_admission_report']['primary'];o=row['optional_admission_report']['offers']
    reasons=[]
    if not row['thermal_pass_surrogate'] or row.get('site_limit_1min_exceedances',0)!=0:reasons.append('physical_gate')
    if p['total_offered']!=p['completed'] or p['late']!=0 or p['rejected']!=0:reasons.append('primary_unserved_or_late')
    if p['queue_p99_s'] is None or p['queue_p99_s']>c.primary_p99_limit_s:reasons.append('primary_p99')
    if c.primary_max_limit_s is not None and (p['queue_max_s'] is None or p['queue_max_s']>c.primary_max_limit_s):reasons.append('primary_max_wait')
    if o['late'] or o['unfinished_accepted']:reasons.append('accepted_offer_late_or_unfinished')
    if o['started'] and (o['queue_p95_s'] is None or o['queue_p95_s']>c.optional_p95_limit_s or o['queue_max_s'] is None or o['queue_max_s']>c.optional_max_limit_s):reasons.append('optional_wait')
    return reasons
def compare(base,candidate,sla,*,service_price_per_gpu_h=None,additional_nonenergy_cost_per_gpu_h=None):
    if base['gpu_capacity']!=candidate['gpu_capacity'] or base.get('site_power_limit_kw_assumed')!=candidate.get('site_power_limit_kw_assumed'):raise ValueError('different asset or electrical constraint')
    b=base['optional_admission_report'];a=candidate['optional_admission_report']
    for key in ('primary','offers'):
        if (b[key]['total_offered'],b[key]['offered_work_gpu_h'])!=(a[key]['total_offered'],a[key]['offered_work_gpu_h']):raise ValueError('different offered cohort')
    reasons=qualified(base,sla)+qualified(candidate,sla)
    delta=a['offers']['accepted_on_time_work_gpu_h']-b['offers']['accepted_on_time_work_gpu_h']
    bill=candidate['energy_charge_cny']-base['energy_charge_cny']
    p=service_price_per_gpu_h;n=additional_nonenergy_cost_per_gpu_h
    if any(v is not None and (not isfinite(v) or v<0) for v in (p,n)):raise ValueError('bad service pricing')
    # Without a verified contract no revenue; even with one, hypothetical replay
    # is not actual revenue, and peak charges must be separately provided.
    economics_comparable=not reasons and delta>0
    return {'qualified_research':not reasons,'fail_reasons':reasons,'extra_on_time_offer_work_gpu_h':delta,'incremental_energy_charge_cny':bill,'incremental_energy_break_even_cny_per_gpu_h':bill/delta if economics_comparable else None,'illustrative_incremental_contribution_cny':delta*(p-n)-bill if economics_comparable and p is not None and n is not None else None,'actual_commercial_verified':False}
