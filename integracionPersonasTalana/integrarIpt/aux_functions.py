import os
import json
import requests
import logging
from google.cloud import bigquery
from sqlalchemy import create_engine, text
from google.oauth2 import service_account
from googleapiclient.discovery import build
import base64
from email.mime.text import MIMEText
from google.auth import default



# ==============================
# VARIABLES DE ENTORNO GLOBALES
# ==============================

DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")
DB_HOST = os.getenv("DB_HOST")
BASE_URL = os.getenv("TALANA_API_BASE_URL", "https://sandbox.talana.dev/es/api")
RAW_SECRET = os.getenv("TALANA_CONFIG")
BQ_TABLE = os.getenv("BQ_TABLE")  # dejar según la rama y que sea configurable en el deploy

EMAIL_FROM = "administradorgpo@cydingenieria.com"
EMAIL_TO = "dcaru@cydingenieria.com"
EMAIL_CC = ["jgalvez@cydingenieria.com", "remuneraciones@cydingenieria.com","jrodriguezmu@cydingenieria.com"]


# ==============================
# CONFIGURACIÓN DE LOGGING
# ==============================
# Configura el logger para registrar información y errores en consola
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger()



# ==============================
# FUNCIONES AUXILIARES DEL PROCESO 1
# ==============================

def enviar_reporte_ti(alertas_ti):
    """
    Envía un correo con los casos de conflicto detectados usando la Gmail API.
    Utiliza el secreto GMAIL_SA_TOKEN_JSON (formato {"email": "...", "token": "..."}).
    """
    if not (EMAIL_FROM and EMAIL_TO):
        logger.warning("⚠️ Falta EMAIL_FROM o EMAIL_TO hardcodeado.")
        return

    # ==============================
    # 📨 Construir cuerpo HTML del correo
    # ==============================
    tabla_html = """
    <table border="1" cellspacing="0" cellpadding="8" 
           style="border-collapse: collapse; font-family: Arial; font-size: 14px; width: 100%;">
        <thead style="background-color:#e9f1ff;">
            <tr>
                <th style="text-align:left;">Persona NO asignada</th>
                <th style="text-align:left;">Persona existente</th>
            </tr>
        </thead>
        <tbody>
    """

    for alerta in alertas_ti:
        # Datos desde BigQuery (persona candidata)
        persona_no_asignada = f"{alerta.get('rut_candidato', '')} | {alerta.get('nombre_candidato', '')} | {alerta.get('nuevo_email', '')}"

        # Datos desde SQL (persona ya existente)
        persona_existente = f"{alerta.get('rut_conflictivo', '')} | {alerta.get('nombre_conflictivo', '')} | {alerta.get('correo_conflictivo', '')}"

        tabla_html += f"""
            <tr>
                <td>{persona_no_asignada}</td>
                <td>{persona_existente}</td>
            </tr>
        """

    tabla_html += "</tbody></table>"

    cuerpo_html = f"""
    <div style="font-family: Arial, sans-serif; font-size: 15px; color: #333;">
        <p>Hola Diego,</p>
        <p>Buenos días.</p>
        <p>Te informamos que los siguientes correos no se pudieron asignar en <b>Talana</b> ya que ya existe alguien que tiene ese correo en nuestra Base de Datos:</p>
        <p>Por lo que no se pueden asignar a personas.</p>
        {tabla_html}
        <p> Que tengas un buen día.</p>
        <br>
        <p style="font-size: 13px; color: #666; font-style: italic;">
            Este mensaje es automático. Favor no responder.
        </p>
    </div>
    """

    # Crear mensaje MIME (HTML)
    message = MIMEText(cuerpo_html, "html", _charset="utf-8")
    message["to"] = EMAIL_TO
    message["from"] = EMAIL_FROM
    message["subject"] = "Actualización de correos en Talana"

    if EMAIL_CC:
        message["Cc"] = ", ".join(EMAIL_CC)

    raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode()

    # ==============================
    # 🔐 Leer y decodificar secreto
    # ==============================
    raw_secret = os.getenv("GMAIL_SA_TOKEN_JSON")
    if not raw_secret:
        logger.error("❌ No se encontró el secreto GMAIL_SA_TOKEN_JSON en variables de entorno.")
        return

    try:
        secret = json.loads(raw_secret)
        client_email = secret["email"]
        private_key = secret["token"]
    except Exception as e:
        logger.error(f"💥 Error leyendo el secreto GMAIL_SA_TOKEN_JSON: {e}")
        return

    # Crear credenciales de servicio impersonando al remitente
    try:
        sa_info = {
            "type": "service_account",
            "client_email": client_email,
            "private_key": private_key,
            "token_uri": "https://oauth2.googleapis.com/token",
        }
        creds = service_account.Credentials.from_service_account_info(
            sa_info,
            scopes=["https://www.googleapis.com/auth/gmail.send"],
            subject=EMAIL_FROM  # impersona al remitente
        )
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    except Exception as e:
        logger.error(f"💥 Error inicializando Gmail API con el secreto: {e}")
        return

    # ==============================
    # ✉️ Enviar correo
    # ==============================
    try:
        service.users().messages().send(userId="me", body={"raw": raw_message}).execute()
        logger.info(f"✅ Correo HTML enviado correctamente (desde {EMAIL_FROM} → {EMAIL_TO}).")
    except Exception as e:
        logger.error(f"💥 Error enviando correo: {e}")


def get_engine():
    """
    Devuelve una conexión SQLAlchemy a la base de datos de Cloud SQL.
    """
    db_url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
    return create_engine(db_url, pool_pre_ping=True)


def obtener_personas_bigquery():
    """
    Consulta BigQuery y obtiene la tabla configurada en BQ_TABLE.
    Retorna una lista de personas con sus correos y datos asociados.
    """
    client = bigquery.Client()
    query = f"""
        SELECT correo_cydocs, correo_talana, nombre, rut
        FROM `{BQ_TABLE}` 
    """
    query_job = client.query(query)
    results = query_job.result()
    personas = [dict(row) for row in results]
    logger.info(f"🔎 {len(personas)} filas obtenidas desde BigQuery.")
    return personas


def planificar_actualizaciones(rows):
    """
    Recibe una lista de dicts con claves: correo_cydocs, correo_talana, nombre, rut.
    Retorna una lista de cambios planificados para actualizar correos.
    """
    cambios = []

    for r in rows:
        correo_cy = (r.get("correo_cydocs") or "").strip().lower()
        correo_ta = (r.get("correo_talana") or "").strip().lower()
        rut = (r.get("rut") or "").strip()
        nombre = (r.get("nombre") or "").strip()
     
        cambios.append({
            "tipo": "PATCH_EMAIL_SET",
            "rut": rut,
            "nombre": nombre,
            "email_actual": correo_ta,
            "nuevo_email": correo_cy,
            "detalle": "Procesando."
        })

    return cambios


def patch_persona_talana(persona_id, body):
    """
    Envía un PATCH al endpoint de Talana para actualizar parcialmente una persona.
    - persona_id: ID de la persona (desde la tabla talana.personas)
    - body: dict con los campos a actualizar (por ejemplo {"email": "nuevo@cyd.cl"}).
    Retorna una tupla (ok, respuesta).
    """

    # Extraer token (soporta secreto JSON o texto plano)
    try:
        token = json.loads(RAW_SECRET).get("token") if RAW_SECRET and RAW_SECRET.strip().startswith("{") else RAW_SECRET
    except Exception:
        token = RAW_SECRET

    if not token:
        logger.error("❌ No se encontró un token válido en TALANA_CONFIG.")
        return False, "Token ausente o inválido"

    url = f"{BASE_URL}/persona/{persona_id}/"
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "Authorization": f"Token {token}"
    }

    try:
        response = requests.patch(url, headers=headers, json=body, timeout=30)
        if response.status_code == 200 or response.status_code == 201:
            return True, response.json()
        else:
            logger.warning(f"⚠️ PATCH falló en persona_id={persona_id} - Status: {response.status_code} - Respuesta: {response.text}")
            return False, response.text
    except requests.RequestException as e:
        logger.exception(f"💥 Error al conectar con Talana para persona_id={persona_id}: {str(e)}")
        return False, str(e)

def registrar_ejecucion_ipt(proceso_id=1, log_text=None):
    """
    Inserta un nuevo registro en ipt.ejecuciones para dejar trazabilidad del proceso.
    Retorna el ID de la ejecución creada.
    """
    engine = get_engine()
    try:
        with engine.connect() as conn:
            result = conn.execute(
                text("""
                    INSERT INTO ipt.ejecuciones (proceso_id, estado, log)
                    VALUES (:proceso_id, :estado, :log)
                    RETURNING id
                """),
                {
                    "proceso_id": proceso_id,
                    "log": log_text or "Inicio de ejecución IPT"
                }
            )
            ejecucion_id = result.scalar()
            conn.commit()
            logger.info(f"🧾 Nueva ejecución IPT registrada | ID={ejecucion_id}, proceso_id={proceso_id}")
            return ejecucion_id
    except Exception as e:
        logger.error(f"💥 Error registrando ejecución IPT: {e}")
        return None


def registrar_cambio_ipt(ejecucion_id, rut, nombre, email_anterior, email_nuevo, resultado):
    """
    Inserta un registro en ipt.cambios para dejar trazabilidad de cada intento de actualización.
    """
    if not ejecucion_id:
        logger.warning(f"⚠️ No se registró el cambio para RUT={rut} porque no hay ejecución asociada.")
        return

    engine = get_engine()
    try:
        with engine.connect() as conn:
            conn.execute(
                text("""
                    INSERT INTO ipt.cambios (ejecucion_id, rut, nombre, email_anterior, email_nuevo, resultado)
                    VALUES (:ejecucion_id, :rut, :nombre, :email_anterior, :email_nuevo, :resultado)
                """),
                {
                    "ejecucion_id": ejecucion_id,
                    "rut": rut,
                    "nombre": nombre,
                    "email_anterior": email_anterior,
                    "email_nuevo": email_nuevo,
                    "resultado": resultado
                }
            )
            conn.commit()
            logger.info(f"🧩 Cambio registrado en ipt.cambios | RUT={rut} | Resultado={resultado}")
    except Exception as e:
        logger.error(f"💥 Error registrando cambio IPT (RUT={rut}): {e}")


def ejecutar_proceso_correos():
    """
    Proceso principal: actualiza correos usando datos reales desde BigQuery.
    Realiza validaciones, actualizaciones y notificaciones por correo si hay conflictos.
    También registra trazabilidad en ipt.ejecuciones y ipt.cambios.
    """
    ejecucion_id = registrar_ejecucion_ipt(proceso_id=1, log_text="Inicio del proceso de actualización de correos")

    personas = obtener_personas_bigquery()
    if not personas:
        logger.warning("⚠️ No se obtuvieron filas desde BigQuery.")
        return

    cambios = planificar_actualizaciones(personas)

    if not cambios:
        logger.info("✅ No hay cambios planificados.")
        return

    logger.info(f"Cambios planificados: {len(cambios)}")
    engine = get_engine()

    for indice_cambio, cambio in enumerate(cambios, start=1):
        rut = cambio["rut"]  # rut persona que se va a actualizar
        correo_talana = cambio["email_actual"]  # correo que tenía antes
        nombre = cambio["nombre"]
        nuevo_email = cambio["nuevo_email"]  # nuevo email que se va a asignar
        tipo = cambio["tipo"]

        logger.info(
            f"🔄 Procesando cambio {indice_cambio}/{len(cambios)}: RUT={rut} | Nombre={nombre} | Nuevo email={nuevo_email} | Detalle: {cambio.get('detalle')}"
        )

        # 1️⃣ Buscar ID de la persona actual
        with engine.connect() as conn:
            result = conn.execute(
                text("SELECT id, rut, nombre, apellido_paterno, apellido_materno FROM talana.personas WHERE rut = :rut"),
                {"rut": rut}
            ).fetchone()

        if not result:
            logger.warning(f"⚠️ No se encontró persona con RUT {rut} en base de datos.")
            registrar_cambio_ipt(ejecucion_id, rut, nombre, correo_talana, nuevo_email, "ERROR")
            continue

        # Persona actual a actualizar  
        persona_id, persona_rut, nombre, apellido_paterno, apellido_materno = result
        logger.info(f"🔗 Persona con RUT {rut} encontrada en BD | ID={persona_id}")

        # 🧩 Buscar si el correo ya está asignado a otra persona
        with engine.connect() as conn:
            persona_vieja = conn.execute(
                text("""
                    SELECT id, rut, nombre, email
                    FROM talana.personas
                    WHERE email IS NOT NULL
                      AND LOWER(email) = LOWER(:email)
                      AND rut != :rut_actual
                """),
                {
                    "email": nuevo_email,
                    "rut_actual": persona_rut
                }
            ).fetchone()

        # 🚨 Si ya existe alguien con el correo -> solo informar a TI (no modificar nada)
        if persona_vieja:
            antigua_id, antigua_rut, antigua_nombre, antiguo_email = persona_vieja
            logger.warning(
                f"⚠️ Posible reasignación detectada: "
                f"Correo {nuevo_email} pertenece a {antigua_rut} ({antigua_nombre}). "
                f"Se omitirá la actualización y se notificará a TI."
            )

            # Guardamos el caso en una lista para el reporte a TI
            if "alertas_ti" not in locals():
                alertas_ti = []
            alertas_ti.append({
                "rut_conflictivo": antigua_rut,
                "nombre_conflictivo": antigua_nombre,
                "apellido_paterno": apellido_paterno,
                "apellido_materno": apellido_materno,
                "correo_conflictivo": antiguo_email,
                "rut_candidato": persona_rut,
                "nombre_candidato": nombre,
                "nuevo_email": nuevo_email
            })
            registrar_cambio_ipt(ejecucion_id, rut, nombre, correo_talana, nuevo_email, "CONFLICTO")
            continue  # no hacer patch ni update

        else:
            logger.info("✅ No hay conflicto de correo. Se procede a actualizar normalmente.")

        # PATCH persona nueva o sin conflicto
        body = {
            "rut": rut,
            "nombre": nombre,
            "apellidoPaterno": apellido_paterno,
            "apellidoMaterno": apellido_materno,
            "email": nuevo_email,
            "username": nuevo_email,
            "detalles": [{}]
        }

        ok, resp = patch_persona_talana(persona_id, body)
        if ok:
            logger.info(f"✅ PATCH exitoso para {rut} ({nombre})")

            # Actualización local en BD (correo nuevo aplicado)
            try:
                with engine.connect() as conn:
                    conn.execute(
                        text("""
                            UPDATE talana.personas
                            SET email = :nuevo_email, fecha_consultado = NOW()
                            WHERE id = :persona_id
                        """),
                        {"nuevo_email": nuevo_email, "persona_id": persona_id}
                    )
                    conn.commit()
                logger.info(f"💾 BD local actualizada: correo {nuevo_email} asignado a RUT={rut}")
                registrar_cambio_ipt(ejecucion_id, rut, nombre, correo_talana, nuevo_email, "OK")
            except Exception as e:
                logger.error(f"⚠️ Error actualizando BD local para RUT={rut}: {e}")
                registrar_cambio_ipt(ejecucion_id, rut, nombre, correo_talana, nuevo_email, "ERROR")
        else:
            logger.warning(f"⚠️ PATCH fallido para {rut}: {resp}")
            registrar_cambio_ipt(ejecucion_id, rut, nombre, correo_talana, nuevo_email, "ERROR")

    # 📨 Enviar correo al Jefe de TI si hubo conflictos
    if "alertas_ti" in locals() and alertas_ti:
        logger.info(f"📬 Se detectaron {len(alertas_ti)} posibles reasignaciones. Enviando correo al Jefe de TI...")
        enviar_reporte_ti(alertas_ti)
    else:
        logger.info("📭 No hubo conflictos de correo que reportar a TI.")

    logger.info("🏁 Proceso de actualizaciones completado.")
