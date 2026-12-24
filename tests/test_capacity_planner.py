import unittest
from copy import deepcopy
from eaco.capacity_planner import frontier
class TestCapacity(unittest.TestCase):
 def setUp(self):
    self.b={'jobs':10,'expected_work_gpu_hours':100.,'operating_days':2,'window_sla_gate':True,'gpu_capacity':10,'site_power_limit_kw_assumed':100.,'operating_energy_charge_cny':20.,'operating_progress_equivalent_gpu_h':95.,'operating_completed_jobs_equivalent_gpu_h':90.,'operating_finish_count':9,'queue_max_s':50}
 def test_pareto(self):
    a=deepcopy(self.b);a['gpu_capacity']=8;a['site_power_limit_kw_assumed']=90;a['operating_energy_charge_cny']=19
    r=frontier([self.b,a],self.b);self.assertEqual(r['frontier'][0]['installed_gpus'],8)
 def test_failed_never_frontier(self):
    a=deepcopy(self.b);a['gpu_capacity']=5;a['window_sla_gate']=False
    r=frontier([self.b,a],self.b);self.assertEqual(r['frontier'][0]['installed_gpus'],10)
 def test_unequal_completed_output(self):
    a=deepcopy(self.b);a['operating_completed_jobs_equivalent_gpu_h']=89.;r=frontier([a],self.b);self.assertFalse(r['scenarios'][0]['qualified_research'])
