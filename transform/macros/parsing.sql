{# Montant au format français « 1 234,56 » → DECIMAL #}
{% macro fr_amount(col) -%}
    try_cast(replace(replace(nullif(trim({{ col }}), ''), ' ', ''), ',', '.') as decimal(14, 2))
{%- endmacro %}

{# Date acceptant JJ/MM/AAAA ou AAAA-MM-JJ #}
{% macro any_date(col) -%}
    coalesce(try_strptime(trim({{ col }}), '%d/%m/%Y'), try_strptime(trim({{ col }}), '%Y-%m-%d'))::date
{%- endmacro %}

{# Clé de rapprochement texte : minuscules, sans accents ni espaces superflus #}
{% macro text_key(col) -%}
    lower(strip_accents(trim(regexp_replace({{ col }}, '\s+', ' ', 'g'))))
{%- endmacro %}

{# Date AAAAMMJJ contenue dans un nom de fichier #}
{% macro file_date(col) -%}
    try_strptime(regexp_extract({{ col }}, '(\d{8})', 1), '%Y%m%d')::date
{%- endmacro %}
