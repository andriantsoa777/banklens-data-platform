select
    trim(dispute_id)                                  as dispute_id,
    trim(event_id)                                    as event_id,
    try_cast(reported_at as timestamp)                as reported_at,
    upper(reason)                                     as reason,
    upper(reason) <> 'LITIGE_COMMERCIAL'              as is_fraud,
    try_cast(disputed_amount as decimal(14, 2))       as disputed_amount
from {{ source('bronze', 'card_disputes_raw') }}
qualify row_number() over (partition by dispute_id order by _ingested_at) = 1
