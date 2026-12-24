"""Private source-bound commercial preflight, no automatic commercial act."""
from pathlib import Path
from io import BytesIO
from .field_operations import ident,integer
from .commercial_fit import SCOPE,PERIOD,required_documents,evaluate,contract
from .joint_demand_portfolio import _source_index_review
ROLE={'baseline':'fit_baseline_cost_export','receipts':'fit_receipt_upper_export','mandatory':'fit_mandatory_lower_export'}
def load_source_rows(p,manifest,bundle_dir,as_of_s):
    """Byte-bound structural parser shared by unsigned staging and signed review.

    This function does not verify signatures, establish source truth or evaluate economics.
    """
    from .evidence_attestation import _read,_path,load_json_bytes
    c=p['contract']
    for k in SCOPE[:5]:
        if c[k]!=manifest[k]:raise ValueError('signed commercial-fit envelope mismatch: '+k)
    expect='field_reported_unverified' if manifest['source_mode']=='field_reported' else 'synthetic_fixture'
    if c['source_mode']!=expect:raise ValueError('signed commercial-fit source mode mismatch')
    contract(c)
    if not c['reference_end_s']<=c['observed_at_s']<=manifest['created_at_s']<=as_of_s<=c['trial_start_s']<c['trial_end_s']<=manifest['valid_through_s']:
        raise ValueError('signed reference/observed/prospective trial validity mismatch')
    if 'rows' in p or p.get('export_mode')!='signed-commercial-fit-jsonl-v1' or set(p['exports'])!=set(ROLE):
        raise ValueError('complete independent signed source attachments required; no inline substitute')
    fs={f['path']:f for f in manifest['files'] if f['role']!='input_payload'}
    root=Path(bundle_dir).resolve(strict=True);rows={};used=set();auto=[];actual_ids=set()
    def register(e,k,name,sha,loc):
        e=ident(e,'source record ID')
        if e in actual_ids:raise ValueError('duplicate actual source record or export ID')
        actual_ids.add(e);auto.append((e,ROLE[k],dict(evidence_id=e,manifest_path=name,record_locator=loc,source_sha256=sha)))
    for k,role in ROLE.items():
        ref=p['exports'][k]
        name=ident(ref['manifest_path'],'commercial-fit export path');eid=ident(ref['export_evidence_id'],'export evidence ID')
        if name in used:raise ValueError('reused export attachment')
        used.add(name);f=fs.get(name)
        if f is None or f['role']!=role or f['sha256']!=ref['source_sha256']:raise ValueError('signed fit source role/hash mismatch')
        n,h,raw=_read(_path(root,name),f['size_bytes'],True)
        if n!=f['size_bytes'] or h!=f['sha256']:raise ValueError('signed fit source changed')
        reader=BytesIO(raw);head=reader.readline(8193)
        if not head or len(head)>8192:raise ValueError('missing or oversized export header')
        x=load_json_bytes(head)
        count=integer(x['record_count'],'signed actual source record count',1 if k=='baseline' else 0)
        if count>20000:raise ValueError('bounded source records')
        if x!=dict(schema='eaco-commercial-fit-jsonl-v1',kind=k,export_evidence_id=eid,scope={q:c[q] for q in SCOPE},
                   period={q:c[q] for q in PERIOD},record_count=count):raise ValueError('signed export scope/time/count mismatch')
        if any(type(x['period'][q]) is not int for q in PERIOD):raise ValueError('exact integer source period timestamps')
        register(eid,k,name,h,'line:1');rr=[]
        for j in range(count):
            b=reader.readline(65537)
            if not b or len(b)>65536:raise ValueError('missing or oversized complete source record')
            r=load_json_bytes(b)
            if not isinstance(r,dict):raise ValueError('source record must be object')
            register(r['source_record_id'],k,name,h,f'line:{j+2}')
            rr.append(r)
        if reader.read(1):raise ValueError('unexpected extra source rows')
        rows[k]=rr
    req=required_documents(p,rows)
    if set(req)&actual_ids:raise ValueError('raw source identity collides with independent document')
    for eid,role,_ in auto:req[eid]=role
    return rows,req,[r for _,_,r in auto]

def signed_review(p,manifest,bundle_dir,as_of_s):
    rows,req,auto=load_source_rows(p,manifest,bundle_dir,as_of_s)
    c=p['contract']
    if not isinstance(p.get('source_evidence_index'),list):raise ValueError('independent source locator index required')
    idx=_source_index_review(req,p['source_evidence_index']+auto,manifest)
    ans=evaluate(dict(contract=c,receipt_groups=p['receipt_groups'],rows=rows))
    ans['signed_bound_and_reference_source_rows_parsed_from_verified_attachments']=True
    ans['signed_source_document_identity_locator_coverage_only']=True
    ans['independent_document_semantics_verified_by_software']=False
    return idx,ans
