import pandas as pd
import numpy as np
import re
import argparse
import sys

# ======================
# Normalizador precio_por
# ======================
# - Entrada: CSV con columna 'precio_por'
# - Salida:  misma tabla con 'precio_por' normalizada a:
#            "x,xx €/kg" | "x,xx €/l" | "x,xx €/ud" | "x,xx €/lv" | "x,xx €/m"
# - NO toca ninguna otra columna.
# - Si algún valor no puede convertirse, el script falla (modo estricto por defecto).

def to_float(x):
    if x is None or (isinstance(x, float) and np.isnan(x)): return None
    try:
        return float(str(x).replace(",", "."))
    except:
        return None

def norm_unit(u):
    if u is None: return None
    s = str(u).strip().lower()
    # sinónimos
    if s in ("unidad","unidades","unid","u","ud."): return "ud"
    if s in ("lt",): return "l"
    if s in ("doc","docena","docenas","dc"): return "dc"     # docena
    if s in ("lavado","lavados","lv"): return "lv"           # lavado
    if s in ("metro","metros","m"): return "m"               # metro
    return s

def fmt_pp(num, unit):
    """Devuelve 'x,xx €/kg|l|ud|lv|m' (coma española)."""
    if num is None: return None
    unit = str(unit).lower()
    if unit not in ("kg","l","ud","lv","m"): return None
    return f"{float(num):.2f}".replace(".", ",") + f" €/{unit}"

def convert_per(num, per, unit):
    """
    Convierte expresiones a €/kg, €/l, €/ud, €/lv, €/m.
    Reglas:
      - g, ml  -> escalar a kg/l (€/100 g -> ×10 €/kg; €/g -> ×1000 €/kg; idem ml→l)
      - kg, l, ud -> dividir por 'per' si viene (€/100 kg -> ÷100)
      - dc (docena) -> €/ud (= €/docena ÷ (per*12))
      - lv (lavado) -> €/lv  (= €/lavado ÷ per)
      - m (metro)   -> €/m   (= €/m ÷ per)
    """
    n = to_float(num)
    p = to_float(per) if per not in (None, "", np.nan) else 1.0
    u = norm_unit(unit)
    if n is None or p == 0 or u is None: return None, None

    if u == "g":   return n * (1000.0/p), "kg"
    if u == "ml":  return n * (1000.0/p), "l"
    if u in ("kg","l","ud"):  return n / p, u
    if u == "dc":  return n / (p * 12.0), "ud"   # docena -> €/ud (huevo)
    if u == "lv":  return n / p, "lv"            # €/lavado
    if u == "m":   return n / p, "m"             # €/metro
    return None, None

# Patrones admitidos (muy tolerantes, aceptan "en ..." detrás, con/sin "€", con "/" opcional)
RE_SIMPLE = re.compile(
    r'^\s*([0-9]+(?:[.,][0-9]+)?)\s*'
    r'(kg|g|l|ml|ud|unidad(?:es)?|u|lt|dc|doc(?:ena|enas)?|lv|lavado(?:s)?|m|metro(?:s)?)'
    r'(?:\s+en\b.*)?\s*$', re.IGNORECASE
)
RE_PERVAL = re.compile(
    r'^\s*([0-9]+(?:[.,][0-9]+)?)\s*([0-9]+)\s*'
    r'(kg|g|l|ml|ud|unidad(?:es)?|u|lt|dc|doc(?:ena|enas)?|lv|lavado(?:s)?|m|metro(?:s)?)'
    r'(?:\s+en\b.*)?\s*$', re.IGNORECASE
)
RE_SLASH = re.compile(
    r'^\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:€\s*)?/\s*(?:([0-9]+)\s*)?'
    r'(kg|g|l|ml|ud|unidad(?:es)?|u|lt|dc|doc(?:ena|enas)?|lv|lavado(?:s)?|m|metro(?:s)?)'
    r'(?:\s+en\b.*)?\s*$', re.IGNORECASE
)

def normalize_precio_por(text):
    """Devuelve 'x,xx €/kg|l|ud|lv|m' o None si no puede."""
    if text is None or (isinstance(text, float) and np.isnan(text)): return None
    s = str(text).strip()
    if s == "": return None
    s_n = s.replace("€","").strip()

    # 1) "<num> <unit>"
    m = RE_SIMPLE.match(s_n)
    if m:
        num, unit = m.group(1), m.group(2)
        nb, ub = convert_per(num, 1.0, unit)
        if nb is not None: return fmt_pp(nb, ub)

    # 2) "<num> <per> <unit>"
    m = RE_PERVAL.match(s_n)
    if m:
        num, per, unit = m.group(1), m.group(2), m.group(3)
        nb, ub = convert_per(num, per, unit)
        if nb is not None: return fmt_pp(nb, ub)

    # 3) "<num> / [per] <unit>"
    m = RE_SLASH.match(s_n)
    if m:
        num, per, unit = m.group(1), (m.group(2) or 1), m.group(3)
        nb, ub = convert_per(num, per, unit)
        if nb is not None: return fmt_pp(nb, ub)

    return None

def validate_all_pp(series):
    """Valida formato final: x,xx €/kg|l|ud|lv|m"""
    pp = re.compile(r'^\s*[0-9]+(?:[.,][0-9]+)?\s*€/(kg|l|ud|lv|m)\s*$', re.IGNORECASE)
    bad_idx = [i for i, s in enumerate(series.astype(str), start=1) if not pp.match(s.strip())]
    return bad_idx

def main():
    ap = argparse.ArgumentParser(description="Normaliza SOLO la columna precio_por a 'x,xx €/kg|l|ud|lv|m'.")
    ap.add_argument("--in",  dest="in_csv",  default="mercadona_catalog_enriched.csv", help="CSV de entrada")
    ap.add_argument("--out", dest="out_csv", default="mercadona_catalog_enriched_pp.csv", help="CSV de salida")
    ap.add_argument("--strict", choices=["yes","no"], default="yes",
                    help="Si 'yes' (por defecto), aborta si no puede convertir el 100% de filas.")
    args = ap.parse_args()

    df = pd.read_csv(args.in_csv)  # no modificamos dtypes fuera de precio_por

    if "precio_por" not in df.columns:
        print("ERROR: la columna 'precio_por' no existe en el CSV de entrada.", file=sys.stderr)
        sys.exit(1)

    nuevos = []
    unresolved = []

    for i, val in enumerate(df["precio_por"].tolist()):
        nuevo = normalize_precio_por(val)
        if nuevo is None:
            unresolved.append((i, val))
            nuevos.append(np.nan)
        else:
            nuevos.append(nuevo)

    if unresolved and args.strict == "yes":
        print("\nERROR: No se pudo convertir 'precio_por' en todas las filas (modo estricto).", file=sys.stderr)
        print("Casos (primeros 30):", file=sys.stderr)
        for i, v in unresolved[:30]:
            print(f"  fila {i}: '{v}'", file=sys.stderr)
        print(f"Total pendientes: {len(unresolved)}", file=sys.stderr)
        sys.exit(1)

    # Si no es estricto, rellenamos los no resueltos con el texto original (sin modificar)
    if unresolved and args.strict == "no":
        print(f"Aviso: {len(unresolved)} filas no pudieron convertirse, se dejan con el valor original.", file=sys.stderr)
        orig = df["precio_por"].tolist()
        for idx, _ in unresolved:
            nuevos[idx] = orig[idx]

    # Escribir SOLO 'precio_por'
    df["precio_por"] = nuevos

    # Validación final de formato
    bad_idx = validate_all_pp(df["precio_por"])
    if bad_idx and args.strict == "yes":
        print("\nERROR: Tras normalizar, hay valores fuera de patrón permitido:", file=sys.stderr)
        for i in bad_idx[:30]:
            print(f"  fila {i}: {df.loc[i-1,'precio_por']}", file=sys.stderr)
        print(f"Total fuera de patrón: {len(bad_idx)}", file=sys.stderr)
        sys.exit(1)

    df.to_csv(args.out_csv, index=False, encoding="utf-8-sig")

    # Resumen
    # Conteo por unidad
    def extract_unit(s):
        m = re.search(r"€/([a-zA-Z]+)\s*$", str(s).strip())
        return m.group(1).lower() if m else None
    units = pd.Series(df["precio_por"].apply(extract_unit)).value_counts(dropna=False)

    print(f"OK -> {args.out_csv}")
    print("Distribución por unidad en 'precio_por':")
    for u, c in units.items():
        print(f"  {u}: {c}")

if __name__ == "__main__":
    main()
