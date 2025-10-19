# ==============================================================================
# SECCIÓN 0: IMPORTACIONES

from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from datetime import datetime
import json
import requests 
from typing import List, Dict, Any 
import pandas as pd
import random
import os

# --- IMPORTACIÓN DEL MÓDULO DE RECOMENDACIÓN ---
# Este es un punto CRÍTICO. Intentamos importar nuestro propio script que contiene la lógica del recomendador.
# Usamos un bloque 'try...except' para que la aplicación no se caiga si el archivo no se encuentra.
try:
    # Le decimos a Python que busque en la carpeta 'Recomendador_productos_complementarios' un archivo llamado 'productos_complementarios.py'
    # y que de ahí importe el contenido con el alias 'rc'.
    from Recomendador_productos_complementarios import productos_complementarios as rc
except ImportError:
    # Si la importación falla, imprimimos un error en la consola para saber qué ha pasado.
    print("ERROR: No se pudo importar el módulo 'productos_complementarios.py'. Asegúrate de que la carpeta 'Recomendador_productos_complementarios' existe y contiene el script.")
    # Establecemos 'rc' a None. Esto nos permite comprobar más adelante si el módulo se cargó correctamente antes de intentar usarlo.
    rc = None

# NUEVA IMPORTACIÓN
try:
    from Recomendador_productos_similares import productos_similares as rs
except ImportError:
    print("ERROR: No se pudo importar el módulo 'productos_similares.py'. Asegúrate de que la carpeta 'Recomendador_productos_similares' existe y contiene el script.")
    rs = None

# NUEVA IMPORTACIÓN
try:
    # Le decimos a Python que busque en la carpeta 'Recomendador_ofertas'
    from Recomendador_ofertas import productos_en_oferta as ro
    print("Módulo 'productos_en_oferta.py' importado con éxito como ro.")
except ImportError:
    print("ERROR: No se pudo importar el módulo 'productos_en_oferta.py'. Asegúrate de que la carpeta 'Recomendador_ofertas' existe y contiene el script.")
    ro = None

# NUEVA IMPORTACIÓN (REPOSICIÓN)
try:
    from Recomendador_reponer_productos import replenish_model as re
    print("Módulo 'replenish_model.py' importado con éxito como re.")
except ImportError:
    print("ERROR: No se pudo importar el módulo 'replenish_model.py'. Asegúrate de que la carpeta 'Recomendador_reponer_productos' existe y contiene el script.")
    re = None

# ==============================================================================
# SECCIÓN 1: CONFIGURACIÓN INICIAL DE LA APLICACIÓN
# ==============================================================================

# Creamos la instancia principal de nuestra aplicación Flask.
# '__name__' es una variable especial de Python que ayuda a Flask a saber dónde buscar recursos como las plantillas HTML.
app = Flask(__name__)

# Cámbiala por una cadena de texto larga y aleatoria.
app.secret_key = 'Mercadona' 
# --- Constantes de Archivos de Datos ---
# Definimos los nombres de nuestros archivos de datos en variables para que sea más fácil cambiarlos en el futuro.
CATEGORIES_FILE = 'mercadona_all_categories.json'
PRODUCTS_FILE = 'data/mercadona_final.csv'

# --- CONFIGURACIÓN PARA REPOSICIÓN (AÑADIDO) ---
# ⚠️ AJUSTA LA RUTA DEL ARCHIVO DE HISTORIAL SI ES NECESARIO ⚠️
HISTORIAL_FILE = 'data/historial_bruto_c952.csv' 
ID_CON_HISTORIAL_ACTUAL = 'C952' # ID Fijo de cliente para la demo (Lo cambiaremos por la sesión más tarde)
HISTORIAL_PROCESADO = pd.DataFrame() # DataFrame global para guardar el historial limpio
MAX_REPLENISH_RECOMENDATIONS = 3 # Máximo a mostrar
# -------------------------------------------------

# Usamos 2 ofertas para que el widget se vea bien en el espacio asignado (w-1/4)
NUM_OFERTAS_A_MOSTRAR = 2 
OFERTAS_PROCESADAS: List[Dict[str, str]] = [] # Contendrá la lista completa de ofertas (cargada una sola vez)
OFERTAS_INDEX: int = 0 # Índice para la rotación actual

# ==============================================================================
# SECCIÓN 2: CARGA Y PREPROCESAMIENTO DE DATOS
# Esta función se encarga de leer los archivos JSON y CSV y prepararlos para su uso en la aplicación.
# Se ejecutará UNA SOLA VEZ cuando la aplicación se inicie.
# =============================================================================

def load_all_data():
    """
    Carga, procesa el JSON de categorías y el CSV de productos.
    También asigna una puntuación de 'relevancia' manual a ciertos productos.
    """
    
    # --- 1. Carga y Estructuración de Categorías (MANTENER) ---
    try:
        with open(CATEGORIES_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        data = []

    # Se mantiene la definición de structured_categories
    structured_categories = {}
    
    main_categories = sorted([
        item for item in data if item.get('level') == 1
    ], key=lambda x: x['name'])
    
    for main_cat in main_categories:
        main_name = main_cat['name']
        subcategories = sorted([
            item for item in data 
            if item.get('level') == 2 and item.get('path', '').startswith(main_name)
        ], key=lambda x: x['name'])
        structured_categories[main_name] = subcategories

    
    # --- 2. Carga y Preprocesamiento de Productos (NUEVA LÓGICA) ---
    # Usamos global rs para acceder al módulo importado
    global rs 
    productos_df = pd.DataFrame() 
    

    try:
        if rs:
            # Usamos rs.load_data, que añade la columna 'nombre_norm' (SOLUCIONA EL ERROR)
            productos_df = rs.load_data(PRODUCTS_FILE, 'precio_por')
            print("DataFrame cargado y preprocesado con éxito usando rs.load_data().")
        else:
            # Fallback (carga simple si rs no existe)
            productos_df = pd.read_csv(PRODUCTS_FILE, low_memory=False)
            print("Advertencia: rs no cargado. Usando pd.read_csv. El modelo similar fallará.")

        # --- ASIGNACIÓN DE RELEVANCIA (Tú lógica) ---
        df_mercadona = productos_df
        # Aseguramos que la columna exista para evitar fallos si rs.load_data no la creó
        if 'relevancia_score' not in df_mercadona.columns:
            df_mercadona['relevancia_score'] = 1.0
            
        # Lógica de asignación de puntuaciones
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Aceite de Oliva|Tomate Frito|Pesto|Queso rallado|Carne Picada|Leche Entera|Leche Semidesnatada', case=False), 'relevancia_score'] = 3.0
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Pimiento|Cebolla|Ajo|Espinacas|Brócoli|Judías|Ensalada', case=False), 'relevancia_score'] = 3.0
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Pechuga de pollo|Pechuga de pavo|Contramuslo', case=False), 'relevancia_score'] = 3.0
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Tortillas de trigo', case=False), 'relevancia_score'] = 3.0
        df_mercadona.loc[df_mercadona['nombre'].str.contains('Bicarbonato|Melocotón en almíbar|Carrillada|Salsa de Soja|Frutas|Tropical|Smoothie|Fresas|Bayas|Mix de frutas|Enteras ultracongeladas', case=False), 'relevancia_score'] = 0.5
        
        # Conversiones numéricas y limpieza final
        df_mercadona['precio'] = pd.to_numeric(df_mercadona['precio'], errors='coerce') 
        df_mercadona['id'] = pd.to_numeric(df_mercadona['id'], errors='coerce') 
        productos_df = df_mercadona.fillna('') 

    except Exception as e:
        print(f"Error: Fallo al cargar o preprocesar el DataFrame principal: {e}. Inicializando vacío.")
        # Aseguramos la columna 'nombre_norm' en caso de fallo
        productos_df = pd.DataFrame(columns=['id', 'nombre', 'marca', 'categoria_n1', 'categoria_n2', 'categoria_n3', 'precio', 'precio_por', 'contenido_cantidad', 'image_url', 'relevancia_score', 'nombre_norm']).fillna('')

    # 🌟 NUEVA LÓGICA: CARGA Y PREPROCESAMIENTO DE OFERTAS (usando ro)
    # ====================================================================
    # Declaramos las variables de estado global que vamos a modificar
    global OFERTAS_PROCESADAS, OFERTAS_INDEX, NUM_OFERTAS_A_MOSTRAR, ro
    if ro:
        try:
            # LLAMADA 1: Obtener los datos sin procesar usando el módulo 'ro'
            productos_en_oferta_raw = ro.obtener_datos_oferta_api_real()
            
            # LLAMADA 2: Procesar los datos a nuestro formato final
            OFERTAS_PROCESADAS = ro.procesar_ofertas(productos_en_oferta_raw)
            print(f"[{len(OFERTAS_PROCESADAS)}] ofertas cargadas y procesadas usando ro.")
            
            # LLAMADA 3: Inicializar el índice para la primera rotación
            if OFERTAS_PROCESADAS:
                # Obtenemos el índice del segundo lote, listo para la primera rotación
                _, OFERTAS_INDEX = ro.obtener_rotacion_ofertas(OFERTAS_PROCESADAS, NUM_OFERTAS_A_MOSTRAR, 0)
        except Exception as e:
            print(f"Error al inicializar ofertas con ro: {e}")
    else:
        print("Advertencia: El módulo de ofertas (ro) no está disponible, las ofertas no se cargarán.")
    # ====================================================================  


    # ====================================================================
    # 🌟 NUEVA LÓGICA: CARGA Y PROCESAMIENTO DE HISTORIAL PARA REPOSICIÓN
    # ====================================================================
    global HISTORIAL_PROCESADO, re, HISTORIAL_FILE
    if re:
        try:
            # Llama al ETL para limpiar el historial bruto
            HISTORIAL_PROCESADO = re.procesar_historial_bruto(HISTORIAL_FILE)
            if not HISTORIAL_PROCESADO.empty:
                print(f"[{len(HISTORIAL_PROCESADO)}] transacciones cargadas y procesadas para reposición.")
            else:
                print("Advertencia: Historial de reposición cargado vacío.")
        except Exception as e:
            print(f"Error al cargar o procesar historial para reposición con re: {e}")
    # ====================================================================  
    
    # La función devuelve los dos objetos de datos que hemos preparado.
    return structured_categories, productos_df

# --- Ejecución de la carga de datos ---
# Llamamos a la función anterior para cargar todo en memoria cuando el servidor arranca.
CATEGORIAS_ESTRUCTURADAS, PRODUCTOS_DF = load_all_data()

# Establecemos una categoría por defecto para mostrar cuando el usuario entra por primera vez.
if CATEGORIAS_ESTRUCTURADAS:
    # Será la primera categoría principal de nuestra lista ordenada.
    CATEGORIA_ACTIVA_DEFAULT = list(CATEGORIAS_ESTRUCTURADAS.keys())[0]
else:
    # Si no se cargaron categorías, la dejamos como None.
    CATEGORIA_ACTIVA_DEFAULT = None


# 🌟 FUNCIÓN PARA GENERAR ID DE TICKET 🌟
def generate_ticket_id():
    """
    Genera un ID de ticket en el formato: TYYYYMMDD (9 caracteres).
    Ejemplo: T20251017 
    """
    from datetime import datetime # Nos aseguramos de tenerla importada si no está arriba
    now = datetime.now()
    date_part = now.strftime("%Y%m%d") # Formato: YYYYMMDD
    return f"T{date_part}"
# ==============================================================================
# SECCIÓN 3a: "WRAPPER" PARA EL MODELO DE RECOMENDACIÓN
# ==============================================================================
def get_complementary_recommendations(product_name): 
    """
    Llama a la lógica de 'obtener_recomendaciones' del script externo ('rc').
    Muestra TODOS los productos devueltos por el modelo.
    """
    
    if rc is None:
        return []

    # Puedes eliminar estas variables o ajustarlas, pero el límite ya no se aplicará aquí.
    # TARGET_N_RECOMENDACIONES = 2 # <-- ESTO YA NO ES RELEVANTE AQUÍ
    MAX_CANDIDATES = 8 # Pide un pool grande o el máximo que quieras mostrar
    PER_SLOT_CAP = 2 # Ajusta esto si quieres más de 1 producto por categoría N3
    
    try:
        # --- Llamada al script externo ---
        recommendations_result = rc.obtener_recomendaciones(
            product_name,
            PRODUCTOS_DF,
            rc.base_rules,
            rc.overrides,
            MAX_CANDIDATES, # Ahora el límite lo define tu modelo (MAX_CANDIDATES)
            PER_SLOT_CAP
        )
        
        # 1. Manejar si el resultado es inválido o vacío
        if isinstance(recommendations_result, str) or recommendations_result is None or recommendations_result.empty:
             return []

        # 2. Convertir el DataFrame a una lista de diccionarios. 
        recommendations_dict_list = recommendations_result.to_dict('records')

        # 👇 CAMBIO CLAVE: YA NO HAY MUESTREO ALEATORIO.
        # Todos los productos devueltos por el modelo son seleccionados:
        selected_recommendations = recommendations_dict_list
        # ----------------------------------------
            
        # --- Formateo de los resultados seleccionados ---
        final_recommendations = []
        for item in selected_recommendations:
            
            # ... (Lógica de formateo)
            # ... (ESTE BUCLE DE FORMATEO NO CAMBIA)
            
            try:
                # Usamos float() para asegurar la conversión si el dato viene de Pandas.
                product_id = int(float(item['id'])) 
                price = float(item['precio'])
                
                final_recommendations.append({
                    'id': product_id, 
                    'name': item['nombre'],
                    'price': price,
                    'image_url': item.get('image_url', ''), 
                    'type': 'Complementario'
                })
            except (ValueError, TypeError) as conv_error:
                print(f"ERROR DE CONVERSIÓN en Recomendación Complementaria para '{item.get('nombre', 'N/A')}': {conv_error}")
                continue 

        return final_recommendations

    except AttributeError as e:
        print(f"ERROR (RC Atributo): No se encontró la función o variables necesarias en el script complementario: {e}")
        return []
    except Exception as e:
        # Si sigue fallando con 'id' es que 'recommendations_result' no es un DF o la columna 'id' no existe.
        print(f"ERROR (General): Fallo al procesar recomendaciones: {e}")
        return []


# ==============================================================================
# 3b. WRAPPER para el Modelo Similares/Alternativas
# ==============================================================================
def get_similar_recommendations(product_id): 
    """
    Llama a la lógica de sustitutos y alternativas del script rs.
    Devuelve los resultados filtrados y consolidados.
    """
    if rs is None:
        # Devuelve estructura vacía para evitar fallos en el frontend
        return {'similares': [], 'relacionados': [], 'alternativas': {}}
        
    # Parámetros del modelo (ajustables)
    K_SIMILARES = 5     # Número máximo de sustitutos/relacionados a devolver
    ALPHA = 0.7         # Peso para TF-IDF vs Precio en Similares
    PRECIO_COL = 'precio_por' # Columna de precio por unidad

    try:
        # 1. Obtener sustitutos similares (misma categoria_n3)
        subs = rs.similar_substitutes(
            PRODUCTOS_DF,
            PRECIO_COL,
            product_id=product_id, # Usamos el ID numérico
            k=K_SIMILARES,
            alpha=ALPHA,
            exclude_same_name=True,
            brand_diversity_bonus=0.05,
        )

        # 2. Obtener alternativas barato/premium (misma familia N1/N2/N3)
        alt = rs.cheaper_and_premium(
            PRODUCTOS_DF,
            PRECIO_COL,
            product_id=product_id,
            premium_brands=None, 
        )
        
        # 3. Aplicar Post-filtro para consolidar (similares, relacionados, alternativas)
        # El post-filtro limpia, aplica el filtro (N1,N2) y rellena relacionados
        selector = {"id": product_id}
        
        recos_ui = rs.postfilter_recos(
            df=PRODUCTOS_DF,
            precio_col=PRECIO_COL,
            base_selector=selector,
            similares=subs,
            alternativas=alt,
            k=K_SIMILARES,
        )
        
        # --- Formato y limpieza de la salida para el front-end ---
        final_recos = {'similares': [], 'relacionados': [], 'alternativas': {}}
        
        # Helper para formatear listas de productos
        def format_reco_list(items, reco_type):
            formatted = []
            for item in items:
                try:
                    formatted.append({
                        'id': int(float(item.get('id', 0))),
                        'name': item.get('nombre', 'N/A'),
                        'price': float(item.get(PRECIO_COL, 0)),
                        # Es importante que añadas 'image_url' a tu DF o a la salida si el front lo necesita.
                        'image_url': '', 
                        'type': reco_type
                    })
                except Exception:
                    # Saltamos ítems malformados
                    continue
            return formatted

        # Formatear Similares y Relacionados
        final_recos['similares'] = format_reco_list(recos_ui['similares'], 'Similar')
        final_recos['relacionados'] = format_reco_list(recos_ui['relacionados'], 'Relacionado')
        
        # Formatear Alternativas (Barata y Premium)
        if recos_ui['alternativas'].get('cheapest'):
            item = recos_ui['alternativas']['cheapest']
            final_recos['alternativas']['cheapest'] = {
                'id': int(float(item.get('id', 0))),
                'name': item.get('nombre', 'N/A'),
                'price': float(item.get(PRECIO_COL, 0)),
                'image_url': '',
                'type': 'Alternativa Barata'
            }
        
        if recos_ui['alternativas'].get('premium'):
            item = recos_ui['alternativas']['premium']
            final_recos['alternativas']['premium'] = {
                'id': int(float(item.get('id', 0))),
                'name': item.get('nombre', 'N/A'),
                'price': float(item.get(PRECIO_COL, 0)),
                'image_url': '',
                'type': 'Alternativa Premium'
            }
            
        return final_recos

    except Exception as e:
        print(f"ERROR al ejecutar el modelo similar/alternativas: {e}")
        return {'similares': [], 'relacionados': [], 'alternativas': {}}
# ==============================================================================
# SECCIÓN 4: RUTAS DE LA APLICACIÓN (Las "páginas" de nuestra web)
# Cada función definida aquí con '@app.route(...)' corresponde a una URL.
# ==============================================================================

@app.route('/login', methods=['GET', 'POST'])
def login():
    """
    Maneja la vista de Login. Guarda CUALQUIER ID de usuario en la sesión.
    session['user_id'] es ahora el ID de cliente dinámico.
    """
    # Si el usuario ya está logueado, lo redirigimos a la página de inicio.
    if session.get('user_id'):
        return redirect(url_for('index'))

    if request.method == 'POST':
        # 1. Obtener los datos del formulario (tal como lo pediste)
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        # 2. Lógica de Autenticación Abierta (acepta cualquier ID)
        if username and password:
            
            # Guardamos el ID que el cliente introduzca (ej: 'G201')
            client_id_entered = username.upper()
            
            # 💾 ¡ESTO ES LO CLAVE! Guardamos el ID dinámico en la sesión.
            session['user_id'] = client_id_entered
            session['username'] = f"Cliente {client_id_entered}" 
            
            # Redirigimos a la página de inicio
            return redirect(url_for('index'))
        
        # Si falla la validación
        error = "Usuario o contraseña inválidos."
        return render_template('login.html', error=error)

    # Si es GET, mostramos el formulario de login.
    return render_template('login.html', error=None)

@app.route('/logout')
def logout():
    """Cierra la sesión del usuario."""
    # Limpiamos los datos importantes de la sesión.
    session.pop('user_id', None)
    session.pop('username', None)
    session.pop('cart', None) 
    return redirect(url_for('login'))

# ==============================================================================
@app.route('/')
def index():
    """Página de inicio. Redirige a login si no hay sesión."""
    
    # 🚨 CRÍTICO: Si no hay un ID de usuario en la sesión, forzamos el login.
    if 'user_id' not in session:
        return redirect(url_for('login'))
    # Lógica de redirección: en lugar de tener una página de inicio vacía,
    # redirigimos automáticamente al usuario a la primera categoría disponible.
    default_main_cat = CATEGORIA_ACTIVA_DEFAULT
    default_sub_cat = None
    
    sub_cats = CATEGORIAS_ESTRUCTURADAS.get(default_main_cat, [])
    if sub_cats:
        default_sub_cat = sub_cats[0]['name']

    # Redirige a la URL de la categoría y subcategoría por defecto.
    if default_sub_cat:
        return redirect(url_for('categorias', main_cat_name=default_main_cat, sub_cat_name=default_sub_cat))
    else:
        # Si una categoría principal no tuviera subcategorías, redirige solo a la principal.
        return redirect(url_for('categorias', main_cat_name=default_main_cat))
        
# Esta decoración de ruta permite que la URL tenga una o dos partes.
# Ej: /categorias/Lácteos y Huevos
# Ej: /categorias/Lácteos y Huevos/Leche
@app.route('/categorias/<main_cat_name>') 
@app.route('/categorias/<main_cat_name>/<sub_cat_name>') 
def categorias(main_cat_name, sub_cat_name=None):
    """Muestra los productos de una categoría o subcategoría específica."""
    
    # Si alguien intenta acceder a una categoría principal que no existe, lo mandamos al inicio.
    if main_cat_name not in CATEGORIAS_ESTRUCTURADAS:
        return redirect(url_for('index'))

    # Obtenemos la lista de subcategorías para la categoría principal activa.
    sub_categories = CATEGORIAS_ESTRUCTURADAS.get(main_cat_name, [])
    
    # Si se accede solo a la categoría principal (ej: /Lacteos y Huevos),
    # seleccionamos la primera subcategoría (ej: /Leche) como activa por defecto.
    if not sub_cat_name and sub_categories:
        sub_cat_name = sub_categories[0]['name']
    elif not sub_cat_name:
        # Caso raro: una categoría principal sin subcategorías.
        sub_cat_name = main_cat_name
        
    # --- Filtrado de Productos ---
    def get_products_by_category(main_cat_name, sub_cat_name=None):
        # Filtramos el DataFrame de pandas para obtener solo los productos que coinciden.
        df_filtered = PRODUCTOS_DF[PRODUCTOS_DF['categoria_n1'] == main_cat_name].copy()
        if sub_cat_name:
            df_filtered = df_filtered[df_filtered['categoria_n2'] == sub_cat_name]
        # Convertimos el DataFrame filtrado a una lista de diccionarios, que es fácil de usar en HTML.
        return df_filtered.to_dict('records')

    productos = get_products_by_category(main_cat_name, sub_cat_name)

    # Devolvemos el archivo 'categorias.html' y le pasamos todas las variables que necesita para mostrar la página correctamente.
    return render_template(
        'categorias.html', 
        categorias=CATEGORIAS_ESTRUCTURADAS,   # Toda la estructura de categorías para el menú lateral.
        active_main_category=main_cat_name, # Para saber cuál resaltar en el menú.
        active_sub_category=sub_cat_name,   # Para saber cuál resaltar en el submenú.
        sub_categories=sub_categories,      # La lista de subcategorías de la categoría activa.
        productos=productos,                # La lista de productos a mostrar en la cuadrícula.
        default_category=CATEGORIA_ACTIVA_DEFAULT # Para enlaces generales que necesiten volver al inicio.
    )

# En app.py, dentro de la SECCIÓN 4: RUTAS DE LA APLICACIÓN

@app.route('/categorias/', methods=['GET'])
@app.route('/categorias', methods=['GET'])
def categorias_root():
    """
    Maneja las URLs '/categorias' y '/categorias/' redirigiendo a la
    primera categoría principal disponible para evitar el error 404.
    """
    global CATEGORIAS_ESTRUCTURADAS 
    
    # 1. Verificar si hay categorías cargadas
    if CATEGORIAS_ESTRUCTURADAS:
        # 2. Obtener el nombre de la primera categoría principal
        first_cat = list(CATEGORIAS_ESTRUCTURADAS.keys())[0]
        
        # 3. Redirigir a la URL completa y válida que sí tiene una ruta definida
        # Esto redirige, por ejemplo, a: /categorias/Aceite,%20especias%20y%20salsas
        return redirect(url_for('categorias', main_cat_name=first_cat))
        
    # Si no hay CATEGORIES_STRUCTURE, redirigir al inicio por seguridad
    return redirect(url_for('index'))


# En app.py, dentro de la SECCIÓN 4 (Rutas de la Aplicación):

def get_client_lists(client_id):
    """
    Recupera todas las listas de la compra del cliente activo de la sesión.
    Si no existen, inicializa el diccionario.
    """
    lists_key = f'lists_{client_id}'
    # Inicializa si no existe
    if lists_key not in session:
        session[lists_key] = {}
    return session[lists_key]


@app.route('/listas', methods=['GET', 'POST'])
def listas():
    """
    Maneja la vista de listas de la compra, permitiendo crear, seleccionar y eliminar listas.
    """
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    client_id = session['user_id']
    all_lists = get_client_lists(client_id)
    active_list_name = session.get('active_list_name')
    error_message = None
    
    # --- Manejar acciones (POST) ---
    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'create_list':
            # 1. Creación de una nueva lista
            new_list_name = request.form.get('new_list_name', '').strip()
            if not new_list_name:
                error_message = "El nombre de la lista no puede estar vacío."
            elif new_list_name in all_lists:
                error_message = f"La lista '{new_list_name}' ya existe. Intenta con otro nombre."
            else:
                # 💾 Crear la lista vacía y guardarla en la sesión
                all_lists[new_list_name] = {} 
                session[f'lists_{client_id}'] = all_lists 
                session['active_list_name'] = new_list_name # Establecer como activa
                return redirect(url_for('listas')) 

        elif action == 'select_list':
            # 2. Selección de una lista existente
            selected_list = request.form.get('select_list')
            if selected_list and selected_list in all_lists:
                session['active_list_name'] = selected_list
            return redirect(url_for('listas'))
            
        elif action == 'delete_list':
            # 3. Eliminación de una lista
            list_to_delete = request.form.get('list_to_delete')
            if list_to_delete and list_to_delete in all_lists:
                del all_lists[list_to_delete]
                session[f'lists_{client_id}'] = all_lists
                
                # Si la lista eliminada era la activa, deseleccionarla
                if list_to_delete == active_list_name:
                    session.pop('active_list_name', None)
                
            return redirect(url_for('listas'))
        
    # --- Mostrar la vista (GET) ---
    current_list_content = None
    if active_list_name and active_list_name in all_lists:
        # Si hay una lista activa, cargamos su contenido
        current_list_content = all_lists[active_list_name]
    
    # Pasamos el DF de PRODUCTOS a la plantilla para la búsqueda (Necesario para el JS del paso 3)
    productos_json = PRODUCTOS_DF.to_dict('records') # Asumo que tienes PRODUCTOS_DF cargado.
    
    return render_template('listas.html', 
                            all_lists=all_lists, 
                            active_list_name=active_list_name,
                            current_list_content=current_list_content,
                            error_message=error_message,
                            productos_json=productos_json) # Lo añadimos para el JS
# ==============================================================================
# SECCIÓN 5: RUTA DE LA API
# Esta ruta no devuelve HTML. Devuelve datos en formato JSON.
# Es llamada por el JavaScript de la página cada vez que el usuario hace clic en "Añadir al carrito".
# ==============================================================================
# SECCIÓN 5: RUTA DE LA API - Nueva función para cargar el dropdown
@app.route('/api/get_cart', methods=['GET'])
def api_get_cart():
    """Devuelve el contenido actual del carrito para renderizar el dropdown."""
    cart = session.get('cart', {})
    
    # Convertimos el diccionario del carrito a una lista de productos para el JavaScript.
    cart_list = []
    for product_id, item in cart.items():
        item_copy = item.copy()
        # El frontend usa el 'id' para los botones de +,-,🗑️.
        item_copy['id'] = product_id 
        cart_list.append(item_copy)
        
    return jsonify(cart_list)
# ===============================================================================
# SECCIÓN 5: RUTA DE LA API - Función para el botón (-)
@app.route('/api/remove_from_cart/<cart_key>', methods=['DELETE'])
def api_remove_from_cart(cart_key):
    """Elimina un producto del carrito por su Clave (ID) o decrementa la cantidad (usado por el botón '-')."""
    cart = session.get('cart', {})
    product_removed = False

    if cart_key in cart:
        item = cart[cart_key]
        if item['quantity'] <= 1:
            del cart[cart_key] # Eliminar la entrada si es 1 o menos
            product_removed = True
        else:
            item['quantity'] -= 1 # Decrementar la cantidad
            product_removed = True
    
    # 💾 Guardar los cambios en la sesión
    session['cart'] = cart
    
    # ⚠️ CRÍTICO: Recalcular totales para devolverlos al JS
    new_total = sum(item['price'] * item['quantity'] for item in cart.values())
    cart_count = sum(item['quantity'] for item in cart.values())
    
    if product_removed:
        return jsonify({
            'success': True, 
            'message': 'Producto eliminado/cantidad reducida.',
            'new_total': "{:.2f}".format(new_total), 
            'cart_count': cart_count
        }), 200
    else:
        # Si no se encuentra, devolvemos el estado actual del carrito
        return jsonify({
            'success': False, 
            'message': 'Producto no encontrado.',
            'new_total': "{:.2f}".format(new_total), 
            'cart_count': cart_count
        }), 404
# ==========================================================
# ... (Código existente de otras rutas API, como api_remove_from_cart)

# 🌟 NUEVA FUNCIÓN: Guardar transacción en el historial CSV 🌟
def append_to_history_csv(new_transactions: List[Dict[str, Any]]):
    """
    (...)
    """
    global HISTORIAL_FILE
    
    # 1. Crear DataFrame con las nuevas transacciones
    new_df = pd.DataFrame(new_transactions)
    
    # 🌟 CORRECCIÓN 1: Definir el orden de columnas de tu ejemplo
    # (Ticket, Cliente, Fecha, Nombre, Cantidad)
    columns_order = ['ID_TICKET', 'ID_CLIENTE', 'FECHA', 'PRODUCTO', 'CANTIDAD']
    new_df = new_df[columns_order]

    # 2. Determinar si el archivo existe
    file_exists = os.path.isfile(HISTORIAL_FILE)
    
    # (El comentario 'ESTO ES LO QUE FALTA' ya no es necesario, tu código es correcto)
    try:
        new_df.to_csv(
            HISTORIAL_FILE, 
            mode='a',
            # 🌟 CORRECCIÓN 2: Forzar 'header=False' para que NUNCA escriba
            # los nombres de las columnas, coincidiendo con tu historial_bruto.
            header=False, 
            index=False,
            encoding='utf-8'
        )
        print(f"[{len(new_transactions)}] nuevas transacciones añadidas a {HISTORIAL_FILE} con éxito.")
    except Exception as e:
        print(f"ERROR al guardar historial en CSV: {e}")
    # ==========================================================
    # La función debe terminar aquí.
# ==============================================================================

# ==============================================================================
# 🎯 REEMPLAZO CRÍTICO: Nueva Lógica de Checkout (Guarda en CSV y Limpia el Carrito)
# ==============================================================================
@app.route('/api/checkout', methods=['POST'])
def checkout():
    
    # 1. Validaciones
    user_id = session.get('user_id')
    cart = session.get('cart', {})
    total = sum(item['price'] * item['quantity'] for item in cart.values())
    
    if not user_id:
        return jsonify({'success': False, 'message': 'Sesión de usuario no válida.'}), 401
    
    if not cart:
        return jsonify({'success': False, 'message': 'El carrito está vacío.'}), 400

    # 2. Generar Ticket y Preparar Transacciones
    now = datetime.now()
    ticket_id = generate_ticket_id() 
    
    # 🌟 CORRECCIÓN 1: Usar solo la fecha, como en tu ejemplo (YYYY-MM-DD)
    date_only = now.strftime('%Y-%m-%d')

    transactions_to_save = []
    
    for cart_key, item in cart.items():
        try:
            # 🌟 CORRECCIÓN 2: El nombre del producto ya está en el 'item' del carrito
            product_name = item['name']
            
            transactions_to_save.append({
                'ID_CLIENTE': user_id,
                'ID_TICKET': ticket_id,
                'FECHA': date_only,
                # 🌟 CORRECCIÓN 3: Guardamos el nombre (le llamamos 'PRODUCTO')
                'PRODUCTO': product_name, 
                # 🌟 CORRECCIÓN 4: Lo guardamos como float (ej: 1.0)
                'CANTIDAD': float(item['quantity']) 
            })
        except Exception as e:
            print(f"Error al procesar el ítem del carrito {cart_key} para el historial: {e}")
            continue

    # 3. Guardar el historial (LLAMADA CRÍTICA)
    if transactions_to_save:
        # Aquí es donde se ejecuta la función que escribe en historial_bruto_c952.csv
        append_to_history_csv(transactions_to_save) 
    
    # 4. Guardar datos en sesión (para la página de éxito) y Limpiar Carrito
    session['last_total'] = "{:.2f}".format(total)
    session['last_ticket_id'] = ticket_id
    session.pop('cart', None) # Limpiar el carrito después de la compra

    # 5. Respuesta final (Redirige al frontend a la página de éxito)
    return jsonify({
        'success': True,
        # Asumo que tiene una ruta 'checkout_success' para mostrar la confirmación.
        'redirect_url': url_for('checkout_success', ticket_id=ticket_id) 
    })
# ==============================================================================

# --- NUEVA RUTA PARA LA PÁGINA DE ÉXITO ---
@app.route('/pago-exitoso/<ticket_id>')
def checkout_success(ticket_id):
    """Muestra la página de confirmación de pago."""
    # 1. Recuperamos el total que guardamos en la función api_checkout
    total = session.pop('last_total', '0.00') 
    
    # 2. Aseguramos que default_category esté disponible para base.html
    # (Asumo que CATEGORIAS_ESTRUCTURADAS está definido globalmente)
    first_category = next(iter(CATEGORIAS_ESTRUCTURADAS.keys()), None) 
    
    # 3. Renderizamos la plantilla con los datos
    return render_template('checkout_success.html', 
                           ticket_id=ticket_id, 
                           total=total, # <-- ¡Pasamos el total!
                           default_category=first_category)

# ==========================================================
# 🌟 APIS para la GESTIÓN de LISTAS DE COMPRA 🌟
# ==========================================================

# c:\Users\Sebastian\Desktop\CSV_TFM\app.py (Añadir o modificar esta función)

@app.route('/api/listas/search', methods=['GET'])
def api_listas_search():
    """
    Busca productos en el DataFrame principal (mercadona_final.csv) por nombre
    y devuelve resultados con su precio e imagen.
    """
    global PRODUCTOS_DF
    query = request.args.get('q', '').lower().strip()
    
    if not query:
        return jsonify([])

    # Usamos 'nombre_norm' (nombre normalizado, creado por rs.load_data) para búsquedas más precisas
    search_col = 'nombre_norm' if 'nombre_norm' in PRODUCTOS_DF.columns else 'nombre'
    
    # 1. Filtrar productos que contengan la consulta (busqueda insensible a mayúsculas y acentos si usa 'nombre_norm')
    filtered_products = PRODUCTOS_DF[
        PRODUCTOS_DF[search_col].astype(str).str.contains(query, case=False, na=False)
    ]
    
    # 2. Limitar y ordenar por relevancia (o por un score que hayas definido)
    top_results = filtered_products.sort_values(
        by='relevancia_score', # Asumiendo que esta columna existe
        ascending=False
    ).head(20) # Limitar a 20 resultados

    # 3. Formatear la salida incluyendo la URL de la imagen
    results = []
    for index, row in top_results.iterrows():
        try:
            # Aseguramos la conversión correcta de tipos para el JSON
            product_id = int(float(row['id']))
            price = float(row['precio'])
        except (ValueError, TypeError):
            # Saltar productos con datos numéricos inválidos
            continue
            
        results.append({
            'id': product_id, 
            'name': row['nombre'],
            'price': price, 
            # 🌟 CAMBIO CLAVE: Incluimos image_url para la foto pequeña
            'image_url': row.get('image_url', '/static/default_product.png'), 
            'price_per': row.get('precio_por', '') 
        })
        
    return jsonify(results)


@app.route('/api/listas/add', methods=['POST'])
def api_listas_add():
    """Añade un producto a la lista activa del cliente, esperando un cuerpo JSON."""
    
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'No hay sesión de cliente activa.'}), 401
    
    # --- 1. Extraer los datos JSON de la petición ---
    data = request.get_json()
    
    if not isinstance(data, dict):
        # Si no se recibe JSON válido, devolvemos 400
        return jsonify({'success': False, 'message': 'El cuerpo de la petición debe ser un JSON válido.'}), 400
        
    product_id_str = data.get('product_id')
    list_name = data.get('list_name')
    
    # --- 2. Validar que los parámetros esenciales existen ---
    if not list_name or not product_id_str:
        # 🌟 Este es el punto que estaba devolviendo 400: alguno de los dos era None.
        return jsonify({'success': False, 'message': 'Faltan parámetros clave (product_id o list_name).'}), 400
    
    # --- 3. Conversión segura de ID (para manejar '5044.0' -> 5044) ---
    try:
        # Convertimos la ID a entero para buscar en el DataFrame
        product_id_int = int(float(product_id_str))
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': f'ID de producto inválido: {product_id_str}.'}), 400

    
    client_id = session['user_id']
    all_lists = get_client_lists(client_id)
    
    if list_name not in all_lists:
        return jsonify({'success': False, 'message': f"La lista '{list_name}' no existe."}), 404

    # --- 4. Buscar información del producto en el catálogo ---
    # Usamos la ID entera para la búsqueda
    product_info = PRODUCTOS_DF[PRODUCTOS_DF['id'] == product_id_int]
    
    if product_info.empty:
        return jsonify({'success': False, 'message': 'Producto no encontrado en el catálogo.'}), 404

    # Preparar el item a guardar
    item_row = product_info.iloc[0]
    
    # Usamos la ID como string para la clave de la lista (más flexible)
    product_id_key = str(product_id_int) 
    
    item_to_save = {
        'id': product_id_int,
        'name': item_row['nombre'],
        'price': float(item_row['precio']),
        # Incrementa si existe (usando la clave string)
        'quantity': all_lists[list_name].get(product_id_key, {}).get('quantity', 0) + 1 
    }
    
    all_lists[list_name][product_id_key] = item_to_save
    
    # 💾 Guardar los cambios en la sesión
    session[f'lists_{client_id}'] = all_lists
    
    return jsonify({
        'success': True, 
        'message': 'Producto añadido/actualizado en la lista.',
        # El frontend espera que la ID esté como string si la usa como data-attribute
        'updated_list_item': {**item_to_save, 'id': product_id_key} 
    })

# ===================================================================================================
@app.route('/api/listas/remove/<list_name>/<product_id>', methods=['DELETE'])
def api_listas_remove(list_name, product_id):
    """Elimina completamente un producto de una lista específica."""
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'No hay sesión de cliente activa.'}), 401
    
    client_id = session['user_id']
    all_lists = get_client_lists(client_id)

    if list_name not in all_lists:
        return jsonify({'success': False, 'message': f"La lista '{list_name}' no existe."}), 404
        
    if product_id in all_lists[list_name]:
        del all_lists[list_name][product_id]
        # 💾 Guardar los cambios en la sesión
        session[f'lists_{client_id}'] = all_lists
        return jsonify({'success': True, 'message': 'Producto eliminado de la lista.'})
    else:
        return jsonify({'success': False, 'message': 'Producto no encontrado en la lista.'}), 404


@app.route('/api/listas/to_cart/<list_name>', methods=['POST'])
def api_listas_to_cart(list_name):
    """Añade todos los productos de una lista al carrito actual del cliente."""
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'No hay sesión de cliente activa.'}), 401
    
    client_id = session['user_id']
    all_lists = get_client_lists(client_id)

    if list_name not in all_lists:
        return jsonify({'success': False, 'message': f"La lista '{list_name}' no existe."}), 404
    
    list_content = all_lists[list_name]
    cart = session.get('cart', {})
    total_added = 0
    
    for product_id, item in list_content.items():
        cart_key = str(item['id'])
        
        # Si ya está en el carrito, incrementamos la cantidad
        if cart_key in cart:
            cart[cart_key]['quantity'] += item['quantity']
        # Si no está, lo añadimos
        else:
            cart[cart_key] = item.copy() # Usamos una copia para no modificar la lista original si cambiamos el carrito
            cart[cart_key]['id'] = cart_key # Asegurar que la clave del carrito sea string

        total_added += item['quantity']
            
    session['cart'] = cart
    
    # Recalcular totales del carrito para la respuesta
    new_total = sum(item['price'] * item['quantity'] for item in cart.values())
    cart_count = sum(item['quantity'] for item in cart.values())
    
    return jsonify({
        'success': True, 
        'message': f"{total_added} productos añadidos al carrito desde la lista '{list_name}'.",
        'new_total': "{:.2f}".format(new_total),
        'cart_count': cart_count
    })    
# =======================================================================================
# SECCIÓN 5: RUTA DE LA API - Nueva función para el botón de basura (🗑️)
@app.route('/api/remove_product_completely/<product_id>', methods=['DELETE'])
def api_remove_product_completely(product_id):
    """
    API endpoint: Elimina completamente un producto del carrito sin importar su cantidad 
    (usado por el botón de basura).
    """
    cart = session.get('cart', {})
    product_removed = False

    if product_id in cart:
        del cart[product_id] # ¡Elimina la clave, borrando todas las unidades!
        product_removed = True
    
    # 💾 Guardar los cambios en la sesión
    session['cart'] = cart
    
    # Recalcular totales
    new_total = sum(item['price'] * item['quantity'] for item in cart.values())
    cart_count = sum(item['quantity'] for item in cart.values())
    
    if product_removed:
        return jsonify({
            'success': True, 
            'message': 'Producto eliminado completamente.',
            'new_total': "{:.2f}".format(new_total), 
            'cart_count': cart_count
        }), 200
    else:
        return jsonify({'success': False, 'message': 'Producto no encontrado.',
            'new_total': "{:.2f}".format(new_total), 
            'cart_count': cart_count}), 404
# ========================================================================================

# ==============================================================================
# SECCIÓN 5: RUTAS DE LA APLICACIÓN Y LA API (Añadir al final de la sección)
# ==============================================================================

@app.route('/search', methods=['GET'])
def search():
    """
    Ruta para manejar la búsqueda de productos.
    Recibe el término de búsqueda, filtra los productos y muestra los resultados.
    """
    global PRODUCTOS_DF, CATEGORIAS_ESTRUCTURADAS  # Aseguramos el acceso a los datos
    
    # 1. Obtener el término de búsqueda
    # Usamos request.args para obtener parámetros de una petición GET (ej: ?query=pan)
    query = request.args.get('query', '').strip().lower() 
    
    # Si no hay término de búsqueda, redirigimos a la página principal.
    if not query:
        return redirect(url_for('index'))

    # 2. Lógica de Filtrado (Búsqueda por nombre)
    # Filtramos el DataFrame por productos cuyo nombre contenga el término de búsqueda.
    # Usamos .str.contains() con case=False para ignorar mayúsculas/minúsculas.
    filtered_products_df = PRODUCTOS_DF[
        PRODUCTOS_DF['nombre'].str.lower().str.contains(query, case=False, na=False)
    ]

    # Convertir los resultados a una lista de diccionarios para Jinja
    # Incluimos los campos esenciales para el grid (como en la página de categorías)
    search_results = filtered_products_df.to_dict('records')

    # 3. Renderizar la plantilla de resultados
    # Usaremos una plantilla base (puedes crear search_results.html, pero usaremos index.html
    # o categorias.html por ahora si queremos mostrar el producto)
    
    # 💡 CRÍTICO: Vamos a crear una plantilla 'search_results.html' para mostrar solo los productos
    return render_template(
        'search_results.html',
        # Parámetros necesarios para la cabecera (base.html)
        # ESTA LÍNEA AHORA FUNCIONARÁ
        default_category=list(CATEGORIAS_ESTRUCTURADAS.keys())[0], 
        # Parámetros para la vista de resultados
        search_query=query,
        productos=search_results,
        total_results=len(search_results)
    )
# ======================================================================================================
# ======================================================================================================
# Se define como método POST porque está enviando datos para crear/modificar un recurso (el carrito).
# <product_id> es una variable en la URL. Se acepta como string para manejar IDs con decimales como '4717.0'.
@app.route('/api/add_to_cart_and_recommend/<product_id>', methods=['POST'])
def api_add_to_cart_and_recommend(product_id):
    """
    API endpoint: Añade un producto al carrito, obtiene recomendaciones y devuelve
    el estado actualizado del carrito y las recomendaciones en formato JSON.
    """
    global PRODUCTOS_DF, rc, rs, ro, OFERTAS_PROCESADAS, OFERTAS_INDEX  # Indicamos que vamos a modificar la variable global del carrito.

     # ⚠️ CAMBIO CRÍTICO: Usamos session en lugar de la variable global SHOPPING_CART
    cart = session.get('cart', {})
    
    # 1. Búsqueda del producto por ID (mantenemos la conversión a float para el DF)
    product_series = PRODUCTOS_DF[PRODUCTOS_DF['id'] == float(product_id)]

    # Si no se encuentra ningún producto con ese ID, devolvemos un error.
    if product_series.empty:
        return jsonify({'success': False, 'message': 'Product not found'}), 404 # 404: Not Found

    # Si se encontró, extraemos la primera (y única) fila de resultados.
    product = product_series.iloc[0]
    price = float(product['precio'])
    
    # >>> MODIFICACIÓN CLAVE: Extraemos el nombre del producto <<<
    nombre_producto = product['nombre']
    
    # El ID que usamos como clave en el diccionario del carrito será el string original de la URL.
    cart_key = product_id

    # --- Lógica para agregar al carrito (AHORA SÍ USA 'cart') ---
    if cart_key in cart:
        # Si el producto ya está en el carrito, simplemente aumentamos su cantidad.
        cart[cart_key]['quantity'] += 1
    else:
        # Si es la primera vez que se añade, creamos una nueva entrada en el diccionario.
        cart[cart_key] = {
            'name': nombre_producto,
            'price': price,
            'quantity': 1
        }
    
    # 💾 CRÍTICO: Guardar la variable 'cart' de nuevo en la sesión después de modificarla.
    session['cart'] = cart

    # --- Recalcular totales (AHORA SÍ USA 'cart') ---
    new_total = sum(item['price'] * item['quantity'] for item in cart.values())
    cart_count = sum(item['quantity'] for item in cart.values())

    # --- Obtener recomendaciones ---
    # CAMBIO CRUCIAL: Llamamos al modelo pasándole el NOMBRE del producto, no el ID.
    complementary_recommendations = get_complementary_recommendations(nombre_producto) 

    # NUEVO: 3. Obtener Recomendaciones Similares/Alternativas
    similar_recommendations = get_similar_recommendations(float(product_id))

    # >>> LÍNEA DE VERIFICACIÓN: Muestra el resultado en la consola del servidor.
    # El error de tipo debería desaparecer.
    print(f"Recomendaciones devueltas para ID {product_id} ('{nombre_producto}'): {complementary_recommendations}") 
    # >>>

    # ----------------------------------------------------
    # --- Lógica de Rotación de Ofertas (usando el módulo 'ro') ---
    # ----------------------------------------------------
    ofertas_a_mostrar = []
    
    if ro and OFERTAS_PROCESADAS: 
        # 1. Obtenemos el lote actual de ofertas y el nuevo índice
        ofertas_a_mostrar, nuevo_indice = ro.obtener_rotacion_ofertas(
            OFERTAS_PROCESADAS, 
            NUM_OFERTAS_A_MOSTRAR, 
            OFERTAS_INDEX
        )
        
        # 2. Actualizamos el índice global para la próxima llamada
        OFERTAS_INDEX = nuevo_indice

    # ==========================================================
    # 🌟 NUEVA LÓGICA: Recomendación de Reposición (usando re) 🌟
    # ==========================================================
    replenish_recommendations = []
    # 1. OBTENER ID DEL CLIENTE DE LA SESIÓN (Dinámico)
    client_id_activo = session.get('user_id')

    # 2. COMPROBACIÓN DE HISTORIAL (Filtro)
    # Si el cliente activo no es el que tiene historial, no hacemos nada y devolvemos []
    if client_id_activo != ID_CON_HISTORIAL_ACTUAL:
        print(f"DEBUG REPOSICIÓN: Historial no disponible para el cliente {client_id_activo}.")
        # saltamos a la parte final de la función para devolver la lista vacía
    else:
        # 3. EJECUTAR EL MODELO (Solo si el cliente es el soportado)
        if re and not HISTORIAL_PROCESADO.empty:
            try:
                # Reemplazamos CURRENT_CLIENT_ID por client_id_activo (que ahora sabemos que es C952)
                df_rec = re.recomendador_reposicion(client_id_activo, HISTORIAL_PROCESADO) 
                
                # 💡 DEBUG 1: Comprobar el resultado del modelo
                print(f"--- DEBUG REPOSICIÓN ---")
                print(f"Modelo de reposición retornó {len(df_rec)} candidatos.")

                if not df_rec.empty:
                    # 2. Tomar el TOP N
                    top_rec = df_rec.head(MAX_REPLENISH_RECOMENDATIONS).to_dict('records')
                    
                    # 3. Mapear productos a ID y formato final
                    for rec in top_rec:
                        # ... el resto de tu lógica de mapeo se mantiene igual ...
                        product_name_from_model = rec['Producto']
                        
                        # ⚠️ Búsqueda CRÍTICA por nombre exacto
                        product_info = PRODUCTOS_DF[PRODUCTOS_DF['nombre'] == product_name_from_model]
                        
                        if product_info.empty:
                            # 💡 DEBUG 2: Imprimir si el mapeo falla
                            print(f"DEBUG REPOSICIÓN FALLO: No se encontró ID en PRODUCTOS_DF para: '{product_name_from_model}'.")
                        else:
                            # Mapeo exitoso
                            rec_dict = {
                                'id': int(product_info.iloc[0]['id']), 
                                'name': product_name_from_model,
                                'priority': rec['Prioridad'], 
                                'message': rec['Mensaje']
                            }
                            replenish_recommendations.append(rec_dict)
                            print(f"DEBUG REPOSICIÓN ÉXITO: Producto '{product_name_from_model}' mapeado con ID: {rec_dict['id']}.")

            except Exception as e:
                print(f"Error al generar recomendaciones de reposición: {e}")
            finally:
                print(f"--- FIN DEBUG REPOSICIÓN. Productos a devolver: {len(replenish_recommendations)} ---")
    # ==========================================================
    # ==========================================================


    # --- Devolver la respuesta JSON ---
    return jsonify({
        'success': True,
        # Formateamos el total para que siempre tenga dos decimales.
        'new_total': "{:.2f}".format(new_total), 
        'cart_count': cart_count,
        'added_product_name': nombre_producto,
        # AÑADE UNA COMA AQUÍ (antes de la línea de comentario)
        'complementary_recommendations': complementary_recommendations, # ¡COMMA AÑADIDA!
        # NUEVAS RECOMENDACIONES SIMILARES/ALTERNATIVAS
        'similar_recommendations': similar_recommendations,
        'offers': ofertas_a_mostrar,
        'replenish_recommendations': replenish_recommendations
    })


# ==============================================================================
# SECCIÓN 6: PUNTO DE ENTRADA DE LA APLICACIÓN
# ==============================================================================

# Este bloque solo se ejecuta si corremos este script directamente (ej: 'python app.py').
if __name__ == '__main__':
    # Inicia el servidor de desarrollo de Flask.
    # 'debug=True' es muy útil durante el desarrollo:
    # 1. Muestra errores detallados en el navegador.
    # 2. Reinicia automáticamente el servidor cada vez que guardamos un cambio en el código.
    app.run(debug=True)