-- Investorer med mindst én transaktion i P&P-fondene.
-- Kilde: internal.investor og internal.v_holding_movement (pe-internal-fund-data);
-- id = legacy_id (tallet i PPI0xx).
SELECT DISTINCT i.legacy_id AS id, i.legal_name AS navn
FROM internal.investor i
WHERE EXISTS (SELECT 1 FROM internal.v_holding_movement m WHERE m.investor_id = i.investor_id)
ORDER BY i.legal_name
