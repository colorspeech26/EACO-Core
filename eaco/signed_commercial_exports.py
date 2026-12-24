"""Private signed accepted-work / actual statement / allocation exports.

Transport for the existing retrospective ledger, not a way to turn
engine success or estimated GPU hours into accepted customer work.
No prompts, completions, request bodies, or external content links.
Every source row is parsed from the signed exact bytes and its evidence
locator is the actual line. The semantic truth of acceptance/invoices
still requires the independent site reviewers. No network, market action,
or editing statements.
"""
from pathlib import Path
from io import BytesIO
from .field_operations import ident,integer
from .commercial_ledger_review import SCOPE

WORK_COLUMNS=('work_id','unique_customer_outcome_evidence_id','block_id','offered_at_s',
    'completed_at_s','deadline_s','service_class','quality_contract_id','work_unit','role',
    'work_quantity','state','customer_accepted_on_time','accepted_quality_verified','started_at_s','accepted_at_s','acceptance_record_id','outcome_reason')
LINE_COLUMNS=('line_id','signed_minor','electricity_component_type','direct_variable_attribution_not_shared_peak_verified',
    'fixed_unaffected_evidence_id','fixed_charge_same_under_both_policies_verified',
    'billed_component_id','actual_utility_meter_boundary_id')
ALLOC_COLUMNS=('line_id','allocation_evidence_id','block_id','signed_minor','allocation_method',
    'allocation_policy_id','allocation_as_stated_independently_verified','outside_nontrial_scope_verified',
    'work_id','grid_event_id')
DOC_REQUIRED=set(SCOPE)|{'document_id','statement_evidence_id','actual_finalized_statement_verified',
    'complete_line_items_verified','same_account_and_tax_basis_verified','statement_period_start_s',
    'statement_period_end_s','issued_at_s','category','statement_total_minor'}
DOC_ELECTRIC={'actual_utility_statement_account_id','actual_statement_scope_mapping_evidence_id',
              'actual_account_statement_scope_and_meter_line_identity_verified'}

MAX_WORK=500000
MAX_LINES=500000
MAX_ALLOC=1000000
MAX_COMMERCIAL_RECORDS=1200000
MAX_INDEX=1800000

def _read_rows(root,files,ref,expected_header,role,record_kind,columns,limit,id_col,used,index,*,required,keep_null=()):
    from .evidence_attestation import _read,_path,load_json_bytes,canonical
    path=ident(ref['manifest_path'],'commercial source manifest path')
    if path in used:raise ValueError('commercial source file reused for another export')
    used.add(path)
    f=files.get(path)
    if f is None or f['role']!=role or f['sha256']!=ref['source_sha256']:raise ValueError('commercial source role or digest mismatch')
    eid=ident(ref['export_evidence_id'],'commercial export evidence ID')
    if ref['record_kind']!=record_kind or eid!=expected_header['export_evidence_id']:raise ValueError('commercial source export identity mismatch')
    count=integer(ref['record_count'],'declared records',1)
    if count>limit:raise ValueError('complete bounded commercial export')
    n,h,data=_read(_path(root,path),f['size_bytes'],True)
    if n!=f['size_bytes'] or h!=f['sha256']:raise ValueError('commercial source changed after signature verification')
    reader=BytesIO(data);line=reader.readline(16385)
    if not line or len(line)>16384:raise ValueError('missing or oversized commercial source header')
    header=load_json_bytes(line)
    expected=dict(schema='eaco-compact-commercial-jsonl-v1',record_kind=record_kind,
        columns=list(columns),record_count=count,**expected_header)
    if canonical(header)!=canonical(expected):raise ValueError('commercial source authoritative header scope or field list mismatch')
    def entry(e,loc):return dict(evidence_id=e,manifest_path=path,record_locator=loc,source_sha256=h)
    index.append(entry(eid,'line:1'));ids={eid}
    rows=[]
    for i in range(count):
        raw=reader.readline(8193)
        if not raw or len(raw)>8192:raise ValueError('missing or oversized commercial source record')
        t=load_json_bytes(raw)
        if not isinstance(t,list) or len(t)!=len(columns):raise ValueError('commercial source record shape')
        d={k:v for k,v in zip(columns,t) if v is not None or k in keep_null}
        if not required<=d.keys():raise ValueError('commercial source required fields missing')
        key=ident(d[id_col],'commercial evidence record ID')
        if len(key)>512 or key in ids:raise ValueError('duplicate or oversized commercial record evidence ID')
        ids.add(key);index.append(entry(key,f'line:{i+2}'))
        rows.append(d)
    if reader.read(1):raise ValueError('unexpected extra commercial source records')
    return rows

def statement_header(doc):
    head={k:v for k,v in doc.items() if k not in ('lines','statement_line_export','statement_allocation_export','allocation_export_evidence_id')}
    required=DOC_REQUIRED | (DOC_ELECTRIC if head.get('category')=='electricity' else set())
    if set(head)!=required:raise ValueError('compact statement header requires exact documented fields')
    return head

def hydrate_source_rows(p,manifest,bundle_dir):
    """Read exact manifest-bound exports in memory. This parser does not
    verify signatures. All source index entries for parsed records are
    derived from actual bytes, and
    cannot be substituted by user supplied inline work or allocations.
    A temporary disk-backed work identity/revenue index is used later;
    this version is bounded, not unbounded streaming for all records."""
    if p.get('commercial_export_mode')!='signed-compact-commercial-rows-v1' or p['ledger_contract']['schema']!='eaco-commercial-ledger-v3-separate-demand' or p.get('separate_demand') is None or p.get('demand_contract') is not None:raise ValueError('compact commercial mode requires explicit separate-demand ledger schema')
    if 'work_rows' in p:raise ValueError('compact commercial mode cannot mix inline work records')
    lc=p['ledger_contract'];c=p['trial_contract'];root=Path(bundle_dir).resolve(strict=True)
    files={x['path']:x for x in manifest['files'] if x['role']!='input_payload'}
    if not isinstance(p.get('source_evidence_index'),list):raise ValueError('complete other evidence locator index required')
    idx=p['source_evidence_index'];used=set()
    work_head=dict(export_evidence_id=lc['work_complete_scope_evidence_id'],
        scope={k:lc[k] for k in SCOPE},period_start_s=lc['period_start_s'],
        period_end_s=lc['period_end_s'],preregistered_assignment_sha256=c['preregistered_assignment_sha256'])
    rows=_read_rows(root,files,p['work_export'],work_head,'work_export','accepted_work_outcomes',WORK_COLUMNS,MAX_WORK,
        'unique_customer_outcome_evidence_id',used,idx,required=set(WORK_COLUMNS),keep_null={'completed_at_s','started_at_s','accepted_at_s','acceptance_record_id'})
    for r in rows:r.update(work_head['scope'])
    p['work_rows']=rows;total=len(rows);line_count=alloc_count=0
    if not isinstance(p['documents'],list) or not 1<=len(p['documents'])<=10000:raise ValueError('complete bounded actual statement headers')
    for doc in p['documents']:
        if 'lines' in doc:raise ValueError('compact commercial mode cannot mix inline statement lines or allocations')
        head=statement_header(doc)
        statement_head=dict(export_evidence_id=doc['statement_evidence_id'],statement_header=head)
        lines=_read_rows(root,files,doc['statement_line_export'],statement_head,'statement_export','actual_statement_lines',
            LINE_COLUMNS,MAX_LINES,'line_id',used,idx,required={'line_id','signed_minor'})
        allocation_head=dict(export_evidence_id=doc['allocation_export_evidence_id'],statement_header=head,
            allocation_policy_id=lc['fixed_allocation_policy_id'])
        alloc=_read_rows(root,files,doc['statement_allocation_export'],allocation_head,'allocation_export','statement_allocations',
            ALLOC_COLUMNS,MAX_ALLOC,'allocation_evidence_id',used,idx,
            required={'line_id','allocation_evidence_id','block_id','signed_minor','allocation_method','allocation_policy_id','allocation_as_stated_independently_verified'})
        line_count+=len(lines);alloc_count+=len(alloc);total+=len(lines)+len(alloc)
        if len(idx)>MAX_INDEX or total>MAX_COMMERCIAL_RECORDS or line_count>MAX_LINES or alloc_count>MAX_ALLOC:raise ValueError('bounded combined full commercial source records')
        by={}
        for line in lines:
            k=ident(line['line_id'],'actual invoice line ID')
            if k in by:raise ValueError('duplicate actual invoice line ID')
            by[k]=line;line['allocations']=[]
        for a in alloc:
            k=ident(a.pop('line_id'),'allocation line binding')
            if k not in by:raise ValueError('allocation refers to absent actual statement line')
            by[k]['allocations'].append(a)
        if any(not x['allocations'] for x in lines):raise ValueError('every actual statement line needs complete allocation rows')
        doc['lines']=lines
    if len(idx)>MAX_INDEX:raise ValueError('bounded signed source locator set')
    return p


def hydrate_signed(p,manifest,bundle_dir):
    """Existing entry after external manifest/signature verification."""
    return hydrate_source_rows(p,manifest,bundle_dir)
