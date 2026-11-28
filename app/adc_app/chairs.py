"""Dental chairs are bookable resources inside rooms, not aliases for rooms."""
from datetime import datetime, timedelta
from .db import BusinessError, one, rows
from .domain import schedule_for, settings_values, stamp


def upgrade_chairs(c):
    c.execute("""CREATE TABLE IF NOT EXISTS dental_chair(
      id INTEGER PRIMARY KEY, operatory_id INTEGER NOT NULL REFERENCES operatory(id),
      name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)),
      cleanup_minutes INTEGER NOT NULL DEFAULT 0 CHECK(cleanup_minutes BETWEEN 0 AND 60),
      UNIQUE(operatory_id,name))""")
    if 'chair_id' not in {r['name'] for r in c.execute('PRAGMA table_info(appointment)')}:
        c.execute('ALTER TABLE appointment ADD COLUMN chair_id INTEGER REFERENCES dental_chair(id)')
    # Explicit, conservative migration: one default chair per existing room.
    # Existing room names and appointments are retained, including history.
    c.execute("""INSERT INTO dental_chair(operatory_id,name,active)
      SELECT r.id,'01号牙椅',r.active FROM operatory r
      WHERE NOT EXISTS(SELECT 1 FROM dental_chair h WHERE h.operatory_id=r.id)""")
    c.execute("""UPDATE appointment SET chair_id=(SELECT MIN(id) FROM dental_chair h
      WHERE h.operatory_id=appointment.operatory_id) WHERE chair_id IS NULL AND operatory_id IS NOT NULL""")
    c.execute("""CREATE TABLE IF NOT EXISTS chair_block(
      id INTEGER PRIMARY KEY, chair_id INTEGER NOT NULL REFERENCES dental_chair(id),
      starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, reason TEXT NOT NULL,
      created_by INTEGER NOT NULL REFERENCES operator_account(id), created_at TEXT NOT NULL,
      released_at TEXT, released_by INTEGER REFERENCES operator_account(id),
      release_reason TEXT, CHECK(starts_at<ends_at))""")
    c.execute('CREATE INDEX IF NOT EXISTS ix_chair_block_window ON chair_block(chair_id,starts_at,ends_at)')
    c.execute('CREATE INDEX IF NOT EXISTS ix_appointment_chair ON appointment(chair_id,starts_at,ends_at)')
    # Replace room exclusivity with chair exclusivity; a room can hold multiple chairs.
    for name in ('appointment_room_insert', 'appointment_room_update'):
        c.execute('DROP TRIGGER IF EXISTS '+name)
    for suffix, event in [('insert','INSERT'), ('update','UPDATE OF chair_id,operatory_id,starts_at,ends_at')]:
        c.execute('DROP TRIGGER IF EXISTS appointment_chair_'+suffix)
        c.execute(f"""CREATE TRIGGER appointment_chair_{suffix} BEFORE {event} ON appointment
        WHEN NEW.operatory_id IS NOT NULL AND NEW.booking_state IN('CONFIRMED','ARRIVED') AND (
          NOT EXISTS(SELECT 1 FROM dental_chair h JOIN operatory r ON r.id=h.operatory_id
            JOIN dentist_schedule s ON s.clinic_id=r.clinic_id WHERE h.id=NEW.chair_id
            AND r.id=NEW.operatory_id AND s.id=NEW.schedule_id AND r.active=1 AND h.active=1)
          OR EXISTS(SELECT 1 FROM appointment a JOIN dental_chair h ON h.id=a.chair_id
            WHERE a.id<>NEW.id AND a.chair_id=NEW.chair_id AND a.booking_state IN('CONFIRMED','ARRIVED')
            AND a.starts_at<datetime(NEW.ends_at,'+'||h.cleanup_minutes||' minutes')
            AND datetime(a.ends_at,'+'||h.cleanup_minutes||' minutes')>NEW.starts_at)
          OR EXISTS(SELECT 1 FROM chair_block b JOIN dental_chair h ON h.id=b.chair_id
            WHERE b.chair_id=NEW.chair_id AND b.released_at IS NULL
            AND b.starts_at<datetime(NEW.ends_at,'+'||h.cleanup_minutes||' minutes') AND b.ends_at>NEW.starts_at))
        BEGIN SELECT RAISE(ABORT,'dental chair unavailable or overlapping'); END""")
    c.execute("UPDATE app_meta SET value='6' WHERE key='schema_version'")


def chair_rows(c, clinic_ids):
    return rows(c, """SELECT h.*,r.clinic_id,r.name AS operatory_name,r.active AS room_active
      FROM dental_chair h JOIN operatory r ON r.id=h.operatory_id
      WHERE r.clinic_id IN ("""+','.join('?'*len(clinic_ids))+') ORDER BY r.clinic_id,r.id,h.id', clinic_ids)


def check_slot(c, *, clinic_id, dentist_id, patient_id, operatory_id, chair_id,
               starts_at, duration_minutes, exclude_id=0):
    start_dt=datetime.fromisoformat(starts_at) if isinstance(starts_at,str) else starts_at
    end_dt=start_dt+timedelta(minutes=duration_minutes)
    if start_dt.second or start_dt.microsecond or start_dt.minute%5:
        raise BusinessError('预约开始时间请按5分钟刻度填写。')
    if end_dt.date()!=start_dt.date():raise BusinessError('一次预约不能跨越日期。')
    start,end=stamp(start_dt),stamp(end_dt)
    schedule=schedule_for(c,dentist_id,clinic_id,start,end)
    if not schedule:raise BusinessError('该医生在所选门店和时间没有有效出诊安排。',409)
    room=one(c,'SELECT * FROM operatory WHERE id=? AND active=1',(operatory_id,),False)
    if not room or room['clinic_id']!=clinic_id:raise BusinessError('诊室不可用或不属于所选门店。',409)
    if chair_id is None:
        choices=rows(c,'SELECT * FROM dental_chair WHERE operatory_id=? AND active=1',(operatory_id,))
        if len(choices)!=1:raise BusinessError('该诊室有多把牙椅，请明确选择诊疗椅。',409)
        chair=choices[0]
    else:chair=one(c,'SELECT * FROM dental_chair WHERE id=? AND active=1',(chair_id,),False)
    if not chair or chair['operatory_id']!=operatory_id:raise BusinessError('牙椅不可用或不属于所选诊室。',409)
    cleanup=chair['cleanup_minutes']
    blocked=one(c,"""SELECT * FROM chair_block WHERE chair_id=? AND released_at IS NULL
      AND starts_at<? AND ends_at>? ORDER BY starts_at LIMIT 1""",
      (chair['id'],stamp(end_dt+timedelta(minutes=cleanup)),start),False)
    if blocked:raise BusinessError(f"牙椅停用：{blocked['starts_at'][11:16]}—{blocked['ends_at'][11:16]}，{blocked['reason']}。",409)
    collision=one(c,"""SELECT a.starts_at,a.ends_at,a.patient_id,s.dentist_id,a.chair_id,k.name AS clinic_name
      FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id JOIN clinic k ON k.id=s.clinic_id
      WHERE a.id<>? AND a.booking_state IN('CONFIRMED','ARRIVED') AND (
       ((a.patient_id=? OR s.dentist_id=?) AND a.starts_at<? AND a.ends_at>?) OR
       (a.chair_id=? AND a.starts_at<? AND datetime(a.ends_at,?)>?)) ORDER BY a.starts_at LIMIT 1""",
      (exclude_id,patient_id,dentist_id,end,start,chair['id'],stamp(end_dt+timedelta(minutes=cleanup)),f'+{cleanup} minutes',start),False)
    if collision:
        resource='患者' if collision['patient_id']==patient_id and collision['starts_at']<end and collision['ends_at']>start else '医生' if collision['dentist_id']==dentist_id and collision['starts_at']<end and collision['ends_at']>start else '牙椅（含消毒准备间隔）'
        raise BusinessError(f"{resource}时段冲突：{collision['clinic_name']} {collision['starts_at'][11:16]}—{collision['ends_at'][11:16]} 已占用。",409)
    buffer=settings_values(c)['cross_clinic_buffer_minutes']
    if one(c,"""SELECT 1 FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id
       WHERE a.id<>? AND a.booking_state IN('CONFIRMED','ARRIVED') AND s.dentist_id=? AND s.clinic_id<>?
       AND a.starts_at<? AND a.ends_at>? LIMIT 1""",
       (exclude_id,dentist_id,clinic_id,stamp(end_dt+timedelta(minutes=buffer)),stamp(start_dt-timedelta(minutes=buffer))),False):
        raise BusinessError(f'该安排不足以保留跨店移动的 {buffer} 分钟缓冲。',409)
    return {'schedule':schedule,'room':room,'chair':chair,'start':start,'end':end,
            'available_after':stamp(end_dt+timedelta(minutes=cleanup))}
