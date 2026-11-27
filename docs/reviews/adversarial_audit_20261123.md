# Adversarial Audit & Hardening Report (`boardgame_rule`)

> **모드**: Multi-Perspective Adversarial Audit (`Adversarial Auditor` 서브에이전트 `802f3871` + 실환경 HTTP/동시성 재현 검증)
> **일시**: 2026-11-23

---

## Findings & Fixes Applied

| 심각도 | 영역 | 초기 문제 (재현/추적 근거) | 적용된 수정 |
|---|---|---|---|
| **CRITICAL** | Postgres 연결 중첩 & N+1 루프 | [postgres_repo.py](file://backend/app/graph/postgres_repo.py) `_find_best_anchor()` 가 활성 트랜잭션 안에서 `self.get_node()` 를 반복 호출해 엣지당 새 `psycopg.connect` 2개 추가 개설 | `_fetch_nodes_map(cur, node_ids)` 배치 SQL 로 통합해 단일 커넥션 보장 + `connect_timeout=5` 및 회귀 테스트(`open_calls == 1`) 추가 |
| **HIGH** | `atomic_write_json` 동시성 레이스 | [queue.py](file://backend/app/agent/queue.py) 고정 `.tmp` 확장자로 인해 60스레드 동시 쓰기 프로브에서 **37/60건 `FileNotFoundError`** 재현 | `tempfile.mkstemp(..., dir=target_path.parent)` 기반 고유 임시파일 + 실패 시 unlink 정리 적용 (60/60 동시 쓰기 통과) |
| **HIGH** | Pydantic 입력 상한 부재 (DoS 표면) | [qa.py](file://backend/app/schemas/qa.py), [recipe.py](file://backend/app/schemas/recipe.py) `linked_node_ids`, `player_profile`, `recent_history`, `ChatTurn.content`, `StreamChunkPayload.delta` 길이 상한 부재 | `max_length` 상한(`linked_node_ids <= 32`, `player_profile <= 100`, `recent_history <= 20`, `delta <= 65536` 등) 및 `supported_player_counts min_length=1` 강제 |
| **HIGH** | `qa/ask` 미지원 인원수 수용 | `POST /api/v1/qa/ask` 가 `gaia_project` `12인` 질의를 `202` 로 수용하던 문제 (실서버 프로브 재현) | [routes_qa.py](file://backend/app/api/routes_qa.py) 에서 `body.player_count not in recipe.supported_player_counts` 시 `400 Bad Request` 거부 + sync 큐/DB I/O `asyncio.to_thread` 이관 |
| **HIGH** | Watchdog 예외 유실 & `processing/` 고아화 | [watcher.py](file://backend/app/agent/watcher.py) `run_coroutine_threadsafe` 미관찰 Future, 중복 이벤트, 실패 시 `processing/` 방치, 손상 JSON 시 500 크래시 | `_in_flight` 중복 제거, `Future.add_done_callback` 예외 로깅, 실패 시 `quarantine_review`, 손상 outbox JSON 방어 |
| **HIGH** | Service Worker 캐시 과다/오동작 | [sw.js](file://frontend/public/sw.js) `no-store` 및 대용량 `/api/v1/dev/rulebooks/*` PDF 캐싱 + 미캐시 서브경로에 `/` 반환 | `request.cache !== "no-store"` 체크, `/api/v1/dev/rulebooks/` 캐시 제외, `event.waitUntil(cache.put)`, 오프라인 `503` 정리 |
| **HIGH** | IndexedDB `onabort`/`onblocked` & 프로필 경합 | [idb.ts](file://frontend/src/lib/idb.ts) `onabort`/`onblocked` 미처리, [AssistantContext.tsx](file://frontend/src/context/AssistantContext.tsx) 초기 로드 덮어쓰기 경합 | `tx.onabort`·`request.onblocked` 및 `tx.oncomplete` 이후 `db.close()` 보장, `hasMutatedProfileRef` 로 사용자 조작 보호 |
| **HIGH** | Canvas `0` 나눗셈 / `NaN` / PDF.js 누수 | [TabletopStage.tsx](file://frontend/src/components/CanvasOverlay/TabletopStage.tsx), [HitlEditorPanel.tsx](file://frontend/src/components/HitlEditor/HitlEditorPanel.tsx), [bbox-math.ts](file://frontend/src/lib/bbox-math.ts), [tabletop-scene.ts](file://frontend/src/lib/tabletop-scene.ts), [useByodPdf.ts](file://frontend/src/hooks/useByodPdf.ts) | `rect.width <= 0` 가드, `Number.isFinite` 클램프, `{ passive: false }` wheel 리스너, `pdfDoc.destroy()` + `page.cleanup()` + 렌더 중복 제거 |
| **MEDIUM** | SSE 종료 무응답, 토큰 비교, CSV 프로토타입 | [routes_qa.py](file://backend/app/api/routes_qa.py), [dependencies.py](file://backend/app/api/dependencies.py), [broker.py](file://backend/app/agent/broker.py), [cache.py](file://backend/app/agent/cache.py), [csv-import.ts](file://frontend/src/lib/csv-import.ts), [QaDrawer.tsx](file://frontend/src/components/QaDrawer/QaDrawer.tsx) | `is_final` + `answer=None` 즉시 종료, `hmac.compare_digest`, 브로커/캐시 상한(`max_entries=1000`, `max_chunks_per_query=512`), `Object.create(null)` CSV 레코드 + 루트 검증, `maxLength={1000}` |
