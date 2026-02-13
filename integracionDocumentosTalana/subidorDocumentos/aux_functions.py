import os
import json
import requests
import logging
from sqlalchemy import create_engine, text
from google.cloud import tasks_v2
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
# VARIABLES DE ENTORNO
# ==============================
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
DB_HOST = os.getenv("DB_HOST")

TALANA_URL = os.getenv("TALANA_URL")
TALANA_SECRET = os.getenv("TALANA_SECRET")
QUEUE_FIRMAR_DOCUMENTO = os.getenv("QUEUE_FIRMAR_DOCUMENTO")
FUNCTION_FIRMADORA = os.getenv("FUNCTION_FIRMADORA")
PROJECT = os.getenv("GCP_PROJECT")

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
    """Crea conexión SQLAlchemy a la base de datos."""
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)


def validar_persona_existente(rut):
    """Valida que la persona con el RUT indicado exista en la tabla talana.personas."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            persona = conn.execute(
                text("SELECT id FROM talana.personas WHERE rut = :rut"),
                {"rut": rut}
            ).fetchone()

        if not persona:
            logger.warning(f"⚠️ Persona con RUT {rut} no existe en talana.personas.")
            return False
        logger.info(f"✅ Persona con RUT {rut} validada en BD.")
        return True

    except Exception as e:
        logger.error(f"⚠️ Error validando persona en BD: {e}")
        raise


def subir_a_talana(rut, categoria, nombre_archivo, puede_verlo, file_stream):
    """Sube el documento a Talana y retorna (estado, id_talana)."""
    files = {"adjunto": (nombre_archivo, file_stream, "application/pdf")}
    data = {
        "rut": rut,
        "nombre": nombre_archivo,
        "categoria": categoria,
        "puedeVerloElTrabajador": str(puede_verlo).lower(),
    }
    headers = {"Authorization": f"Token {TALANA_TOKEN}"}

    try:
        resp = requests.post(TALANA_URL, headers=headers, data=data, files=files, timeout=60)
        logger.info(f"Respuesta Talana ({resp.status_code}): {resp.text}")

        if resp.status_code in (200, 201):
            talana_resp = resp.json()
            id_talana = talana_resp.get("id")
            logger.info(f"✅ Documento subido correctamente. ID Talana: {id_talana}")
            return "SUBIDO", id_talana
        else:
            return "ERROR_SUBIDA", None
    except Exception as e:
        logger.error(f"❌ Error al subir documento a Talana: {e}")
        return "ERROR_SUBIDA", None


def crear_task_firmadora(payload):
    """Crea una Cloud Task para enviar el documento a la función firmadora."""
    try:
        client = tasks_v2.CloudTasksClient()
        location = "us-central1"
        parent = client.queue_path(PROJECT, location, QUEUE_FIRMAR_DOCUMENTO)

        task = {
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": FUNCTION_FIRMADORA,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(payload).encode(),
                "oidc_token": {"service_account_email": os.getenv("GCP_SERVICE_ACCOUNT")},
            }
        }

        response = client.create_task(request={"parent": parent, "task": task})
        logger.info(f"🧾 Task creada → {response.name}")
    except Exception as e:
        logger.error(f"⚠️ Error al crear Task: {e}")


def registrar_en_bd(id_talana, rut, categoria, nombre_archivo, nombre_proceso, estado, puede_verlo):
    """Registra el documento en las tablas procesos, ejecuciones y documentos."""
    try:
        engine = get_engine()
        with engine.begin() as conn:
            # Crear proceso si no existe
            conn.execute(text("""
                INSERT INTO idt_v2.procesos (nombre)
                VALUES (:nombre_proceso)
                ON CONFLICT (nombre) DO NOTHING;
            """), {"nombre_proceso": nombre_proceso})

            # Obtener id del proceso
            proceso_id = conn.execute(text("""
                SELECT id FROM idt_v2.procesos
                WHERE nombre = :nombre_proceso
                LIMIT 1;
            """), {"nombre_proceso": nombre_proceso}).scalar()

            # Crear ejecución asociada
            ejecucion_id = conn.execute(text("""
                INSERT INTO idt_v2.ejecuciones (proceso_id)
                VALUES (:proceso_id)
                RETURNING id;
            """), {"proceso_id": proceso_id}).scalar()

            # Registrar documento
            conn.execute(text("""
                INSERT INTO idt_v2.documentos (
                    id_documento,
                    categoria,
                    documento,
                    proceso_id,
                    estado,
                    persona_rut,
                    puede_verlo_empleado
                )
                VALUES (:id_doc, :cat, :doc, :proc, :est, :rut, :ver);
            """), {
                "id_doc": id_talana,
                "cat": categoria,
                "doc": nombre_archivo,
                "proc": proceso_id,
                "est": estado,
                "rut": rut,
                "ver": puede_verlo,
            })

            logger.info(f"🗃️ Documento {nombre_archivo} registrado | Proceso: {nombre_proceso} | Categoría: {categoria} | Ejecución: {ejecucion_id}")

    except Exception as e:
        logger.error(f"⚠️ Error al registrar en BD: {e}")


def procesar_subida(request):
    """Procesa toda la lógica del subidor."""
    rut = request.form.get("rut")
    categoria = request.form.get("categoria", "Documentos Generales")
    nombre_proceso = request.form.get("nombre_proceso", "Subida de Documentos Talana")
    puede_verlo = request.form.get("puedeVerloElTrabajador", "true").lower() == "true"
    file = request.files.get("adjunto")

    if not (rut and file):
        return jsonify({"error": "Faltan campos obligatorios (rut, adjunto)"}), 400

    nombre_archivo = file.filename

    # Validar existencia del RUT
    if not validar_persona_existente(rut):
        return jsonify({"error": f"Persona con RUT {rut} no existe en BD (talana.personas)."}), 404

    # Subir a Talana
    estado, id_talana = subir_a_talana(rut, categoria, nombre_archivo, puede_verlo, file.stream)

    # Si se subió correctamente, crear task
    if estado == "SUBIDO" and id_talana:
        crear_task_firmadora({
            "id_documento_talana": id_talana,
            "rut": rut,
            "categoria": categoria,
            "nombre_archivo": nombre_archivo,
        })

    # Registrar en BD
    registrar_en_bd(id_talana, rut, categoria, nombre_archivo, nombre_proceso, estado, puede_verlo)

    # Respuesta final
    return jsonify({
        "status": estado,
        "id_documento_talana": id_talana,
        "nombre_archivo": nombre_archivo,
        "categoria": categoria,
        "nombre_proceso": nombre_proceso,
    }), 200
