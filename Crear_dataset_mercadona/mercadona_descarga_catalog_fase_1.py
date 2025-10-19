#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Exporta catálogo de Mercadona a CSV con el esquema solicitado.
Correcciones v2:
- Soporta unit_size numérico (float/int) + size_unit.
- parse_unit_size admite números y cadenas; evita crash y devuelve (None,None) si no puede.
- Manejo defensivo por producto: no aborta la ejecución, continúa.
- Log de progreso y errores mínimos.
"""
import argparse, time, json, re, sys, math, traceback
from typing import Any, Dict, List, Optional, Tuple, Union
import requests
import pandas as pd

BASE_SITE = "https://tienda.mercadona.es"
BASE_API  = BASE_SITE + "/api"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36",
    "Referer": BASE_SITE + "/",
}

# ---------------- utils HTTP ----------------
def get_json(url: str, sleep: float = 0.0, retries: int = 2) -> Dict[str, Any]:
    last_exc = None
    for _ in range(retries+1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=25)
            r.raise_for_status()
            if sleep: time.sleep(sleep)
            return r.json()
        except Exception as e:
            last_exc = e
            time.sleep(0.8)
    raise last_exc if last_exc else RuntimeError(f"GET failed: {url}")

# ---------------- category tree helpers ----------------
def build_category_index(tree: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    index: Dict[int, Dict[str, Any]] = {}
    def walk(node: Dict[str, Any], parent_id: Optional[int], path_names: List[str], path_ids: List[int]):
        cid = node.get("id")
        name = node.get("name")
        cur_names = path_names + ([name] if name else [])
        cur_ids   = path_ids + ([cid] if cid is not None else [])
        children = node.get("categories") or []
        if cid is not None:
            index[int(cid)] = {
                "id": int(cid),
                "name": name,
                "parent_id": parent_id,
                "level": len(cur_ids),
                "path_names": cur_names,
                "path_ids": cur_ids,
                "children_count": len(children)
            }
        for ch in children:
            walk(ch, cid, cur_names, cur_ids)
    for top in tree:
        walk(top, None, [], [])
    return index

def top_categories(lang: str, wh: str, sleep: float) -> List[Dict[str, Any]]:
    root = get_json(f"{BASE_API}/categories/?lang={lang}&wh={wh}", sleep=sleep)
    return root.get("results", []) or root.get("categories", []) or []

# ---------------- product collectors ----------------
def collect_products_anywhere(payload: Any) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    if isinstance(payload, dict):
        if "products" in payload and isinstance(payload["products"], list):
            found.extend(payload["products"])
        for v in payload.values():
            found.extend(collect_products_anywhere(v))
    elif isinstance(payload, list):
        for item in payload:
            found.extend(collect_products_anywhere(item))
    return found

def fetch_category_payload(cat_id: int, lang: str, wh: str, sleep: float) -> Dict[str, Any]:
    return get_json(f"{BASE_API}/categories/{cat_id}/?lang={lang}&wh={wh}", sleep=sleep)

def fetch_product_detail(pid: Union[str,int], lang: str, wh: str, sleep: float) -> Optional[Dict[str, Any]]:
    try:
        return get_json(f"{BASE_API}/products/{pid}/?lang={lang}&wh={wh}", sleep=sleep)
    except Exception:
        return None

# ---------------- parsing helpers ----------------
PACK_RE = re.compile(r"(?P<npack>\d+)\s*[x×]\s*(?P<size>[\d\.,]+)\s*(?P<unit>ml|l|lt|g|kg|ud|unidades?)", re.IGNORECASE)
SIMPLE_RE = re.compile(r"(?P<size>[\d\.,]+)\s*(?P<unit>ml|l|lt|g|kg|ud|unidades?)", re.IGNORECASE)

def _norm_unit(u: Optional[str]) -> Optional[str]:
    if not u: return None
    u = u.strip().lower()
    if u.startswith("unid"): return "ud"
    return "l" if u in ("lt",) else u

def normalize_decimal(txt: str) -> float:
    txt = txt.strip().replace(",", ".")
    nums = re.findall(r"[\d\.]+", txt)
    try:
        return float(nums[0])
    except Exception:
        return float("nan")

def parse_unit_size(value: Union[str, float, int, None], size_unit: Optional[str] = None) -> Tuple[Optional[float], Optional[str]]:
    """
    Admite:
      - '6 x 330 ml' -> (1980.0, 'ml')
      - '1,5 l' -> (1.5, 'l')
      - 500, 'g' -> (500.0, 'g')   # (numérico + size_unit)
      - 12, 'ud' -> (12.0, 'ud')
    """
    # numérico directo
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return (None, None)
        return (float(value), _norm_unit(size_unit))
    # otra cosa que no sea str
    if not isinstance(value, str):
        return (None, None)
    t = value.strip().lower()
    t = t.replace("unid.", "ud").replace("unidad", "ud").replace("unidades", "ud")
    m = PACK_RE.search(t)
    if m:
        npack = int(m.group("npack"))
        size  = normalize_decimal(m.group("size"))
        unit  = _norm_unit(m.group("unit"))
        return (round(npack * size, 4), unit)
    m2 = SIMPLE_RE.search(t)
    if m2:
        size  = normalize_decimal(m2.group("size"))
        unit  = _norm_unit(m2.group("unit"))
        return (size, unit)
    # fallback: si viene size_unit, úsalo
    if size_unit:
        return (None, _norm_unit(size_unit))
    return (None, None)

def pick_image_url(d: Dict[str, Any]) -> Optional[str]:
    imgs = d.get("images") or []
    if isinstance(imgs, list) and imgs:
        first = imgs[0]
        if isinstance(first, dict):
            return first.get("zoom") or first.get("large") or first.get("thumbnail")
        elif isinstance(first, str):
            return first
    return d.get("thumbnail")

def best_category_path(detail: Dict[str, Any], cat_index: Dict[int, Dict[str, Any]]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    n1=n2=n3=None
    cats = detail.get("categories") or []
    best_depth = -1
    best_path: List[str] = []
    for c in cats:
        cid = c.get("id") if isinstance(c, dict) else None
        if cid is None: continue
        meta = cat_index.get(int(cid))
        if meta and meta["path_names"] and meta["level"] > best_depth:
            best_depth = meta["level"]
            best_path = meta["path_names"]
    if best_path:
        n1 = best_path[0] if len(best_path) >= 1 else None
        n2 = best_path[1] if len(best_path) >= 2 else None
        n3 = best_path[2] if len(best_path) >= 3 else None
    return (n1, n2, n3)

def format_precio_por(reference_price: Optional[float], reference_format: Optional[str]) -> Optional[str]:
    if reference_price is None or not reference_format:
        return None
    try:
        return f"{float(reference_price):.2f} {reference_format}"
    except Exception:
        return None

# ---------------- main export ----------------
def export_catalog(out_csv: str, lang: str = "es", wh: str = "4637", sleep: float = 0.2, limit: Optional[int] = None):
    # 1) árbol de categorías + índice
    tops = top_categories(lang, wh, sleep)
    if not tops:
        print("No se pudo obtener el árbol de categorías. ¿WH correcto?")
        sys.exit(1)
    cat_index = build_category_index(tops)
    leaf_ids = [cid for cid, meta in cat_index.items() if meta.get("children_count",0)==0]
    # 2) recorrer categorías-hoja para recolectar IDs
    ids: List[str] = []
    seen = set()
    for i, cid in enumerate(leaf_ids, 1):
        payload = fetch_category_payload(cid, lang, wh, sleep)
        prods = collect_products_anywhere(payload)
        for p in prods:
            pid = p.get("id") or p.get("sku") or p.get("sku_id")
            if pid and pid not in seen:
                ids.append(str(pid)); seen.add(pid)
        if limit and len(ids) >= limit: break
        if i % 10 == 0:
            print(f"[cat] {i}/{len(leaf_ids)} hojas procesadas | productos únicos: {len(ids)}")
    if limit:
        ids = ids[:limit]
    if not ids:
        print("No se han encontrado IDs de producto. Revisa el WH/idioma.")
        sys.exit(1)

    # 3) detalle de productos y extracción de campos
    rows = []
    errors = 0
    for j, pid in enumerate(ids, 1):
        try:
            d = fetch_product_detail(pid, lang, wh, sleep)
            if not d: continue
            pi = d.get("price_instructions") or {}
            brand = d.get("brand") or {}
            marca = brand.get("name") if isinstance(brand, dict) else (brand or None)
            n1, n2, n3 = best_category_path(d, cat_index)
            precio = pi.get("unit_price") or pi.get("reference_price")
            precio_por = format_precio_por(pi.get("reference_price"), pi.get("reference_format"))
            contenido_texto = (pi.get("unit_size") or pi.get("size_format") or pi.get("size")) or None
            size_unit = pi.get("size_unit")
            cantidad, unidad = parse_unit_size(contenido_texto, size_unit=size_unit)
            image_url = pick_image_url(d)
            rows.append({
                "id": d.get("id"),
                "nombre": d.get("display_name") or d.get("name"),
                "marca": marca,
                "categoria_n1": n1,
                "categoria_n2": n2,
                "categoria_n3": n3,
                "precio": precio,
                "precio_por": precio_por,
                "contenido_cantidad": cantidad,
                "contenido_unidad": unidad,
                "image_url": image_url,
            })
        except Exception as e:
            errors += 1
            if errors < 5:
                sys.stderr.write(f"[warn] error con producto {pid}: {e}\n")
                # sys.stderr.write(traceback.format_exc()+"\n")
            elif errors == 5:
                sys.stderr.write("[warn] ...más errores silenciados...\n")
        if j % 50 == 0:
            print(f"[detail] {j}/{len(ids)} detalles extraídos")

    # 4) DataFrame y guardado
    df = pd.DataFrame(rows)
    if "precio" in df.columns:
        df["precio"] = pd.to_numeric(df["precio"], errors="coerce")
    cols = ["id","nombre","marca","categoria_n1","categoria_n2","categoria_n3",
            "precio","precio_por","contenido_cantidad","contenido_unidad","image_url"]
    # Añade columnas faltantes si hiciera falta
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = df[cols]
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"Guardado: {out_csv}  | filas: {len(df)}  | errores: {errors}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="Ruta CSV de salida")
    ap.add_argument("--wh", default="4637", help="Código warehouse (ej. 4637)")
    ap.add_argument("--lang", default="es", help="Idioma (es|ca|en...)")
    ap.add_argument("--limit", type=int, default=None, help="Límite opcional de productos (debug)")
    ap.add_argument("--sleep", type=float, default=0.2, help="Pausa entre peticiones (s)")
    args = ap.parse_args()
    export_catalog(out_csv=args.out, lang=args.lang, wh=args.wh, sleep=args.sleep, limit=args.limit)

if __name__ == "__main__":
    main()
