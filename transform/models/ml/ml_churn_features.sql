-- Photos mensuelles des clients actifs (fin de mois) : variables sur les mois écoulés, cible = départ dans
-- les 90 jours suivants. Une ligne par client × date de photo.
with m as (
    select * from {{ ref('fct_customer_monthly') }}
),
w as (
    select
        customer_id, month_start, month_end as snapshot_date,
        n_card_tx                                                          as n_tx_1m,
        sum(n_card_tx) over w3                                             as n_tx_3m,
        sum(n_card_tx) over w6                                             as n_tx_6m,
        card_spend                                                         as spend_1m,
        sum(card_spend) over w3                                            as spend_3m,
        sum(n_complaints) over w3                                          as complaints_3m,
        sum(n_unresolved) over w3                                          as unresolved_3m,
        sum(satisfaction_sum) over w3 / nullif(sum(satisfaction_n) over w3, 0) as avg_satisfaction_3m,
        sum(fees + agios) over w3                                          as fees_3m,
        sum(days_negative) over w3                                         as days_negative_3m,
        avg(eom_current_balance) over w3                                   as avg_balance_3m,
        eom_savings_balance,
        sum(income_received) over w3                                       as income_3m,
        avg(digital_share) over w6                                         as digital_share_6m,
        max(last_tx_date) over (partition by customer_id order by month_start rows unbounded preceding) as last_tx_date,
        count(*) over (partition by customer_id order by month_start rows unbounded preceding)          as months_observed
    from m
    window
        w3 as (partition by customer_id order by month_start rows between 2 preceding and current row),
        w6 as (partition by customer_id order by month_start rows between 5 preceding and current row)
),
prod as (
    select w.customer_id, w.snapshot_date, count(*) as n_products
    from w join {{ ref('dim_account') }} a
      on a.customer_id = w.customer_id and a.opened_at <= w.snapshot_date
     and (a.closed_at is null or a.closed_at > w.snapshot_date)
    group by 1, 2
)
select
    w.*,
    c.segment, c.age, c.monthly_income, c.acquisition_channel,
    date_diff('month', c.signup_date, w.snapshot_date)                     as tenure_months,
    coalesce(p.n_products, 0)                                              as n_products,
    w.n_tx_1m / nullif(w.n_tx_3m / 3.0, 0)                                 as activity_trend,
    coalesce(date_diff('day', w.last_tx_date, w.snapshot_date), 999)       as days_since_last_tx,
    coalesce(c.churn_date > w.snapshot_date
             and c.churn_date <= w.snapshot_date + {{ var('churn_horizon_days') }}, false) as churn_90d
from w
join {{ ref('dim_customer') }} c using (customer_id)
left join prod p using (customer_id, snapshot_date)
where w.months_observed >= 3
  and (c.churn_date is null or c.churn_date > w.snapshot_date)
  and w.snapshot_date <= date '{{ var("observation_end") }}' - {{ var('churn_horizon_days') }}
