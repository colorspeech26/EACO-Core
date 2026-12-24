"""Private offline evidence bundle integrity and dual signer verification.
Trusted keys must be pinned independently by the operator. Signatures
authenticate registered keys and bytes, not the truth of measurements,
permissions, client acceptance or the commercial eligibility of the trial.
No key generation, signing, dispatch, or transmission in this module.
"""
from pathlib import Path,PurePosixPath
from hashlib import sha256
import json,re,os,stat
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from .field_operations import ident,integer,boolean

HEX=re.compile(r'^[0-9a-f]{64}$')
SIG=re.compile(r'^[0-9a-f]{128}$')
PURPOSES=('joint_compute_flex','multiclass_offer','switchback_review','capacity_evidence','standby_lease','site_pilot_packet','commercial_ledger','joint_demand_portfolio','joint_separate_demand','joint_ratchet_portfolio','power_topology_review','commercial_fit_screen','trial_design_freeze')
def _no_dup(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate JSON key')
        out[k]=v
    return out
def load_json_bytes(b):
    def bad(v):raise ValueError('invalid JSON numeric constant')
    return json.loads(b.decode('utf-8'),object_pairs_hook=_no_dup,parse_constant=bad)
def _ints_only(o):
    if o is None or isinstance(o,(str,bool,int)):return
    if isinstance(o,list):
        for v in o:_ints_only(v)
    elif isinstance(o,dict):
        for k,v in o.items():
            if not isinstance(k,str):raise ValueError('non-string JSON manifest key')
            _ints_only(v)
    else:raise ValueError('manifest/trust/signature schemas use integer/string fields only')
def canonical(o):
    _ints_only(o)
    return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
def manifest_digest(m):return sha256(canonical(m)).hexdigest()
def signing_message(m,s):
    # Synthetic test tools may generate signatures externally; this function
    # only defines the stable message format and role/time binding.
    return b'EACO-OFFLINE-EVIDENCE-V1\x00'+canonical({'manifest_sha256':manifest_digest(m),'key_id':s['key_id'],'role':s['role'],'signed_at_s':s['signed_at_s']})
def _path(root,name):
    if not isinstance(name,str) or not name or '\\' in name or '\x00' in name:raise ValueError('bad relative evidence path')
    p=PurePosixPath(name)
    if p.is_absolute() or any(v in ('.','..','') for v in name.split('/')) or len(name)>240:raise ValueError('evidence path escapes/canonicality')
    q=root
    for part in p.parts:
        q=q/part
        if q.is_symlink():raise ValueError('symlink not accepted')
    if not q.is_file():raise ValueError('evidence file missing or not regular')
    return q
def _read(q,limit,keep=False):
    # No-follow final component; compare stat identity/size/mtime before
    # and after. The verifier is for private read-only local directories.
    fd=os.open(q,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno())
        if not stat.S_ISREG(a.st_mode) or a.st_size>limit:raise ValueError('file type/size limit')
        n=0;h=sha256();parts=[]
        while b:=f.read(1024*1024):
            h.update(b);n+=len(b)
            if n>limit:raise ValueError('file size limit')
            if keep:parts.append(b)
        z=os.fstat(f.fileno())
        if (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns)!=(z.st_dev,z.st_ino,z.st_size,z.st_mtime_ns) or n!=a.st_size:raise ValueError('file changed while verifying')
    return n,h.hexdigest(),b''.join(parts) if keep else None
def verify_bundle(bundle_dir,registry,as_of_s,return_payload=False):
    root=Path(bundle_dir)
    if root.is_symlink() or not root.is_dir():raise ValueError('bundle root must be private real directory')
    root=root.resolve(strict=True);asof=integer(as_of_s,'review as-of')
    _,_,b=_read(_path(root,'manifest.json'),1024*1024,True);m=load_json_bytes(b);canonical(m)
    _,_,b=_read(_path(root,'signatures.json'),1024*1024,True);ss=load_json_bytes(b);canonical(ss)
    canonical(registry)
    if m['schema']!='eaco-evidence-manifest-v1' or ss['schema']!='eaco-evidence-signatures-v1' or registry['schema']!='eaco-trust-registry-v1':raise ValueError('schema mismatch')
    if m['purpose'] not in PURPOSES:raise ValueError('unsupported purpose')
    if m['source_mode'] not in ('synthetic_fixture','field_reported'):raise ValueError('explicit source mode')
    for k in ('bundle_id','site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id'):ident(m[k],k)
    lo=integer(m['created_at_s'],'manifest created');hi=integer(m['valid_through_s'],'manifest valid through')
    if not lo<=asof<=hi or hi-lo>31*86400:raise ValueError('manifest expired/future or unbounded validity')
    ident(registry['registry_origin_evidence_id'],'registry origin')
    if not boolean(registry['independently_pinned_verified'],'registry pin'):raise ValueError('trust registry must be independently pinned')
    if not integer(registry['valid_from_s'],'registry start')<=asof<=integer(registry['valid_through_s'],'registry end'):raise ValueError('registry not valid at review')
    if registry['source_mode']!=m['source_mode']:raise ValueError('synthetic/field trust modes differ')
    if not isinstance(registry['keys'],list) or not 1<=len(registry['keys'])<=1000:raise ValueError('bounded trust key registry')
    keys={};fingerprints=set()
    for k in registry['keys']:
        kid=ident(k['key_id'],'key id');keyhex=k['public_key_hex']
        if kid in keys or not isinstance(keyhex,str) or not HEX.fullmatch(keyhex) or keyhex in fingerprints:raise ValueError('duplicate/malformed key')
        if k['role'] not in ('site_operator','independent_reviewer'):raise ValueError('unsupported signer role')
        ident(k['organization_id'],'organization')
        if not isinstance(k['allowed_sites'],list) or not k['allowed_sites'] or any(not isinstance(v,str) or not v for v in k['allowed_sites']):raise ValueError('explicit trusted site scope')
        if integer(k['valid_from_s'],'key start')>=integer(k['valid_through_s'],'key end'):raise ValueError('invalid key period')
        boolean(k['revoked'],'revoked')
        keys[kid]=k;fingerprints.add(keyhex)
    digest=manifest_digest(m);sigs=ss['signatures']
    if ss['manifest_sha256']!=digest or not isinstance(sigs,list) or len(sigs)!=2:raise ValueError('exactly two signatures of this manifest required')
    roles=set();orgs=set();signers=[]
    for s in sigs:
        k=keys.get(s['key_id'])
        if k is None or s['role']!=k['role'] or k['role'] in roles or k['organization_id'] in orgs or k['revoked'] or m['site_id'] not in k['allowed_sites']:raise ValueError('untrusted/mismatched/revoked/duplicate role or organization')
        t=integer(s['signed_at_s'],'signed time')
        if not lo<=t<=asof or not k['valid_from_s']<=t<=asof<=k['valid_through_s']:raise ValueError('signature/key timestamp not qualified')
        hx=s['signature_hex']
        if not isinstance(hx,str) or not SIG.fullmatch(hx):raise ValueError('invalid signature encoding')
        try:Ed25519PublicKey.from_public_bytes(bytes.fromhex(k['public_key_hex'])).verify(bytes.fromhex(hx),signing_message(m,s))
        except InvalidSignature:raise ValueError('signature verification failed') from None
        roles.add(k['role']);orgs.add(k['organization_id']);signers.append({'key_id':s['key_id'],'role':s['role'],'organization_id':k['organization_id'],'signed_at_s':t})
    if roles!={'site_operator','independent_reviewer'}:raise ValueError('required distinct signer roles')
    if not isinstance(m['files'],list) or not 1<=len(m['files'])<=2048:raise ValueError('bounded evidence attachments')
    listed=set();payload=None;total=0
    for f in m['files']:
        name=f['path'];role=ident(f['role'],'file role')
        if name in listed or name in ('manifest.json','signatures.json'):raise ValueError('duplicate or reserved path')
        listed.add(name);expected=integer(f['size_bytes'],'evidence size')
        if not isinstance(f['sha256'],str) or not HEX.fullmatch(f['sha256']):raise ValueError('bad evidence digest')
        if expected>64*1024*1024 or total+expected>512*1024*1024:raise ValueError('bundle size cap exceeded')
        keep=role=='input_payload'
        if keep and (payload is not None or name!='input.json'):raise ValueError('exactly one canonical input.json payload required')
        n,h,data=_read(_path(root,name),expected,keep)
        if n!=expected or h!=f['sha256']:raise ValueError('evidence size/hash mismatch')
        total+=n
        if keep:payload=data
    if payload is None:raise ValueError('missing signed input payload')
    found=set()
    for p in root.rglob('*'):
        if p.is_symlink():raise ValueError('bundle contains symlink')
        if p.is_file():found.add(p.relative_to(root).as_posix())
        elif not p.is_dir():raise ValueError('unsupported filesystem entry')
    if found!=listed|{'manifest.json','signatures.json'}:raise ValueError('unlisted file found in private bundle')
    result={'status':'dual_signed_integrity_verified_offline_only','source_mode':m['source_mode'],'purpose':m['purpose'],'bundle_id':m['bundle_id'],'manifest_sha256':digest,'review_as_of_s':asof,'signers':signers,'attachment_count':len(listed),'attachment_bytes':total,'commercial_verified':False,'scope':'Cryptographic verification of exact bytes under distinct independently pinned keys/site roles at supplied time; no source truth, authorization, safety, actual work, invoice or commercial claim. No automated actuation.'}
    return (result,m,load_json_bytes(payload)) if return_payload else result
def review(bundle_dir,registry,as_of_s,*,pre_ledger_check=None):
    result,m,p=verify_bundle(bundle_dir,registry,as_of_s,True)
    purpose=m['purpose']
    if pre_ledger_check is not None and purpose!='commercial_ledger':raise ValueError('pretrial anchor only supported for actual commercial ledger')
    if purpose=='commercial_fit_screen':
        from .signed_commercial_fit import signed_review
        index,ans=signed_review(p,m,bundle_dir,as_of_s)
        return {'attestation':result,'source_index':index,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
    if purpose=='power_topology_review':
        from .signed_power_topology import signed_review
        index,ans=signed_review(p,m,bundle_dir)
        return {'attestation':result,'source_index':index,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
    if purpose=='commercial_ledger':
        from .commercial_ledger_review import trial_reconcile,signed_source_index_review
        c=p['ledger_contract']
        for k in ('site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id'):
            if c[k]!=m[k]:raise ValueError('signed ledger envelope mismatch: '+k)
        if c['source_mode']!=('field_metered' if m['source_mode']=='field_reported' else 'synthetic_fixture'):
            raise ValueError('signed ledger source mode mismatch')
        # Retrospective review must be signed after all included statements
        # and period end, never treat a plan as a realized invoice.
        issued=[integer(x['issued_at_s'],'statement issuance') for x in p['documents']]
        if not issued or max([integer(c['period_end_s'],'ledger period end'),integer(c['review_as_of_s'],'ledger review time')]+issued)>m['created_at_s']:
            raise ValueError('signed realized commercial ledger before end or document issuance')
        compact=p.get('meter_export_mode') is not None
        if compact:
            from .signed_meter_exports import hydrate_signed
            p=hydrate_signed(p,m,bundle_dir)
        compact_commercial=p.get('commercial_export_mode') is not None
        if compact_commercial:
            from .signed_commercial_exports import hydrate_signed as hydrate_commercial
            p=hydrate_commercial(p,m,bundle_dir)
        if pre_ledger_check is not None:pre_ledger_check(p,m)
        ans=trial_reconcile(p['trial_contract'],p['pairs'],c,p['meter_rows'],p['work_rows'],p['documents'],p.get('grid_events'),p.get('demand_contract'),p.get('separate_demand'),compact_commercial_verified=compact_commercial)
        if compact:ans['compact_signed_meter_records_parsed_from_verified_attachments']=True
        if compact_commercial:ans['compact_signed_work_and_statement_records_parsed_from_verified_attachments']=True
        index=signed_source_index_review(p,m,compact_verified=compact,compact_commercial_verified=compact_commercial)
        return {'attestation':result,'source_index':index,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
    if purpose=='joint_demand_portfolio':
        from .joint_demand_portfolio import evaluate,signed_source_index_review
        c=p['compute']['contract'];d=p['demand']
        for k in ('site_id','source_mode','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id'):
            if c[k]!=m[k] or d[k]!=m[k]:raise ValueError('signed joint demand scope mismatch: '+k)
        observed=integer(c['observed_at_s'],'observed');start=integer(c['window_start_s'],'window start');end=integer(c['window_end_s'],'window end')
        if not observed<=m['created_at_s']<=as_of_s<=start<end<=m['valid_through_s']:raise ValueError('signed demand prospective time window invalid')
        index=signed_source_index_review(p,m)
        ans=evaluate(p['contract'],p['compute'],p['flex'],p['compute_meter'],p['demand'],p['baseline_rows'])
        return {'attestation':result,'source_index':index,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
    if purpose=='joint_separate_demand':
        from .joint_separate_demand import evaluate,signed_source_index_review
        c=p['compute']['contract'];b=p['billing']
        # The signed top-level scope is the SAME site safety/response
        # meter. Actual separate billed boundary identities and account
        # crosswalks are bound in the canonical signed payload and checked
        # independently, never substituted for the physical site meter.
        for k in ('site_id','source_mode','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id'):
            if c[k]!=m[k] or b[k]!=m[k]:raise ValueError('signed joint separate demand site scope mismatch: '+k)
        observed=integer(c['observed_at_s'],'observed');start=integer(c['window_start_s'],'window start');end=integer(c['window_end_s'],'window end')
        if not observed<=m['created_at_s']<=as_of_s<=start<end<=m['valid_through_s']:raise ValueError('signed separate demand prospective time window invalid')
        index=signed_source_index_review(p,m)
        ans=evaluate(p['contract'],p['compute'],p['flex'],p['compute_meter'],p['billing'],p['meters'])
        return {'attestation':result,'source_index':index,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
    if purpose=='joint_ratchet_portfolio':
        from .joint_ratchet_portfolio import evaluate,signed_source_index_review
        v=p['portfolio'];c=v['compute']['contract']
        b=v['demand'] if p['portfolio_method']=='single_authority_billed' else v['billing']
        for k in ('site_id','source_mode','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id'):
            if c[k]!=m[k] or b[k]!=m[k]:raise ValueError('signed full contract ratchet scope mismatch: '+k)
        observed=integer(c['observed_at_s'],'observed');start=integer(c['window_start_s'],'window start');end=integer(c['window_end_s'],'window end')
        if not observed<=m['created_at_s']<=as_of_s<=start<end<=m['valid_through_s']:raise ValueError('signed ratchet prospective action window invalid')
        index=signed_source_index_review(p,m)
        ans=evaluate(p)
        return {'attestation':result,'source_index':index,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
    if purpose not in ('joint_compute_flex','multiclass_offer'):raise ValueError('unsupported signed evaluation purpose')
    c=p['compute']['contract'] if purpose=='joint_compute_flex' else p['contract']
    for k in ('site_id','source_mode','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id'):
        if c[k]!=m[k]:raise ValueError('signed payload envelope mismatch: '+k)
    observed=integer(c['observed_at_s'],'observed');start=integer(c['window_start_s'],'window start');end=integer(c['window_end_s'],'window end')
    if not observed<=m['created_at_s']<=as_of_s<=start<end<=m['valid_through_s']:raise ValueError('signed evaluation observation, issuance and complete window validity not qualified')
    if purpose=='joint_compute_flex':
        from .joint_compute_flex import evaluate
        ans=evaluate(p['contract'],p['compute'],p['flex'],p['compute_meter'])
    else:
        from .multiclass_offer import evaluate
        ans=evaluate(p['contract'],p['hosts'],p['devices'],p['commitments'],p['profiles'],p['orders'],p['options'])
    return {'attestation':result,'offline_candidate':ans,'commercial_verified':False,'can_sell_or_reserve_automatically':False}
