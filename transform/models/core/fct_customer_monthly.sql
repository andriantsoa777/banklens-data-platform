-- Grain : client × mois. Socle commun des marts analytiques et des variables d'attrition.
with months as (
    select distinct month_start, last_day(month_start) as month_end from {{ ref('dim_date') }}
    where month_start <= date '{{ var("observation_end") }}'
),
base as (
    select c.customer_id, m.month_start, m.month_end
    from {{ ref('dim_customer') }} c
    join months m
      on m.month_end >= c.signup_date
     and (c.churn_date is null or m.month_start <= c.churn_date)
),
card as (
    select customer_id, date_trunc('month', event_date)::date as month_start,
           count(*)                                              as n_card_tx,
           sum(amount)                                           as card_spend,
           avg((channel = 'ECOM')::int)                          as ecom_share,
           sum(is_foreign::int)                                  as n_foreign_tx,
           max(event_date)                                       as last_tx_date
    from {{ ref('fct_card_transactions') }}
    where status = 'APPROVED'
    group by 1, 2
),
led as (
    select a.customer_id, date_trunc('month', l.booking_date)::date as month_start,
           -sum(l.signed_amount) filter (where l.entry_type = 'FRAIS')                         as fees,
           -sum(l.signed_amount) filter (where l.entry_type = 'AGIOS')                         as agios,
           sum(l.signed_amount) filter (where l.entry_type in ('SALAIRE', 'PENSION_ALLOCATION')) as income_received
    from {{ ref('fct_ledger') }} l join {{ ref('dim_account') }} a using (account_id)
    group by 1, 2
),
bal as (
    select customer_id, date_trunc('month', date_day)::date as month_start,
           avg(balance) filter (where product_type = 'COURANT')                       as avg_current_balance,
           arg_max(balance, date_day) filter (where product_type = 'COURANT')         as eom_current_balance,
           count(*) filter (where product_type = 'COURANT' and balance < 0)           as days_negative,
           count(*) filter (where product_type = 'COURANT' and balance < -overdraft_limit) as days_over_limit
    from {{ ref('fct_daily_balance') }}
    group by 1, 2
),
sav as (
    select customer_id, month_start, sum(eom) as eom_savings_balance
    from (
        select customer_id, account_id, date_trunc('month', date_day)::date as month_start, arg_max(balance, date_day) as eom
        from {{ ref('fct_daily_balance') }} where product_type <> 'COURANT' group by 1, 2, 3
    ) group by 1, 2
),
crm as (
    select customer_id, date_trunc('month', interaction_date)::date as month_start,
           count(*)                                                        as n_interactions,
           count(*) filter (where interaction_type = 'RECLAMATION')        as n_complaints,
           count(*) filter (where not resolved)                            as n_unresolved,
           sum(satisfaction)                                               as satisfaction_sum,
           count(satisfaction)                                             as satisfaction_n,
           avg((channel in ('APP', 'EMAIL'))::int)                         as digital_share
    from {{ ref('fct_crm_interactions') }}
    group by 1, 2
)
select
    b.customer_id, b.month_start, b.month_end,
    coalesce(card.n_card_tx, 0)          as n_card_tx,
    coalesce(card.card_spend, 0)         as card_spend,
    card.ecom_share,
    coalesce(card.n_foreign_tx, 0)       as n_foreign_tx,
    card.last_tx_date,
    coalesce(led.fees, 0)                as fees,
    coalesce(led.agios, 0)               as agios,
    coalesce(led.income_received, 0)     as income_received,
    bal.avg_current_balance, bal.eom_current_balance,
    coalesce(bal.days_negative, 0)       as days_negative,
    coalesce(bal.days_over_limit, 0)     as days_over_limit,
    coalesce(sav.eom_savings_balance, 0) as eom_savings_balance,
    coalesce(crm.n_interactions, 0)      as n_interactions,
    coalesce(crm.n_complaints, 0)        as n_complaints,
    coalesce(crm.n_unresolved, 0)        as n_unresolved,
    coalesce(crm.satisfaction_sum, 0)    as satisfaction_sum,
    coalesce(crm.satisfaction_n, 0)      as satisfaction_n,
    crm.digital_share,
    coalesce(card.n_card_tx, 0) > 0      as is_active
from base b
left join card using (customer_id, month_start)
left join led using (customer_id, month_start)
left join bal using (customer_id, month_start)
left join sav using (customer_id, month_start)
left join crm using (customer_id, month_start)
