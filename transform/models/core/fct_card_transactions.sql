{{ config(materialized='incremental', unique_key='event_id', incremental_strategy='delete+insert') }}
-- Fait « autorisation carte » (grain : un événement). Incrémental : seules les lignes nouvellement ingérées
-- sont traitées. L'étiquette fraude n'est PAS ici : elle arrive des semaines plus tard (voir fct_card_fraud_labels).
select
    t.event_id,
    t.event_ts,
    t.event_ts::date                      as event_date,
    t.card_id,
    t.account_id,
    a.customer_id,
    t.merchant_id,
    m.category,
    m.country                             as merchant_country,
    m.is_foreign,
    m.is_high_risk                        as merchant_high_risk,
    t.amount,
    t.channel,
    t.entry_mode,
    t.status,
    t.is_late_arrival,
    t._ingested_at
from {{ ref('stg_card_authorizations') }} t
join {{ ref('dim_account') }} a using (account_id)
left join {{ ref('dim_merchant') }} m using (merchant_id)
{% if is_incremental() %}
where t._ingested_at > (select max(_ingested_at) from {{ this }})
{% endif %}
