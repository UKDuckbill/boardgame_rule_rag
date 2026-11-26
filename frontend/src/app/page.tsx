import { CatalogBrowser } from "@/components/CatalogBrowser";
import { HomeHero } from "@/components/HomeHero";
import { RulebookUploadEntry } from "@/components/RulebookUploadEntry";
import { loadAllGamesServer } from "@/lib/server-recipes";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const games = await loadAllGamesServer();

  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <HomeHero />

      <RulebookUploadEntry />

      <CatalogBrowser games={games} />
    </main>
  );
}
