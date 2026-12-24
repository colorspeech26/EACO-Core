"""Offline integer-energy topology closure, a diagnostic not settlement.
Radial forest of metered power boundaries with no storage or injection.
Each external PSU feed is a distinct leaf; dual-PSU host is a reporting
group, never a shared child of two parents. All meter error/loss bounds
must be independently established; this calculator cannot certify them.
"""
from .field_operations import ident,integer,boolean
def _pair(x,k):
    if not isinstance(x,list) or len(x)!=2:raise ValueError(k+': interval pair required')
    a=integer(x[0],k+' lower');b=integer(x[1],k+' upper')
    if a>b:raise ValueError(k+': reversed')
    return a,b

def _intersect(a,b):
    lo=max(a[0],b[0]);hi=min(a[1],b[1])
    return (lo,hi) if lo<=hi else None

def exact_forest(nodes,parents,observed,losses):
    """Exact feasible node projections on a radial forest, O(V+E).
    Each bound is inclusive integer mWh; equalities true parent =
    sum true children + one actual nonnegative jointly bounded loss.
    Pointwise local projections are exact even with no independent
    probabilistic error assumption. This does not certify external
    meter/physical bounds or represent correlated constraints outside box.
    """
    if set(parents)!=set(nodes) or set(observed)!=set(nodes):raise ValueError('incomplete topology/meter data')
    children={i:[] for i in nodes};roots=[]
    for i,p in parents.items():
        if p is None:roots.append(i)
        elif p not in children or p==i:raise ValueError('invalid parent')
        else:children[p].append(i)
    order=[];stack=roots[:]
    while stack:
        i=stack.pop();order.append(i);stack.extend(children[i])
    if len(order)!=len(nodes):raise ValueError('cyclic/disconnected topology')
    if set(losses)!={i for i in nodes if children[i]}:raise ValueError('missing or extraneous internal loss model')
    feasible={};conflicts=[]
    for i in reversed(order):
        if not children[i]:feasible[i]=observed[i];continue
        if any(c not in feasible or feasible[c] is None for c in children[i]):
            feasible[i]=None;continue
        l,h=losses[i]
        reach=(sum(feasible[c][0] for c in children[i])+l,sum(feasible[c][1] for c in children[i])+h)
        f=_intersect(observed[i],reach)
        feasible[i]=f
        if f is None:conflicts.append(dict(boundary=i,measured_interval_mwh=observed[i],descendant_reachable_interval_mwh=reach,
                                            separation_mwh=max(observed[i][0]-reach[1],reach[0]-observed[i][1])))
    if conflicts:return dict(feasible=False,conflicts=conflicts,tightened=None)
    # Downward projection: parent's global feasible interval and each
    # sibling's bottom-up feasible interval. Snapshot sibling ranges
    # before tightening avoids unintended sequential dependence.
    for i in order:
        cs=children[i]
        if not cs:continue
        l,h=losses[i];lo,hi=feasible[i]
        sumlo=sum(feasible[c][0] for c in cs);sumhi=sum(feasible[c][1] for c in cs)
        for c in cs:
            cl,ch=feasible[c]
            f=_intersect((cl,ch),(max(0,lo-(sumhi-ch)-h),hi-(sumlo-cl)-l))
            if f is None:raise AssertionError('top-down projection unexpectedly empty')
            feasible[c]=f
    return dict(feasible=True,conflicts=[],tightened=feasible)

def evaluate(payload):
    """Strict aligned interval mWh offline screen. No sampled-W integration,
    no interpolation, no storage, no actual controller or invoice output.
    Field assertions are accepted only as unverified diagnostic metadata.
    """
    c=payload['contract']
    if c['schema']!='eaco-isolated-radial-power-closure-v1' or c['source_mode'] not in ('synthetic_fixture','field_reported_unverified'):
        raise ValueError('explicit offline diagnostic schema and source required')
    for k in ('site_id','asset_config_id','inventory_id','meter_boundary_id','topology_evidence_id','clock_alignment_evidence_id','complete_feed_inventory_evidence_id'):
        ident(c[k],k)
    for k in ('no_storage_no_generation_no_backfeed_verified','complete_active_feed_inventory_verified','aligned_integrated_energy_intervals_verified'):
        if not boolean(c[k],k):raise ValueError('scope missing: '+k)
    start=integer(c['period_start_s'],'period start');end=integer(c['period_end_s'],'period end');step=integer(c['interval_s'],'interval',1)
    if end<=start or (end-start)%step or step>60:raise ValueError('aligned complete intervals up to 60s required')
    meters=payload['meters']
    if not isinstance(meters,list) or not 1<=len(meters)<=4096 or (end-start)//step*len(meters)>100000:raise ValueError('bounded meter/interval inventory')
    nodes={};parents={};phys=set();groups={}
    for m in meters:
        i=ident(m['boundary_id'],'boundary ID');p=m['parent_boundary_id'];pid=ident(m['physical_meter_channel_id'],'physical channel')
        if i in nodes or pid in phys:raise ValueError('duplicate boundary or physical meter channel')
        if p is not None:ident(p,'parent')
        phys.add(pid);nodes[i]=m;parents[i]=p
        if m['quantity_type']!='integrated_energy_mwh' or m['direction']!='forward_import_only':raise ValueError('raw aligned interval energy, not sampled W or bidirectional meter, required')
        ident(m['calibration_evidence_id'],'calibration evidence')
        # Several channels may legitimately share one calibration document;
        # identity still distinct per physical metering channel.
        if not boolean(m['calibrated_absolute_interval_error_bound_verified'],'calibration'):raise ValueError('independent meter error bound missing')
        integer(m['calibration_absolute_error_mwh_bound'],'certified fixed interval absolute error')
        if not integer(m['calibration_valid_from_s'],'calibration start')<=start<end<=integer(m['calibration_valid_through_s'],'calibration end'):raise ValueError('expired calibration')
        if m.get('host_reporting_group') is not None:
            g=ident(m['host_reporting_group'],'group')
            groups.setdefault(g,[]).append(i)
    internal={p for p in parents.values() if p is not None}
    if any(i in internal for ids in groups.values() for i in ids):raise ValueError('reporting group must consist of distinct terminal feed boundaries')
    for i,m in nodes.items():
        if i in internal:
            ident(m['loss_bound_evidence_id'],'internal loss bound evidence')
            if not boolean(m['loss_bounds_independently_verified'],'loss bound'):raise ValueError('independent physical loss bound required')
            _pair(m['independently_verified_loss_mwh_bounds'],'certified fixed per-interval loss box')
        elif any(k in m for k in ('loss_bound_evidence_id','loss_bounds_independently_verified','independently_verified_loss_mwh_bounds')):raise ValueError('leaf cannot declare internal loss')
    rows=payload['intervals'];seen=set();count=(end-start)//step
    if not isinstance(rows,list) or len(rows)!=count:raise ValueError('incomplete aligned measurement time coverage')
    failed=[];all_bounds={i:[0,0] for i in nodes};max_separation=0
    for j,r in enumerate(rows):
        if integer(r['start_s'],'start')!=start+j*step or integer(r['end_s'],'end')!=start+(j+1)*step:raise ValueError('clock alignment/coverage mismatch')
        observed={};losses={}
        for rec in r['measurements']:
            i=ident(rec['boundary_id'],'boundary');eid=ident(rec['source_record_id'],'source record')
            if i not in nodes or i in observed or eid in seen:raise ValueError('unknown/repeated boundary or actual record')
            if rec['physical_meter_channel_id']!=nodes[i]['physical_meter_channel_id']:raise ValueError('actual reading bound to wrong meter channel')
            seen.add(eid)
            if not boolean(rec['actual_integrated_interval_reading_verified'],'actual integrated energy'):raise ValueError('no actual integrated interval reading')
            q=integer(rec['energy_mwh'],'measured mWh');e=integer(rec['absolute_error_mwh'],'absolute error bound')
            if e!=nodes[i]['calibration_absolute_error_mwh_bound']:raise ValueError('interval error differs from fixed certified meter bound')
            observed[i]=(max(0,q-e),q+e)
        for rec in r['internal_losses']:
            i=ident(rec['boundary_id'],'loss boundary')
            if i in losses:raise ValueError('duplicate loss boundary')
            losses[i]=_pair(rec['loss_mwh_bounds'],'internal physical loss')
            if i not in internal or list(losses[i])!=nodes[i]['independently_verified_loss_mwh_bounds']:raise ValueError('interval loss differs from certified fixed enclosure')
        f=exact_forest(nodes,parents,observed,losses)
        if not f['feasible']:
            failed.append(dict(start_s=r['start_s'],conflicts=f['conflicts']))
            max_separation=max(max_separation,max(x['separation_mwh'] for x in f['conflicts']))
        else:
            for i,(lo,hi) in f['tightened'].items():
                all_bounds[i][0]+=lo;all_bounds[i][1]+=hi
    group_sums={g:[sum(all_bounds[i][0] for i in ids),sum(all_bounds[i][1] for i in ids)] for g,ids in groups.items()} if not failed else None
    roots=[i for i,p in parents.items() if p is None]
    return dict(status='conditional_topology_consistent' if not failed else 'not_passed_global_meter_closure',
        source_mode=c['source_mode'],commercial_verified=False,can_use_as_revenue_meter=False,
        interval_count=count,failed_interval_count=len(failed),max_infeasibility_separation_mwh=max_separation,
        failures=failed,total_exact_marginal_boundary_mwh_bounds=all_bounds if not failed else None,
        disjoint_root_total_mwh_bounds=[sum(all_bounds[i][0] for i in roots),sum(all_bounds[i][1] for i in roots)] if not failed else None,
        terminal_host_group_sum_outer_bounds_mwh=group_sums,
        scope='Conditional feasibility for inclusive independently supplied integer interval/physical-loss boxes only. Not a calibration certificate; source flags and topology require external audit; time correlation, clock error, storage, netting, unknown feeds, or non-interval sampled W not modeled. No parent-child double counting. Host sums are conservative marginal outer bounds, not exact joint attribution or invoice authorization.')
