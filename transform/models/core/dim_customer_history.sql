-- Dimension client historisée (SCD de type 2) : une ligne par version réellement différente.
-- valid_from / valid_to permettent de joindre un fait à l'état du client *à la date du fait*
-- (ex. : segment au moment d'un prêt), au lieu de l'état d'aujourd'hui.
with v as (
    select
        *,
        md5(concat_ws('|', region, segment, employment, monthly_income, email_hash)) as row_hash
    from {{ ref('stg_customer_versions') }}
),
changes as (
    select * from v
    qualify lag(row_hash) over (partition by customer_id order by extracted_at) is distinct from row_hash
)
select
    md5(customer_id || '|' || extracted_at)                       as customer_sk,
    customer_id, email_hash, birth_date, gender, region, segment, employment, monthly_income,
    signup_date, acquisition_channel,
    extracted_at                                                   as valid_from,
    coalesce(lead(extracted_at) over w - 1, date '9999-12-31')     as valid_to,
    lead(extracted_at) over w is null                              as is_current,
    row_number() over w                                            as version
from changes
window w as (partition by customer_id order by extracted_at)
