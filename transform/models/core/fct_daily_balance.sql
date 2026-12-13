-- Solde de fin de journée de chaque compte, jour par jour, de son ouverture (ou du début de l'historique)
-- jusqu'à sa clôture ou la date d'arrêté. Les jours sans écriture reprennent le solde de la veille.
with flows as (
    select account_id, booking_date, sum(signed_amount) as net
    from {{ ref('fct_ledger') }}
    group by 1, 2
),
spine as (
    select a.account_id, a.customer_id, a.product_type, a.overdraft_limit, a.opening_balance, d.date_day
    from {{ ref('dim_account') }} a
    join {{ ref('dim_date') }} d
      on d.date_day >= a.opening_balance_date
     and d.date_day <= coalesce(a.closed_at, date '{{ var("observation_end") }}')
)
select
    s.account_id, s.customer_id, s.product_type, s.date_day,
    s.opening_balance + sum(coalesce(f.net, 0)) over (
        partition by s.account_id order by s.date_day rows between unbounded preceding and current row
    )                                                   as balance,
    coalesce(f.net, 0)                                  as net_flow,
    s.overdraft_limit
from spine s
left join flows f on f.account_id = s.account_id and f.booking_date = s.date_day
