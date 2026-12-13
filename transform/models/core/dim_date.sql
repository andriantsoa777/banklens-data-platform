select
    d::date                                   as date_day,
    year(d)                                   as year,
    month(d)                                  as month,
    date_trunc('month', d)::date              as month_start,
    strftime(d, '%Y-%m')                      as year_month,
    'T' || quarter(d) || ' ' || year(d)       as quarter_label,
    isodow(d)                                 as iso_dow,
    isodow(d) >= 6                            as is_weekend
from range(date '2025-01-01', date '2026-12-31' + 1, interval 1 day) t(d)
