from datetime import date

import db_forudsaetninger
import pytest

from prognosemodel import forudsaetninger as fu
from prognosemodel.data import FONDSORDEN


@pytest.fixture(scope="module")
def cfg():
    return db_forudsaetninger.cfg()


def test_alle_fonde_har_forudsaetninger(cfg):
    for fond in FONDSORDEN:
        f = fu.for_fond(cfg, fond)
        assert 0 < f["vaekst"] < 0.5
        assert f["ta"]["loebetid_aar"] == f["loebetid_aar"]
        assert f["gyldig_fra"] == db_forudsaetninger.GYLDIG_FRA


def test_investorafvigelse(cfg):
    c = fu.indlaes()
    c["investorer"] = {"Test ApS": {"Maritime": {"vaekst": 0.05, "ta": {"bow": 3.0}}}}
    c = fu.med_database(fu.valider(c), db_forudsaetninger.raekker())
    f = fu.for_fond(c, "Maritime", "Test ApS")
    assert f["vaekst"] == 0.05 and f["ta"]["vaekst"] == 0.05 and f["ta"]["bow"] == 3.0
    assert f["afvigelser"] == ["ta.bow", "vaekst"]
    assert fu.for_fond(c, "Maritime", "Anden")["vaekst"] == cfg["fonde"]["Maritime"]["vaekst"]


@pytest.mark.parametrize("aendring", [
    lambda c: c["fonde"]["Maritime"].update(vækst=0.1),                      # stavefejl
    lambda c: c["fonde"]["Maritime"].update(vaekst=0.1),        # vækst hører til databasen
    lambda c: c["investorer"].update(X={"Maritime": {"excel": {"rd": {2030: 1.5}}}}),  # > 1
    lambda c: c["fonde"]["Maritime"]["ta"].update(profil="Ukendt"),
    lambda c: c["generelt"].update(motor="magi"),
    lambda c: c["generelt"].update(scenarie="ukendt"),
])
def test_fejl_fanges(aendring):
    c = fu.indlaes()
    aendring(c)
    with pytest.raises(ValueError):
        fu.valider(c)


def _rc_rd(rc, rd, mv=100.0, rest=0.0):
    r = dict(dato=__import__("datetime").date(2026, 10, 1),
             fonde=[dict(fond="X", markedsvaerdi_dkk=mv, resttilsagn_dkk=rest)])
    return r, {"X": dict(rc=rc, rd=rd)}


def test_rc_rd_kontrol(cfg):
    r, fs = _rc_rd({2026: 0.1}, {2028: 0.5, 2030: 1.0})
    assert fu.kontroller_rc_rd(r, fs, 2035) == []
    r, fs = _rc_rd({}, {2028: 0.5})                         # ingen Exit i prognosen
    assert "ingen Exit" in fu.kontroller_rc_rd(r, fs, 2035)[0]
    r, fs = _rc_rd({2024: 0.1}, {2025: 0.5})                # ikke rullet frem
    with pytest.raises(ValueError, match="rul satserne frem"):
        fu.kontroller_rc_rd(r, fs, 2035)
    r, fs = _rc_rd({}, {}, mv=0.0)                          # intet tilbage: ingen kontrol
    assert fu.kontroller_rc_rd(r, fs, 2035) == []


def test_yaml_har_ikke_databasens_satser():
    """Vækst og RC/RD står kun i databasen; yaml'en har dem ikke (kun investorafvigelser)."""
    for fond, f in fu.indlaes()["fonde"].items():
        assert not {"vaekst", "excel"} & set(f), fond


def test_med_database():
    rk = db_forudsaetninger.raekker()
    c = fu.med_database(fu.indlaes(), rk)
    m = c["fonde"]["Maritime"]
    assert m["vaekst"] == 0.14 and m["gyldig_fra"] == db_forudsaetninger.GYLDIG_FRA
    assert m["excel"]["rc"] == {2026: 0.10, 2027: 0.13, 2028: 0.20, 2029: 0.20}
    assert 2026 not in m["excel"]["rd"]          # år uden sats tages ikke med
    assert m["ta"]["profil"] == "Maritime"       # yaml'ens del er uændret
    for fond, f in c["fonde"].items():           # satser for i år eller senere og Exit
        assert any(v >= 1 for v in f["excel"]["rd"].values()), fond


def test_med_database_afviser_ugyldige_satser():
    rk = db_forudsaetninger.raekker()
    rk.loc[(rk["fond"] == "Maritime") & (rk["aar"] == 2034), "rd"] = 1.5
    with pytest.raises(ValueError, match="Maritime"):
        fu.med_database(fu.indlaes(), rk)
    rk = db_forudsaetninger.raekker()
    rk.loc[rk.index[0], "gyldig_fra"] = date(2026, 10, 18)   # to revisioner
    with pytest.raises(ValueError, match="revision"):
        fu.med_database(fu.indlaes(), rk)


def test_fond_uden_databasens_satser():
    with pytest.raises(ValueError, match="databasen"):
        fu.for_fond(fu.indlaes(), "Maritime")
