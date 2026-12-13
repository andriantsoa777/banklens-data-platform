-- Prêt avec statut de risque. Défaut = 3 échéances impayées consécutives (≈ 90 jours d'impayé, norme Bâle).
-- La date de défaut est l'échéance du 3e impayé ; la cible ML retient un horizon fixe pour éviter le biais de durée.
with inst as (
    select
        loan_id,
        count(*)                                                           as installments_due,
        count(*) filter (where not is_missed)                              as installments_paid,
        count(*) filter (where days_late > 0)                              as late_payments,
        max(consecutive_missed)                                            as max_consecutive_missed,
        min(due_date) filter (where consecutive_missed = 3)                as default_date,
        sum(amount_paid)                                                   as total_paid
    from {{ ref('fct_loan_installments') }}
    group by 1
),
rate as (select * from {{ ref('stg_euribor') }})
select
    l.*,
    r.euribor_3m_pct                                                       as euribor_at_origination,
    round(l.annual_rate_pct - r.euribor_3m_pct, 3)                         as spread_pct,
    round(l.monthly_payment / nullif(l.declared_income, 0), 4)             as debt_to_income,
    coalesce(i.installments_due, 0)                                        as installments_due,
    coalesce(i.installments_paid, 0)                                       as installments_paid,
    coalesce(i.late_payments, 0)                                           as late_payments,
    coalesce(i.max_consecutive_missed, 0)                                  as max_consecutive_missed,
    i.default_date,
    i.default_date is not null                                             as is_default,
    date_diff('month', l.origination_date, date '{{ var("observation_end") }}') as months_on_book,
    -- capital restant dû (tableau d'amortissement à mensualité constante)
    round(case when coalesce(i.installments_paid, 0) >= l.term_months then 0 else
        l.principal * (pow(1 + l.annual_rate_pct / 1200, l.term_months) - pow(1 + l.annual_rate_pct / 1200, coalesce(i.installments_paid, 0)))
                    / (pow(1 + l.annual_rate_pct / 1200, l.term_months) - 1) end, 2)  as outstanding_principal
from {{ ref('stg_loans') }} l
left join inst i using (loan_id)
left join rate r on r.month = date_trunc('month', l.origination_date)
