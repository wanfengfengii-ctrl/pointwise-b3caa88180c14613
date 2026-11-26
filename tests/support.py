import unittest
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from threading import Event

from booth.airtime import BoothLimitLink
from demo import exchange, receipt_path
from program.service import create_service, running_server


class HttpCase(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory(prefix='huaili-test-'))
        self.server = self.enterContext(ExitStack())
        self.restart()

    def restart(self, link_factory=None):
        self.server.close()
        options = {} if link_factory is None else {'limit_link_factory': link_factory}
        service = create_service(self.directory, sample=True, **options)
        self.address = self.server.enter_context(running_server(service))

    def post(self, path, code=200, **body):
        status, reply = exchange(self.address, 'POST', path, body)
        self.assertEqual(status, code, reply)
        return reply

    def get(self, request_id, code=200):
        status, reply = exchange(self.address, 'GET', receipt_path(request_id))
        self.assertEqual(status, code, reply)
        return reply

    def open_round(self, round_id='old-street', request_id='open-1', code=200):
        return self.post('/rounds/open', code, program_id='huaili', round_id=round_id, request_id=request_id)

    def start(self, round_id='old-street', request_id='mic-1', code=200):
        return self.post('/mic', code, action='open', round_id=round_id, request_id=request_id)

    def stop(self, turn_id, round_id='old-street', request_id='stop-1', code=200):
        return self.post('/mic', code, action='stop', round_id=round_id,
                         turn_id=turn_id, request_id=request_id)

    def tick(self, turn_id, tick_id, *, round_id='old-street', sound=True, code=200):
        return self.post('/ticks', code, round_id=round_id, turn_id=turn_id, tick_id=tick_id, sound=sound)

    def lower(self, limit=5, *, round_id='old-street', request_id='L1', code=200):
        return self.post('/limits/lower', code, round_id=round_id, request_id=request_id, limit_seconds=limit)

    def closeout(self, request_id, round_id=None, code=200):
        body = {'request_id': request_id, 'program_id': 'huaili'}
        if round_id is not None:
            body['round_id'] = round_id
        return self.post('/closeouts', code, **body)

    def open_and_start(self):
        self.open_round()
        return self.start()['turn_id']

    def play_numbered(self, turn_id, count):
        for number in range(1, count + 1):
            tick = self.tick(turn_id, f'P{number}')
            self.assertEqual((tick['status'], tick['sequence']), ('played', number))


class HeldDelivery:
    def __init__(self, phase, *, drop):
        self.phase = phase
        self.drop = drop
        self.entered = Event()
        self.release = Event()

    def __call__(self, booth):
        self.link = BoothLimitLink(booth)
        return self

    def _hold(self):
        self.entered.set()
        if not self.release.wait(8):
            raise RuntimeError('delivery fixture was not released')
        if self.drop:
            raise TimeoutError('delivery fixture dropped the message')

    def apply(self, request_id, round_id, requested_seconds, initial_limit_seconds):
        if request_id == 'L1' and self.phase == 'before':
            self._hold()
        decision = self.link.apply(request_id, round_id, requested_seconds, initial_limit_seconds)
        if request_id == 'L1' and self.phase == 'after':
            self._hold()
        return decision

    def lookup(self, request_id):
        if request_id == 'L1' and self.drop:
            raise TimeoutError('delivery fixture withheld the lookup answer')
        return self.link.lookup(request_id)
