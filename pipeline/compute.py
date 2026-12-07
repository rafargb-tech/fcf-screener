"""Calcula historial FCF y señales de las 5 trampas a partir de data/sec/*.json.
Salida: data/fcf_metrics.json  {ticker: {...}}
"""
import json, os, glob, math
from statistics import median

BASE = os.path.join(os.path.dirname(__file__), "..", "data")
YEARS = 7  # años que se guardan para la ficha


def by_year(series):
    """{fecha_fin: v} -> {año fiscal: v}; año fiscal = año de cierre (cierres en enero cuentan como año anterior)."""
    out = {}
    for end, v in series.items():
        y, m = int(end[:4]), int(end[5:7])
        fy = y - 1 if m <= 1 else y
        if fy not in out or end > out[fy][0]:
            out[fy] = (end, v)
    return {k: v[1] for k, v in out.items()}, {k: v[0] for k, v in out.items()}


def cagr(a, b, n):
    if a is None or b is None or a <= 0 or b <= 0 or n <= 0:
        return None
    return (b / a) ** (1 / n) - 1


def r(x, d=4):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, d)


def compute(d):
    s = d["series"]
    S = {k: by_year(v)[0] for k, v in s.items()}
    ends = by_year(s.get("cfo", {}))[1]
    if not S.get("cfo"):
        return {"error": "sin flujo operativo en XBRL"}
    years = sorted(S["cfo"])
    last = years[-1]
    hist = []
    for y in years:
        cfo = S["cfo"].get(y)
        capex = S["capex"].get(y)
        sw = S.get("capex_sw", {}).get(y)
        if sw:
            capex = (capex or 0) + sw
        fcf = cfo - capex if (cfo is not None and capex is not None) else None
        sh = S["shares"].get(y)
        if not sh and S.get("eps", {}).get(y) and S["ni"].get(y):
            sh = S["ni"][y] / S["eps"][y]  # respaldo: beneficio / BPA diluido
        rev = S["rev"].get(y)
        da = S["da"].get(y)
        dar, dap, dinv, dop = (S[k].get(y) for k in ("d_ar", "d_ap", "d_inv", "d_opcap"))
        if any(v is not None for v in (dar, dap, dinv)):
            wc = -(dar or 0) + (dap or 0) - (dinv or 0)
        elif dop is not None:
            wc = -dop
        else:
            wc = None
        hist.append({
            "y": y, "end": ends.get(y), "cfo": cfo, "capex": capex, "fcf": fcf, "rev": rev, "ni": S["ni"].get(y),
            "da": da, "sh": sh, "fcfps": (fcf / sh) if (fcf is not None and sh) else None,
            "wc": wc, "sbc": S["sbc"].get(y), "bb": S["buyback"].get(y), "div": S["dividends"].get(y),
        })
    # normalizar splits entre ejercicios: saltos de acciones ~enteros (2:1, 3:1, 10:1, inversos)
    for i in range(len(hist) - 1, 0, -1):
        a, b = hist[i - 1]["sh"], hist[i]["sh"]
        if not a or not b:
            continue
        ratio = b / a
        f = None
        if ratio >= 1.8 and abs(ratio / round(ratio) - 1) < 0.08:
            f = round(ratio)
        elif ratio <= 0.55 and abs((1 / ratio) / round(1 / ratio) - 1) < 0.08:
            f = 1 / round(1 / ratio)
        if f:
            for h in hist[:i]:
                if h["sh"]:
                    h["sh"] *= f
                    h["fcfps"] = h["fcf"] / h["sh"] if h["fcf"] is not None else None
    H = {h["y"]: h for h in hist}
    L = H[last]
    out = {"fy": last, "fy_end": L["end"], "filed": d.get("filed_last"), "name": d.get("name"), "cik": d.get("cik")}
    gaps = []
    if L["capex"] is None:
        gaps.append("capex no etiquetado")
    if L["sh"] is None:
        gaps.append("acciones no etiquetadas")
    if L["rev"] is None:
        gaps.append("ingresos no etiquetados")
    out["gaps"] = gaps
    # vigencia del dato
    out["stale"] = last < 2025

    def g(y, k):
        h = H.get(y)
        return h.get(k) if h else None

    fcf, fcf3 = g(last, "fcf"), g(last - 3, "fcf")
    ps, ps3 = g(last, "fcfps"), g(last - 3, "fcfps")
    sh, sh3 = g(last, "sh"), g(last - 3, "sh")
    out["fcf"] = fcf
    out["fcfps"] = ps
    out["fcf_cagr3"] = r(cagr(fcf3, fcf, 3))
    out["fcfps_cagr3"] = r(cagr(ps3, ps, 3))
    out["fcf_cagr5"] = r(cagr(g(last - 5, "fcf"), fcf, 5))
    out["sh_cagr3"] = r(cagr(sh3, sh, 3))
    rev = L["rev"]
    out["fcf_margin"] = r(fcf / rev) if (fcf is not None and rev) else None
    prev_m = [g(y, "fcf") / g(y, "rev") for y in (last - 1, last - 2, last - 3)
              if g(y, "fcf") is not None and g(y, "rev")]
    out["fcf_margin_prev3"] = r(sum(prev_m) / len(prev_m)) if prev_m else None
    # años con FCF/acción al alza (últimos 4 cambios)
    ups, n = 0, 0
    for y in range(last - 3, last + 1):
        a, b = g(y - 1, "fcfps"), g(y, "fcfps")
        if a is not None and b is not None:
            n += 1
            ups += b > a
    out["fcfps_up_years"] = ups
    out["fcfps_up_n"] = n
    pos = [g(y, "fcf") for y in range(last - 4, last + 1) if g(y, "fcf") is not None]
    out["fcf_pos_5y"] = sum(1 for v in pos if v > 0)
    out["fcf_n_5y"] = len(pos)

    # ---- Trampa 1: recorte de capex
    cr = L["capex"] / rev if (L["capex"] is not None and rev) else None
    prev_cr = [g(y, "capex") / g(y, "rev") for y in (last - 1, last - 2, last - 3)
               if g(y, "capex") is not None and g(y, "rev")]
    pcr = sum(prev_cr) / len(prev_cr) if prev_cr else None
    cda = L["capex"] / L["da"] if (L["capex"] is not None and L["da"]) else None
    out["capex_rev"], out["capex_rev_prev3"], out["capex_da"] = r(cr), r(pcr), r(cda)
    t1 = "na"
    if cr is not None and pcr:
        drop = cr / pcr - 1
        out["capex_rev_chg"] = r(drop)
        if drop <= -0.25 and (cda is None or cda < 1.0):
            t1 = "rojo"
        elif drop <= -0.25 or (cda is not None and cda < 0.6):
            t1 = "ambar"
        else:
            t1 = "verde"
    out["t1"] = t1

    # ---- Trampa 2: FCF no recurrente (salto aislado / inconsistencia)
    prior = [g(y, "fcf") for y in (last - 1, last - 2, last - 3) if g(y, "fcf") is not None]
    t2 = "na"
    if fcf is not None and len(prior) >= 2:
        med = median(prior)
        prev_rev = [g(y, "rev") for y in (last - 1, last - 2, last - 3) if g(y, "rev")]
        rev_ratio = rev / median(prev_rev) if (rev and prev_rev) else 1.0
        # salto de FCF que no acompaña a las ventas
        jump = (fcf / med) / rev_ratio if (med > 0 and rev_ratio > 0) else None
        out["fcf_jump"] = r(jump)
        if fcf <= 0:
            t2 = "rojo"
        elif jump is not None and jump >= 1.6:
            t2 = "rojo"
        elif (jump is not None and jump >= 1.35) or out["fcf_pos_5y"] < out["fcf_n_5y"]:
            t2 = "ambar"
        elif med <= 0:
            t2 = "ambar"
        else:
            t2 = "verde"
    out["t2"] = t2

    # ---- Trampa 3: capital de trabajo
    t3 = "na"
    if L["wc"] is not None and fcf and fcf > 0:
        share = L["wc"] / fcf
        out["wc_share"] = r(share)
        t3 = "rojo" if share >= 0.25 else "ambar" if share >= 0.12 else "verde"
    out["t3"] = t3

    # ---- Trampa 4: recompras sin crecimiento
    t4 = "na"
    fc, pc, sc = out["fcf_cagr3"], out["fcfps_cagr3"], out["sh_cagr3"]
    if fc is not None and pc is not None and sc is not None:
        gap = pc - fc
        out["bb_gap"] = r(gap)
        if fc <= 0.02 and gap >= 0.02:
            t4 = "rojo"
        elif gap >= 0.03 and pc > 0 and gap / pc >= 0.4:
            t4 = "ambar"
        else:
            t4 = "verde"
    out["t4"] = t4

    # ---- Trampa 5 (parte medida): comportamiento en recesiones previas
    dd = []
    for a, b in ((2008, 2009), (2019, 2020)):
        fa, fb = g(a, "fcf"), g(b, "fcf")
        if fa and fa > 0 and fb is not None:
            dd.append({"y": b, "chg": r(fb / fa - 1)})
    out["recession_dd"] = dd
    worst = min((x["chg"] for x in dd), default=None)
    out["recession_worst"] = worst
    neg_any = any(h["fcf"] is not None and h["fcf"] < 0 for h in hist[-8:])
    out["fcf_neg_8y"] = neg_any

    # ---- Deuda
    def inst(k):
        return by_year(s.get(k, {}))[0].get(last)
    debt = sum(v for v in (inst("ltd"), inst("std"), inst("cp")) if v)
    cash = sum(v for v in (inst("cash"), inst("sti")) if v)
    out["net_debt"] = debt - cash if (debt or cash) else None
    out["nd_fcf"] = r(out["net_debt"] / fcf, 2) if (out["net_debt"] is not None and fcf and fcf > 0) else None
    # crecimiento y calidad (para los filtros del artículo 3)
    ni, ni3 = L["ni"], g(last - 3, "ni")
    eps = (ni / L["sh"]) if (ni is not None and L["sh"]) else None
    eps3 = (ni3 / g(last - 3, "sh")) if (ni3 is not None and g(last - 3, "sh")) else None
    out["eps"] = eps
    out["eps_cagr3"] = r(cagr(eps3, eps, 3))
    out["rev_cagr3"] = r(cagr(g(last - 3, "rev"), rev, 3))
    out["net_margin"] = r(ni / rev) if (ni is not None and rev) else None
    op = S.get("opinc", {}).get(last)
    pt, tx = S.get("pretax", {}).get(last), S.get("tax", {}).get(last)
    tr = min(max(tx / pt, 0.0), 0.35) if (pt and tx is not None and pt > 0) else 0.21
    eq = inst("equity")
    ic = eq + debt if eq is not None else None  # capital invertido = patrimonio + deuda (sin restar caja)
    out["roic"] = r(op * (1 - tr) / ic) if (op is not None and ic and ic > 0) else None
    out["shares_last"] = L["sh"]
    out["sbc_fcf"] = r(L["sbc"] / fcf) if (L["sbc"] and fcf and fcf > 0) else None
    out["hist"] = [{k: (r(v / 1e6, 1) if isinstance(v, (int, float)) and k not in ("y", "fcfps", "end") else v)
                    for k, v in h.items()} | {"fcfps": r(h["fcfps"], 3)} for h in hist[-YEARS:]]
    return out


if __name__ == "__main__":
    res = {}
    for f in sorted(glob.glob(os.path.join(BASE, "sec", "*.json"))):
        d = json.load(open(f))
        t = d["ticker"]
        if d.get("error"):
            res[t] = {"error": d["error"]}
            continue
        try:
            res[t] = compute(d)
        except Exception as e:  # noqa
            res[t] = {"error": f"cálculo: {e}"}
    json.dump(res, open(os.path.join(BASE, "fcf_metrics.json"), "w"))
    ok = [t for t, v in res.items() if not v.get("error")]
    print("compute: ok", len(ok), "sin datos", len(res) - len(ok))
