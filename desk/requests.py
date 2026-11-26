import json
from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    pending_status TEXT NOT NULL DEFAULT 'pending' CHECK (pending_status IN ('pending', 'waiting'))
);
'''


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Request:
    request_id: str
    operation: str
    arguments: dict
    pending_status: str


def fields(body, required, optional=()):
    if not isinstance(body, dict):
        raise InputError('expected a JSON object')
    missing = set(required) - body.keys()
    extra = body.keys() - set(required) - set(optional)
    if missing:
        raise InputError('missing fields: ' + ', '.join(sorted(missing)))
    if extra:
        raise InputError('unknown fields: ' + ', '.join(sorted(extra)))


def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise InputError(f'{label} must be nonblank text')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise InputError(f'{label} must be valid UTF-8 text') from exc
    return value


def seconds(value, label, minimum=0):
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise InputError(f'{label} must be an integer in [{minimum}, {2**63 - 1}]')
    return value


def reject(reason, **values):
    return {'status': 'rejected', 'reason': reason, **values}


def request_fingerprint(operation, arguments):
    return json.dumps([operation, arguments], sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def load_request(db, request_id):
    row = db.execute('SELECT * FROM requests WHERE request_id = ?', (request_id,)).fetchone()
    if row is None:
        return None
    operation, arguments = json.loads(row['fingerprint'])
    return Request(request_id, operation, arguments, row['pending_status'])


def bind_request(db, request_id, operation, arguments):
    fingerprint = request_fingerprint(operation, arguments)
    db.execute(
        'INSERT INTO requests (request_id, fingerprint) VALUES (?, ?) '
        'ON CONFLICT(request_id) DO NOTHING', (request_id, fingerprint),
    )
    existing = load_request(db, request_id)
    if request_fingerprint(existing.operation, existing.arguments) != fingerprint:
        return None
    return existing
