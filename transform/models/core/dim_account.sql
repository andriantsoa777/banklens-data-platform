select
    a.account_id, a.customer_id, a.product_type, a.card_id, a.opened_at, a.closed_at, a.status,
    a.overdraft_limit, a.opening_balance, a.opening_balance_date
from {{ ref('stg_accounts') }} a
where a.customer_id in (select customer_id from {{ ref('stg_customer_versions') }})
