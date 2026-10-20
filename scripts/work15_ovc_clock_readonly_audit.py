"""Read-only OVC minute/clock fault report from existing systemd logs and Work15 journal.

Never changes timestamp acceptance, broker state, clocks, services, or SQLite.
"""
import argparse,collections,json,sqlite3,subprocess
from datetime import datetime,timezone

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--minutes',type=int,default=45)
    p.add_argument('--db',default='/var/lib/work15/work15_shadow.sqlite')
    a=p.parse_args()
    if not 1<=a.minutes<=1440:raise SystemExit('INVALID_WINDOW')
    cmd=['journalctl','-u','work15-shadow-receiver.service',
         '--since',f'{a.minutes} minutes ago','--no-pager','-o','cat']
    got=subprocess.run(cmd,capture_output=True,text=True,timeout=15,check=False)
    if got.returncode:raise SystemExit('JOURNAL_READ_FAILED (try sudo)')
    events=collections.Counter();reasons=collections.Counter()
    skew=collections.Counter();boundary=collections.Counter();last={}
    primary_status=collections.Counter();chart_status=collections.Counter();diagnostic_status=collections.Counter()
    for line in got.stdout.splitlines():
        start=line.find('{')
        if start<0:continue
        try:obj=json.loads(line[start:])
        except (ValueError,TypeError):continue
        event=obj.get('event')
        if event:
            events[event]+=1
            last[event]=obj.get('bar_minute_utc') or obj.get('bar_close_time_utc') or ''
        if event=='OVC_PRIMARY_INGEST':primary_status[str(obj.get('status','UNKNOWN'))]+=1
        if event=='O3103_CHART_SOURCE':chart_status[str(obj.get('status','UNKNOWN'))]+=1
        if event=='MINUTE_DIAGNOSTIC':
            diagnostic_status[str(obj.get('status','UNKNOWN'))]+=1
            reasons[obj.get('reason','UNKNOWN')]+=1
            for reason in obj.get('stream_fault_reasons',[]) or []:reasons[reason]+=1
        if event=='OVC_CLOCK_SKEW_AGGREGATE':
            for k,n in (obj.get('clock_skew_seconds_counts') or {}).items():skew[str(k)]+=int(n)
            for k,n in (obj.get('clock_skew_boundary_counts') or {}).items():boundary[str(k)]+=int(n)
    con=sqlite3.connect('file:'+a.db+'?mode=ro',uri=True,timeout=4)
    try:
        counts=dict(con.execute("SELECT substr(key,5,instr(substr(key,5),':')-1),COUNT(*) FROM entries WHERE key LIKE 'obs:%' GROUP BY 1").fetchall())
        row=con.execute("SELECT payload FROM entries WHERE key LIKE 'obs:bar:%' ORDER BY seq DESC LIMIT 1").fetchone()
        bar=json.loads(row[0]) if row else None
    finally:con.close()
    age=None
    if bar:
        dt=datetime.fromisoformat(bar['received_at'].replace('Z','+00:00'))
        age=round((datetime.now(timezone.utc)-dt).total_seconds())
    print(json.dumps({'status':'OVC_READ_ONLY_CLOCK_AUDIT','window_minutes':a.minutes,
          'event_counts':events,'fault_reason_counts':reasons,
          'primary_ingest_status_counts':primary_status,
          'chart_source_status_counts':chart_status,
          'minute_diagnostic_status_counts':diagnostic_status,
          'clock_skew_seconds_counts':skew,'clock_skew_boundary_counts':boundary,
          'last_event_buckets_utc':last,
          'work15_observation_counts':counts,
          'last_accepted_bar_start_utc':bar.get('start_at') if bar else None,
          'last_accepted_bar_receipt_age_seconds':age,
          'clock_validation_changed':False,'service_restarted':False,
          'order_execution_permitted':False},indent=2,default=dict))
if __name__=='__main__':main()
