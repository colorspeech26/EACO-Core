import copy,json,unittest
from pathlib import Path
from eaco.asset_entitlement import review,public_preflight,add_rights_veto
ROOT=Path(__file__).resolve().parents[1]
def fixture():return json.loads((ROOT/'pilot/asset_entitlement.fixture.json').read_text())
def full():
    x=fixture()
    for r in x['rights']['grants']:r.update(contract_state='active_confirmed',right_kind='lease_resale')
    return x
class Rights(unittest.TestCase):
    def test_commercially_unavailable_ready_devices(self):
        x=fixture();v=review(x);self.assertEqual(v['technical_groups_before_legal_gate'],2)
        self.assertEqual(v['legal_and_technical_groups_after_gate'],1)
        self.assertEqual(v['multiclass']['selected']['selected_order_count'],1)
        self.assertEqual(v['authority']['excluded_reasons'],{'contract_not_confirmed_active':1,'no_explicit_sale_right':1})
        self.assertFalse(v['commercial_verified'])
    def test_full_rights_recovers_original_conditional_optimum(self):
        v=review(full());self.assertEqual(v['legal_and_technical_groups_after_gate'],2)
        self.assertEqual(v['multiclass']['selected']['selected_order_count'],3)
        self.assertEqual(v['multiclass']['selected']['conditional_net_lower_not_realized'],15)
    def test_unknown_rights_never_permit_mandatory_order(self):
        x=fixture();x['rights']['grants']=[];v=review(x)
        self.assertEqual(v['legal_and_technical_groups_after_gate'],0)
        self.assertEqual(v['multiclass']['status'],'not_available')
    def test_already_protected_remains_blocked(self):
        x=full();c=x['capacity']['contract']
        x['capacity']['commitments'].append(dict(commitment_record_id='booked',inventory_id=c['inventory_id'],capacity_reservation_epoch_id=c['capacity_reservation_epoch_id'],kind='standby_protected',start_s=100,end_s=200,physical_gpu_ids=['g0','g1']))
        old=copy.deepcopy(x);v=review(x);self.assertEqual(x,old)
        self.assertEqual(v['legal_and_technical_groups_after_gate'],1)
    def test_partial_or_future_known_entitlement(self):
        x=full();x['rights']['grants'][0]['valid_end_s']=199;x['rights']['grants'][1]['known_at_s']=1
        v=review(x);self.assertEqual(v['authority']['excluded_reasons'],{'entitlement_not_known_at_observation':1,'entitlement_not_valid_for_whole_window':1})
    def test_conflicting_record_and_grantee(self):
        x=full();r=copy.deepcopy(x['rights']['grants'][0]);r['grant_record_id']='other-claim';r['grantee_entity_id']='other'
        x['rights']['grants'].append(r);x['rights']['grants'][1]['grantee_entity_id']='other'
        v=review(x);self.assertEqual(v['authority']['excluded_reasons'],{'overlapping_or_fragmented_entitlement_not_resolved':1,'right_granted_to_other_entity':1})
    def test_duplicate_grant_rejected(self):
        x=full();x['rights']['grants'].append(copy.deepcopy(x['rights']['grants'][0]));self.assertRaises(ValueError,review,x)
    def test_mapped_to_wrong_device_record(self):
        x=full();x['rights']['grants'][0]['device_inventory_record_id']='different';self.assertRaises(ValueError,review,x)
    def test_epoch_mismatch(self):
        x=full();x['rights']['grants'][0]['capacity_reservation_epoch_id']='other';self.assertRaises(ValueError,review,x)
    def test_missing_complete_register(self):
        for k,v in [('complete_rights_register_verified',False),('rights_register_covers_through_s',199)]:
            x=full();x['rights'][k]=v;z=review(x)
            self.assertEqual(z['legal_and_technical_groups_after_gate'],0)
    def test_public_does_not_enter_solver(self):
        x=fixture();x['rights']['source_mode']='public_disclosure';self.assertRaises(ValueError,review,x)
        for k in ('A','B'):
            p=json.loads((ROOT/f'pilot/public_contract_disclosures/lease-{k}.json').read_text())
            v=public_preflight(p);self.assertIsNone(v['current_sellable_physical_gpus']);self.assertIsNone(v['actual_net_contribution_minor']);self.assertFalse(v['commercial_verified'])
    def test_physical_contract_mismatch(self):
        x=full();x['offers']['contract']['gpu_per_group']=1;self.assertRaises(ValueError,review,x)
    def test_no_invented_permission_from_boolean(self):
        x=full();x['rights']['grants'][0]['physical_serial_crosswalk_verified']=False
        v=review(x);self.assertEqual(v['authority']['excluded_reasons'],{'authority_crosswalk_delivery_or_conflict_unverified':1})
    def test_field_adapter_disabled(self):
        x=full();x['source_mode']='field_reported';self.assertRaises(ValueError,review,x)
