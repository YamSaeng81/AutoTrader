# 프런트 Docker 빌드의 시험 설정 제외 — 소스 반영 후보 (Claude 제출, 운영0)

2026-11-30 KST. [작업 지시](../dec-readiness-20261130/CLAUDE_TASK.md) §2.

## 후보

- 가지 `candidate/frontend-dockerignore-44ab73de` = **`abe18b646a930d108916c123b10c3a481fc32516`**이다. 부모는 `44ab73de`다.
- 변경은 `crypto-trader-frontend/.dockerignore` 끝에 `playwright.*.config.ts` 한 줄을 넣은 것뿐이다(1 file, +1). 저장소 blob은 LF다.
- 화면·인증·프록시·package*.json·PAPER·tsconfig·Dockerfile은 바꾸지 않았다. `ignoreBuildErrors`·`skipLibCheck` 등 검사 완화도 없다. 기존 `playwright.config.ts`·`playwright.paper-render.config.ts` 줄과 겹치지만 해는 없다.

## 서버 성공 레시피와의 대응

| 서버 r2(`frontend_rollout_r2.py`) | 이 후보 |
|---|---|
| `git archive 44ab73de crypto-trader-frontend`로 만든 context | `git archive abe18b64 crypto-trader-frontend`(로컬 검증도 같은 방식) |
| 추출 뒤 `.dockerignore`에 `'\nplaywright.*.config.ts\n'` 추가(`build-context-correction.json`) | 같은 패턴을 소스에 커밋했다. 서버의 앞쪽 빈 줄 하나만 다르며 무시 규칙에는 영향이 없다 |
| `docker build --pull=false --build-arg INTERNAL_BACKEND_URL=http://backend:8080 -t … <context>` | 같은 인자로 로컬 1회 빌드. 인증 build arg·.env·비밀정보는 없다 |
| Dockerfile 44ab73de(`RUN rm -f playwright.config.ts && npm run build`) | 같음(변경 없음) |

이 후보로 빌드하면 서버에서 `.dockerignore`를 손으로 고칠 필요가 없다. 운영 반영·서버 빌드는 하지 않았다.

## 실제 Docker context 확인 — `context-r1/`

stdin Dockerfile(`FROM node:20-alpine; COPY . /ctx; find`)로 각 archive context를 실제 Docker에 보내 파일 목록을 얻었다. 결과는 아래와 같다.

| context | 파일 수 | playwright·e2e·.env·node_modules·.next 해당 |
|---|---|---|
| 44ab73de 원본 | 97 | `./playwright.session-detail.config.ts` 1건(e2e 폴더는 이미 제외) |
| abe18b64 후보 | 96 | **0** |

r1 실패 원인(e2e는 제외됐는데 그것을 import하는 설정 파일만 남음)이 context 단계에서 사라짐을 확인했다. 후보 소스에서 e2e/playwright를 import하는 파일은 e2e·playwright 설정·package 파일 말고는 없다(`git grep`, 0건). archive에는 `.env*`가 없다.

## 로컬 빌드 1회 — `build-r1/`

- rc **0**. 이미지 `autotrader-frontend:local-dockerignore-abe18b64` = `sha256:32ada8cc93a3df040937eaee4f4fcb9ce4543ec54c4214b076454e8115f024ca`(로컬 전용, 운영 이미지와 비교 대상 아님)
- `next build`(Next.js 16.1.6)는 `✓ Compiled successfully`, `Running TypeScript` 단계를 거쳐 정적 35/35 생성으로 끝났다. `COPY . .` 이후 단계는 캐시 없이 새로 실행했다.
- 한계: `npm ci` 단계는 같은 package 파일로 만든 이 PC의 기존 Docker 빌드 캐시를 썼다(CACHED). 의존성 설치를 새로 검증한 것은 아니다. package 파일은 바뀌지 않았다. 로컬 Docker Desktop(29.2.1)·Windows의 결과이므로 서버 빌드 결과와 같다고 단정하지 않는다.
- 원본 44ab73de로 같은 실패를 로컬에서 다시 빌드하지는 않았다(빌드 1회 제한). 원본 실패 근거는 서버 r1 기록이다.
- 이미 수용된 브라우저 55건·backend PG·전체 회귀는 반복하지 않았다.
