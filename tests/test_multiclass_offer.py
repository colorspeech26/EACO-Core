import copy,json,unittest,random,itertools
from pathlib import Path
from decimal import Decimal as D
from eaco.multiclass_offer import evaluate,prepare,_solve,_validate,_prune_identical_device_sets,_components,_strategy
ROOT=Path(__file__).resolve().parents[1]
def fixture():
    x=json.loads((ROOT/'pilot/capacity_evidence.fixture.json').read_text())
    c=x['contract'];h=x['hosts'];d=x['devices'];a=x['commitments']
    c.update(currency='CNY',accounting_basis='tax_exclusive',meter_boundary_id='meter',complete_order_cohort_evidence_id='cohort',independent_joint_profile_envelope_id='joint',cost_allocation_boundary_id='account',full_order_cohort_verified=True,all_required_obligations_included_verified=True,no_existing_commitment_revenue_recounted_verified=True,exclusive_candidate_costs_certified_additive_verified=True,independent_shared_resource_joint_envelope_verified=True)
    p=[]
    for pid,cls,unit,n,cpu,ram,w,heat,work in [('wide','train','accepted_steps',2,8,64,'500','450','300'),('small','online','accepted_requests',1,4,32,'250','225','100')]:
        p.append(dict(profile_id=pid,offer_class_id=cls,work_unit=unit,quality_contract_id='q-'+cls,profile_evidence_id='p-'+pid,joint_execution_evidence_id='j-'+pid,acceptance_definition_evidence_id='a-'+pid,deadline_evidence_id='d-'+pid,source_mode='synthetic_fixture',asset_config_id='a',inventory_id='i',capacity_reservation_epoch_id='epoch',window_start_s=100,window_end_s=200,certified_at_s=0,valid_through_s=200,accepted_work_lower_per_group=work,independent_quality_and_latency_profile_verified=True,same_hardware_workload_and_window_verified=True,joint_execution_upper_bounds_verified=True,accepted_work_lower_and_sla_verified=True,exact_gpu_model='GPU-X',gpu_per_group=n,cpu_cores_per_group=cpu,host_ram_mib_per_group=ram,gpu_memory_mib_per_device=64,incremental_electrical_w_upper_per_group=w,incremental_heat_w_upper_per_group=heat))
    def order(i,cls,unit,work,revenue,required=False):
        return dict(order_id=i,source_contract_id='contract-'+i,revenue_evidence_id='rev-'+i,work_unit=unit,quality_contract_id='q-'+cls,offer_class_id=cls,cohort_order_lineage_id='line-'+i,source_mode='synthetic_fixture',currency='CNY',accounting_basis='tax_exclusive',window_start_s=100,window_end_s=200,distinct_customer_order_verified=True,fixed_real_contract_terms_verified=True,conditional_revenue_lower_verified=True,no_duplicate_protected_or_already_paid_work_verified=True,required_accepted_work=work,required_obligation=required,conditional_revenue_lower=revenue)
    o=[order('large','train','accepted_steps','250','11'),order('smallA','online','accepted_requests','90','8'),order('smallB','online','accepted_requests','90','8'),order('protected','online','accepted_requests','90','2',True)]
    def option(i,oid,pid,ids,cost):
        return dict(option_id=i,order_id=oid,profile_id=pid,physical_gpu_ids=ids,host_id='h',source_mode='synthetic_fixture',currency='CNY',accounting_basis='tax_exclusive',capacity_reservation_epoch_id='epoch',cost_evidence_id='c-'+i,placement_evidence_id='e-'+i,electricity_bill_increment_upper=cost,network_license_variable_cost_upper='0',other_execution_variable_cost_upper='0',customer_penalty_and_credit_upper='0',complete_incremental_cost_upper_verified=True,placement_profile_and_deadline_verified=True,no_unaccounted_shared_cost_or_penalty_verified=True)
    a=[option('large01','large','wide',['g0','g1'],'1'),option('small0','smallA','small',['g0'],'1'),option('small1','smallB','small',['g1'],'1'),option('req2','protected','small',['g2'],'1'),option('req3','protected','small',['g3'],'1')]
    return [c,h,d,x['commitments'],p,o,a]
class TestMulti(unittest.TestCase):
    def test_exact_value(self):
        z=evaluate(*fixture());self.assertEqual(z['selected']['conditional_net_lower_not_realized'],D('15'));self.assertEqual(z['selected']['selected_order_count'],3);self.assertEqual(z['qualified_comparator_screens']['mandatory_then_value']['conditional_net_lower_not_realized'],D('11'))
        self.assertFalse(z['commercial_verified']);self.assertFalse(z['can_sell_or_reserve_automatically'])
    def test_protected_device(self):
        f=fixture();f[3].append(dict(commitment_record_id='standby',inventory_id='i',capacity_reservation_epoch_id='epoch',kind='standby_protected',start_s=0,end_s=300,physical_gpu_ids=['g0']))
        z=evaluate(*f);self.assertEqual(z['selected']['conditional_net_lower_not_realized'],D('8'));self.assertEqual(len(z['excluded_options']),2)
    def test_required_no_option(self):
        f=fixture();f[-1]=f[-1][:-2];z=evaluate(*f);self.assertEqual(z['status'],'not_available')
    def test_required_negative_margin(self):
        f=fixture();f[-2][-1]['conditional_revenue_lower']='0';z=evaluate(*f);self.assertEqual(z['selected']['conditional_net_lower_not_realized'],D('13'));self.assertTrue({'req2','req3'}.intersection(z['selected']['selected_option_ids']))
    def test_expired(self):
        f=fixture();f[4][1]['valid_through_s']=199;z=evaluate(*f);self.assertEqual(z['status'],'not_available')
    def test_insufficient_work(self):
        f=fixture();f[5][-1]['required_accepted_work']='101';z=evaluate(*f);self.assertEqual(z['status'],'not_available')
    def test_profile_quality_mismatch(self):
        f=fixture();f[4][0]['quality_contract_id']='wrong';self.assertRaises(ValueError,evaluate,*f)
    def test_unverified_joint(self):
        f=fixture();f[0]['independent_shared_resource_joint_envelope_verified']=False;self.assertRaises(ValueError,evaluate,*f)
    def test_overlap(self):
        f=fixture();f[-1][1]['physical_gpu_ids']=['g2'];f[-1][2]['physical_gpu_ids']=['g3'];z=evaluate(*f);self.assertLessEqual(z['selected']['used_physical_gpu_count'],4)
    def test_duplicate_order_lineage(self):
        f=fixture();f[5][1]['cohort_order_lineage_id']=f[5][0]['cohort_order_lineage_id'];self.assertRaises(ValueError,evaluate,*f)
    def test_unknown_gpu(self):
        f=fixture();f[-1][0]['physical_gpu_ids']=['g0','other'];self.assertRaises(ValueError,evaluate,*f)
    def test_duplicate_gpu(self):
        f=fixture();f[-1][0]['physical_gpu_ids']=['g0','g0'];self.assertRaises(ValueError,evaluate,*f)
    def test_different_domains(self):
        f=fixture();f[2][1]['compatible_topology_domain_id']='d2';self.assertRaises(ValueError,evaluate,*f)
    def test_wave_tolerance_never_authorize(self):
        f=fixture();f[1][0]['exclusive_increment_electrical_w_lower']='749.999';z=evaluate(*f);self.assertEqual(z['selected']['reserved_electrical_w_upper'],D(500))
    def test_exact_money(self):
        f=fixture();f[-1][0]['electricity_bill_increment_upper']='0.005';self.assertRaises(ValueError,evaluate,*f)
    def test_mixed_currency(self):
        f=fixture();f[-1][0]['currency']='USD';self.assertRaises(ValueError,evaluate,*f)
    def test_profile_wrong_window(self):
        f=fixture();f[4][0]['window_end_s']=300;self.assertRaises(ValueError,evaluate,*f)
    def test_safety_veto(self):
        f=fixture();f[1][0]['independent_safety_supervisor_permits']=False;z=evaluate(*f);self.assertEqual(z['status'],'not_available')
    def test_exact_device_set_dominance(self):
        f=fixture();extra=copy.deepcopy(f[-1][0]);extra['option_id']='same-more-cost';extra['electricity_bill_increment_upper']='2';f[-1].append(extra)
        a,o,h,s,e=prepare(*f);self.assertEqual(len(_prune_identical_device_sets(a)),len(a)-1);self.assertNotIn('same-more-cost',evaluate(*f)['selected']['selected_option_ids'])
    def test_two_independent_components(self):
        a,o,h,s,e=prepare(*fixture());b=[]
        for v in a:b.append(dict(v,id='x'+v['id'],oid='x'+v['oid'],host='x'+v['host'],ids=tuple('x'+k for k in v['ids'])))
        o.update({'x'+k:v for k,v in list(o.items())});h.update({'x'+k:v for k,v in list(h.items())});s={k:v*2 for k,v in s.items()}
        self.assertEqual(len(_components(a+b)),2)
        r1,z1=_solve(a+b,o,h,s,method='two_stage');r2,z2=_solve(a+b,o,h,s,method='decomposed')
        self.assertEqual(z1,z2);self.assertEqual(sum(v['net'] for v in r1),sum(v['net'] for v in r2));self.assertEqual(sum(v['wp'] for v in r1),sum(v['wp'] for v in r2));self.assertTrue(_validate(r2,o,h,s))
    def test_small_components_monolithic(self):
        a,o,h,s,e=prepare(*fixture());self.assertEqual(_strategy(a,h,s),'monolithic_lex')
    def test_exhaustive_seeded(self):
        for seed in range(20):
            rng=random.Random(seed);f=fixture()
            for o in f[5]:o['conditional_revenue_lower']=str(rng.randrange(0,20))
            for o in f[-1]:o['electricity_bill_increment_upper']=str(rng.randrange(0,5))
            f[1][0]['free_cpu_cores_lower']=rng.randrange(4,17)
            opts,orders,hosts,site,excluded=prepare(*f);best=None
            for mask in itertools.product((0,1),repeat=len(opts)):
                s=[x for x,m in zip(opts,mask) if m]
                if not _validate(s,orders,hosts,site):continue
                q=(sum(x['net'] for x in s),-sum(x['wp'] for x in s))
                if best is None or q>best:best=q
            s,status=_solve(opts,orders,hosts,site)
            if best is None:self.assertIsNone(s)
            else:
                self.assertIsNotNone(s);self.assertEqual((sum(x['net'] for x in s),-sum(x['wp'] for x in s)),best)
if __name__=='__main__':unittest.main()
