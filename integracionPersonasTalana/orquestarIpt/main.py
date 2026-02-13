import os
import json
import logging
import base64
from google.cloud import pubsub_v1
from sqlalchemy import create_engine, text
import functions_framework
from cloudevents.http import CloudEvent



# ==============================
# CONFIGURACIÓN DE LOGS
# ==============================
# Configura el logger para registrar información y errores en consola
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)



# ==============================
# VARIABLES DE ENTORNO
# ==============================
# Configuración de proyecto y base de datos
PROJECT_ID = os.getenv("GCP_PROJECT")
TOPIC_NAME = os.getenv("TOPIC_OBTENER_PERSONAS")  # topic Pub/Sub de salida

DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
DB_HOST = os.getenv("DB_HOST")



# ==============================
# CONEXIÓN A LA BASE DE DATOS
# ==============================
def get_engine():
    """
    Crea el motor de conexión a PostgreSQL usando SQLAlchemy.
    """
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)



# ==============================
# OBTENER PROCESOS ACTIVOS IPT
# ==============================
def obtener_procesos():
    """
    Consulta los procesos activos desde la base de datos.
    Cada proceso representa una acción de sincronización (correos, domicilios, etc.)
    Retorna una lista de IDs de procesos activos.
    """
    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text("SELECT id FROM ipt.procesos WHERE activo = TRUE"))
        procesos = [row[0] for row in result]
        logger.info(f"✅ {len(procesos)} procesos obtenidos desde ipt.procesos.")
        return procesos



# ==============================
# CLOUD FUNCTION PRINCIPAL
# ==============================
@functions_framework.cloud_event
def orquestrar_ipt(cloud_event: CloudEvent):
    """
    Orquestador principal de Integración Personas Talana (IPT).
    Se ejecuta desde Cloud Scheduler o Pub/Sub, obtiene los procesos activos
    y publica mensajes al topic correspondiente para su ejecución.
    """
    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(PROJECT_ID, TOPIC_NAME)

    logger.info(f"🚀 Inicio de ejecución de orquestador IPT. Publicando en topic: {topic_path}")

    # ==============================
    # Lectura del mensaje Pub/Sub
    # ==============================
    payload_data = {}
    pubsub_message = cloud_event.data.get("message")

    if pubsub_message and "data" in pubsub_message:
        decoded_bytes = base64.b64decode(pubsub_message["data"])
        decoded_str = decoded_bytes.decode("utf-8").strip()
        logger.info(f"[INFO] Mensaje recibido de Pub/Sub: {decoded_str}")
        try:
            payload_data = json.loads(decoded_str)
            logger.info("[INFO] Mensaje Pub/Sub parseado correctamente.")
        except json.JSONDecodeError:
            logger.warning("[WARNING] El mensaje de Pub/Sub no es JSON válido. Se usará payload vacío.")
    else:
        logger.info("[INFO] No se encontró 'data' en el mensaje Pub/Sub. Usando payload vacío.")

    # ==============================
    # Procesamiento principal
    # ==============================
    try:
        procesos_to_process = payload_data.get("procesos_to_process", [])

        # Si no se especifican procesos, obtener los activos desde BD
        if not procesos_to_process:
            logger.info("[INFO] No se especificaron procesos en el payload. Consultando base de datos...")
            procesos_to_process = obtener_procesos()

        logger.info(f"[INFO] Procesos a ejecutar: {procesos_to_process}")

        # Publicar cada proceso en Pub/Sub
        for proceso_id in procesos_to_process:
            mensaje = json.dumps({"proceso_id": proceso_id}).encode("utf-8")
            logger.debug(f"Publicando proceso_id={proceso_id} en topic {TOPIC_NAME}")
            publisher.publish(topic_path, mensaje)

        logger.info(f"✅ Se publicaron {len(procesos_to_process)} procesos al topic '{TOPIC_NAME}' correctamente.")

    except Exception as e:
        logger.exception("💥 Error al ejecutar la función orquestrar_ipt")
        raise
