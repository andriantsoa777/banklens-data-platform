-- État courant du client + statut de relation déduit des comptes (attrition = tous les comptes clôturés).
with cur as (
    select * from {{ ref('dim_customer_history') }} where is_current
),
acc as (
    select
        customer_id,
        count(*)                                              as n_accounts,
        count(*) filter (where status = 'ACTIF')              as n_active_accounts,
        max(closed_at)                                        as last_closed_at,
        list_sort(list_distinct(list(product_type)))          as products
    from {{ ref('dim_account') }}
    group by 1
)
select
    cur.customer_id, cur.email_hash, cur.birth_date, cur.gender, cur.region, cur.segment, cur.employment,
    cur.monthly_income, cur.signup_date, cur.acquisition_channel,
    date_diff('year', cur.birth_date, date '{{ var("observation_end") }}')           as age,
    case
        when date_diff('year', cur.birth_date, date '{{ var("observation_end") }}') < 30 then '18-29'
        when date_diff('year', cur.birth_date, date '{{ var("observation_end") }}') < 45 then '30-44'
        when date_diff('year', cur.birth_date, date '{{ var("observation_end") }}') < 60 then '45-59'
        else '60+'
    end                                                                              as age_band,
    acc.n_accounts, acc.n_active_accounts, acc.products,
    acc.n_active_accounts = 0                                                        as is_churned,
    case when acc.n_active_accounts = 0 then acc.last_closed_at end                  as churn_date,
    cur.version                                                                      as n_versions
from cur
join acc using (customer_id)
