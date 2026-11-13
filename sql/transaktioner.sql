-- Investorens transaktioner i alle fonde.
--   beloeb      kontant betalt/modtaget i fondsvaluta (inkl. true-up-rente, efter rabat)
--   opkraevet   trukket af tilsagnet (call_pct x tilsagn) - bruges til indbetalingsprocent
--   betalt_dkk  kontant i DKK til transaktionsdagens kurs
-- Kilde: internal.v_holding_movement (pe-internal-fund-data), én række pr. bevægelse.
-- event i modellens ord: kind INCREASE / BUY / SELL = FORHØJELSE / KØB / SALG.
-- Fortegnet i databasen er positivt for alt undtagen SALG (og DISTRIBUTION's beløb);
-- Python sætter investorens fortegn. Beløb som float, som modellen regner.
-- id ordner rækkerne inden for en dag: importerede rækker har legacy-transaktions-id'et;
-- rækker indtastet i peint (uden det) kommer efter dem, i indtastningsrækkefølge.
SELECT COALESCE(m.legacy_transaction_id,
                1000000000 + ROW_NUMBER() OVER (ORDER BY m.movement_date, m.source_table,
                                                         m.source_id)) AS id,
       m.movement_date AS dato, m.fund_name AS fond,
       CAST(CASE m.kind WHEN 'INCREASE' THEN N'FORHØJELSE' WHEN 'BUY' THEN N'KØB'
                        WHEN 'SELL' THEN N'SALG' ELSE m.kind END AS nvarchar(20)) AS event,
       m.currency AS valuta,
       NULLIF(CAST(m.fx_rate AS decimal(18, 6)), 0) AS kurs,
       CAST(m.call_pct AS float) AS tilsagn_pct, CAST(m.amount AS float) AS beloeb,
       CAST(m.called AS float) AS opkraevet, CAST(m.rebate AS float) AS rabat,
       CAST(m.true_up_interest AS float) AS true_up, CAST(m.commitment AS float) AS tilsagn,
       CAST(m.amount_dkk AS float) AS betalt_dkk, CAST(m.shares AS float) AS aktier
FROM internal.v_holding_movement m
WHERE m.investor_name = :navn
ORDER BY m.fund_name, m.movement_date, id
