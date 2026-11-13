-- Ændring i fondens samlede antal aktier og indbetalte beløb pr. dag (alle investorer).
-- Ejerandel = investorens kumulerede aktier / fondens kumulerede aktier (som i de gamle
-- procedurer). FoF er et K/S uden aktier (shares er NULL); dér bruges andelen af det
-- indbetalte (called) i stedet - kald i FoF er pro rata efter tilsagn.
-- Kilde: internal.v_holding_movement (pe-internal-fund-data), én række pr. bevægelse;
-- kind BUY / SELL = KØB / SALG. Beløb og aktier som float pr. række, som modellen regner.
SELECT m.fund_name AS fond, m.movement_date AS dato,
       SUM(CASE WHEN m.kind IN ('DRAWDOWN', 'CLOSING', 'BUY') THEN ABS(ISNULL(CAST(m.shares AS float), 0))
                WHEN m.kind = 'SELL' THEN -ABS(ISNULL(CAST(m.shares AS float), 0))
                ELSE 0 END) AS delta_aktier,
       SUM(CASE WHEN m.kind IN ('DRAWDOWN', 'CLOSING', 'BUY') THEN ABS(ISNULL(CAST(m.called AS float), 0))
                WHEN m.kind = 'SELL' THEN -ABS(ISNULL(CAST(m.called AS float), 0))
                ELSE 0 END) AS delta_opkraevet
FROM internal.v_holding_movement m
WHERE m.fund_id IN (SELECT fund_id FROM internal.v_holding_movement WHERE investor_name = :navn)
GROUP BY m.fund_name, m.movement_date
ORDER BY m.fund_name, m.movement_date
