"use client";

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { BookOpen, Loader2, MessageSquare, Send, ThumbsDown, ThumbsUp, X } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { useGuideSession } from "@/context/GuideSessionStore";
import {
  ApiError,
  askQuestion,
  fetchMatchingCachedQa,
  getGoogleAuthStartUrl,
  submitFeedback,
  subscribeQaStream,
  type CachedQaItem,
} from "@/lib/api";
import { formatPlayersCount } from "@/lib/i18n";
import { t } from "@/lib/messages";
import type { AnswerPayload } from "@/types/qa";

interface QaDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  gameTitle: string;
  chapterTitle?: string;
  stepTitle?: string;
  sampleQuestions: string[];
  showDevMeta?: boolean;
  variant?: "sheet" | "side";
}

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-50">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={idx} className="rounded bg-slate-800 px-1 py-0.5 text-[11px] text-amber-200">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function FormattedMarkdown({ content }: { content: string }) {
  const lines = content.split("\n");
  return (
    <div className="space-y-1.5 text-xs leading-relaxed text-slate-200">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) return <div key={idx} className="h-0.5" />;
        if (line.startsWith("### ")) {
          return (
            <div key={idx} className="pt-1 font-semibold text-amber-300">
              {renderInlineMarkdown(line.slice(4))}
            </div>
          );
        }
        if (line.startsWith("- ")) {
          return (
            <div key={idx} className="flex gap-1.5 pl-0.5">
              <span className="shrink-0 text-amber-400">•</span>
              <span className="min-w-0 flex-1">{renderInlineMarkdown(line.slice(2))}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineMarkdown(line)}</p>;
      })}
    </div>
  );
}

export function QaDrawer({
  isOpen,
  onClose,
  gameTitle,
  chapterTitle,
  stepTitle,
  sampleQuestions,
  showDevMeta = false,
  variant = "sheet",
}: QaDrawerProps) {
  const {
    game_id,
    edition,
    expansion_ids,
    player_count,
    current_slide,
    linked_node_ids,
    density_mode,
    locale,
    player_profile,
    me,
    refreshMe,
  } = useAssistant();
  const isEn = locale === "en";
  const { state: session, update: updateSession } = useGuideSession(game_id);
  const { qaTurns, qaHistory } = session;

  const [question, setQuestion] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [blockedQuestion, setBlockedQuestion] = useState<string | null>(null);
  const [gateReason, setGateReason] = useState<"login" | "quota" | null>(null);
  const [matchingCached, setMatchingCached] = useState<CachedQaItem[]>([]);
  const [sceneSuggestions, setSceneSuggestions] = useState<string[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [qaFailedNotice, setQaFailedNotice] = useState<{ question: string } | null>(null);
  const [feedbackLoadingId, setFeedbackLoadingId] = useState<string | null>(null);

  const cleanupRef = useRef<(() => void) | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    cleanupRef.current?.();
    setQuestion("");
    setIsStreaming(false);
    setStreamingText("");
    setPendingQuestion(null);
    setBlockedQuestion(null);
    setGateReason(null);
    setMatchingCached([]);
    setErrorMsg(null);
    setQaFailedNotice(null);
    setFeedbackLoadingId(null);
  }, [game_id]);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    void fetchMatchingCachedQa({
      gameId: game_id,
      playerCount: player_count,
      edition,
      expansionIds: expansion_ids,
      slideId: current_slide || undefined,
      locale,
      limit: gateReason ? 5 : 3,
    }).then((items) => {
      if (!active) return;
      if (gateReason) {
        setMatchingCached(items);
      }
      setSceneSuggestions(items.map((it) => it.question).slice(0, 3));
    });
    return () => {
      active = false;
    };
  }, [isOpen, gateReason, game_id, player_count, edition, expansion_ids, current_slide, locale]);

  useEffect(() => {
    if (!isOpen) return;
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [isOpen, qaTurns.length, streamingText, isStreaming, gateReason]);

  useEffect(() => {
    return () => {
      cleanupRef.current?.();
    };
  }, []);

  // 1-5: Body scroll lock & overscroll isolation while mobile bottom sheet is open
  useEffect(() => {
    if (!isOpen || variant !== "sheet" || typeof document === "undefined") return;
    const prevOverflow = document.body.style.overflow;
    const prevOverscroll = document.documentElement.style.overscrollBehavior;
    document.body.style.overflow = "hidden";
    document.documentElement.style.overscrollBehavior = "contain";
    return () => {
      document.body.style.overflow = prevOverflow;
      document.documentElement.style.overscrollBehavior = prevOverscroll;
    };
  }, [isOpen, variant]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const appendCompletedTurn = (qStr: string, completedAnswer: AnswerPayload) => {
    updateSession((prev) => ({
      ...prev,
      qaTurns: [
        ...prev.qaTurns,
        {
          queryId: completedAnswer.query_id,
          question: qStr,
          answer: completedAnswer,
          feedbackStatus: null,
          feedbackSubmitted: false,
        },
      ],
      qaHistory: [
        ...prev.qaHistory,
        { role: "user", content: qStr },
        { role: "assistant", content: completedAnswer.rendered_markdown },
      ],
    }));
  };

  const handleSubmit = async (qText: string) => {
    const trimmed = qText.trim();
    if (!trimmed || isStreaming) return;

    cleanupRef.current?.();
    setErrorMsg(null);
    setQaFailedNotice(null);
    setGateReason(null);
    setBlockedQuestion(null);
    setPendingQuestion(trimmed);
    setStreamingText("");
    setQuestion("");
    setIsStreaming(true);

    try {
      const queued = await askQuestion({
        game_id,
        edition,
        expansion_ids,
        player_count,
        slide_id: current_slide || "overview",
        linked_node_ids,
        density_mode,
        locale,
        player_profile,
        question: trimmed,
        recent_history: qaHistory,
      });

      if (queued.status === "completed" && queued.answer) {
        setIsStreaming(false);
        setPendingQuestion(null);
        appendCompletedTurn(trimmed, queued.answer);
        void refreshMe();
        return;
      }

      void refreshMe();
      cleanupRef.current = subscribeQaStream(queued.query_id, {
        onChunk: (delta) => {
          setStreamingText((prev) => prev + delta);
        },
        onComplete: (completedAnswer) => {
          setIsStreaming(false);
          setPendingQuestion(null);
          void refreshMe();
          if (!completedAnswer.judge_passed) {
            setQaFailedNotice({ question: trimmed });
            return;
          }
          appendCompletedTurn(trimmed, completedAnswer);
        },
        onTimeout: () => {
          setIsStreaming(false);
          setPendingQuestion(null);
          void refreshMe();
          setQaFailedNotice({ question: trimmed });
        },
        onError: () => {
          setIsStreaming(false);
          setPendingQuestion(null);
          void refreshMe();
          setQaFailedNotice({ question: trimmed });
        },
      });
    } catch (err) {
      setIsStreaming(false);
      setPendingQuestion(null);
      if (err instanceof ApiError && err.code === "login_required") {
        setBlockedQuestion(trimmed);
        setGateReason("login");
        return;
      }
      if (
        err instanceof ApiError &&
        (err.code === "daily_quota_exceeded" || err.code === "QUOTA_EXCEEDED")
      ) {
        setBlockedQuestion(trimmed);
        setGateReason("quota");
        return;
      }
      if (err instanceof ApiError && err.status === 429) {
        setErrorMsg(
          isEn
            ? "Too many requests. Please try again in a moment."
            : "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
        );
        return;
      }
      setErrorMsg(
        err instanceof Error
          ? err.message
          : isEn
            ? "An error occurred while sending your question."
            : "질문 전송 중 오류가 발생했습니다.",
      );
    }
  };

  const handleFeedback = async (queryId: string, rating: "up" | "down") => {
    const existingTurn = qaTurns.find((tItem) => tItem.queryId === queryId);
    if (!existingTurn || existingTurn.feedbackSubmitted || feedbackLoadingId === queryId) {
      return;
    }
    setFeedbackLoadingId(queryId);
    try {
      const res = await submitFeedback(queryId, { rating });
      const msg =
        res.routed_to === "review_queue"
          ? isEn
            ? "Saved for rule inspection."
            : "검수 큐에 접수되었습니다."
          : isEn
            ? "Recorded helpful feedback."
            : "도움이 된 답변으로 기록되었습니다.";
      updateSession((prev) => ({
        ...prev,
        qaTurns: prev.qaTurns.map((turn) =>
          turn.queryId === queryId
            ? { ...turn, feedbackStatus: msg, feedbackSubmitted: true }
            : turn,
        ),
      }));
    } catch {
      updateSession((prev) => ({
        ...prev,
        qaTurns: prev.qaTurns.map((turn) =>
          turn.queryId === queryId
            ? {
                ...turn,
                feedbackStatus: isEn
                  ? "Failed to save feedback."
                  : "피드백 저장에 실패했습니다.",
              }
            : turn,
        ),
      }));
    } finally {
      setFeedbackLoadingId((prev) => (prev === queryId ? null : prev));
    }
  };

  const containerClass =
    variant === "side"
      ? "pointer-events-auto fixed inset-y-0 right-0 z-50 flex h-full w-[320px] shrink-0 flex-col border-l border-[#2A2C31] bg-[#141518] text-[#F4F2EE] shadow-2xl sm:w-[380px]"
      : "pointer-events-auto flex max-h-[85dvh] w-full flex-col rounded-t-[22px] border-t border-[#2A2C31] bg-[#141518] text-[#F4F2EE] shadow-2xl sm:max-h-[82vh] sm:w-[440px] sm:rounded-2xl sm:border";

  const sceneLabelParts = [chapterTitle, stepTitle].filter(Boolean).join(" · ");
  const combinedSuggestions = Array.from(new Set([...sceneSuggestions, ...sampleQuestions])).slice(0, 3);
  const showSampleChips =
    combinedSuggestions.length > 0 &&
    qaTurns.length === 0 &&
    !isStreaming &&
    !gateReason;

  const drawerNode = (
    <aside
      role="dialog"
      aria-modal="true"
      aria-label={isEn ? `${gameTitle} Rules Q&A` : `${gameTitle} 실시간 룰 Q&A`}
      onClick={(e) => e.stopPropagation()}
      className={containerClass}
    >
      {variant === "sheet" ? (
        <div className="flex justify-center pt-2 sm:hidden">
          <span className="h-1 w-10 rounded-full bg-[#3A3D44]" />
        </div>
      ) : null}

      <div className="flex items-center justify-between border-b border-[#2A2C31] px-4 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <MessageSquare className="h-4 w-4 shrink-0 text-[#F2B33D]" />
            <h2 className="truncate text-sm font-bold text-[#F4F2EE]">
              {isEn ? `${gameTitle} Rules Q&A` : `${gameTitle} 질문하기`}
            </h2>
          </div>
          <div className="mt-0.5 truncate text-[11px] text-[#A3A6AD]">
            {isEn ? "Based on this step" : "지금 장면 기준"}
            {sceneLabelParts ? ` · ${sceneLabelParts}` : ""} ·{" "}
            {formatPlayersCount(player_count, locale)}
            {expansion_ids.length > 0
              ? isEn
                ? ` · +${expansion_ids.length} exp`
                : ` · 확장 ${expansion_ids.length}종`
              : ""}
            {showDevMeta ? ` · ${current_slide || "-"}` : ""}
          </div>
        </div>
        <button
          type="button"
          aria-label={isEn ? "Close Q&A" : "Q&A 닫기"}
          onClick={onClose}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[#A3A6AD] hover:bg-[#1E2024] hover:text-[#F4F2EE]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4">
        {qaTurns.map((turn, turnIndex) => {
          const { answer } = turn;
          const isLatest = turnIndex === qaTurns.length - 1;
          const conclusionText =
            answer.structured.conclusion?.trim() ||
            answer.structured.mechanics?.split("\n")[0]?.trim() ||
            "";
          const extraNotes = answer.structured.other_count_notes ?? [];
          const mechBody = answer.structured.mechanics?.trim() || "";
          const showSupplementaryMechanics =
            mechBody.length > 0 && mechBody !== conclusionText;
          return (
            <div key={turn.queryId} className="space-y-2.5 border-b border-[#22242A] pb-3.5 last:border-b-0">
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm border border-[#F2B33D]/40 bg-[#2A2418] px-3 py-2 text-xs font-medium text-[#F4F2EE]">
                  {turn.question}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className="rounded-full bg-[#18263A] px-2.5 py-1 text-[#8DB8F2]">
                  {(isEn ? answer.condition_label_en : answer.condition_label_ko) ||
                    (isEn
                      ? `${answer.player_count}P · Base game`
                      : `${answer.player_count}인 · 기본판 기준`)}
                </span>
                {answer.cache_hit ? (
                  <span className="rounded-full bg-[#2A2C31] px-2.5 py-1 text-[#DADCE0]">
                    {answer.cache_source === "followup_regex"
                      ? isEn
                        ? "Follow-up condition cache · 0 credit"
                        : "후속 조건 캐시 · 미차감"
                      : answer.cache_source === "resolved_followup"
                        ? isEn
                          ? "Resolved follow-up cache · 0 credit"
                          : "맥락 치환 캐시 · 미차감"
                        : isEn
                          ? "Saved answer · 0 credit"
                          : "저장된 답 · 미차감"}
                  </span>
                ) : answer.judge_passed ? (
                  <span className="rounded-full bg-[#1A2A22] px-2.5 py-1 text-[#7FD1A8]">
                    {t(locale, "guide.groundedOk")}
                  </span>
                ) : null}
                <span className="text-[11px] text-[#8B8F97]">{t(locale, "guide.aiLabel")}</span>
              </div>

              {/* Conclusion -> Other-Count Notes -> Supplementary Detail (no fixed "정석 동작" header) */}
              <div className="space-y-2 rounded-xl border border-[#2A2C31] bg-[#17181B] p-3.5">
                {conclusionText ? (
                  <div className="text-[13px] font-semibold leading-relaxed text-[#F4F2EE]">
                    {renderInlineMarkdown(conclusionText)}
                  </div>
                ) : null}
                {extraNotes.length > 0 ? (
                  <ul className="space-y-1 text-xs leading-relaxed text-[#C9CBD0]">
                    {extraNotes.map((note, idx) => (
                      <li key={idx} className="flex gap-1.5">
                        <span className="shrink-0 text-[#F2B33D]">•</span>
                        <span>{renderInlineMarkdown(note)}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {showSupplementaryMechanics ? (
                  <div className="border-t border-[#22242A] pt-2">
                    <FormattedMarkdown content={mechBody} />
                  </div>
                ) : null}
              </div>

              {answer.structured.anchor ? (
                <div className="rounded-xl border border-sky-500/30 bg-[#18263A]/60 p-3.5">
                  <div className="text-xs font-semibold text-[#B8D3F7]">
                    {isEn ? "Comparison with Known Game" : "아는 게임 기준 비교"}
                  </div>
                  <div className="mt-1">
                    <FormattedMarkdown content={answer.structured.anchor} />
                  </div>
                </div>
              ) : null}

              {answer.structured.delta ? (
                <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 p-3.5">
                  <div className="text-xs font-semibold text-amber-300">
                    {isEn ? "Differences & Edge Cases" : "핵심 차이 & 예외 규칙"}
                  </div>
                  <div className="mt-1.5">
                    <FormattedMarkdown content={answer.structured.delta} />
                  </div>
                </div>
              ) : null}

              <div className="flex items-center justify-between gap-2 pt-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  {answer.citations.map((c, idx) => (
                    <span
                      key={idx}
                      className="inline-flex items-center gap-1 rounded-md border border-[#2A2C31] bg-[#17181B] px-2 py-0.5 text-[11px] text-[#A3A6AD]"
                    >
                      <BookOpen className="h-3 w-3 shrink-0 text-[#F2B33D]" />
                      {c.label}
                      {c.page_number ? ` · ${t(locale, "guide.fromRulebook", { page: c.page_number })}` : ""}
                    </span>
                  ))}
                </div>
                {isLatest ? (
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={turn.feedbackSubmitted || feedbackLoadingId === turn.queryId}
                      aria-label={isEn ? "Helpful" : "도움됨"}
                      onClick={() => void handleFeedback(turn.queryId, "up")}
                      className="rounded-lg border border-[#2A2C31] bg-[#17181B] p-1.5 text-[#A3A6AD] hover:border-emerald-500/50 hover:text-emerald-300 disabled:opacity-45"
                    >
                      <ThumbsUp className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      disabled={turn.feedbackSubmitted || feedbackLoadingId === turn.queryId}
                      aria-label={isEn ? "Needs review" : "보완 필요"}
                      onClick={() => void handleFeedback(turn.queryId, "down")}
                      className="rounded-lg border border-[#2A2C31] bg-[#17181B] p-1.5 text-[#A3A6AD] hover:border-rose-500/50 hover:text-rose-300 disabled:opacity-45"
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : null}
              </div>

              {turn.feedbackStatus ? (
                <div className="text-[11px] text-[#7FD1A8]">{turn.feedbackStatus}</div>
              ) : null}
            </div>
          );
        })}

        {isStreaming ? (
          <div className="space-y-3">
            {pendingQuestion ? (
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm border border-[#F2B33D]/40 bg-[#2A2418] px-3 py-2 text-xs font-medium text-[#F4F2EE]">
                  {pendingQuestion}
                </div>
              </div>
            ) : null}
            <div className="rounded-xl border border-[#F2B33D]/30 bg-[#17181B] p-3.5 text-sm text-[#E4E6EA]">
              <div className="mb-2 flex items-center justify-between gap-2 text-xs text-[#F2B33D]">
                <span className="inline-flex items-center gap-2">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  {isEn ? "Finding answer in rulebook..." : "룰북 근거를 바탕으로 답변을 정리하고 있습니다..."}
                </span>
                {me?.authenticated ? (
                  <span className="shrink-0 rounded-full bg-[#2A2418] px-2 py-0.5 text-[10px] font-semibold text-[#F2B33D]">
                    {isEn ? "1 credit pending" : "1회 사용 예정"}
                  </span>
                ) : null}
              </div>
              <FormattedMarkdown content={streamingText || (isEn ? "Checking queue..." : "질문 확인 중...")} />
            </div>
          </div>
        ) : null}

        {/* Screen 24 Inline Limit / Login Gate Overlay inside Q&A Sheet */}
        {gateReason ? (
          <div className="space-y-2.5">
            {blockedQuestion ? (
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm border border-[#F2B33D]/40 bg-[#2A2418] px-3 py-2 text-xs font-medium text-[#F4F2EE]">
                  {blockedQuestion}
                </div>
              </div>
            ) : null}
            <div
              role="region"
              aria-label={isEn ? "Limit & Cached Answers" : "한도 및 캐시된 답변"}
              className="space-y-3 rounded-2xl border border-[#2A2C31] bg-[#17181B] p-4 text-xs text-[#C9CBD0]"
            >
              <div className="space-y-1">
                <div className="text-sm font-bold text-[#F4F2EE]">
                  {gateReason === "login"
                    ? isEn
                      ? "Sign in to ask new AI questions"
                      : "새 질문은 로그인 후 이용할 수 있습니다"
                    : isEn
                      ? "Today's Q&A limit reached"
                      : "오늘 새 질문 한도에 도달했습니다"}
                </div>
                <p className="leading-relaxed text-[#A3A6AD]">
                  {isEn
                    ? "Only pre-answered questions matching your current setup are shown below."
                    : "지금 설정과 같은 조건의 답만 아래에 표시됩니다."}
                </p>
              </div>

              {matchingCached.length > 0 ? (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold text-[#F2B33D]">
                    {isEn ? "Matching cached answers" : "이미 답변된 질문 (무료 열람)"}
                  </div>
                  <div className="flex flex-col gap-1.5">
                    {matchingCached.map((item, idx) => (
                      <button
                        key={`${item.answer.query_id}-${idx}`}
                        type="button"
                        onClick={() => {
                          appendCompletedTurn(item.question, item.answer);
                          setGateReason(null);
                          setBlockedQuestion(null);
                        }}
                        className="rounded-xl border border-[#2A2C31] bg-[#141518] px-3 py-2 text-left text-xs text-[#E4E6EA] hover:border-[#F2B33D]"
                      >
                        {item.question}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="rounded-xl border border-[#22242A] bg-[#141518] px-3 py-2 text-[11px] text-[#8B8F97]">
                  {isEn
                    ? "No cached answers saved yet for this exact player/expansion setting."
                    : "현재 인원·확장 조건에 저장된 캐시 답변이 아직 없습니다."}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                {gateReason === "login" ? (
                  <a
                    href={getGoogleAuthStartUrl()}
                    className="inline-flex min-h-[38px] items-center rounded-xl bg-[#F2B33D] px-3.5 font-bold text-[#1A1406]"
                  >
                    {isEn ? "Sign in with Google" : "구글로 로그인하기"}
                  </a>
                ) : (
                  <Link
                    href="/support"
                    className="inline-flex min-h-[38px] items-center rounded-xl bg-[#F2B33D] px-3.5 font-bold text-[#1A1406]"
                  >
                    {isEn ? "View Support Plans" : "후원 알아보기"}
                  </Link>
                )}
                {gateReason === "login" ? (
                  <Link
                    href="/login"
                    className="inline-flex min-h-[38px] items-center rounded-xl border border-[#3A3D44] px-3 font-medium text-[#E4E6EA]"
                  >
                    {isEn ? "Login options" : "로그인 화면"}
                  </Link>
                ) : null}
                <button
                  type="button"
                  onClick={() => {
                    setGateReason(null);
                    setBlockedQuestion(null);
                  }}
                  className="ml-auto min-h-[38px] px-2 text-xs text-[#A3A6AD] hover:text-[#F4F2EE]"
                >
                  {isEn ? "Maybe later" : "다음에 할게요"}
                </button>
              </div>
            </div>
          </div>
        ) : null}

        {qaFailedNotice ? (
          <div
            role="status"
            className="space-y-2 rounded-xl border border-[#3A3D44] bg-[#17181B] p-3.5 text-xs"
          >
            <div className="font-bold text-[#F08A80]">
              {isEn ? "Could not craft a grounded answer · 0 credit used" : "답을 만들지 못했어요 · 횟수 미차감"}
            </div>
            <p className="text-[#A3A6AD]">
              {isEn
                ? "Your daily Q&A count was not deducted. Try rephrasing slightly."
                : "이번 질문은 오늘 질문 횟수에서 차감되지 않았습니다. 표현을 바꿔 다시 물어볼 수 있어요."}
            </p>
            <button
              type="button"
              onClick={() => {
                setQuestion(qaFailedNotice.question);
                setQaFailedNotice(null);
              }}
              className="rounded-lg border border-[#3A3D44] bg-[#1E2024] px-3 py-1.5 text-[11px] font-semibold text-[#F4F2EE] hover:border-[#F2B33D]"
            >
              {isEn ? "Retry Question" : "다시 물어보기"}
            </button>
          </div>
        ) : null}

        {errorMsg ? (
          <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200">
            {errorMsg}
          </div>
        ) : null}

        <div ref={messagesEndRef} aria-hidden="true" />
      </div>

      {/* Bottom Input + Recommended Chips Above Input (hidden once conversation starts per P1-4) */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSubmit(question);
        }}
        className="border-t border-[#2A2C31] bg-[#141518] p-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]"
      >
        {showSampleChips ? (
          <div className="mb-2 flex gap-1.5 overflow-x-auto pb-1">
            {combinedSuggestions.map((sq) => (
              <button
                key={sq}
                type="button"
                onClick={() => void handleSubmit(sq)}
                className="shrink-0 rounded-full border border-[#2A2C31] bg-[#17181B] px-3 py-1 text-[11px] text-[#C9CBD0] hover:border-[#F2B33D] hover:text-[#F2B33D]"
              >
                {sq}
              </button>
            ))}
          </div>
        ) : null}

        <div className="mb-2 flex items-center justify-between px-1 text-[11px] text-[#8B8F97]">
          <span>
            {me?.authenticated
              ? t(locale, "guide.remainingQa", {
                  remaining: me.quota.qa_remaining,
                  limit: me.quota.qa_limit,
                })
              : t(locale, "guide.guestQaCacheOnly")}
          </span>
          {me?.authenticated && me.quota.qa_remaining === 0 ? (
            <button
              type="button"
              onClick={() => setGateReason("quota")}
              className="font-bold text-[#F2B33D]"
            >
              {isEn ? "Check limit" : "한도 안내"}
            </button>
          ) : null}
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            maxLength={1000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={
              isEn
                ? "Ask a rule question about the current slide..."
                : "현재 장면에 대해 궁금한 규칙을 물어보세요..."
            }
            className="flex-1 rounded-xl border border-[#2A2C31] bg-[#0F1012] px-3 py-2 text-xs text-[#F4F2EE] placeholder:text-[#6B6F77] focus:border-[#F2B33D] focus:outline-none"
          />
          <button
            type="submit"
            disabled={isStreaming || !question.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-[#F2B33D] px-3.5 py-2 text-xs font-bold text-[#1A1406] hover:bg-[#FFD27A] disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" />
            {isEn ? "Ask" : "질문"}
          </button>
        </div>
      </form>
    </aside>
  );

  if (variant === "sheet") {
    const sheetOverlay = (
      <div
        onClick={onClose}
        className="fixed inset-0 z-50 flex items-end justify-center overflow-hidden overscroll-contain bg-black/60 sm:pointer-events-none sm:items-end sm:justify-end sm:bg-transparent sm:p-4"
      >
        {drawerNode}
      </div>
    );
    if (typeof document !== "undefined") {
      return createPortal(sheetOverlay, document.body);
    }
    return sheetOverlay;
  }
  return drawerNode;
}
