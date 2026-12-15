"""Databasens forudsætninger (internal.prognosis_*) som sql/forudsaetninger.sql returnerer dem,
så testene kører uden database: revisionen gældende fra 30.11.2026."""
from datetime import date

import pandas as pd

from prognosemodel import forudsaetninger

GYLDIG_FRA = date(2026, 11, 30)

# fond: (vækst, investeringsperiode, løbetid, RC {år: sats}, RD {år: sats})
SATSER = {
    "Private Equity I": (0.10, 5, 10, {},
                         {2027: 0.15, 2028: 0.40, 2029: 0.40, 2030: 0.50, 2031: 0.80, 2032: 1.0}),
    "Private Equity II": (0.11, 5, 10, {2026: 0.18, 2027: 0.10},
                          {2029: 0.10, 2030: 0.35, 2031: 0.50, 2032: 0.60, 2033: 0.80,
                           2034: 1.0}),
    "Private Credit I": (0.11, 6, 10, {}, {2027: 0.30, 2028: 0.50, 2029: 0.80, 2030: 1.0}),
    "Private Credit II": (0.12, 7, 10, {2026: 0.15, 2027: 0.25, 2028: 0.05},
                          {2028: 0.10, 2029: 0.30, 2030: 0.30, 2031: 0.30, 2032: 0.60,
                           2033: 0.80, 2034: 0.80, 2035: 1.0}),
    "Maritime": (0.14, 4, 10, {2026: 0.10, 2027: 0.13, 2028: 0.20, 2029: 0.20},
                 {2029: 0.20, 2030: 0.40, 2031: 0.50, 2032: 0.50, 2033: 0.50, 2034: 1.0}),
    "FoF": (0.12, 4, 12, {2026: 0.19, 2027: 0.20, 2028: 0.20, 2029: 0.15, 2030: 0.05},
            {2030: 0.04, 2031: 0.10, 2032: 0.10, 2033: 0.20, 2034: 0.20, 2035: 1.0}),
}


def raekker():
    rk = []
    for fond, (vaekst, ip, lt, rc, rd) in SATSER.items():
        for aar in sorted({*rc, *rd}):
            rk.append(dict(fond=fond, gyldig_fra=GYLDIG_FRA, vaekst=vaekst,
                           investeringsperiode_aar=float(ip), loebetid_fond_aar=float(lt),
                           aar=aar, rc=rc.get(aar, 0.0), rd=rd.get(aar, 0.0)))
    return pd.DataFrame(rk)


def cfg():
    """yaml'en plus databasens satser, som forudsaetninger.hent giver dem."""
    return forudsaetninger.med_database(forudsaetninger.indlaes(), raekker())
