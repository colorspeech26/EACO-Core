import unittest
from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal as D
from eaco.flex_offer import propose
def ts(s):return int(datetime.fromisoformat(s).replace(tzinfo=ZoneInfo('Asia/Shanghai')).timestamp())
def fixture():
    c=dict(source_mode='synthetic_fixture',currency='CNY',rule_id='苏发改规发〔2026〕1号',mode='direct',contract_id='a',event_id='e',meter_boundary_id='m',asset_config_id='x',authority_baseline_id='baseline',award_agreement_id='award',independent_joint_envelope_id='env',inventory_id='inventory',commitment_ledger_id='ledger',cost_basis_evidence_id='costbasis',independent_review_id='review',observed_at_s=ts('2026-07-14T12:50'),start_s=ts('2026-07-14T13:00'),end_s=ts('2026-07-14T13:30'),recovery_end_s=ts('2026-07-14T14:00'),interval_s=900,declared_kw='100',actual_awarded_cny_per_kwh='3',minimum_incremental_contribution_cny='0',is_first_2026_declaration=True,joint_meter_reduction_upper_limit_kw=['160','160'],joint_rebound_max_extra_kw=['35','35'],approved_physical_resource_ids=['a','b'])
    for k in ['current_contract_and_award_verified','approved_baseline_verified','independent_joint_safety_verified','complete_inventory_verified','complete_commitment_ledger_verified','nonoverlap_and_additivity_verified','cost_components_mutually_exclusive_verified','no_deliberate_baseline_raising','customer_primary_priority_verified']:c[k]=True
    def opt(id,red,reb,cost):
      o=dict(option_id=id,source_mode='synthetic_fixture',profile_evidence_id='p',deadline_evidence_id='d',cost_evidence_id='c',recovery_evidence_id='r',meter_response_evidence_id='meter',certified_at_s=c['observed_at_s']-10,valid_through_s=c['recovery_end_s'],meter_reduction_lower_kw=red,meter_reduction_upper_kw=list(red),rebound_extra_upper_kw=reb,incremental_electricity_bill_upper_cny=cost,customer_contribution_loss_upper_cny='0',other_variable_and_execution_cost_upper_cny='0')
      for k in ('same_accepted_work_and_deadline_verified','independent_cooling_electrical_safety_verified','meter_response_and_recovery_bound_verified','cost_upper_verified','action_budget_verified'):o[k]=True
      return o
    gs=[dict(group_id='g1',physical_resource_ids=['a'],meter_boundary_id='m',asset_config_id='x',options=[opt('cheap',['80','20'],['10','10'],'20'),opt('smooth',['60','60'],['15','15'],'25')]),dict(group_id='g2',physical_resource_ids=['b'],meter_boundary_id='m',asset_config_id='x',options=[opt('complement',['20','80'],['15','15'],'30'),opt('big',['90','90'],['25','25'],'60')])]
    return c,gs,[]
class OfferTests(unittest.TestCase):
    def test_complementary_interval_profiles(self):
        c,g,l=fixture();z=propose(c,g,l)
        self.assertEqual(z['status'],'candidate_for_offline_review');self.assertEqual(z['selected_options'],['cheap','complement']);self.assertEqual(z['conditional_net_lower_cny_not_realized'],D(100));self.assertFalse(z['qualified_for_independent_review'])
    def test_average_not_enough(self):
        c,g,l=fixture();g[1]['options'][0]['meter_reduction_lower_kw']=['80','20'];g[1]['options'][0]['meter_reduction_upper_kw']=['80','20'];g[1]['options'].pop()
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_rebound_not_ignored(self):
        c,g,l=fixture();c['joint_rebound_max_extra_kw']=['20','20']
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_dont_resell_reserved_capacity(self):
        c,g,l=fixture();l.append(dict(commitment_id='other',authority_evidence_id='auth',authority_status_verified=True,start_s=c['start_s'],recovery_end_s=c['recovery_end_s'],physical_resource_ids=['a'],status='accepted'))
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_profit_gate(self):
        c,g,l=fixture();c['minimum_incremental_contribution_cny']='101'
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_expired_or_unsafe(self):
        c,g,l=fixture();g[0]['options'][0]['valid_through_s']=c['end_s'];g[0]['options'][1]['independent_cooling_electrical_safety_verified']=False
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_overlapping_resource(self):
        c,g,l=fixture();g[1]['physical_resource_ids']=['a']
        with self.assertRaisesRegex(ValueError,'overlapping'):propose(c,g,l)
    def test_strict_joint_cap(self):
        c,g,l=fixture();c['joint_meter_reduction_upper_limit_kw']=['99','160']
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_actual_upper_bound_not_ignored(self):
        c,g,l=fixture();g[0]['options'][0]['meter_reduction_upper_kw']=['150','150'];g[0]['options'][1]['meter_reduction_upper_kw']=['150','150']
        self.assertEqual(propose(c,g,l)['status'],'not_available')
    def test_no_baseline_raising(self):
        c,g,l=fixture();c['no_deliberate_baseline_raising']=False
        self.assertEqual(propose(c,g,l)['status'],'not_available')
if __name__=='__main__':unittest.main()
