"""Presentation adapter for fixed curated demo fixtures, no customer inputs."""
from decimal import Decimal
from demo import run
from pathlib import Path
import json

def get_payload(lang, result=None):
    if lang not in ('en','zh'):raise ValueError('unsupported language')
    zh=lang=='zh'; r=run() if result is None else result
    def tr(en,cn):return cn if zh else en
    def money(minor):return f'{Decimal(str(minor))/100:,.2f}'
    def card(code,group,title,desc,metrics,tag=None):
        v=r[code]
        if v.get('commercial_verified') is not False:raise ValueError('demo must not claim commercial verification')
        return dict(id=code,group=group,title=tr(*title),desc=tr(*desc),
            metrics=[{'name':tr(*n),'value':str(vv),'unit':tr(*u)} for n,vv,u in metrics],
            status=tr(*(tag or ('Conditional only','仅条件性结果'))),
            source=tr('Public disclosure','公开披露') if code.startswith('public_') else tr('Synthetic fixture','合成样例'),
            outcome='blocked' if code=='fit_ruled_out' else 'conditional')
    cards=[]
    x=r['investment']
    cards.append(card('investment','capacity',('Investment capacity','投资容量规划'),('Exact rack packing; port count and power are necessary checks, not a complete design.','整数机柜装载；端口与供电是必要条件，不是完整工程设计。'),[
        (('Minimum racks','最少机柜'),x['minimum_reference_racks'],('racks','柜')),
        (('Server and rack reserve','服务器及机柜预留'),x['servers_and_reserved_active_rack_budget_w'],('W','瓦')),
        (('Accelerators','加速卡'),x['reference_accelerators'],('devices','张'))]))
    x=r['economics']
    cards.append(card('economics','capacity',('Planning economics','规划经营测算'),('Checks price units and internal arithmetic, not actual revenue, IRR or profit.','检查计价单位及账表计算，不认定真实收入、IRR或利润。'),[
        (('Planned racks','规划机柜'),x['planning_total_racks'],('racks','柜')),
        (('Planned IT load','规划IT负荷'),x['planning_total_it_w'],('W','瓦')),
        (('Contradictions','冲突数'),len(x['contradictions']),('items','项'))]))
    x=r['inference_capacity']
    cards.append(card('inference_capacity','capacity',('Inference service capacity','推理服务容量'),('Conservative accepted output under a fixed measured-profile power envelope.','实测剖面约束的保守有效产出计算；本例采用合成输入。'),[
        (('Active nodes','活动节点'),x['active_nodes'],('nodes','台')),
        (('Idle nodes','空闲节点'),x['idle_nodes'],('nodes','台')),
        (('Reserved / limit','预留功率/上限'),f"{x['reserved_upper_w']:,} / {x['limit_w']:,}",('W','瓦'))]))
    x=r['exclusive_capacity']
    cards.append(card('exclusive_capacity','orders',('Exclusive sellable capacity','独占可售算力'),('Subtracts overlapping commitments; all hard resource and readiness bounds must apply.','扣除重叠承诺，必须满足所有资源、独占及就绪约束。'),[
        (('Physical inventory','物理设备'),x['physical_inventory_count'],('GPUs','张GPU')),
        (('Conditional groups','条件可售组'),x['conditional_single_class_groups'],('groups','组')),
        (('Electrical upper bound','增量供电上界'),x['conditional_aggregate_electrical_w_upper'],('W','瓦'))]))
    x=r['asset_entitlement']
    cards.append(card('asset_entitlement','orders',('Asset rights and sellable capacity','资产权益与可售算力'),('Contractual entitlement must match physical identity, active window and existing commitments. Public aggregate disclosures never authorize placement.','合同权益必须与物理设备、完整生效时窗及既有承诺一致。公共披露不授权资源放置。'),[
        (('Technical groups before rights','原物理条件组'),x['technical_groups_before_legal_gate'],('groups','组')),
        (('Rights and physical eligible groups','权益与物理条件交集'),x['legal_and_technical_groups_after_gate'],('groups','组')),
        (('Conditional selected orders','条件选择订单'),x['multiclass']['selected']['selected_order_count'],('orders','单'))]))
    x=r['standby']
    cards.append(card('standby','orders',('Standby reuse','待机资源复用'),('Only a fixed no-recall window with independently established restore and primary capacity.','只考虑固定无召回许可、独立恢复证明和主业保留容量。'),[
        (('Leased device count','复用设备'),x['leased_gpu_count'],('GPUs','张GPU')),
        (('Restore slack','恢复余量'),x['restoration_time_slack_s'],('s','秒')),
        (('Conditional net lower','条件净贡献下界'),x['conditional_net_lower_not_realized'],('CNY','元'))]))
    x=r['orders']['selected']
    cards.append(card('orders','orders',('Multi-class order selection','多类别接单优化'),('Maximizes lower-bound contribution over enumerated placements, with exact budget recheck.','在明确的候选设备方案内优化保守净贡献，再次精确核查预算。'),[
        (('Selected orders','条件选择订单'),x['selected_order_count'],('orders','单')),
        (('Conservative revenue','收入下界'),x['revenue_lower'],('CNY','元')),
        (('Net lower bound','净贡献下界'),x['conditional_net_lower_not_realized'],('CNY','元'))]))
    x=r['compute_grid']
    cards.append(card('compute_grid','grid',('Compute–grid arbitration','算电联合仲裁'),('Jointly evaluates compute orders and a single contracted event without duplicating resources.','联合评估算力订单与单项合同化电力响应，避免重复占用资源。'),[
        (('Compute contribution','算力贡献'),money(x['compute_net_minor']),('CNY','元')),
        (('Flex contribution','电力响应贡献'),money(x['flex_conditional_net_minor']),('CNY','元')),
        (('Combined conditional net','条件联合净贡献'),money(x['combined_conditional_net_minor']),('CNY','元'))]))
    for k,title,desc,tag in [
        ('fit_ruled_out',('Commercial ceiling: rejection','商业上界：否决'),('Optimistic ceiling is below target. The target is ruled out under stated assumptions.','乐观上界低于目标，在给定假设下条件性否决。'),('Ruled out','条件性否决')),
        ('fit_not_ruled_out',('Commercial ceiling: not excluded','商业上界：尚未排除'),('An achievable positive net contribution is not proven even when the ceiling reaches target.','即使上界达到目标，也没有证明可实现正净收益。'),('Not ruled out','尚未排除'))]:
        x=r[k];cards.append(card(k,'economics',title,desc,[
            (('Net upper bound','净增量上界'),money(x['conditional_net_increment_upper_minor']),('CNY','元')),
            (('Target','目标'),money(x['minimum_net_increment_minor']),('CNY','元')),
            (('Shortfall','差额'),money(x['target_shortfall_minor']),('CNY','元'))],tag))
    x=r['reconcile']
    cards.append(card('reconcile','economics',('Accepted-work and cost ledger','有效产出与成本账本'),('Reconciles synthetic work and meter records; no commercial claim or legal recognition.','核对合成工作与计量记录，不证明商业收益或法律认收。'),[
        (('Meter intervals','电表间隔'),x['meter_interval_count'],('records','条')),
        (('Unique work records','唯一工作记录'),x['unique_work_records'],('records','条')),
        (('Commercial verification','商业验收'),tr('Not passed','未通过'),('',''))]))
    for k,t,status in [('public_lease_A',('Public lease case A','公开合同案例A'),('Awaiting commencement','待起租')),('public_lease_B',('Public lease case B','公开合同案例B'),('Equipment returned','设备已归还'))]:
        x=r[k]; cards.append(card(k,'evidence',t,('Contractual face value and net reported cash are not earned revenue or currently available inventory.','合同名义金额和披露净收款不代表已认收收入或当前空闲可售资源。'),[
            (('Disclosed status','披露状态'),tr(*status),('','')),
            (('Nominal contract amount','名义合同金额'),money(x['nominal_original_service_total_minor']),('CNY','元')),
            (('Reported net cash','披露净收款'),money(x['net_reported_cash_minor']),('CNY','元'))],('Non-field evidence','非现场证据')))
    return {'language':lang,'commercial_verified':False,'cards':cards,
        'metrics':{'screens':len(cards),'synthetic':sum(c['source']==tr('Synthetic fixture','合成样例') for c in cards),'public':2,'production_authorized':False},
        'historical':[{'gpu':768,'p99':59,'max':1865,'progress':173506.08,'passed':False},{'gpu':896,'p99':59,'max':442,'progress':173505.99,'passed':True},{'gpu':1064,'p99':59,'max':7335,'progress':173499.81,'passed':False}]}
