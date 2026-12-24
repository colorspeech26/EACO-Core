import unittest,copy
from eaco.capacity_evidence import evaluate
def fixture():
    c=dict(source_mode='synthetic_fixture',occupancy_granularity='exclusive_device_interval',site_id='s',asset_config_id='a',inventory_id='i',complete_reservation_ledger_id='led',independent_review_id='rev',resource_allocation_policy_id='pol',offer_class_id='svc',topology_evidence_id='top',capacity_reservation_epoch_id='epoch',whole_gpu_exclusive_policy_verified=True,inventory_complete_verified=True,booking_ledger_full_scope_verified=True,no_untracked_tenant_sharing_verified=True,cpu_ram_reservation_scope_complete_verified=True,topology_domain_pairwise_compatibility_verified=True,independent_power_thermal_capacity_envelope_verified=True,independent_readiness_and_runtime_profile_verified=True,observed_at_s=0,window_start_s=100,window_end_s=200,ledger_covers_through_s=200,capacity_evidence_through_s=200,gpu_per_group=2,cpu_cores_per_group=8,host_ram_mib_per_group=64,gpu_memory_mib_per_device=64,exact_gpu_model='GPU-X',incremental_electrical_w_upper_per_group='500',incremental_heat_w_upper_per_group='450',site_exclusive_increment_electrical_w_lower='1000',site_exclusive_increment_heat_w_lower='900')
    h=dict(host_id='h',site_id='s',asset_config_id='a',inventory_id='i',capacity_reservation_epoch_id='epoch',independent_window_host_capacity_evidence_id='e',full_interval_health_and_host_budget_verified=True,nonoverlap_with_other_host_budget_verified=True,all_cpu_ram_reservations_included_verified=True,all_existing_and_protected_loads_in_power_heat_envelope_verified=True,window_start_s=100,window_end_s=200,installed_physical_gpu_count=4,free_cpu_cores_lower=16,free_ram_mib_lower=128,exclusive_increment_electrical_w_lower='1000',exclusive_increment_heat_w_lower='900',host_admission_ready=True,independent_safety_supervisor_permits=True)
    devices=[dict(gpu_id=f'g{i}',host_id='h',asset_config_id='a',inventory_id='i',allocation_mode='whole_exclusive',compatible_topology_domain_id='d',gpu_model='GPU-X',memory_mib=80,device_health_evidence_id='he',device_inventory_record_id='iv',independent_full_window_health_verified=True,whole_device_ready_verified=True) for i in range(4)]
    return c,[h],devices,[]
class Tests(unittest.TestCase):
    def commitment(self,lo=150,hi=151,kind='future_reservation'):
        return dict(commitment_record_id='a',inventory_id='i',capacity_reservation_epoch_id='epoch',kind=kind,start_s=lo,end_s=hi,physical_gpu_ids=['g0'])
    def test_exact_2_groups(self):
        z=evaluate(*fixture());self.assertEqual(z['conditional_single_class_groups'],2);self.assertFalse(z['commercial_verified'])
    def test_no_hourly_conversion(self):
        c,h,d,a=fixture();c['occupancy_granularity']='hourly_aggregate'
        with self.assertRaisesRegex(ValueError,'hourly'):evaluate(c,h,d,a)
    def test_overlap_even_one_second(self):
        c,h,d,a=fixture();a.append(self.commitment());self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],1)
    def test_halfopen_boundary(self):
        c,h,d,a=fixture();a.append(self.commitment(20,100));self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],2)
    def test_standby_not_idle(self):
        c,h,d,a=fixture();a.append(self.commitment(kind='standby_protected'));self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],1)
    def test_fragmentation(self):
        c,h,d,a=fixture();d[0]['compatible_topology_domain_id']='other';d[1]['compatible_topology_domain_id']='third'
        self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],1)
    def test_mig_not_whole(self):
        c,h,d,a=fixture();d[0]['allocation_mode']='MIG';self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],1)
    def test_cpu_and_heat_gate(self):
        c,h,d,a=fixture();h[0]['free_cpu_cores_lower']=7;self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],0)
        h[0]['free_cpu_cores_lower']=16;h[0]['exclusive_increment_heat_w_lower']='449.9';self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],0)
    def test_bms_veto(self):
        c,h,d,a=fixture();h[0]['independent_safety_supervisor_permits']=False;self.assertEqual(evaluate(c,h,d,a)['conditional_single_class_groups'],0)
    def test_incomplete_ledger(self):
        c,h,d,a=fixture();c['ledger_covers_through_s']=199
        with self.assertRaisesRegex(ValueError,'horizon'):evaluate(c,h,d,a)
    def test_physical_inventory_mismatch(self):
        c,h,d,a=fixture();d.pop()
        with self.assertRaisesRegex(ValueError,'count'):evaluate(c,h,d,a)
    def test_wrong_epoch(self):
        c,h,d,a=fixture();a.append(self.commitment());a[0]['capacity_reservation_epoch_id']='other'
        with self.assertRaisesRegex(ValueError,'epoch'):evaluate(c,h,d,a)
    def test_site_shared_budget(self):
        c,h,d,a=fixture();c['site_exclusive_increment_electrical_w_lower']='999'
        with self.assertRaisesRegex(ValueError,'site capacity'):evaluate(c,h,d,a)
    def test_duplicate_gpu(self):
        c,h,d,a=fixture();d[1]['gpu_id']=d[0]['gpu_id']
        with self.assertRaisesRegex(ValueError,'duplicate'):evaluate(c,h,d,a)
if __name__=='__main__':unittest.main()
