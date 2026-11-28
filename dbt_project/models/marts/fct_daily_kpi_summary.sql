{{
    config(
        materialized = 'table',
        partition_by = {
            'field': 'metric_date_jst',
            'data_type': 'date',
            'granularity': 'day',
        },
    )
}}

with user_daily as (
    select
        user_id,
        activity_date_jst,
        login_count,
        stage_clear_count,
        stage_fail_count,
        total_event_count,
        daily_revenue_jpy,
        cs_ticket_count
    from {{ ref('int_user_daily_summary') }}
),

daily_kpis as (
    select
        activity_date_jst as metric_date_jst,
        count(distinct case when total_event_count > 0 then user_id end) as dau,
        count(distinct case when daily_revenue_jpy > 0 then user_id end) as paying_users,
        cast(sum(daily_revenue_jpy) as numeric) as total_revenue_jpy,
        round(
            safe_divide(
                cast(sum(daily_revenue_jpy) as numeric),
                nullif(count(distinct case when daily_revenue_jpy > 0 then user_id end), 0)
            ),
            2
        ) as arppu_jpy,
        sum(login_count) as total_login_count,
        sum(stage_clear_count) as total_stage_clear_count,
        sum(stage_fail_count) as total_stage_fail_count,
        sum(cs_ticket_count) as total_cs_ticket_count
    from user_daily
    group by activity_date_jst
)

select
    metric_date_jst,
    dau,
    paying_users,
    total_revenue_jpy,
    arppu_jpy,
    total_login_count,
    total_stage_clear_count,
    total_stage_fail_count,
    total_cs_ticket_count
from daily_kpis
