"""Private actual account statement / separately billed demand-line audit.
Same legal electricity account (multiple confirmed billed meter boundaries
within its complete statements); multiple legal accounts are deliberately
not supported by this adapter. Site safety/IT meter is never substituted
for actual utility import meter. All amounts actual finalized source
statement lines, not prospective estimates. No payment, trade or control.
"""
from .field_operations import ident,integer
from .capacity_evidence import yes
from .demand_charge_scope import review

CONTRACT_ROLES={
    'complete_separate_authority_billed_component_crosswalk_evidence_id':'allocation_policy',
    'complete_account_statement_scope_evidence_id':'statement_export',
    'site_meter_to_independent_utility_import_boundaries_evidence_id':'meter_export',
    'independent_separate_billing_review_evidence_id':'reconciliation_review'}
COMPONENT_CONTRACT_ROLES={
    'contract_rate_evidence_id':'allocation_policy',
    'official_demand_quantity_evidence_id':'statement_export',
    'utility_import_meter_evidence_id':'meter_export',
    'independent_demand_rule_review_evidence_id':'reconciliation_review'}
SCOPE=('site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id',
    'meter_boundary_id','electricity_account_id','currency','accounting_basis','source_mode',
    'period_start_s','period_end_s','review_as_of_s')

def prepare(lc,billing,components,blocks,site_rows=()):
    if billing['schema']!='eaco-realized-separate-demand-v1' or billing['billing_method']!='same_account_separate_authority_demand_lines_summed':raise ValueError('explicit same-account separate demand invoice method required')
    for k in SCOPE:
        if billing[k]!=lc[k]:raise ValueError('separate demand billing ledger scope mismatch: '+k)
    for k in CONTRACT_ROLES:ident(billing[k],k)
    yes(billing,'actual_same_legal_electricity_account_complete_statement_scope_verified',
        'all_authority_billed_demand_components_complete_nonoverlapping_verified',
        'no_standby_max_or_shared_netting_rule_in_this_adapter_verified',
        'meter_line_identity_and_actual_utility_import_crosswalk_independently_verified',
        'no_unaccounted_cross_period_or_other_capacity_fee_verified')
    if not isinstance(components,list) or not 2<=len(components)<=32:raise ValueError('bounded independently billed demand components')
    expected=billing['billed_component_ids']
    if not isinstance(expected,list) or len(expected)!=len(components) or len(set(expected))!=len(expected):raise ValueError('complete distinct authority billed component list')
    seen=set();boundaries=set();lines={};refs={r[k] for r in site_rows for k in ('meter_record_id','utility_import_meter_record_id') if k in r};windows=0
    def unique(k,label):
        k=ident(k,label)
        if k in refs:raise ValueError('duplicate independent billed meter record/evidence')
        refs.add(k)
    for m in components:
        bid=ident(m['billed_component_id'],'billed component');c=m['contract'];mb=ident(c['meter_boundary_id'],'utility billed boundary')
        if bid not in expected or bid in seen or mb in boundaries or mb==lc['meter_boundary_id']:raise ValueError('unknown, duplicate or aggregate utility billed boundary')
        seen.add(bid);boundaries.add(mb)
        line=ident(m['statement_line_id'],'actual demand line');doc=ident(m['statement_document_id'],'actual utility statement')
        statement_id=ident(m['statement_evidence_id'],'actual utility statement source')
        if line in lines:raise ValueError('duplicate statement demand line')
        unique(m['authority_component_rule_evidence_id'],'separate authority line identity')
        yes(m,'actual_demand_line_maps_to_this_single_authority_meter_verified','independent_no_duplicate_quantity_verified')
        for k in SCOPE:
            if k=='meter_boundary_id':continue
            if c[k]!=lc[k]:raise ValueError('actual separate billed account/period scope mismatch: '+k)
        if not isinstance(m['meter_rows'],list):raise ValueError('complete meter records required')
        windows+=len(m['meter_rows'])
        if windows>500000:raise ValueError('bounded complete private separate meter exports')
        for k in COMPONENT_CONTRACT_ROLES:unique(c[k],k)
        for r in m['meter_rows']:unique(r['utility_import_meter_record_id'],'utility meter record ID')
        x=review(c,m['meter_rows'],blocks)
        lines[line]={'statement_document_id':doc,'statement_evidence_id':statement_id,
            'billed_component_id':bid,'meter_boundary_id':mb,'review':x}
    if seen!=set(expected):raise ValueError('missing confirmed utility demand component')
    return lines

def line_review(mapping,doc,line):
    lid=line['line_id'];m=mapping.get(lid)
    if m is None:raise ValueError('actual demand line not in complete confirmed meter mapping')
    if doc['document_id']!=m['statement_document_id'] or doc['statement_evidence_id']!=m['statement_evidence_id']:raise ValueError('actual utility statement document/source binding mismatch')
    if line['billed_component_id']!=m['billed_component_id'] or line['actual_utility_meter_boundary_id']!=m['meter_boundary_id']:raise ValueError('actual statement line billed component/boundary mismatch')
    if line['signed_minor']!=m['review']['authority_final_demand_charge_minor']:raise ValueError('actual demand invoice amount inconsistent with separately measured complete meter')
    return m['review']

def summary(mapping):
    rows=[dict(statement_line_id=k,statement_document_id=v['statement_document_id'],billed_component_id=v['billed_component_id'],
        meter_boundary_id=v['meter_boundary_id'],**v['review']) for k,v in mapping.items()]
    good=all(x['observed_trial_independent_fixed_floor_or_outside_peak'] for x in rows)
    return dict(status='observed_separate_demand_charges_invariant_to_trial_windows' if good else 'one_or_more_separate_nonadditive_demand_full_period_counterfactual_required',
        billed_component_count=len(rows),separate_meter_reviews=rows,all_components_observed_trial_independent_fixed_floor_or_outside_peak=good,
        authority_final_total_demand_charges_minor=sum(x['authority_final_demand_charge_minor'] for x in rows),
        commercial_verified=False,scope=__doc__)

def add_source_requirements(p,add):
    b=p['separate_demand']
    for k,role in CONTRACT_ROLES.items():add(role,b['billing'][k])
    for m in b['components']:
        add('statement_export',m['authority_component_rule_evidence_id'])
        add('statement_export',m['statement_evidence_id']);add('statement_export',m['statement_line_id'])
        for k,role in COMPONENT_CONTRACT_ROLES.items():add(role,m['contract'][k])
        for r in m['meter_rows']:add('meter_export',r['utility_import_meter_record_id'])
    for doc in p['documents']:
        if doc['category']=='electricity':add('statement_export',doc['actual_statement_scope_mapping_evidence_id'])
