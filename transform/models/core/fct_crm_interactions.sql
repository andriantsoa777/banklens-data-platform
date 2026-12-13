select i.*, i.created_at::date as interaction_date
from {{ ref('stg_crm_interactions') }} i
where i.customer_id in (select customer_id from {{ ref('dim_customer') }})
