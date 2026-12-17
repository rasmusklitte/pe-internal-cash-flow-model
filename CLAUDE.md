# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

A Python rebuild of the old Excel cash-flow forecast `assets/alternativer_prognosemodel.xlsm` for one investor across P&P's six feeder funds (Private Equity I/II, Private Credit I/II, Maritime, FoF). It produces an editable PowerPoint deck on the 2026 PPIM slide master (`assets/PPIM_slidemaster_2026.pptx`, same look as `../pe-fund-report`) plus a `_data.xlsx` audit workbook.

## Commands

```
pip install -e .[dev]
python -m prognosemodel "CR ApS"                       # deck + _supplerende pr. i dag -> exports/
python -m prognosemodel "cr"                           # omtrentligt navn: spørger ved tvivl (--ja: kun ved ét fund)
python -m prognosemodel "CR ApS" --dato 2026-10-18 --motor excel --scenarie svag --uden-data
pytest                                                 # no DB needed
pytest tests/test_prognose_excel.py::test_gentager_arket -q
ruff check .
python scripts/afstem.py ["CR ApS" ...]                # reconcile against the legacy procedures (DB)
python scripts/kalibrer.py [--dato ...] ["CR ApS" ...]  # calibrate TA profiles to the internal method (DB)
```

`exports/`, `log/` and the Excel workbooks (`assets/*.xls*`) are git-ignored: they contain investor data. Never commit a workbook. The tests that reconcile against `assets/alternativer_prognosemodel.xlsm` are skipped when the file is missing.

## Database: read-only, always

- The `PE` database on `sql1\ppim` (Windows auth, ODBC Driver 18) feeds other systems and must never be written to. Its schema can't change.
- `prognosemodel/db.py:read_sql` accepts only a single `SELECT`/`WITH`. It rejects write/DDL keywords, `INTO`, `EXEC` and `;` batches, connects with `ApplicationIntent=ReadOnly` and always rolls back.
- `tests/test_db.py` checks every file in `sql/` against that guard.
- New queries go in `sql/<name>.sql` with `:param` binding and are run with `db.sql_fil("<name>", ...)`.
- The only `EXEC` path is `db.koer_procedure`. It is restricted to `AFSTEMNINGSPROCEDURER`, legacy procedures that were read in `docs/legacy_sql/` and only touch `#temp` tables, and is used solely by `scripts/afstem.py`.
- The Excel model used the legacy `dbo` layer. This project reads `../pe-internal-fund-data`'s internal views and
  tables with its own SELECTs, by their internal names (since 2026-11-13; 2026-11-12 its `legacy_compat` copies of the
  legacy columns, before that `dbo`):
  - `internal.v_holding_movement` (one row per movement: `kind`, `amount`, `called`, `commitment`, `shares`, `fx_rate`
    ...), `internal.v_fund_nav`, `internal.investor`, `internal.fund`. The `sql/*.sql` files alias them to the model's
    own words (`beloeb`, `opkraevet`, `tilsagn`, `aktier`; events BUY / SELL / INCREASE as KØB / SALG / FORHØJELSE)
    and cast amounts to float, as the model computes. Only the FX rates still come from `dbo.fx_rates_nationalbanken`
    (owned by the FX repo).
  - The internal method's assumptions (growth, RC/RD per fund and calendar year) are read from
    `internal.fn_prognosis_assumption(:dato)` (`sql/forudsaetninger.sql`; tables `internal.prognosis_fund_assumption`
    / `internal.prognosis_rate`, V034 in pe-internal-fund-data, applied 2026-12-04). Revisions are kept by
    `valid_from` (2026-10-18, 2026-11-30, 2026-12-15: RC only, PE II, PC II and Maritime, from `assets/alternativer_prognosemodel_v2.xlsm`; 2026-12-17: RC 2026 only, PE II and Maritime, set to what is already called in 2026); the forecast uses the one in force on its date. They are written only with
    `peint` in pe-internal-fund-data, never from here.
  - Compared with dbo for all 113 investors (`data.hent`, 2026-11-12): identical except float noise, one half-cent
    rounding, and PE II #5272 (a sale of 115,000, not legacy's 120,000: pe-internal-fund-data's decision 2026-11-04).
    The move to the internal names (2026-11-13): identical for all 113, to the last float bit.
  - `scripts/afstem.py` still runs the legacy `dbo` procedures as its reference, so that one investor differs there.
  - The newer `fund`/`rpt` schema used by pe-fund-report describes P&P's own vehicles, not client holdings in the feeders.
  - Addresses, emails and bank accounts are in `internal_private`, which this model does not read.
- The legacy procedure and view definitions are dumped in `docs/legacy_sql/` (re-dump with `sql/00_discovery/definitioner.sql`).

## Data facts (non-obvious, verified)

- `tbl_pe_fund_nav.EGENKAPITAL_VAERDI` is the fund's NAV in **DKK**; dividing by `VALUTA_KURS` gives fund currency.
- Investor NAV = ownership × fund NAV. Ownership = investor shares / fund shares (`ANTAL_AKTIER`, DRAWDOWN/CLOSING/KØB minus SALG) on the NAV date.
  - FoF is a K/S with NULL shares, so the fallback is the investor's share of total `OPKRÆVET`. The legacy procedures return no FoF NAV.
- `BELOEB`/`BETALT_DKK` are cash paid, including closing true-up interest and net of discount. `OPKRÆVET` is the amount drawn against commitment and drives paid-in %. Unfunded commitment = latest `TILSAGN_PR_DAGS_DATO` − Σ`OPKRÆVET`.
- `VALUTA_KURS` on transactions is nvarchar and may use a decimal comma.
- Signs are stored positive, except SALG, which is negative. `data.betalinger` applies the investor's sign: outflow < 0.
- There are no `DISTRIBUTION` events yet.
- KØB/SALG are trades between investors. They count here as cash flows and as transfers of paid-in amount; the legacy procedures ignore them, which explains every KØB/SALG difference in `scripts/afstem.py`.
- Fund currency comes from `tbl_pe_stamdata_fund.VALUTA`; FoF is EUR. The old VBA wrongly passed USD for FoF.

## Architecture

The pipeline is `report.byg` → `data.hent` → `beregning.prognose` → `slides.*` → `report.byg_deck` / `report.byg_supplement`.

- **`data.py`**
  - `hent(navn, dato)` runs the SQL files and builds one dict per fund via pure functions: `position`, `nav_pr`, `aarstal`, `kvartaler`.
  - Market value = latest NAV + net flows since the NAV date (at cost), converted at spot. The DKK IRR uses market value at spot; the legacy model used cost.
  - Fully sold positions go to `r["solgte"]` and count only in portfolio totals and IRR.
- **`prognose_excel.py`** reproduces the sheet's yearly RC/RD/G method exactly.
  - It is reconciled cell by cell against the workbook's cached values in `tests/test_prognose_excel.py`, which reads the xlsm with openpyxl `read_only`, `data_only`.
  - `excel_kompatibel=False` fixes the sheet's known flaws: contributions capped at unfunded commitment, terminal NAV included in IRR, RC no longer overriding RD.
- **`prognose_ta.py`** is the Takahashi-Alexander engine, copied from `pe-fund-report/pe_fund_report/prognose.py`. It runs quarterly in fund currency from the as-of date and is shown in the supplementary slides.
- **`beregning.py`** gives both engines one output shape per fund: yearly `linjer` with actual years, then the current year (YTD + rest), then forecast years.
  - It also produces horizon IRR/TVPI, totals and the base/weak/strong scenarios.
  - The Excel engine always runs too, for the comparison slide and the data workbook.
- **`forudsaetninger.py`** assembles the assumptions from two sources:
  - The database (see above): per-fund growth (used by both engines) and the internal method's RC/RD per calendar year. `forudsaetninger.hent(dato)` = the yaml + `med_database` (pure; sets `vaekst`, `excel.rc/rd` and `gyldig_fra` per fund). `report.byg` and `scripts/kalibrer.py` use it.
  - `config/forudsaetninger.yaml`: per-fund TA profile and `loebetid_aar`, the TA profiles, scenarios, general settings and per-investor overrides (which may still override `vaekst`/`excel` for one investor). The yaml's `fonde` must not hold `vaekst` or `excel`.
  - Validation is strict: unknown keys or rates outside 0..1 raise an error (yaml and database rows alike). No revision in force on the date is an error.
  - Tests run without the database: `tests/db_forudsaetninger.py` holds the 2026-11-30 revision in the SQL file's shape.
  - The assumptions slide cites the revision date, and the backtest snapshot stores it per fund (`forudsaetninger`).
  - `forudsaetninger.kontroller_rc_rd` (called from `beregning.prognose`) raises an error when a fund with value left has no RC/RD for the current year or later (rates not rolled forward). It warns when a fund has no Exit (RD = 1) within the horizon.
  - The `stress` scenario (liquidity stress) feeds the "Behov, likviditetsstress" tile.
  - The Excel RC/RD rates are per calendar year and must be rolled forward yearly (a new revision in the database).
  - Each fund has its own TA profile (named after the fund), plus a `loebetid_aar` that `kalibrering.py` calibrated to the internal method. The generic profiles are kept for switching back.
    - The calibration sums all investors per fund (both engines are linear).
    - It fits the yearly calls/distributions plus TVPI/IRR, and sets the life so that TA exits in the internal method's Exit year.
    - Rerun `scripts/kalibrer.py` and paste its output whenever RC/RD change. Exception: the user decided (2026-12-15) not to recalibrate for the 2026-12-15 revision, so TA stays calibrated to the 2026-11-30 rates.
    - The remaining IRR gap (≤ ~0.9 pp, FoF ~1.5 pp at the 04.12.2026 calibration) is structural: the internal method grows from NAV at 31.12 of last year, while TA grows from today's market value.
  - The `excel` engine ("the internal method") is never named so on slides: the main deck just says "Prognose", the supplementary slides "P&P's prognose" against "Takahashi-Alexander". Its RC/RD rates reflect the liquidity expectations the funds have communicated, and slide text describes it that way.
- **Two files per run** (user's decision 2026-12-17: the internal method is what is normally used):
  - Main deck (`report.byg_deck`): internal method only. Cover, summary, net liquidity per fund (slide 3, always engine `excel`), per fund, quarterly returns; section 01 "Prognose"; section 02 appendix (assumptions with growth and RC/RD only, method). The status slides use the engine from `generelt.motor` / `--motor` (default `excel`); with the default, nothing in it mentions Takahashi-Alexander (tested).
  - Supplementary slides (`report.byg_supplement`, `<deck>_supplerende.pptx`): everything from Takahashi-Alexander (scenario from `--scenarie`) or comparing the two. Summary and per fund on TA; section 01 the TA forecast; section 02 appendix: full assumptions, the two methods compared, FX sensitivity (`generelt.valutastoed`), "Prognose mod faktisk" (backtest) and method.
  - The net liquidity slide shows yearly net per fund with segment labels, the yearly net as a line, and a zoom panel (current year to date, rest of year, next year) next to a cream band behind those two years.
  - Each forecast section (`_prognoseafsnit`) has the calls/distributions, net liquidity per fund (chart, then the same numbers as a table: `slides.likviditet_tabel`; in the main deck only the table, as the chart is slide 3), NAV/liquidity, cumulative return, paid-in %/DPI, yearly return/CAGR and per-fund slides (the middle ones mirror the Excel sheet's rows 67-218, derived in `beregning.kumuler`). Only the Takahashi-Alexander subtitles name the method (`slides._enhed`).
  - `_data.xlsx` holds both methods' numbers.
- **Backtest:** every `report.byg` run saves both engines' future flows to `exports/prognoser/<investor>_<dato>.json` (`beregning.snapshot`).
  - The next run uses the newest snapshot at least `generelt.backtest_min_dage` old and compares it with actual payments (`beregning.backtest`, amounts pro rata by days).
  - With no snapshot, the slide is left out.
- **Inputs:** the internal method's rates belong in the database, the model's own settings in the yaml; together they must reproduce the Excel sheet. The internal method's numbers must not change without a new database revision or a yaml switch.
- **`slides.py`** has one function per slide.
  - Its building blocks (`_tabel`, `Fodnoter`, `_diagramakser`, `_linjeplot` for column+line combos, `sidefod`, Danish number formats) are lifted from pe-fund-report's `slides.py`.
  - `deck.py` and `style.py` are byte-identical copies shared across the PE repos; don't edit them. `deck.py`'s layout indices describe the old master, so layouts come from `master.py` instead.
- **Slide master:** `master.py` is copied from `pe-fund-report/pe_fund_report/master.py` (keep the two in step).
  - `slides.py` still draws in inches on the old master's `Layout_basic_2` canvas (`X0/X1`, `Y_*`, 11.69 × 6.57 in).
  - At the end of both decks (`report._afslut`), `master.tilpas` moves every non-placeholder shape on `L_TEKST` slides onto the 2026 canvas (13.33 × 7.5 in): ×1.14 horizontally, ×1.03 vertically, fonts ×1.03.
  - Then `master.rubrikker` sets the section kicker (»01  Prognose – baseline …«) over the titles after each divider, and `slides.sidefod` runs last.
  - The cover and dividers use `master.forside` / `master.skilleside`. So keep drawing in old inches.

## Conventions

- Identifiers, docstrings, comments and slide text are in Danish, as in the sibling PE repos.
- Amounts on slides are in mio. with one decimal (`beloeb`). A missing value shows as `n/a`.
- **The decks are client material** (user, 2026-12-17): footnotes are short and in plain Danish; formulas, rates and caveats go on the "Bilag: Metode og definitioner" slide (`slides.metode`). No internal wording on slides (baseline, intern metode, ny metode, RC/RD, Excel, database or config names); `tests/test_deck.py` checks both decks.
