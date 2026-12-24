"""Pareto engineering scenarios under the same known offered workload.
Do not score scenarios with failed independent service/electrical gates.
Actual asset capex, redundancy, contracted demand and site power authority
must be provided separately. The output is not procurement authorization.
"""
from math import isfinite
def frontier(rows,reference,progress_tolerance=.001):
    if not 0<=progress_tolerance<=.02:raise ValueError('bad progress tolerance')
    keys=('jobs','expected_work_gpu_hours','operating_days')
    if not reference['window_sla_gate']:raise ValueError('unqualified reference')
    result=[]
    for r in rows:
        if any(r[k]!=reference[k] for k in keys):raise ValueError('unequal offered workload/window')
        installed=r.get('installed_gpu_capacity',r['gpu_capacity'])
        progress=r['operating_progress_equivalent_gpu_h'];ref=reference['operating_progress_equivalent_gpu_h']
        same_complete_work=abs(r['operating_completed_jobs_equivalent_gpu_h']-reference['operating_completed_jobs_equivalent_gpu_h'])<1e-5 and r['operating_finish_count']==reference['operating_finish_count']
        qualified=r['window_sla_gate'] and same_complete_work and abs(progress-ref)<=progress_tolerance*ref
        result.append({'scenario':r.get('scenario',''), 'installed_gpus':installed,'online_gpus':r['gpu_capacity'],'site_kw_limit':r['site_power_limit_kw_assumed'],'operating_days':r['operating_days'],'energy_charge_cny':r['operating_energy_charge_cny'],'progress_gpu_h':progress,'completed_gpu_h':r['operating_completed_jobs_equivalent_gpu_h'],'max_primary_queue_s':r['queue_max_s'],'same_completed_work':same_complete_work,'progress_within_tolerance':abs(progress-ref)<=progress_tolerance*ref,'qualified_research':qualified,'commercial_verified':False})
    qualified=[x for x in result if x['qualified_research']]
    def dominates(a,b):
        costs=('installed_gpus','site_kw_limit','energy_charge_cny')
        return all(a[k]<=b[k]+1e-9 for k in costs) and any(a[k]<b[k]-1e-9 for k in costs)
    return {'scenarios':result,'frontier':[x for x in qualified if not any(dominates(y,x) for y in qualified)],'commercial_verified':False}
