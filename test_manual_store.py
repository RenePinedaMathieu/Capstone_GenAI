# test_manual_save.py
import os
from manual_store import init_db, save_manual, DB_PATH, DOCS_DIR

print("DB_PATH:", DB_PATH)
print("DOCS_DIR:", DOCS_DIR)

# 1) Inicializamos la base de datos y las carpetas
init_db()

# 2) Armamos un manual de prueba (simple)
manual_struct = {
    "title": "Manual de prueba - Cargar cubo",
    "business_area": "Finanzas",
    "requester": "Hackathon",
    "created_by": "Rene",
    "context": "Cargar cubos de datos desde CSV y BigQuery para análisis financiero.",
    "requirements": "Python 3.x, acceso a GCP, librerías de datos instaladas.",
    "permissions": "Acceso de lectura a tablas de BQ y buckets de GCS.",
    "outputs": "Cubo listo para análisis en Python (DataFrame).",
    "keywords": ["cubo", "finanzas", "python", "bigquery"],
    "steps": [
        {
            "title": "Cargar CSV local",
            "description": "Usar pandas.read_csv para cargar el archivo local.",
            "expected_output": "DataFrame con los datos del CSV.",
            "required_tools": "Python, pandas",
            "estimated_time_minutes": 5,
            "is_critical": True,
        },
        {
            "title": "Leer tabla de BigQuery",
            "description": "Usar pd.read_gbq para traer datos desde BigQuery.",
            "expected_output": "DataFrame con los datos de BigQuery.",
            "required_tools": "Python, pandas, google-cloud-bigquery",
            "estimated_time_minutes": 10,
            "is_critical": True,
        },
    ],
}

manual_id = save_manual(manual_struct)
print("Manual guardado con manual_id:", manual_id)

# 3) Verificamos que el HTML exista
file_name = f"{manual_id}_v1.html"
html_path = os.path.join(DOCS_DIR, file_name)
print("Ruta esperada del HTML:", html_path)
print("¿Existe el HTML?:", os.path.exists(html_path))
