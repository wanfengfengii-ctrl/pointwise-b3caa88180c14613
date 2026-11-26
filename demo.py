import json
from contextlib import closing
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from urllib.parse import quote

from program.seed import load_sample_agenda
from program.service import create_service, running_server


def exchange(address, method, path, body=None):
    with closing(HTTPConnection(*address, timeout=12)) as connection:
        data = json.dumps(body).encode('utf-8') if body is not None else None
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())


def receipt_path(request_id):
    return '/receipts/' + quote(request_id, safe='')


def run_workday(directory):
    def post(path, expected='ok', **body):
        status, reply = exchange(address, 'POST', path, body)
        if (status, reply['status']) != (200, expected):
            raise AssertionError((path, body, status, reply))
        return reply

    def begin(round_id, request_id):
        post('/rounds/open', request_id='open-' + request_id, program_id='huaili', round_id=round_id)
        return post('/mic', action='open', round_id=round_id, request_id=request_id)

    def tick(round_id, turn_id, tick_id, sound=True):
        return post('/ticks', expected='played' if sound else 'silence',
                    round_id=round_id, turn_id=turn_id, tick_id=tick_id, sound=sound)

    originals = {}
    with running_server(create_service(directory, sample=True)) as address:
        post('/agenda', **load_sample_agenda())
        originals['mic-first'] = begin('old-street', 'mic-first')
        first_turn = originals['mic-first']['turn_id']
        first = tick('old-street', first_turn, 'P20')
        silence = tick('old-street', first_turn, 'S1', False)
        second = tick('old-street', first_turn, 'P10')
        replay = tick('old-street', first_turn, 'P20')
        originals['lower-first'] = post('/limits/lower', request_id='lower-first',
                                        round_id='old-street', limit_seconds=5)
        post('/mic', action='stop', round_id='old-street', turn_id=first_turn, request_id='stop-first')
        second_turn = begin('river', 'mic-second')['turn_id']
        for tick_id in ('R3', 'R1', 'R2'):
            tick('river', second_turn, tick_id)
        post('/mic', action='stop', round_id='river', turn_id=second_turn, request_id='stop-second')
        for request_id, round_id in (('excerpt-second', 'river'), ('excerpt-first', 'old-street')):
            originals[request_id] = post('/closeouts', program_id='huaili', round_id=round_id,
                                         request_id=request_id)
        originals['total'] = post('/closeouts', program_id='huaili', request_id='total')

    redeemed = {}
    with running_server(create_service(directory, sample=True)) as address:
        for request_id in ('total', 'excerpt-first', 'excerpt-second', 'mic-first', 'lower-first'):
            status, reply = exchange(address, 'GET', receipt_path(request_id))
            if status != 200 or reply != originals[request_id]:
                raise AssertionError((request_id, originals[request_id], status, reply))
            redeemed[request_id] = reply
    return {'first': first, 'silence': silence, 'second': second, 'replay': replay,
            'originals': originals, 'redeemed': redeemed}


def scenario_report(workday):
    total = workday['redeemed']['total']['artifact']
    rounds = total['rounds']
    actual = {
        'first_sequence': workday['first']['sequence'],
        'second_sequence': workday['second']['sequence'],
        'silence_seconds': workday['silence']['played_seconds'],
        'replay_sequence': workday['replay']['sequence'],
        'lowered_limit': workday['redeemed']['lower-first']['limit_seconds'],
    }
    downstream = {
        'program_seconds': total['played_seconds'],
        'round_order': [item['round_id'] for item in rounds],
        'round_seconds': [item['played_seconds'] for item in rounds],
        'ticks_by_round': [[tick['tick_id'] for tick in item['ticks']] for item in rounds],
    }
    expected = {'first_sequence': 1, 'second_sequence': 2, 'silence_seconds': 1,
                'replay_sequence': 1, 'lowered_limit': 5}
    downstream_expected = {
        'program_seconds': 5, 'round_order': ['old-street', 'river'], 'round_seconds': [2, 3],
        'ticks_by_round': [['P20', 'P10'], ['R3', 'R1', 'R2']],
    }
    if actual != expected or downstream != downstream_expected:
        raise AssertionError((expected, actual, downstream_expected, downstream))
    return {
        'case_id': 'v8',
        'input': {'rounds': ['old-street', 'river'], 'initial_limit_seconds': 8,
                  'first_round': ['P20', 'S1 (静音)', 'P10', 'P20 (重投)'],
                  'lower_to': 5, 'second_round': ['R3', 'R1', 'R2']},
        'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream,
        'code_paths': ['booth/playback.py', 'floor/limits.py', 'closeout/reconcile.py',
                       'closeout/program_total.py', 'desk/redelivery.py'],
        'oracle': '按发送顺序手数唯一声音拍，首轮两拍、次轮三拍，合计五秒。静音和重投均不增时。',
    }


def main():
    with TemporaryDirectory(prefix='huaili-demo-') as directory:
        report = scenario_report(run_workday(directory))
    print('POINTWISE_SCENARIO ' + json.dumps(report, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
