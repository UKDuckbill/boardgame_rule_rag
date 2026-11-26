"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { BookOpen, Loader2, MessageSquare, Send, ThumbsDown, ThumbsUp, X } from "lucide-react";

import { useAssistant } from "@/context/AssistantContext";
import { useGuideSession } from "@/context/GuideSessionStore";
import { ApiError, askQuestion, getGoogleAuthStartUrl, submitFeedback, subscribeQaStream } from "@/lib/api";
import { formatPlayersCount } from "@/lib/i18n";
import { t } from "@/lib/messages";
import type { AnswerPayload } from "@/types/qa";

interface QaDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  gameTitle: string;
  sampleQuestions: string[];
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

export function QaDrawer({ isOpen, onClose, gameTitle, sampleQuestions }: QaDrawerProps) {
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
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [needsLoginPrompt, setNeedsLoginPrompt] = useState(false);
  const [feedbackLoadingId, setFeedbackLoadingId] = useState<string | null>(null);

  const cleanupRef = useRef<(() => void) | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    cleanupRef.current?.();
    setQuestion("");
    setIsStreaming(false);
    setStreamingText("");
    setPendingQuestion(null);
    setErrorMsg(null);
    setNeedsLoginPrompt(false);
    setFeedbackLoadingId(null);
  }, [game_id]);

  useEffect(() => {
    if (!isOpen) return;
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [isOpen, qaTurns.length, streamingText, isStreaming]);

  useEffect(() => {
    return () => {
      cleanupRef.current?.();
    };
  }, []);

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
    setNeedsLoginPrompt(false);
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
        recent_history: qaHistory.slice(-4),
      });

      // Synchronous exact-match cache hit: zero LLM spend, no SSE delay
      if (queued.status === "completed" && queued.answer) {
        setIsStreaming(false);
        setPendingQuestion(null);
        appendCompletedTurn(trimmed, queued.answer);
        void refreshMe();
        return;
      }

      cleanupRef.current = subscribeQaStream(queued.query_id, {
        onChunk: (delta) => {
          setStreamingText((prev) => prev + delta);
        },
        onComplete: (completedAnswer) => {
          setIsStreaming(false);
          setPendingQuestion(null);
          appendCompletedTurn(trimmed, completedAnswer);
          void refreshMe();
        },
        onTimeout: (detail) => {
          setIsStreaming(false);
          setPendingQuestion(null);
          void refreshMe();
          setErrorMsg(detail);
        },
        onError: (err) => {
          setIsStreaming(false);
          setPendingQuestion(null);
          void refreshMe();
          setErrorMsg(err.message);
        },
      });
    } catch (err) {
      setIsStreaming(false);
      setPendingQuestion(null);
      if (err instanceof ApiError && err.code === "login_required") {
        setNeedsLoginPrompt(true);
      }
      setErrorMsg(err instanceof Error ? err.message : "질문 전송 중 오류가 발생했습니다.");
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
            : "검수 큐에 제보되었습니다."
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
            ? { ...turn, feedbackStatus: "피드백 저장에 실패했습니다." }
            : turn,
        ),
      }));
    } finally {
      setFeedbackLoadingId((prev) => (prev === queryId ? null : prev));
    }
  };

  return (
    <aside className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-slate-800 bg-slate-950 shadow-2xl">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-semibold text-slate-100">
            {isEn ? `${gameTitle} Live Rules Q&A` : `${gameTitle} 실시간 룰 Q&A`}
          </h2>
        </div>
        <button
          type="button"
          aria-label={isEn ? "Close Q&A" : "Q&A 닫기"}
          onClick={onClose}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="border-b border-[#2A2C31] bg-[#141518] px-4 py-2 text-xs text-[#A3A6AD]">
        <div>
          {formatPlayersCount(player_count, locale)} ·{" "}
          {expansion_ids.length > 0
            ? isEn
              ? `+${expansion_ids.length} expansion(s)`
              : `확장 ${expansion_ids.length}종`
            : isEn
              ? "Base game"
              : "기본판"}{" "}
          · {current_slide || "-"}
        </div>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-slate-400">추천 질문</div>
          <div className="flex flex-wrap gap-1.5">
            {sampleQuestions.map((sq) => (
              <button
                key={sq}
                type="button"
                onClick={() => void handleSubmit(sq)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-left text-xs text-slate-300 hover:border-amber-500/50 hover:text-amber-200"
              >
                {sq}
              </button>
            ))}
          </div>
        </div>

        {qaTurns.map((turn, turnIndex) => {
          const { answer } = turn;
          const isLatest = turnIndex === qaTurns.length - 1;
          return (
            <div key={turn.queryId} className="space-y-2.5 border-t border-slate-800/80 pt-3">
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-100">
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
                {answer.judge_passed ? (
                  <span className="rounded-full bg-[#1A2A22] px-2.5 py-1 text-[#7FD1A8]">
                    {t(locale, "guide.groundedOk")}
                  </span>
                ) : null}
                {answer.cache_hit ? (
                  <span className="rounded-full bg-[#2A2C31] px-2.5 py-1 text-[#DADCE0]">
                    {t(locale, "guide.cacheHitLabel")}
                  </span>
                ) : null}
                <span className="text-[11px] text-[#8B8F97]">{t(locale, "guide.aiLabel")}</span>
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

              <div className="rounded-xl border border-slate-800 bg-slate-900 p-3.5">
                <div className="text-xs font-semibold text-amber-300">
                  정석 동작 (Mechanics · {answer.player_count}인 기준)
                </div>
                <div className="mt-1.5">
                  <FormattedMarkdown content={answer.structured.mechanics} />
                </div>
              </div>

              {answer.structured.delta ? (
                <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 p-3.5">
                  <div className="text-xs font-semibold text-amber-300">
                    차이점 및 예외 규칙 (Delta)
                  </div>
                  <div className="mt-1.5">
                    <FormattedMarkdown content={answer.structured.delta} />
                  </div>
                </div>
              ) : null}

              {answer.citations.length > 0 ? (
                <div className="space-y-1.5 rounded-xl border border-slate-800 bg-slate-900/60 p-3">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-slate-300">
                    <BookOpen className="h-3.5 w-3.5 text-emerald-400" />
                    {isEn ? "Citations" : "참고 출처"} (
                    {answer.judge_passed
                      ? isEn
                        ? "Format Verified"
                        : "형식 검증 통과"
                      : isEn
                        ? "Review Needed"
                        : "검수 필요"}
                    )
                  </div>
                  <ul className="space-y-1 text-xs text-slate-400">
                    {answer.citations.map((cite, idx) => (
                      <li key={`${cite.label}-${idx}`}>
                        • {cite.label} {cite.page_number ? `(p.${cite.page_number})` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {isLatest || turn.feedbackStatus ? (
                <>
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-xs text-slate-400">
                      {isEn ? "Was this helpful?" : "답변이 도움이 되었나요?"}
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={turn.feedbackSubmitted || feedbackLoadingId === turn.queryId}
                        onClick={() => void handleFeedback(turn.queryId, "up")}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-emerald-500 hover:text-emerald-300 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        <ThumbsUp className="h-3.5 w-3.5" /> {isEn ? "Helpful" : "정확함"}
                      </button>
                      <button
                        type="button"
                        disabled={turn.feedbackSubmitted || feedbackLoadingId === turn.queryId}
                        onClick={() => void handleFeedback(turn.queryId, "down")}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-rose-500 hover:text-rose-300 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        <ThumbsDown className="h-3.5 w-3.5" /> {isEn ? "Report issue" : "오답 제보"}
                      </button>
                    </div>
                  </div>
                  {turn.feedbackStatus ? (
                    <div className="rounded-lg bg-slate-900 px-3 py-2 text-[11px] text-emerald-300">
                      {turn.feedbackStatus}
                    </div>
                  ) : null}
                </>
              ) : null}
            </div>
          );
        })}

        {isStreaming ? (
          <div className="space-y-2 border-t border-slate-800/80 pt-3">
            {pendingQuestion ? (
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-100">
                  {pendingQuestion}
                </div>
              </div>
            ) : null}
            <div className="rounded-xl border border-amber-500/30 bg-slate-900 p-3.5 text-sm text-slate-200">
              <div className="mb-2 flex items-center gap-2 text-xs text-amber-300">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                {isEn
                  ? "Streaming grounded ontology answer from worker..."
                  : "서브에이전트/워커가 온톨로지 근거를 스트리밍 중입니다..."}
              </div>
              <FormattedMarkdown
                content={
                  streamingText ||
                  (isEn
                    ? "Checking query in the inbox queue..."
                    : "inbox 큐에서 질의를 확인하고 있습니다...")
                }
              />
            </div>
          </div>
        ) : null}

        {errorMsg ? (
          <div className="space-y-2 rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200">
            <div>{errorMsg}</div>
            {needsLoginPrompt ? (
              <a
                href={getGoogleAuthStartUrl()}
                className="inline-flex min-h-[36px] items-center rounded-lg bg-[#F2B33D] px-3 font-bold text-[#1A1406]"
              >
                {isEn ? "Sign in with Google" : "구글로 로그인하기"}
              </a>
            ) : null}
          </div>
        ) : null}
        <div ref={messagesEndRef} aria-hidden="true" />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSubmit(question);
        }}
        className="border-t border-[#2A2C31] bg-[#141518] p-3"
      >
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
            <Link href="/limit-gate" className="font-bold text-[#F2B33D]">
              {isEn ? "Check limit" : "한도 안내"}
            </Link>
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
                : "현재 슬라이드에 대해 궁금한 규칙을 물어보세요..."
            }
            className="flex-1 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={isStreaming || !question.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-amber-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" />
            {isEn ? "Ask" : "질문"}
          </button>
        </div>
      </form>
    </aside>
  );
}
