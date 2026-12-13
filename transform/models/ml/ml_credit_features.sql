-- Variables de risque de crédit observables AU MOMENT de la demande : profil client à la date d'octroi
-- (jointure SCD2), comportement bancaire des 90 jours précédents. Cible : défaut dans les N mois.
with l as (
    select * from {{ ref('fct_loans') }}
),
prof as (
    select l.loan_id, h.segment, h.region, h.birth_date, h.signup_date, h.acquisition_channel
    from l join {{ ref('dim_customer_history') }} h
      on h.customer_id = l.customer_id and l.origination_date between h.valid_from and h.valid_to
),
bal as (
    select l.loan_id,
           avg(b.balance)                                   as avg_balance_90d,
           min(b.balance)                                   as min_balance_90d,
           count(*) filter (where b.balance < 0)            as days_negative_90d
    from l join {{ ref('fct_daily_balance') }} b
      on b.customer_id = l.customer_id and b.product_type = 'COURANT'
     and b.date_day between l.origination_date - 90 and l.origination_date - 1
    group by 1
),
sav as (
    select l.loan_id, sum(b.balance) as savings_at_origination
    from l join {{ ref('fct_daily_balance') }} b
      on b.customer_id = l.customer_id and b.product_type <> 'COURANT' and b.date_day = l.origination_date - 1
    group by 1
),
led as (
    select l.loan_id,
           count(*) filter (where e.entry_type in ('SALAIRE', 'PENSION_ALLOCATION'))                  as n_income_90d,
           avg(e.signed_amount) filter (where e.entry_type in ('SALAIRE', 'PENSION_ALLOCATION'))      as avg_income_90d,
           stddev_samp(e.signed_amount) filter (where e.entry_type in ('SALAIRE', 'PENSION_ALLOCATION')) as std_income_90d,
           -coalesce(sum(e.signed_amount) filter (where e.entry_type = 'AGIOS'), 0)                 as agios_90d,
           -coalesce(sum(e.signed_amount) filter (where e.entry_type = 'CARTE'), 0)                 as card_spend_90d
    from l
    join {{ ref('dim_account') }} a on a.customer_id = l.customer_id
    join {{ ref('fct_ledger') }} e on e.account_id = a.account_id
     and e.booking_date between l.origination_date - 90 and l.origination_date - 1
    group by 1
),
crm as (
    select l.loan_id, count(*) filter (where i.interaction_type = 'RECLAMATION') as complaints_90d
    from l join {{ ref('fct_crm_interactions') }} i
      on i.customer_id = l.customer_id and i.interaction_date between l.origination_date - 90 and l.origination_date - 1
    group by 1
)
select
    l.loan_id, l.customer_id, l.origination_date, l.product, l.purpose, l.legacy_grade,
    l.principal::double                                                     as principal,
    l.term_months, l.annual_rate_pct, l.spread_pct,
    l.monthly_payment::double                                               as monthly_payment,
    l.declared_income::double                                               as declared_income,
    l.debt_to_income,
    l.employment_at_application                                             as employment,
    prof.segment, prof.region, prof.acquisition_channel,
    date_diff('year', prof.birth_date, l.origination_date)                  as age_at_origination,
    date_diff('month', prof.signup_date, l.origination_date)                as tenure_months,
    coalesce(bal.avg_balance_90d, 0)                                        as avg_balance_90d,
    coalesce(bal.min_balance_90d, 0)                                        as min_balance_90d,
    coalesce(bal.days_negative_90d, 0)                                      as days_negative_90d,
    coalesce(sav.savings_at_origination, 0)                                 as savings_at_origination,
    coalesce(led.n_income_90d, 0)                                           as n_income_90d,
    coalesce(led.std_income_90d / nullif(led.avg_income_90d, 0), 0)         as income_cv_90d,
    led.agios_90d,
    led.card_spend_90d / nullif(3 * l.declared_income, 0)                   as card_spend_to_income,
    coalesce(crm.complaints_90d, 0)                                         as complaints_90d,
    l.is_default,
    l.default_date,
    coalesce(l.default_date <= l.origination_date + to_months({{ var('credit_horizon_months') }}), false) as default_in_horizon,
    l.origination_date <= date '{{ var("observation_end") }}' - to_months({{ var('credit_horizon_months') }}) as is_observable,
    -- les variables comportementales exigent 90 jours d'historique de compte (données à partir de janvier 2025)
    l.origination_date >= date '2025-04-01'                                    as has_history
from l
left join prof using (loan_id)
left join bal using (loan_id)
left join sav using (loan_id)
left join led using (loan_id)
left join crm using (loan_id)
