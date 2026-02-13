import base64
import json
import logging
import functions_framework
from cloudevents.http import CloudEvent
from aux_functions import ejecutar_proceso_correos


# ==============================
# CONFIGURACIÓN GLOBAL DE LOGS
# ==============================
# Configura el logger para registrar información y errores en consola
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger()
logger.setLevel(logging.INFO)



@functions_framework.cloud_event
def ejecutar_proceso_ipt(cloud_event: CloudEvent):
    """
    Integrador IPT:
    Función principal que escucha el topic 'topic-obtener-personas' y procesa los mensajes enviados por el orquestador.
    Decodifica el mensaje de Pub/Sub, valida el proceso y ejecuta el proceso correspondiente.
    """
    # Extraer mensaje de Pub/Sub
    pubsub_message = cloud_event.data.get("message")

    if not pubsub_message or "data" not in pubsub_message:
        logger.warning("⚠️ No se recibió mensaje válido desde Pub/Sub.")
        return

    try:
        # Decodificar el mensaje base64
        decoded_bytes = base64.b64decode(pubsub_message["data"])
        decoded_str = decoded_bytes.decode("utf-8").strip()
        logger.info(f"📨 Mensaje recibido: {decoded_str}")

        # Cargar el payload JSON
        payload = json.loads(decoded_str)
        proceso_id = payload.get("proceso_id")

        # Validar que el proceso_id exista
        if proceso_id is None:
            logger.warning("⚠️ No se encontró 'proceso_id' en el mensaje recibido.")
            return

        logger.info(f"✅ Proceso recibido: {proceso_id}")

        # Ejecutar el proceso correspondiente
        if proceso_id == 1:
            logger.info("Ejecutando proceso 1: Actualizador de correos (Talana).")
            ejecutar_proceso_correos()
        else:
            logger.info(f"Proceso {proceso_id} no implementado aún.")

    except Exception as e:
        logger.exception(f"💥 Error procesando mensaje: {str(e)}")

    finally:
        logger.info("🏁 Ejecución finalizada para el evento actual.")
