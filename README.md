# Chrono Quest Cloud-Native ELT, BigQuery ML & AI Data Governance Platform

**クロスプラットフォームRPG『Chrono Quest』向け GCP クラウドネイティブ ELT・BigQuery ML・受控マルチモーダル ReAct AI エージェント基盤**  
**Cloud-Native ELT, BigQuery ML & Multimodal ReAct AI Platform on Google Cloud**

[![Terraform](https://img.shields.io/badge/IaC-Terraform_v1.5%2B-7B42BC?logo=terraform)](infra/terraform/)
[![Google Cloud](https://img.shields.io/badge/Cloud-GCP_%7C_BigQuery_%7C_GCS_%7C_Cloud_Run_%7C_Secret_Manager-4285F4?logo=googlecloud)](infra/terraform/main.tf)
[![dbt-bigquery](https://img.shields.io/badge/ELT-dbt--bigquery-FF694B?logo=dbt)](dbt_project/dbt_project.yml)
[![BigQuery ML](https://img.shields.io/badge/ML-BigQuery_ML_%28XGBoost_%2B_ARIMA__PLUS%29-4285F4)](scripts/train_and_score_bqml.py)
[![AI Agent](https://img.shields.io/badge/AI_Agent-Multimodal_ReAct_%2B_Dual_Memory-00A67E)](ai_demo/react_liveops_agent.py)
[![Tests](https://img.shields.io/badge/Tests-132_dbt_%2B_68_pytest-2EA44F)](tests/)
[![CI/CD](https://img.shields.io/badge/CI%2FCD-3_GitHub_Actions_Workflows_%2B_WIF-2088FF?logo=githubactions)](.github/workflows/dbt_ci_and_ai_review.yml)

---

## 1. プロジェクト概要 / Project Overview

**[JA]**  
本リポジトリは、マルチプラットフォーム向けモバイルゲーム **『Chrono Quest』**（iOS / Android / PC）のゲーム内テレメトリログ・課金トランザクション・カスタマーサポート（CS）問い合わせデータに加え、**Apple 日本 App Store ゲームセールスランキング（Top 20・日次冪等 ELT）** を統合し、**BI 可視化**・**BigQuery ML 予測/異常検知**・**生成 AI（受控マルチモーダル ReAct エージェント / RAG / Text-to-SQL / 自律日次巡検）** へ安全かつ低コストに供給するエンドツーエンド・データ基盤です。  
Terraform による最小権限 IAM（GitHub OIDC / Workload Identity Federation 連携）・2つの用途分離 GCS バケット（Raw Data Lake と AI Workspace）・BigQuery 4データセット構成から、90日×1,500人規模のゼロ PII 合成データ生成、dbt 4層モデリングと **132 項目の自動データ品質ゲート**（コア ELT 105項目 + ML 予測テーブル＆確率境界 27項目）、BigQuery ML（`BOOSTED_TREE_CLASSIFIER` 離脱予測 `ROC-AUC = 0.8387` + 日本祝日補正 `ARIMA_PLUS` KPI 予測・異常検知）、**68 項目のオフライン `pytest` 単体テスト**、Cloud Run 上の**マルチモーダル対話（画像/PDF/CSV/TXT）＋ 2層長期記憶（Session Store + 4分類 Memory Store + HITL `Replace & Supersede`）**、さらには**無鍵 WIF デュアルジョブ構成の日次自律巡検＋Human-in-the-Loop（HITL）ナレッジベース自動 PR** までを一貫してコード化しています。

**[EN]**  
This repository implements an end-to-end, cloud-native data, machine learning, and generative AI platform for the cross-platform mobile game **Chrono Quest** (iOS / Android / PC). It unifies internal gameplay telemetry, multi-currency payment logs, and customer support tickets (supporting both `dbt seed` samples and a **90-day × 1,500-player zero-PII synthetic data generator**) with **daily idempotent Apple Japan App Store Top 20 Grossing Games ELT** into governed BigQuery datasets serving **BI dashboards**, **BigQuery ML predictive tables**, **multimodal Text-to-SQL / ReAct assistants**, and **autonomous daily LiveOps inspection**.  
From least-privilege Terraform IaC (4 BigQuery datasets, Raw Data Lake bucket + isolated **AI Workspace GCS bucket**, and keyless GitHub OIDC/WIF), 4-layer dbt modeling with **132 automated dbt quality tests** (105 core ELT + 27 ML schema/probability tests), **BigQuery ML** (`BOOSTED_TREE_CLASSIFIER` churn scoring with out-of-time `ROC-AUC = 0.8387` + Japan holiday-aware `ARIMA_PLUS` KPI forecasting & anomaly detection), **68 offline `pytest` unit tests**, to a **Bounded Multimodal ReAct Agent** on Cloud Run with **dual-layer GCS/local workspace memory (`Session Store` + 4-category `Memory Store` + HITL `Replace & Supersede`)**, **keyless WIF dual-job daily LiveOps reporting**, and **3 GitHub Actions CI/CD pipelines**, every rule in `AGENTS.md` is enforced as code.

### 技術スタック / Tech Stack

| 領域 / Domain | 採用技術 / Technology | 主な役割 / Role in This Platform |
| :--- | :--- | :--- |
| **Infrastructure as Code** | Terraform (`hashicorp/google ~> 7.0`) | **2つの GCS バケット**（Raw Data Lake + 90日 TTL / 永続記憶分離型 AI Workspace）、BigQuery **4データセット**（`raw_game_ops`, `raw_market`, `staging`, `analytics_marts`）、最小権限 SA（`dbt-runner` / `ai-agent-reader`）＆ GitHub WIF バインディングの宣言的構築 |
| **Data Lake & DWH** | Google Cloud Storage / BigQuery (`asia-northeast1`) | バージョニング＋ライフサイクル対応 Raw バケット、AI 専用 Workspace バケット（`chat_sessions/` 90日TTL・`memory_store/` 永続）、`$YYYYMMDD` 日次パーティション＆クラスタ化 DWH |
| **Ingestion & ELT** | Python (`generate_synthetic_game_data.py`, `ingest_jp_appstore_ranking.py`) / `dbt-bigquery` | 90日×1,500人 ゼロ PII 合成データ生成（`WRITE_TRUNCATE`）、Apple 日本 App Store セールスランキング（`genre=6014`）の無 DML 冪等ロード、`source('raw_game_ops', 'raw_*')` 疎結合、4層モデリング、**132項目**の品質テスト、日英メタデータ管理 |
| **BigQuery ML 予測層** | BigQuery ML (`BOOSTED_TREE_CLASSIFIER` / `ARIMA_PLUS`) / `train_and_score_bqml.py` | `staging` に学習済みモデルを配置し、`analytics_marts` へ `mart_ml_player_churn_scores`（`ML.EXPLAIN_PREDICT` 帰因分析・`ROC-AUC = 0.8387`）と `mart_ml_kpi_forecast`（`holiday_region='JP'` 95%異常検知・7日予測）をバッチ供給 |
| **Generative AI & Memory** | Cloud Run (Scale-to-Zero + Secret Manager) / Streamlit / Gemini (`google-genai`) + DeepSeek (`openai`) | 受控 ReAct 多段階エージェント（5ツール・100MB課金上限・45秒制御・Gemini→DeepSeek 断点降級・ML 予測統合）、マルチモーダル `st.chat_input`（PNG/JPG/WEBP/PDF/CSV/TXT/MD・バイナリ非永続）、GCS/ローカル2層記憶（`WorkspaceStore`）＋ HITL `Replace & Supersede` 知識提煉、PII 脱敏（`mask_pii_data()`） |
| **CI/CD, Testing & HITL** | GitHub Actions (3本のワークフロー) / `pytest` (**68件**) / `peter-evans/create-pull-request@v6` | PR 時の `dbt parse` ＋ AI SQL レビュー、`py_compile` ＋ **68件 `pytest`** ＋ Terraform 検証、日次無鍵 WIF デュアルジョブ巡検（ML予測連携）＆ Append-Only HITL ナレッジベース PR |

---

## 2. システム全体アーキテクチャ / End-to-End System Architecture

```mermaid
flowchart LR
    subgraph IAC["1. IaC & 最小権限 IAM (Terraform / GitHub OIDC WIF)"]
        SA_DBT["SA: dbt-runner (RW 4 Datasets + Raw GCS Read + GitHub WIF)"]
        SA_AI["SA: ai-agent-reader (RO analytics_marts + AI Workspace Bucket objectUser)"]
    end

    subgraph INGEST["2. Raw 取り込み & 合成データ層 (asia-northeast1)"]
        RAW_BUCKET["GCS Raw Data Lake Bucket (Versioning + UBLA + PAP + Soft Delete 7d)"]
        SYNTH["scripts/generate_synthetic_game_data.py (90日 x 1,500人 零PII WRITE_TRUNCATE)"]
        RSS["Apple JP App Store RSS (Top 20 Grossing genre=6014)"]
        INGEST_PY["scripts/ingest_jp_appstore_ranking.py ($YYYYMMDD WRITE_TRUNCATE)"]
    end

    subgraph BQ["3. BigQuery 4データセット & dbt ガバナンス層"]
        RAW_OPS["raw_game_ops (raw_users / raw_events / raw_payments / raw_cs_tickets)"]
        RAW_MKT["raw_market (jp_appstore_daily_ranking)"]
        STG["staging (5 Views: JST統一・重複排除・為替換算)"]
        INT["intermediate (Ephemeral CTE: int_user_daily_summary)"]
        MARTS["analytics_marts (fct_daily_kpi_summary / mart_ai_player_churn_context / fct_jp_appstore_daily_ranking)"]
        DQ["Data Quality Gate (132 dbt Tests: 105 Core ELT + 27 ML Tests)"]
    end

    subgraph BQML["4. BigQuery ML 予測層 (Option A: Model in staging → Mart in analytics_marts)"]
        ML_SCRIPT["scripts/train_and_score_bqml.py (Leakage-Free Rolling Cutoffs)"]
        ML_MODELS["staging Models (bqml_player_churn_classifier + bqml_kpi_dau/revenue_arima)"]
        ML_MARTS["analytics_marts ML Tables (mart_ml_player_churn_scores + mart_ml_kpi_forecast)"]
    end

    subgraph AI_RUNTIME["5. マルチモーダル ReAct AI & GCS 2層記憶基盤 (Cloud Run)"]
        AI_BUCKET["AI Workspace GCS Bucket (chat_sessions/ 90d TTL + memory_store/ 永続)"]
        SM["Secret Manager (GEMINI_API_KEY / DEEPSEEK_API_KEY)"]
        CR["Cloud Run: ai_demo/app.py (Multimodal Chat: PNG/JPG/WEBP/PDF/CSV/TXT/MD)"]
        AGENT["Bounded ReAct Agent + WorkspaceStore (PII Masking + Zero Binary Persistence)"]
        DISTILL["HITL Memory Distiller (Replace & Supersede Lineage → 4 Categories)"]
        LLM_ROUTER["LLM Router (Gemini → DeepSeek Checkpoint Fallback)"]
    end

    subgraph AUTOMATION["6. CI/CD & 無鍵 WIF 日次自律巡検 (GitHub Actions)"]
        PR_CI["PR CI (dbt parse + AI SQL Review / py_compile + 68 pytest + Terraform Check)"]
        JOB1["Daily Job 1: dbt-runner (Market Ingest + dbt run & test)"]
        JOB2["Daily Job 2: ai-agent-reader (daily_report_agent.py + ML Context + RSS Degrade)"]
        HITL["Artifact Reports + HITL KB PR (auto_insights_log.md via create-pull-request)"]
    end

    RAW_BUCKET -->|"dbt seed / Load"| RAW_OPS
    SYNTH -->|"Idempotent Load"| RAW_OPS
    RSS --> INGEST_PY
    INGEST_PY -->|"No-DML Partition Load"| RAW_MKT
    SA_DBT -->|"dataEditor (4 Datasets) + jobUser"| BQ

    RAW_OPS --> STG
    RAW_MKT --> STG
    STG --> INT
    INT --> MARTS
    STG --> MARTS
    STG -.->|"Quality Gate"| DQ
    MARTS -.->|"Quality Gate"| DQ

    STG --> ML_SCRIPT
    MARTS --> ML_SCRIPT
    ML_SCRIPT -->|"CREATE OR REPLACE MODEL"| ML_MODELS
    ML_MODELS -->|"EXPLAIN_PREDICT / DETECT_ANOMALIES / FORECAST"| ML_MARTS
    ML_MARTS -.->|"27 ML Tests"| DQ

    SA_AI -->|"dataViewer (analytics_marts Only)"| MARTS
    SA_AI -->|"dataViewer (mart_ml_*)"| ML_MARTS
    SA_AI -->|"roles/storage.objectUser (Raw Bucket Denied)"| AI_BUCKET
    SM -->|"--set-secrets"| CR
    CR <--> AGENT
    AGENT <-->|"Read / Write JSON (No Binaries)"| AI_BUCKET
    AGENT -->|"HITL Review Cards"| DISTILL
    DISTILL -->|"Supersedes Old ID"| AI_BUCKET
    MARTS -->|"100MB Cap / Read-Only SQL"| AGENT
    ML_MARTS -->|"Churn Drivers & 95% Forecast"| AGENT
    AGENT <-->|"5 Controlled Tools + Multimodal"| LLM_ROUTER

    PR_CI -.->|"Static & Diff Check"| BQ
    JOB1 -->|"needs + !cancelled()"| JOB2
    SA_DBT -.->|"OIDC / WIF"| JOB1
    SA_AI -.->|"OIDC / WIF"| JOB2
    MARTS -->|"Freshness Gate + Drill-Down"| JOB2
    ML_MARTS -->|"ML Predictions (Graceful Degrade)"| JOB2
    JOB2 -->|"Append-Only Proposal"| HITL
```

---

## 3. リポジトリ構成 / Repository Structure

```text
chrono-quest-data-platform/
├── AGENTS.md                                            # プロジェクト横断のデータガバナンス・セキュリティ規約
├── README.md                                            # 本ドキュメント（日英バイリンガル技術解説）
├── Dockerfile                                           # Cloud Run 向け Streamlit + AI Agent コンテナ定義
├── .dockerignore                                        # コンテナビルド時の機密・キャッシュ・ローカル成果物除外設定
├── .gitignore                                           # Terraform state / 鍵JSON / dbt target / local_ai_workspace 除外設定
├── .agents/
│   ├── agents/
│   │   ├── coder.md                                     # 機能ブランチでの実装・テスト・検証用サブエージェント定義
│   │   └── reviewer.md                                  # 差分監査・ガバナンス検査・ローカルコミット用サブエージェント定義
│   └── rules/
│       └── auto-dev-workflow.md                         # 4段階マルチエージェント自動開発ワークフロールール
├── .github/
│   ├── scripts/
│   │   └── ai_sql_reviewer.py                           # AGENTS.md 準拠の PR SQL/YAML 自動審査スクリプト
│   └── workflows/
│       ├── dbt_ci_and_ai_review.yml                     # PR トリガー: dbt parse 静的検証 + AI SQL レビュー
│       ├── python_and_terraform_ci.yml                  # PR トリガー: py_compile + 68 pytest + Terraform 検証
│       └── daily_liveops_report.yml                     # 日次 09:00 JST: 無鍵 WIF デュアルジョブ巡検 + HITL KB PR
├── infra/
│   └── terraform/
│       ├── versions.tf                                  # Terraform (>=1.5) & Google Provider (~>7.0) 設定
│       ├── variables.tf                                 # 変数定義・バリデーション（project_id / github_repository / ai_workspace_bucket_name）
│       ├── main.tf                                      # Raw & AI Workspace GCS バケット・BQ 4データセット・最小権限 IAM・GitHub WIF
│       ├── outputs.tf                                   # バケット名（Raw / AI Workspace）・データセットID・SAメール・WIF 出力
│       └── .terraform.lock.hcl                          # Provider 依存ロックファイル
├── scripts/
│   ├── generate_synthetic_game_data.py                  # 90日×1,500人規模 決定論的・ゼロ PII 合成ゲームデータ生成＆BQロード
│   ├── ingest_jp_appstore_ranking.py                    # Apple 日本 App Store Top 20 セールスランキングの日次無 DML 冪等取り込み
│   └── train_and_score_bqml.py                          # BigQuery ML 学習・OOT評価・バッチ予測＆異常検知パイプライン
├── dbt_project/
│   ├── dbt_project.yml                                  # 階層別マテリアライズ設定 & Seed 明示的型定義
│   ├── profiles.yml.example                             # ローカル開発向け ADC / SA 権限借用テンプレート
│   ├── ci_profiles/
│   │   └── profiles.yml                                 # CI / GitHub Actions OIDC 向け環境変数プロファイル
│   ├── macros/
│   │   └── generate_schema_name.sql                     # +schema 指定時のデータセット名プレフィックス抑制マクロ
│   ├── seeds/
│   │   ├── raw_users.csv                                # ユーザーマスタ（テストアカウント・異常プラットフォーム含む）
│   │   ├── raw_events.csv                               # ゲーム内イベントログ（重複イベント含む）
│   │   ├── raw_payments.csv                             # 課金ログ（JPY/USD混在・負金額異常レコード含む）
│   │   └── raw_cs_tickets.csv                           # カスタマーサポート問い合わせログ
│   ├── models/
│   │   ├── staging/
│   │   │   ├── sources.yml                              # raw_market & raw_game_ops 外部ソース定義（28件のテスト含む）
│   │   │   ├── stg_users.sql                            # source('raw_game_ops','raw_users') 読込・テスト除外・JST 変換
│   │   │   ├── stg_events.sql                           # QUALIFY ROW_NUMBER() 重複排除・JST 変換
│   │   │   ├── stg_payments.sql                         # 1 USD = 150 JPY 換算・正値フィルタ・JST 変換
│   │   │   ├── stg_cs_tickets.sql                       # カテゴリ/ステータス正規化・JST 変換
│   │   │   ├── stg_jp_appstore_ranking.sql              # 外部ランキング重複排除・ranking_record_id 生成・JST 変換
│   │   │   └── schema.yml                               # Staging 層主キー・Enum・非 NULL 品質テスト定義（42件）
│   │   ├── intermediate/
│   │   │   └── int_user_daily_summary.sql               # Ephemeral 事前集計 CTE（Fan-out 防止）
│   │   └── marts/
│   │       ├── fct_daily_kpi_summary.sql                # BI 向け日次 KPI テーブル（Partitioned）
│   │       ├── mart_ai_player_churn_context.sql         # AI/RAG 向け離脱予兆ワイドテーブル（Clustered・PII除外）
│   │       ├── fct_jp_appstore_daily_ranking.sql        # 市場競合日次ファクト（Partitioned & Clustered・冷間起動保護）
│   │       └── schema.yml                               # Marts 層 & analytics_marts_ml ソース日英メタデータ & テスト定義（59件）
│   └── tests/
│       ├── assert_positive_payment_amount.sql           # 課金額正値検証カスタムテスト（amount_jpy > 0）
│       ├── assert_valid_appstore_rank_range.sql         # 外部ランキング順位範囲検証（1 <= rank <= 20）
│       └── assert_valid_ml_churn_probability.sql        # ML 離脱確率境界検証（0.0 <= churn_probability <= 1.0 & NOT NULL）
├── ai_demo/
│   ├── app.py                                           # Streamlit UI（マルチモーダル会話・WorkspaceStore・HITL 知識確認カード）
│   ├── attachment_parser.py                             # 画像/PDF/CSV/TXT/MD 添付解析・サイズ/ページ制限・PII 脱敏
│   ├── memory_store.py                                  # GCS / ローカル自動切替 2層永続ストア（Session Store + 4分類 Memory Store）
│   ├── memory_distiller.py                              # 反ハルシネーション知識提煉・PII 脱敏・Replace & Supersede 判定
│   ├── react_liveops_agent.py                           # 受控 ReAct エージェント（5ツール・マルチモーダル・履歴/長期記憶・ML連携）
│   ├── text_to_sql_demo.py                              # Read-Only SQL 検証器・100MB 上限実行・Gemini/DeepSeek 連携・KB 読込
│   ├── daily_report_agent.py                            # 日次巡検エージェント（鮮度ゲート・ML予測統合・深掘り SQL・HITL KB PR）
│   ├── security_guardrails.py                           # PII 脱敏（mask_pii_data）・データ鮮度・24h BQ ジョブ異常監視
│   ├── requirements.txt                                 # AI デモ・Cloud Run 向け Python 依存パッケージ
│   └── knowledge_base/
│       ├── game_ops_benchmarks.md                       # 日本市場 KPI ベンチマーク（DAU / ARPPU / Stage Fail 閾値）
│       └── internal_docs/
│           ├── cs_vip_retention_sop.md                  # VIP・高離脱リスク CS 対応 SLA & 補償上限 SOP
│           ├── event_postmortem_limited_gacha.md        # 過去限定ガチャ復盤レポート（Day-4 長草期 -18% DAU 等）
│           ├── liveops_roadmap_next_month.md            # 来月運営ロードマップ・四半期 KPI 目標
│           └── auto_insights_log.md                     # HITL 自動提案専用・追記オンリーのナレッジログ
├── tests/
│   ├── conftest.py                                      # pytest 共通パス設定
│   ├── test_agent_ml_integration.py                     # ML×Agent 連携・Streamlit AppTest・添付異常系テスト（15件）
│   ├── test_generate_synthetic_game_data.py             # 90日合成データ決定論性・スキーマ・異常注入・ゼロPII テスト（6件）
│   ├── test_ingest_jp_appstore_ranking.py               # App Store セールスランキング RSS 解析・冪等ロードテスト（8件）
│   ├── test_memory_and_attachments.py                   # WorkspaceStore・添付解析・知識提煉 Replace&Supersede・ReAct テスト（20件）
│   ├── test_react_liveops_agent.py                      # ReAct エージェント安全護欄・予算・フォールバック単体テスト（12件）
│   └── test_train_and_score_bqml.py                     # BQML 学習/評価/推論 SQL リーク防止・ARIMA・メタデータ検証（7件）
├── reports/
│   └── daily_report_2026-12-01.md                       # 生成済み日次 LiveOps 巡検レポート例
└── docs/
    └── images/                                          # テスト実行証跡・リネージ・AI PR レビュー画像（4枚）
```

---

## 4. 4層データアーキテクチャ・BigQuery ML 予測層とコスト最適化 / Four-Layer Data Architecture, BigQuery ML & Cost Optimization

### 4.1 データセットルーティングと責務分離 / Layered Modeling & Schema Routing

dbt のデフォルト挙動では `target.schema` と `+schema` が連結（例：`raw_game_ops_staging`）されてしまいます。本プロジェクトでは [generate_schema_name.sql](dbt_project/macros/generate_schema_name.sql) をオーバーライドし、Terraform（[main.tf](infra/terraform/main.tf)）が構築した **4 つの BigQuery データセット**（`raw_game_ops`, `raw_market`, `staging`, `analytics_marts`）へ厳密にルーティングしています。

さらに、`stg_users` / `stg_events` / `stg_payments` / `stg_cs_tickets` は従来の `ref()` 直結から **`source('raw_game_ops', 'raw_*')`**（[sources.yml](dbt_project/models/staging/sources.yml) 定義）へと疎結合化されており、小規模デモ用の `dbt seed` と、ML 学習向けの **90日×1,500人・ゼロ PII 合成データ**（[generate_synthetic_game_data.py](scripts/generate_synthetic_game_data.py) による `WRITE_TRUNCATE` ロード）をシームレスに切り替えられます。

| 層 / Layer | BigQuery Dataset | Materialization | 含まれるアセット / Models, Sources & ML Assets | 主な責務 / Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| **1a. Raw (Internal)** | `raw_game_ops` | `seed` or `WRITE_TRUNCATE` Table | `raw_users`, `raw_events`, `raw_payments`, `raw_cs_tickets` | `dbt seed` または [generate_synthetic_game_data.py](scripts/generate_synthetic_game_data.py) による 90日×1,500人 社内ゲームデータ取り込み（意図的異常レコード注入・ゼロ PII） |
| **1b. Raw (External Market)** | `raw_market` | External ELT Table (`$YYYYMMDD` + `WRITE_TRUNCATE`) | `jp_appstore_daily_ranking`（[sources.yml](dbt_project/models/staging/sources.yml)） | Apple 日本 App Store Top 20 セールスランキングを [ingest_jp_appstore_ranking.py](scripts/ingest_jp_appstore_ranking.py) で **無 DML 日次冪等ロード**（社内データと物理分離） |
| **2. Staging & ML Models** | `staging` | `view` / `BQML MODEL` | `stg_users`, `stg_events`, `stg_payments`, `stg_cs_tickets`, `stg_jp_appstore_ranking` + `bqml_player_churn_classifier`, `bqml_kpi_dau_arima`, `bqml_kpi_revenue_arima` | 1:1 クレンジング（JST 統一、テスト除外、重複排除、為替換算、代理キー生成）および **BigQuery ML 学習済みモデルオブジェクトの格納（Option A）** |
| **3. Intermediate** | *(物理テーブルなし)* | `ephemeral` | `int_user_daily_summary` | `(user_id, activity_date_jst)` 粒度の業務中間集計（CTE 展開によりストレージ費用ゼロ） |
| **4. Marts & ML Delivery** | `analytics_marts` | `table` | `fct_daily_kpi_summary`, `mart_ai_player_churn_context`, `fct_jp_appstore_daily_ranking`, **`mart_ml_player_churn_scores`**, **`mart_ml_kpi_forecast`** | BI ダッシュボード・競合ランキング・生成 AI / ReAct エージェント向けの最終配信マートおよび ML バッチ推論・異常検知テーブル |

### 4.2 BigQuery ML 予測・異常検知層 (Option A) / BigQuery ML Predictive Layer

**[JA]**  
[train_and_score_bqml.py](scripts/train_and_score_bqml.py) は **Option A アーキテクチャ**（ML モデル本体は `staging` に格納し、推論・異常検知結果のみを `analytics_marts` へ出力）を採用しており、最小権限の `ai-agent-reader` へ不要なモデル学習・探索権限を渡さずに安全に ML 予測を供給します。

**[EN]**  
[train_and_score_bqml.py](scripts/train_and_score_bqml.py) implements the **Option A architecture**—storing trained ML model objects in `staging` while materializing scored output tables in `analytics_marts`—so `ai-agent-reader` consumes predictions without ever gaining access to `staging` or raw data:

1. **プレイヤー 7日後離脱予測 & 寄与度分析 (`bqml_player_churn_classifier` → `mart_ml_player_churn_scores`)**:
   - **リーク防止のローリング時系列学習**: `max_date_jst - {14, 21, 28, 35}` 日の複数スナップショット基準日（`as_of_date`）で点時点（Point-in-Time）特徴量（7日/14日アクティブ日数、ステージ失敗率、`STG_12` 詰まり回数、累計 LTV、14日課金額、未解決 bug/billing チケット数など 19 特徴量）と未来 7日間の離脱ラベル `is_churned_next_7d` を生成。学習入力からは `user_id`・`username`・`email` を完全除外しています。
   - **学習パラメータと実測精度（Out-of-time Holdout: `max_date_jst - 7d`）**: `BOOSTED_TREE_CLASSIFIER`（`auto_class_weights = true`, `data_split_method = 'AUTO_SPLIT'`, `enable_global_explain = true`）を適用し、90日×1,500人合成データ上の OOT 検証で **`ROC-AUC = 0.8387`**、**`accuracy = 0.8369`**、**`f1_score = 0.5641`** を達成しています。
   - **説明可能なスコア配信 (`ML.EXPLAIN_PREDICT`)**: 正クラス確率 `churn_probability`（`[0.0, 1.0]`）、4段階リスク区分 `ml_risk_tier`（`Critical >= 0.75` / `High >= 0.50` / `Medium >= 0.25` / `Low < 0.25`）、上位2つの離脱要因（`top_churn_driver_1` / `driver_1_attribution`, `top_churn_driver_2` / `driver_2_attribution`）を算出し、`['ml_risk_tier', 'platform']` でクラスタ化して格納します。
2. **日本祝日補正 KPI 予測 & 95%異常検知 (`bqml_kpi_{dau,revenue}_arima` → `mart_ml_kpi_forecast`)**:
   - `ARIMA_PLUS`（`data_frequency = 'DAILY'`, **`holiday_region = 'JP'`**, `auto_arima = true`）で `dau` と `total_revenue_jpy` をそれぞれモデリング。
   - 過去 14日間の実績異常検知（`ML.DETECT_ANOMALIES`, 95%閾値, `is_anomaly_below_lower_bound` 下振れ検知）と今後 7日間の将来予測（`ML.FORECAST`, 95%信頼区間, 非負ガード `GREATEST(0.0, ...)`）を単一テーブルに統合し、`metric_date_jst` でパーティション、`['metric_name', 'record_type']` でクラスタ化しています。

### 4.3 BigQuery クエリ・ストレージコスト最適化 / Cost & Performance Optimizations

- **明示的カラムプルーニング（`SELECT *` 禁止）**: [AGENTS.md](AGENTS.md) の規約により全 dbt モデル・BQML パイプライン・AI ツール生成 SQL で必要列のみを明示指定し、BigQuery のスキャンバイト数を最小化しています。
- **Ephemeral 事前集計 & Fan-out 防止**: [int_user_daily_summary.sql](dbt_project/models/intermediate/int_user_daily_summary.sql) では、`WHERE EXISTS` による非テストユーザーの早期フィルタリングと、イベント・課金・CS の事前 `GROUP BY`（Early Aggregation）を実施した上で結合し、多対多結合によるメトリクス重複計上を防止しています。
- **物理パーティショニングとクラスタリング**:
  - [fct_daily_kpi_summary.sql](dbt_project/models/marts/fct_daily_kpi_summary.sql): `metric_date_jst`（日次 `DATE`）で **Partitioning** を設定。
  - [mart_ai_player_churn_context.sql](dbt_project/models/marts/mart_ai_player_churn_context.sql): `['churn_risk_level', 'platform']` で **Clustering** を設定。
  - [fct_jp_appstore_daily_ranking.sql](dbt_project/models/marts/fct_jp_appstore_daily_ranking.sql): `ranking_date_jst` で **Partitioning**、`['app_id', 'rank']` で **Clustering** を設定。
  - `mart_ml_player_churn_scores`: `['ml_risk_tier', 'platform']` で **Clustering** を設定。
  - `mart_ml_kpi_forecast`: `metric_date_jst` で **Partitioning**、`['metric_name', 'record_type']` で **Clustering** を設定。
- **無 DML `$YYYYMMDD` パーティションデコレータ冪等ロード**: [ingest_jp_appstore_ranking.py](scripts/ingest_jp_appstore_ranking.py) は `raw_market.jp_appstore_daily_ranking$YYYYMMDD` へ `WRITE_TRUNCATE` で直接書き込むため、`DELETE` / `MERGE` 等の高コストな DML なしで日次再実行の完全な冪等性を実現しています。
- **時系列ギャップ耐性と冷間起動保護 (`has_prev_day_baseline`)**: [fct_jp_appstore_daily_ranking.sql](dbt_project/models/marts/fct_jp_appstore_daily_ranking.sql) は単純な `LAG(rank)` ではなく `date_spine` との厳密な `(app_id, prev_ranking_date_jst)` `LEFT JOIN` を採用し、圏外からの新規ランクイン・返り咲き（`is_new_entry`）を正確に検出します。初回運用日（`has_prev_day_baseline = false`）では `is_new_entry` と `is_top5_mover` を強制的に `FALSE` とし、Day-1 の誤警報を防止します。
- **東京リージョン統一 & デュアルバケットライフサイクル管理**: 両 GCS バケットと BigQuery 4データセットを同一リージョン（`asia-northeast1`）に配置してリージョン間転送コストをゼロ化。Raw Data Lake バケットは旧バージョンを「新バージョンが 3 世代以上かつ 30 日経過後」に削除し、AI Workspace バケットは一時的な `chat_sessions/` のみを **90 日 TTL** で自動削除しつつ長期記憶 `memory_store/` は永続保持します（両バケットとも未完了マルチパートアップロード 7 日中断 + Soft Delete 7 日有効）。

---

## 5. データ品質ゲートと自動テスト / Automated Data Quality Gate & Unit Tests

**[JA]**  
本基盤では、本番マートへ汚染データを流さないために **計 132 件の dbt テスト**（**コア ELT 105 件**：`raw_market` ソース 5 件 + `raw_game_ops` ソース 23 件 + Staging 42 件 + Marts モデル 33 件 + カスタム SQL 2 件、および **BigQuery ML 予測テーブル・確率境界テスト 27 件**：`analytics_marts_ml` ソース 26 件 + カスタム SQL 1 件）を品質ゲートとして実装しています。加えて、合成データ生成・外部ランキング取り込み・BQML SQL 生成・マルチモーダル添付解析・2層記憶＆知識提煉・ReAct 安全護欄の動作を保証するため、**68 件のオフライン `pytest` 単体テスト**を完備しています。

**[EN]**  
To prevent corrupted records from propagating into BI, ML, and AI marts, the pipeline enforces **132 automated dbt tests** (**105 core ELT tests**: 5 on `raw_market` + 23 on `raw_game_ops` + 42 in staging + 33 on marts models + 2 singular SQL tests; plus **27 ML delivery & probability-bound tests**: 26 on `analytics_marts_ml` sources + 1 singular SQL test). In addition, **68 offline `pytest` unit tests** validate synthetic data generation, idempotent ingestion, leakage-free BQML SQL generation, multimodal attachment parsing, dual-layer workspace memory & HITL distillation, and bounded ReAct guardrails without touching live BigQuery or LLM APIs.

| 品質チェック項目 / Quality Check | 実装場所 / Implementation | 検証内容と結果 / Target & Behavior |
| :--- | :--- | :--- |
| **テストアカウント除外** | [stg_users.sql](dbt_project/models/staging/stg_users.sql) | `is_test_account = true`（`U004` や合成 QA アカウント）を除外し、Intermediate 層でも `EXISTS` で紐づくイベントを排除 |
| **重複テレメトリ排除** | [stg_events.sql](dbt_project/models/staging/stg_events.sql) | `QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY event_timestamp_utc) = 1` により重複イベント（`E1003` 等）を 1 件へ集約 |
| **主キー一意性・非NULL検証** | [sources.yml](dbt_project/models/staging/sources.yml), [staging/schema.yml](dbt_project/models/staging/schema.yml), [marts/schema.yml](dbt_project/models/marts/schema.yml) | Raw ソース必須列（28件）および全モデルの主キー（`ranking_record_id`、`mart_ml_player_churn_scores.user_id`、`forecast_record_id` を含む 10 主キー）に `unique` + `not_null` を適用 |
| **Enum 許可値ゲート** | [staging/schema.yml](dbt_project/models/staging/schema.yml), [marts/schema.yml](dbt_project/models/marts/schema.yml) | `platform`, `event_type`, `currency`, `ticket_category`, `ticket_status`, `churn_risk_level`, `ml_risk_tier`, `metric_name`, `record_type` に `accepted_values` を強制（`Switch` 等を遮断） |
| **決済金額正値・順位範囲カスタムテスト** | [assert_positive_payment_amount.sql](dbt_project/tests/assert_positive_payment_amount.sql), [assert_valid_appstore_rank_range.sql](dbt_project/tests/assert_valid_appstore_rank_range.sql) | `stg_payments.amount_jpy <= 0`（`-1200 JPY` 等の返金異常）および `fct_jp_appstore_daily_ranking.rank` の `[1, 20]` 範囲を強制検証 |
| **ML 予測テーブル＆確率境界検証（27件）** | [marts/schema.yml](dbt_project/models/marts/schema.yml), [assert_valid_ml_churn_probability.sql](dbt_project/tests/assert_valid_ml_churn_probability.sql) | `mart_ml_player_churn_scores` / `mart_ml_kpi_forecast` の主キー・非 NULL・Enum（26件）に加え、`churn_probability` の `[0.0, 1.0]` 範囲と非 NULL をカスタム SQL で強制検証 |
| **オフライン `pytest` 単体テスト（68件）** | [tests/](tests/)（全6ファイル） | `test_agent_ml_integration.py` (15), `test_generate_synthetic_game_data.py` (6), `test_ingest_jp_appstore_ranking.py` (8), `test_memory_and_attachments.py` (20), `test_react_liveops_agent.py` (12), `test_train_and_score_bqml.py` (7) で全 ML・Memory・Attachment・ReAct 安全護欄をオフライン検証 |

### 品質ゲート検証証跡 / Data Quality Gate Evidence

#### 異常データ検知時（`dbt test` による品質ゲート遮断 / Gate Failure on Dirty Data）
![dbt test failure catching invalid platform and negative payment](docs/images/dbt_test_fail.png)

#### データ修正・正常化後の全テスト合格（All Quality Checks Passed）
![dbt test passing after data remediation](docs/images/dbt_test_pass.png)

#### dbt データリネージ（End-to-End Lineage Graph）
![dbt lineage graph from raw seeds to analytics marts](docs/images/dbt_lineage.png)

---

## 6. 生成AI・BigQuery ML 連携・2層記憶ガバナンスと最小権限分離 / Generative AI, ML Integration, Dual-Layer Memory & Least-Privilege Isolation

### 6.1 PII 隔離と最小権限 IAM 境界 / Zero-PII Mart & Least-Privilege IAM

| プリンシパル / Principal | Raw Data Lake GCS Bucket | AI Workspace GCS Bucket | `raw_game_ops` | `raw_market` | `staging` *(含 BQML Models)* | `analytics_marts` *(含 `mart_ml_*`)* | プロジェクト / SA 権限 (Project & SA Roles) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`dbt-runner`** | `roles/storage.objectViewer` | **なし (Denied)** | `bigquery.dataEditor` | `bigquery.dataEditor` | `bigquery.dataEditor` | `bigquery.dataEditor` | `roles/bigquery.jobUser` + `roles/iam.workloadIdentityUser` *(GitHub OIDC WIF)* |
| **`ai-agent-reader`** | **なし (Denied)** | **`roles/storage.objectUser`** | **なし (Denied)** | **なし (Denied)** | **なし (Denied)** | `roles/bigquery.dataViewer` | `roles/bigquery.jobUser`, `roles/bigquery.readSessionUser` |

- **インフラ層での厳格隔離**: [main.tf](infra/terraform/main.tf) では、`ai-agent-reader` に対して BigQuery は `analytics_marts` のみの `dataViewer` を付与し、社内生データ（`raw_game_ops`）・外部生データ（`raw_market`）・中間ビュー/ML モデル本体（`staging`）および **Raw Data Lake GCS バケットへのアクセス権を完全に遮断（Denied）** しています。一方、AI 対話履歴と長期記憶を保存する専用の **AI Workspace GCS バケット**に対してのみ `roles/storage.objectUser` を付与し、データレイクとワークスペースを物理・IAM 両面で完全に分離しています。また静的 JSON 鍵は一切発行せず、ADC / Cloud Run 実行時 SA / GitHub OIDC WIF のみを使用します。
- **モデル層での PII 排除**: [mart_ai_player_churn_context.sql](dbt_project/models/marts/mart_ai_player_churn_context.sql) および `mart_ml_player_churn_scores` は `user_id`、`platform`、`country` 等のみを抽出し、`username` やメールアドレス・決済カード情報などの PII を一切含めません。

### 6.2 RAG / Text-to-SQL 向け設計と日英バイリンガルメタデータ / Metadata-Driven RAG & Text-to-SQL

- **構造化コンテキスト要約 (`ai_context_summary`)**: 累計 LTV（`lifetime_value_jpy`）、直近のステージ失敗情報（`last_failed_stage_id`）、未解決 CS チケットのカテゴリ・本文（`latest_open_ticket_message`）を `CONCAT` と `COALESCE` で非 NULL の自然言語サマリーへ結合し、RAG や LLM プロンプトへの直接注入を可能にしています。
- **決定論的離脱リスク分類 (`churn_risk_level`)**:
  - `High`: 未解決チケットあり（`open_ticket_count > 0`）**かつ**（ステージ失敗あり **または** 未解決チケット種別が `bug_report`）
  - `Medium`: 未解決チケットあり **または** ステージ失敗あり（`High` 以外）
  - `Low`: 上記以外
- **日英バイリンガル・データカタログ & 社内知識ベース**: [marts/schema.yml](dbt_project/models/marts/schema.yml) にて全 5 マートテーブル（`fct_daily_kpi_summary`、`mart_ai_player_churn_context`、`fct_jp_appstore_daily_ranking`、`mart_ml_player_churn_scores`、`mart_ml_kpi_forecast`）および全カラムへ `[JA]` / `[EN]` 双方の算出定義を記述しています。さらに [game_ops_benchmarks.md](ai_demo/knowledge_base/game_ops_benchmarks.md) および `internal_docs/*.md`（[VIP対応SOP](ai_demo/knowledge_base/internal_docs/cs_vip_retention_sop.md)、[過去限定ガチャ復盤](ai_demo/knowledge_base/internal_docs/event_postmortem_limited_gacha.md)、[来月ロードマップ](ai_demo/knowledge_base/internal_docs/liveops_roadmap_next_month.md)、[HITL自動知見ログ](ai_demo/knowledge_base/internal_docs/auto_insights_log.md)）を統合して根拠ある運営提言を生成します。

### 6.3 受控 ReAct 多段階エージェントと安全護欄 / Bounded ReAct Agent & Guardrails

**[JA]**  
[react_liveops_agent.py](ai_demo/react_liveops_agent.py)（[app.py](ai_demo/app.py) のデフォルト実行モード）は、無制限な自律ループによる暴走・情報漏洩・課金爆発を防ぐため、手動ツールオーケストレーションによる**厳格な受控 ReAct ループ**を実装しています。

**[EN]**  
[react_liveops_agent.py](ai_demo/react_liveops_agent.py) (default mode in [app.py](ai_demo/app.py)) implements a **bounded manual ReAct orchestration loop** with hard security, budget, retry, and wall-clock circuit breakers to guarantee safe enterprise operation:

1. **5つの受控ツール (`TOOL_DEFINITIONS`) / 5 Controlled Tools**:
   - `get_dbt_schema`: `analytics_marts`（ML マート 2 テーブル含む全 5 テーブル）の日英バイリンガル [schema.yml](dbt_project/models/marts/schema.yml) を取得。
   - `execute_readonly_bigquery`: [validate_read_only_sql()](ai_demo/text_to_sql_demo.py) で単一ステートメントの `SELECT` / `WITH`（`analytics_marts` 限定・`SELECT *` 禁止・`INFORMATION_SCHEMA` 禁止）を検証した上で実行。
   - `search_internal_knowledge`: 社内ベンチマーク・SOP・復盤・ロードマップ・HITL ログに加え、**`WorkspaceStore` の長期記憶（4カテゴリ）を統合してキーワードスコア検索**。
   - `get_jp_appstore_ranking`: 日本 App Store セールスランキング（Top 20, `genre=6014`, 1時間 TTL インメモリキャッシュ）を取得。
   - `check_platform_health`: [security_guardrails.py](ai_demo/security_guardrails.py) の `check_data_freshness()`（`fct_daily_kpi_summary` の鮮度・DAU 急落検知）および `check_bigquery_anomalies()`（24時間 `JOBS_BY_PROJECT` / 403 時は `JOBS_BY_USER` へフォールバック監視）を実行。
2. **`SecurityViolationError` 即時ハード遮断（LLM へ再注入しない） / Hard Halt without LLM Re-Entry**:
   - `DROP`、他データセット（`raw_game_ops` / `staging` 等）参照、クロスプロジェクト参照、または `SELECT *` が生成された瞬間、即座に `SecurityViolationError` を送出してループを強制停止します。**違反エラーを LLM へ返してプロンプト回避・再試行させることはありません。**
3. **厳格な予算・回数・時間の上限制御 / Cost, Query, Retry & Wall-Clock Bounds**:
   - **100 MB 累計課金上限（10 MB 未満で新規クエリ拒否）**: リクエスト単位の `AgentBudget` が各クエリの `total_bytes_billed` を減算し、`QueryJobConfig(maximum_bytes_billed=remaining_bytes)` を動的設定。残余予算が **10 MB 未満**になると SQL 実行を拒否します。
   - **最大 3 回 SQL 実行 & 最大 2 回 SQL エラー自己修復**: 1 リクエストあたり SQL 実行は最大 **3 回**（`MAX_SQL_QUERIES_PER_REQUEST = 3`）、BigQuery 構文・列名エラー発生時の LLM フィードバック自己修復は最大 **2 回**（`MAX_SQL_ERROR_RETRIES = 2`）に制限。
   - **最大 5 ステップ & 45 秒総実行上限（35 秒で新規ツール停止）**: ループ上限 5 ステップ、LLM 1 ステップ 20 秒タイムアウト（`LLM_TIMEOUT_SECONDS = 20.0`）、総経過時間 **45 秒**（`TOTAL_REQUEST_TIMEOUT_SECONDS = 45.0`）を設定し、**35 秒**（`TOOL_STOP_ELAPSED_SECONDS = 35.0`）到達後は新規ツール呼び出しを打ち切って `allow_tools=False` で最終回答を強制合成します。
4. **Gemini → DeepSeek 断点無損フォールバック & PII 脱敏 / Mid-Loop Checkpoint Fallback & PII Masking**:
   - プロバイダ非依存の `CanonicalToolTurn` 履歴を保持しているため、Gemini API（`google-genai`, デフォルト `gemini-3.8-flash`, 任意で最終統合用に `GEMINI_SYNTHESIS_MODEL` / `DEEPSEEK_SYNTHESIS_MODEL` を階層指定可能）が `503` / `429` / `504` / タイムアウトを起こしても、取得済み BigQuery 結果・SQL を破棄せず同一箇所から **DeepSeek（`deepseek-chat`）がシームレスに引き継ぎます**。
   - ユーザー質問・会話履歴・添付解析結果・BigQuery 結果・知識ベース文脈を LLM へ送信する直前に `mask_pii_data()` を必ず通過させ、メールアドレス（`[MASKED_EMAIL]`）・IPv4（`[MASKED_IP]`）・電話番号（`[MASKED_PHONE]`）を自動マスクします。

### 6.4 BigQuery ML × エージェント連携（予測と分析の分離） / BigQuery ML × Agent Integration

**[JA]**  
- **「予測は ML、解釈・施策統合は LLM」の厳格分離**: [react_liveops_agent.py](ai_demo/react_liveops_agent.py) のシステムプロンプトは、LLM が将来の DAU・売上予測や離脱確率を独自に推測することを禁止し、必ず `mart_ml_kpi_forecast` と `mart_ml_player_churn_scores` を `execute_readonly_bigquery` で取得した上で、`mart_ai_player_churn_context`（未解決 CS チケット）や `cs_vip_retention_sop.md`（補償上限・SLA）と結合するよう強制しています。
- **経営層向け平易表現ルール**: `driver_1_attribution` や `lower_bound_95` などの ML 専門用語をそのまま羅列せず、「結論の一言要約」→「主な離脱要因／通常変動の下限の解説」→「優先アクション」の順で直感的に回答します（[app.py](ai_demo/app.py) に ML 連携プリセット質問 2 種を搭載）。
- **日次巡検エージェントへの統合**: [daily_report_agent.py](ai_demo/daily_report_agent.py) の `fetch_ml_predictions()` が日次巡検時に ML 予測・下振れ異常・Critical/High 離脱ドライバーを取得して日報セクション 5 に反映します（ML テーブル未作成・障害時はレポート全体を落とさず安全にグレースフルデグレード）。

**[EN]**  
- **Prediction vs. Analysis Separation**: The ReAct prompt strictly forbids the LLM from guessing future KPI trends or fabricating churn probabilities; it must query `mart_ml_kpi_forecast` and `mart_ml_player_churn_scores` first, then join with `mart_ai_player_churn_context` and `cs_vip_retention_sop.md` in plain business language (two dedicated ML preset prompts are built into [app.py](ai_demo/app.py)).
- **Autonomous Daily Inspection Integration**: `fetch_ml_predictions()` in [daily_report_agent.py](ai_demo/daily_report_agent.py) incorporates 7-day forecasts, downside anomalies, and top churn drivers into Daily Report Section 5, degrading gracefully if ML marts are unavailable.

### 6.5 マルチモーダル対話・2層エージェント記憶ガバナンス / Multimodal Chat & Dual-Layer Agent Memory Governance

**[JA]**  
[app.py](ai_demo/app.py) は、単発 Q&A ツールから、マルチモーダル添付解析と永続ワークスペース記憶を備えた業務コンソールへと進化しています。

**[EN]**  
[app.py](ai_demo/app.py) provides a multi-turn operational workspace combining multimodal attachments with governed, dual-layer persistent memory:

1. **マルチモーダル `st.chat_input` & ゼロバイナリ永続化 ([attachment_parser.py](ai_demo/attachment_parser.py))**:
   - `st.chat_input(..., accept_file="multiple")` で **PNG / JPG / JPEG / WEBP / PDF / CSV / TXT / MD**（1ターン最大 **3ファイル**、1ファイル最大 **10 MB**）に対応。
   - **スマート抽出＋フォールバック**: PDF は最大 30 ページまでテキスト抽出し、抽出文字数が 40 文字未満のスキャン PDF と画像はインメモリ `bytes` を保持して Gemini（`Part.from_bytes`）へ直接送信。DeepSeek ルートやフォールバック時は生バイナリを安全にスキップし通知を付与します。CSV は先頭 50 行プレビュー、テキストは 12,000 文字制限を適用。
   - **PII 脱敏＆生バイナリ不保存**: ファイル名・抽出テキスト・要約すべてに `mask_pii_data()` を適用し、セッション保存時（`to_session_metadata()` / `WorkspaceStore`）は `binary_bytes` を完全除去して軽量なメタデータのみを JSON 保存します。
2. **GCS / ローカル自動切替の 2層永続ストア (`WorkspaceStore` in [memory_store.py](ai_demo/memory_store.py))**:
   - 環境変数 `AI_WORKSPACE_BUCKET` が設定されていれば **GCS バケット**（Cloud Run 本番）、未設定ならローカル `local_ai_workspace/` へ自動フォールバックします（パストラバーサル防止のため `actor_id` / `session_id` / `memory_id` を厳格バリデーション）。
   - **エピソード記憶（Session Store：`chat_sessions/<actor_id>/<session_id>.json`）**: 会話履歴の保存・読み込み・Markdown エクスポート・削除をサポート（直近 6 往復＝12 メッセージを ReAct に注入）。GCS 上ではライフサイクルルールにより **90 日後に自動削除**されます。
   - **意味記憶・手続き記憶（Memory Store：`memory_store/<actor_id>/<category>.json`）**: 4 カテゴリ（`definitions`, `preferences`, `workflows`, `insights`）で管理し、**GCS ライフサイクルで自動削除されない永続知識**として保持。システムプロンプトへ軽量インデックスを注入し、詳細は `search_internal_knowledge` でオンデマンド検索します。
3. **HITL 知識提煉とクロスカテゴリ `Replace & Supersede` 系統管理 ([memory_distiller.py](ai_demo/memory_distiller.py))**:
   - 主画面の「✨ 提炼本对话有价值知识」ボタンから `distill_session_memories()` を起動。一過性の日次数値（「昨日の売上が31万円」等）を除外し、`confidence >= 0.80`・証拠（`evidence`）必須・PII マスクの品質ゲートを通過した候補のみを抽出します。
   - **クロスカテゴリ閾値置換 (`Replace & Supersede`)**: コア定義や数値閾値（例：VIP の LTV 基準）が更新された場合、旧 `definitions` のみならず、旧閾値をハードコードしている既存の `workflows` / `insights` も Index から特定して更新候補を生成し、`supersedes_id` を付与します。
   - **編集可能な HITL 承認カード**: UI 上でタイトル・正文を編集して確認（「确认写入知识库」）した項目のみを `WorkspaceStore.upsert_memory()` へ書き込み、置換対象がある場合は旧エントリを自動アーカイブ（置換）し `superseded_title` の系統を記録します。

---

## 7. CI/CD 自動化・無鍵 WIF 日次巡検と HITL ナレッジ進化 / Automated CI/CD, Keyless WIF Daily Inspection & HITL Knowledge Evolution

### 7.1 Pull Request 品質・ガバナンス CI / PR Static Checks & AI SQL Review

1. **[.github/workflows/dbt_ci_and_ai_review.yml](.github/workflows/dbt_ci_and_ai_review.yml)**（`dbt_project/**` または `AGENTS.md` 変更時の PR で起動）:
   - **`dbt-validation`**: GCP 認証情報・課金ゼロの環境で `dbt parse` を実行し、SQL / Jinja 構文・スキーママクロ・DAG 依存関係・YAML テスト定義を検証。
   - **`gemini-sql-review`（AI SQL Governance Review）**: PR の `.sql` / `.yml` Diff を抽出し、[.github/scripts/ai_sql_reviewer.py](.github/scripts/ai_sql_reviewer.py)（DeepSeek / OpenAI SDK バックエンド）で [AGENTS.md](AGENTS.md) 準拠チェックを実行し、`gh pr comment` でレビュー結果を自動投稿。
2. **[.github/workflows/python_and_terraform_ci.yml](.github/workflows/python_and_terraform_ci.yml)**（`ai_demo/**`, `scripts/**`, `tests/**`, `infra/terraform/**` 変更時の PR および手動実行で起動）:
   - **`python-unit-tests`**: `python -m py_compile ai_demo/*.py scripts/*.py tests/*.py` による構文コンパイル検査 ＋ **`pytest -v tests/`**（**68 項目**のオフライン単体テスト）を実行。
   - **`terraform-static-check`**: `terraform fmt -check -diff`、`terraform init -backend=false`、`terraform validate` を実行。

#### AI による PR SQL ガバナンス自動レビュー結果 / Automated PR Review Preview
![Gemini AI SQL Review PR comment preview](docs/images/ai_pr_review.png)

### 7.2 無鍵 OIDC/WIF デュアルジョブ日次巡検と HITL ナレッジベース自動 PR / Keyless WIF Dual-Job Daily Inspection & HITL Knowledge Base PR

**[JA]**  
[.github/workflows/daily_liveops_report.yml](.github/workflows/daily_liveops_report.yml) は毎日 **09:00 JST**（`cron: '0 0 * * *'`）および `workflow_dispatch` で起動し、**静的 JSON 鍵を一切使わない GitHub OIDC / WIF 認証（`google-github-actions/auth@v2`）** と **デュアルジョブ最小権限分離** により自律的な日次市場取得・運営巡検（ML 予測統合）・知識ベース更新提案を実行します。

**[EN]**  
[.github/workflows/daily_liveops_report.yml](.github/workflows/daily_liveops_report.yml) runs daily at **09:00 JST** (`cron: '0 0 * * *'`) or on-demand via `workflow_dispatch`, implementing **keyless OIDC/WIF dual-job fault isolation** and **Human-in-the-Loop (HITL) Knowledge Base evolution**:

- **Job 1 (`ingest-and-transform-market`) — 書き込み権限 `dbt-runner` (`GCP_WRITER_SERVICE_ACCOUNT`)**:
  - `scripts/ingest_jp_appstore_ranking.py` で日本 App Store Top 20 セールスランキングを `raw_market.jp_appstore_daily_ranking$YYYYMMDD` へ冪等ロード。
  - [dbt_project/ci_profiles/profiles.yml](dbt_project/ci_profiles/profiles.yml) を用いて `dbt run --select +fct_jp_appstore_daily_ranking` および `dbt test --select fct_jp_appstore_daily_ranking` を実行。
- **Job 2 (`daily-liveops-report`) — 絶対只読 `ai-agent-reader` (`GCP_SERVICE_ACCOUNT`)**:
  - `needs: ingest-and-transform-market` かつ **`if: ${{ !cancelled() }}`** を設定。万一 Job 1 が失敗・タイムアウトしても巡検ジョブは停止せず、`MARKET_INGEST_STATUS` を検知してリアルタイム Apple RSS へ自動降格（履歴差分比較を安全にスキップ）した上で日次レポートを完走させます。
  - [daily_report_agent.py](ai_demo/daily_report_agent.py) が **鮮度ゲート（`CRITICAL` 時は LLM 分析を自動遮断）** → Step A（KPI・High リスク CS・市場ランキング・`fetch_ml_predictions()` による ML 予測＆異常検知取得）→ Step B（異常要因の自律深掘り SQL）→ Step C（日本語日報 `reports/daily_report_YYYY-MM-DD.md` 生成＆ 30 日保持 Artifact アーカイブ）→ Step D（**HITL ナレッジ提案**）を実行。
- **Append-Only HITL ナレッジベース自動 PR（`peter-evans/create-pull-request@v6`）**:
  - Step D では `confidence >= 0.80`、サンプル数／市場ベースライン存在ゲート、PII マスキングを通過した再現性の高い洞察のみを抽出し、**コア SOP を一切改変せず** [auto_insights_log.md](ai_demo/knowledge_base/internal_docs/auto_insights_log.md) 末尾への追記提案（`chore/kb-auto-insights` → `main` の Pull Request）を自動起票し、人間の承認後に知識ベースへ反映します。

---

## 8. ローカル再現・テストとセキュアな Cloud Run デプロイ / Local Reproduction, Testing & Secure Cloud Run Deployment

### 前提条件 / Prerequisites

- Terraform `>= 1.5.0`
- Google Cloud CLI (`gcloud`) および有効な GCP プロジェクト（ADC 認証利用、コード内への認証情報ハードコード禁止）
- Python `3.11+`、`dbt-bigquery`、`pytest`、`pyyaml` および [ai_demo/requirements.txt](ai_demo/requirements.txt)

### Step 1: GCP インフラ構築 (Terraform + GitHub WIF 設定)

```bash
# 1. ADC ログイン / Authenticate via Application Default Credentials
gcloud auth application-default login

# 2. 環境変数で対象 Project ID と（任意）GitHub リポジトリを指定
export TF_VAR_project_id="<YOUR_GCP_PROJECT_ID>"
# GitHub Actions WIF バインディング（dbt-runner への roles/iam.workloadIdentityUser 付与）を有効化する場合:
export TF_VAR_github_repository="<YOUR_OWNER>/<YOUR_REPO>"

# 3. 初期化・プラン確認・適用 / Initialize, preview, and apply infrastructure
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform plan
terraform -chdir=infra/terraform apply
```

> **Note (PowerShell)**: `$env:TF_VAR_project_id = "<YOUR_GCP_PROJECT_ID>"` および `$env:TF_VAR_github_repository = "<YOUR_OWNER>/<YOUR_REPO>"` を使用してください（`wif_pool_id` のデフォルト値は `github-pool` です）。`apply` 完了後、`terraform -chdir=infra/terraform output ai_workspace_bucket_name` で生成された AI Workspace バケット名を確認できます。

### Step 2: dbt プロファイル設定とオフライン構文検証 (`dbt parse`)

```bash
# 1. テンプレートからローカルプロファイルを作成（または CI 用の dbt_project/ci_profiles を直接参照）
cp dbt_project/profiles.yml.example dbt_project/profiles.yml

# 2. 環境変数を設定してオフライン構文・DAG 検証を実行
export GCP_PROJECT_ID="<YOUR_GCP_PROJECT_ID>"
dbt parse --project-dir dbt_project --profiles-dir dbt_project
```

### Step 3: 合成データ生成・ELT・BigQuery ML・品質テスト & オフライン単体テスト

```bash
# 1. Python 依存インストールとオフライン単体テスト（68件）＆構文チェックを実行
pip install -r ai_demo/requirements.txt pytest pyyaml
python -m py_compile ai_demo/*.py scripts/*.py tests/*.py
pytest -v tests/

# 2. (任意) 外部 App Store ランキングを手動で日次冪等ロード
python scripts/ingest_jp_appstore_ranking.py

# 3. Raw データの投入（A: 90日×1,500人合成データロード / B: 小規模デモ用 dbt seed のいずれか）
# Option A (BigQuery ML 学習推奨): 90日×1,500人のゼロPII合成データを raw_game_ops へ冪等ロード
python scripts/generate_synthetic_game_data.py --days 90 --users 1500 --mode bigquery --project-id "<YOUR_GCP_PROJECT_ID>"
# (ローカル CSV 出力を確認する場合: python scripts/generate_synthetic_game_data.py --mode local --output-dir tmp_synthetic_data)

# Option B (小規模サンプル検証): dbt seed で CSV を raw_game_ops へロード
# dbt seed --project-dir dbt_project --profiles-dir dbt_project

# 4. Staging (view) および Marts (table) を構築
dbt run --project-dir dbt_project --profiles-dir dbt_project

# 5. (任意) BigQuery ML パイプラインを実行（SQL プレビューのみは --dry-run）
python scripts/train_and_score_bqml.py --dry-run
python scripts/train_and_score_bqml.py --project-id "<YOUR_GCP_PROJECT_ID>"

# 6. データ品質ゲート（全132件: コアELT 105件 + ML予測テーブル＆確率境界 27件）を実行
# ※ BQML 未実行の場合は `--exclude source:analytics_marts_ml` でコア 105件を実行可能
dbt test --project-dir dbt_project --profiles-dir dbt_project

# 7. データカタログ・リネージドキュメントを生成してローカルプレビュー
dbt docs generate --project-dir dbt_project --profiles-dir dbt_project
dbt docs serve --project-dir dbt_project --profiles-dir dbt_project

# 8. (任意) ローカルでマルチモーダル AI ワークスペースを起動（AI_WORKSPACE_BUCKET 未設定時は local_ai_workspace/ へ保存）
streamlit run ai_demo/app.py
```

### Step 4: Cloud Run セキュアデプロイ（Secret Manager + AI Workspace Bucket + Scale-to-Zero） / Secure Cloud Run Deployment

**[JA]**  
[ai_demo/app.py](ai_demo/app.py)（マルチモーダル受控 ReAct エージェント ＋ 単発 Text-to-SQL ＋ `WorkspaceStore` 2層記憶 ＋ 100 MB 課金上限）は、ルート直下の [Dockerfile](Dockerfile) および [.dockerignore](.dockerignore) を用いて Google Cloud Run へデプロイできます。  
API キーは `--set-env-vars` の平文ではなく **Secret Manager（`--set-secrets`）** 経由で安全に注入し、実行時サービスアカウントには最小権限の `ai-agent-reader`（`analytics_marts` 読み取り ＋ `AI_WORKSPACE_BUCKET` 専用 `roles/storage.objectUser`、Raw Data Lake バケットへは完全遮断）、`--min-instances 0` によりアイドル時のコストをゼロに抑えます。

**[EN]**  
The Streamlit AI Analytics Console ([ai_demo/app.py](ai_demo/app.py)) deploys directly to Cloud Run via the root [Dockerfile](Dockerfile) and [.dockerignore](.dockerignore). API keys are mounted securely via **Secret Manager (`--set-secrets`)** rather than plaintext env vars, persistent chat sessions and memories target `<YOUR_AI_WORKSPACE_BUCKET>` via `AI_WORKSPACE_BUCKET`, runtime identity is locked to the least-privilege `ai-agent-reader` Service Account (`analytics_marts` read-only + AI Workspace bucket `objectUser`, zero access to Raw Data Lake), and `--min-instances 0` ensures scale-to-zero cost efficiency.

> **First-Time `--source .` Cloud Build Permission Tip**: 初回 `gcloud run deploy --source .` 実行時は、デフォルトの Compute Engine サービスアカウント（`<YOUR_PROJECT_NUMBER>-compute@developer.gserviceaccount.com`）に **`roles/cloudbuild.builds.builder`** および **`roles/serviceusage.serviceUsageConsumer`** が付与されている必要があります（必要に応じて事前付与してください）。

```bash
# 1. Cloud Run / Cloud Build / Artifact Registry / Secret Manager API を有効化
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  --project="<YOUR_GCP_PROJECT_ID>"

# 2. (初回のみ) --source . ビルド用にデフォルト Compute Engine SA へ権限付与
gcloud projects add-iam-policy-binding "<YOUR_GCP_PROJECT_ID>" \
  --member="serviceAccount:<YOUR_PROJECT_NUMBER>-compute@developer.gserviceaccount.com" \
  --role="roles/cloudbuild.builds.builder"

gcloud projects add-iam-policy-binding "<YOUR_GCP_PROJECT_ID>" \
  --member="serviceAccount:<YOUR_PROJECT_NUMBER>-compute@developer.gserviceaccount.com" \
  --role="roles/serviceusage.serviceUsageConsumer"

# 3. Secret Manager に LLM API キーを登録（標準入力または環境変数経由で登録し平文履歴を残さない）
printf "%s" "<YOUR_GEMINI_API_KEY>" | gcloud secrets create gemini-api-key \
  --data-file=- --replication-policy="automatic" --project="<YOUR_GCP_PROJECT_ID>"

printf "%s" "<YOUR_DEEPSEEK_API_KEY>" | gcloud secrets create deepseek-api-key \
  --data-file=- --replication-policy="automatic" --project="<YOUR_GCP_PROJECT_ID>"

# 4. ai-agent-reader に Secret 読み取り権限（roles/secretmanager.secretAccessor）を付与
for SECRET_NAME in gemini-api-key deepseek-api-key; do
  gcloud secrets add-iam-policy-binding "$SECRET_NAME" \
    --member="serviceAccount:ai-agent-reader@<YOUR_GCP_PROJECT_ID>.iam.gserviceaccount.com" \
    --role="roles/secretmanager.secretAccessor" \
    --project="<YOUR_GCP_PROJECT_ID>"
done

# 5. ソースからコンテナビルド＆Cloud Run デプロイ（Secret Manager + AI Workspace Bucket + 最小権限 SA + Scale-to-Zero）
gcloud run deploy chrono-quest-ai-demo \
  --source . \
  --region asia-northeast1 \
  --project "<YOUR_GCP_PROJECT_ID>" \
  --service-account "ai-agent-reader@<YOUR_GCP_PROJECT_ID>.iam.gserviceaccount.com" \
  --min-instances 0 \
  --allow-unauthenticated \
  --set-env-vars "GCP_PROJECT_ID=<YOUR_GCP_PROJECT_ID>,LLM_PROVIDER=gemini,AI_WORKSPACE_BUCKET=<YOUR_AI_WORKSPACE_BUCKET>" \
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest,DEEPSEEK_API_KEY=deepseek-api-key:latest"
```

---

## License & Governance

本リポジトリ内のすべてのコードおよび生成アセットは [AGENTS.md](AGENTS.md) に定義されたデータガバナンス・セキュリティ・プライバシー規約に準拠しています。
