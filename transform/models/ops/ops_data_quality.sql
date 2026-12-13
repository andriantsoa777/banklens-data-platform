-- Ce que le pipeline a corrigé ou écarté, chiffré : affiché dans l'onglet « Plateforme » du tableau de bord.
select 'Clients' as domain, 'Lignes reçues' as check_name, count(*) as rows, 'info' as level from {{ ref('stg_customer_versions_all') }}
union all
select 'Clients', 'Mises en quarantaine (' || dq_issue || ')', count(*), 'quarantine' from {{ ref('stg_customer_versions_all') }} where dq_issue is not null group by dq_issue
union all
select 'Clients', 'Doublons exacts supprimés', (select count(*) from {{ ref('stg_customer_versions_all') }} where dq_issue is null) - (select count(*) from {{ ref('stg_customer_versions') }}), 'fixed'
union all
select 'Clients', 'Régions normalisées (casse, espaces)', count(*), 'fixed' from {{ ref('stg_customer_versions_all') }} where region is not null and region_raw <> region
union all
select 'Clients', 'Revenus manquants reportés', count(*), 'fixed' from {{ ref('stg_customer_versions') }} where income_imputed_from_previous and monthly_income is not null
union all
select 'Clients', 'Versions historisées (SCD2)', count(*), 'info' from {{ ref('dim_customer_history') }}
union all
select 'Cartes', 'Autorisations reçues', count(*), 'info' from {{ ref('stg_card_authorizations_all') }}
union all
select 'Cartes', 'Doublons de rejeu supprimés', count(*), 'fixed' from {{ ref('stg_card_authorizations_all') }} where is_replay_duplicate
union all
select 'Cartes', 'Arrivées tardives réintégrées', count(*), 'fixed' from {{ ref('stg_card_authorizations_all') }} where is_late_arrival and not is_replay_duplicate
union all
select 'Cartes', 'Mises en quarantaine (' || dq_issue || ')', count(*), 'quarantine' from {{ ref('stg_card_authorizations_all') }} where dq_issue is not null and not is_replay_duplicate group by dq_issue
union all
select 'Cartes', 'Contestations orphelines (transaction écartée ou non reçue)', count(*), 'warning'
from {{ ref('stg_card_disputes') }} d where d.event_id not in (select event_id from {{ ref('stg_card_authorizations') }})
union all
select 'Comptes', 'Écritures core banking', count(*), 'info' from {{ ref('stg_movements') }}
union all
select 'Comptes', 'Jours-comptes de solde reconstitués', count(*), 'info' from {{ ref('fct_daily_balance') }}
