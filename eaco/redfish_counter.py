"""Offline Redfish Sensor cumulative real-energy kWh adapter.

Strict supported subset, not a Redfish client, hardware calibration, or
billing certification. No network I/O. Only complete direct Sensor
objects with device-reported ReadingTime and unique, externally checked
counter identity/epoch. Real-world direction/continuity/calibration/clock
certificates are signed-document assertions, not independently proven by
software. No excerpt, sampled W, guessed time, reset repair or rounding.
"""
from datetime import datetime,timezone
from decimal import Decimal
import re,json,hashlib
from .field_operations import ident,integer,boolean
from .evidence_attestation import _no_dup
TIME=re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.0{1,9})?(?:Z|[+-]\d{2}:\d{2})$')
SENSOR=re.compile(r'^#Sensor\.v\d+_\d+_\d+\.Sensor$')
URI=re.compile(r'^/redfish/v1/[A-Za-z0-9._~/-]+/Sensors/[A-Za-z0-9._~-]+$')

def exact_json(raw):
    def bad(v):raise ValueError('invalid JSON numeric constant')
    return json.loads(raw.decode('utf-8'),object_pairs_hook=_no_dup,parse_float=Decimal,parse_constant=bad)

def time_s(value):
    if not isinstance(value,str) or not TIME.fullmatch(value) or value.endswith('-00:00'):
        raise ValueError('native ReadingTime with explicit offset and exact integral second required')
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.microsecond:raise ValueError('fractional ReadingTime is not on common integer grid')
    dt=d.astimezone(timezone.utc)-datetime(1970,1,1,tzinfo=timezone.utc)
    return dt.days*86400+dt.seconds

def exact_mwh(value):
    if type(value) is int:
        if value<0 or value>10**12:raise ValueError('counter out of bounded range')
        return value*10**6
    if type(value) is not Decimal or not value.is_finite() or value<0 or value>10**12 or len(value.as_tuple().digits)>38 or abs(value.as_tuple().exponent)>38:
        raise ValueError('native nonnegative exact bounded JSON numeric kWh required')
    a,b=value.as_integer_ratio()
    q,r=divmod(a*10**6,b)
    if r:raise ValueError('nonintegral mWh cannot be silently rounded')
    return q

def native_sensor(sensor):
    if not isinstance(sensor,dict) or not SENSOR.fullmatch(str(sensor.get('@odata.type',''))):
        raise ValueError('direct versioned Redfish Sensor object required, not excerpt')
    uri=sensor.get('@odata.id')
    if not isinstance(uri,str) or not URI.fullmatch(uri) or any(x in ('.','..','') for x in uri.split('/')[1:]):
        raise ValueError('stable relative Redfish Sensor URI required')
    if sensor.get('Id')!=uri.rsplit('/',1)[1]:raise ValueError('native Id and URI mismatch')
    if sensor.get('ReadingType')!='EnergykWh' or sensor.get('ReadingUnits')!='kW.h' or sensor.get('ElectricalContext')!='Total':
        raise ValueError('only total real cumulative kWh, not W, reactive/apparent energy or unspecified electrical context')
    status=sensor.get('Status')
    if not isinstance(status,dict) or status.get('State')!='Enabled' or status.get('Health')!='OK':
        raise ValueError('native meter not explicitly enabled and healthy')
    return uri,time_s(sensor.get('ReadingTime')),exact_mwh(sensor.get('Reading'))

def counter_specs(meters,start,end):
    result={};keys=set()
    for m in meters:
        ch=ident(m['physical_meter_channel_id'],'physical channel')
        v=m['redfish_counter']
        if not isinstance(v,dict) or set(v)!={'device_id','sensor_uri','counter_epoch_id','continuity_evidence_id','verified_forward_monotone_no_reset_no_rollover','valid_from_s','valid_through_s','resolution_mwh','endpoint_absolute_error_mwh','clock_interval_energy_error_mwh','max_measured_delta_mwh'}:
            raise ValueError('explicit counter contract required')
        key=(ident(v['device_id'],'physical redfish device'),ident(v['sensor_uri'],'canonical relative redfish sensor URI'))
        if not URI.fullmatch(key[1]) or ch in result or key in keys:raise ValueError('duplicate counter channel, reused native sensor or malformed sensor URI')
        ident(v['counter_epoch_id'],'continuity epoch');ident(v['continuity_evidence_id'],'counter continuity proof')
        if not boolean(v['verified_forward_monotone_no_reset_no_rollover'],'counter direction and continuity') or not integer(v['valid_from_s'],'counter start')<=start<end<=integer(v['valid_through_s'],'counter end'):
            raise ValueError('unverified reset/rollover/direction or incomplete continuity epoch')
        if m['direction']!='forward_import_only':raise ValueError('native total counter does not establish forward import by itself')
        res=integer(v['resolution_mwh'],'counter resolution',1)
        err=integer(v['endpoint_absolute_error_mwh'],'counter fixed endpoint absolute error')
        clockerr=integer(v['clock_interval_energy_error_mwh'],'clock and time boundary energy error')
        cap=integer(v['max_measured_delta_mwh'],'certified measured delta maximum',1)
        # A fixed independently signed endpoint bound includes quantization.
        # Require at least half resolution, and conservatively sum BOTH
        # endpoint bounds and whole interval clock boundary energy error.
        interval_err=integer(m['calibration_absolute_error_mwh_bound'],'certified fixed interval absolute error')
        if 2*err<res or interval_err<2*err+clockerr:
            raise ValueError('interval enclosure too small for endpoint resolution/calibration plus clock error')
        keys.add(key);result[ch]=(m,v,key)
    return result

def endpoint(r,specs,expected_s):
    if not isinstance(r,dict) or set(r)!={'source_record_id','physical_meter_channel_id','device_id','counter_epoch_id','sensor'}:
        raise ValueError('complete native endpoint source record required')
    ch=ident(r['physical_meter_channel_id'],'endpoint channel')
    if ch not in specs:raise ValueError('unknown native endpoint channel')
    m,v,key=specs[ch]
    uri,t,n=native_sensor(r['sensor'])
    if (r['device_id'],uri)!=key or r['counter_epoch_id']!=v['counter_epoch_id']:
        raise ValueError('native physical device, sensor or continuity epoch mismatch')
    if t!=expected_s:raise ValueError('native ReadingTime timestamp does not exactly match common frozen interval')
    if n%v['resolution_mwh']:raise ValueError('native counter not on independently declared resolution grid')
    return ch,n,ident(r['source_record_id'],'native source record')

def delta_rows(contract,meters,endpoint_rows,register):
    """Derive exact integrated mWh from raw counter rows read in time order.
    register(id,locator) installs actual endpoint IDs in signed index.
    Reuse the same endpoint once for adjacent deltas (no duplicate record).
    """
    start=integer(contract['period_start_s'],'period start');end=integer(contract['period_end_s'],'period end');step=integer(contract['interval_s'],'interval',1)
    if end<=start or (end-start)%step or step>60:raise ValueError('complete aligned interval grid required')
    count=(end-start)//step
    if not isinstance(meters,list) or not 1<=len(meters)<=4096 or (count+1)*len(meters)>50000:
        raise ValueError('bounded native endpoints')
    specs=counter_specs(meters,start,end);prev=None;rows=[]
    seen=set()
    for j,r in enumerate(endpoint_rows):
        if j>count or not isinstance(r,dict) or set(r)!={'records'} or not isinstance(r['records'],list) or len(r['records'])!=len(meters):
            raise ValueError('incomplete/extra native endpoint record')
        t=start+j*step;cur={}
        for k,rec in enumerate(r['records']):
            ch,n,eid=endpoint(rec,specs,t)
            if ch in cur or eid in seen:raise ValueError('duplicate native endpoint or source identity')
            seen.add(eid);cur[ch]=(n,eid)
            register(eid,f'line:{j+2}/records/{k}/sensor')
        if prev is not None:
            measured=[];loss=[]
            for ch,(m,v,key) in specs.items():
                a,aid=prev[ch];b,bid=cur[ch];d=b-a
                if d<0 or d>v['max_measured_delta_mwh']:raise ValueError('native counter reset, rollover, decrease or implausible delta; no repair')
                # Source-record IDs here are deterministic DERIVED identifiers.
                # Their two raw endpoint locations remain in the signed index.
                raw=json.dumps([aid,bid],ensure_ascii=False,separators=(',',':')).encode()
                did='derived-counter-delta:'+hashlib.sha256(raw).hexdigest()
                measured.append(dict(boundary_id=m['boundary_id'],physical_meter_channel_id=ch,source_record_id=did,energy_mwh=d,
                    absolute_error_mwh=m['calibration_absolute_error_mwh_bound'],actual_integrated_interval_reading_verified=True))
                if 'independently_verified_loss_mwh_bounds' in m:
                    loss.append(dict(boundary_id=m['boundary_id'],loss_mwh_bounds=m['independently_verified_loss_mwh_bounds']))
            rows.append(dict(start_s=t-step,end_s=t,measurements=measured,internal_losses=loss))
        prev=cur
    if len(rows)!=count:raise ValueError('native source misses required boundary endpoint')
    return rows
