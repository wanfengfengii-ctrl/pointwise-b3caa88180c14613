"""Demonstrate backup-station takeover, gap filling and receipt reclaim.

Runs entirely over real loopback HTTP on a temporary state directory. After the
round is closed it reclaims the takeover receipt and the fixed excerpt by their
original request numbers, then reopens the same directory and proves the same
terminal results come back by number.
"""
import json
from tempfile import TemporaryDirectory

from demo import exchange, receipt_path
from program.service import create_service, running_server


def run_takeover_demo(directory):
    with running_server(create_service(directory, sample=True)) as address:
        def send(method, path, body=None):
            status, reply = exchange(address, method, path, body)
            if status >= 400:
                raise AssertionError((method, path, status, reply))
            return status, reply

        def post(path, expected=(200,), **body):
            status, reply = send('POST', path, body)
            assert status in expected, (path, expected, status, reply)
            return reply

        post('/rounds/open', program_id='huaili', round_id='old-street', request_id='open')
        post('/mic', action='open', round_id='old-street',
             request_id='main', position_start=1)
        for position in range(1, 5):
            post('/ticks', round_id='old-street', turn_id='main',
                 tick_id=f'M{position}', sound=True, position=position)

        _, waiting_m6 = send('POST', '/ticks', {
            'round_id': 'old-street', 'turn_id': 'main', 'tick_id': 'M6',
            'sound': True, 'position': 6,
        })
        takeover = post('/mic/takeover', round_id='old-street',
                        turn_id='main', request_id='backup')
        b4 = post('/ticks', round_id='old-street', turn_id='backup',
                  tick_id='B4', sound=True, position=4)
        _, waiting_b6 = send('POST', '/ticks', {
            'round_id': 'old-street', 'turn_id': 'backup', 'tick_id': 'B6',
            'sound': True, 'position': 6,
        })
        # Filling beat 5 settles 5 and the waiting beat 6: six seconds total.
        b5 = post('/ticks', round_id='old-street', turn_id='backup',
                  tick_id='B5', sound=True, position=5)
        b6 = post('/ticks', round_id='old-street', turn_id='backup',
                  tick_id='B6', sound=True, position=6)
        post('/mic', action='stop', round_id='old-street',
             turn_id='backup', request_id='stop-backup')
        clip = post('/closeouts', program_id='huaili',
                    round_id='old-street', request_id='clip')

        # Reclaim by original number after closeout, still on the live server.
        _, takeover_receipt = send('GET', receipt_path('backup'))
        _, clip_receipt = send('GET', receipt_path('clip'))

    # Reopen the same state directory and reclaim the identical results.
    with running_server(create_service(directory, sample=True)) as address:
        def send_again(method, path, body=None):
            return exchange(address, method, path, body)

        _, reopened_takeover = send_again('GET', receipt_path('backup'))
        _, reopened_clip = send_again('GET', receipt_path('clip'))
        status, replayed_takeover = send_again('POST', '/mic/takeover', {
            'round_id': 'old-street', 'turn_id': 'main', 'request_id': 'backup',
        })
        assert status == 200, (status, replayed_takeover)

    assert takeover_receipt == takeover
    assert clip_receipt == clip
    assert reopened_takeover == takeover
    assert reopened_clip == clip
    assert replayed_takeover == takeover

    artifact = clip['artifact']
    summary = {
        'mode': 'takeover-demo',
        'early_sixth': {'status': waiting_m6['status'], 'position': 6},
        'takeover': {
            'request_id': takeover['receipt']['request_id'],
            'backup_turn_id': takeover['turn_id'],
            'cutoff_position': takeover['cutoff_position'],
        },
        'b4_reclaims': {
            'status': b4['status'], 'source_turn_id': b4['turn_id'],
            'source_tick_id': b4['tick_id'], 'sequence': b4['sequence'],
        },
        'backup_sixth_waits': {'status': waiting_b6['status'], 'position': 6},
        'fill_fifth': {
            'sequence': b5['sequence'], 'played_seconds': b5['played_seconds'],
        },
        'released_sixth': {
            'source_turn_id': b6['turn_id'], 'source_tick_id': b6['tick_id'],
            'sequence': b6['sequence'],
        },
        'closeout_seconds': artifact['played_seconds'],
        'excerpt': [
            {
                'position': item['position'],
                'turn_id': item['turn_id'],
                'tick_id': item['tick_id'],
                'sequence': item['sequence'],
            }
            for item in artifact['ticks']
        ],
        'reclaimed_after_closeout': {
            'looked_up_by': ['backup', 'clip'],
            'takeover_receipt': takeover_receipt,
            'clip_receipt': clip_receipt,
            'same_after_reopen': reopened_clip == clip and reopened_takeover == takeover,
            'reopened_takeover_receipt': reopened_takeover,
        },
    }
    assert summary['fill_fifth'] == {'sequence': 5, 'played_seconds': 6}
    assert artifact['played_seconds'] == 6
    assert [item['position'] for item in artifact['ticks']] == [1, 2, 3, 4, 5, 6]
    assert [(item['turn_id'], item['tick_id']) for item in artifact['ticks']] == [
        ('main', 'M1'), ('main', 'M2'), ('main', 'M3'), ('main', 'M4'),
        ('backup', 'B5'), ('backup', 'B6'),
    ]
    return summary


def main():
    with TemporaryDirectory(prefix='huaili-takeover-demo-') as directory:
        summary = run_takeover_demo(directory)
    # The ordinary workday still runs exactly as before.
    from demo import run_workday, scenario_report
    with TemporaryDirectory(prefix='huaili-ordinary-demo-') as ordinary_dir:
        summary['ordinary_workday'] = scenario_report(run_workday(ordinary_dir))
    print('POINTWISE_SCENARIO ' + json.dumps(summary, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
