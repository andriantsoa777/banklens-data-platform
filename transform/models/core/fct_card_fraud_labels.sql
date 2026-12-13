-- Étiquettes de fraude (une ligne par transaction contestée pour fraude), avec le délai de connaissance.
select
    d.event_id,
    min(d.reported_at)                                         as fraud_reported_at,
    any_value(d.reason)                                        as fraud_reason,
    date_diff('day', any_value(t.event_ts), min(d.reported_at)) as label_delay_days
from {{ ref('stg_card_disputes') }} d
join {{ ref('fct_card_transactions') }} t using (event_id)
where d.is_fraud
group by 1
