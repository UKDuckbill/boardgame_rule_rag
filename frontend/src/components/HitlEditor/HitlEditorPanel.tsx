"use client";

import React, { useEffect, useRef, useState } from "react";
import { Check, Copy, Crosshair, Download, FileUp, Save } from "lucide-react";

import { saveDevRecipe } from "@/lib/api";
import { useHitlEditor } from "@/hooks/useHitlEditor";
import type { UseByodPdfReturn } from "@/hooks/useByodPdf";
import { normalizedToPixels } from "@/lib/bbox-math";
import type { GameRecipe } from "@/types/recipe";

interface HitlEditorPanelProps {
  recipe: GameRecipe;
  pdfController: UseByodPdfReturn;
  onRecipeUpdated: (nextRecipe: GameRecipe) => void;
}

export function HitlEditorPanel({ recipe, pdfController, onRecipeUpdated }: HitlEditorPanelProps) {
  const pageCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [copied, setCopied] = useState(false);
  const [saveStatus, setSaveStatus] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const {
    stepOptions,
    activeStep,
    activeOverlay,
    activePageIndex,
    dragPreviewBBox,
    selectedStepId,
    setSelectedStepId,
    setSelectedRefId,
    updateBBox,
    updateBlendMode,
    nudgeBBox,
    startDrag,
    moveDrag,
    endDrag,
    ensureEditableOverlay,
    exportRecipeJsonString,
  } = useHitlEditor(recipe, onRecipeUpdated);

  const { pdfDoc, pdfName, numPages, loadPdfFile, renderPageToCanvas } = pdfController;

  useEffect(() => {
    const canvas = pageCanvasRef.current;
    if (!canvas || !pdfDoc) return;
    let cancelled = false;

    const draw = async () => {
      const pageCanvas = await renderPageToCanvas(activePageIndex, 1.8);
      if (!pageCanvas || cancelled) return;

      canvas.width = pageCanvas.width;
      canvas.height = pageCanvas.height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = "high";

      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(pageCanvas, 0, 0);

      const activeBox = dragPreviewBBox ?? activeOverlay?.source_bbox;
      if (activeBox && activeBox.page_index === activePageIndex) {
        const px = normalizedToPixels(activeBox, canvas.width, canvas.height);
        ctx.save();
        ctx.fillStyle = "rgba(245, 158, 11, 0.16)";
        ctx.fillRect(px.x, px.y, px.w, px.h);
        ctx.strokeStyle = dragPreviewBBox ? "#38bdf8" : "#f59e0b";
        ctx.lineWidth = 3;
        ctx.strokeRect(px.x, px.y, px.w, px.h);
        ctx.restore();
      }

      if (activeOverlay?.sub_crops && activeOverlay.sub_crops.length > 0) {
        ctx.save();
        ctx.font = "700 12px system-ui, sans-serif";
        activeOverlay.sub_crops.forEach((sub, idx) => {
          if (sub.page_index !== activePageIndex) return;
          const spx = normalizedToPixels(sub, canvas.width, canvas.height);
          ctx.fillStyle = "rgba(56, 189, 248, 0.14)";
          ctx.fillRect(spx.x, spx.y, spx.w, spx.h);
          ctx.strokeStyle = "#38bdf8";
          ctx.lineWidth = 2;
          ctx.strokeRect(spx.x, spx.y, spx.w, spx.h);
          ctx.fillStyle = "#0284c7";
          ctx.fillRect(spx.x, Math.max(0, spx.y - 16), 22, 16);
          ctx.fillStyle = "#f8fafc";
          ctx.fillText(`#${idx + 1}`, spx.x + 3, Math.max(12, spx.y - 4));
        });
        ctx.restore();
      }
    };

    void draw();
    return () => {
      cancelled = true;
    };
  }, [pdfDoc, activePageIndex, activeOverlay, dragPreviewBBox, renderPageToCanvas]);

  const getCanvasPoint = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = pageCanvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return { x: 0, y: 0 };
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return {
      x: (e.clientX - rect.left) * scaleX,
      y: (e.clientY - rect.top) * scaleY,
    };
  };

  const handleCopyJson = async () => {
    try {
      await navigator.clipboard.writeText(exportRecipeJsonString());
      setCopied(true);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  const handleDownloadJson = () => {
    const blob = new Blob([exportRecipeJsonString()], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${recipe.game_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleSaveToServer = async () => {
    setSaving(true);
    setSaveStatus(null);
    try {
      const parsed = JSON.parse(exportRecipeJsonString()) as GameRecipe;
      const result = await saveDevRecipe(parsed);
      setSaveStatus(`저장 완료 (${result.game_id} v${result.recipe_version})`);
    } catch (err) {
      setSaveStatus(err instanceof Error ? err.message : "서버 저장 실패");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="mt-6 rounded-2xl border border-amber-500/30 bg-slate-900/70 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Crosshair className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-bold text-slate-100">
            HITL 좌표 보정 에디터 (정규화 BBox 0.0~1.0)
          </h2>
          {pdfName ? <span className="text-xs text-emerald-300">({pdfName})</span> : null}
        </div>

        <div className="flex flex-wrap gap-2">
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
          {!pdfDoc ? (
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-semibold text-slate-950"
            >
              <FileUp className="h-3.5 w-3.5" /> PDF 불러오기
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => void handleCopyJson()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 hover:border-slate-500"
          >
            {copied ? (
              <Check className="h-3.5 w-3.5 text-emerald-400" />
            ) : (
              <Copy className="h-3.5 w-3.5" />
            )}
            JSON 복사
          </button>
          <button
            type="button"
            onClick={handleDownloadJson}
            className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs text-emerald-200"
          >
            <Download className="h-3.5 w-3.5" /> {recipe.game_id}.json 내보내기
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSaveToServer()}
            className="inline-flex items-center gap-1 rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-medium text-amber-200 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" /> {saving ? "저장 중..." : "서버 레시피 저장 (Local)"}
          </button>
        </div>
      </div>

      {saveStatus ? (
        <div className="mt-2 rounded-lg border border-slate-800 bg-slate-950/90 px-3 py-1.5 text-xs text-amber-200">
          {saveStatus}
        </div>
      ) : null}

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-4">
          <div>
            <label className="block text-xs text-slate-400">대상 스텝</label>
            <select
              value={selectedStepId}
              onChange={(e) => setSelectedStepId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            >
              {stepOptions.map(({ chapterTitle, step }) => (
                <option key={step.step_id} value={step.step_id}>
                  {chapterTitle} · {step.title}
                </option>
              ))}
            </select>
          </div>

          {activeStep && (activeStep.overlay_refs ?? []).length > 0 ? (
            <div>
              <label className="block text-xs text-slate-400">오버레이 항목</label>
              <select
                value={activeOverlay?.ref_id ?? ""}
                onChange={(e) => setSelectedRefId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
              >
                {(activeStep.overlay_refs ?? []).map((ref) => (
                  <option key={ref.ref_id} value={ref.ref_id}>
                    {ref.label} ({ref.ref_id})
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <button
              type="button"
              onClick={ensureEditableOverlay}
              className="w-full rounded-lg border border-amber-500/40 bg-amber-500/10 py-2 text-xs text-amber-200"
            >
              + 이 스텝에 새 BBox 오버레이 추가
            </button>
          )}

          {activeOverlay ? (
            <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">
                  페이지 (0-based): {activeOverlay.source_bbox.page_index}
                  {numPages ? ` / ${numPages - 1}` : ""}
                </span>
                <div className="flex gap-1">
                  <button
                    type="button"
                    onClick={() =>
                      updateBBox({
                        page_index: Math.max(0, activeOverlay.source_bbox.page_index - 1),
                      })
                    }
                    className="rounded border border-slate-700 px-2 py-0.5 text-slate-200"
                  >
                    -1p
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      updateBBox({
                        page_index: Math.min(
                          Math.max(0, numPages - 1),
                          activeOverlay.source_bbox.page_index + 1,
                        ),
                      })
                    }
                    className="rounded border border-slate-700 px-2 py-0.5 text-slate-200"
                  >
                    +1p
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                {(["x", "y", "w", "h"] as const).map((field) => (
                  <label key={field} className="block text-[11px] text-slate-400">
                    {field.toUpperCase()}
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      max="1"
                      value={activeOverlay.source_bbox[field]}
                      onChange={(e) => updateBBox({ [field]: Number(e.target.value) })}
                      className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                    />
                  </label>
                ))}
              </div>

              <div className="flex items-center justify-between pt-1">
                <span className="text-slate-400">블렌드 모드</span>
                <button
                  type="button"
                  onClick={() =>
                    updateBlendMode(
                      activeOverlay.source_bbox.blend_mode === "multiply" ? "normal" : "multiply",
                    )
                  }
                  className="rounded border border-slate-700 px-2 py-0.5 text-amber-300"
                >
                  {activeOverlay.source_bbox.blend_mode}
                </button>
              </div>

              <div className="flex gap-1 pt-1">
                <button
                  type="button"
                  onClick={() => nudgeBBox(-0.01, 0)}
                  className="flex-1 rounded border border-slate-700 py-1 text-slate-300"
                >
                  ←
                </button>
                <button
                  type="button"
                  onClick={() => nudgeBBox(0, -0.01)}
                  className="flex-1 rounded border border-slate-700 py-1 text-slate-300"
                >
                  ↑
                </button>
                <button
                  type="button"
                  onClick={() => nudgeBBox(0, 0.01)}
                  className="flex-1 rounded border border-slate-700 py-1 text-slate-300"
                >
                  ↓
                </button>
                <button
                  type="button"
                  onClick={() => nudgeBBox(0.01, 0)}
                  className="flex-1 rounded border border-slate-700 py-1 text-slate-300"
                >
                  →
                </button>
              </div>
            </div>
          ) : null}
        </div>

        <div className="lg:col-span-8">
          {pdfDoc ? (
            <div className="overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-2">
              <div className="mb-1.5 text-[11px] text-slate-400">
                PDF 페이지 위를 마우스로 드래그하면 선택된 스텝의 <code>source_bbox</code>가 즉시
                갱신됩니다.
              </div>
              <canvas
                ref={pageCanvasRef}
                onMouseDown={(e) => startDrag(getCanvasPoint(e))}
                onMouseMove={(e) => {
                  const canvas = pageCanvasRef.current;
                  if (canvas) moveDrag(getCanvasPoint(e), canvas.width, canvas.height);
                }}
                onMouseUp={(e) => {
                  const canvas = pageCanvasRef.current;
                  if (canvas) endDrag(getCanvasPoint(e), canvas.width, canvas.height);
                }}
                className="block max-h-[520px] w-full cursor-crosshair object-contain"
              />
            </div>
          ) : (
            <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-950 text-xs text-slate-400">
              상단 &quot;PDF 불러오기&quot;로 <code>data/raw_rulebooks/</code>의 PDF를 열면 드래그로
              BBox를 보정할 수 있습니다.
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
