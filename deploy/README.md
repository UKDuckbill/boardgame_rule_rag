# 자체 서버 배포 — 프론트는 Vercel, 백엔드는 집 PC

## 구조

```
사용자 브라우저
   │ https://YOUR-PROJECT.vercel.app        (프론트: Next.js, Vercel)
   │
   │ https://api.YOUR-DOMAIN.com            (API 요청)
   ▼
Cloudflare  ── 터널 (PC가 바깥으로 연결, 공유기 포트 열지 않음)
   │
   ▼ 집 PC (Mac 노트북 또는 Windows 데스크탑)
   cloudflared ──► uvicorn 127.0.0.1:8000 (FastAPI, APP_ENV=production)
                      │
                      ├─ Postgres 127.0.0.1:5432 (Docker, pgvector + AGE)
                      └─ data/ (레시피 · 온톨로지 · 큐)
   (선택) watcher ──► 큐 처리 (룰북 생성 · 답변)
```

- **왜 GitHub Pages가 아니라 Vercel인가:** `games/[slug]` 페이지가 서버에서 레시피 파일을 읽어 만들어집니다. GitHub Pages는 빌드한 정적 파일만 올릴 수 있어서, 새 게임이 생길 때마다 다시 빌드해야 합니다. Vercel은 지금 구조 그대로 올라갑니다.
- **왜 터널인가:** 공유기 포트를 열지 않아도 되고, HTTPS 인증서가 자동이며, 집 IP가 드러나지 않습니다.
- **API는 127.0.0.1에만 열립니다.** 바깥에서 들어오는 길은 터널 하나뿐입니다. Postgres도 `127.0.0.1:5432`에만 열려 있습니다.
- **사용자 IP:** uvicorn을 `--proxy-headers --forwarded-allow-ips 127.0.0.1`로 띄워서, 터널이 넘겨준 실제 사용자 IP로 사용량 제한을 겁니다. 이 옵션이 없으면 모든 사용자가 한 IP(127.0.0.1)로 보여 한 사람이 제한을 다 써 버립니다.

## 터널에서 막는 경로

`deploy/cloudflared/config.yml`에서 아래 경로는 바깥에 404로 응답합니다.

| 경로 | 이유 |
|---|---|
| `/api/v1/internal/*` | 큐 처리기(같은 PC)만 쓰는 내부 콜백 |
| `/api/v1/dev/*` | 개발자 도구. production에서는 등록 자체가 안 되지만 한 번 더 막음 |
| `/docs`, `/redoc`, `/openapi.json` | API 문서 비공개 |

## 처음 한 번: 공통 준비

1. **도메인**을 하나 사서 Cloudflare에 연결합니다(네임서버를 Cloudflare로 변경). 연 1~2만 원.
2. 저장소를 PC에 받고, 레시피 · 온톨로지 데이터(`data/`)를 옮깁니다. `data/raw_rulebooks`는 저작권 때문에 저장소에 없으니 필요하면 직접 복사합니다.
3. `deploy/server.env.example`을 `deploy/server.env`로 복사해서 채웁니다.
   - `INTERNAL_API_TOKEN`: `uv run python -c "import secrets;print(secrets.token_urlsafe(48))"`
   - `CORS_ORIGINS`: Vercel 주소
   - `POSTGRES_PASSWORD`, `DATABASE_URL`의 비밀번호를 같은 값으로
4. Postgres: `docker compose --env-file deploy/server.env up -d --build postgres`
5. 터널 만들기:
   ```
   cloudflared tunnel login
   cloudflared tunnel create boardgame-api
   cloudflared tunnel route dns boardgame-api api.YOUR-DOMAIN.com
   ```
   `deploy/cloudflared/config.example.yml`을 `config.yml`로 복사하고, 출력된 터널 UUID와 자격 증명 파일 경로, 도메인을 채웁니다.
6. Vercel 프로젝트 커스텀 도메인(`app.YOUR-DOMAIN.com`) 연결 & 환경변수 설정 (`NEXT_PUBLIC_API_BASE_URL=https://api.YOUR-DOMAIN.com`, Root Directory `frontend`).
   - `app.<도메인>`과 `api.<도메인>`이 같은 사이트이므로 `deploy/server.env`에 `AUTH_SESSION_COOKIE_DOMAIN=.YOUR-DOMAIN.com`, `AUTH_SESSION_COOKIE_SAMESITE=lax`로 두면 `credentials: "include"` 로그인 쿠키가 안전하게 전달됩니다. (다른 도메인을 써야 할 경우 `AUTH_SESSION_COOKIE_SAMESITE=none` + `CORS_ORIGINS` 정확 일치로 Origin 검증이 활성화됩니다.)

`deploy/server.env`, `deploy/cloudflared/config.yml`, `deploy/logs/`는 `.gitignore`에 있어 커밋되지 않습니다.

> 설정 읽는 순서: `deploy/server.env` 값이 먼저이고, 거기 없는 항목은 저장소 루트의 `.env`(개발용)에서 읽습니다. 서버 PC에서는 루트 `.env`를 두지 않거나, 필요한 값을 모두 `server.env`에 적으세요.

## Mac (노트북)

```bash
brew install uv cloudflared        # Docker Desktop도 설치 · 로그인 시 자동 시작 켜기
uv sync --no-dev
./deploy/mac/install.sh            # API + 터널을 launchd에 등록
./deploy/mac/install.sh --with-watcher   # 큐 처리기까지
./deploy/mac/uninstall.sh          # 서버 내리기
```

- 로그인하면 자동 시작, 죽으면 10초 뒤 재시작합니다(`KeepAlive`).
- `caffeinate -s`로 **전원이 연결된 동안** 잠자기를 막습니다. 뚜껑을 닫으면(외부 모니터 없이) 잠자기에 들어가니, 서버로 쓸 때는 열어 두세요.
- 상태: `launchctl list | grep com.boardgame` · 로그: `deploy/logs/`

## Windows (데스크탑)

PowerShell에서:

```powershell
winget install astral-sh.uv Cloudflare.cloudflared Docker.DockerDesktop
uv sync --no-dev
powershell -ExecutionPolicy Bypass -File deploy\windows\install.ps1
powershell -ExecutionPolicy Bypass -File deploy\windows\install.ps1 -WithWatcher
powershell -ExecutionPolicy Bypass -File deploy\windows\uninstall.ps1
```

- 작업 스케줄러 `\Boardgame\` 아래에 등록되고, 로그인하면 숨김 창으로 시작합니다. 실행 스크립트 안에서 프로그램이 꺼지면 10초 뒤 다시 띄우고, 스크립트 자체가 죽으면 작업 스케줄러가 1분 뒤 재시작합니다.
- 설치 스크립트가 전원 연결 상태의 절전 · 최대 절전을 끕니다(`powercfg`).
- **재부팅 후에도 자동으로 뜨게 하려면** Windows 자동 로그인을 켜고(`netplwiz`), Docker Desktop의 "로그인 시 시작"을 켭니다. Postgres가 pgvector + Apache AGE를 쓰기 때문에 Windows 기본 설치본 대신 Docker를 씁니다.
- 상태: `Get-ScheduledTask -TaskPath '\Boardgame\'` · 로그: `deploy\logs\`

## 작업 큐 (watcher)

기본 설치에는 넣지 않았습니다. 지금 큐 처리기는 개발용 구독 CLI(`INGEST_SUBAGENT_CMD`)로 동작하는데, 구독 자격 증명으로 다른 사용자의 요청을 처리하는 것은 약관상 허용되지 않습니다(스펙 8.2). 사용자 요청을 받기 전에 API 키 방식으로 바꾸고 나서 `--with-watcher` / `-WithWatcher`로 켜세요. 그 전까지는 개발자가 직접 미리 적재합니다.

## 공개 전 체크리스트

- [ ] 로그인 · 질문 한도(스펙 7장)가 들어가기 전에는 비공개 테스트로만 씁니다. 지금은 분당 횟수 제한뿐이라 API 비용이 그대로 노출됩니다.
- [ ] `/health`는 큐 개수와 설정 일부를 보여 줍니다. 공개할 때 응답을 줄이거나 터널에서 막을지 정합니다.
- [ ] Cloudflare 대시보드에서 `api.` 도메인에 요청 수 제한 규칙을 겁니다.
- [ ] 노트북으로 다른 작업을 할 때는 응답이 느려질 수 있습니다. 공개는 데스크탑에서 하는 것을 권합니다.
