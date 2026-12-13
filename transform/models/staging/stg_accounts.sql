-- Dernier état connu de chaque compte (les exports sont des photos complètes mensuelles).
with src as (
    select *, {{ file_date('_source_file') }} as snapshot_date from {{ source('bronze', 'accounts_raw') }}
)
select
    trim(account_id)                       as account_id,
    trim(customer_id)                      as customer_id,
    upper(trim(product_type))              as product_type,
    nullif(trim(card_id), '')              as card_id,
    try_cast(opened_at as date)            as opened_at,
    try_cast(nullif(closed_at, '') as date) as closed_at,
    upper(trim(status))                    as status,
    try_cast(overdraft_limit as integer)   as overdraft_limit,
    {{ fr_amount('opening_balance') }}     as opening_balance,
    try_cast(opening_balance_date as date) as opening_balance_date,
    snapshot_date
from src
qualify row_number() over (partition by account_id order by snapshot_date desc, _ingested_at desc) = 1
