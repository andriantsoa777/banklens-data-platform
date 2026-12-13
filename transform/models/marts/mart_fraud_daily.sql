select
    t.event_date,
    count(*)                                                        as transactions,
    round(sum(t.amount), 2)                                         as volume,
    count(f.event_id)                                               as fraud_cases,
    round(coalesce(sum(t.amount) filter (where f.event_id is not null), 0), 2) as fraud_amount,
    count(f.event_id) filter (where t.channel = 'ECOM')             as fraud_ecom,
    count(f.event_id) filter (where t.is_foreign)                   as fraud_foreign
from {{ ref('fct_card_transactions') }} t
left join {{ ref('fct_card_fraud_labels') }} f using (event_id)
group by 1
order by 1
