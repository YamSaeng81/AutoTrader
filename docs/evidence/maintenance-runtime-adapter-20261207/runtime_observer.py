"""Read-only Linux process adapter. No lease, session or process control.

This is one input to the maintenance gate, never admission by itself. Filesystem
is trusted; /proc is sampled, not atomically locked with DB or lease issuance.
"""
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
import time


class Refused(ValueError):
    pass


def need(ok, reason):
    if ok is not True:
        raise Refused(reason)


def instant(value):
    need(type(value) in (int, str, Decimal), 'TIME_TYPE_INVALID')
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise Refused('TIME_INVALID') from exc
    need(result.is_finite(), 'TIME_NONFINITE')
    return result


class ProcReader:
    def __init__(self, root, expected_kernel_boot, control_names):
        self.root = Path(root)
        self.boot = expected_kernel_boot
        self.names = frozenset(control_names)
        need(type(self.boot) is str and bool(self.boot), 'KERNEL_BOOT_PIN_MISSING')
        need(bool(self.names) and all(type(n) is str and '/' not in n and n for n in self.names),
             'CONTROL_NAMES_INVALID')

    def check_boot(self):
        value = (self.root / 'sys/kernel/random/boot_id').read_text(encoding='ascii').strip()
        need(value == self.boot, 'KERNEL_BOOT_CHANGED')

    @staticmethod
    def generation(raw, pid):
        # comm may contain spaces and parentheses; fixed fields start after its last ')'.
        left, right = raw.find(b'('), raw.rfind(b')')
        need(left > 0 and right > left and raw[:left].strip() == str(pid).encode(), 'PROC_STAT_INVALID')
        fields = raw[right + 1:].split()
        need(len(fields) >= 20 and fields[19].isdigit(), 'PROC_STAT_INVALID')
        return fields[19]

    def process(self, pid):
        need(type(pid) is int and pid > 0, 'PID_INVALID')
        folder = self.root / str(pid)
        try:
            first = self.generation((folder / 'stat').read_bytes(), pid)
            cmd = (folder / 'cmdline').read_bytes()
            last = self.generation((folder / 'stat').read_bytes(), pid)
        except FileNotFoundError:
            # A partially readable/live PID is unknown, not proven dead.
            need(not folder.exists(), 'PROC_DISAPPEARED_PARTIALLY')
            return {'state': 'dead', 'control': False}
        need(first == last, 'PID_REUSED_DURING_READ')
        need(not cmd or cmd.endswith(b'\0'), 'PROC_CMDLINE_TRUNCATED')
        try:
            args = [v.decode('utf-8', errors='strict') for v in cmd.split(b'\0') if v]
        except UnicodeError as exc:
            raise Refused('PROC_CMDLINE_INVALID') from exc
        # Any matching argv token blocks admission, including a shell wrapper.
        control = any(PurePosixPath(arg).name in self.names for arg in args)
        return {'state': 'alive', 'control': control, 'start_ticks': first.decode('ascii')}

    def sample(self, historical_pids):
        try:
            self.check_boot()
            pids = set(historical_pids)
            need(all(type(pid) is int and pid > 0 for pid in pids), 'PID_INVALID')
            pids.update(int(p.name) for p in self.root.iterdir() if p.name.isdecimal())
            states = {pid: self.process(pid) for pid in sorted(pids)}
            self.check_boot()
        except OSError as exc:
            raise Refused('PROC_READ_UNCONFIRMED') from exc
        return {
            'kernel_boot': self.boot,
            # A reused PID also blocks: this adapter never labels live PIDs 'other'.
            'historical_processes': {str(pid): states[pid]['state'] for pid in historical_pids},
            'control_processes': [pid for pid, state in states.items() if state['control']],
            'process_read_ok': True,
        }


class RuntimeObserver:
    """Collect fresh DB/lease facts and /proc; do not reuse a cached dict.

    The injected facts_reader must perform the independently pinned read-only
    DB/lease/source collection. Its implementation and full gate wiring remain
    separate. A caller cannot pass an old file as current evidence unnoticed.
    """
    def __init__(self, facts_reader, proc, historical_pids, clock, monotonic=time.monotonic):
        self.read = facts_reader
        self.proc = proc
        self.pids = tuple(historical_pids)
        self.clock = clock
        self.monotonic = monotonic

    def __call__(self):
        start, elapsed = instant(self.clock()), self.monotonic()
        try:
            facts = self.read()
            need(type(facts) is dict, 'FACTS_INVALID')
            # Copy before another component can reuse or mutate its dict.
            facts = dict(facts)
            need(facts.get('db_read_ok') is True and facts.get('lease_read_ok') is True,
                 'FACTS_READ_UNCONFIRMED')
            proc = self.proc.sample(self.pids)
        except OSError as exc:
            raise Refused('FACTS_READ_UNCONFIRMED') from exc
        end, duration = instant(self.clock()), self.monotonic() - elapsed
        need(0 <= duration <= 5 and start <= end <= start + 5, 'OBSERVATION_WINDOW_INVALID')
        need(start - 5 <= instant(facts.get('db_epoch')) <= end
             and start - 5 <= instant(facts.get('lease_observed_epoch')) <= end,
             'FACTS_STALE_OR_FUTURE')
        need(not (set(proc) & set(facts)), 'PROCESS_FACTS_SPOOFED')
        return dict(facts, **proc, observed_epoch=str(end))
