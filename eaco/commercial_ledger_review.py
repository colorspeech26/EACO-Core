"""Private, read-only detailed bill/accepted-work/meter reconciliation.

A common meter/account/asset/window and currency must match every record.
The whole statement, including non-trial allocations, reconciles exactly.
Only accepted, on-time, quality-verified work can back revenue attributed
to a trial block. Observed contribution is conditional on independently
authenticated data and a fixed allocation policy; it is not incremental
physical cost, legal tariff verification, or commercial authorization.
"""
from collections import defaultdict
from bisect import bisect_right
from time import time
from decimal import Decimal as D
from .field_operations import ident,integer,boolean,dec
from .capacity_evidence import yes
from .switchback_review import evaluate as switchback,minor
CATEGORIES=('electricity','other_variable','customer_penalty','customer_revenue')
GRID_CATEGORIES=('grid_credit','grid_penalty')
STATES=('accepted_on_time_work','failed_late_or_cancelled_work','rejected_work','unresolved_work')
SCOPE=('site_id','asset_config_id','meter_boundary_id','service_contract_id','electricity_account_id','currency','accounting_basis','source_mode')
OUTSIDE='outside_nontrial'
ZERO=D(0)

def bounded_list(x,name,limit,minimum=1):
    if not isinstance(x,list) or not minimum<=len(x)<=limit:raise ValueError(f'{name}: bounded list required')
    return x

def sint(x,k):
    if type(x) is not int or abs(x)>10**12:raise ValueError(f'{k}: exact bounded signed minor units required')
    return x

def exact_scope(c,r):
    for k in SCOPE:
        if c[k]!=r[k]:raise ValueError('ledger scope mismatch: '+k)

def distinct(s,v,k):
    x=ident(v,k)
    if x in s:raise ValueError('duplicate '+k)
    s.add(x);return x

def trial_reconcile(trial_contract,pairs,ledger_contract,meter_rows,work_rows,documents,grid_events=None,demand_contract=None,separate_demand=None,*,compact_commercial_verified=False):
    """Normal private inline limits remain unchanged. The larger path is
    used only by the signed attachment parser after exact byte checks."""
    from .work_reconciliation_index import MemoryIndex,DiskIndex
    from decimal import localcontext
    with (DiskIndex() if compact_commercial_verified else MemoryIndex()) as work_index,localcontext() as ctx:
        if compact_commercial_verified:ctx.prec=50
        return _trial_reconcile(trial_contract,pairs,ledger_contract,meter_rows,work_rows,documents,grid_events,demand_contract,separate_demand,work_index=work_index,compact_commercial_verified=compact_commercial_verified)

def _trial_reconcile(trial_contract,pairs,ledger_contract,meter_rows,work_rows,documents,grid_events=None,demand_contract=None,separate_demand=None,*,work_index,compact_commercial_verified=False):
    c=trial_contract;lc=ledger_contract
    if lc['schema']!=('eaco-commercial-ledger-v3-separate-demand' if separate_demand is not None else 'eaco-commercial-ledger-v2') or (separate_demand is not None and demand_contract is not None):raise ValueError('explicit commercial ledger schema; single and separate demand scopes cannot be mixed')
    exact_scope(c,lc)
    grid=c['primary_metric']=='realized_incremental_contribution_including_grid_per_equal_duration_block'
    categories=CATEGORIES+GRID_CATEGORIES if grid else CATEGORIES
    if grid:
        yes(c,'grid_inclusive_metric_preregistered_verified','grid_credit_penalty_excluded_from_electricity_bill_verified')
        yes(lc,'complete_finalized_grid_events_verified','grid_credit_penalty_excluded_from_electricity_and_other_statements_verified','independent_physical_grid_resource_mapping_verified','complete_cross_program_event_ledger_verified')
        ident(lc['grid_market_account_id'],'market account')
        for k in ('grid_resource_inventory_evidence_id','grid_statement_complete_evidence_id','cross_program_ledger_complete_evidence_id'):ident(lc[k],k)
        if not isinstance(lc['site_grid_physical_resource_ids'],list) or not lc['site_grid_physical_resource_ids'] or len(set(lc['site_grid_physical_resource_ids']))!=len(lc['site_grid_physical_resource_ids']):raise ValueError('unique actual grid physical resource scope required')
        for q in lc['site_grid_physical_resource_ids']:ident(q,'physical grid resource')
    elif grid_events is not None:raise ValueError('grid event input not permitted for compute-only primary metric')
    if c['source_mode'] not in ('synthetic_fixture','field_metered'):raise ValueError('explicit field/synthetic evidence mode')
    for k in ('inventory_id','capacity_reservation_epoch_id','fixed_allocation_policy_id','ledger_export_id','statement_complete_scope_evidence_id','meter_complete_scope_evidence_id','work_complete_scope_evidence_id','independent_reconciliation_review_evidence_id'):
        ident(lc[k],k)
    yes(lc,'complete_statement_documents_and_adjustments_verified','complete_contiguous_meter_export_verified','all_offered_work_records_in_trial_verified','independent_allocation_policy_fixed_before_trial_verified','billing_recognition_and_customer_outcome_policy_verified','outside_allocations_explicitly_verified','ledger_meter_point_and_clock_verified')
    lo=integer(lc['period_start_s'],'ledger start');hi=integer(lc['period_end_s'],'ledger end');step=integer(lc['meter_interval_s'],'meter step',1)
    asof=integer(lc['review_as_of_s'],'ledger review time')
    if asof<hi or (c['source_mode']=='field_metered' and asof>int(time())+2):raise ValueError('review before period end or field review in future')
    if hi<=lo or step>60 or lo%step or hi%step or (hi-lo)//step>200000:raise ValueError('positive bounded complete aligned meter period, <=60 s')
    blockmap={}
    for pair in bounded_list(pairs,'pairs',256,8):
        for b in (pair['first'],pair['second']):
            exact_scope(c,b);bid=ident(b['block_id'],'block ID')
            a=integer(b['start_s'],'block start');z=integer(b['end_s'],'block end')
            if bid==OUTSIDE or bid in blockmap or not lo<=a<z<=hi or a%step or z%step:raise ValueError('block ID or ledger interval mismatch')
            blockmap[bid]=dict(block=b,energy_wh=0,it_wh=0,meter_records=0,work={},money={k:0 for k in categories},money_seen=set())
    ordered=sorted((v['block']['start_s'],v['block']['end_s'],bid) for bid,v in blockmap.items())
    if any(b[0]<a[1] for a,b in zip(ordered,ordered[1:])):raise ValueError('block intervals overlap')
    times=[x[0] for x in ordered]
    def locate(t):
        j=bisect_right(times,t)-1
        return ordered[j][2] if j>=0 and t<ordered[j][1] else OUTSIDE
    outside={'energy_wh':0,'it_wh':0,'meter_records':0,'money':{k:0 for k in categories}}
    seen_meter=set()
    if len(bounded_list(meter_rows,'meter rows',200000))!=(hi-lo)//step:raise ValueError('meter coverage count mismatch')
    for i,r in enumerate(meter_rows):
        exact_scope(c,r)
        if integer(r['start_s'],'meter start')!=lo+i*step or integer(r['end_s'],'meter end')!=lo+(i+1)*step:raise ValueError('meter missing/reordered/overlapping interval')
        distinct(seen_meter,r['meter_record_id'],'meter record ID')
        yes(r,'actual_interval_meter_measurement_verified','facility_and_it_boundaries_consistent_verified')
        f=integer(r['facility_wh'],'facility Wh');it=integer(r['it_wh'],'IT Wh')
        if it>f or f>10**12:raise ValueError('IT exceeds facility or meter range')
        bid=locate(r['start_s']);v=outside if bid==OUTSIDE else blockmap[bid]
        v['energy_wh']+=f;v['it_wh']+=it;v['meter_records']+=1
    # Individual offered outcomes, no work quantity invented from power.
    for r in bounded_list(work_rows,'work records',500000 if compact_commercial_verified else 200000):
        exact_scope(c,r)
        wid=ident(r['work_id'],'work ID')
        work_eid=ident(r['unique_customer_outcome_evidence_id'],'work evidence ID')
        offered=integer(r['offered_at_s'],'work offered time');bid=locate(offered)
        if bid==OUTSIDE or r['block_id']!=bid:raise ValueError('work offered outside stated trial block')
        v=blockmap[bid];b=v['block']
        key=tuple(ident(r[k],k) for k in ('service_class','quality_contract_id','work_unit','role'))
        if key[-1] not in ('primary','optional'):raise ValueError('explicit work role')
        q=dec(r['work_quantity'],'work quantity')
        if q<=0 or q>D('1e15'):raise ValueError('positive bounded work quantity')
        if compact_commercial_verified and (q.as_tuple().exponent < -6 or len(q.as_tuple().digits)>22):raise ValueError('compact exact work quantity precision exceeds six decimals or supported coefficient size')
        state=r['state']
        if state not in STATES:raise ValueError('unknown work outcome')
        deadline=integer(r['deadline_s'],'deadline')
        if deadline<offered:raise ValueError('deadline before offer')
        accept=boolean(r['customer_accepted_on_time'],'accepted')
        quality=boolean(r['accepted_quality_verified'],'quality verified')
        if state=='accepted_on_time_work':
            end=integer(r['completed_at_s'],'completion')
            if not (offered<=end<=deadline and end<=b['end_s'] and accept and quality):raise ValueError('accepted work not independently qualified within trial block')
        elif accept or quality:raise ValueError('nonaccepted work cannot set accepted/quality flags')
        if r['completed_at_s'] is not None:
            e=integer(r['completed_at_s'],'completion')
            if not offered<=e<=b['end_s']:raise ValueError('completion outside block')
        if state=='unresolved_work' and r['completed_at_s'] is not None:raise ValueError('unresolved work cannot have a terminal completion')
        acceptance_id=None
        if compact_commercial_verified:
            # Distinct actual start and customer acceptance, not inferred
            # from successful engine/Slurm state or token counts.
            start=None if r['started_at_s'] is None else integer(r['started_at_s'],'actual work start')
            acc=None if r['accepted_at_s'] is None else integer(r['accepted_at_s'],'actual customer acceptance time')
            finished=r['completed_at_s']
            if start is not None and not offered<=start<=b['end_s']:raise ValueError('actual start outside offered trial block')
            if start is not None and finished is not None and finished<start:raise ValueError('actual completion before actual start')
            reason=r['outcome_reason']
            if state=='accepted_on_time_work':
                if reason!='accepted' or start is None or finished is None or acc is None or not start<=finished<=acc<=deadline or acc>b['end_s']:raise ValueError('accepted compact work lacks actual on-time acceptance chronology')
                acceptance_id=ident(r['acceptance_record_id'],'actual customer acceptance record')
            else:
                if acc is not None or r['acceptance_record_id'] is not None:raise ValueError('nonaccepted compact work cannot carry acceptance evidence')
                allowed={'failed_late_or_cancelled_work':{'failed','late','cancelled','quality_rejected','client_abort'},
                    'rejected_work':{'rejected'},'unresolved_work':{'unresolved'}}
                if reason not in allowed[state]:raise ValueError('explicit compact nonaccepted outcome reason')
                if state=='rejected_work' and start is not None:raise ValueError('rejected work cannot claim actual execution start')
        v['work'].setdefault(key,{k:ZERO for k in STATES})[state]+=q
        work_index.add(wid,work_eid,bid,state,acceptance_id)
    # For grid-inclusive trial, final award/posting is separate from energy
    # consumption invoice. Entire response AND recovery must be contained in
    # one trial block to avoid leaking contribution or carryover to another.
    events={};event_records=set();recognition_records=set();posting_records=set();event_spans=[]
    if grid:
        for ev in bounded_list(grid_events,'finalized grid events',10000,0):
            exact_scope(c,ev);eid=ident(ev['grid_event_id'],'grid event ID')
            if eid in events:raise ValueError('duplicate grid event ID')
            for k,seen in (('authority_event_record_id',event_records),('authority_recognition_record_id',recognition_records),('authority_posting_record_id',posting_records)):
                distinct(seen,ev[k],k)
            if ev['grid_market_account_id']!=lc['grid_market_account_id']:raise ValueError('mixed market account')
            for k in ('award_agreement_evidence_id','authority_baseline_meter_evidence_id','recovery_meter_and_safety_evidence_id','cross_program_no_double_count_evidence_id'):
                ident(ev[k],k)
            yes(ev,'authority_final_settlement_and_posting_verified','actual_grid_event_and_baseline_verified','no_duplicate_grid_capacity_or_energy_program_verified','full_response_recovery_and_safety_verified')
            a=integer(ev['event_start_s'],'event start');z=integer(ev['event_end_s'],'event end');r=integer(ev['recovery_end_s'],'recovery end')
            if not lo<=a<z<=r<=hi or a%step or z%step or r%step:raise ValueError('invalid complete aligned event/recovery')
            bid=locate(a)
            if bid==OUTSIDE or ev['block_id']!=bid or r>blockmap[bid]['block']['end_s']:raise ValueError('grid event/recovery outside the same trial block')
            posted=integer(ev['authority_posted_at_s'],'grid posting time')
            if not r<=posted<=asof:raise ValueError('grid posting before recovery or after review')
            ids=ev['physical_resource_ids']
            if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)) or not set(ids)<=set(lc['site_grid_physical_resource_ids']):raise ValueError('grid event unknown or duplicate physical resources')
            if ev['authority_status'] not in ('qualified','noncompliant','cancelled'):raise ValueError('unfinalized grid event')
            cred=integer(ev['authority_final_credit_minor'],'final grid credit');pen=integer(ev['authority_final_penalty_minor'],'final grid penalty')
            if max(cred,pen)>10**12 or (ev['authority_status']!='qualified' and cred):raise ValueError('invalid finalized credit or penalty')
            if ev['authority_status']!='cancelled':event_spans.append((a,r))
            events[eid]=dict(block_id=bid,credit=cred,penalty=pen,posted_at_s=posted,grid_credit=0,grid_penalty=0,credit_seen=False,penalty_seen=False)
        event_spans.sort()
        # Even two nominally distinct resources overlap at the same common
        # site meter boundary; cannot count both without a separate approved
        # boundary/market accounting model.
        if any(b[0]<a[1] for a,b in zip(event_spans,event_spans[1:])):raise ValueError('overlapping response/recovery periods at common grid meter')
    # All statement documents must be supplied, including zero category
    # declarations and every outside-trial allocation. Exact signed cents.
    docids=set();lineids=set();allocids=set();doc_evidence=set()
    money_totals={k:0 for k in categories};doc_counts={k:0 for k in categories};unresolved_shared=[];demand_review=None;demand_lines=0
    separately_billed=None;seen_separate=set()
    if separate_demand is not None:
        from .multi_demand_charge_ledger import prepare as prepare_separate
        separately_billed=prepare_separate(lc,separate_demand['billing'],separate_demand['components'],[v['block'] for v in blockmap.values()],meter_rows)
    for doc in bounded_list(documents,'invoice/statement documents',10000):
        exact_scope(c,doc);distinct(docids,doc['document_id'],'document ID')
        distinct(doc_evidence,doc['statement_evidence_id'],'statement evidence ID')
        yes(doc,'actual_finalized_statement_verified','complete_line_items_verified','same_account_and_tax_basis_verified')
        issued=integer(doc['issued_at_s'],'issued')
        if integer(doc['statement_period_start_s'],'statement start')!=lo or integer(doc['statement_period_end_s'],'statement end')!=hi or not hi<=issued<=asof:raise ValueError('statement period or issuance mismatch')
        category=doc['category']
        if category not in categories:raise ValueError('unknown statement category')
        if separately_billed is not None and category=='electricity':
            # Statement still belongs to the same actual legal account;
            # ledger site scope metadata is not the billed meter identifier.
            if doc['actual_utility_statement_account_id']!=lc['electricity_account_id']:raise ValueError('actual same-account utility statement required')
            ident(doc['actual_statement_scope_mapping_evidence_id'],'actual statement to ledger scope evidence')
            yes(doc,'actual_account_statement_scope_and_meter_line_identity_verified')
        doc_counts[category]+=1;total=sint(doc['statement_total_minor'],'statement total')
        summed=0
        for line in bounded_list(doc['lines'],'statement lines',500000 if compact_commercial_verified else 200000):
            distinct(lineids,line['line_id'],'statement line ID')
            amount=sint(line['signed_minor'],'line amount');summed+=amount
            component=None;by_block=defaultdict(int)
            if category=='electricity':
                component=line['electricity_component_type']
                if component in ('metered_variable_energy','verified_linear_network'):
                    yes(line,'direct_variable_attribution_not_shared_peak_verified')
                elif component=='fixed_capacity_or_subscription':
                    ident(line['fixed_unaffected_evidence_id'],'fixed charge invariant evidence')
                    yes(line,'fixed_charge_same_under_both_policies_verified')
                elif component=='actual_maximum_demand':
                    demand_lines+=1
                    if separately_billed is not None:
                        from .multi_demand_charge_ledger import line_review
                        current_review=line_review(separately_billed,doc,line)
                        seen_separate.add(line['line_id'])
                    else:
                        if demand_lines!=1 or demand_contract is None:raise ValueError('one explicit whole-period demand review needed for actual maximum demand')
                        from .demand_charge_scope import review as review_demand
                        for k in ('site_id','asset_config_id','meter_boundary_id','electricity_account_id','currency','accounting_basis','source_mode','period_start_s','period_end_s','meter_interval_s','review_as_of_s'):
                            if demand_contract[k]!=lc[k]:raise ValueError('demand contract ledger scope mismatch: '+k)
                        demand_review=review_demand(demand_contract,meter_rows,[v['block'] for v in blockmap.values()])
                        current_review=demand_review
                    if current_review['authority_final_demand_charge_minor']!=amount:raise ValueError('actual demand invoice line inconsistent with verified demand review')
                    if not current_review['observed_trial_independent_fixed_floor_or_outside_peak']:unresolved_shared.append(line['line_id'])
                elif component=='other_nonlinear_unresolved':
                    unresolved_shared.append(line['line_id'])
                else:raise ValueError('electricity line requires explicit variable/fixed/demand/nonlinear component')
            assigned=0
            for z in bounded_list(line['allocations'],'statement allocations',500000 if compact_commercial_verified else 200000):
                distinct(allocids,z['allocation_evidence_id'],'allocation evidence ID')
                if z['allocation_policy_id']!=lc['fixed_allocation_policy_id']:raise ValueError('allocation policy mismatch')
                if z['allocation_method'] not in ('direct_verified_meter_or_work','independently_audited_contract_rule'):raise ValueError('unsupported allocation method; arbitrary residual disallowed')
                yes(z,'allocation_as_stated_independently_verified')
                part=sint(z['signed_minor'],'allocated amount')
                if (amount>0 and part<0) or (amount<0 and part>0) or (amount==0 and part!=0):raise ValueError('allocation cannot reverse source line sign')
                assigned+=part
                bid=z['block_id'];wid=z.get('work_id');eid=z.get('grid_event_id');by_block[bid]+=part
                if bid==OUTSIDE:
                    if wid is not None or eid is not None:raise ValueError('outside allocation cannot count trial work or grid event')
                    yes(z,'outside_nontrial_scope_verified')
                    outside['money'][category]+=part;continue
                if bid not in blockmap:raise ValueError('unknown allocated block')
                v=blockmap[bid]
                if category in ('customer_revenue','customer_penalty'):
                    # Zero explicit category declaration may lack a work ID;
                    # every nonzero customer amount must bind the same work.
                    if part!=0 or wid is not None:
                        w=work_index.get(wid)
                        if w is None or w[0]!=bid:raise ValueError('customer amount work is absent or belongs to another block')
                        if category=='customer_revenue':
                            if w[1]!='accepted_on_time_work':raise ValueError('revenue on nonaccepted work refused')
                            work_index.add_revenue(wid,w,part)
                elif category in GRID_CATEGORIES:
                    if wid is not None:raise ValueError('grid settlement cannot be customer work revenue')
                    if part!=0 or eid is not None:
                        if eid not in events or events[eid]['block_id']!=bid:raise ValueError('grid amount lacks same-block finalized event')
                        ev=events[eid]
                        if ev['posted_at_s']>issued:raise ValueError('grid posting after recognized statement issuance')
                        ev[category]+=part;ev['credit_seen' if category=='grid_credit' else 'penalty_seen']=True
                elif wid is not None:raise ValueError('noncustomer category cannot allocate work revenue')
                if category not in GRID_CATEGORIES and eid is not None:raise ValueError('grid event cannot also be included in another statement category')
                v['money'][category]+=part;v['money_seen'].add(category)
            if assigned!=amount:raise ValueError('statement line allocations do not reconcile exactly')
            if component in ('fixed_capacity_or_subscription','actual_maximum_demand'):
                # Any known shared charge which is invariant must cancel
                # within each equal-duration pair. Exact whole-bill summation
                # alone would permit artificial control/candidate allocations.
                if any(by_block[q['first']['block_id']]!=by_block[q['second']['block_id']] for q in pairs):
                    raise ValueError('shared capacity/demand cost cannot be asymmetrically allocated across a matched pair')
        if summed!=total:raise ValueError('statement lines do not reconcile exactly')
        money_totals[category]+=total
    if demand_contract is not None and demand_lines!=1:raise ValueError('unused or missing demand charge line')
    if separately_billed is not None:
        if seen_separate!=set(separately_billed) or demand_lines!=len(separately_billed):raise ValueError('missing or unused actual separate demand billing line')
        from .multi_demand_charge_ledger import summary as separate_summary
        demand_review=separate_summary(separately_billed)
    if any(v==0 for v in doc_counts.values()):raise ValueError('all categories require finalized statement or explicit zero declaration')
    # A delivered item may genuinely be unbilled; make zero explicit via
    # a zero revenue allocation for that work, not missing data.
    work_index.verify_accepted()
    for ev in events.values():
        if not ev['credit_seen'] or not ev['penalty_seen'] or ev['grid_credit']!=ev['credit'] or ev['grid_penalty']!=ev['penalty']:
            raise ValueError('final grid credit/penalty not exactly and explicitly reconciled')
    rows=[]
    for bid,v in blockmap.items():
        b=v['block'];m=v['money']
        if v['meter_records']!=(b['end_s']-b['start_s'])//step:raise ValueError('incomplete block meter records')
        if dec(b['actual_facility_kwh'],'facility kWh')*1000!=v['energy_wh'] or dec(b['actual_it_kwh'],'IT kWh')*1000!=v['it_wh']:raise ValueError('reported block energy differs from detailed meter')
        fields={'electricity':'actual_electricity_bill_allocated_nonoverlap','other_variable':'actual_other_variable_cost','customer_penalty':'actual_customer_penalties_and_credit','customer_revenue':'actual_recognized_customer_revenue'}
        if grid:fields.update(grid_credit='actual_recognized_grid_credit',grid_penalty='actual_recognized_grid_penalty')
        if v['money_seen']!=set(categories):raise ValueError('each block must explicitly account all expense and revenue categories')
        for k,f in fields.items():
            if minor(b[f],f)!=m[k]:raise ValueError('reported block money differs from reconciled statement allocation')
        strata={}
        for s in bounded_list(b['strata'],'block strata',10000):
            key=tuple(ident(s[k],k) for k in ('service_class','quality_contract_id','work_unit','role'))
            if key in strata:raise ValueError('duplicate block stratum')
            strata[key]={k:dec(s[k],k) for k in STATES}
            if dec(s['offered_work'],'offered')!=sum(strata[key].values()):raise ValueError('offered quantities fail reconciliation')
        if strata!=v['work']:raise ValueError('reported stratum quantities differ from detailed individual outcomes')
        rows.append(dict(block_id=bid,actual_facility_wh=v['energy_wh'],actual_it_wh=v['it_wh'],meter_records=v['meter_records'],reconciled_money_minor=m,observed_contribution_minor=m['customer_revenue']-m['electricity']-m['other_variable']-m['customer_penalty']+m.get('grid_credit',0)-m.get('grid_penalty',0)))
    for k in categories:
        if sum(v['money'][k] for v in blockmap.values())+outside['money'][k]!=money_totals[k]:raise ValueError('cross-block statement reconciliation')
    # Only after raw amounts and complete declarations agree is the original
    # preregistered matched/randomized switchback statistical gate evaluated.
    if unresolved_shared:
        # Whole bill reconciles structurally; withhold the contribution
        # comparison before significance calculation. Do not select a
        # favorable allocation or call the residual a saving.
        sr={'status':'nonadditive_billing_period_requires_full_boundary','unresolved_shared_invoice_line_ids':unresolved_shared,'commercial_verified':False}
        for row in rows:
            row['unqualified_allocated_accounting_contribution_minor']=row.pop('observed_contribution_minor')
    else:sr=switchback(c,pairs,verified_grid_ledger=grid)
    return dict(status='detailed_ledger_reconciled_offline_review_only',source_mode=c['source_mode'],commercial_verified=False,can_trade_or_actuate=False,demand_charge_scope=demand_review,unresolved_nonadditive_charge_lines=unresolved_shared,
        whole_statement_money_minor=money_totals,statement_documents_by_category=doc_counts,meter_interval_count=len(meter_rows),unique_work_records=len(work_index),finalized_grid_event_count=len(events),outside_nontrial_scope=outside,
        blocks=rows,switchback=sr,scope=__doc__)

def required_source_evidence(p):
    """Minimum source evidence references to locate inside signed attachments.
    Same document can hold many records, but each distinct evidence identifier
    must have its own explicit locator. The locators are supplied by the
    evidence preparer; a human reviewer must still check original documents.
    """
    required={}
    def add(role,x):
        key=ident(x,'source evidence ID')
        if key in required and required[key]!=role:raise ValueError('evidence ID reused across incompatible source roles')
        required[key]=role
    c=p['trial_contract'];lc=p['ledger_contract']
    for k in ('preregistered_design_evidence_id','randomized_assignment_evidence_id'):add('trial_design',c[k])
    for k in ('independent_review_id','complete_observed_block_cost_attribution_evidence_id'):add('reconciliation_review',c[k])
    for k,role in {
        'fixed_allocation_policy_id':'allocation_policy','ledger_export_id':'reconciliation_review',
        'statement_complete_scope_evidence_id':'statement_export','meter_complete_scope_evidence_id':'meter_export',
        'work_complete_scope_evidence_id':'work_export','independent_reconciliation_review_evidence_id':'reconciliation_review'}.items():add(role,lc[k])
    if 'frozen_protocol_documents' in p:
        from .trial_design_freeze import policy_document_requirements
        for key,role in policy_document_requirements(p['frozen_protocol_documents']).items():add(role,key)
    for pair in p['pairs']:
        for b in (pair['first'],pair['second']):
            for k,role in {
                'unique_meter_record_evidence_id':'meter_export','unique_financial_attribution_record_id':'allocation_export',
                'unique_outcome_ledger_record_id':'work_export','independent_safety_log_id':'safety_log',
                'carryover_boundary_state_evidence_id':'safety_log','reconciled_actual_bill_evidence_id':'statement_export'}.items():add(role,b[k])
            for s in b['strata']:add('work_export',s['unique_customer_outcome_attribution_id'])
    for r in p['meter_rows']:add('meter_export',r['meter_record_id'])
    for r in p['work_rows']:add('work_export',r['unique_customer_outcome_evidence_id'])
    for doc in p['documents']:
        add('statement_export',doc['statement_evidence_id'])
        if p.get('commercial_export_mode') is not None:add('allocation_export',doc['allocation_export_evidence_id'])
        for line in doc['lines']:
            add('statement_export',line['line_id'])
            if doc['category']=='electricity' and line.get('electricity_component_type')=='fixed_capacity_or_subscription':add('allocation_policy',line['fixed_unaffected_evidence_id'])
            for z in line['allocations']:add('allocation_export',z['allocation_evidence_id'])
    if p.get('demand_contract') is not None:
        q=p['demand_contract']
        for k,role in {'contract_rate_evidence_id':'allocation_policy','official_demand_quantity_evidence_id':'statement_export','utility_import_meter_evidence_id':'meter_export','independent_demand_rule_review_evidence_id':'reconciliation_review'}.items():add(role,q[k])
        for r in p['meter_rows']:add('meter_export',r['utility_import_meter_record_id'])
    if p.get('separate_demand') is not None:
        from .multi_demand_charge_ledger import add_source_requirements
        add_source_requirements(p,add)
    if p.get('grid_events') is not None:
        for k,role in {'grid_resource_inventory_evidence_id':'grid_inventory','grid_statement_complete_evidence_id':'grid_settlement','cross_program_ledger_complete_evidence_id':'cross_program_ledger'}.items():add(role,lc[k])
    for ev in p.get('grid_events',[]):
        for k,role in {
            'authority_event_record_id':'grid_settlement','authority_recognition_record_id':'grid_settlement','authority_posting_record_id':'grid_settlement',
            'award_agreement_evidence_id':'grid_settlement','authority_baseline_meter_evidence_id':'grid_baseline',
            'recovery_meter_and_safety_evidence_id':'safety_log','cross_program_no_double_count_evidence_id':'cross_program_ledger'}.items():add(role,ev[k])
    return required

def signed_source_index_review(p,manifest,*,compact_verified=False,compact_commercial_verified=False):
    """Verify presence and role of referenced source attachment, not truth.

    Called after exact manifest/digest/signatures and detailed ledger review.
    No unreviewed private key, files, trading, or automatic commercial claim.
    """
    counts=source_index_coverage(required_source_evidence(p),p.get('source_evidence_index'),manifest,1800000 if compact_commercial_verified else (900000 if compact_verified else 200000))
    return {'status':'signed_source_attachment_locator_coverage_only',**counts,'commercial_verified':False,'scope':'Manifest verifies supplied source bytes, distinct roles and complete explicit index coverage. Locators are operator assertions; source measurement accuracy, legal obligation, invoice recognition and authenticity still require independent review.'}

def source_index_coverage(required,index,manifest,max_index):
    """Only structural role, actual byte digest and unique locator coverage.
    Shared by unsigned local source intake and signed commercial ledger
    review. No attestation or source semantic verification in this function.
    """
    files={f['path']:f for f in manifest['files'] if f['role']!='input_payload'}
    indexed={};locators=set();paths=set()
    for r in bounded_list(index,'source evidence index',max_index):
        eid=ident(r['evidence_id'],'indexed evidence')
        path=ident(r['manifest_path'],'source attachment path')
        locator=ident(r['record_locator'],'source record locator')
        if len(locator)>512 or eid in indexed or (path,locator) in locators:raise ValueError('duplicate evidence ID or source record locator')
        f=files.get(path)
        if eid not in required or f is None or f['role']!=required[eid]:raise ValueError('source evidence missing, extra or incorrect attachment role')
        if f['sha256']!=r['source_sha256']:raise ValueError('indexed source digest mismatch')
        indexed[eid]=True;locators.add((path,locator));paths.add(path)
    if set(indexed)!=set(required):raise ValueError('source evidence index does not cover every required record or proof')
    return {'complete_required_reference_count':len(required),'referenced_attachment_count':len(paths),'distinct_source_record_locators':len(locators)}
