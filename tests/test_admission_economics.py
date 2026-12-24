import unittest
from copy import deepcopy
from eaco.admission_economics import AdmissionSLA,compare
class TestAdmission(unittest.TestCase):
 def setUp(self):
    self.s=AdmissionSLA(120,600,600,600)
    self.b={'gpu_capacity':4,'thermal_pass_surrogate':True,'energy_charge_cny':20.,'optional_admission_report':{'primary':{'total_offered':2,'completed':2,'late':0,'rejected':0,'offered_work_gpu_h':8.,'queue_p99_s':60,'queue_max_s':70},'offers':{'total_offered':2,'offered_work_gpu_h':10.,'late':0,'unfinished_accepted':0,'started':0,'accepted_on_time_work_gpu_h':0.,'queue_p95_s':None,'queue_max_s':None}}}
    self.a=deepcopy(self.b);o=self.a['optional_admission_report']['offers'];o.update({'started':1,'accepted_on_time_work_gpu_h':5.,'queue_p95_s':42,'queue_max_s':42});self.a['energy_charge_cny']=25.
 def test_break_even(self):
    r=compare(self.b,self.a,self.s);self.assertEqual(r['incremental_energy_break_even_cny_per_gpu_h'],1);self.assertIsNone(r['illustrative_incremental_contribution_cny'])
 def test_max_wait(self):
    self.a['optional_admission_report']['primary']['queue_max_s']=601
    r=compare(self.b,self.a,self.s);self.assertFalse(r['qualified_research']);self.assertIn('primary_max_wait',r['fail_reasons'])
 def test_same_capacity(self):
    self.a['gpu_capacity']=5
    with self.assertRaises(ValueError):compare(self.b,self.a,self.s)
