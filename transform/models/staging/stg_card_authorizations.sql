select * exclude (is_replay_duplicate, dq_issue)
from {{ ref('stg_card_authorizations_all') }}
where not is_replay_duplicate and dq_issue is null
