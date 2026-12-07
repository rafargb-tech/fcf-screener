"""Descarga companyfacts de la SEC y extrae series anuales (10-K) compactas por empresa.
Uso: python sec_extract.py tickers.txt [--force]   (un ticker por línea)
Reutiliza lo descargado hace menos de SEC_MAX_AGE_DAYS días (por defecto 7).
Salida: data/sec/<TICKER>.json
"""
import json, sys, time, os, threading
from datetime import date
from concurrent.futures import ThreadPoolExecutor
import requests

UA = {"User-Agent": "Cazadores del Profit research rafa@soyrgb.com"}
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "sec")
os.makedirs(OUT, exist_ok=True)

MAX_AGE = float(os.environ.get("SEC_MAX_AGE_DAYS", "7"))
UA = {"User-Agent": os.environ.get("SEC_USER_AGENT", UA["User-Agent"])}

# Reorganizaciones en holding: CIK nuevo sin historia -> CIK anterior
OVERRIDES = {"XOM": 34088}

# Conceptos (primer tag con datos gana, salvo los que se suman)
DUR = {
    "cfo": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment",
              "PaymentsToAcquireProductiveAssets",
              "PaymentsForCapitalImprovements",
              "PaymentsToAcquireOtherPropertyPlantAndEquipment",
              "PaymentsToAcquireOtherProductiveAssets",
              "PaymentsToExploreAndDevelopOilAndGasProperties",
              "PaymentsToAcquireOilAndGasPropertyAndEquipment"],
    "capex_sw": ["PaymentsToDevelopSoftware", "PaymentsForSoftware"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
           "DepreciationAndAmortization", "DepreciationAmortizationAndOther",
           "Depreciation", "DepreciationNonproduction"],
    "rev": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
            "SalesRevenueGoodsNet", "RevenuesNetOfInterestExpense"],
    "ni": ["NetIncomeLoss", "ProfitLoss"],
    "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding",
               "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
               "WeightedAverageNumberOfSharesOutstandingBasic"],
    "d_ar": ["IncreaseDecreaseInAccountsReceivable", "IncreaseDecreaseInReceivables",
             "IncreaseDecreaseInAccountsAndOtherReceivables", "IncreaseDecreaseInAccountsAndNotesReceivable"],
    "d_ap": ["IncreaseDecreaseInAccountsPayable", "IncreaseDecreaseInAccountsPayableAndAccruedLiabilities",
             "IncreaseDecreaseInAccountsPayableTrade"],
    "d_inv": ["IncreaseDecreaseInInventories"],
    "d_opcap": ["IncreaseDecreaseInOperatingCapital"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "buyback": ["PaymentsForRepurchaseOfCommonStock"],
    "dividends": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "amort_int": ["AmortizationOfIntangibleAssets"],
    "opinc": ["OperatingIncomeLoss"],
    "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "tax": ["IncomeTaxExpenseBenefit"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
}
INST = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "sti": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
            "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "ltd": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
            "LongTermDebt"],
    "std": ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "cp": ["CommercialPaper", "ShortTermBorrowings"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
}


def _d(s):
    y, m, d = s.split("-")
    return date(int(y), int(m), int(d))


def annual_series(facts, tags, duration=True, fill=False):
    """Devuelve {fecha_fin: valor} de 10-K anuales; por tag, primer tag con más cobertura reciente."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    best = None
    allser = []
    for t in tags:
        node = gaap.get(t)
        if not node:
            continue
        units = node.get("units", {})
        vals = units.get("USD") or units.get("shares") or units.get("USD/shares")
        if not vals:
            continue
        ser = {}
        for v in vals:
            if not str(v.get("form", "")).startswith("10-K"):
                continue
            end = v["end"]
            if duration:
                if "start" not in v:
                    continue
                days = (_d(end) - _d(v["start"])).days
                if days < 340 or days > 380:
                    continue
            # el más recientemente presentado gana (reexpresiones)
            prev = ser.get(end)
            if prev is None or v["filed"] > prev[1]:
                ser[end] = (v["val"], v["filed"])
        ser = {k: v[0] for k, v in ser.items()}
        if not ser:
            continue
        latest = max(ser)
        # preferir el tag con el dato más reciente; empate -> el que tiene más años
        score = (latest, len(ser))
        allser.append(ser)
        if best is None or score > best[0]:
            best = (score, ser, t)
    if not best:
        return ({}, None)
    if fill:  # rellenar años que faltan con los otros tags
        merged = {}
        for ser in allser:
            merged.update(ser)
        merged.update(best[1])
        return merged, best[2]
    return best[1], best[2]


def extract(ticker, cik):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
    for attempt in range(4):
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code == 200:
            break
        if r.status_code == 404:
            return {"ticker": ticker, "error": "sin XBRL"}
        time.sleep(2 + attempt * 3)
    else:
        return {"ticker": ticker, "error": f"http {r.status_code}"}
    facts = r.json()
    out = {"ticker": ticker, "fetched": time.time(), "cik": int(cik), "name": facts.get("entityName"), "series": {}, "tags": {}}
    for k, tags in DUR.items():
        s, t = annual_series(facts, tags, True, fill=k in ("rev", "shares", "capex"))
        out["series"][k], out["tags"][k] = s, t
    # fecha de presentación del último 10-K (para saber si un split ya está reflejado)
    fl = ""
    for t in DUR["cfo"]:
        for v in facts.get("facts", {}).get("us-gaap", {}).get(t, {}).get("units", {}).get("USD", []):
            if str(v.get("form", "")).startswith("10-K"):
                fl = max(fl, v["filed"])
    out["filed_last"] = fl
    # acciones: respaldo con la portada (dei), sumando clases del mismo 10-K
    if len(out["series"]["shares"]) < 4:
        accn_end = {}
        for t in DUR["cfo"]:
            for v in facts.get("facts", {}).get("us-gaap", {}).get(t, {}).get("units", {}).get("USD", []):
                if str(v.get("form", "")).startswith("10-K"):
                    accn_end[v["accn"]] = max(accn_end.get(v["accn"], ""), v["end"])
        tot = {}
        for v in facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []):
            if str(v.get("form", "")).startswith("10-K") and v["accn"] in accn_end:
                key = (v["accn"], v["end"])
                tot[key] = tot.get(key, 0) + v["val"]
        dei = {}
        for (accn, _), val in tot.items():
            dei[accn_end[accn]] = val
        merged = dict(dei)
        merged.update(out["series"]["shares"])
        if len(merged) > len(out["series"]["shares"]):
            out["series"]["shares"] = merged
            out["tags"]["shares"] = (out["tags"]["shares"] or "") + "+dei:EntityCommonStockSharesOutstanding"
    for k, tags in INST.items():
        s, t = annual_series(facts, tags, False)
        out["series"][k], out["tags"][k] = s, t
    return out


_lock = threading.Lock()
_last = [0.0]


def extract_multi(ticker, ciks):
    best = None
    for c in ciks:
        res = extract(ticker, c)
        n = len(res.get("series", {}).get("cfo", {}))
        if best is None or n > best[0]:
            best = (n, res)
        if n >= 4:
            break
    return best[1]


def throttled(ticker, cik):
    with _lock:  # ~8 peticiones/s, por debajo del límite de 10 de la SEC
        wait = 0.125 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
    try:
        res = extract_multi(ticker, cik)
    except Exception as e:  # noqa
        res = {"ticker": ticker, "error": str(e)[:200]}
    with open(os.path.join(OUT, f"{ticker}.json"), "w") as f:
        json.dump(res, f)
    return ticker, res.get("error")


if __name__ == "__main__":
    tick_map = {v["ticker"].upper(): v["cik_str"] for v in
                json.load(open(os.path.join(OUT, "..", "company_tickers.json"))).values()}
    extra = {}
    tickers = [l.strip().upper() for l in open(sys.argv[1]) if l.strip()]
    todo = []
    for t in tickers:
        fp = os.path.join(OUT, f"{t}.json")
        if os.path.exists(fp) and "--force" not in sys.argv:
            try:
                age = (time.time() - json.load(open(fp)).get("fetched", 0)) / 86400
            except Exception:  # noqa
                age = 999
            if age < MAX_AGE:
                continue
        cik = tick_map.get(t) or tick_map.get(t.replace(".", "-")) or tick_map.get(t.replace("-", "."))
        if cik is None:
            cik = extra.get(t)
        if cik is None:
            json.dump({"ticker": t, "error": "ticker no encontrado en SEC"}, open(os.path.join(OUT, f"{t}.json"), "w"))
            continue
        ciks = [c for c in dict.fromkeys([OVERRIDES.get(t), cik, extra.get(t), extra.get(t.replace("-", "."))]) if c]
        todo.append((t, ciks))
    print(f"SEC: {len(todo)} por descargar, {len(tickers) - len(todo)} en caché")
    errs = 0
    with ThreadPoolExecutor(6) as ex:
        for i, (t, e) in enumerate(ex.map(lambda a: throttled(*a), todo)):
            if e:
                errs += 1
                print(t, e)
            if i % 100 == 0:
                print(i, flush=True)
    print("hecho, errores:", errs)
