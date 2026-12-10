<#
.SYNOPSIS
    운영 서버(581994e6)에 DYNAMIC REAL EXCHANGE_DOWN 비상 정지 코드 패치만 안전하게 적용하고
    backend 컨테이너만 빌드·재기동합니다.

.DESCRIPTION
    - docker-compose.prod.yml (단계 C 하드닝본 SHA 55f50594...)은 단 1바이트도 수정하지 않습니다.
    - 패치 파일은 BOM 없는 UTF-8 + LF로 정규화해 scp로 /tmp에 업로드하므로 Windows 명령줄 길이 제한을 피합니다.
    - 패치 적용 전 ① 서버 HEAD == 581994e6, ② compose SHA 불변, ③ 실자금 RUNNING=0 & OPEN_POS=0,
      ④ git apply --check 드라이런을 모두 검증합니다.
    - 비밀번호는 OpenSSH가 매 실행 시 직접 요청하며, 스크립트·환경변수·파일에 저장하지 않습니다.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$PatchFile,

    [switch]$SkipUpload,

    [string]$HostName = "yhpapa.iptime.org",
    [int]$Port = 1822,
    [string]$UserName = "manicstr",
    [string]$RepoDir = "~/crypto_trader/AutoTrader"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $PatchFile)) {
    throw "패치 파일을 찾을 수 없습니다: $PatchFile"
}

$ExpectedBaseSha = "581994e6"
$ExpectedComposeSha = "55f5059421341182b3c73d7ee9ac366102b89379f29f50eb143e6db1f2920cb0"
$RemotePatchPath = "/tmp/dynamic_exchange_down_581994e6.patch"

# BOM 없는 UTF-8 + LF로 정규화한 로컬 임시 파일 생성 (git apply 호환 보장)
$resolvedPatch = (Resolve-Path -LiteralPath $PatchFile).Path
$patchRaw = [System.IO.File]::ReadAllText($resolvedPatch, [System.Text.Encoding]::UTF8)
if ($patchRaw.Length -gt 0 -and [int]$patchRaw[0] -eq 0xFEFF) {
    $patchRaw = $patchRaw.Substring(1)
}
$patchLf = $patchRaw -replace "`r`n", "`n"
$localTempPatch = Join-Path $env:TEMP ("dynamic_exchange_down_" + [Guid]::NewGuid().ToString("N") + ".patch")
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($localTempPatch, $patchLf, $utf8NoBom)

function Invoke-RemoteBash {
    param(
        [string]$ScriptBody,
        [string]$Tag
    )
    $lfScript = ($ScriptBody -replace "`r`n", "`n")
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($lfScript))
    $remoteCmd = "TMP=/tmp/deploy_patch_${Tag}_`$`$.sh; echo '$b64' | base64 -d > `"`$TMP`" && bash `"`$TMP`"; EC=`$?; rm -f `"`$TMP`"; exit `$EC"
    & ssh -p $Port "${UserName}@${HostName}" $remoteCmd | Out-Host
    return $LASTEXITCODE
}

if (-not $SkipUpload) {
    try {
        Write-Host "=== [1/3] 패치 파일 업로드 (scp → $RemotePatchPath, 저장소 변경 없음) ===" -ForegroundColor Cyan
        Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다." -ForegroundColor Yellow
        & scp -P $Port $localTempPatch "${UserName}@${HostName}:${RemotePatchPath}"
        if ($LASTEXITCODE -ne 0) {
            throw "scp 업로드 실패 (exit=$LASTEXITCODE)"
        }
    } finally {
        Remove-Item -LiteralPath $localTempPatch -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2
} else {
    Remove-Item -LiteralPath $localTempPatch -Force -ErrorAction SilentlyContinue
    Write-Host "=== [1/3] 업로드 생략 (-SkipUpload: 서버 $RemotePatchPath 재사용) ===" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "=== [2/3] 운영 서버 사전 안전 점검 및 패치 드라이런 (파일 변경 없음) ===" -ForegroundColor Cyan

$preflightScript = @"
set -euo pipefail
cd $RepoDir

echo "=== 1. 서버 git HEAD 확인 ==="
ACTUAL_HEAD=`$(git rev-parse --short HEAD)
echo "ACTUAL_HEAD=`$ACTUAL_HEAD"
if [ "`$ACTUAL_HEAD" != "$ExpectedBaseSha" ]; then
  echo "ABORT: 서버 HEAD가 예상($ExpectedBaseSha)과 다릅니다: `$ACTUAL_HEAD"
  exit 11
fi

echo "=== 2. docker-compose.prod.yml SHA-256 불변 확인 ==="
ACTUAL_COMPOSE_SHA=`$(sha256sum docker-compose.prod.yml | awk '{print `$1}')
echo "ACTUAL_COMPOSE_SHA=`$ACTUAL_COMPOSE_SHA"
if [ "`$ACTUAL_COMPOSE_SHA" != "$ExpectedComposeSha" ]; then
  echo "ABORT: docker-compose.prod.yml SHA가 예상과 다릅니다."
  exit 12
fi

echo "=== 3. 실자금 RUNNING 세션 / 열린 포지션 안전 검사 ==="
RUNNING_LIVE=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "SELECT count(*) FROM live_trading_session WHERE status='RUNNING';" | tr -d '[:space:]')
RUNNING_DYN_REAL=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "SELECT count(*) FROM dynamic_session WHERE trading_mode='REAL' AND status='RUNNING';" | tr -d '[:space:]')
OPEN_POS=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING');" | tr -d '[:space:]')
echo "RUNNING_LIVE=`$RUNNING_LIVE, RUNNING_DYN_REAL=`$RUNNING_DYN_REAL, OPEN_POS=`$OPEN_POS"
if [ "`$RUNNING_LIVE" != "0" ] || [ "`$RUNNING_DYN_REAL" != "0" ] || [ "`$OPEN_POS" != "0" ]; then
  echo "ABORT: 실자금 RUNNING 세션 또는 열린 포지션이 남아 있습니다."
  exit 13
fi

echo "=== 4. 패치 드라이런 (git apply --check) ==="
git apply --stat "$RemotePatchPath"
git apply --check "$RemotePatchPath"
echo "PREFLIGHT_OK"
"@

$ec1 = Invoke-RemoteBash -ScriptBody $preflightScript -Tag "preflight"
if ($ec1 -ne 0) {
    throw "사전 점검 또는 패치 드라이런에서 중단되었습니다 (exit=$ec1). 서버 저장소 파일은 변경되지 않았습니다."
}

Write-Host ""
$confirm = Read-Host "위 패치(--stat)를 운영 서버(581994e6)에 적용하고 backend를 빌드·재기동하려면 'YES'를 입력하세요"
if ($confirm -ne "YES") {
    Write-Host "사용자 취소로 종료합니다. 서버 저장소 파일은 변경되지 않았습니다." -ForegroundColor Yellow
    exit 0
}

Write-Host ""
Write-Host "=== [3/3] 패치 적용, backend 빌드·재기동 및 최종 검증 ===" -ForegroundColor Cyan

$applyScript = @"
set -euo pipefail
cd $RepoDir

echo "=== 1. 패치 적용 (git apply) ==="
git apply "$RemotePatchPath"
rm -f "$RemotePatchPath"
git status --short

echo "=== 2. backend 이미지 빌드 ==="
docker compose -f docker-compose.prod.yml build backend

echo "=== 3. backend 재기동 시각 (KST): `$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST') ==="
docker compose -f docker-compose.prod.yml up -d --no-deps backend

echo "=== 4. 헬스 체크 대기 (최대 90초) ==="
for i in `$(seq 1 30); do
  if curl -fsS http://127.0.0.1:8080/actuator/health 2>/dev/null | grep -q '"status":"UP"'; then
    curl -fsS http://127.0.0.1:8080/actuator/health
    echo ""
    break
  fi
  if [ "`$i" -eq 30 ]; then
    echo "ERROR: backend 헬스 체크 타임아웃 (90초)"
    docker compose -f docker-compose.prod.yml logs --tail=60 backend
    exit 21
  fi
  sleep 3
done

echo "=== 5. 컨테이너 및 포트 상태 확인 ==="
docker compose -f docker-compose.prod.yml ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"

echo "=== 6. docker-compose.prod.yml SHA-256 불변 최종 확인 ==="
sha256sum docker-compose.prod.yml

echo "=== 7. Prometheus backend 타겟 상태 ==="
curl -fsS http://127.0.0.1:9091/api/v1/targets 2>/dev/null | grep -oE '"health":"(up|down)"' | head -n 5 || true
"@

$ec2 = Invoke-RemoteBash -ScriptBody $applyScript -Tag "apply"
if ($ec2 -ne 0) {
    Write-Host "적용 중 오류 발생 (exit=$ec2)! 필요 시 서버에서 아래 롤백 명령을 실행하세요:" -ForegroundColor Red
    Write-Host "  cd $RepoDir && git checkout -- web-api/ && rm -f web-api/src/test/java/com/cryptoautotrader/api/service/DynamicExchangeDownTest.java && docker compose -f docker-compose.prod.yml build backend && docker compose -f docker-compose.prod.yml up -d --no-deps backend" -ForegroundColor Yellow
    exit $ec2
}

Write-Host ""
Write-Host "=== 운영 backend 패치 배포 완료! 출력된 'backend 재기동 시각(KST)'과 포트/Prometheus 상태를 기록해 주세요. ===" -ForegroundColor Green
