select
    merchant_id, merchant_name, category,
    try_cast(mcc as integer)              as mcc,
    upper(country)                        as country,
    lower(high_risk) = 'true'             as is_high_risk
from {{ source('bronze', 'merchants_raw') }}
qualify row_number() over (partition by merchant_id order by _ingested_at desc) = 1
