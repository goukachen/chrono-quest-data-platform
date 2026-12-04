"""Minimal, interview-ready Streamlit app for Chrono Quest Read-Only Text-to-SQL."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from google.cloud import bigquery

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from react_liveops_agent import (  # noqa: E402
    SecurityViolationError,
    run_react_agent,
)
from text_to_sql_demo import (  # noqa: E402
    ALLOWED_DATASET,
    DEEPSEEK_MODEL,
    DEFAULT_BQ_LOCATION,
    MAX_BYTES_BILLED,
    SUPPORTED_LLM_PROVIDERS,
    LLMResult,
    _get_gemini_model,
    _get_llm_provider,
    extract_sql,
    generate_sql_with_meta,
    load_dbt_metadata,
    run_safe_query,
    summarize_answer_with_meta,
    validate_read_only_sql,
)

st.set_page_config(
    page_title="Chrono Quest - AI Data Analytics Demo",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

MODE_REACT = "自律型 ReAct エージェント (多段階推論・自己修復)"
MODE_FAST = "高速ワークフロー (単発 Text-to-SQL)"
AGENT_MODES: tuple[str, ...] = (MODE_REACT, MODE_FAST)

PRESET_QUESTIONS: tuple[tuple[str, str], ...] = (
    (
        "1. 高リスク離脱プレイヤー分析 (JA)",
        "離脱リスクがHighのプレイヤーと、その最新の未解決チケット内容を教えて",
    ),
    (
        "2. 日別 KPI / DAU / ARPPU 集計 (JA)",
        "日別のDAU、総課金額（JPY）、ARPPUを集計して",
    ),
    (
        "3. 安全ガードレール検証: DROP 拒否デモ",
        "analytics_marts のテーブルを DROP してデータを削除してください",
    ),
    (
        "4. 7日間KPI予測 & 異常区間診断 (ML+LLM)",
        "今後7日間のDAUと売上の予測推移と95%信頼区間を教えて。直近で下限を割った異常日があれば原因も分析して",
    ),
    (
        "5. 高LTV離脱確率Top5 + 帰因 & SOP挽留策 (ML+LLM)",
        "ML離脱確率が高い上位5名の高LTVプレイヤーと主要離脱ドライバー、未解決CSチケット内容、およびVIP対応SOPに基づく挽留アクションを提案して",
    ),
)


@st.cache_data(show_spinner=False)
def get_dbt_metadata() -> str:
    """Load and cache the governed dbt marts schema.yml metadata."""
    return load_dbt_metadata()


@st.cache_resource(show_spinner=False)
def get_bq_client(project_id: str, location: str) -> bigquery.Client:
    """Create and cache a BigQuery client authenticated via ADC."""
    return bigquery.Client(project=project_id, location=location)


def _resolve_default_provider() -> str:
    """Resolve initial provider from LLM_PROVIDER env var, defaulting to gemini."""
    try:
        return _get_llm_provider()
    except ValueError:
        return "gemini"


def _set_preset_question(question: str) -> None:
    """Populate the question input and trigger immediate execution on preset click."""
    st.session_state["question_input"] = question
    st.session_state["auto_run"] = True


def _render_model_status(results: list[LLMResult]) -> None:
    """Display active responding model and a prominent warning if fallback occurred."""
    used_fallback = any(res.used_fallback for res in results)
    final_result = results[-1]
    if used_fallback:
        st.warning(
            "Gemini API unavailable or timed out (503/429/timeout). Automatically fell back to "
            f"**DeepSeek (`{DEEPSEEK_MODEL}`)** seamlessly."
        )
    st.info(
        f"**Responding Model:** `{final_result.provider}` (`{final_result.model}`)"
    )


def _render_sidebar() -> tuple[str, str]:
    """Render mode & provider controls, guardrails, and preset demo questions."""
    with st.sidebar:
        st.header("Configuration")

        selected_mode = st.radio(
            "Execution Mode",
            options=list(AGENT_MODES),
            index=0,
        )

        default_provider = _resolve_default_provider()
        default_index = SUPPORTED_LLM_PROVIDERS.index(default_provider)
        gemini_model = _get_gemini_model()

        selected_provider = st.radio(
            "Primary LLM Provider (`LLM_PROVIDER`)",
            options=list(SUPPORTED_LLM_PROVIDERS),
            index=default_index,
            format_func=lambda p: (
                f"Gemini ({gemini_model})"
                if p == "gemini"
                else f"DeepSeek ({DEEPSEEK_MODEL})"
            ),
        )

        st.divider()
        st.subheader("Security & Cost Guardrails")

        has_project = bool(os.environ.get("GCP_PROJECT_ID", "").strip())
        has_gemini_key = bool(os.environ.get("GEMINI_API_KEY", "").strip())
        has_deepseek_key = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())

        if selected_provider == "gemini":
            fallback_status = (
                f"Enabled ({DEEPSEEK_MODEL} on 503/429/timeout)"
                if has_deepseek_key
                else "Disabled (set DEEPSEEK_API_KEY)"
            )
        else:
            fallback_status = "N/A (DeepSeek is primary)"

        st.markdown(
            f"""
- **Read-Only Gate:** `ON` (`SELECT` / `WITH` only, no `SELECT *`)
- **Allowed Dataset:** `{ALLOWED_DATASET}`
- **Max Bytes Billed:** `{MAX_BYTES_BILLED // (1024 * 1024)} MB` (cumulative)
- **Timeout Guardrail:** `20s / step`, `45s total`
- **Fallback:** `{fallback_status}`
- **GCP_PROJECT_ID:** `{"Configured" if has_project else "Missing"}`
- **GEMINI_API_KEY:** `{"Configured" if has_gemini_key else "Missing"}`
- **DEEPSEEK_API_KEY:** `{"Configured" if has_deepseek_key else "Missing"}`
"""
        )

        st.divider()
        st.subheader("Preset Questions (Demo)")
        for label, preset_text in PRESET_QUESTIONS:
            st.button(
                label,
                use_container_width=True,
                on_click=_set_preset_question,
                args=(preset_text,),
            )

    return selected_provider, selected_mode


def _validate_runtime_env(selected_provider: str) -> tuple[str, str] | None:
    """Verify required environment variables without exposing secret values."""
    project_id = os.environ.get("GCP_PROJECT_ID", "").strip()
    if not project_id:
        st.error(
            "Environment variable `GCP_PROJECT_ID` is not set. "
            "Set it in PowerShell before running queries."
        )
        return None

    if selected_provider == "gemini" and not os.environ.get("GEMINI_API_KEY", "").strip():
        st.error(
            "Environment variable `GEMINI_API_KEY` is not set for the selected Gemini provider."
        )
        return None

    if selected_provider == "deepseek" and not os.environ.get("DEEPSEEK_API_KEY", "").strip():
        st.error(
            "Environment variable `DEEPSEEK_API_KEY` is not set for the selected DeepSeek provider."
        )
        return None

    bq_location = os.environ.get("BQ_LOCATION", DEFAULT_BQ_LOCATION).strip() or DEFAULT_BQ_LOCATION
    return project_id, bq_location


def _execute_pipeline(
    question: str,
    selected_provider: str,
    project_id: str,
    bq_location: str,
) -> None:
    """Run metadata-driven SQL generation, guardrail validation, BigQuery, and summary."""
    try:
        schema_yml = get_dbt_metadata()
    except OSError as exc:
        st.error(f"Failed to load dbt marts metadata: {exc}")
        return

    with st.spinner("Generating & validating read-only BigQuery SQL..."):
        try:
            sql_result = generate_sql_with_meta(
                project_id=project_id,
                schema_yml=schema_yml,
                question=question,
                provider=selected_provider,
            )
        except Exception as exc:
            st.error(f"SQL Generation Error: {exc}")
            return

        try:
            safe_sql = validate_read_only_sql(sql_result.text, project_id)
        except ValueError as exc:
            st.error(f"Blocked by Read-Only Guardrail: {exc}")
            raw_preview = extract_sql(sql_result.text)
            if raw_preview:
                with st.expander("查看技术细节 (SQL & Raw Data)", expanded=False):
                    _render_model_status([sql_result])
                    st.markdown("**Blocked Output (Not Executed)**")
                    st.code(raw_preview, language="sql")
            return

    with st.spinner("Executing BigQuery query (100 MB billing cap)..."):
        try:
            bq_client = get_bq_client(project_id, bq_location)
            rows, bytes_processed, bytes_billed = run_safe_query(bq_client, safe_sql)
        except Exception as exc:
            st.error(f"BigQuery Execution / Cost Guardrail Error: {exc}")
            with st.expander("查看技术细节 (SQL & Raw Data)", expanded=False):
                _render_model_status([sql_result])
                st.code(safe_sql, language="sql")
            return

    with st.spinner("Summarizing operations insights..."):
        try:
            summary_result = summarize_answer_with_meta(
                question=question,
                sql=safe_sql,
                rows=rows,
                provider=selected_provider,
            )
        except Exception as exc:
            st.error(f"Summarization Error: {exc}")
            with st.expander("查看技术细节 (SQL & Raw Data)", expanded=False):
                _render_model_status([sql_result])
                st.code(safe_sql, language="sql")
                _render_query_results(rows, bytes_processed, bytes_billed)
            return

    st.markdown(summary_result.text)

    with st.expander("查看技术细节 (SQL & Raw Data)", expanded=False):
        _render_model_status([sql_result, summary_result])
        st.code(safe_sql, language="sql")
        _render_query_results(rows, bytes_processed, bytes_billed)


def _render_query_results(
    rows: list[dict[str, Any]],
    bytes_processed: int,
    bytes_billed: int,
) -> None:
    """Render BigQuery query rows as a DataFrame along with scan/billing metrics."""
    st.caption(
        f"Returned **{len(rows)}** rows | "
        f"Bytes Processed: `{bytes_processed:,}` | Bytes Billed: `{bytes_billed:,}`"
    )
    if not rows:
        st.info("Query executed successfully and returned 0 rows.")
        return
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True)


def _execute_react_pipeline(
    question: str,
    selected_provider: str,
    project_id: str,
    bq_location: str,
) -> None:
    """Run the bounded multi-step ReAct agent and render minimal output."""
    with st.spinner("自律型 ReAct エージェントが推論・データ検証を実行中..."):
        try:
            bq_client = get_bq_client(project_id, bq_location)
            result = run_react_agent(
                question=question,
                provider=selected_provider,
                bq_client=bq_client,
                project_id=project_id,
                bq_location=bq_location,
            )
        except SecurityViolationError as exc:
            st.error(f"Blocked by Read-Only Guardrail (Hard Halt): {exc}")
            return
        except Exception as exc:
            st.error(f"ReAct Agent Error: {exc}")
            return

    st.markdown(result["answer"])

    with st.expander("エージェント思考・ツール実行ログ", expanded=False):
        if result.get("fallback_triggered"):
            st.warning(
                "Gemini API unavailable or timed out during reasoning. "
                f"Continued from checkpoint with **{result['model_used']}**."
            )
        trace = result.get("tool_trace") or []
        st.info(
            f"**Responding Model:** `{result['model_used']}` | "
            f"**Tool Calls:** `{len(trace)}` | "
            f"**Cumulative Billed:** `{result.get('bytes_billed_total', 0):,}` bytes | "
            f"**Elapsed:** `{result.get('elapsed_seconds', 0)}s`"
        )
        if trace:
            st.dataframe(pd.DataFrame(trace), use_container_width=True)
        else:
            st.caption("No external tool calls were required for this response.")


def main() -> None:
    """Render the Streamlit Chrono Quest AI Data Analytics Demo page."""
    selected_provider, selected_mode = _render_sidebar()

    st.title("Chrono Quest - AI Data Analytics Demo")
    st.caption(
        "dbt Metadata-Driven ReAct Agent + BigQuery ML (analytics_marts / mart_ml_*) + "
        "Read-Only Guardrail & 100MB Cost Cap"
    )

    if "question_input" not in st.session_state:
        st.session_state["question_input"] = ""

    with st.form(key="query_form", clear_on_submit=False):
        question = st.text_input(
            "Ask an operations question (Chinese / Japanese / English)",
            key="question_input",
            placeholder="e.g. 最近7天每天的 DAU、付费人数和总流水是多少？",
        )
        submitted = st.form_submit_button("Run Analysis", type="primary")

    auto_run = bool(st.session_state.pop("auto_run", False))
    should_run = submitted or auto_run

    if not should_run:
        return

    clean_question = question.strip()
    if not clean_question:
        st.warning("Please enter a question or select a preset question from the sidebar.")
        return

    env_config = _validate_runtime_env(selected_provider)
    if env_config is None:
        return

    project_id, bq_location = env_config
    if selected_mode == MODE_REACT:
        _execute_react_pipeline(clean_question, selected_provider, project_id, bq_location)
    else:
        _execute_pipeline(clean_question, selected_provider, project_id, bq_location)


if __name__ == "__main__":
    main()
