import { expect, test } from "@playwright/test";

test.describe("Boardgame Assistant E2E", () => {
  test("catalog lists all 6 pilot games and navigates to Splendor workspace", async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.goto("/");
    await expect(page.getByRole("heading", { name: /보드게임 룰·세팅 어시스턴트/ })).toBeVisible();
    await expect(page.getByText("스플렌더")).toBeVisible();
    await expect(page.getByText("가이아 프로젝트")).toBeVisible();
    await expect(page.getByText("혁신의 시대")).toBeVisible();

    await page.getByRole("link", { name: /스플렌더/ }).click();
    await expect(page).toHaveURL(/\/games\/splendor/);
    await expect(page.getByRole("heading", { name: "스플렌더" })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("player count filter, subtitle density toggle, and onboarding CSV import work", async ({
    page,
  }) => {
    await page.goto("/games/splendor");

    // 2P -> 4P dynamic TOC filtering
    await page.getByRole("button", { name: "2인", exact: true }).click();
    await expect(page.getByRole("button", { name: /2인 보석 토큰 세팅/ })).toBeVisible();

    await page.getByRole("button", { name: "4인", exact: true }).click();
    await expect(page.getByRole("button", { name: /4인 보석 토큰 세팅/ })).toBeVisible();
    await page.getByRole("button", { name: /4인 보석 토큰 세팅/ }).click();

    // Switching player count preserves current Setup chapter instead of jumping back to Overview
    await page.getByRole("button", { name: "2인", exact: true }).click();
    await expect(page.getByRole("button", { name: /2인 보석 토큰 세팅/ })).toBeVisible();
    await expect(page.getByText(/2인 · 줌/)).toBeVisible();
    await page.getByRole("button", { name: "4인", exact: true }).click();
    await expect(page.getByRole("button", { name: /4인 보석 토큰 세팅/ })).toBeVisible();

    // Subtitle density toggle (No TTS)
    await page.getByRole("button", { name: "핵심만 빠르게" }).click();
    await expect(page.getByText(/일반 보석 색당 7개/)).toBeVisible();

    await page.getByRole("button", { name: "꼼꼼하게" }).click();
    await expect(page.getByText(/4인 풀 세팅에서는/)).toBeVisible();

    // Onboarding CSV test import + persistence across reload
    await page.getByRole("button", { name: /CSV \/ BG Stats 온보딩/ }).click();
    await page.getByRole("button", { name: "샘플 BGG CSV 테스트" }).click();
    await expect(page.getByText(/매칭 3건/)).toBeVisible();
    await page
      .getByRole("button", { name: "닫기" })
      .or(page.locator("[aria-label='온보딩 닫기']"))
      .first()
      .click();

    // Check tabletop canvas exists and renders non-zero dimensions
    const canvas = page.locator("canvas").first();
    await expect(canvas).toBeVisible();
    const box = await canvas.boundingBox();
    expect((box?.width ?? 0) > 200).toBeTruthy();
  });

  test("Gaia Project Q&A streams Anchor -> Mechanics -> Delta via SSE and records feedback", async ({
    page,
  }) => {
    await page.goto("/games/gaia-project");

    // Activate Age of Innovation anchor in quick profile bar
    const anchorBtn = page.getByRole("button", { name: /혁신의 시대/ });
    await anchorBtn.click();

    // Move to Setup step so multi-boards are placed on the table
    await page.getByRole("button", { name: /다음/ }).click();
    const researchFocusBtn = page.getByRole("button", { name: "연구 트랙 보드", exact: true });
    await expect(researchFocusBtn).toBeVisible();
    await expect(page.getByLabel("배치된 기물 목록 및 선택 정보")).toContainText("연구 트랙 보드");

    // Manual camera focus pill zooms onto Research Board and resets to full table
    await researchFocusBtn.click();
    await expect(page.getByRole("button", { name: /초기화/ })).toBeVisible();
    await page.getByRole("button", { name: "전체 테이블" }).click();

    // Move to shared Personal Board Setup step -> verifies clean unprefixed '종족 보드' focus pill
    await page.getByRole("button", { name: /다음/ }).click();
    await expect(page.getByRole("button", { name: "종족 보드", exact: true })).toBeVisible();

    // Move through Core Concepts (3. 기본 개념) -> Round Flow (Gaia Phase) -> zooms to 2.3x
    await page.getByRole("button", { name: /다음/ }).click();
    await expect(page.getByText(/파워를 얻을 때는 1→2그릇부터/)).toBeVisible();
    await page.getByRole("button", { name: /다음/ }).click();
    await expect(page.getByText(/줌 2\.3x/)).toBeVisible();

    await page.getByRole("button", { name: /현재 슬라이드 Q&A/ }).click();
    await page.getByRole("button", { name: /테라너스 종족도 가이아 구역 파워가/ }).click();

    await expect(page.getByText(/정석 동작 \(Mechanics/)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/형식 검증 통과/)).toBeVisible();

    await page.getByRole("button", { name: "정확함" }).click();
    await expect(page.getByText(/cache_candidates/)).toBeVisible();
    await expect(page.getByRole("button", { name: "정확함" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "오답 제보" })).toBeDisabled();
  });

  test("mobile viewport has no horizontal overflow", async ({ page }, testInfo) => {
    if (!testInfo.project.name.includes("mobile")) {
      test.skip();
    }
    await page.goto("/games/gaia-project");
    await expect(page.getByRole("heading", { name: "가이아 프로젝트" })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 2,
    );
    expect(overflow).toBeFalsy();
  });

  test("PWA service worker registers and cached recipe works offline", async ({
    page,
    context,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }
    const swResp = await page.request.get("/sw.js");
    expect(swResp.status()).toBe(200);
    const manifestResp = await page.request.get("/manifest.json");
    expect(manifestResp.status()).toBe(200);

    await page.goto("/games/splendor");
    await expect(page.getByRole("heading", { name: "스플렌더" })).toBeVisible();
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
    });

    // Switch browser offline and confirm recipe & player-count switching still work via IndexedDB
    await context.setOffline(true);
    await page.getByRole("button", { name: "4인", exact: true }).click();
    await expect(page.getByRole("button", { name: /4인 보석 토큰 세팅/ })).toBeVisible();
    await page.getByRole("button", { name: "다음" }).click();
    await expect(page.getByText(/4인 풀 세팅에서는/)).toBeVisible();
    await context.setOffline(false);
  });

  test("Age of Innovation KO/EN toggle translates rules, components, and English Q&A", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    await page.goto("/games/age-of-innovation");
    await expect(page.getByRole("heading", { name: "혁신의 시대" })).toBeVisible();

    // Selecting Gaia Project in Known Games immediately renders inline comparison inside Subtitle Guide
    await page.getByRole("button", { name: /가이아 프로젝트/ }).click();
    await expect(page.getByLabel("아는 게임 기준 비교 설명")).toContainText("가이아 프로젝트");

    // Switch to 2P and verify Korean 2-player dummy step appears under Setup
    await page.getByRole("button", { name: "2인", exact: true }).click();
    await expect(page.getByRole("button", { name: /가상 세력\(더미\) 배치/ })).toBeVisible();

    // Switch language to English via KO | EN toggle -> inline comparison translates too
    await page.getByRole("button", { name: "en", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Age of Innovation" })).toBeVisible();
    await expect(page.getByLabel("Anchor game comparison")).toContainText("Gaia Project");
    await expect(
      page.getByRole("button", { name: /2-Player Only: Non-Player Faction Setup/ }),
    ).toBeVisible();

    // Navigate to Setup -> 2P Non-Player Faction step and check localized component + Q&A
    await page.getByRole("button", { name: /2-Player Only: Non-Player Faction Setup/ }).click();
    await expect(page.getByText(/unused color and place 1 Scholar/i)).toBeVisible();

    await page.getByRole("button", { name: "Ask Slide Q&A" }).click();
    await page
      .getByPlaceholder("Ask a rule question about the current slide...")
      .fill("Does the 2-player dummy faction need a City Key for Level 8?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();

    await expect(page.getByText(/Core Mechanics/)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Format Verified/)).toBeVisible();
  });

  test("User scenario: TAMSK 6-chapter walkthrough, rulebook crop view, and multi-turn Q&A", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    await page.goto("/games/age-of-innovation");
    await expect(page.getByRole("heading", { name: "혁신의 시대" })).toBeVisible();

    // 1. User selects 2P and activates Gaia Project as a known game
    await page.getByRole("button", { name: "2인", exact: true }).click();
    await page.getByRole("button", { name: /가이아 프로젝트/ }).click();
    await expect(page.getByLabel("아는 게임 기준 비교 설명")).toContainText("가이아 프로젝트");

    // 2. Verify TAMSK 6 chapters appear in order and jump to Chapter 6 (잔룰 & 게임 종료)
    await expect(page.getByText("1. 게임 개요", { exact: true })).toBeVisible();
    await expect(page.getByText("3. 기본 개념", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: /2인 전용: 가상 세력\(더미\) 최종 순위/ }).click();

    // 3. Switch canvas mode to 룰북 원본 크롭 뷰 and verify crop canvas renders
    await page.getByRole("button", { name: "룰북 원본 크롭 뷰" }).click();
    const cropCanvas = page.locator("canvas").first();
    await expect(cropCanvas).toBeVisible();
    const box = await cropCanvas.boundingBox();
    expect((box?.width ?? 0) > 200).toBeTruthy();

    // 4. Multi-turn Q&A: Turn 1 introduces dummy scoring, Turn 2 omits the subject
    await page.getByRole("button", { name: /현재 슬라이드 Q&A/ }).click();
    const input = page.getByPlaceholder("현재 슬라이드에 대해 궁금한 규칙을 물어보세요...");
    await input.fill("2인 게임에서 가상 세력 더미는 어떻게 계산하나요?");
    await page.getByRole("button", { name: "질문", exact: true }).click();
    await expect(page.getByText(/정석 동작 \(Mechanics/).first()).toBeVisible({ timeout: 15_000 });

    await input.fill("그럼 그 경우 열쇠 없이도 8레벨에 올라갈 수 있나요?");
    await page.getByRole("button", { name: "질문", exact: true }).click();
    await expect(page.getByText(/열쇠/).last()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/형식 검증 통과/).nth(1)).toBeVisible();

    // 5. Close Q&A drawer, then switch purpose mode: Real Play Setup Only -> Player Aid Summary
    await page.getByRole("button", { name: "Q&A 닫기" }).click();
    await page.getByRole("button", { name: "실제 플레이 세팅", exact: true }).click();
    await expect(page.getByText("실제 플레이 세팅 순서", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "플레이 요약표", exact: true }).click();
    await expect(page.getByLabel("플레이 요약 정리")).toBeVisible();
    await expect(page.getByText("1. 내 턴에 해야 할 일")).toBeVisible();
    await expect(page.getByText("2. 게임 목표 & 점수 원천")).toBeVisible();
    await expect(page.getByText("3. 중요 자원 수급처 · 사용처 총정리")).toBeVisible();
  });

  test("Home PDF upload entry resolves known game instantly and supports guide launch", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    await page.goto("/");
    const uploadSection = page.getByLabel("룰북 PDF 바로 업로드");
    await expect(uploadSection).toBeVisible();
    await expect(page.getByRole("button", { name: "PDF 올리고 설명 시작" })).toBeVisible();

    const minimalPdf = Buffer.from("%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n");
    await page.getByLabel("룰북 PDF 파일 선택").setInputFiles({
      name: "splendor_en.pdf",
      mimeType: "application/pdf",
      buffer: minimalPdf,
    });

    await expect(page).toHaveURL(/\/games\/splendor/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "스플렌더" })).toBeVisible();
  });

  test("Home PDF upload entry auto-resumes live calibrating progress and shows health & avg timing", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    const mockProgress = {
      stage: "running_subagent",
      message_ko: "서브에이전트 실시간 처리 중 (T42: write_file)",
      message_en: "Subagent active (T42: write_file)",
      started_at: 1795590000,
      updated_at: 1795590120,
      elapsed_seconds: 125,
      heartbeat_age_seconds: 2,
      is_alive: true,
      estimated_total_seconds: 397,
      avg_duration_seconds: 397,
      sample_count: 1,
      total_pages: 24,
      current_turn: 42,
      last_events: ["T41: tool [DONE]", "T42: write_file [ACTIVE]"],
      artifacts_ready: {
        full_text: true,
        page_pngs: true,
        som_rendered: true,
        ontology_updated: false,
        recipe_updated: false,
      },
    };
    const mockJob = {
      game_id: "mock_live_job",
      slug: "mock-live-job",
      status: "calibrating",
      title_ko: "테스트 보드게임",
      title_en: "Mock Live Game",
      recipe_version: "0.9.0-draft",
      verification_passed: false,
      verification_errors: [],
      progress: mockProgress,
    };

    await page.route("**/api/v1/rulebooks/jobs", async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify([mockJob]) });
    });
    await page.route("**/api/v1/rulebooks/jobs/mock_live_job", async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(mockJob) });
    });

    await page.goto("/");
    await expect(page.getByTestId("subagent-health-badge")).toContainText("동작 중 (LIVE)");
    await expect(page.getByRole("progressbar")).toBeVisible();
    await expect(page.getByText(/실측 평균 \(1건\): 06:37/)).toBeVisible();
    await expect(page.getByText(/T42: write_file \[ACTIVE\]/)).toBeVisible();
  });
});
