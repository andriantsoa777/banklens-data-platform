select
    customer_id, age, tenure_months, monthly_income::double as monthly_income,
    avg_monthly_spend_3m, avg_monthly_tx_3m, coalesce(ecom_share_3m, 0) as ecom_share_3m,
    current_balance, savings_balance, len(products) as n_products,
    coalesce(digital_share, 0.5) as digital_share, loans_outstanding, segment
from {{ ref('mart_customer_360') }}
where not is_churned and avg_monthly_tx_3m > 0
