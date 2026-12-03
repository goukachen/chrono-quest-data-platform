{{
    config(
        materialized = 'view',
    )
}}

with source as (
    select
        ticket_id,
        user_id,
        category,
        status,
        message,
        created_at_utc
    from {{ source('raw_game_ops', 'raw_cs_tickets') }}
),

standardized as (
    select
        trim(ticket_id) as ticket_id,
        trim(user_id) as user_id,
        lower(trim(category)) as ticket_category,
        lower(trim(status)) as ticket_status,
        trim(message) as ticket_message,
        datetime(created_at_utc, 'Asia/Tokyo') as created_at_jst
    from source
)

select
    ticket_id,
    user_id,
    ticket_category,
    ticket_status,
    ticket_message,
    created_at_jst
from standardized
