"""Conservative booking-evidence screen, not an actual admission or sale.
Whole physical exclusive GPU, one host and certified mutually compatible
topology domain only; forbids time-sharing/partial-GPU conversion. All
existing commitments intersecting the offered interval are subtracted,
including downtime, reservation and unknown commitments. Field authority,
health, capacity and bookings are caller-supplied evidence, not authenticated.
No physical actuator, SLA, priced offer, scheduler or property transfer.
"""
from collections import Counter
from .field_operations import ident,integer,boolean,dec
from decimal import Decimal as D

def yes(obj,*keys):
    for k in keys:
        if not boolean(obj[k],k):raise ValueError(f'{k}: verified evidence required')
def _validated_inventory(c,hosts,devices,commitments):
    if c['source_mode'] not in ('synthetic_fixture','field_reported'):raise ValueError('explicit source mode required')
    if c['occupancy_granularity']!='exclusive_device_interval':raise ValueError('hourly or aggregated occupancy insufficient for exclusive capacity')
    for k in ('site_id','asset_config_id','inventory_id','complete_reservation_ledger_id','independent_review_id','resource_allocation_policy_id','offer_class_id','topology_evidence_id','capacity_reservation_epoch_id'):ident(c[k],k)
    yes(c,'whole_gpu_exclusive_policy_verified','inventory_complete_verified','booking_ledger_full_scope_verified','no_untracked_tenant_sharing_verified','cpu_ram_reservation_scope_complete_verified','topology_domain_pairwise_compatibility_verified','independent_power_thermal_capacity_envelope_verified','independent_readiness_and_runtime_profile_verified')
    now=integer(c['observed_at_s'],'observed_at_s');start=integer(c['window_start_s'],'window_start_s');end=integer(c['window_end_s'],'window_end_s')
    if not now<=start<end<=now+86400*31:raise ValueError('positive and bounded future planning interval required')
    if integer(c['ledger_covers_through_s'],'ledger_covers_through_s')<end or integer(c['capacity_evidence_through_s'],'capacity_evidence_through_s')<end:raise ValueError('complete booking and physical envelope horizon required')
    count=integer(c['gpu_per_group'],'gpu_per_group',1)
    if count>64:raise ValueError('group size outside single host scope')
    cpu=integer(c['cpu_cores_per_group'],'cpu_cores_per_group',1);ram=integer(c['host_ram_mib_per_group'],'host_ram_mib_per_group',1);gpu_mem=integer(c['gpu_memory_mib_per_device'],'gpu_memory_mib_per_device',1)
    model=ident(c['exact_gpu_model'],'exact_gpu_model');power=dec(c['incremental_electrical_w_upper_per_group'],'incremental_electrical_w_upper_per_group');heat=dec(c['incremental_heat_w_upper_per_group'],'incremental_heat_w_upper_per_group')
    if power<=0 or heat<=0:raise ValueError('positive independent per-group envelope required')
    if not isinstance(hosts,list) or not isinstance(devices,list) or not isinstance(commitments,list) or not 1<=len(hosts)<=40000 or not 1<=len(devices)<=200000 or len(commitments)>1000000:raise ValueError('bounded complete ledger required')
    hmap={}
    for h in hosts:
        hid=ident(h['host_id'],'host_id')
        if hid in hmap:raise ValueError('duplicate host')
        for k in ('site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id'):
            if h[k]!=c[k]:raise ValueError('mixed host inventory envelope')
        ident(h['independent_window_host_capacity_evidence_id'],'host evidence')
        yes(h,'full_interval_health_and_host_budget_verified','nonoverlap_with_other_host_budget_verified','all_cpu_ram_reservations_included_verified','all_existing_and_protected_loads_in_power_heat_envelope_verified')
        if integer(h['window_start_s'],'host window start')!=start or integer(h['window_end_s'],'host window end')!=end:raise ValueError('host window mismatch')
        n=integer(h['installed_physical_gpu_count'],'installed_physical_gpu_count',1)
        if n>64:raise ValueError('host inventory outside single host scope')
        hmap[hid]={'expected':n,'cpu':integer(h['free_cpu_cores_lower'],'free_cpu_cores_lower'),'ram':integer(h['free_ram_mib_lower'],'free_ram_mib_lower'),'electrical':dec(h['exclusive_increment_electrical_w_lower'],'exclusive_increment_electrical_w_lower'),'heat':dec(h['exclusive_increment_heat_w_lower'],'exclusive_increment_heat_w_lower'),'allow':boolean(h['host_admission_ready'],'host_admission_ready'),'safety':boolean(h['independent_safety_supervisor_permits'],'independent_safety_supervisor_permits'),'device_count':0,'domains':Counter()}
    # Host envelopes are exclusive slices of the same upstream headroom.
    site_power=dec(c['site_exclusive_increment_electrical_w_lower'],'site_exclusive_increment_electrical_w_lower')
    site_heat=dec(c['site_exclusive_increment_heat_w_lower'],'site_exclusive_increment_heat_w_lower')
    if sum(v['electrical'] for v in hmap.values())>site_power or sum(v['heat'] for v in hmap.values())>site_heat:raise ValueError('host budget sum exceeds independent site capacity envelope')
    dmap={}
    reasons=Counter()
    for dev in devices:
        key=ident(dev['gpu_id'],'gpu_id');hid=ident(dev['host_id'],'host_id')
        if key in dmap or hid not in hmap:raise ValueError('duplicate physical GPU identity or host not in inventory')
        if dev['asset_config_id']!=c['asset_config_id'] or dev['inventory_id']!=c['inventory_id']:raise ValueError('mixed GPU inventory envelope')
        hmap[hid]['device_count']+=1
        mode=dev['allocation_mode']
        if mode not in ('whole_exclusive','fractional','MIG','time_shared','unknown'):raise ValueError('explicit physical partition mode required')
        domain=ident(dev['compatible_topology_domain_id'],'compatible_topology_domain_id')
        gm=ident(dev['gpu_model'],'gpu_model');mem=integer(dev['memory_mib'],'memory_mib')
        for k in ('device_health_evidence_id','device_inventory_record_id'):ident(dev[k],k)
        health=boolean(dev['independent_full_window_health_verified'],'independent_full_window_health_verified')
        ready=boolean(dev['whole_device_ready_verified'],'whole_device_ready_verified')
        r=None
        if mode!='whole_exclusive':r='not_whole_exclusive'
        elif not health or not ready:r='health_or_readiness_unverified'
        elif gm!=model or mem<gpu_mem:r='hardware_or_memory_mismatch'
        elif not hmap[hid]['allow'] or not hmap[hid]['safety']:r='host_or_safety_veto'
        dmap[key]={'host':hid,'domain':domain,'reason':r}
    for v in hmap.values():
        if v['device_count']!=v['expected']:raise ValueError('physical inventory count does not close')
    seen=set()
    for a in commitments:
        rid=ident(a['commitment_record_id'],'commitment_record_id')
        if rid in seen:raise ValueError('duplicate commitment record')
        seen.add(rid)
        if a['inventory_id']!=c['inventory_id'] or a['capacity_reservation_epoch_id']!=c['capacity_reservation_epoch_id']:raise ValueError('commitment epoch or inventory mismatch')
        kind=a['kind']
        if kind not in ('running','future_reservation','maintenance','standby_protected','unknown_ownership','priority_recovery_reservation'):raise ValueError('unsupported commitment type')
        lo=integer(a['start_s'],'commitment start');hi=integer(a['end_s'],'commitment end')
        if lo>=hi:raise ValueError('invalid commitment interval')
        ids=a['physical_gpu_ids']
        if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)):raise ValueError('explicit unique physical GPUs required')
        for key in ids:
            if key not in dmap:raise ValueError('commitment refers to unknown physical GPU')
            if lo<end and hi>start:dmap[key]['reason']=dmap[key]['reason'] or 'intersecting_commitment_no_assumed_preemption'
    for key,v in dmap.items():
        if v['reason']:reasons[v['reason']]+=1
        else:hmap[v['host']]['domains'][v['domain']]+=1
    return hmap,dmap,reasons

def evaluate(c,hosts,devices,commitments):
    hmap,dmap,reasons=_validated_inventory(c,hosts,devices,commitments)
    count=integer(c['gpu_per_group'],'gpu_per_group',1)
    cpu=integer(c['cpu_cores_per_group'],'cpu_cores_per_group',1);ram=integer(c['host_ram_mib_per_group'],'host_ram_mib_per_group',1)
    power=dec(c['incremental_electrical_w_upper_per_group'],'incremental_electrical_w_upper_per_group');heat=dec(c['incremental_heat_w_upper_per_group'],'incremental_heat_w_upper_per_group')
    start=integer(c['window_start_s'],'window_start_s');end=integer(c['window_end_s'],'window_end_s')
    summaries=[];total=0
    for hid,v in hmap.items():
        # Different mutually disjoint topology domains are not pooled.
        host_bound=sum(n//count for n in v['domains'].values())
        cpu_bound=v['cpu']//cpu;ram_bound=v['ram']//ram
        elec_bound=int(v['electrical']//power);heat_bound=int(v['heat']//heat)
        groups=min(host_bound,cpu_bound,ram_bound,elec_bound,heat_bound) if v['allow'] and v['safety'] else 0
        total+=groups
        summaries.append(dict(host_id=hid,eligible_device_count=sum(v['domains'].values()),whole_group_topology_bound=host_bound,cpu_bound=cpu_bound,ram_bound=ram_bound,exclusive_electrical_bound=elec_bound,exclusive_heat_bound=heat_bound,conditional_groups=groups))
    return {'status':'conditional_capacity_screen_only','offer_class_id':c['offer_class_id'],'window_start_s':start,'window_end_s':end,'snapshot_epoch':c['capacity_reservation_epoch_id'],'physical_inventory_count':len(dmap),'excluded_gpu_count':sum(reasons.values()),'exclusion_reasons':dict(reasons),'conditional_single_class_groups':total,'conditional_group_gpu_count':total*count,'conditional_aggregate_electrical_w_upper':power*total,'conditional_aggregate_heat_w_upper':heat*total,'hosts':summaries,'commercial_verified':False,'can_sell_or_reserve_automatically':False,'scope':'supplied full interval closed exclusive-device and host budgets; no hourly conversion or preemption. One class independently, cannot sum results across classes/epochs; actual scheduler atomically rechecks an authorized reservation, verified job profile and site SLA before any offer. No actual actuation or transaction.'}
