"""Conservative source-grounded suggestions; no model or automatic status changes."""
import datetime as dt
import re
from zoneinfo import ZoneInfo

def suggestion(record,timezone):
    text=record['text'];lower=text.casefold()
    kind='my promise' if re.search(r"\b(i will|i'll|i promise|we will|we'll)\b",lower) else 'request' if re.search(r'\b(please|can you|could you|would you)\b',lower) else ''
    day=dt.datetime.fromisoformat(record['occurred_at']).astimezone(ZoneInfo(timezone)).date()
    dates=set()
    for value in re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text):
        try:dates.add(dt.date.fromisoformat(value))
        except ValueError:pass
    if re.search(r'\btomorrow\b',lower):dates.add(day+dt.timedelta(days=1))
    if re.search(r'\btoday\b',lower):dates.add(day)
    due=next(iter(dates)).isoformat() if len(dates)==1 else ''
    questions=['Who owns this commitment?','Is this still open?']
    if not due:questions.append('What is the confirmed deadline?')
    if len(dates)>1:questions.append('Several dates appear; which one is the deadline?')
    return {'kind':kind,'due':due,'owner':'','confidence':'review required','reason':'Matched explicit promise/request wording and date tokens; sender identity and delivery were not inferred.','questions':questions}

def end_of_day(connect,timezone,now):
    zone=ZoneInfo(timezone);day=now.astimezone(zone).date()
    with connect() as db:
        events=[dict(r) for r in db.execute("SELECT e.task_id,e.event,e.happened,t.title,t.status FROM events e JOIN tasks t ON t.id=e.task_id WHERE e.event='Status changed manually to completed' ORDER BY e.id")]
        active=[dict(r) for r in db.execute("SELECT id,title,due,status FROM tasks WHERE status!='completed'")]
    completed={row['task_id']:row for row in events if dt.datetime.fromisoformat(row['happened']).astimezone(zone).date()==day and row['status']=='completed'}
    return {'date':day.isoformat(),'completed_today':list(completed.values()),'still_open':[row for row in active if row['due'] and row['due']<=day.isoformat()],'undated':[row for row in active if not row['due']],'basis':'Saved manual status events and due dates only. No reply or ticket completion was inferred.'}
