-- Toutes les autorisations reçues, typées, avec repérage des doublons de rejeu et des arrivées tardives.
with src as (
    select
        trim(event_id)                                              as event_id,
        try_strptime(event_ts, '%Y-%m-%dT%H:%M:%SZ')                as event_ts,
        trim(card_id)                                               as card_id,
        trim(account_id)                                            as account_id,
        trim(merchant_id)                                           as merchant_id,
        try_cast(amount as decimal(14, 2))                          as amount,
        upper(trim(currency))                                       as currency,
        upper(channel)                                              as channel,
        upper(entry_mode)                                           as entry_mode,
        upper(terminal_country)                                     as terminal_country,
        upper(status)                                               as status,
        try_strptime(regexp_extract(_source_file, '(\d{4}/\d{2}/\d{2})', 1), '%Y/%m/%d')::date as file_date,
        _source_file,
        _ingested_at
    from {{ source('bronze', 'card_authorizations_raw') }}
)
select
    *,
    row_number() over (partition by event_id order by file_date, _ingested_at) > 1 as is_replay_duplicate,
    file_date > event_ts::date                                                      as is_late_arrival,
    case
        when event_ts is null then 'HORODATAGE_ILLISIBLE'
        when amount is null then 'MONTANT_MANQUANT'
        when amount <= 0 then 'MONTANT_NON_POSITIF'
        when currency <> 'EUR' then 'DEVISE_NON_GEREE'
    end as dq_issue
from src
