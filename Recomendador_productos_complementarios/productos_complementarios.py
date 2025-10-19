import pandas as pd
import argparse
import sys
import random
import json

df = "data\mercadona_final.csv"

BASE_RULES_FILE = 'Recomendador_productos_complementarios/base_rules_v3.json' 
try:
    with open(BASE_RULES_FILE, 'r', encoding='utf-8') as f:
        base_rules = json.load(f)
    print(f"✅ Base Rules cargadas GLOBALMENTE desde: {BASE_RULES_FILE}.")
except FileNotFoundError:
    print(f"❌ Error: Archivo de reglas base no encontrado: {BASE_RULES_FILE}")
    base_rules = {}
    sys.exit(1)

# --- Cargar Overrides ---
OVERRIDES_FILE = 'Recomendador_productos_complementarios/overrides.json'
try:
    with open(OVERRIDES_FILE, 'r', encoding='utf-8') as f:
        overrides = json.load(f)
    print(f"✅ Overrides cargadas GLOBALMENTE desde: {OVERRIDES_FILE}.")
except FileNotFoundError:
    print(f"⚠️  Advertencia: Archivo de overrides no encontrado: {OVERRIDES_FILE}. Continuando sin overrides.")
    overrides = {}

# ==============================================================================
# 2. FUNCIÓN DE RECOMENDACIÓN (Lógica Principal MEJORADA CON PRIORIZACIÓN)
# ==============================================================================

def obtener_recomendaciones(nombre_producto, df, base_rules, overrides, n_recomendaciones, per_slot_cap):
    
    if nombre_producto not in df['nombre'].values:
        return f"❌ Producto '{nombre_producto}' no encontrado en el catálogo. Intenta buscar un nombre exacto."

    producto_info = df[df['nombre'] == nombre_producto].iloc[0]
    categoria_n2 = producto_info.get('categoria_n2')
    categoria_n3 = producto_info.get('categoria_n3')
    categoria_n1 = producto_info.get('categoria_n1')
    
    target_n3_categories = []
    
    # 1. INTENTO N3 CRÍTICO: Override por nombre de producto (Clave: 'Naranja de mesa')
    override_producto_exacto = overrides.get(nombre_producto)
    
    if override_producto_exacto and 'sustituir_base' in override_producto_exacto:
        # ¡ÉXITO! Se encontró un Override de sustitución.
        # Usamos SÓLO esta regla y salimos de la lógica N2.
        target_n3_categories.extend(override_producto_exacto['sustituir_base'])
        print(f"DEBUG: Aplicando Override N3 por nombre: {nombre_producto}")
        
    else:
        # 2. INTENTO N2/N3: Si no hay sustitución directa, aplicamos la BaseRule N2
        # y luego verificamos Overrides de modificación (añadir/excluir).
        
        # 🚩 NUEVO: Lógica de selección de Receta N2 y extracción de Slots N3
        recipes = base_rules.get(categoria_n2, [])
        base_n3_slots = []
        
        if recipes:
            # Seleccionamos una receta al azar para demostrar la flexibilidad N2
            selected_recipe = random.choice(recipes) 
            # Extraemos SÓLO la categoría N3 de cada slot de la receta
            base_n3_slots = [slot['categoria_n3'] for slot in selected_recipe['slots']]
            print(f"DEBUG: Receta N2 seleccionada: {selected_recipe['nombre']}")
        
        # La lista base ahora son los slots N3 de la receta
        target_n3_categories.extend(base_n3_slots)
        
        # Aplicar Overrides por Categoría N3 o N2 (para añadir/excluir)
        override_rule_categoria = overrides.get(categoria_n3)
        if not override_rule_categoria:
            override_rule_categoria = overrides.get(categoria_n2)

        if override_rule_categoria:
            # Lógica de Adición (añadir_categorias)
            if 'añadir_categorias' in override_rule_categoria:
                # Se añaden a la lista de N3 objetivo
                target_n3_categories.extend(override_rule_categoria['añadir_categorias'])
            
            # Lógica de Exclusión (no_recomendar_categorias)
            if 'no_recomendar_categorias' in override_rule_categoria:
                # Se filtran de la lista de N3 objetivo
                target_n3_categories = [cat for cat in target_n3_categories if cat not in override_rule_categoria['no_recomendar_categorias']]
        
    # Aseguramos que no haya duplicados
    target_n3_categories = list(set(target_n3_categories))

    # 4. LÓGICA DE FALLBACK
    if not target_n3_categories:
        print(f"⚠️  FALLBACK ACTIVO: No hay BaseRule/Override para '{categoria_n2}'. Usando Fallback (N1: {categoria_n1}).")
        candidatos = df[df['categoria_n1'] == categoria_n1]
        
    else:
        # 🚩 CAMBIO CRUCIAL: Filtrar por la lista de categorías N3 objetivo
        candidatos = df[df['categoria_n3'].isin(target_n3_categories)]
        
    # 5. Filtrar el producto original
    recomendaciones_finales = candidatos[candidatos['nombre'] != nombre_producto]
    
    if len(recomendaciones_finales) == 0:
        return f"❌ No se encontraron productos complementarios en las categorías N3 objetivo ni en el fallback."

    # 6. Aplicar el límite por slot (per_slot_cap) y el límite total (n_recomendaciones)
    
    final_list = []
    
    # Si hay categorías N3 objetivo, aplicamos per-slot-cap
    if target_n3_categories:
        # 🚩 CAMBIO CRUCIAL: Iterar sobre la lista de N3 objetivo
        for cat_n3 in target_n3_categories:
            # 🚩 CAMBIO CRUCIAL: Filtrar candidatos por categoría N3
            candidatos_por_cat = recomendaciones_finales[recomendaciones_finales['categoria_n3'] == cat_n3].copy()
            
            if not candidatos_por_cat.empty:
                
                # --- LÓGICA DE PRIORIZACIÓN POR RELEVANCIA ---
                if 'relevancia_score' in candidatos_por_cat.columns:
                    candidatos_por_cat = candidatos_por_cat.sort_values(
                        by='relevancia_score', 
                        ascending=False
                    )
                # --- FIN LÓGICA DE PRIORIZACIÓN ---
                
                # Tomamos los N mejores (limitado por per_slot_cap)
                if len(candidatos_por_cat) > per_slot_cap:
                    final_list.append(candidatos_por_cat.head(per_slot_cap)) 
                else:
                    final_list.append(candidatos_por_cat)
        
        if final_list:
            recomendaciones_finales = pd.concat(final_list)
        else:
            return "❌ No se encontraron productos en las categorías N3 objetivo."


    # 7. Aplicar límite total y devolver resultado
    # 💡 CORRECCIÓN CRÍTICA: Definimos las columnas que queremos devolver, asegurando que 'id' esté incluida.
    columnas_a_devolver = ['id', 'nombre', 'categoria_n2', 'categoria_n3', 'precio', 'relevancia_score']

    if len(recomendaciones_finales) > n_recomendaciones:
        return recomendaciones_finales.sample(n_recomendaciones, random_state=42)[columnas_a_devolver]
    else:
        # Añadimos la columna relevancia_score a la salida para verificar el éxito
        return recomendaciones_finales[columnas_a_devolver] # 🚩 NUEVO: Añadimos N3 a la salida

# ==============================================================================
# 4. MANEJO DE ARGUMENTOS DE TERMINAL
# ==============================================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Motor de Recomendación Inteligente basado en BaseRules y Overrides.")
    parser.add_argument("--csv", type=str, required=True, help="Ruta al archivo mercadona_final.csv.")
    parser.add_argument("--query", type=str, required=True, help="Nombre EXACTO del producto a recomendar.")
    parser.add_argument("--limit", type=int, default=8, help="Máximo número total de recomendaciones a mostrar.")
    parser.add_argument("--per-slot-cap", type=int, default=1, help="Máximo número de productos por categoría recomendada (slot).")
    
    args = parser.parse_args()

    try:
        # 1. Cargar el DataFrame
        df_mercadona = pd.read_csv(args.csv)
        print(f"✅ Catálogo cargado: {len(df_mercadona)} productos.")

        # 🚩 NUEVO: Cargar el archivo JSON de reglas base
        BASE_RULES_FILE = 'Recomendador_productos_complementarios/base_rules_v3.json' # Asumimos el nombre del archivo sugerido
        try:
            with open(BASE_RULES_FILE, 'r', encoding='utf-8') as f:
                base_rules = json.load(f)
            print(f"✅ Base Rules cargadas desde: {BASE_RULES_FILE}.")
        except FileNotFoundError:
            print(f"❌ Error: Archivo de reglas base no encontrado: {BASE_RULES_FILE}")
            sys.exit(1)
        # 🟢 AÑADIDO: Cargar el archivo JSON de Overrides
        OVERRIDES_FILE = 'Recomendador_productos_complementarios/overrides.json'
        try:
            with open(OVERRIDES_FILE, 'r', encoding='utf-8') as f:
                overrides = json.load(f) # <--- ¡Ahora 'overrides' se define aquí!
            print(f"✅ Overrides cargadas desde: {OVERRIDES_FILE}.")
        except FileNotFoundError:
            # Es importante inicializarlo como un diccionario vacío para que el código no falle
            # si el archivo aún no existe (o si queremos prescindir de overrides por un momento).
            print(f"⚠️  Advertencia: Archivo de overrides no encontrado: {OVERRIDES_FILE}. Continuando sin overrides.")
            overrides = {}   

        # 2. NUEVA: Preparación del DataFrame (Asignación de Relevancia)
        # ESTO ES CRUCIAL PARA CORREGIR LA SELECCIÓN ILÓGICA
        df_mercadona['relevancia_score'] = 1.0 # Score base para todos
        
        # ... (Bloque de asignación de scores permanece igual)

        # Aumentar la relevancia de productos esenciales (Score 3.0)
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Aceite de Oliva|Tomate Frito|Pesto|Queso rallado|Carne Picada|Leche Entera|Leche Semidesnatada', case=False), 'relevancia_score'] = 3.0

        #🚩NUEVO: Aumentar la relevancia de verduras de cocina para Aceite (Score 3.0)
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Pimiento|Cebolla|Ajo|Espinacas|Brócoli|Judías|Ensalada', case=False), 'relevancia_score'] = 3.0

        # 🚩 NUEVO: Priorizar pollo/pavo por su uso universal (Score 3.0)
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Pechuga de pollo|Pechuga de pavo|Contramuslo', case=False), 'relevancia_score'] = 3.0

        # 🚩 Asegurarse de que el producto de tortilla tenga score alto (si no lo tiene ya)
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Tortillas de trigo', case=False), 'relevancia_score'] = 3.0

        # Disminuir la relevancia de productos de nicho, ilógicos o frutas congeladas (Score 0.5)
        # AÑADIR LAS PALABRAS CLAVE 'Frutas', 'Fresas', 'Bayas', 'Congeladas' a esta lista.
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Bicarbonato|Melocotón en almíbar|Carrillada|Salsa de Soja|Frutas|Tropical|Smoothie|Fresas|Bayas|Mix de frutas|Enteras ultracongeladas', case=False), 'relevancia_score'] = 0.5
        # ^--- LISTA AMPLIADA: Ahora excluirá Fresas, Frutas Congeladas, etc.
        
        # 3. Ejecutar el motor de recomendación
        print(f"\n🔍 Buscando recomendaciones para: '{args.query}'...")
        
        # 🚩 MODIFICADO: Ahora pasamos 'base_rules' que se cargó del JSON
        recomendaciones = obtener_recomendaciones(
            args.query, 
            df_mercadona, 
            base_rules, # Cargado desde el JSON
            overrides, 
            args.limit, 
            args.per_slot_cap
        )

        # 4. Mostrar resultados
        print("-" * 50)
        if isinstance(recomendaciones, str):
            print(recomendaciones)
        else:
            print(f"Resultado de la recomendación (Total: {len(recomendaciones)}):")
            # Mostramos la columna relevancia_score para verificar el éxito de la priorización
            print(recomendaciones)
            print("-" * 50)

    except FileNotFoundError:
        print(f"❌ Error: El archivo CSV no se encontró en la ruta: {args.csv}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Ocurrió un error: {e}")
        # sys.exit(1) # Puedes comentar esto para ver la traza de error completa
