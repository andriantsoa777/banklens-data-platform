-- Versions valides, dédoublonnées (une par client et par date d'extraction). Le revenu manquant dans un delta
-- est reporté depuis la version précédente plutôt que de créer un faux changement.
with valid as (
    select * from {{ ref('stg_customer_versions_all') }} where dq_issue is null
),
dedup as (
    select * from valid
    qualify row_number() over (partition by customer_id, extracted_at order by _ingested_at desc, _source_file desc) = 1
)
select
    customer_id, email_hash, birth_date, gender, region, segment, employment,
    coalesce(monthly_income,
             last_value(monthly_income ignore nulls) over (
                 partition by customer_id order by extracted_at rows between unbounded preceding and 1 preceding))
        as monthly_income,
    monthly_income is null as income_imputed_from_previous,
    signup_date, acquisition_channel, op, extracted_at, _source_file, _ingested_at
from dedup
