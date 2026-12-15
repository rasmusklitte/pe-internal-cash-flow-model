-- Den interne metodes forudsætninger, gældende pr. prognosedatoen: P&P's forventede afkast (vækst) pr.
-- fond og RC/RD pr. fond og kalenderår. Én række pr. fond og år.
-- Kilde: internal.fn_prognosis_assumption (pe-internal-fund-data, V034): pr. fond den
-- seneste revision med valid_from <= prognosedatoen. Skrives kun med peint i pe-internal-fund-data.
SELECT a.fund_name AS fond, a.valid_from AS gyldig_fra,
       CAST(a.growth AS float) AS vaekst,
       CAST(a.investment_period_years AS float) AS investeringsperiode_aar,
       CAST(a.term_years AS float) AS loebetid_fond_aar,
       CAST(a.[year] AS int) AS aar,
       CAST(a.rc AS float) AS rc, CAST(a.rd AS float) AS rd
FROM internal.fn_prognosis_assumption(:dato) a
ORDER BY a.fund_name, a.[year]
