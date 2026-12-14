"""Strict per-offer join for zero-charge typed cap denials before upstream dispatch."""
from collections import Counter
import hashlib

CAP_CODE = 'edumas_relay_cap_denied'
FIXABLE_MISMATCH = 'unexplained_traffic_capture_differs_from_journal'
CAP_REASONS = {'offer_gross_commitment_ceiling', 'campaign_gross_commitment_ceiling', 'turn_generation_commitment_ceiling',
               'campaign_generation_commitment_ceiling', 'arm_generation_commitment_ceiling', 'request_count_ceiling'}      # M19-B v3: the M1 relay's generation cap reasons


def classify(journal, attempts, refusals, wire):
    """Require a one-to-one join and exclude hashes also seen upstream in this offer."""
    if not refusals:
        return []
    upstream = Counter(hashlib.sha256(row['body'].encode()).hexdigest()
                       for row in wire if row['phase'] == 'request')
    proven = []
    for row in refusals:
        sha = row.get('request_sha256')
        amount = row.get('proposed_tokens')
        if (row.get('error') != CAP_CODE or row.get('status') != 429
                or row.get('reason') not in CAP_REASONS or not sha
                or not isinstance(amount, int) or amount <= 0 or sha in upstream):
            return None
        candidates = [r for r in attempts if r[1] == sha]
        zero = [r for r in candidates if r[2:] == ('denied_cap', amount, 0, 1)]
        matches = [r for r in journal if r[0] == 'generation' and r[4] == sha
                   and r[1:4] == [amount, 'returned', 0]]
        if len(candidates) != 1 or len(zero) != 1 or len(matches) != 1:
            return None
        if any(item['request_sha256'] == sha for item in proven):
            return None
        proven.append({**row, 'attempt_id': zero[0][0]})
    # A false count match is insufficient. Check every remaining generation
    # journal entry against the independently captured raw upstream bodies.
    denied = {row['request_sha256'] for row in proven}
    expected = Counter(row[4] for row in journal if row[0] == 'generation' and row[4] not in denied)
    return proven if expected == upstream else None


def adjust(record, proven):
    """Clear only the sealed runner's count mismatch when all evidence agrees."""
    record['local_cap_denials'] = proven or []
    mismatch = record['join_problems']
    if not proven:
        if proven is None:
            mismatch.append('unreconciled_local_relay_refusal')
            record['status'] = 'failed'
        return
    cap, journal = record.get('capture') or {}, record['dispatches']
    if (mismatch == [FIXABLE_MISMATCH] and record['status'] == 'failed'
            and record['http_status'] == 200 and not record['client_error']
            and not record['adopted_after_interruption'] and cap.get('unknown_starts_at_close') == 0
            and journal['generation'] == cap.get('generation', -1) + len(proven)
            and journal['encoder'] + journal['maintenance_encoder'] == cap.get('encoder', -1)):
        record['raw_join_problems'] = list(mismatch)
        record['join_problems'] = []
        record['status'] = 'done'
