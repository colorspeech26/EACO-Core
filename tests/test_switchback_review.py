import copy,unittest
from decimal import Decimal as D
from eaco.switchback_review import evaluate,assignment_hash
def fixture():
    c=dict(source_mode='synthetic_fixture',currency='CNY',accounting_basis='tax_exclusive',site_id='s',asset_config_id='a',meter_boundary_id='m',service_contract_id='sc',electricity_account_id='ec',independent_review_id='rev',preregistered_design_evidence_id='plan',randomized_assignment_evidence_id='assign',complete_observed_block_cost_attribution_evidence_id='cost',assignment_independent_randomized_within_pairs_verified=True,preregistered_design_before_all_blocks_verified=True,all_planned_pairs_included_no_optional_stopping_verified=True,stable_asset_service_contract_and_meter_boundary_verified=True,complete_cost_components_exclusive_and_not_recounted_verified=True,washout_and_no_carryover_verified=True,offered_work_strata_and_quality_contract_fixed_verified=True,offered_cohort_preassigned_and_not_postselected_verified=True,primary_metric='realized_incremental_contribution_per_equal_duration_block',block_duration_s=100,minimum_washout_s=20,minimum_observed_mean_contribution_increment='0.5',preregistered_one_sided_alpha='0.05',preregistered_monte_carlo_seed=77)
    plan=[];pairs=[]
    for j in range(8):
        arms=('control','candidate') if j%2==0 else ('candidate','control')
        plan.append(dict(pair_id=f'p{j}',first_arm=arms[0],first_start_s=j*240,second_start_s=j*240+120))
        bs=[]
        for i,arm in enumerate(arms):
            key=f'b{j}-{i}';lo=j*240+i*120
            b={k:c[k] for k in ('site_id','asset_config_id','meter_boundary_id','service_contract_id','electricity_account_id','currency','accounting_basis','source_mode')}
            b.update(start_s=lo,end_s=lo+100,block_id=key,arm=arm,unique_meter_record_evidence_id='meter-'+key,unique_financial_attribution_record_id='money-'+key,unique_outcome_ledger_record_id='work-'+key,independent_safety_log_id='safety-'+key,carryover_boundary_state_evidence_id='carry-'+key,reconciled_actual_bill_evidence_id='bill-'+key,all_offered_outcomes_accounted_verified=True,actual_customer_work_quality_and_deadline_verified=True,actual_cost_and_revenue_attribution_exclusive_verified=True,actual_customer_revenue_and_bill_reconciliation_verified=True,carryover_boundary_state_matched_verified=True,independent_thermal_safety_pass=True,independent_electrical_safety_pass=True,equipment_action_budget_pass=True,primary_customer_sla_pass=True,primary_availability_and_no_unapproved_drop_pass=True,actual_electricity_bill_allocated_nonoverlap='1' if arm=='candidate' else '2',actual_other_variable_cost='1',actual_customer_penalties_and_credit='0',actual_recognized_customer_revenue='5',actual_facility_kwh='4',actual_it_kwh='3')
            b['strata']=[dict(service_class='train',quality_contract_id='q',work_unit='steps',unique_customer_outcome_attribution_id='out-'+key,offered_work='100',accepted_on_time_work='100',failed_late_or_cancelled_work='0',rejected_work='0',unresolved_work='0',role='primary',accepted_quality_verified=True,customer_optional_rejection_permission_verified=False)]
            bs.append(b)
        pairs.append(dict(pair_id=f'p{j}',first=bs[0],second=bs[1]))
    c['preregistered_pairs']=plan;c['preregistered_assignment_sha256']=assignment_hash(plan)
    return c,pairs
class TrialTests(unittest.TestCase):
    def test_exact_signflip(self):
        z=evaluate(*fixture());self.assertEqual(z['mean_observed_contribution_increment'],D('1'));self.assertEqual(z['p_one_sided_sharp_zero_effect_null'],1/256);self.assertTrue(z['observed_effect_and_preregistered_statistical_gate_pass']);self.assertFalse(z['commercial_verified']);self.assertFalse(z['qualified_for_independent_field_review'])
    def test_unsafe_control(self):
        c,p=fixture();p[0]['first']['independent_thermal_safety_pass']=False;self.assertEqual(evaluate(c,p)['status'],'not_qualified')
    def test_missing_pair(self):
        c,p=fixture();p.pop();self.assertRaises(ValueError,evaluate,c,p)
    def test_duplicate_cost_record(self):
        c,p=fixture();p[1]['first']['unique_financial_attribution_record_id']=p[0]['first']['unique_financial_attribution_record_id'];self.assertRaises(ValueError,evaluate,c,p)
    def test_late_primary(self):
        c,p=fixture();s=p[0]['first']['strata'][0];s['accepted_on_time_work']='99';s['failed_late_or_cancelled_work']='1';self.assertEqual(evaluate(c,p)['status'],'not_qualified')
    def test_unequal_offered_work(self):
        c,p=fixture();s=p[0]['first']['strata'][0];s['offered_work']='99';s['accepted_on_time_work']='99';self.assertRaises(ValueError,evaluate,c,p)
    def test_assignment_hash(self):
        c,p=fixture();c['preregistered_pairs'][0]['first_arm']='candidate';self.assertRaises(ValueError,evaluate,c,p)
    def test_planned_time_mismatch(self):
        c,p=fixture();p[0]['first']['start_s']=1;p[0]['first']['end_s']=101;self.assertRaises(ValueError,evaluate,c,p)
    def test_actual_assignment_mismatch(self):
        c,p=fixture();p[0]['first']['arm']='candidate';p[0]['second']['arm']='control';self.assertRaises(ValueError,evaluate,c,p)
    def test_weak_observed_effect(self):
        c,p=fixture();c['minimum_observed_mean_contribution_increment']='2';self.assertFalse(evaluate(c,p)['observed_effect_and_preregistered_statistical_gate_pass'])
    def test_nonrandomized(self):
        c,p=fixture();c['assignment_independent_randomized_within_pairs_verified']=False;self.assertRaises(ValueError,evaluate,c,p)
    def test_postselected_offered_mix(self):
        c,p=fixture();c['offered_cohort_preassigned_and_not_postselected_verified']=False;self.assertRaises(ValueError,evaluate,c,p)
if __name__=='__main__':unittest.main()
