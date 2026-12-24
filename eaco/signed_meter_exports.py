"""Private manifest-bound compact interval meter record import.

Only for the signed retrospective same-account separate-meter ledger.
The actual attachment is parsed and re-hashed, not just located by an
operator-supplied string. A record's locator is derived from its real
JSONL line. Other work, financial and safety evidence still requires
independent explicit index. No file write, upload, external connection,
or production command. Compact transport, not a streaming solver.
"""
from pathlib import Path
from io import BytesIO
from .field_operations import ident,integer,boolean
from .commercial_ledger_review import SCOPE as SITE_SCOPE

UTILITY_SCOPE=('site_id','asset_config_id','meter_boundary_id','electricity_account_id','currency','accounting_basis','source_mode')

def _load(root,files,ref,contract,kind,expected_evidence,used):
    from .evidence_attestation import _read,_path,load_json_bytes
    path=ident(ref['manifest_path'],'compact meter manifest path')
    if path in used:raise ValueError('compact meter source file reused for another metered boundary')
    used.add(path)
    f=files.get(path)
    if f is None or f['role']!='meter_export' or f['sha256']!=ref['source_sha256']:raise ValueError('compact meter source role/digest mismatch')
    if ref['record_kind']!=kind or ref['export_evidence_id']!=expected_evidence:raise ValueError('compact meter export binding mismatch')
    # Re-open verified source without following symlinks, and re-check
    # bytes after verification (no dependency on live source path state).
    n,h,data=_read(_path(root,path),f['size_bytes'],True)
    if n!=f['size_bytes'] or h!=f['sha256']:raise ValueError('compact meter source changed after signature verification')
    reader=BytesIO(data);header_line=reader.readline(8193)
    if len(header_line)>8192:raise ValueError('compact meter header too long')
    hd=load_json_bytes(header_line)
    if hd['schema']!='eaco-compact-meter-jsonl-v1' or hd['record_kind']!=kind or hd['export_evidence_id']!=expected_evidence:raise ValueError('compact meter header identity mismatch')
    scope={k:contract[k] for k in (SITE_SCOPE if kind=='site_facility_it' else UTILITY_SCOPE)}
    if hd['scope']!=scope:raise ValueError('compact meter export authoritative scope mismatch')
    start=integer(contract['period_start_s'],'period start');end=integer(contract['period_end_s'],'period end');step=integer(contract['meter_interval_s'],'meter step',1)
    if end<=start or (end-start)%step or step>60:raise ValueError('invalid compact meter period')
    count=(end-start)//step
    if not 1<=count<=200000 or integer(hd['period_start_s'],'export header start')!=start or integer(hd['period_end_s'],'export header end')!=end or integer(hd['meter_interval_s'],'export header step',1)!=step or type(hd['record_count']) is not int or hd['record_count']!=count:raise ValueError('compact meter coverage header differs from actual complete period')
    source=lambda eid,loc:dict(evidence_id=eid,manifest_path=path,record_locator=loc,source_sha256=h)
    index=[source(expected_evidence,'line:1')];rows=[];ids=set()
    for i in range(count):
        raw=reader.readline(4097)
        if not raw or len(raw)>4096:raise ValueError('missing or oversized compact meter record')
        t=load_json_bytes(raw)
        if not isinstance(t,list) or len(t)!=(7 if kind=='site_facility_it' else 5):raise ValueError('compact meter record shape')
        a=integer(t[0],'compact start');b=integer(t[1],'compact end')
        if a!=start+i*step or b!=a+step:raise ValueError('compact meter chronology gap/reorder')
        eid=ident(t[2],'raw meter evidence ID')
        if eid in ids or eid==expected_evidence:raise ValueError('duplicate compact interval record ID')
        ids.add(eid);index.append(source(eid,f'line:{i+2}'))
        row=dict(**scope,start_s=a,end_s=b)
        if kind=='site_facility_it':
            row.update(meter_record_id=eid,facility_wh=integer(t[3],'facility Wh'),it_wh=integer(t[4],'IT Wh'),
                actual_interval_meter_measurement_verified=boolean(t[5],'actual site reading verified'),facility_and_it_boundaries_consistent_verified=boolean(t[6],'same site meter scope'))
        else:
            row.update(utility_import_meter_record_id=eid,utility_import_wh=integer(t[3],'actual utility Wh'),
                actual_utility_import_meter_verified=boolean(t[4],'actual utility reading verified'))
        rows.append(row)
    if reader.read(1):raise ValueError('unexpected extra compact meter records')
    return rows,index

def hydrate_source_rows(p,manifest,bundle_dir):
    """Read exact bytes under the explicitly declared manifest inventory.
    No signature verification in this parser; no external source paths.
    IDs for exact parsed row locators derived automatically.
    No caller-provided inline substitute is allowed in compact mode."""
    if p.get('meter_export_mode')!='signed-compact-meter-rows-v1' or p['ledger_contract']['schema']!='eaco-commercial-ledger-v3-separate-demand' or p.get('separate_demand') is None or p.get('demand_contract') is not None:raise ValueError('compact mode requires explicit separate-demand ledger schema')
    if 'meter_rows' in p:raise ValueError('compact mode cannot include inline site meter rows')
    lc=p['ledger_contract'];root=Path(bundle_dir).resolve(strict=True)
    files={x['path']:x for x in manifest['files'] if x['role']!='input_payload'}
    if not isinstance(p.get('source_evidence_index'),list):raise ValueError('complete nonmeter evidence locator index required')
    idx=p['source_evidence_index'];used=set()
    rows,entries=_load(root,files,p['site_meter_export'],lc,'site_facility_it',lc['meter_complete_scope_evidence_id'],used)
    p['meter_rows']=rows;idx.extend(entries)
    total=0
    for m in p['separate_demand']['components']:
        if 'meter_rows' in m:raise ValueError('compact mode cannot mix inline separate utility meter rows')
        c=m['contract'];rows,entries=_load(root,files,m['meter_export'],c,'separate_utility_import',c['utility_import_meter_evidence_id'],used)
        total+=len(rows)
        if total>500000:raise ValueError('bounded full separate meter exports')
        m['meter_rows']=rows;idx.extend(entries)
    # This marker is private in-memory workflow metadata, not trusted from
    # the signed input. The public direct CLI cannot claim parsed files.
    return p


def hydrate_signed(p,manifest,bundle_dir):
    """Existing entry after external manifest/signature verification."""
    return hydrate_source_rows(p,manifest,bundle_dir)
