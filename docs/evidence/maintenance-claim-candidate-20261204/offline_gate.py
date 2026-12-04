"""File/double-only maintenance gate. No process, database or network adapters.

The r9 object is supplied by an offline harness. Its original validate_record,
validate_approval and chain_checks are reused without raising MAX_LINKS. Runtime
observations are test data, never an authorization to issue a real lease.
"""
import pathlib
import re
import stat
import types
from claim_once import Refused, digest, strict_json, exact_epoch, check_live, validate, claim_once


def require(ok, reason):
    if ok is not True:
        raise Refused(reason)


def read(path):
    path = pathlib.Path(path)
    require(path.is_file() and not path.is_symlink(), 'FILE_UNCONFIRMED')
    return path.read_bytes()


def clone(fn, **changes):
    scope = dict(fn.__globals__, **changes)
    return types.FunctionType(fn.__code__, scope, fn.__name__, fn.__defaults__, fn.__closure__)


class OfflineGate:
    """All observations supplied afresh on every call, including preflight.

    manifest: exact relative path -> raw SHA256, covering the whole preserved
    history tree. expected state is independent of approval/observation data.
    r9 is the pinned original module, loaded only by a network-blocked harness.
    """
    def __init__(self, root, manifest, r9, observe, expected, clock):
        self.root = pathlib.Path(root)
        self.manifest = dict(manifest)
        self.r9, self.observe, self.expected = r9, observe, dict(expected)
        self.clock = clock
        require({'kernel_boot', 'session_status', 'session_mode', 'order_ids', 'predecessor_runner_pid',
                 'predecessor_observer_pid', 'predecessor_watchdog_pid'} <= set(expected), 'EXPECTED_STATE_INCOMPLETE')
        require(expected['session_status'] == 'RUNNING' and expected['session_mode'] == 'REAL' and type(expected['order_ids']) is list,
                'EXPECTED_EXECUTION_INVALID')

    def files(self, rec):
        require(bool(self.manifest), 'EMPTY_HISTORY')
        actual = {}
        for path in self.root.rglob('*'):
            require(not path.is_symlink(), 'HISTORY_SYMLINK')
            if path.is_file():
                actual[path.relative_to(self.root).as_posix()] = digest(read(path))
        require(actual == self.manifest, 'HISTORY_BYTES_OR_LIST_CHANGED')
        # Deterministic manifest binding includes names as well as raw digests.
        import json
        bound = json.dumps(self.manifest, sort_keys=True, separators=(',', ':')).encode()
        require(digest(bound) == rec['previous_evidence_sha256'], 'HISTORY_NOT_BOUND')

    def history(self, rec, state):
        tr = self.r9
        pred = self.root / rec['predecessor']
        raw = read(pred / tr.RECORD)
        old = tr.validate_record(strict_json(raw))
        cfg = strict_json(read(pred / 'run-config.json'))
        require(cfg['mode'] == 'transition' and cfg['batch_name'] == rec['predecessor']
                and cfg['predecessor'] == old['predecessor']['batch']
                and cfg['transition'] == {'record_sha256': digest(raw)}
                and old['successor']['batch'] == rec['predecessor']
                and old['successor']['review_pin'] == cfg['lease']['review_pin']
                and cfg['lease']['accepted_product_boot_id'] == rec['prior_boot']
                and exact_epoch(old['execution']['started_epoch']) == exact_epoch(rec['started_epoch']),
                'TRANSITION_CONFIG_NOT_LINKED')
        approval_raw = read(pred / tr.APPROVAL_COPY)
        approval = tr.validate_approval(strict_json(approval_raw))
        consumed = strict_json(read(pred / tr.CONSUMED))
        names = list(tr.marker_names(old, digest(approval_raw)))
        block = self.root / 'blocks'
        bodies = [read(block / n) for n in names]
        require(bodies[0] == bodies[1], 'TRANSITION_MARKERS_DIFFER')
        body = strict_json(bodies[0])
        expected_keys = {'batch', 'pid', 'at', 'mode', 'from_batch', 'origin_batch',
                         'started_epoch', 'from_run_lock_sha256', 'record_sha256', 'approval_sha256'}
        begin, end = tr.kst_exact(approval['approved_at_kst']), tr.kst_exact(approval['expires_at_kst'])
        require(approval['transition_record_sha256'] == digest(raw)
                and approval['predecessor_batch'] == old['predecessor']['batch']
                and approval['successor_batch'] == rec['predecessor']
                and tr.aware_epoch(old['hold']['at']) <= begin < end
                and end - begin <= tr.APPROVAL_MAX_SECONDS, 'OLD_APPROVAL_NOT_LINKED')
        require(set(consumed) == {'markers', 'marker_sha256', 'spec', 'at'}
                and consumed['markers'] == names and consumed['marker_sha256'] == digest(bodies[0])
                and set(body) == expected_keys and body['mode'] == 'transition'
                and tr.basename(body['batch']) == rec['predecessor']
                and type(body['pid']) is int and body['pid'] == state['predecessor_runner_pid']
                and body['from_batch'] == old['predecessor']['batch']
                and body['origin_batch'] == old['origin']['batch']
                and body['started_epoch'] == old['execution']['started_epoch']
                and body['record_sha256'] == digest(raw)
                and body['approval_sha256'] == digest(approval_raw)
                and body['from_run_lock_sha256'] == old['block_dir']['RUN-LOCK']
                and begin <= tr.aware_epoch(body['at']) <= tr.aware_epoch(consumed['at']) < end,
                'OLD_CONSUMPTION_NOT_LINKED')
        spec = consumed['spec']
        expected_blocks = dict(old['block_dir'], **{n: digest(bodies[0]) for n in names})
        require(tr.valid_spec(spec) and spec['block_dir_expected'] == expected_blocks
                and spec['record_sha256'] == digest(raw) and spec['approval_sha256'] == digest(approval_raw)
                and tr.basename(spec['batch_root']) == rec['predecessor']
                and tr.basename(spec['predecessor_root']) == old['predecessor']['batch']
                and tr.basename(spec['origin_root']) == old['origin']['batch'], 'OLD_SPEC_NOT_LINKED')
        observer = strict_json(read(pred / '01-DYNAMIC-94' / 'observer-config.json'))
        require(observer.get('transition') == spec, 'OLD_OBSERVER_NOT_LINKED')
        require(observer['lease'] == cfg['lease']
                and tr.exact_epoch(observer['baseline_started_epoch']) == exact_epoch(rec['started_epoch'])
                and observer['adopt_expected_started_at'] == old['execution']['started_at_kst'], 'OLD_EXECUTION_NOT_LINKED')
        # Clone function namespaces instead of mutating imported r9/ho globals.
        # No original /proc function is reachable through this call path.
        ho = types.SimpleNamespace(**vars(tr.ho))
        def pid_state(pid):
            value = state['historical_processes'].get(str(pid))
            require(value in ('dead', 'other'), 'HISTORICAL_PROCESS_UNCONFIRMED')
            return value
        ho.pid_state = pid_state
        dead = clone(tr.proven_not_control, ho=ho)
        checks = clone(tr.chain_checks, ho=ho, proven_not_control=dead)
        result, _ = checks(old, self.root / old['predecessor']['batch'],
                           self.root / old['origin']['batch'], block, names)
        require(bool(result) and all(v is True for v in result.values()), 'R9_HISTORY_REFUSED')
        return old, expected_blocks

    def current_hold(self, rec, state, historical):
        tr = self.r9
        pred = self.root / rec['predecessor']
        folder = pred / '01-DYNAMIC-94'
        out = folder / 'observer-output'
        raw = read(out / 'hold.json')
        hold = strict_json(raw)
        require(set(hold) == tr.ho.HOLD_KEYS and hold['status'] == tr.ho.HOLD_STATUS
                and type(hold['sid']) is int and hold['sid'] == 94
                and hold['reason'] in tr.PLANNED_HOLD_REASONS
                and hold['stop_sent_by_this_monitor'] is False and hold['lease_renewal'] == 'STOPPED'
                and strict_json(read(out / 'error.json')) == hold
                and strict_json(read(out / 'error.json'))['stop_sent_by_this_monitor'] is False
                and type(strict_json(read(out / 'error.json'))['sid']) is int, 'CURRENT_HOLD_UNVERIFIED')
        phase = strict_json(read(folder / 'phase.json'))
        require(re.fullmatch(rb'[1-9][0-9]*(?:\r?\n)?', read(pred / 'pid.txt')) is not None
                and int(read(pred / 'pid.txt')) == state['predecessor_runner_pid']
                and set(phase) == {'phase', 'observer_pid', 'watchdog_pid'}
                and phase['phase'] in ('ADMITTING', 'OBSERVING')
                and type(phase['observer_pid']) is int and type(phase['watchdog_pid']) is int
                and phase['observer_pid'] == state['predecessor_observer_pid']
                and phase['watchdog_pid'] == state['predecessor_watchdog_pid'], 'CURRENT_PIDS_NOT_LINKED')
        for k in ('predecessor_runner_pid', 'predecessor_observer_pid', 'predecessor_watchdog_pid'):
            require(state['historical_processes'].get(str(state[k])) in ('dead', 'other'), 'CURRENT_PROCESS_UNCONFIRMED')
        require(not any((p / n).exists() for p in (pred, folder)
                        for n in ('CANCEL', 'final.json', 'sent-start', 'start-response.json')), 'CURRENT_CANCEL_OR_START')
        held = tr.aware_epoch(hold['at'])
        grant = strict_json(read(out / 'lease-granted.json'))
        require(isinstance(grant,dict) and set(grant)=={'at','first_grant','product_boot_id','target','ttl_seconds'}
                and grant['first_grant'] is True and grant['target']=='DYNAMIC:94'
                and type(grant['ttl_seconds']) is int and grant['ttl_seconds']==90
                and grant['product_boot_id']==rec['prior_boot'], 'PREVIOUS_FIRST_GRANT_INVALID')
        try: granted_at=tr.exact_epoch(grant['at'])
        except (ValueError,TypeError) as exc: raise Refused('PREVIOUS_FIRST_GRANT_TIME_INVALID') from exc
        consumed=strict_json(read(pred / tr.CONSUMED))
        require(tr.aware_epoch(consumed['at']) <= granted_at <= held, 'PREVIOUS_FIRST_GRANT_TIME_UNLINKED')
        require(held <= exact_epoch(state['db_epoch']), 'HOLD_IN_FUTURE')
        actual = tr.listing(self.root / 'blocks')
        linked = 0
        for name in set(actual) - set(historical):
            doc = strict_json(read(self.root / 'blocks' / name))
            if tr._BLOCK_TS.fullmatch(name):
                require(set(doc) == {'sid', 'reason', 'at'} and type(doc['sid']) is int and doc['sid'] == 94
                        and doc['reason'] == 'HOLD_NO_LEASE:' + hold['reason']
                        and held <= tr.block_name_epoch(name) <= tr.aware_epoch(doc['at']) <= held + tr.BLOCK_LINK_SECONDS,
                        'NEW_BLOCK_UNLINKED')
                linked += 1
            elif name == 'BLOCKED-RUNNER-%d.json' % state['predecessor_runner_pid']:
                require(doc == {'reason': tr.ho.RUNNER_BLOCK_REASON}
                        and strict_json(read(pred / 'error.json')) == tr.ho.RUNNER_ERROR, 'RUNNER_BLOCK_UNLINKED')
            else:
                raise Refused('UNKNOWN_NEW_BLOCK')
        require(linked > 0, 'CURRENT_HOLD_BLOCK_MISSING')

    def __call__(self, rec):
        try:
            return self._check(rec)
        except Refused:
            raise
        except Exception as exc:
            raise Refused('GATE_EVIDENCE_OR_OBSERVATION_INVALID') from exc

    def _check(self, rec):
        self.files(rec)
        state = self.observe()
        require(type(state) is dict, 'OBSERVATION_UNKNOWN')
        now = exact_epoch(self.clock())
        require(abs(now - exact_epoch(state['observed_epoch'])) <= 5
                and abs(now - exact_epoch(state['db_epoch'])) <= 5, 'OBSERVATION_STALE')
        for key, value in self.expected.items():
            require(key in state and type(state[key]) is type(value) and state[key] == value,
                    'STATE_CHANGED:' + key)
        require(state['batch'] == rec['predecessor'] and state['product_boot'] == rec['next_boot']
                and state['review_pin'] == rec['review_pin'] and state['source_sha'] == rec['source_sha']
                and state['image_sha'] == rec['image_sha']
                and exact_epoch(state['started_epoch']) == exact_epoch(rec['started_epoch']), 'RUNTIME_NOT_BOUND')
        for key in ('open_positions', 'closing_positions', 'pending_orders', 'unsettled', 'cleanup_pending'):
            require(type(state.get(key)) is int and state[key] == 0, 'NOT_QUIESCENT:' + key)
        require(state.get('lease_valid') is False and state.get('lease_contract_ok') is True
                and state.get('control_processes') == [] and state.get('process_read_ok') is True
                and state.get('db_read_ok') is True, 'RUNTIME_UNCONFIRMED')
        old, historical = self.history(rec, state)
        # Every newly preserved block must be separately justified by the harness;
        # unknown blocks never become acceptable merely by being hashed.
        actual = self.r9.listing(self.root / 'blocks')
        require(all(actual.get(k) == v for k, v in historical.items()), 'OLD_MARKER_CHANGED')
        require(actual == state['block_dir_expected'], 'NEW_BLOCK_OR_MISSING_MARKER')
        self.current_hold(rec, state, historical)
        return True


def fixed_parent(parent, expected_parent):
    """Independent caller pin, never sourced from record/approval. Trusted local
    filesystem only: this does not provide hostile-filesystem race resistance.
    Reject reparse points (including Windows junctions) on every component.
    """
    parent, expected = pathlib.Path(parent), pathlib.Path(expected_parent)
    require(parent.is_absolute() and expected.is_absolute(), 'CLAIM_PARENT_NOT_ABSOLUTE')
    require(parent == expected, 'CLAIM_PARENT_PIN_MISMATCH')
    for part in (parent, *parent.parents):
        try:
            info = part.lstat()
        except OSError as exc:
            raise Refused('CLAIM_PARENT_UNCONFIRMED') from exc
        require(not stat.S_ISLNK(info.st_mode)
                and not (getattr(info, 'st_file_attributes', 0) & 0x400), 'CLAIM_PARENT_REPARSE')
    require(parent.is_dir() and parent.resolve() == parent, 'CLAIM_PARENT_UNCONFIRMED')
    return parent


def prepare(parent, record_raw, approval_raw, gate, clock, *, expected_parent):
    return claim_once(fixed_parent(parent, expected_parent), record_raw, approval_raw, gate, clock)


def preflight(parent, record_raw, approval_raw, gate, clock, *, expected_parent):
    """Final file-only recheck. Returns NOT_A_LEASE, never invokes a grant.

    The real user-direct runner and atomic server lease are deliberately absent.
    """
    parent = fixed_parent(parent, expected_parent)
    rec, ap = validate(record_raw, approval_raw)
    import json
    identity = json.dumps([rec['predecessor'], format(exact_epoch(rec['started_epoch']), '.6f')], separators=(',', ':')).encode()
    folder = pathlib.Path(parent) / ('CLAIM-' + digest(identity))
    fixed_parent(folder, folder)
    require(read(folder / 'record.json') == record_raw and read(folder / 'approval.json') == approval_raw,
            'CLAIM_BYTES_CHANGED')
    receipt = strict_json(read(folder / 'receipt.json'))
    require(receipt == {'status': 'CLAIM_RECORDED_NOT_A_LEASE', 'record_sha256': digest(record_raw),
                        'approval_sha256': digest(approval_raw), 'predecessor': rec['predecessor'],
                        'successor': rec['successor'], 'started_epoch': rec['started_epoch']}, 'RECEIPT_CHANGED')
    check_live(rec, ap, gate, clock)
    return 'PREFLIGHT_ONLY_NOT_A_LEASE'
