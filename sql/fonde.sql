-- Stamdata for de seks feederfonde. valuta styrer valutakursen (EUR/USD).
-- Kilde: internal.fund (pe-internal-fund-data); fond = legacy_name, fondens navn.
SELECT f.legacy_name AS fond, f.vintage_date AS vintage, f.currency AS valuta,
       f.underlying_fund_name AS underliggende_fond, f.company_name AS selskab,
       f.identifier AS kode
FROM internal.fund f
ORDER BY f.legacy_name
