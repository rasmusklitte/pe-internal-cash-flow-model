"""beregning.kumuler: de afledte rækker pr. år som i det gamle Excel-ark."""
from datetime import date

import pytest

import excel_ark
from prognosemodel.beregning import backtest, kumuler, likviditetsbehov, snapshot, valutafoelsomhed
from test_prognose_excel import _kør


def _linje(aar, kald, udlodning, nav):
    return dict(aar=aar, prognose=False, kald=kald, udlodning=udlodning,
                netto=udlodning - kald, nav=nav)


def test_kumuler():
    linjer = kumuler([_linje(2020, 0, 0, 0), _linje(2021, 50, 0, 55),
                      _linje(2022, 50, 20, 100), _linje(2023, 0, 150, 0),
                      _linje(2024, 0, 0, 0)], tilsagn=200)
    assert [a["indbetalt_pct"] for a in linjer] == [0, 0.25, 0.5, 0.5, 0.5]
    assert [a["dpi"] for a in linjer] == [None, 0, 0.2, 1.7, 1.7]
    assert [a["afkast_aar_dkk"] for a in linjer] == [None, 5, 15, 50, None]   # None efter exit
    assert linjer[1]["afkast_aar"] is None          # ingen NAV primo
    assert linjer[2]["afkast_aar"] == pytest.approx(15 / 55)
    assert linjer[3]["cagr"] == pytest.approx(1.7 ** (1 / 3) - 1)
    assert linjer[4]["cagr"] == linjer[3]["cagr"]   # fast efter exit
    assert kumuler([_linje(2020, 10, 0, 10)])[0]["indbetalt_pct"] is None
    assert kumuler([_linje(2020, 10, 0, 12)], cagr=False)[0]["cagr"] is None


def test_likviditetsbehov():
    linjer = [_linje(2025, 50, 0, 50), _linje(2026, 40, 0, 90), _linje(2027, 30, 10, 110),
              _linje(2028, 0, 50, 70), _linje(2029, 0, 80, 0)]
    linjer[1].update(kald_rest=10.0, udlodning_rest=0.0)          # resten af 2026
    assert likviditetsbehov(linjer, 2026) == (-30.0, 2027)
    assert likviditetsbehov([_linje(2026, 0, 5, 0)], 2026) == (0.0, None)


def _fond(navn, valuta="USD", spot=7.0):
    return dict(fond=navn, valuta=valuta, spot=spot, markedsvaerdi_dkk=70.0,
                betalinger=[(date(2026, 3, 1), -1.0, -7.0, "DRAWDOWN"),
                            (date(2026, 11, 15), -2.0, -14.0, "DRAWDOWN"),
                            (date(2027, 2, 1), 1.0, 7.0, "DISTRIBUTION")])


def test_valutafoelsomhed():
    r = dict(dato=date(2026, 10, 1), fonde=[_fond("A"), _fond("B", "DKK", 1.0)])
    linjer = [dict(_linje(2026, 20, 0, 80), kald_rest=10.0, udlodning_rest=0.0),
              _linje(2027, 0, 30, 60)]
    p = dict(fonde={f: dict(linjer=linjer, slut_nav=60.0) for f in ("A", "B")})
    (usd,) = valutafoelsomhed(r, p, 0.1)
    assert usd == dict(valuta="USD", markedsvaerdi=70.0, netto=20.0, nav=60.0, stoed=0.1)


def test_backtest():
    f = _fond("A")
    r = dict(navn="T", dato=date(2026, 10, 1), fonde=[f])
    ta = dict(fonde={"A": dict(kvartaler=[dict(dato=date(2026, 12, 31), kald=1.5, udlodning=0.0),
                                          dict(dato=date(2027, 3, 31), kald=0.0, udlodning=2.0)],
                               linjer=[])})
    ex = dict(fonde={"A": dict(linjer=[dict(aar=2026, kald=30.0, udlodning=0.0, kald_rest=10.0,
                                            udlodning_rest=0.0),
                                       dict(aar=2027, kald=0.0, udlodning=20.0)])})
    snap = snapshot(r, {"ta": ta, "excel": ex})
    assert snap["motorer"]["ta"]["A"][0] == ("2026-10-01", "2026-12-31", 10.5, 0.0)
    assert snap["motorer"]["excel"]["A"][0] == ("2026-10-01", "2026-12-31", 10.0, 0.0)
    senere = dict(r, dato=date(2027, 2, 15))
    bt = backtest(snap, senere)
    (x,) = bt["fonde"]
    assert (x["faktisk_kald"], x["faktisk_udlodning"]) == (14.0, 7.0)      # 15.11 og 1.2
    assert x["ta_kald"] == pytest.approx(10.5)                             # hele 4. kvartal
    assert x["ta_udlodning"] == pytest.approx(2.0 * 7.0 * 46 / 90)        # 1.1-15.2 af 1. kvt.
    assert x["excel_kald"] == pytest.approx(10.0)                          # resten af 2026
    assert x["excel_udlodning"] == pytest.approx(20.0 * 46 / 365)          # 1.1-15.2 af 2027
    assert bt["total"]["faktisk_kald"] == 14.0 and bt["total"]["fond"] == "I alt"


@pytest.mark.parametrize("i", range(5))
def test_som_arket(i):
    """Række 120 (indbetalt %), 149 (DPI), 167/176 (årligt afkast) og 214 (CAGR)."""
    f = excel_ark.fond(i)
    linjer = kumuler(_kør(f)[0], f["tilsagn_dkk"])
    c = excel_ark.celler()
    for felt, raekke in (("indbetalt_pct", 120), ("dpi", 149), ("afkast_aar", 167),
                         ("afkast_aar_dkk", 176), ("cagr", 214)):
        for a, kol in zip(linjer, excel_ark.AAR_KOLONNER):
            ark = c.get(f"{kol}{raekke + i}")
            if isinstance(ark, (int, float)) and not isinstance(ark, bool):
                assert (a[felt] or 0.0) == pytest.approx(ark, rel=1e-6, abs=1e-6), (felt, a["aar"])
