import copy,json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from eaco.evidence_attestation import verify_bundle,review,canonical,signing_message,manifest_digest,load_json_bytes
ROOT=Path(__file__).resolve().parents[1]
def fixture(root):
    # Synthetic, random short-lived keys live only in local test process.
    p=json.loads((ROOT/'pilot/multiclass_offer.fixture.json').read_text());c=p['contract']
    payload=canonical(p);(root/'input.json').write_bytes(payload)
    e=b'synthetic document contents only';(root/'evidence.txt').write_bytes(e)
    m=dict(schema='eaco-evidence-manifest-v1',bundle_id='test',site_id=c['site_id'],asset_config_id=c['asset_config_id'],inventory_id=c['inventory_id'],capacity_reservation_epoch_id=c['capacity_reservation_epoch_id'],meter_boundary_id=c['meter_boundary_id'],source_mode='synthetic_fixture',purpose='multiclass_offer',created_at_s=10,valid_through_s=300,files=[dict(path='input.json',role='input_payload',size_bytes=len(payload),sha256=sha256(payload).hexdigest()),dict(path='evidence.txt',role='supporting_synthetic',size_bytes=len(e),sha256=sha256(e).hexdigest())])
    reg=dict(schema='eaco-trust-registry-v1',registry_origin_evidence_id='test registry',independently_pinned_verified=True,source_mode='synthetic_fixture',valid_from_s=0,valid_through_s=1000,keys=[])
    ss=dict(schema='eaco-evidence-signatures-v1',manifest_sha256=manifest_digest(m),signatures=[])
    private=[]
    for i,role in enumerate(('site_operator','independent_reviewer')):
        k=Ed25519PrivateKey.generate();private.append(k)
        reg['keys'].append(dict(key_id='key'+str(i),role=role,organization_id='org'+str(i),allowed_sites=[m['site_id']],valid_from_s=0,valid_through_s=1000,revoked=False,public_key_hex=k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()))
        s=dict(key_id='key'+str(i),role=role,signed_at_s=20)
        s['signature_hex']=k.sign(signing_message(m,s)).hex();ss['signatures'].append(s)
    (root/'manifest.json').write_bytes(canonical(m));(root/'signatures.json').write_bytes(canonical(ss))
    return m,ss,reg,private
def resign(root,m,ss,pr):
    ss['manifest_sha256']=manifest_digest(m)
    for k,s in zip(pr,ss['signatures']):s['signature_hex']=k.sign(signing_message(m,s)).hex()
    (root/'manifest.json').write_bytes(canonical(m));(root/'signatures.json').write_bytes(canonical(ss))
class Attestation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.m,self.ss,self.reg,self.pr=fixture(self.root)
    def tearDown(self):self.temp.cleanup()
    def test_valid(self):
        x=verify_bundle(self.root,self.reg,30);self.assertEqual(x['attachment_count'],2);self.assertFalse(x['commercial_verified'])
    def test_evaluate(self):
        x=review(self.root,self.reg,30);self.assertEqual(x['offline_candidate']['selected']['selected_order_count'],3);self.assertFalse(x['can_sell_or_reserve_automatically'])
    def test_changed_evidence(self):
        (self.root/'evidence.txt').write_bytes(b'tampered')
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_expired(self):
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,301)
    def test_same_org(self):
        self.reg['keys'][1]['organization_id']=self.reg['keys'][0]['organization_id']
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_same_key(self):
        self.reg['keys'][1]['public_key_hex']=self.reg['keys'][0]['public_key_hex']
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_revoked(self):
        self.reg['keys'][0]['revoked']=True
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_role_change(self):
        self.ss['signatures'][0]['role']='independent_reviewer';(self.root/'signatures.json').write_bytes(canonical(self.ss))
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_wrong_site_key(self):
        self.reg['keys'][1]['allowed_sites']=['elsewhere']
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_extra_file(self):
        (self.root/'extra.txt').write_text('extra')
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_symlink(self):
        (self.root/'evidence.txt').unlink();(self.root/'evidence.txt').symlink_to(self.root/'input.json')
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_traversal(self):
        self.m['files'][1]['path']='../evidence.txt';resign(self.root,self.m,self.ss,self.pr)
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
    def test_signed_wrong_epoch(self):
        self.m['capacity_reservation_epoch_id']='other';resign(self.root,self.m,self.ss,self.pr)
        with self.assertRaises(ValueError):review(self.root,self.reg,30)
    def test_signature_not_valid_full_window(self):
        self.m['valid_through_s']=150;resign(self.root,self.m,self.ss,self.pr)
        with self.assertRaises(ValueError):review(self.root,self.reg,30)
    def test_duplicate_json(self):
        with self.assertRaises(ValueError):load_json_bytes(b'{"a":1,"a":2}')
    def test_field_synthetic_registry_block(self):
        self.reg['source_mode']='field_reported'
        with self.assertRaises(ValueError):verify_bundle(self.root,self.reg,30)
if __name__=='__main__':unittest.main()
