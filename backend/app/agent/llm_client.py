from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.agent.judge import JudgeValidator
from app.agent.retriever import (
    LocalGraphRagSynthesizer,
    anchor_delta_prefix,
    build_ai_disclosure,
    format_anchor_text,
    format_condition_labels,
    render_answer_markdown,
)
from app.core.config import Settings
from app.graph.base import GraphNode, RetrievedContext
from app.ingestion.prompt_loader import load_prompt_template
from app.schemas.qa import AnswerPayload, Locale, QueryPayload, StructuredAnswer

logger = logging.getLogger(__name__)

# Exact model-ID Anthropic API rates per 1M tokens (USD):
# (input, output, cache_write_5m, cache_read)
# Source: docs/specs/entry_flow_search_first.md §8.3 (공식 가격표 확인일: 2026-11-26).
_MODEL_PRICING_PER_MILLION_USD: dict[str, tuple[float, float, float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-haiku-4-5-20251001": (1.00, 5.00, 1.25, 0.10),
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.20),
    "claude-sonnet-4-5-20250929": (3.00, 15.00, 3.75, 0.30),
}
_CONSERVATIVE_MAX_PRICING: tuple[float, float, float, float] = (3.00, 15.00, 3.75, 0.30)


def estimate_tokens(text: str) -> int:
    """Estimate token count conservatively across Hangul/CJK and ASCII text."""
    if not text:
        return 0
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    ascii_chars = len(text) - non_ascii
    return max(1, int(non_ascii * 1.25 + ascii_chars / 4.0) + 1)


def _truncate_to_token_budget(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if estimate_tokens(text[:mid]) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    trimmed = text[:lo].rstrip()
    return f"{trimmed}..." if trimmed and len(trimmed) < len(text) else trimmed


def _pricing_for_model(model: str) -> tuple[float, float, float, float]:
    exact = _MODEL_PRICING_PER_MILLION_USD.get(model.strip())
    if exact is not None:
        return exact
    logger.warning(
        "Unknown LLM model %r for unit-cost tracking; recording at conservative max rate",
        model,
    )
    return _CONSERVATIVE_MAX_PRICING


def estimate_anthropic_cost(
    *,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
    usd_to_krw: float = 1400.0,
) -> tuple[float, float]:
    """Compute (estimated_cost_usd, estimated_cost_krw) for a single Anthropic call."""
    in_rate, out_rate, cache_write_rate, cache_read_rate = _pricing_for_model(model)
    usd = (
        (max(0, input_tokens) * in_rate)
        + (max(0, output_tokens) * out_rate)
        + (max(0, cache_creation_tokens) * cache_write_rate)
        + (max(0, cache_read_tokens) * cache_read_rate)
    ) / 1_000_000.0
    krw = round(usd * usd_to_krw, 4)
    return round(usd, 6), krw


@dataclass(frozen=True)
class BudgetedQaPrompt:
    """Budget-enforced system + user prompt guaranteed within `max_input_tokens`."""

    system_prompt: str
    user_prompt: str
    estimated_input_tokens: int
    trimmed_history_turns: int
    trimmed_chunks: int


class QaPromptBudgeter:
    """Assembles Q&A prompts while strictly capping input tokens at settings limit."""

    def __init__(self, max_input_tokens: int = 5000, similarity_threshold: float = 0.72) -> None:
        self.max_input_tokens = max(512, max_input_tokens)
        self.similarity_threshold = similarity_threshold

    def build(
        self,
        query: QueryPayload,
        context: RetrievedContext,
        judge_reasons: list[str] | None = None,
    ) -> BudgetedQaPrompt:
        template = load_prompt_template("qa_anchor_answer")
        base_system = template.render(
            locale=query.locale,
            player_count=query.player_count,
            similarity_threshold=self.similarity_threshold,
        )
        json_contract = (
            '\nRespond strictly with JSON object: {"conclusion": "<1-2 concise sentences>", '
            '"other_count_notes": ["<optional other player count bullet>"], '
            '"mechanics": "<optional supplementary markdown for dense mode or empty>", '
            '"delta": "<markdown or null>", "used_node_ids": ["..."], '
            '"used_history": false, "resolved_question": "<standalone question without '
            'pronouns when used_history is true, else null>"}.'
        )
        system_prompt = f"{base_system.strip()}{json_contract}"
        system_tokens = estimate_tokens(system_prompt)
        remaining = max(256, self.max_input_tokens - system_tokens)

        clean_expansions = sorted({exp for exp in query.expansion_ids if exp})
        header_lines = [
            f"game_id={query.game_id} | edition={query.edition or 'base'} | "
            f"expansions={','.join(clean_expansions) or 'none'} | "
            f"player_count={query.player_count} | density={query.density_mode.value} | "
            f"locale={query.locale} | slide_id={query.slide_id}",
        ]
        if judge_reasons:
            header_lines.append("previous_judge_errors=" + "; ".join(judge_reasons[:4]))
        header_text = "\n".join(header_lines)

        question_budget = max(128, min(600, remaining // 3))
        question_text = _truncate_to_token_budget(query.question.strip(), question_budget)
        question_section = f"Question:\n{question_text}"

        fixed_prefix = f"{header_text}\n\n{question_section}"
        fixed_tokens = estimate_tokens(fixed_prefix)
        budget_left = max(0, remaining - fixed_tokens)

        def _fmt_node(tag: str, node: GraphNode) -> str:
            title = node.localized_title(query.locale)
            desc = node.localized_description(query.locale)
            page = f"p.{node.page_number}" if node.page_number is not None else "p.?"
            return f"[{tag}] ({node.node_id}, {page}) {title}: {desc}"

        context_lines: list[str] = []
        trimmed_chunks = 0

        # Priority 1: Overrides & Clarifying rulings
        for node in context.override_exceptions:
            line = _truncate_to_token_budget(_fmt_node("OVERRIDE", node), max(80, budget_left))
            cost = estimate_tokens(line)
            if cost <= budget_left:
                context_lines.append(line)
                budget_left -= cost
            else:
                trimmed_chunks += 1

        for node in context.clarifying_rulings:
            line = _truncate_to_token_budget(_fmt_node("RULING", node), max(80, budget_left))
            cost = estimate_tokens(line)
            if cost <= budget_left:
                context_lines.append(line)
                budget_left -= cost
            else:
                trimmed_chunks += 1

        # Priority 2: Anchor analogy (already verified >= threshold)
        if context.anchor_match is not None and budget_left >= 64:
            anchor = context.anchor_match
            delta_note = anchor.localized_delta_note(query.locale)
            anchor_line = _truncate_to_token_budget(
                f"[ANCHOR] {anchor.anchor_game_id} (sim={anchor.similarity:.2f}): {delta_note}",
                min(220, budget_left),
            )
            cost = estimate_tokens(anchor_line)
            if cost <= budget_left:
                context_lines.append(anchor_line)
                budget_left -= cost

        # Priority 3: Primary nodes & rule chunks
        seen_ids = {n.node_id for n in (*context.override_exceptions, *context.clarifying_rulings)}
        for tag, nodes in (("PRIMARY", context.primary_nodes), ("CHUNK", context.rule_chunks)):
            for node in nodes:
                if node.node_id in seen_ids:
                    continue
                seen_ids.add(node.node_id)
                if budget_left < 48:
                    trimmed_chunks += 1
                    continue
                line = _truncate_to_token_budget(
                    _fmt_node(tag, node),
                    min(450, budget_left),
                )
                cost = estimate_tokens(line)
                if cost <= budget_left:
                    context_lines.append(line)
                    budget_left -= cost
                else:
                    trimmed_chunks += 1

        # Priority 3.5: Component anatomy zone notes & icon_legend definitions
        for note in context.component_notes:
            if budget_left < 48:
                break
            line = _truncate_to_token_budget(note, min(220, budget_left))
            cost = estimate_tokens(line)
            if cost <= budget_left:
                context_lines.append(line)
                budget_left -= cost

        # Priority 4: Recent multi-turn history (newest turns kept first within remaining budget)
        kept_turns: list[str] = []
        trimmed_history = 0
        history_cap = min(budget_left, max(0, remaining // 4))
        for turn in reversed(query.recent_history[-6:]):
            per_turn_cap = min(history_cap, 220)
            if per_turn_cap < 32:
                trimmed_history += 1
                continue
            turn_body = _truncate_to_token_budget(turn.content.strip(), per_turn_cap - 12)
            turn_line = f"{turn.role}: {turn_body}"
            cost = estimate_tokens(turn_line)
            if cost <= history_cap and cost <= budget_left:
                kept_turns.append(turn_line)
                history_cap -= cost
                budget_left -= cost
            else:
                trimmed_history += 1
        kept_turns.reverse()
        if len(query.recent_history) > 6:
            trimmed_history += len(query.recent_history) - 6

        sections = [fixed_prefix]
        if context_lines:
            sections.append("Retrieved Context:\n" + "\n".join(context_lines))
        if kept_turns:
            sections.append("Recent History:\n" + "\n".join(kept_turns))

        user_prompt = "\n\n".join(sections)
        total_tokens = system_tokens + estimate_tokens(user_prompt)
        if total_tokens > self.max_input_tokens:
            allowed_user = max(128, self.max_input_tokens - system_tokens)
            user_prompt = _truncate_to_token_budget(user_prompt, allowed_user)
            total_tokens = system_tokens + estimate_tokens(user_prompt)

        return BudgetedQaPrompt(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            estimated_input_tokens=total_tokens,
            trimmed_history_turns=trimmed_history,
            trimmed_chunks=trimmed_chunks,
        )


@dataclass(frozen=True)
class LlmUsageRecord:
    recorded_at: datetime
    purpose: str
    query_id: str | None
    game_id: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    estimated_cost_usd: float
    estimated_cost_krw: float

    def to_json_line(self) -> str:
        payload = {
            "recorded_at": self.recorded_at.isoformat(),
            "purpose": self.purpose,
            "query_id": self.query_id,
            "game_id": self.game_id,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_creation_tokens": self.cache_creation_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
            "estimated_cost_krw": self.estimated_cost_krw,
        }
        return json.dumps(payload, ensure_ascii=False)


class LlmUsageLogger:
    """Append-only usage ledger for Anthropic token consumption and KRW unit economics."""

    def __init__(
        self,
        log_path: Path | None = None,
        usd_to_krw: float = 1400.0,
        sink: Callable[[LlmUsageRecord], None] | None = None,
    ) -> None:
        self.log_path = log_path
        self.usd_to_krw = usd_to_krw
        self.sink = sink

    def record(
        self,
        *,
        purpose: str,
        query_id: str | None,
        game_id: str,
        model: str,
        usage: dict[str, Any],
    ) -> LlmUsageRecord:
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        cache_creation_tokens = int(usage.get("cache_creation_input_tokens") or 0)
        cache_read_tokens = int(usage.get("cache_read_input_tokens") or 0)
        cost_usd, cost_krw = estimate_anthropic_cost(
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_tokens=cache_creation_tokens,
            cache_read_tokens=cache_read_tokens,
            usd_to_krw=self.usd_to_krw,
        )
        entry = LlmUsageRecord(
            recorded_at=datetime.now(UTC),
            purpose=purpose,
            query_id=query_id,
            game_id=game_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_tokens=cache_creation_tokens,
            cache_read_tokens=cache_read_tokens,
            estimated_cost_usd=cost_usd,
            estimated_cost_krw=cost_krw,
        )
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(entry.to_json_line() + "\n")
        if self.sink is not None:
            self.sink(entry)
        return entry


def _extract_json_block(raw_text: str) -> dict[str, Any] | None:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.DOTALL).strip()
    try:
        parsed = json.loads(stripped)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


class AnthropicLlmClient:
    """Token-capped Anthropic Messages API client with single-step escalation."""

    def __init__(
        self,
        settings: Settings,
        usage_logger: LlmUsageLogger | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.api_key = (settings.anthropic_api_key or "").strip()
        self.base_url = (settings.anthropic_base_url or "https://api.anthropic.com").rstrip("/")
        self.usage_logger = usage_logger or LlmUsageLogger(
            log_path=settings.queue_dir / "llm_usage.jsonl",
            usd_to_krw=settings.llm_usd_to_krw,
        )
        self.budgeter = QaPromptBudgeter(
            max_input_tokens=settings.llm_qa_max_input_tokens,
            similarity_threshold=settings.similarity_analogy_threshold,
        )
        self.transport = transport

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    async def call_messages(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        purpose: str,
        query_id: str | None,
        game_id: str,
    ) -> tuple[str, LlmUsageRecord]:
        if not self.enabled:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")

        capped_output = min(max(1, max_tokens), self.settings.llm_qa_max_output_tokens)
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": capped_output,
            "system": [
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": user_prompt}],
        }
        retryable_codes = {429, 500, 502, 503, 504, 529}
        data: dict[str, Any] = {}
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=30.0,
                    transport=self.transport,
                    trust_env=False,
                ) as client:
                    resp = await client.post(
                        f"{self.base_url}/v1/messages", headers=headers, json=payload
                    )
                    if resp.status_code in retryable_codes and attempt < 2:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    break
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt >= 2:
                    raise
                await asyncio.sleep(0.5 * (2**attempt))

        blocks = data.get("content") or []
        text_parts = [
            str(block.get("text") or "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        response_text = "\n".join(part for part in text_parts if part).strip()
        usage_raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage_record = self.usage_logger.record(
            purpose=purpose,
            query_id=query_id,
            game_id=game_id,
            model=model,
            usage=usage_raw,
        )
        return response_text, usage_record

    def _build_answer_from_text(
        self,
        *,
        query: QueryPayload,
        context: RetrievedContext,
        synthesizer: LocalGraphRagSynthesizer,
        raw_response: str,
        worker_name: str,
    ) -> AnswerPayload:
        locale: Locale = query.locale
        parsed = _extract_json_block(raw_response)

        conclusion_text = ""
        other_count_notes: list[str] = []
        mechanics_text = ""
        llm_delta: str | None = None
        llm_node_ids: list[str] | None = None
        used_history = False
        resolved_question: str | None = None
        if parsed is not None:
            mechanics_text = str(parsed.get("mechanics") or "").strip()
            if "conclusion" in parsed:
                conclusion_text = str(parsed.get("conclusion") or "").strip()
            elif mechanics_text:
                conclusion_text = mechanics_text.splitlines()[0].strip()
            raw_notes = parsed.get("other_count_notes")
            if isinstance(raw_notes, list):
                other_count_notes = [str(item).strip() for item in raw_notes if str(item).strip()]
            raw_delta = parsed.get("delta")
            llm_delta = str(raw_delta).strip() if raw_delta is not None else None
            if "used_node_ids" in parsed and isinstance(parsed.get("used_node_ids"), list):
                llm_node_ids = [str(item) for item in parsed["used_node_ids"] if item]
            used_history = bool(parsed.get("used_history", False))
            raw_rq = parsed.get("resolved_question")
            if isinstance(raw_rq, str) and raw_rq.strip():
                resolved_question = raw_rq.strip()
        elif raw_response.strip():
            conclusion_text = raw_response.strip().splitlines()[0].strip()
            mechanics_text = raw_response.strip()

        empty_conclusion = not conclusion_text
        if empty_conclusion and not mechanics_text:
            mechanics_text = (
                "Insufficient detail generated."
                if locale == "en"
                else "응답 내용이 비어 있습니다."
            )

        title_lookup = (
            synthesizer.game_titles_en
            if locale == "en" and synthesizer.game_titles_en
            else synthesizer.game_titles
        )
        anchor_text: str | None = None
        anchor_game_id: str | None = None
        anchor_similarity: float | None = None
        delta_parts: list[str] = []

        if context.anchor_match is not None:
            match = context.anchor_match
            anchor_text = format_anchor_text(match, title_lookup, locale=locale)
            anchor_game_id = match.anchor_game_id
            anchor_similarity = match.similarity
            delta_note = match.localized_delta_note(locale)
            if delta_note:
                delta_parts.append(f"{anchor_delta_prefix(locale)} {delta_note}")
        if llm_delta:
            delta_parts.append(llm_delta)

        delta_text = "\n".join(delta_parts) if delta_parts else None
        citations = synthesizer._build_citations(context, locale=locale)
        required_ids = [
            n.node_id
            for n in (
                context.override_exceptions
                + context.clarifying_rulings
                + context.primary_nodes
                + context.rule_chunks
            )
        ]
        known_ids = set(required_ids)
        if llm_node_ids is not None:
            used_node_ids = list(dict.fromkeys(nid for nid in llm_node_ids if nid in known_ids))
        else:
            used_node_ids = list(dict.fromkeys(required_ids))

        clean_expansions = sorted({exp for exp in query.expansion_ids if exp})
        condition_ko, condition_en = format_condition_labels(
            query.player_count,
            query.edition,
            clean_expansions,
            expansion_titles=synthesizer.expansion_titles.get(query.game_id),
            expansion_titles_en=synthesizer.expansion_titles_en.get(query.game_id),
        )
        rendered_markdown = render_answer_markdown(
            player_count=query.player_count,
            anchor_text=anchor_text,
            mechanics_text=mechanics_text,
            delta_text=delta_text,
            citations=citations,
            locale=locale,
            conclusion=conclusion_text,
            other_count_notes=other_count_notes,
        )
        initial_reasons = (
            ["empty_conclusion: LLM returned empty conclusion"] if empty_conclusion else []
        )
        return AnswerPayload(
            query_id=query.query_id,
            game_id=query.game_id,
            player_count=query.player_count,
            edition=query.edition,
            expansion_ids=clean_expansions,
            condition_label_ko=condition_ko,
            condition_label_en=condition_en,
            cache_hit=False,
            structured=StructuredAnswer(
                conclusion=conclusion_text or None,
                other_count_notes=other_count_notes,
                anchor=anchor_text,
                anchor_game_id=anchor_game_id,
                anchor_similarity=anchor_similarity,
                mechanics=mechanics_text,
                delta=delta_text,
                used_history=used_history,
                resolved_question=resolved_question,
            ),
            rendered_markdown=rendered_markdown,
            citations=citations,
            used_node_ids=used_node_ids,
            judge_passed=False,
            judge_reasons=initial_reasons,
            ai_disclosure=build_ai_disclosure(worker_name=worker_name, locale=locale),
        )

    async def generate_qa_answer(
        self,
        *,
        query: QueryPayload,
        context: RetrievedContext,
        synthesizer: LocalGraphRagSynthesizer,
        judge: JudgeValidator,
    ) -> AnswerPayload:
        """Synthesize Q&A once using primary Haiku model (strictly capped; no Q&A escalation)."""
        prompt = self.budgeter.build(query, context)
        raw_primary, _ = await self.call_messages(
            model=self.settings.llm_qa_model,
            system_prompt=prompt.system_prompt,
            user_prompt=prompt.user_prompt,
            max_tokens=self.settings.llm_qa_max_output_tokens,
            purpose="qa_primary",
            query_id=query.query_id,
            game_id=query.game_id,
        )
        primary_draft = self._build_answer_from_text(
            query=query,
            context=context,
            synthesizer=synthesizer,
            raw_response=raw_primary,
            worker_name=f"api:{self.settings.llm_qa_model}",
        )
        validated = judge.validate(primary_draft, context)
        if primary_draft.judge_reasons:
            return validated.model_copy(
                update={
                    "judge_passed": False,
                    "judge_reasons": list(
                        dict.fromkeys([*primary_draft.judge_reasons, *validated.judge_reasons])
                    ),
                }
            )
        return validated
