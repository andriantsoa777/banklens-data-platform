-- Toutes les versions client reçues, typées, normalisées et pseudonymisées (RGPD : nom, prénom, téléphone
-- ne sortent jamais de bronze ; l'e-mail devient une empreinte SHA-256 pour les rapprochements).
with src as (
    select * from {{ source('bronze', 'customers_raw') }}
),
parsed as (
    select
        trim(customer_id)                                   as customer_id,
        sha256(lower(trim(email)))                          as email_hash,
        {{ any_date('birth_date') }}                        as birth_date,
        upper(trim(gender))                                 as gender,
        r.region_name                                       as region,
        trim(src.region)                                    as region_raw,
        upper(trim(segment))                                as segment,
        upper(trim(employment))                             as employment,
        {{ fr_amount('income') }}                           as monthly_income,
        try_cast(signup_date as date)                       as signup_date,
        upper(trim(acquisition_channel))                    as acquisition_channel,
        upper(trim(op))                                     as op,
        try_cast(extracted_at as date)                      as extracted_at,
        _source_file,
        _ingested_at
    from src
    left join {{ ref('regions') }} r on {{ text_key('src.region') }} = {{ text_key('r.region_name') }}
)
select
    *,
    case
        when customer_id is null then 'ID_MANQUANT'
        when birth_date is null then 'DATE_NAISSANCE_ILLISIBLE'
        when birth_date > extracted_at then 'DATE_NAISSANCE_FUTURE'
        when date_diff('year', birth_date, extracted_at) < 18 then 'CLIENT_MINEUR'
        when region is null then 'REGION_INCONNUE'
        when segment not in ('PARTICULIER', 'PREMIUM', 'PROFESSIONNEL') then 'SEGMENT_INCONNU'
    end as dq_issue
from parsed
