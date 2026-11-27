"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Dices, X } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { getGoogleAuthStartUrl } from "@/lib/api";
import { t } from "@/lib/messages";

export default function LoginPage() {
  const router = useRouter();
  const { locale, tiers, devLoginAs, resetAllQaState } = useAssistant();
  const isEn = locale === "en";
  const [devErr, setDevErr] = useState<string | null>(null);
  const [devResetStatus, setDevResetStatus] = useState<string | null>(null);
  const [isLocalHost, setIsLocalHost] = useState(false);
  const [googleAuthUrl, setGoogleAuthUrl] = useState<string>("#");

  React.useEffect(() => {
    setIsLocalHost(
      window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1",
    );
    setGoogleAuthUrl(getGoogleAuthStartUrl());
  }, []);

  const memberTier = tiers.find((item) => item.tier === "member");
  const memberQaCount = memberTier ? memberTier.qa_limit : "—";
  const memberUploadCount = memberTier ? memberTier.upload_limit : "—";

  const rows = [
    [isEn ? "Game search & full guides" : "게임 검색 · 전체 설명", "✓", "✓"],
    [isEn ? "Instant cached answers" : "이미 있는 답 보기", "✓", "✓"],
    [
      isEn ? "Ask new AI questions" : "새 질문하기",
      "—",
      t(locale, "account.dailyCount", { count: memberQaCount }),
    ],
    [
      isEn ? "Upload new PDF rulebooks" : "룰북 올려서 설명 만들기",
      "—",
      t(locale, "account.dailyBookCount", { count: memberUploadCount }),
    ],
    [isEn ? "Sync played games across devices" : "기기를 바꿔도 기록 유지", "—", "✓"],
  ];

  const handleDevTier = async (tier: "member" | "supporter_1" | "supporter_2") => {
    setDevErr(null);
    try {
      await devLoginAs(tier);
      router.push("/mypage");
    } catch (err) {
      setDevErr(err instanceof Error ? err.message : "Dev login failed");
    }
  };

  return (
    <div className="min-h-screen bg-[#0F1012] text-[#F4F2EE]">
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col">
        <header className="px-2 pt-4">
          <Link
            href="/"
            aria-label={isEn ? "Close" : "닫기"}
            className="flex h-11 w-11 items-center justify-center rounded-full text-[#C9CBD0]"
          >
            <X className="h-5 w-5" />
          </Link>
        </header>

        <div className="flex flex-col gap-2.5 px-6 pt-6">
          <span className="flex h-13 w-13 items-center justify-center rounded-[14px] bg-[#2A2418] text-[#F2B33D]">
            <Dices className="h-7 w-7" />
          </span>
          <h1 className="mt-2 text-[26px] font-black leading-[1.35] tracking-[-0.02em]">
            {isEn ? (
              <>
                Sign in to unlock
                <br />
                more features
              </>
            ) : (
              <>
                로그인하면
                <br />
                이런 걸 더 할 수 있어요
              </>
            )}
          </h1>
        </div>

        <section className="mx-4 mt-6 overflow-hidden rounded-2xl border border-[#2A2C31]">
          <div className="grid grid-cols-[minmax(0,1fr)_64px_76px] bg-[#17181B] px-3.5 py-2.5 text-xs text-[#8B8F97]">
            <span />
            <span className="text-center">{isEn ? "Guest" : "손님"}</span>
            <span className="text-center font-bold text-[#F2B33D]">
              {isEn ? "Member" : "회원"}
            </span>
          </div>
          {rows.map(([label, guest, member]) => (
            <div
              key={label}
              className="grid min-h-[46px] grid-cols-[minmax(0,1fr)_64px_76px] items-center border-t border-[#22242A] px-3.5 text-sm"
            >
              <span>{label}</span>
              <span
                className={`text-center ${guest === "✓" ? "text-[#C9CBD0]" : "text-[#55585E]"}`}
              >
                {guest}
              </span>
              <span className="text-center font-bold text-[#F2B33D]">{member}</span>
            </div>
          ))}
        </section>

        {isLocalHost && (
          <div className="mx-4 mt-4 rounded-xl border border-dashed border-[#3A3D44] p-3">
            <div className="mb-2 text-[11px] font-semibold text-[#8B8F97]">
              로컬 개발용 즉시 로그인 (APP_ENV=local/test 전용)
            </div>
            <div className="flex flex-wrap gap-2">
              {(["member", "supporter_1", "supporter_2"] as const).map((tier) => (
                <button
                  key={tier}
                  type="button"
                  onClick={() => void handleDevTier(tier)}
                  className="min-h-[36px] rounded-lg border border-[#2A2C31] bg-[#17181B] px-3 text-xs font-semibold text-[#C9CBD0] hover:border-[#F2B33D]"
                >
                  {tier}
                </button>
              ))}
              <button
                type="button"
                onClick={() => {
                  setDevErr(null);
                  setDevResetStatus(null);
                  void resetAllQaState()
                    .then(() => setDevResetStatus("세션·업로드·본 기록 초기화 완료"))
                    .catch((err) =>
                      setDevErr(err instanceof Error ? err.message : "QA reset failed"),
                    );
                }}
                className="min-h-[36px] rounded-lg border border-rose-500/40 bg-[#2A191A] px-3 text-xs font-semibold text-rose-200 hover:bg-rose-950"
              >
                QA 전체 초기화
              </button>
            </div>
            {devResetStatus ? (
              <p className="mt-1.5 text-xs text-[#7FD1A8]">{devResetStatus}</p>
            ) : null}
            {devErr ? <p className="mt-1.5 text-xs text-[#F08A80]">{devErr}</p> : null}
          </div>
        )}

        <div className="flex-1" />
        <footer className="flex flex-col gap-2.5 px-4 pb-7 pt-4">
          <a
            href={googleAuthUrl}
            className="flex h-14 items-center justify-center gap-2.5 rounded-2xl bg-white text-base font-bold text-[#1F1F1F]"
          >
            <span className="flex h-5 w-5 items-center justify-center rounded-full border-2 border-[#1F1F1F] text-xs font-black">
              G
            </span>
            {isEn ? "Continue with Google" : "Google로 계속하기"}
          </a>
          <Link
            href="/"
            className="flex h-12 items-center justify-center text-sm text-[#C9CBD0]"
          >
            {isEn ? "Browse without signing in" : "로그인 없이 둘러보기"}
          </Link>
        </footer>
      </div>
    </div>
  );
}
