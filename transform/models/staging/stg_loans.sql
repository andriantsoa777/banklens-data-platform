select
    loan_id, customer_id, upper(product) as product,
    cast(principal as decimal(14, 2))           as principal,
    annual_rate_pct,
    cast(term_months as integer)                as term_months,
    cast(monthly_payment as decimal(14, 2))     as monthly_payment,
    cast(origination_date as date)              as origination_date,
    cast(declared_income as decimal(14, 2))     as declared_income,
    employment_at_application, legacy_grade, purpose
from {{ source('bronze', 'loans_raw') }}
qualify row_number() over (partition by loan_id order by _ingested_at desc) = 1
