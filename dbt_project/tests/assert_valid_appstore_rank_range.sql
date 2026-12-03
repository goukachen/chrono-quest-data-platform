-- Singular test: App Store Top 20 ranking entries must always stay within [1, 20].
select
    ranking_record_id,
    ranking_date_jst,
    rank
from {{ ref('fct_jp_appstore_daily_ranking') }}
where rank < 1 or rank > 20
