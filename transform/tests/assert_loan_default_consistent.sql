-- Un prêt en défaut a forcément au moins 3 impayés consécutifs, et un défaut ne précède jamais l'octroi.
select loan_id from {{ ref('fct_loans') }}
where (is_default and max_consecutive_missed < 3)
   or (not is_default and max_consecutive_missed >= 3)
   or default_date < origination_date
