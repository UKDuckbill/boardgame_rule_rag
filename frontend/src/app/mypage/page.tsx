"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ChevronRight } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { checkRecipeExists, fetchGamesCatalog, listRulebookJobs } from "@/lib/api";
import { clearAllLocalQaRecords } from "@/lib/idb";
import type { RulebookJobStatusResponse } from "@/types/recipe";

interface LastGuideCheckpoint {
  game_id: string;
  slug: string;
  title_ko: string;
  title_en: string;
  player_count: number;
  guide_mode: string;
  step_index: number;
  total_steps: number;
  step_title: string;
}

function cleanDisplayName(rawName: string | null | undefined, isEn: boolean): string {
  const cleaned = (rawName ?? "")
    .replace(/\s*\((?:member|supporter_1|supporter_2|guest)\)\s*$/i, "")
    .trim();
  return cleaned || (isEn ? "Boardgamer" : "보드게이머");
}

function stageProgressPercent(job: RulebookJobStatusResponse): number {
  const ar = job.progress?.artifacts_ready;
  if (!ar) return job.status === "calibrating" ? 35 : 15;
  if (job.status === "calibrated") return 100;
  if (ar.recipe_updated || ar.ontology_updated) return 80;
  if (ar.som_rendered || ar.page_pngs) return 58;
  if (ar.full_text) return 35;
  return 18;
}

export default function MyPage() {
  const router = useRouter();
  const {
    locale,
    density_mode,
    setLocale,
    setDensityMode,
    player_profile,
    setPlayerProfile,
    me,
    refreshMe,
    logout,
  } = useAssistant();
  const isEn = locale === "en";
  const [jobs, setJobs] = useState<RulebookJobStatusResponse[]>([]);
  const [clearedLocal, setClearedLocal] = useState(false);
  const [lastGuide, setLastGuide] = useState<LastGuideCheckpoint | null>(null);
  const [aiInfoOpen, setAiInfoOpen] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [resumingCheck, setResumingCheck] = useState(false);

  const showToast = useCallback((msg: string) => {
    setToastMessage(msg);
  }, []);

  useEffect(() => {
    if (!toastMessage) return;
    const timer = window.setTimeout(() => setToastMessage(null), 2600);
    return () => window.clearTimeout(timer);
  }, [toastMessage]);

  const syncMyPageData = useCallback(async () => {
    const [latestJobs, catalog] = await Promise.all([listRulebookJobs(), fetchGamesCatalog()]);
    setJobs(latestJobs);
    if (catalog.length > 0) {
      try {
        const raw = window.localStorage.getItem("bg_last_guide");
        if (raw) {
          const parsed = JSON.parse(raw) as LastGuideCheckpoint;
          const exists = catalog.some(
            (g) => g.game_id === parsed.game_id || g.slug === parsed.slug,
          );
          if (!exists) {
            window.localStorage.removeItem("bg_last_guide");
            setLastGuide(null);
          }
        }
      } catch {
        // Ignore storage errors
      }
    }
  }, []);

  useEffect(() => {
    try {
      const qs = new URLSearchParams(window.location.search);
      if (qs.get("deleted") === "1") {
        window.localStorage.removeItem("bg_last_guide");
        setLastGuide(null);
        showToast(isEn ? "This rulebook has been deleted." : "이 룰북은 삭제되었어요");
      } else {
        const raw = window.localStorage.getItem("bg_last_guide");
        if (raw) {
          const parsed = JSON.parse(raw) as LastGuideCheckpoint;
          if (parsed && parsed.slug) setLastGuide(parsed);
        }
      }
    } catch {
      // Ignore corrupt local checkpoint
    }
    void syncMyPageData();

    const onFocusOrVisible = () => {
      if (document.visibilityState === "hidden") return;
      void syncMyPageData();
      void refreshMe();
    };
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);
    return () => {
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
    };
  }, [isEn, refreshMe, showToast, syncMyPageData]);

  const hasActiveJobs = jobs.some(
    (j) => j.status === "awaiting_subagent" || j.status === "calibrating",
  );
  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = window.setInterval(() => {
      void listRulebookJobs().then(setJobs);
    }, 10000);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs]);

  const handleResumeLastGuide = async () => {
    if (!lastGuide || resumingCheck) return;
    setResumingCheck(true);
    try {
      const exists = await checkRecipeExists(lastGuide.game_id);
      if (exists === false) {
        try {
          window.localStorage.removeItem("bg_last_guide");
        } catch {
          // Ignore storage errors
        }
        setLastGuide(null);
        showToast(isEn ? "This rulebook has been deleted." : "이 룰북은 삭제되었어요");
        return;
      }
      router.push(`/games/${lastGuide.slug}?skip_gate=1`);
    } finally {
      setResumingCheck(false);
    }
  };

  const masteredCount = player_profile.filter((g) => g.skill_level === "mastered").length;
  const playedCount = player_profile.filter((g) => g.skill_level === "played").length;

  const tierBadge =
    me?.tier === "supporter_2"
      ? isEn
        ? "Supporter 2 · Priority Queue · No Ads"
        : "후원 2 · 우선 처리 · 광고 없음"
      : me?.tier === "supporter_1"
        ? isEn
          ? "Supporter 1 · No Ads"
          : "후원 1 · 광고 없음"
        : me?.authenticated
          ? isEn
            ? "Member · Synced account"
            : "회원 · 계정 동기화"
          : isEn
            ? "Guest · Saved locally on this device"
            : "손님 · 이 기기 저장";
  const isSupporter = me?.tier === "supporter_1" || me?.tier === "supporter_2";

  return (
    <div className="min-h-screen bg-[#0F1012] pb-12 text-[#F4F2EE]">
      <div className="mx-auto w-full max-w-md">
        <header className="flex items-center justify-between px-2 pt-4">
          <Link
            href="/"
            aria-label={isEn ? "Back home" : "홈으로"}
            className="flex h-11 w-11 items-center justify-center rounded-full text-[#F4F2EE] hover:bg-[#17181B]"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <span className="text-[15px] font-bold">{isEn ? "My Page" : "마이페이지"}</span>
          <span className="w-11" />
        </header>

        <div className="flex flex-col gap-7 p-4">
          {/* Account Summary & Daily Quota Gauges (P1-5) */}
          <section
            aria-label={isEn ? "Account" : "계정"}
            className="flex flex-col gap-3 rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4"
          >
            <div className="flex items-center gap-3">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#2A2418] text-lg font-black text-[#F2B33D]">
                {cleanDisplayName(me?.user?.display_name, isEn).slice(0, 1).toUpperCase()}
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-base font-bold">
                  {cleanDisplayName(me?.user?.display_name, isEn)}
                </div>
                <div className="truncate text-xs text-[#A3A6AD]">{tierBadge}</div>
              </div>
              {me?.authenticated ? (
                <Link
                  href="/support"
                  className={`flex min-h-[36px] shrink-0 items-center rounded-full px-3.5 text-[13px] font-bold ${
                    isSupporter
                      ? "border border-[#3A3D44] bg-[#1E2024] text-[#E4E6EA]"
                      : "bg-[#F2B33D] text-[#1A1406]"
                  }`}
                >
                  {isSupporter
                    ? isEn
                      ? "Manage Tier"
                      : "후원 관리"
                    : isEn
                      ? "Support"
                      : "후원하기"}
                </Link>
              ) : (
                <Link
                  href="/login"
                  className="flex min-h-[36px] shrink-0 items-center rounded-full bg-[#F2B33D] px-3.5 text-[13px] font-bold text-[#1A1406]"
                >
                  {isEn ? "Sign In" : "로그인"}
                </Link>
              )}
            </div>

            {me?.authenticated ? (
              <div className="grid grid-cols-2 gap-2.5 border-t border-[#2A2C31] pt-3">
                <div className="space-y-1.5 rounded-xl bg-[#141518] p-2.5">
                  <div className="flex items-center justify-between gap-1 text-xs">
                    <span className="text-[#A3A6AD]">
                      {isEn ? "Q&A left today" : "오늘 남은 질문"}
                    </span>
                    <span
                      className={`shrink-0 font-bold ${
                        me.quota.qa_remaining === 0 ? "text-[#8B8F97]" : "text-[#F4F2EE]"
                      }`}
                    >
                      {me.quota.qa_remaining}
                      {isEn ? "" : "회"}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-[#2A2C31]">
                    <div
                      className={`h-full rounded-full ${
                        me.quota.qa_remaining === 0 ? "bg-[#55585E]" : "bg-[#F2B33D]"
                      }`}
                      style={{
                        width: `${
                          me.quota.qa_limit > 0
                            ? Math.min(
                                100,
                                Math.round((me.quota.qa_remaining / me.quota.qa_limit) * 100),
                              )
                            : 0
                        }%`,
                      }}
                    />
                  </div>
                  {me.quota.qa_remaining === 0 ? (
                    <div className="text-[11px] text-[#F08A80]">
                      {isEn ? "Limit reached today" : "오늘 횟수를 다 썼어요"}
                    </div>
                  ) : null}
                </div>
                <div className="space-y-1.5 rounded-xl bg-[#141518] p-2.5">
                  <div className="flex items-center justify-between gap-1 text-xs">
                    <span className="text-[#A3A6AD]">
                      {isEn ? "Uploads left today" : "오늘 남은 업로드"}
                    </span>
                    <span
                      className={`shrink-0 font-bold ${
                        me.quota.upload_remaining === 0 ? "text-[#8B8F97]" : "text-[#F4F2EE]"
                      }`}
                    >
                      {me.quota.upload_remaining}
                      {isEn ? "" : "권"}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-[#2A2C31]">
                    <div
                      className={`h-full rounded-full ${
                        me.quota.upload_remaining === 0 ? "bg-[#55585E]" : "bg-[#7FD1A8]"
                      }`}
                      style={{
                        width: `${
                          me.quota.upload_limit > 0
                            ? Math.min(
                                100,
                                Math.round(
                                  (me.quota.upload_remaining / me.quota.upload_limit) * 100,
                                ),
                              )
                            : 0
                        }%`,
                      }}
                    />
                  </div>
                  {me.quota.upload_remaining === 0 ? (
                    <div className="text-[11px] text-[#F08A80]">
                      {isEn ? "Limit reached today" : "오늘 횟수를 다 썼어요"}
                    </div>
                  ) : null}
                </div>
              </div>
            ) : null}
          </section>

          {/* Continue Last Guide (Canvas 05) */}
          {lastGuide ? (
            <section className="flex flex-col gap-2">
              <h2 className="text-base font-bold">{isEn ? "Continue Reading" : "이어서 보기"}</h2>
              <button
                type="button"
                disabled={resumingCheck}
                onClick={() => void handleResumeLastGuide()}
                className="flex flex-col gap-2.5 rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4 text-left hover:border-[#F2B33D] disabled:opacity-60"
              >
                <div className="flex w-full items-center justify-between gap-2">
                  <span className="truncate text-[15px] font-bold">
                    {isEn ? lastGuide.title_en : lastGuide.title_ko}
                  </span>
                  <span className="shrink-0 text-xs font-semibold text-[#F2B33D]">
                    {isEn ? "Resume ›" : "이어서 보기 ›"}
                  </span>
                </div>
                <div className="flex w-full items-center justify-between text-xs text-[#A3A6AD]">
                  <span className="truncate">
                    {isEn ? `${lastGuide.player_count}P` : `${lastGuide.player_count}인`} ·{" "}
                    {lastGuide.step_title}
                  </span>
                  <span className="shrink-0">
                    {lastGuide.step_index + 1} / {Math.max(1, lastGuide.total_steps)}
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#2A2C31]">
                  <div
                    className="h-full rounded-full bg-[#F2B33D]"
                    style={{
                      width: `${Math.min(
                        100,
                        Math.round(
                          ((lastGuide.step_index + 1) / Math.max(1, lastGuide.total_steps)) * 100,
                        ),
                      )}%`,
                    }}
                  />
                </div>
              </button>
            </section>
          ) : null}

          {/* My Uploaded Rulebooks */}
          <section className="flex flex-col gap-2.5">
            <div className="flex items-baseline justify-between">
              <h2 className="text-base font-bold">
                {isEn ? "My Rulebooks" : "내 룰북"}{" "}
                <span className="text-xs font-medium text-[#8B8F97]">
                  · {jobs.length}
                </span>
              </h2>
              <Link href="/limit-gate" className="text-xs font-semibold text-[#F2B33D]">
                {isEn ? "Daily Quotas ›" : "오늘 이용 한도 ›"}
              </Link>
            </div>
            {jobs.length === 0 ? (
              <div className="rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4 text-sm text-[#A3A6AD]">
                {isEn
                  ? "Uploaded PDF rulebook jobs will appear here."
                  : "직접 올린 룰북 PDF 작업이 여기에 표시됩니다."}
              </div>
            ) : (
              <ul className="overflow-hidden rounded-2xl border border-[#2A2C31]">
                {jobs.slice(0, 5).map((job) => {
                  const title = isEn
                    ? (job.title_en ?? job.title_ko ?? job.game_id)
                    : (job.title_ko ?? job.title_en ?? job.game_id);
                  const ready = job.status === "calibrated";
                  const etaSecs = job.progress?.estimated_total_seconds ?? 300;
                  const elapsedSecs = job.progress?.elapsed_seconds ?? 0;
                  const isDelayed = elapsedSecs > etaSecs * 2;
                  return (
                    <li
                      key={job.game_id}
                      className="border-b border-[#2A2C31] bg-[#17181B] last:border-b-0"
                    >
                      {ready ? (
                        <Link
                          href={`/games/${job.slug}`}
                          className="flex min-h-[60px] items-center gap-2.5 px-4"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-[15px]">{title}</div>
                          </div>
                          <span className="rounded-full bg-[#1A2A22] px-2.5 py-1 text-xs font-bold text-[#7FD1A8]">
                            {isEn ? "Ready" : "완성"}
                          </span>
                          <ChevronRight className="h-4 w-4 text-[#8B8F97]" />
                        </Link>
                      ) : (
                        <div className="flex min-h-[60px] items-center gap-2.5 px-4">
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-[15px]">{title}</div>
                            <div className="text-xs text-[#8B8F97]">
                              {job.verification_errors && job.verification_errors.length > 0
                                ? isEn
                                  ? "Needs retry — open Home upload"
                                  : "확인 필요 · 다시 올리기 가능"
                                : isDelayed
                                  ? isEn
                                    ? "Taking a bit longer than usual"
                                    : "예상보다 조금 오래 걸리고 있어요"
                                  : isEn
                                    ? "About 5 min · continues in background"
                                    : "보통 5분 안팎 · 닫아도 계속 생성됩니다"}
                            </div>
                          </div>
                          {job.verification_errors && job.verification_errors.length > 0 ? (
                            <Link
                              href="/"
                              className="rounded-full bg-[#2E1D1B] px-2.5 py-1 text-xs font-bold text-[#F08A80]"
                            >
                              {isEn ? "Retry ›" : "다시 올리기 ›"}
                            </Link>
                          ) : job.status === "awaiting_subagent" ? (
                            <span className="rounded-full bg-[#2A2418] px-2.5 py-1 text-xs font-bold text-[#F2B33D]">
                              {isEn ? "Preparing" : "준비 중"}
                            </span>
                          ) : (
                            <span className="rounded-full bg-[#2A2418] px-2.5 py-1 text-xs font-bold text-[#F2B33D]">
                              {isEn
                                ? `Analyzing ${stageProgressPercent(job)}%`
                                : `분석 중 ${stageProgressPercent(job)}%`}
                            </span>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
            <span className="text-xs text-[#8B8F97]">
              {isEn ? "PDF files stay only on this device." : "PDF는 이 기기에만 저장돼요"}
            </span>
          </section>

          {/* Played Games Library (06) */}
          <Link
            href="/mypage/played"
            className="flex items-center gap-3 rounded-2xl border border-[#2A2C31] bg-[#17181B] px-4 py-3.5"
          >
            <div className="min-w-0 flex-1">
              <div className="text-base font-bold">{isEn ? "Played Games" : "해본 게임"}</div>
              <div className="mt-1 text-[13px] text-[#A3A6AD]">
                {isEn
                  ? `Mastered ${masteredCount} · Played ${playedCount} — used for comparisons`
                  : `마스터 ${masteredCount} · 해봄 ${playedCount} — 설명할 때 비교에 써요`}
              </div>
            </div>
            <ChevronRight className="h-5 w-5 text-[#8B8F97]" />
          </Link>

          {/* Settings (Strictly Language & Subtitle Density ONLY — no default player count) */}
          <section className="flex flex-col gap-2.5">
            <h2 className="text-base font-bold">{isEn ? "Settings" : "설정"}</h2>
            <div className="overflow-hidden rounded-2xl border border-[#2A2C31] bg-[#17181B]">
              <div className="flex items-center justify-between border-b border-[#2A2C31] px-4 py-2">
                <span className="text-[15px]">{isEn ? "Language" : "언어"}</span>
                <div className="flex gap-1 rounded-[11px] bg-[#0F1012] p-1">
                  {(
                    [
                      ["ko", "한국어"],
                      ["en", "English"],
                    ] as const
                  ).map(([lang, label]) => (
                    <button
                      key={lang}
                      type="button"
                      aria-pressed={locale === lang}
                      onClick={() => {
                        setLocale(lang);
                        showToast(lang === "en" ? "Settings saved" : "설정이 저장됐어요");
                      }}
                      className={`min-h-[38px] min-w-[44px] rounded-lg px-2.5 text-[13px] ${
                        locale === lang
                          ? "bg-[#2A2C31] font-bold text-[#F4F2EE]"
                          : "text-[#A3A6AD]"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex items-center justify-between px-4 py-2">
                <span className="text-[15px]">{isEn ? "Default Subtitles" : "기본 자막"}</span>
                <div className="flex gap-1 rounded-[11px] bg-[#0F1012] p-1">
                  {(
                    [
                      ["dense", isEn ? "Detailed" : "상세"],
                      ["concise", isEn ? "Concise" : "간결"],
                    ] as const
                  ).map(([mode, label]) => (
                    <button
                      key={mode}
                      type="button"
                      aria-pressed={density_mode === mode}
                      onClick={() => {
                        setDensityMode(mode);
                        showToast(isEn ? "Settings saved" : "설정이 저장됐어요");
                      }}
                      className={`min-h-[38px] min-w-[44px] rounded-lg px-2.5 text-[13px] ${
                        density_mode === mode
                          ? "bg-[#2A2C31] font-bold text-[#F4F2EE]"
                          : "text-[#A3A6AD]"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <span className="text-xs text-[#8B8F97]">
              {isEn
                ? "Search always matches any language; this changes UI and guide subtitles."
                : "검색은 언어와 상관없이 돼요. 여기서는 화면과 설명 언어만 바꿔요."}
            </span>
          </section>

          {/* Other Actions */}
          <section className="flex flex-col gap-2.5">
            <h2 className="text-base font-bold">{isEn ? "More" : "기타"}</h2>
            <ul className="overflow-hidden rounded-2xl border border-[#2A2C31] bg-[#17181B]">
              <li className="border-b border-[#2A2C31]">
                <Link
                  href="/support"
                  className="flex min-h-[52px] items-center justify-between px-4 text-[15px]"
                >
                  <span>
                    {isSupporter
                      ? isEn
                        ? "Supporter Perks & Tier"
                        : "후원 관리 · 혜택 확인"
                      : isEn
                        ? "Support · Remove Ads"
                        : "후원 · 광고 없애기"}
                  </span>
                  <ChevronRight className="h-4 w-4 text-[#8B8F97]" />
                </Link>
              </li>
              <li className="border-b border-[#2A2C31]">
                <button
                  type="button"
                  onClick={() => setAiInfoOpen((v) => !v)}
                  className="flex min-h-[52px] w-full items-center justify-between px-4 text-left text-[15px]"
                >
                  <span>{isEn ? "About AI-Generated Guides" : "AI가 만든 설명에 대해"}</span>
                  <ChevronRight
                    className={`h-4 w-4 text-[#8B8F97] transition-transform ${aiInfoOpen ? "rotate-90" : ""}`}
                  />
                </button>
                {aiInfoOpen ? (
                  <p className="border-t border-[#22242A] bg-[#141518] px-4 py-3 text-xs leading-relaxed text-[#A3A6AD]">
                    {isEn
                      ? "Rule guides and Q&A answers are structured by AI with rulebook page citations. Verify exact card wording in your rulebook if unsure."
                      : "설명과 Q&A 답변은 룰북 근거를 바탕으로 AI가 구조화해 제공합니다. 불확실한 규칙이나 예외는 원문 인용 페이지와 함께 확인할 수 있습니다."}
                  </p>
                ) : null}
              </li>
              {me?.authenticated && (
                <li className="border-b border-[#2A2C31]">
                  <button
                    type="button"
                    onClick={() => void logout()}
                    className="flex min-h-[52px] w-full items-center px-4 text-left text-[15px] text-[#C9CBD0]"
                  >
                    {isEn ? "Sign Out" : "로그아웃"}
                  </button>
                </li>
              )}
              <li>
                <button
                  type="button"
                  onClick={() => {
                    void (async () => {
                      await clearAllLocalQaRecords({ preserveLocale: true });
                      setPlayerProfile([]);
                      setLastGuide(null);
                      setClearedLocal(true);
                    })();
                  }}
                  className="flex min-h-[52px] w-full items-center px-4 text-left text-[15px] text-[#F08A80]"
                >
                  {clearedLocal
                    ? isEn
                      ? "Cleared local records"
                      : "기기 기록을 지웠습니다"
                    : isEn
                      ? "Clear local device data"
                      : "기기에 저장된 기록 지우기"}
                </button>
              </li>
            </ul>
          </section>

          {me?.is_admin && (
            <Link href="/dev" className="self-center text-xs text-[#6B6F77] hover:text-[#A3A6AD]">
              {isEn ? "Developer Console" : "개발자 모드"}
            </Link>
          )}
        </div>
      </div>
      {toastMessage ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full border border-[#3A3D44] bg-[#1E2024] px-4 py-2 text-xs font-semibold text-[#F4F2EE] shadow-xl"
        >
          {toastMessage}
        </div>
      ) : null}
    </div>
  );
}
