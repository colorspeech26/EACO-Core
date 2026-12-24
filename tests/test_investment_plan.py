import json,unittest
from pathlib import Path
from eaco.investment_plan import review
ROOT=Path(__file__).resolve().parents[1]
def fixture():return json.loads((ROOT/'pilot/investment_plan.fixture.json').read_text())
class InvestmentPlanTests(unittest.TestCase):
    def test_generic_plan_exact_count_and_no_commercial_claim(self):
        x=fixture();v=review(x);self.assertEqual(v['status'],'conditional_reference_plan_only')
        for c in x['classes']:
            self.assertEqual(sum(p['rack_count']*p['servers_per_rack'].get(c['class_id'],0) for p in v['rack_pattern_certificate']),c['count'])
        self.assertFalse(v['commercial_verified']);self.assertFalse(v['production_control_authorized'])
        self.assertTrue(v['height_constraint_enforced'])
    def test_synthetic_reference_no_false_joint_pass(self):
        x=fixture();x['network']['leaf_count_per_plane']=[1,1]
        x['network']['leaf_ports_per_switch']=2
        x['site_it']['other_nonrack_budget_w']=None
        v=review(x)
        self.assertEqual(v['minimum_reference_racks'],3)
        self.assertTrue(v['reference_rack_count_gate'])
        self.assertFalse(v['necessary_leaf_port_gate'])
        self.assertEqual(v['minimum_leaf_switches_per_plane_necessary'],3)
        self.assertEqual(v['reference_accelerators'],21)
        self.assertIsNone(v['site_it_budget_gate'])
        self.assertEqual(v['status'],'ruled_out_under_declared_assumptions')
    def test_per_plane_not_pooled(self):
        x=fixture();x['network'].update(leaf_count_per_plane=[1,20],leaf_ports_per_switch=3,reserved_uplink_ports=1)
        v=review(x);self.assertEqual(v['network_rack_necessary_upper'],2)
        self.assertFalse(v['necessary_leaf_port_gate'])
    def test_site_other_budget_missing_not_zero(self):
        x=fixture();x['site_it']['other_nonrack_budget_w']=None
        v=review(x);self.assertIsNone(v['site_it_budget_gate'])
        self.assertIn('other_nonrack_site_it_budget_unknown',v['unverified_gates'])
    def test_site_budget_not_double_counted(self):
        x=fixture();v=review(x)
        self.assertEqual(v['servers_and_reserved_active_rack_budget_w'],v['reference_server_power_w']+v['minimum_reference_racks']*x['rack']['reserve_w'])
        x['site_it']['limit_w']=v['servers_and_reserved_active_rack_budget_w']+x['site_it']['other_nonrack_budget_w']-1
        self.assertFalse(review(x)['site_it_budget_gate'])
    def test_refuses_false_field(self):
        x=fixture();x['source_mode']='field_metered'
        with self.assertRaises(ValueError):review(x)
    def test_partial_u_must_not_silently_drop(self):
        x=fixture();x['classes'][0]['height_u']=None
        with self.assertRaises(ValueError):review(x)
    def test_duplicate_groups_rejected(self):
        x=fixture();x['rack']['groups']=[['alpha','beta'],['beta']]
        with self.assertRaises(ValueError):review(x)
    def test_impossible_per_rack(self):
        x=fixture();x['rack']['capacity_w']=500;x['rack']['reserve_w']=0
        self.assertEqual(review(x)['status'],'ruled_out_under_declared_assumptions')
    def test_groups_and_u_integer_constraint(self):
        x=fixture();x['rack']['usable_u']=3
        v=review(x);self.assertEqual(v['minimum_reference_racks'],8);self.assertFalse(v['reference_rack_count_gate'])
    def test_pattern_budget_not_false_infeasible(self):
        x=fixture()
        for c in x['classes']:c['count']=9000;c['reference_w']=1;c['height_u']=None
        x['rack']['usable_u']=None
        self.assertEqual(review(x)['status'],'not_proven')
if __name__=='__main__':unittest.main()
