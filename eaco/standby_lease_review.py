"""Conservative one-lease review for temporarily reusing a protected
standby group. Zero QPS, low duty cycle or unused KV pool is NOT proof.
No edit to original commitments, no reservation or command. A no-recall
grant must cover the whole release, secondary execution and restoration.
Unknown/spot-preemptible leases are not modeled as guaranteed delivery.
"""
from decimal import Decimal as D
from .field_operations import ident,integer,boolean,dec
from .capacity_evidence import yes,_validated_inventory

def _refuse(reason,**kw):
    return {'status':'not_available','reason':reason,'commercial_verified':False,'can_sell_or_reserve_automatically':False,**kw}
def evaluate(c,hosts,devices,commitments,lease,primary_intervals):
    if c['source_mode'] not in ('synthetic_fixture','field_reported'):raise ValueError('explicit evidence source required')
    if c['currency'] not in ('CNY','EUR','USD') or c['accounting_basis'] not in ('tax_exclusive','tax_inclusive'):raise ValueError('explicit shared currency and tax basis required')
    for k in ('meter_boundary_id','source_lease_policy_id','primary_service_contract_id','secondary_service_contract_id','owner_grant_independent_verification_id','independent_restore_profile_evidence_id','primary_capacity_hard_bound_evidence_id','complete_transition_cost_boundary_id'):ident(c[k],k)
    yes(c,'lease_owner_authority_verified','primary_noninterruption_and_no_recall_contract_verified','complete_inventory_and_overlapping_commitments_verified','independent_setup_restore_and_action_budget_verified','secondary_work_delivery_profile_verified','retained_primary_capacity_jointly_certified_verified','independent_full_sequence_electrical_thermal_envelope_verified','complete_incremental_costs_and_penalty_bound_verified')
    now=integer(c['observed_at_s'],'observed_at_s');start=integer(c['window_start_s'],'release start');end=integer(c['window_end_s'],'restored by')
    if not now<=start<end<=now+86400*31:raise ValueError('explicit bounded future lease interval required')
    if lease['source_mode']!=c['source_mode'] or lease['inventory_id']!=c['inventory_id'] or lease['capacity_reservation_epoch_id']!=c['capacity_reservation_epoch_id'] or lease['currency']!=c['currency'] or lease['accounting_basis']!=c['accounting_basis']:raise ValueError('lease epoch/source/accounting mismatch')
    for k in ('owner_grant_evidence_id','protected_commitment_record_id','independent_physical_device_lease_evidence_id','application_restart_and_ready_profile_id','primary_and_secondary_order_lineage_id','secondary_revenue_contract_evidence_id','owner_lease_terms_evidence_id','independent_transition_power_thermal_certificate_id'):ident(lease[k],k)
    # Caller supplies independent evidence, not an actual authorization
    # to the Dot or automatic production permission.
    if lease['permission_mode']!='fixed_no_recall_interval':return _refuse('recall uncertainty or hourly inference cannot certify guaranteed lease')
    lo=integer(lease['owner_permission_start_s'],'owner permission start');hi=integer(lease['owner_permission_exclusive_end_s'],'owner permission end')
    if lo>start or hi<end:return _refuse('owner no-recall window does not cover restoration sequence')
    issue=integer(lease['restore_profile_certified_at_s'],'profile time');valid=integer(lease['restore_profile_valid_through_s'],'profile validity')
    if issue>now or valid<end:return _refuse('independent transition profile expired or unavailable')
    work_start=integer(lease['secondary_work_start_s'],'secondary work start');work_end=integer(lease['secondary_work_end_s'],'secondary work end')
    setup=integer(lease['release_and_secondary_setup_s_upper'],'setup upper');cleanup=integer(lease['secondary_cleanup_s_upper'],'cleanup upper');warm=integer(lease['primary_model_restore_and_warmup_s_upper'],'restore upper');verify=integer(lease['primary_readiness_verification_s_upper'],'verify upper')
    if not start<=work_start<work_end<=end:return _refuse('secondary work outside protected no-recall planning window')
    if start+setup>work_start or work_end+cleanup+warm+verify>end:return _refuse('independent upper transition and restoration time exceeds owner window')
    if not all(boolean(lease[k],k) for k in ('secondary_noninterruptible_completion_verified','no_service_work_duplicated_verified','primary_restore_and_ready_full_sequence_verified','customer_work_and_latency_quality_verified','complete_cost_upper_verified')):return _refuse('unverified service work or restoration')
    w=dec(lease['secondary_required_accepted_work'],'required work');q=dec(lease['secondary_accepted_work_lower'],'accepted work lower')
    if w<=0 or q<w:return _refuse('insufficient secondary accepted work lower envelope')
    ident(lease['secondary_work_unit'],'secondary_work_unit');ident(lease['secondary_quality_contract_id'],'secondary_quality_contract_id')
    unit=ident(c['primary_work_rate_unit'],'primary_work_rate_unit');qual=ident(c['primary_quality_contract_id'],'primary_quality_contract_id')
    ids=lease['physical_gpu_ids'];ret=lease['retained_primary_physical_gpu_ids']
    if not isinstance(ids,list) or len(ids)!=integer(c['gpu_per_group'],'lease group size',1) or len(set(ids))!=len(ids):raise ValueError('unique exact leased GPU group required')
    if not isinstance(ret,list) or len(set(ret))!=len(ret) or set(ids).intersection(ret):raise ValueError('retained primary GPUs must be unique and mutually disjoint from leased GPUs')
    # Only one specifically named protection record can be superseded in
    # this dry-run envelope, for exact IDs and full window, no editing.
    matched=[r for r in commitments if r['commitment_record_id']==lease['protected_commitment_record_id']]
    if len(matched)!=1:raise ValueError('exact target protection record required')
    target=matched[0]
    if target['kind']!='standby_protected' or set(target['physical_gpu_ids'])!=set(ids) or integer(target['start_s'],'target_start')>start or integer(target['end_s'],'target_end')<end:return _refuse('protected lease record does not exactly cover group and interval')
    # First validate the COMPLETE original ledger, then run a separate
    # non-mutating conditional copy under the specific no-recall grant.
    _validated_inventory(c,hosts,devices,commitments)
    hmap,dmap,_=_validated_inventory(c,hosts,devices,[x for x in commitments if x is not target])
    if any(x not in dmap for x in ids+ret):raise ValueError('leased or retained physical GPU unknown')
    if any(dmap[x]['reason'] for x in ids):return _refuse('unavailable device or another intersecting commitment')
    hs={dmap[x]['host'] for x in ids};ds={dmap[x]['domain'] for x in ids}
    if len(hs)!=1 or len(ds)!=1:return _refuse('leased group does not meet whole-host topology evidence')
    # Retained capacity must be independently measured, not inferred from
    # the number of GPU IDs. Check physical readiness/health and host veto
    # separately from model match because primary model can differ.
    raw_devices={v['gpu_id']:v for v in devices}
    for x in ret:
        v=raw_devices[x];host=hmap[v['host_id']]
        if v['allocation_mode']!='whole_exclusive' or not boolean(v['independent_full_window_health_verified'],'retained health') or not boolean(v['whole_device_ready_verified'],'retained ready') or not host['allow'] or not host['safety']:return _refuse('retained primary readiness or safety evidence invalid')
    primary_records=lease['retained_primary_commitment_record_ids']
    if not isinstance(primary_records,list) or len(set(primary_records))!=len(primary_records):raise ValueError('unique explicit retained primary commitment record IDs required')
    known_records={r['commitment_record_id']:r for r in commitments}
    if not set(primary_records)<=set(known_records):raise ValueError('unknown retained primary commitment')
    for r in commitments:
        if set(r['physical_gpu_ids']).intersection(ret) and r['start_s']<end and r['end_s']>start:
            if r['kind'] not in ('running','standby_protected','priority_recovery_reservation') or r['commitment_record_id'] not in primary_records:
                return _refuse('retained primary device has conflicting or unmapped commitment')
    host=hmap[next(iter(hs))]
    power=dec(c['incremental_electrical_w_upper_per_group'],'sequence electrical upper');heat=dec(c['incremental_heat_w_upper_per_group'],'sequence thermal upper')
    if integer(c['cpu_cores_per_group'],'cpu group',1)>host['cpu'] or integer(c['host_ram_mib_per_group'],'RAM group',1)>host['ram'] or power>host['electrical'] or heat>host['heat']:return _refuse('full lease/restore sequence exceeds verified independent physical envelope')
    step=integer(c['primary_hard_bound_interval_s'],'primary interval',1)
    if step>3600 or (end-start)%step or not isinstance(primary_intervals,list) or len(primary_intervals)!=(end-start)//step:raise ValueError('complete primary hard-bound interval coverage required')
    min_headroom=None;bad=[]
    for i,r in enumerate(primary_intervals):
        if integer(r['timestamp_s'],'primary interval time')!=start+i*step or r['primary_work_rate_unit']!=unit or r['primary_quality_contract_id']!=qual:raise ValueError('primary interval time, unit or quality mismatch')
        if r['source_mode']!=c['source_mode'] or r['inventory_id']!=c['inventory_id'] or r['capacity_reservation_epoch_id']!=c['capacity_reservation_epoch_id']:raise ValueError('primary interval scope mismatch')
        for k in ('hard_demand_bound_evidence_id','retained_capacity_bound_evidence_id'):ident(r[k],k)
        if not all(boolean(r[k],k) for k in ('contractual_hard_demand_upper_verified','retained_capacity_lower_verified','retained_capacity_does_not_depend_on_leased_gpu_verified','independent_latency_quality_and_safety_verified')):return _refuse('primary upper/lower bounds unverified; zero reported demand cannot be substituted')
        required=dec(r['primary_contractual_demand_upper'],'hard primary demand upper')
        retained=dec(r['retained_primary_accepted_capacity_lower'],'retained capacity lower')
        if required==0 and not boolean(r['contractual_zero_primary_obligation_verified'],'explicit zero primary duty evidence'):return _refuse('zero observed demand is not verified zero primary obligation')
        if retained>0 and not ret:return _refuse('retained positive capacity requires independent retained physical IDs')
        margin=retained-required
        if min_headroom is None or margin<min_headroom:min_headroom=margin
        if margin<0:bad.append(i)
    if bad:return _refuse('retained primary capacity below contractual hard demand',violating_intervals=bad)
    revenue=dec(lease['secondary_conditional_revenue_lower'],'conditional revenue')
    costs={k:dec(lease[k],k) for k in ('electricity_and_demand_cost_upper','secondary_variable_cost_upper','release_and_restore_cost_upper','primary_contribution_and_penalty_loss_upper','other_verified_incremental_cost_upper')}
    net=revenue-sum(costs.values())
    if net<dec(c['minimum_conditional_contribution'],'minimum conditional contribution'):return _refuse('conditional contribution below required gate',conditional_net_lower_not_realized=net)
    return {'status':'conditional_single_standby_lease_review_only','source_mode':c['source_mode'],'release_window_s':[start,end],'secondary_work_window_s':[work_start,work_end],'restoration_time_slack_s':end-(work_end+cleanup+warm+verify),'primary_min_verified_capacity_headroom':min_headroom,'primary_work_rate_unit':unit,'secondary_required_accepted_work':w,'secondary_work_unit':lease['secondary_work_unit'],'leased_gpu_count':len(ids),'conditional_secondary_revenue_lower':revenue,'incremental_cost_upper_by_category':costs,'conditional_net_lower_not_realized':net,'commercial_verified':False,'can_sell_or_reserve_automatically':False,'scope':'dry-run one specific independently authorized no-recall lease; original commitments unchanged, no actual reservation/release; do not aggregate separately reviewed leases sharing retained capacity. Reported field evidence still needs independent validation and live atomic scheduler approval, physical protection and real accepted work / invoice.'}
