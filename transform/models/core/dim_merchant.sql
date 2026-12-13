select merchant_id, merchant_name, category, mcc, country, country <> 'FR' as is_foreign, is_high_risk
from {{ ref('stg_merchants') }}
