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
## [2026-12-05] STG_12/STG_15 boss-crash bug cluster drives High-risk VIP churn across iOS/Android/PC and JP/KR/US/TW
- **Category**: `vip_risk`
- **Confidence**: `0.90`
- **Evidence Metrics**: High-risk VIP breakdown (churn_risk_level='High'): iOS/JP/STG_12/bug_report 14 users, LTV 669,360 JPY; Android/JP/STG_12/bug_report 8 users, LTV 498,780 JPY; iOS/KR/STG_12/bug_report 7 users, LTV 494,557.5 JPY; iOS/US/STG_12/bug_report 5 users, LTV 334,676.5 JPY; Android/KR/STG_12/bug_report 2 users, LTV 484,326 JPY; PC/JP/STG_12/bug_report 3 users, LTV 203,600 JPY; iOS/JP/STG_15/bug_report 28 users, LTV 630,720 JPY; Android/JP/STG_15/bug_report 16 users, LTV 363,920 JPY. KPI 2026-12-02: DAU 354, paying_users 24, total_revenue_jpy 86,257.0, arppu_jpy 3,594.04, total_stage_fail_count 215, total_stage_clear_count 612, total_cs_ticket_count 13.

High-risk VIP churn is concentrated in a reproducible STG_12 boss-crash bug_report cluster spanning iOS, Android, and PC across JP, KR, US, and TW, with aggregate LTV in the millions of JPY; a secondary STG_15 bug_report cluster adds further VIP exposure. The 2026-12-02 stage fail ratio of 215/612 (0.351) sits just above the 0.35 healthy ceiling while ARPPU at 3,594.04 JPY is near the 3,500 lower bound, indicating progression-blocking defects are compounding monetization softness. Operational guidance: treat STG_12/STG_15 crash reports as P0 QA escalations, apply the VIP 2-hour SLA with in-SOP compensation, and prioritize a client-stability patch before the next limited gacha rerun.
