"""Descarga las entradas del screener: export de Finviz Elite, mapa de tickers de la SEC y series de FRED.
El token de Finviz se lee de la variable de entorno FINVIZ_AUTH (secreto de GitHub Actions). Nunca se escribe en disco.
"""
import csv, io, os, sys
import requests

BASE = os.path.join(os.path.dirname(__file__), "..", "data")
os.makedirs(os.path.join(BASE, "fred"), exist_ok=True)
SEC_UA = {"User-Agent": os.environ.get("SEC_USER_AGENT", "Cazadores del Profit research rafa@soyrgb.com")}
FRED = ["DFF", "DGS10", "DGS2", "T10Y3M", "T10Y2Y", "UNRATE", "SAHMREALTIME", "CPIAUCSL", "BAMLH0A0HYM2", "INDPRO"]
FINVIZ_FILTER = os.environ.get("FINVIZ_FILTER", "cap_largeover")  # capitalización > $10B


def finviz():
    tok = os.environ.get("FINVIZ_AUTH")
    if not tok:
        sys.exit("Falta FINVIZ_AUTH (añádelo como secreto del repositorio)")
    cols = ",".join(str(i) for i in range(0, 221))
    url = f"https://elite.finviz.com/export.ashx?v=152&f={FINVIZ_FILTER}&c={cols}"
    r = requests.get(url, params={"auth": tok}, timeout=120)
    r.raise_for_status()
    txt = r.text
    if not txt.startswith('"No."') and not txt.startswith('"Ticker"'):
        sys.exit("Finviz no devolvió un CSV (¿token caducado?)")
    rows = list(csv.DictReader(io.StringIO(txt)))
    need = {"Ticker", "Company", "Sector", "Industry", "Country", "Market Cap", "P/Free Cash Flow",
            "Return on Invested Capital", "Profit Margin", "Price", "Index",
            "EPS Growth Past 3 Years", "Sales Growth Past 3 Years"}
    miss = need - set(rows[0])
    if miss:
        sys.exit(f"Faltan columnas en el export de Finviz: {sorted(miss)}")
    if len(rows) < 300:
        sys.exit(f"Export de Finviz sospechosamente corto: {len(rows)} filas")
    open(os.path.join(BASE, "finviz.csv"), "w").write(txt)
    open(os.path.join(BASE, "fv_tickers.txt"), "w").write("\n".join(x["Ticker"] for x in rows))
    print(f"Finviz: {len(rows)} empresas")


def sec_map():
    r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA, timeout=60)
    r.raise_for_status()
    open(os.path.join(BASE, "company_tickers.json"), "w").write(r.text)


def fred():
    for s in FRED:
        r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}&cosd=2018-01-01", timeout=60)
        r.raise_for_status()
        open(os.path.join(BASE, "fred", f"{s}.csv"), "w").write(r.text)
    print(f"FRED: {len(FRED)} series")


if __name__ == "__main__":
    finviz()
    sec_map()
    fred()
