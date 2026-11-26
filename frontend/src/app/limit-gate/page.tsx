"use client";

import React from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";

export default function LimitGatePage() {
  const { locale, me } = useAssistant();
  const isEn = locale === "en";

  const tier = me?.tier ?? "guest";
  const qaUsed = me?.quota.qa_used ?? 0;
  const qaLimit = me?.quota.qa_limit ?? 0;
  const uploadUsed = me?.quota.upload_used ?? 0;
  const uploadLimit = me?.quota.upload_limit ?? 0;

  const isGuest = tier === "guest";
  const title = isGuest
    ? isEn
      ? "Sign in to ask new AI questions"
      : "새 질문은 로그인하면 할 수 있어요"
    : isEn
      ? `Today's ${qaLimit} Q&As reached`
      : `오늘 질문 ${qaLimit}회를 다 썼어요`;

  const body = isGuest
    ? isEn
      ? "Signed-in members get 5 new AI questions per day (up to 40 for Supporters). Cached FAQs remain free."
      : "로그인하면 하루 5번까지 새 질문을 할 수 있어요. 다른 사람이 똑같이 물어본 질문은 지금도 바로 볼 수 있어요."
    : tier === "supporter_2"
      ? isEn
        ? "Resets at midnight KST. Previously answered cached questions remain accessible."
        : "한국 시간 자정에 다시 채워져요. 이미 캐시된 질문 답변은 지금도 계속 볼 수 있어요."
      : isEn
        ? "Resets at midnight KST. Upgrading to Supporter removes ads and increases daily allowance up to 40."
        : "자정에 다시 채워져요. 후원하면 광고 없이 하루 25회(후원 2는 40회)까지 물어볼 수 있어요.";

  return (
    <div className="min-h-screen bg-[#0F1012] text-[#F4F2EE]">
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col">
        <header className="flex items-center px-2 pt-4">
          <Link
            href="/"
            aria-label={isEn ? "Back" : "뒤로"}
            className="flex h-11 w-11 items-center justify-center rounded-full text-[#F4F2EE]"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
        </header>

        <div className="flex-1" />

        {/* Single-screen gate without synthetic preview tabs */}
        <section
          role="dialog"
          aria-modal="true"
          className="flex flex-col gap-3.5 rounded-t-[22px] border-t border-[#2A2C31] bg-[#17181B] px-5 pb-8 pt-6"
        >
          <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#2A2418] text-lg font-black text-[#F2B33D]">
            {isGuest ? "?" : String(qaLimit)}
          </span>
          <div className="space-y-1.5">
            <h1 className="text-xl font-black leading-snug">{title}</h1>
            <p className="text-sm leading-relaxed text-[#A3A6AD]">{body}</p>
          </div>

          {!isGuest && (
            <div className="space-y-2 rounded-xl border border-[#2A2C31] bg-[#141518] p-3">
              <div className="flex justify-between text-xs text-[#C9CBD0]">
                <span>{isEn ? "Q&A today" : "오늘 새 질문"}</span>
                <span>
                  {qaUsed} / {qaLimit}
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-[#2A2C31]">
                <div
                  className="h-full bg-[#F08A80]"
                  style={{
                    width: `${qaLimit > 0 ? Math.min(100, (qaUsed / qaLimit) * 100) : 0}%`,
                  }}
                />
              </div>
              <div className="flex justify-between text-xs text-[#8B8F97]">
                <span>
                  {isEn ? "Uploads today" : "오늘 업로드"}: {uploadUsed} / {uploadLimit}
                </span>
                <span>{isEn ? "Resets midnight KST" : "한국 시간 자정에 초기화"}</span>
              </div>
            </div>
          )}

          <Link
            href={isGuest ? "/login" : "/support"}
            className="flex h-[54px] items-center justify-center rounded-2xl bg-[#F2B33D] text-base font-bold text-[#1A1406]"
          >
            {isGuest
              ? isEn
                ? "Sign in with Google"
                : "Google로 로그인"
              : isEn
                ? "View Support Plans"
                : "후원 알아보기"}
          </Link>
          <Link
            href="/"
            className="flex h-10 items-center justify-center text-sm text-[#A3A6AD]"
          >
            {isEn ? "Back to Search" : "검색으로 돌아가기"}
          </Link>
        </section>
      </div>
    </div>
  );
}
