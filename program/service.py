import argparse
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import unquote

from booth import airtime, ledger, microphone, positions as booth_positions
from booth.playback import submit_tick
from closeout import excerpts, program_total
from closeout.finalize import close_program, close_round
from desk import receipts, requests
from desk.lookup import lookup_request
from desk.requests import InputError, load_request, text
from floor import decisions, turns
from floor.grants import close_microphone, open_microphone
from floor.limits import OPERATION, request_lower_limit, resume_lower_limit
from floor.takeover import SCHEMA as TAKEOVER_SCHEMA, request_takeover
from program import calendar, rounds
from program.agenda import register_agenda
from program.opening import open_round
from program.seed import initialize_sample


class Store:
    def __init__(self, path, schemas):
        self.path = path
        with closing(self._connect()) as db:
            db.executescript('BEGIN IMMEDIATE;\n' + '\n'.join(schemas) + '\nCOMMIT;')

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        return db

    @contextmanager
    def _transaction(self, start):
        with closing(self._connect()) as db:
            db.execute(start)
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def read(self):
        return self._transaction('BEGIN')

    def write(self):
        return self._transaction('BEGIN IMMEDIATE')


@dataclass(frozen=True)
class Service:
    host: Store
    booth: Store
    limit_link: object


def _migrate_store(store, column_specs):
    """Add columns introduced after the initial release to reused state dirs."""
    with store.write() as db:
        for table, column, declaration in column_specs:
            columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
            if column not in columns:
                db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {declaration}')


def create_service(directory, *, sample=False, limit_link_factory=airtime.BoothLimitLink):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    host = Store(directory / 'host.sqlite3', (
        calendar.SCHEMA, rounds.SCHEMA, requests.SCHEMA, receipts.SCHEMA,
        turns.SCHEMA, decisions.SCHEMA, excerpts.SCHEMA, program_total.SCHEMA,
        TAKEOVER_SCHEMA,
    ))
    booth = Store(directory / 'booth.sqlite3', (
        airtime.SCHEMA, microphone.SCHEMA, ledger.SCHEMA, booth_positions.SCHEMA,
    ))
    _migrate_store(booth, (
        ('airtime', 'position_mode',
         "INTEGER NOT NULL DEFAULT 0 CHECK (position_mode IN (0, 1))"),
        ('ticks', 'position', 'INTEGER CHECK (position >= 1)'),
    ))
    if sample:
        with host.write() as db:
            initialize_sample(db)
    return Service(host, booth, limit_link_factory(booth))


def _get_receipt(service, path):
    encoded = path.removeprefix('/receipts/')
    if not encoded or '/' in encoded:
        return {'status': 'not_found'}
    try:
        request_id = text(unquote(encoded, errors='strict'), 'request_id')
    except UnicodeDecodeError as exc:
        raise InputError('request_id is not valid UTF-8') from exc
    with service.host.read() as db:
        request = load_request(db, request_id)
        reply = lookup_request(db, request_id)
    if request is not None and request.operation == OPERATION and reply['status'] == 'pending':
        return resume_lower_limit(service.host, service.limit_link, request_id, deliver=False)
    return reply


def _post(service, path, body):
    host, booth = service.host, service.booth
    if path == '/agenda':
        with host.write() as db:
            return register_agenda(db, body)
    if path == '/rounds/open':
        with host.write() as db:
            return open_round(db, body)
    if path == '/mic':
        action = body.get('action')
        if action == 'open':
            return open_microphone(host, booth, body)
        if action == 'stop':
            return close_microphone(host, booth, body)
        raise InputError('action must be open or stop')
    if path == '/mic/takeover':
        return request_takeover(host, booth, body)
    if path == '/ticks':
        return submit_tick(booth, body)
    if path == '/limits/lower':
        return request_lower_limit(host, service.limit_link, body)
    if path == '/closeouts':
        if 'round_id' in body:
            return close_round(host, booth, body)
        return close_program(host, body)
    return {'status': 'not_found'}


HTTP_STATUS = {
    'ok': 200, 'played': 200, 'silence': 200, 'pending': 202, 'waiting': 202,
    'invalid': 400, 'not_found': 404, 'rejected': 409,
}


def dispatch_request(service, method, path, body=None):
    try:
        if method == 'GET' and path.startswith('/receipts/'):
            reply = _get_receipt(service, path)
        elif method == 'POST':
            if not isinstance(body, dict):
                raise InputError('expected a JSON object')
            reply = _post(service, path, body)
        else:
            reply = {'status': 'not_found'}
    except InputError as exc:
        reply = {'status': 'invalid', 'reason': str(exc)}
    return HTTP_STATUS[reply['status']], reply


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError('duplicate JSON field')
        result[key] = value
    return result


def _invalid_constant(value):
    raise InputError(f'invalid JSON constant {value}')


def serve(service, port=0):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send(self, status, reply):
            data = json.dumps(reply, ensure_ascii=False).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                return

        def do_GET(self):
            self._send(*dispatch_request(service, 'GET', self.path))

        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1024 * 1024:
                    raise InputError('invalid JSON body length')
                body = json.loads(
                    self.rfile.read(length).decode('utf-8'),
                    object_pairs_hook=_unique_object, parse_constant=_invalid_constant,
                )
            except (ValueError, RecursionError):
                self._send(400, {'status': 'invalid', 'reason': 'invalid JSON body'})
                return
            self._send(*dispatch_request(service, 'POST', self.path, body))

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


@contextmanager
def running_server(service, port=0):
    with serve(service, port) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description='槐里社区口述史话筒服务')
    parser.add_argument('--directory', default='state', help='directory for the two SQLite stores')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--sample', action='store_true')
    args = parser.parse_args()
    service = create_service(args.directory, sample=args.sample)
    with serve(service, args.port) as server:
        print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
