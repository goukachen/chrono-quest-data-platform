# Chrono Quest Automated LiveOps Insights Log (Human-in-the-Loop)

> **[Governance Notice / 治理说明]**
> 本文件由每日运营巡检 Agent（`ai_demo/daily_report_agent.py`）通过 **GitHub Pull Request** 自动提议追加更新，仅在经过人工审核并合并（Human-in-the-Loop）后正式生效。
> - 仅记录基于 BigQuery 真实数据核验过的历史异动复盘、KPI 规律与 VIP 风险洞察（严禁包含任何 PII 个人敏感信息）。
> - **严格隔离**：Agent 仅允许向本文件末尾追加内容，严禁直接修改或覆盖其他核心 SOP（如 `cs_vip_retention_sop.md`、`event_postmortem_limited_gacha.md`、`liveops_roadmap_next_month.md`）。

---
## [2026-12-01] STG_08 Android強制終了による進行不能離脱パターン（High-risk bug_report）
- **Category**: `anomaly_postmortem`
- **Confidence**: `0.82`
- **Evidence Metrics**: DAU=3, paying_users=2, total_revenue_jpy=12700.0, arppu_jpy=6350.0, total_stage_clear_count=1, total_stage_fail_count=1 (Stage Fail Ratio=1.00), total_cs_ticket_count=3; drill-down: platform=Android, country=JP, last_failed_stage_id=STG_08, latest_open_ticket_category=bug_report, high_risk_users=1, open_tickets=1, ltv_at_risk_jpy=0.0, stage_fails=1; last_stage_fail_at_jst=last_active_at_jst=2026-11-20T11:15:00

Android/JPのSTG_08で強制終了バグにより進行が物理的にブロックされ、失敗時刻と最終アクティブ時刻が一致（2026-11-20T11:15:00）していることから、当該ユーザーは実質離脱状態にある。Stage Fail Ratio=1.00はWarning閾値0.50を大幅超過しており、STG_08はProgression Wall候補としてQA・バランス調整へ正式起票すべき。加えてLTV=0.0とチケット本文の「課金したのに」という申告に不整合があるため、レシート照合で課金実績が判明した場合はVIP+High Risk=P0へ即時格上げする運用を標準化すること。今後はDAUが極小でも、ステージ失敗集中×bug_report×最終アクティブ一致のシグナル複合時は自動的にP1以上で起票するルールをKBに明記する。
## [2099-01-01] 测试异动复盘
- **Category**: `anomaly_postmortem`
- **Confidence**: `0.90`
- **Evidence Metrics**: DAU下降25%, 联系 [MASKED_EMAIL]

限定卡池第4天进入长草期，建议开启复刻活动。
## [2026-12-12] STG_12/STG_15 boss-crash bug_report cluster drives High-risk VIP churn and DAU plateau
- **Category**: `anomaly_postmortem`
- **Confidence**: `0.88`
- **Evidence Metrics**: DAU 456 (2026-11-29) → 354 (2026-12-01, 2026-12-02); total_stage_fail_count 215 / total_stage_clear_count 612 on 2026-12-02 (fail ratio 0.351); High-risk cluster iOS/JP/STG_12 bug_report: high_risk_players=14, total_ltv_jpy=669,360.0, avg_ltv_jpy=47,811.43, open_tickets=15; Android/JP/STG_12 bug_report: high_risk_players=8, total_ltv_jpy=498,780.0, avg_ltv_jpy=62,347.5; iOS/KR/STG_12 bug_report: high_risk_players=7, total_ltv_jpy=497,586.94, avg_ltv_jpy=71,083.85; iOS/JP/STG_15 bug_report: high_risk_players=28, total_ltv_jpy=630,720.0, open_tickets=32; iOS/JP/STG_15 billing: high_risk_players=9, total_ltv_jpy=406,340.0, avg_ltv_jpy=45,148.89

A concentrated High-risk VIP cluster reporting bug_report crashes on STG_12 (boss Phase 2 / ultimate animation force-close) and STG_15 (reward-button freeze / load hang) coincides with DAU plateauing at 354 after the 456 peak and stage fail ratio rising to 0.351. The STG_12 clusters alone carry ~1.67M JPY in combined LTV across iOS/JP, Android/JP, and iOS/KR, and the STG_15 bug_report cluster adds ~630K JPY, indicating progression-blocking crashes are directly threatening high-value retention. Future operations should auto-escalate any stage-fail × bug_report × last-active-aligned signal to P1+ QA triage, prioritize a STG_12/STG_15 crash patch ahead of the scheduled Week 4 fix, and enforce 2-hour SLA on the associated VIP billing tickets to prevent repeat of the compensation-delay churn pattern.
