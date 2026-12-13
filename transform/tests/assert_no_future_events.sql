select event_id from {{ ref('fct_card_transactions') }}
where event_date > date '{{ var("observation_end") }}'
