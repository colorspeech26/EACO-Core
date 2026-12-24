"""Read-only engineering review of Jiangsu's 2026 rapid-response peak
shaving rule (苏发改规发〔2026〕1号, effective 2026-06-23 to 2029-07-13).
Official source: https://www.js.gov.cn/art/2026/6/29/art_64797_11796105.html
and Annex 1 pp. 8-9. No application, dispatch, quote or actual settlement.
Eligibility, baseline and final incentive remain determined by the official
authority and contract. This checks supplied approved frozen meter data.
The average/max official screen is distinct from stricter engineering SLA.
"""
from decimal import Decimal as D
from .field_operations import dec,ident,integer,boolean
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
MODE={'direct':(D('.90'),D('1.50'),D('15')),'self_control':(D('.80'),D('1.20'),D('10'))}

def evaluate(c,intervals):
    if c['source_mode'] not in ('field_reported','synthetic_fixture'):raise ValueError('explicit source mode required')
    if c['rule_id']!='苏发改规发〔2026〕1号':raise ValueError('unsupported rule version; verify official rule')
    if c['mode'] not in MODE:raise ValueError('direct or self_control required')
    lo,hi,firstcap=MODE[c['mode']]
    for k in ('event_id','asset_config_id','meter_boundary_id','authority_baseline_id','award_agreement_id','official_meter_export_id','response_test_report_id'):
        ident(c[k],k)
    es=integer(c['event_start_s'],'event_start_s');ee=integer(c['event_end_s'],'event_end_s');dt=integer(c['official_interval_s'],'official_interval_s',1)
    if ee-es<1800 or (ee-es)%dt or dt>1800:raise ValueError('at least 0.5h and complete official interval grid required')
    local=datetime.fromtimestamp(es,timezone.utc).astimezone(ZoneInfo('Asia/Shanghai')).date()
    if not datetime(2026,6,23).date()<=local<=datetime(2029,7,13).date():raise ValueError('event outside published rule effective period')
    declared=dec(c['declared_kw'],'declared_kw');award=dec(c['actual_awarded_cny_per_kwh'],'actual_awarded_cny_per_kwh')
    if declared<=0:raise ValueError('positive approved declaration required')
    first=boolean(c['is_first_2026_declaration'],'is_first_2026_declaration')
    if first and local.year!=2026:raise ValueError('first 2026 declaration flag inconsistent with event year')
    if first and award>firstcap:raise ValueError('award exceeds 2026 first-declaration quote cap')
    if not first:
        ident(c['current_award_rule_evidence_id'],'current_award_rule_evidence_id')
    if not isinstance(intervals,list) or len(intervals)!=(ee-es)//dt:raise ValueError('missing frozen meter intervals')
    b=[];a=[]
    for i,r in enumerate(intervals):
        if integer(r['timestamp_s'],'timestamp_s')!=es+i*dt:raise ValueError('frozen interval timestamp mismatch')
        if r['meter_boundary_id']!=c['meter_boundary_id'] or r['asset_config_id']!=c['asset_config_id']:raise ValueError('meter/asset mismatch')
        b.append(dec(r['official_baseline_kw'],'official_baseline_kw'));a.append(dec(r['official_frozen_meter_kw'],'official_frozen_meter_kw'))
    base=sum(b)/len(b);act=sum(a)/len(a);delta=base-act
    target_time=integer(c['verified_response_seconds'],'verified_response_seconds')
    gates={'authority_eligibility_and_award_verified':boolean(c['authority_eligibility_and_award_verified'],'authority_eligibility_and_award_verified'),
           'authority_baseline_and_frozen_meter_verified':boolean(c['authority_baseline_and_frozen_meter_verified'],'authority_baseline_and_frozen_meter_verified'),
           'baseline_not_deliberately_raised':boolean(c['baseline_not_deliberately_raised'],'baseline_not_deliberately_raised'),
           'no_duplicate_demand_response_same_interval':boolean(c['no_duplicate_demand_response_same_interval'],'no_duplicate_demand_response_same_interval'),
           'performance_test_current_and_response_within_1800s':boolean(c['performance_test_current'],'performance_test_current') and target_time<=1800,
           'independent_safety_and_customer_sla':boolean(c['independent_safety_and_customer_sla'],'independent_safety_and_customer_sla'),
           'event_peak_not_above_baseline_peak':max(a)<=max(b),
           'average_reduction_positive_and_meets_floor':delta>0 and delta>=declared*lo}
    ok=all(gates.values())
    recognized_kw=min(max(D(0),delta),declared*hi) if ok else D(0)
    amount=recognized_kw*D(ee-es)/3600*award
    return {'event_id':c['event_id'],'source_mode':c['source_mode'],'rule_id':c['rule_id'],'mode':c['mode'],'gates':gates,'rule_screen_pass':ok,'approved_baseline_avg_kw':base,'actual_meter_avg_kw':act,'average_reduction_kw':delta,'required_minimum_kw':declared*lo,'recognition_cap_kw':declared*hi,'estimated_recognizable_kw':recognized_kw,'award_price_supplied_cny_per_kwh':award,'estimated_rule_incentive_cny_not_settlement':amount,'commercial_verified':False,'scope':'supplied approved official baseline/frozen meter and award evidence; estimated rule incentive is not an invoice, eligibility decision, actual settlement or trade. No deliberate baseline raising, no repeated enrollment, no automatic dispatch.'}
