"""Externally time-anchored, independent pre/post trial protocol binding.

Strict controlled trial with a fixed, preassigned pseudonymous offered
work roster. Not suitable for spontaneous future traffic unless that
roster is established independently before the trial. No raw requests,
answers or user identities. The timestamp verifies existence of the
signed protocol bytes before the earliest planned block, not correctness
of the design, legal status, causality or commercial success.
"""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal as D,localcontext
from .field_operations import ident,integer
from .evidence_attestation import canonical,load_json_bytes,manifest_digest,verify_bundle,review,_path,_read
from .switchback_review import assignment_hash
from .timestamp_anchor import verify_timestamp
from .joint_demand_portfolio import _source_index_review
SCOPE=('site_id','asset_config_id','meter_boundary_id','service_contract_id','electricity_account_id','currency','accounting_basis','source_mode')
TRIAL_FIELDS=SCOPE+('preregistered_design_evidence_id','randomized_assignment_evidence_id','primary_metric','block_duration_s','minimum_washout_s','minimum_observed_mean_contribution_increment','preregistered_one_sided_alpha','preregistered_monte_carlo_seed','preregistered_pairs','preregistered_assignment_sha256')
LEDGER_FIELDS=SCOPE+('schema','inventory_id','capacity_reservation_epoch_id','fixed_allocation_policy_id','period_start_s','period_end_s','meter_interval_s')
ROSTER_FIELDS=('work_id','block_id','offered_at_s','deadline_s','service_class','quality_contract_id','work_unit','role')
MANIFEST_CORE=('site_id','asset_config_id','inventory_id','capacity_reservation_epoch_id','meter_boundary_id')
def work_micro(v):
    if not isinstance(v,(str,int,D)) or isinstance(v,bool):raise ValueError('exact offered work quantity required')
    d=D(v)
    if not d.is_finite() or d<=0 or d>10**24:raise ValueError('bounded positive offered work')
    n,q=d.as_integer_ratio();u,r=divmod(n*10**6,q)
    if r:raise ValueError('offered work precision exceeds six decimals')
    return u

def policy_document_requirements(documents):
    """Freeze real underlying contract/safety policy document identities,
    not merely service and quality label strings."""
    if not isinstance(documents,dict) or set(documents)!={'service_contract_evidence_id','quality_contract_evidence_ids','independent_safety_policy_evidence_id','electricity_account_contract_evidence_id'}:
        raise ValueError('explicit pretrial service/quality/electrical/safety policy document scope required')
    d={}
    def add(i,role):
        i=ident(i,'frozen policy evidence ID')
        if i in d:raise ValueError('reused frozen policy evidence ID')
        d[i]=role
    add(documents['service_contract_evidence_id'],'trial_service_contract')
    add(documents['independent_safety_policy_evidence_id'],'trial_safety_contract')
    add(documents['electricity_account_contract_evidence_id'],'trial_electricity_contract')
    q=documents['quality_contract_evidence_ids']
    if not isinstance(q,dict) or not 1<=len(q)<=4096:raise ValueError('complete pretrial quality-contract document map')
    for k,i in q.items():ident(k,'quality contract ID');add(i,'trial_quality_contract')
    return d

def frozen_documents(design):
    c=design['trial'];l=design['ledger']
    a={ident(c['preregistered_design_evidence_id'],'trial design evidence'):'trial_design',
       ident(c['randomized_assignment_evidence_id'],'randomization evidence'):'trial_design',
       ident(l['fixed_allocation_policy_id'],'allocation policy evidence'):'allocation_policy'}
    if len(a)!=3:raise ValueError('distinct frozen design/randomization/allocation policy IDs required')
    policies=policy_document_requirements(design['frozen_protocol_documents'])
    if set(a)&set(policies):raise ValueError('design and policy evidence identities overlap')
    a.update(policies)
    return a

def project_design(c,l,pairs,work_rows,policy_documents):
    """Project only pretrial-known immutable fields from planned or realized
    structural records. All post outcome, meter and money fields excluded.
    Roster SHA is canonical sorted pseudonymous offered IDs/block/times/unit/
    quality/role/quantity, not a hash of prompt contents.
    """
    policy_document_requirements(policy_documents)
    t={k:c[k] for k in TRIAL_FIELDS};ledger={k:l[k] for k in LEDGER_FIELDS}
    if any(t[k]!=ledger[k] for k in SCOPE):raise ValueError('trial ledger frozen scope mismatch')
    canonical(t);canonical(ledger)
    plan=t['preregistered_pairs']
    if assignment_hash(plan)!=t['preregistered_assignment_sha256']:raise ValueError('frozen assignment hash mismatch')
    if not isinstance(plan,list) or not 8<=len(plan)<=256 or not isinstance(pairs,list) or len(pairs)!=len(plan):raise ValueError('complete fixed preregistered pairs required')
    by={ident(a['pair_id'],'planned pair ID'):a for a in plan}
    if len(by)!=len(plan):raise ValueError('duplicate planned pair ID')
    blocks={};pairs_out=[];seen=set()
    duration=integer(t['block_duration_s'],'frozen block duration',1);wash=integer(t['minimum_washout_s'],'frozen washout',1)
    lo=integer(ledger['period_start_s'],'frozen complete period start');hi=integer(ledger['period_end_s'],'frozen complete period end')
    step=integer(ledger['meter_interval_s'],'frozen meter interval',1)
    if hi<=lo or step>60 or lo%step or hi%step:raise ValueError('invalid frozen meter period')
    for pr in pairs:
        k=ident(pr['pair_id'],'actual pair ID')
        if k not in by or k in seen:raise ValueError('unplanned or duplicated offered pair')
        seen.add(k);expect=by[k];out=dict(pair_id=k)
        for side in ('first','second'):
            b=pr[side];bid=ident(b['block_id'],'preassigned trial block ID');a=integer(b['start_s'],'block start');z=integer(b['end_s'],'block end')
            if bid in blocks or z-a!=duration or not lo<=a<z<=hi or a%step or z%step or a!=expect[side+'_start_s']:
                raise ValueError('block ID/window does not match frozen pair')
            arm=b['arm']
            if expect['first_arm'] not in ('control','candidate') or arm!=(expect['first_arm'] if side=='first' else ('candidate' if expect['first_arm']=='control' else 'control')):
                raise ValueError('frozen randomized order mismatch')
            strata={}
            for s in b['strata']:
                key=tuple(ident(s[q],q) for q in ('service_class','quality_contract_id','work_unit','role'))
                if key in strata or key[-1] not in ('primary','optional'):raise ValueError('duplicate or invalid offered stratum')
                strata[key]=work_micro(s['offered_work'])
            if not strata:raise ValueError('empty offered stratum in fixed design')
            blocks[bid]=(a,z,strata)
            out[side]=dict(block_id=bid,start_s=a,end_s=z,arm=arm,strata=[dict(service_class=k[0],quality_contract_id=k[1],work_unit=k[2],role=k[3],offered_micro_units=v) for k,v in sorted(strata.items())])
        if out['second']['start_s']-out['first']['end_s']<wash or out['first']['strata']!=out['second']['strata']:
            raise ValueError('frozen washout or matched offered stratum mismatch')
        pairs_out.append(out)
    ordered=sorted((a,b,k) for k,(a,b,_) in blocks.items())
    if any(v[0]-u[1]<wash for u,v in zip(ordered,ordered[1:])):raise ValueError('insufficient frozen cross-block washout')
    if not isinstance(work_rows,list) or not 1<=len(work_rows)<=500000:raise ValueError('complete bounded preassigned offered work roster required')
    sums={k:{} for k in blocks};h=sha256();ids=set()
    # Canonical row sequence independent of export order; no actual
    # customer outcome fields or exact request contents included.
    for r in sorted(work_rows,key=lambda q:ident(q['work_id'],'pseudonymous planned work ID')):
        item={k:r[k] for k in ROSTER_FIELDS};wid=item['work_id'];bid=ident(item['block_id'],'planned block reference')
        if wid in ids or bid not in blocks:raise ValueError('duplicate or unknown preassigned offered work ID')
        ids.add(wid);a,z,ss=blocks[bid]
        offered=integer(item['offered_at_s'],'offered scheduled epoch');deadline=integer(item['deadline_s'],'deadline epoch')
        if not a<=offered<deadline<=z:raise ValueError('preassigned offered/deadline outside planned block')
        k=tuple(ident(item[x],x) for x in ('service_class','quality_contract_id','work_unit','role'))
        if k not in ss:raise ValueError('roster item outside frozen offered stratum')
        q=work_micro(r['work_quantity']);item['offered_micro_units']=q
        sums[bid][k]=sums[bid].get(k,0)+q
        h.update(canonical(item)+b'\n')
    if any(sums[bid]!=ss for bid,(_,_,ss) in blocks.items()):raise ValueError('planned roster amount does not reconcile to each offered stratum')
    if set(policy_documents['quality_contract_evidence_ids'])!={k[1] for _,_,ss in blocks.values() for k in ss}:raise ValueError('frozen quality contract document coverage differs from preassigned offered strata')
    if t['primary_metric']=='realized_incremental_contribution_including_grid_per_equal_duration_block':
        ledger['grid_market_account_id']=ident(l['grid_market_account_id'],'frozen grid account')
        res=l['site_grid_physical_resource_ids']
        if not isinstance(res,list) or len(set(res))!=len(res) or not res:raise ValueError('frozen unique grid resource inventory')
        ledger['site_grid_physical_resource_ids']=sorted(ident(x,'grid resource') for x in res)
    out=dict(schema='eaco-fixed-roster-trial-design-freeze-v1',cohort_design_mode='fixed_preassigned_pseudonymous_roster',trial=t,ledger=ledger,
        frozen_protocol_documents=policy_documents,pair_blocks=sorted(pairs_out,key=lambda x:x['pair_id']),offered_roster_count=len(ids),offered_roster_sha256=h.hexdigest(),earliest_block_start_s=ordered[0][0])
    frozen_documents(out);return out

def anchor_bytes(freeze_dir):
    root=Path(freeze_dir)
    if root.is_symlink() or not root.is_dir():raise ValueError('private real freeze directory required')
    root=root.resolve(strict=True)
    _,_,mb=_read(_path(root,'manifest.json'),1024*1024,True)
    _,sh,sb=_read(_path(root,'signatures.json'),1024*1024,True)
    m=load_json_bytes(mb);s=load_json_bytes(sb)
    digest=manifest_digest(m)
    if m['purpose']!='trial_design_freeze' or s['manifest_sha256']!=digest:raise ValueError('not a matching pretrial freeze manifest')
    # Timestamp imprint binds both canonical manifest (payload and all
    # preregistered doc SHA) and exact site/reviewer signature bytes.
    return canonical(dict(schema='eaco-trial-design-timestamp-anchor-v1',manifest_sha256=digest,exact_signatures_file_sha256=sh))

def _frozen_locations(p,manifest,required,index):
    by={f['path']:f for f in manifest['files'] if f['role']!='input_payload'}
    result={}
    for r in index:
        eid=r['evidence_id']
        if eid not in required:continue
        f=by.get(r['manifest_path'])
        if eid in result or f is None or f['role']!=required[eid] or f['sha256']!=r['source_sha256']:
            raise ValueError('frozen source document binding invalid')
        result[eid]=(r['source_sha256'],r['record_locator'],f['role'])
    if set(result)!=set(required):raise ValueError('missing frozen source document references')
    return result

def review_anchored_trial(freeze_dir,token_path,tsa_cert_path,tsa_policy,realized_dir,registry,as_of_s):
    if Path(freeze_dir).resolve(strict=True)==Path(realized_dir).resolve(strict=True):raise ValueError('pretrial and post-trial bundles must differ')
    anchor=anchor_bytes(freeze_dir)
    ts=verify_timestamp(anchor,token_path,tsa_cert_path,tsa_policy,as_of_s)
    att,m,p=verify_bundle(freeze_dir,registry,ts['timestamp_gen_time_floor_s'],True)
    if anchor_bytes(freeze_dir)!=anchor:raise ValueError('signed freeze changed during timestamp review')
    if m['purpose']!='trial_design_freeze' or m['source_mode']!=ts['source_mode']:raise ValueError('freeze/TSA policy source scope mismatch')
    design=p['design']
    if design['schema']!='eaco-fixed-roster-trial-design-freeze-v1' or design['cohort_design_mode']!='fixed_preassigned_pseudonymous_roster':raise ValueError('explicit strictly fixed roster design required')
    for k in MANIFEST_CORE:
        if design['ledger'][k]!=m[k]:raise ValueError('frozen manifest scope mismatch')
    expected_source='synthetic_fixture' if m['source_mode']=='synthetic_fixture' else 'field_metered'
    if design['trial']['source_mode']!=expected_source or design['ledger']['source_mode']!=expected_source:raise ValueError('frozen prospective ledger source mode mismatch')
    if ts['timestamp_conservative_upper_s']>=integer(design['earliest_block_start_s'],'earliest actual planned block'):
        raise ValueError('trusted timestamp upper uncertainty not strictly before all planned trial blocks')
    docs=frozen_documents(design)
    idx=_source_index_review(docs,p['source_evidence_index'],m)
    frozen_loc=_frozen_locations(p,m,docs,p['source_evidence_index'])
    def gate(real,rm):
        for k in MANIFEST_CORE+('source_mode',):
            if rm[k]!=m[k]:raise ValueError('post-trial/frozen manifest scope mismatch')
        if rm['created_at_s']<=ts['timestamp_conservative_upper_s']:raise ValueError('post-trial bundle not subsequent to anchor')
        observed=project_design(real['trial_contract'],real['ledger_contract'],real['pairs'],real['work_rows'],real['frozen_protocol_documents'])
        if canonical(observed)!=canonical(design):raise ValueError('realized trial design or offered roster differs from timestamp-frozen protocol')
        if _frozen_locations(real,rm,docs,real['source_evidence_index'])!=frozen_loc:
            raise ValueError('post-trial design/randomization/allocation source bytes or source locator differ from frozen documents')
    ans=review(realized_dir,registry,as_of_s,pre_ledger_check=gate)
    comparison=ans['offline_candidate'].get('switchback',{})
    return dict(status='anchored_fixed_roster_protocol_and_signed_ledger_review_completed',source_mode=m['source_mode'],
        post_trial_comparison_status=comparison.get('status','not_available'),
        post_trial_observed_statistical_gate_pass=comparison.get('observed_effect_and_preregistered_statistical_gate_pass'),
        timestamp=ts,pretrial_manifest_sha256=att['manifest_sha256'],frozen_document_source_index=idx,
        frozen_offered_roster_count=design['offered_roster_count'],frozen_offered_roster_sha256=design['offered_roster_sha256'],
        earliest_block_start_s=design['earliest_block_start_s'],post_trial_review=ans,
        commercial_verified=False,pilot_authorized=False,can_trade_or_actuate=False,
        scope='Offline RFC3161 exact imprint and pinned TSA signer; independently verified authority, certificate status and clock uncertainty required. Fixed preassigned roster only, author protocol and allocation-document bytes anchored before all trial blocks. Actual signed ledger and all existing hard gates retained; no causality, honest data, accepted customer work or commercial certification established by timestamp alone.')
