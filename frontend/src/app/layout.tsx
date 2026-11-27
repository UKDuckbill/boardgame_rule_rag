import type { Metadata } from "next";

import { PwaRegister } from "@/components/PwaRegister";
import { AssistantProvider } from "@/context/AssistantContext";
import { GuideSessionProvider } from "@/context/GuideSessionStore";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "보드게임 온톨로지 룰·세팅 어시스턴트",
    template: "%s | 보드게임 어시스턴트",
  },
  description:
    "인원수별 6대 표준 챕터 세팅 가이드, BYOD 2D PDF 오버레이, 경험 기반 맞춤형 룰 Q&A를 제공하는 보드게임 어시스턴트",
  manifest: "/manifest.json",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="ko">
      <body className="min-h-screen bg-slate-950 text-slate-50 antialiased">
        <PwaRegister />
        <AssistantProvider>
          <GuideSessionProvider>{children}</GuideSessionProvider>
        </AssistantProvider>
      </body>
    </html>
  );
}
