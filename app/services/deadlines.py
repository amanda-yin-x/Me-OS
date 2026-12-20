"""Owner decisions are separate from automatically refreshed public listings."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models import Record, Revision, utcnow
from app.services.core import (all_records, create_record, get_record, normalized_url,
                               profile, record_dict, update_record)


class Deadline(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=500)
    source_url: str = Field(max_length=8000)
    original_deadline_text: str = Field(default='', max_length=5000)
    closes: str = Field(default='', max_length=55)
    timezone: str = Field(default='', max_length=100)
    event_start: str = Field(default='', max_length=500)
    reopening: str = Field(default='', max_length=500)
    schedule: Literal['fixed','rolling','unknown','closed','cancelled'] = 'unknown'
    decision: Literal['review','accepted','submitted','pass'] = 'review'
    preparation_hours: float = Field(default=0,ge=0,le=10000,allow_inf_nan=False)
    verified: bool = False
    evidence: str = Field(default='',max_length=3000)
    lead_id: str | None = None
    revision: int | None = None
    project_id: str | None = None


def utc_close(value, zone):
    if not value or not zone:
        return None
    try:
        tz = ZoneInfo(zone)
        if 'T' not in value or ':' not in value.split('T')[-1]:
            raise ValueError()
        dt = datetime.fromisoformat(value.replace('Z','+00:00'))
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError('Enter an exact local time with an IANA time zone, such as Europe/London.')
    if dt.tzinfo is not None:
        if dt.astimezone(tz).replace(tzinfo=None)!=dt.replace(tzinfo=None):
            raise ValueError('The stated UTC offset conflicts with the time zone.')
        return dt.astimezone(timezone.utc).isoformat()
    choices = {dt.replace(tzinfo=tz,fold=fold).astimezone(timezone.utc) for fold in [0,1]}
    valid = [x for x in choices if x.astimezone(tz).replace(tzinfo=None)==dt]
    if len(valid)!=1:
        raise ValueError('This time is skipped or repeated during a clock change. Confirm the organizer’s UTC offset.')
    return valid[0].isoformat()


def save(s, entry, previous=None):
    data=entry.model_dump(exclude={'revision'})
    if not entry.title.strip() or not normalized_url(entry.source_url):
        raise ValueError('Add an opportunity title and its source link.')
    if entry.project_id:
        get_record(s,entry.project_id,'project')
    if previous:
        if entry.revision!=previous.data.get('revision',1):
            raise ValueError('Deadline revision changed. Reload it before saving.')
        if entry.verified and entry.lead_id:
            lead=get_record(s,entry.lead_id,'discovery_lead')
            data['listing_deadline']=lead.data.get('original_deadline_text')
        if entry.lead_id!=previous.data.get('lead_id'):
            raise ValueError('The original listing cannot be changed.')
    elif entry.lead_id:
        lead=get_record(s,entry.lead_id,'discovery_lead')
        if any(x.get('lead_id')==lead.id for x in all_records(s,'deadline')):
            raise HTTPException(409,'Already tracked. Edit this listing in Projects.')
        data.update(external_id=lead.data.get('external_id'),source_key=lead.data.get('source_key'),
                    listing_url=lead.data.get('url'),listing_deadline=lead.data.get('original_deadline_text'))
    close=utc_close(entry.closes,entry.timezone) if entry.schedule=='fixed' else None
    if entry.verified and (not entry.evidence.strip() or not entry.original_deadline_text.strip() or
                           (entry.schedule=='fixed' and not close) or entry.schedule=='unknown'):
        raise ValueError('Verification needs the organizer’s wording, evidence, and an exact time and zone for a fixed close.')
    data.update(deadline_utc=close,verified_at=utcnow() if entry.verified else None)
    if previous:
        return update_record(s,previous,data)
    return create_record(s,'deadline',dict(data,revision=1))


def describe(s, row, now, zone):
    result=dict(row)
    close=datetime.fromisoformat(row['deadline_utc']) if row.get('deadline_utc') else None
    if close:result['local_close']=close.astimezone(zone).strftime('%b %d, %Y · %H:%M %Z')
    if row['schedule'] in ('closed','cancelled') or row['decision'] in ('submitted','pass'):
        state=row['schedule'] if row['schedule'] in ('closed','cancelled') else row['decision']
    elif row['schedule']=='rolling':state='rolling'
    elif not close or not row.get('verified_at'):state='verify'
    elif close<=now:state='elapsed'
    else:state='upcoming'
    result['state']=state
    if row.get('lead_id'):
        lead=s.get(Record,row['lead_id'])
        latest=lead.data.get('original_deadline_text') if lead else None
        if latest and latest != row.get('listing_deadline') and latest != row.get('original_deadline_text'):
            result['conflicting_listing']=latest
    result['calendar_eligible']=state=='upcoming' and row['decision']=='accepted' and not result.get('conflicting_listing')
    if close and state=='upcoming':
        result['start_by']=(close-timedelta(hours=row.get('preparation_hours',0))).astimezone(zone).isoformat()
    return result


def deadlines(s):
    now=datetime.now(timezone.utc)
    zone=ZoneInfo(profile(s).data['timezone'])
    rows=[describe(s,x,now,zone) for x in all_records(s,'deadline')]
    rows.sort(key=lambda x:(x['state'] not in ('upcoming','verify','rolling'),x['decision']!='accepted',x.get('deadline_utc') or '9999'))
    return {'items':rows,'timezone':str(zone)}


def ics(row,now):
    def stamp(dt):return dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    def escape(s):
        return s.replace('\\','\\\\').replace('\r','').replace('\n','\\n').replace(',','\\,').replace(';','\\;')
    def fold(line):
        out=''
        size=0
        for char in line:
            width=len(char.encode('utf8'))
            if size+width>75:
                out+='\r\n '
                size=1
            out+=char
            size+=width
        return out
    close=datetime.fromisoformat(row['deadline_utc'])
    lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Me-OS//Application deadlines//EN','BEGIN:VEVENT',
           'UID:'+row['id']+'@me-os.local','SEQUENCE:'+str(row['revision']-1),'DTSTAMP:'+stamp(now),
           'DTSTART:'+stamp(close),'SUMMARY:'+escape('Apply by · '+row['title']),
           'DESCRIPTION:'+escape(row['original_deadline_text']+'\n'+row['source_url'])]
    for hours in (168,48,6):
        if close-timedelta(hours=hours)>now:
            lines+=['BEGIN:VALARM','ACTION:DISPLAY','DESCRIPTION:'+escape(row['title']),
                    'TRIGGER:-PT'+str(hours)+'H','END:VALARM']
    lines+=['END:VEVENT','END:VCALENDAR']
    return '\r\n'.join(map(fold,lines))+'\r\n'


def router(db):
    routes=APIRouter(prefix='/api/deadlines')
    @routes.get('')
    def index(s=Depends(db,scope='function')):
        return deadlines(s)

    @routes.post('')
    def create(entry: Deadline,s=Depends(db,scope='function')):
        return record_dict(save(s,entry))

    @routes.put('/{id}')
    def change(id:str,entry: Deadline,s=Depends(db,scope='function')):
        return record_dict(save(s,entry,get_record(s,id,'deadline')))

    @routes.get('/{id}/history')
    def history(id:str,s=Depends(db,scope='function')):
        get_record(s,id,'deadline')
        return [{'saved_at':r.created_at,**r.data} for r in s.scalars(select(Revision).where(Revision.record_id==id).order_by(Revision.revision.desc()))]

    @routes.get('/{id}/calendar.ics')
    def download(id:str,s=Depends(db,scope='function')):
        row=describe(s,record_dict(get_record(s,id,'deadline')),datetime.now(timezone.utc),ZoneInfo(profile(s).data['timezone']))
        if not row['calendar_eligible']:
            raise ValueError('Only accepted, verified and upcoming deadlines can create reminders.')
        return Response(ics(row,datetime.now(timezone.utc)),media_type='text/calendar',
                        headers={'Content-Disposition':'attachment; filename="application-deadline.ics"'})
    return routes
