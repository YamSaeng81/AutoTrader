"""Offline runner seam only. Never attach to an operational keeper.

Even a passing preflight returns a refusal string: user-direct first grant,
server-side atomicity and actual I/O adapters are not implemented here.
"""
from offline_gate import prepare, preflight

class FileOnlyRunner:
    def __init__(self, parent, record_raw, approval_raw, gate, clock, *, expected_parent):
        self.parent, self.expected_parent = parent, expected_parent
        self.record_raw, self.approval_raw = record_raw, approval_raw
        self.gate, self.clock = gate, clock
        self.last_failure = None

    def prepare(self):
        try:
            return prepare(self.parent, self.record_raw, self.approval_raw, self.gate,
                           self.clock, expected_parent=self.expected_parent)
        except BaseException as exc:
            self.last_failure = dict(stage=getattr(exc, 'stage', 'prepare'),
                                     consumed=getattr(exc, 'consumed', None), reason=str(exc))
            raise

    def before_first_grant(self):
        # Exceptions remain classified for the caller; no retry/cleanup.
        try:
            preflight(self.parent, self.record_raw, self.approval_raw, self.gate,
                      self.clock, expected_parent=self.expected_parent)
        except BaseException as exc:
            self.last_failure = dict(stage='preflight', consumed=None, reason=str(exc))
            return 'MAINTENANCE_PREFLIGHT_REFUSED:' + type(exc).__name__ + ':' + str(exc)
        return 'MAINTENANCE_OFFLINE_ONLY_USER_DIRECT_AND_ATOMIC_GRANT_UNIMPLEMENTED'
