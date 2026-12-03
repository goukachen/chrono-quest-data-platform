{{
    config(
        materialized = 'view',
    )
}}

with source as (
    select
        ranking_date_jst,
        rank,
        app_id,
        app_name,
        publisher,
        category,
        ingested_at_utc
    from {{ source('raw_market', 'jp_appstore_daily_ranking') }}
),

deduplicated as (
    select
        concat(cast(ranking_date_jst as string), '_', trim(app_id)) as ranking_record_id,
        cast(ranking_date_jst as date) as ranking_date_jst,
        cast(rank as int64) as rank,
        trim(app_id) as app_id,
        trim(app_name) as app_name,
        coalesce(nullif(trim(publisher), ''), 'Unknown') as publisher,
        coalesce(nullif(trim(category), ''), 'Games') as category,
        datetime(ingested_at_utc, 'Asia/Tokyo') as ingested_at_jst
    from source
    qualify row_number() over (
        partition by ranking_date_jst, trim(app_id)
        order by ingested_at_utc desc, rank asc
    ) = 1
)

select
    ranking_record_id,
    ranking_date_jst,
    rank,
    app_id,
    app_name,
    publisher,
    category,
    ingested_at_jst
from deduplicated
