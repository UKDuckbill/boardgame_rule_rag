"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Play } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { t } from "@/lib/messages";

const AD_COOLDOWN_KEY = "bg_last_preroll_ts";
const TWO_HOURS_MS = 2 * 60 * 60 * 1000;

export function AdBanner() {
  const { locale, me } = useAssistant();
  if (!me?.ads.banner_enabled) return null;

  return (
    <div
      aria-label={t(locale, "preStart.adBadge")}
      className="mx-4 mt-2 flex h-[50px] items-center justify-between rounded-lg border border-[#2A2C31] bg-[#17181B] px-2.5 text-[11px] text-[#8B8F97]"
    >
      <span className="flex items-center gap-1.5">
        <span className="rounded border border-[#3A3D44] px-1.5 py-0.5 text-[10px]">
          {t(locale, "preStart.adBadge")}
        </span>
        <span>[Sponsored 320 × 50]</span>
      </span>
      <Link href="/support" className="text-xs font-bold text-[#F2B33D] hover:text-[#FFD27A]">
        {t(locale, "preStart.removeAds")}
      </Link>
    </div>
  );
}

interface AdPrerollProps {
  onComplete: () => void;
}

export function AdPreroll({ onComplete }: AdPrerollProps) {
  const { locale, me } = useAssistant();
  const enabled = Boolean(me?.ads.preroll_enabled);
  const [secondsLeft, setSecondsLeft] = useState(15);
  const [dismissed, setDismissed] = useState(false);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;

  const finishPreroll = useCallback((recordCooldown: boolean) => {
    if (recordCooldown) {
      try {
        window.localStorage.setItem(AD_COOLDOWN_KEY, String(Date.now()));
      } catch {
        // Proceed cleanly when storage unavailable
      }
    }
    setDismissed(true);
    onCompleteRef.current();
  }, []);

  useEffect(() => {
    if (!enabled) {
      onCompleteRef.current();
      return;
    }
    try {
      const lastRaw = window.localStorage.getItem(AD_COOLDOWN_KEY);
      const lastTs = lastRaw ? Number(lastRaw) : 0;
      if (lastTs && Date.now() - lastTs < TWO_HOURS_MS) {
        setDismissed(true);
        onCompleteRef.current();
      }
    } catch {
      // Proceed cleanly when storage unavailable
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled || dismissed) return;
    if (secondsLeft <= 0) {
      finishPreroll(true);
      return;
    }
    const timer = window.setTimeout(() => setSecondsLeft((s) => s - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [enabled, dismissed, secondsLeft, finishPreroll]);

  if (!enabled || dismissed) return null;

  const elapsed = 15 - secondsLeft;
  const canSkip = elapsed >= 5;
  const pct = Math.min(100, Math.round((elapsed / 15) * 100));

  return (
    <section
      aria-label={t(locale, "preStart.adBadge")}
      className="relative mx-4 mt-2 overflow-hidden rounded-xl border border-[#2A2C31] bg-black"
    >
      <div className="flex h-[160px] flex-col items-center justify-center gap-1.5 text-[#8B8F97]">
        <Play className="h-7 w-7" />
        <span className="text-[13px] font-bold text-[#C9CBD0]">
          [Sponsored Pre-Roll · max 15s]
        </span>
      </div>
      <span className="absolute left-2 top-2 rounded border border-[#55585E] bg-black/70 px-1.5 py-0.5 text-[11px] text-[#C9CBD0]">
        {t(locale, "preStart.adBadge")} · {secondsLeft}s
      </span>
      {canSkip ? (
        <button
          type="button"
          onClick={() => finishPreroll(true)}
          className="absolute bottom-3 right-2 min-h-[36px] rounded-full border border-[#55585E] bg-black/80 px-3.5 text-[13px] font-bold text-[#F4F2EE]"
        >
          {t(locale, "preStart.skipAd")}
        </button>
      ) : (
        <span className="absolute bottom-3 right-2 flex min-h-[36px] items-center rounded-full bg-black/80 px-3.5 text-xs text-[#A3A6AD]">
          {t(locale, "preStart.skipAdAfter", { sec: 5 - elapsed })}
        </span>
      )}
      <div className="h-[3px] bg-[#2A2C31]">
        <div className="h-full bg-[#F2B33D]" style={{ width: `${pct}%` }} />
      </div>
    </section>
  );
}
