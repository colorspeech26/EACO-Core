import copy,json,unittest
from pathlib import Path
from decimal import Decimal as D
from eaco.standby_lease_review import evaluate
ROOT=Path(__file__).resolve().parents[1]
def fixture():
    x=json.loads((ROOT/'pilot/capacity_evidence.fixture.json').read_text())
    c=x['contract'];hosts=x['hosts'];dev=x['devices']
    c.update(currency='CNY',accounting_basis='tax_exclusive',meter_boundary_id='meter',source_lease_policy_id='lease-policy',primary_service_contract_id='primary',secondary_service_contract_id='secondary',owner_grant_independent_verification_id='grant-v',independent_restore_profile_evidence_id='restore-p',primary_capacity_hard_bound_evidence_id='primary-bound',complete_transition_cost_boundary_id='cost-v',lease_owner_authority_verified=True,primary_noninterruption_and_no_recall_contract_verified=True,complete_inventory_and_overlapping_commitments_verified=True,independent_setup_restore_and_action_budget_verified=True,secondary_work_delivery_profile_verified=True,retained_primary_capacity_jointly_certified_verified=True,independent_full_sequence_electrical_thermal_envelope_verified=True,complete_incremental_costs_and_penalty_bound_verified=True,primary_work_rate_unit='accepted_requests/s',primary_quality_contract_id='SLA-X',primary_hard_bound_interval_s=25,minimum_conditional_contribution='0')
    commits=[dict(commitment_record_id='protected',inventory_id='i',capacity_reservation_epoch_id='epoch',kind='standby_protected',start_s=0,end_s=300,physical_gpu_ids=['g0','g1'])]
    lease=dict(source_mode='synthetic_fixture',inventory_id='i',capacity_reservation_epoch_id='epoch',currency='CNY',accounting_basis='tax_exclusive',owner_grant_evidence_id='grant',protected_commitment_record_id='protected',independent_physical_device_lease_evidence_id='lease-v',application_restart_and_ready_profile_id='app-v',primary_and_secondary_order_lineage_id='order-line',secondary_revenue_contract_evidence_id='rev-v',owner_lease_terms_evidence_id='terms-v',independent_transition_power_thermal_certificate_id='thermal-v',permission_mode='fixed_no_recall_interval',owner_permission_start_s=100,owner_permission_exclusive_end_s=200,restore_profile_certified_at_s=0,restore_profile_valid_through_s=200,secondary_work_start_s=120,secondary_work_end_s=160,release_and_secondary_setup_s_upper=20,secondary_cleanup_s_upper=10,primary_model_restore_and_warmup_s_upper=20,primary_readiness_verification_s_upper=5,secondary_noninterruptible_completion_verified=True,no_service_work_duplicated_verified=True,primary_restore_and_ready_full_sequence_verified=True,customer_work_and_latency_quality_verified=True,complete_cost_upper_verified=True,secondary_required_accepted_work='100',secondary_accepted_work_lower='100',secondary_work_unit='accepted_images',secondary_quality_contract_id='q-image',physical_gpu_ids=['g0','g1'],retained_primary_physical_gpu_ids=['g2','g3'],retained_primary_commitment_record_ids=[],secondary_conditional_revenue_lower='7',electricity_and_demand_cost_upper='2',secondary_variable_cost_upper='1',release_and_restore_cost_upper='1',primary_contribution_and_penalty_loss_upper='0.5',other_verified_incremental_cost_upper='0.1')
    rows=[dict(timestamp_s=t,primary_work_rate_unit='accepted_requests/s',primary_quality_contract_id='SLA-X',source_mode='synthetic_fixture',inventory_id='i',capacity_reservation_epoch_id='epoch',hard_demand_bound_evidence_id='demand',retained_capacity_bound_evidence_id='retained',contractual_hard_demand_upper_verified=True,retained_capacity_lower_verified=True,retained_capacity_does_not_depend_on_leased_gpu_verified=True,independent_latency_quality_and_safety_verified=True,primary_contractual_demand_upper='3',retained_primary_accepted_capacity_lower='4',contractual_zero_primary_obligation_verified=False) for t in (100,125,150,175)]
    return [c,hosts,dev,commits,lease,rows]
class LeaseTests(unittest.TestCase):
    def test_valid(self):
        f=fixture();previous=copy.deepcopy(f[3]);z=evaluate(*f)
        self.assertEqual(z['status'],'conditional_single_standby_lease_review_only');self.assertEqual(z['restoration_time_slack_s'],5);self.assertEqual(z['conditional_net_lower_not_realized'],D('2.4'));self.assertEqual(f[3],previous);self.assertFalse(z['commercial_verified'])
    def test_no_recall(self):
        f=fixture();f[4]['permission_mode']='spot_recallable';self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_late_restore(self):
        f=fixture();f[4]['primary_model_restore_and_warmup_s_upper']=26;self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_missing_primary_interval(self):
        f=fixture();f[5].pop();self.assertRaises(ValueError,evaluate,*f)
    def test_unknown_zero_qps(self):
        f=fixture();f[5][0]['primary_contractual_demand_upper']='0';self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_demand_upper(self):
        f=fixture();f[5][0]['primary_contractual_demand_upper']='4.1';self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_no_retained_capacity(self):
        f=fixture();f[4]['retained_primary_physical_gpu_ids']=[];self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_overlap_retained(self):
        f=fixture();f[4]['retained_primary_physical_gpu_ids']=['g0','g2'];self.assertRaises(ValueError,evaluate,*f)
    def test_other_commitment(self):
        f=fixture();f[3].append(dict(commitment_record_id='maintenance',inventory_id='i',capacity_reservation_epoch_id='epoch',kind='maintenance',start_s=150,end_s=151,physical_gpu_ids=['g0']));self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_retained_maintenance(self):
        f=fixture();f[3].append(dict(commitment_record_id='maintenance',inventory_id='i',capacity_reservation_epoch_id='epoch',kind='maintenance',start_s=150,end_s=151,physical_gpu_ids=['g2']));self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_retained_running_requires_explicit_map(self):
        f=fixture();f[3].append(dict(commitment_record_id='running-primary',inventory_id='i',capacity_reservation_epoch_id='epoch',kind='running',start_s=0,end_s=300,physical_gpu_ids=['g2']));self.assertEqual(evaluate(*f)['status'],'not_available');f[4]['retained_primary_commitment_record_ids']=['running-primary'];self.assertEqual(evaluate(*f)['status'],'conditional_single_standby_lease_review_only')
    def test_insufficient_contribution(self):
        f=fixture();f[4]['release_and_restore_cost_upper']='5';self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_safety_veto(self):
        f=fixture();f[1][0]['independent_safety_supervisor_permits']=False;self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_owner_invalid(self):
        f=fixture();f[0]['lease_owner_authority_verified']=False;self.assertRaises(ValueError,evaluate,*f)
    def test_wrong_lease_boundary(self):
        f=fixture();f[4]['owner_permission_exclusive_end_s']=199;self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_epoch_conflict(self):
        f=fixture();f[4]['capacity_reservation_epoch_id']='other';self.assertRaises(ValueError,evaluate,*f)
    def test_no_target(self):
        f=fixture();f[3].clear();self.assertRaises(ValueError,evaluate,*f)
if __name__=='__main__':unittest.main()
