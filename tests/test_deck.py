"""Hele decket bygget af konstruerede data (ingen database): alle slides kommer med."""
from datetime import date

import db_forudsaetninger
import pytest
from test_data import FOND_AKTIER, FOND_NAV, TR

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from prognosemodel import beregning, data, report
from prognosemodel import master as mst
from prognosemodel.paths import MASTER


@pytest.mark.parametrize("motor", ["ta", "excel"])
def test_deck(motor):
    dato = date(2025, 10, 1)
    p = data.position(TR, FOND_AKTIER, FOND_NAV, dato, spot=7.0)
    p.update(fond="Maritime", valuta="USD", vintage=2024, vintage_dato=date(2024, 1, 10),
             underliggende_fond="Testfond III")
    r = dict(navn="Test ApS", dato=dato, fonde=[p], solgte=[],
             kurser={"USD": dict(dato=dato, kurs=7.0)}, total=data.total([p]))
    cfg = db_forudsaetninger.cfg()
    prog = beregning.prognose(r, cfg, motor=motor)
    tidligere = beregning.snapshot(dict(r, dato=date(2025, 1, 1)),
                                   {m: beregning.prognose(r, cfg, motor=m) for m in ("ta", "excel")})
    prs = report.byg_deck(r, prog, cfg, tidligere=tidligere)
    titler = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    for t in ("Sammendrag", "Porteføljen pr. fond", "Bilag: Forudsætninger",
              "Bilag: To prognosemetoder", "Bilag: Valutafølsomhed",
              "Bilag: Prognose mod faktisk"):
        assert t in titler
    # netto likviditet er slide 3 (efter forside og sammendrag) og står også i begge afsnit
    assert prs.slides[2].shapes.title.text == "Netto likviditet pr. fond"
    assert titler.count("Netto likviditet pr. fond") == 3
    # prognosen står i to afsnit: baseline først, så den nye metode
    for t in ("Forventede kapitalkald og udlodninger",
              "Forventet NAV og likviditet", "Akkumuleret afkast", "Indbetalingsgrad og DPI",
              "Årligt afkast pr. fond", "Prognose pr. fond"):
        assert titler.count(t) == 2
    afsnit = [t for t in titler if t.startswith("Prognose –")]
    assert afsnit == ["Prognose – baseline (intern metode)",
                      "Prognose – ny metode (Takahashi-Alexander)"]

    # 2026-masteren: lærredet, rubrikken efter skillesiderne og sidefoden
    assert round(prs.slide_width / 914400, 2) == 13.33
    tekst = prs.slide_layouts[mst.L_TEKST]

    def rubrik(s):
        return [ph.text_frame.text for ph in s.placeholders
                if ph.placeholder_format.idx == mst.PH_RUBRIK]

    alle = list(prs.slides)
    assert rubrik(alle[1]) == []                  # før første skilleside
    assert rubrik(alle[-2]) == ["03  Bilag"]
    sidst = alle[-2]
    fod = [ph for ph in sidst.placeholders
           if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER]
    assert sidst.slide_layout == tekst
    assert fod[0].text_frame.text == f"Test ApS | Side {len(alle) - 1}"
    # alt indhold står inden for den nye masters margener
    for s in alle:
        if s.slide_layout != tekst:
            continue
        for sh in s.shapes:
            if not sh.is_placeholder:
                assert sh.left >= mst.NY_X0 * 914400 - 1e5, (sh.name, s.shapes.title.text)
                assert sh.left + sh.width <= mst.NY_X1 * 914400 + 1e5, (sh.name, s.shapes.title.text)


def test_uden_tidligere_prognose():
    dato = date(2025, 10, 1)
    p = data.position(TR, FOND_AKTIER, FOND_NAV, dato, spot=7.0)
    p.update(fond="Maritime", valuta="USD", vintage=2024, vintage_dato=date(2024, 1, 10),
             underliggende_fond="Testfond III")
    r = dict(navn="Test ApS", dato=dato, fonde=[p], solgte=[],
             kurser={"USD": dict(dato=dato, kurs=7.0)}, total=data.total([p]))
    cfg = db_forudsaetninger.cfg()
    prs = report.byg_deck(r, beregning.prognose(r, cfg), cfg)
    titler = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    assert "Bilag: Prognose mod faktisk" not in titler


def test_master_layouts_har_de_forventede_navne():
    prs = Presentation(str(MASTER))
    for idx, navn in mst.LAYOUT_NAVNE.items():
        assert prs.slide_layouts[idx].name == navn
