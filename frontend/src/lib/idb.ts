import type { PlayedGameEntry } from "@/types/qa";
import type { GameRecipe } from "@/types/recipe";

const DB_NAME = "boardgame-assistant-db";
const DB_VERSION = 1;
const STORE_RECIPES = "recipes";
const STORE_PROFILE = "profile";
const PROFILE_KEY = "player_profile";

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("IndexedDB is unavailable in this environment"));
      return;
    }
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_RECIPES)) {
        db.createObjectStore(STORE_RECIPES);
      }
      if (!db.objectStoreNames.contains(STORE_PROFILE)) {
        db.createObjectStore(STORE_PROFILE);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Failed to open IndexedDB"));
    request.onblocked = () => reject(new Error("IndexedDB connection blocked"));
  });
}

async function withStore<T>(
  storeName: string,
  mode: IDBTransactionMode,
  executor: (store: IDBObjectStore, tx: IDBTransaction) => Promise<T>,
): Promise<T> {
  const db = await openDatabase();
  try {
    const tx = db.transaction(storeName, mode);
    const store = tx.objectStore(storeName);
    return await executor(store, tx);
  } finally {
    db.close();
  }
}

export async function saveCachedRecipe(
  gameId: string,
  playerCount: number,
  recipe: GameRecipe,
): Promise<void> {
  try {
    await withStore(STORE_RECIPES, "readwrite", (store, tx) => {
      return new Promise<void>((resolve, reject) => {
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB transaction failed"));
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB transaction aborted"));
        store.put(recipe, `${gameId}:${playerCount}`);
      });
    });
  } catch {
    // Graceful no-op in restricted/SSR contexts
  }
}

export async function loadCachedRecipe(
  gameId: string,
  playerCount: number,
): Promise<GameRecipe | null> {
  try {
    return await withStore(STORE_RECIPES, "readonly", (store, tx) => {
      return new Promise<GameRecipe | null>((resolve, reject) => {
        let value: GameRecipe | null = null;
        const req = store.get(`${gameId}:${playerCount}`);
        req.onsuccess = () => {
          value = (req.result as GameRecipe | undefined) ?? null;
        };
        tx.oncomplete = () => resolve(value);
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB read failed"));
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB read aborted"));
      });
    });
  } catch {
    return null;
  }
}

export async function savePlayerProfile(profile: PlayedGameEntry[]): Promise<void> {
  try {
    await withStore(STORE_PROFILE, "readwrite", (store, tx) => {
      return new Promise<void>((resolve, reject) => {
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB transaction failed"));
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB transaction aborted"));
        store.put(profile, PROFILE_KEY);
      });
    });
  } catch {
    // Graceful no-op
  }
}

export async function loadPlayerProfile(): Promise<PlayedGameEntry[]> {
  try {
    return await withStore(STORE_PROFILE, "readonly", (store, tx) => {
      return new Promise<PlayedGameEntry[]>((resolve, reject) => {
        let entries: PlayedGameEntry[] = [];
        const req = store.get(PROFILE_KEY);
        req.onsuccess = () => {
          entries = (req.result as PlayedGameEntry[] | undefined) ?? [];
        };
        tx.oncomplete = () => resolve(entries);
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB read failed"));
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB read aborted"));
      });
    });
  } catch {
    return [];
  }
}
