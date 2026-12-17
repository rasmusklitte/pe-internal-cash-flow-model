"""Prognosedeckets slides som redigerbare PowerPoint-objekter på PPIM-masteren.

Byggeklodserne (talformater, _tabel, Fodnoter, _diagramakser, _linjeplot, sidefod, ...) er
taget fra pe-fund-report/pe_fund_report/slides.py, så decket ligner porteføljerapporten.
Hver slide-funktion tager præsentationen, investorens data (data.hent) og prognosen
(beregning.prognose) og returnerer sliden, eller None, hvis der ikke er noget at vise.
"""
import uuid
from copy import deepcopy

from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.chart import XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Inches, Pt

from . import style
from .beregning import backtest as backtest_raekker
from .beregning import kommende, likviditetsbehov
from .beregning import valutafoelsomhed as valuta_raekker
from . import master as mst
from .deck import BROED_FONT, _fjern_tomme_ph, _ny_slide, _saet_ph
from .master import L_TEKST
from .noegletal import deling, kaedet, kvartalsafkast

IKKE_OPLYST = "n/a"
INGEN_TABELSTIL = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"   # "No Style, No Grid"

# Indholdsfladen på den gamle masters Layout_basic_2 (tommer); master.tilpas() flytter det
# færdige deck over på den nye master (PPIM_slidemaster_2026.pptx)
X0, X1 = 0.66, 11.04
Y_UNDERTITEL, Y_TOP, Y_NOTER = 0.86, 1.22, 5.90
FLISE_Y, FLISE_H = 1.12, 0.62
KURVE_Y = 1.88

V, H, C = PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.CENTER
KILDE = "Kilde: Petersen & Partners og Danmarks Nationalbank."
# Decket er kundemateriale: fodnoterne er korte og i almindeligt sprog. Formler, satser og
# forbehold hører til på siden "Bilag: Metode og definitioner".


def _rgb(hexfarve):
    return RGBColor.from_string(hexfarve.lstrip("#"))


SAGE, SAGE_LYS, CREAM = _rgb(style.PPIM_SAGE_DARK), _rgb(style.PPIM_SAGE_LIGHT), _rgb(style.PPIM_CREAM)
SORT, HVID, STREG = _rgb(style.PPIM_BLACK), _rgb(style.PPIM_WHITE), _rgb(style.LINE)
SAGE_MID, TERRA, TAUPE = _rgb(style.PPIM_SAGE_MID), _rgb(style.PPIM_TERRACOTTA), _rgb(style.PPIM_TAUPE_LIGHT)
OLIVEN, ROED, BRUN = _rgb(style.PPIM_OLIVE), _rgb(style.PPIM_RED_MUTED), _rgb(style.PPIM_BROWN)
LYSE = {SAGE_LYS, TAUPE, CREAM, _rgb(style.PPIM_BEIGE)}

# fondenes faste farver; samme rækkefølge som data.FONDSORDEN
FOND_FARVER = [SAGE, TERRA, TAUPE, OLIVEN, SAGE_LYS, BRUN]
SCENARIEFARVER = {"basis": SORT, "svag": ROED, "staerk": OLIVEN, "stress": BRUN}


# ---------- talformater (dansk) ----------

def beloeb(v):
    """Et beløb i mio. med én decimal: 54,4. Små negative beløb vises som 0,0, ikke -0,0."""
    return IKKE_OPLYST if v is None else style._dk(round(v / 1_000_000, 1) + 0.0, 1)


def _mio(v):
    return round((v or 0.0) / 1_000_000, 2)


def pct(v, dec=1):
    """v er en andel (0,123 -> 12,3 %)."""
    return IKKE_OPLYST if v is None else style._dk(v * 100, dec) + " %"


def gange(v):
    return IKKE_OPLYST if v is None else style.mult(v)


def kvartal(d):
    return f"Q{(d.month - 1) // 3 + 1} {d:%y}"


# ---------- byggeklodser ----------

def _skriv(tf, tekst, pt, fed=False, farve=SORT, just=V, kursiv=False):
    """Skriv tekst i første afsnit; "\n" giver et linjeskift i samme afsnit."""
    para = tf.paragraphs[0]
    para.alignment = just
    for i, linje in enumerate(str(tekst).split("\n")):
        if i:
            para._p.add_br().get_or_add_rPr().set("sz", str(round(pt * 100)))
        run = para.add_run()
        run.text = linje
        run.font.name, run.font.size = BROED_FONT, Pt(pt)
        run.font.bold, run.font.italic = fed, kursiv
        run.font.color.rgb = farve
    return para


def _tekst(slide, x, y, w, h, tekst, pt, fed=False, farve=SORT, just=V, kursiv=False,
           anker=MSO_ANCHOR.TOP):
    tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anker
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    _skriv(tf, tekst, pt, fed, farve, just, kursiv)
    return tf


def _punkter(slide, x, y, w, h, punkter, pt=10):
    """En tekstboks med ét afsnit pr. punkt; et punkt (overskrift, tekst) får fed overskrift."""
    tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, p in enumerate(punkter):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.space_after = Pt(5)
        overskrift, tekst = p if isinstance(p, tuple) else (None, p)
        if overskrift:
            r = para.add_run()
            r.text = overskrift + " "
            r.font.name, r.font.size, r.font.bold = BROED_FONT, Pt(pt), True
            r.font.color.rgb = SAGE
        r = para.add_run()
        r.text = tekst
        r.font.name, r.font.size = BROED_FONT, Pt(pt)
        r.font.color.rgb = SORT
    return tf


def _titel(slide, tekst):
    """Titel uden masterens venstre-indryk, så den flugter med undertitel og indhold."""
    ph = _saet_ph(slide, 0, tekst)
    ph.text_frame.margin_left = 0
    return ph


def _streg(slide, x1, y1, x2, y2, farve=SAGE, pt=0.75, stiplet=False):
    s = slide.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    s.line.color.rgb = farve
    s.line.width = Pt(pt)
    if stiplet:
        s.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    return s


def _bjaelke(slide, x, y, w, h, farve):
    f = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(max(w, 0.004)),
                               Inches(max(h, 0.004)))
    f.fill.solid()
    f.fill.fore_color.rgb = farve
    f.line.fill.background()
    f.shadow.inherit = False
    f.text_frame.text = ""
    return f


def _fliser(slide, fliser, y=FLISE_Y, h=FLISE_H, luft=0.10):
    """Nøgletalsfliser i lige brede felter: [(label, værdi)], stort tal over en label."""
    n = len(fliser)
    w = (X1 - X0 - luft * (n - 1)) / n
    for i, (label, tal) in enumerate(fliser):
        x = X0 + i * (w + luft)
        _bjaelke(slide, x, y, w, h, CREAM)
        _tekst(slide, x, y, w, h * 0.58, str(tal), 16, fed=True, farve=SAGE, just=C,
               anker=MSO_ANCHOR.BOTTOM)
        _tekst(slide, x, y + h * 0.62, w, h * 0.35, label, 8, just=C)


def _tabel(slide, x, y, w, raekker, bredder, just, raekke_h, pt, hoved=False, total=False,
           zebra=False, totaler=()):
    """Tabel uden PowerPoints tabelstil. raekker er lister af færdigformaterede tekster."""
    gf = slide.shapes.add_table(len(raekker), len(bredder), Inches(x), Inches(y),
                                Inches(w), Inches(raekke_h * len(raekker)))
    tbl = gf.table
    tbl.first_row = tbl.horz_banding = False
    tbl._tbl.tblPr.find(qn("a:tableStyleId")).text = INGEN_TABELSTIL
    for j, b in enumerate(bredder):
        tbl.columns[j].width = Inches(w * b / sum(bredder))
    sidste = len(raekker) - 1
    for i, raekke in enumerate(raekker):
        tbl.rows[i].height = Inches(raekke_h)
        er_hoved = hoved and i == 0
        er_total = (total and i == sidste) or i in totaler
        for j, vaerdi in enumerate(raekke):
            celle = tbl.cell(i, j)
            celle.margin_left = celle.margin_right = Inches(0.05)
            celle.margin_top = celle.margin_bottom = Inches(0.01)
            celle.vertical_anchor = MSO_ANCHOR.MIDDLE
            if er_hoved:
                celle.fill.solid()
                celle.fill.fore_color.rgb = SAGE
            elif er_total:
                celle.fill.solid()
                celle.fill.fore_color.rgb = SAGE_LYS
            elif zebra and (i - hoved) % 2 == 1:
                celle.fill.solid()
                celle.fill.fore_color.rgb = CREAM
            else:
                celle.fill.background()
            para = _skriv(celle.text_frame, vaerdi, pt, fed=er_hoved or er_total,
                          farve=HVID if er_hoved else SORT, just=just[j])
            para._p.get_or_add_endParaRPr().set("sz", str(round(pt * 100)))
    return tbl


# tegn pr. linje i noterne ved 7 pt i hele bredden; hellere for lavt. På den nye master er
# linjen 14 % bredere og skriften 3 % større (master.SX / master.SKRIFT): 200 -> 215
NOTE_TEGN, NOTE_LINJE, NOTE_BUND = 215, 0.118, 6.28
SUPERSKRIFT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _noter_y(tekst, y=Y_NOTER):
    return min(y, NOTE_BUND - (len(tekst) // NOTE_TEGN + 1) * NOTE_LINJE)


class Fodnoter:
    """Noterne nederst på én slide: generelle noter og nummererede fodnoter (¹, ², ...)."""

    def __init__(self, kilde=KILDE):
        self.generelle = []
        self.numre = {}
        self.generel(kilde)

    def maerke(self, tekst):
        if not tekst:
            return ""
        return str(self.numre.setdefault(tekst, len(self.numre) + 1)).translate(SUPERSKRIFT)

    def generel(self, *tekster):
        for t in tekster:
            if t and t not in self.generelle:
                self.generelle.append(t)

    def tekst(self):
        nummererede = [f"{str(nr).translate(SUPERSKRIFT)} {t}"
                       for t, nr in sorted(self.numre.items(), key=lambda x: x[1])]
        return " ".join(self.generelle + nummererede)

    def y(self):
        return _noter_y(self.tekst())

    def tegn(self, s):
        tekst = self.tekst()
        if tekst:
            _tekst(s, X0, self.y(), X1 - X0, 0.5, tekst, 7, kursiv=True)


def _diagramakser(diagram, talformat):
    """Vandrette gitterlinjer, ingen lodret akselinje, kategorierne nederst."""
    diagram.font.name, diagram.font.size = BROED_FONT, Pt(8)
    diagram.font.color.rgb = SORT
    y_akse, x_akse = diagram.value_axis, diagram.category_axis
    y_akse.has_major_gridlines = True
    y_akse.major_gridlines.format.line.color.rgb = _rgb(style.GRID)
    y_akse.major_gridlines.format.line.width = Pt(0.75)
    y_akse.format.line.fill.background()
    y_akse.tick_labels.number_format, y_akse.tick_labels.number_format_is_linked = talformat, False
    x_akse.format.line.color.rgb = STREG
    x_akse.has_major_gridlines = False
    x_akse.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    diagram.has_legend = True
    diagram.legend.position = XL_LEGEND_POSITION.BOTTOM
    diagram.legend.include_in_layout = False
    diagram.legend.font.size = Pt(8)


def _farv(serie, farve):
    serie.format.fill.solid()
    serie.format.fill.fore_color.rgb = farve


def _linjeplot(diagram, bar, ser, farve, nr, i_forklaring=True, stiplet=False):
    """Gør søjleserien ser (taget ud af søjlediagrammet bar) til en linje på samme akser,
    tegnet foran søjlerne: python-pptx kan ikke bygge kombinationsdiagrammer."""
    for tag in ("c:invertIfNegative", "c:spPr", "c:dLbls"):
        for el in ser.findall(qn(tag)):
            ser.remove(el)
    ser.find(qn("c:idx")).set("val", str(nr))
    ser.find(qn("c:order")).set("val", str(nr))
    ser.find(qn("c:tx")).addnext(parse_xml(
        f'<c:spPr {nsdecls("c", "a")}><a:ln w="22225" cap="rnd"><a:solidFill>'
        f'<a:srgbClr val="{farve}"/></a:solidFill>'
        + ('<a:prstDash val="dash"/>' if stiplet else '') + '<a:round/></a:ln></c:spPr>'))
    ser.find(qn("c:spPr")).addnext(parse_xml(
        f'<c:marker {nsdecls("c")}><c:symbol val="none"/></c:marker>'))
    ser.append(parse_xml(f'<c:smooth {nsdecls("c")} val="0"/>'))
    plot = parse_xml(f'<c:lineChart {nsdecls("c")}><c:grouping val="standard"/>'
                     f'<c:varyColors val="0"/></c:lineChart>')
    plot.append(ser)
    for akse in bar.findall(qn("c:axId")):
        plot.append(deepcopy(akse))
    bar.addnext(plot)
    if not i_forklaring and diagram.has_legend:
        diagram.legend._element.find(qn("c:legendPos")).addnext(parse_xml(
            f'<c:legendEntry {nsdecls("c")}><c:idx val="{nr}"/>'
            f'<c:delete val="1"/></c:legendEntry>'))
    return plot


def _skjul_i_forklaring(diagram, idx):
    diagram.legend._element.find(qn("c:legendPos")).addnext(parse_xml(
        f'<c:legendEntry {nsdecls("c")}><c:idx val="{idx}"/><c:delete val="1"/></c:legendEntry>'))


def _kombi(s, x, y, w, h, kategorier, soejler, linjer, talformat='#,##0" mio."',
           stablet=True):
    """Søjler (evt. stablede) med linjer foran: soejler = [(navn, værdier, farve, i_forklaring)],
    linjer = [(navn, værdier, farve, stiplet)]."""
    cd = CategoryChartData(number_format="#,##0.0")
    cd.categories = kategorier
    for navn, vaerdier, *_ in soejler + linjer:
        cd.add_series(navn, vaerdier)
    typ = XL_CHART_TYPE.COLUMN_STACKED if stablet else XL_CHART_TYPE.COLUMN_CLUSTERED
    diagram = s.shapes.add_chart(typ, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    _diagramakser(diagram, talformat)
    plot = diagram.plots[0]
    plot.gap_width = 55
    if stablet:
        plot.overlap = 100
    for serie, (_, _, farve, _) in zip(plot.series, soejler):
        _farv(serie, farve)
        serie.invert_if_negative = False
    bar = plot._element
    sers = bar.findall(qn("c:ser"))[len(soejler):]
    for i, (ser, (_, _, farve, stiplet)) in reversed(list(enumerate(zip(sers, linjer)))):
        bar.remove(ser)
        _linjeplot(diagram, bar, ser, farve, len(soejler) + i, stiplet=stiplet)
    for i, (*_, med) in reversed(list(enumerate(soejler))):
        if not med:
            _skjul_i_forklaring(diagram, i)
    return diagram


def _linjediagram(s, x, y, w, h, kategorier, serier, talformat):
    """Linjer: serier = [(navn, værdier, farve, stiplet)]."""
    cd = CategoryChartData(number_format="#,##0.00")
    cd.categories = kategorier
    for navn, vaerdier, *_ in serier:
        cd.add_series(navn, vaerdier)
    diagram = s.shapes.add_chart(XL_CHART_TYPE.LINE, Inches(x), Inches(y), Inches(w), Inches(h),
                                 cd).chart
    _diagramakser(diagram, talformat)
    for serie, (_, _, farve, stiplet) in zip(diagram.plots[0].series, serier):
        serie.format.line.color.rgb = farve
        serie.format.line.width = Pt(1.75)
        serie.smooth = False
        serie.marker.style = XL_MARKER_STYLE.NONE
        if stiplet:
            serie.format.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    return diagram


def _etiketter(serie, tekster, farve=SORT, position=XL_LABEL_POSITION.OUTSIDE_END):
    for punkt, tekst in zip(serie.points, tekster):
        if not tekst:
            continue
        e = punkt.data_label
        e.position = position
        e.text_frame.text = tekst
        run = e.text_frame.paragraphs[0].runs[0]
        run.font.size, run.font.color.rgb = Pt(7.5), farve


# ---------- fælles ----------

def _slide(prs, r, titel, enhed):
    s = _ny_slide(prs, L_TEKST)
    _titel(s, titel)
    _fjern_tomme_ph(s)
    _tekst(s, X0, Y_UNDERTITEL, X1 - X0, 0.22,
           f"{r['navn']}  ·  pr. {r['dato']:%d.%m.%Y}" + (f"  ·  {enhed}" if enhed else ""), 9.5)
    return s


def _farver(r):
    return {f["fond"]: FOND_FARVER[i % len(FOND_FARVER)] for i, f in enumerate(r["fonde"])}


def _kursnote(r):
    return ("Valutakurser: " + ", ".join(
        f"{v} {style._dk(k['kurs'], 4)} ({k['dato']:%d.%m.%Y})"
        for v, k in sorted(r["kurser"].items())) + ".")


def _aar_label(a, r):
    return f"{a['aar']}P" if a["aar"] > r["dato"].year else (
        f"{a['aar']}*" if a["aar"] == r["dato"].year else str(a["aar"]))


def _aar_note(r):
    aar = r["dato"].year
    return (f"P = prognose. {aar}* = faktiske tal til og med {r['dato']:%d.%m.%Y} og prognose for "
            "resten af året.")


def _enhed(p, tekst):
    """Undertitlen: P&P's prognose står uden metodenavn, Takahashi-Alexander med navn og
    scenarie, så de to filer ikke kan forveksles."""
    if p["motor"] == "excel":
        return tekst
    return f"Takahashi-Alexander, {p['scenarie_navn'].lower()}, {tekst}"


def _serie(p, tekst):
    """Linjens navn: med scenariet for Takahashi-Alexander, uden for P&P's prognose."""
    return tekst if p["motor"] == "excel" else f"{tekst}, {p['scenarie_navn'].lower()}"


def _metode_note():
    return "Prognosen er et skøn; metoden er beskrevet i bilaget."


def _handel_note(r):
    """Note, når investoren har købt eller solgt andele af andre investorer."""
    if any(b[3] in ("KØB", "SALG") for f in [*r["fonde"], *r.get("solgte", [])]
           for b in f["betalinger"]):
        return "Køb og salg af andele indgår som ind- og udbetalinger."
    return None


def _vaerdi_note(r):
    return (f"Markedsværdi = NAV pr. {r['total']['seneste_nav_dato']:%d.%m.%Y} justeret for senere "
            "ind- og udbetalinger.")


# ---------- slides ----------

def sammendrag(prs, r, p):
    """Nøgletallene for hele porteføljen og udviklingen i NAV og likviditet over tid."""
    t = r["total"]
    s = _slide(prs, r, "Sammendrag", "hele porteføljen, beløb i mio. DKK")
    fod = Fodnoter()
    afkast_m = fod.maerke("Udloddet + markedsværdi - indbetalt.")
    fod.generel(_vaerdi_note(r), _aar_note(r), _metode_note(), _handel_note(r))
    _fliser(s, [("Tilsagn", beloeb(t["tilsagn_dkk"])),
                ("Indbetalt", beloeb(t["betalt_dkk"])),
                ("Resttilsagn", beloeb(t["resttilsagn_dkk"])),
                ("Udloddet", beloeb(t["udloddet_dkk"])),
                ("Markedsværdi", beloeb(t["markedsvaerdi_dkk"])),
                ("Afkast DKK" + afkast_m, beloeb(t["udloddet_dkk"] - t["betalt_dkk"]
                                                 + t["markedsvaerdi_dkk"]))])
    linjer = p["total"]
    kat = [_aar_label(a, r) for a in linjer]
    y = KURVE_Y + 0.05
    _tekst(s, X0, y, X1 - X0, 0.22, "NAV ved årets udgang og akkumuleret likviditet", 11,
           fed=True)
    _kombi(s, X0, y + 0.24, X1 - X0, fod.y() - 0.08 - y - 0.24, kat,
           [("NAV", [_mio(a["nav"]) for a in linjer], SAGE, True)],
           [("Akkumuleret likviditet (udlodninger - indbetalinger)",
             [_mio(a["kum_likviditet"]) for a in linjer], TERRA, False),
            ("Akkumuleret afkast (likviditet + NAV)",
             [_mio(a["afkast_akk"]) for a in linjer], SORT, True)], stablet=False)
    fod.tegn(s)
    return s


def portefoelje(prs, r, p):
    """Én række pr. fond: tilsagn, indbetalt, NAV, NAV DKK, afkast og prognosens TVPI/IRR."""
    s = _slide(prs, r, "Porteføljen pr. fond", "beløb i mio.")
    fod = Fodnoter()
    v_m = fod.maerke("I fondens valuta.")
    nav_m = fod.maerke("Seneste NAV justeret for senere ind- og udbetalinger, omregnet til DKK.")
    irr_m = fod.maerke("Årligt afkast fra første indbetaling til i dag.")
    pr_m = pirr_m = fod.maerke(f"Forventet ved udgangen af {p['slut_aar']}, i DKK.")
    fod.generel(_kursnote(r), _metode_note(), _handel_note(r))
    if r.get("solgte"):
        fod.generel("Solgte positioner (" + ", ".join(x["fond"] for x in r["solgte"])
                    + ") indgår kun i porteføljens indbetalt, udloddet og IRR.")
    ks = [f["fond"] for f in r["fonde"] if f.get("ejerandel_grundlag") == "indbetalt"]
    ks_m = fod.maerke("Ejerandelen er opgjort ud fra indbetalingerne.") if ks else ""
    hoved = ["Fond", "Valuta", "Vintage", "Tilsagn" + v_m, "Indbetalt" + v_m, "Indbetalt %",
             "NAV-dato", "NAV" + v_m, "NAV DKK" + nav_m, "IRR valuta" + irr_m, "IRR DKK" + irr_m,
             "TVPI DKK", "TVPI prognose" + pr_m, "IRR prognose" + pirr_m]
    raekker = [hoved]
    for f in r["fonde"]:
        prog = p["fonde"][f["fond"]]
        mk = ks_m if f["fond"] in ks else ""
        raekker.append([f"{f['fond']}{mk}\n{f['underliggende_fond'] or ''}", f["valuta"],
                        str(f["vintage"]), beloeb(f["tilsagn"]), beloeb(f["indbetalt"]),
                        pct(f["indbetalt_pct"], 0),
                        f"{f['nav_dato']:%d.%m.%Y}" if f["nav_dato"] else IKKE_OPLYST,
                        beloeb(f["nav_valuta"]), beloeb(f["markedsvaerdi_dkk"]),
                        pct(f["irr_valuta"]), pct(f["irr_dkk"]),
                        gange(f["multipler_dkk"]["tvpi"]), gange(prog["tvpi"]),
                        pct(prog["irr"])])
    t = r["total"]
    from .data import portefoelje_irr
    raekker.append(["I alt (DKK)", "DKK", "", beloeb(t["tilsagn_dkk"]), beloeb(t["betalt_dkk"]),
                    pct(t["indbetalt_pct"], 0), "", beloeb(t["nav_dkk"]),
                    beloeb(t["markedsvaerdi_dkk"]), "", pct(portefoelje_irr(r)),
                    gange(t["tvpi"]), gange(_total_tvpi(p)), pct(p["total_irr"])])
    raekke_h = min(0.46, (fod.y() - Y_TOP - 0.15) / len(raekker))
    _tabel(s, X0, Y_TOP, X1 - X0, raekker,
           bredder=[2.3, 0.55, 0.6, 0.75, 0.8, 0.75, 0.85, 0.75, 1.0, 0.75, 0.75, 0.7, 0.85, 0.85],
           just=[V, C, C] + [H] * 11, raekke_h=raekke_h, pt=8, hoved=True, total=True,
           zebra=True)
    fod.tegn(s)
    return s


def _total_tvpi(p):
    t = p["total"]
    return deling(t[-1]["kum_udlodning"] + t[-1]["nav"], t[-1]["kum_kald"])


def kvartalstal(r):
    """Kvartalsafkast pr. fond i indeværende år (som arket Kvartalsafkast).

    dict(kvartaler=[datoer], fonde={fond: {dkk: [...], valuta: [...]}}, total=[...],
    aatd={fond: (dkk, valuta)}, seneste={fond: afkast})."""
    datoer = [k["dato"] for k in r["fonde"][0]["kvartaler"]][1:] if r["fonde"] else []
    fonde, total_beloeb, total_primo = {}, {}, {}
    for f in r["fonde"]:
        nav_d = {k["dato"]: k["nav_dkk"] for k in f["kvartaler"]}
        nav_v = {k["dato"]: k["nav_valuta"] for k in f["kvartaler"]}
        netto_d = {k["dato"]: k["netto_dkk"] for k in f["kvartaler"]}
        netto_v = {k["dato"]: k["netto_valuta"] for k in f["kvartaler"]}
        dkk = {x["dato"]: x for x in kvartalsafkast(nav_d, netto_d) if x["primo"]}
        val = {x["dato"]: x for x in kvartalsafkast(nav_v, netto_v) if x["primo"]}
        fonde[f["fond"]] = dict(dkk=[dkk[d]["afkast"] if d in dkk else None for d in datoer],
                                valuta=[val[d]["afkast"] if d in val else None for d in datoer])
        for d, x in dkk.items():
            total_beloeb[d] = total_beloeb.get(d, 0.0) + x["afkast_beloeb"]
            total_primo[d] = total_primo.get(d, 0.0) + x["primo"]
    total = [deling(total_beloeb[d], total_primo[d]) if d in total_beloeb else None
             for d in datoer]
    seneste_i = max((i for i, v in enumerate(total) if v is not None), default=None)
    seneste = {}
    if seneste_i is not None:
        seneste = {f: v["dkk"][seneste_i] for f, v in fonde.items()}
        seneste["I alt"] = total[seneste_i]
    return dict(kvartaler=datoer, fonde=fonde, total=total, seneste=seneste,
                seneste_dato=datoer[seneste_i] if seneste_i is not None else None)


def kvartalsafkast_slide(prs, r, p):
    """Afkastet pr. kvartal i indeværende år, i DKK og i fondens valuta, med ÅTD."""
    kv = kvartalstal(r)
    if not kv["kvartaler"] or kv["seneste_dato"] is None:
        return None
    aar = r["dato"].year
    s = _slide(prs, r, f"Afkast pr. kvartal {aar}", "afkast i procent")
    fod = Fodnoter()
    fod.generel("ÅTD = år til dato. n/a = NAV foreligger ikke.")
    hoved = ["Fond"] + [kvartal(d) for d in kv["kvartaler"]] + ["ÅTD"]
    blokke = []
    for overskrift, noegle in (("I DKK", "dkk"), ("I fondens valuta", "valuta")):
        raekker = [hoved]
        for f in r["fonde"]:
            v = kv["fonde"][f["fond"]][noegle]
            raekker.append([f"{f['fond']} ({f['valuta']})" if noegle == "valuta" else f["fond"]]
                           + [pct(x) for x in v] + [pct(kaedet(v))])
        if noegle == "dkk":
            raekker.append(["I alt (DKK)"] + [pct(x) for x in kv["total"]]
                           + [pct(kaedet(kv["total"]))])
        blokke.append((overskrift, raekker, noegle == "dkk"))
    w = (X1 - X0 - 0.4) / 2
    for i, (overskrift, raekker, total) in enumerate(blokke):
        x = X0 + i * (w + 0.4)
        _tekst(s, x, Y_TOP, w, 0.22, overskrift, 10.5, fed=True, farve=SAGE)
        _streg(s, x, Y_TOP + 0.26, x + w, Y_TOP + 0.26)
        _tabel(s, x, Y_TOP + 0.36, w, raekker, bredder=[2.0] + [0.8] * (len(hoved) - 1),
               just=[V] + [H] * (len(hoved) - 1), raekke_h=0.30, pt=8.5, hoved=True,
               total=total, zebra=True)
    # afkastet i DKK pr. kvartal som søjler pr. fond under tabellerne
    med = [i for i, v in enumerate(kv["total"]) if v is not None]
    y = Y_TOP + 0.36 + 0.30 * (len(r["fonde"]) + 2) + 0.3
    hoejde = fod.y() - 0.08 - y - 0.24
    if med and hoejde > 1.2:
        _tekst(s, X0, y, X1 - X0, 0.22, "Afkast i DKK pr. kvartal", 11, fed=True)
        farver = _farver(r)
        soejler = [(f, [round((kv["fonde"][f]["dkk"][i] or 0) * 100, 4) for i in med],
                    farver[f], True) for f in kv["fonde"]]
        soejler.append(("I alt (DKK)", [round(kv["total"][i] * 100, 4) for i in med], SORT, True))
        d = _kombi(s, X0, y + 0.24, X1 - X0, hoejde, [kvartal(kv["kvartaler"][i]) for i in med],
                   soejler, [], talformat='0.0" %"', stablet=False)
        d.plots[0].gap_width = 80
        for serie in d.plots[0].series:
            _etiketter(serie, [pct(v / 100) for v in serie.values])
    fod.tegn(s)
    return s


def likviditetsprognose(prs, r, p):
    """Kald (under nul) og udlodninger (over) pr. år, stablet pr. fond, med årets netto som
    linje og de andre scenariers netto stiplet."""
    aar0 = r["dato"].year
    s = _slide(prs, r, "Forventede kapitalkald og udlodninger",
               _enhed(p, "beløb i mio. DKK"))
    fod = Fodnoter()
    fod.generel(_aar_note(r), _metode_note(),
                "Beløb i fremmed valuta er omregnet med dagens kurs.",
                _handel_note(r))
    farver = _farver(r)
    k = {f: kommende(res["linjer"], aar0, 3) for f, res in p["fonde"].items()}
    sum_ = lambda felt: sum(a[felt] for x in k.values() for a in x)
    rest = sum(x[0]["kald"] for x in k.values() if x)
    _fliser(s, [(f"Kald resten af {aar0}", beloeb(rest)),
                (f"Kald {aar0}-{aar0 + 2}", beloeb(sum_("kald"))),
                (f"Udlodninger {aar0}-{aar0 + 2}", beloeb(sum_("udlodning"))),
                (f"Netto {aar0}-{aar0 + 2}", beloeb(sum_("netto"))),
                ("Resttilsagn i dag", beloeb(r["total"]["resttilsagn_dkk"]))])
    linjer = [a for a in p["total"] if a["aar"] >= aar0 - 2]
    kat = [_aar_label(a, r) for a in linjer]
    soejler = []
    for f, res in p["fonde"].items():
        aar = {a["aar"]: a for a in res["linjer"]}
        soejler.append((f, [-_mio(aar.get(a["aar"], {}).get("kald", 0)) for a in linjer],
                        farver[f], True))
    for f, res in p["fonde"].items():
        aar = {a["aar"]: a for a in res["linjer"]}
        soejler.append((f, [_mio(aar.get(a["aar"], {}).get("udlodning", 0)) for a in linjer],
                        farver[f], False))
    y = KURVE_Y + 0.05
    _tekst(s, X0, y, X1 - X0, 0.22, "Kapitalkald og udlodninger pr. år",
           11, fed=True)
    _kombi(s, X0, y + 0.24, X1 - X0, fod.y() - 0.08 - y - 0.24, kat, soejler,
           _netto_linjer(p, linjer))
    fod.tegn(s)
    return s


def _scenarienavn(p, noegle):
    return (p.get("scenarienavne") or {}).get(noegle, noegle)


def _netto_linjer(p, linjer):
    """Linjerne med årets netto: prognosens fuldt optrukket, de andre scenariers stiplet."""
    netto = [(_serie(p, "Netto"), [_mio(a["netto"]) for a in linjer], SORT, False)]
    for noegle, total in (p.get("scenarier") or {}).items():
        if noegle == p["scenarie"]:
            continue
        aar = {a["aar"]: a for a in total}
        netto.append((f"Netto, {_scenarienavn(p, noegle).lower()}",
                      [_mio(aar[a["aar"]]["netto"]) if a["aar"] in aar else None for a in linjer],
                      SCENARIEFARVER.get(noegle, ROED), True))
    return netto


def _kum_likviditet_linjer(p, linjer):
    """Linjerne med akkumuleret likviditet: prognosens fuldt optrukket, de andre scenariers
    stiplet (kun den nye metode har scenarier)."""
    lin = [(_serie(p, "Akkumuleret likviditet"),
            [_mio(a["kum_likviditet"]) for a in linjer], SORT, False)]
    for noegle, total in (p.get("scenarier") or {}).items():
        if noegle == p["scenarie"]:
            continue
        kum, aar = 0.0, {}
        for a in total:
            kum += a["netto"]
            aar[a["aar"]] = kum
        lin.append((f"Akkumuleret likviditet, {_scenarienavn(p, noegle).lower()}",
                    [_mio(aar.get(a["aar"])) for a in linjer],
                    SCENARIEFARVER.get(noegle, ROED), True))
    return lin


def _pr_fond(r, p, linjer, felt):
    """Søjler pr. fond med feltet for hvert år i linjer (0 i år uden tal for fonden)."""
    farver = _farver(r)
    soejler = []
    for f, res in p["fonde"].items():
        aar = {a["aar"]: a for a in res["linjer"]}
        soejler.append((f, [_mio(aar.get(a["aar"], {}).get(felt, 0)) for a in linjer],
                        farver[f], True))
    return soejler


def nav_prognose(prs, r, p):
    """NAV ved årets udgang stablet pr. fond (faktisk og prognose) og den akkumulerede
    likviditet i hvert scenarie."""
    s = _slide(prs, r, "Forventet NAV og likviditet", _enhed(p, "beløb i mio. DKK"))
    fod = Fodnoter()
    fod.generel(_aar_note(r), _metode_note(),
                "Akkumuleret likviditet = udlodninger - indbetalinger siden start.")
    farver = _farver(r)
    linjer = p["total"]
    kat = [_aar_label(a, r) for a in linjer]
    aar0 = r["dato"].year
    fem = next((a for a in linjer if a["aar"] == aar0 + 4), linjer[-1])
    nul = next((a for a in linjer if a["prognose"] and a["kum_likviditet"] >= 0), None)
    top = max(linjer, key=lambda a: a["nav"])
    _fliser(s, [("Markedsværdi i dag", beloeb(r["total"]["markedsvaerdi_dkk"])),
                (f"Højeste NAV ({top['aar']})", beloeb(top["nav"])),
                (f"NAV ultimo {fem['aar']}", beloeb(fem["nav"])),
                ("Likviditet positiv fra", str(nul["aar"]) if nul else f"efter {p['slut_aar']}"),
                (f"TVPI {p['slut_aar']}", gange(_total_tvpi(p)))])
    soejler = []
    for f, res in p["fonde"].items():
        aar = {a["aar"]: a for a in res["linjer"]}
        soejler.append((f, [_mio(aar.get(a["aar"], {}).get("nav", 0)) for a in linjer],
                        farver[f], True))
    lin = _kum_likviditet_linjer(p, linjer)
    y = KURVE_Y + 0.05
    _tekst(s, X0, y, X1 - X0, 0.22, "NAV ved årets udgang pr. fond og akkumuleret likviditet",
           11, fed=True)
    _kombi(s, X0, y + 0.24, X1 - X0, fod.y() - 0.08 - y - 0.24, kat, soejler, lin)
    fod.tegn(s)
    return s


def prognose_pr_fond(prs, r, p):
    """Prognosen pr. fond: resttilsagn, kald og udlodninger de næste tre år og TVPI/IRR ved
    prognosens udgang."""
    aar0 = r["dato"].year
    s = _slide(prs, r, "Prognose pr. fond", _enhed(p, "beløb i mio. DKK"))
    fod = Fodnoter()
    rest_m = fod.maerke(f"Kun resten af {aar0}.")
    slut_m = fod.maerke(f"Forventet ved udgangen af {p['slut_aar']}, i DKK.")
    fod.generel(_metode_note())
    aarene = [aar0, aar0 + 1, aar0 + 2]
    hoved = (["Fond", "Resttilsagn"] + [f"Kald {a}" + (rest_m if a == aar0 else "") for a in aarene]
             + [f"Udlodning {a}" + (rest_m if a == aar0 else "") for a in aarene]
             + ["TVPI" + slut_m, "IRR" + slut_m])
    raekker = [hoved]
    sum_k, sum_u = [0.0] * 3, [0.0] * 3
    for f in r["fonde"]:
        res = p["fonde"][f["fond"]]
        k = {a["aar"]: a for a in kommende(res["linjer"], aar0, 3)}
        kald = [k.get(a, {}).get("kald", 0.0) for a in aarene]
        udl = [k.get(a, {}).get("udlodning", 0.0) for a in aarene]
        sum_k = [x + y for x, y in zip(sum_k, kald)]
        sum_u = [x + y for x, y in zip(sum_u, udl)]
        raekker.append([f["fond"], beloeb(f["resttilsagn_dkk"])] + [beloeb(x) for x in kald]
                       + [beloeb(x) for x in udl] + [gange(res["tvpi"]), pct(res["irr"])])
    raekker.append(["I alt", beloeb(r["total"]["resttilsagn_dkk"])]
                   + [beloeb(x) for x in sum_k] + [beloeb(x) for x in sum_u]
                   + [gange(_total_tvpi(p)), pct(p["total_irr"])])
    _tabel(s, X0, Y_TOP, X1 - X0, raekker, bredder=[2.0, 1.0] + [0.85] * 6 + [0.75, 0.75],
           just=[V] + [H] * 9, raekke_h=0.32, pt=9, hoved=True, total=True, zebra=True)
    # TVPI pr. år pr. fond under tabellen
    y = Y_TOP + 0.32 * len(raekker) + 0.25
    hoejde = fod.y() - 0.08 - y - 0.24
    if hoejde > 1.2:
        _tekst(s, X0, y, X1 - X0, 0.22, "TVPI ved årets udgang pr. fond (DKK)", 11, fed=True)
        farver = _farver(r)
        linjer = [a for a in p["total"] if a["aar"] >= aar0 - 1]
        kat = [_aar_label(a, r) for a in linjer]
        serier = []
        for f, res in p["fonde"].items():
            aar = {a["aar"]: a for a in res["linjer"]}
            serier.append((f, [round(aar[a["aar"]]["tvpi"], 2)
                               if a["aar"] in aar and aar[a["aar"]]["tvpi"] else None
                               for a in linjer], farver[f], False))
        _linjediagram(s, X0, y + 0.24, X1 - X0, hoejde, kat, serier, '0.0"x"')
    fod.tegn(s)
    return s


def likviditet_pr_fond(prs, r, p):
    """Netto cash flow (udlodninger - kald) pr. år stablet pr. fond med etiketter og årets netto
    som linje (arkets række 67-76 og diagram 4), og en zoom på indeværende og næste år."""
    aar0 = r["dato"].year
    s = _slide(prs, r, "Netto likviditet pr. fond", _enhed(p, "beløb i mio. DKK"))
    fod = Fodnoter()
    fod.generel(_aar_note(r), "Netto = udlodninger - kapitalkald.", _metode_note(),
                _handel_note(r))
    behov_m = fod.maerke("Det beløb, der højst skal være klar til kapitalkald ud over "
                         "udlodningerne.")
    k = [a for res in p["fonde"].values() for a in kommende(res["linjer"], aar0, 3)]
    prog = [a for a in p["total"] if a["prognose"]]
    positiv = next((a for a in prog if a["aar"] > aar0 and a["netto"] > 0), None)

    def behov(linjer, tekst):
        beloeb_, aar = likviditetsbehov(linjer, aar0)
        return (f"{tekst} ({aar})" + behov_m if aar else tekst + behov_m, beloeb(beloeb_))

    fliser = [(f"Netto resten af {aar0}", beloeb(sum(a["netto"] for a in k if a["aar"] == aar0))),
              (f"Netto {aar0}-{aar0 + 2}", beloeb(sum(a["netto"] for a in k))),
              behov(p["total"], "Største likviditetsbehov")]
    stress = (p.get("scenarier") or {}).get("stress")
    if stress and p["scenarie"] != "stress":
        fliser.append(behov(stress, "Behov, " + _scenarienavn(p, "stress").lower()))
    fliser += [("Netto positiv fra", str(positiv["aar"]) if positiv else f"efter {p['slut_aar']}"),
               (f"Akkumuleret likviditet {p['slut_aar']}",
                beloeb(p["total"][-1]["kum_likviditet"]))]
    _fliser(s, fliser)
    linjer = [a for a in p["total"] if a["aar"] >= aar0 - 2]
    kat = [_aar_label(a, r) for a in linjer]
    y = KURVE_Y + 0.05
    panel_x = X1 - ZOOM_B
    w = panel_x - ZOOM_LUFT - X0
    h = fod.y() - 0.08 - y - 0.24
    _tekst(s, X0, y, w, 0.22, "Netto cash flow pr. år pr. fond og i alt", 11, fed=True)
    soejler = _pr_fond(r, p, linjer, "netto")
    aarene = [a["aar"] for a in linjer]
    if aar0 in aarene and aar0 + 1 in aarene:
        # cremefarvet bånd bag indeværende og næste år, i panelets farve
        _zoombaand(s, X0, y + 0.24, w, h, len(kat), aarene.index(aar0))
    d = _kombi(s, X0, y + 0.24, w, h, kat, soejler, _netto_linjer(p, linjer))
    _fast_tegneflade(d, *ZOOM_FLADE)
    _soejle_etiketter(d, soejler)
    _zoom(s, r, p, panel_x, y, X1 - panel_x, h + 0.24)
    fod.tegn(s)
    return s


def likviditet_tabel(prs, r, p):
    """Netto likviditet pr. fond og år i tabelform: samme tal og år som diagrammet i
    likviditet_pr_fond, plus kald, udlodninger og akkumuleret likviditet i alt."""
    s = _slide(prs, r, "Netto likviditet pr. fond og år", _enhed(p, "beløb i mio. DKK"))
    fod = Fodnoter()
    akk_m = fod.maerke("Udlodninger - indbetalinger siden første indbetaling.")
    fod.generel(_aar_note(r), "Netto = udlodninger - kapitalkald.", _metode_note(),
                _handel_note(r))
    linjer = [a for a in p["total"] if a["aar"] >= r["dato"].year - 2]
    raekker = [["Netto"] + [_aar_label(a, r) for a in linjer]]
    for f, res in p["fonde"].items():
        aar = {a["aar"]: a for a in res["linjer"]}
        raekker.append([f] + [beloeb(aar.get(a["aar"], {}).get("netto", 0.0)) for a in linjer])
    i_alt = len(raekker)
    raekker.append(["Netto i alt"] + [beloeb(a["netto"]) for a in linjer])
    raekker.append(["Heraf kapitalkald"] + [beloeb(-a["kald"]) for a in linjer])
    raekker.append(["Heraf udlodninger"] + [beloeb(a["udlodning"]) for a in linjer])
    raekker.append(["Akkumuleret likviditet" + akk_m]
                   + [beloeb(a["kum_likviditet"]) for a in linjer])
    n = len(linjer)
    raekke_h = min(0.38, (fod.y() - Y_TOP - 0.15) / len(raekker))
    _tabel(s, X0, Y_TOP, X1 - X0, raekker, bredder=[2.1] + [0.7] * n, just=[V] + [H] * n,
           raekke_h=raekke_h, pt=9, hoved=True, zebra=True, totaler=(i_alt, len(raekker) - 1))
    fod.tegn(s)
    return s


# tegnefladen i diagrammet med zoom (andele af diagrammet: x, y, b, h), så kategoriernes
# placering kendes; bunden giver plads til årstal og forklaring
ZOOM_FLADE = (0.07, 0.03, 0.92, 0.72)
ZOOM_B, ZOOM_LUFT = 3.05, 0.25


def _fast_tegneflade(diagram, x, y, b, h):
    """Fast (manuelt) layout af tegnefladen i stedet for PowerPoints automatiske."""
    plot_area = diagram._chartSpace.find(".//" + qn("c:plotArea"))
    layout = plot_area.find(qn("c:layout"))
    if layout is None:
        layout = plot_area.makeelement(qn("c:layout"), {})
        plot_area.insert(0, layout)
    for barn in list(layout):
        layout.remove(barn)
    manuel = layout.makeelement(qn("c:manualLayout"), {})
    layout.append(manuel)
    for navn, vaerdi in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"),
                         ("x", x), ("y", y), ("w", b), ("h", h)):
        manuel.append(manuel.makeelement(qn(f"c:{navn}"), {"val": str(vaerdi)}))
    # gennemsigtig baggrund, så det, der ligger bag diagrammet, kan ses
    for el in (diagram._chartSpace, plot_area):
        for gl in el.findall(qn("c:spPr")):
            el.remove(gl)
        spPr = parse_xml(f'<c:spPr {nsdecls("c", "a")}><a:noFill/><a:ln><a:noFill/></a:ln>'
                         '</c:spPr>')
        if el is plot_area:
            el.append(spPr)
        else:
            el.find(qn("c:chart")).addnext(spPr)


def _soejle_etiketter(diagram, soejler, min_andel=0.04):
    """Værdien midt i hvert fondssegment; segmenter under min_andel af den højeste søjle
    (op eller ned) får ingen etiket."""
    op = [sum(max(v, 0) for v in vs) for vs in zip(*(x[1] for x in soejler))]
    ned = [sum(-min(v, 0) for v in vs) for vs in zip(*(x[1] for x in soejler))]
    graense = min_andel * max(op + ned + [0])
    for serie, (_, vaerdier, farve, _) in zip(diagram.plots[0].series, soejler):
        _etiketter(serie, [style._dk(v, 1) if v and abs(v) >= graense else ""
                           for v in vaerdier],
                   farve=SORT if farve in LYSE else HVID, position=XL_LABEL_POSITION.CENTER)


def _zoom(s, r, p, x, y, w, h):
    """Panel med netto pr. fond for indeværende år til dato (faktisk), resten af året og
    næste år (prognose), plus kald og udlodninger i alt."""
    aar0 = r["dato"].year
    _bjaelke(s, x, y, w, h, CREAM)
    _tekst(s, x + 0.1, y + 0.06, w - 0.2, 0.22, f"Zoom: {aar0} og {aar0 + 1}", 10.5, fed=True,
           farve=SAGE)
    raekker = [["Netto", "Til dato", f"Rest {aar0}", f"{aar0 + 1}P"]]
    kald, udl = [0.0] * 3, [0.0] * 3
    for f in r["fonde"]:
        ytd = f["aar"].get(aar0, {})
        kom = {a["aar"]: a for a in kommende(p["fonde"][f["fond"]]["linjer"], aar0, 2)}
        k = [ytd.get("kald", 0.0)] + [kom.get(a, {}).get("kald", 0.0) for a in (aar0, aar0 + 1)]
        u = [ytd.get("udlodning", 0.0)] + [kom.get(a, {}).get("udlodning", 0.0)
                                           for a in (aar0, aar0 + 1)]
        kald = [a + b for a, b in zip(kald, k)]
        udl = [a + b for a, b in zip(udl, u)]
        raekker.append([f["fond"]] + [beloeb(b - a) for a, b in zip(k, u)])
    i_alt = len(raekker)
    raekker.append(["I alt"] + [beloeb(b - a) for a, b in zip(kald, udl)])
    raekker.append(["Heraf kald"] + [beloeb(-a) for a in kald])
    raekker.append(["Heraf udlodninger"] + [beloeb(b) for b in udl])
    top = y + 0.36
    raekke_h = min(0.28, (y + h - 0.1 - top) / len(raekker))
    _tabel(s, x + 0.1, top, w - 0.2, raekker, bredder=[1.35, 0.6, 0.6, 0.6],
           just=[V, H, H, H], raekke_h=raekke_h, pt=8, hoved=True, totaler=(i_alt,))


def _zoombaand(s, x, y, w, h, n, i):
    """Bånd bag kategori i og i + 1 i et diagram med fast tegneflade (ZOOM_FLADE)."""
    fx, fy, fb, fh = ZOOM_FLADE
    slot = w * fb / n
    _bjaelke(s, x + w * fx + slot * i, y + h * fy, slot * 2, h * fh + 0.2, CREAM)


def akkumuleret_afkast(prs, r, p):
    """Akkumuleret afkast ved årets udgang stablet pr. fond med porteføljens samlede afkast som
    linje (arkets række 128-136 og diagram 5)."""
    s = _slide(prs, r, "Akkumuleret afkast", _enhed(p, "beløb i mio. DKK"))
    fod = Fodnoter()
    fod.generel(_aar_note(r), "Akkumuleret afkast = udlodninger + NAV - indbetalinger.",
                _vaerdi_note(r), _metode_note(), _handel_note(r))
    t, slut = r["total"], p["total"][-1]
    _fliser(s, [("Afkast i dag", beloeb(t["udloddet_dkk"] - t["betalt_dkk"]
                                        + t["markedsvaerdi_dkk"])),
                (f"Afkast {p['slut_aar']}", beloeb(slut["afkast_akk"])),
                (f"TVPI {p['slut_aar']}", gange(_total_tvpi(p))),
                (f"IRR {p['slut_aar']}", pct(p["total_irr"])),
                (f"DPI {p['slut_aar']}", gange(slut["dpi"]))])
    linjer = p["total"]
    kat = [_aar_label(a, r) for a in linjer]
    y = KURVE_Y + 0.05
    _tekst(s, X0, y, X1 - X0, 0.22, "Akkumuleret afkast ved årets udgang pr. fond", 11, fed=True)
    _kombi(s, X0, y + 0.24, X1 - X0, fod.y() - 0.08 - y - 0.24, kat,
           _pr_fond(r, p, linjer, "afkast_akk"),
           [(_serie(p, "I alt"), [_mio(a["afkast_akk"]) for a in linjer], SORT, False)])
    fod.tegn(s)
    return s


def _foerste(linjer, betingelse, slut_aar):
    a = next((a for a in linjer if betingelse(a)), None)
    return str(a["aar"]) if a else f"efter {slut_aar}"


def indbetaling_dpi(prs, r, p):
    """Indbetalingsprocent og DPI ved årets udgang pr. fond og i alt (arkets række 118-153)."""
    s = _slide(prs, r, "Indbetalingsgrad og DPI", _enhed(p, "i procent og gange"))
    fod = Fodnoter()
    fod.generel(_aar_note(r), "Indbetalingsgrad = indbetalt i forhold til tilsagn. "
                "DPI = udloddet i forhold til indbetalt.", _metode_note(), _handel_note(r))
    t, linjer = r["total"], p["total"]
    _fliser(s, [("Indbetalt i dag", pct(t["indbetalt_pct"], 0)),
                ("Resttilsagn i dag", beloeb(t["resttilsagn_dkk"])),
                ("DPI i dag", gange(t["dpi"])),
                (f"Indbetalt {p['slut_aar']}", pct(linjer[-1]["indbetalt_pct"], 0)),
                ("DPI over 1,0x fra", _foerste(linjer, lambda a: (a["dpi"] or 0) >= 1,
                                               p["slut_aar"]))])
    kat = [_aar_label(a, r) for a in linjer]
    farver = _farver(r)
    y = KURVE_Y + 0.05
    w = (X1 - X0 - 0.4) / 2
    hoejde = fod.y() - 0.08 - y - 0.24
    for i, (overskrift, felt, talformat) in enumerate(
            (("Indbetalingsgrad ved årets udgang", "indbetalt_pct", "0%"),
             ("DPI ved årets udgang", "dpi", '0.0"x"'))):
        serier = []
        for f, res in p["fonde"].items():
            aar = {a["aar"]: a for a in res["linjer"]}
            serier.append((f, [round(aar[a["aar"]][felt], 4)
                               if a["aar"] in aar and aar[a["aar"]][felt] is not None else None
                               for a in linjer], farver[f], False))
        serier.append(("I alt", [round(a[felt], 4) if a[felt] is not None else None
                                 for a in linjer], SORT, False))
        x = X0 + i * (w + 0.4)
        _tekst(s, x, y, w, 0.22, overskrift, 11, fed=True)
        _linjediagram(s, x, y + 0.24, w, hoejde, kat, serier, talformat)
    fod.tegn(s)
    return s


def aarligt_afkast(prs, r, p):
    """Årligt afkast pr. fond i procent og i DKK samt CAGR ved horisonten (arkets række
    165-180 og 212-218)."""
    aar0 = r["dato"].year
    s = _slide(prs, r, "Årligt afkast pr. fond", _enhed(p, "afkast i procent og mio. DKK"))
    fod = Fodnoter()
    cagr_m = fod.maerke("Gennemsnitligt årligt afkast fra første indbetaling til fonden er "
                        "afviklet.")
    fod.generel(_aar_note(r), "Afkast i DKK.", _metode_note())
    aarene = [a for a in p["total"] if a["aar"] >= aar0 - 1]
    hoved = ["Fond"] + [_aar_label(a, r) for a in aarene]

    def raekke(navn, linjer, felt, fmt):
        aar = {a["aar"]: a for a in linjer}
        return [navn] + [fmt(aar[a["aar"]][felt]) if a["aar"] in aar else IKKE_OPLYST
                         for a in aarene]

    procent = [hoved + ["CAGR til exit" + cagr_m]]
    dkk = [hoved]
    for f, res in p["fonde"].items():
        procent.append(raekke(f, res["linjer"], "afkast_aar", pct) + [pct(res["linjer"][-1]["cagr"])])
        dkk.append(raekke(f, res["linjer"], "afkast_aar_dkk", beloeb))
    procent.append(raekke("I alt", p["total"], "afkast_aar", pct) + [IKKE_OPLYST])
    dkk.append(raekke("I alt", p["total"], "afkast_aar_dkk", beloeb))
    n = len(aarene)
    rh = min(0.24, (fod.y() - Y_TOP - 0.9) / (len(procent) + len(dkk)))
    pt = 8 if rh >= 0.22 else 7.5
    y, fuld = Y_TOP, [1.8] + [0.7] * n + [0.8]
    for overskrift, raekker, bredder in (("Afkast i procent", procent, fuld),
                                         ("Afkast i mio. DKK", dkk, fuld[:-1])):
        _tekst(s, X0, y, X1 - X0, 0.22, overskrift, 10.5, fed=True, farve=SAGE)
        # samme kolonnebredder i begge tabeller, så årene står under hinanden
        _tabel(s, X0, y + 0.28, (X1 - X0) * sum(bredder) / sum(fuld), raekker, bredder=bredder,
               just=[V] + [H] * (len(bredder) - 1), raekke_h=rh, pt=pt, hoved=True, total=True,
               zebra=True)
        y += 0.28 + rh * len(raekker) + 0.17
    fod.tegn(s)
    return s


def _aar_tal(v):
    """År med dansk komma og kun de decimaler, der er brug for: 10, 9,75, 12,5."""
    return style._dk(v, 0 if v == int(v) else 2 if v * 2 != int(v * 2) else 1)


def forudsaetninger(prs, r, p, cfg):
    """Bilag: forudsætningerne pr. fond. Med den interne metode kun vækst og RC/RD; med den nye
    metode også TA-profilerne og scenarierne."""
    intern = p["motor"] == "excel"
    s = _slide(prs, r, "Bilag: Forudsætninger", "satser pr. år")
    gyldig = sorted({fs["gyldig_fra"] for fs in p["forudsaetninger"].values()
                     if fs.get("gyldig_fra")})
    fod = Fodnoter("Kilde: Petersen & Partners' forventninger, bl.a. ud fra fondenes egne meldinger"
                   + (f". Senest opdateret {gyldig[-1]:%d.%m.%Y}." if gyldig else "."))
    afv_tekst = "Særligt fastsat for denne investor."
    y = Y_TOP
    if not intern:
        hoved = ["Fond", "Profil", "Vækst", "Løbetid", "Kaldsrater pr. leveår", "Kald til år",
                 "Bow", "Løbende udlodning"]
        raekker = [hoved]
        for f in r["fonde"]:
            fs = p["forudsaetninger"][f["fond"]]
            ta, afv = fs["ta"], fs["afvigelser"]
            m = lambda *k, afv=afv: (fod.maerke(afv_tekst)
                                     if any(x in afv or f"ta.{x}" in afv for x in k) else "")
            raekker.append([f["fond"], fs["profil"] + m("profil"),
                            pct(fs["vaekst"], 0) + m("vaekst"),
                            f"{_aar_tal(fs['loebetid_aar'])} år" + m("loebetid_aar"),
                            " / ".join(pct(x, 0) for x in ta["kaldsrater"]) + m("kaldsrater"),
                            (_aar_tal(ta["kald_til_aar"]) if ta.get("kald_til_aar") else "-")
                            + m("kald_til_aar"),
                            style._dk(ta["bow"], 1) + m("bow"),
                            pct(ta["udbytte"], 0) + m("udbytte")])
        _tekst(s, X0, Y_TOP, X1 - X0, 0.22, "Takahashi-Alexander", 10.5, fed=True,
               farve=SAGE)
        _tabel(s, X0, Y_TOP + 0.3, X1 - X0, raekker,
               bredder=[1.8, 1.3, 0.7, 0.7, 2.4, 0.8, 0.6, 1.1],
               just=[V, V, H, H, V, H, H, H], raekke_h=0.25, pt=8.5, hoved=True, zebra=True)
        y = Y_TOP + 0.3 + 0.25 * len(raekker) + 0.2
    aarene = list(range(r["dato"].year, p["slut_aar"] + 1))
    # uden TA-tabellen står væksten (bruges af begge metoder) her
    vk = lambda t: [t] if intern else []
    rcrd = [["Fond"] + vk("Vækst i NAV") + [""] + [str(a) for a in aarene]]
    for f in r["fonde"]:
        fs = p["forudsaetninger"][f["fond"]]
        m = {k: fod.maerke(afv_tekst) if intern and any(x == k or x.startswith(f"{k}.")
                                                        for x in fs["afvigelser"]) else ""
             for k in ("vaekst", "excel")}
        rcrd.append([f["fond"] + m["excel"]] + vk(pct(fs["vaekst"], 0) + m["vaekst"]) + ["Kald"]
                    + [pct(fs["rc"].get(a), 0) if fs["rc"].get(a) else "-" for a in aarene])
        rcrd.append([""] + vk("") + ["Udlodning"]
                    + [pct(fs["rd"].get(a), 0) if fs["rd"].get(a) else "-" for a in aarene])
    _tekst(s, X0, y, X1 - X0, 0.22, ("" if intern else "P&P's prognose: ")
           + "Forventede kald i procent af tilsagnet og udlodninger i procent af NAV året før",
           10.5, fed=True, farve=SAGE)
    rh = min(0.26 if intern else 0.2, (fod.y() - y - 0.4) / len(rcrd))
    _tabel(s, X0, y + 0.3, X1 - X0, rcrd,
           bredder=[1.8] + vk(0.8) + [0.8] + [0.65] * len(aarene),
           just=[V] + vk(H) + [V] + [H] * len(aarene), raekke_h=rh,
           pt=7.5 if rh < 0.2 else 8, hoved=True)
    fod.generel("Udlodning på 100 % = fonden er afviklet.")
    uden_exit = [a.split(":")[0] for a in p.get("advarsler") or []]
    if uden_exit:
        fod.generel(f"{', '.join(uden_exit)} forventes først afviklet efter {p['slut_aar']}.")
    fod.tegn(s)
    return s


def _scenarietekst(cfg):
    """Scenariernes ændringer i forhold til basis, til metodesiden."""
    ud = []
    for k, v in (cfg.get("scenarier") or {}).items():
        if k == "basis":
            continue
        dele = [f"vækst {'+' if v.get('vaekst', 0) >= 0 else ''}{pct(v.get('vaekst', 0), 0)}",
                f"bow x {style._dk(v.get('bow', 1), 1)}",
                f"løbende udlodning x {style._dk(v.get('udbytte', 1), 2)}"]
        if "kaldsrater" in v:
            dele.append(f"kaldsrater x {style._dk(v['kaldsrater'], 1)}")
        ud.append(f"{v.get('navn', k)}: {', '.join(dele)}")
    return "; ".join(ud)


def metode(prs, r, p, cfg):
    """Bilag: metode og definitioner i tekst. Her står det, der er for teknisk til fodnoterne;
    Takahashi-Alexander kun i de supplerende slides."""
    s = _slide(prs, r, "Bilag: Metode og definitioner", "")
    intern = p["motor"] == "excel"
    ks = [f["fond"] for f in r["fonde"] if f.get("ejerandel_grundlag") == "indbetalt"]
    punkter = [
        ("Data.", "Tilsagn, kapitalkald, udlodninger og handler med andele samt fondenes "
         "kvartalsvise NAV er registreret hos Petersen & Partners. Valutakurser er fra Danmarks "
         "Nationalbank."),
        ("NAV og markedsværdi.", "Investorens NAV er ejerandelen gange fondens egenkapital i "
         "seneste fondsregnskab. Markedsværdien er seneste NAV plus kapitalkald og minus "
         "udlodninger siden da, omregnet til dagens kurs."
         + (f" I {', '.join(ks)} er ejerandelen investorens andel af fondens samlede "
            "indbetalinger." if ks else "")),
        ("Indbetalt og resttilsagn.", "Indbetalt er den del af tilsagnet, der er kaldt, og "
         "resttilsagnet er den del, der ikke er. Kontante betalinger kan afvige på grund af rabat "
         "og renteudligning ved indtræden."),
        ("IRR, TVPI og DPI.", "IRR er det årlige afkast, når der tages højde for, hvornår pengene "
         "er betalt. TVPI er udlodninger plus markedsværdi i forhold til indbetalt. DPI er "
         "udlodninger i forhold til indbetalt. CAGR er TVPI omregnet til en årlig rente."),
        ("Afkast pr. kvartal og år.", "Ændringen i NAV plus udlodninger og minus indbetalinger i "
         "perioden, i forhold til NAV ved periodens start. Kvartalerne er lagt sammen med rentes "
         "rente, og porteføljen er vægtet efter fondenes NAV."),
        ("Prognose." if intern else "P&P's prognose.", "Kapitalkald er en andel af tilsagnet og "
         "udlodninger en andel af NAV året før. Andelene er fastsat pr. fond og år ud fra "
         "fondenes egne meldinger om forventet likviditet. NAV vokser med P&P's forventede "
         "afkast for fonden. Satserne står under Forudsætninger."),
    ]
    if not intern:
        punkter.append(
            ("Takahashi-Alexander.", "Anerkendt standardmodel, hvor kapitalkald er en andel af "
             "resttilsagnet, og udlodninger er en andel af NAV, der stiger med fondens alder "
             "(bow angiver hvor sent). NAV vokser med samme forventede afkast, og modellen er "
             "tilpasset P&P's prognose for hver fond. Scenarier i forhold til basis: "
             + _scenarietekst(cfg) + "."))
    punkter += [
        ("Valuta.", "Fremtidige beløb er omregnet med dagens kurs. Gennemførte betalinger er "
         "omregnet med kursen på betalingsdagen, så indbetalingsgraden i DKK kan afvige lidt fra "
         "den i fondens valuta."),
        ("Forbehold.", "Prognosen er et skøn. Faktiske kald, udlodninger og afkast afhænger af "
         "forvalternes beslutninger og markedsudviklingen og kan afvige væsentligt."),
    ]
    _punkter(s, X0, Y_TOP, X1 - X0, Y_NOTER - Y_TOP, punkter, pt=10)
    return s


def sammenligning(prs, r, p):
    """Bilag: TA-prognosen mod P&P's prognose (den interne metode): netto pr. år og TVPI/IRR
    pr. fond."""
    if p["motor"] != "ta" or not p.get("excel"):
        return None
    s = _slide(prs, r, "Bilag: To prognosemetoder", "beløb i mio. DKK")
    fod = Fodnoter()
    fod.generel(_aar_note(r), "TA = Takahashi-Alexander.", _metode_note())
    hoved = ["Fond", "TVPI, TA", "TVPI, P&P", "IRR, TA", "IRR, P&P"]
    raekker = [hoved]
    for f in r["fonde"]:
        ta, ex = p["fonde"][f["fond"]], p["excel"][f["fond"]]
        raekker.append([f["fond"], gange(ta["tvpi"]), gange(ex["tvpi"]), pct(ta["irr"]),
                        pct(ex["irr"])])
    w = 4.2
    _tabel(s, X0, Y_TOP, w, raekker, bredder=[1.8, 0.8, 0.8, 0.8, 0.8], just=[V, H, H, H, H],
           raekke_h=0.3, pt=8.5, hoved=True, zebra=True)
    aar0 = r["dato"].year
    ta = [a for a in p["total"] if a["aar"] >= aar0]
    ex = {a["aar"]: a for a in p["excel_total"]}
    kat = [_aar_label(a, r) for a in ta]
    x = X0 + w + 0.4
    _tekst(s, x, Y_TOP, X1 - x, 0.22, "Netto cash flow pr. år", 11, fed=True)
    _kombi(s, x, Y_TOP + 0.24, X1 - x, fod.y() - 0.08 - Y_TOP - 0.24, kat,
           [("Takahashi-Alexander", [_mio(a["netto"]) for a in ta], SAGE, True),
            ("P&P's prognose", [_mio(ex[a["aar"]]["netto"]) if a["aar"] in ex else None
                               for a in ta], TAUPE, True)], [], stablet=False)
    fod.tegn(s)
    return s


def valutafoelsomhed(prs, r, p, cfg):
    """Bilag: prognosens følsomhed for et kursstød på fondsvalutaerne (den nye metode)."""
    stoed = (cfg.get("generelt") or {}).get("valutastoed", 0.10)
    raekker_v = valuta_raekker(r, p, stoed)
    if not raekker_v:
        return None
    aar0, slut = r["dato"].year, p["slut_aar"]
    s = _slide(prs, r, "Bilag: Valutafølsomhed",
               _enhed(p, f"kursændring på ±{pct(stoed, 0)}, beløb i mio. DKK"))
    fod = Fodnoter()
    fod.generel("Viser fremtidige beløb; gennemførte betalinger påvirkes ikke.", _kursnote(r))
    total = {k: sum(x[k] for x in raekker_v) for k in ("markedsvaerdi", "netto", "nav")}
    mv_i_alt = r["total"]["markedsvaerdi_dkk"]
    med_nav = abs(total["nav"]) >= 0.05e6          # fondene er typisk udloddet ved horisonten
    felter = ["markedsvaerdi", "netto"] + (["nav"] if med_nav else [])
    navne = {"markedsvaerdi": "Markedsværdi", "netto": f"Netto cash flow {aar0}-{slut}",
             "nav": f"NAV {slut}"}
    _fliser(s, [("Markedsværdi i fremmed valuta", pct(deling(total["markedsvaerdi"], mv_i_alt), 0))]
            + [(f"{navne[k]}, ±{pct(stoed, 0)}", "±" + beloeb(abs(stoed * total[k])))
               for k in felter])
    hoved = ["Valuta", "Dagskurs"] + [t for k in felter for t in (navne[k], "±")]
    raekker = [hoved]
    for x in raekker_v + [dict(valuta="I alt", **total)]:
        kurs = r["kurser"].get(x["valuta"])
        raekker.append([x["valuta"], style._dk(kurs["kurs"], 4) if kurs else ""]
                       + [t for k in felter for t in (beloeb(x[k]), beloeb(abs(stoed * x[k])))])
    _tekst(s, X0, KURVE_Y + 0.05, X1 - X0, 0.22, "Fremtidige beløb i DKK pr. valuta og ændringen "
           f"ved en kursændring på {pct(stoed, 0)}", 10.5, fed=True, farve=SAGE)
    _tabel(s, X0, KURVE_Y + 0.35, X1 - X0, raekker, bredder=[1.2, 1.0] + [1.6, 0.9] * len(felter),
           just=[V] + [H] * (len(hoved) - 1), raekke_h=0.3, pt=9, hoved=True, total=True,
           zebra=True)
    fod.tegn(s)
    return s


def backtest(prs, r, tidligere):
    """Bilag: en tidligere gemt prognose mod de faktiske kald og udlodninger siden."""
    if not tidligere:
        return None
    bt = backtest_raekker(tidligere, r)
    motorer = [m for m in ("ta", "excel") if m in tidligere["motorer"]]
    navne = {"ta": "TA", "excel": "P&P"}
    s = _slide(prs, r, "Bilag: Prognose mod faktisk",
               f"prognosen pr. {bt['fra']:%d.%m.%Y} mod faktiske betalinger til "
               f"{bt['til']:%d.%m.%Y}, beløb i mio. DKK")
    fod = Fodnoter()
    fod.generel("TA = Takahashi-Alexander. Prognosen er fordelt jævnt over året.", _handel_note(r))
    t = bt["total"]
    netto = lambda x, m: x[f"{m}_udlodning"] - x[f"{m}_kald"]
    fliser = [("Kald, faktisk", beloeb(t["faktisk_kald"])),
              ("Udlodninger, faktisk", beloeb(t["faktisk_udlodning"])),
              ("Netto, faktisk", beloeb(netto(t, "faktisk")))]
    fliser += [(f"Netto, forventet ({navne[m]})", beloeb(netto(t, m))) for m in motorer]
    _fliser(s, fliser)
    hoved = ["Fond", "Kald, faktisk"] + [f"Kald, {navne[m]}" for m in motorer]
    hoved += ["Udlodning, faktisk"] + [f"Udlodning, {navne[m]}" for m in motorer]
    hoved += ["Netto, faktisk"] + [f"Afvigelse, {navne[m]}" for m in motorer]
    raekker = [hoved]
    for x in bt["fonde"] + [t]:
        raekker.append([x["fond"], beloeb(x["faktisk_kald"])]
                       + [beloeb(x[f"{m}_kald"]) for m in motorer]
                       + [beloeb(x["faktisk_udlodning"])]
                       + [beloeb(x[f"{m}_udlodning"]) for m in motorer]
                       + [beloeb(netto(x, "faktisk"))]
                       + [beloeb(netto(x, "faktisk") - netto(x, m)) for m in motorer])
    fod.generel("Afvigelse = faktisk netto - forventet netto.")
    n = len(hoved) - 1
    _tekst(s, X0, KURVE_Y + 0.05, X1 - X0, 0.22, "Kald, udlodninger og netto pr. fond i perioden",
           10.5, fed=True, farve=SAGE)
    rh = min(0.28, (fod.y() - KURVE_Y - 0.5) / len(raekker))
    _tabel(s, X0, KURVE_Y + 0.35, X1 - X0, raekker, bredder=[1.8] + [0.9] * n,
           just=[V] + [H] * n, raekke_h=rh, pt=8.5 if rh >= 0.25 else 8, hoved=True, total=True,
           zebra=True)
    fod.tegn(s)
    return s


# ---------- sidefod ----------

def sidefod(prs, investor_navn):
    """"Investor | Side n" nederst til højre på hver indholdsslide (masterens slidenummerfelt)."""
    layout = prs.slide_layouts[L_TEKST]
    ph_layout = next(ph for ph in layout.placeholders
                     if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER)
    for nr, s in enumerate(prs.slides, start=1):
        if s.slide_layout != layout:
            continue
        s.shapes.clone_placeholder(ph_layout)
        ph = next(ph for ph in s.placeholders
                  if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER)
        mst.sidefod_bredde(ph)
        para = ph.text_frame.paragraphs[0]
        navn = para.add_run()
        navn.text, navn.font.bold = investor_navn, True
        para.add_run().text = " | Side "
        felt = para._p.makeelement(qn("a:fld"), {"id": f"{{{uuid.uuid4()}}}".upper(),
                                                 "type": "slidenum"})
        felt.append(para._p.makeelement(qn("a:rPr"), {"lang": "da-DK"}))
        tekst = para._p.makeelement(qn("a:t"), {})
        tekst.text = str(nr)
        felt.append(tekst)
        para._p.append(felt)
