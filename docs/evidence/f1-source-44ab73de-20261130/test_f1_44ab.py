"""F1-44ab 초안의 직접 경계 시험 — 함수 대역(stubs.sh)만 사용, 서버·SSH·네트워크 0.

사례마다 새 임시 HOME 을 만들고 F 변수 → F1 을 bash 로 실행한다.
실행: python -I test_f1_44ab.py <고유 출력 폴더>
"""
import copy
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]).resolve()
OUT.mkdir(parents=False, exist_ok=False)
DEPLOY_FINAL_COPY = ROOT.parent / "review-read-api-12af16c0-20261130/server-records/readapi-deploy-20261130-r1/final.json"
GOOD = {
    "STUB_HEAD": "44ab73de7b6458dfcb7a0e50816f31e020286074",
    "STUB_IMG": "sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d",
    "STUB_FE": "sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752",
    "STUB_BEF": "2026-11-30T07:36:42.351407794Z 0",
    "STUB_FLYWAY": "96|0",
}
CAP = {"success": True, "data": {
    "asOf": "2026-11-30T07:37:00Z", "enabled": True, "configProblem": None, "configProblemDetail": None,
    "trialId": "live-dynamic-20261129", "capKrw": 50000, "priorKrw": 9954.18210375,
    "epoch": "2026-10-30T04:16:58Z", "feeRate": 0.0025, "nonMembers": "REJECT",
    "members": [{"kind": "LIVE", "id": 203, "memberValid": True, "problems": []},
                {"kind": "LIVE", "id": 215, "memberValid": True, "problems": []},
                {"kind": "DYNAMIC", "id": 94, "memberValid": True, "problems": []}],
    "blockingProblem": None,
    "usage": {"includesPriorKrw": True, "boundKrw": 9954.18210375, "confirmedKrw": 9954.18210375,
              "memberRowsBoundKrw": 0.0, "rows": 0, "confirmedRows": 0, "unconfirmedRows": 0,
              "provenZeroRows": 0, "remainingBoundKrw": 40045.81789625, "exceeded": False},
    "rowProblem": None, "lastDecision": None, "lastDecisionSource": "NOT_COLLECTED", "snapshot": "REPEATABLE_READ"}}


def cap_with(fn):
    c = copy.deepcopy(CAP)
    fn(c)
    return json.dumps(c)


def setup(home, cap_text, deploy_bytes):
    (home / "crypto_trader/AutoTrader").mkdir(parents=True)
    (home / "crypto_trader/AutoTrader/.env").write_text("API_AUTH_TOKEN=stub-token\n", encoding="utf-8")
    ops = home / "ops-scripts"; ops.mkdir()
    (ops / "SID_LEDGER_SHA").write_text("8bfe8a9fa896f400b3fb6681fef021c99d6ba43b\n")
    (ops / "sid_ledger.sql").write_text("STUB-SHA 02a8585021fb2a1a52d9b3b56b60e957cb71b9ca3c11bf819595df15cf334f1c")
    (ops / "INSTALLED_SHA").write_text("c669ccdc6e248ce8e55e9a7ac7405197d266fa18\n")
    (ops / "daily_check.sh").write_text("STUB-SHA ff0a5d7dbc9e250d364a7f32f80106454b6f4b939d37c578f8192e8206e7c1cc")
    (ops / "daily_checks.sql").write_text("STUB-SHA 653b22bab04b68c50bf9daf2a54f2c281f9c57eaf6795076225ed39d62d48fa8")
    (home / "maint-20261030-stage1").mkdir()
    (home / "maint-20261030-stage1/alerts-before.txt").write_text("기준선(대역)\n", encoding="utf-8")
    (home / "work-batches/readapi-deploy-20261130-r1").mkdir(parents=True)
    (home / "work-batches/readapi-deploy-20261130-r1/final.json").write_bytes(deploy_bytes)
    cap = home / "cap-stub.json"
    if cap_text is not None:
        cap.write_text(cap_text, encoding="utf-8")
    return cap


def run(name, env_over=None, cap_text=json.dumps(CAP), deploy_bytes=None, pre=None, twice=False):
    home = pathlib.Path(tempfile.mkdtemp(prefix="f1-44ab-"))
    try:
        cap = setup(home, cap_text, deploy_bytes if deploy_bytes is not None else DEPLOY_FINAL_COPY.read_bytes())
        m = home / "start-sid203-44ab"
        if pre:
            m.mkdir()
            pre(m)
        env = dict(__import__("os").environ, HOME=str(home), STUB_LOG=str(home / "stub.log"),
                   STUB_CAP=str(cap) if cap_text is not None else "", PYTHONIOENCODING="utf-8", **GOOD)
        env.update(env_over or {})
        script = 'set +e; source "$1/stubs.sh"; source "$1/F-variables-44ab.sh"; source "$1/F1-44ab.sh"; echo "rc=$?"'
        runs = []
        for _ in range(2 if twice else 1):
            p = subprocess.run(["bash", "-c", script, "bash", ROOT.as_posix()], env=env, capture_output=True)
            runs.append(p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace"))
        log = (home / "stub.log").read_text(encoding="utf-8") if (home / "stub.log").exists() else ""
        files = sorted(x.name for x in m.iterdir()) if m.exists() else []
        cap_txt = (m / "cap-f1.txt").read_text(encoding="utf-8") if (m / "cap-f1.txt").is_file() else ""
        return {"name": name, "out": runs, "log": log, "files": files, "cap_txt": cap_txt}
    finally:
        shutil.rmtree(home, ignore_errors=True)


def rc(r, i=-1):
    tail = [l for l in r["out"][i].splitlines() if l.startswith("rc=")]
    return int(tail[-1][3:]) if tail else None


def failed(r):
    return any(f.startswith("f1-failed-") for f in r["files"]) and "ok-F1" not in r["files"] and rc(r) not in (0, None)


CASES = []


def case(name, check, **kw):
    CASES.append((name, check, kw))


case("P1 정상 대역 통과·한도 관문 출력", lambda r: rc(r) == 0 and "ok-F1" in r["files"] and r["cap_txt"].startswith("✅ 한도 관문") and "trial-cost-cap" in r["log"])
case("H1 HEAD 0e1d2a02 핀 불일치", lambda r: failed(r) and "HEAD가 44ab73de" in r["out"][0] and "trial-cost-cap" not in r["log"], env_over={"STUB_HEAD": "0e1d2a021ab2f3c759a9b2be9c4f09430f93c80d"})
case("H2 추적 파일 변경", lambda r: failed(r) and "추적 파일 변경" in r["out"][0], env_over={"STUB_DIRTY": "docker-compose.prod.yml"})
case("I1 backend 옛 이미지 7afb(0368f867)", lambda r: failed(r) and "7b936521" in r["out"][0], env_over={"STUB_IMG": "sha256:0368f867"})
case("I2 배포 기록 final.json 바이트 변경", lambda r: failed(r) and "final.json" in r["out"][0], deploy_bytes=b'{"status":"x"}')
case("I3 배포 기록 없음", lambda r: failed(r), deploy_bytes=None, pre=None, env_over={"STUB_REMOVE_FINAL": "1"})
case("I4 backend 재기동(StartedAt 변경)", lambda r: failed(r) and "기동 시각" in r["out"][0], env_over={"STUB_BEF": "2026-12-01T00:10:00.000000000Z 0"})
case("I5 backend 재시작 수 1", lambda r: failed(r) and "기동 시각" in r["out"][0], env_over={"STUB_BEF": "2026-11-30T07:36:42.351407794Z 1"})
case("I6 frontend 옛 이미지", lambda r: failed(r) and "frontend" in r["out"][0], env_over={"STUB_FE": "sha256:9d7f123a"})
case("I7 Flyway 97", lambda r: failed(r) and "Flyway" in r["out"][0], env_over={"STUB_FLYWAY": "97|0"})
case("I8 Flyway 실패 행", lambda r: failed(r) and "Flyway" in r["out"][0], env_over={"STUB_FLYWAY": "96|1"})
case("C1 옛 회원(LIVE215·DYNAMIC94, 203 비회원)", lambda r: failed(r) and "정확히 셋" in r["cap_txt"],
     cap_text=cap_with(lambda c: c["data"].__setitem__("members", c["data"]["members"][1:])))
case("C2 회원 무효", lambda r: failed(r) and "회원 무효" in r["cap_txt"],
     cap_text=cap_with(lambda c: c["data"]["members"][0].update(memberValid=False, problems=["CREATED_BEFORE_EPOCH"])))
case("C3 추가 회원", lambda r: failed(r) and "정확히 셋" in r["cap_txt"],
     cap_text=cap_with(lambda c: c["data"]["members"].append({"kind": "LIVE", "id": 216, "memberValid": True, "problems": []})))
case("C4 중복 회원", lambda r: failed(r) and "정확히 셋" in r["cap_txt"],
     cap_text=cap_with(lambda c: c["data"]["members"].__setitem__(2, dict(c["data"]["members"][0]))))
case("C5 비활성", lambda r: failed(r) and "비활성" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("enabled", False)))
case("C6 비회원 허용", lambda r: failed(r) and "REJECT" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("nonMembers", "ALLOW")))
case("C7 옛 epoch", lambda r: failed(r) and "epoch" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("epoch", "2026-11-27T15:00:00Z")))
case("C8 선행 원가 변경", lambda r: failed(r) and "선행" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("priorKrw", 0)))
case("C9 총한도 100000", lambda r: failed(r) and "50000" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("capKrw", 100000)))
case("C10 설정 문제", lambda r: failed(r) and "configProblem" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("configProblem", "MEMBER_PARSE")))
case("C11 미확정 행", lambda r: failed(r) and "미확정" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"]["usage"].__setitem__("unconfirmedRows", 1)))
case("C12 금액 모순(잔여≠한도−사용)", lambda r: failed(r) and "금액 모순" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"]["usage"].__setitem__("remainingBoundKrw", 50000)))
case("C13 금액 모순(사용≠선행+회원행)", lambda r: failed(r) and "금액 모순" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"]["usage"].__setitem__("memberRowsBoundKrw", 100)))


def _short(c):
    u = c["data"]["usage"]
    u.update(boundKrw=39954.18210375, memberRowsBoundKrw=30000, confirmedKrw=39954.18210375, remainingBoundKrw=10045.81789625)


case("C14 잔여 < 20050", lambda r: failed(r) and "SID203 최대 매수" in r["cap_txt"], cap_text=cap_with(_short))
case("C15 필드 없음(usage.unconfirmedRows)", lambda r: failed(r) and "필드 없음 unconfirmedRows" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"]["usage"].pop("unconfirmedRows")))
case("C16 필드 없음(members)", lambda r: failed(r) and "필드 없음 members" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].pop("members")))
case("C17 success false", lambda r: failed(r) and "success" in r["cap_txt"], cap_text=cap_with(lambda c: c.__setitem__("success", False)))
case("C18 JSON 아님(HTML 오류)", lambda r: failed(r) and "응답 읽기 실패" in r["cap_txt"], cap_text="<html>502</html>")
case("C19 빈 응답(curl 실패)", lambda r: failed(r) and "응답 읽기 실패" in r["cap_txt"], cap_text=None)
case("C20 한도 초과 표시", lambda r: failed(r) and "초과" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"]["usage"].__setitem__("exceeded", True)))
case("C21 bool 대신 문자열", lambda r: failed(r) and "비활성" in r["cap_txt"], cap_text=cap_with(lambda c: c["data"].__setitem__("enabled", "true")))
case("R1 기록 실패: cap-f1.json 이 폴더", lambda r: rc(r) not in (0, None) and "ok-F1" not in r["files"] and any(f.startswith("f1-failed-") for f in r["files"]),
     pre=lambda m: (m / "cap-f1.json").mkdir())
case("R2 기록 실패: cap-f1.txt 가 폴더", lambda r: failed(r), pre=lambda m: (m / "cap-f1.txt").mkdir())
case("R3 기록 실패: flyway-f1.txt 가 폴더", lambda r: failed(r) and "trial-cost-cap" not in r["log"], pre=lambda m: (m / "flyway-f1.txt").mkdir())
case("G1 기존 원문 공백 재현: eg-f1.txt 기록 실패에도 통과(수정 안 함, 보고용)", lambda r: rc(r) == 0 and "ok-F1" in r["files"] and "Is a directory" in r["out"][0],
     pre=lambda m: (m / "eg-f1.txt").mkdir())
case("D1 같은 날 실패 뒤 재시도 거절", lambda r: rc(r, 1) not in (0, None) and "오늘 F1 실패 기록" in r["out"][1] and r["log"].count("git rev-parse") == 1,
     env_over={"STUB_HEAD": "0e1d2a02"}, twice=True)
case("S1 ssh 호출 0(정상 경로)", lambda r: "FORBIDDEN" not in r["log"] and rc(r) == 0)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    f1 = (ROOT / "F1-44ab.sh").read_text(encoding="utf-8")
    static = {
        "F1 원문에 ssh/scp 토큰 없음": not any(t in f1.split() for t in ("ssh", "scp")) and "ssh " not in f1,
        "F1 POST 는 텔레그램 시험 1건뿐": f1.count("-X POST") == 1 and "settings/telegram/test" in f1,
        "F1 에 세션 시작/정지 호출 없음": "trading/sessions" not in f1,
    }
    results = []
    for name, check, kw in CASES:
        if kw.get("env_over", {}).get("STUB_REMOVE_FINAL"):
            kw = dict(kw)
            kw["pre"] = None
            kw["deploy_bytes"] = b""  # 아래 대체: 빈 파일이 아니라 파일 자체 삭제
            r = run_missing_final(name)
        else:
            r = run(name, **kw)
        ok = bool(check(r))
        results.append({"case": name, "pass": ok, "rc": rc(r), "files": r["files"], "cap_txt": r["cap_txt"].strip(),
                        "stop_line": next((l for l in r["out"][-1].splitlines() if "멈춤" in l), "")})
        print(("PASS " if ok else "FAIL ") + name)
    summary = {"static": static, "cases": results,
               "passed": sum(x["pass"] for x in results), "total": len(results),
               "static_ok": all(static.values())}
    (OUT / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("static", static)
    print("%d/%d" % (summary["passed"], summary["total"]))
    sys.exit(0 if summary["passed"] == summary["total"] and summary["static_ok"] else 1)


def run_missing_final(name):
    home_holder = {}
    orig_setup = globals()["setup"]

    def setup_missing(home, cap_text, deploy_bytes):
        cap = orig_setup(home, cap_text, deploy_bytes)
        (home / "work-batches/readapi-deploy-20261130-r1/final.json").unlink()
        return cap
    globals()["setup"] = setup_missing
    try:
        return run(name)
    finally:
        globals()["setup"] = orig_setup


if __name__ == "__main__":
    main()
