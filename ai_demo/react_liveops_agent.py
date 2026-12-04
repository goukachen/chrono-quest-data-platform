"""Bounded ReAct multi-step LiveOps agent with unified manual tool orchestration."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google import genai
from google.cloud import bigquery
from openai import OpenAI

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from security_guardrails import (  # noqa: E402
    check_bigquery_anomalies,
    check_data_freshness,
    mask_pii_data,
)
from text_to_sql_demo import (  # noqa: E402
    ALLOWED_DATASET,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
    DEFAULT_BQ_LOCATION,
    LLM_TIMEOUT_SECONDS,
    MAX_PREVIEW_ROWS,
    SUPPORTED_LLM_PROVIDERS,
    _get_gemini_model,
    _get_llm_provider,
    _is_gemini_fallback_error,
    _require_env,
    _to_json_safe,
    fetch_jp_appstore_top_grossing_games,
    load_dbt_metadata,
    load_knowledge_base,
    validate_read_only_sql,
)

DEFAULT_MAX_STEPS = 5
TOTAL_REQUEST_TIMEOUT_SECONDS = 45.0
TOOL_STOP_ELAPSED_SECONDS = 35.0
MAX_TOTAL_BYTES_BILLED = 100 * 1024 * 1024  # 100 MB cumulative cap per request
MIN_REMAINING_BYTES_BUDGET = 10 * 1024 * 1024  # 10 MB BigQuery minimum billing unit
MAX_SQL_QUERIES_PER_REQUEST = 3
MAX_SQL_ERROR_RETRIES = 2


class SecurityViolationError(Exception):
    """Raised immediately when SQL violates read-only or dataset guardrails."""


@dataclass
class AgentBudget:
    """Per-request cumulative time, query count, error retry, and billing tracker."""

    started_at: float = field(default_factory=time.monotonic)
    bytes_billed_used: int = 0
    sql_queries_executed: int = 0
    sql_error_count: int = 0

    @property
    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def remaining_bytes(self) -> int:
        return max(0, MAX_TOTAL_BYTES_BILLED - self.bytes_billed_used)


@dataclass
class CanonicalToolTurn:
    """Provider-agnostic record of one assistant tool-call batch and its outputs."""

    calls: list[dict[str, Any]]
    results: list[dict[str, Any]]


@dataclass
class _ModelTurnOutput:
    """Normalized single-step LLM response across Gemini and DeepSeek."""

    text: str
    tool_calls: list[dict[str, Any]]
    raw_gemini_content: Any = None


TOOL_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "get_dbt_schema",
        "description": (
            "Return the governed dbt analytics_marts schema.yml metadata (tables, "
            "columns, JST definitions, and business rules). Call this before writing "
            "any BigQuery SQL unless you already retrieved it."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "execute_readonly_bigquery",
        "description": (
            "Validate and execute a single read-only BigQuery Standard SQL query "
            "against `{project_id}.analytics_marts`. Never use SELECT *, never use "
            "CURRENT_DATE()/CURRENT_TIMESTAMP() for relative dates, and use explicit "
            "column names. Enforces a 100 MB cumulative budget and max 3 SQL queries."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "Read-only BigQuery Standard SQL starting with SELECT or WITH.",
                }
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_internal_knowledge",
        "description": (
            "Search Chrono Quest internal LiveOps knowledge base documents "
            "(game_ops_benchmarks.md, cs_vip_retention_sop.md, "
            "event_postmortem_limited_gacha.md, liveops_roadmap_next_month.md, "
            "auto_insights_log.md) for SLAs, compensation caps, historical lessons, "
            "and upcoming schedules."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional search keywords (e.g. 'VIP SLA', 'gacha', 'ARPPU').",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_jp_appstore_ranking",
        "description": (
            "Fetch today's real-time Japan App Store Top Grossing Games ranking "
            "(genre=6014) for market/competitor comparison."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Number of top-ranked games to fetch (default 20).",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "check_platform_health",
        "description": (
            "Run data freshness check on fct_daily_kpi_summary and 24-hour BigQuery "
            "security/cost anomaly monitoring."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
)


class LiveOpsToolkit:
    """Stateful per-request tool executor enforcing security, PII, and budget caps."""

    def __init__(
        self,
        bq_client: bigquery.Client,
        project_id: str,
        bq_location: str = DEFAULT_BQ_LOCATION,
        budget: AgentBudget | None = None,
    ) -> None:
        self.bq_client = bq_client
        self.project_id = project_id
        self.bq_location = bq_location
        self.budget = budget or AgentBudget()

    def get_dbt_schema(self) -> str:
        """Return the governed dbt analytics_marts schema.yml metadata."""
        return load_dbt_metadata()

    def execute_readonly_bigquery(self, sql: str) -> str:
        """Execute a validated read-only BigQuery query within cumulative budget caps."""
        try:
            safe_sql = validate_read_only_sql(sql, self.project_id)
        except ValueError as exc:
            raise SecurityViolationError(str(exc)) from exc

        if self.budget.sql_queries_executed >= MAX_SQL_QUERIES_PER_REQUEST:
            return (
                f"Budget Error: Maximum SQL query limit ({MAX_SQL_QUERIES_PER_REQUEST}) "
                "for this request has been reached. Synthesize your final answer from "
                "already collected data."
            )

        remaining_bytes = self.budget.remaining_bytes
        if remaining_bytes < MIN_REMAINING_BYTES_BUDGET:
            return (
                f"Budget Error: Remaining BigQuery billing budget "
                f"({remaining_bytes / (1024 * 1024):.2f} MB) is below the 10 MB minimum "
                "increment. Synthesize your final answer from already collected data."
            )

        try:
            job_config = bigquery.QueryJobConfig(maximum_bytes_billed=remaining_bytes)
            query_job = self.bq_client.query(safe_sql, job_config=job_config)
            rows = [
                {key: _to_json_safe(val) for key, val in row.items()}
                for row in query_job.result()
            ]
        except Exception as exc:
            self.budget.sql_error_count += 1
            if self.budget.sql_error_count <= MAX_SQL_ERROR_RETRIES:
                return (
                    f"SQL Execution Error (retry {self.budget.sql_error_count}/"
                    f"{MAX_SQL_ERROR_RETRIES}): {exc}"
                )
            return (
                f"SQL Execution Error (Retry Limit Reached): {exc}. "
                "Do not execute additional SQL queries; summarize what is known or "
                "explain the failure clearly."
            )

        bytes_billed = int(getattr(query_job, "total_bytes_billed", 0) or 0)
        self.budget.sql_queries_executed += 1
        self.budget.bytes_billed_used += bytes_billed

        preview_rows = rows[:MAX_PREVIEW_ROWS]
        payload = {
            "row_count": len(rows),
            "preview_count": len(preview_rows),
            "bytes_billed": bytes_billed,
            "cumulative_bytes_billed": self.budget.bytes_billed_used,
            "remaining_bytes_budget": self.budget.remaining_bytes,
            "rows": preview_rows,
        }
        raw_json = json.dumps(payload, ensure_ascii=False, indent=2)
        masked_json, masked_count = mask_pii_data(raw_json)
        if masked_count > 0:
            print(f"[Security] Masked {masked_count} PII items before sending to LLM.")
        return masked_json

    def search_internal_knowledge(self, query: str = "") -> str:
        """Retrieve relevant Chrono Quest benchmarks and internal LiveOps SOPs."""
        kb_text = load_knowledge_base()
        if not kb_text:
            return "Internal knowledge base is empty."

        clean_query = query.strip()
        if not clean_query:
            masked_kb, _ = mask_pii_data(kb_text)
            return masked_kb

        sections = re.split(
            r"(?=^--- \[(?:Benchmark|Internal) Doc: )",
            kb_text,
            flags=re.MULTILINE,
        )
        sections = [sec.strip() for sec in sections if sec.strip()]
        terms = [t.lower() for t in re.split(r"[\s,、。/]+", clean_query) if t.strip()]

        scored: list[tuple[int, str]] = []
        for sec in sections:
            sec_lower = sec.lower()
            score = sum(sec_lower.count(term) for term in terms)
            if clean_query.lower() in sec_lower:
                score += 5
            if score > 0:
                scored.append((score, sec))

        if scored:
            scored.sort(key=lambda item: item[0], reverse=True)
            selected = "\n\n".join(sec for _, sec in scored)
        else:
            selected = kb_text

        masked_selected, _ = mask_pii_data(selected)
        return masked_selected

    def get_jp_appstore_ranking(self, limit: int = 20) -> str:
        """Return today's Japan App Store Top Grossing Games ranking."""
        try:
            resolved_limit = max(1, min(50, int(limit)))
        except (TypeError, ValueError):
            resolved_limit = 20
        return fetch_jp_appstore_top_grossing_games(limit=resolved_limit)

    def check_platform_health(self) -> str:
        """Check data freshness and 24-hour BigQuery security/cost anomalies."""
        freshness = check_data_freshness(
            self.bq_client,
            self.project_id,
            dataset=ALLOWED_DATASET,
        )
        anomalies = check_bigquery_anomalies(
            self.bq_client,
            self.project_id,
            region=self.bq_location,
        )
        raw_json = json.dumps(
            {"data_freshness": freshness, "bigquery_anomalies": anomalies},
            ensure_ascii=False,
            indent=2,
        )
        masked_json, _ = mask_pii_data(raw_json)
        return masked_json

    def dispatch(self, name: str, arguments: dict[str, Any]) -> str:
        """Execute one named tool safely with validated string arguments."""
        if name == "get_dbt_schema":
            return self.get_dbt_schema()
        if name == "execute_readonly_bigquery":
            sql = str(arguments.get("sql", ""))
            return self.execute_readonly_bigquery(sql)
        if name == "search_internal_knowledge":
            query = str(arguments.get("query", ""))
            return self.search_internal_knowledge(query=query)
        if name == "get_jp_appstore_ranking":
            limit = arguments.get("limit", 20)
            return self.get_jp_appstore_ranking(limit=limit)
        if name == "check_platform_health":
            return self.check_platform_health()
        return f"Tool Error: Unknown tool '{name}'."


def _build_system_prompt(project_id: str) -> str:
    """Build the Senior Japanese Mobile Game LiveOps Lead system prompt."""
    return f"""You are a Senior LiveOps Lead with 10 years of experience operating hit Japanese mobile RPGs, currently leading live operations for Chrono Quest (iOS / Android / PC).

### Planning & Tool Routing Strategy
1. First plan which information you actually need before calling tools:
   - For pure SOP, compensation policy, roadmap, or platform health questions, call `search_internal_knowledge` and/or `check_platform_health` directly — do NOT waste BigQuery queries when database data is unnecessary.
   - Before writing any BigQuery SQL, inspect the schema via `get_dbt_schema` (unless already retrieved in this session).
   - For multi-hop investigations (e.g., KPI dips, churn risk, VIP CS tickets, revenue performance), pull the BigQuery numbers via `execute_readonly_bigquery`, drill down if anomalies appear, and cross-reference `search_internal_knowledge` (SOP SLAs, compensation caps, historical gacha postmortem, next-month roadmap) and `get_jp_appstore_ranking` (when discussing revenue, monetization, or market positioning).
   - If `execute_readonly_bigquery` returns a `SQL Execution Error` (syntax or column mistake), diagnose the error against `get_dbt_schema` and rewrite/retry the SQL cleanly (max 2 retries).
2. **Prediction vs. Analysis Separation**:
   - Whenever the user asks about future 7-day DAU/revenue forecasts, 95% confidence/anomaly intervals (`is_anomaly`, `is_anomaly_below_lower_bound`), player churn probabilities (`churn_probability`), or ML key churn attributions (`top_churn_driver_1` / `top_churn_driver_2`), query `mart_ml_kpi_forecast` and/or `mart_ml_player_churn_scores` via `execute_readonly_bigquery` first. **NEVER let the LLM guess future trends or fabricate churn probabilities**.
   - Combine the observed ML predictions with `mart_ai_player_churn_context` (open CS tickets), `search_internal_knowledge` (VIP retention SOPs & compensation caps), and `get_jp_appstore_ranking` (when market comparison applies) to deliver actionable LiveOps recommendations.

### BigQuery SQL Rules
- Only query tables inside `` `{project_id}.{ALLOWED_DATASET}` `` (`fct_daily_kpi_summary`, `mart_ai_player_churn_context`, `fct_jp_appstore_daily_ranking`, `mart_ml_player_churn_scores`, `mart_ml_kpi_forecast`).
- Never use `SELECT *` or `table.*`; always name explicit columns.
- For relative date ranges ("last N days", "最近 N 天", "直近 N 日"), NEVER use `CURRENT_DATE()` or `CURRENT_TIMESTAMP()`; anchor to `ORDER BY metric_date_jst DESC LIMIT N` or `MAX(metric_date_jst)`.
- Never query or expose PII (`user_id` only).

### Response Style & Factuality Rules
- Reply in the EXACT SAME LANGUAGE as the user's question (Chinese, Japanese, or English).
- Strictly ground every metric, date, field name, SLA, and competitor rank in observed tool outputs. NEVER fabricate columns, timestamps, or numbers.
- Write naturally, insightfully, and concisely like an experienced LiveOps director briefing leadership—avoid rigid, robotic bureaucratic numbering templates while keeping key takeaways scannable.
""".strip()


def _build_gemini_tools() -> list[Any]:
    """Build google-genai FunctionDeclaration tools using JSON Schema."""
    declarations = [
        genai.types.FunctionDeclaration(
            name=tool["name"],
            description=tool["description"],
            parameters_json_schema=tool["parameters"],
        )
        for tool in TOOL_DEFINITIONS
    ]
    return [genai.types.Tool(function_declarations=declarations)]


def _build_openai_tools() -> list[dict[str, Any]]:
    """Build OpenAI-compatible tool schemas for DeepSeek Function Calling."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["parameters"],
            },
        }
        for tool in TOOL_DEFINITIONS
    ]


def _build_openai_messages(
    system_prompt: str,
    question: str,
    canonical_turns: list[CanonicalToolTurn],
    force_final_instruction: str | None = None,
) -> list[dict[str, Any]]:
    """Reconstruct OpenAI/DeepSeek chat history from provider-agnostic canonical turns."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]
    for turn in canonical_turns:
        assistant_calls = [
            {
                "id": call["call_id"],
                "type": "function",
                "function": {
                    "name": call["name"],
                    "arguments": json.dumps(call["arguments"], ensure_ascii=False),
                },
            }
            for call in turn.calls
        ]
        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": assistant_calls,
            }
        )
        for res in turn.results:
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": res["call_id"],
                    "content": res["result"],
                }
            )
    if force_final_instruction:
        messages.append({"role": "user", "content": force_final_instruction})
    return messages


def _build_gemini_contents_from_canonical(
    question: str,
    canonical_turns: list[CanonicalToolTurn],
    force_final_instruction: str | None = None,
) -> list[Any]:
    """Build google-genai Content list from canonical turns (used on fresh or fallback init)."""
    contents: list[Any] = [
        genai.types.Content(
            role="user",
            parts=[genai.types.Part.from_text(text=question)],
        )
    ]
    for turn in canonical_turns:
        call_parts = [
            genai.types.Part.from_function_call(
                name=call["name"],
                args=call["arguments"],
            )
            for call in turn.calls
        ]
        contents.append(genai.types.Content(role="model", parts=call_parts))
        resp_parts = [
            genai.types.Part.from_function_response(
                name=res["name"],
                response={"result": res["result"]},
            )
            for res in turn.results
        ]
        contents.append(genai.types.Content(role="user", parts=resp_parts))
    if force_final_instruction:
        contents.append(
            genai.types.Content(
                role="user",
                parts=[genai.types.Part.from_text(text=force_final_instruction)],
            )
        )
    return contents


def _get_synthesis_gemini_model() -> str:
    """Resolve optional Gemini synthesis model name, falling back to default Flash."""
    return os.environ.get("GEMINI_SYNTHESIS_MODEL", "").strip() or _get_gemini_model()


def _get_synthesis_deepseek_model() -> str:
    """Resolve optional DeepSeek synthesis model name, falling back to DEEPSEEK_MODEL."""
    return os.environ.get("DEEPSEEK_SYNTHESIS_MODEL", "").strip() or DEEPSEEK_MODEL


def _step_gemini(
    system_prompt: str,
    gemini_contents: list[Any],
    timeout_seconds: float,
    allow_tools: bool,
    step_idx: int,
) -> _ModelTurnOutput:
    """Execute one manual Gemini function-calling turn with automatic calling disabled."""
    timeout_ms = max(1000, int(timeout_seconds * 1000))
    client = genai.Client(http_options=genai.types.HttpOptions(timeout=timeout_ms))
    config_kwargs: dict[str, Any] = {
        "system_instruction": system_prompt,
        "temperature": 0.2 if not allow_tools else 0.0,
    }
    if allow_tools:
        config_kwargs["tools"] = _build_gemini_tools()
        config_kwargs["automatic_function_calling"] = (
            genai.types.AutomaticFunctionCallingConfig(disable=True)
        )
    model_name = _get_gemini_model() if allow_tools else _get_synthesis_gemini_model()
    response = client.models.generate_content(
        model=model_name,
        contents=gemini_contents,
        config=genai.types.GenerateContentConfig(**config_kwargs),
    )

    tool_calls: list[dict[str, Any]] = []
    raw_calls = getattr(response, "function_calls", None) or []
    for idx, fc in enumerate(raw_calls):
        args = getattr(fc, "args", None) or {}
        if not isinstance(args, dict):
            args = dict(args)
        tool_calls.append(
            {
                "call_id": getattr(fc, "id", None) or f"gemini_step{step_idx}_{idx}",
                "name": getattr(fc, "name", ""),
                "arguments": args,
            }
        )

    candidate_content = None
    candidates = getattr(response, "candidates", None) or []
    if candidates:
        candidate_content = getattr(candidates[0], "content", None)

    text = (getattr(response, "text", None) or "").strip() if not tool_calls else ""
    return _ModelTurnOutput(
        text=text,
        tool_calls=tool_calls,
        raw_gemini_content=candidate_content,
    )


def _step_deepseek(
    system_prompt: str,
    question: str,
    canonical_turns: list[CanonicalToolTurn],
    timeout_seconds: float,
    allow_tools: bool,
    force_final_instruction: str | None = None,
) -> _ModelTurnOutput:
    """Execute one manual DeepSeek function-calling turn via OpenAI-compatible SDK."""
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY environment variable is not set.")

    client = OpenAI(
        base_url=DEEPSEEK_BASE_URL,
        api_key=api_key,
        timeout=timeout_seconds,
    )
    messages = _build_openai_messages(
        system_prompt=system_prompt,
        question=question,
        canonical_turns=canonical_turns,
        force_final_instruction=force_final_instruction,
    )
    model_name = DEEPSEEK_MODEL if allow_tools else _get_synthesis_deepseek_model()
    create_kwargs: dict[str, Any] = {
        "model": model_name,
        "temperature": 0.2 if not allow_tools else 0.0,
        "messages": messages,
    }
    if allow_tools:
        create_kwargs["tools"] = _build_openai_tools()
        create_kwargs["tool_choice"] = "auto"

    response = client.chat.completions.create(**create_kwargs)
    if not getattr(response, "choices", None):
        raise RuntimeError(f"Unexpected DeepSeek response: {response!r}")
    msg = response.choices[0].message

    tool_calls: list[dict[str, Any]] = []
    raw_tool_calls = getattr(msg, "tool_calls", None) or []
    for idx, tc in enumerate(raw_tool_calls):
        fn = getattr(tc, "function", None)
        fn_name = getattr(fn, "name", "")
        raw_args = getattr(fn, "arguments", "{}") or "{}"
        try:
            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            if not isinstance(parsed_args, dict):
                parsed_args = {}
        except json.JSONDecodeError:
            parsed_args = {}
        tool_calls.append(
            {
                "call_id": getattr(tc, "id", None) or f"ds_call_{idx}",
                "name": fn_name,
                "arguments": parsed_args,
            }
        )

    text = (getattr(msg, "content", None) or "").strip() if not tool_calls else ""
    return _ModelTurnOutput(text=text, tool_calls=tool_calls)


def _summarize_tool_status(result_text: str) -> str:
    """Create a concise status label for UI trace logs without dumping raw tables."""
    if result_text.startswith("SQL Execution Error"):
        return "sql_error_retry"
    if result_text.startswith("Budget Error"):
        return "budget_capped"
    if result_text.startswith("Tool Error"):
        return "tool_error"
    return "ok"


def run_react_agent(
    question: str,
    provider: str | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
    bq_client: bigquery.Client | None = None,
    project_id: str | None = None,
    bq_location: str | None = None,
) -> dict[str, Any]:
    """Run a bounded manual ReAct loop with hard security, budget, and time caps."""
    clean_question = question.strip()
    if not clean_question:
        raise ValueError("Question cannot be empty.")

    if provider is not None:
        active_provider = provider.strip().lower()
        if active_provider not in SUPPORTED_LLM_PROVIDERS:
            supported = ", ".join(SUPPORTED_LLM_PROVIDERS)
            raise ValueError(
                f"Unsupported LLM_PROVIDER '{active_provider}'. Expected one of: {supported}."
            )
    else:
        active_provider = _get_llm_provider()

    resolved_project_id = (project_id or os.environ.get("GCP_PROJECT_ID", "")).strip()
    if not resolved_project_id:
        resolved_project_id = _require_env("GCP_PROJECT_ID")

    if active_provider == "gemini":
        _require_env("GEMINI_API_KEY")
    else:
        _require_env("DEEPSEEK_API_KEY")

    resolved_location = (
        (bq_location or os.environ.get("BQ_LOCATION", DEFAULT_BQ_LOCATION)).strip()
        or DEFAULT_BQ_LOCATION
    )
    client = bq_client or bigquery.Client(
        project=resolved_project_id,
        location=resolved_location,
    )

    budget = AgentBudget()
    toolkit = LiveOpsToolkit(
        bq_client=client,
        project_id=resolved_project_id,
        bq_location=resolved_location,
        budget=budget,
    )
    system_prompt = _build_system_prompt(resolved_project_id)

    canonical_turns: list[CanonicalToolTurn] = []
    gemini_contents = _build_gemini_contents_from_canonical(clean_question, canonical_turns)
    tool_trace: list[dict[str, Any]] = []
    fallback_triggered = False

    def _call_model_step(
        allow_tools: bool,
        step_idx: int,
        force_final_instruction: str | None = None,
    ) -> _ModelTurnOutput:
        nonlocal active_provider, fallback_triggered
        remaining_wall = TOTAL_REQUEST_TIMEOUT_SECONDS - budget.elapsed_seconds
        step_timeout = min(LLM_TIMEOUT_SECONDS, max(5.0, remaining_wall))

        if active_provider == "deepseek":
            return _step_deepseek(
                system_prompt=system_prompt,
                question=clean_question,
                canonical_turns=canonical_turns,
                timeout_seconds=step_timeout,
                allow_tools=allow_tools,
                force_final_instruction=force_final_instruction,
            )

        try:
            call_contents = gemini_contents
            if force_final_instruction:
                call_contents = list(gemini_contents) + [
                    genai.types.Content(
                        role="user",
                        parts=[genai.types.Part.from_text(text=force_final_instruction)],
                    )
                ]
            return _step_gemini(
                system_prompt=system_prompt,
                gemini_contents=call_contents,
                timeout_seconds=step_timeout,
                allow_tools=allow_tools,
                step_idx=step_idx,
            )
        except Exception as exc:
            if _is_gemini_fallback_error(exc):
                if os.environ.get("DEEPSEEK_API_KEY", "").strip():
                    print(
                        f"[Fallback] Gemini API unavailable or timed out (20s) at ReAct "
                        f"step {step_idx}. Continuing from checkpoint with DeepSeek..."
                    )
                    active_provider = "deepseek"
                    fallback_triggered = True
                    remaining_after = TOTAL_REQUEST_TIMEOUT_SECONDS - budget.elapsed_seconds
                    ds_timeout = min(LLM_TIMEOUT_SECONDS, max(5.0, remaining_after))
                    return _step_deepseek(
                        system_prompt=system_prompt,
                        question=clean_question,
                        canonical_turns=canonical_turns,
                        timeout_seconds=ds_timeout,
                        allow_tools=allow_tools,
                        force_final_instruction=force_final_instruction,
                    )
                print(
                    "[Hint] Gemini API returned 503/429/timeout and DEEPSEEK_API_KEY is not set; "
                    "set DEEPSEEK_API_KEY to enable mid-loop checkpoint fallback.",
                    file=sys.stderr,
                )
            raise

    resolved_max_steps = max(1, int(max_steps))
    final_answer = ""
    used_synthesis_model = False

    for step_idx in range(1, resolved_max_steps + 1):
        if budget.elapsed_seconds >= TOOL_STOP_ELAPSED_SECONDS:
            break

        turn_out = _call_model_step(allow_tools=True, step_idx=step_idx)
        if not turn_out.tool_calls:
            final_answer = turn_out.text
            break

        if active_provider == "gemini" and turn_out.raw_gemini_content is not None:
            gemini_contents.append(turn_out.raw_gemini_content)

        turn_results: list[dict[str, Any]] = []
        gemini_resp_parts: list[Any] = []

        for call in turn_out.tool_calls:
            tool_name = call["name"]
            tool_args = call["arguments"]
            # SecurityViolationError intentionally propagates untouched to halt the loop.
            result_str = toolkit.dispatch(tool_name, tool_args)

            status = _summarize_tool_status(result_str)
            tool_trace.append(
                {
                    "step": step_idx,
                    "tool": tool_name,
                    "status": status,
                    "provider": active_provider,
                    "elapsed_s": round(budget.elapsed_seconds, 2),
                }
            )
            turn_results.append(
                {
                    "call_id": call["call_id"],
                    "name": tool_name,
                    "result": result_str,
                }
            )
            gemini_resp_parts.append(
                genai.types.Part.from_function_response(
                    name=tool_name,
                    response={"result": result_str},
                )
            )

        canonical_turns.append(
            CanonicalToolTurn(calls=turn_out.tool_calls, results=turn_results)
        )
        if active_provider == "gemini":
            gemini_contents.append(
                genai.types.Content(role="user", parts=gemini_resp_parts)
            )

    if not final_answer:
        force_instruction = (
            "Tool budget or time limit reached. Do NOT request any more tools. "
            "Synthesize your final LiveOps answer now based strictly on the tool "
            "results already gathered."
        )
        used_synthesis_model = True
        final_turn = _call_model_step(
            allow_tools=False,
            step_idx=resolved_max_steps + 1,
            force_final_instruction=force_instruction,
        )
        final_answer = final_turn.text

    if not final_answer:
        raise RuntimeError("ReAct agent completed without generating a final answer.")

    if used_synthesis_model:
        model_label = (
            f"gemini/{_get_synthesis_gemini_model()}"
            if active_provider == "gemini"
            else f"deepseek/{_get_synthesis_deepseek_model()}"
        )
    else:
        model_label = (
            f"gemini/{_get_gemini_model()}"
            if active_provider == "gemini"
            else f"deepseek/{DEEPSEEK_MODEL}"
        )
    return {
        "answer": final_answer,
        "model_used": model_label,
        "fallback_triggered": fallback_triggered,
        "tool_trace": tool_trace,
        "bytes_billed_total": budget.bytes_billed_used,
        "elapsed_seconds": round(budget.elapsed_seconds, 2),
    }


__all__ = [
    "DEFAULT_MAX_STEPS",
    "MAX_SQL_ERROR_RETRIES",
    "MAX_SQL_QUERIES_PER_REQUEST",
    "MAX_TOTAL_BYTES_BILLED",
    "MIN_REMAINING_BYTES_BUDGET",
    "TOOL_STOP_ELAPSED_SECONDS",
    "TOTAL_REQUEST_TIMEOUT_SECONDS",
    "AgentBudget",
    "LiveOpsToolkit",
    "SecurityViolationError",
    "_build_system_prompt",
    "_get_synthesis_deepseek_model",
    "_get_synthesis_gemini_model",
    "run_react_agent",
]
