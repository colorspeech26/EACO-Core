import copy,json,unittest
from pathlib import Path
from eaco.lease_disclosure import review
ROOT=Path(__file__).resolve().parents[1]
def fixture():return json.loads((ROOT/'pilot/lease_disclosure.fixture.json').read_text())
def public(k):return json.loads((ROOT/f'pilot/public_contract_disclosures/lease-{k}.json').read_text())
class LeaseDisclosureTests(unittest.TestCase):
    def assert_no_authority(self,d):
        self.assertFalse(d['commercial_verified']);self.assertFalse(d['can_sell_or_reserve_automatically'])
        self.assertIsNone(d['recognized_revenue_minor']);self.assertIsNone(d['actual_arrears_minor'])
        self.assertIsNone(d['actual_net_contribution_minor']);self.assertIsNone(d['current_unencumbered_saleable_units'])
    def test_public_delivered_waiting_start(self):
        d=review(public('A'));self.assertEqual(d['reported_status'],'awaiting_commencement')
        self.assertTrue(d['equipment_acceptance_reported']);self.assertIsNone(d['reported_commencement_date'])
        self.assertEqual(d['nominal_average_per_service_unit_month_minor'],{'numerator':15550000,'denominator':1})
        self.assertEqual(d['initial_contractual_face_amount_minor'],2488000000)
        self.assertEqual(d['reported_net_cash_minus_initial_face_arithmetic_only_minor'],-488000000)
        self.assertIn('reported_cash_not_an_allocated_due_amount_do_not_infer_arrears',d['evidence_gaps'])
        self.assert_no_authority(d)
    def test_public_terminated_refund(self):
        d=review(public('B'));self.assertTrue(d['equipment_return_reported'])
        self.assertEqual(d['net_reported_cash_minor'],56560000)
        self.assertEqual(d['provider_recall_right'],'reported_permitted')
        self.assertIn('recall_permission_not_guaranteed_notice_restore_time',d['evidence_gaps'])
        self.assertIsNone(d['remaining_contract_value_minor']);self.assert_no_authority(d)
    def test_service_acceptance_does_not_imply_start(self):
        d=review(fixture());self.assertEqual(d['reported_status'],'awaiting_commencement')
        self.assert_no_authority(d)
    def test_reported_start_does_not_imply_cash_revenue(self):
        x=fixture();x['observations'].append({'observation_id':'start','fact':'service_active_reported','source_id':'invented-status','effective_date':'2030-01-31'})
        d=review(x);self.assertEqual(d['reported_commencement_date'],'2030-01-31');self.assert_no_authority(d)
    def test_unknown_cash_not_zero(self):
        x=fixture();x['cash_events']=[]
        self.assertIsNone(review(x)['net_reported_cash_minor'])
    def test_duplicate_cash_id_and_fingerprint(self):
        x=fixture();x['cash_events'].append(copy.deepcopy(x['cash_events'][0]))
        with self.assertRaises(ValueError):review(x)
        x['cash_events'][1]['cash_id']='duplicate-other-id'
        with self.assertRaises(ValueError):review(x)
    def test_terminated_cannot_reactivate_same_contract(self):
        x=fixture();x['observations']+=[{'observation_id':'ended','fact':'terminated','source_id':'invented-status','effective_date':None},{'observation_id':'activated','fact':'service_active_reported','source_id':'invented-status','effective_date':None}]
        with self.assertRaises(ValueError):review(x)
    def test_future_source_refused(self):
        x=fixture();x['as_of']='2030-01-15'
        with self.assertRaises(ValueError):review(x)
    def test_unknown_source_and_field_refused(self):
        x=fixture();x['cash_events'][0]['source_id']='absent'
        with self.assertRaises(ValueError):review(x)
        x=fixture();x['source_mode']='field_metered'
        with self.assertRaises(ValueError):review(x)
    def test_cash_scope_requires_allocation_kind(self):
        x=fixture();x['cash_events'][0]['allocation']='recognized_revenue'
        with self.assertRaises(ValueError):review(x)
    def test_deposit_separate_and_fee_cannot_exceed_total(self):
        x=fixture();x['terms']['first_cycle_fee_minor']=x['terms']['service_fee_total_minor']+1
        with self.assertRaises(ValueError):review(x)
    def test_future_effective_date_refused(self):
        x=fixture();x['cash_events'][0]['effective_date']='2030-03-01'
        with self.assertRaises(ValueError):review(x)
if __name__=='__main__':unittest.main()
