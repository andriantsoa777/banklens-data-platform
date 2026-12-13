-- Variables de détection de fraude, calculées pour chaque autorisation avec UNIQUEMENT le passé de la carte
-- (fenêtres glissantes qui s'arrêtent avant l'événement) : pas de fuite d'information du futur.
with t as (
    select * from {{ ref('fct_card_transactions') }}
),
f as (
    select
        event_id, event_ts, event_date, customer_id, card_id, merchant_id, category, channel, status,
        amount::double                                                    as amount,
        hour(event_ts)                                                    as hour,
        isodow(event_ts)                                                  as dow,
        (hour(event_ts) < 6)::int                                         as is_night,
        is_foreign::int                                                   as is_foreign,
        coalesce(merchant_high_risk, false)::int                          as merchant_high_risk,
        (channel = 'ECOM')::int                                           as is_ecom,
        (channel = 'ATM')::int                                            as is_atm,
        count(*) over w1h - 1                                             as n_tx_1h,
        count(*) over w24h - 1                                            as n_tx_24h,
        coalesce(sum(amount) over w24h, 0) - amount                       as amount_prev_24h,
        sum(is_foreign::int) over w24h - is_foreign::int                  as n_foreign_prev_24h,
        avg(amount) over w90d                                             as avg_amount_90d,
        count(*) over w90d                                                as n_tx_90d,
        epoch(event_ts) - epoch(lag(event_ts) over (partition by card_id order by event_ts)) as secs_since_prev,
        (row_number() over (partition by card_id, merchant_id order by event_ts) = 1)::int as is_new_merchant,
        (row_number() over (partition by card_id, merchant_country order by event_ts) = 1)::int as is_new_country
    from t
    window
        w1h  as (partition by card_id order by event_ts range between interval 1 hour preceding and current row),
        w24h as (partition by card_id order by event_ts range between interval 24 hours preceding and current row),
        w90d as (partition by card_id order by event_ts range between interval 90 days preceding and interval 1 second preceding)
)
select
    f.*,
    ln(1 + f.amount)                                                      as log_amount,
    f.amount / nullif(f.avg_amount_90d, 0)                                as amount_ratio_90d,
    l.event_id is not null                                                as is_fraud,
    l.fraud_reported_at,
    f.event_date <= date '{{ var("observation_end") }}' - 30              as label_mature
from f
left join {{ ref('fct_card_fraud_labels') }} l using (event_id)
