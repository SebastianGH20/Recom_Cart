# mercadona_ofertas_API_REAL.py
import requests
import json
from typing import List, Dict, Any

# --- CONFIGURACIÓN CRÍTICA ---
BASE = "https://tienda.mercadona.es"
WH = "4637" # Tu Warehouse ID

# 📌 URL CONFIRMADA: La API que has encontrado
OFFERS_ENDPOINT = f"{BASE}/api/home/price-drops/?lang=es&wh={WH}" 

HEADERS = {
    # Pedimos específicamente un JSON
    'Accept': 'application/json',
    # Simulación de un navegador (para evitar bloqueo básico)
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36',
    'x-eshop-lang': 'es',
    'x-eshop-wh': WH # Enviamos el WH en el header
}
# ------------------------------

def obtener_datos_oferta_api_real() -> List[Dict[str, Any]]:
    """Realiza la llamada al endpoint JSON real que has encontrado."""
    print(f"-> Intentando acceder al endpoint JSON real: {OFFERS_ENDPOINT}")
    try:
        # Petición directa a la API
        response = requests.get(OFFERS_ENDPOINT, headers=HEADERS, timeout=10)
        response.raise_for_status() # Lanza un error para 4xx/5xx

        datos = response.json()
        
        # Accedemos a la lista de productos que sabemos que está bajo 'items'
        if 'items' in datos and isinstance(datos['items'], list):
            print(f"<- Consulta exitosa. Se encontraron {len(datos['items'])} productos.")
            return datos['items']
        
        return []
        
    except requests.exceptions.HTTPError as e:
        print(f"❌ Error HTTP ({e.response.status_code}): El bloqueo persiste. Si ves 403 o 401, se necesita sesión/cookies en el header.")
        return []
    except json.JSONDecodeError:
        print("❌ Error JSONDecode: El servidor devolvió HTML (página de login/bloqueo) en lugar de JSON.")
        return []
    except Exception as e:
        print(f"❌ Error inesperado al conectar: {e}")
        return []

def procesar_ofertas(productos_raw: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Filtra y formatea los datos para tu recomendador de carrito."""
    ofertas_finales = []
    
    for producto in productos_raw:
        instrucciones_precio = producto.get('price_instructions', {})
        
        precio_actual = instrucciones_precio.get('unit_price')
        # Limpiamos los espacios en blanco que vimos en el precio anterior
        precio_original_str = instrucciones_precio.get('previous_unit_price', '').strip()
        
        # Extraemos el ID del producto
        producto_id = str(producto.get('id')) 
        
        try:
            precio_original = float(precio_original_str)
            precio_actual_float = float(precio_actual)
        except (ValueError, TypeError):
            continue 
            
        if precio_original > precio_actual_float:
            
            ofertas_finales.append({
                'nombre_producto': producto.get('display_name'),
                'precio_antes': f"{precio_original:.2f} €",
                'precio_actual': f"{precio_actual_float:.2f} €",
                'producto_id': producto_id
            })
            
    return ofertas_finales

# --- LÓGICA DE ROTACIÓN DE MUESTRA (SIN CAMBIOS) ---

def obtener_rotacion_ofertas(ofertas: List[Dict[str, str]], num_a_mostrar: int, indice_actual: int) -> tuple[List[Dict[str, str]], int]:
    """
    Devuelve un subconjunto de ofertas y el nuevo índice de inicio para la siguiente rotación.
    """
    if not ofertas:
        return [], 0
    
    indice_inicio = indice_actual % len(ofertas)
    
    if indice_inicio + num_a_mostrar > len(ofertas):
        ofertas_rotacion = ofertas[indice_inicio:] + ofertas[:(indice_inicio + num_a_mostrar) % len(ofertas)]
    else:
        ofertas_rotacion = ofertas[indice_inicio:indice_inicio + num_a_mostrar]
        
    nuevo_indice = (indice_inicio + num_a_mostrar) % len(ofertas)
    
    return ofertas_rotacion, nuevo_indice

# --- EJECUCIÓN ---

# 📌 LLAMADA A LA FUNCIÓN DE API REAL 📌
productos_en_oferta = obtener_datos_oferta_api_real()
datos_para_recomendador = procesar_ofertas(productos_en_oferta)

if datos_para_recomendador:
    print(f"\n--- LOG DE DATOS EXTRAÍDOS Y ROTACIÓN ---")
    print(f"✅ Se han encontrado y preparado {len(datos_para_recomendador)} ofertas REALES.")
    
    # Prueba de la lógica de rotación
    NUM_OFERTAS_A_MOSTRAR = 3
    
    # Simular la primera visualización
    indice_actual = 0
    ofertas_muestra_1, indice_siguiente = obtener_rotacion_ofertas(datos_para_recomendador, NUM_OFERTAS_A_MOSTRAR, indice_actual)
    
    print(f"\n--- VISUALIZACIÓN INICIAL (ÍNDICE {indice_actual}) ---\n")
    for i, oferta in enumerate(ofertas_muestra_1):
        print(f"[{i+1}] {oferta['nombre_producto']}: Antes {oferta['precio_antes']}, Ahora {oferta['precio_actual']} (ID: {oferta['producto_id']})")

    # Simular la rotación (cuando el cliente hace clic o pasa el tiempo)
    ofertas_muestra_2, indice_final = obtener_rotacion_ofertas(datos_para_recomendador, NUM_OFERTAS_A_MOSTRAR, indice_siguiente)

    print(f"\n--- VISUALIZACIÓN ROTADA (ÍNDICE {indice_siguiente}) ---\n")
    for i, oferta in enumerate(ofertas_muestra_2):
        print(f"[{i+1}] {oferta['nombre_producto']} - {oferta['precio_actual']}")
    
    print(f"\nEl siguiente ciclo (rotación) comenzaría en el índice {indice_final}.")

else:
    print("❌ No se pudieron obtener ofertas. El bloqueo de la API persiste.")