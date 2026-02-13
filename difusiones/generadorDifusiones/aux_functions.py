import os
import tempfile
from datetime import datetime
from pathlib import Path
from google.cloud import storage, tasks_v2
import json
from sqlalchemy import create_engine, text
from weasyprint import HTML
import base64


### ==============================
# CONFIGURACIÓN DE BASE DE DATOS
### ==============================
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
DB_HOST = os.getenv("DB_HOST")

QUEUE_NAME = os.getenv("QUEUE_DIFUSIONES")
URL_FUNCION_SUBIDOR = os.getenv("URL_FUNCION_SUBIDOR")
BUCKET_NAME = os.getenv("BUCKET_NAME")
BASE_PATH_BUCKET = os.getenv("BASE_PATH_BUCKET", "api_difusiones/difusiones")
BUCKET_LOGOS = os.getenv("BUCKET_LOGOS")
BASE_PATH_LOGOS = os.getenv("BASE_PATH_LOGOS", "api_difusiones/logos")


def get_engine():
    """
    Crea y retorna una conexión a la base de datos Postgres usando SQLAlchemy.
    """
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)


### ==============================
# CONSULTAS Y REGISTROS SQL
### ==============================
def registrar_difusion(conn, datos):
    """
    Inserta la difusión en la tabla difusiones_ingresadas.
    """
    query = text("""
        INSERT INTO difusiones.difusiones_ingresadas (
            id_difusion, fecha_creacion, titulo, cuerpo, link,
            is_relator, rut_relator, info_relator, duracion, fecha_difusion
        )
        VALUES (
            :id_difusion, :fecha_creacion, :titulo, :cuerpo, :link,
            :is_relator, :rut_relator, :info_relator, :duracion, :fecha_difusion
        )
        ON CONFLICT (id_difusion) DO NOTHING;
    """)

    conn.execute(query, {
        "id_difusion": datos.get("id_difusion"),
        "fecha_creacion": datos.get("fecha_creacion"),
        "titulo": datos.get("titulo"),
        "cuerpo": datos.get("cuerpo"),
        "link": datos.get("link"),
        "is_relator": datos.get("is_relator"),
        "rut_relator": datos.get("rut_relator"),
        "info_relator": None, 
        "duracion": datos.get("duracion"),
        "fecha_difusion": datos.get("fecha_difusion"),
    })



def registrar_documento(conn, id_difusion, id_persona, nombre_documento, estado):
    """
    Inserta un registro en la tabla difusiones.documentos.
    """
    query = text("""
        INSERT INTO difusiones.documentos (
            id_difusion, id_persona, nombre_documento, estado_documento, fecha_creacion
        )
        VALUES (:id_difusion, :id_persona, :nombre_documento, :estado_documento, NOW());
    """)
    conn.execute(query, {
        "id_difusion": id_difusion,
        "id_persona": id_persona,
        "nombre_documento": nombre_documento,
        "estado_documento": estado
    })


def registrar_ejecucion(conn):
    """
    Registra una ejecución en la tabla difusiones.ejecuciones.
    """
    conn.execute(text("INSERT INTO difusiones.ejecuciones (timestamp) VALUES (NOW());"))


def obtener_datos_persona(rut):
    """
    Obtiene datos del participante desde la vista difusiones.vw_personas_contratos.
    Retorna un diccionario con los datos de la persona.
    """
    engine = get_engine()
    with engine.connect() as conn:
        query = text("""
            SELECT 
                id AS id_persona,
                nombre, 
                apellido_paterno, 
                apellido_materno,
                cargo,
                razon_social,
                codigo_proyecto,
                id_razon_social
            FROM difusiones.vw_personas_contratos
            WHERE REPLACE(REPLACE(REPLACE(TRIM(LOWER(rut)), '.', ''), '–', '-'), '−', '-') =
                  REPLACE(REPLACE(REPLACE(TRIM(LOWER(:rut)), '.', ''), '–', '-'), '−', '-')
        """)
        result = conn.execute(query, {"rut": rut.strip()}).mappings().first()
        print(f"🔎 Buscando persona con RUT: {rut} → Resultado: {result}")
        return result if result else {}


### ==============================
# GENERACIÓN HTML / PDF / UPLOAD
### ==============================
def obtener_logo_base64(id_razon_social):
    """
    Devuelve el logo como string base64 (inline) para insertar en el HTML.
    Si no existe el logo, retorna una imagen placeholder.
    """
    try:
        if not id_razon_social:
            return "https://placehold.co/150x50/F3F4F6/9CA3AF?text=Logo"

        storage_client = storage.Client()
        bucket = storage_client.bucket(BUCKET_LOGOS)
        blob_path = f"{BASE_PATH_LOGOS}/{id_razon_social}.png"
        blob = bucket.blob(blob_path)

        if not blob.exists():
            print(f"⚠️ Logo no encontrado: {blob_path}")
            return "https://placehold.co/150x50/F3F4F6/9CA3AF?text=Logo"

        logo_bytes = blob.download_as_bytes()
        logo_b64 = base64.b64encode(logo_bytes).decode("utf-8")
        return f"data:image/png;base64,{logo_b64}"

    except Exception as e:
        print(f"⚠️ Error obteniendo logo desde bucket: {e}")
        return "https://placehold.co/150x50/F3F4F6/9CA3AF?text=Logo"


def generar_html(datos_json, rut_participante):
    """
    Genera el HTML de difusión usando los datos del payload y la persona.
    Retorna el HTML generado y los datos de la persona.
    """
    base_path = Path(__file__).parent
    plantilla_path = base_path / "plantillas" / (
        "con_relator.html" if datos_json.get("is_relator") else "sin_relator.html"
    )

    with open(plantilla_path, "r", encoding="utf-8") as f:
        plantilla = f.read()

    datos_persona = obtener_datos_persona(rut_participante)
    id_razon_social = datos_persona.get("id_razon_social")

    # Construimos el nombre del relator si aplica
    nombre_relator = ""
    if datos_json.get("is_relator") and datos_json.get("rut_relator"):
        datos_relator = obtener_datos_persona(datos_json.get("rut_relator"))
        nombre_relator = f"{datos_relator.get('nombre', '')} {datos_relator.get('apellido_paterno', '')} {datos_relator.get('apellido_materno', '')}"

    # 🔒 Carga segura del logo desde el bucket (inline base64)
    logo_inline = obtener_logo_base64(id_razon_social)
    print(f"🖼️ Logo cargado inline para ID_RAZON_SOCIAL={id_razon_social}")

    reemplazos = {
        "id_difusion": datos_json.get("id_difusion", ""),
        "fecha_creacion": datos_json.get("fecha_creacion", ""),
        "titulo": datos_json.get("titulo", ""),
        "cuerpo": datos_json.get("cuerpo", ""),
        "link": datos_json.get("link", ""),
        "is_relator": datos_json.get("is_relator", ""),
        "nombre_relator": nombre_relator,
        "rut_relator": datos_json.get("rut_relator", ""),
        "cargo_relator": datos_json.get("cargo_relator", ""),
        "duracion": datos_json.get("duracion", ""),
        "fecha_difusion": datos_json.get("fecha_difusion", ""),
        "rut_participante": rut_participante,
        "nombre_difusion": datos_json.get("nombre", ""),
        "logo": logo_inline,
        "nombre": datos_persona.get("nombre", ""),
        "apellidoPaterno": datos_persona.get("apellido_paterno", ""),
        "apellidoMaterno": datos_persona.get("apellido_materno", ""),
        "cargo": datos_persona.get("cargo", ""),
        "razonSocial": datos_persona.get("razon_social", ""),
    }

    for k, v in reemplazos.items():
        plantilla = plantilla.replace(f"{{{{{k}}}}}", str(v or ""))

    return plantilla, datos_persona


def generar_pdf(html_content, output_path):
    """
    Crea un PDF temporal desde HTML usando WeasyPrint.
    """
    HTML(string=html_content, base_url=str(Path(__file__).parent)).write_pdf(output_path)


def subir_a_bucket(bucket_name, archivo_local, destino):
    """
    Sube un archivo al bucket de Cloud Storage y retorna la URL.
    """
    client = storage.Client()
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(destino)
    blob.upload_from_filename(archivo_local)
    return f"https://storage.googleapis.com/{bucket_name}/{destino}"

def crear_tarea_cloud_task(
    queue_name: str,
    url_funcion_subidor: str,
    payload: dict,
    project: str,
    region: str,
):
    """
    Crea una tarea en Cloud Tasks que invoca a fn_subidorDifusiones por HTTP.

    Args:
        queue_name: nombre de la cola de Cloud Tasks.
        url_funcion_subidor: URL HTTP pública de la función subidora.
        payload: datos del documento (JSON serializable).
        project: ID del proyecto GCP.
        region: región donde está la cola.
    Retorna el nombre de la tarea creada.
    """
    try:
        client = tasks_v2.CloudTasksClient()
        parent = client.queue_path(project, region, queue_name)

        task = {
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": URL_FUNCION_SUBIDOR,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(payload).encode(),
                "oidc_token": {
                    "service_account_email": os.getenv("GCP_SERVICE_ACCOUNT")
                }
            }
        }

        response = client.create_task(request={"parent": parent, "task": task})
        print(f"✅ Tarea creada: {response.name}")
        return response.name

    except Exception as e:
        print(f"❌ Error creando tarea Cloud Task: {e}")
        raise


### ==============================
# LÓGICA PRINCIPAL
### ==============================
def procesar_difusion(datos_json):
    """
    Procesa la difusión completa: inserta registros, genera PDFs, sube a GCS y registra todo en la base de datos.
    Retorna un resumen del resultado del proceso.
    """
    try:
        participantes = datos_json.get("participantes", [])
        if not participantes:
            return {"ok": False, "error": "No hay participantes"}

        urls_generadas, errores_detalle = [], []
        engine = get_engine()

        # 1️⃣ Registrar difusión
        with engine.begin() as conn:
            registrar_difusion(conn, datos_json)

        # 2️⃣ Generar PDFs
        for rut in participantes:
            try:
                print(f"🧾 Generando difusión para RUT={rut}")
                html_content, persona = generar_html(datos_json, rut)
                if not persona:
                    raise ValueError("No se encontró persona en la base de datos")

                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_pdf:
                    generar_pdf(html_content, tmp_pdf.name)
                    pdf_path = tmp_pdf.name

                rut_sanitizado = rut.strip()
                fecha_creacion = datetime.fromisoformat(
                    datos_json.get("fecha_creacion").replace("Z", "")
                )
                fecha_final = fecha_creacion.strftime("%Y_%m_%d")
                codigo_proyecto = persona.get("codigo_proyecto") or ""
                if not codigo_proyecto:
                    print(f"⚠️ Persona {rut} no tiene codigo_proyecto, se omitirá en el nombre del PDF.")
                if "-" in codigo_proyecto:
                    gerencia = codigo_proyecto.split("-")[0]
                else:
                    gerencia = codigo_proyecto

                nombre_difusion = datos_json.get("nombre", "Difusion").replace(" ", "")
                pdf_nombre = f"{rut_sanitizado} difusion{gerencia}_{nombre_difusion}_{fecha_final}.pdf"
                pdf_destino = f"{BASE_PATH_BUCKET}/{pdf_nombre}"


                url_pdf = subir_a_bucket(BUCKET_NAME, pdf_path, pdf_destino)
                os.remove(pdf_path)

                #  🧠 Crear tarea Cloud Task para subir este documento
                try:
                    payload_tarea = {
                        "id_difusion": datos_json.get("id_difusion"),
                        "id_persona": persona["id_persona"],
                        "rut": rut,
                        "pdf_url": url_pdf,
                        "nombre_archivo": pdf_nombre
                    }

                    crear_tarea_cloud_task(
                        queue_name=QUEUE_NAME,
                        url_funcion_subidor=URL_FUNCION_SUBIDOR,
                        payload=payload_tarea,
                        project=os.getenv("GCP_PROJECT"),
                        region="us-central1"
                    )
                except Exception as e:
                    print(f"⚠️ Error creando tarea Cloud Task para {rut}: {e}")


                with engine.begin() as conn:
                    registrar_documento(conn, datos_json["id_difusion"], persona["id_persona"], pdf_nombre, "GENERADO")

                urls_generadas.append({
                    "rut": rut,
                    "pdf_url": url_pdf,
                    "nombre_archivo": pdf_nombre,
                    "estado": "GENERADO"
                })

            except Exception as e:
                print(f"⚠️ Error generando PDF para {rut}: {e}")
                errores_detalle.append(f"{rut}: {e}")
                with engine.begin() as conn:
                    registrar_documento(conn, datos_json["id_difusion"], None, f"ERROR_{rut}.pdf", "ERROR")

                urls_generadas.append({
                    "rut": rut,
                    "pdf_url": None,
                    "nombre_archivo": None,
                    "estado": f"ERROR: {e}"
                })

        # 3️⃣ Registrar ejecución
        with engine.begin() as conn:
            registrar_ejecucion(conn)

        generados = sum(1 for r in urls_generadas if r["estado"] == "GENERADO")
        errores = len(urls_generadas) - generados

        return {
            "ok": True,
            "id_difusion": datos_json.get("id_difusion"),
            "total": len(urls_generadas),
            "generados": generados,
            "errores": errores,
            "errores_detalle": errores_detalle,
            "resultados": urls_generadas
        }

    except Exception as e:
        print(f"❌ Error en procesar_difusion: {e}")
        return {"ok": False, "error": str(e)}
    

    finally:
        try:
            if engine is not None:
                engine.dispose()
        except Exception as e:
            print(f"⚠️ Error cerrando conexión a la base de datos: {e}")
