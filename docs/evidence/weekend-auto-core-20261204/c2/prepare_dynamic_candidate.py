"""Create the review-only DYNAMIC cache-reset patch from the pinned source."""
import difflib
import pathlib
import subprocess

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a"
REL = "web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java"
src = subprocess.check_output(["git", "show", f"{PIN}:{REL}"]).decode("utf-8")
patched = src

# Confirmed no-order and FAILED/CANCELLED rollbacks reset after commit. The
# timeout branch retains its throttle marker: its exchange outcome may still
# be unresolved or late. A confirmed partial fill leaves residual OPEN size,
# so it also invalidates the cache after commit.
r_start = patched.index("    public void reconcileDynamicClosingPositions()")
r_end = patched.index("    private void reattachRolledBackPosition(", r_start)
reconcile = patched[r_start:r_end]
call = "reattachRolledBackPosition(pos);"
assert reconcile.count(call) == 3
reconcile = reconcile.replace(call, "reattachRolledBackPosition(pos, true);", 2)
reconcile = reconcile.replace(call, "reattachRolledBackPosition(pos, false);", 1)
patched = patched[:r_start] + reconcile + patched[r_end:]

f_start = patched.index("    private void finalizeDynamicSell(")
f_end = patched.index("    private ", f_start + 10)
finalize = patched[f_start:f_end]
assert finalize.count(call) == 1
finalize = finalize.replace(call, "reattachRolledBackPosition(pos, true);", 1)
patched = patched[:f_start] + finalize + patched[f_end:]

h_start = patched.index("    private void reattachRolledBackPosition(")
h_end = patched.index("    private ", h_start + 10)
helper = patched[h_start:h_end]
helper = helper.replace(
    "private void reattachRolledBackPosition(PositionEntity pos) {",
    "private void reattachRolledBackPosition(PositionEntity pos, boolean resetThrottleAfterCommit) {", 1)
same_coin = '''        if (pos.getCoinPair().equals(session.getCurrentCoinPair())) {
            return; //'''
same_coin_new = '''        if (pos.getCoinPair().equals(session.getCurrentCoinPair())) {
            if (resetThrottleAfterCommit) {
                runAfterCommit(() -> rtCheckLastMs.remove(pos.getCoinPair()));
            }
            return; //'''
assert helper.count(same_coin) == 1
helper = helper.replace(same_coin, same_coin_new, 1)
rebind = '''            });
            refreshWsSubscription();'''
rebind_new = '''            });
            if (resetThrottleAfterCommit) {
                runAfterCommit(() -> rtCheckLastMs.remove(pos.getCoinPair()));
            }
            refreshWsSubscription();'''
assert helper.count(rebind) == 1
helper = helper.replace(rebind, rebind_new, 1)
patched = patched[:h_start] + helper + patched[h_end:]

assert patched.count("reattachRolledBackPosition(pos, true);") == 3
assert patched.count("reattachRolledBackPosition(pos, false);") == 1
assert patched.count("runAfterCommit(() -> rtCheckLastMs.remove(pos.getCoinPair()))") == 2
diff = difflib.unified_diff(src.splitlines(True), patched.splitlines(True),
                            fromfile=f"a/{REL}", tofile=f"b/{REL}")
text = "\n".join(line.rstrip(" \t") for line in "".join(diff).splitlines()) + "\n"
(OUT / "rollback-protection-dynamic-bounded.patch").write_bytes(text.encode("utf-8"))
print("created bounded DYNAMIC patch; timeout branch retains its throttle marker")
