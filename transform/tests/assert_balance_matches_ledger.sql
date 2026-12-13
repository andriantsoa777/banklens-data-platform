-- Le dernier solde quotidien = solde d'ouverture + somme des écritures (à 1 centime près).
with last_bal as (
    select account_id, arg_max(balance, date_day) as balance from {{ ref('fct_daily_balance') }} group by 1
),
flows as (
    select l.account_id, sum(l.signed_amount) as net
    from {{ ref('fct_ledger') }} l join {{ ref('dim_account') }} a using (account_id)
    where l.booking_date between a.opening_balance_date and coalesce(a.closed_at, date '{{ var("observation_end") }}')
    group by 1
)
select a.account_id, a.opening_balance + coalesce(f.net, 0) as expected, b.balance
from {{ ref('dim_account') }} a
join last_bal b using (account_id)
left join flows f using (account_id)
where abs(a.opening_balance + coalesce(f.net, 0) - b.balance) > 0.01
