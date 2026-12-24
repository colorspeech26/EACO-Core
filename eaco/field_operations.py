"""Read-only paired field operations review, independent evidence required.
No billing, customer acceptance or market action. Common offered cohort must
be matched explicitly. Unit values are supplied recognized invoice amounts,
not assumed from allocated GPU-hours, estimated prices or simulator output.
"""
from decimal import Decimal, InvalidOperation
from math import isfinite,ceil

def dec(v,key):
    if isinstance(v,bool) or not isinstance(v,(str,int,Decimal)):
        raise ValueError(f'{key}: decimal string or integer required')
    try:x=Decimal(v)
    except InvalidOperation:raise ValueError(f'{key}: invalid decimal')
    if not x.is_finite() or x<0:raise ValueError(f'{key}: nonnegative finite amount required')
    return x

def num(v,k,lo=0):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v) or v<lo:
        raise ValueError(f'{k}: invalid nonnegative number')
    return v

def ident(v,k):
    if not isinstance(v,str) or not v.strip():raise ValueError(f'{k}: evidence or identifier required')
    return v

def boolean(v,k):
    if type(v) is not bool:raise ValueError(f'{k}: boolean required')
    return v

def integer(v,k,lo=0):
    if type(v) is not int or v<lo:raise ValueError(f'{k}: integer required')
    return v

def percentile(x,p):
    return sorted(x)[ceil(len(x)*p)-1] if x else None

def contract(c):
    if c['currency'] not in ('CNY','EUR','USD'):raise ValueError('explicit supported currency required')
    if c['accounting_basis'] not in ('tax_exclusive','tax_inclusive'):raise ValueError('accounting basis required')
    for k in ('meter_boundary_id','asset_config_id','service_contract_id','electricity_contract_id','accounting_contract_id','independent_review_id'):
        ident(c[k],k)
    integer(c['period_seconds'],'period_seconds',1)
    integer(c['meter_interval_s'],'meter_interval_s',1)
    if c['period_seconds']%c['meter_interval_s']:raise ValueError('period must contain complete intervals')
    if c['meter_interval_s']>60:raise ValueError('this engineering screen requires at most 60s site interval meter data')
    for k in ('site_max_kw','primary_p99_s','primary_max_wait_s','optional_p99_s','optional_max_wait_s'):
        num(c[k],k)
    boolean(c['optional_rejection_allowed'],'optional_rejection_allowed')
    if c['site_max_kw']<=0:raise ValueError('positive site electrical bound required')
    return c

def summarize(c,frame):
    if frame['source_mode'] not in ('field_metered','synthetic_fixture'):raise ValueError('explicit field/synthetic evidence mode required')
    evidence=frame['evidence']
    for k in ('meter_export_id','calibration_id','safety_audit_id','job_acceptance_ledger_id','customer_invoice_id','power_invoice_id','operating_cost_ledger_id'):
        ident(evidence[k],k)
    for k in ('meter_boundary_id','asset_config_id','service_contract_id','electricity_contract_id','accounting_contract_id'):
        if frame[k]!=c[k]:raise ValueError(f'frame and comparator contract mismatch: {k}')
    if frame['currency']!=c['currency'] or frame['accounting_basis']!=c['accounting_basis']:raise ValueError('currency/accounting basis mismatch')
    start=integer(frame['period_start_s'],'period_start_s');end=integer(frame['period_end_s'],'period_end_s')
    if end-start!=c['period_seconds'] or not boolean(frame['complete_billing_period'],'complete_billing_period'):
        raise ValueError('complete billing period required')
    dt=c['meter_interval_s'];rows=frame['meter_intervals']
    if not isinstance(rows,list) or len(rows)!=(end-start)//dt:raise ValueError('incomplete meter coverage')
    site=it=0.;peak=0.;phys=True
    for i,r in enumerate(rows):
        if integer(r['timestamp_s'],'timestamp_s')!=start+i*dt:raise ValueError('meter interval order/coverage mismatch')
        f=num(r['facility_kwh'],'facility_kwh');g=num(r['it_kwh'],'it_kwh')
        if g>f+1e-9:raise ValueError('IT exceeds whole-site meter')
        site+=f;it+=g;pk=f*3600/dt;peak=max(peak,pk)
        phys &= boolean(r['calibration_valid'],'calibration_valid') and boolean(r['independent_safety_valid'],'independent_safety_valid') and boolean(r['actuator_limits_valid'],'actuator_limits_valid') and boolean(r['electrical_transient_gate_valid'],'electrical_transient_gate_valid') and pk<=c['site_max_kw']+1e-9
    costs=frame['costs'];bill=dec(costs['electricity_invoice_net'],'electricity_invoice_net');other=dec(costs['other_variable_operating_cost'],'other_variable_operating_cost')
    charges=dec(costs['customer_credit_penalty'],'customer_credit_penalty')
    offered={};acceptance_ids=set();invoice_lines=set();groups={k:{'offered':0,'delivered':0,'rejected':0,'failed':0,'late':0,'open':0,'wait':[],'work':{},'gross':Decimal(0)} for k in ('primary','optional')}
    for j in frame['jobs']:
        jid=ident(j['job_id'],'job_id');role=j['service_class'];state=j['state']
        if jid in offered or role not in groups or state not in ('accepted','rejected','failed','cancelled','open'):raise ValueError('duplicate/invalid job/class/state')
        qc=ident(j['quality_contract_id'],'quality_contract_id');lineage=ident(j['input_lineage_id'],'input_lineage_id');unit=ident(j['work_unit'],'work_unit')
        w=dec(j['offered_work_units'],'offered_work_units')
        if w<=0:raise ValueError('positive offered work required')
        sub=integer(j['submit_offset_s'],'submit_offset_s');due=integer(j['deadline_offset_s'],'deadline_offset_s')
        if not sub<due<=c['period_seconds']:raise ValueError('this paired screen requires all offered cohort deadlines inside period')
        offered[jid]=(role,qc,lineage,unit,w,sub,due)
        g=groups[role];g['offered']+=1
        accepted=dec(j['accepted_work_units'],'accepted_work_units');revenue=dec(j['recognized_gross_invoice'],'recognized_gross_invoice')
        quality=boolean(j['quality_verified'],'quality_verified')
        if state=='accepted':
            acceptance=ident(j['customer_acceptance_id'],'customer_acceptance_id')
            line=ident(j['customer_invoice_line_id'],'customer_invoice_line_id')
            if acceptance in acceptance_ids or line in invoice_lines:raise ValueError('duplicate acceptance or recognized invoice line')
            acceptance_ids.add(acceptance);invoice_lines.add(line)
            s=integer(j['start_offset_s'],'start_offset_s');f=integer(j['finish_offset_s'],'finish_offset_s')
            if not sub<=s<=f<=c['period_seconds'] or not quality or accepted!=w:raise ValueError('accepted work requires complete verified output and chronology')
            g['wait'].append(s-sub)
            if f>due:
                g['late']+=1
                if revenue:raise ValueError('late job revenue excluded from qualified contribution screen')
            else:
                g['delivered']+=1;unit_key=unit+' | '+qc;g['work'][unit_key]=g['work'].get(unit_key,Decimal(0))+accepted;g['gross']+=revenue
        else:
            if accepted or revenue or quality:raise ValueError('nonaccepted work cannot receive recognition')
            g['rejected' if state in ('rejected','cancelled') else state]+=1
    if not groups['primary']['offered']:raise ValueError('primary cohort required')
    primary=groups['primary'];optional=groups['optional']
    primary_p99=percentile(primary['wait'],.99);optional_p99=percentile(optional['wait'],.99)
    primary_ok=primary['delivered']==primary['offered'] and primary_p99 is not None and primary_p99<=c['primary_p99_s'] and max(primary['wait'])<=c['primary_max_wait_s']
    optional_ok=(c['optional_rejection_allowed'] or optional['rejected']==0) and optional['failed']==optional['late']==optional['open']==0 and (not optional['wait'] or (optional_p99<=c['optional_p99_s'] and max(optional['wait'])<=c['optional_max_wait_s']))
    gross=sum(g['gross'] for g in groups.values())
    if gross!=dec(costs['customer_gross_invoice_control_total'],'customer_gross_invoice_control_total'):raise ValueError('recognized lines do not reconcile to cohort invoice gross control total')
    margin=gross-bill-other-charges
    return {'offered':offered,'groups':groups,'physical_gate':bool(phys),'primary_sla_gate':bool(primary_ok),'optional_sla_gate':bool(optional_ok),'facility_kwh':site,'it_kwh':it,'peak_interval_kw':peak,'electricity_invoice_net':bill,'other_variable_operating_cost':other,'customer_credit_penalty':charges,'recognized_gross_invoice':gross,'contribution':margin,'primary_queue_p99_s':primary_p99,'optional_queue_p99_s':optional_p99}

def evaluate(c,base,candidate):
    c=contract(c)
    if base['source_mode']!=candidate['source_mode']:raise ValueError('cannot compare field data with a synthetic fixture')
    b=summarize(c,base);a=summarize(c,candidate)
    matched=a['offered']==b['offered']
    gates={'same_offered_cohort':matched,'both_physical':a['physical_gate'] and b['physical_gate'],'both_primary_sla':a['primary_sla_gate'] and b['primary_sla_gate'],'both_optional_sla':a['optional_sla_gate'] and b['optional_sla_gate']}
    gates['same_primary_invoice_basis']=a['groups']['primary']['gross']==b['groups']['primary']['gross']
    qualified=all(gates.values())
    field=base['source_mode']==candidate['source_mode']=='field_metered'
    if field:
        separated=base['period_end_s']<=candidate['period_start_s'] or candidate['period_end_s']<=base['period_start_s']
        independent_records=all(base['evidence'][k]!=candidate['evidence'][k] for k in ('meter_export_id','job_acceptance_ledger_id','customer_invoice_id','power_invoice_id','operating_cost_ledger_id'))
        gates['separate_field_periods_and_records']=separated and independent_records
        qualified=all(gates.values())
    def display(r):
        r=dict(r);r.pop('offered')
        for g in r['groups'].values():
            g['queue_p99_s']=percentile(g.pop('wait'),.99)
        return r
    delta=a['contribution']-b['contribution'] if qualified else None
    work=None
    if qualified:
        x=a['groups']['optional']['work'];y=b['groups']['optional']['work']
        work={k:x.get(k,Decimal(0))-y.get(k,Decimal(0)) for k in sorted(x.keys()|y.keys())}
    return {'currency':c['currency'],'accounting_basis':c['accounting_basis'],'baseline':display(b),'candidate':display(a),'gates':gates,'paired_comparison_gate':qualified,'qualified_for_independent_review':qualified and field,'incremental_contribution':delta,'incremental_optional_work_by_verified_unit':work,'commercial_verified':False,'scope':'supplied evidence IDs and amounts not independently authenticated; complete paired field comparison review aid, never automatic commercial approval'}
