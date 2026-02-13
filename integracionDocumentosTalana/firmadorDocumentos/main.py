import functions_framework
from flask import request, jsonify
from aux_functions import procesar_firma_documento, logger



@functions_framework.http
def firmar_documento_talana(request):
    """
    Cloud Function HTTP para solicitar la firma de un documento en Talana
    y actualizar el estado en la base de datos.
    """
    logger.info("📩 Nueva solicitud recibida en firmar_documento_talana()")

    # Validar método HTTP
    if request.method != "POST":
        logger.warning("❌ Método no permitido (solo POST).")
        return jsonify({"error": "Método no permitido"}), 405

    try:
        # Obtener body JSON
        body = request.get_json(silent=True)
        if not body:
            return jsonify({"error": "Body JSON vacío o inválido"}), 400

        return procesar_firma_documento(body)

    except Exception as e:
        logger.exception("❌ Error general en firmadora:")
        return jsonify({"error": str(e)}), 500
