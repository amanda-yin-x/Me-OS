"""Calendar exports only follow owner verification. Never presume midnight or a local offset."""
from datetime import datetime, timezone, timedelta
import pytest
from app.services.deadlines import utc_close, ics


def fields(**extra):
    return dict({'title':'SYNTHETIC opportunity', 'source_url':'https://example.org/apply',
                 'original_deadline_text':'Check with organizer','schedule':'fixed','decision':'accepted'},**extra)


def test_incomplete_deadline_and_clock_changes(client):
    entry=client.post('/api/deadlines',json=fields(closes='2030-05-19T18:00')).json()
    assert entry['deadline_utc'] is None
    path='/api/deadlines/'+entry['id']
    assert client.get(path+'/calendar.ics').status_code==422
    assert client.put(path,json=fields(revision=1,verified=True,evidence='No zone yet')).status_code==422
    with pytest.raises(ValueError):utc_close('2027-11-07T01:30','America/New_York')
    with pytest.raises(ValueError):utc_close('2027-03-14T02:30','America/New_York')
    assert utc_close('2027-11-07T01:30-05:00','America/New_York').startswith('2027-11-07T06:30')
    assert utc_close('2030-05-19T00:01','Asia/Tokyo').startswith('2030-05-18T15:01')


def test_reschedule_retains_uid_history_and_submitted_stops_export(client):
    data=fields(verified=True,evidence='Example organizer notice',timezone='UTC',closes='2099-01-02T18:20')
    r=client.post('/api/deadlines',json=data).json()
    path='/api/deadlines/'+r['id']
    one=client.get(path+'/calendar.ics').text
    assert 'SEQUENCE:0' in one and one.count('BEGIN:VALARM')==3
    data.update(revision=1,closes='2099-01-03T18:20')
    assert client.put(path,json=data).status_code==200
    assert client.put(path,json=data).status_code==409
    two=client.get(path+'/calendar.ics').text
    assert 'SEQUENCE:1' in two and '20990103T182000Z' in two
    assert all('UID:'+r['id']+'@me-os.local' in event for event in (one,two))
    assert client.get(path+'/history').json()[0]['closes']=='2099-01-02T18:20'
    data.update(revision=2,decision='submitted')
    assert client.put(path,json=data).status_code==200
    assert client.get(path+'/calendar.ics').status_code==422


def test_elapsed_reminders_and_line_folding():
    now=datetime.now(timezone.utc)
    row=fields(id='one',revision=2,deadline_utc=(now+timedelta(hours=9)).isoformat(),
               title='中文'*33+'\r\nSUMMARY:fake')
    msg=ics(row,now)
    assert msg.count('BEGIN:VALARM')==1 and 'TRIGGER:-PT6H' in msg
    assert all(len(line.encode())<=75 for line in msg.split('\r\n'))
    assert '\r\nSUMMARY:fake' not in msg


@pytest.mark.parametrize('state',['cancelled','rolling','closed','unknown'])
def test_nonfixed_dates_never_produce_a_reminder(client,state):
    row=client.post('/api/deadlines',json=fields(schedule=state,closes='2099-01-10T01:00',timezone='UTC')).json()
    assert row['deadline_utc'] is None
    assert client.get('/api/deadlines/'+row['id']+'/calendar.ics').status_code==422
