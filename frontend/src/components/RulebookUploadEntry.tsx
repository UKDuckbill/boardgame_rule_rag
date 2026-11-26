"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  Check,
  FileText,
  FileUp,
  Loader2,
  X,
} from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import {
  ApiError,
  getGoogleAuthStartUrl,
  getRulebookJobStatus,
  resolveRulebookFingerprint,
  uploadRulebookPdf,
} from "@/lib/api";
import { computePdfSha256Hex, saveByodPdf } from "@/lib/idb";
import { t } from "@/lib/messages";
import type { DuplicateCandidate, GameSummary, RulebookJobStatusResponse } from "@/types/recipe";

const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;

interface RulebookUploadSheetProps {
  open: boolean;
  initialTitleHint?: string;
  games: GameSummary[];
  onClose: () => void;
}

type UploadPhase =
  | { kind: "confirm" }
  | { kind: "resolving" }
  | { kind: "uploading" }
  | { kind: "duplicate"; candidates: DuplicateCandidate[]; sha256: string }
  | {
      kind: "processing";
      gameId: string;
      slug: string;
      fileName: string;
      job: RulebookJobStatusResponse | null;
    }
  | { kind: "error"; message: string };

function formatFileSize(bytes: number): string {
  const mb = bytes / (1024 * 1024);
  if (mb >= 0.1) return `${mb.toFixed(1)}MB`;
  return `${Math.max(1, Math.round(bytes / 1024))}KB`;
}

function activeStageIndex(job: RulebookJobStatusResponse | null): number {
  const ar = job?.progress?.artifacts_ready;
  if (!ar) return job?.status === "calibrating" ? 1 : 0;
  if (job.status === "calibrated") return 4;
  if (ar.recipe_updated || ar.ontology_updated) return 3;
  if (ar.som_rendered || ar.page_pngs) return 2;
  if (ar.full_text) return 1;
  return 0;
}

export function RulebookUploadEntry({
  open,
  initialTitleHint = "",
  games,
  onClose,
}: RulebookUploadSheetProps) {
  const router = useRouter();
  const { locale, me, refreshMe } = useAssistant();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const pollCancelRef = useRef<(() => void) | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [titleHint, setTitleHint] = useState(initialTitleHint);
  const [phase, setPhase] = useState<UploadPhase>({ kind: "confirm" });
  const [notifyDone, setNotifyDone] = useState(true);

  const prevOpenRef = useRef(false);
  useEffect(() => {
    const justOpened = open && !prevOpenRef.current;
    prevOpenRef.current = open;
    if (justOpened) {
      setTitleHint(initialTitleHint);
      setPhase((prev) => (prev.kind === "error" ? { kind: "confirm" } : prev));
    }
  }, [open, initialTitleHint]);

  useEffect(() => {
    return () => {
      pollCancelRef.current?.();
      pollCancelRef.current = null;
    };
  }, []);

  const startPolling = useCallback(
    (gameId: string, slug: string, fileName: string) => {
      pollCancelRef.current?.();
      let cancelled = false;
      const poll = async () => {
        if (cancelled) return;
        try {
          const status = await getRulebookJobStatus(gameId);
          if (cancelled) return;
          if (status.status === "calibrated") {
            void refreshMe();
            if (
              notifyDone &&
              typeof window !== "undefined" &&
              "Notification" in window &&
              Notification.permission === "granted"
            ) {
              new Notification(t(locale, "home.brand"), {
                body: `${status.title_ko ?? fileName} 가이드가 완성되었습니다.`,
              });
            }
            router.push(`/games/${status.slug || slug}`);
            return;
          }
          setPhase({ kind: "processing", gameId, slug, fileName, job: status });
        } catch {
          // Retry smoothly on transient network blip
        }
        if (!cancelled) {
          timer = window.setTimeout(poll, 3000);
        }
      };
      let timer = window.setTimeout(poll, 1500);
      pollCancelRef.current = () => {
        cancelled = true;
        window.clearTimeout(timer);
      };
    },
    [locale, notifyDone, refreshMe, router],
  );

  const handleFileChosen = async (file: File | null) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
      setPhase({
        kind: "error",
        message:
          locale === "en" ? "Only PDF files can be uploaded." : "PDF 파일만 올릴 수 있어요.",
      });
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setPhase({
        kind: "error",
        message:
          locale === "en"
            ? "File is too large (max 50MB)."
            : "파일이 너무 커요 (최대 50MB).",
      });
      return;
    }

    setSelectedFile(file);
    setPhase({ kind: "resolving" });
    try {
      const bytes = await file.arrayBuffer();
      const header = new TextDecoder("ascii").decode(bytes.slice(0, 5));
      if (!header.startsWith("%PDF-")) {
        setPhase({
          kind: "error",
          message:
            locale === "en"
              ? "Could not read this PDF file. Please upload a valid rulebook PDF."
              : "룰북 글자를 읽을 수 없었어요. 올바른 PDF 파일인지 확인해 주세요.",
        });
        return;
      }

      const sha256 = await computePdfSha256Hex(bytes);
      const resolved = await resolveRulebookFingerprint({
        filename: file.name,
        pdf_sha256: sha256,
        title_hint: titleHint || undefined,
      });
      if (resolved.matched && resolved.game_id && resolved.slug) {
        await saveByodPdf({
          gameId: resolved.game_id,
          fileName: file.name,
          sha256,
          bytes,
          savedAt: Date.now(),
        });
        router.push(`/games/${resolved.slug}`);
        return;
      }
      setPhase({ kind: "confirm" });
    } catch {
      setPhase({ kind: "confirm" });
    }
  };

  const executeUpload = async (allowDuplicate: boolean) => {
    if (!selectedFile) {
      fileInputRef.current?.click();
      return;
    }
    if (!me?.authenticated) {
      setPhase({
        kind: "error",
        message: t(locale, "upload.loginRequiredUpload"),
      });
      return;
    }

    setPhase({ kind: "uploading" });
    try {
      const bytes = await selectedFile.arrayBuffer();
      const sha256 = await computePdfSha256Hex(bytes);
      const result = await uploadRulebookPdf({
        bytes,
        filename: selectedFile.name,
        pdfSha256: sha256,
        titleHint: titleHint.trim() || undefined,
        allowDuplicate,
      });

      if (result.status === "duplicate_confirm" && result.duplicate_candidates?.length) {
        setPhase({
          kind: "duplicate",
          candidates: result.duplicate_candidates,
          sha256,
        });
        return;
      }

      await saveByodPdf({
        gameId: result.game_id,
        fileName: selectedFile.name,
        sha256,
        bytes,
        savedAt: Date.now(),
      });
      void refreshMe();

      if (result.cache_hit || result.status === "ready") {
        router.push(`/games/${result.slug}`);
        return;
      }

      if (
        notifyDone &&
        typeof window !== "undefined" &&
        "Notification" in window &&
        Notification.permission === "default"
      ) {
        void Notification.requestPermission().catch(() => {});
      }

      setPhase({
        kind: "processing",
        gameId: result.game_id,
        slug: result.slug,
        fileName: selectedFile.name,
        job: null,
      });
      startPolling(result.game_id, result.slug, selectedFile.name);
    } catch (err) {
      if (err instanceof ApiError && err.code === "login_required") {
        setPhase({ kind: "error", message: t(locale, "upload.loginRequiredUpload") });
        return;
      }
      setPhase({
        kind: "error",
        message:
          err instanceof Error
            ? err.message
            : locale === "en"
              ? "Failed to create guide from PDF."
              : "설명을 만들지 못했어요.",
      });
    }
  };

  if (!open) return null;

  const uploadUsed = me?.quota.upload_used ?? 0;
  const uploadLimit = me?.quota.upload_limit ?? 0;

  // Screen 03 — Dedicated Waiting View (no ads, no dev telemetry)
  if (phase.kind === "processing") {
    const pos = phase.job?.queue_position;
    const waitMinutes = phase.job?.estimated_wait_minutes ?? (pos ? pos * 5 : 5);
    const stageIdx = activeStageIndex(phase.job);
    const stages = [
      t(locale, "upload.stageReceipt"),
      t(locale, "upload.stageText"),
      t(locale, "upload.stageComponents"),
      t(locale, "upload.stageChapters"),
      t(locale, "upload.stageVerify"),
    ];
    const progressPct = Math.min(95, Math.max(8, (stageIdx + 1) * 18));

    return (
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t(locale, "upload.processingTitle")}
        className="fixed inset-0 z-50 flex flex-col bg-[#0F1012] text-[#F4F2EE]"
      >
        <div className="mx-auto flex h-full w-full max-w-md flex-col">
          <header className="flex items-center justify-between px-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              aria-label={t(locale, "home.back")}
              className="flex h-11 w-11 items-center justify-center rounded-full text-[#F4F2EE] hover:bg-[#17181B]"
            >
              <ArrowLeft className="h-5 w-5" />
            </button>
            <span className="text-[15px] font-bold">{t(locale, "upload.processingTitle")}</span>
            <span className="w-11" />
          </header>

          <section className="mx-4 mt-4 flex flex-col gap-3 rounded-[18px] border border-[#2A2C31] bg-[#17181B] p-[18px]">
            <div className="flex items-center gap-3">
              <Loader2 className="h-5 w-5 shrink-0 animate-spin text-[#F2B33D]" />
              <div className="min-w-0 flex-1">
                <div className="text-[15px] font-bold">
                  {pos && pos > 1
                    ? t(locale, "upload.queuePosition", { pos })
                    : t(locale, "upload.processingNow")}
                </div>
                <div className="mt-0.5 truncate text-xs text-[#A3A6AD]">
                  {phase.fileName}
                  {phase.job?.progress?.total_pages
                    ? ` · ${phase.job.progress.total_pages}${locale === "en" ? "p" : "쪽"}`
                    : ""}
                </div>
              </div>
              <span className="shrink-0 text-[13px] font-bold text-[#F2B33D]">
                {pos ? t(locale, "upload.etaMinutes", { minutes: waitMinutes }) : t(locale, "upload.etaDefault")}
              </span>
            </div>

            <div className="h-1.5 overflow-hidden rounded-full bg-[#2A2C31]">
              <div
                className="h-full rounded-full bg-[#F2B33D] transition-all duration-500"
                style={{ width: `${progressPct}%` }}
              />
            </div>

            <div className="grid grid-cols-5 gap-1 text-center text-[11px] text-[#8B8F97]">
              {stages.map((label, idx) => (
                <span
                  key={label}
                  className={idx <= stageIdx ? "font-bold text-[#F4F2EE]" : ""}
                >
                  {label}
                </span>
              ))}
            </div>
          </section>

          <section className="mx-4 mt-5 flex flex-col gap-3 rounded-[18px] border border-dashed border-[#3A3D44] p-[18px]">
            <span className="text-[15px] font-bold">{t(locale, "upload.whileWaitingTitle")}</span>
            <ul className="flex flex-col gap-2.5 text-[13px] leading-relaxed text-[#C9CBD0]">
              <li className="flex gap-2.5">
                <span className="font-bold text-[#F2B33D]">1</span>
                <span>{t(locale, "upload.whileWaiting1")}</span>
              </li>
              <li className="flex gap-2.5">
                <span className="font-bold text-[#F2B33D]">2</span>
                <span>{t(locale, "upload.whileWaiting2")}</span>
              </li>
              <li className="flex gap-2.5">
                <span className="font-bold text-[#F2B33D]">3</span>
                <span>{t(locale, "upload.whileWaiting3")}</span>
              </li>
            </ul>
            <span className="text-xs text-[#8B8F97]">
              {t(locale, "upload.quotaFooter", { used: uploadUsed, limit: uploadLimit })}
            </span>
          </section>

          <div className="flex-1" />

          <footer className="flex flex-col gap-3 p-4">
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 text-sm text-[#C9CBD0]">
              <span className="flex flex-col gap-0.5">
                <span>{t(locale, "upload.notifyWhenDone")}</span>
                <span className="text-xs text-[#8B8F97]">{t(locale, "upload.notifyHint")}</span>
              </span>
              <input
                type="checkbox"
                checked={notifyDone}
                onChange={(e) => setNotifyDone(e.target.checked)}
                className="h-5 w-5 accent-[#F2B33D]"
              />
            </label>
            <button
              type="button"
              onClick={onClose}
              className="flex h-14 items-center justify-center rounded-2xl border border-[#3A3D44] text-base font-bold text-[#F4F2EE] hover:border-[#F2B33D]"
            >
              {t(locale, "upload.browseOtherGames")}
            </button>
            <p className="text-center text-xs text-[#8B8F97]">
              {t(locale, "upload.privacyFooter")}
            </p>
          </footer>
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 sm:items-center sm:p-4">
      <input
        ref={fileInputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(e) => {
          void handleFileChosen(e.target.files?.[0] ?? null);
          e.currentTarget.value = "";
        }}
      />

      <section
        role="dialog"
        aria-modal="true"
        aria-label={t(locale, "upload.sheetTitle")}
        className="w-full max-w-md rounded-t-[22px] border border-[#2A2C31] bg-[#141518] px-5 pb-7 pt-3 text-[#F4F2EE] shadow-2xl sm:rounded-[22px]"
      >
        <div className="mb-3 flex items-center justify-between">
          <span className="mx-auto h-1.5 w-10 rounded-full bg-[#3A3D44] sm:hidden" />
          <button
            type="button"
            onClick={onClose}
            aria-label={t(locale, "onboarding.close")}
            className="ml-auto flex h-11 w-11 items-center justify-center rounded-full text-[#A3A6AD] hover:bg-[#1E2024]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Panel 2: Error View */}
        {phase.kind === "error" && (
          <div className="flex flex-col items-center gap-4 py-4 text-center">
            <div className="flex h-16 w-16 items-center justify-center rounded-full bg-[#2E1D1B]">
              <AlertCircle className="h-8 w-8 text-[#F08A80]" />
            </div>
            <div className="space-y-1.5">
              <h2 className="text-xl font-bold">{phase.message}</h2>
              <p className="text-sm text-[#7FD1A8]">{t(locale, "upload.failRefundNotice")}</p>
            </div>
            <div className="mt-2 flex w-full flex-col gap-2.5">
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="flex h-[54px] items-center justify-center rounded-2xl bg-[#F2B33D] text-base font-bold text-[#1A1406]"
              >
                {t(locale, "upload.retryOtherFile")}
              </button>
              <button
                type="button"
                onClick={() => setPhase({ kind: "confirm" })}
                className="flex h-[54px] items-center justify-center rounded-2xl border border-[#2A2C31] text-[15px] text-[#F4F2EE]"
              >
                {t(locale, "upload.retrySame")}
              </button>
            </div>
          </div>
        )}

        {/* Panel 3: Duplicate Confirmation (Screen 17) */}
        {phase.kind === "duplicate" && (
          <div className="flex flex-col gap-3.5">
            <h2 className="text-lg font-bold">{t(locale, "upload.duplicateTitle")}</h2>
            {phase.candidates.map((cand) => {
              const title = locale === "en" ? cand.title_en : cand.title_ko;
              return (
                <div
                  key={cand.game_id}
                  className="flex items-center gap-3 rounded-[14px] bg-[#1E2024] p-3"
                >
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[10px] bg-[#2A2418] text-lg font-black text-[#F2B33D]">
                    {title.slice(0, 1)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[15px] font-bold">
                      {title}
                      {cand.edition && cand.edition !== "base" ? ` · ${cand.edition}` : ""}
                    </div>
                    <div className="truncate text-xs text-[#A3A6AD]">
                      {selectedFile?.name} · {cand.publisher ?? ""}
                    </div>
                  </div>
                </div>
              );
            })}
            <p className="text-[13px] leading-relaxed text-[#A3A6AD]">
              {t(locale, "upload.duplicateDesc")}
            </p>
            <button
              type="button"
              onClick={async () => {
                const target = phase.candidates[0];
                if (selectedFile && target) {
                  const bytes = await selectedFile.arrayBuffer();
                  await saveByodPdf({
                    gameId: target.game_id,
                    fileName: selectedFile.name,
                    sha256: phase.sha256,
                    bytes,
                    savedAt: Date.now(),
                  });
                }
                if (target) {
                  router.push(`/games/${target.slug}`);
                }
              }}
              className="flex h-[54px] items-center justify-center gap-2 rounded-2xl bg-[#F2B33D] text-base font-bold text-[#1A1406]"
            >
              <Check className="h-4 w-4" />
              {t(locale, "upload.openExisting")}
            </button>
            <button
              type="button"
              onClick={() => void executeUpload(true)}
              className="flex min-h-[48px] items-center justify-center rounded-2xl border border-[#2A2C31] px-3 text-sm text-[#F4F2EE] hover:border-[#F2B33D]"
            >
              {t(locale, "upload.createNewVariant")}
            </button>
            <span className="text-center text-xs text-[#8B8F97]">
              {t(locale, "upload.variantHint")}
            </span>
          </div>
        )}

        {/* Panel 1: Pre-Upload Confirmation Sheet */}
        {(phase.kind === "confirm" || phase.kind === "resolving" || phase.kind === "uploading") && (
          <div className="flex flex-col gap-4">
            <h2 className="text-lg font-bold">{t(locale, "upload.sheetTitle")}</h2>

            <div className="flex items-center gap-3 rounded-[14px] bg-[#1E2024] p-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] bg-[#2A2418]">
                <FileText className="h-5 w-5 text-[#F2B33D]" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate text-[15px] font-bold">
                  {selectedFile ? selectedFile.name : t(locale, "upload.selectPdfFirst")}
                </div>
                <div className="text-xs text-[#A3A6AD]">
                  {selectedFile
                    ? formatFileSize(selectedFile.size)
                    : `${games.length}${locale === "en" ? " games indexed locally" : "개 게임 검색 가능"}`}
                </div>
              </div>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="min-h-[44px] px-2.5 text-[13px] font-medium text-[#F2B33D] hover:text-[#FFD27A]"
              >
                {selectedFile ? t(locale, "upload.changeFile") : t(locale, "upload.pickFile")}
              </button>
            </div>

            <div className="flex flex-col gap-1.5">
              <label htmlFor="upload-title-hint" className="text-[13px] text-[#C9CBD0]">
                {t(locale, "upload.gameNameLabel")}{" "}
                <span className="text-[#8B8F97]">{t(locale, "upload.gameNameOptional")}</span>
              </label>
              <input
                id="upload-title-hint"
                type="text"
                value={titleHint}
                onChange={(e) => setTitleHint(e.target.value)}
                placeholder={t(locale, "upload.gameNamePlaceholder")}
                className="h-[50px] rounded-[14px] border border-[#2A2C31] bg-[#1E2024] px-3.5 text-[15px] text-[#F4F2EE] outline-none focus:border-[#F2B33D]"
              />
            </div>

            <p className="text-xs leading-relaxed text-[#8B8F97]">
              {t(locale, "upload.localPrivacyNote")}{" "}
              {me?.authenticated ? t(locale, "upload.quotaLine", { used: uploadUsed, limit: uploadLimit }) : ""}
            </p>

            {!me?.authenticated && selectedFile ? (
              <a
                href={getGoogleAuthStartUrl()}
                className="flex h-[54px] items-center justify-center rounded-2xl bg-[#F2B33D] text-base font-bold text-[#1A1406]"
              >
                {t(locale, "upload.loginRequiredUpload")}
              </a>
            ) : (
              <button
                type="button"
                disabled={phase.kind !== "confirm"}
                onClick={() => void executeUpload(false)}
                className="flex h-[54px] items-center justify-center gap-2 rounded-2xl bg-[#F2B33D] text-base font-bold text-[#1A1406] disabled:opacity-60"
              >
                {phase.kind !== "confirm" ? (
                  <Loader2 className="h-5 w-5 animate-spin" />
                ) : (
                  <FileUp className="h-5 w-5" />
                )}
                {selectedFile ? t(locale, "upload.startBuild") : t(locale, "upload.pickFile")}
              </button>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
