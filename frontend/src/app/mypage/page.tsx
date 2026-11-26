"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ChevronRight } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { listRulebookJobs } from "@/lib/api";
import type { RulebookJobStatusResponse } from "@/types/recipe";

export default function MyPage() {
  const {
    locale,
    density_mode,
    setLocale,
    setDensityMode,
    player_profile,
    setPlayerProfile,
    me,
    logout,
  } = useAssistant();
  const isEn = locale === "en";
  const [jobs, setJobs] = useState<RulebookJobStatusResponse[]>([]);
  const [clearedLocal, setClearedLocal] = useState(false);
  const [isLocalHost, setIsLocalHost] = useState(false);

  useEffect(() => {
    setIsLocalHost(
      window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1",
    );
    void listRulebookJobs().then(setJobs);
  }, []);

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
            ? `Member · Q&A ${me.quota.qa_remaining}/${me.quota.qa_limit} left`
            : `회원 · 오늘 질문 ${me.quota.qa_remaining}/${me.quota.qa_limit}회 남음`
          : isEn
            ? "Guest · Saved locally on this device"
            : "손님 · 이 기기에 저장된 기록";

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
          {/* Account Summary */}
          <section
            aria-label={isEn ? "Account" : "계정"}
            className="flex items-center gap-3 rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4"
          >
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#2A2418] text-lg font-black text-[#F2B33D]">
              {(me?.user?.display_name ?? (isEn ? "G" : "보")).slice(0, 1).toUpperCase()}
            </span>
            <div className="min-w-0 flex-1">
              <div className="truncate text-base font-bold">
                {me?.user?.display_name ?? (isEn ? "Boardgamer" : "보드게이머")}
              </div>
              <div className="truncate text-xs text-[#A3A6AD]">{tierBadge}</div>
            </div>
            {me?.authenticated ? (
              <Link
                href="/support"
                className="flex min-h-[36px] shrink-0 items-center rounded-full bg-[#F2B33D] px-3.5 text-[13px] font-bold text-[#1A1406]"
              >
                {isEn ? "Support" : "후원하기"}
              </Link>
            ) : (
              <Link
                href="/login"
                className="flex min-h-[36px] shrink-0 items-center rounded-full bg-[#F2B33D] px-3.5 text-[13px] font-bold text-[#1A1406]"
              >
                {isEn ? "Sign In" : "로그인"}
              </Link>
            )}
          </section>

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
                {isEn ? "Daily Quotas" : "오늘 이용 한도"}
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
                  const title = isEn ? job.title_en ?? job.game_id : job.title_ko ?? job.game_id;
                  const ready = job.status === "calibrated";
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
                              {job.queue_position
                                ? `대기열 ${job.queue_position}번째 · 약 ${job.estimated_wait_minutes ?? job.queue_position * 5}분`
                                : isEn
                                  ? "About 5 min · continues in background"
                                  : "보통 5분 안팎 · 닫아도 계속 만들어요"}
                            </div>
                          </div>
                          <span className="rounded-full bg-[#2A2418] px-2.5 py-1 text-xs font-bold text-[#F2B33D]">
                            {isEn ? "Building" : "만드는 중"}
                          </span>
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
                      onClick={() => setLocale(lang)}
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
                      onClick={() => setDensityMode(mode)}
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
                  className="flex min-h-[52px] items-center px-4 text-[15px]"
                >
                  {isEn ? "Support · Remove Ads" : "후원 · 광고 없애기"}
                </Link>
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
                    setPlayerProfile([]);
                    setClearedLocal(true);
                  }}
                  className="flex min-h-[52px] w-full items-center px-4 text-left text-[15px] text-[#F08A80]"
                >
                  {clearedLocal
                    ? isEn
                      ? "Cleared local records"
                      : "기기 기록을 지웠어요"
                    : isEn
                      ? "Clear local device data"
                      : "기기에 저장된 기록 지우기"}
                </button>
              </li>
            </ul>
          </section>

          {(me?.is_admin || isLocalHost) && (
            <Link href="/dev" className="self-center text-xs text-[#6B6F77] hover:text-[#A3A6AD]">
              {isEn ? "Developer Console" : "개발자 모드"}
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}
