-- Dernière photo disponible (fin du dernier mois complet) pour scorer les clients actifs aujourd'hui.
with m as (select * from {{ ref('fct_customer_monthly') }})
select * from (
    select
        customer_id, month_end as snapshot_date,
        n_card_tx as n_tx_1m,
        sum(n_card_tx) over w3 as n_tx_3m, sum(n_card_tx) over w6 as n_tx_6m,
        card_spend as spend_1m, sum(card_spend) over w3 as spend_3m,
        sum(n_complaints) over w3 as complaints_3m, sum(n_unresolved) over w3 as unresolved_3m,
        sum(satisfaction_sum) over w3 / nullif(sum(satisfaction_n) over w3, 0) as avg_satisfaction_3m,
        sum(fees + agios) over w3 as fees_3m, sum(days_negative) over w3 as days_negative_3m,
        avg(eom_current_balance) over w3 as avg_balance_3m, eom_savings_balance,
        sum(income_received) over w3 as income_3m, avg(digital_share) over w6 as digital_share_6m,
        max(last_tx_date) over (partition by customer_id order by month_start rows unbounded preceding) as last_tx_date,
        count(*) over (partition by customer_id order by month_start rows unbounded preceding) as months_observed
    from m
    window w3 as (partition by customer_id order by month_start rows between 2 preceding and current row),
           w6 as (partition by customer_id order by month_start rows between 5 preceding and current row)
) w
join {{ ref('dim_customer') }} c using (customer_id)
where w.snapshot_date = last_day(date '{{ var("observation_end") }}') and not c.is_churned
