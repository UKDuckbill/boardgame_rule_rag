"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Check } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";

const PLANS = [
  {
    id: "supporter_1" as const,
    titleKo: "후원 1",
    titleEn: "Supporter 1",
    priceKo: "월 1,900원",
    priceEn: "$1.99 / mo",
    descKo: "배너 없이, 질문을 넉넉하게",
    descEn: "Ad-free with generous daily Q&A",
    perksKo: [
      "배너 · 룰북 열 때 광고가 사라져요",
      "새 질문 하루 25회",
      "룰북 올리기 하루 5회",
      "마이페이지에 후원자 표시",
    ],
    perksEn: [
      "Removes banner & pre-roll ads",
      "25 new Q&As per day",
      "5 rulebook uploads per day",
      "Supporter badge in My Page",
    ],
  },
  {
    id: "supporter_2" as const,
    titleKo: "후원 2",
    titleEn: "Supporter 2",
    priceKo: "월 3,900원",
    priceEn: "$3.99 / mo",
    descKo: "자주 하는 모임이라면",
    descEn: "Built for frequent game nights",
    perksKo: [
      "배너 · 룰북 열 때 광고가 사라져요",
      "새 질문 하루 40회",
      "룰북 올리기 하루 10회 · 우선 처리",
      "마이페이지에 후원자 표시",
    ],
    perksEn: [
      "Removes banner & pre-roll ads",
      "40 new Q&As per day",
      "10 rulebook uploads per day · Priority queue",
      "Supporter badge in My Page",
    ],
  },
];

export default function SupportPage() {
  const { locale, devLoginAs } = useAssistant();
  const isEn = locale === "en";
  const [selectedPlan, setSelectedPlan] = useState<"supporter_1" | "supporter_2">("supporter_1");
  const [notice, setNotice] = useState<string | null>(null);
  const [isLocalHost, setIsLocalHost] = useState(false);

  React.useEffect(() => {
    setIsLocalHost(
      window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1",
    );
  }, []);

  const cur = PLANS.find((p) => p.id === selectedPlan) ?? PLANS[0];

  const handleSubscribe = async () => {
    if (isLocalHost) {
      await devLoginAs(cur.id, isEn ? cur.titleEn : cur.titleKo);
      setNotice(
        isEn
          ? `Switched local test session to ${cur.titleEn}.`
          : `로컬 테스트 계정이 ${cur.titleKo} 등급으로 적용되었습니다.`,
      );
      return;
    }
    setNotice(
      isEn
        ? "Payment checkout integration will open shortly."
        : "결제 웹훅 연동이 준비 중입니다. 곧 오픈됩니다.",
    );
  };

  return (
    <div className="min-h-screen bg-[#0F1012] text-[#F4F2EE]">
      <div className="mx-auto flex min-h-screen w-full max-w-md flex-col">
        <header className="flex items-center justify-between px-2 pt-4">
          <Link
            href="/mypage"
            aria-label={isEn ? "Back" : "뒤로"}
            className="flex h-11 w-11 items-center justify-center rounded-full text-[#F4F2EE]"
          >
            <ArrowLeft className="h-5 w-5" />
          </Link>
          <span className="text-[15px] font-bold">{isEn ? "Support" : "후원하기"}</span>
          <span className="w-11" />
        </header>

        <div className="space-y-2.5 px-5 pt-6">
          <h1 className="text-[26px] font-black leading-[1.35] tracking-[-0.02em]">
            {isEn ? "Buy the developer a coffee" : "개발자에게 한잔의 커피를"}
          </h1>
          <p className="text-sm leading-relaxed text-[#A3A6AD]">
            {isEn
              ? "AI tokens cost money when turning rulebooks into visual guides and answering new questions."
              : "룰북 한 권을 설명으로 바꾸는 데 AI 사용료가 들어요."}
          </p>
        </div>

        <div className="flex flex-col gap-2.5 px-4 pt-6">
          {PLANS.map((plan) => {
            const active = plan.id === selectedPlan;
            return (
              <button
                key={plan.id}
                type="button"
                aria-pressed={active}
                onClick={() => setSelectedPlan(plan.id)}
                className={`flex min-h-[72px] w-full flex-col items-start gap-1 rounded-2xl border p-4 text-left ${
                  active ? "border-[#F2B33D] bg-[#2A2418]" : "border-[#2A2C31] bg-[#17181B]"
                }`}
              >
                <div className="flex w-full items-center justify-between text-base">
                  <span className="font-bold">{isEn ? plan.titleEn : plan.titleKo}</span>
                  <span className="font-black text-[#F2B33D]">
                    {isEn ? plan.priceEn : plan.priceKo}
                  </span>
                </div>
                <span className="text-[13px] text-[#A3A6AD]">
                  {isEn ? plan.descEn : plan.descKo}
                </span>
              </button>
            );
          })}
        </div>

        <section className="mx-4 mt-5 flex flex-col gap-2.5 rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4">
          <span className="text-sm font-bold">
            {isEn ? `${cur.titleEn} Benefits` : `${cur.titleKo} 혜택`}
          </span>
          <ul className="flex flex-col gap-2 text-sm text-[#DADCE0]">
            {(isEn ? cur.perksEn : cur.perksKo).map((perk) => (
              <li key={perk} className="flex items-center gap-2">
                <Check className="h-4 w-4 shrink-0 text-[#7FD1A8]" />
                <span>{perk}</span>
              </li>
            ))}
          </ul>
          <span className="text-xs text-[#8B8F97]">
            {isEn
              ? "Only cache-miss questions count toward daily limits. Existing PDFs never deduct uploads."
              : "질문 횟수는 새로 답을 만드는 질문만 세요. 이미 있는 게임을 올리면 업로드 횟수에서 빼지 않아요."}
          </span>
        </section>

        {notice ? (
          <div className="mx-4 mt-3 rounded-xl bg-[#1A2A22] px-3.5 py-2.5 text-xs text-[#7FD1A8]">
            {notice}
          </div>
        ) : null}

        <div className="flex-1" />
        <footer className="flex flex-col gap-2.5 px-4 pb-6 pt-4">
          <button
            type="button"
            onClick={() => void handleSubscribe()}
            className="flex h-14 items-center justify-center rounded-2xl bg-[#F2B33D] text-base font-bold text-[#1A1406]"
          >
            {isEn
              ? `Start ${cur.titleEn} · ${cur.priceEn}`
              : `${cur.titleKo} 시작하기 · ${cur.priceKo}`}
          </button>
          <Link href="/mypage" className="py-2 text-center text-[13px] text-[#A3A6AD]">
            {isEn ? "Maybe later" : "다음에 할게요"}
          </Link>
        </footer>
      </div>
    </div>
  );
}
