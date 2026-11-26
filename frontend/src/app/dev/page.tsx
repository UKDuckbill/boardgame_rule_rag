"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Crosshair, RefreshCw } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { listRulebookJobs } from "@/lib/api";
import type { RulebookJobStatusResponse } from "@/types/recipe";

export default function DevDashboardPage() {
  const { locale, me } = useAssistant();
  const isEn = locale === "en";
  const [jobs, setJobs] = useState<RulebookJobStatusResponse[]>([]);
  const [loading, setLoading] = useState(true);

  const loadJobs = async () => {
    setLoading(true);
    try {
      const list = await listRulebookJobs();
      setJobs(list);
    } finally {
      setLoading(false);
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
              ),
            )}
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
        </section>
      </div>
    </div>
  );
}
