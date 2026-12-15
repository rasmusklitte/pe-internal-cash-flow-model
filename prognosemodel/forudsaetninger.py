"""Forudsætningerne: indlæsning, validering og opslag pr. investor og fond.

Den interne metodes satser (vækst og RC/RD pr. fond og år) står i PE-databasen
(internal.prognosis_*, skrives med peint i pe-internal-fund-data) og hentes gældende pr.
prognosedatoen (hent / med_database). Resten - TA-profiler, løbetider, scenarier, generelle
indstillinger og investorafvigelser - står i config/forudsaetninger.yaml.
"""
import copy
from datetime import date

import yaml

from .paths import FORUDSAETNINGER
from .prognose_ta import FELTER as TA_FELTER

TOP = {"generelt", "fonde", "profiler", "scenarier", "investorer"}
GENERELT = {"motor", "scenarie", "horisont_aar", "valutastoed", "backtest_min_dage"}
# fondene i yaml'en; vaekst og excel (RC/RD) kommer fra databasen (med_database)
FOND = {"loebetid_aar", "ta"}
# en investors afvigelser kan også overstyre databasens vækst og RC/RD
INVESTOR_FOND = FOND | {"vaekst", "excel"}
EXCEL = {"rc", "rd"}
TA_AFVIGELSER = {"profil", "kaldsrater", "kald_til_aar", "bow", "udbytte"}
PROFIL = {"kaldsrater", "kald_til_aar", "bow", "udbytte"}
SCENARIE = {"navn", "vaekst", "bow", "udbytte", "kaldsrater"}
MOTORER = ("ta", "excel")


def _ukendte(d, tilladte, hvor):
    ukendte = set(d or {}) - set(tilladte)
    if ukendte:
        raise ValueError(f"{hvor}: ukendte nøgler {', '.join(sorted(ukendte))}")


def _sats(v, hvor):
    if not isinstance(v, (int, float)) or not 0 <= v <= 1:
        raise ValueError(f"{hvor}: {v!r} skal være et tal mellem 0 og 1")


def _tjek_fond(f, hvor, profiler, tilladte=FOND):
    _ukendte(f, tilladte, hvor)
    if "vaekst" in f and not isinstance(f["vaekst"], (int, float)):
        raise ValueError(f"{hvor}.vaekst skal være et tal")
    ta = f.get("ta") or {}
    _ukendte(ta, TA_AFVIGELSER, f"{hvor}.ta")
    if "profil" in ta and ta["profil"] not in profiler:
        raise ValueError(f"{hvor}.ta: ukendt profil {ta['profil']!r}")
    for r in ta.get("kaldsrater", []):
        _sats(r, f"{hvor}.ta.kaldsrater")
    excel = f.get("excel") or {}
    _ukendte(excel, EXCEL, f"{hvor}.excel")
    for k in EXCEL:
        for aar, sats in (excel.get(k) or {}).items():
            if not isinstance(aar, int):
                raise ValueError(f"{hvor}.excel.{k}: årstal {aar!r} skal være et heltal")
            _sats(sats, f"{hvor}.excel.{k}[{aar}]")


def valider(cfg):
    _ukendte(cfg, TOP, "forudsaetninger")
    g = cfg.get("generelt") or {}
    _ukendte(g, GENERELT, "generelt")
    if g.get("motor", "ta") not in MOTORER:
        raise ValueError(f"generelt.motor skal være en af {MOTORER}")
    profiler = cfg.get("profiler") or {}
    for navn, p in profiler.items():
        _ukendte(p, PROFIL, f"profiler.{navn}")
        for r in p.get("kaldsrater", []):
            _sats(r, f"profiler.{navn}.kaldsrater")
    _sats(g.get("valutastoed", 0.10), "generelt.valutastoed")
    if not isinstance(g.get("backtest_min_dage", 90), int) or g.get("backtest_min_dage", 90) < 0:
        raise ValueError("generelt.backtest_min_dage skal være et heltal >= 0")
    scenarier = cfg.get("scenarier") or {}
    if g.get("scenarie", "basis") not in scenarier:
        raise ValueError(f"generelt.scenarie: ukendt scenarie {g.get('scenarie')!r}")
    for navn, s in scenarier.items():
        _ukendte(s, SCENARIE, f"scenarier.{navn}")
    for fond, f in (cfg.get("fonde") or {}).items():
        _tjek_fond(f, f"fonde.{fond}", profiler)
    for inv, fonde in (cfg.get("investorer") or {}).items():
        for fond, f in (fonde or {}).items():
            _tjek_fond(f, f"investorer.{inv}.{fond}", profiler, INVESTOR_FOND)
    return cfg


def indlaes(sti=FORUDSAETNINGER):
    with open(sti, encoding="utf-8") as fh:
        return valider(yaml.safe_load(fh) or {})


def med_database(cfg, rk):
    """cfg med den interne metodes satser fra databasen lagt ind under fonde.

    rk er sql/forudsaetninger.sql (én række pr. fond og år: fond, gyldig_fra, vaekst, aar, rc,
    rd). Hver fond får vaekst, excel.rc/rd (kun år med en sats) og gyldig_fra (revisionens
    dato); satserne valideres som i yaml'en.
    """
    ud = copy.deepcopy(cfg)
    fonde = ud.setdefault("fonde", {})
    for fond, g in rk.groupby("fond", sort=False):
        hvor = f"databasen ({fond})"
        if g["gyldig_fra"].nunique() != 1 or g["vaekst"].nunique() != 1:
            raise ValueError(f"{hvor}: mere end én revision pr. dato")
        if g["aar"].duplicated().any():
            raise ValueError(f"{hvor}: samme år flere gange")
        vaekst = float(g["vaekst"].iloc[0])
        if not -1 < vaekst < 1:
            raise ValueError(f"{hvor}: vækst {vaekst!r} er urimelig")
        excel = {"rc": {}, "rd": {}}
        for a in g.itertuples():
            for k in excel:
                sats = float(getattr(a, k))
                _sats(sats, f"{hvor}.{k}[{a.aar}]")
                if sats:
                    excel[k][int(a.aar)] = sats
        gyldig = g["gyldig_fra"].iloc[0]
        f = fonde.setdefault(fond, {})
        f.update(vaekst=vaekst, excel=excel,
                 gyldig_fra=gyldig if isinstance(gyldig, date) else date.fromisoformat(str(gyldig)[:10]))
    return ud


def hent(dato):
    """yaml'en plus databasens satser gældende pr. dato (læser databasen)."""
    from . import data
    rk = data.forudsaetninger(dato)
    if rk.empty:
        raise ValueError(f"Ingen forudsætninger i databasen (internal.prognosis_*) gældende pr. "
                         f"{dato:%d.%m.%Y}")
    return med_database(indlaes(), rk)


def _flet(a, b):
    ud = copy.deepcopy(a)
    for k, v in (b or {}).items():
        ud[k] = _flet(ud.get(k) or {}, v) if isinstance(v, dict) else copy.deepcopy(v)
    return ud


def for_fond(cfg, fond, investor=None):
    """De anvendte forudsætninger for én fond hos én investor.

    dict(vaekst, loebetid_aar, profil, ta (fulde TA-parametre), rc, rd, afvigelser), hvor
    afvigelser er de nøgler, investoren har overstyret.
    """
    basis = (cfg.get("fonde") or {}).get(fond)
    if basis is None:
        raise ValueError(f"Ingen forudsætninger for fonden {fond!r} i forudsaetninger.yaml")
    if "vaekst" not in basis:
        raise ValueError(f"Ingen vækst og RC/RD for fonden {fond!r} i databasen "
                         "(internal.prognosis_*) pr. prognosedatoen")
    egne = ((cfg.get("investorer") or {}).get(investor) or {}).get(fond) or {}
    f = _flet(basis, egne)
    ta = dict(f.get("ta") or {})
    profil = ta.pop("profil", None)
    profiler = cfg.get("profiler") or {}
    if profil not in profiler:
        raise ValueError(f"{fond}: ukendt eller manglende TA-profil {profil!r}")
    params = {**profiler[profil], **ta, "vaekst": f["vaekst"], "loebetid_aar": f["loebetid_aar"]}
    assert set(params) == set(TA_FELTER), set(TA_FELTER) ^ set(params)
    excel = f.get("excel") or {}
    afvig = sorted(_stier(egne))
    return dict(vaekst=f["vaekst"], loebetid_aar=f["loebetid_aar"], profil=profil, ta=params,
                rc=dict(excel.get("rc") or {}), rd=dict(excel.get("rd") or {}), afvigelser=afvig,
                gyldig_fra=basis.get("gyldig_fra"))


def kontroller_rc_rd(r, fs, slut_aar):
    """Tjek den interne metodes RC/RD-satser for investorens fonde (fs = for_fond pr. fond).

    Fejl, når en fond med markedsværdi eller resttilsagn ikke har satser for indeværende år
    eller senere (satserne er ikke rullet frem). Returnerer advarsler som tekst, når en fond med
    markedsværdi ikke når Exit (RD = 100 %) inden for prognosen.
    """
    aar0 = r["dato"].year
    advarsler = []
    for f in r["fonde"]:
        x = fs[f["fond"]]
        if not (f["markedsvaerdi_dkk"] or f["resttilsagn_dkk"] > 0.5):
            continue
        if not [a for a in (*x["rc"], *x["rd"]) if a >= aar0]:
            raise ValueError(f"{f['fond']}: ingen RC/RD-satser for {aar0} eller senere i "
                             "databasen (internal.prognosis_rate) - rul satserne frem med peint")
        exit_aar = [a for a, v in x["rd"].items() if v >= 1 and aar0 <= a <= slut_aar]
        if f["markedsvaerdi_dkk"] and not exit_aar:
            advarsler.append(f"{f['fond']}: ingen Exit (RD = 100 %) i {aar0}-{slut_aar} i den "
                             "interne metode")
    return advarsler


def _stier(d, forfra=""):
    for k, v in (d or {}).items():
        sti = f"{forfra}{k}"
        if isinstance(v, dict) and v and not all(isinstance(x, int) for x in v):
            yield from _stier(v, sti + ".")
        else:
            yield sti
