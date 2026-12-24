"""Offline RFC3161 timestamp verification for frozen trial protocol bytes.

OpenSSL verifies TSP message imprint, signature and direct pinned signer
certificate. Independent TSA authority/revocation/time-accuracy evidence
must be established separately. No TSA request, networking, private key
generation, or deployment action in runtime. This is a narrow verified
TSTInfo parser after OpenSSL verification, not a cryptography primitive.
"""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
import re,subprocess,tempfile,os,shutil
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import ExtendedKeyUsageOID
from .field_operations import ident,integer,boolean
SHA256_OID='2.16.840.1.101.3.4.2.1'
_MAX_TOKEN=4*1024*1024
def _read_bounded(path,n):
    p=Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size>n:raise ValueError('bounded regular private timestamp file required')
    b=p.read_bytes()
    if not b or len(b)>n:raise ValueError('empty or oversized timestamp file')
    return b
def _tlv(buf,off=0):
    if off+2>len(buf):raise ValueError('truncated TSTInfo DER')
    tag=buf[off];off+=1
    if tag&31==31:raise ValueError('unsupported TSTInfo high-tag DER')
    n=buf[off];off+=1
    if n&128:
        k=n&127
        if not 1<=k<=4 or off+k>len(buf) or buf[off]==0:raise ValueError('invalid TSTInfo length')
        n=int.from_bytes(buf[off:off+k],'big');off+=k
        if n<128:raise ValueError('nonminimal TSTInfo length')
    if off+n>len(buf):raise ValueError('truncated TSTInfo value')
    return tag,buf[off:off+n],off+n
def _parts(buf):
    pos=0
    while pos<len(buf):
        t,b,pos=_tlv(buf,pos);yield t,b
def _int(buf):
    if not 1<=len(buf)<=32 or buf[0]&128 or (len(buf)>1 and buf[0]==0 and not(buf[1]&128)):
        raise ValueError('invalid nonnegative canonical TSTInfo integer')
    return int.from_bytes(buf,'big')
def _oid(buf):
    if not buf or len(buf)>128:raise ValueError('invalid TSTInfo OID')
    nums=[];v=0;begin=True
    for b in buf:
        if begin and b==128:raise ValueError('nonminimal OID group')
        begin=False;v=(v<<7)|(b&127)
        if v>2**63:raise ValueError('OID component too large')
        if not b&128:nums.append(v);v=0;begin=True
    if not begin or not nums:raise ValueError('unterminated OID')
    a=nums.pop(0);first=min(2,a//40);return '.'.join(map(str,[first,a-40*first]+nums))
def parse_tstinfo(b):
    tag,body,end=_tlv(b)
    if tag!=0x30 or end!=len(b):raise ValueError('expected complete TSTInfo sequence')
    a=list(_parts(body))
    if len(a)<5 or [x[0] for x in a[:5]]!=[2,6,0x30,2,0x18] or _int(a[0][1])!=1:raise ValueError('unsupported TSTInfo version/structure')
    policy=_oid(a[1][1]);im=list(_parts(a[2][1]))
    if len(im)!=2 or im[0][0]!=0x30 or im[1][0]!=4:raise ValueError('invalid message imprint')
    alg=list(_parts(im[0][1]))
    if len(alg) not in (1,2) or alg[0][0]!=6 or _oid(alg[0][1])!=SHA256_OID or len(im[1][1])!=32 or len(alg)==2 and alg[1]!=(5,b''):
        raise ValueError('only SHA256 TSTInfo message imprint supported')
    _int(a[3][1])
    try:s=a[4][1].decode('ascii')
    except UnicodeError:raise ValueError('invalid TSTInfo GeneralizedTime') from None
    if not re.fullmatch(r'\d{14}(?:\.\d{1,9})?Z',s):raise ValueError('explicit UTC TSTInfo time required')
    dt=datetime.strptime(s[:14],'%Y%m%d%H%M%S').replace(tzinfo=timezone.utc)
    d=dt-datetime(1970,1,1,tzinfo=timezone.utc);floor=d.days*86400+d.seconds
    ceiling=floor+int('.' in s and any(c!='0' for c in s.split('.')[1][:-1]))
    signed_accuracy_us=None
    if len(a)>5 and a[5][0]==0x30:
        signed_accuracy_us=0;seen=set()
        for t,v in _parts(a[5][1]):
            if t not in (2,0x80,0x81) or t in seen:raise ValueError('invalid TSTInfo accuracy')
            seen.add(t);n=_int(v)
            if t!=2 and not 1<=n<=999:raise ValueError('invalid accuracy millis/micros')
            signed_accuracy_us+=n*{2:1000000,0x80:1000,0x81:1}[t]
    return dict(policy_oid=policy,imprint_sha256=im[1][1].hex(),utc_gen_time=s,gen_time_floor_s=floor,gen_time_ceiling_s=ceiling,signed_accuracy_us=signed_accuracy_us)
def verify_timestamp(anchor_bytes,token_path,tsa_cert_path,policy,as_of_s):
    as_of_s=integer(as_of_s,'timestamp review time')
    if not isinstance(anchor_bytes,bytes) or not 1<=len(anchor_bytes)<=1024*1024:raise ValueError('bounded exact anchor bytes')
    if policy['schema']!='eaco-independent-tsa-trust-v1' or policy['source_mode'] not in ('synthetic_fixture','field_reported'):
        raise ValueError('explicit TSA trust policy required')
    for k in ('tsa_authority_id','certificate_status_evidence_id','independent_time_accuracy_policy_evidence_id','independent_certificate_pin_evidence_id'):ident(policy[k],k)
    for k in ('independent_authority_and_certificate_pin_verified','independent_certificate_status_at_timestamp_verified','maximum_timestamp_error_bound_verified'):
        if not boolean(policy[k],k):raise ValueError('TSA independent evidence unverified: '+k)
    maxerr=integer(policy['maximum_timestamp_error_s'],'maximum TSA absolute UTC error s',1)
    if maxerr>300:raise ValueError('TSA accuracy envelope unsupported (>300s)')
    token=_read_bounded(token_path,_MAX_TOKEN);pem=_read_bounded(tsa_cert_path,1024*1024)
    certs=x509.load_pem_x509_certificates(pem)
    if len(certs)!=1:raise ValueError('exactly one independently pinned TSA certificate required')
    cert=certs[0]
    pin=cert.fingerprint(hashes.SHA256()).hex()
    if pin!=policy['tsa_certificate_sha256']:raise ValueError('independent exact TSA leaf pin mismatch')
    try:eku=cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage)
    except x509.ExtensionNotFound:raise ValueError('missing exclusive critical timestamp signer EKU') from None
    if not eku.critical or list(eku.value)!=[ExtendedKeyUsageOID.TIME_STAMPING]:raise ValueError('exclusive critical timeStamping EKU required')
    exe=shutil.which('openssl')
    if not exe:raise ValueError('OpenSSL timestamp verifier unavailable')
    with tempfile.TemporaryDirectory(prefix='eaco-ts-verify-') as td:
        root=Path(td);(root/'anchor.bin').write_bytes(anchor_bytes);(root/'stamp.tsr').write_bytes(token);(root/'tsa.pem').write_bytes(pem);(root/'empty-ca').mkdir()
        env={**os.environ,'LC_ALL':'C'}
        def cmd(*args):
            r=subprocess.run([exe,*args],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10)
            if r.returncode:raise ValueError('OpenSSL offline timestamp verification failed')
        # Extract signed TSTInfo and actual CMS signer. The -noverify below
        # only bypasses cert-chain verification on this extraction step;
        # TSP validation against the exact pinned leaf is mandatory below.
        cmd('ts','-reply','-in','stamp.tsr','-token_out','-out','stamp.p7')
        cmd('cms','-verify','-inform','DER','-in','stamp.p7','-noverify','-binary','-out','tst.der','-signer','actual.pem')
        actual=x509.load_pem_x509_certificates(_read_bounded(root/'actual.pem',1024*1024))
        if len(actual)!=1 or actual[0].fingerprint(hashes.SHA256()).hex()!=pin:raise ValueError('actual signed token signer not exact independent TSA pin')
        d=parse_tstinfo(_read_bounded(root/'tst.der',65536))
        if d['imprint_sha256']!=sha256(anchor_bytes).hexdigest() or d['policy_oid']!=policy['required_timestamp_policy_oid']:
            raise ValueError('timestamp message imprint or required policy mismatch')
        if d['signed_accuracy_us'] is not None and d['signed_accuracy_us']>maxerr*1000000:raise ValueError('signed timestamp accuracy exceeds independent approved limit')
        t=d['gen_time_floor_s'];upper=d['gen_time_ceiling_s']+maxerr
        if not integer(policy['valid_from_s'],'TSA policy validity start')<=t<=upper<=integer(policy['valid_through_s'],'TSA policy validity end') or upper>as_of_s:
            raise ValueError('timestamp outside independently approved historical TSA policy or review time')
        # Verify TSP structure, signature, imprint, timestamp certificate
        # purpose, and chain at the signed timestamp using a direct leaf pin.
        cmd('ts','-verify','-data','anchor.bin','-in','stamp.tsr','-CAfile','tsa.pem','-CApath','empty-ca','-partial_chain','-attime',str(t))
    return dict(status='offline_timestamp_imprint_and_pinned_signer_verified',source_mode=policy['source_mode'],
        source_token_sha256=sha256(token).hexdigest(),tsa_certificate_sha256=pin,timestamp_accuracy_upper_s=maxerr,
        timestamp_claimed_utc=d['utc_gen_time'],timestamp_signed_accuracy_us=d['signed_accuracy_us'],
        timestamp_gen_time_floor_s=t,timestamp_conservative_upper_s=upper,policy_oid=d['policy_oid'],imprint_sha256=d['imprint_sha256'],
        independent_tsa_certificate_status_semantics_verified_by_software=False,commercial_verified=False)
