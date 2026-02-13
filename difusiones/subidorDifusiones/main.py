import functions_framework
from flask import jsonify, make_response, Request
import json
import os
from sqlalchemy import text
from aux_functions import (
    get_engine,
    registrar_documento_recibido,
    subir_a_talana,
)


# ==============================
# ENDPOINT HTTP PARA SUBIDA DE DIFUSIONES
# ==============================
@functions_framework.http
def subidor_difusiones(request: Request):
    """
    Función HTTP llamada por Cloud Tasks.
    Recibe los datos de un documento generado y los registra en la base de datos.
    Luego intenta subirlo a Talana y actualiza el estado según el resultado.
    Retorna el estado final del documento procesado.
    """
    try:
        # Validar método HTTP
        if request.method != "POST":
            return make_response(jsonify({"error": "Método no permitido"}), 405)

        # Obtener JSON del cuerpo de la solicitud
        data = request.get_json(silent=True)
        if not data:
            return make_response(jsonify({"error": "Cuerpo JSON vacío o inválido"}), 400)

        print("📦 Datos recibidos desde Cloud Task:")
        print(json.dumps(data, indent=2, ensure_ascii=False))

        # Extraer datos principales
        id_difusion = data.get("id_difusion")
        id_persona = data.get("id_persona")
        rut = data.get("rut")
        pdf_url = data.get("pdf_url")
        nombre_archivo = data.get("nombre_archivo")

        # Validar datos obligatorios
        if not all([id_difusion, id_persona, nombre_archivo]):
            return make_response(jsonify({"error": "Datos incompletos"}), 400)

        # Conexión a la base de datos
        engine = get_engine()

        # 1️⃣ Registrar documento como RECIBIDO
        registrar_documento_recibido(engine, id_difusion, id_persona, nombre_archivo)

        # 2️⃣ Intentar subir a Talana
        nuevo_estado = subir_a_talana(engine, id_difusion, id_persona, rut, pdf_url, nombre_archivo)

        # 3️⃣ Respuesta final
        return make_response(jsonify({
            "ok": True,
            "mensaje": "Documento procesado correctamente",
            "id_difusion": id_difusion,
            "id_persona": id_persona,
            "rut": rut,
            "estado": nuevo_estado or "RECIBIDO",
            "pdf_url": pdf_url,
            "nombre_archivo": nombre_archivo
        }), 200)

    except Exception as e:
        print(f"❌ Error en subidor_difusiones: {e}")
        return make_response(jsonify({"ok": False, "error": str(e)}), 500)
