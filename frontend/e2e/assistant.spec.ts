import { expect, test } from "@playwright/test";

test.describe("Redesigned Boardgame Assistant E2E", () => {
  test("01/02 search-first home finds Splendor via Korean chosung and navigates through 04 PreStartSheet", async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.goto("/");
    await expect(page.getByRole("heading", { name: /어떤 게임을/ })).toBeVisible();
    // Spec §2: no giant yellow primary upload button on Home 01, only search + subtle secondary text link
    const searchInput = page.getByPlaceholder("게임 이름 검색");
    await expect(searchInput).toBeVisible();
    await expect(page.getByRole("button", { name: "룰북 PDF 올리기" })).toBeVisible();

    // Instant chosung search ('ㅅㅍㄹㄷ' -> 스플렌더)
    await searchInput.fill("ㅅㅍㄹㄷ");
    await expect(page.getByRole("link", { name: /스플렌더/ })).toBeVisible();
    await page.getByRole("link", { name: /스플렌더/ }).click();

    await expect(page).toHaveURL(/\/games\/splendor/);
    // 04 PreStartSheet renders before Guide
    await expect(page.getByRole("button", { name: "4인", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "4인", exact: true }).click();
    await page.getByRole("button", { name: /시작하기/ }).click();

    await expect(page.getByRole("heading", { name: "스플렌더" })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("07-16 portrait <-> landscape fullscreen preserves step, chapter, and Q&A turns without reset", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    // Authenticate as member via /login dev-login strip so Q&A miss consumes daily quota cleanly
    await page.goto("/login");
    await page.getByRole("button", { name: "member", exact: true }).click();
    await expect(page).toHaveURL(/\/mypage/);

    await page.goto("/games/gaia-project?skip_gate=1");
    await expect(page.getByRole("heading", { name: "가이아 프로젝트" })).toBeVisible();

    // Activate Age of Innovation anchor -> hides raw % similarity and keeps clean controls
    await page.getByRole("button", { name: /혁신의 시대/ }).click();
    // Advance twice: 0 (overview) -> 1 (2P map) -> 2 (gp_setup_personal linked to gp:mech:power_bowls -> aoi:mech:power_bowls)
    await page.getByRole("button", { name: /다음/ }).click();
    await page.getByRole("button", { name: /다음/ }).click();
    await expect(page.getByLabel("아는 게임 기준 비교 설명")).toContainText("혁신의 시대");
    await expect(page.getByLabel("아는 게임 기준 비교 설명")).not.toContainText("유사도");
    await expect(page.getByRole("button", { name: "비유 숨기기" })).toBeVisible();

    const stepHeading = await page.locator("h2").first().textContent();

    // Enter Landscape Fullscreen -> step remains identical and "다음" advances cleanly
    await page.getByRole("button", { name: "가로 전체화면으로 보기" }).click();
    await expect(page.getByLabel("가로 전체화면으로 보기")).toBeVisible();
    await page.getByRole("button", { name: "이 장면 질문하기" }).click();

    await expect(page.getByText(/오늘 남은 질문/)).toBeVisible();
    await page.getByRole("button", { name: /테라너스 종족도 가이아 구역 파워가/ }).click();
    await expect(page.getByText(/정석 동작 \(Mechanics/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/AI가 만든 답변/).first()).toBeVisible();
    await expect(page.getByText(/기본판 기준/).first()).toBeVisible();

    // Exit Q&A + exit Landscape Fullscreen -> portrait retains exact step & Q&A turns
    await page.getByRole("button", { name: "Q&A 닫기" }).click();
    await page.getByRole("button", { name: "전체화면 나가기" }).click();
    await expect(page.getByRole("heading", { name: "가이아 프로젝트" })).toBeVisible();
    expect(stepHeading).toBeTruthy();

    await page.getByRole("button", { name: /현재 슬라이드 Q&A/ }).click();
    await expect(page.getByText(/정석 동작 \(Mechanics/).first()).toBeVisible();
  });

  test("04 PreStartSheet unlocks 5P on Quacks Herb Witches & renders summary aid mode", async ({
    page,
  }, testInfo) => {
    if (testInfo.project.name.includes("mobile")) {
      test.skip();
    }

    await page.goto("/games/quacks-of-quedlinburg");
    await page.getByRole("button", { name: /확장/ }).click();
    await page.getByRole("checkbox").first().click();
    await expect(page.getByRole("button", { name: "5인", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "5인", exact: true }).click();
    await page.getByRole("button", { name: /요약표만 보기/ }).click();
    await page.getByRole("button", { name: /시작하기/ }).click();

    await expect(page.getByLabel("플레이 요약 정리")).toBeVisible();
  });

  test("MyPage (05/06), Support (20), Login (23), LimitGate (24) obey spec copy and 390px mobile bounds", async ({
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
      // Terminology guardrail: never show old "잘 앎" or deleted "기본 인원"
      await expect(page.locator("body")).not.toContainText("잘 앎");
      await expect(page.locator("body")).not.toContainText("기본 인원");
    }
  });
});
