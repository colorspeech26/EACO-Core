import copy,json,unittest
from fractions import Fraction as F
from pathlib import Path
from eaco.planning_economics import review,matches
ROOT=Path(__file__).resolve().parents[1]
def fixture():return json.loads((ROOT/'pilot/planning_economics.fixture.json').read_text())
class PlanningEconomicsTests(unittest.TestCase):
    def test_exact_conditional_revenue_never_commercial(self):
        x=review(fixture());self.assertEqual(x['status'],'conditional_planning_only')
        self.assertTrue(x['period_diagnostics'][0]['declared_rate_matches_reported'])
        self.assertTrue(x['table_checks'][0]['compatible_under_rounding'])
        self.assertFalse(x['commercial_verified']);self.assertFalse(x['irr_verified']);self.assertFalse(x['actual_profit_verified'])
    def test_invented_conflict_blocks_declared_rate_and_total(self):
        x=review(json.loads((ROOT/'pilot/planning_economics_conflict.fixture.json').read_text()))
        p=x['period_diagnostics'];self.assertEqual(len(p),2)
        self.assertFalse(any(z['declared_rate_matches_reported'] for z in p))
        self.assertTrue(all(z['conditional_dimension_diagnostics']['kw_month']['rounding_compatible'] for z in p))
        self.assertEqual(p[1]['conditional_dimension_diagnostics']['kw_month']['implied_utilization_bp'],{'numerator':7500,'denominator':1})
        self.assertEqual(x['table_checks'][1]['row_sum_minus_total_minor'],780900)
        self.assertTrue(x['table_checks'][1]['difference_equals_construction_period_revenue'])
        self.assertEqual(x['status'],'ruled_out_under_declared_assumptions')
        self.assertIsNone(p[0]['conditional_modelled_energy_cost_minor'])
    def test_rounding_half_boundaries(self):
        self.assertTrue(matches(10000,F(1),1,6100,100,6050,1)['rounding_compatible'])
        self.assertFalse(matches(10000,F(1),1,6100,100,6151,1)['rounding_compatible'])
        self.assertTrue(matches(10000,F(1),1,10000,100,10000,1)['rounding_compatible'])
        self.assertFalse(matches(100000,F(1),1,9600,800,100001,1)['rounding_compatible'])
    def test_alternative_never_overrides_declared(self):
        x=fixture();x['periods'][0]['reported_revenue_minor']=624720
        r=review(x);self.assertFalse(r['period_diagnostics'][0]['declared_rate_matches_reported'])
        self.assertTrue(r['period_diagnostics'][0]['conditional_dimension_diagnostics']['kw_month']['rounding_compatible'])
        self.assertEqual(r['declared_rate_unit'],'rack_month')
    def test_occupancy_is_not_power_load(self):
        x=fixture();x['periods'][0]['utilization_kind']='operating_power_load'
        r=review(x);self.assertFalse(r['period_diagnostics'][0]['utilization_kind_matches_declared_unit']);self.assertFalse(r['field_verified'])
    def test_energy_cost_floor_and_unknown(self):
        x=fixture();x['periods'][0]['reported_power_cost_minor']=0
        self.assertEqual(review(x)['period_diagnostics'][0]['power_cost_status'],'reported_power_cost_below_modelled_energy_floor')
        x['periods'][0]['forecast_energy_kwh']=None;x['periods'][0]['forecast_energy_price_minor_per_kwh']=None
        x['electricity']={'payer':'unknown','cost_scope':'same_planning_entity','source_id':None}
        self.assertIsNone(review(x)['period_diagnostics'][0]['conditional_modelled_energy_cost_minor'])
    def test_component_scope_not_pooled(self):
        x=fixture();x['component']['other_it_w']+=1
        self.assertIn('ai_component_and_other_scope_do_not_reconcile_to_total_capacity',[z['reason'] for z in review(x)['contradictions']])
    def test_wrong_mode_rejected(self):
        x=fixture();x['source_mode']='field_metered'
        with self.assertRaises(ValueError):review(x)
    def test_conflicting_period_rows(self):
        x=fixture();x['tables'][0]['period_amounts'][0]['amount_minor']+=100
        self.assertIn('table_row_incompatible_with_period_revenue',[z['reason'] for z in review(x)['contradictions']])
    def test_rounding_not_mask_large_total_mismatch(self):
        x=fixture();x['tables'][0]['displayed_total_minor']-=1000
        self.assertFalse(review(x)['table_checks'][0]['compatible_under_rounding'])
    def test_duplicate_period_and_partial_power_rejected(self):
        x=fixture();x['periods'].append(copy.deepcopy(x['periods'][0]))
        with self.assertRaises(ValueError):review(x)
        x=fixture();x['periods'][0]['forecast_energy_kwh']=None
        with self.assertRaises(ValueError):review(x)
    def test_payer_without_source_rejected(self):
        x=fixture();x['electricity']['source_id']=None
        with self.assertRaises(ValueError):review(x)
if __name__=='__main__':unittest.main()
