import { SearchFirstHome } from "@/components/SearchFirstHome";
import { loadAllGamesServer } from "@/lib/server-recipes";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const games = await loadAllGamesServer();
  return <SearchFirstHome games={games} />;
}
