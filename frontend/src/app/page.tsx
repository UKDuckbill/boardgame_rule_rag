import { Sparkles } from "lucide-react";

import { CatalogBrowser } from "@/components/CatalogBrowser";
import { loadAllGamesServer } from "@/lib/server-recipes";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const games = await loadAllGamesServer();

  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <header className="mb-8 rounded-3xl border border-slate-800 bg-gradient-to-br from-slate-900 via-slate-950 to-amber-950/25 p-6 sm:p-8 shadow-2xl">
        <div className="inline-flex items-center gap-2 rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-xs text-amber-300">
          <Sparkles className="h-3.5 w-3.5" />
          Hybrid GraphRAG · Tabletop 2D 세팅 · 자막형 6대 챕터 가이드
        </div>
        <h1 className="mt-4 text-2xl font-bold tracking-tight text-slate-50 sm:text-4xl">
          보드게임 룰·세팅 어시스턴트
        </h1>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-300">
          인원수를 선택하면 테이블탑 매트 위에서 보드와 기물이 단계별로 펼쳐집니다. 자막 밀도를
          조절하며 룰을 익히고, 막히는 잔룰은 현재 슬라이드 컨텍스트와 함께 실시간 Q&amp;A로 바로
          해결하세요.
        </p>
      </header>

      <CatalogBrowser games={games} />
    </main>
  );
}
