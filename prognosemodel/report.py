"""Bygger prognosedecket (og dataudtrækket) for én investor: data -> prognose -> slides."""
import json
import re
from datetime import date, timedelta

import pandas as pd
from pptx import Presentation

from . import beregning, data, forudsaetninger, slides
from . import master as mst
from .deck import _ny_slide, _ryd_slides
from .master import L_FORSIDE, L_SKILLE, L_SLUT
from .paths import EXPORTS, MASTER, PROGNOSER

MAKS_VERSIONER = 20


def byg(investor, dato=None, motor=None, scenarie=None, out=None, med_data=True):
    """Hent data, kør prognosen og gem hoveddecket (intern metode) og de supplerende slides
    (Takahashi-Alexander) i hver sin fil. Returnerer stien til hoveddecket."""
    dato = dato or date.today()
    cfg = forudsaetninger.hent(dato)        # yaml'en + databasens vækst og RC/RD pr. dato
    r = data.hent(investor, dato)
    p = beregning.prognose(r, cfg, motor=motor, scenarie=scenarie)
    for a in p["advarsler"]:
        print(f"advarsel: {a}")
    min_dage = (cfg.get("generelt") or {}).get("backtest_min_dage", 90)
    tidligere = _tidligere(r["navn"], dato - timedelta(days=min_dage))
    prs = byg_deck(r, p, cfg)
    supplement = byg_supplement(r, cfg, scenarie, tidligere=tidligere)
    oenske = out or EXPORTS / f"{_filnavn(investor)}_prognose_{dato:%Y-%m-%d}.pptx"
    sti = _gem(prs, oenske)
    _gem_snapshot(r, cfg, scenarie)
    print(f"gemt: {sti}  ({len(r['fonde'])} fonde, {len(prs.slides._sldIdLst)} slides, "
          f"motor {p['motor']})")
    sup = _gem(supplement, sti.with_name(f"{sti.stem}_supplerende.pptx"))
    print(f"gemt: {sup}  ({len(supplement.slides._sldIdLst)} supplerende slides, "
          f"Takahashi-Alexander, scenarie {p['scenarie']})")
    if med_data:
        xlsx = _gem_xlsx(r, beregning.prognose(r, cfg, motor="ta", scenarie=scenarie),
                         sti.with_name(f"{sti.stem}_data.xlsx"))
        print(f"gemt: {xlsx}  (dataudtræk til afstemning)")
    return sti


def byg_deck(r, p, cfg):
    """Hoveddecket: status og prognose efter den interne metode alene. p (motoren fra
    forudsaetninger.yaml/--motor, normalt den interne metode) bruges på statusslides.
    Alt med den nye metode (Takahashi-Alexander) ligger i byg_supplement."""
    baseline = beregning.prognose(r, cfg, motor="excel")
    prs = _nyt_deck(r, "alternative investeringer", "Status og cash flow-prognose")
    slides.sammendrag(prs, r, p)
    slides.likviditet_pr_fond(prs, r, baseline)     # altid den interne metode
    slides.portefoelje(prs, r, p)
    slides.kvartalsafkast_slide(prs, r, p)

    sektioner = ["Prognose", "Bilag"]
    _prognoseafsnit(prs, r, baseline, 0, sektioner)
    mst.skilleside(_ny_slide(prs, L_SKILLE[1]), 2, sektioner[1])
    slides.forudsaetninger(prs, r, baseline, cfg)
    slides.metode(prs, r, baseline, cfg)
    return _afslut(prs, r, sektioner)


def byg_supplement(r, cfg, scenarie=None, tidligere=None):
    """De supplerende slides: den nye metode (Takahashi-Alexander) og de bilag, der bygger på
    den eller sammenligner de to metoder. tidligere er en gemt prognose (beregning.snapshot)
    til bilaget "Prognose mod faktisk"; uden den udelades bilaget."""
    ny = beregning.prognose(r, cfg, motor="ta", scenarie=scenarie)
    prs = _nyt_deck(r, "supplerende slides", "Alternativ prognose (Takahashi-Alexander)")
    slides.sammendrag(prs, r, ny)
    slides.portefoelje(prs, r, ny)

    sektioner = ["Prognose – Takahashi-Alexander", "Bilag"]
    _prognoseafsnit(prs, r, ny, 0, sektioner)
    mst.skilleside(_ny_slide(prs, L_SKILLE[1]), 2, sektioner[1])
    slides.forudsaetninger(prs, r, ny, cfg)
    slides.sammenligning(prs, r, ny)
    slides.valutafoelsomhed(prs, r, ny, cfg)
    slides.backtest(prs, r, tidligere)
    slides.metode(prs, r, ny, cfg)
    return _afslut(prs, r, sektioner)


def _nyt_deck(r, emne, undertitel):
    prs = Presentation(str(MASTER))
    _ryd_slides(prs)
    mst.forside(_ny_slide(prs, L_FORSIDE), f"{r['navn']} – {emne}",
                f"{undertitel} pr. {r['dato']:%d.%m.%Y}")
    return prs


def _prognoseafsnit(prs, r, prog, i, sektioner):
    """Skilleside og prognoseslides for én metode."""
    mst.skilleside(_ny_slide(prs, L_SKILLE[i]), i + 1, sektioner[i])
    slides.likviditetsprognose(prs, r, prog)
    if prog["motor"] != "excel":       # i hoveddecket står diagrammet allerede som slide 3
        slides.likviditet_pr_fond(prs, r, prog)
    slides.likviditet_tabel(prs, r, prog)
    slides.nav_prognose(prs, r, prog)
    slides.akkumuleret_afkast(prs, r, prog)
    slides.indbetaling_dpi(prs, r, prog)
    slides.aarligt_afkast(prs, r, prog)
    slides.prognose_pr_fond(prs, r, prog)


def _afslut(prs, r, sektioner):
    _ny_slide(prs, L_SLUT)
    # slides.py tegner på den gamle masters flade; flyt alt over på den nye og sæt
    # sektionsrubrikken over titlerne (master.py)
    mst.tilpas(prs)
    mst.rubrikker(prs, sektioner)
    slides.sidefod(prs, r["navn"])          # til sidst, så sidetallene er endelige
    return prs


def _snapshot_sti(navn, dato):
    return PROGNOSER / f"{_filnavn(navn)}_{dato:%Y-%m-%d}.json"


def _gem_snapshot(r, cfg, scenarie):
    """Gem prognosen (begge motorer) til en senere backtest; samme dato overskrives."""
    prognoser = {"ta": beregning.prognose(r, cfg, motor="ta", scenarie=scenarie),
                 "excel": beregning.prognose(r, cfg, motor="excel")}
    sti = _snapshot_sti(r["navn"], r["dato"])
    sti.parent.mkdir(parents=True, exist_ok=True)
    sti.write_text(json.dumps(beregning.snapshot(r, prognoser), ensure_ascii=False),
                   encoding="utf-8")


def _tidligere(navn, senest):
    """Den nyeste gemte prognose for investoren dateret senest på datoen, eller None."""
    kandidater = []
    for sti in PROGNOSER.glob(f"{_filnavn(navn)}_*.json"):
        forfra, _, dag = sti.stem.rpartition("_")
        try:
            d = date.fromisoformat(dag)
        except ValueError:
            continue
        if forfra != _filnavn(navn):
            continue
        if d <= senest:
            kandidater.append((d, sti))
    if not kandidater:
        return None
    return json.loads(max(kandidater)[1].read_text(encoding="utf-8"))


def _filnavn(navn):
    return re.sub(r"[^\w]+", "_", navn, flags=re.UNICODE).strip("_")


def _gem(obj, outfile):
    """Gem (pptx eller xlsx) og returnér stien; er filen låst i Office, lægges _v2, _v3, ... på."""
    outfile.parent.mkdir(parents=True, exist_ok=True)
    for version in range(1, MAKS_VERSIONER + 1):
        sti = (outfile if version == 1
               else outfile.with_name(f"{outfile.stem}_v{version}{outfile.suffix}"))
        try:
            obj.save(str(sti)) if hasattr(obj, "save") else obj(sti)
            return sti
        except PermissionError:
            print(f"{sti.name} er låst (åben i Office?) - prøver næste versionsnummer")
    raise PermissionError(f"Kunne ikke gemme {outfile}")


def _gem_xlsx(r, p, outfile):
    """Alle tal bag begge decks (p er den nye metode; den interne ligger i p["excel"]) i én
    projektmappe, så de kan afstemmes."""
    fonde = pd.DataFrame([{k: v for k, v in f.items()
                           if k not in ("betalinger", "aar", "kvartaler", "multipler_valuta",
                                        "multipler_dkk")} for f in r["fonde"]])
    betalinger = pd.DataFrame([dict(fond=f["fond"], dato=b[0], valuta=b[1], dkk=b[2], event=b[3])
                               for f in r["fonde"] for b in f["betalinger"]])
    kvartaler = pd.DataFrame([dict(fond=f["fond"], **k) for f in r["fonde"]
                              for k in f["kvartaler"]])
    prognose = pd.DataFrame([dict(fond=f, **a) for f, res in p["fonde"].items()
                             for a in res["linjer"]])
    excel = pd.DataFrame([dict(fond=f, **a) for f, res in p["excel"].items()
                          for a in res["linjer"]])
    total = pd.DataFrame(p["total"])
    excel_total = pd.DataFrame(p["excel_total"])
    fs = pd.DataFrame([dict(fond=f, **{k: str(v) for k, v in x.items()})
                       for f, x in p["forudsaetninger"].items()])

    def skriv(sti):
        with pd.ExcelWriter(sti) as xw:
            fonde.to_excel(xw, sheet_name="Fonde", index=False)
            total.to_excel(xw, sheet_name=f"Prognose total ({p['motor']})", index=False)
            excel_total.to_excel(xw, sheet_name="Intern metode total", index=False)
            prognose.to_excel(xw, sheet_name=f"Prognose pr fond ({p['motor']})", index=False)
            excel.to_excel(xw, sheet_name="Intern metode", index=False)
            kvartaler.to_excel(xw, sheet_name="Kvartaler", index=False)
            betalinger.to_excel(xw, sheet_name="Betalinger", index=False)
            fs.to_excel(xw, sheet_name="Forudsaetninger", index=False)
    return _gem(skriv, outfile)
