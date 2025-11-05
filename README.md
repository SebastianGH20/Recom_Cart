<h1 align="center">🛒 Sistema de Carrito de Compra Inteligente (TFM) 🚀</h1>

<p align="center">
    <a href="https://github.com/SebastianGH20/Recom_Cart.git"><img src="https://img.shields.io/badge/Código%20Fuente-GitHub-181717?style=for-the-badge&logo=github&logoColor=white" alt="Código Fuente"></a>
	<a href="https://recom-cart.onrender.com"><img src="https://img.shields.io/badge/Demo%20Pública-Render-2470ff?style=for-the-badge&logo=render&logoColor=white" alt="Demo Pública"></a>
	<a href="http://127.0.0.1:5000/"><img src="https://img.shields.io/badge/Ejecutar%20Local-5000-green?style=for-the-badge" alt="Ejecutar Localmente"></a>
</p>

<p align="center">
    <img src="https://img.shields.io/badge/Python-3.x-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
    <img src="https://img.shields.io/badge/Web%20Framework-Flask-000000?style=flat-square&logo=flask&logoColor=white" alt="Flask">
    <img src="https://img.shields.io/badge/Data%20Science-Pandas-150458?style=flat-square&logo=pandas&logoColor=white" alt="Pandas">
    <img src="https://img.shields.io/badge/Despliegue-Gunicorn-FF0000?style=flat-square&logo=gunicorn&logoColor=white" alt="Gunicorn">
    <img src="https://img.shields.io/badge/Frontend-Tailwind%20CSS-06B6D4?style=flat-square&logo=tailwind-css&logoColor=white" alt="Tailwind CSS">
    <img src="https://img.shields.io/badge/Control%20de%20Versiones-Git-F05032?style=flat-square&logo=git&logoColor=white" alt="Git">
</p>

---

## 🎯 Introducción y Propósito del Proyecto

Este proyecto es la implementación de un **Carrito de Compra Inteligente** desarrollado en **Python** y **Flask** (WSGI), simulando la capa transaccional y de recomendación de un e-commerce real.

El objetivo principal es **optimizar el ticket promedio y la satisfacción del cliente** a través de un **Sistema de Recomendación Híbrido Modular** que opera en **tiempo real** al interactuar con el carrito.

"Este proyecto es un Trabajo de Fin de Máster (TFM) de carácter estrictamente académico y educativo. Todos los datos, categorías, precios e imágenes fueron recopilados de fuentes públicas y utilizados únicamente para simular un entorno de producción de e-commerce. El proyecto no tiene afiliación oficial con ninguna empresa de retail mencionada."

---

## 🧠 Arquitectura Modular del Sistema de Recomendación

El sistema utiliza **cuatro modelos de recomendación independientes** y especializados, orquestados por el backend (`app.py`), garantizando **baja latencia** y **alta mantenibilidad**.

### 1\. 🍽️ Recomendaciones Complementarias (Reglas y Recetas)
* **Modelo:** `productos_complementarios.py`
* **Lógica:** Motor de reglas (JSON) para mapear a **"Recetas N2"**.
* **Mecanismo:** Extrae *slots* de categorías N3 y prioriza por un `relevancia_score`.
* **Valor Añadido:** Muestra la receta seleccionada para justificar la sugerencia.

### 2\. 🔄 Recomendaciones de Alternativas y Similares (Contenido)
* **Modelo:** `productos_similares.py`
* **Lógica:** Combina similitud **TF-IDF** (textual) y métricas de precio.
* **Tipos:** Genera **Alternativa Barata** (menor `precio_por`) y **Alternativa Premium**.

### 3\. 📉 Productos en Oferta (Integración API Externa)
* **Modelo:** `productos_en_oferta.py`
* **Lógica:** Llama a una API externa de *price-drops* para obtener ofertas activas en tiempo real.
* **Mecanismo:** Implementa un sistema de **rotación de ofertas** para maximizar la visibilidad de la promoción.

### 4\. 📆 Recomendaciones de Reposición (Frecuencia Temporal)
* **Modelo:** `replenish_model.py`
* **Lógica:** Modelo predictivo basado en la **Inter-Purchase Days (IP_Dias)** promedio por producto/cliente.
* **Predicción:** Sugiere productos cuya fecha de reposición es inminente.

---

## 📊 Pipeline de Adquisición y Preparación de Datos (ETL)

El catálogo base (`mercadona_final.csv`) se construyó mediante un pipeline de tres fases esenciales para garantizar la calidad y usabilidad de los datos.

| Archivo Python | Fase del ETL | Propósito Clave 🔑 |
| :--- | :--- | :--- |
| `mercadona_descarga_catalog_fase_1.py` | 1️⃣ **Extracción Bruta** | Descarga y estandariza las columnas principales (ID, nombre, precio). |
| `mercadona_enriquecedor_categorias_catalog_fase2.py` | 2️⃣ **Enriquecimiento** | Asigna la jerarquía de categorías **N1, N2, N3** más relevante por ID de producto. |
| `normaliza_precio_por_de_catalog_enriquecido_fase3.py` | 3️⃣ **Normalización y Limpieza** | Normaliza `precio_por` (ej. "€/kg") a un formato estandarizado y parseable, **crítico** para el modelo de Alternativas. |

---

<hr>

<h2 align="center">🌐 Despliegue Público</h2>

<p>
    El proyecto se despliega automáticamente en **<a href="https://www.render.com/" target="_blank">Render</a>** (Plataforma PaaS) utilizando **<code>gunicorn</code>** como servidor WSGI de producción.
</p>

<p align="center">
    <b>URL Pública:</b> 
    <a href="https://recom-cart.onrender.com" target="_blank">
        <img src="https://img.shields.io/badge/Demo%20del%20Proyecto-Ver%20en%20Render-2470ff?style=for-the-badge&logo=render&logoColor=white" alt="Demo del Proyecto en Render">
    </a>
</p>

<p>
    <b>Start Command:</b> <code>web: gunicorn app:app</code>
</p>
<p>
    Solo hay historial de un Usuario por eso solo funciona con el usuario C952
</p>
<p>
    **Usuario:** <code>C952</code>
</p>
<p>
    **Contraseña:** <code>1234</code>
</p>

<hr>

<h2 align="center">💡 Próximos Pasos y Evolución Futura</h2>

<ul>
    <li>
        <strong>Persistencia:</strong> Migración de los datos a una Base de Datos (ej. 
        <a href="https://www.postgresql.org/" target="_blank">PostgreSQL</a>) para garantizar la 
        <strong>escalabilidad</strong> y concurrencia.
    </li>
    <li>
        <strong>Optimización:</strong> Explorar la mejora de modelos, como el uso de 
        <strong>Embeddings</strong> para una similitud contextual más precisa en las recomendaciones.
    </li>
    <li>
        <strong>Negocio:</strong> Implementación de **A/B Testing** y métricas para medir el 
        impacto real en el ticket promedio y la satisfacción del cliente.
    </li>
</ul>

<br>
<p align="center"><strong>¡Con un sistema Online sólido la idea puede escalar a un formato fisico en tiendas!</strong> 🎉</p>


## 🚀 Instalación y Ejecución Local

### 1\. Requisitos Previos

* **Python 3.x**
* **Git**

### 2\. Configuración del Entorno

```bash
# 1. Clonar el repositorio
git clone https://github.com/SebastianGH20/Recom_Cart.git
cd [nombre-de-tu-carpeta]

# 2. Crear y activar el entorno virtual
python -m venv venv

# Windows
.\venv\Scripts\activate

# macOS/Linux
source venv/bin/activate

# 3. Instalar las dependencias
pip install -r requirements.txt
