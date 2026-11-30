"""11-30 운영 소스 44ab73de 용 F 변수/F1 보충 초안 생성기 (로컬 전용, 실행 승인 아님).

고정 커밋의 RUNBOOK 에서 F 변수·F1·F2 원문을 꺼내 정확한 치환 수로만 바꾸고,
F1 에 누적 시험 한도 GET 읽기 관문과 Flyway/frontend/기동 핀을 끼운다.
기존 RUNBOOK·과거 사본(postdeploy-next-20261128)은 읽기만 한다. F2 는 바꾸지 않고 해시만 기록한다.
"""
import difflib
import hashlib
import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent
COMMIT = "b78ccadd"  # 현재 main 의 RUNBOOK(blob aa0ddef0) — fecf3b90 이후 RUNBOOK 변경 없음
SOURCE_SHA = "44ab73de7b6458dfcb7a0e50816f31e020286074"
IMAGE = "sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d"
FRONT = "sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752"
STARTED = "2026-11-30T07:36:42.351407794Z"
DEPLOY_FINAL = "~/work-batches/readapi-deploy-20261130-r1/final.json"
DEPLOY_FINAL_SHA = "363b708aa42ec55608c1ea7d5a8040e0e006d37fc79733bd1dc2406f8b086270"


def git_show(rev, path):
    return subprocess.check_output(["git", "show", rev + ":" + path], cwd=ROOT).decode("utf-8")


SOURCE = git_show(COMMIT, "docs/LIMITED_LIVE_TEST_RUNBOOK.md")


def extract(pattern, text=SOURCE):
    marker = re.search(pattern, text)
    if not marker:
        raise ValueError("MARKER_NOT_FOUND " + pattern)
    match = re.search(r"```bash\r?\n(.*?)\r?\n```", text[marker.start():], re.S)
    if not match:
        raise ValueError("BLOCK_NOT_FOUND " + pattern)
    return match.group(1) + "\n"


def replace(s, before, after, expected=1):
    n = s.count(before)
    if n != expected:
        raise ValueError("REPLACEMENT_COUNT %r %d!=%d" % (before[:40], n, expected))
    return s.replace(before, after)


IMAGE_OLD = (
    "IMGF1=sha256:2c5d84276cdbf01f718077e3d2d0475f6af5982d7afb95082750fcebe7f5979f   # v1.176 V172D4 운영 이미지, ~/maint-v172/image-new.txt\n"
    "[ \"$(docker inspect --format '{{.Image}}' \"$($DC ps -q backend)\")\" = \"$IMGF1\" ] && [ \"$(cat ~/maint-v172/image-new.txt)\" = \"$IMGF1\" ] || stop \"backend 이미지가 V172D4 배포 이미지(2c5d8427…)와 다름 — 보고\"\n"
)
IMAGE_NEW = (
    "IMGF1=" + IMAGE + "   # 11-30 운영 반영(source 44ab73de · backend 제품 12af16c0)\n"
    "BEF1='" + STARTED + " 0'   # 11-30 16:36 KST 한도 정합화 재기동 뒤 backend StartedAt·RestartCount\n"
    "FEF1=" + FRONT + "   # 11-30 frontend r2\n"
    "DEPF1=" + DEPLOY_FINAL_SHA + "   # " + DEPLOY_FINAL + " (반입 manifest 와 같은 바이트)\n"
    "[ \"$(docker inspect --format '{{.Image}}' \"$($DC ps -q backend)\")\" = \"$IMGF1\" ] && [ \"$(sha256sum < " + DEPLOY_FINAL + " | cut -d' ' -f1)\" = \"$DEPF1\" ] || stop \"backend 이미지가 7b936521…가 아니거나 배포 기록(final.json)이 363b708a…와 다름 — 보고\"\n"
    "[ \"$(docker inspect --format '{{.State.StartedAt}} {{.RestartCount}}' \"$($DC ps -q backend)\")\" = \"$BEF1\" ] || stop \"backend 기동 시각·재시작 수가 11-30 16:36 KST 재기동 뒤 값과 다름 — 새 재기동이면 핀 재검토 전 시작하지 않고 보고\"\n"
    "[ \"$(docker inspect --format '{{.Image}}' \"$($DC ps -q frontend)\")\" = \"$FEF1\" ] || stop \"frontend 이미지가 710131b5…와 다름 — 보고\"\n"
    "$PSQL -At -c \"SELECT max(version::int) || '|' || (SELECT count(*) FROM flyway_schema_history WHERE NOT success) FROM flyway_schema_history WHERE success\" > \"$M/flyway-f1.txt\"   # 기록 실패면 set -e 로 멈춘다(tee 비교형은 기록 실패를 놓친다)\n"
    "[ \"$(cat \"$M/flyway-f1.txt\")\" = \"96|0\" ] || stop \"Flyway 가 V96·실패0 이 아님 — flyway-f1.txt 를 보고\"\n"
)

ACCOUNT_LINE_TAIL = "|| stop \"KRW 주문 가능 20,200원 미만이거나 묶인 KRW 있음(업비트 미체결) 또는 조회 실패\"\n"

CAP_GATE = r'''# 44ab 보충: 누적 시험 한도 읽기 관문(GET 1회) — 활성·회원 유효·총한도·선행 원가·수수료율·비회원 거절·epoch·미확정0·금액 일관성·잔여 ≥ SID203 최대 매수(20000×(1+수수료율)).
# 응답에 없는 필드는 0·통과로 채우지 않고 멈춘다. 설정 파일은 읽지 않는다(실제 앱 응답만).
curl -s --max-time 10 -H "Authorization: Bearer $TOKEN" http://localhost:8080/api/v1/trading/trial-cost-cap > "$M/cap-f1.json"
python3 - "$M/cap-f1.json" <<'CAPGATE' | tee "$M/cap-f1.txt" || stop "누적 시험 한도 관문 불통과 — cap-f1.json·cap-f1.txt 를 보고"
import json, sys
from decimal import Decimal as D
def fail(m):
    print("🔴 한도 관문:", m); sys.exit(1)
def need(o, k):
    if not isinstance(o, dict) or k not in o: fail("필드 없음 " + k)
    return o[k]
try:
    with open(sys.argv[1], encoding="utf-8") as f: raw = json.load(f, parse_float=D, parse_int=D)
except Exception as e:
    fail("응답 읽기 실패 " + type(e).__name__)
if need(raw, "success") is not True: fail("success 가 true 아님")
d = need(raw, "data")
if need(d, "enabled") is not True: fail("한도 비활성")
for k in ("configProblem", "blockingProblem", "rowProblem"):
    if need(d, k) is not None: fail(k + " 있음 " + str(d[k]))
cap, prior, fee = need(d, "capKrw"), need(d, "priorKrw"), need(d, "feeRate")
if cap != D("50000") or prior != D("9954.18210375") or fee != D("0.0025"): fail("한도·선행 원가·수수료율이 50000·9954.18210375·0.0025 아님 %s·%s·%s" % (cap, prior, fee))
if need(d, "nonMembers") != "REJECT": fail("비회원 처리가 REJECT 아님")
if need(d, "epoch") != "2026-10-30T04:16:58Z": fail("epoch 가 2026-10-30T04:16:58Z 아님")
ms = need(d, "members")
if not isinstance(ms, list): fail("members 가 목록 아님")
got = []
for m in ms:
    got.append((need(m, "kind"), need(m, "id")))
    if need(m, "memberValid") is not True or need(m, "problems") != []: fail("회원 무효 %s:%s %s" % (m["kind"], m["id"], m["problems"]))
if sorted(got) != sorted([("LIVE", 203), ("LIVE", 215), ("DYNAMIC", 94)]) or len(got) != 3: fail("회원이 LIVE203·LIVE215·DYNAMIC94 정확히 셋이 아님 %s" % got)
u = need(d, "usage")
bound, remain, rows_bound = need(u, "boundKrw"), need(u, "remainingBoundKrw"), need(u, "memberRowsBoundKrw")
if need(u, "includesPriorKrw") is not True: fail("사용액에 선행 원가 미포함")
if need(u, "unconfirmedRows") != 0: fail("미확정 행 있음 %s" % u["unconfirmedRows"])
if need(u, "exceeded") is not False: fail("한도 초과 표시")
if bound != prior + rows_bound or remain != cap - bound or bound < prior: fail("금액 모순 사용상한%s·선행%s·회원행%s·잔여%s" % (bound, prior, rows_bound, remain))
want = D("20000") * (1 + fee)
if remain < want: fail("잔여 %s < SID203 최대 매수 %s" % (remain, want))
print("✅ 한도 관문: 활성 · 회원 LIVE203/LIVE215/DYNAMIC94 유효 · 한도 %s · 선행 %s · 사용 상한 %s · 잔여 %s ≥ %s · 비회원 REJECT" % (cap, prior, bound, remain, want))
CAPGATE
'''


def main():
    originals = {
        "F-variables-44ab.sh": extract(r"\*\*F [^\n]+\*\*\s*—"),
        "F1-44ab.sh": extract(r"\*\*F1\."),
    }
    f2 = extract(r"\*\*F2\. ")
    # 이전 사본(d76d9ab2 기준)과 원문 블록이 같은지 확인 — 다르면 멈춘다
    old = git_show("d76d9ab2643e2ed460797fa469610e2967439562", "docs/LIMITED_LIVE_TEST_RUNBOOK.md")
    for name, pat in (("F-variables-44ab.sh", r"\*\*F [^\n]+\*\*\s*—"), ("F1-44ab.sh", r"\*\*F1\.")):
        if extract(pat, old) != originals[name]:
            raise ValueError("ORIGINAL_DIFFERS_FROM_D76D " + name)
    if extract(r"\*\*F2\. ", old) != f2:
        raise ValueError("F2_DIFFERS_FROM_D76D")

    f = replace(originals["F-variables-44ab.sh"], "M=~/start-sid203;", "M=~/start-sid203-44ab;")
    f, count = re.subn(r"^NEW=.*$", "NEW=" + SOURCE_SHA + "   # 11-30 운영 반영 source(backend 제품 12af16c0), DEPLOY_RESULT", f, flags=re.M)
    if count != 1:
        raise ValueError("NEW_COUNT")

    f1 = replace(originals["F1-44ab.sh"], "HEAD가 0e1d2a02가 아니거나", "HEAD가 44ab73de가 아니거나")
    f1 = replace(f1, IMAGE_OLD, IMAGE_NEW)
    f1 = replace(f1, ACCOUNT_LINE_TAIL, ACCOUNT_LINE_TAIL + CAP_GATE)
    f1 = replace(f1, "✅ F1 기계 점검 통과 — 경보", "✅ F1 기계 점검 통과(한도 관문 포함) — 경보")
    for stale in ("0e1d2a02", "2c5d8427", "maint-v172", "V172D4"):
        if stale in f1 or stale in f:
            raise ValueError("STALE_PIN_LEFT " + stale)

    revised = {"F-variables-44ab.sh": f, "F1-44ab.sh": f1}
    diff = ""
    for name, value in revised.items():
        (ROOT / name).write_text(value, encoding="utf-8", newline="")
        diff += "".join(difflib.unified_diff(originals[name].splitlines(True), value.splitlines(True),
                                             fromfile="original/" + name, tofile=name))
    (ROOT / "F-pins-44ab.diff").write_text(diff, encoding="utf-8", newline="")
    sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
    pins = {
        "version": "dec-readiness-20261130 §0 draft",
        "source_sha": SOURCE_SHA, "backend_product": "12af16c0ed2542515e6d2fa4404edebe4656aae4",
        "backend_image": IMAGE, "backend_started_at": STARTED, "backend_restart_count": 0,
        "frontend_image": FRONT, "flyway_max_success": 96, "flyway_failed": 0,
        "deploy_record": DEPLOY_FINAL, "deploy_record_sha256": DEPLOY_FINAL_SHA,
        "trial_cost_cap": {"capKrw": "50000", "priorKrw": "9954.18210375", "feeRate": "0.0025",
                           "nonMembers": "REJECT", "epoch": "2026-10-30T04:16:58Z",
                           "members": ["LIVE:203", "LIVE:215", "DYNAMIC:94"], "sid203_max_buy": "20050"},
        "record_dir": "~/start-sid203-44ab",
        "source_runbook_commit": COMMIT, "source_runbook_sha256": sha(SOURCE),
        "original_blocks_equal_d76d9ab2": True,
        "F2_unchanged_sha256": sha(f2),
        "final_S": "not_confirmed", "F1_executed": False, "human_receipt": "unconfirmed", "execution_approved": False,
        "files": {name: sha(value) for name, value in revised.items()},
    }
    (ROOT / "pins-44ab.json").write_text(json.dumps(pins, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="")
    print("생성 완료: F 변수·F1 두 블록, 정확한 치환 수 확인, 원래 RUNBOOK 불변")


if __name__ == "__main__":
    main()
