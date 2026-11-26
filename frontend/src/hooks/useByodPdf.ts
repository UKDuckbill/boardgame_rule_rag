"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  computePdfSha256Hex,
  loadByodPdf,
  loadCachedCropBlob,
  saveByodPdf,
  saveCachedCropBlob,
} from "@/lib/idb";
import type { NormalizedBBox } from "@/types/recipe";

export type PdfDocumentProxy = import("pdfjs-dist").PDFDocumentProxy;

const MAX_CACHED_PAGES = 4;
const MAX_CACHED_CROPS = 64;
const MAX_PDF_BYTES = 100 * 1024 * 1024;

export interface LoadFromUrlOptions {
  silentIfMissing?: boolean;
}

export interface UseByodPdfReturn {
  pdfDoc: PdfDocumentProxy | null;
  pdfName: string | null;
  pdfSha256: string | null;
  pdfError: string | null;
  numPages: number;
  loadPdfFile: (file: File, persistForGameId?: string) => Promise<void>;
  loadPdfFromUrl: (
    url: string,
    displayName: string,
    options?: LoadFromUrlOptions,
  ) => Promise<boolean>;
  loadCachedByodPdfForGame: (gameId: string) => Promise<boolean>;
  clearPdf: () => void;
  renderPageToCanvas: (pageIndex: number, scale?: number) => Promise<HTMLCanvasElement | null>;
  getOrRenderCrop: (bbox: NormalizedBBox, scale?: number) => Promise<HTMLCanvasElement | null>;
}

function makeCropKey(sha256: string, bbox: NormalizedBBox, scale: number): string {
  const qScale = Math.round(scale * 4) / 4;
  return `${sha256}:${bbox.page_index}:${bbox.x.toFixed(4)},${bbox.y.toFixed(4)},${bbox.w.toFixed(4)},${bbox.h.toFixed(4)}@${qScale}`;
}

async function blobToCanvas(blob: Blob): Promise<HTMLCanvasElement | null> {
  if (typeof document === "undefined") return null;
  if (typeof createImageBitmap === "function") {
    const bitmap = await createImageBitmap(blob);
    try {
      const canvas = document.createElement("canvas");
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return null;
      ctx.drawImage(bitmap, 0, 0);
      return canvas;
    } finally {
      bitmap.close();
    }
  }
  return null;
}

/** Headless hook managing local BYOD PDF loading, LRU page rendering, and IndexedDB sprite cache. */
export function useByodPdf(): UseByodPdfReturn {
  const pageCacheRef = useRef<Map<string, HTMLCanvasElement>>(new Map());
  const cropCacheRef = useRef<Map<string, HTMLCanvasElement>>(new Map());
  const inflightRenderRef = useRef<Map<string, Promise<HTMLCanvasElement | null>>>(new Map());
  const docRef = useRef<PdfDocumentProxy | null>(null);
  const [pdfDoc, setPdfDoc] = useState<PdfDocumentProxy | null>(null);
  const [pdfName, setPdfName] = useState<string | null>(null);
  const [pdfSha256, setPdfSha256] = useState<string | null>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);

  const destroyCurrentDoc = useCallback(() => {
    const existing = docRef.current;
    docRef.current = null;
    if (existing) {
      void existing.destroy();
    }
  }, []);

  useEffect(() => {
    return () => {
      destroyCurrentDoc();
    };
  }, [destroyCurrentDoc]);

  const loadBytes = useCallback(
    async (bytes: ArrayBuffer, displayName: string, knownSha256?: string) => {
      const workerResp = await fetch("/pdf.worker.min.mjs", {
        method: "HEAD",
        cache: "no-store",
      }).catch(() => null);
      if (!workerResp || !workerResp.ok) {
        throw new Error(
          "PDF.js 워커(/pdf.worker.min.mjs)를 불러오지 못했습니다. 도식 모드로 전환합니다.",
        );
      }
      const sha256 = knownSha256 ?? (await computePdfSha256Hex(bytes));
      const pdfjs = await import("pdfjs-dist");
      pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
      const loaded = await pdfjs.getDocument({ data: bytes.slice(0) }).promise;
      destroyCurrentDoc();
      docRef.current = loaded;
      pageCacheRef.current.clear();
      cropCacheRef.current.clear();
      inflightRenderRef.current.clear();
      setPdfDoc(loaded);
      setPdfName(displayName);
      setPdfSha256(sha256);
      return sha256;
    },
    [destroyCurrentDoc],
  );

  const loadPdfFile = useCallback(
    async (file: File, persistForGameId?: string) => {
      setPdfError(null);
      if (file.size > MAX_PDF_BYTES) {
        setPdfError("PDF 파일 크기는 100MB 이하만 지원합니다.");
        return;
      }
      try {
        const bytes = await file.arrayBuffer();
        const sha256 = await loadBytes(bytes, file.name);
        if (persistForGameId) {
          void saveByodPdf({
            gameId: persistForGameId,
            fileName: file.name,
            sha256,
            bytes,
            savedAt: Date.now(),
          });
        }
      } catch (err) {
        setPdfError(
          err instanceof Error
            ? `룰북을 불러오지 못했습니다: ${err.message}`
            : "룰북을 불러오지 못했습니다.",
        );
      }
    },
    [loadBytes],
  );

  const loadCachedByodPdfForGame = useCallback(
    async (gameId: string): Promise<boolean> => {
      const stored = await loadByodPdf(gameId);
      if (!stored) return false;
      try {
        await loadBytes(stored.bytes, stored.fileName, stored.sha256);
        setPdfError(null);
        return true;
      } catch {
        return false;
      }
    },
    [loadBytes],
  );

  const loadPdfFromUrl = useCallback(
    async (url: string, displayName: string, options?: LoadFromUrlOptions): Promise<boolean> => {
      let resp: Response;
      try {
        resp = await fetch(url, { cache: "no-store" });
      } catch {
        if (!options?.silentIfMissing) {
          setPdfError("룰북을 불러오지 못했습니다. 네트워크 연결을 확인해 주세요.");
        }
        return false;
      }

      if (!resp.ok) {
        if (!options?.silentIfMissing) {
          setPdfError(`룰북을 불러오지 못했습니다 (HTTP ${resp.status}).`);
        }
        return false;
      }

      try {
        const bytes = await resp.arrayBuffer();
        setPdfError(null);
        await loadBytes(bytes, displayName);
        return true;
      } catch (err) {
        setPdfError(
          err instanceof Error
            ? `룰북을 불러오지 못했습니다: ${err.message}`
            : "룰북을 불러오지 못했습니다.",
        );
        return false;
      }
    },
    [loadBytes],
  );

  const clearPdf = useCallback(() => {
    destroyCurrentDoc();
    pageCacheRef.current.clear();
    cropCacheRef.current.clear();
    inflightRenderRef.current.clear();
    setPdfDoc(null);
    setPdfName(null);
    setPdfSha256(null);
    setPdfError(null);
  }, [destroyCurrentDoc]);

  const renderPageToCanvas = useCallback(
    async (pageIndex: number, scale = 1.5): Promise<HTMLCanvasElement | null> => {
      if (!pdfDoc) return null;
      const safePageIndex = Math.max(0, Math.min(pageIndex, pdfDoc.numPages - 1));
      const cacheKey = `${safePageIndex}@${scale}`;
      const cached = pageCacheRef.current.get(cacheKey);
      if (cached) return cached;

      const inflight = inflightRenderRef.current.get(cacheKey);
      if (inflight) return inflight;

      const renderTask = (async () => {
        const page = await pdfDoc.getPage(safePageIndex + 1);
        try {
          const viewport = page.getViewport({ scale });
          const offscreen = document.createElement("canvas");
          offscreen.width = Math.max(1, Math.floor(viewport.width));
          offscreen.height = Math.max(1, Math.floor(viewport.height));
          const offCtx = offscreen.getContext("2d");
          if (!offCtx) return null;

          await page.render({ canvasContext: offCtx, viewport }).promise;

          if (pageCacheRef.current.size >= MAX_CACHED_PAGES) {
            const oldestKey = pageCacheRef.current.keys().next().value;
            if (oldestKey !== undefined) {
              pageCacheRef.current.delete(oldestKey);
            }
          }
          pageCacheRef.current.set(cacheKey, offscreen);
          return offscreen;
        } finally {
          page.cleanup();
        }
      })();

      inflightRenderRef.current.set(cacheKey, renderTask);
      try {
        return await renderTask;
      } finally {
        inflightRenderRef.current.delete(cacheKey);
      }
    },
    [pdfDoc],
  );

  const putCropMemory = useCallback((key: string, sprite: HTMLCanvasElement) => {
    if (cropCacheRef.current.size >= MAX_CACHED_CROPS) {
      const oldest = cropCacheRef.current.keys().next().value;
      if (oldest !== undefined) cropCacheRef.current.delete(oldest);
    }
    cropCacheRef.current.set(key, sprite);
  }, []);

  const getOrRenderCrop = useCallback(
    async (bbox: NormalizedBBox, scale = 1.5): Promise<HTMLCanvasElement | null> => {
      if (!pdfDoc) return null;
      const key = pdfSha256 ? makeCropKey(pdfSha256, bbox, scale) : null;
      if (key) {
        const memHit = cropCacheRef.current.get(key);
        if (memHit) return memHit;
        const idbBlob = await loadCachedCropBlob(key);
        if (idbBlob) {
          const decoded = await blobToCanvas(idbBlob);
          if (decoded) {
            putCropMemory(key, decoded);
            return decoded;
          }
        }
      }

      const pageCanvas = await renderPageToCanvas(bbox.page_index, scale);
      if (!pageCanvas) return null;

      const sx = Math.max(0, Math.floor(bbox.x * pageCanvas.width));
      const sy = Math.max(0, Math.floor(bbox.y * pageCanvas.height));
      const sw = Math.max(8, Math.min(pageCanvas.width - sx, Math.ceil(bbox.w * pageCanvas.width)));
      const sh = Math.max(8, Math.min(pageCanvas.height - sy, Math.ceil(bbox.h * pageCanvas.height)));
      const sprite = document.createElement("canvas");
      sprite.width = sw;
      sprite.height = sh;
      const sCtx = sprite.getContext("2d");
      if (!sCtx) return null;
      sCtx.drawImage(pageCanvas, sx, sy, sw, sh, 0, 0, sw, sh);

      if (key) {
        putCropMemory(key, sprite);
        sprite.toBlob(
          (blob) => {
            if (blob) void saveCachedCropBlob(key, blob);
          },
          "image/webp",
          0.9,
        );
      }
      return sprite;
    },
    [pdfDoc, pdfSha256, putCropMemory, renderPageToCanvas],
  );

  return {
    pdfDoc,
    pdfName,
    pdfSha256,
    pdfError,
    numPages: pdfDoc?.numPages ?? 0,
    loadPdfFile,
    loadPdfFromUrl,
    loadCachedByodPdfForGame,
    clearPdf,
    renderPageToCanvas,
    getOrRenderCrop,
  };
}
