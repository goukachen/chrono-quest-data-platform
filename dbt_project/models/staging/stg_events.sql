{{
    config(
        materialized = 'view',
    )
}}

with source as (
    select
        event_id,
        user_id,
        event_type,
        stage_id,
        duration_sec,
        event_timestamp_utc
    from {{ source('raw_game_ops', 'raw_events') }}
),

deduplicated as (
    select
        trim(event_id) as event_id,
        trim(user_id) as user_id,
        trim(event_type) as event_type,
        nullif(trim(stage_id), '') as stage_id,
        cast(duration_sec as int64) as duration_sec,
        datetime(event_timestamp_utc, 'Asia/Tokyo') as event_timestamp_jst
    from source
    qualify row_number() over (
        partition by event_id
        order by event_timestamp_utc
    ) = 1
)

select
    event_id,
    user_id,
    event_type,
    stage_id,
    duration_sec,
    event_timestamp_jst
from deduplicated
