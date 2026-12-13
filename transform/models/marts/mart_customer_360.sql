-- Vue 360° : tout ce qu'un conseiller doit savoir d'un client, en une ligne.
with last3 as (
    select customer_id,
           avg(card_spend)                      as avg_monthly_spend,
           avg(n_card_tx)                       as avg_monthly_tx,
           avg(ecom_share)                      as ecom_share,
           sum(n_complaints)                    as complaints_3m,
           sum(fees + agios)                    as fees_3m,
           sum(days_negative)                   as days_negative_3m,
           avg(digital_share)                   as digital_share
    from {{ ref('fct_customer_monthly') }}
    where month_start > date '{{ var("observation_end") }}' - interval 3 month
    group by 1
),
bal as (
    select customer_id,
           sum(balance) filter (where product_type = 'COURANT')    as current_balance,
           sum(balance) filter (where product_type <> 'COURANT')   as savings_balance
    from (
        select customer_id, product_type, arg_max(balance, date_day) as balance
        from {{ ref('fct_daily_balance') }}
        group by customer_id, account_id, product_type
    )
    group by 1
),
top_cat as (
    select customer_id, arg_max(category, n) as top_category
    from (select customer_id, category, count(*) as n from {{ ref('fct_card_transactions') }}
          where status = 'APPROVED' group by 1, 2)
    group by 1
),
loans as (
    select customer_id, count(*) as n_loans, sum(outstanding_principal) as loans_outstanding, bool_or(is_default) as has_default
    from {{ ref('fct_loans') }} group by 1
),
sat as (
    select customer_id, round(avg(satisfaction), 2) as avg_satisfaction
    from {{ ref('fct_crm_interactions') }} group by 1
)
select
    c.customer_id, c.age, c.age_band, c.gender, c.region, c.segment, c.employment, c.monthly_income,
    c.signup_date, c.acquisition_channel, date_diff('month', c.signup_date, date '{{ var("observation_end") }}') as tenure_months,
    c.n_accounts, c.n_active_accounts, c.products, c.is_churned, c.churn_date, c.n_versions,
    round(coalesce(bal.current_balance, 0), 2)              as current_balance,
    round(coalesce(bal.savings_balance, 0), 2)              as savings_balance,
    round(coalesce(last3.avg_monthly_spend, 0), 2)          as avg_monthly_spend_3m,
    round(coalesce(last3.avg_monthly_tx, 0), 1)             as avg_monthly_tx_3m,
    round(last3.ecom_share, 3)                              as ecom_share_3m,
    coalesce(last3.complaints_3m, 0)                        as complaints_3m,
    round(coalesce(last3.fees_3m, 0), 2)                    as fees_3m,
    coalesce(last3.days_negative_3m, 0)                     as days_negative_3m,
    round(last3.digital_share, 2)                           as digital_share,
    top_cat.top_category,
    coalesce(loans.n_loans, 0)                              as n_loans,
    round(coalesce(loans.loans_outstanding, 0), 2)          as loans_outstanding,
    coalesce(loans.has_default, false)                      as has_loan_default,
    sat.avg_satisfaction,
    rfm.rfm_segment, rfm.recency_days, rfm.frequency_90d, round(rfm.monetary_90d, 2) as monetary_90d
from {{ ref('dim_customer') }} c
left join last3 using (customer_id)
left join bal using (customer_id)
left join top_cat using (customer_id)
left join loans using (customer_id)
left join sat using (customer_id)
left join {{ ref('mart_rfm') }} rfm using (customer_id)
