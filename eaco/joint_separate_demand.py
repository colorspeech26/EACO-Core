"""Private offline joint compute/DR with separately billed incoming meters.

Same site/asset/inventory/epoch/reference and original E179 safety/deadline/
credit/recovery constraints, plus independently certified gross additional
import headroom on each feeder. The authority must explicitly confirm every
distinct billable component and complete nonoverlapping import crosswalk.
Positive import on one feeder can coexist with a net site DR reduction:
never offset a local maximum by reduction elsewhere. Each component's
common-baseline worst incremental charge is bounded separately and summed;
this is conservative, not a claim that all worst cases are simultaneous.
No tariffs for mutually standby feeders, unknown netting, nonlinear
cross-period obligations, actual transaction, or production command.
"""
from collections import defaultdict
from decimal import Decimal as D
from time import time
import numpy as np
from scipy.optimize import milp,Bounds,LinearConstraint
from .field_operations import ident,integer,dec
from .capacity_evidence import yes
from .joint_compute_flex import build as build_joint,_exact as joint_exact,_answer,_Wup,_fail
from .joint_demand_portfolio import (_prepare_component,demand_cost,_form_components,
    _integer_matrix_valid,_limit,LIMIT,_required_joint_source_evidence,_source_index_review)

COMMON=('site_id','source_mode','currency','accounting_basis','asset_config_id',
        'inventory_id','capacity_reservation_epoch_id','observed_at_s')
METER_IDS=('current_contract_evidence_id','verified_baseline_envelopes_evidence_id',
        'fixed_prior_peak_or_floor_evidence_id','incremental_import_envelopes_evidence_id',
        'same_reference_import_meter_mapping_evidence_id','private_no_double_count_demand_cost_evidence_id',
        'complete_recovery_zero_afterwards_evidence_id')
METER_ROLES=('demand_tariff','baseline_envelope','prior_peak_floor','site_import_profile',
        'site_import_profile','exclusive_cost_allocation','site_import_profile')
BILL_IDS={'complete_authority_billable_boundary_crosswalk_id':'demand_tariff',
          'electrical_import_distribution_evidence_id':'site_import_profile',
          'complete_separate_demand_cost_exclusion_evidence_id':'exclusive_cost_allocation',
          'independent_review_id':'independent_review'}
METER_FLAGS=('same_whole_billing_period_fixed_window_rule_verified',
    'actual_contract_rate_and_rounding_verified','all_unelapsed_demand_windows_covered_verified',
    'common_counterfactual_baseline_verified','verified_physical_import_increment_upper_not_gpu_component_verified',
    'prior_peak_includes_all_elapsed_complete_windows_verified',
    'same_separate_billed_boundary_and_reference_verified',
    'complete_same_reference_baseline_includes_existing_commitments_verified',
    'complete_no_candidate_effect_after_recovery_verified',
    'all_other_shared_costs_separate_and_excluded_from_demand_verified',
    'minimum_flex_contribution_is_exclusive_before_shared_demand_verified',
    'no_incremental_cross_period_ratchet_or_unmodeled_capacity_obligation_verified',
    'single_authority_billed_demand_boundary_verified')
PROFILE_FLAGS=('same_billed_boundary_reference_and_dispatch_grid_verified',
    'whole_incremental_import_including_auxiliaries_verified',
    'per_choice_gross_positive_import_upper_additive_under_joint_execution_verified',
    'zero_additional_import_after_complete_joint_window_verified',
    'event_positive_import_and_recovery_fully_included_verified')

def _watts(v,n,k):
    if not isinstance(v,list) or len(v)!=n:raise ValueError('incomplete interval vector: '+k)
    return [_limit(integer(x,k),k) for x in v]

def _rawflex(flex):
    return {o['option_id']:o for g in flex['groups'] for o in g['options']}

def build(c,compute,flex,compute_meter,billing,meters,*,modeled_ratchet_components=()):
    cc=compute['contract'];fc=flex['contract']
    for k in COMMON+('meter_boundary_id','electricity_account_id'):
        if c[k]!=cc[k] or c[k]!=fc[k] or c[k]!=billing[k]:raise ValueError('joint site scope mismatch: '+k)
    modeled_ratchet_components=set(modeled_ratchet_components)
    if billing['schema']!=('eaco-joint-separate-demand-ratchet-v1' if modeled_ratchet_components else 'eaco-joint-separate-demand-v1') or billing['billing_method']!='separate_confirmed_demand_components_summed' or c['currency']!='CNY':raise ValueError('explicit separate demand CNY schema required')
    if billing['reference_baseline_id']!=fc['authority_baseline_id']:raise ValueError('same site reference baseline required')
    for k in BILL_IDS:ident(billing[k],k)
    yes(billing,'separate_authority_billed_demand_components_verified',
        'all_billable_boundaries_complete_and_nonoverlapping_verified',
        'no_standby_max_or_shared_netting_rule_in_this_adapter_verified',
        'same_full_period_and_rate_accounting_basis_verified',
        'joint_physical_import_distributions_verified',
        'all_billed_imports_crosswalk_to_same_site_reference_verified',
        'complete_gross_positive_profiles_no_unmodeled_redistribution_verified',
        'no_unaccounted_cross_period_ratchet_or_other_capacity_fee_verified')
    if modeled_ratchet_components:yes(billing,'all_incremental_cross_period_obligations_represented_by_linked_tail_adapters_verified')
    for o in compute['options']:
        yes(o,'option_electricity_bill_upper_excludes_all_listed_separate_demand_charges_verified')
    for o in _rawflex(flex).values():
        yes(o,'option_incremental_electricity_cost_excludes_all_listed_separate_demand_charges_verified',
            'event_positive_import_not_greater_than_reference_verified',
            'recovery_upper_includes_site_utility_import_verified','no_additional_import_after_recovery_verified')
    for x in compute_meter:
        yes(x,'whole_utility_import_increment_upper_covered_by_this_profile_verified','no_additional_import_outside_complete_joint_window_verified')
    if not isinstance(meters,list) or not 2<=len(meters)<=32:raise ValueError('bounded separate meter components required')
    expected=billing['billed_component_ids']
    if not isinstance(expected,list) or len(expected)!=len(meters) or len(set(expected))!=len(expected):raise ValueError('complete explicit distinct billed components required')
    if not modeled_ratchet_components<=set(expected):raise ValueError('ratchet component not in complete billing crosswalk')
    q=build_joint(c,compute,flex,compute_meter)
    if q.get('status')=='not_available':return q
    a=q['cp'];b=q['fopts'];f=q['fp'];n=f['n'];m=f['m'];L=n+m;N=len(a)+len(b)
    # Cover every original option, even those later filtered for eligibility.
    raw_c={x['compute_option_id']:[_Wup(dec(v,'site import')) for v in x['upper_additional_meter_kw']] for x in compute_meter}
    raw_f={k:[0]*n+[_Wup(dec(v,'site rebound')) for v in o['rebound_extra_upper_kw']] for k,o in _rawflex(flex).items()}
    targets={('compute',k):v for k,v in raw_c.items()}
    targets.update({('flex',k):v for k,v in raw_f.items()})
    if len(meters)*max(1,len(targets))*L>4_000_000:raise ValueError('bounded full separate-meter profile grid required')
    sums={k:[0]*L for k in targets};components=[];extra_rows=[]
    comp_seen=set();boundary_seen=set();local_refs=set()
    def unique_ref(k):
        k=ident(k,'unique local source reference')
        if k in local_refs:raise ValueError('duplicate local meter evidence reference')
        local_refs.add(k)
    for meter in meters:
        d=meter['demand'];bid=ident(meter['billed_component_id'],'bill component');mb=ident(d['meter_boundary_id'],'billed boundary')
        if bid not in expected or bid in comp_seen or mb in boundary_seen or mb==c['meter_boundary_id']:raise ValueError('unknown, duplicate or aggregate billed boundary')
        comp_seen.add(bid);boundary_seen.add(mb)
        yes(meter,'independent_billed_component_no_duplicate_quantity_verified')
        unique_ref(meter['authority_component_rule_evidence_id'])
        for k in COMMON+('billing_period_id','billing_period_start_s','billing_period_end_s','reference_baseline_id'):
            if d[k]!=billing[k]:raise ValueError('separate demand component scope mismatch: '+k)
        modeled=bid in modeled_ratchet_components
        if d['schema']!=('eaco-joint-separate-demand-meter-ratchet-v1' if modeled else 'eaco-joint-separate-demand-meter-v1') or d['tariff_method'] not in ('exact_kw','ceil_verified_kw_step') or d['invoice_minor_rounding']!='half_up_verified':raise ValueError('unsupported explicit separate tariff or rounding')
        ident(d['electricity_account_id'],'actual billed account')
        for k in METER_IDS:unique_ref(d[k])
        if modeled:
            yes(d,*(k for k in METER_FLAGS if k!='no_incremental_cross_period_ratchet_or_unmodeled_capacity_obligation_verified'))
            if d['no_incremental_cross_period_ratchet_or_unmodeled_capacity_obligation_verified'] is not False:raise ValueError('ratchet mode explicitly excludes current-only guard')
            yes(d,'all_incremental_cross_period_obligations_represented_by_linked_tail_adapter_verified')
        else:yes(d,*METER_FLAGS)
        # Exact additional positive W upper per complete dispatch slot.
        # Site total reduction does NOT prove zero on an individual meter.
        profiles={};src=meter['profiles']
        if not isinstance(src,list) or len(src)!=len(targets):raise ValueError('all options need one profile on every billed boundary')
        for x in src:
            key=(x['stream'],ident(x['option_id'],'option ID'))
            if key not in targets or key in profiles:raise ValueError('unknown or duplicate meter profile')
            for k in ('meter_boundary_id','reference_baseline_id','source_mode','capacity_reservation_epoch_id'):
                if x[k]!=d[k]:raise ValueError('separate meter profile scope mismatch: '+k)
            if integer(x['start_s'],'profile start')!=f['start'] or integer(x['slot_s'],'slot length',1)!=f['dt'] or integer(x['certified_at_s'],'profile issue')>c['observed_at_s'] or integer(x['valid_through_s'],'profile validity')<f['rec']:raise ValueError('profile time grid or validity mismatch')
            unique_ref(x['profile_evidence_id']);yes(x,*PROFILE_FLAGS)
            w=_watts(x['gross_positive_increment_upper_w'],L,'positive meter increment upper W')
            profiles[key]=w
            sums[key]=[x+y for x,y in zip(sums[key],w)]
        if set(profiles)!=set(targets):raise ValueError('complete option profiles required')
        w=[profiles['compute',x['id']] for x in a]+[profiles['flex',x['option_id']] for x in b]
        # Independent feeder safety is gross positive load, not a net
        # arithmetic headroom borrowed from another feeder or DR.
        safety=meter['feeder_safety'];unique_ref(safety['certified_headroom_evidence_id'])
        for k in ('meter_boundary_id','reference_baseline_id','source_mode','capacity_reservation_epoch_id'):
            if safety[k]!=d[k]:raise ValueError('feeder safety scope mismatch: '+k)
        if safety['start_s']!=f['start'] or safety['slot_s']!=f['dt'] or integer(safety['certified_at_s'],'headroom issuance')>c['observed_at_s'] or integer(safety['valid_through_s'],'headroom validity')<f['rec']:raise ValueError('feeder headroom grid or validity mismatch')
        yes(safety,'independent_feeder_electrical_envelope_includes_existing_load_and_commitments_verified',
            'reserved_positive_increment_headroom_includes_all_relevant_protection_and_thermal_limits_verified',
            'headroom_valid_under_joint_actions_without_dr_or_other_feeder_credit_verified')
        room=_watts(safety['certified_positive_increment_headroom_lower_w'],L,'feeder headroom W')
        for i,k in enumerate(room):extra_rows.append(({j:v[i] for j,v in enumerate(w) if v[i]},0,k))
        if not isinstance(meter['baseline_rows'],list):raise ValueError('all component baseline rows required')
        for row in meter['baseline_rows']:unique_ref(row['baseline_interval_evidence_id'])
        prepared=_prepare_component(q,c,d,meter['baseline_rows'],w)
        if modeled:prepared['requires_compiled_ratchet']=True
        prepared.update(billed_component_id=bid,meter_boundary_id=mb,account_id=d['electricity_account_id'],profile_w=w,room_w=room)
        components.append(prepared)
    if comp_seen!=set(expected):raise ValueError('incomplete billed components')
    # This additional conservative check is NOT proof of the physical
    # mapping. It catches an omitted profile that contradicts the supplied
    # site gross bound. Locally positive redistribution can be larger.
    if any(any(x<y for x,y in zip(sums[k],v)) for k,v in targets.items()):raise ValueError('separate meter gross bounds do not cover the supplied site positive profile')
    q.update(components=components,feeder_rows=extra_rows)
    return q

def _exact(q,selected):
    a=q['cp'];b=q['fopts'];nc=len(a);N=nc+len(b)+1
    if len(selected)!=N or any(x not in (0,1) for x in selected):return None
    cs=[v for i,v in enumerate(a) if selected[i]]
    fs=[v for j,v in enumerate(b,nc) if selected[j]]
    ev=selected[-1]
    ex=joint_exact(q,cs,fs,ev)
    if ex is None:return None
    results=[];total=0
    for d in q['components']:
        w=[sum(x[i] for j,x in enumerate(d['profile_w']) if selected[j]) for i in range(len(d['room_w']))]
        if any(x>y for x,y in zip(w,d['room_w'])):return None
        dx=demand_cost(d,selected)
        dx.update(billed_component_id=d['billed_component_id'],meter_boundary_id=d['meter_boundary_id'],
                  electricity_account_id=d['account_id'],gross_positive_increment_upper_w_by_dispatch_slot=w,
                  certified_feeder_headroom_lower_w_by_dispatch_slot=d['room_w'])
        dx['meter_increment_upper_w_by_remaining_window']=dx.pop('whole_site_incremental_import_upper_w_by_remaining_window')
        results.append(dx);total+=dx['shared_demand_charge_increment_upper_minor']
    before=ex['combined_conditional_net_minor'];after=before-total
    if after<q['min_total']:return None
    ex.update(combined_before_separate_demand_cost_minor=before,combined_conditional_net_minor=after,
              separate_demand_charge_increment_upper_minor=total,separate_demand_components=results)
    return cs,fs,ev,ex

def solve(q,fixed_event=None,objective_mode='combined',max_seconds=15.):
    if q.get('status')=='not_available':return q
    if fixed_event not in (None,0,1):raise ValueError('invalid fixed event')
    model=_form_components(q,q['components'],fixed_event,objective_mode,q['feeder_rows'])
    if isinstance(model,dict):return model
    A,lo,hi,obj,ub,Cs,K=model;N=len(q['cp'])+len(q['fopts'])+1
    r=milp(-obj,integrality=np.ones(len(obj)),bounds=Bounds(np.zeros(len(obj)),ub),
           constraints=LinearConstraint(A,lo,hi),options={'mip_rel_gap':0.,'time_limit':float(max_seconds)})
    if not r.success or r.status!=0:return _fail('optimal bounded separate demand portfolio not established',solver_status=int(r.status))
    x=np.rint(r.x)
    if np.max(np.abs(x-r.x))>1e-6 or np.any(x<0) or np.any(x>ub) or not _integer_matrix_valid(A,lo,hi,x):return _fail('integer separate demand matrix validation failed')
    v=_exact(q,[int(k) for k in x[:N]])
    if v is None:return _fail('independent exact physical/monetary feasibility failed')
    cs,fs,ev,ex=v
    if any(int(x[C])!=dx['shared_demand_charge_increment_upper_minor'] for C,dx in zip(Cs,ex['separate_demand_components'])):
        return _fail('independent per-meter rounded charge verification failed')
    exact=ex['combined_conditional_net_minor']
    if objective_mode=='compute_priority':exact+=K*ex['compute_net_minor']
    elif objective_mode=='flex_priority':exact+=K*ex['flex_conditional_net_minor']
    if not np.isfinite(r.fun) or not np.isfinite(r.mip_dual_bound) or abs(float(r.fun)+exact)>.25 or abs(float(r.mip_dual_bound)+exact)>.25 or not np.isfinite(r.mip_gap) or r.mip_gap>1e-9:return _fail('integer objective/bound mismatch')
    ans=_answer(q,cs,fs,ev,ex,objective_mode)
    ans.update(status='conditional_joint_separate_demand_plan_only',scope=__doc__,
        billed_component_count=len(Cs),compute_and_flex_subtotals_before_shared_demand_not_separately_attributed=True,
        independent_component_sum_is_conservative_not_joint_corner_claim=True,can_trade_or_actuate=False)
    return ans

def evaluate(c,compute,flex,compute_meter,billing,meters):
    return solve(build(c,compute,flex,compute_meter,billing,meters))

def required_source_evidence(p):
    required=_required_joint_source_evidence(p)
    def add(role,v):
        k=ident(v,'source evidence ID')
        if k in required and required[k]!=role:raise ValueError('evidence ID reused across incompatible planning source roles')
        required[k]=role
    for k,role in BILL_IDS.items():add(role,p['billing'][k])
    for m in p['meters']:
        add('demand_tariff',m['authority_component_rule_evidence_id'])
        for k,role in zip(METER_IDS,METER_ROLES):add(role,m['demand'][k])
        add('shared_safety_inventory',m['feeder_safety']['certified_headroom_evidence_id'])
        for x in m['profiles']:add('site_import_profile',x['profile_evidence_id'])
        for x in m['baseline_rows']:add('baseline_envelope',x['baseline_interval_evidence_id'])
    return required

def signed_source_index_review(p,manifest):
    return _source_index_review(required_source_evidence(p),p.get('demand_evidence_index'),manifest)
