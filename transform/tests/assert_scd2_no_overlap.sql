-- Historique client : les périodes de validité d'un même client ne se chevauchent jamais et une seule est courante.
select customer_id
from {{ ref('dim_customer_history') }}
group by customer_id
having count(*) filter (where is_current) <> 1
union all
select a.customer_id
from {{ ref('dim_customer_history') }} a
join {{ ref('dim_customer_history') }} b
  on a.customer_id = b.customer_id and a.customer_sk <> b.customer_sk
 and a.valid_from <= b.valid_to and b.valid_from <= a.valid_to
