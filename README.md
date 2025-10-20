🛒 Sistema de Carrito de Compra Inteligente (TFM)
🎯 Introducción y Propósito del Proyecto
Este proyecto es la implementación de un Carrito de Compra Inteligente desarrollado en Python y Flask (Web Service Gateway Interface, WSGI), simulando la capa transaccional y de recomendación de un e-commerce real.

El objetivo principal es optimizar el ticket promedio y la satisfacción del cliente a través de un Sistema de Recomendación Híbrido Modular que opera en tiempo real al interactuar con el carrito.

🧠 Arquitectura Modular del Sistema de Recomendación
El sistema utiliza cuatro modelos de recomendación independientes y especializados, orquestados por el backend de Flask (app.py), garantizando una baja latencia y alta mantenibilidad.

1. 🍽️ Recomendaciones Complementarias (Reglas y Recetas)
(productos_complementarios.py)

Lógica Central: Utiliza un motor de reglas basado en JSON (base_rules_v3.json, overrides.json) para mapear productos a "Recetas N2" (ej. "Ensalada de Pasta").

Mecanismo: El modelo extrae los slots de categorías N3 requeridas por la receta seleccionada.

Priorización: Los candidatos son priorizados mediante un score de relevancia (relevancia_score) configurable por reglas de negocio.

Transparencia: Muestra al cliente el nombre de la receta seleccionada para justificar la sugerencia de ingredientes.

2. 🔄 Recomendaciones de Alternativas y Similares (Contenido)
(productos_similares.py)

Lógica Central: Combina la similitud textual y métricas de precio.

Similitud: Calcula la similitud entre productos (en la misma categoría N3) usando el algoritmo TF-IDF (sobre n-grams de caracteres) aplicado al nombre del producto.

Alternativas: Identifica opciones de "Alternativa Barata" (menor precio_por) y "Alternativa Premium" (mayor precio_por o marca designada) dentro de la familia N2.

3. 📉 Productos en Oferta (Integración API Externa)
(productos_en_oferta.py)

Lógica Central: Demuestra la capacidad de integrar datos en tiempo real de fuentes externas.

Mecanismo: Realiza una llamada HTTP directa a la API de price-drops del e-commerce para obtener ofertas activas.

Rotación: Implementa un sistema de rotación de ofertas (obtener_rotacion_ofertas) para mostrar un subconjunto de ofertas en cada visualización, maximizando la visibilidad de la promoción.

4. 📆 Recomendaciones de Reposición (Frecuencia Temporal)
(replenish_model.py)

Lógica Central: Modelo predictivo basado en la frecuencia de compra.

Mecanismo: Procesa un historial transaccional para calcular la Inter-Purchase Days (IP_Dias) promedio por producto y cliente.

Predicción: Sugiere productos cuya última compra, sumada a su IP_Dias, es anterior o muy cercana a la fecha actual.