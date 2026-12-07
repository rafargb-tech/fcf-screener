"""Une métricas SEC + precios + clasificación + régimen macro en data/app_data.json"""
import json, os, csv, datetime as dt
import pandas as pd

BASE = os.path.join(os.path.dirname(__file__), "..", "data")

EXCLUDE_IND = {"Banks - Diversified", "Banks - Regional", "Capital Markets", "Mortgage Finance",
               "Financial Conglomerates", "REIT - Mortgage"}  # + todas las "Insurance - *"
LENDERS = {"COF", "SYF", "AXP", "ALLY", "SOFI", "OMF", "UPST"}
CYC_HIGH = {"Energy", "Basic Materials"}
CYC_MID = {"Consumer Cyclical", "Industrials", "Real Estate", "Financial"}
CYC_MID_IND = {"Semiconductors", "Semiconductor Equipment & Materials", "Auto Manufacturers", "Computer Hardware",
               "Airlines", "Residential Construction", "Steel", "Oil & Gas E&P"}
SECTOR_ES = {"Technology": "Tecnología", "Healthcare": "Salud", "Financial": "Financiero",
             "Consumer Cyclical": "Consumo cíclico", "Consumer Defensive": "Consumo defensivo",
             "Industrials": "Industrial", "Energy": "Energía", "Basic Materials": "Materiales",
             "Communication Services": "Comunicaciones", "Utilities": "Utilities", "Real Estate": "Inmobiliario"}


def num(x, pct=False):
    x = (x or "").strip().replace(",", "")
    if not x or x == "-":
        return None
    try:
        v = float(x.rstrip("%"))
    except ValueError:
        return None
    return v / 100 if pct else v


def fred(s):
    d = pd.read_csv(os.path.join(BASE, "fred", f"{s}.csv"), parse_dates=["observation_date"])
    d = d.set_index("observation_date")[s]
    return pd.to_numeric(d, errors="coerce").dropna()


def macro():
    dff, t10, t3m = fred("DFF"), fred("DGS10"), fred("T10Y3M")
    hy, un, sahm = fred("BAMLH0A0HYM2"), fred("UNRATE"), fred("SAHMREALTIME")
    cpi, ip = fred("CPIAUCSL"), fred("INDPRO")
    now = dff.index[-1]
    cpi_y = (cpi.pct_change(12) * 100).dropna()
    ip_y = (ip.pct_change(12) * 100).dropna()
    dff6 = dff.iloc[-1] - dff[dff.index <= now - pd.DateOffset(months=6)].iloc[-1]
    dff12 = dff.iloc[-1] - dff[dff.index <= now - pd.DateOffset(months=12)].iloc[-1]
    hy_low12 = hy[hy.index >= hy.index[-1] - pd.DateOffset(months=12)].min()
    un3 = un.iloc[-3:].mean()
    un3_prev = un.iloc[-6:-3].mean()
    un_low12 = un.iloc[-12:].min()
    sahm_max12 = sahm.iloc[-12:].max()
    inv12 = (t3m[t3m.index >= t3m.index[-1] - pd.DateOffset(months=12)] < 0).any()
    ind = {
        "fed_funds": round(dff.iloc[-1], 2), "fed_6m": round(dff6, 2), "fed_12m": round(dff12, 2),
        "t10": round(t10.iloc[-1], 2), "t10y3m": round(t3m.iloc[-1], 2), "curve_inv_12m": bool(inv12),
        "hy": round(hy.iloc[-1], 2), "hy_vs_low12": round(hy.iloc[-1] - hy_low12, 2),
        "unrate": round(un.iloc[-1], 1), "un_trend": round(un3 - un3_prev, 2), "sahm": round(sahm.iloc[-1], 2),
        "cpi_yoy": round(cpi_y.iloc[-1], 2), "indpro_yoy": round(ip_y.iloc[-1], 2),
        "dates": {"fed": str(dff.index[-1].date()), "t10": str(t10.index[-1].date()), "hy": str(hy.index[-1].date()),
                  "unrate": str(un.index[-1].date()), "cpi": str(cpi.index[-1].date()),
                  "indpro": str(ip.index[-1].date())},
    }
    late = []
    if dff6 >= 0.25: late.append("La Fed ha subido tipos en los últimos 6 meses")
    if cpi_y.iloc[-1] > 3.5: late.append(f"Inflación al {cpi_y.iloc[-1]:.1f}% interanual, por encima del 3,5%")
    if inv12 or t3m.iloc[-1] < 0.5: late.append("Curva 10A-3M invertida o casi plana en el último año")
    if hy.iloc[-1] - hy_low12 >= 0.5: late.append(f"Diferencial high yield +{hy.iloc[-1]-hy_low12:.2f} pp desde su mínimo de 12 meses")
    if un.iloc[-1] <= un_low12 + 0.1: late.append("Desempleo en mínimos de 12 meses (mercado laboral tensionado)")
    early = []
    if dff12 <= -0.75: early.append("La Fed ha bajado ≥75 pb en 12 meses")
    if t3m.iloc[-1] > 1.0: early.append("Curva 10A-3M con pendiente >1 pp")
    if sahm_max12 >= 0.5 and sahm.iloc[-1] < 0.5: early.append("Regla de Sahm activada hace menos de un año y ya desactivada")
    if sahm.iloc[-1] >= 0.5:
        regime = "Recesión Temprana" if un3 - un3_prev > 0 else "Recesión Tardía"
        why = [f"Regla de Sahm en {sahm.iloc[-1]:.2f} (≥0,5)",
               "el desempleo sigue subiendo" if un3 - un3_prev > 0 else "el desempleo ya no sube"]
    elif len(early) >= 2:
        regime, why = "Expansión Temprana", early
    elif len(late) >= 2:
        regime, why = "Expansión Tardía", late
    else:
        regime, why = "Expansión Temprana", early or ["Sin señales claras de fin de ciclo"]
    real10 = t10.iloc[-1] - cpi_y.iloc[-1]
    ind["real10"] = round(real10, 2)
    ind["rates_high"] = bool(t10.iloc[-1] >= 4.5)
    return {"regime": regime, "why": why, "late_signals": late, "early_signals": early, "ind": ind}


def main():
    m = json.load(open(os.path.join(BASE, "fcf_metrics.json")))
    fv = list(csv.DictReader(open(os.path.join(BASE, "finviz.csv"))))
    rows = []
    for f in fv:
        t, sector, ind = f["Ticker"], f["Sector"], f["Industry"]
        v = m.get(t) or m.get(t.replace("-", ".")) or {"error": "sin datos SEC"}
        row = {"t": t, "n": f["Company"], "sec": SECTOR_ES.get(sector, sector), "sub": ind, "country": f["Country"],
               "idx": f["Index"], "px": num(f["Price"]), "mcap": (num(f["Market Cap"]) or 0) * 1e6 or None,
               "pfcf": num(f["P/Free Cash Flow"]), "roic": num(f["Return on Invested Capital"], True),
               "net_margin": num(f["Profit Margin"], True), "eps_cagr3": num(f["EPS Growth Past 3 Years"], True),
               "rev_cagr3": num(f["Sales Growth Past 3 Years"], True)}
        if v.get("error") or not v.get("fy"):
            row["err"] = "No presenta 10-K ante la SEC (emisor extranjero)" if f["Country"] != "USA" else \
                "Sin historial suficiente en los 10-K (salida a bolsa o reorganización reciente)"
            rows.append(row)
            continue
        if v.get("stale"):
            row["err"] = f"Último 10-K disponible es del ejercicio {v['fy']}: dato desfasado"
            rows.append(row)
            continue
        if ind in EXCLUDE_IND or ind.startswith("Insurance"):
            row["excl"] = "Banco, aseguradora o bróker: el FCF no mide su negocio"
        row.update({k: v.get(k) for k in (
            "fy", "fy_end", "fcf", "fcfps", "fcf_cagr3", "fcfps_cagr3", "fcf_cagr5", "sh_cagr3", "fcf_margin",
            "fcf_margin_prev3", "fcfps_up_years", "fcfps_up_n", "fcf_pos_5y", "fcf_n_5y", "capex_rev",
            "capex_rev_prev3", "capex_rev_chg", "capex_da", "fcf_jump", "wc_share", "bb_gap", "recession_dd",
            "recession_worst", "fcf_neg_8y", "net_debt", "nd_fcf", "sbc_fcf", "t1", "t2", "t3", "t4", "gaps", "cik", "hist")})
        row["fcf_yield_fy"] = round(v["fcf"] / row["mcap"], 4) if (v.get("fcf") and row["mcap"]) else None
        lvl = 2 if sector in CYC_HIGH else 1 if (sector in CYC_MID or ind in CYC_MID_IND) else 0
        reasons = []
        if lvl == 2: reasons.append(f"sector {SECTOR_ES.get(sector, sector).lower()}")
        if lvl == 1: reasons.append("sector o industria sensible al ciclo")
        w = v.get("recession_worst")
        if (w is not None and w <= -0.30) or v.get("fcf_neg_8y"):
            lvl = min(2, lvl + 1)
            reasons.append("FCF cayó >30% en 2009/2020" if (w is not None and w <= -0.30) else "FCF negativo algún año reciente")
        if t in LENDERS:
            lvl = 2
            reasons.append("prestamista: el flujo operativo mezcla crédito")
        if ind.startswith("REIT"):
            reasons.append("REIT: mejor mirar AFFO")
        row["cyc"], row["cyc_why"] = lvl, reasons
        rows.append(row)
    data = {
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "universe": "Acciones cotizadas en EE. UU. con capitalización > $10B (Finviz)",
        "sources": {"universo y valoración": "Finviz Elite: precio, capitalización, P/FCF (12 meses), ROIC, margen neto, crecimiento de BPA y ventas a 3 años",
                    "historial de FCF y trampas": "SEC EDGAR, XBRL de los 10-K (companyfacts)",
                    "macro": "FRED (Reserva Federal de St. Louis)"},
        "macro": macro(),
        "rows": rows,
    }
    json.dump(data, open(os.path.join(BASE, "app_data.json"), "w"), separators=(",", ":"), allow_nan=False)
    print("build:", len(rows), "empresas · régimen", data["macro"]["regime"])
    print(os.path.getsize(os.path.join(BASE, "app_data.json")) // 1024, "KB")


if __name__ == "__main__":
    main()
