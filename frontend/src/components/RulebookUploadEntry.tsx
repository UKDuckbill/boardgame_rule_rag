"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, FileUp, Loader2, PlayCircle, Sparkles } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import {
  getRulebookJobStatus,
  listRulebookJobs,
  resolveRulebookFingerprint,
  uploadRulebookPdf,
} from "@/lib/api";
import { computePdfSha256Hex, saveByodPdf } from "@/lib/idb";
import type { RulebookJobProgress, RulebookJobStatusResponse } from "@/types/recipe";

function formatDuration(sec: number | null | undefined): string {
  if (sec == null || !Number.isFinite(sec)) return "--:--";
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function computeProgressPercent(
  progress: RulebookJobProgress | null | undefined,
  jobStatus: "awaiting_subagent" | "calibrating" | undefined,
): number {
  const ar = progress?.artifacts_ready;
  if (!ar) {
    return jobStatus === "calibrating" ? 12 : 5;
  }
  let pct = jobStatus === "calibrating" ? 10 : 5;
  if (ar.full_text) pct += 15;
  if (ar.page_pngs) pct += 15;
  if (ar.som_rendered) pct += 15;
  if (ar.ontology_updated) pct += 20;
  if (ar.recipe_updated) pct += 20;
  return Math.min(95, pct);
}

type UploadFlowState =
  | { phase: "idle" }
  | { phase: "hashing"; fileName: string }
  | {
      phase: "matched";
      fileName: string;
      title: string;
      slug: string;
    }
  | {
      phase: "generating";
      fileName: string;
      stepIndex: number;
      adSecondsLeft: number;
      jobId?: string;
      jobStatus?: "awaiting_subagent" | "calibrating";
      progress?: RulebookJobProgress | null;
    }
  | {
      phase: "ready";
      fileName: string;
      title: string;
      slug: string;
      cacheHit: boolean;
    }
  | { phase: "error"; message: string };

const INGEST_STEPS_KO = [
  "1/4 룰북 언어 감지 & 공식 한국어 용어집 통일",
  "2/4 구성물 일람 크롭 & 컴포넌트 ID 확정",
  "3/4 룰 온톨로지 · 예외 규칙 · 경험 게임 비교 추출",
  "4/4 탐스크 6대 챕터 · 테이블탑 배치 & 플레이 요약 생성",
];

const INGEST_STEPS_EN = [
  "1/4 Detecting PDF language & normalizing canonical glossary",
  "2/4 Cropping component sheets & locking ref IDs",
  "3/4 Extracting rule ontology, exceptions & game anchors",
  "4/4 Building 6-chapter guide, tabletop layout & player aid",
];

export function RulebookUploadEntry() {
  const router = useRouter();
  const { locale } = useAssistant();
  const isEn = locale === "en";
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [titleHint, setTitleHint] = useState("");
  const [flow, setFlow] = useState<UploadFlowState>({ phase: "idle" });
  const [recentJobs, setRecentJobs] = useState<RulebookJobStatusResponse[]>([]);

  const pollCancelRef = useRef<(() => void) | null>(null);

  const startPollingJob = useCallback(
    (gameId: string, fileLabel: string, fallbackTitle: string) => {
      pollCancelRef.current?.();
      pollCancelRef.current = null;

      let cancelled = false;
      const pollOnce = async () => {
        if (cancelled) return;
        try {
          const job = await getRulebookJobStatus(gameId);
          if (cancelled) return;
          if (job.status === "calibrated") {
            pollCancelRef.current?.();
            pollCancelRef.current = null;
            setFlow({
              phase: "ready",
              fileName: fileLabel,
              title: isEn
                ? (job.title_en ?? fallbackTitle)
                : (job.title_ko ?? fallbackTitle),
              slug: job.slug,
              cacheHit: false,
            });
            router.refresh();
          } else if (job.status === "not_found") {
            pollCancelRef.current?.();
            pollCancelRef.current = null;
            setFlow({
              phase: "error",
              message: isEn
                ? "Upload job was removed before calibration finished."
                : "검수 대기 작업이 완료 전에 삭제되었습니다.",
            });
          } else {
            setFlow((prev) =>
              prev.phase === "generating"
                ? {
                    ...prev,
                    jobStatus:
                      job.status === "calibrating" ? "calibrating" : "awaiting_subagent",
                    progress: job.progress ?? prev.progress,
                  }
                : prev,
            );
          }
        } catch {
          // Keep polling quietly during transient restarts
        }
      };

      const intervalId = window.setInterval(() => {
        void pollOnce();
      }, 2000);
      pollCancelRef.current = () => {
        cancelled = true;
        window.clearInterval(intervalId);
      };
      void pollOnce();
    },
    [isEn, router],
  );

  useEffect(() => {
    return () => {
      pollCancelRef.current?.();
      pollCancelRef.current = null;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const syncJobs = async () => {
      const jobs = await listRulebookJobs();
      if (!active) return;
      setRecentJobs(jobs);
      const running = jobs.find(
        (job) => job.status === "calibrating" || job.status === "awaiting_subagent",
      );
      if (running) {
        const displayTitle = isEn
          ? (running.title_en ?? running.title_ko ?? running.game_id)
          : (running.title_ko ?? running.title_en ?? running.game_id);
        setFlow((prev) => {
          if (prev.phase !== "idle") return prev;
          return {
            phase: "generating",
            fileName: displayTitle,
            stepIndex: running.status === "calibrating" ? 2 : 0,
            adSecondsLeft: 10,
            jobId: running.game_id,
            jobStatus: running.status === "calibrating" ? "calibrating" : "awaiting_subagent",
            progress: running.progress ?? null,
          };
        });
        if (!pollCancelRef.current) {
          startPollingJob(running.game_id, displayTitle, displayTitle);
        }
      }
    };
    void syncJobs();
    return () => {
      active = false;
    };
  }, [isEn, startPollingJob]);

  useEffect(() => {
    if (flow.phase !== "generating") return;
    const timer = window.setInterval(() => {
      setFlow((prev) => {
        if (prev.phase !== "generating") return prev;
        return {
          ...prev,
          stepIndex: Math.min(3, prev.stepIndex + 1),
          adSecondsLeft: Math.max(0, prev.adSecondsLeft - 1),
          progress: prev.progress
            ? {
                ...prev.progress,
                elapsed_seconds: (prev.progress.elapsed_seconds ?? 0) + 1,
                heartbeat_age_seconds:
                  prev.progress.heartbeat_age_seconds != null
                    ? prev.progress.heartbeat_age_seconds + 1
                    : null,
              }
            : prev.progress,
        };
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [flow.phase]);

  const handleFileSelected = async (file: File | undefined) => {
    if (!file) return;
    pollCancelRef.current?.();
    pollCancelRef.current = null;
    if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
      setFlow({
        phase: "error",
        message: isEn ? "Only PDF rulebook files are supported." : "PDF 형식의 룰북 파일만 지원합니다.",
      });
      return;
    }

    setFlow({ phase: "hashing", fileName: file.name });
    try {
      const bytes = await file.arrayBuffer();
      const sha256 = await computePdfSha256Hex(bytes);
      const resolved = await resolveRulebookFingerprint({
        filename: file.name,
        pdf_sha256: sha256,
        title_hint: titleHint.trim() || undefined,
      });

      if (resolved.matched && resolved.game_id && resolved.slug) {
        await saveByodPdf({
          gameId: resolved.game_id,
          fileName: file.name,
          sha256,
          bytes,
          savedAt: Date.now(),
        });
        const matchedTitle = isEn
          ? (resolved.title_en ?? resolved.game_id)
          : (resolved.title_ko ?? resolved.game_id);
        setFlow({
          phase: "matched",
          fileName: file.name,
          title: matchedTitle,
          slug: resolved.slug,
        });
        router.push(`/games/${resolved.slug}`);
        return;
      }

      setFlow({
        phase: "generating",
        fileName: file.name,
        stepIndex: 0,
        adSecondsLeft: Math.max(5, Math.min(15, resolved.estimated_wait_seconds || 5)),
      });

      const uploaded = await uploadRulebookPdf({
        bytes,
        filename: file.name,
        pdfSha256: sha256,
        titleHint: titleHint.trim() || undefined,
      });

      await saveByodPdf({
        gameId: uploaded.game_id,
        fileName: file.name,
        sha256,
        bytes,
        savedAt: Date.now(),
      });

      const readyTitle = isEn ? uploaded.title_en : uploaded.title_ko;
      if (uploaded.status !== "awaiting_subagent") {
        setFlow({
          phase: "ready",
          fileName: file.name,
          title: readyTitle,
          slug: uploaded.slug,
          cacheHit: uploaded.cache_hit,
        });
        return;
      }

      setFlow((prev) =>
        prev.phase === "generating"
          ? {
              ...prev,
              stepIndex: 2,
              adSecondsLeft: Math.max(prev.adSecondsLeft, 10),
              jobId: uploaded.game_id,
            }
          : prev,
      );

      startPollingJob(uploaded.game_id, file.name, readyTitle);
    } catch (err) {
      setFlow({
        phase: "error",
        message:
          err instanceof Error
            ? err.message
            : isEn
              ? "Failed to process rulebook PDF."
              : "룰북 PDF 처리 중 오류가 발생했습니다.",
      });
    }
  };

  const progressSteps = isEn ? INGEST_STEPS_EN : INGEST_STEPS_KO;

  return (
    <section
      aria-label={isEn ? "Rulebook PDF upload entry" : "룰북 PDF 바로 업로드"}
      className="mb-6 rounded-2xl border border-amber-500/30 bg-slate-900/80 p-4 shadow-xl sm:p-5"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-300">
            <Sparkles className="h-3.5 w-3.5" />
            {isEn
              ? "Have a rulebook PDF? (Any Language Supported)"
              : "처음 해보는 게임 룰북 PDF가 있나요? (영문·다국어 룰북 지원)"}
          </div>
          <p className="mt-1 text-xs text-slate-300">
            {isEn
              ? "Drop your PDF to match an existing guide instantly or auto-generate a new 6-chapter PPT + personal setup."
              : "PDF를 올리면 기존 룰 설명 PPT가 있는지 먼저 확인해 즉시 연결하고, 없는 새 게임이면 자동 생성(대기 중 광고 슬롯)을 시작합니다."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={titleHint}
            onChange={(e) => setTitleHint(e.target.value)}
            placeholder={isEn ? "Optional game title hint..." : "게임 이름 힌트 (선택)"}
            className="w-44 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-500 focus:outline-none"
          />
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            aria-label={isEn ? "Upload rulebook PDF file" : "룰북 PDF 파일 선택"}
            onChange={(e) => void handleFileSelected(e.target.files?.[0])}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-slate-950 shadow-lg shadow-amber-500/20 hover:bg-amber-400"
          >
            <FileUp className="h-3.5 w-3.5" />
            {isEn ? "Upload PDF & Explain" : "PDF 올리고 설명 시작"}
          </button>
        </div>
      </div>

      {flow.phase === "hashing" ? (
        <div className="mt-3 flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950 px-3.5 py-2.5 text-xs text-slate-300">
          <Loader2 className="h-4 w-4 animate-spin text-amber-400" />
          <span>
            {isEn
              ? `Checking PDF fingerprint for ${flow.fileName}...`
              : `${flow.fileName} 지문을 확인해 기존 PPT가 있는지 조회하는 중...`}
          </span>
        </div>
      ) : null}

      {flow.phase === "matched" ? (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/35 px-3.5 py-2.5 text-xs text-emerald-200">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            {isEn
              ? `Matched pre-built guide for "${flow.title}"! Redirecting with your PDF cached locally...`
              : `기존 《${flow.title}》 룰 설명 PPT를 찾았습니다! 올린 PDF를 브라우저에 캐싱해 바로 이동합니다...`}
          </span>
        </div>
      ) : null}

      {flow.phase === "generating" ? (
        <div
          aria-label={isEn ? "Guide generation progress and ad slot" : "설명 생성 대기 및 광고"}
          className="mt-3 grid grid-cols-1 gap-3 rounded-xl border border-slate-800 bg-slate-950 p-3.5 md:grid-cols-12"
        >
          <div className="space-y-2.5 md:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-amber-300">
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>
                  {flow.progress
                    ? isEn
                      ? flow.progress.message_en
                      : flow.progress.message_ko
                    : flow.jobId
                      ? flow.jobStatus === "calibrating"
                        ? isEn
                          ? `Subagent calibrating rules & crops (${flow.jobId})...`
                          : `서브에이전트(AGY)가 룰·크롭·용어집을 직접 분석 중입니다 (${flow.jobId})...`
                        : isEn
                          ? `Queued for subagent calibration (${flow.jobId})...`
                          : `서브에이전트 검수 대기열에 등록되었습니다 (${flow.jobId})...`
                      : isEn
                        ? `Building custom rule guide for ${flow.fileName}...`
                        : `${flow.fileName} 신규 게임 설명을 만드는 중입니다...`}
                </span>
              </div>
              {flow.progress ? (
                <span
                  data-testid="subagent-health-badge"
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                    flow.progress.is_alive
                      ? "border-emerald-500/40 bg-emerald-950/50 text-emerald-300"
                      : flow.jobStatus === "calibrating"
                        ? "border-rose-500/50 bg-rose-950/60 text-rose-200"
                        : (flow.progress.elapsed_seconds ?? 0) > 20
                          ? "border-amber-500/50 bg-amber-950/50 text-amber-200"
                          : "border-slate-700 bg-slate-900 text-slate-300"
                  }`}
                >
                  {flow.progress.is_alive ? (
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                  ) : flow.jobStatus === "calibrating" ? (
                    <AlertTriangle className="h-3 w-3 text-rose-300" />
                  ) : null}
                  {flow.progress.is_alive
                    ? isEn
                      ? `LIVE · heartbeat ${Math.round(flow.progress.heartbeat_age_seconds ?? 0)}s ago`
                      : `동작 중 (LIVE) · ${Math.round(flow.progress.heartbeat_age_seconds ?? 0)}초 전 응답`
                    : flow.jobStatus === "calibrating"
                      ? isEn
                        ? `BLOCKED / STALLED · ${Math.round(flow.progress.heartbeat_age_seconds ?? 0)}s silent`
                        : `블락/멈춤 의심 (${Math.round(flow.progress.heartbeat_age_seconds ?? 0)}초 무응답)`
                      : (flow.progress.elapsed_seconds ?? 0) > 20
                        ? isEn
                          ? `QUEUED / WAITING WORKER (${Math.round(flow.progress.elapsed_seconds ?? 0)}s)`
                          : `워처 대기 지연 (${Math.round(flow.progress.elapsed_seconds ?? 0)}초 대기)`
                        : isEn
                          ? "QUEUED"
                          : "대기열"}
                </span>
              ) : null}
            </div>

            {(() => {
              const pct = computeProgressPercent(flow.progress, flow.jobStatus);
              const isStalled = Boolean(
                flow.progress && flow.jobStatus === "calibrating" && !flow.progress.is_alive,
              );
              return (
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>
                      {isEn ? `Guide Pipeline (${flow.fileName})` : `생성 진행도 (${flow.fileName})`}
                    </span>
                    <span className="font-mono font-semibold text-amber-300">{pct}%</span>
                  </div>
                  <div
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={pct}
                    aria-label={isEn ? "Rulebook processing progress" : "룰북 생성 진행률"}
                    className="h-2 w-full overflow-hidden rounded-full bg-slate-800"
                  >
                    <div
                      className={`h-full transition-all duration-500 ${
                        isStalled ? "bg-rose-400" : "bg-amber-400"
                      }`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })()}

            {flow.progress ? (
              <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-800/80 bg-slate-900/70 px-2.5 py-1.5 text-[11px] text-slate-300">
                <span>
                  {isEn ? "Elapsed:" : "경과 시간:"}{" "}
                  <strong className="font-mono text-amber-300">
                    {formatDuration(flow.progress.elapsed_seconds)}
                  </strong>
                </span>
                <span>
                  {flow.progress.sample_count > 0 && flow.progress.avg_duration_seconds
                    ? isEn
                      ? `Measured avg (${flow.progress.sample_count} runs): ${formatDuration(flow.progress.avg_duration_seconds)}`
                      : `실측 평균 (${flow.progress.sample_count}건): ${formatDuration(flow.progress.avg_duration_seconds)}`
                    : isEn
                      ? `Estimated: ~${formatDuration(flow.progress.estimated_total_seconds)}`
                      : `예상 소요: 약 ${formatDuration(flow.progress.estimated_total_seconds)}${flow.progress.total_pages ? ` (${flow.progress.total_pages}p 기준)` : ""}`}
                </span>
                {flow.progress.current_turn != null ? (
                  <span className="font-mono text-emerald-300">
                    Step {flow.progress.current_turn}
                  </span>
                ) : null}
              </div>
            ) : null}

            <ul className="space-y-1 text-[11px] text-slate-300">
              {progressSteps.map((label, idx) => {
                const ar = flow.progress?.artifacts_ready;
                const realDone = ar
                  ? (idx === 0 && Boolean(ar.full_text && ar.page_pngs)) ||
                    (idx === 1 && Boolean(ar.ontology_updated || ar.som_rendered)) ||
                    (idx === 2 && Boolean(ar.ontology_updated)) ||
                    (idx === 3 && Boolean(ar.recipe_updated))
                  : idx <= flow.stepIndex;
                return (
                  <li
                    key={label}
                    className={realDone ? "font-semibold text-emerald-300" : "text-slate-500"}
                  >
                    {realDone ? "● " : "○ "}
                    {label}
                  </li>
                );
              })}
            </ul>

            {flow.progress && flow.progress.last_events.length > 0 ? (
              <div className="rounded-lg border border-slate-800 bg-black/50 p-2 font-mono text-[10px] text-slate-400">
                {flow.progress.last_events.map((line, i) => (
                  <div key={`${i}-${line.slice(0, 12)}`} className="truncate">
                    {line}
                  </div>
                ))}
              </div>
            ) : null}
          </div>

          <div className="flex flex-col justify-between rounded-xl border border-amber-500/25 bg-gradient-to-br from-slate-900 to-amber-950/20 p-3 md:col-span-5">
            <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-amber-300">
              <span>{isEn ? "Sponsored · Wait Slot" : "Sponsored · 생성 대기 광고 영역"}</span>
              <span>{flow.adSecondsLeft > 0 ? `${flow.adSecondsLeft}s` : isEn ? "Ready" : "완료 대기"}</span>
            </div>
            <div className="my-2 flex items-center gap-2 text-xs text-slate-200">
              <PlayCircle className="h-5 w-5 shrink-0 text-amber-400" />
              <span>
                {isEn
                  ? "Video/banner ad plays while your rulebook is compiled into 6 interactive chapters."
                  : "룰북을 용어집·컴포넌트 크롭·6대 챕터로 변환하는 동안 대기 광고가 재생됩니다."}
              </span>
            </div>
            <div className="text-[11px] text-slate-400">
              {isEn
                ? "Component sprites are cached locally inside your browser IndexedDB after first load."
                : "컴포넌트 이미지는 서버에 저장하지 않고 브라우저 IndexedDB에만 1회 캐싱됩니다."}
            </div>
          </div>
        </div>
      ) : null}

      {flow.phase === "ready" ? (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/35 px-3.5 py-2.5 text-xs text-emerald-100">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            {isEn
              ? `Ready! "${flow.title}" has been compiled. Choose Setup Only or Full Rules inside.`
              : `《${flow.title}》 설명 준비가 완료되었습니다! 안에서 [실제 플레이 세팅] / [전체 룰 설명]을 고를 수 있습니다.`}
          </span>
          <button
            type="button"
            onClick={() => router.push(`/games/${flow.slug}`)}
            className="rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-emerald-400"
          >
            {isEn ? "Open Guide Now" : "설명 보러 가기"}
          </button>
        </div>
      ) : null}

      {flow.phase === "error" ? (
        <div className="mt-3 rounded-xl border border-rose-500/40 bg-rose-950/35 px-3.5 py-2 text-xs text-rose-200">
          {flow.message}
        </div>
      ) : null}

      {flow.phase === "idle" &&
      recentJobs.some((job) => job.status === "calibrated") ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-2.5 text-[11px] text-slate-300">
          <span className="text-slate-400">
            {isEn ? "Recent uploaded guides:" : "최근 업로드 완료 가이드:"}
          </span>
          {recentJobs
            .filter((job) => job.status === "calibrated")
            .slice(0, 3)
            .map((job) => (
              <button
                key={job.game_id}
                type="button"
                onClick={() => router.push(`/games/${job.slug}`)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-950/30 px-2.5 py-1 font-medium text-emerald-200 hover:bg-emerald-900/40"
              >
                <CheckCircle2 className="h-3 w-3 text-emerald-400" />
                <span>{isEn ? (job.title_en ?? job.game_id) : (job.title_ko ?? job.game_id)}</span>
                {job.progress?.sample_count && job.progress.avg_duration_seconds ? (
                  <span className="font-mono text-[10px] text-emerald-300/80">
                    ({formatDuration(job.progress.avg_duration_seconds)})
                  </span>
                ) : null}
              </button>
            ))}
        </div>
      ) : null}
    </section>
  );
}
