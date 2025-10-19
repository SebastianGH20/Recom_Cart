import pandas as pd
from datetime import datetime, timedelta

# ==============================================================================
# 1. CAPA ETL (Extracción, Transformación, Carga)
#    Procesa el historial bruto para generar el historial analítico.
# ==============================================================================

def procesar_historial_bruto(path_bruto):
    """
    Toma el historial transaccional (con ID_Ticket) y lo transforma en el
    historial analítico listo para el modelo.

    Args:
        path_bruto (str): Ruta del archivo CSV de historial en bruto.

    Returns:
        pd.DataFrame: El historial listo para ser consumido por el modelo.
    """
    try:
        # 1. Carga del historial bruto
        df_bruto = pd.read_csv(path_bruto)
    except FileNotFoundError:
        print(f"Error ETL: Archivo bruto no encontrado en {path_bruto}")
        return pd.DataFrame()
    
    # 2. Transformación: Eliminar columnas innecesarias para el análisis de frecuencia.
    # El modelo de reposición solo necesita ID_Cliente, Fecha, Producto, Cantidad.
    # Se utiliza .copy() para evitar SettingWithCopyWarning en Pandas
    df_procesado = df_bruto.drop(columns=['ID_Ticket'], errors='ignore').copy()
    
    # 3. Limpieza: Asegurar que las fechas estén en formato correcto
    df_procesado['Fecha'] = pd.to_datetime(df_procesado['Fecha'])

    return df_procesado

# ==============================================================================
# 2. MODELO DE RECOMENDACIÓN
#    Calcula el intervalo promedio y genera las alertas.
# ==============================================================================

def recomendador_reposicion(id_cliente, df_historial, umbral_alerta=3, fecha_actual=None):
    """
    Calcula y recomienda productos que deben ser repuestos basándose en la frecuencia
    histórica de compra de un cliente.

    Args:
        id_cliente (str): El ID del cliente para filtrar el historial.
        df_historial (pd.DataFrame): DataFrame con el historial procesado.
        umbral_alerta (int): Días antes del Ip para empezar a recomendar.
        fecha_actual (str/None): Fecha de hoy. Si es None, usa la fecha del sistema.

    Returns:
        pd.DataFrame: DataFrame con las recomendaciones (Producto, Prioridad, Mensaje).
    """

    # --- 1. Configuración de Fecha ---
    if fecha_actual is None:
        fecha_actual = datetime.now()
    elif isinstance(fecha_actual, str):
        fecha_actual = datetime.strptime(fecha_actual, '%Y-%m-%d')
    
    fecha_actual_str = fecha_actual.strftime('%Y-%m-%d')

    # --- 2. Preparación de Datos ---
    df_cliente = df_historial[df_historial['ID_Cliente'] == id_cliente].copy()
    
    # Solo analizar productos comprados más de una vez
    productos_multi_compra = df_cliente['Producto'].value_counts()
    productos_frecuentes = productos_multi_compra[productos_multi_compra > 1].index
    df_frecuentes = df_cliente[df_cliente['Producto'].isin(productos_frecuentes)]
    
    # --- 3. Cálculo del Intervalo de Reposición Promedio (Ip) ---
    frecuencias = []
    
    for producto in productos_frecuentes:
        fechas = df_frecuentes[df_frecuentes['Producto'] == producto].sort_values(by='Fecha')['Fecha']
        diferencias_dias = (fechas.diff().dropna()).dt.days
        
        # Calcular el Intervalo de Reposición Promedio (Ip)
        if diferencias_dias.empty: 
            # Si solo hay dos compras, la diferencia es el Ip
            if len(fechas) == 2:
                 intervalo_promedio = (fechas.iloc[1] - fechas.iloc[0]).days
            else:
                continue
        else:
            intervalo_promedio = diferencias_dias.mean()

        ultima_compra = fechas.max()
        dias_transcurridos = (fecha_actual - ultima_compra).days
        
        # Ignorar productos donde la última compra fue hace muy poco (ej. menos de 3 días)
        if dias_transcurridos < 3: 
            continue
            
        frecuencias.append({
            'Producto': producto,
            'Ip': round(intervalo_promedio),
            'Ultima_Compra': ultima_compra.strftime('%Y-%m-%d'),
            'Dt': dias_transcurridos,
        })

    df_frecuencias = pd.DataFrame(frecuencias)

    # --- 4. Generación de la Recomendación ---
    recomendaciones = []
    
    for index, row in df_frecuencias.iterrows():
        producto = row['Producto']
        dt = row['Dt']
        ip = row['Ip']
        
        # Recomendar si Dt es mayor o igual al intervalo promedio menos el umbral
        if dt >= (ip - umbral_alerta):
            
            dias_retraso = dt - ip
            
            if dias_retraso > 0:
                # Caso: ATRASADO (Ha superado el tiempo normal de reposición)
                prioridad = 'Alta'
                mensaje = f"¡Alerta! Hace {dt} días que no repones **{producto}**. Estás **{dias_retraso} días atrasado**."
            elif dias_retraso >= -umbral_alerta:
                # Caso: PRÓXIMO (Está en la ventana de alerta)
                prioridad = 'Media'
                dias_restantes = ip - dt
                mensaje = f"Es momento de reponer **{producto}**. Sueles comprarlo cada {ip} días (quedan {dias_restantes} días)."
            else:
                continue # No debería ocurrir por el filtro inicial, pero buena práctica
            
            recomendaciones.append({
                'Prioridad': prioridad,
                'Producto': producto,
                'Ultima_Compra': row['Ultima_Compra'],
                'Ip_Dias': ip,
                'Mensaje': mensaje
            })

    # Ordenar por Prioridad (Alta > Media) y luego por Dt (más días transcurridos primero)
    df_rec = pd.DataFrame(recomendaciones)
    
    if df_rec.empty:
        return df_rec
        
    prioridad_orden = {'Alta': 1, 'Media': 2, 'Baja': 3}
    df_rec['Prioridad_Num'] = df_rec['Prioridad'].map(prioridad_orden)
    
    # Usar df_frecuencias para obtener Dt para el segundo criterio de ordenación
    df_rec = df_rec.merge(df_frecuencias[['Producto', 'Dt']], on='Producto', how='left')

    return df_rec.sort_values(by=['Prioridad_Num', 'Dt'], ascending=[True, False]).drop(columns=['Prioridad_Num', 'Dt'])

# ==============================================================================
# 3. EJECUCIÓN DEL FLUJO COMPLETO
# ==============================================================================

if __name__ == '__main__':
    ID_PRUEBA = 'C952'
    PATH_BRUTO = 'data\historial_bruto_c952.csv' 
    
    # Definir el número máximo de recomendaciones a mostrar en el cuadro
    MAX_RECOMENDACIONES = 3 
    
    print("--- INICIANDO PROCESO ETL ---")

    # 1. Ejecutar el proceso ETL para obtener el historial analítico
    df_procesado = procesar_historial_bruto(PATH_BRUTO)

    if not df_procesado.empty:
        
        print(f"✅ Historial procesado. Total de {len(df_procesado)} transacciones listas.")

        # 2. Ejecutar el Modelo de Reposición
        
        # 2.1. Prueba usando la fecha simulada (2025-10-04) para verificar los cálculos
        FECHA_SIMULADA = '2025-10-04' 
        rec_simuladas = recomendador_reposicion(ID_PRUEBA, df_procesado, fecha_actual=FECHA_SIMULADA)

        # Filtrar solo las 3 primeras recomendaciones
        top_rec_simuladas = rec_simuladas.head(MAX_RECOMENDACIONES)

        print(f"\n--- TOP {MAX_RECOMENDACIONES} RECOMENDACIONES SIMULADAS para {ID_PRUEBA} (Fecha: {FECHA_SIMULADA}) ---")
        if top_rec_simuladas.empty:
             print("No se encontraron recomendaciones para la fecha simulada.")
        else:
            print(top_rec_simuladas[['Prioridad', 'Producto', 'Ip_Dias', 'Ultima_Compra', 'Mensaje']].to_string(index=False))

        # 2.2. Prueba usando la fecha actual del sistema
        rec_actual = recomendador_reposicion(ID_PRUEBA, df_procesado)
        
        # Filtrar solo las 3 primeras recomendaciones
        top_rec_actual = rec_actual.head(MAX_RECOMENDACIONES)

        print(f"\n--- TOP {MAX_RECOMENDACIONES} RECOMENDACIONES ACTUALES para {ID_PRUEBA} (Fecha: {datetime.now().strftime('%Y-%m-%d')}) ---")
        if top_rec_actual.empty:
            print("No se encontraron recomendaciones para la fecha actual.")
        else:
            print(top_rec_actual[['Prioridad', 'Producto', 'Ip_Dias', 'Ultima_Compra', 'Mensaje']].to_string(index=False))