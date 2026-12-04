"""Offline pytest unit tests for Phase 3 BigQuery ML integration into agents and UI."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import ai_demo.app as app
import ai_demo.daily_report_agent as daily_report_agent
import ai_demo.react_liveops_agent as react_liveops_agent
from ai_demo.daily_report_agent import (
    DrilldownResult,
    fetch_ml_predictions,
    generate_daily_report,
)
from ai_demo.react_liveops_agent import (
    _ModelTurnOutput,
    _build_system_prompt,
    _get_synthesis_deepseek_model,
    _get_synthesis_gemini_model,
    _step_deepseek,
    _step_gemini,
    run_react_agent,
)
from ai_demo.text_to_sql_demo import (
    DEEPSEEK_MODEL,
    DEFAULT_GEMINI_MODEL,
    LLMResult,
    validate_read_only_sql,
)

DUMMY_PROJECT_ID = "test-gcp-project"
DUMMY_GEMINI_KEY = "test-dummy-gemini-key"
DUMMY_DEEPSEEK_KEY = "test-dummy-deepseek-key"


def _make_query_job(
    rows: list[dict[str, Any]],
    bytes_billed: int = 10 * 1024 * 1024,
    bytes_processed: int = 10 * 1024 * 1024,
) -> MagicMock:
    """Create a mock BigQuery QueryJob returning the supplied rows and billing."""
    job = MagicMock()
    job.total_bytes_billed = bytes_billed
    job.total_bytes_processed = bytes_processed
    job.result.return_value = rows
    return job


def _extract_gemini_function_responses(contents: list[Any]) -> dict[str, list[str]]:
    """Collect tool response strings keyed by function name from Gemini Content history."""
    responses: dict[str, list[str]] = {}
    for content in contents:
        for part in getattr(content, "parts", None) or []:
            fn_resp = getattr(part, "function_response", None)
            if fn_resp is not None:
                name = getattr(fn_resp, "name", "")
                payload = getattr(fn_resp, "response", {}) or {}
                responses.setdefault(name, []).append(str(payload.get("result", "")))
    return responses


@pytest.fixture(autouse=True)
def _isolate_env_and_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide dummy env vars and block accidental network calls in offline tests."""
    monkeypatch.setenv("GCP_PROJECT_ID", DUMMY_PROJECT_ID)
    monkeypatch.setenv("GEMINI_API_KEY", DUMMY_GEMINI_KEY)
    monkeypatch.setenv("DEEPSEEK_API_KEY", DUMMY_DEEPSEEK_KEY)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_SYNTHESIS_MODEL", raising=False)
    monkeypatch.delenv("DEEPSEEK_SYNTHESIS_MODEL", raising=False)

    monkeypatch.setattr(
        daily_report_agent,
        "fetch_jp_appstore_top_grossing_games",
        lambda limit=20: "### Japan App Store Top Grossing Games\n1. **Chrono Quest** — Studio (`Games`)",
    )
    monkeypatch.setattr(
        react_liveops_agent,
        "fetch_jp_appstore_top_grossing_games",
        lambda limit=20: "### Japan App Store Top Grossing Games\n1. **Chrono Quest** — Studio (`Games`)",
    )


def test_react_system_prompt_includes_ml_tables_and_prediction_separation() -> None:
    """Verify _build_system_prompt lists all 5 marts and enforces ML vs LLM separation."""
    prompt = _build_system_prompt(DUMMY_PROJECT_ID)

    for table_name in (
        "fct_daily_kpi_summary",
        "mart_ai_player_churn_context",
        "fct_jp_appstore_daily_ranking",
        "mart_ml_player_churn_scores",
        "mart_ml_kpi_forecast",
    ):
        assert table_name in prompt

    assert "Prediction vs. Analysis Separation" in prompt
    assert "churn_probability" in prompt
    assert "top_churn_driver_1" in prompt
    assert "top_churn_driver_2" in prompt
    assert "95%" in prompt
    assert "NEVER let the LLM guess future trends or fabricate churn probabilities" in prompt


def test_run_react_agent_multi_hop_ml_forecast_churn_and_kb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify ReAct multi-hop across mart_ml_kpi_forecast, mart_ml_player_churn_scores, and VIP SOP."""
    forecast_sql = (
        "SELECT forecast_record_id, metric_date_jst, metric_name, record_type, "
        "actual_value, forecast_value, lower_bound_95, upper_bound_95, "
        "is_anomaly, is_anomaly_below_lower_bound "
        f"FROM `{DUMMY_PROJECT_ID}.analytics_marts.mart_ml_kpi_forecast` "
        "WHERE record_type = 'forecast' OR is_anomaly = TRUE "
        "ORDER BY metric_date_jst ASC LIMIT 50"
    )
    churn_sql = (
        "SELECT user_id, lifetime_value_jpy, churn_probability, ml_risk_tier, "
        "top_churn_driver_1, driver_1_attribution, top_churn_driver_2, driver_2_attribution "
        f"FROM `{DUMMY_PROJECT_ID}.analytics_marts.mart_ml_player_churn_scores` "
        "WHERE ml_risk_tier IN ('Critical', 'High') "
        "ORDER BY churn_probability DESC LIMIT 10"
    )

    # Confirm read-only SQL guardrail allows both mart_ml_* tables.
    assert validate_read_only_sql(forecast_sql, DUMMY_PROJECT_ID) == forecast_sql
    assert validate_read_only_sql(churn_sql, DUMMY_PROJECT_ID) == churn_sql

    forecast_rows = [
        {
            "forecast_record_id": "2026-12-05_dau_forecast",
            "metric_date_jst": "2026-12-05",
            "metric_name": "dau",
            "record_type": "forecast",
            "actual_value": None,
            "forecast_value": 42000.0,
            "lower_bound_95": 38000.0,
            "upper_bound_95": 46000.0,
            "is_anomaly": False,
            "is_anomaly_below_lower_bound": False,
        }
    ]
    churn_rows = [
        {
            "user_id": "u_vip_9001",
            "lifetime_value_jpy": 240000,
            "churn_probability": 0.8912,
            "ml_risk_tier": "Critical",
            "top_churn_driver_1": "days_since_last_login",
            "driver_1_attribution": 0.4123,
            "top_churn_driver_2": "alice@example.com / 090-1234-5678",
            "driver_2_attribution": 0.1955,
        }
    ]

    bq_client = MagicMock()
    bq_client.query.side_effect = [
        _make_query_job(forecast_rows, bytes_billed=6 * 1024 * 1024),
        _make_query_job(churn_rows, bytes_billed=9 * 1024 * 1024),
    ]

    captured_final_contents: list[Any] = []

    def _fake_step_gemini(
        system_prompt: str,
        gemini_contents: list[Any],
        timeout_seconds: float,
        allow_tools: bool,
        step_idx: int,
    ) -> _ModelTurnOutput:
        if step_idx == 1:
            return _ModelTurnOutput(
                text="",
                tool_calls=[
                    {
                        "call_id": "ml_forecast_1",
                        "name": "execute_readonly_bigquery",
                        "arguments": {"sql": forecast_sql},
                    }
                ],
            )
        if step_idx == 2:
            return _ModelTurnOutput(
                text="",
                tool_calls=[
                    {
                        "call_id": "ml_churn_2",
                        "name": "execute_readonly_bigquery",
                        "arguments": {"sql": churn_sql},
                    }
                ],
            )
        if step_idx == 3:
            return _ModelTurnOutput(
                text="",
                tool_calls=[
                    {
                        "call_id": "kb_vip_3",
                        "name": "search_internal_knowledge",
                        "arguments": {"query": "VIP SLA"},
                    }
                ],
            )
        captured_final_contents.extend(gemini_contents)
        return _ModelTurnOutput(
            text="ML forecast + churn analysis complete: contact u_vip_9001 within 2h VIP SLA.",
            tool_calls=[],
        )

    monkeypatch.setattr(react_liveops_agent, "_step_gemini", _fake_step_gemini)

    result = run_react_agent(
        question="Analyze 7-day DAU forecast, high-LTV churn drivers, and VIP SLA action.",
        provider="gemini",
        bq_client=bq_client,
        project_id=DUMMY_PROJECT_ID,
    )

    assert "u_vip_9001" in result["answer"]
    assert result["fallback_triggered"] is False
    assert result["model_used"] == f"gemini/{DEFAULT_GEMINI_MODEL}"
    assert result["bytes_billed_total"] == 15 * 1024 * 1024
    assert bq_client.query.call_count == 2
    assert [entry["tool"] for entry in result["tool_trace"]] == [
        "execute_readonly_bigquery",
        "execute_readonly_bigquery",
        "search_internal_knowledge",
    ]
    assert all(entry["status"] == "ok" for entry in result["tool_trace"])

    responses_by_tool = _extract_gemini_function_responses(captured_final_contents)
    assert len(responses_by_tool["execute_readonly_bigquery"]) == 2
    churn_tool_payload = responses_by_tool["execute_readonly_bigquery"][1]
    assert "u_vip_9001" in churn_tool_payload
    assert "alice@example.com" not in churn_tool_payload
    assert "090-1234-5678" not in churn_tool_payload
    assert "[MASKED_EMAIL]" in churn_tool_payload
    assert "[MASKED_PHONE]" in churn_tool_payload
    assert "VIP" in responses_by_tool["search_internal_knowledge"][0]


def test_optional_tiered_synthesis_model_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify synthesis model helpers fall back by default and route when configured."""
    assert _get_synthesis_gemini_model() == DEFAULT_GEMINI_MODEL
    assert _get_synthesis_deepseek_model() == DEEPSEEK_MODEL

    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash-custom")
    monkeypatch.setenv("GEMINI_SYNTHESIS_MODEL", "   ")
    monkeypatch.setenv("DEEPSEEK_SYNTHESIS_MODEL", "")
    assert _get_synthesis_gemini_model() == "gemini-3.8-flash-custom"
    assert _get_synthesis_deepseek_model() == DEEPSEEK_MODEL

    monkeypatch.setenv("GEMINI_SYNTHESIS_MODEL", "gemini-3.8-pro")
    monkeypatch.setenv("DEEPSEEK_SYNTHESIS_MODEL", "deepseek-reasoner")
    assert _get_synthesis_gemini_model() == "gemini-3.8-pro"
    assert _get_synthesis_deepseek_model() == "deepseek-reasoner"

    # Verify _step_gemini model selection for allow_tools=True vs allow_tools=False
    gemini_models_called: list[str] = []

    class _FakeGeminiModels:
        def generate_content(self, **kwargs: Any) -> MagicMock:
            gemini_models_called.append(kwargs["model"])
            resp = MagicMock()
            resp.function_calls = []
            resp.candidates = []
            resp.text = "Gemini ok"
            return resp

    class _FakeGeminiClient:
        def __init__(self, **kwargs: Any) -> None:
            self.models = _FakeGeminiModels()

    monkeypatch.setattr(react_liveops_agent.genai, "Client", _FakeGeminiClient)

    _step_gemini(
        system_prompt="sys",
        gemini_contents=[],
        timeout_seconds=10.0,
        allow_tools=True,
        step_idx=1,
    )
    _step_gemini(
        system_prompt="sys",
        gemini_contents=[],
        timeout_seconds=10.0,
        allow_tools=False,
        step_idx=2,
    )
    assert gemini_models_called == ["gemini-3.8-flash-custom", "gemini-3.8-pro"]

    # Verify _step_deepseek model selection for allow_tools=True vs allow_tools=False
    deepseek_models_called: list[str] = []

    class _FakeCompletions:
        def create(self, **kwargs: Any) -> MagicMock:
            deepseek_models_called.append(kwargs["model"])
            msg = MagicMock()
            msg.tool_calls = []
            msg.content = "DeepSeek ok"
            choice = MagicMock()
            choice.message = msg
            resp = MagicMock()
            resp.choices = [choice]
            return resp

    class _FakeChat:
        def __init__(self) -> None:
            self.completions = _FakeCompletions()

    class _FakeOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            self.chat = _FakeChat()

    monkeypatch.setattr(react_liveops_agent, "OpenAI", _FakeOpenAI)

    _step_deepseek(
        system_prompt="sys",
        question="q",
        canonical_turns=[],
        timeout_seconds=10.0,
        allow_tools=True,
    )
    _step_deepseek(
        system_prompt="sys",
        question="q",
        canonical_turns=[],
        timeout_seconds=10.0,
        allow_tools=False,
        force_final_instruction="Synthesize",
    )
    assert deepseek_models_called == [DEEPSEEK_MODEL, "deepseek-reasoner"]


def test_run_react_agent_synthesis_model_used_compatibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify run_react_agent model_used stays backward-compatible and reflects synthesis routing."""
    bq_client = MagicMock()

    def _fake_step_gemini(
        system_prompt: str,
        gemini_contents: list[Any],
        timeout_seconds: float,
        allow_tools: bool,
        step_idx: int,
    ) -> _ModelTurnOutput:
        if allow_tools:
            return _ModelTurnOutput(
                text="",
                tool_calls=[
                    {
                        "call_id": "kb_1",
                        "name": "search_internal_knowledge",
                        "arguments": {"query": "VIP SLA"},
                    }
                ],
            )
        return _ModelTurnOutput(text="Synthesized final brief.", tool_calls=[])

    monkeypatch.setattr(react_liveops_agent, "_step_gemini", _fake_step_gemini)

    res_default = run_react_agent(
        question="Summarize VIP SLA.",
        provider="gemini",
        max_steps=1,
        bq_client=bq_client,
        project_id=DUMMY_PROJECT_ID,
    )
    assert res_default["model_used"] == f"gemini/{DEFAULT_GEMINI_MODEL}"

    monkeypatch.setenv("GEMINI_SYNTHESIS_MODEL", "gemini-3.8-pro")
    res_tiered = run_react_agent(
        question="Summarize VIP SLA.",
        provider="gemini",
        max_steps=1,
        bq_client=bq_client,
        project_id=DUMMY_PROJECT_ID,
    )
    assert res_tiered["model_used"] == "gemini/gemini-3.8-pro"


def test_fetch_ml_predictions_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify fetch_ml_predictions validates SQL, separates forecast/anomalies, and sums billing."""
    executed_sqls: list[str] = []
    forecast_and_anomaly_rows = [
        {
            "forecast_record_id": "2026-12-01_dau_actual",
            "metric_date_jst": "2026-12-01",
            "metric_name": "dau",
            "record_type": "actual",
            "actual_value": 28000.0,
            "forecast_value": 36000.0,
            "lower_bound_95": 32000.0,
            "upper_bound_95": 40000.0,
            "is_anomaly": True,
            "is_anomaly_below_lower_bound": True,
            "anomaly_probability": 0.985,
            "model_version": "v1",
        },
        {
            "forecast_record_id": "2026-12-05_dau_forecast",
            "metric_date_jst": "2026-12-05",
            "metric_name": "dau",
            "record_type": "forecast",
            "actual_value": None,
            "forecast_value": 41000.0,
            "lower_bound_95": 37000.0,
            "upper_bound_95": 45000.0,
            "is_anomaly": False,
            "is_anomaly_below_lower_bound": False,
            "anomaly_probability": None,
            "model_version": "v1",
        },
    ]
    churn_rows = [
        {
            "user_id": "u_crit_001",
            "as_of_date_jst": "2026-12-04",
            "platform": "iOS",
            "country": "JP",
            "lifetime_value_jpy": 320000.0,
            "churn_probability": 0.91,
            "ml_risk_tier": "Critical",
            "top_churn_driver_1": "open_cs_ticket_count",
            "driver_1_attribution": 0.45,
            "top_churn_driver_2": "stage_fail_rate_7d",
            "driver_2_attribution": 0.22,
            "model_version": "v1",
        }
    ]

    bq_client = MagicMock()

    def _query_side_effect(sql: str, job_config: Any = None) -> MagicMock:
        executed_sqls.append(sql)
        if len(executed_sqls) == 1:
            return _make_query_job(forecast_and_anomaly_rows, bytes_billed=4 * 1024 * 1024)
        return _make_query_job(churn_rows, bytes_billed=7 * 1024 * 1024)

    bq_client.query.side_effect = _query_side_effect

    result = fetch_ml_predictions(bq_client, DUMMY_PROJECT_ID)

    assert len(executed_sqls) == 2
    for sql in executed_sqls:
        assert validate_read_only_sql(sql, DUMMY_PROJECT_ID) == sql
        assert "select *" not in sql.lower()

    assert "mart_ml_kpi_forecast" in executed_sqls[0]
    assert "mart_ml_player_churn_scores" in executed_sqls[1]
    assert result["available"] is True
    assert result["warning"] == ""
    assert len(result["kpi_forecast"]) == 1
    assert result["kpi_forecast"][0]["record_type"] == "forecast"
    assert len(result["kpi_anomalies"]) == 1
    assert result["kpi_anomalies"][0]["record_type"] == "actual"
    assert result["high_risk_churn_players"] == churn_rows
    assert result["bytes_billed"] == 11 * 1024 * 1024


def test_fetch_ml_predictions_graceful_degradation(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify BigQuery errors in fetch_ml_predictions degrade gracefully without raising."""
    bq_client = MagicMock()
    bq_client.query.side_effect = RuntimeError("Not found: Table mart_ml_kpi_forecast")

    result = fetch_ml_predictions(bq_client, DUMMY_PROJECT_ID)

    assert result == {
        "available": False,
        "warning": "Not found: Table mart_ml_kpi_forecast",
        "kpi_forecast": [],
        "kpi_anomalies": [],
        "high_risk_churn_players": [],
        "bytes_billed": 0,
    }
    captured = capsys.readouterr()
    assert "[Step A ML Warning]" in captured.err


def test_generate_daily_report_ml_context_available_and_degraded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify generate_daily_report injects masked ML context when available and degrades safely."""
    captured_prompts: list[str] = []

    def _fake_call_llm_with_meta(prompt: str, temperature: float = 0.0) -> LLMResult:
        captured_prompts.append(prompt)
        return LLMResult(
            text="Daily report markdown",
            provider="gemini",
            model=DEFAULT_GEMINI_MODEL,
            used_fallback=False,
        )

    monkeypatch.setattr(daily_report_agent, "call_llm_with_meta", _fake_call_llm_with_meta)

    drilldown = DrilldownResult(
        needs_drilldown=False,
        reason="No major anomaly.",
        executed=False,
    )
    market_context = {
        "source": "bigquery_mart",
        "latest_ranking_date_jst": "2026-12-04",
        "has_prev_day_baseline": True,
        "cold_start_note": "",
        "top10": [],
        "new_entries": [],
        "big_movers": [],
        "top5_movers": [],
    }
    ml_available = {
        "available": True,
        "warning": "",
        "kpi_forecast": [
            {
                "metric_date_jst": "2026-12-05",
                "metric_name": "dau",
                "forecast_value": 41500.0,
                "lower_bound_95": 38000.0,
                "upper_bound_95": 45000.0,
            }
        ],
        "kpi_anomalies": [
            {
                "metric_date_jst": "2026-12-01",
                "metric_name": "dau",
                "actual_value": 28000.0,
                "is_anomaly_below_lower_bound": True,
            }
        ],
        "high_risk_churn_players": [
            {
                "user_id": "u_vip_777",
                "churn_probability": 0.88,
                "top_churn_driver_1": "bob@example.com",
                "top_churn_driver_2": "080-9999-8888",
            }
        ],
        "bytes_billed": 2048,
    }

    res_ok = generate_daily_report(
        report_date_jst="2026-12-04",
        generated_at_jst="2026-12-04 09:00 JST",
        kpi_rows=[{"metric_date_jst": "2026-12-04", "dau": 40000}],
        high_risk_rows=[],
        drilldown=drilldown,
        market_context=market_context,
        ml_context=ml_available,
    )
    assert res_ok.text == "Daily report markdown"
    prompt_ok = captured_prompts[0]
    assert "### ML Forecast & Churn Predictions (mart_ml_kpi_forecast / mart_ml_player_churn_scores)" in prompt_ok
    assert "5. **ML予測・離脱ドライバー分析 (mart_ml_* 準拠)**" in prompt_ok
    assert "u_vip_777" in prompt_ok
    assert "bob@example.com" not in prompt_ok
    assert "080-9999-8888" not in prompt_ok
    assert "[MASKED_EMAIL]" in prompt_ok
    assert "[MASKED_PHONE]" in prompt_ok

    ml_unavailable = {
        "available": False,
        "warning": "Table mart_ml_kpi_forecast missing",
        "kpi_forecast": [],
        "kpi_anomalies": [],
        "high_risk_churn_players": [],
        "bytes_billed": 0,
    }
    res_degraded = generate_daily_report(
        report_date_jst="2026-12-04",
        generated_at_jst="2026-12-04 09:00 JST",
        kpi_rows=[{"metric_date_jst": "2026-12-04", "dau": 40000}],
        high_risk_rows=[],
        drilldown=drilldown,
        market_context=market_context,
        ml_context=ml_unavailable,
    )
    assert res_degraded.text == "Daily report markdown"
    prompt_degraded = captured_prompts[1]
    assert "unavailable" in prompt_degraded.lower()
    assert "NEVER fabricate" in prompt_degraded
    assert "5. **ML予測・離脱ドライバー分析 (mart_ml_* 準拠)**" not in prompt_degraded


def test_daily_report_main_wires_ml_context_and_billing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify daily_report_agent.main() calls fetch_ml_predictions, logs billing, and passes ml_context."""
    monkeypatch.setattr(daily_report_agent.bigquery, "Client", lambda **kwargs: MagicMock())
    monkeypatch.setattr(
        daily_report_agent,
        "check_data_freshness",
        lambda client, project_id, dataset="analytics_marts": {
            "status": "OK",
            "summary": "Fresh",
        },
    )
    monkeypatch.setattr(
        daily_report_agent,
        "check_bigquery_anomalies",
        lambda client, project_id, region="asia-northeast1": {
            "status": "OK",
            "alerts": [],
            "summary": "Healthy",
        },
    )
    monkeypatch.setattr(
        daily_report_agent,
        "fetch_baseline_data",
        lambda client, project_id: ([{"metric_date_jst": "2026-12-04", "dau": 100}], [], 1000),
    )
    monkeypatch.setattr(
        daily_report_agent,
        "fetch_latest_market_ranking",
        lambda client, project_id, market_ingest_status="": {
            "source": "bigquery_mart",
            "has_prev_day_baseline": True,
            "latest_ranking_date_jst": "2026-12-04",
            "top10": [],
            "new_entries": [],
            "big_movers": [],
            "top5_movers": [],
            "bytes_billed": 2000,
        },
    )
    expected_ml_context = {
        "available": True,
        "warning": "",
        "kpi_forecast": [{"metric_date_jst": "2026-12-05", "metric_name": "dau"}],
        "kpi_anomalies": [],
        "high_risk_churn_players": [{"user_id": "u_1"}],
        "bytes_billed": 3000,
    }
    monkeypatch.setattr(
        daily_report_agent,
        "fetch_ml_predictions",
        lambda client, project_id: expected_ml_context,
    )
    monkeypatch.setattr(
        daily_report_agent,
        "run_autonomous_drilldown",
        lambda **kwargs: DrilldownResult(needs_drilldown=False, reason="OK", executed=False),
    )

    seen_ml_contexts: list[Any] = []

    def _fake_generate_daily_report(**kwargs: Any) -> LLMResult:
        seen_ml_contexts.append(kwargs.get("ml_context"))
        return LLMResult(
            text="# Report\nAll clear",
            provider="gemini",
            model=DEFAULT_GEMINI_MODEL,
            used_fallback=False,
        )

    monkeypatch.setattr(daily_report_agent, "generate_daily_report", _fake_generate_daily_report)
    monkeypatch.setattr(
        daily_report_agent,
        "save_report",
        lambda **kwargs: tmp_path / "daily_report.md",
    )
    monkeypatch.setattr(
        daily_report_agent,
        "extract_kb_insight",
        lambda **kwargs: {"should_update_kb": False},
    )
    monkeypatch.setattr(daily_report_agent, "propose_kb_update", lambda **kwargs: False)

    daily_report_agent.main()

    assert seen_ml_contexts == [expected_ml_context]
    stdout = capsys.readouterr().out
    assert "Bytes billed: 6,000" in stdout


def test_streamlit_app_ml_presets_and_caption() -> None:
    """Verify app.PRESET_QUESTIONS keeps the original 3 presets and adds the 2 ML+LLM presets."""
    assert len(app.PRESET_QUESTIONS) == 5
    assert app.PRESET_QUESTIONS[0][0] == "1. 高リスク離脱プレイヤー分析 (JA)"
    assert app.PRESET_QUESTIONS[1][0] == "2. 日別 KPI / DAU / ARPPU 集計 (JA)"
    assert app.PRESET_QUESTIONS[2][0] == "3. 安全ガードレール検証: DROP 拒否デモ"

    label4, q4 = app.PRESET_QUESTIONS[3]
    label5, q5 = app.PRESET_QUESTIONS[4]
    assert label4 == "4. 7日間KPI予測 & 異常区間診断 (ML+LLM)"
    assert "95%信頼区間" in q4
    assert "異常日" in q4
    assert label5 == "5. 高LTV離脱確率Top5 + 帰因 & SOP挽留策 (ML+LLM)"
    assert "ML離脱確率" in q5
    assert "VIP対応SOP" in q5

    main_source = inspect.getsource(app.main)
    assert "dbt Metadata-Driven ReAct Agent + BigQuery ML (analytics_marts / mart_ml_*)" in main_source
