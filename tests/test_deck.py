"""Hele decket bygget af konstruerede data (ingen database): alle slides kommer med."""
from datetime import date

import db_forudsaetninger
import pytest
from test_data import FOND_AKTIER, FOND_NAV, TR

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER

from prognosemodel import beregning, data, report, slides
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
    prs = report.byg_deck(r, prog, cfg)
    sup = report.byg_supplement(r, cfg, tidligere=tidligere)
    titler, sup_titler = _titler(prs), _titler(sup)
    for t in ("Sammendrag", "Porteføljen pr. fond", "Bilag: Forudsætninger",
              "Bilag: Metode og definitioner"):
        assert t in titler and t in sup_titler
    # de bilag, der bygger på den nye metode, står kun i de supplerende slides
    for t in ("Bilag: To prognosemetoder", "Bilag: Valutafølsomhed",
              "Bilag: Prognose mod faktisk"):
        assert t not in titler and t in sup_titler
    # netto likviditet er slide 3 (efter forside og sammendrag); i afsnittet kun som tabel
    assert prs.slides[2].shapes.title.text == "Netto likviditet pr. fond"
    assert titler.count("Netto likviditet pr. fond") == 1
    assert sup_titler.count("Netto likviditet pr. fond") == 1
    # hver metode har sit prognoseafsnit i sin egen fil
    for t in ("Forventede kapitalkald og udlodninger",
              "Forventet NAV og likviditet", "Akkumuleret afkast", "Indbetalingsgrad og DPI",
              "Årligt afkast pr. fond", "Prognose pr. fond", "Netto likviditet pr. fond og år"):
        assert titler.count(t) == sup_titler.count(t) == 1
    assert "Prognose" in titler and not [t for t in titler if t.startswith("Prognose –")]
    assert [t for t in sup_titler if t.startswith("Prognose –")] == [
        "Prognose – Takahashi-Alexander"]
    if motor == "excel":                          # standarden: intet spor af den nye metode
        assert "Takahashi" not in _al_tekst(prs)
    # kundemateriale: intet internt ordvalg (ingen af filerne)
    for deck in (prs, sup):
        tekst = _al_tekst(deck).lower()
        for ord_ in ("baseline", "intern", "ny metode", "gamle ark", "excel", "config",
                     "databasen", "rc x", "(rc", "(rd"):
            assert ord_ not in tekst, ord_
    _kontroller_master(prs)
    _kontroller_master(sup)


def _titler(prs):
    return [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]


def _al_tekst(prs):
    ud = []
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                ud.append(sh.text_frame.text)
            if sh.has_table:
                ud += [c.text for rk in sh.table.rows for c in rk.cells]
            if sh.has_chart:
                ud += [x.name for pl in sh.chart.plots for x in pl.series]
        if s.has_notes_slide:
            ud.append(s.notes_slide.notes_text_frame.text)
    return "\n".join(ud)


def _kontroller_master(prs):
    # 2026-masteren: lærredet, rubrikken efter skillesiderne og sidefoden
    assert round(prs.slide_width / 914400, 2) == 13.33
    tekst = prs.slide_layouts[mst.L_TEKST]

    def rubrik(s):
        return [ph.text_frame.text for ph in s.placeholders
                if ph.placeholder_format.idx == mst.PH_RUBRIK]

    alle = list(prs.slides)
    assert rubrik(alle[1]) == []                  # før første skilleside
    assert rubrik(alle[-2]) == ["02  Bilag"]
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
    assert "Bilag: Prognose mod faktisk" not in _titler(report.byg_supplement(r, cfg))


def test_master_layouts_har_de_forventede_navne():
    prs = Presentation(str(MASTER))
    for idx, navn in mst.LAYOUT_NAVNE.items():
        assert prs.slide_layouts[idx].name == navn


def test_beloeb_uden_negativt_nul():
    assert [slides.beloeb(v) for v in (-12_000, 0, -60_000, 54_400_000, None)] == [
        "0,0", "0,0", "-0,1", "54,4", "n/a"]
