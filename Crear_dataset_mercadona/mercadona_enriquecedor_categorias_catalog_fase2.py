#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Enriquecedor de categorías:
Lee un CSV existente (mercadona_catalog.csv) y rellena categoria_n1..n3 usando el árbol 'categories' del detalle.
No toca el resto de columnas.
"""
import argparse, time, sys, requests, pandas as pd

BASE_API  = "https://tienda.mercadona.es/api"
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://tienda.mercadona.es/",
}

def get_json(url, sleep=0.2, retries=2):
    last_exc = None
    for _ in range(retries+1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=25)
            r.raise_for_status()
            if sleep: time.sleep(sleep)
            return r.json()
        except Exception as e:
            last_exc = e; time.sleep(0.8)
    raise last_exc

def best_category_path_from_detail(detail):
    cats = detail.get("categories") or []
    best_path = []
    def dfs(node, path):
        name = node.get("name")
        new_path = path + ([name] if name else [])
        nonlocal best_path
        if len(new_path) > len(best_path):
            best_path = new_path
        for ch in (node.get("categories") or []):
            if isinstance(ch, dict):
                dfs(ch, new_path)
    for c in cats:
        if isinstance(c, dict):
            dfs(c, [])
    n1=n2=n3=None
    if best_path:
        n1 = best_path[0] if len(best_path)>=1 else None
        n2 = best_path[1] if len(best_path)>=2 else None
        n3 = best_path[2] if len(best_path)>=3 else None
    return n1,n2,n3

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in_csv", required=True, help="CSV de entrada (existente)")
    ap.add_argument("--out_csv", required=True, help="CSV de salida enriquecido")
    ap.add_argument("--wh", default="4637", help="Warehouse")
    ap.add_argument("--lang", default="es", help="Idioma")
    ap.add_argument("--sleep", type=float, default=0.2, help="Pausa entre peticiones")
    ap.add_argument("--limit", type=int, default=None, help="Límite de filas a enriquecer")
    args = ap.parse_args()

    df = pd.read_csv(args.in_csv, dtype={"id": str})
    if args.limit:
        df = df.head(args.limit).copy()

    n1s, n2s, n3s = [], [], []
    for i, pid in enumerate(df["id"].astype(str).tolist(), 1):
        try:
            d = get_json(f"{BASE_API}/products/{pid}/?lang={args.lang}&wh={args.wh}", sleep=args.sleep)
            n1, n2, n3 = best_category_path_from_detail(d)
        except Exception as e:
            n1 = df.loc[df.index[i-1], "categoria_n1"] if "categoria_n1" in df.columns else None
            n2 = df.loc[df.index[i-1], "categoria_n2"] if "categoria_n2" in df.columns else None
            n3 = df.loc[df.index[i-1], "categoria_n3"] if "categoria_n3" in df.columns else None
        n1s.append(n1); n2s.append(n2); n3s.append(n3)
        if i % 50 == 0:
            print(f"[enrich] {i} / {len(df)}")

    df["categoria_n1"] = n1s
    df["categoria_n2"] = n2s
    df["categoria_n3"] = n3s
    df.to_csv(args.out_csv, index=False, encoding="utf-8-sig")
    print(f"Guardado: {args.out_csv} (enriquecido)")

if __name__ == "__main__":
    main()
