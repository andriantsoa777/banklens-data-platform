-- Segmentation RFM (Récence, Fréquence, Montant) des clients actifs sur les 90 derniers jours.
with tx as (
    select customer_id,
           date_diff('day', max(event_date), date '{{ var("observation_end") }}') as recency_days,
           count(*)                                                               as frequency_90d,
           sum(amount)                                                            as monetary_90d
    from {{ ref('fct_card_transactions') }}
    where status = 'APPROVED' and event_date > date '{{ var("observation_end") }}' - 90
    group by 1
),
s as (
    select *,
           6 - ntile(5) over (order by recency_days)      as r_score,
           ntile(5) over (order by frequency_90d)          as f_score,
           ntile(5) over (order by monetary_90d)           as m_score
    from tx
    where customer_id in (select customer_id from {{ ref('dim_customer') }} where not is_churned)
)
select
    *,
    r_score * 100 + f_score * 10 + m_score as rfm_code,
    case
        when r_score >= 4 and f_score >= 4 and m_score >= 4 then 'Champions'
        when r_score >= 3 and f_score >= 3                  then 'Fidèles'
        when r_score >= 4 and f_score <= 2                  then 'Prometteurs'
        when r_score <= 2 and f_score >= 3                  then 'À risque'
        when r_score <= 2 and f_score <= 2                  then 'En sommeil'
        else 'À développer'
    end as rfm_segment
from s
