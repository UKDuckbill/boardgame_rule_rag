"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type PdfDocumentProxy = import("pdfjs-dist").PDFDocumentProxy;

const MAX_CACHED_PAGES = 4;
const MAX_PDF_BYTES = 100 * 1024 * 1024;

export interface LoadFromUrlOptions {
  silentIfMissing?: boolean;
}

export interface UseByodPdfReturn {
  pdfDoc: PdfDocumentProxy | null;
  pdfName: string | null;
  pdfError: string | null;
  numPages: number;
  loadPdfFile: (file: File) => Promise<void>;
  loadPdfFromUrl: (
    url: string,
    displayName: string,
    options?: LoadFromUrlOptions,
  ) => Promise<boolean>;
  clearPdf: () => void;
  renderPageToCanvas: (pageIndex: number, scale?: number) => Promise<HTMLCanvasElement | null>;
}

/** Headless hook managing local BYOD PDF loading and LRU offscreen page rendering. */
export function useByodPdf(): UseByodPdfReturn {
  const pageCacheRef = useRef<Map<string, HTMLCanvasElement>>(new Map());
  const inflightRenderRef = useRef<Map<string, Promise<HTMLCanvasElement | null>>>(new Map());
  const docRef = useRef<PdfDocumentProxy | null>(null);
  const [pdfDoc, setPdfDoc] = useState<PdfDocumentProxy | null>(null);
  const [pdfName, setPdfName] = useState<string | null>(null);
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
    async (bytes: ArrayBuffer, displayName: string) => {
      const workerResp = await fetch("/pdf.worker.min.mjs", {
        method: "HEAD",
        cache: "no-store",
      }).catch(() => null);
      if (!workerResp || !workerResp.ok) {
        throw new Error(
          "PDF.js 워커(/pdf.worker.min.mjs)를 불러오지 못했습니다. 도식 모드로 전환합니다.",
        );
      }
      const pdfjs = await import("pdfjs-dist");
      pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
      const loaded = await pdfjs.getDocument({ data: bytes }).promise;
      destroyCurrentDoc();
      docRef.current = loaded;
      pageCacheRef.current.clear();
      inflightRenderRef.current.clear();
      setPdfDoc(loaded);
      setPdfName(displayName);
    },
    [destroyCurrentDoc],
  );

  const loadPdfFile = useCallback(
    async (file: File) => {
      setPdfError(null);
      if (file.size > MAX_PDF_BYTES) {
        setPdfError("PDF 파일 크기는 100MB 이하만 지원합니다.");
        return;
      }
      try {
        const bytes = await file.arrayBuffer();
        await loadBytes(bytes, file.name);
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
    inflightRenderRef.current.clear();
    setPdfDoc(null);
    setPdfName(null);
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

  return {
    pdfDoc,
    pdfName,
    pdfError,
    numPages: pdfDoc?.numPages ?? 0,
    loadPdfFile,
    loadPdfFromUrl,
    clearPdf,
    renderPageToCanvas,
  };
}
