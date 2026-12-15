"""Kører prognosemotorerne på en investors data (fra data.hent) med forudsætningerne.

Begge motorer giver samme form pr. fond, i DKK:
    linjer: [{aar, prognose, kald, udlodning, netto, nav}]  (faktiske år + prognoseår)
    irr, tvpi, dpi ved horisonten (inkl. NAV ved horisonten som slutværdi)
Indeværende år er faktisk ÅTD + resten af året (ta), eller hele året fra arket (excel; ÅTD
og resten af året vises som i arket).
"""
from datetime import date

from . import prognose_excel, prognose_ta
from .forudsaetninger import for_fond, kontroller_rc_rd
from .noegletal import deling, multipler, xirr


def _historik(f, til_aar):
    return [dict(aar=a, prognose=False, kald=v["kald"], udlodning=v["udlodning"],
                 netto=v["udlodning"] - v["kald"], nav=v["nav"])
            for a, v in sorted(f["aar"].items()) if a < til_aar]


def ta_fond(f, fs, dato, slut_aar, scenarie=None):
    """Takahashi-Alexander for én fond i DKK (dagskurs).

    Returnerer dict(linjer, kvartaler, irr, tvpi, dpi, slut_nav).
    """
    p = prognose_ta.scenarie(fs["ta"], scenarie)
    kv = prognose_ta.fremskriv(dato, date(slut_aar, 12, 31), f["resttilsagn"],
                               f["markedsvaerdi_valuta"], f["vintage_dato"], fs["loebetid_aar"], p)
    spot = f["spot"]
    pr_aar = {a["aar"]: a for a in prognose_ta.pr_aar(kv, spot)}
    linjer = _historik(f, dato.year)
    ytd = f["aar"].get(dato.year, dict(kald=0.0, udlodning=0.0))
    for aar in range(dato.year, slut_aar + 1):
        a = pr_aar.get(aar, dict(kald=0.0, udlodning=0.0, nav=f["markedsvaerdi_dkk"]))
        kald, udl = a["kald"], a["udlodning"]
        if aar == dato.year:
            kald, udl = kald + ytd["kald"], udl + ytd["udlodning"]
        linjer.append(dict(aar=aar, prognose=True, kald=kald, udlodning=udl, netto=udl - kald,
                           nav=a["nav"], kald_rest=a["kald"], udlodning_rest=a["udlodning"]))
    flows = [(b[0], b[2]) for b in f["betalinger"]]
    flows += [(q["dato"], (q["udlodning"] - q["kald"]) * spot) for q in kv]
    slut_nav = kv[-1]["nav"] * spot if kv else f["markedsvaerdi_dkk"]
    flows.append((date(slut_aar, 12, 31), slut_nav))
    indbetalt = sum(x["kald"] for x in linjer)
    udloddet = sum(x["udlodning"] for x in linjer)
    return dict(linjer=linjer, kvartaler=kv, irr=xirr(flows), slut_nav=slut_nav,
                **multipler(indbetalt, udloddet, slut_nav))


def excel_fond(f, fs, dato, slut_aar, excel_kompatibel=True):
    """Excel-arkets metode for én fond i DKK."""
    foerste = min(f["aar"], default=dato.year)
    aar = list(range(foerste, slut_aar + 1))
    historik = {a: v for a, v in f["aar"].items() if a < dato.year}
    kald_val = {a: v["kald_valuta"] for a, v in historik.items()}
    rest = f["resttilsagn_dkk"] + f["aar"].get(dato.year, {}).get("kald", 0.0)
    linjer = prognose_excel.fremskriv(
        aar, dato.year, historik, f["tilsagn_dkk"], fs["vaekst"], f["vintage"], fs["rc"], fs["rd"],
        aktiv=bool(f["fond_nav_dkk"]), tilsagn_valuta=f["tilsagn"], kald_valuta_hist=kald_val,
        resttilsagn_dkk=rest, excel_kompatibel=excel_kompatibel)
    kpi = prognose_excel.noegletal(linjer, f["tilsagn_dkk"], f["tilsagn"],
                                   excel_kompatibel=excel_kompatibel)
    ytd = f["aar"].get(dato.year, dict(kald=0.0, udlodning=0.0))
    for a in linjer:
        if a["aar"] == dato.year:
            a.update(kald_ytd=ytd["kald"], udlodning_ytd=ytd["udlodning"],
                     kald_rest=a["kald"] - ytd["kald"], udlodning_rest=a["udlodning"] - ytd["udlodning"])
    slut_nav = linjer[-1]["nav"]
    flows = [(b[0], b[2]) for b in f["betalinger"]]
    flows += [(date(a["aar"], 12, 31), a.get("udlodning_rest", a["udlodning"])
               - a.get("kald_rest", a["kald"])) for a in linjer if a["prognose"]]
    flows.append((date(slut_aar, 12, 31), slut_nav))
    return dict(linjer=linjer, irr=xirr(flows), irr_arket=kpi["irr"], arket=kpi,
                slut_nav=slut_nav, **multipler(kpi["indbetalt"], kpi["udloddet"], slut_nav))


def summer(linjer_pr_fond):
    """Fondenes linjer lagt sammen pr. år; resten af indeværende år (kald_rest,
    udlodning_rest) summeres også, hvor en fond har det."""
    alle = [a for linjer in linjer_pr_fond for a in linjer]
    med_rest = {a["aar"] for a in alle if "kald_rest" in a}
    ud = {}
    for a in alle:
        s = ud.setdefault(a["aar"], dict(aar=a["aar"], prognose=a["prognose"], kald=0.0,
                                         udlodning=0.0, netto=0.0, nav=0.0))
        for k in ("kald", "udlodning", "netto", "nav"):
            s[k] += a[k]
        if a["aar"] in med_rest:
            for k in ("kald", "udlodning"):
                s[f"{k}_rest"] = s.get(f"{k}_rest", 0.0) + a.get(f"{k}_rest", a[k])
    return [ud[k] for k in sorted(ud)]


def kumuler(linjer, tilsagn=None, cagr=True):
    """Kumulerede og afledte rækker som arkets række 90-218, lagt i linjerne: akkumuleret
    likviditet og afkast, TVPI, DPI, indbetalingsprocent (kun med tilsagn), årligt afkast i
    DKK og procent og CAGR (TVPI omregnet til årlig rente fra første år med indbetaling; efter
    exit står CAGR fast på exitårets, hvor arket viser tomt). cagr=False for porteføljen i
    alt: arket har ingen samlet CAGR, og over alle fondenes år siger den intet."""
    kk = ku = 0.0
    nav_foer = start = None
    antal = 0
    for i, a in enumerate(linjer):
        kk += a["kald"]
        ku += a["udlodning"]
        if start is None and kk:
            start = i
        aktiv = bool(nav_foer or a["nav"] or a["kald"] or a["udlodning"])
        if start is not None and aktiv:
            antal = i - start + 1
        tvpi = deling(a["nav"] + ku, kk)
        afkast_dkk = a["nav"] - nav_foer + a["udlodning"] - a["kald"] if i and aktiv else None
        a.update(kum_kald=kk, kum_udlodning=ku, kum_likviditet=ku - kk,
                 afkast_akk=ku - kk + a["nav"], tvpi=tvpi, dpi=deling(ku, kk),
                 indbetalt_pct=deling(kk, tilsagn) if tilsagn else None,
                 afkast_aar_dkk=afkast_dkk,
                 afkast_aar=deling(afkast_dkk, nav_foer) if i and nav_foer else None,
                 cagr=tvpi ** (1 / antal) - 1 if cagr and tvpi and tvpi > 0 else None)
        nav_foer = a["nav"]
    return linjer


def prognose(r, cfg, motor=None, scenarie=None):
    """Prognosen for alle investorens fonde.

    Returnerer dict(motor, scenarie, slut_aar, fonde={fond: resultat}, total=[linjer],
    forudsaetninger={fond: anvendte}, scenarier={navn: total-linjer} (kun ta)).
    """
    g = cfg.get("generelt") or {}
    motor = motor or g.get("motor", "ta")
    scenarie = scenarie or g.get("scenarie", "basis")
    dato = r["dato"]
    slut_aar = dato.year + g.get("horisont_aar", 10) - 1
    fs = {f["fond"]: for_fond(cfg, f["fond"], r["navn"]) for f in r["fonde"]}
    advarsler = kontroller_rc_rd(r, fs, slut_aar)
    scen = cfg.get("scenarier") or {}

    def koer(m, s):
        if m == "excel":
            return {f["fond"]: excel_fond(f, fs[f["fond"]], dato, slut_aar) for f in r["fonde"]}
        return {f["fond"]: ta_fond(f, fs[f["fond"]], dato, slut_aar, scen.get(s))
                for f in r["fonde"]}

    fonde = koer(motor, scenarie)
    for f in r["fonde"]:
        kumuler(fonde[f["fond"]]["linjer"], f["tilsagn_dkk"])
    total = kumuler(summer(res["linjer"] for res in fonde.values()), r["total"]["tilsagn_dkk"],
                    cagr=False)
    ud = dict(motor=motor, scenarie=scenarie, scenarie_navn=scen.get(scenarie, {}).get("navn"),
              scenarienavne={k: v.get("navn", k) for k, v in scen.items()},
              slut_aar=slut_aar, fonde=fonde, total=total, forudsaetninger=fs,
              advarsler=advarsler)
    ud["total_irr"] = _total_irr(r, fonde, motor, slut_aar)
    if motor == "ta":
        ud["scenarier"] = {s: summer(x["linjer"] for x in koer("ta", s).values()) for s in scen}
    ud["excel"] = koer("excel", None) if motor == "ta" else fonde
    ud["excel_total"] = summer(x["linjer"] for x in ud["excel"].values())
    return ud


def _total_irr(r, fonde, motor, slut_aar):
    flows = [(b[0], b[2]) for f in [*r["fonde"], *r.get("solgte", [])] for b in f["betalinger"]]
    for f in r["fonde"]:
        res = fonde[f["fond"]]
        if motor == "ta":
            flows += [(q["dato"], (q["udlodning"] - q["kald"]) * f["spot"]) for q in res["kvartaler"]]
        else:
            flows += [(date(a["aar"], 12, 31), a.get("udlodning_rest", a["udlodning"])
                       - a.get("kald_rest", a["kald"])) for a in res["linjer"] if a["prognose"]]
        flows.append((date(slut_aar, 12, 31), res["slut_nav"]))
    return xirr(flows)


def kommende(linjer, aar, antal=3):
    """Forventede kald og udlodninger: resten af indeværende år og de næste år (DKK).

    [{aar, kald, udlodning, netto}] for aar..aar+antal-1; i indeværende år kun resten.
    """
    ud = []
    for a in linjer:
        if aar <= a["aar"] < aar + antal:
            kald = a.get("kald_rest", a["kald"]) if a["aar"] == aar else a["kald"]
            udl = a.get("udlodning_rest", a["udlodning"]) if a["aar"] == aar else a["udlodning"]
            ud.append(dict(aar=a["aar"], kald=kald, udlodning=udl, netto=udl - kald))
    return ud


def likviditetsbehov(linjer, aar):
    """Det største akkumulerede likviditetsbehov fra i dag: (beløb <= 0, år) for den laveste
    sum af netto cash flow fra resten af indeværende år og frem; (0.0, None) uden behov."""
    kum, behov, behov_aar = 0.0, 0.0, None
    for a in kommende(linjer, aar, antal=len(linjer)):
        kum += a["netto"]
        if kum < behov:
            behov, behov_aar = kum, a["aar"]
    return behov, behov_aar


def valutafoelsomhed(r, p, stoed):
    """Prognosens følsomhed for valutakursen (den nye metode regner i fondens valuta x
    dagskurs, så alt fremtidigt i DKK er lineært i kursen).

    [{valuta, markedsvaerdi, netto, nav}] pr. valuta (ikke DKK) i DKK ved dagskurs, hvor netto
    er fremtidigt netto cash flow til horisonten og nav er NAV ved horisonten; ændringen ved
    et kursstød på +-stoed er stoed x tallene.
    """
    aar0 = r["dato"].year
    ud = {}
    for f in r["fonde"]:
        if f["valuta"] == "DKK":
            continue
        res = p["fonde"][f["fond"]]
        v = ud.setdefault(f["valuta"], dict(valuta=f["valuta"], markedsvaerdi=0.0, netto=0.0,
                                            nav=0.0))
        v["markedsvaerdi"] += f["markedsvaerdi_dkk"]
        v["netto"] += sum(a["netto"] for a in kommende(res["linjer"], aar0, len(res["linjer"])))
        v["nav"] += res["slut_nav"]
    return [dict(x, stoed=stoed) for _, x in sorted(ud.items())]


def snapshot(r, prognoser):
    """Prognosens fremtidige betalinger pr. motor og fond (DKK), så en senere kørsel kan
    sammenligne med de faktiske (backtest). prognoser = {motor: prognose()}; datoer som tekst.

    dict(investor, dato, motorer={motor: {fond: [(fra, til, kald, udlodning)]}},
    forudsaetninger={fond: gyldig_fra}): beløbene for perioden fra (ekskl.) til til (inkl.),
    dvs. et kvartal (ta) eller resten af året (excel); forudsaetninger er datoen for den
    revision af databasens vækst og RC/RD, prognosen bygger på.
    """
    dato = r["dato"]
    motorer = {}
    for m, p in prognoser.items():
        motorer[m] = {}
        for f in r["fonde"]:
            res = p["fonde"][f["fond"]]
            if m == "ta":
                flows, fra = [], dato
                for q in res["kvartaler"]:
                    flows.append((fra, q["dato"], q["kald"] * f["spot"],
                                  q["udlodning"] * f["spot"]))
                    fra = q["dato"]
            else:
                flows = [(max(dato, date(a["aar"] - 1, 12, 31)), date(a["aar"], 12, 31),
                          a["kald"], a["udlodning"])
                         for a in kommende(res["linjer"], dato.year, len(res["linjer"]))]
            motorer[m][f["fond"]] = [(fra.isoformat(), til.isoformat(), k, u)
                                     for fra, til, k, u in flows]
    gyldig = {}
    for p in prognoser.values():
        for fond, fs in (p.get("forudsaetninger") or {}).items():
            if fs.get("gyldig_fra"):
                gyldig[fond] = fs["gyldig_fra"].isoformat()
    return dict(investor=r["navn"], dato=dato.isoformat(), motorer=motorer,
                forudsaetninger=gyldig)


def _andel(fra, til, periode_fra, periode_til):
    """Den del af perioden (periode_fra, periode_til], der ligger i (fra, til], efter dage."""
    dage = (periode_til - periode_fra).days
    overlap = (min(til, periode_til) - max(fra, periode_fra)).days
    return max(0, overlap) / dage if dage > 0 else 0.0


def backtest(tidligere, r):
    """En tidligere prognose (snapshot) mod de faktiske betalinger fra dens dato til i dag.

    Prognosens beløb pr. periode fordeles jævnt over periodens dage, så en del af et kvartal
    eller år tæller forholdsmæssigt med. Returnerer dict(fra, til, fonde=[{fond,
    faktisk_kald, faktisk_udlodning, <motor>_kald, <motor>_udlodning}], total={...}).
    """
    fra, til = date.fromisoformat(tidligere["dato"]), r["dato"]
    alle = {f["fond"]: f for f in [*r["fonde"], *r.get("solgte", [])]}
    fonde = sorted({*alle, *(fond for m in tidligere["motorer"].values() for fond in m)},
                   key=lambda fond: list(alle).index(fond) if fond in alle else len(alle))
    raekker = []
    for fond in fonde:
        bet = [b for b in alle[fond]["betalinger"] if fra < b[0] <= til] if fond in alle else []
        x = dict(fond=fond, faktisk_kald=-sum(b[2] for b in bet if b[2] < 0),
                 faktisk_udlodning=sum(b[2] for b in bet if b[2] > 0))
        for m, pr_fond in tidligere["motorer"].items():
            andele = [(_andel(fra, til, date.fromisoformat(y[0]), date.fromisoformat(y[1])), y)
                      for y in pr_fond.get(fond, [])]
            x[f"{m}_kald"] = sum(a * y[2] for a, y in andele)
            x[f"{m}_udlodning"] = sum(a * y[3] for a, y in andele)
        raekker.append(x)
    total = {k: sum(x[k] for x in raekker) for k in (raekker[0] if raekker else {}) if k != "fond"}
    return dict(fra=fra, til=til, fonde=raekker, total=dict(fond="I alt", **total))
