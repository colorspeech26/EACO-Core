import copy,unittest,itertools,random
from decimal import Decimal as D
from test_flex_offer import fixture as flex_fixture
from test_multiclass_offer import fixture as compute_fixture
from eaco.joint_compute_flex import evaluate,build,solve,_exact,solve_split,_form,_exact_lp_upper

def fixture():
    fc,fg,fl=flex_fixture()
    cc,h,d,cl,p,o,a=compute_fixture()
    fc.update(accounting_basis=cc['accounting_basis'],asset_config_id=cc['asset_config_id'],inventory_id=cc['inventory_id'],meter_boundary_id=cc['meter_boundary_id'],capacity_reservation_epoch_id=cc['capacity_reservation_epoch_id'])
    cc.update(observed_at_s=fc['observed_at_s'],window_start_s=fc['start_s'],window_end_s=fc['recovery_end_s'],ledger_covers_through_s=fc['recovery_end_s'],capacity_evidence_through_s=fc['recovery_end_s'])
    for k in h+p+o:
        k.update(window_start_s=fc['start_s'],window_end_s=fc['recovery_end_s'])
    for k in p:k.update(certified_at_s=fc['observed_at_s']-1,valid_through_s=fc['recovery_end_s'])
    for g in fg:g.update(asset_config_id=cc['asset_config_id'],meter_boundary_id=cc['meter_boundary_id'])
    # 102kW gross strict minimum across both intervals.
    fg[0]['options'][0].update(meter_reduction_lower_kw=['80','22'],meter_reduction_upper_kw=['80','22'])
    fg[1]['options'][0].update(meter_reduction_lower_kw=['22','80'],meter_reduction_upper_kw=['22','80'])
    c={k:cc[k] for k in ('source_mode','currency','inventory_id','asset_config_id','meter_boundary_id','capacity_reservation_epoch_id','observed_at_s')}
    c.update(accounting_basis=cc['accounting_basis'],same_accounting_basis_and_tax_treatment_verified=True,joint_profile_certificate_id='j',combined_cost_allocation_evidence_id='j',joint_meter_reference_evidence_id='j',full_impacted_resource_crosswalk_id='j',commitment_ledger_crosswalk_evidence_id='j',independent_review_id='j',award_authority_evidence_id='j',combined_recovery_no_double_budget_certificate_id='j',event_already_binding=False,authority_optional_participation_verified=True,joint_event_additional_site_headroom_kw=['2','2'],joint_recovery_additional_site_headroom_kw=['35','35'],minimum_combined_contribution_cny='0')
    for k in ('same_approved_reference_baseline_without_new_orders_verified','joint_net_meter_load_and_response_nonoverlap_verified','whole_facility_incremental_compute_load_includes_auxiliary_verified','independent_combined_cooling_electrical_action_budget_verified','all_impacted_physical_resource_id_crosswalk_complete_verified','complete_current_commitment_crosswalk_verified','joint_cost_and_opportunity_loss_no_double_charge_verified','no_double_sale_or_deliberate_baseline_raising_verified'):c[k]=True
    meter=[]
    for x in a:
        meter.append(dict(compute_option_id=x['option_id'],meter_increment_upper_profile_id='met',meter_profile_joint_safety_evidence_id='s',reference_baseline_id=fc['authority_baseline_id'],source_mode=c['source_mode'],actual_interval_upper_increment_independently_certified=True,contains_all_site_auxiliary_on_same_boundary_verified=True,joint_response_compatibility_verified=True,upper_additional_meter_kw=['.5']*4 if x['profile_id']=='wide' else ['.25']*4))
    return c,dict(contract=cc,hosts=h,devices=d,commitments=cl,profiles=p,orders=o,options=a),dict(contract=fc,groups=fg,commitments=fl),meter

class Joint(unittest.TestCase):
    def test_exact_joint(self):
        r=evaluate(*fixture());self.assertEqual(r['status'],'conditional_joint_plan_only');self.assertEqual(r['combined_conditional_net_minor'],11500);self.assertEqual(r['net_reduction_lower_kw'],[D('101.25')]*2);self.assertFalse(r['commercial_verified'])
    def test_meter_offsets_dr_even_disjoint(self):
        f=fixture();f[2]['groups'][0]['options'][0].update(meter_reduction_lower_kw=['80','20'],meter_reduction_upper_kw=['80','20']);f[2]['groups'][1]['options'][0].update(meter_reduction_lower_kw=['20','80'],meter_reduction_upper_kw=['20','80'])
        r=evaluate(*f);self.assertFalse(r['event_selected']);self.assertEqual(r['combined_conditional_net_minor'],1500);self.assertEqual(r['event_binding_comparator']['status'],'not_available')
    def test_binding_decline_impossible(self):
        f=fixture();f[0]['event_already_binding']=True;f[2]['groups'][0]['options'][0].update(meter_reduction_lower_kw=['80','20'],meter_reduction_upper_kw=['80','20']);f[2]['groups'][1]['options'][0].update(meter_reduction_lower_kw=['20','80'],meter_reduction_upper_kw=['20','80'])
        self.assertEqual(evaluate(*f)['status'],'not_available')
    def test_double_sell_same_ids(self):
        f=fixture();f[2]['groups'][0]['physical_resource_ids']=['g0'];f[2]['groups'][1]['physical_resource_ids']=['g1'];f[2]['contract']['approved_physical_resource_ids']=['g0','g1']
        r=evaluate(*f);self.assertEqual(r['combined_conditional_net_minor'],10100);self.assertEqual(r['compute']['selected_order_count'],1)
    def test_recovery_total(self):
        f=fixture();f[0]['joint_recovery_additional_site_headroom_kw']=['25.3','25.3']
        r=evaluate(*f);self.assertEqual(r['compute']['selected_order_count'],1);self.assertEqual(r['combined_recovery_increment_upper_kw'],[D('25.25')]*2)
    def test_no_buy_double_count(self):
        f=fixture();f[0]['joint_cost_and_opportunity_loss_no_double_charge_verified']=False
        with self.assertRaises(ValueError):evaluate(*f)
    def test_protected_compute_blocks_flex(self):
        f=fixture();f[2]['groups'][0]['physical_resource_ids']=['g0'];f[2]['contract']['approved_physical_resource_ids']=['g0','b'];c=f[1]['contract'];f[1]['commitments'].append(dict(commitment_record_id='protected',inventory_id=c['inventory_id'],capacity_reservation_epoch_id=c['capacity_reservation_epoch_id'],kind='standby_protected',start_s=c['window_start_s'],end_s=c['window_end_s'],physical_gpu_ids=['g0']))
        r=evaluate(*f);self.assertFalse(r['event_selected'])
    def test_flex_commitment_blocks_compute(self):
        f=fixture();c=f[2]['contract'];f[2]['commitments'].append(dict(commitment_id='other',authority_evidence_id='auth',authority_status_verified=True,start_s=c['start_s'],recovery_end_s=c['recovery_end_s'],physical_resource_ids=['g0'],status='accepted'))
        r=evaluate(*f);self.assertEqual(r['compute']['selected_order_count'],2);self.assertEqual(r['compute']['conditional_net_lower_not_realized'],D('8'))
    def test_fixed_credit_not_uplift(self):
        r=evaluate(*fixture());self.assertEqual(r['declared_credit_minor_lower_not_settlement'],15000)
    def test_missing_meter_vector(self):
        f=fixture();f[3].pop()
        with self.assertRaises(ValueError):evaluate(*f)
    def test_mixed_epoch(self):
        f=fixture();f[2]['contract']['capacity_reservation_epoch_id']='other'
        with self.assertRaises(ValueError):evaluate(*f)
    def test_accounting_basis(self):
        f=fixture();f[2]['contract']['accounting_basis']='tax_inclusive'
        with self.assertRaises(ValueError):evaluate(*f)
    def test_split_and_exact_dual(self):
        q=build(*fixture());r=solve_split(q);z=solve(q)
        self.assertEqual(r['combined_conditional_net_minor'],z['combined_conditional_net_minor'])
        model=_form(q,1);u,_=_exact_lp_upper(*model[:4],seconds=2);v=solve(q,1)
        self.assertGreaterEqual(u,v['combined_conditional_net_minor'])
    def test_split_no_infer_bad_option(self):
        f=fixture();f[2]['groups'][0]['options'][0].update(meter_reduction_lower_kw=['80','20'],meter_reduction_upper_kw=['80','20']);f[2]['groups'][1]['options'][0].update(meter_reduction_lower_kw=['20','80'],meter_reduction_upper_kw=['20','80']);q=build(*f)
        self.assertEqual(solve_split(q)['combined_conditional_net_minor'],1500)
    def test_exact_enumeration(self):
        for seed in range(25):
            r=random.Random(seed);f=fixture()
            for a in f[1]['orders']:a['conditional_revenue_lower']=str(r.randrange(0,120))
            for a in f[3]:a['upper_additional_meter_kw']=[str(D(r.randrange(0,100))/100)]*4
            f[0]['joint_recovery_additional_site_headroom_kw']=[str(D(25)+D(r.randrange(0,150))/100)]*2
            q=build(*f);best=None
            for z in (0,1):
                for ca in itertools.product((0,1),repeat=len(q['cp'])):
                    for fa in itertools.product((0,1),repeat=len(q['fopts'])):
                        x=_exact(q,[x for i,x in zip(ca,q['cp']) if i],[x for i,x in zip(fa,q['fopts']) if i],z)
                        if x is not None:best=x['combined_conditional_net_minor'] if best is None else max(best,x['combined_conditional_net_minor'])
            ans=solve(q)
            if best is None:self.assertEqual(ans['status'],'not_available')
            else:self.assertEqual(ans['combined_conditional_net_minor'],best)
            sp=solve_split(q)
            if best is None:self.assertEqual(sp['status'],'not_available')
            else:self.assertEqual(sp['combined_conditional_net_minor'],best)
if __name__=='__main__':unittest.main()
