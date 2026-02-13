import os
import json
import logging
import requests
from sqlalchemy import create_engine, text
from flask import jsonify

# ==============================
# CONFIGURACIÓN DE LOGGING
# ==============================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# ==============================
# CONFIGURACIONES DE ENTORNO
# ==============================
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
DB_HOST = os.getenv("DB_HOST")
TALANA_FIRMA_URL = os.getenv("TALANA_FIRMA_URL")
TALANA_SECRET = os.getenv("TALANA_SECRET")

# ==============================
# TOKEN TALANA
# ==============================
try:
    talana_config = json.loads(TALANA_SECRET)
    TALANA_TOKEN = talana_config.get("token")
except Exception as e:
    logger.error(f"⚠️ Error parseando TALANA_SECRET: {e}")
    TALANA_TOKEN = None


def get_engine():
    """Crea y retorna una conexión a la base de datos Postgres usando SQLAlchemy."""
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)


def solicitar_firma_talana(id_documento_talana, rut):
    """
    Envía la solicitud de firma a Talana.
    Retorna (estado_firma, talana_status, talana_response)
    """
    firma_payload = {
        "document_id": id_documento_talana,
        "send_request_to_employee": True,
    }

    headers = {
        "Authorization": f"Token {TALANA_TOKEN}",
        "Content-Type": "application/json",
    }

    logger.info(f"🚀 Enviando solicitud de firma a Talana: {TALANA_FIRMA_URL}")
    try:
        resp = requests.post(
            TALANA_FIRMA_URL,
            headers=headers,
            json=firma_payload,
            timeout=60
        )

        logger.info(f"📬 Respuesta Talana ({resp.status_code}): {resp.text}")

        if resp.status_code in (200, 201):
            logger.info(f"✅ Firma solicitada correctamente para documento {id_documento_talana}.")
            return "FIRMA_SOLICITADA", resp.status_code, resp.text
        else:
            logger.warning(f"⚠️ Error al solicitar firma: {resp.status_code} → {resp.text}")
            return "ERROR_FIRMA", resp.status_code, resp.text

    except Exception as e:
        logger.error(f"❌ Error en la solicitud a Talana: {e}")
        return "ERROR_FIRMA", 500, str(e)


def actualizar_estado_documento(id_documento_talana, rut, categoria, nuevo_estado):
    """Actualiza el estado del documento en la BD."""
    try:
        engine = get_engine()
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE idt_v2.documentos
                SET estado = :nuevo_estado
                WHERE id_documento = :id_doc
                  AND persona_rut = :rut
                  AND categoria = :cat
            """), {
                "nuevo_estado": nuevo_estado,
                "id_doc": id_documento_talana,
                "rut": rut,
                "cat": categoria
            })

        logger.info(f"🗃️ Documento {id_documento_talana} actualizado en BD a estado '{nuevo_estado}'.")
        return True

    except Exception as e:
        logger.error(f"⚠️ Error actualizando estado en BD: {e}")
        return False


def procesar_firma_documento(body):
    """
    Lógica completa de procesamiento de la firma.
    Se ejecuta desde main.py.
    """
    id_documento_talana = body.get("id_documento_talana")
    rut = body.get("rut")
    categoria = body.get("categoria", "Documentos Generales")
    nombre_archivo = body.get("nombre_archivo", "")

    logger.info(
        f"📦 Datos recibidos: id_documento_talana={id_documento_talana}, "
        f"rut={rut}, categoria={categoria}, nombre={nombre_archivo}"
    )

    # Validación de campos
    if not id_documento_talana or not rut:
        return jsonify({"error": "Faltan campos obligatorios (id_documento_talana, rut)"}), 400

    rut_limpio = rut.replace(".", "").replace(" ", "")

    # 1️⃣ Solicitar firma a Talana
    estado_firma, talana_status, talana_response = solicitar_firma_talana(id_documento_talana, rut_limpio)

    # 2️⃣ Actualizar estado en BD
    actualizar_estado_documento(id_documento_talana, rut, categoria, estado_firma)

    # 3️⃣ Respuesta final
    respuesta = {
        "status": estado_firma,
        "id_documento_talana": id_documento_talana,
        "rut": rut,
        "categoria": categoria,
        "nombre_archivo": nombre_archivo,
        "talana_status": talana_status,
        "talana_response": talana_response
    }

    logger.info(f"✅ Finalizando procesamiento. Respuesta: {json.dumps(respuesta, ensure_ascii=False)}")
    return jsonify(respuesta), 200
