import functions_framework
from flask import jsonify, make_response
from aux_functions import procesar_difusion



# ==============================
# ENDPOINT PRINCIPAL HTTP
# ==============================
@functions_framework.http
def generar_difusion(request):
    """
    Endpoint principal HTTP para la generación de difusiones.
    Recibe un JSON con los datos de la difusión y genera los PDFs correspondientes para cada participante.
    Retorna el resultado del proceso.
    """
    try:
        # Obtener el JSON del request
        datos_json = request.get_json(silent=True)
        if not datos_json:
            return make_response(jsonify({"error": "Body JSON requerido"}), 400)

        # Procesar la difusión y generar PDFs
        resultado = procesar_difusion(datos_json)
        return make_response(jsonify(resultado), 200 if resultado.get("ok") else 500)

    except Exception as e:
        print(f"❌ Error en generar_difusion: {e}")
        return make_response(jsonify({"ok": False, "error": str(e)}), 500)
