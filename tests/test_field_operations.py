import copy,unittest
from decimal import Decimal
from eaco.field_operations import evaluate

class TestFieldOps(unittest.TestCase):
 def setUp(self):
  self.c=dict(currency='CNY',accounting_basis='tax_exclusive',period_seconds=120,meter_interval_s=60,site_max_kw=180,optional_rejection_allowed=True,primary_p99_s=30,primary_max_wait_s=60,optional_p99_s=30,optional_max_wait_s=60,**{k:'fixture-'+k for k in ('meter_boundary_id','asset_config_id','service_contract_id','electricity_contract_id','accounting_contract_id','independent_review_id')})
  self.base={k:self.c[k] for k in ('meter_boundary_id','asset_config_id','service_contract_id','electricity_contract_id','accounting_contract_id','currency','accounting_basis')}
  self.base.update(period_start_s=0,period_end_s=120,complete_billing_period=True,source_mode='synthetic_fixture',evidence={k:'fixture-'+k for k in ('meter_export_id','calibration_id','safety_audit_id','job_acceptance_ledger_id','customer_invoice_id','power_invoice_id','operating_cost_ledger_id')},meter_intervals=[dict(timestamp_s=i,facility_kwh=2,it_kwh=1.5,calibration_valid=True,independent_safety_valid=True,actuator_limits_valid=True,electrical_transient_gate_valid=True) for i in (0,60)],costs=dict(electricity_invoice_net='5.00',other_variable_operating_cost='1.00',customer_credit_penalty='0',customer_gross_invoice_control_total='10.00'))
  primary=dict(job_id='a',service_class='primary',quality_contract_id='q1',input_lineage_id='x1',work_unit='verified_sequences',offered_work_units='100',submit_offset_s=0,deadline_offset_s=100,state='accepted',accepted_work_units='100',recognized_gross_invoice='10.00',quality_verified=True,customer_acceptance_id='test-primary',customer_invoice_line_id='test-primary-line',start_offset_s=5,finish_offset_s=90)
  offer=dict(primary,job_id='b',input_lineage_id='x2',service_class='optional',state='rejected',accepted_work_units='0',recognized_gross_invoice='0',quality_verified=False)
  self.base['jobs']=[primary,offer];self.cand=copy.deepcopy(self.base);self.cand['costs']['electricity_invoice_net']='6.00';self.cand['costs']['customer_gross_invoice_control_total']='14.50';self.cand['jobs'][1].update(state='accepted',accepted_work_units='100',recognized_gross_invoice='4.50',quality_verified=True,customer_acceptance_id='test-offer',customer_invoice_line_id='test-offer-line')
 def test_verified_increment(self):
  r=evaluate(self.c,self.base,self.cand);self.assertEqual(r['incremental_contribution'],Decimal('3.50'));self.assertEqual(r['incremental_optional_work_by_verified_unit']['verified_sequences | q1'],Decimal(100));self.assertFalse(r['commercial_verified']);self.assertFalse(r['qualified_for_independent_review']);self.assertTrue(r['paired_comparison_gate'])
 def test_failure_no_comparison(self):
  self.cand['jobs'][0]['start_offset_s']=40;r=evaluate(self.c,self.base,self.cand);self.assertIsNone(r['incremental_contribution'])
 def test_reject_invoice_credit(self):
  self.base['jobs'][1]['recognized_gross_invoice']='1.00'
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
 def test_cohort(self):
  self.cand['jobs'][1]['input_lineage_id']='different'
  self.assertIsNone(evaluate(self.c,self.base,self.cand)['incremental_contribution'])
 def test_unsafe(self):
  self.cand['meter_intervals'][0]['electrical_transient_gate_valid']=False
  self.assertIsNone(evaluate(self.c,self.base,self.cand)['incremental_contribution'])
 def test_incomplete(self):
  self.cand['meter_intervals'].pop()
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
 def test_currency(self):
  self.cand['currency']='EUR'
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
 def test_duplicate_acceptance(self):
  self.cand['jobs'][1]['customer_acceptance_id']='test-primary'
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
 def test_no_optional_rejection_permission(self):
  self.c['optional_rejection_allowed']=False
  self.assertIsNone(evaluate(self.c,self.base,self.cand)['incremental_contribution'])
 def test_mixed_source(self):
  self.cand['source_mode']='field_metered'
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
 def test_control_total(self):
  self.cand['costs']['customer_gross_invoice_control_total']='14.49'
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
 def test_field_requires_distinct_record(self):
  self.base['source_mode']=self.cand['source_mode']='field_metered'
  r=evaluate(self.c,self.base,self.cand);self.assertFalse(r['qualified_for_independent_review']);self.assertIsNone(r['incremental_contribution'])
 def test_late_no_credit(self):
  self.cand['jobs'][1]['finish_offset_s']=110
  with self.assertRaises(ValueError):evaluate(self.c,self.base,self.cand)
