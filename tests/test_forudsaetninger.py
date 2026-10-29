import copy

import pytest

from prognosemodel import forudsaetninger as fu
from prognosemodel.data import FONDSORDEN


@pytest.fixture(scope="module")
def cfg():
    return fu.indlaes()


def test_alle_fonde_har_forudsaetninger(cfg):
    for fond in FONDSORDEN:
        f = fu.for_fond(cfg, fond)
        assert 0 < f["vaekst"] < 0.5
        assert f["ta"]["loebetid_aar"] == f["loebetid_aar"]


def test_investorafvigelse(cfg):
    c = copy.deepcopy(cfg)
    c["investorer"] = {"Test ApS": {"Maritime": {"vaekst": 0.05, "ta": {"bow": 3.0}}}}
    fu.valider(c)
    f = fu.for_fond(c, "Maritime", "Test ApS")
    assert f["vaekst"] == 0.05 and f["ta"]["vaekst"] == 0.05 and f["ta"]["bow"] == 3.0
    assert f["afvigelser"] == ["ta.bow", "vaekst"]
    assert fu.for_fond(c, "Maritime", "Anden")["vaekst"] == cfg["fonde"]["Maritime"]["vaekst"]


@pytest.mark.parametrize("aendring", [
    lambda c: c["fonde"]["Maritime"].update(vækst=0.1),                      # stavefejl
    lambda c: c["fonde"]["Maritime"]["excel"]["rd"].update({2030: 1.5}),     # sats > 1
    lambda c: c["fonde"]["Maritime"]["ta"].update(profil="Ukendt"),
    lambda c: c["generelt"].update(motor="magi"),
    lambda c: c["generelt"].update(scenarie="ukendt"),
])
def test_fejl_fanges(cfg, aendring):
    c = copy.deepcopy(cfg)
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


def test_aarets_satser_er_gyldige(cfg):
    """Den gældende yaml har satser for i år eller senere og Exit for alle fonde."""
    aar0 = 2026
    for fond, f in cfg["fonde"].items():
        rd = f["excel"]["rd"]
        assert any(a >= aar0 for a in (*f["excel"]["rc"], *rd)), fond
        assert any(v >= 1 for v in rd.values()), fond
