"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Focus, Layers, RotateCcw, Table2, ZoomIn, ZoomOut } from "lucide-react";

import { IconKit } from "@/components/CanvasOverlay/IconKit";
import { PdfCanvasOverlay } from "@/components/CanvasOverlay/PdfCanvasOverlay";
import { useAssistant } from "@/context/AssistantContext";
import type { UseByodPdfReturn } from "@/hooks/useByodPdf";
import { formatPlayersCount, pickText } from "@/lib/i18n";
import {
  buildTabletopScene,
  clampCamera,
  computePdfRenderScale,
  computeSubCropCells,
  DEFAULT_CAMERA,
  focusOnItem,
  hitTestTabletopItem,
  resolveStepCamera,
  SEAT_BADGE_HEIGHT,
  SEAT_BADGE_WIDTH,
  TABLETOP_LOGICAL_HEIGHT,
  TABLETOP_LOGICAL_WIDTH,
  type TabletopCamera,
} from "@/lib/tabletop-scene";
import type { OfficialPdfInfo, SlideStep } from "@/types/recipe";

interface TabletopStageProps {
  gameTitle: string;
  chapterTitle: string;
  steps: SlideStep[];
  activeIndex: number;
  playerCount: number;
  officialPdf: OfficialPdfInfo;
  pdfController: UseByodPdfReturn;
}

export function TabletopStage({
  gameTitle,
  chapterTitle,
  steps,
  activeIndex,
  playerCount,
  officialPdf,
  pdfController,
}: TabletopStageProps) {
  const { locale } = useAssistant();
  const isEn = locale === "en";
  const [viewMode, setViewMode] = useState<"tabletop" | "rulebook">("tabletop");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragRef = useRef<{
    startX: number;
    startY: number;
    camX: number;
    camY: number;
    moved: boolean;
  } | null>(null);

  const activeStep = steps[activeIndex];

  const scene = useMemo(
    () => buildTabletopScene(steps, activeIndex, playerCount, locale),
    [steps, activeIndex, playerCount, locale],
  );

  const [camera, setCamera] = useState<TabletopCamera>(DEFAULT_CAMERA);

  useEffect(() => {
    setCamera(resolveStepCamera(activeStep, scene));
  }, [activeStep, scene]);

  const { pdfDoc, getOrRenderCrop } = pdfController;

  const focusableBoards = useMemo(
    () =>
      scene.items.filter(
        (item) =>
          (item.layer === "board" || item.layer === "zone") &&
          (!item.seatNumber || item.seatNumber === 1),
      ),
    [scene.items],
  );

  const listedItems = useMemo(
    () => scene.items.filter((item) => !item.seatNumber || item.seatNumber === 1),
    [scene.items],
  );

  const selectedItem = useMemo(
    () =>
      scene.items.find((item) => item.id === camera.focusedItemId) ??
      scene.items.find((item) => item.isCurrentStep) ??
      scene.items[0] ??
      null,
    [scene.items, camera.focusedItemId],
  );

  useEffect(() => {
    if (viewMode !== "tabletop") return;
    const canvas = canvasRef.current;
    if (!canvas) return;

    let cancelled = false;
    const drawTable = async () => {
      const targetCtx = canvas.getContext("2d");
      if (!targetCtx) return;

      const logicalW = TABLETOP_LOGICAL_WIDTH;
      const logicalH = TABLETOP_LOGICAL_HEIGHT;
      const dpr = Math.min(2, window.devicePixelRatio || 1);

      // Render into an offscreen buffer first so cancelled async crop fetches
      // never paint stale fallback rects onto the visible tabletop canvas.
      const bufferCanvas = document.createElement("canvas");
      bufferCanvas.width = logicalW * dpr;
      bufferCanvas.height = logicalH * dpr;
      const ctx = bufferCanvas.getContext("2d");
      if (!ctx) return;

      // Base background
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = "#1c1917";
      ctx.fillRect(0, 0, logicalW, logicalH);

      // Apply camera transform around viewport center
      ctx.save();
      ctx.translate(logicalW / 2, logicalH / 2);
      ctx.scale(camera.zoom, camera.zoom);
      ctx.translate(-camera.centerX * logicalW, -camera.centerY * logicalH);
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = "high";

      // 1. Virtual Tabletop Surface (wood rim + dark felt playmat)
      const pad = 16;
      ctx.fillStyle = "#0b3b2e";
      ctx.beginPath();
      ctx.roundRect(pad, pad, logicalW - pad * 2, logicalH - pad * 2, 22);
      ctx.fill();
      ctx.strokeStyle = "rgba(245, 158, 11, 0.25)";
      ctx.lineWidth = 2 / camera.zoom;
      ctx.stroke();

      // Center Shared Play Zone ring (clean boundary, no text watermark)
      ctx.save();
      ctx.strokeStyle = "rgba(255, 255, 255, 0.14)";
      ctx.lineWidth = 1.5 / camera.zoom;
      ctx.setLineDash([6, 6]);
      ctx.beginPath();
      ctx.roundRect(156, 130, 648, 286, 18);
      ctx.stroke();
      ctx.restore();

      // Render PDF at DPR/viewport-aware resolution (capped <= 2.0 on mobile viewports)
      const pdfScale = computePdfRenderScale(camera.zoom, window.innerWidth, dpr);

      // 2. Cumulative Layered Components (boards -> zones -> pieces -> tokens)
      for (const item of scene.items) {
        if (cancelled) return;
        const cx = item.x * logicalW;
        const cy = item.y * logicalH;
        const boxW = item.w * logicalW;
        const boxH = item.h * logicalH;
        const dx = cx - boxW / 2;
        const dy = cy - boxH / 2;
        const isBoard = item.layer === "board";
        const isFocused = camera.focusedItemId === item.id;
        const isDimmed = Boolean(camera.dimOthers && camera.focusedItemId && !isFocused);
        const subCrops =
          item.ref.sub_crops && item.ref.sub_crops.length > 0 ? item.ref.sub_crops : null;

        ctx.save();
        if (isDimmed) {
          ctx.globalAlpha = 0.34;
        } else if (!item.isCurrentStep) {
          ctx.globalAlpha = isBoard ? 0.96 : 0.86;
        }

        ctx.shadowColor = "rgba(0, 0, 0, 0.52)";
        ctx.shadowBlur = isBoard ? 16 : 10;
        ctx.shadowOffsetY = isBoard ? 6 : 4;
        ctx.fillStyle = subCrops
          ? "rgba(15, 23, 42, 0.72)"
          : isBoard && item.ref.source_bbox.blend_mode === "normal"
            ? "#0f172a"
            : "#f8fafc";
        ctx.beginPath();
        ctx.roundRect(dx, dy, boxW, boxH, isBoard ? 14 : 10);
        ctx.fill();
        ctx.restore();

        let drewSprite = false;
        if (pdfDoc && subCrops) {
          const loadedSprites: Array<{
            spriteCanvas: HTMLCanvasElement;
            sw: number;
            sh: number;
            blendMode: "normal" | "multiply";
          }> = [];
          for (const bb of subCrops) {
            const spriteCanvas = await getOrRenderCrop(bb, pdfScale);
            if (cancelled) return;
            if (!spriteCanvas) continue;
            loadedSprites.push({
              spriteCanvas,
              sw: Math.max(8, spriteCanvas.width),
              sh: Math.max(8, spriteCanvas.height),
              blendMode: bb.blend_mode,
            });
          }
          if (!cancelled && loadedSprites.length > 0) {
            const cells = computeSubCropCells(
              dx,
              dy,
              boxW,
              boxH,
              loadedSprites,
              item.ref.sub_crop_cols,
              3,
              4,
            );
            for (const cell of cells) {
              const sp = loadedSprites[cell.index];
              if (!sp) continue;
              ctx.save();
              if (isDimmed) {
                ctx.globalAlpha = 0.36;
              } else if (!item.isCurrentStep) {
                ctx.globalAlpha = isBoard ? 0.96 : 0.92;
              }
              ctx.beginPath();
              ctx.roundRect(cell.dx, cell.dy, cell.dw, cell.dh, 4);
              ctx.clip();
              if (sp.blendMode === "multiply") {
                ctx.fillStyle = "#f8fafc";
                ctx.fillRect(cell.dx, cell.dy, cell.dw, cell.dh);
                ctx.globalCompositeOperation = "multiply";
              }
              ctx.drawImage(
                sp.spriteCanvas,
                0,
                0,
                sp.spriteCanvas.width,
                sp.spriteCanvas.height,
                cell.dx,
                cell.dy,
                cell.dw,
                cell.dh,
              );
              ctx.restore();

              ctx.save();
              if (isDimmed) ctx.globalAlpha = 0.36;
              ctx.strokeStyle = "rgba(255, 255, 255, 0.28)";
              ctx.lineWidth = 1 / camera.zoom;
              ctx.beginPath();
              ctx.roundRect(cell.dx, cell.dy, cell.dw, cell.dh, 4);
              ctx.stroke();
              ctx.restore();
            }
            drewSprite = true;
          }
        } else if (pdfDoc) {
          const spriteCanvas = await getOrRenderCrop(item.ref.source_bbox, pdfScale);
          if (cancelled) return;
          if (spriteCanvas) {
            const sw = Math.max(12, spriteCanvas.width);
            const sh = Math.max(12, spriteCanvas.height);

            const padding = 4;
            const fit = Math.max(
              0.01,
              Math.min(Math.max(4, boxW - padding) / sw, Math.max(4, boxH - padding) / sh),
            );
            const dw = sw * fit;
            const dh = sh * fit;
            const drawX = cx - dw / 2;
            const drawY = cy - dh / 2;

            ctx.save();
            if (isDimmed) {
              ctx.globalAlpha = 0.36;
            } else if (!item.isCurrentStep) {
              ctx.globalAlpha = isBoard ? 0.96 : 0.88;
            }
            if (item.ref.source_bbox.blend_mode === "multiply") {
              ctx.fillStyle = "#f8fafc";
              ctx.fillRect(drawX, drawY, dw, dh);
              ctx.globalCompositeOperation = "multiply";
            }
            ctx.drawImage(spriteCanvas, 0, 0, spriteCanvas.width, spriteCanvas.height, drawX, drawY, dw, dh);
            ctx.restore();
            drewSprite = true;
          }
        }

        if (cancelled) return;
        if (!drewSprite) {
          ctx.save();
          if (isDimmed) ctx.globalAlpha = 0.36;
          if (subCrops) {
            const cells = computeSubCropCells(
              dx,
              dy,
              boxW,
              boxH,
              subCrops.map((bb) => ({ sw: bb.w * 850, sh: bb.h * 1100 })),
              item.ref.sub_crop_cols,
              6,
              5,
            );
            for (const cell of cells) {
              ctx.fillStyle = item.ref.fallback_icon.color_hex;
              ctx.beginPath();
              ctx.roundRect(cell.dx, cell.dy, cell.dw, cell.dh, 4);
              ctx.fill();
              ctx.strokeStyle = "rgba(255, 255, 255, 0.3)";
              ctx.lineWidth = 1 / camera.zoom;
              ctx.stroke();
            }
          } else {
            ctx.fillStyle = item.ref.fallback_icon.color_hex;
            ctx.beginPath();
            const innerW = Math.max(4, boxW - 12);
            const innerH = Math.max(4, boxH - 12);
            ctx.roundRect(dx + 6, dy + 6, innerW, innerH, Math.min(8, innerW / 2, innerH / 2));
            ctx.fill();
            ctx.fillStyle = "#020617";
            ctx.font = isBoard ? "700 13px system-ui, sans-serif" : "700 11px system-ui, sans-serif";
            ctx.textAlign = "center";
            ctx.fillText(
              pickText(
                item.ref.fallback_icon.short_label,
                item.ref.fallback_icon.short_label_en,
                locale,
              ),
              cx,
              cy + 3,
            );
          }
          ctx.restore();
        }

        // Spotlight / Active Ring + Labels
        ctx.save();
        if (isDimmed) ctx.globalAlpha = 0.45;
        if (isFocused) {
          ctx.strokeStyle = "#38bdf8";
          ctx.lineWidth = 3 / camera.zoom;
          ctx.shadowColor = "rgba(56, 189, 248, 0.8)";
          ctx.shadowBlur = 16;
          ctx.beginPath();
          ctx.roundRect(dx, dy, boxW, boxH, isBoard ? 14 : 10);
          ctx.stroke();
        } else if (item.isCurrentStep) {
          ctx.strokeStyle = "#f59e0b";
          ctx.lineWidth = (isBoard ? 3 : 2.5) / camera.zoom;
          ctx.shadowColor = "rgba(245, 158, 11, 0.7)";
          ctx.shadowBlur = 14;
          ctx.beginPath();
          ctx.roundRect(dx, dy, boxW, boxH, isBoard ? 14 : 10);
          ctx.stroke();
        } else if (isBoard) {
          ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
          ctx.lineWidth = 1.5 / camera.zoom;
          ctx.beginPath();
          ctx.roundRect(dx, dy, boxW, boxH, 14);
          ctx.stroke();
        }
        ctx.restore();
      }

      // 3. Dynamic Player Seats drawn above boards/pieces to prevent edge occlusion
      for (const seat of scene.seats) {
        const sx = seat.x * logicalW;
        const sy = seat.y * logicalH;
        const seatW = SEAT_BADGE_WIDTH;
        const seatH = SEAT_BADGE_HEIGHT;
        ctx.save();
        if (camera.dimOthers && camera.focusedItemId) {
          ctx.globalAlpha = 0.55;
        }
        ctx.fillStyle =
          seat.seatNumber === 1 ? "rgba(245, 158, 11, 0.24)" : "rgba(15, 23, 42, 0.85)";
        ctx.strokeStyle = seat.seatNumber === 1 ? "#f59e0b" : "rgba(148, 163, 184, 0.55)";
        ctx.lineWidth = (seat.seatNumber === 1 ? 2 : 1.5) / camera.zoom;
        ctx.beginPath();
        ctx.roundRect(sx - seatW / 2, sy - seatH / 2, seatW, seatH, 10);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = seat.seatNumber === 1 ? "#fde68a" : "#f1f5f9";
        ctx.font = "700 14px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(seat.label, sx, sy);
        ctx.restore();
      }

      // 4. Action Flow Arrows
      for (const arrow of scene.arrows) {
        const fx = arrow.fromX * logicalW;
        const fy = arrow.fromY * logicalH;
        const tx = arrow.toX * logicalW;
        const ty = arrow.toY * logicalH;

        ctx.save();
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 3 / camera.zoom;
        ctx.setLineDash([8, 5]);
        ctx.beginPath();
        ctx.moveTo(fx, fy);
        ctx.lineTo(tx, ty);
        ctx.stroke();

        const angle = Math.atan2(ty - fy, tx - fx);
        ctx.setLineDash([]);
        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        ctx.moveTo(tx, ty);
        ctx.lineTo(
          tx - 12 * Math.cos(angle - Math.PI / 6),
          ty - 12 * Math.sin(angle - Math.PI / 6),
        );
        ctx.lineTo(
          tx - 12 * Math.cos(angle + Math.PI / 6),
          ty - 12 * Math.sin(angle + Math.PI / 6),
        );
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }

      ctx.restore();
      if (cancelled) return;
      if (canvas.width !== logicalW * dpr || canvas.height !== logicalH * dpr) {
        canvas.width = logicalW * dpr;
        canvas.height = logicalH * dpr;
      }
      targetCtx.setTransform(1, 0, 0, 1, 0, 0);
      targetCtx.drawImage(bufferCanvas, 0, 0);
    };

    void drawTable();
    return () => {
      cancelled = true;
    };
  }, [viewMode, scene, camera, pdfDoc, getOrRenderCrop, locale]);

  const handleCanvasPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    dragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      camX: camera.centerX,
      camY: camera.centerY,
      moved: false,
    };
  };

  const handleCanvasPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    const canvas = canvasRef.current;
    if (!drag || !canvas || camera.zoom <= 1.01) return;
    const dxPx = e.clientX - drag.startX;
    const dyPx = e.clientY - drag.startY;
    if (Math.hypot(dxPx, dyPx) > 5) {
      drag.moved = true;
      const rect = canvas.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      setCamera((prev) =>
        clampCamera({
          ...prev,
          centerX: drag.camX - dxPx / (rect.width * prev.zoom),
          centerY: drag.camY - dyPx / (rect.height * prev.zoom),
        }),
      );
    }
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || viewMode !== "tabletop") return;
    const onWheel = (e: WheelEvent) => {
      if (Math.abs(e.deltaY) < 2) return;
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.25 : -0.25;
      setCamera((prev) => clampCamera({ ...prev, zoom: prev.zoom + delta }));
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      canvas.removeEventListener("wheel", onWheel);
    };
  }, [viewMode]);

  const handleCanvasPointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (drag?.moved) return;

    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const normX = (e.clientX - rect.left) / rect.width;
    const normY = (e.clientY - rect.top) / rect.height;
    const hit = hitTestTabletopItem(scene, normX, normY, camera);
    if (!hit) {
      setCamera(DEFAULT_CAMERA);
      return;
    }
    if (camera.focusedItemId === hit.id && camera.zoom > 1.2) {
      setCamera(DEFAULT_CAMERA);
    } else {
      setCamera(focusOnItem(hit));
    }
  };

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-slate-400">
          {chapterTitle} ·{" "}
          <span className="font-semibold text-slate-200">
            {activeStep ? pickText(activeStep.title, activeStep.title_en, locale) : ""}
          </span>
          <span className="ml-2 text-slate-500">
            ({isEn ? `${scene.items.length} items` : `기물 ${scene.items.length}개`} ·{" "}
            {formatPlayersCount(playerCount, locale)} · {isEn ? "Zoom" : "줌"}{" "}
            {camera.zoom.toFixed(1)}x)
          </span>
        </div>

        <div className="inline-flex rounded-xl border border-slate-700 bg-slate-950 p-1 text-xs">
          <button
            type="button"
            onClick={() => setViewMode("tabletop")}
            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-medium transition ${
              viewMode === "tabletop"
                ? "bg-emerald-500 text-slate-950"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Table2 className="h-3.5 w-3.5" />
            {isEn ? "Tabletop Setup View" : "테이블탑 세팅 뷰"}
          </button>
          <button
            type="button"
            onClick={() => setViewMode("rulebook")}
            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-medium transition ${
              viewMode === "rulebook"
                ? "bg-amber-500 text-slate-950"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            {isEn ? "Rulebook Crop View" : "룰북 원본 크롭 뷰"}
          </button>
        </div>
      </div>

      {viewMode === "tabletop" ? (
        <>
          {pdfController.pdfError ? (
            <div
              role="alert"
              className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200"
            >
              {pdfController.pdfError}
            </div>
          ) : null}

          {/* Camera Focus & Zoom Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800/80 bg-slate-900/60 px-3 py-1.5 text-[11px]">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-slate-400">
                <Focus className="h-3.5 w-3.5 text-sky-400" />
                {isEn ? "Camera Focus:" : "카메라 포커스:"}
              </span>
              <button
                type="button"
                onClick={() => setCamera(DEFAULT_CAMERA)}
                className={`rounded-lg px-2 py-0.5 font-medium transition ${
                  camera.zoom <= 1.05
                    ? "bg-sky-500 text-slate-950"
                    : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500"
                }`}
              >
                {isEn ? "Full Table" : "전체 테이블"}
              </button>
              {focusableBoards.map((board) => (
                <button
                  key={board.id}
                  type="button"
                  onClick={() => setCamera(focusOnItem(board))}
                  className={`rounded-lg px-2 py-0.5 font-medium transition ${
                    camera.focusedItemId === board.id
                      ? "bg-sky-500 text-slate-950"
                      : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-sky-500/50"
                  }`}
                >
                  {board.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-label={isEn ? "Zoom out" : "축소"}
                onClick={() =>
                  setCamera((prev) => clampCamera({ ...prev, zoom: prev.zoom - 0.35 }))
                }
                className="rounded border border-slate-700 bg-slate-950 p-1 text-slate-300 hover:text-white"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                aria-label={isEn ? "Zoom in" : "확대"}
                onClick={() =>
                  setCamera((prev) => clampCamera({ ...prev, zoom: prev.zoom + 0.35 }))
                }
                className="rounded border border-slate-700 bg-slate-950 p-1 text-slate-300 hover:text-white"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </button>
              {camera.zoom > 1.05 ? (
                <button
                  type="button"
                  aria-label={isEn ? "Reset camera" : "카메라 초기화"}
                  onClick={() => setCamera(DEFAULT_CAMERA)}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2 py-0.5 text-slate-300 hover:text-white"
                >
                  <RotateCcw className="h-3 w-3" /> {isEn ? "Reset" : "초기화"}
                </button>
              ) : null}
            </div>
          </div>

          <div className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 p-2 shadow-xl">
            <canvas
              ref={canvasRef}
              onPointerDown={handleCanvasPointerDown}
              onPointerMove={handleCanvasPointerMove}
              onPointerUp={handleCanvasPointerUp}
              className={`block h-auto w-full rounded-xl ${
                camera.zoom > 1.05 ? "cursor-grab active:cursor-grabbing" : "cursor-zoom-in"
              }`}
            />
            <div className="mt-1.5 flex items-center justify-between px-1 text-[11px] text-slate-500">
              <span>
                {isEn
                  ? "Click a board or piece to zoom in; click again to reset."
                  : "보드/기물을 클릭하면 해당 영역으로 줌인되며, 다시 클릭하면 전체 뷰로 복귀합니다."}
              </span>
              {camera.zoom > 1.05 ? (
                <span>{isEn ? "Drag to pan" : "드래그하여 이동 가능"}</span>
              ) : null}
            </div>
          </div>
        </>
      ) : (
        <PdfCanvasOverlay
          gameTitle={gameTitle}
          stepTitle={`${chapterTitle} · ${activeStep ? pickText(activeStep.title, activeStep.title_en, locale) : ""}`}
          overlayRefs={activeStep?.overlay_refs ?? []}
          officialPdf={officialPdf}
          rulebookPage={activeStep?.rulebook_page}
          pdfController={pdfController}
        />
      )}

      {viewMode === "tabletop" && scene.items.length > 0 ? (
        <section
          aria-label="배치된 기물 목록 및 선택 정보"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-3"
        >
          {selectedItem ? (
            <div
              aria-live="polite"
              className="mb-2.5 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sky-500/30 bg-slate-950/80 px-3 py-2 text-xs"
            >
              <div className="min-w-0 flex-1">
                <span className="font-semibold text-sky-300">{selectedItem.label}</span>
                <span className="mx-1.5 text-slate-600">·</span>
                <span className="text-slate-300">{selectedItem.stepTitle}</span>
              </div>
              <div className="flex shrink-0 items-center gap-1.5 text-[11px]">
                {selectedItem.countBadge ? (
                  <span className="rounded-full bg-amber-500/20 px-2 py-0.5 font-semibold text-amber-200">
                    {selectedItem.countBadge}
                  </span>
                ) : null}
                {scene.arrows.map((arrow, idx) => (
                  <span
                    key={`${arrow.label}-${idx}`}
                    className="rounded-full bg-sky-500/20 px-2 py-0.5 font-medium text-sky-200"
                  >
                    → {arrow.label}
                  </span>
                ))}
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
                  {selectedItem.layer} · {selectedItem.zone}
                </span>
              </div>
            </div>
          ) : null}

          <div
            className="flex flex-wrap gap-1.5"
            role="list"
            aria-label={isEn ? "Placed tabletop components" : "테이블 위 기물 목록"}
          >
            {listedItems.map((item) => {
              const isSelected = camera.focusedItemId === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setCamera(isSelected ? DEFAULT_CAMERA : focusOnItem(item))}
                  className={`inline-flex max-w-full items-center gap-1.5 rounded-lg border px-2.5 py-1 text-left text-xs transition ${
                    isSelected
                      ? "border-sky-400 bg-sky-500/20 text-sky-100"
                      : item.isCurrentStep
                        ? "border-amber-500/40 bg-amber-500/10 text-amber-100 hover:border-amber-400"
                        : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-600"
                  }`}
                >
                  <span className="truncate font-medium">{item.label}</span>
                  {item.countBadge ? (
                    <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-amber-300">
                      {item.countBadge}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </section>
      ) : null}

      {viewMode === "rulebook" && (activeStep?.overlay_refs?.length ?? 0) > 0 ? (
        <section
          aria-label="배치된 기물 목록 및 선택 정보"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-3"
        >
          <div className="mb-1.5 text-[11px] font-semibold text-amber-300">
            {isEn ? "Cropped Component Captions" : "크롭된 기물 자막 캡션"}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(activeStep?.overlay_refs ?? []).map((ref) => {
              const label = pickText(ref.label, ref.label_en, locale);
              const qty = ref.fallback_icon.quantity_label
                ? pickText(ref.fallback_icon.quantity_label, ref.fallback_icon.quantity_label_en, locale)
                : null;
              return (
                <span
                  key={ref.ref_id}
                  className="inline-flex items-center gap-2 rounded-lg border border-amber-500/35 bg-slate-950/80 px-2.5 py-1.5 text-xs text-slate-200"
                >
                  <IconKit spec={ref.fallback_icon} locale={locale} size="sm" />
                  <span className="font-medium">{label}</span>
                  {qty ? (
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-amber-300">
                      {qty}
                    </span>
                  ) : null}
                </span>
              );
            })}
          </div>
        </section>
      ) : null}
    </div>
  );
}
