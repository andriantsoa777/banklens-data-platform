-- Où se concentre la fraude : taux par dimension (heure, canal, catégorie, pays).
with t as (
    select t.*, f.event_id is not null as is_fraud
    from {{ ref('fct_card_transactions') }} t
    left join {{ ref('fct_card_fraud_labels') }} f using (event_id)
)
select 'heure' as dimension, lpad(hour(event_ts)::varchar, 2, '0') || 'h' as value,
       count(*) as transactions, sum(is_fraud::int) as fraud_cases,
       round(100.0 * avg(is_fraud::int), 4) as fraud_rate_pct, round(sum(amount) filter (where is_fraud), 2) as fraud_amount
from t group by 1, 2
union all
select 'canal', channel, count(*), sum(is_fraud::int), round(100.0 * avg(is_fraud::int), 4), round(sum(amount) filter (where is_fraud), 2) from t group by 1, 2
union all
select 'categorie', category, count(*), sum(is_fraud::int), round(100.0 * avg(is_fraud::int), 4), round(sum(amount) filter (where is_fraud), 2) from t group by 1, 2
union all
select 'pays', case when is_foreign then 'Étranger' else 'France' end, count(*), sum(is_fraud::int), round(100.0 * avg(is_fraud::int), 4), round(sum(amount) filter (where is_fraud), 2) from t group by 1, 2
