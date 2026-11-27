import { MyPlayedClient } from "@/components/MyPlayedClient";
import { loadAllGamesServer } from "@/lib/server-recipes";

export const dynamic = "force-dynamic";

export default async function MyPlayedPage() {
  const games = await loadAllGamesServer();
  return <MyPlayedClient games={games} />;
}
