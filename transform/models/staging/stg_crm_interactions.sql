select
    interaction_id,
    customer_id,
    try_strptime(created_at, '%Y-%m-%dT%H:%M:%SZ')     as created_at,
    upper(channel)                                     as channel,
    upper(interaction_type)                            as interaction_type,
    upper(topic)                                       as topic,
    try_cast(satisfaction as double)::integer          as satisfaction,
    lower(resolved) = 'true'                           as resolved,
    try_cast(handle_time_min as double)                as handle_time_min
from {{ source('bronze', 'crm_interactions_raw') }}
qualify row_number() over (partition by interaction_id order by _ingested_at desc) = 1
