select
    strptime(period || '-01', '%Y-%m-%d')::date as month,
    try_cast(euribor_3m_pct as double)           as euribor_3m_pct
from {{ source('bronze', 'ecb_euribor_raw') }}
