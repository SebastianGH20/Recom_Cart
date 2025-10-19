
# Recomendador por fases — Windows (PowerShell)

## 0) Crear y activar entorno virtual (PowerShell)
```powershell
python -m venv .venv
# ACTIVAR (PowerShell):
.\.venv\Scripts\Activate.ps1
# Si ves un error de permisos, ejecuta una vez:
# Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
# y vuelve a activar:
# .\.venv\Scripts\Activate.ps1
```

> En **CMD** (no PowerShell): `.venv\Scripts\activate.bat`  
> En **Git Bash**: `source .venv/Scripts/activate`

## 1) Instalar dependencias
```powershell
python -m pip install -r requirements.txt
```

## 2) Colocar CSV junto a los scripts
- `customer_shopping_data.csv`
- `Groceries_dataset.csv` (opcional)
- `mercadona_dataset_final.csv`

## 3) Ejecutar las fases
```powershell
python phase_01_build_signals.py
python phase_02_crosswalk.py
python phase_03_sku_pickers.py
python phase_04_recommend.py --customer_id 123 --cart "Cacao, Leche" --policy value
```

## 4) Tests rápidos (opcional)
```powershell
python -m pytest -q
```

Los resultados de cada fase se guardan en la carpeta `out/`.
