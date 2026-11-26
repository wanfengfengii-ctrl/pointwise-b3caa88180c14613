from booth.airtime import read_effective_limit
from booth.ledger import count_played_ticks, read_played_ticks
from booth.microphone import read_turn_state


def read_airtime_summary(db, round_id):
    return {
        'round_id': round_id,
        'limit_seconds': read_effective_limit(db, round_id),
        'played_seconds': count_played_ticks(db, round_id),
    }


def read_playback_evidence(db, round_id):
    state = read_turn_state(db, round_id)
    return {
        **read_airtime_summary(db, round_id),
        'stopped_turn_id': state.turn_id if state is not None and not state.active else None,
        'ticks': [tick.evidence() for tick in read_played_ticks(db, round_id)],
    }
