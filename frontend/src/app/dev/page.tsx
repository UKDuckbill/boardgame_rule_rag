"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Crosshair, RefreshCw } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import {
  listDevExpansions,
  listRulebookJobs,
  regenerateDevExpansion,
  updateDevExpansionStatus,
  type DevExpansionItem,
} from "@/lib/api";
import type { RulebookJobStatusResponse } from "@/types/recipe";

export default function DevDashboardPage() {
  const { locale, me, resetAllQaState } = useAssistant();
  const isEn = locale === "en";
  const [jobs, setJobs] = useState<RulebookJobStatusResponse[]>([]);
  const [expansions, setExpansions] = useState<DevExpansionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [resetting, setResetting] = useState(false);
  const [resetDone, setResetDone] = useState(false);
  const [expNotice, setExpNotice] = useState<string | null>(null);

  const loadJobs = async () => {
    setLoading(true);
    try {
      const [list, expList] = await Promise.all([listRulebookJobs(), listDevExpansions()]);
      setJobs(list);
      setExpansions(expList);
    } finally {
      setLoading(false);
    }
  };

  const handleDemoteExpansion = async (baseGameId: string, expansionId: string) => {
    setExpNotice(null);
    const res = await updateDevExpansionStatus(baseGameId, expansionId, "pending");
    setExpNotice(`${expansionId} → ${res.status} (캐시 ${res.invalidated_cache}건 무효화)`);
    await loadJobs();
  };

  const handleRegenerateExpansion = async (baseGameId: string, expansionId: string) => {
    setExpNotice(null);
    const res = await regenerateDevExpansion(baseGameId, expansionId);
    setExpNotice(
      `${expansionId} 재생성 → ${res.status}${res.errors.length ? ` (${res.errors.join(", ")})` : ""}`,
    );
    await loadJobs();
  };

  const handleFullQaReset = async () => {
    setResetting(true);
    setResetDone(false);
    try {
      await resetAllQaState();
      await loadJobs();
      setResetDone(true);
    } finally {
      setResetting(false);
    }
  };

  useEffect(() => {
    void loadJobs();
  }, []);

  return (
    <div className="min-h-screen bg-[#0F1012] p-4 text-[#F4F2EE]">
      <div className="mx-auto flex max-w-4xl flex-col gap-6">
        <header className="flex items-center justify-between">
          <Link href="/mypage" className="inline-flex min-h-[44px] items-center gap-1.5 text-sm text-[#A3A6AD]">
            <ArrowLeft className="h-4 w-4" />
            {isEn ? "My Page" : "마이페이지"}
          </Link>
          <h1 className="text-lg font-black">Dev Studio (D1~D3)</h1>
          <button
            type="button"
            onClick={() => void loadJobs()}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[#2A2C31] px-3 text-xs text-[#C9CBD0]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </header>

        <section className="rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-bold">D1 · HITL BBox Editor Launch</h2>
            <span className="text-xs text-[#8B8F97]">
              Session tier: {me?.tier ?? "guest"}
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {["splendor", "century-spice-road", "orleans", "quacks-of-quedlinburg", "gaia-project", "age-of-innovation"].map(
              (slug) => (
                <Link
                  key={slug}
                  href={`/games/${slug}?hitl=1&skip_gate=1`}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[#2A2C31] bg-[#141518] px-3 text-xs font-medium hover:border-[#F2B33D]"
                >
                  <Crosshair className="h-3.5 w-3.5 text-[#F2B33D]" />
                  {slug}
                </Link>
              ))
            }
          </div>
        </section>

        <section className="rounded-2xl border border-rose-900/50 bg-[#1B1415] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-rose-200">
                QA 테스트 전체 초기화 (로컬 전용)
              </h2>
              <p className="mt-0.5 text-xs text-[#A3A6AD]">
                로그인 계정·세션 쿠키·일일 횟수·업로드된 테스트 문서·큐 파일·브라우저 본 기록(IndexedDB/localStorage)을 일괄 삭제합니다.
              </p>
            </div>
            <button
              type="button"
              disabled={resetting}
              onClick={() => void handleFullQaReset()}
              className="min-h-[40px] shrink-0 rounded-xl border border-rose-500/50 bg-rose-950/60 px-4 text-xs font-bold text-rose-100 hover:bg-rose-900/70 disabled:opacity-50"
            >
              {resetting
                ? "초기화 중..."
                : resetDone
                  ? "초기화 완료"
                  : "QA 흔적 전체 리셋"}
            </button>
          </div>
        </section>

        <section className="rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4">
          <h2 className="mb-3 text-sm font-bold">
            D2 · Subagent Upload Queue & Heartbeat ({loading ? "..." : jobs.length})
          </h2>
          {jobs.length === 0 ? (
            <p className="text-xs text-[#8B8F97]">No active upload calibration jobs.</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {jobs.map((job) => (
                <li
                  key={job.game_id}
                  className="rounded-xl border border-[#2A2C31] bg-[#141518] p-3"
                >
                  <div className="flex items-center justify-between font-bold">
                    <span>{job.game_id}</span>
                    <span className="text-[#F2B33D]">{job.status}</span>
                  </div>
                  {job.progress ? (
                    <div className="mt-1 text-[#A3A6AD]">
                      stage={job.progress.stage} · alive={String(job.progress.is_alive)} ·
                      heartbeat={job.progress.heartbeat_age_seconds ?? "-"}s · events=
                      {job.progress.last_events.slice(-2).join(" | ")}
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}

          <div className="mt-5 border-t border-[#2A2C31] pt-4">
            <div className="mb-2.5 flex items-center justify-between">
              <h3 className="text-xs font-bold text-[#F4F2EE]">
                확장 패치 관리 ({expansions.length})
              </h3>
              {expNotice ? <span className="text-[11px] text-[#7FD1A8]">{expNotice}</span> : null}
            </div>
            {expansions.length === 0 ? (
              <p className="text-xs text-[#8B8F97]">등록된 확장이 없습니다.</p>
            ) : (
              <ul className="space-y-2 text-xs">
                {expansions.map((exp) => (
                  <li
                    key={`${exp.base_game_id}:${exp.expansion_id}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#2A2C31] bg-[#141518] p-3"
                  >
                    <div>
                      <div className="font-bold">
                        {exp.base_title_ko} · {exp.title_ko} ({exp.kind})
                      </div>
                      <div className="text-[11px] text-[#8B8F97]">
                        status=<span className="text-[#F2B33D]">{exp.status}</span> · patch=
                        {String(exp.has_patch)}
                      </div>
                    </div>
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          void handleDemoteExpansion(exp.base_game_id, exp.expansion_id)
                        }
                        className="rounded-lg border border-[#3A3D44] px-2.5 py-1 text-[11px] text-[#C9CBD0] hover:border-[#F2B33D]"
                      >
                        내리기 -&gt; pending
                      </button>
                      <button
                        type="button"
                        disabled={!exp.has_patch}
                        onClick={() =>
                          void handleRegenerateExpansion(exp.base_game_id, exp.expansion_id)
                        }
                        className="rounded-lg border border-[#F2B33D]/50 bg-[#2A2418] px-2.5 py-1 text-[11px] font-bold text-[#F2B33D] disabled:opacity-35"
                      >
                        다시 생성
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
