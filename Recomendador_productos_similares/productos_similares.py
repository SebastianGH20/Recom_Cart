#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reco Básico (N3) — Sustitutos similares + Alternativas barato/premium
--------------------------------------------------------------------
Objetivo: construir recomendaciones lógicas SOLO con mercadona_final.csv.

Recomendaciones implementadas:
1) Sustitutos similares (same-category)
   - Entrada: product_id o nombre exacto (string).
   - Lógica: filtra misma categoria_n3, calcula similitud TF-IDF (char 3-5 grams) sobre "nombre"
             y ajusta por cercanía de precio_por (opcional, configurable).
   - Salida: top-K (por defecto 5) alternativos distintos al producto base.

2) Alternativas más baratas / premium (misma familia)
   - Entrada: categoria_n1, n2, n3 del producto base (inferidas).
   - Lógica: ordena por precio_por asc/desc y etiqueta premium por precio alto
             o por lista de marcas premium (si se aporta).
   - Salida: "cheapest" (min precio_por) y "premium" (max precio_por / marca premium).

NUEVO (no-core, capa de consumo):
- postfilter_recos(): post-filtra la salida de similares para:
  * mantener solo misma (N1,N2) y _score > 0 en “similares”,
  * rellenar “relacionados” (misma N3) si faltan para K.

CLI:
- Modo JSON clásico (por defecto):
    python phase_00_reco_basics_n3.py --data data/mercadona_final.csv \
        --by nombre --value "Leche semidesnatada Hacendado" --k 5 --alpha 0.7
- Modo DEMO (imprime bloques como el Probe_Samples, sin necesitar otro script):
    python phase_00_reco_basics_n3.py --data data/mercadona_final.csv \
        --by nombre --value "Leche semidesnatada Hacendado" --k 5 --alpha 0.7 --demo
"""
from __future__ import annotations
from pathlib import Path
import argparse
import json
from typing import Any, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ---------------------------- Utilidades de carga/validación ---------------------------- #
REQ_COLS = [
    "id", "nombre", "marca", "categoria_n1", "categoria_n2", "categoria_n3",
]


def _coerce_numeric(s: pd.Series) -> pd.Series:
    """Convierte strings tipo "1,79" o "1.79" a float. Si falla -> NaN."""
    return (
        s.astype(str)
        .str.replace("€", "", regex=False)
        .str.replace(",", ".", regex=False)
        .str.extract(r"(-?\d+(?:\.\d+)?)", expand=False)
        .astype(float)
    )


def load_data(path: Path, precio_col: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]

    missing = [c for c in REQ_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Faltan columnas requeridas: {missing}")

    if precio_col not in df.columns:
        raise ValueError(f"No existe la columna de precio por unidad '{precio_col}' en el CSV.")

    df[precio_col] = _coerce_numeric(df[precio_col])

    df["nombre_norm"] = (
        df["nombre"].astype(str).str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    )

    df = df.dropna(subset=["categoria_n3", "nombre_norm", precio_col])
    return df


# ---------------------------- Núcleo de similitud N3 ---------------------------- #

def _tfidf_matrix(texts: List[str]) -> Tuple[TfidfVectorizer, np.ndarray]:
    vec = TfidfVectorizer(analyzer="char", ngram_range=(3, 5), min_df=1)
    X = vec.fit_transform(texts)
    return vec, X


def _price_distance_norm(base_price: float, prices: np.ndarray, *, robust_pool: Optional[np.ndarray] = None) -> np.ndarray:
    """Distancia de precio. Si se proporciona robust_pool, usa escala robusta (IQR) para normalizar."""
    prices = prices.astype(float)
    if robust_pool is not None and robust_pool.size >= 5:
        q1, q3 = np.nanpercentile(robust_pool.astype(float), [25, 75])
        iqr = max(q3 - q1, 1e-6)
        return np.abs(prices - base_price) / iqr
    denom = base_price + 1e-6
    return np.abs(prices - base_price) / denom


def similar_substitutes(
    df: pd.DataFrame,
    precio_col: str,
    *,
    product_id: Optional[int] = None,
    nombre: Optional[str] = None,
    k: int = 5,
    alpha: float = 0.7,
    exclude_same_name: bool = True,
    brand_diversity_bonus: float = 0.05,
) -> List[dict]:
    """Sugerir K sustitutos del mismo categoria_n3.

    score = alpha * cosine_sim - (1 - alpha) * price_distance_norm + brand_bonus
    Donde brand_bonus favorece marcas distintas a la base para diversificar.
    """
    if product_id is None and nombre is None:
        raise ValueError("Debes especificar product_id o nombre.")

    # Localiza producto base
    if product_id is not None:
        base_row = df.loc[df["id"] == product_id]
    else:
        base_row = df.loc[df["nombre"].astype(str) == nombre]
    if base_row.empty:
        raise ValueError("Producto base no encontrado en mercadona_final.csv")
    base_row = base_row.iloc[0]
    cat = base_row["categoria_n3"]

    # Candidatos misma categoria_n3
    cand = df.loc[df["categoria_n3"] == cat].copy()
    cand = cand.loc[cand["id"] != base_row["id"]]
    if exclude_same_name:
        cand = cand.loc[cand["nombre_norm"] != str(base_row["nombre_norm"]).lower()]
    if cand.empty:
        return []

    # TF-IDF por categoría
    texts = cand["nombre_norm"].tolist() + [base_row["nombre_norm"]]
    _, X = _tfidf_matrix(texts)
    base_vec = X[-1]
    cand_X = X[:-1]

    sim = cosine_similarity(cand_X, base_vec).ravel()

    prices = cand[precio_col].to_numpy(dtype=float)
    base_price = float(base_row[precio_col])
    pool_prices = df.loc[df["categoria_n3"] == cat, precio_col].to_numpy(dtype=float)
    price_dist = _price_distance_norm(base_price, prices, robust_pool=pool_prices)

    base_brand = str(base_row.get("marca", "")).strip().lower()
    brand_diff = (cand["marca"].astype(str).str.strip().str.lower() != base_brand).astype(float)
    brand_bonus = brand_diff * float(brand_diversity_bonus)

    score = alpha * sim - (1.0 - alpha) * price_dist + brand_bonus.to_numpy()

    cand = cand.assign(
        _sim=sim,
        _price_dist=price_dist,
        _brand_bonus=brand_bonus,
        _score=score,
    )

    top = cand.sort_values(["_score", "_sim"], ascending=[False, False]).head(k)

    cols_out = [
        "id", "nombre", "marca", "categoria_n1", "categoria_n2", "categoria_n3",
        precio_col, "_sim", "_price_dist", "_brand_bonus", "_score",
    ]
    return top[cols_out].to_dict(orient="records")


# ---------------------------- Alternativas barato/premium ---------------------------- #

def _norm(s: str) -> str:
    return str(s).strip().lower()

def _parse_qty(x: Any) -> float:
    """Intenta extraer cantidad numérica de 'contenido_cantidad' (p. ej. '4x125 g', '1 kg', '6 ud')."""
    try:
        s = str(x)
    except Exception:
        return float("nan")
    import re
    m = re.search(r"(\d+(?:[.,]\d+)?)", s)
    if not m:
        return float("nan")
    val = m.group(1).replace(",", ".")
    try:
        return float(val)
    except Exception:
        return float("nan")

def cheaper_and_premium(
    df: pd.DataFrame,
    precio_col: str,
    *,
    categoria_n3: Optional[str] = None,
    product_id: Optional[int] = None,
    nombre: Optional[str] = None,
    premium_brands: Optional[List[str]] = None,
) -> dict:
    """
    Devuelve cheapest/premium dentro de la misma familia del producto base.
    Reglas:
      1) Filtro duro por misma categoria_n1 y categoria_n2 del base.
      2) Preferencia por misma categoria_n3; si no hay, fallback controlado a N2.
      3) Cap de outliers por precio (<= p95 * 1.10).
      4) Premium ≠ cheapest (siempre), con desempates por marcas premium, cantidad y heurística de nombre.
    """
    # --- Identificar producto base si es posible ---
    base_row = None
    if product_id is not None:
        tmp = df.loc[df["id"] == product_id]
        if not tmp.empty:
            base_row = tmp.iloc[0]
    elif nombre is not None:
        tmp = df.loc[df["nombre"].astype(str) == nombre]
        if not tmp.empty:
            base_row = tmp.iloc[0]

    # Si no hay base_row, modo legado por N3
    if base_row is None:
        if categoria_n3 is None:
            raise ValueError("Proporciona categoria_n3 o un producto para inferirla.")
        pool = df.loc[df["categoria_n3"] == categoria_n3].copy()
        if pool.empty:
            return {"categoria_n3": categoria_n3, "cheapest": None, "premium": None}
        base_c1 = base_c2 = base_c3 = None
        base_name = ""
    else:
        base_c1 = str(base_row["categoria_n1"])
        base_c2 = str(base_row["categoria_n2"])
        base_c3 = str(base_row["categoria_n3"])
        base_name = str(base_row.get("nombre", ""))

        # --- Filtro duro: misma N1 y N2 ---
        pool = df[
            (df["categoria_n1"] == base_c1) &
            (df["categoria_n2"] == base_c2)
        ].copy()

        if pool.empty:
            # Fallback raro: usa N3 indicada (arg o base)
            eff_n3 = categoria_n3 if categoria_n3 is not None else base_c3
            pool = df.loc[df["categoria_n3"] == eff_n3].copy()

        # --- Preferencia por misma N3 (si hay disponibles) ---
        same_n3 = pool.loc[pool["categoria_n3"] == base_c3]
        if not same_n3.empty:
            pool = same_n3

    if pool.empty:
        eff_n3 = categoria_n3 if categoria_n3 is not None else (None if base_row is None else base_c3)
        return {"categoria_n3": eff_n3, "cheapest": None, "premium": None}

    # Asegurar precio numérico
    pool = pool.loc[pd.to_numeric(pool[precio_col], errors="coerce").notna()].copy()
    if pool.empty:
        eff_n3 = categoria_n3 if categoria_n3 is not None else (None if base_row is None else base_c3)
        return {"categoria_n3": eff_n3, "cheapest": None, "premium": None}

    # --- Guardas semánticas específicas (ej.: N2 = Arroz: excluir quinoa/cuscús/bulgur, etc.) ---
    if base_row is not None and _norm(base_c2) == "arroz":
        # Excluir pseudo-cereales y preparados (regex no capturante para evitar warning)
        non_rice_regex = r"(?:\bquinoa\b|\bcusc[úu]s\b|\bcous\s*cous\b|\bcouscous\b|\bbulgur\b|\bmicroondas\b|\bvasitos?\b|\bprecocido\b|\blisto para\b)"
        name_series = pool["nombre"].astype(str).str.lower()
        pool = pool[~name_series.str.contains(non_rice_regex, regex=True, na=False)]

    # --- Cap de outliers por precio (p95 * 1.10) ---
    p95 = np.nanpercentile(pool[precio_col].astype(float), 95)
    cap = float(p95) * 1.10
    pool = pool.loc[pool[precio_col].astype(float) <= cap].copy()
    if pool.empty:
        return {"categoria_n3": base_c3 if base_row is not None else categoria_n3, "cheapest": None, "premium": None}

    pool_sorted_asc = pool.sort_values(precio_col, ascending=True)
    pool_sorted_desc = pool.sort_values(precio_col, ascending=False)

    cheapest = pool_sorted_asc.iloc[0]

    # Premium: primero marcas premium si se pasa lista, si no, el más caro del pool
    if premium_brands:
        premium_pool = pool.loc[pool["marca"].astype(str).str.lower().isin([b.lower() for b in premium_brands])]
        if not premium_pool.empty:
            premium = premium_pool.sort_values(precio_col, ascending=False).iloc[0]
        else:
            premium = pool_sorted_desc.iloc[0]
    else:
        premium = pool_sorted_desc.iloc[0]

    # Evitar premium == cheapest
    if int(premium["id"]) == int(cheapest["id"]):
        # coge el siguiente más caro si existe
        if len(pool_sorted_desc) > 1:
            premium = pool_sorted_desc.iloc[1]

    cols = ["id", "nombre", "marca", "categoria_n1", "categoria_n2", "categoria_n3", precio_col]
    return {
        "categoria_n3": base_c3 if base_row is not None else categoria_n3,
        "cheapest": cheapest[cols].to_dict(),
        "premium": premium[cols].to_dict(),
    }


# ---------------------------- Post-filtro en consumo (no-core) ---------------------------- #

def postfilter_recos(
    df: pd.DataFrame,
    precio_col: str,
    base_selector: dict,
    similares: List[dict],
    alternativas: dict,
    k: int = 5,
) -> dict:
    """Limpia y organiza:
       - 'similares': misma (N1,N2) y _score>0 (hasta K)
       - 'relacionados': misma N3 (si faltan para K; distinta N1/N2 o _score<=0)
       - 'alternativas': cheap/premium tal cual
    """
    if "id" in base_selector:
        base_row = df.loc[df["id"] == base_selector["id"]]
    else:
        base_row = df.loc[df["nombre"].astype(str) == base_selector["nombre"]]
    if base_row.empty:
        return {"similares": [], "relacionados": [], "alternativas": alternativas}
    base_row = base_row.iloc[0]
    c1, c2, c3 = base_row["categoria_n1"], base_row["categoria_n2"], base_row["categoria_n3"]

    sim_df = pd.DataFrame(similares)
    if sim_df.empty:
        return {"similares": [], "relacionados": [], "alternativas": alternativas}

    sim_clean = (
        sim_df[
            (sim_df["categoria_n1"] == c1) &
            (sim_df["categoria_n2"] == c2) &
            (sim_df["_score"] > 0)
        ]
        .sort_values(["_score","_sim"], ascending=[False, False])
        .head(k)
        .copy()
    )

    if len(sim_clean) < k:
        rel_pool = sim_df[sim_df["categoria_n3"] == c3].copy()
        if not sim_clean.empty:
            rel_pool = rel_pool[~rel_pool["id"].isin(sim_clean["id"])]
        relacionados = (
            rel_pool[
                (rel_pool["categoria_n1"] != c1) |
                (rel_pool["categoria_n2"] != c2) |
                (rel_pool["_score"] <= 0)
            ]
            .sort_values(["_score","_sim"], ascending=[False, False])
            .head(max(0, k - len(sim_clean)))
            .copy()
        )
    else:
        relacionados = pd.DataFrame(columns=sim_df.columns)

    return {
        "similares": sim_clean.to_dict(orient="records"),
        "relacionados": relacionados.to_dict(orient="records"),
        "alternativas": alternativas
    }


# ---------------------------- CLI y pruebas ---------------------------- #

def run_smoke_tests(df: pd.DataFrame, precio_col: str) -> dict:
    import random
    random.seed(42); np.random.seed(42)

    counts = df.groupby("categoria_n3")["id"].count()
    valid_cats = counts[counts >= 3].index.tolist()
    assert valid_cats, "No hay categorias_n3 con al menos 3 productos para testear."

    cat = random.choice(valid_cats)
    subset = df.loc[df["categoria_n3"] == cat]
    base = subset.sample(1, random_state=42).iloc[0]

    subs = similar_substitutes(df, precio_col, product_id=int(base["id"]), k=5, alpha=0.7, exclude_same_name=True)
    assert all(r["categoria_n3"] == cat for r in subs), "Sustituto fuera de la misma categoria_n3"
    assert all(r["id"] != base["id"] for r in subs), "Se devolvió el propio producto"
    assert all(str(r["nombre"]).strip().lower() != str(base["nombre"]).strip().lower() for r in subs), "Clon exacto por nombre"

    stats = cheaper_and_premium(df, precio_col, categoria_n3=cat)
    pool_prices = subset[precio_col].astype(float)
    min_price = float(np.nanmin(pool_prices))
    max_price = float(np.nanmax(pool_prices))

    assert abs(float(stats["cheapest"][precio_col]) - min_price) < 1e-6, "Cheapest no es el mínimo"
    assert abs(float(stats["premium"][precio_col]) - max_price) < 1e-6, "Premium no es el máximo"

    return {
        "sample_base": int(base["id"]),
        "sample_cat": cat,
        "subs_returned": len(subs),
        "cheapest_price": min_price,
        "premium_price": max_price,
    }


def _print_header(base_title: str, cat_n3: str, ppu: float):
    line = "=" * max(100, len(base_title) + 20)
    print(f"\n{line}")
    print(f"Base [{base_title}]  |  {cat_n3}  |  precio_por={ppu}")
    print(line)


def main():
    p = argparse.ArgumentParser(description="Reco básico N3: sustitutos + cheap/premium")
    p.add_argument("--data", type=Path, required=True, help="Ruta a mercadona_final.csv")
    p.add_argument("--precio-col", default="precio_por", help="Columna numérica de precio por unidad")

    p.add_argument("--by", choices=["product_id", "nombre"], help="Clave de búsqueda del producto")
    p.add_argument("--value", help="Valor de búsqueda (id o nombre exacto)")

    p.add_argument("--k", type=int, default=5, help="Número de sustitutos a devolver")
    p.add_argument("--alpha", type=float, default=0.7, help="Peso de similitud vs precio (0..1)")
    p.add_argument("--exclude-same-name", action="store_true", help="Excluir clones con el mismo nombre exacto")
    p.add_argument("--brand-diversity-bonus", type=float, default=0.05, help="Prima para marcas distintas a la base (0..1)")

    p.add_argument("--alternatives-only", action="store_true", help="Solo calcular cheap/premium")
    p.add_argument("--premium-brands", type=str, nargs="*", default=None, help="Lista de marcas premium")
    p.add_argument("--run-tests", action="store_true", help="Ejecuta pruebas de humo y termina")

    # NUEVO: modos de salida en este mismo script (sustituyen a los probes)
    p.add_argument("--postfilter", action="store_true", help="Aplica post-filtro (N1+N2 y _score>0) y rellena 'relacionados'")
    p.add_argument("--pretty", action="store_true", help="Imprime bloques legibles en consola en vez de JSON plano")
    p.add_argument("--demo", action="store_true", help="Equivalente a --postfilter --pretty (modo demo)")

    args = p.parse_args()
    if args.demo:
        args.postfilter = True
        args.pretty = True

    df = load_data(args.data, args.precio_col)

    if args.run_tests:
        results = run_smoke_tests(df, args.precio_col)
        print(json.dumps({"ok": True, "tests": results}, ensure_ascii=False, indent=2))
        return

    if args.alternatives_only:
        categoria = None
        product_id = None
        nombre = None
        if args.by and args.value:
            if args.by == "product_id":
                product_id = int(args.value)
            else:
                nombre = args.value
        result = cheaper_and_premium(
            df,
            args.precio_col,
            categoria_n3=None,
            product_id=product_id,
            nombre=nombre,
            premium_brands=args.premium_brands,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if not args.by or not args.value:
        raise SystemExit("Debes indicar --by y --value para buscar el producto base.")

    if args.by == "product_id":
        product_id = int(args.value)
        nombre_val = None
    else:
        product_id = None
        nombre_val = args.value

    subs = similar_substitutes(
        df,
        args.precio_col,
        product_id=product_id,
        nombre=nombre_val,
        k=args.k,
        alpha=args.alpha,
        exclude_same_name=args.exclude_same_name,
        brand_diversity_bonus=args.brand_diversity_bonus,
    )

    alt = cheaper_and_premium(
        df,
        args.precio_col,
        categoria_n3=None,
        product_id=product_id,
        nombre=nombre_val,
        premium_brands=args.premium_brands,
    )

    if args.postfilter:
        selector = {"id": product_id} if product_id is not None else {"nombre": nombre_val}
        ui = postfilter_recos(
            df=df,
            precio_col=args.precio_col,
            base_selector=selector,
            similares=subs,
            alternativas=alt,
            k=args.k,
        )
        if args.pretty:
            base_row = df.loc[df["id"] == product_id] if product_id is not None else df.loc[df["nombre"].astype(str) == nombre_val]
            base_row = base_row.iloc[0]
            _print_header(f"nombre={base_row['nombre']}", str(base_row["categoria_n3"]), float(base_row[args.precio_col]))
            print("- similares (N3, filtrados):")
            print(json.dumps(ui["similares"], ensure_ascii=False, indent=2))
            if ui["relacionados"]:
                print("- relacionados (misma N3):")
                print(json.dumps(ui["relacionados"], ensure_ascii=False, indent=2))
            print("- alternativas (cheap/premium):")
            print(json.dumps(ui["alternativas"], ensure_ascii=False, indent=2))
        else:
            print(json.dumps(ui, ensure_ascii=False, indent=2))
        return

    # Salida clásica JSON
    out = {"similar_substitutes": subs, "alternatives": alt}
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
