-- Échéances avec suivi des impayés consécutifs (méthode « îlots » : rang global - rang des impayés).
with p as (
    select
        *,
        installment_no - row_number() over (partition by loan_id, is_missed order by installment_no) as grp
    from {{ ref('stg_loan_payments') }}
)
select
    loan_id, installment_no, due_date, amount_due, amount_paid, paid_date, is_missed, days_late,
    case when is_missed then row_number() over (partition by loan_id, is_missed, grp order by installment_no) else 0 end
        as consecutive_missed
from p
