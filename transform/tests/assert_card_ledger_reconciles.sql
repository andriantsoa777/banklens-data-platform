-- Rapprochement : chaque euro de paiement carte accepté se retrouve au débit du grand livre.
select abs(
    (select sum(amount) from {{ ref('fct_card_transactions') }} where status = 'APPROVED')
  + (select sum(signed_amount) from {{ ref('fct_ledger') }} where source = 'CARTE')
) as gap
where gap > 0.01
