# AGENTS.md - Chrono Quest 云原生 ELT 与 AI 数据治理底座

## 1. 项目背景与目标
本项目为跨平台手游《Chrono Quest》构建端到端云原生数据工程与生成式 AI（RAG / Text-to-SQL）数据底座。
- **核心技术栈**: Terraform (GCP), BigQuery, dbt-bigquery, Docker Compose, GitHub Actions
- **业务目标**: 清洗多源游戏埋点、支付流水与客服工单，实施自动化数据质量门禁（Data Quality Gate），并产出面向 BI 看板与 LLM 流失预警/客诉分析的语义宽表。

## 2. 目录结构规范
- `infra/terraform/`: 管理 GCP 基础设施（GCS Bucket、BigQuery 分层数据集、最小权限 IAM）。
- `dbt_project/seeds/`: 存放原始模拟数据（CSV）。
- `dbt_project/models/staging/`: 1:1 源表清洗层（前缀 `stg_`），仅做字段重命名、时区转换（统一转为 JST `Asia/Tokyo`）、测试账号过滤与货币汇率换算。
- `dbt_project/models/intermediate/`: 业务领域聚合层（前缀 `int_`），处理玩家日活、LTV 累计与多表粒度对齐。
- `dbt_project/models/marts/`: 最终交付层（前缀 `fct_` 面向 BI，`mart_ai_` 面向生成式 AI / RAG）。
- `dbt_project/tests/`: 自定义单测 SQL（如金额非负校验、时间逻辑校验）。

## 3. 强制数据治理规则 (Data Governance Rules)
1. **命名与 SQL 规范**:
   - 全部使用小写蛇形命名法（`snake_case`）；CTE 结构清晰，禁止使用 `SELECT *`（Staging 层源表引入除外）。
   - 时间戳字段统一命名为 `*_at_jst`（转换为 `DATETIME` 或 `TIMESTAMP` 的日本标准时间）。
2. **数据质量门禁 (dbt tests)**:
   - 每个 `schema.yml` 必须为所有主键配置 `unique` 和 `not_null` 测试。
   - 枚举字段（如 `platform`, `currency`, `ticket_category`）必须配置 `accepted_values` 测试。
3. **面向 AI/LLM 的元数据规范**:
   - 所有 `models/marts/` 下的模型与字段，必须在 `schema.yml` 中提供**日英双语 `description`**，明确定义业务计算口径（供 Text-to-SQL 和数据目录检索）。
4. **安全与合规 (Security & Privacy)**:
   - 禁止在代码中硬编码 GCP Project ID 或密钥 JSON，统一使用环境变量或 ADC（Application Default Credentials）。
   - `mart_ai_*` 表严禁暴露玩家真实邮箱或支付卡号等 PII（个人敏感信息），必须做脱敏或仅保留 `user_id`。