import functions_framework
from flask import request, jsonify
from aux_functions import procesar_subida, logger


@functions_framework.http
def subir_documento_talana(request):
    """
    Cloud Function HTTP que:
    - Recibe un POST con form-data (rut, categoria, adjunto, etc.)
    - Sube el documento a Talana
    - Crea una Task hacia la firmadora
    - Registra el proceso y documento en BD
    """
    logger.info("📩 Nueva solicitud recibida en subir_documento_talana()")

    if request.method != "POST":
        logger.warning("❌ Método no permitido (solo POST).")
        return jsonify({"error": "Método no permitido"}), 405

    try:
        return procesar_subida(request)
    except Exception as e:
        logger.exception("❌ Error general en subidor:")
        return jsonify({"error": str(e)}), 500
