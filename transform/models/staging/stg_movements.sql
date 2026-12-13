select
    trim(movement_id)                                   as movement_id,
    trim(account_id)                                    as account_id,
    try_cast(booking_date as date)                      as booking_date,
    try_cast(value_date as date)                        as value_date,
    {{ fr_amount('amount') }}                           as amount,
    case when upper(direction) = 'D' then -1 else 1 end * {{ fr_amount('amount') }} as signed_amount,
    upper(direction)                                    as direction,
    upper(movement_type)                                as movement_type,
    trim(label)                                         as label,
    _source_file,
    _ingested_at
from {{ source('bronze', 'movements_raw') }}
where {{ fr_amount('amount') }} is not null
qualify row_number() over (partition by movement_id order by _ingested_at) = 1
