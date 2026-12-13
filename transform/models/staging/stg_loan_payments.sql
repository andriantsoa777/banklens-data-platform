select
    loan_id,
    cast(installment_no as integer)             as installment_no,
    cast(due_date as date)                      as due_date,
    cast(amount_due as decimal(14, 2))          as amount_due,
    cast(amount_paid as decimal(14, 2))         as amount_paid,
    cast(paid_date as date)                     as paid_date,
    coalesce(amount_paid, 0) = 0                as is_missed,
    greatest(0, date_diff('day', cast(due_date as date), cast(paid_date as date))) as days_late
from {{ source('bronze', 'loan_payments_raw') }}
qualify row_number() over (partition by loan_id, installment_no order by _ingested_at desc) = 1
