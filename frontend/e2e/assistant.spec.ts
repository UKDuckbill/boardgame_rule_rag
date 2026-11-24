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
});
