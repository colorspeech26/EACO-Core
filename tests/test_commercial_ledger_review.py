import copy,unittest,json
from decimal import Decimal as D
from eaco.commercial_ledger_review import trial_reconcile,CATEGORIES,SCOPE,OUTSIDE
from test_switchback_review import fixture as trial_fixture

def fixture():
    c,p=trial_fixture()
    lc={k:c[k] for k in SCOPE}
    lc.update(schema='eaco-commercial-ledger-v2',inventory_id='inventory-fixture',capacity_reservation_epoch_id='epoch-fixture',fixed_allocation_policy_id='fixed-policy-demo',ledger_export_id='ledger-demo',statement_complete_scope_evidence_id='statement-demo',meter_complete_scope_evidence_id='meter-demo',work_complete_scope_evidence_id='work-demo',independent_reconciliation_review_evidence_id='review-demo',
        complete_statement_documents_and_adjustments_verified=True,complete_contiguous_meter_export_verified=True,all_offered_work_records_in_trial_verified=True,independent_allocation_policy_fixed_before_trial_verified=True,billing_recognition_and_customer_outcome_policy_verified=True,outside_allocations_explicitly_verified=True,ledger_meter_point_and_clock_verified=True,period_start_s=0,period_end_s=1920,meter_interval_s=20,review_as_of_s=2100)
    bs=[b for pair in p for b in (pair['first'],pair['second'])];scope={k:c[k] for k in SCOPE}
    meters=[]
    for t in range(0,1920,20):
        b=next((x for x in bs if x['start_s']<=t<x['end_s']),None)
        meters.append(dict(**scope,start_s=t,end_s=t+20,meter_record_id='meter-detail-'+str(t),facility_wh=800 if b else 100,it_wh=600 if b else 50,actual_interval_meter_measurement_verified=True,facility_and_it_boundaries_consistent_verified=True))
    work=[]
    for b in bs:
        wid='wid-'+b['block_id'];a=b['start_s']
        work.append(dict(**scope,work_id=wid,unique_customer_outcome_evidence_id='actual-work-'+wid,block_id=b['block_id'],offered_at_s=a,completed_at_s=a+90,deadline_s=b['end_s'],service_class='train',quality_contract_id='q',work_unit='steps',role='primary',work_quantity='100',state='accepted_on_time_work',customer_accepted_on_time=True,accepted_quality_verified=True))
    docs=[]
    fields={'electricity':'actual_electricity_bill_allocated_nonoverlap','other_variable':'actual_other_variable_cost','customer_penalty':'actual_customer_penalties_and_credit','customer_revenue':'actual_recognized_customer_revenue'}
    for k in CATEGORIES:
        lines=[]
        for b in bs:
            bid=b['block_id'];n=int(D(b[fields[k]])*100)
            z=dict(block_id=bid,allocation_evidence_id='alloc-'+k+'-'+bid,allocation_policy_id=lc['fixed_allocation_policy_id'],allocation_method='direct_verified_meter_or_work',allocation_as_stated_independently_verified=True,signed_minor=n)
            if k=='customer_revenue':z['work_id']='wid-'+bid
            lines.append(dict(line_id='line-'+k+'-'+bid,signed_minor=n,allocations=[z]))
        if k=='electricity':
            lines.append(dict(line_id='outside-line',signed_minor=123,allocations=[dict(block_id=OUTSIDE,allocation_evidence_id='outside-alloc',allocation_method='independently_audited_contract_rule',allocation_policy_id=lc['fixed_allocation_policy_id'],allocation_as_stated_independently_verified=True,outside_nontrial_scope_verified=True,signed_minor=123)]))
        if k=='electricity':
            for line in lines:line.update(electricity_component_type='metered_variable_energy',direct_variable_attribution_not_shared_peak_verified=True)
        docs.append(dict(**scope,document_id='doc-'+k,statement_evidence_id='doc-evidence-'+k,actual_finalized_statement_verified=True,complete_line_items_verified=True,same_account_and_tax_basis_verified=True,statement_period_start_s=0,statement_period_end_s=1920,issued_at_s=2000,category=k,statement_total_minor=sum(x['signed_minor'] for x in lines),lines=lines))
    return dict(trial_contract=c,pairs=p,ledger_contract=lc,meter_rows=meters,work_rows=work,documents=docs)
def run(p):return trial_reconcile(p['trial_contract'],p['pairs'],p['ledger_contract'],p['meter_rows'],p['work_rows'],p['documents'])

class LedgerTests(unittest.TestCase):
    def assertReject(self,p):self.assertRaises(ValueError,run,p)
    def test_exact_reconciliation(self):
        z=run(fixture());self.assertEqual(z['whole_statement_money_minor']['electricity'],2523)
        self.assertEqual(z['outside_nontrial_scope']['money']['electricity'],123)
        self.assertEqual(z['meter_interval_count'],96);self.assertEqual(z['unique_work_records'],16)
        self.assertEqual(z['switchback']['mean_observed_contribution_increment'],D('1'));self.assertFalse(z['commercial_verified'])
    def test_missing_meter(self):
        p=fixture();p['meter_rows'].pop(2);self.assertReject(p)
    def test_mixed_currency(self):
        p=fixture();p['meter_rows'][0]['currency']='USD';self.assertReject(p)
    def test_wrong_energy(self):
        p=fixture();p['meter_rows'][0]['facility_wh']+=1;self.assertReject(p)
    def test_duplicate_meter(self):
        p=fixture();p['meter_rows'][1]['meter_record_id']=p['meter_rows'][0]['meter_record_id'];self.assertReject(p)
    def test_duplicate_work(self):
        p=fixture();p['work_rows'][1]['work_id']=p['work_rows'][0]['work_id'];self.assertReject(p)
    def test_work_quantity_mismatch(self):
        p=fixture();p['work_rows'][0]['work_quantity']='99';self.assertReject(p)
    def test_late_accepted(self):
        p=fixture();p['work_rows'][0]['deadline_s']=50;self.assertReject(p)
    def test_wrong_block_work(self):
        p=fixture();p['work_rows'][0]['block_id']='b0-1';self.assertReject(p)
    def test_duplicate_document_id(self):
        p=fixture();p['documents'][1]['document_id']=p['documents'][0]['document_id'];self.assertReject(p)
    def test_duplicate_line_id(self):
        p=fixture();p['documents'][1]['lines'][0]['line_id']=p['documents'][0]['lines'][0]['line_id'];self.assertReject(p)
    def test_duplicate_allocation(self):
        p=fixture();p['documents'][1]['lines'][0]['allocations'][0]['allocation_evidence_id']=p['documents'][0]['lines'][0]['allocations'][0]['allocation_evidence_id'];self.assertReject(p)
    def test_wrong_total(self):
        p=fixture();p['documents'][0]['statement_total_minor']+=1;self.assertReject(p)
    def test_missing_outside(self):
        p=fixture();p['documents'][0]['lines'][-1]['allocations'][0]['block_id']='b0-0';self.assertReject(p)
    def test_wrong_customer(self):
        p=fixture();p['documents'][3]['lines'][0]['allocations'][0]['work_id']='wid-b0-1';self.assertReject(p)
    def test_nonaccept_revenue(self):
        p=fixture();w=p['work_rows'][0];w.update(state='failed_late_or_cancelled_work',customer_accepted_on_time=False,accepted_quality_verified=False);self.assertReject(p)
    def test_statement_period(self):
        p=fixture();p['documents'][0]['statement_period_end_s']-=20;self.assertReject(p)
    def test_bad_line_allocations(self):
        p=fixture();p['documents'][0]['lines'][0]['allocations'][0]['signed_minor']-=1;self.assertReject(p)
    def test_same_total_wrong_block(self):
        p=fixture();a=p['documents'][0]['lines'][0]['allocations'][0];b=p['documents'][0]['lines'][1]['allocations'][0];a['block_id'],b['block_id']=b['block_id'],a['block_id'];self.assertReject(p)
    def test_missing_category(self):
        p=fixture();p['documents'].pop(1);self.assertReject(p)
    def test_wrong_policy(self):
        p=fixture();p['documents'][0]['lines'][0]['allocations'][0]['allocation_policy_id']='posthoc';self.assertReject(p)
    def test_unsafe_control_stays_rejected(self):
        p=fixture();p['pairs'][0]['first']['independent_thermal_safety_pass']=False;self.assertEqual(run(p)['switchback']['status'],'not_qualified')
    def test_no_negative_line_reverse(self):
        p=fixture();l=p['documents'][0]['lines'][0];l['allocations'][0]['signed_minor']=-1;a=copy.deepcopy(l['allocations'][0]);a['allocation_evidence_id']='opposite';a['signed_minor']=l['signed_minor']+1;l['allocations'].append(a);self.assertReject(p)
    def test_verified_credit_note_retained(self):
        p=fixture();d=p['documents'][0];z=copy.deepcopy(d['lines'][0]);z.update(line_id='credit-line',signed_minor=-25)
        z['allocations'][0].update(allocation_evidence_id='credit-evidence',signed_minor=-25);d['lines'].append(z);d['statement_total_minor']-=25
        p['pairs'][0]['first']['actual_electricity_bill_allocated_nonoverlap']='1.75'
        self.assertEqual(run(p)['blocks'][0]['reconciled_money_minor']['electricity'],175)
    def test_zero_invoice_required_per_work(self):
        p=fixture();doc=p['documents'][3];l=doc['lines'][0];doc['statement_total_minor']-=l['signed_minor'];l['signed_minor']=0;l['allocations'][0]['signed_minor']=0;l['allocations'][0].pop('work_id');p['pairs'][0]['first']['actual_recognized_customer_revenue']='0';self.assertReject(p)
    def test_explicit_zero_revenue_for_work(self):
        p=fixture();doc=p['documents'][3];l=doc['lines'][0];doc['statement_total_minor']-=l['signed_minor'];l['signed_minor']=0;l['allocations'][0]['signed_minor']=0;p['pairs'][0]['first']['actual_recognized_customer_revenue']='0';self.assertEqual(run(p)['blocks'][0]['reconciled_money_minor']['customer_revenue'],0)
if __name__=='__main__':unittest.main()
