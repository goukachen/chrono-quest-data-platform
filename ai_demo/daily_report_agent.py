"""Autonomous daily LiveOps inspection and report generation agent for Chrono Quest."""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.cloud import bigquery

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
    DEFAULT_BQ_LOCATION,
    DEEPSEEK_MODEL,
    JST,
    MAX_BYTES_BILLED,
    LLMResult,
    _get_gemini_model,
    _get_llm_provider,
    _require_env,
    call_llm,
    call_llm_with_meta,
    fetch_jp_appstore_top_grossing_games,
    load_dbt_metadata,
    load_knowledge_base,
    run_safe_query,
    validate_read_only_sql,
)

REPORTS_DIR = _APP_DIR.parent / "reports"
AUTO_INSIGHTS_LOG_PATH = (
    _APP_DIR / "knowledge_base" / "internal_docs" / "auto_insights_log.md"
)
KB_PR_BODY_PATH = REPORTS_DIR / "kb_pr_body.md"
KB_CONFIDENCE_THRESHOLD = 0.8
VALID_KB_CATEGORIES = ("anomaly_postmortem", "kpi_pattern", "vip_risk")


@dataclass(frozen=True)
class DrilldownResult:
    """Outcome of Step B autonomous anomaly triage and follow-up SQL execution."""

    needs_drilldown: bool
    reason: str
    executed: bool
    sql: str = ""
    rows: tuple[dict[str, Any], ...] = ()
    bytes_processed: int = 0
    bytes_billed: int = 0
    skip_note: str = ""


def build_baseline_queries(project_id: str) -> tuple[str, str]:
    """Build Step A read-only BigQuery SQL queries for recent KPIs and high-risk CS."""
    recent_kpi_sql = (
        "SELECT metric_date_jst, dau, paying_users, total_revenue_jpy, arppu_jpy, "
        "total_login_count, total_stage_clear_count, total_stage_fail_count, "
        "total_cs_ticket_count "
        f"FROM `{project_id}.{ALLOWED_DATASET}.fct_daily_kpi_summary` "
        "ORDER BY metric_date_jst DESC "
        "LIMIT 7"
    )
    high_risk_cs_sql = (
        "SELECT user_id, platform, country, lifetime_value_jpy, "
        "total_stage_fail_count, last_failed_stage_id, last_stage_fail_at_jst, "
        "last_active_at_jst, open_ticket_count, latest_open_ticket_category, "
        "latest_open_ticket_message, latest_open_ticket_at_jst, churn_risk_level "
        f"FROM `{project_id}.{ALLOWED_DATASET}.mart_ai_player_churn_context` "
        "WHERE churn_risk_level = 'High' AND open_ticket_count > 0 "
        "ORDER BY lifetime_value_jpy DESC, latest_open_ticket_at_jst DESC "
        "LIMIT 30"
    )
    return recent_kpi_sql, high_risk_cs_sql


def fetch_baseline_data(
    bq_client: bigquery.Client,
    project_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Execute Step A baseline queries under the read-only gate and 100MB cap."""
    kpi_sql_raw, cs_sql_raw = build_baseline_queries(project_id)
    kpi_sql = validate_read_only_sql(kpi_sql_raw, project_id)
    cs_sql = validate_read_only_sql(cs_sql_raw, project_id)

    kpi_rows, _, kpi_billed = run_safe_query(bq_client, kpi_sql)
    cs_rows, _, cs_billed = run_safe_query(bq_client, cs_sql)
    return kpi_rows, cs_rows, kpi_billed + cs_billed


def parse_drilldown_decision(raw_text: str) -> dict[str, Any]:
    """Extract JSON triage decision from LLM output defensively."""
    cleaned = raw_text.strip()
    fence_match = re.match(
        r"^```(?:json)?\s*\n?([\s\S]*?)\n?```$",
        cleaned,
        re.IGNORECASE,
    )
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        obj_match = re.search(r"\{[\s\S]*\}", cleaned)
        if not obj_match:
            raise ValueError("LLM triage response did not contain a JSON object.")
        parsed = json.loads(obj_match.group(0))

    if not isinstance(parsed, dict):
        raise ValueError("LLM triage JSON must be an object.")
    return parsed


def _mask_json_for_llm(payload: Any) -> str:
    """Serialize BigQuery rows to JSON and mask any PII before sending to an LLM."""
    raw_json = json.dumps(payload, ensure_ascii=False, indent=2)
    masked_json, masked_count = mask_pii_data(raw_json)
    if masked_count > 0:
        print(f"[Security] Masked {masked_count} PII items before sending to LLM.")
    return masked_json


def run_autonomous_drilldown(
    bq_client: bigquery.Client,
    project_id: str,
    schema_yml: str,
    kpi_rows: list[dict[str, Any]],
    high_risk_rows: list[dict[str, Any]],
) -> DrilldownResult:
    """Step B: Ask LLM whether an anomaly warrants drill-down, then safely execute it."""
    kpi_json = _mask_json_for_llm(kpi_rows)
    high_risk_json = _mask_json_for_llm(high_risk_rows)

    triage_prompt = f"""You are an autonomous LiveOps Data Analyst Agent for Chrono Quest.
Inspect the baseline BigQuery metrics below and decide if a single follow-up BigQuery query is needed to uncover root causes (e.g., which platform/country/stage_id/ticket_category drives a DAU/revenue dip, stage fail spike, or High-risk VIP ticket backlog).

### Rules
1. Output ONLY a single raw JSON object with keys:
   {{"needs_drilldown": true/false, "reason": "concise reason", "followup_sql": "BigQuery Standard SQL or empty string"}}
2. If `needs_drilldown` is true, `followup_sql` MUST:
   - Start with `SELECT` or `WITH` and be strictly read-only.
   - Query ONLY `` `{project_id}.{ALLOWED_DATASET}.fct_daily_kpi_summary` `` and/or `` `{project_id}.{ALLOWED_DATASET}.mart_ai_player_churn_context` ``.
   - NEVER use `SELECT *` or `table.*`.
   - NEVER use `CURRENT_DATE()` or `CURRENT_TIMESTAMP()`.
   - NEVER select PII (`user_id` only) and include `LIMIT 50` for non-aggregated rows.
3. If baseline data already explains everything cleanly, set `"needs_drilldown": false` and `"followup_sql": ""`.

### Governed Marts Metadata (dbt schema.yml)
```yaml
{schema_yml}
```

### Step A Baseline: Recent Daily KPIs (fct_daily_kpi_summary)
{kpi_json}

### Step A Baseline: High-Risk Open CS Tickets (mart_ai_player_churn_context)
{high_risk_json}
""".strip()

    try:
        raw_decision = call_llm(triage_prompt, temperature=0.0)
        decision = parse_drilldown_decision(raw_decision)
    except Exception as exc:
        note = f"Drill-down triage skipped due to LLM/JSON error: {exc}"
        print(f"[Step B Warning] {note}", file=sys.stderr)
        return DrilldownResult(
            needs_drilldown=False,
            reason="Triage unavailable",
            executed=False,
            skip_note=note,
        )

    needs_drilldown = bool(decision.get("needs_drilldown", False))
    reason = str(decision.get("reason", "")).strip() or "No reason provided."
    followup_sql = str(decision.get("followup_sql", "")).strip()

    if not needs_drilldown or not followup_sql:
        return DrilldownResult(
            needs_drilldown=False,
            reason=reason,
            executed=False,
        )

    try:
        safe_sql = validate_read_only_sql(followup_sql, project_id)
    except ValueError as exc:
        note = f"Follow-up SQL blocked by read-only gate: {exc}"
        print(f"[Step B Warning] {note}", file=sys.stderr)
        return DrilldownResult(
            needs_drilldown=True,
            reason=reason,
            executed=False,
            sql=followup_sql,
            skip_note=note,
        )

    try:
        rows, bytes_processed, bytes_billed = run_safe_query(bq_client, safe_sql)
    except Exception as exc:
        note = f"Follow-up BigQuery execution failed safely: {exc}"
        print(f"[Step B Warning] {note}", file=sys.stderr)
        return DrilldownResult(
            needs_drilldown=True,
            reason=reason,
            executed=False,
            sql=safe_sql,
            skip_note=note,
        )

    return DrilldownResult(
        needs_drilldown=True,
        reason=reason,
        executed=True,
        sql=safe_sql,
        rows=tuple(rows),
        bytes_processed=bytes_processed,
        bytes_billed=bytes_billed,
    )


def generate_daily_report(
    report_date_jst: str,
    generated_at_jst: str,
    kpi_rows: list[dict[str, Any]],
    high_risk_rows: list[dict[str, Any]],
    drilldown: DrilldownResult,
    freshness: dict[str, Any] | None = None,
) -> LLMResult:
    """Step C: Synthesize KPIs, drill-down, market ranking, and SOPs into a daily report."""
    knowledge_base_md = load_knowledge_base()
    appstore_ranking_md = fetch_jp_appstore_top_grossing_games()
    kpi_json = _mask_json_for_llm(kpi_rows)
    high_risk_json = _mask_json_for_llm(high_risk_rows)
    drilldown_rows_json = _mask_json_for_llm(list(drilldown.rows))

    drilldown_section = (
        f"- Triggered: {drilldown.needs_drilldown} (Executed: {drilldown.executed})\n"
        f"- Reason: {drilldown.reason}\n"
        f"- Executed SQL: {drilldown.sql or 'N/A'}\n"
        f"- Skip Note: {drilldown.skip_note or 'None'}\n"
        f"- Drill-Down Rows ({len(drilldown.rows)}):\n"
        f"{drilldown_rows_json}"
    )

    freshness_note = ""
    if freshness and freshness.get("status") == "WARNING":
        freshness_note = (
            "\n\n### Data Freshness Warning (IMPORTANT)\n"
            f"{freshness.get('summary', '')}\n"
            "Please highlight this potential upstream telemetry gap clearly in your executive summary."
        )

    prompt = f"""You are the Senior LiveOps Lead for Chrono Quest (iOS / Android / PC).
Write today's Daily LiveOps Inspection Report ({report_date_jst}, generated {generated_at_jst}) in polished, natural Japanese (with concise Chinese/English technical terms where helpful, e.g., DAU, ARPPU, SLA, High-risk), ready for leadership and the CS/LiveOps team.

### Required Report Structure
1. **エグゼクティブサマリー / 核心結論**: Summarize DAU, paying users, total revenue (JPY), ARPPU, stage fail ratio, and High-risk open ticket pressure based strictly on the BigQuery data.
2. **異常検知・深掘り分析 (Autonomous Drill-Down Findings)**: Explain key fluctuations and incorporate Step B drill-down findings (if no drill-down was needed or it was skipped, note that briefly).
3. **VIP・高離脱リスクCS対応アクション (`cs_vip_retention_sop.md` 準拠)**: List concrete actions for High-risk open tickets (referencing `user_id` only, NEVER PII), explicitly citing the internal `cs_vip_retention_sop.md` SLAs (e.g., VIP >= 10,000 JPY within 2 hours) and compensation caps (300–1,000 Free Chrono Stones).
4. **市場ベンチマーク・来月ロードマップ連携**: Compare performance against `game_ops_benchmarks.md`, today's Japan App Store Top Grossing Games ranking, historical lessons from `event_postmortem_limited_gacha.md` (48h front-loaded revenue, Day-4 -18% DAU lull, 3,000 JPY SSR Lucky Bag), and upcoming milestones/KPI targets in `liveops_roadmap_next_month.md` (ARPPU >= 5,000 JPY target, rerun & IP collab plans).

Do not invent numbers not present in the BigQuery results, internal documents, or App Store ranking.{freshness_note}

### Step A: Recent Daily KPIs (fct_daily_kpi_summary)
{kpi_json}

### Step A: High-Risk Open CS Tickets (mart_ai_player_churn_context)
{high_risk_json}

### Step B: Autonomous Drill-Down Result
{drilldown_section}

### Internal Knowledge Base & Operational Benchmarks
{knowledge_base_md}

### Real-Time Market Context (Apple App Store JP)
{appstore_ranking_md}
""".strip()

    return call_llm_with_meta(prompt, temperature=0.2)


def format_platform_monitoring_section(
    freshness: dict[str, Any],
    anomalies: dict[str, Any],
) -> str:
    """Format data freshness and BigQuery 24h job anomaly checks as a Markdown section."""
    alerts = anomalies.get("alerts") or []
    metrics = anomalies.get("metrics") or {}
    lines = [
        "## プラットフォーム監視・異常検知レポート（Platform Security & Cost Monitoring）",
        "",
        f"- **Data Freshness Gate (`fct_daily_kpi_summary`)**: `{freshness.get('status', 'UNKNOWN')}` — {freshness.get('summary', '')}",
        f"- **BigQuery 24h Anomaly Status (`{anomalies.get('scope', 'unknown')}`)**: `{anomalies.get('status', 'UNKNOWN')}` — {anomalies.get('summary', '')}",
    ]
    if metrics:
        total_mb = float(metrics.get("total_bytes_billed_24h", 0)) / (1024 * 1024)
        max_mb = float(metrics.get("max_single_job_bytes_billed", 0)) / (1024 * 1024)
        lines.append(
            f"- **24h Telemetry**: Jobs=`{metrics.get('total_jobs_24h', 0)}` | "
            f"Total Billed=`{total_mb:.2f} MB` | Max Single Job=`{max_mb:.2f} MB` | "
            f"Peak Hourly Jobs=`{metrics.get('max_hourly_jobs', 0)}` | "
            f"Suspicious DML/DDL=`{metrics.get('suspicious_job_count', 0)}`"
        )
    if alerts:
        lines.append("- **Detected Alerts**:")
        for alert in alerts:
            lines.append(f"  - {alert}")
    else:
        lines.append("- **Detected Alerts**: None (All BigQuery security & cost guardrails passed).")
    return "\n".join(lines)


def build_critical_freshness_report(
    report_date_jst: str,
    generated_at_jst: str,
    freshness: dict[str, Any],
    anomalies: dict[str, Any],
) -> str:
    """Build a deterministic outage alert report when data freshness gate returns CRITICAL."""
    monitoring_section = format_platform_monitoring_section(freshness, anomalies)
    return f"""# [CRITICAL ALERT] Chrono Quest データパイプライン異常検知日報 ({report_date_jst})

> **[CRITICAL] 前置データ鮮度ゲートで異常（`CRITICAL`）を検知したため、ハルシネーション防止のため LLM による運営分析を自動スキップしました。**
>
> - **検知時刻**: {generated_at_jst}
> - **異常詳細**: {freshness.get('summary', 'No data available in fct_daily_kpi_summary.')}

## 推奨一次対応（Data Engineering / SRE）
1. BigQuery データセット `analytics_marts.fct_daily_kpi_summary` のデータ件数・最終更新日時を確認してください。
2. dbt ELT パイプライン（`dbt seed` / `dbt run` / `dbt test`）および上流 GCS 取り込みジョブの実行ログを確認してください。
3. データ復旧・品質テスト合格後、手動（`workflow_dispatch`）または再実行にて本巡検エージェントを起動してください。

{monitoring_section}
""".strip()


def save_report(
    report_date_jst: str,
    generated_at_jst: str,
    report_result: LLMResult,
    output_dir: Path | None = None,
    freshness: dict[str, Any] | None = None,
    anomalies: dict[str, Any] | None = None,
) -> Path:
    """Persist the generated daily report as UTF-8 Markdown under reports/."""
    target_dir = output_dir or REPORTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    report_path = target_dir / f"daily_report_{report_date_jst}.md"

    fallback_note = " (Fallback to DeepSeek)" if report_result.used_fallback else ""
    header = (
        f"<!-- Generated at {generated_at_jst} | "
        f"Model: {report_result.provider}/{report_result.model}{fallback_note} -->\n\n"
    )

    top_alert = ""
    if anomalies and anomalies.get("status") == "CRITICAL":
        alert_lines = "\n".join(f"> - {item}" for item in (anomalies.get("alerts") or []))
        top_alert = (
            "> **[CRITICAL SECURITY / COST ALERT]** 過去24時間の BigQuery 監視で重大な異常を検知しました。\n"
            f"{alert_lines}\n\n"
        )

    body = report_result.text.strip()
    if freshness is not None and anomalies is not None and report_result.provider != "guardrail":
        monitoring_section = format_platform_monitoring_section(freshness, anomalies)
        body = f"{body}\n\n{monitoring_section}"

    report_path.write_text(
        f"{header}{top_alert}{body}\n",
        encoding="utf-8",
    )
    return report_path


def extract_kb_insight(
    kpi_data: str,
    drilldown_data: str,
    daily_report: str,
) -> dict[str, Any]:
    """Ask LLM whether today's data reveals a verifiable, reusable LiveOps insight."""
    masked_kpi, _ = mask_pii_data(kpi_data)
    masked_drilldown, _ = mask_pii_data(drilldown_data)
    masked_report, _ = mask_pii_data(daily_report)

    prompt = f"""You are a rigorous Knowledge Governance Analyst for Chrono Quest LiveOps.
Review today's BigQuery KPI data, autonomous drill-down output, and generated daily report to determine if a genuinely new, reusable business pattern or anomaly postmortem should be proposed for the internal knowledge base (`auto_insights_log.md`).

### Strict Rules
1. Output ONLY a single raw JSON object with this exact schema:
{{
  "should_update_kb": true,
  "confidence": 0.85,
  "title": "Concise anomaly or postmortem title",
  "category": "anomaly_postmortem | kpi_pattern | vip_risk",
  "evidence_metrics": "Exact verifiable BigQuery metrics cited from the input",
  "insight_markdown": "Concise, objective 2-4 sentence conclusion and future operational guidance"
}}
2. If today's metrics are completely normal/steady with no notable anomaly, or if data freshness is CRITICAL/empty, you MUST return `"should_update_kb": false` (confidence `0.0`). NEVER force or fabricate an insight just to update the knowledge base.
3. `evidence_metrics` MUST contain exact, verifiable numbers observed in the BigQuery data below.
4. NEVER include any PII (emails, phone numbers, IPs, usernames). Reference `user_id` only if needed.

### BigQuery Baseline KPIs & CS Data
{masked_kpi}

### Autonomous Drill-Down Data
{masked_drilldown}

### Generated Daily Report
{masked_report}
""".strip()

    try:
        raw_response = call_llm(prompt, temperature=0.1)
        parsed = parse_drilldown_decision(raw_response)
        return parsed
    except Exception as exc:
        print(
            f"[Step D Warning] KB insight extraction skipped safely: {exc}",
            file=sys.stderr,
        )
        return {
            "should_update_kb": False,
            "confidence": 0.0,
            "title": "",
            "category": "",
            "evidence_metrics": "",
            "insight_markdown": "",
        }


def propose_kb_update(
    insight: dict[str, Any],
    report_date_jst: str,
    log_path: Path | None = None,
    pr_body_path: Path | None = None,
) -> bool:
    """Apply deterministic anti-pollution gates and stage a PR proposal for auto_insights_log.md."""
    if insight.get("should_update_kb") is not True:
        print("[Step D] No new KB insight warranted today (should_update_kb is false).")
        return False

    try:
        confidence = float(insight.get("confidence", 0.0))
    except (TypeError, ValueError):
        print("[Step D] Invalid confidence score; skipping KB update.")
        return False

    if confidence < KB_CONFIDENCE_THRESHOLD:
        print(
            f"[Step D] Confidence {confidence:.2f} < {KB_CONFIDENCE_THRESHOLD:.2f}; "
            "skipping KB update."
        )
        return False

    category = str(insight.get("category", "")).strip()
    if category not in VALID_KB_CATEGORIES:
        print(f"[Step D] Invalid category '{category}'; skipping KB update.")
        return False

    raw_title = str(insight.get("title", "")).strip() or "Daily LiveOps Insight"
    raw_evidence = str(insight.get("evidence_metrics", "")).strip()
    raw_insight = str(insight.get("insight_markdown", "")).strip()
    if not raw_evidence or not raw_insight:
        print("[Step D] Missing evidence_metrics or insight_markdown; skipping KB update.")
        return False

    title, title_masked = mask_pii_data(raw_title)
    evidence_metrics, ev_masked = mask_pii_data(raw_evidence)
    insight_markdown, ins_masked = mask_pii_data(raw_insight)
    total_masked = title_masked + ev_masked + ins_masked
    if total_masked > 0:
        print(f"[Security] Masked {total_masked} PII items before writing KB insight.")

    target_log = log_path or AUTO_INSIGHTS_LOG_PATH
    target_pr_body = pr_body_path or KB_PR_BODY_PATH

    target_log.parent.mkdir(parents=True, exist_ok=True)
    existing_content = (
        target_log.read_text(encoding="utf-8") if target_log.is_file() else ""
    )

    date_anchor = f"## [{report_date_jst}]"
    if date_anchor in existing_content:
        print(
            f"[Step D] Entry for {report_date_jst} already exists in {target_log.name}; "
            "skipping duplicate append."
        )
        return False

    entry_block = (
        f"\n{date_anchor} {title}\n"
        f"- **Category**: `{category}`\n"
        f"- **Confidence**: `{confidence:.2f}`\n"
        f"- **Evidence Metrics**: {evidence_metrics}\n\n"
        f"{insight_markdown}\n"
    )
    prefix = "" if (not existing_content or existing_content.endswith("\n")) else "\n"
    target_log.write_text(
        f"{existing_content}{prefix}{entry_block.lstrip(chr(10))}",
        encoding="utf-8",
    )

    target_pr_body.parent.mkdir(parents=True, exist_ok=True)
    pr_body_content = f"""## 🤖 LiveOps Agent 知识库自动更新提案 ({report_date_jst})

> 本 PR 由 `ai_demo/daily_report_agent.py` 自动生成，仅追加更新 [auto_insights_log.md](ai_demo/knowledge_base/internal_docs/auto_insights_log.md)，需要人工审核确认后方可合并（Human-in-the-Loop）。

### 1. 洞察元数据
- **标题**: {title}
- **分类 (`category`)**: `{category}`
- **置信度 (`confidence`)**: `{confidence:.2f}`（准入门槛 `>= {KB_CONFIDENCE_THRESHOLD:.2f}`）

### 2. BigQuery 可核验数据证据 (`evidence_metrics`)
> {evidence_metrics}

### 3. 拟沉淀知识库正文 (`insight_markdown`)
{insight_markdown}

### 4. 人工审核 Checklist (Human-in-the-Loop)
- [ ] 已对照当日日报与 BigQuery 原始指标核验 `evidence_metrics` 真实准确、无幻觉数字
- [ ] 已确认内容未包含任何 PII 个人敏感信息，且未与现有核心 SOP 冲突
- [ ] 已确认该规律具备长期复用价值，同意合入 `main`
""".strip()
    target_pr_body.write_text(f"{pr_body_content}\n", encoding="utf-8")

    print(f"[Step D] Appended KB insight to {target_log} and wrote PR body to {target_pr_body}.")
    return True


def main() -> None:
    """Run the guarded 3-step autonomous daily LiveOps inspection and save the report."""
    try:
        provider = _get_llm_provider()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    project_id = _require_env("GCP_PROJECT_ID")
    if provider == "gemini":
        _require_env("GEMINI_API_KEY")
        primary_model = _get_gemini_model()
    else:
        _require_env("DEEPSEEK_API_KEY")
        primary_model = DEEPSEEK_MODEL

    bq_location = os.environ.get("BQ_LOCATION", DEFAULT_BQ_LOCATION).strip() or DEFAULT_BQ_LOCATION
    now_jst = datetime.datetime.now(JST)
    report_date_jst = now_jst.strftime("%Y-%m-%d")
    generated_at_jst = now_jst.strftime("%Y-%m-%d %H:%M JST")

    print("=" * 64)
    print(f"Chrono Quest - Daily LiveOps Inspection Agent ({report_date_jst})")
    print(
        f"Project: {project_id} | Dataset: {ALLOWED_DATASET} | "
        f"Primary LLM: {provider} ({primary_model}) | Max Billed: {MAX_BYTES_BILLED // (1024 * 1024)} MB"
    )
    print("=" * 64)

    bq_client = bigquery.Client(project=project_id, location=bq_location)

    print("[Pre-Check] Checking data freshness gate and 24h BigQuery anomalies...")
    freshness = check_data_freshness(bq_client, project_id, dataset=ALLOWED_DATASET)
    anomalies = check_bigquery_anomalies(bq_client, project_id, region=bq_location)
    print(f"[Pre-Check] Freshness: {freshness['status']} | {freshness['summary']}")
    print(f"[Pre-Check] Anomalies: {anomalies['status']} | {anomalies['summary']}")

    if freshness["status"] == "CRITICAL":
        alert_markdown = build_critical_freshness_report(
            report_date_jst=report_date_jst,
            generated_at_jst=generated_at_jst,
            freshness=freshness,
            anomalies=anomalies,
        )
        gate_result = LLMResult(
            text=alert_markdown,
            provider="guardrail",
            model="data-freshness-gate",
            used_fallback=False,
        )
        report_path = save_report(
            report_date_jst=report_date_jst,
            generated_at_jst=generated_at_jst,
            report_result=gate_result,
            freshness=freshness,
            anomalies=anomalies,
        )
        print(
            f"\n[CRITICAL Gate] Skipped LLM analysis due to empty/unavailable data. "
            f"Saved alert report to {report_path}"
        )
        return

    schema_yml = load_dbt_metadata()

    print("[Step A] Pulling recent KPIs and High-risk open CS tickets...")
    kpi_rows, high_risk_rows, step_a_billed = fetch_baseline_data(bq_client, project_id)
    print(
        f"[Step A] KPI rows: {len(kpi_rows)} | High-risk CS rows: {len(high_risk_rows)} | "
        f"Bytes billed: {step_a_billed:,}"
    )

    print("[Step B] Evaluating anomaly drill-down need...")
    drilldown = run_autonomous_drilldown(
        bq_client=bq_client,
        project_id=project_id,
        schema_yml=schema_yml,
        kpi_rows=kpi_rows,
        high_risk_rows=high_risk_rows,
    )
    print(
        f"[Step B] needs_drilldown={drilldown.needs_drilldown} | "
        f"executed={drilldown.executed} | reason={drilldown.reason}"
    )
    if drilldown.skip_note:
        print(f"[Step B] Note: {drilldown.skip_note}")

    print("[Step C] Synthesizing daily LiveOps report...")
    report_result = generate_daily_report(
        report_date_jst=report_date_jst,
        generated_at_jst=generated_at_jst,
        kpi_rows=kpi_rows,
        high_risk_rows=high_risk_rows,
        drilldown=drilldown,
        freshness=freshness,
    )
    report_path = save_report(
        report_date_jst=report_date_jst,
        generated_at_jst=generated_at_jst,
        report_result=report_result,
        freshness=freshness,
        anomalies=anomalies,
    )

    print(
        f"\n[Done] Saved report to {report_path} "
        f"(Responding model: {report_result.provider}/{report_result.model}, "
        f"fallback={report_result.used_fallback})"
    )
    print("-" * 64)
    preview_lines = report_result.text.splitlines()[:15]
    print("\n".join(preview_lines))
    if len(report_result.text.splitlines()) > 15:
        print("... (truncated; see full Markdown report file)")

    print("\n[Step D] Evaluating whether to propose a Human-in-the-Loop KB update...")
    baseline_payload = json.dumps(
        {"kpi_rows": kpi_rows, "high_risk_cs_rows": high_risk_rows},
        ensure_ascii=False,
        indent=2,
    )
    drilldown_payload = json.dumps(
        {
            "needs_drilldown": drilldown.needs_drilldown,
            "reason": drilldown.reason,
            "executed": drilldown.executed,
            "sql": drilldown.sql,
            "rows": list(drilldown.rows),
        },
        ensure_ascii=False,
        indent=2,
    )
    insight = extract_kb_insight(
        kpi_data=baseline_payload,
        drilldown_data=drilldown_payload,
        daily_report=report_result.text,
    )
    propose_kb_update(insight=insight, report_date_jst=report_date_jst)


if __name__ == "__main__":
    main()
