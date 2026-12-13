-- Courbes de millésime : taux de défaut cumulé par trimestre d'octroi et par ancienneté du prêt (mois).
with l as (
    select loan_id, 'T' || quarter(origination_date) || ' ' || year(origination_date) as vintage,
           date_trunc('quarter', origination_date) as vintage_start, origination_date, default_date
    from {{ ref('fct_loans') }}
),
mob as (select unnest(range(1, 21)) as months_on_book)
select
    l.vintage, l.vintage_start, mob.months_on_book,
    count(*)                                                                         as loans_observed,
    count(*) filter (where l.default_date is not null
                     and date_diff('month', l.origination_date, l.default_date) <= mob.months_on_book) as defaults,
    round(100.0 * count(*) filter (where l.default_date is not null
                     and date_diff('month', l.origination_date, l.default_date) <= mob.months_on_book) / count(*), 2) as cumulative_default_pct
from l cross join mob
-- on ne garde un point que si TOUS les prêts du trimestre ont atteint cette ancienneté (sinon la composition change)
where l.vintage_start + to_months(3 + mob.months_on_book) - interval 1 day <= date '{{ var("observation_end") }}'
group by all
having count(*) >= 20
order by 2, 3
