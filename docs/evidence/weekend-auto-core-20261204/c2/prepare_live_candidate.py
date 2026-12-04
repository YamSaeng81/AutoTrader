"""Create a review-only LIVE protection-cache reset patch from the pinned source."""
import difflib
import pathlib
import subprocess

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a"
REL = "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java"
source = subprocess.check_output(["git", "show", f"{PIN}:{REL}"]).decode("utf-8")
patched = source

# Keep cache reset on confirmed explicit failure only; the unresolved timeout
# branch is unchanged because its exchange outcome may still be unknown/late.
failed = '''                    pos.setClosingAt(null);
                    positionRepository.save(pos);
                }
                default -> {
'''
failed_new = '''                    pos.setClosingAt(null);
                    positionRepository.save(pos);
                    runAfterCommit(() -> rtStopLossLastCheckMs.remove(pos.getCoinPair()));
                }
                default -> {
'''
assert patched.count(failed) == 1
patched = patched.replace(failed, failed_new, 1)

finalize_start = patched.index("    private void finalizeSellPosition(")
finalize_end = patched.index("    private ", finalize_start + 10)
finalize = patched[finalize_start:finalize_end]
assert finalize

anchor = '''    /**
     * §9 — SL 점검 시각 기록 (onRealtimePriceEvent 내부에서 호출).
     */
'''
helper = '''    /** Clear transient throttling only after a confirmed failed-sell rollback commits. */
    private static void runAfterCommit(Runnable action) {
        if (!org.springframework.transaction.support.TransactionSynchronizationManager.isSynchronizationActive()) {
            action.run();
            return;
        }
        org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
                new org.springframework.transaction.support.TransactionSynchronization() {
                    @Override public void afterCommit() { action.run(); }
                });
    }

'''
assert patched.count(anchor) == 1
assert "private static void runAfterCommit(Runnable action)" not in patched
patched = patched.replace(anchor, helper + anchor, 1)

diff = difflib.unified_diff(source.splitlines(True), patched.splitlines(True),
                            fromfile=f"a/{REL}", tofile=f"b/{REL}")
text = "\n".join(line.rstrip(" \t") for line in "".join(diff).splitlines()) + "\n"
(OUT / "rollback-protection-live.patch").write_bytes(text.encode("utf-8"))
print("created review-only LIVE patch")
