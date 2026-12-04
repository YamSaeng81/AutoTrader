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
        self._claim_consumed = None
        self._attached_keeper = None
        self._bound_api = None
        self._bound_pregrant = None

    def prepare(self):
        try:
            receipt = prepare(self.parent, self.record_raw, self.approval_raw, self.gate,
                              self.clock, expected_parent=self.expected_parent)
            self._claim_consumed = True
            return receipt
        except BaseException as exc:
            if getattr(exc, 'consumed', None) is True:
                self._claim_consumed = True
            consumed = getattr(exc, 'consumed', None)
            # A competing runner's FileExistsError proves that this
            # predecessor was already consumed in the pinned namespace.
            # Keep the refusal fail-closed, but report that known fact instead
            # of exposing it as unknown to callers.
            from claim_once import Refused
            if isinstance(exc, Refused) and str(exc) == 'PREDECESSOR_ALREADY_CONSUMED':
                self._claim_consumed = True
                consumed = True
            if consumed is None:
                consumed = self._claim_consumed
            self.last_failure = dict(stage=getattr(exc, 'stage', 'prepare'),
                                     consumed=consumed, reason=str(exc))
            raise

    def before_first_grant(self):
        # Keep refusal details visible to the keeper; never retry/cleanup.
        try:
            preflight(self.parent, self.record_raw, self.approval_raw, self.gate,
                      self.clock, expected_parent=self.expected_parent)
        except BaseException as exc:
            if getattr(exc, 'consumed', None) is True:
                self._claim_consumed = True
            consumed = getattr(exc, 'consumed', None)
            if consumed is None:
                consumed = self._claim_consumed
            self.last_failure = dict(stage='preflight', consumed=consumed, reason=str(exc))
            if not isinstance(exc, Exception):
                raise
            return 'MAINTENANCE_PREFLIGHT_REFUSED:' + type(exc).__name__ + ':' + str(exc)
        return 'MAINTENANCE_OFFLINE_ONLY_USER_DIRECT_AND_ATOMIC_GRANT_UNIMPLEMENTED'

    def attach_offline_keeper(self, keeper):
        """Defense independent of pregrant return truthiness. Never operational.

        GET may reach the supplied file/double API. All writes are forbidden even
        if a future callback accidentally returns None, False or an empty string.
        Original r9 source and its production callback contract stay unchanged.
        """
        from claim_once import Refused
        if keeper.granted_once:
            raise Refused('OFFLINE_KEEPER_ALREADY_GRANTED')
        original_api = keeper.api
        pregrant = self.before_first_grant

        def restore_or_refuse_binding_change():
            if keeper.api is read_only_api:
                return
            # A callback can mutate these attributes while a tick is in progress.
            # Restore the offline-only callbacks before refusing so the keeper
            # cannot continue to a POST with a replacement callback.
            keeper.api = read_only_api
            keeper.pregrant = pregrant
            raise Refused('OFFLINE_KEEPER_BINDING_CHANGED_DURING_CALLBACK')

        def read_only_api(method, path, body=None):
            if method != 'GET' or body is not None:
                raise Refused('OFFLINE_KEEPER_WRITE_FORBIDDEN')
            try:
                result = original_api(method, path, body)
            finally:
                restore_or_refuse_binding_change()
            return result

        keeper.api = read_only_api
        keeper.pregrant = pregrant
        self._attached_keeper = keeper
        self._bound_api = read_only_api
        self._bound_pregrant = pregrant
        return keeper

    def tick_offline(self, keeper, *args, **kwargs):
        """Run only through the attached offline seam.

        Keeper exposes mutable callbacks for the preserved r9 simulator. This
        check prevents accidental callback replacement through this runner; it
        is not a synchronization primitive and does not make direct
        ``keeper.tick`` calls or an operational handoff safe.
        """
        from claim_once import Refused
        if keeper is not self._attached_keeper:
            raise Refused('OFFLINE_KEEPER_NOT_ATTACHED')
        if keeper.api is not self._bound_api or keeper.pregrant is not self._bound_pregrant:
            self.last_failure = dict(stage='keeper-binding', consumed=None,
                                     reason='OFFLINE_KEEPER_BINDING_CHANGED')
            raise Refused('OFFLINE_KEEPER_BINDING_CHANGED')
        if keeper.granted_once:
            raise Refused('OFFLINE_KEEPER_ALREADY_GRANTED')
        try:
            return keeper.tick(*args, **kwargs)
        except BaseException as exc:
            self.last_failure = dict(stage='keeper-tick', consumed=None,
                                     reason=type(exc).__name__ + ':' + str(exc))
            raise
