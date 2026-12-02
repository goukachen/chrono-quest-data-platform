# Chrono Quest Cloud-Native ELT & AI Data Governance Platform

**クロスプラットフォームRPG『Chrono Quest』向け GCP クラウドネイティブ ELT・生成AI（RAG / Text-to-SQL）データガバナンス基盤**  
**Cloud-Native ELT & Generative AI (RAG / Text-to-SQL) Data Governance Platform on Google Cloud**

[![Terraform](https://img.shields.io/badge/IaC-Terraform_v1.5%2B-7B42BC?logo=terraform)](infra/terraform/)
[![Google Cloud](https://img.shields.io/badge/Cloud-GCP_%7C_BigQuery_%7C_GCS-4285F4?logo=googlecloud)](infra/terraform/main.tf)
[![dbt-bigquery](https://img.shields.io/badge/ELT-dbt--bigquery-FF694B?logo=dbt)](dbt_project/dbt_project.yml)
[![CI/CD](https://img.shields.io/badge/CI%2FCD-GitHub_Actions_%2B_Gemini_AI-2088FF?logo=githubactions)](.github/workflows/dbt_ci_and_ai_review.yml)

---

## 1. プロジェクト概要 / Project Overview

**[JA]**  
本リポジトリは、マルチプラットフォーム向けモバイルゲーム **『Chrono Quest』**（iOS / Android / PC）のゲーム内テレメトリログ・課金トランザクション・カスタマーサポート（CS）問い合わせデータを統合し、**BI可視化**および**生成AI（RAG / Text-to-SQL による離脱予兆検知・CS分析）**へ安全かつ低コストに供給するためのエンドツーエンド・データ基盤です。  
Terraform による最小権限 IAM とセキュアなストレージ構築から、dbt による 4 層データモデリング・自動データ品質ゲート（Data Quality Gate）、さらには GitHub Actions + Gemini API を用いた自動 SQL ガバナンスレビューまでを一貫してコード化しています。

**[EN]**  
This repository implements an end-to-end, cloud-native data platform for the cross-platform mobile game **Chrono Quest** (iOS / Android / PC). It unifies raw gameplay telemetry, multi-currency payment logs, and customer support tickets into governed BigQuery datasets serving both **BI dashboards** and **Generative AI workloads (RAG / Text-to-SQL churn prediction & support analysis)**.  
From least-privilege Terraform IaC and 4-layer dbt modeling with automated Data Quality Gates to Gemini-powered CI/CD SQL code reviews, every governance rule in `AGENTS.md` is enforced as code.

### 技術スタック / Tech Stack

| 領域 / Domain | 採用技術 / Technology | 主な役割 / Role in This Platform |
| :--- | :--- | :--- |
| **Infrastructure as Code** | Terraform (`hashicorp/google ~> 7.0`) | GCS・BigQuery 3層データセット・最小権限 Service Account の宣言的構築 |
| **Data Lake & DWH** | Google Cloud Storage / BigQuery (`asia-northeast1`) | バージョニング対応 Raw バケットとパーティション/クラスタ化 DWH |
| **Transformation & Quality** | `dbt-bigquery` | 4層モデリング、カスタムスキーマ制御、55項目の自動品質テスト、日英メタデータ管理 |
| **CI/CD & AI Governance** | GitHub Actions / Gemini API (`google-genai`) | オフライン `dbt parse` 静的検証と `AGENTS.md` 準拠の自動 AI SQL レビュー |

---

## 2. システム全体アーキテクチャ / End-to-End System Architecture

```mermaid
flowchart LR
    subgraph IAC["1. IaC & 最小権限 IAM (Terraform)"]
        SA_DBT["Service Account: dbt-runner (RW 3 Datasets / GCS Read)"]
        SA_AI["Service Account: ai-agent-reader (RO analytics_marts Only)"]
    end

    subgraph GCS["2. GCS Raw Data Lake (asia-northeast1)"]
        BUCKET["Raw Bucket (Versioning + UBLA + PAP + Soft Delete 7d + CSEK Restricted)"]
    end

    subgraph BQ["3. BigQuery & dbt ガバナンス層 (asia-northeast1)"]
        RAW["raw_game_ops (Seed / Raw Layer)"]
        STG["staging (View: JST統一・重複排除・為替換算)"]
        INT["intermediate (Ephemeral CTE: 日次ユーザー集計)"]
        MARTS["analytics_marts (Table: BI KPI & PII隔離 AI ワイドテーブル)"]
        DQ["Data Quality Gate (55 dbt Tests: unique / not_null / accepted_values / positive_amount)"]
    end

    subgraph CONSUME["4. データ活用 & CI/CD ガバナンス"]
        BI["BI Dashboard (fct_daily_kpi_summary)"]
        LLM["LLM / RAG Agent (mart_ai_player_churn_context)"]
        CICD["GitHub Actions (dbt parse + Gemini AI SQL Review via AGENTS.md)"]
    end

    BUCKET -->|"ELT Load"| RAW
    SA_DBT -->|"dataEditor + jobUser"| RAW
    RAW --> STG
    STG --> INT
    INT --> MARTS
    STG --> MARTS
    STG -.->|"Quality Gate"| DQ
    MARTS -.->|"Quality Gate"| DQ
    MARTS --> BI
    SA_AI -->|"dataViewer (analytics_marts のみ) + readSessionUser"| MARTS
    MARTS --> LLM
    CICD -.->|"PR Static Check & AI Review"| BQ
```

---

## 3. リポジトリ構成 / Repository Structure

```text
chrono-quest-data-platform/
├── AGENTS.md                                      # プロジェクト横断のデータガバナンス・セキュリティ規約
├── README.md                                      # 本ドキュメント（日英バイリンガル技術解説）
├── .gitignore                                     # Terraform state / 鍵JSON / dbt target 除外設定
├── infra/
│   └── terraform/
│       ├── versions.tf                            # Terraform (>=1.5) & Google Provider (~>7.0) 設定
│       ├── variables.tf                           # 変数定義・バリデーション（project_id ハードコード禁止）
│       ├── main.tf                                # GCSバケット・BQ 3データセット・最小権限 IAM 構築
│       └── outputs.tf                             # バケット名・データセットID・SAメール出力
├── dbt_project/
│   ├── dbt_project.yml                            # 階層別マテリアライズ設定 & Seed 明示的型定義
│   ├── profiles.yml.example                       # ADC (OAuth) / SA権限借用テンプレート
│   ├── macros/
│   │   └── generate_schema_name.sql               # +schema 指定時のデータセット名プレフィックス抑制マクロ
│   ├── seeds/
│   │   ├── raw_users.csv                          # ユーザーマスタ（テストアカウント・異常プラットフォーム含む）
│   │   ├── raw_events.csv                         # ゲーム内イベントログ（重複イベント含む）
│   │   ├── raw_payments.csv                       # 課金ログ（JPY/USD混在・負金額異常レコード含む）
│   │   └── raw_cs_tickets.csv                     # カスタマーサポート問い合わせログ
│   ├── models/
│   │   ├── staging/
│   │   │   ├── stg_users.sql                      # テストアカウント除外・JST変換
│   │   │   ├── stg_events.sql                     # QUALIFY ROW_NUMBER() 重複排除・JST変換
│   │   │   ├── stg_payments.sql                   # 1 USD = 150 JPY 換算・JST変換
│   │   │   ├── stg_cs_tickets.sql                 # カテゴリ/ステータス正規化・JST変換
│   │   │   └── schema.yml                         # Staging 層主キー・Enum 品質テスト定義
│   │   ├── intermediate/
│   │   │   └── int_user_daily_summary.sql         # Ephemeral 事前集計CTE（Fan-out 防止）
│   │   └── marts/
│   │       ├── fct_daily_kpi_summary.sql          # BI向け日次KPIテーブル（Partitioned）
│   │       ├── mart_ai_player_churn_context.sql   # AI/RAG向け離脱予兆ワイドテーブル（Clustered・PII除外）
│   │       └── schema.yml                         # Marts 層日英バイリンガルメタデータ & テスト定義
│   └── tests/
│       └── assert_positive_payment_amount.sql     # 課金額正値検証カスタムテスト（amount_jpy > 0）
├── .github/
│   ├── scripts/
│   │   └── ai_sql_reviewer.py                     # Gemini API (`google-genai`) を用いた SQL 審査スクリプト
│   └── workflows/
│       └── dbt_ci_and_ai_review.yml               # PR トリガーの dbt parse + Gemini レビューワークフロー
└── docs/
    └── images/                                    # テスト実行証跡・リネージ・AI PR レビュー画像
```

---

## 4. 4層データアーキテクチャと BigQuery コスト最適化 / Four-Layer Data Architecture & BigQuery Cost Optimization

### 4.1 データセットルーティングと責務分離 / Layered Modeling & Schema Routing

dbt のデフォルト挙動では `target.schema` と `+schema` が連結（例：`raw_game_ops_staging`）されてしまいます。本プロジェクトでは [generate_schema_name.sql](dbt_project/macros/generate_schema_name.sql) をオーバーライドし、Terraform が構築した 3 つの BigQuery データセットへ厳密にルーティングしています。

| 層 / Layer | BigQuery Dataset | Materialization | 含まれるアセット / Models & Seeds | 主な責務 / Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| **1. Raw** | `raw_game_ops` | `seed` (table) | `raw_users`, `raw_events`, `raw_payments`, `raw_cs_tickets` | ソースデータの忠実な取り込み（`dbt_project.yml` で `+column_types` を明示指定） |
| **2. Staging** | `staging` | `view` | `stg_users`, `stg_events`, `stg_payments`, `stg_cs_tickets` | 1:1 クレンジング（JST `Asia/Tokyo` 統一、テストユーザー除外、重複排除、為替換算） |
| **3. Intermediate** | *(物理テーブルなし)* | `ephemeral` | `int_user_daily_summary` | `(user_id, activity_date_jst)` 粒度の業務中間集計（CTE 展開によりストレージ費用ゼロ） |
| **4. Marts** | `analytics_marts` | `table` | `fct_daily_kpi_summary`, `mart_ai_player_churn_context` | BI ダッシュボードおよび生成AI・RAG 向けの最終配信マート |

### 4.2 BigQuery クエリ・ストレージコスト最適化 / Cost & Performance Optimizations

- **明示的カラムプルーニング（`SELECT *` 禁止）**: `AGENTS.md` の規約により全モデルで必要列のみを明示指定し、列指向ストレージである BigQuery のスキャンバイト数を最小化しています。
- **Ephemeral 事前集計 & Fan-out 防止**: [int_user_daily_summary.sql](dbt_project/models/intermediate/int_user_daily_summary.sql) では、`WHERE EXISTS` による非テストユーザーの早期フィルタリングと、イベント・課金・CS の事前 `GROUP BY`（Early Aggregation）を実施した上で結合し、多対多結合によるメトリクス重複計上と計算コスト増大を防止しています。
- **物理パーティショニングとクラスタリング**:
  - [fct_daily_kpi_summary.sql](dbt_project/models/marts/fct_daily_kpi_summary.sql): `metric_date_jst`（日次 `DATE`）で **Partitioning** を設定し、期間指定 BI クエリのスキャン量を削減。
  - [mart_ai_player_churn_context.sql](dbt_project/models/marts/mart_ai_player_churn_context.sql): `['churn_risk_level', 'platform']` で **Clustering** を設定し、高リスクプレイヤー抽出やプラットフォーム別 RAG 検索を高速化。
- **東京リージョン統一 & GCS ライフサイクル管理**: GCS バケットと BigQuery データセットを同一リージョン（`asia-northeast1`）に配置してリージョン間転送コストをゼロ化。さらに GCS のオブジェクトバージョニング有効化に伴う課金肥大化を防ぐため、旧バージョンは「新しいバージョンが 3 世代以上存在し、かつ 30 日経過後」に自動削除し、未完了マルチパートアップロードも 7 日で自動中断します。

---

## 5. データ品質ゲート（Data Quality Gate） / Automated Data Quality Gate

**[JA]**  
本基盤では、本番マートへ汚染データを流さないために **計 55 件の dbt テスト**（汎用列テスト 54 件 + カスタム SQL テスト 1 件）を品質ゲートとして実装しています。意図的に混入させたテスト用異常データ（未対応プラットフォーム `Switch` およびマイナス課金 `-1200 JPY`）が `dbt test` によって確実に検知・遮断されることを検証しています。

**[EN]**  
To prevent corrupted records from propagating into BI and AI marts, the pipeline enforces **55 automated dbt tests** (54 generic schema tests + 1 singular business-rule SQL test). Intentional data anomalies seeded in raw files (unsupported platform `Switch` and negative payment `-1200 JPY`) are automatically caught before promotion, while duplicate telemetry (`E1003`), QA test accounts (`U004`), and mixed currencies (`USD` → `JPY`) are sanitized upstream.

| 品質チェック項目 / Quality Check | 実装場所 / Implementation | 検証内容と結果 / Target & Behavior |
| :--- | :--- | :--- |
| **テストアカウント除外** | [stg_users.sql](dbt_project/models/staging/stg_users.sql) | `is_test_account = true`（`U004`）を除外し、Intermediate 層でも `EXISTS` で紐づくイベント（`E1006`）を排除 |
| **重複テレメトリ排除** | [stg_events.sql](dbt_project/models/staging/stg_events.sql) | `QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY event_timestamp_utc) = 1` により重複 `E1003` を 1 件へ集約 |
| **主キー一意性・非NULL検証** | `staging/schema.yml`, `marts/schema.yml` | 全モデルの主キーに `unique` + `not_null` を適用 |
| **Enum 許可値ゲート** | [staging/schema.yml](dbt_project/models/staging/schema.yml) | `stg_users.platform` の `accepted_values: ['iOS', 'Android', 'PC']` により `U005`（`Switch`）を検知・遮断 |
| **決済金額正値カスタムテスト** | [assert_positive_payment_amount.sql](dbt_project/tests/assert_positive_payment_amount.sql) | `stg_payments.amount_jpy <= 0` を検証し、`P5004`（`-1200 JPY`）を検知・遮断 |

### 品質ゲート検証証跡 / Data Quality Gate Evidence

#### 異常データ検知時（`dbt test` による品質ゲート遮断 / Gate Failure on Dirty Data）
![dbt test failure catching invalid platform and negative payment](docs/images/dbt_test_fail.png)

#### データ修正・正常化後の全テスト合格（All Quality Checks Passed）
![dbt test passing after data remediation](docs/images/dbt_test_pass.png)

#### dbt データリネージ（End-to-End Lineage Graph）
![dbt lineage graph from raw seeds to analytics marts](docs/images/dbt_lineage.png)

---

## 6. 生成AI・RAG 向けメタデータと PII 隔離設計 / Generative AI Metadata & PII Isolation

### 6.1 PII 隔離と最小権限 IAM 境界 / Zero-PII Mart & Least-Privilege IAM

| プリンシパル / Principal | GCS 権限 | `raw_game_ops` | `staging` | `analytics_marts` | プロジェクト権限 / Project Roles |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`dbt-runner`** | `roles/storage.objectViewer` | `bigquery.dataEditor` | `bigquery.dataEditor` | `bigquery.dataEditor` | `roles/bigquery.jobUser` |
| **`ai-agent-reader`** | **なし (Denied)** | **なし (Denied)** | **なし (Denied)** | `roles/bigquery.dataViewer` | `roles/bigquery.jobUser`, `roles/bigquery.readSessionUser` |

- **インフラ層での厳格隔離**: [main.tf](infra/terraform/main.tf) では、`ai-agent-reader` に対して `analytics_marts` のみの `dataViewer` を付与し、生データ層（`raw_game_ops`）や中間層（`staging`）へのアクセス権を完全に遮断しています。また静的 JSON 鍵は一切発行せず、ADC / Workload Identity / Service Account Impersonation を前提としています。
- **モデル層での PII 排除**: [mart_ai_player_churn_context.sql](dbt_project/models/marts/mart_ai_player_churn_context.sql) は `stg_users` から `user_id`、`platform`、`country`、`created_at_jst` のみを抽出し、`username` やメールアドレス・決済カード情報などの PII を一切含めません。

### 6.2 RAG / Text-to-SQL 向け設計と日英バイリンガルメタデータ

- **構造化コンテキスト要約 (`ai_context_summary`)**: 累計 LTV（`lifetime_value_jpy`）、直近のステージ失敗情報（`last_failed_stage_id`）、未解決 CS チケットのカテゴリ・本文（`latest_open_ticket_message`）を `CONCAT` と `COALESCE` で非 NULL の自然言語サマリーへ結合し、ベクトル検索（RAG）や LLM プロンプトへの直接注入を可能にしています。
- **決定論的離脱リスク分類 (`churn_risk_level`)**:
  - `High`: 未解決チケットあり（`open_ticket_count > 0`）**かつ**（ステージ失敗あり **または** 未解決チケット種別が `bug_report`）
  - `Medium`: 未解決チケットあり **または** ステージ失敗あり（`High` 以外）
  - `Low`: 上記以外
- **日英バイリンガル・データカタログ定義**: [marts/schema.yml](dbt_project/models/marts/schema.yml) にて全テーブル・全カラムへ `[JA]` / `[EN]` 双方の算出定義とビジネスロジックを記述し、Text-to-SQL エージェントの SQL 生成精度を高めています。

---

## 7. CI/CD 自動化と Gemini AI SQL レビュー / Automated CI/CD & Gemini AI SQL Review

**[JA]**  
`main` ブランチへの Pull Request 作成時（`dbt_project/**` または `AGENTS.md` の変更時）に、[.github/workflows/dbt_ci_and_ai_review.yml](.github/workflows/dbt_ci_and_ai_review.yml) が 2 段階の自動ガバナンスチェックを実行します。

1. **`dbt-validation` (Static Check)**: GCP 認証情報や課金を一切発生させず、`dbt parse` により SQL / Jinja 構文、マクロ、DAG 依存関係および YAML スキーマ定義をオフラインで検証します。
2. **`gemini-sql-review` (AI Architecture Review)**: PR の `.sql` / `.yml` Diff を抽出し、プロジェクトのガバナンス憲法である [AGENTS.md](AGENTS.md) と共に Gemini API（`google-genai` SDK）へ渡して自動コードレビューを実行し、結果を `gh pr comment` で PR スレッドへ自動投稿します。

**[EN]**  
Whenever a Pull Request targeting `main` modifies `dbt_project/**` or `AGENTS.md`, [.github/workflows/dbt_ci_and_ai_review.yml](.github/workflows/dbt_ci_and_ai_review.yml) runs a two-stage automated governance pipeline:

1. **`dbt-validation`**: Executes credential-free offline `dbt parse` to validate Jinja, SQL references, custom schema macros, and YAML test definitions at zero BigQuery cost.
2. **`gemini-sql-review`**: Extracts SQL/YAML Git diffs, evaluates compliance against [AGENTS.md](AGENTS.md) (e.g., no `SELECT *`, `*_at_jst` naming, PII exclusion, bilingual mart metadata) via the `google-genai` SDK, and posts actionable review comments directly onto the PR.

#### Gemini AI による PR 自動レビュー結果 / Gemini AI Automated PR Review
![Gemini AI SQL Review PR comment preview](docs/images/ai_pr_review.png)

---

## 8. ローカル再現・デプロイ手順 / Local Reproduction & Deployment Guide

### 前提条件 / Prerequisites

- Terraform `>= 1.5.0`
- Google Cloud CLI (`gcloud`) および有効な GCP プロジェクト（ADC 認証利用、コード内への認証情報ハードコード禁止）
- Python `3.11+` および `dbt-bigquery`

### Step 1: GCP インフラ構築 (Terraform)

```bash
# 1. ADC ログイン / Authenticate via Application Default Credentials
gcloud auth application-default login

# 2. 環境変数で対象 Project ID を指定 / Set target GCP Project ID via env var
export TF_VAR_project_id="<YOUR_GCP_PROJECT_ID>"

# 3. 初期化・プラン確認・適用 / Initialize, preview, and apply infrastructure
terraform -chdir=infra/terraform init
terraform -chdir=infra/terraform plan
terraform -chdir=infra/terraform apply
```

> **Note (PowerShell)**: `$env:TF_VAR_project_id = "<YOUR_GCP_PROJECT_ID>"` を使用してください。

### Step 2: dbt プロファイル設定とオフライン構文検証 (`dbt parse`)

```bash
# 1. テンプレートからローカルプロファイルを作成（または ~/.dbt/profiles.yml に配置）
cp dbt_project/profiles.yml.example dbt_project/profiles.yml

# 2. 環境変数を設定してオフライン構文・DAG 検証を実行
export GCP_PROJECT_ID="<YOUR_GCP_PROJECT_ID>"
dbt parse --project-dir dbt_project --profiles-dir dbt_project
```

### Step 3: ELT パイプライン実行とデータ品質テスト (`seed` → `run` → `test`)

```bash
# 1. Raw Seed データを BigQuery (raw_game_ops) へロード
dbt seed --project-dir dbt_project --profiles-dir dbt_project

# 2. Staging (view) および Marts (table) を構築
dbt run --project-dir dbt_project --profiles-dir dbt_project

# 3. データ品質ゲートを実行（サンプルデータの異常値 Switch と -1200 JPY が検知されます）
dbt test --project-dir dbt_project --profiles-dir dbt_project

# 4. データカタログ・リネージドキュメントを生成してローカルプレビュー
dbt docs generate --project-dir dbt_project --profiles-dir dbt_project
dbt docs serve --project-dir dbt_project --profiles-dir dbt_project
```

### Step 4: Cloud Run デプロイ（Streamlit Text-to-SQL デモ） / Cloud Run Deployment

**[JA]**  
`ai_demo/app.py`（dbt メタデータ駆動・100MB 課金上限・Read-Only ガードレール付き Text-to-SQL デモ）は、ルート直下の [Dockerfile](Dockerfile) および [.dockerignore](.dockerignore) を用いて Google Cloud Run へワンコマンドでデプロイできます。  
実行時の認証には Terraform で構築済みの最小権限サービスアカウント（`ai-agent-reader`：`analytics_marts` のみ読み取り可能・静的鍵 JSON 不使用）を `--service-account` で割り当て、`--min-instances 0` によりアイドル時のコストをゼロに抑えます。

**[EN]**  
The Streamlit Text-to-SQL demo ([ai_demo/app.py](ai_demo/app.py)) can be deployed directly to Google Cloud Run using the root [Dockerfile](Dockerfile) and [.dockerignore](.dockerignore). It attaches the least-privilege `ai-agent-reader` Service Account (`analytics_marts` read-only, keyless ADC) via `--service-account` and uses `--min-instances 0` to scale to zero when idle.

```bash
# 1. Cloud Run / Cloud Build / Artifact Registry API を有効化
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  --project="<YOUR_GCP_PROJECT_ID>"

# 2. ソースからコンテナビルド＆Cloud Run デプロイ（最小権限 SA + Scale-to-Zero）
gcloud run deploy chrono-quest-ai-demo \
  --source . \
  --region asia-northeast1 \
  --project "<YOUR_GCP_PROJECT_ID>" \
  --service-account "ai-agent-reader@<YOUR_GCP_PROJECT_ID>.iam.gserviceaccount.com" \
  --min-instances 0 \
  --allow-unauthenticated \
  --set-env-vars "GCP_PROJECT_ID=<YOUR_GCP_PROJECT_ID>,LLM_PROVIDER=gemini,GEMINI_API_KEY=<YOUR_GEMINI_API_KEY>,DEEPSEEK_API_KEY=<YOUR_DEEPSEEK_API_KEY>"
```

> **Security Tip**: 本番運用では API キーを `--set-env-vars` の平文で渡す代わりに、Secret Manager と `--set-secrets` を利用してください。

---

## License & Governance

本リポジトリ内のすべてのコードおよび生成アセットは [AGENTS.md](AGENTS.md) に定義されたデータガバナンス・セキュリティ・プライバシー規約に準拠しています。
