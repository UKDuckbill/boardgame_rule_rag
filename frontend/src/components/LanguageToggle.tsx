"use client";

import React from "react";
import { Languages } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";

export function LanguageToggle() {
  const { locale, setLocale } = useAssistant();

  return (
    <div
      role="group"
      aria-label={locale === "en" ? "Language selector" : "언어 선택"}
      className="inline-flex items-center gap-0.5 rounded-xl border border-slate-700 bg-slate-950 p-1"
    >
      <Languages className="ml-1.5 mr-0.5 h-3.5 w-3.5 text-slate-400" />
      {(["ko", "en"] as const).map((lang) => (
        <button
          key={lang}
          type="button"
          onClick={() => setLocale(lang)}
          className={`rounded-lg px-2 py-1 text-[11px] font-bold uppercase transition ${
            locale === lang ? "bg-amber-500 text-slate-950" : "text-slate-300 hover:bg-slate-800"
          }`}
        >
          {lang}
        </button>
      ))}
    </div>
  );
}
