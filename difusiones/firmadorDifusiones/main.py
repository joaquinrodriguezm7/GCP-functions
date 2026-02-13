import os
import json
import requests
from sqlalchemy import create_engine, text
from google.cloud import storage
import functions_framework

### ==============================
# CONFIGURACIÓN BASE DE DATOS
### ==============================
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
DB_HOST = os.getenv("DB_HOST")

### ==============================
# CONFIGURACIÓN TALANA
### ==============================
TALANA_API_BASE_URL = os.getenv("TALANA_API_BASE_URL")
TALANA_URL = f"{TALANA_API_BASE_URL}/document/requestSignature"

### ==============================
# CONEXIÓN A BD
### ==============================
def get_engine():
    """
    Crea y retorna una conexión a la base de datos Postgres usando SQLAlchemy.
    """
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)


### ==============================
# FUNCIÓN PRINCIPAL (HTTP TRIGGER)
### ==============================
@functions_framework.http
def fn_firmadorDifusiones(request):
    """
    Endpoint HTTP llamado por Cloud Tasks para solicitar la firma digital de un documento en Talana.
    Recibe el id del documento y la URL del PDF, solicita la firma y actualiza el estado en la base de datos.
    """
    try:
        # Obtener el JSON del request
        data = request.get_json(silent=True)
        if not data:
            return ("❌ No se recibió payload válido", 400)

        id_documento = data.get("id_documento")
        url_pdf = data.get("url_pdf")

        # Validar que exista el id_documento
        if not id_documento:
            return ("❌ Falta el id_documento en el payload", 400)

        print(f"📝 Procesando firma para documento ID={id_documento}")

        # ==============================
        # Preparar request a Talana
        # ==============================
        talana_config = json.loads(os.getenv("TALANA_SECRET", "{}"))
        token = talana_config.get("token")

        firma_payload = {
            "document_id": id_documento,
            "send_request_to_employee": True
        }

        headers = {
            "Authorization": f"Token {token}",
            "Content-Type": "application/json",
        }

        print(f"➡️ Enviando solicitud de firma a: {TALANA_URL}")
        response = requests.post(TALANA_URL, headers=headers, json=firma_payload, timeout=30)
        print(f"📨 Respuesta Talana ({response.status_code}): {response.text}")

        # Determinar estado según respuesta de Talana
        if response.status_code in (200, 201):
            print("✅ Solicitud de firma enviada correctamente a Talana.")
            estado = "FIRMA_SOLICITADA"
        else:
            print("⚠️ Error al solicitar firma:", response.text)
            estado = "ERROR_EN_FIRMA"

        # ==============================
        # Actualizar estado en BD
        # ==============================
        engine = get_engine()
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE difusiones.documentos
                SET estado_documento = :estado
                WHERE id_documento = :id_documento
            """), {"estado": estado, "id_documento": id_documento})

        print(f"🗃️ Estado actualizado en BD: {estado}")
        return ("OK", 200)

    except Exception as e:
        print(f"❌ Error en fn_firmadorDifusiones: {e}")
        return (f"Error interno: {e}", 500)

    finally:
        try:
            if engine is not None:
                engine.dispose()
        except Exception as e:
            print(f"⚠️ Error cerrando conexión a la base de datos: {e}")