from sqlalchemy import create_engine, text
from google.cloud import storage, tasks_v2
from urllib.parse import urlparse
import base64
import requests
import json
import os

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
TALANA_URL = os.getenv("TALANA_URL")
BUCKET_NAME = os.getenv("BUCKET_NAME")

### ==============================
# CONFIGURACIÓN QUEUE Y OTROS
### ==============================

QUEUE_FIRMA = os.getenv("QUEUE_FIRMA")
URL_FUNCION_FIRMA = os.getenv("URL_FUNCION_FIRMA")

def crear_task_firma(id_documento, url_pdf):
    """
    Crea una tarea en la cola de firma para procesar un documento en Cloud Tasks.
    """
    try:
        client = tasks_v2.CloudTasksClient()
        parent = client.queue_path(os.getenv("GCP_PROJECT"), os.getenv("GCP_REGION"), QUEUE_FIRMA)

        payload = {
            "id_documento": id_documento,
            "url_pdf": url_pdf,
        }

        task = {
            "http_request": {
                "http_method": tasks_v2.HttpMethod.POST,
                "url": URL_FUNCION_FIRMA,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(payload).encode(),
                "oidc_token": {
                    "service_account_email": os.getenv("GCP_SERVICE_ACCOUNT")
                },
            }
        }

        response = client.create_task(request={"parent": parent, "task": task})
        print(f"✅ Task de firma creada: {response.name}")

    except Exception as e:
        print(f"⚠️ No se pudo crear la task de firma: {e}")


# Parsear el secreto JSON y extraer el token
try:
    talana_config = json.loads(os.getenv("TALANA_SECRET"))
    TALANA_TOKEN = talana_config.get("token")
except Exception as e:
    print(f"⚠️ No se pudo parsear TALANA_SECRET: {e}")
    TALANA_TOKEN = None


def get_engine():
    """
    Crea y retorna una conexión a la base de datos Postgres usando SQLAlchemy.
    """
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)


def registrar_documento_recibido(engine, id_difusion, id_persona, nombre_archivo):
    """
    Inserta o actualiza el documento como RECIBIDO en la base de datos.
    """
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO difusiones.documentos (id_difusion, id_persona, nombre_documento, estado_documento)
            VALUES (:id_difusion, :id_persona, :nombre_documento, 'RECIBIDO')
            ON CONFLICT (id_difusion, id_persona)
            DO UPDATE SET estado_documento = 'RECIBIDO';
        """), {
            "id_difusion": id_difusion,
            "id_persona": id_persona,
            "nombre_documento": nombre_archivo
        })
    print(f"✅ Documento registrado/actualizado como RECIBIDO → {nombre_archivo}")


def subir_a_talana(engine, id_difusion, id_persona, rut, pdf_url, nombre_archivo):
    """
    Sube el PDF a Talana, guarda el id_documento devuelto, solicita firma y actualiza estado en BD.
    Retorna el nuevo estado del documento.
    """
    nuevo_estado = None
    id_documento_talana = None

    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(BUCKET_NAME)

        # ==============================
        # Obtener ruta real del blob
        # ==============================
        blob_path = None
        if pdf_url:
            try:
                parsed = urlparse(pdf_url)
                blob_path = parsed.path.lstrip("/")
            except Exception as e:
                print(f"⚠️ No se pudo extraer ruta desde pdf_url: {e}")

        if not blob_path:
            blob_path = nombre_archivo

        # Evitar duplicar la carpeta del bucket
        if blob_path.startswith(f"{BUCKET_NAME}/"):
            blob_path = blob_path[len(f"{BUCKET_NAME}/"):]

        blob = bucket.blob(blob_path)
        pdf_bytes = blob.download_as_bytes()
        pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8")

        rut = rut.replace(".", "").replace(" ", "")

        # ==============================
        # Construir payload y enviar
        # ==============================
        payload = {
            "rut": rut,
            "nombre": nombre_archivo,
            "categoria": "Difusiones",
            "puedeVerloElTrabajador": True,
            "filename": nombre_archivo,
            "filedata_b64": pdf_b64
        }

        headers = {
            "Authorization": f"Token {TALANA_TOKEN}",
            "Content-Type": "application/json",
        }

        response = requests.post(TALANA_URL, headers=headers, json=payload, timeout=30)
        print(f"Respuesta Talana ({response.status_code}): {response.text}")

        # ==============================
        # Procesar respuesta Talana
        # ==============================
        if response.status_code in (200, 201):
            try:
                talana_resp = response.json()
                id_documento_talana = talana_resp.get("id")
            except Exception as e:
                print(f"⚠️ No se pudo parsear respuesta de Talana: {e}")

            nuevo_estado = "SUBIDO"
            print(f"✅ Documento {nombre_archivo} subido correctamente a Talana. ID={id_documento_talana}")

            # Crear task de firma una vez subido correctamente
            if id_documento_talana:
                crear_task_firma(id_documento_talana, pdf_url)
                
        else:
            nuevo_estado = "ERROR_EN_SUBIDA"
            print(f"⚠️ Error al subir documento ({response.status_code}): {response.text}")

    except Exception as e:
        nuevo_estado = "ERROR_EN_SUBIDA"
        print(f"❌ Excepción durante la subida a Talana: {e}")

    finally:
        # ==============================
        # Actualizar estado e ID en BD y cerrar conexión
        # ==============================
        try:
            if nuevo_estado and engine:
                with engine.begin() as conn:
                    conn.execute(text("""
                        UPDATE difusiones.documentos
                        SET estado_documento = :estado,
                            id_documento = :id_documento
                        WHERE id_difusion = :id_difusion AND id_persona = :id_persona
                    """), {
                        "estado": nuevo_estado,
                        "id_documento": id_documento_talana,
                        "id_difusion": id_difusion,
                        "id_persona": id_persona
                    })
                print(f"🗃️ Estado actualizado en BD: {nuevo_estado} (id_documento={id_documento_talana})")
        except Exception as e:
            print(f"⚠️ No se pudo actualizar el estado en BD: {e}")
        finally:
            # 💥 Cierre limpio del pool de conexiones
            try:
                if engine:
                    engine.dispose()
                    print("🔚 Conexión a base de datos cerrada correctamente.")
            except Exception as e:
                print(f"⚠️ Error cerrando la conexión de base de datos: {e}")

    return nuevo_estado
