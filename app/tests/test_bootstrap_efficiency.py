"""Cloud bootstrap must not grow network requests with every doctor or service."""
from test_workflows import env
from adc_app.routes_resources import resource_payload
from adc_app.db import insert


class CountQueries:
    def __init__(self, connection):
        self.connection, self.count = connection, 0

    def execute(self, *args):
        self.count += 1
        return self.connection.execute(*args)


def test_resource_query_count_is_constant_and_scope_is_preserved(env):
    app, cfg, login, _ = env
    front = login('frontdesk')
    before = front.get('/api/bootstrap').json()
    assert all('proof_reference' not in q for d in before['dentists'] for q in d['qualifications'])
    with app.state.db.write() as c:
        for n in range(30):
            insert(c, 'treatment_definition', treatment_code=f'EX{n:03}', name=f'额外项目{n}', unit_name='次')
            insert(c, 'dentist', employee_no=f'EX{n:03}', name=f'额外医生{n}',
                   birth_date='1990-01-01', home_address='测试', phone='13800000000')
    with app.state.db.read() as c:
        counted = CountQueries(c)
        payload = resource_payload(counted, {'role': 'front', 'clinic_ids': [1]}, cfg.stamp())
    assert counted.count <= 10
    assert [c['id'] for c in payload['clinics']] == [1]
    assert {r['clinic_id'] for r in payload['operatories']} == {1}
    assert len(payload['catalog']) == len(before['catalog']) + 30
    original = {t['id']: t for t in before['catalog']}
    assert all(t == original[t['id']] for t in payload['catalog'] if t['id'] in original)
    assert all(t['unit_price_cents'] is None and t['price_id'] is None
               for t in payload['catalog'] if t['id'] not in original)


def test_bulk_prices_keep_latest_effective_global_price(env):
    app, cfg, login, _ = env
    with app.state.db.write() as c:
        for value, at, clinic in [(12345, '2026-10-30 14:00:00', None),
                                  (23456, '2026-10-30 14:00:00', None),
                                  (99999, '2027-01-01 00:00:00', None),
                                  (34567, '2026-10-30 14:00:00', 1)]:
            insert(c, 'treatment_price', treatment_id=1, unit_price_cents=value,
                   effective_at=at, clinic_id=clinic, operator_id=1, reason='查询优化回归测试')
    front = login('frontdesk')
    t = next(t for t in front.get('/api/bootstrap').json()['catalog'] if t['id'] == 1)
    assert t['unit_price_cents'] == 23456
    admin = login('admin')
    payload = admin.get('/api/bootstrap').json()
    assert any('proof_reference' in q for d in payload['dentists'] for q in d['qualifications'])
