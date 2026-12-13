-- Tableau de bord de direction, un mois par ligne. Le PNB est une estimation pédagogique :
-- frais + agios + commissions d'interchange (0,2 % des paiements) + marge d'intérêt sur crédits (taux client - Euribor).
with cm as (
    select month_start,
           count(*) filter (where is_active)                       as active_customers,
           sum(n_card_tx)                                          as card_transactions,
           sum(card_spend)                                         as card_volume,
           sum(fees)                                               as fee_income,
           sum(agios)                                              as overdraft_income,
           sum(greatest(eom_current_balance, 0)) + sum(eom_savings_balance) as deposits,
           -sum(least(eom_current_balance, 0))                     as overdraft_outstanding,
           sum(n_complaints)                                       as complaints
    from {{ ref('fct_customer_monthly') }}
    group by 1
),
cust as (
    select date_trunc('month', signup_date)::date as month_start, count(*) as new_customers
    from {{ ref('dim_customer') }} group by 1
),
churn as (
    select date_trunc('month', churn_date)::date as month_start, count(*) as churned_customers
    from {{ ref('dim_customer') }} where is_churned group by 1
),
base_cnt as (
    select month_start, count(*) as customers_in_book from {{ ref('fct_customer_monthly') }} group by 1
),
loans as (
    select d.month_start,
           sum(l.principal) filter (where date_trunc('month', l.origination_date) = d.month_start) as new_loan_volume,
           count(*) filter (where date_trunc('month', l.origination_date) = d.month_start)         as new_loans,
           sum(l.principal * (l.spread_pct / 100) / 12) filter (where l.origination_date <= last_day(d.month_start)
                and l.origination_date + to_months(l.term_months) > d.month_start
                and (l.default_date is null or l.default_date > d.month_start))                    as interest_margin
    from (select distinct month_start from {{ ref('dim_date') }} where month_start <= date '{{ var("observation_end") }}') d
    cross join {{ ref('fct_loans') }} l
    group by 1
),
fraud as (
    select date_trunc('month', t.event_date)::date as month_start, count(*) as fraud_cases, sum(t.amount) as fraud_losses
    from {{ ref('fct_card_fraud_labels') }} f join {{ ref('fct_card_transactions') }} t using (event_id)
    where t.status = 'APPROVED'
    group by 1
)
select
    cm.month_start,
    strftime(cm.month_start, '%Y-%m')                                       as year_month,
    b.customers_in_book,
    cm.active_customers,
    coalesce(cust.new_customers, 0)                                         as new_customers,
    coalesce(churn.churned_customers, 0)                                    as churned_customers,
    round(100.0 * coalesce(churn.churned_customers, 0) / b.customers_in_book, 3) as churn_rate_pct,
    cm.card_transactions,
    round(cm.card_volume, 2)                                                as card_volume,
    round(cm.card_volume / nullif(cm.card_transactions, 0), 2)              as avg_basket,
    round(cm.deposits, 2)                                                   as deposits,
    round(cm.overdraft_outstanding, 2)                                      as overdraft_outstanding,
    coalesce(loans.new_loans, 0)                                            as new_loans,
    round(coalesce(loans.new_loan_volume, 0), 2)                            as new_loan_volume,
    round(cm.fee_income, 2)                                                 as fee_income,
    round(cm.overdraft_income, 2)                                           as overdraft_income,
    round(cm.card_volume * 0.002, 2)                                        as interchange_income,
    round(coalesce(loans.interest_margin, 0), 2)                            as interest_margin,
    round(cm.fee_income + cm.overdraft_income + cm.card_volume * 0.002 + coalesce(loans.interest_margin, 0), 2) as net_banking_income,
    coalesce(fraud.fraud_cases, 0)                                          as fraud_cases,
    round(coalesce(fraud.fraud_losses, 0), 2)                               as fraud_losses,
    cm.complaints
from cm
join base_cnt b using (month_start)
left join cust using (month_start)
left join churn using (month_start)
left join loans using (month_start)
left join fraud using (month_start)
order by 1
