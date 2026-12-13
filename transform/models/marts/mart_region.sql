select
    c.region,
    r.insee_code,
    count(*)                                                    as customers,
    round(100.0 * avg(c.is_churned::int), 2)                    as churn_rate_pct,
    round(sum(c.current_balance + c.savings_balance), 2)        as deposits,
    round(avg(c.monthly_income), 2)                             as avg_income,
    round(avg(c.avg_monthly_spend_3m) filter (where not c.is_churned), 2) as avg_monthly_spend,
    sum(c.n_loans)                                              as loans,
    round(100.0 * sum(c.has_loan_default::int) / nullif(sum((c.n_loans > 0)::int), 0), 2) as borrowers_in_default_pct
from {{ ref('mart_customer_360') }} c
left join {{ ref('regions') }} r on r.region_name = c.region
group by 1, 2
order by customers desc
