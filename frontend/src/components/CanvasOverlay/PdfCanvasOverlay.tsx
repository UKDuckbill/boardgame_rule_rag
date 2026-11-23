"use client";

import React, { useEffect, useRef, useState } from "react";
import { ExternalLink, FileUp, Layers, Sparkles, X } from "lucide-react";

import { useByodPdf, type UseByodPdfReturn } from "@/hooks/useByodPdf";
import type { OfficialPdfInfo, OverlayRef } from "@/types/recipe";

interface PdfCanvasOverlayProps {
  gameTitle: string;
  stepTitle: string;
  overlayRefs?: OverlayRef[];
  officialPdf: OfficialPdfInfo;
  rulebookPage?: number | null;
  pdfController?: UseByodPdfReturn;
}

export function PdfCanvasOverlay({
  gameTitle,
  stepTitle,
  overlayRefs = [],
  officialPdf,
  rulebookPage,
  pdfController,
}: PdfCanvasOverlayProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const boardCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const localPdf = useByodPdf();
  const activePdf = pdfController ?? localPdf;

  const [useMultiply, setUseMultiply] = useState<boolean>(true);
  const [isRendering, setIsRendering] = useState<boolean>(false);

  const { pdfDoc, pdfName, pdfError, loadPdfFile, clearPdf, renderPageToCanvas } = activePdf;

  useEffect(() => {
    const canvas = boardCanvasRef.current;
    if (!canvas || !pdfDoc) return;

    let cancelled = false;
    const renderOverlays = async () => {
      setIsRendering(true);
      try {
        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        const logicalWidth = 760;
        const logicalHeight = 400;
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        if (canvas.width !== logicalWidth * dpr || canvas.height !== logicalHeight * dpr) {
          canvas.width = logicalWidth * dpr;
          canvas.height = logicalHeight * dpr;
        }
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = "high";

        const width = logicalWidth;
        const height = logicalHeight;
        ctx.clearRect(0, 0, width, height);

        ctx.fillStyle = "#0f172a";
        ctx.fillRect(0, 0, width, height);
        ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
        ctx.lineWidth = 1;
        for (let gx = 40; gx < width; gx += 40) {
          ctx.beginPath();
          ctx.moveTo(gx, 0);
          ctx.lineTo(gx, height);
          ctx.stroke();
        }
        for (let gy = 40; gy < height; gy += 40) {
          ctx.beginPath();
          ctx.moveTo(0, gy);
          ctx.lineTo(width, gy);
          ctx.stroke();
        }

        const refsToRender: OverlayRef[] =
          overlayRefs.length > 0
            ? overlayRefs
            : [
                {
                  ref_id: "page_preview",
                  component_id: "preview",
                  label: `룰북 ${rulebookPage ?? 1}페이지 참고`,
                  source_bbox: {
                    page_index: Math.max(0, (rulebookPage ?? 1) - 1),
                    x: 0.05,
                    y: 0.05,
                    w: 0.9,
                    h: 0.9,
                    blend_mode: "normal",
                  },
                  placement: { x: 0.5, y: 0.5, scale: 1.0, highlight: false },
                  fallback_icon: {
                    shape: "board",
                    color_hex: "#f59e0b",
                    short_label: "페이지 미리보기",
                  },
                },
              ];

        for (const ref of refsToRender) {
          if (cancelled) return;
          const pageCanvas = await renderPageToCanvas(ref.source_bbox.page_index, 2.5);
          if (!pageCanvas || cancelled) continue;

          const sx = ref.source_bbox.x * pageCanvas.width;
          const sy = ref.source_bbox.y * pageCanvas.height;
          const sw = Math.max(16, ref.source_bbox.w * pageCanvas.width);
          const sh = Math.max(16, ref.source_bbox.h * pageCanvas.height);

          const layerFallback =
            ref.placement.layer === "token"
              ? { w: 0.14, h: 0.18 }
              : ref.placement.layer === "zone"
                ? { w: 0.22, h: 0.24 }
                : ref.placement.layer === "piece"
                  ? { w: 0.16, h: 0.2 }
                  : { w: 0.32, h: 0.36 };
          const maxW = ref.placement.w
            ? Math.max(48, ref.placement.w * width * 0.94)
            : refsToRender.length === 1
              ? width * 0.72
              : width * layerFallback.w;
          const maxH = ref.placement.h
            ? Math.max(24, ref.placement.h * height - 26)
            : refsToRender.length === 1
              ? height * 0.72
              : Math.max(24, height * layerFallback.h - 10);
          const fitScale = Math.min(maxW / sw, maxH / sh) * ref.placement.scale;
          const dw = sw * fitScale;
          const dh = sh * fitScale;
          const dx = Math.max(6, Math.min(width - dw - 6, ref.placement.x * width - dw / 2));
          const dy = Math.max(26, Math.min(height - dh - 6, ref.placement.y * height - dh / 2));

          ctx.save();
          if (useMultiply && ref.source_bbox.blend_mode === "multiply") {
            ctx.fillStyle = "#f8fafc";
            ctx.fillRect(dx, dy, dw, dh);
            ctx.globalCompositeOperation = "multiply";
          }
          ctx.drawImage(pageCanvas, sx, sy, sw, sh, dx, dy, dw, dh);
          ctx.restore();

          if (ref.placement.highlight) {
            ctx.save();
            ctx.strokeStyle = "#f59e0b";
            ctx.lineWidth = 2.5;
            ctx.shadowColor = "rgba(245, 158, 11, 0.45)";
            ctx.shadowBlur = 12;
            ctx.strokeRect(dx, dy, dw, dh);
            ctx.restore();
          }

          ctx.save();
          ctx.font = "600 11px system-ui, sans-serif";
          const labelW = Math.min(Math.max(dw, maxW), ctx.measureText(ref.label).width + 12);
          ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
          ctx.fillRect(dx, Math.max(4, dy - 22), labelW, 20);
          ctx.fillStyle = "#fde68a";
          ctx.fillText(ref.label.slice(0, 20), dx + 6, Math.max(18, dy - 8));
          ctx.restore();
        }
      } finally {
        if (!cancelled) setIsRendering(false);
      }
    };

    void renderOverlays();
    return () => {
      cancelled = true;
    };
  }, [pdfDoc, overlayRefs, useMultiply, rulebookPage, renderPageToCanvas]);

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm text-slate-300">
          <Layers className="h-4 w-4 text-amber-400" />
          <span className="font-medium text-slate-100">{stepTitle}</span>
          {rulebookPage ? (
            <span className="rounded-md bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
              룰북 p.{rulebookPage}
            </span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {pdfDoc ? (
            <>
              <button
                type="button"
                onClick={() => setUseMultiply((v) => !v)}
                className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                  useMultiply
                    ? "border-amber-500/50 bg-amber-500/15 text-amber-200"
                    : "border-slate-700 bg-slate-800 text-slate-300"
                }`}
              >
                배경 Multiply {useMultiply ? "ON" : "OFF"}
              </button>
              <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/15 px-2.5 py-1 text-xs text-emerald-300">
                {pdfName}
                <button
                  type="button"
                  aria-label="PDF 닫기"
                  onClick={clearPdf}
                  className="hover:text-white"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </span>
            </>
          ) : null}

          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void loadPdfFile(file);
            }}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-500/25"
          >
            <FileUp className="h-3.5 w-3.5" />
            {pdfDoc ? "다른 PDF 선택" : "로컬 룰북 PDF 열기 (BYOD)"}
          </button>
        </div>
      </div>

      {pdfError ? (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {pdfError}
        </div>
      ) : null}

      {pdfDoc ? (
        <div className="relative overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
          <canvas ref={boardCanvasRef} width={760} height={400} className="block h-auto w-full" />
          {isRendering ? (
            <div className="absolute right-3 top-3 rounded-md bg-slate-900/90 px-2.5 py-1 text-xs text-amber-300">
              크롭 렌더링 중...
            </div>
          ) : null}
        </div>
      ) : (
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const file = e.dataTransfer.files?.[0];
            if (file && file.type === "application/pdf") {
              void loadPdfFile(file);
            }
          }}
          className="relative flex min-h-[280px] flex-col justify-between rounded-xl border border-dashed border-slate-700 bg-slate-950/90 p-5"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Sparkles className="h-3.5 w-3.5 text-amber-400" />
              이미지 없는 기본 도식 모드 (Fallback Diagram)
            </span>
            {officialPdf.official_url ? (
              <a
                href={officialPdf.official_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-amber-300 hover:underline"
              >
                {officialPdf.publisher} 공식 링크
                <ExternalLink className="h-3 w-3" />
              </a>
            ) : null}
          </div>

          <div className="relative my-4 flex min-h-[160px] flex-wrap items-center justify-center gap-4">
            {overlayRefs.length > 0 ? (
              overlayRefs.map((ref) => (
                <div
                  key={ref.ref_id}
                  style={{ borderColor: ref.fallback_icon.color_hex }}
                  className="flex w-44 flex-col items-center gap-1.5 rounded-xl border-2 bg-slate-900/90 p-4 text-center shadow-lg"
                >
                  <span
                    style={{ backgroundColor: ref.fallback_icon.color_hex }}
                    className="rounded-full px-2.5 py-0.5 text-[11px] font-bold text-slate-950"
                  >
                    {ref.fallback_icon.shape.toUpperCase()}
                  </span>
                  <div className="text-sm font-semibold text-slate-100">
                    {ref.fallback_icon.short_label}
                  </div>
                  {ref.fallback_icon.quantity_label ? (
                    <div className="text-xs text-amber-300">{ref.fallback_icon.quantity_label}</div>
                  ) : null}
                  <div className="text-[11px] text-slate-400">{ref.label}</div>
                </div>
              ))
            ) : (
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 px-6 py-5 text-center">
                <div className="text-sm font-medium text-slate-200">{gameTitle}</div>
                <div className="mt-1 text-xs text-slate-400">
                  이 단계는 규칙 요약 중심 스텝입니다. PDF를 드래그해 놓으면 해당 페이지를 바로
                  미리볼 수 있습니다.
                </div>
              </div>
            )}
          </div>

          <p className="text-center text-xs text-slate-500">
            {officialPdf.notes ??
              "보유 중인 공식 룰북 PDF를 이곳에 드래그하면 서버 업로드 없이 브라우저 내에서 기물을 실시간 크롭해 표시합니다."}
          </p>
        </div>
      )}
    </div>
  );
}
