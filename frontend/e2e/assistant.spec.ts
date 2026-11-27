import { expect, test } from "@playwright/test";

function buildMinimalPdf(bodyText: string, comment = ""): Buffer {
  const escaped = bodyText.replace(/[()\\]/g, "");
  const stream = `BT /F1 12 Tf 20 100 Td (${escaped}) Tj ET`;
  return Buffer.from(
    `%PDF-1.4\n` +
      (comment ? `% ${comment}\n` : "") +
      `1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n` +
      `2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n` +
      `3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n` +
      `4 0 obj << /Length ${stream.length} >> stream\n${stream}\nendstream endobj\n` +
      `5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n` +
      `trailer << /Root 1 0 R >>\n` +
      `%%EOF\n`,
    "ascii",
  );
}

const VALID_MINIMAL_PDF = buildMinimalPdf("Splendor Rulebook Guide");

function corsHeaders(pageUrl: string): Record<string, string> {
  return {
    "access-control-allow-origin": new URL(pageUrl).origin,
    "access-control-allow-credentials": "true",
  };
}

test.describe("Redesigned Boardgame Assistant E2E", () => {
  test("01/02 search-first home finds Splendor via Korean chosung, supports KO/EN toggle, and avoids duplicate header clutter", async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.goto("/");
    await expect(page.getByRole("heading", { name: /어떤 게임을/ })).toBeVisible();
    const searchInput = page.getByPlaceholder("게임 이름 검색");
    await expect(searchInput).toBeVisible();
    await expect(page.getByRole("button", { name: "룰북 PDF 올리기" })).toBeVisible();

    // A-4: Language switcher lives in /mypage Settings, NOT on Home header
    await expect(page.getByRole("button", { name: /^EN$|^KO$/ })).toHaveCount(0);

    // Instant chosung search ('ㅅㅍㄹㄷ' -> 스플렌더)
    await searchInput.fill("ㅅㅍㄹㄷ");
    await expect(page.getByRole("link", { name: /스플렌더/ })).toBeVisible();
    await page.getByRole("link", { name: /스플렌더/ }).click();

    await expect(page).toHaveURL(/\/games\/splendor/);
    // Playing time metadata visible on 04 PreStartSheet; 1-6a hides redundant "기본 게임은 N~M인" hint
    await expect(page.getByText(/약 30분/)).toBeVisible();
    await expect(page.getByText(/기본 게임은/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "4인", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "4인", exact: true }).click();
    await page.getByRole("button", { name: /시작하기/ }).click();

    await expect(page.getByRole("heading", { name: "스플렌더" })).toBeVisible();
    // P1-1 & A-1: duplicate inline bars removed; single compact summary chip + bottom 1-row controls
    await expect(page.getByText(/지금 어떤 설명이 필요하신가요/)).toHaveCount(0);
    await expect(page.getByText(/아는 게임\(비유 앵커\)/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "진행 옵션 변경" })).toContainText("4인");
    await expect(page.getByRole("button", { name: "상세", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "간결", exact: true })).toBeVisible();
    // 1-4 & A2UI v0.2: Single DOM/SVG SceneStage (no "실물 보기"), 3-zone table + cumulative popover
    await expect(page.getByRole("button", { name: "실물 보기" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "도식 보기" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /배치된 기물 \(/ })).toBeVisible();
    await page.getByRole("button", { name: /다음/ }).click();
    await expect(page.getByRole("button", { name: /배치된 기물 \(/ })).toBeVisible();

    // Language switch in MyPage Settings › Language updates guide title to Splendor
    await page.goto("/mypage");
    await expect(page.getByRole("heading", { name: "이어서 보기" })).toBeVisible();
    await page.getByRole("button", { name: "English", exact: true }).click();
    await page.goto("/games/splendor?skip_gate=1");
    await expect(page.getByRole("heading", { name: "Splendor" })).toBeVisible();
    await page.goto("/mypage");
    await page.getByRole("button", { name: "한국어", exact: true }).click();

    expect(errors).toEqual([]);
  });

  test("06 MyPlayed strict tab filtering, P1-5 calm guest Q&A, and 07-16 portrait <-> landscape preservation", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    // P1-3: /mypage/played only shows user-added entries inside active tab, plus quick search add
    await page.goto("/mypage/played");
    await expect(page.getByRole("button", { name: "모두 지우기" })).toBeDisabled();
    await page.getByPlaceholder("게임 이름·초성 검색").fill("혁신");
    await page.getByRole("button", { name: /혁신의 시대/ }).click();
    await expect(page.getByRole("tab", { name: /마스터/ })).toContainText("1");
    await expect(page.getByRole("button", { name: "모두 지우기" })).toBeEnabled();

    // Open Gaia Project directly and verify setup chapter defaults + inline 12/24 guest Q&A sheet
    await page.goto("/games/gaia-project?skip_gate=1");
    await expect(page.getByRole("heading", { name: "가이아 프로젝트" })).toBeVisible();

    // P1-5 & A-3: Guest Q&A hides raw step IDs, keeps typed question calmly, shows inline 24 sheet with "다음에 할게요"
    await page.getByRole("button", { name: "질문", exact: true }).click();
    await expect(page.getByText(/gp_overview/)).toHaveCount(0);
    await expect(page.getByText(/지금 장면 기준/)).toBeVisible();
    const qaInput = page.getByPlaceholder("현재 장면에 대해 궁금한 규칙을 물어보세요...");
    await qaInput.fill("초기 세팅에서 파워 토큰은 어디에 두나요?");
    await page.locator('form button[type="submit"]').click();
    await expect(page.getByText("초기 세팅에서 파워 토큰은 어디에 두나요?")).toBeVisible();
    await expect(page.getByText(/지금 설정과 같은 조건의 답만/)).toBeVisible();
    await page.getByRole("button", { name: "다음에 할게요" }).click();
    await page.getByRole("button", { name: "Q&A 닫기" }).click();

    // Advance twice to slide 3 (gp_setup_personal) -> anchor card appears from MyPlayed registration
    await page.getByRole("button", { name: /다음/ }).click();
    await page.getByRole("button", { name: /다음/ }).click();
    await expect(page.getByLabel("아는 게임 기준 비교 설명")).toContainText("혁신의 시대");
    await expect(page.getByLabel("아는 게임 기준 비교 설명")).not.toContainText("유사도");
    await expect(page.getByRole("button", { name: "비유 숨기기" })).toBeVisible();

    const stepHeading = await page.locator("h2").first().textContent();

    // Enter Landscape Fullscreen -> exit back to Portrait -> exact step retained
    await page.getByRole("button", { name: "가로 전체화면으로 보기" }).click();
    await expect(page.getByLabel("가로 전체화면으로 보기")).toBeVisible();
    await page.getByRole("button", { name: "전체화면 나가기" }).click();
    await expect(page.getByRole("heading", { name: "가이아 프로젝트" })).toBeVisible();
    expect(await page.locator("h2").first().textContent()).toEqual(stepHeading);
  });

  test("04 PreStartSheet keeps pending Quacks expansion locked & renders summary Player Aid", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    await page.goto("/games/quacks-of-quedlinburg");
    await page.getByRole("button", { name: /확장/ }).click();
    await expect(page.getByText(/아직 설명이 없어요/).first()).toBeVisible();
    await expect(page.getByRole("checkbox")).toHaveCount(0);

    await page.getByRole("button", { name: "3인", exact: true }).click();
    await page.getByRole("button", { name: /요약표만 보기/ }).click();
    await page.getByRole("button", { name: /시작하기/ }).click();

    await expect(page.getByLabel("플레이 요약 정리")).toBeVisible();
  });

  test("P0-5 & Upload duplicate check work consistently across localhost and 127.0.0.1", async ({
    page,
    baseURL,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }
    const parsedBase = new URL(baseURL ?? "http://localhost:3000");
    const portSuffix = parsedBase.port ? `:${parsedBase.port}` : "";
    const origins = [`http://localhost${portSuffix}`, `http://127.0.0.1${portSuffix}`];

    for (const origin of origins) {
      await page.goto(`${origin}/login`);
      await page.getByRole("button", { name: "member", exact: true }).click();
      await expect(page).toHaveURL(/\/mypage/);
      await expect(page.getByText(/회원 · 계정 동기화/)).toBeVisible();

      // Verify /api/v1/auth/me stays authenticated via cookie on the exact matching origin host
      await page.goto(`${origin}/games/splendor?skip_gate=1`);
      await page.getByRole("button", { name: "질문", exact: true }).click();
      const beforeText = await page.getByText(/남은 질문 \d+\/\d+회/).textContent();
      const beforeMatch = beforeText?.match(/남은 질문 (\d+)\//);
      const beforeRemaining = beforeMatch ? Number.parseInt(beforeMatch[1], 10) : null;
      expect(beforeRemaining).not.toBeNull();

      const uniqueQ = `테스트 질문 ${origin} ${Date.now()}`;
      const askPromise = page.waitForResponse(
        (res) => res.url().includes("/api/v1/qa/ask") && res.request().method() === "POST",
      );
      await page.getByPlaceholder("현재 장면에 대해 궁금한 규칙을 물어보세요...").fill(uniqueQ);
      await page.locator('form button[type="submit"]').click();
      const askRes = await askPromise;
      expect(askRes.status()).toBe(202);

      // Quota should decrement by 1 right away once queued
      await expect(page.getByText(`남은 질문 ${(beforeRemaining ?? 1) - 1}/`)).toBeVisible({
        timeout: 10_000,
      });
    }

    // Upload duplicate check flow cleanly hits Screen 17 without consuming upload quota
    await page.goto("/");
    await page.getByRole("button", { name: "룰북 PDF 올리기" }).click();
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: "new_custom_copy.pdf",
      mimeType: "application/pdf",
      buffer: VALID_MINIMAL_PDF,
    });
    const uploadBtn = page.getByRole("button", { name: /설명 생성|설명 만들기/ });
    await expect(uploadBtn).toBeEnabled({ timeout: 10_000 });
    await page.getByPlaceholder("알면 적어 주세요. 더 정확해져요").fill("Splendor");
    await uploadBtn.click();
    await expect(page.getByText(/이미 등록된 게임일 수 있습니다/)).toBeVisible({ timeout: 10_000 });
  });

  test("A-2 Mobile landscape (844x390) auto-enters Fullscreen HUD & side-by-side Q&A, MyPage hides dev mode for guests", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    // Strict developer separation: unauthenticated guest on /mypage must NOT see 개발자 모드
    await page.goto("/mypage");
    await expect(page.getByRole("link", { name: /개발자 모드/ })).toHaveCount(0);

    // Resize viewport to mobile landscape (844x390) -> auto-enters Landscape Fullscreen HUD
    await page.setViewportSize({ width: 844, height: 390 });
    await page.goto("/games/orleans?skip_gate=1");
    await expect(page.getByLabel("가로 전체화면으로 보기")).toBeVisible();
    await page.getByRole("button", { name: "이 장면 질문하기" }).click();
    await expect(page.getByText(/지금 장면 기준/)).toBeVisible();
  });

  test("MyPage (05/06), Support (20), Login (23), LimitGate (24) obey spec copy and mobile 390px bounds", async ({
    page,
  }, testInfo) => {
    const routes = ["/", "/mypage", "/mypage/played", "/support", "/login", "/limit-gate"];
    for (const route of routes) {
      await page.goto(route);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth + 2,
      );
      expect(overflow).toBeFalsy();
    }

    if (testInfo.project.name.includes("mobile")) {
      await page.goto("/mypage/played");
      await expect(page.getByRole("tab", { name: /마스터/ })).toBeVisible();
      await expect(page.getByRole("tab", { name: /해봄/ })).toBeVisible();
      await expect(page.locator("body")).not.toContainText("잘 앎");
      await expect(page.locator("body")).not.toContainText("기본 인원");
    }
  });

  test("3rd Work Order E2E: P0-4 3-branch upload & S-2 UTF-8 filename, P0-5 judge-fail & cache-hit, P1-4 390px Q&A scroll, P1-5 limit-gate kind & MyPage gauges", async ({
    page,
  }, testInfo) => {
    const isMobile = testInfo.project.name.includes("mobile");
    const loginTier = isMobile ? "supporter_1" : "member";
    const expectedTierBadge = isMobile ? /후원 1 · 광고 없음/ : /회원 · 계정 동기화/;
    const uniquePdf = buildMinimalPdf(
      `Nova Horizon Custom Boardgame Setup ${testInfo.project.name}`,
      testInfo.project.name,
    );

    // 1. P2-3 & P1-5: Sign in, check MyPage gauges & cleaned nickname & kind=qa|upload limit-gate
    await page.goto("/login");
    await page.getByRole("button", { name: loginTier, exact: true }).click();
    await expect(page).toHaveURL(/\/mypage/);
    await expect(page.getByText(expectedTierBadge)).toBeVisible();
    await expect(page.locator("body")).not.toContainText(`(${loginTier})`);
    await expect(page.getByText("오늘 남은 질문")).toBeVisible();
    await expect(page.getByText("오늘 남은 업로드")).toBeVisible();

    await page.goto("/limit-gate?kind=upload");
    await expect(page.getByRole("heading", { name: /업로드 .*권을 모두 사용했습니다/ })).toBeVisible();
    await expect(page.getByText(/오늘 새 질문/)).toHaveCount(0);

    await page.goto("/limit-gate?kind=qa");
    await expect(page.getByRole("heading", { name: /질문 .*회를 모두 사용했습니다/ })).toBeVisible();
    await expect(page.getByText(/오늘 업로드/)).toHaveCount(0);

    // 2. P0-4 3-branch upload errors, S-2 live Korean filename upload, & 0-quota pre-gate
    await page.goto("/");
    await page.getByRole("button", { name: "룰북 PDF 올리기" }).click();
    const fileInput = page.locator('input[type="file"]');

    // INVALID_FILE (corrupt non-%PDF- bytes) -> 0 quota used
    await fileInput.setInputFiles({
      name: "broken_file.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("NOT_A_PDF_HEADER"),
    });
    await expect(page.getByText("읽을 수 없는 PDF 파일")).toBeVisible();
    await expect(page.getByText(/차감되지 않습니다/)).toBeVisible();
    await page.getByRole("button", { name: "돌아가기" }).click();

    // SYSTEM_ERROR (mocked HTTP 500)
    await page.route(/\/api\/v1\/rulebooks\/upload$/, async (route) => {
      await route.fulfill({
        status: 500,
        headers: corsHeaders(page.url()),
        contentType: "application/json",
        body: JSON.stringify({
          detail: {
            code: "SYSTEM_ERROR",
            refunded: true,
            message: "처리 중 일시적인 오류가 발생했어요. 업로드 횟수는 차감되지 않았습니다.",
          },
        }),
      });
    });
    await fileInput.setInputFiles({
      name: `한글_룰북_${testInfo.project.name}.pdf`,
      mimeType: "application/pdf",
      buffer: uniquePdf,
    });
    await page.getByPlaceholder("알면 적어 주세요. 더 정확해져요").fill(`테스트보드_${testInfo.project.name}`);
    await page.getByRole("button", { name: /설명 만들기/ }).click();
    await expect(page.getByText("일시적인 처리 오류")).toBeVisible();
    await page.unroute(/\/api\/v1\/rulebooks\/upload$/);

    // S-2 live UTF-8 Korean filename/title upload succeeds (consumes 1/1 upload quota)
    await page.getByRole("button", { name: "다시 시도" }).click();
    await expect(page.getByText("설명 생성 요청됨")).toBeVisible({ timeout: 10_000 });
    await page.getByRole("button", { name: "다른 게임 둘러보기" }).click();

    // QUOTA_EXCEEDED pre-gate BEFORE file picker opens when upload remaining == 0
    await page.getByRole("button", { name: "룰북 PDF 올리기" }).click();
    await expect(page.getByText(/오늘 업로드 1 \/ 1권/)).toBeVisible();
    await page.getByRole("button", { name: "PDF 선택" }).first().click();
    await expect(page.getByText("업로드 한도 소진")).toBeVisible();
    await expect(page.getByRole("link", { name: "한도 자세히 보기" })).toHaveAttribute(
      "href",
      "/limit-gate?kind=upload",
    );

    // 3. P0-5 Judge Fail & Cache Hit + P1-1 conclusion-first & clickable rulebook chip + P1-4 390px Q&A UX
    await page.goto("/games/splendor?skip_gate=1");
    await page.getByRole("button", { name: /다음/ }).click();
    await page.getByRole("button", { name: "질문", exact: true }).click();

    // P0-5 Cache hit badge + P1-1 conclusion-first (no "정석 동작") + clickable citation chip -> "실물 보기"
    await page.route(/\/api\/v1\/qa\/ask$/, async (route) => {
      await route.fulfill({
        status: 202,
        headers: corsHeaders(page.url()),
        contentType: "application/json",
        body: JSON.stringify({
          query_id: "e2e_cached_1",
          status: "completed",
          cache_hit: true,
          answer: {
            query_id: "e2e_cached_1",
            game_id: "splendor",
            player_count: 4,
            condition_label_ko: "4인 · 기본판 기준",
            condition_label_en: "4P · Base game",
            cache_hit: true,
            structured: {
              conclusion: "4인 기준 일반 보석은 색당 7개를 놓습니다.",
              other_count_notes: ["2인: 색당 4개, 3인: 색당 5개입니다."],
              mechanics: "",
              delta: null,
            },
            rendered_markdown: "4인 기준 일반 보석은 색당 7개를 놓습니다.",
            citations: [{ source_type: "rulebook", label: "세팅", page_number: 2 }],
            used_node_ids: ["spl:setup:gems_4p"],
            judge_passed: true,
            judge_reasons: [],
            ai_disclosure: { label: "AI가 만든 답변", notice: "", notice_en: "", locale: "ko" },
          },
        }),
      });
    });

    await page.getByPlaceholder("현재 장면에 대해 궁금한 규칙을 물어보세요...").fill("4인 보석 몇 개인가요?");
    await page.locator('aside form button[type="submit"]').click();
    await expect(page.getByText("저장된 답 · 미차감")).toBeVisible();
    await expect(page.getByText("4인 기준 일반 보석은 색당 7개를 놓습니다.")).toBeVisible();
    await expect(page.getByText(/정석 동작/)).toHaveCount(0);
    // P1-4: recommended chips hidden after first question
    await expect(page.getByRole("button", { name: "같은 색 보석 2개 가져가는 조건이 뭔가요?" })).toHaveCount(0);

    // 1-4: Citation renders informational page pill ("룰북 2쪽") without legacy "실물 보기" mode switch
    await expect(page.getByText(/룰북 2쪽/)).toBeVisible();
    await page.unroute(/\/api\/v1\/qa\/ask$/);

    // P0-5 Judge Fail ("답을 만들지 못했어요 · 횟수 미차감") when SSE /ask returns judge_passed: false
    if (isMobile) {
      await page.route(/\/api\/v1\/qa\/ask$/, async (route) => {
        await route.fulfill({
          status: 202,
          headers: corsHeaders(page.url()),
          contentType: "application/json",
          body: JSON.stringify({ query_id: "e2e_judge_fail", status: "queued", cache_hit: false }),
        });
      });
      await page.route(/\/api\/v1\/qa\/e2e_judge_fail\/stream$/, async (route) => {
        const failAnswer = {
          query_id: "e2e_judge_fail",
          game_id: "splendor",
          player_count: 4,
          cache_hit: false,
          structured: { conclusion: "", mechanics: "" },
          rendered_markdown: "",
          citations: [],
          used_node_ids: [],
          judge_passed: false,
          judge_reasons: ["empty_conclusion"],
          ai_disclosure: {
            generated_by_ai: true,
            notice_ko: "AI가 만든 답변",
            generated_at: "2026-11-27T00:00:00Z",
            model_or_worker: "test",
          },
        };
        await route.fulfill({
          status: 200,
          headers: corsHeaders(page.url()),
          contentType: "text/event-stream",
          body: `event: complete\ndata: ${JSON.stringify(failAnswer)}\n\n`,
        });
      });
      await page.getByPlaceholder("현재 장면에 대해 궁금한 규칙을 물어보세요...").fill("판정 실패 테스트");
      await page.locator('aside form button[type="submit"]').click();
      await expect(page.getByText("답을 만들지 못했어요 · 횟수 미차감")).toBeVisible();
      await page.getByRole("button", { name: "Q&A 닫기" }).click();
      // P1-4: bottom subtitle deck visible again after closing sheet on 390px
      await expect(page.getByRole("button", { name: "이전" })).toBeVisible();
    }

    // Y-2: Preroll gate separates strictly before PreStartSheet setup controls
    await page.evaluate(() => window.localStorage.removeItem("bg_last_preroll_ts"));
    const mePattern = "**/api/v1/me";
    await page.context().route(mePattern, async (route) => {
      await route.fulfill({
        status: 200,
        headers: corsHeaders(route.request().headers()["origin"] ?? page.url()),
        contentType: "application/json",
        body: JSON.stringify({
          authenticated: false,
          tier: "guest",
          quota: { qa_used: 0, qa_limit: 0, qa_remaining: 0, upload_used: 0, upload_limit: 0, upload_remaining: 0 },
          ads: { banner_enabled: true, preroll_enabled: true },
        }),
      });
    });
    await page.goto("/games/splendor");
    await expect(page.getByText(/Sponsored Pre-Roll/)).toBeVisible();
    await expect(page.getByRole("button", { name: /시작하기/ })).toHaveCount(0);
    await page.context().unroute(mePattern);

    // Y-5: Dev Studio expansion section renders status & regenerate actions
    if (!isMobile) {
      await page.goto("/dev");
      await expect(page.getByText(/확장 패치 관리/)).toBeVisible();
      await expect(page.getByRole("button", { name: "내리기 -> pending" }).first()).toBeVisible();
    }
  });

  test("normal guide route emits zero /dev/rulebooks or /pdf.worker requests and pending expansion shows badge only", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    const forbiddenRequests: string[] = [];
    page.on("request", (req) => {
      const url = req.url();
      if (url.includes("/api/v1/dev/rulebooks/") || url.includes("/pdf.worker.min.mjs")) {
        forbiddenRequests.push(url);
      }
    });

    await page.goto("/games/splendor?skip_gate=1");
    await expect(page.getByRole("heading", { name: "스플렌더" })).toBeVisible();
    expect(forbiddenRequests).toEqual([]);

    // Mock recipe with a pending expansion -> renders Preparing badge with no upload button
    await page.route(/\/api\/v1\/recipes\/splendor/, async (route) => {
      const res = await route.fetch();
      const json = (await res.json()) as Record<string, unknown>;
      json.expansions = [
        {
          expansion_id: "cities_pending",
          kind: "expansion",
          title_ko: "스플렌더: 도시들",
          title_en: "Cities of Splendor",
          status: "pending",
        },
      ];
      await route.fulfill({
        status: 200,
        headers: corsHeaders(route.request().headers()["origin"] ?? page.url()),
        contentType: "application/json",
        body: JSON.stringify(json),
      });
    });

    await page.goto("/games/splendor");
    await page.getByRole("button", { name: /확장/ }).click();
    await expect(page.getByText("준비 중")).toBeVisible();
    await expect(page.getByText(/생성 중이에요/)).toBeVisible();
    await page.unroute(/\/api\/v1\/recipes\/splendor/);
  });
});
