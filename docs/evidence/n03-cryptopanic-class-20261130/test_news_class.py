"""N03 뉴스 오류 분류 후보의 파일 입력 시험 — daily_check.sh 의 실제 P_* 정의와 분류 파이프라인만 꺼내 bash 로 돌린다.
서버·cron·보고 생성/전송·DB 0. 실행: python -I test_news_class.py <원본 daily_check.sh> <후보 daily_check.sh> <고유 출력 폴더>
"""
import json, pathlib, re, subprocess, sys, tempfile
sys.stdout.reconfigure(encoding="utf-8")
ORIG, CAND, OUT = map(pathlib.Path, sys.argv[1:4]); OUT.mkdir(parents=False, exist_ok=False)
BASH = r"C:\Program Files\Git\bin\bash.exe"

def pipeline(script):
    s = script.read_text(encoding="utf-8")
    defs = [l for l in s.splitlines() if re.match(r"^  P_(POOL|CANDLE|404|IO|NEWS|BLAST)=", l)]
    assert len(defs) == 6, defs
    by_src = [l for l in s.splitlines() if l.strip().startswith("by_src=$(")]
    assert len(by_src) == 1
    return "\n".join(defs) + "\n" + r'''
ERRS=$(grep ' ERROR ' "$1" || true)
n_news=$(echo "$ERRS" | grep -cE "$P_NEWS" || true)
OTHER=$(echo "$ERRS" | grep -vE "$P_POOL|$P_CANDLE|$P_404|$P_IO|$P_NEWS|$P_BLAST" | grep -v '^$' || true)
n_other=$(echo -n "$OTHER" | grep -c '' || true)
''' + by_src[0].strip() + '\necho "news=$n_news other=$n_other src=$by_src"\n'

CP = "backend-1  | 15:01:07.075 [scheduler-3] ERROR c.c.a.news.source.CryptoPanicSource - [CryptoPanicSource] 수집 실패: null"
CP_REPORT = "15:01:07.075 [scheduler-3] ERROR c.c.a.news.source.CryptoPanicSource - [CryptoPanicSource] 수집 실패: null"  # 보고 원문 줄 그대로
OLD3 = ["backend-1  | 15:01:16.089 [scheduler-6] ERROR c.c.api.news.source.RssNewsSource - [RssNewsSource] 수집 실패 — sourceId=tokenpost_rss: null",
        "backend-1  | 15:01:21.098 [scheduler-6] ERROR c.c.a.n.s.CoinGeckoTrendingSource - [CoinGeckoTrendingSource] 수집 실패: null",
        "backend-1  | 15:01:26.106 [scheduler-6] ERROR c.c.api.news.source.RssNewsSource - [RssNewsSource] 수집 실패 — sourceId=coindesk_rss: null"]
# (이름, 줄들, 원본 기대, 후보 기대)
CASES = [
    ("원문 CryptoPanic null(로그 접두 포함)", [CP], "news=0 other=1", "news=1 other=0 src=CryptoPanicSource 1"),
    ("원문 CryptoPanic null(보고 원문 줄)", [CP_REPORT], "news=0 other=1", "news=1 other=0 src=CryptoPanicSource 1"),
    ("기존 3종 + CryptoPanic", OLD3 + [CP], "news=3 other=1", "news=4 other=0 src=CoinGeckoTrendingSource 1, CryptoPanicSource 1, coindesk_rss 1, tokenpost_rss 1"),
    ("기존 3종만(불변)", OLD3, "news=3 other=0", "news=3 other=0 src=CoinGeckoTrendingSource 1, coindesk_rss 1, tokenpost_rss 1"),
    ("CryptoPanic Connection reset", [CP.replace(": null", ": Connection reset")], "news=0 other=1", "news=0 other=1"),
    ("CryptoPanic null 뒤 덧붙임", [CP + " (retry)"], "news=0 other=1", "news=0 other=1"),
    ("XCryptoPanicSource 로거", [CP.replace(".CryptoPanicSource - ", ".XCryptoPanicSource - ")], "news=0 other=1", "news=0 other=1"),
    ("매매 로거가 같은 문구", [CP.replace("c.c.a.news.source.CryptoPanicSource", "c.c.a.service.LiveTradingService")], "news=0 other=1", "news=0 other=1"),
    ("CryptoPanic 다른 문구(저장 실패)", [CP.replace("수집 실패", "저장 실패")], "news=0 other=1", "news=0 other=1"),
    ("CryptoPanic sourceId 붙은 형식", [CP.replace("수집 실패: null", "수집 실패 — sourceId=cryptopanic: null")], "news=0 other=1", "news=0 other=1"),
    ("DB 오류 문구 안의 CryptoPanicSource", ["backend-1  | 15:02:00.000 [scheduler-3] ERROR o.h.engine.jdbc.spi.SqlExceptionHelper - ERROR: deadlock detected (CryptoPanicSource - [CryptoPanicSource] 수집 실패: null"], "news=0 other=1", "news=0 other=1"),
    ("UNKNOWN 주문 오류", ["backend-1  | 15:03:00.000 [scheduler-1] ERROR c.c.a.service.OrderExecutionEngine - 주문 상태 UNKNOWN: null"], "news=0 other=1", "news=0 other=1"),
    ("CryptoPanic WARN HTTP(ERROR 아님)", ["backend-1  | 15:04:00.000 [scheduler-3] WARN  c.c.a.news.source.CryptoPanicSource - [CryptoPanicSource] HTTP 502 — sourceId=cryptopanic"], "news=0 other=0", "news=0 other=0"),
]

def run(script, lines):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "logs.txt"; f.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        sh = pathlib.Path(d) / "p.sh"; sh.write_text(pipeline(script), encoding="utf-8", newline="\n")
        p = subprocess.run([BASH, sh.as_posix(), f.as_posix()], capture_output=True, env={"LC_ALL": "C.UTF-8", "PATH": r"C:\Program Files\Git\usr\bin"})
        return p.stdout.decode("utf-8").strip(), p.returncode, p.stderr.decode("utf-8", "replace").strip()

res, ok_all = [], True
for name, lines, eo, ec in CASES:
    o, orc, oe = run(ORIG, lines); c, crc, ce = run(CAND, lines)
    ok = o.startswith(eo) and (c == ec if "src=" in ec else c.startswith(ec)) and orc == crc == 0 and not oe and not ce
    ok_all &= ok
    res.append({"case": name, "pass": ok, "orig": o, "cand": c, "expect_orig": eo, "expect_cand": ec})
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"\n  orig={o!r} rc={orc} {oe}\n  cand={c!r} rc={crc} {ce}"))
(OUT / "result.json").write_text(json.dumps({"passed": sum(r["pass"] for r in res), "total": len(res), "cases": res}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("%d/%d" % (sum(r["pass"] for r in res), len(res))); sys.exit(0 if ok_all else 1)
