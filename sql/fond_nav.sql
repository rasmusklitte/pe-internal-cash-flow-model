-- Fondens samlede NAV. equity_dkk er i DKK; / fx_rate giver fondsvaluta
-- (se docs/legacy_sql/vw_pe_investor_transaction_nav_timeseries.sql).
-- Kilde: internal.v_fund_nav (pe-internal-fund-data), de gældende NAV'er.
SELECT n.fund_name AS fond, n.nav_date AS dato, n.currency AS valuta,
       CAST(n.fx_rate AS float) AS kurs,
       CAST(n.equity_dkk AS float) AS nav_dkk,
       CAST(n.equity_dkk AS float) / NULLIF(CAST(n.fx_rate AS float), 0) AS nav_valuta,
       n.fund_nav_id AS id
FROM internal.v_fund_nav n
WHERE n.fund_id IN (SELECT fund_id FROM internal.v_holding_movement WHERE investor_name = :navn)
ORDER BY n.fund_name, n.nav_date, n.fund_nav_id
