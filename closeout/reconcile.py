from booth.observations import read_playback_evidence


def verify_playback_sequence(round_id, ticks):
    seen = set()
    for sequence, tick in enumerate(ticks, 1):
        identity = (tick['turn_id'], tick['tick_id'])
        if tick['round_id'] != round_id or tick['sequence'] != sequence or identity in seen:
            return False
        seen.add(identity)
    return True


def reconcile_round_playback(db, round_id, stopped_turn_id):
    evidence = read_playback_evidence(db, round_id)
    if evidence['stopped_turn_id'] != stopped_turn_id:
        return None
    ticks = evidence['ticks']
    if len(ticks) != evidence['played_seconds'] or not verify_playback_sequence(round_id, ticks):
        return None
    return ticks
