-- Grand livre unifié des comptes : écritures core banking + paiements carte acceptés (débit du compte courant).
select movement_id as entry_id, account_id, booking_date, signed_amount, movement_type as entry_type, label, 'CORE' as source
from {{ ref('stg_movements') }}
union all
select event_id, account_id, event_date, -amount, 'CARTE', category, 'CARTE'
from {{ ref('fct_card_transactions') }}
where status = 'APPROVED'
