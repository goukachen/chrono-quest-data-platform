{{
    config(
        materialized = 'view',
    )
}}

with source as (
    select
        payment_id,
        user_id,
        item_name,
        amount,
        currency,
        paid_at_utc
    from {{ source('raw_game_ops', 'raw_payments') }}
),

standardized as (
    select
        trim(payment_id) as payment_id,
        trim(user_id) as user_id,
        trim(item_name) as item_name,
        cast(amount as numeric) as original_amount,
        upper(trim(currency)) as currency,
        -- 1 USD = 150 JPY; anomalous non-positive amounts are filtered out in the WHERE clause.
        case
            when upper(trim(currency)) = 'USD' then cast(amount as numeric) * 150
            when upper(trim(currency)) = 'JPY' then cast(amount as numeric)
            else cast(null as numeric)
        end as amount_jpy,
        datetime(paid_at_utc, 'Asia/Tokyo') as paid_at_jst
    from source
    where cast(amount as numeric) > 0
)

select
    payment_id,
    user_id,
    item_name,
    original_amount,
    currency,
    amount_jpy,
    paid_at_jst
from standardized
