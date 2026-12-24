"""Private offline signed meter-closure diagnostic, not revenue certification."""
from pathlib import Path
from io import BytesIO
from .field_operations import ident,integer
from .power_topology import evaluate
from .joint_demand_portfolio import _source_index_review
SCOPE=('site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id','source_mode')
ROLE='power_topology_interval_export'
COUNTER_ROLE='power_topology_counter_export'
def required_documents(p):
    c=p['contract'];req={}
    def add(i,role):
        i=ident(i,'topology source document')
        if i in req and req[i]!=role:raise ValueError('same document assigned incompatible evidence roles')
        req[i]=role
    for k,role in [('topology_evidence_id','power_topology_inventory'),('clock_alignment_evidence_id','power_clock_alignment'),('complete_feed_inventory_evidence_id','power_topology_inventory')]:
        add(c[k],role)
    for m in p['meters']:
        add(m['calibration_evidence_id'],'power_meter_calibration')
        if 'loss_bound_evidence_id' in m:add(m['loss_bound_evidence_id'],'power_loss_enclosure')
        if p.get('interval_export_mode')=='signed-redfish-counter-jsonl-v1':add(m['redfish_counter']['continuity_evidence_id'],'power_counter_continuity')
    return req
def load_source_rows(p,manifest,bundle_dir):
    """Read exact declared source bytes and derive locator coverage. No attestation."""
    from .evidence_attestation import _read,_path,load_json_bytes
    c=p['contract']
    for k in SCOPE[:-1]:
        if c[k]!=manifest[k]:raise ValueError('signed topology envelope mismatch: '+k)
    expect='field_reported_unverified' if manifest['source_mode']=='field_reported' else 'synthetic_fixture'
    if c['source_mode']!=expect:raise ValueError('signed topology source mismatch')
    if integer(c['period_end_s'],'complete period end')>manifest['created_at_s']:raise ValueError('topology review signed before actual interval end')
    if p.get('interval_export_mode')=='signed-redfish-counter-jsonl-v1':
        return load_counter_rows(p,manifest,bundle_dir)
    if 'intervals' in p or 'counter_export' in p or p.get('interval_export_mode')!='signed-power-topology-jsonl-v1':raise ValueError('verified actual interval attachment required, no inline substitute')
    ref=p['interval_export'];name=ident(ref['manifest_path'],'topology export path');eid=ident(ref['export_evidence_id'],'topology export evidence')
    fs={f['path']:f for f in manifest['files'] if f['role']!='input_payload'}
    f=fs.get(name)
    if f is None or f['role']!=ROLE or f['sha256']!=ref['source_sha256']:raise ValueError('meter closure source identity/role/digest mismatch')
    n,h,raw=_read(_path(Path(bundle_dir).resolve(strict=True),name),f['size_bytes'],True)
    if n!=f['size_bytes'] or h!=f['sha256']:raise ValueError('source changed after verification')
    reader=BytesIO(raw);head=reader.readline(8193)
    if len(head)>8192:raise ValueError('oversized interval header')
    header=load_json_bytes(head)
    start=integer(c['period_start_s'],'period start');end=integer(c['period_end_s'],'period end');step=integer(c['interval_s'],'interval',1)
    if end<=start or (end-start)%step or step>60:raise ValueError('invalid signed complete interval period')
    count=(end-start)//step
    if header!=dict(schema='eaco-power-topology-jsonl-v1',scope={k:c[k] for k in SCOPE},export_evidence_id=eid,period_start_s=start,period_end_s=end,interval_s=step,interval_count=count):
        raise ValueError('signed actual interval export header mismatch')
    for key in ('period_start_s','period_end_s','interval_s','interval_count'):
        if type(header[key]) is not int:raise ValueError('invalid header time/count')
    docs=required_documents(p);required=dict(docs);auto=[];seen=set(required)
    def register(x,loc):
        x=ident(x,'actual topology source record')
        if x in seen:raise ValueError('duplicate actual source record or documentation identity')
        seen.add(x);required[x]=ROLE;auto.append(dict(evidence_id=x,manifest_path=name,record_locator=loc,source_sha256=h))
    register(eid,'line:1')
    rows=[];meters=p['meters']
    if not isinstance(meters,list) or not 1<=len(meters)<=4096 or count*len(meters)>50000:raise ValueError('signed interval export bounded total measurements')
    for j in range(count):
        rawline=reader.readline(1024*1024+1)
        if not rawline or len(rawline)>1024*1024:raise ValueError('incomplete or oversized actual interval line')
        r=load_json_bytes(rawline)
        if not isinstance(r,dict) or set(r)!= {'start_s','end_s','measurements','internal_losses'}:raise ValueError('actual interval record schema')
        if integer(r['start_s'],'start')!=start+j*step or integer(r['end_s'],'end')!=start+(j+1)*step:raise ValueError('actual interval chronology')
        if not isinstance(r['measurements'],list) or len(r['measurements'])!=len(meters) or not isinstance(r['internal_losses'],list) or len(r['internal_losses'])>len(meters):raise ValueError('invalid complete aligned channel records')
        for k,m in enumerate(r['measurements']):
            register(m['source_record_id'],f'line:{j+2}/measurements/{k}')
        for k,l in enumerate(r['internal_losses']):
            register(l['source_record_id'],f'line:{j+2}/internal_losses/{k}')
        rows.append(r)
        if len(required)>100000:raise ValueError('bounded signed source locator count')
    if reader.read(1):raise ValueError('unexpected extra actual interval records')
    return rows,required,auto,False

def load_counter_rows(p,manifest,bundle_dir):
    """Read exact cumulative source records after common envelope checks."""
    from .redfish_counter import exact_json,delta_rows
    from .evidence_attestation import _read,_path
    if 'intervals' in p or 'interval_export' in p:raise ValueError('no inline or mixed integrated interval source')
    c=p['contract'];ref=p['counter_export'];name=ident(ref['manifest_path'],'native counter attachment path');eid=ident(ref['export_evidence_id'],'native counter export evidence')
    fs={f['path']:f for f in manifest['files'] if f['role']!='input_payload'}
    f=fs.get(name)
    if f is None or f['role']!=COUNTER_ROLE or f['sha256']!=ref['source_sha256']:raise ValueError('native counter source identity/role/digest mismatch')
    n,h,raw=_read(_path(Path(bundle_dir).resolve(strict=True),name),f['size_bytes'],True)
    if n!=f['size_bytes'] or h!=f['sha256']:raise ValueError('native counter source changed after signature verification')
    reader=BytesIO(raw);head=reader.readline(8193)
    if len(head)>8192:raise ValueError('oversized native counter header')
    header=exact_json(head)
    start=integer(c['period_start_s'],'period start');end=integer(c['period_end_s'],'period end');step=integer(c['interval_s'],'interval',1)
    if end<=start or (end-start)%step or step>60:raise ValueError('complete aligned grid required')
    count=(end-start)//step
    if header!=dict(schema='eaco-redfish-counter-jsonl-v1',scope={k:c[k] for k in SCOPE},export_evidence_id=eid,period_start_s=start,period_end_s=end,interval_s=step,endpoint_count=count+1):
        raise ValueError('native counter export header scope mismatch')
    for key in ('period_start_s','period_end_s','interval_s','endpoint_count'):
        if type(header[key]) is not int:raise ValueError('native counter header integer time/count required')
    required=required_documents(p);auto=[];seen=set(required)
    def register(x,loc):
        x=ident(x,'native source record')
        if x in seen:raise ValueError('duplicate native record or documentation identity')
        seen.add(x);required[x]=COUNTER_ROLE
        auto.append(dict(evidence_id=x,manifest_path=name,record_locator=loc,source_sha256=h))
        if len(required)>100000:raise ValueError('bounded native source locator count')
    register(eid,'line:1')
    def iter_rows():
        for _ in range(count+1):
            line=reader.readline(1024*1024+1)
            if not line or len(line)>1024*1024:raise ValueError('incomplete or oversized native endpoint line')
            yield exact_json(line)
        if reader.read(1):raise ValueError('unexpected extra native source record')
    rows=delta_rows(c,p['meters'],iter_rows(),register)
    return rows,required,auto,True

def signed_review(p,manifest,bundle_dir):
    rows,required,auto,counter=load_source_rows(p,manifest,bundle_dir)
    if not isinstance(p.get('source_evidence_index'),list):raise ValueError('independent source document locator index required')
    index=_source_index_review(required,p['source_evidence_index']+auto,manifest)
    ans=evaluate(dict(contract=p['contract'],meters=p['meters'],intervals=rows))
    if counter:ans.update(signed_source_endpoints_parsed_from_verified_attachment=True,exact_cumulative_redfish_kwh_delta_mwh=True)
    else:ans['signed_source_intervals_parsed_from_verified_attachment']=True
    ans.update(signed_source_document_identity_locator_coverage_only=True,independent_document_semantics_verified_by_software=False)
    return index,ans
