import { promises as fs } from "fs";
import path from "path";

import type { GameRecipe, GameSummary } from "@/types/recipe";

function getServerApiBase(): string {
  return (
    process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
  );
}

function getLocalRecipesDir(): string {
  return path.resolve(process.cwd(), "..", "data", "recipes");
}

function getLocalUploadsDir(): string {
  return path.resolve(process.cwd(), "..", "data", "queue", "uploads");
}

async function loadLocalCalibratedUploads(): Promise<GameRecipe[]> {
  const uploadsDir = getLocalUploadsDir();
  try {
    const dirs = await fs.readdir(uploadsDir, { withFileTypes: true });
    const loaded: GameRecipe[] = [];
    for (const entry of dirs) {
      if (!entry.isDirectory()) continue;
      const jobDir = path.join(uploadsDir, entry.name);
      const jobPath = path.join(jobDir, `${entry.name}.job.json`);
      const solvedPath = path.join(jobDir, `${entry.name}.stage5_recipe_solved.json`);
      try {
        const jobRaw = await fs.readFile(jobPath, "utf-8");
        const jobMeta = JSON.parse(jobRaw) as { status?: string };
        if (jobMeta.status !== "calibrated") continue;
        const solvedRaw = await fs.readFile(solvedPath, "utf-8");
        loaded.push(hydrateRecipeDefaults(JSON.parse(solvedRaw) as GameRecipe));
      } catch {
        // Ignore uncalibrated or malformed upload folders
      }
    }
    return loaded;
  } catch {
    return [];
  }
}

function hydrateRecipeDefaults(raw: GameRecipe): GameRecipe {
  return {
    ...raw,
    recipe_version: raw.recipe_version ?? "1.0",
    chapters: raw.chapters.map((chapter) => ({
      ...chapter,
      steps: chapter.steps.map((step) => ({
        ...step,
        linked_node_ids: step.linked_node_ids ?? [],
        overlay_refs: step.overlay_refs ?? [],
        action_arrows: step.action_arrows ?? [],
      })),
    })),
  };
}

function toSummary(recipe: GameRecipe): GameSummary {
  return {
    game_id: recipe.game_id,
    slug: recipe.slug,
    title_ko: recipe.title_ko,
    title_en: recipe.title_en,
    bgg_id: recipe.bgg_id,
    wikidata_qid: recipe.wikidata_qid,
    supported_player_counts: recipe.supported_player_counts,
    weight: recipe.weight,
    canonical_mechanics: recipe.canonical_mechanics,
    tagline_ko: recipe.tagline_ko,
  };
}

export async function loadAllGamesServer(): Promise<GameSummary[]> {
  try {
    const res = await fetch(`${getServerApiBase()}/api/v1/games`, {
      cache: "no-store",
      signal: AbortSignal.timeout(1500),
    });
    if (res.ok) {
      return (await res.json()) as GameSummary[];
    }
  } catch {
    // Fall back to curated local JSON files when FastAPI isn't started during SSR/build
  }

  const recipesDir = getLocalRecipesDir();
  const entries = await fs.readdir(recipesDir);
  const summaries: GameSummary[] = [];
  const seenIds = new Set<string>();
  for (const file of entries.sort()) {
    if (!file.endsWith(".json")) continue;
    const raw = await fs.readFile(path.join(recipesDir, file), "utf-8");
    const recipe = JSON.parse(raw) as GameRecipe;
    seenIds.add(recipe.game_id);
    summaries.push(toSummary(recipe));
  }
  const calibratedUploads = await loadLocalCalibratedUploads();
  for (const recipe of calibratedUploads) {
    if (!seenIds.has(recipe.game_id)) {
      seenIds.add(recipe.game_id);
      summaries.push(toSummary(recipe));
    }
  }
  return summaries;
}

export async function loadRecipeBySlugServer(slug: string): Promise<GameRecipe | null> {
  const recipesDir = getLocalRecipesDir();
  const entries = await fs.readdir(recipesDir);

  for (const file of entries.sort()) {
    if (!file.endsWith(".json")) continue;
    const raw = await fs.readFile(path.join(recipesDir, file), "utf-8");
    const recipe = hydrateRecipeDefaults(JSON.parse(raw) as GameRecipe);
    if (recipe.slug === slug || recipe.game_id === slug) {
      // Prefer live API version if FastAPI is online
      try {
        const res = await fetch(`${getServerApiBase()}/api/v1/recipes/${recipe.game_id}`, {
          cache: "no-store",
          signal: AbortSignal.timeout(1500),
        });
        if (res.ok) {
          return hydrateRecipeDefaults((await res.json()) as GameRecipe);
        }
      } catch {
        // Use local JSON fallback
      }
      return recipe;
    }
  }

  // Fallback for dynamically uploaded/ingested games held in FastAPI live memory
  try {
    const gamesRes = await fetch(`${getServerApiBase()}/api/v1/games`, {
      cache: "no-store",
      signal: AbortSignal.timeout(1500),
    });
    if (gamesRes.ok) {
      const allGames = (await gamesRes.json()) as GameSummary[];
      const match = allGames.find((g) => g.slug === slug || g.game_id === slug);
      if (match) {
        const recRes = await fetch(`${getServerApiBase()}/api/v1/recipes/${match.game_id}`, {
          cache: "no-store",
          signal: AbortSignal.timeout(1500),
        });
        if (recRes.ok) {
          return hydrateRecipeDefaults((await recRes.json()) as GameRecipe);
        }
      }
    }
  } catch {
    // FastAPI unavailable
  }

  const calibratedUploads = await loadLocalCalibratedUploads();
  for (const uploadedRecipe of calibratedUploads) {
    if (uploadedRecipe.slug === slug || uploadedRecipe.game_id === slug) {
      return uploadedRecipe;
    }
  }

  return null;
}
