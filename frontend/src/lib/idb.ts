import type { PlayedGameEntry } from "@/types/qa";
import type { GameRecipe } from "@/types/recipe";

const DB_NAME = "boardgame-assistant-db";
const DB_VERSION = 2;
const STORE_RECIPES = "recipes";
const STORE_PROFILE = "profile";
const STORE_BYOD_PDFS = "byod_pdfs";
const STORE_COMPONENT_CROPS = "component_crops";
const PROFILE_KEY = "player_profile";

export interface StoredByodPdf {
  gameId: string;
  fileName: string;
  sha256: string;
  bytes: ArrayBuffer;
  savedAt: number;
}

export async function computePdfSha256Hex(buffer: ArrayBuffer): Promise<string> {
  if (typeof crypto !== "undefined" && crypto.subtle) {
    const hashBuf = await crypto.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(hashBuf))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  }
  // Minimal deterministic fallback when crypto.subtle is unavailable
  const view = new Uint8Array(buffer);
  let acc = view.length;
  for (let i = 0; i < Math.min(view.length, 4096); i++) {
    acc = (acc * 31 + view[i]) >>> 0;
  }
  return acc.toString(16).padStart(64, "0");
}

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
      if (!db.objectStoreNames.contains(STORE_BYOD_PDFS)) {
        db.createObjectStore(STORE_BYOD_PDFS);
      }
      if (!db.objectStoreNames.contains(STORE_COMPONENT_CROPS)) {
        db.createObjectStore(STORE_COMPONENT_CROPS);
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

export async function saveByodPdf(entry: StoredByodPdf): Promise<void> {
  try {
    await withStore(STORE_BYOD_PDFS, "readwrite", (store, tx) => {
      return new Promise<void>((resolve, reject) => {
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB transaction failed"));
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB transaction aborted"));
        store.put(entry, entry.gameId);
      });
    });
  } catch {
    // Graceful no-op
  }
}

export async function loadByodPdf(gameId: string): Promise<StoredByodPdf | null> {
  try {
    return await withStore(STORE_BYOD_PDFS, "readonly", (store, tx) => {
      return new Promise<StoredByodPdf | null>((resolve, reject) => {
        let value: StoredByodPdf | null = null;
        const req = store.get(gameId);
        req.onsuccess = () => {
          value = (req.result as StoredByodPdf | undefined) ?? null;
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

export async function saveCachedCropBlob(cropKey: string, blob: Blob): Promise<void> {
  try {
    await withStore(STORE_COMPONENT_CROPS, "readwrite", (store, tx) => {
      return new Promise<void>((resolve, reject) => {
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error ?? new Error("IndexedDB transaction failed"));
        tx.onabort = () => reject(tx.error ?? new Error("IndexedDB transaction aborted"));
        store.put(blob, cropKey);
      });
    });
  } catch {
    // Graceful no-op
  }
}

export async function loadCachedCropBlob(cropKey: string): Promise<Blob | null> {
  try {
    return await withStore(STORE_COMPONENT_CROPS, "readonly", (store, tx) => {
      return new Promise<Blob | null>((resolve, reject) => {
        let value: Blob | null = null;
        const req = store.get(cropKey);
        req.onsuccess = () => {
          value = (req.result as Blob | undefined) ?? null;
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

export async function clearAllIndexedDbData(): Promise<void> {
  const stores = [STORE_RECIPES, STORE_PROFILE, STORE_BYOD_PDFS, STORE_COMPONENT_CROPS];
  for (const storeName of stores) {
    try {
      await withStore(storeName, "readwrite", (store, tx) => {
        return new Promise<void>((resolve, reject) => {
          tx.oncomplete = () => resolve();
          tx.onerror = () => reject(tx.error ?? new Error("IndexedDB clear failed"));
          tx.onabort = () => reject(tx.error ?? new Error("IndexedDB clear aborted"));
          store.clear();
        });
      });
    } catch {
      // Continue clearing remaining stores in restricted/SSR contexts
    }
  }
}

export async function clearAllLocalQaRecords(options?: {
  preserveLocale?: boolean;
}): Promise<void> {
  await clearAllIndexedDbData();
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem("bg_last_guide");
    window.localStorage.removeItem("bg_last_preroll_ts");
    if (!options?.preserveLocale) {
      window.localStorage.removeItem("boardgame_assistant_locale");
    }
  } catch {
    // Ignore storage access errors
  }
}
