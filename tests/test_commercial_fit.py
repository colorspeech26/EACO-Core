import copy,itertools,json,random,unittest
from pathlib import Path
from eaco.commercial_fit import evaluate,contract
def fixture():
    return json.loads(Path('pilot/commercial_fit_ruled_out.fixture.json').read_text())
class CommercialFitTests(unittest.TestCase):
    def test_ceiling_excludes_and_above_only_not_excluded(self):
        p=fixture();x=evaluate(p)
        self.assertEqual(x['conditional_net_increment_upper_minor'],3600)
        self.assertEqual(x['incremental_gross_receipt_upper_minor'],4800)
        self.assertEqual(x['target_shortfall_minor'],1400)
        self.assertFalse(x['target_not_ruled_out'])
        p['contract']['minimum_net_increment_minor']=3600
        y=evaluate(p);self.assertEqual(y['status'],'not_ruled_out_not_verified')
        self.assertFalse(y['commercial_verified']);self.assertFalse(y['pilot_authorized'])
    def test_reference_line_each_statement_reconciles(self):
        p=fixture();p['rows']['baseline'][0]['actual_reference_cost_minor']+=1
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['contract']['reference_statements'][0]['actual_net_cost_minor']+=1
        with self.assertRaises(ValueError):evaluate(p)
    def test_historical_not_future_bound(self):
        p=fixture();r=p['rows']['baseline'][1];r['removable_cost_upper_minor']=25000
        # Independently supplied same-scope future counterfactual upper
        # 27000 need not be historical 22000.
        self.assertEqual(evaluate(p)['removable_cost_upper_minor'],25000)
        r['removable_cost_upper_minor']=27001
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['contract']['complete_future_counterfactual_baseline_cost_upper_envelope_verified']=False
        with self.assertRaises(ValueError):evaluate(p)
    def test_negative_credit_excluded(self):
        p=fixture();r=p['rows']['baseline'][2];r['future_counterfactual_cost_upper_minor']=100;r['removable_cost_upper_minor']=1
        with self.assertRaises(ValueError):evaluate(p)
    def test_price_times_work_rounding_conservative(self):
        p=fixture();r=p['rows']['receipts'][0];r['additional_accepted_work_upper_micro_units']=5;r['contract_upper_price_minor_numerator_per_micro_unit']=1;r['contract_upper_price_denominator']=3
        # ceil(5/3)=2; other exclusive entitlement still 3500.
        x=evaluate(p)
        self.assertEqual(x['receipt_groups'][0]['entitlements'][0]['effective_upper_minor'],2)
        self.assertEqual(x['receipt_groups'][0]['effective_group_upper_minor'],3500)
        r['price_upper_includes_all_applicable_fee_and_rounding_effects_verified']=False
        with self.assertRaises(ValueError):evaluate(p)
    def test_duplicate_economic_key_source_entitlement_capacity(self):
        for kind in ('economic_component_id','source_record_id'):
            p=fixture();p['rows']['receipts'][0][kind]=p['rows']['baseline'][0][kind]
            with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['rows']['receipts'][1]['entitlement_id']=p['rows']['receipts'][0]['entitlement_id']
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['receipt_groups'][1]['exclusive_capacity_slot_ids'].append('slot-A')
        with self.assertRaises(ValueError):evaluate(p)
    def test_unknown_partial_exclusive_group_refused(self):
        p=fixture();p['receipt_groups'][0]['at_most_one_positive_receipt_possible_verified']=False
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['receipt_groups'][0]['group_includes_all_entitlements_and_joint_upper_valid_for_every_combination_verified']=False
        with self.assertRaises(ValueError):evaluate(p)
    def test_quotes_or_mandatory_optional_cost_refused(self):
        p=fixture();p['rows']['receipts'][0]['actual_contract_rights_not_unaccepted_quote_verified']=False
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['rows']['mandatory'][0]['unavoidable_for_every_covered_trial_candidate_verified']=False
        with self.assertRaises(ValueError):evaluate(p)
    def test_separate_legal_scope_or_time_refused(self):
        p=fixture();p['contract']['reference_statements'][0]['legal_operating_entity_id']='other'
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['contract']['trial_end_s']+=1
        with self.assertRaises(ValueError):evaluate(p)
    def test_no_default_hurdle_and_no_float(self):
        p=fixture();p['contract']['minimum_net_increment_minor']=0
        with self.assertRaises(ValueError):evaluate(p)
        p=fixture();p['rows']['mandatory'][0]['minimum_incremental_cost_minor']=2000.0
        with self.assertRaises(ValueError):evaluate(p)
    def test_empty_receipt_and_cost_explicit(self):
        p=fixture();p['receipt_groups']=[];p['rows']['receipts']=[];p['rows']['mandatory']=[]
        self.assertEqual(evaluate(p)['conditional_net_increment_upper_minor'],800)
    def test_group_bounds_exact_against_small_independent_enumeration(self):
        rng=random.Random(233)
        for _ in range(80):
            p=fixture();r=p['rows']['receipts'];g=p['receipt_groups']
            limits=[rng.randrange(6) for i in r]
            for i,x in enumerate(r):
                x['incremental_gross_receipt_upper_minor']=limits[i]
                if x['receipt_kind']=='customer_additional_accepted_work':
                    x['contract_upper_price_minor_numerator_per_micro_unit']=limits[i]
            caps=[rng.randrange(9),rng.randrange(9)]
            for i,x in enumerate(g):x['joint_receipt_upper_minor']=caps[i]
            maxima=-1
            for z in itertools.product(*(range(v+1) for v in limits)):
                if z[0]>0 and z[1]>0:continue
                if sum(z[:2])>caps[0] or sum(z[2:])>caps[1]:continue
                maxima=max(maxima,sum(z))
            q=evaluate(p)
            self.assertEqual(q['incremental_gross_receipt_upper_minor'],maxima)
            self.assertEqual(q['conditional_net_increment_upper_minor'],800+maxima-2000)
