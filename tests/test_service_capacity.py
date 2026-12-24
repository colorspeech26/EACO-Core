import unittest
from eaco.service_capacity import Profile,solve
class TestServiceCapacity(unittest.TestCase):
 def setUp(self):
  self.p=[Profile('a','a_low','hw','req',30,2500,'fixture-1',True),Profile('a','a_high','hw','req',50,3200,'fixture-2',True),Profile('b','b_low','hw','req',20,2000,'fixture-3',True)]
  self.d={'a':dict(work_unit='req',required_per_s=80),'b':dict(work_unit='req',required_per_s=20)}
  self.kw=dict(nodes=4,idle_w=400,limit_w=9000,hardware_id='hw',power_scope='component_measured')
 def test_mixed(self):
  r=solve(self.p,self.d,**self.kw)
  self.assertEqual(r['status'],'discrete_plan_found');self.assertEqual(r['reserved_upper_w'],8100);self.assertEqual(r['classes']['a']['profile_counts'],{'a_high':1,'a_low':1});self.assertFalse(r['commercial_verified'])
 def test_not_proven(self):
  self.kw['limit_w']=8000;self.assertEqual(solve(self.p,self.d,**self.kw)['status'],'not_proven')
 def test_units(self):
  self.d['a']['work_unit']='tokens'
  with self.assertRaises(ValueError):solve(self.p,self.d,**self.kw)
 def test_unsafe_profile(self):
  self.p[0]=Profile('a','a_low','hw','req',30,2500,'fixture-1',False)
  self.kw['limit_w']=8500
  self.assertEqual(solve(self.p,self.d,**self.kw)['status'],'not_proven')
 def test_no_idle_credit(self):
  self.p[0]=Profile('a','a_low','hw','req',30,100,'fixture-1',True)
  with self.assertRaises(ValueError):solve(self.p,self.d,**self.kw)
