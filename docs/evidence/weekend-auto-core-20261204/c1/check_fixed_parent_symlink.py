"""Exercise the C1 fixed-parent caller contract with an actual local symlink."""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
GATE_PATH = HERE.parents[1] / "maintenance-claim-candidate-20261204" / "offline_gate.py"
sys.path.insert(0, str(GATE_PATH.parent))
import offline_gate  # noqa: E402


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


with tempfile.TemporaryDirectory(prefix="catwk-c1-fixed-parent-") as temp:
    root = pathlib.Path(temp)
    target = root / "actual-parent"
    target.mkdir()
    alias = root / "parent-alias"
    outcomes = {}
    blocked = None
    try:
        alias.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        blocked = f"{type(exc).__name__}:{exc}"
    if blocked is None:
        if not alias.is_symlink():
            raise RuntimeError("SYMLINK_NOT_CREATED_AS_LINK")
        checks = {
            "fixed_parent": lambda: offline_gate.fixed_parent(alias, alias),
            "prepare_callsite": lambda: offline_gate.prepare(
                alias, b"", b"", None, None, expected_parent=alias),
            "preflight_callsite": lambda: offline_gate.preflight(
                alias, b"", b"", None, None, expected_parent=alias),
        }
        for name, invoke in checks.items():
            try:
                invoke()
            except offline_gate.Refused as exc:
                reason = str(exc)
                if "CLAIM_PARENT_REPARSE" not in reason:
                    raise RuntimeError(f"WRONG_REFUSAL:{name}:{reason}") from exc
                outcomes[name] = "rejected:CLAIM_PARENT_REPARSE"
            else:
                raise RuntimeError(f"SYMLINK_ACCEPTED:{name}")

result = {
    "review_only": True,
    "source": str(GATE_PATH.relative_to(HERE.parents[1])),
    "offline_gate_sha256": sha(GATE_PATH),
    "symlink_target_and_alias_created_in_temporary_directory": blocked is None,
    "checks": outcomes,
    "status": "passed" if len(outcomes) == 3 else "blocked" if blocked else "failed",
    "symlink_creation_error": blocked,
    "operational_calls": 0,
}
out = HERE / "C1_FIXED_PARENT_SYMLINK_RESULT.json"
out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(result, indent=2, ensure_ascii=False))
if blocked:
    raise SystemExit(2)
