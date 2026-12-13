-- Rétention par cohorte d'entrée : part des clients d'une cohorte encore actifs (≥ 1 paiement carte) N mois après.
with c as (
    select customer_id, date_trunc('month', signup_date)::date as cohort_month
    from {{ ref('dim_customer') }}
    where signup_date >= date '2025-01-01'
),
size as (select cohort_month, count(*) as cohort_size from c group by 1)
select
    c.cohort_month,
    strftime(c.cohort_month, '%Y-%m')                               as cohort,
    date_diff('month', c.cohort_month, m.month_start)               as months_since_signup,
    s.cohort_size,
    count(distinct m.customer_id) filter (where m.is_active)        as active_customers,
    round(100.0 * count(distinct m.customer_id) filter (where m.is_active) / s.cohort_size, 1) as retention_pct
from c
join {{ ref('fct_customer_monthly') }} m using (customer_id)
join size s using (cohort_month)
where m.month_start >= c.cohort_month
group by 1, 2, 3, 4
order by 1, 3
