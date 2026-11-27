"use client";

import React, { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { t } from "@/lib/messages";

function LimitGateContent() {
  const { locale, me, tiers } = useAssistant();
  const searchParams = useSearchParams();
  const kind = searchParams.get("kind") === "upload" ? "upload" : "qa";
  const isEn = locale === "en";

  const tier = me?.tier ?? "guest";
  const qaUsed = me?.quota.qa_used ?? 0;
  const qaLimit = me?.quota.qa_limit ?? 0;
  const uploadUsed = me?.quota.upload_used ?? 0;
  const uploadLimit = me?.quota.upload_limit ?? 0;

  const memberQa = tiers.find((item) => item.tier === "member")?.qa_limit ?? "—";
  const s1Qa = tiers.find((item) => item.tier === "supporter_1")?.qa_limit ?? "—";
  const s2Qa = tiers.find((item) => item.tier === "supporter_2")?.qa_limit ?? "—";
  const s2Upload = tiers.find((item) => item.tier === "supporter_2")?.upload_limit ?? "—";

  const isGuest = tier === "guest";
  const activeLimit = kind === "upload" ? uploadLimit : qaLimit;
  const activeUsed = kind === "upload" ? uploadUsed : qaUsed;
  const activeUnit = kind === "upload" ? (isEn ? "" : "권") : isEn ? "" : "회";

  const title = isGuest
    ? kind === "upload"
      ? isEn
        ? "Sign in to upload PDF rulebooks"
        : "룰북 PDF 올리기는 로그인하면 할 수 있어요"
      : isEn
        ? "Sign in to ask new AI questions"
        : "새 질문은 로그인하면 할 수 있어요"
    : kind === "upload"
      ? isEn
        ? `Today's ${uploadLimit} upload limit reached`
        : `오늘 룰북 업로드 ${uploadLimit}권을 모두 사용했습니다`
      : t(locale, "account.limitGateExhaustedTitle", { limit: qaLimit });

  const body = isGuest
    ? t(locale, "account.limitGateGuestBody", { memberQa, supporterMaxQa: s2Qa })
    : tier === "supporter_2"
      ? isEn
        ? "Previously generated guides and cached questions remain accessible."
        : "이미 만들어진 가이드와 캐시된 질문 답변은 지금도 계속 볼 수 있어요."
      : kind === "upload"
        ? isEn
          ? `Supporter 2 allows up to ${s2Upload} PDF uploads per day with priority processing and no ads.`
          : `후원 시 광고 없이 하루 ${s2Upload}권까지 우선 처리로 룰북을 올릴 수 있습니다.`
        : t(locale, "account.limitGateUpgradeBody", { s1Qa, s2Qa });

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

        {/* Single-screen gate showing strictly the exceeded kind (qa or upload) */}
        <section
          role="dialog"
          aria-modal="true"
          className="flex flex-col gap-3.5 rounded-t-[22px] border-t border-[#2A2C31] bg-[#17181B] px-5 pb-8 pt-6"
        >
          <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#2A2418] text-lg font-black text-[#F2B33D]">
            {isGuest ? "?" : String(activeLimit)}
          </span>
          <div className="space-y-1.5">
            <h1 className="text-xl font-black leading-snug">{title}</h1>
            <p className="text-sm leading-relaxed text-[#A3A6AD]">{body}</p>
          </div>

          {!isGuest && (
            <div className="space-y-2 rounded-xl border border-[#2A2C31] bg-[#141518] p-3">
              <div className="flex justify-between text-xs text-[#C9CBD0]">
                <span>
                  {kind === "upload"
                    ? isEn
                      ? "Uploads today"
                      : "오늘 업로드"
                    : isEn
                      ? "Q&A today"
                      : "오늘 새 질문"}
                </span>
                <span className="font-bold text-[#F4F2EE]">
                  {activeUsed} / {activeLimit}
                  {activeUnit}
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-[#2A2C31]">
                <div
                  className="h-full bg-[#F08A80]"
                  style={{
                    width: `${activeLimit > 0 ? Math.min(100, (activeUsed / activeLimit) * 100) : 0}%`,
                  }}
                />
              </div>
              <div className="text-right text-[11px] text-[#8B8F97]">
                {isEn ? "Resets midnight KST" : "한국 시간 자정에 초기화"}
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
            {isEn ? "Close" : "다음에 할게요"}
          </Link>
        </section>
      </div>
    </div>
  );
}

export default function LimitGatePage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#0F1012]" />}>
      <LimitGateContent />
    </Suspense>
  );
}
