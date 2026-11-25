from fastapi import FastAPI, Depends, BackgroundTasks, File, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response, StreamingResponse, FileResponse
from typing import List, Dict
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import or_, text
from contextlib import asynccontextmanager
from datetime import datetime
import os
import re
import unicodedata
import base64
import uuid
import hashlib
import secrets
import pandas as pd
import io
import smtplib
from email.message import EmailMessage

import models
import schemas
from database import engine, get_db, SessionLocal
import pdf_generator

os.makedirs("uploads/fotos", exist_ok=True)
os.makedirs("uploads/firmas", exist_ok=True)
os.makedirs("uploads/pdfs", exist_ok=True)

# --- Configuración de Correo BAMOCOL (cPanel) ---
SMTP_SERVER = "blanco.dongee.com"
SMTP_PORT = 465
EMAIL_SENDER = "Notificaciones@bamocol.com"
EMAIL_PASSWORD = "Bamocolnotificaciones"

# --- 2 CORREOS ESTRICTAMENTE FIJOS DE LA EMPRESA ---
CORREO_AUX_OPERATIVO = "aux.operaciones.cali@bamocol.com"
CORREO_CARTERA = "cartera@bamocol.com"

BASE_CONSECUTIVOS_CO = {
    "001": 139574,
    "002": 1,
    "005": 1,
    "006": 1
}


class ActualizarObrasClienteRequest(BaseModel):
    direcciones_por_pedido: Dict[str, str]


class ReprogramarSalidaRequest(BaseModel):
    fecha_salida_ruta: str


def normalizar_co(valor) -> str:
    if not valor:
        return "001"
    limpio = str(valor).strip().split(".")[0]
    limpio = re.sub(r'[^0-9]', '', limpio)
    if not limpio:
        return "001"
    return limpio.zfill(3)


def normalizar_placa(valor) -> str:
    if not valor:
        return ""
    limpio = str(valor).strip().upper()
    if limpio == "NAN":
        return ""
    limpio = re.sub(r'[^A-Z0-9]', '', limpio)
    m = re.search(r'([A-Z]{3}[0-9]{2}[0-9A-Z])$', limpio)
    return m.group(1) if m else limpio


def normalizar_formato_rm(valor_rm) -> str:
    if not valor_rm:
        return ""
    limpio = str(valor_rm).strip().upper().split(".")[0]
    if not limpio or limpio == "NAN":
        return ""
    m = re.search(r'(\d+)$', limpio)
    if m:
        return f"RM-{int(m.group(1)):08d}"
    if not limpio.startswith("RM-"):
        return f"RM-{limpio}"
    return limpio


def extraer_numero_rm(texto_rm: str) -> int:
    if not texto_rm:
        return 0
    m = re.search(r'(\d+)$', str(texto_rm).strip())
    return int(m.group(1)) if m else 0


def limpiar_celular(valor) -> str:
    if valor is None:
        return ""
    texto = str(valor).strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    if texto.upper() in ["NAN", "NONE", ""]:
        return ""
    return texto


def limpiar_direccion_real(valor: str) -> str:
    """Garantiza que textos de Kits o placeholders nunca se traten como una dirección física."""
    if not valor:
        return ""
    txt = str(valor).strip()
    upper = txt.upper()
    if (
        txt in ["Sin dirección", "En Campo", ""]
        or "INSUMOS:" in upper
        or "KIT(S)" in upper
        or "PAPEL +" in upper
        or "SOLO ASEO" in upper
    ):
        return ""
    return txt


def extraer_entero_seguro(fila, columnas_posibles, por_defecto=1) -> int:
    for col in columnas_posibles:
        if col in fila:
            val = str(fila.get(col, "")).strip()
            m = re.search(r'(\d+(\.\d+)?)', val)
            if m:
                n = int(float(m.group(1)))
                if n > 0:
                    return n
    return por_defecto


def obtener_columna_flexible(fila, nombres_posibles: List[str], default: str = "") -> str:
    mapa_columnas = {str(k).strip().lower().rstrip('.'): k for k in fila.index}
    for nombre in nombres_posibles:
        clave = nombre.strip().lower().rstrip('.')
        if clave in mapa_columnas:
            val = str(fila[mapa_columnas[clave]]).strip()
            if val.upper() != "NAN":
                return val
    return default


def calcular_siguiente_rm_por_co(db: Session, co: str):
    co_norm = normalizar_co(co)
    ordenes_co = db.query(models.Orden.numero_rm).filter(models.Orden.centro_operacion == co_norm).all()
    max_num = 0
    ultimo_rm_str = None

    for (num_rm,) in ordenes_co:
        n = extraer_numero_rm(num_rm)
        if n > max_num:
            max_num = n
            ultimo_rm_str = num_rm

    if max_num == 0:
        sig_num = BASE_CONSECUTIVOS_CO.get(co_norm, 1)
    else:
        sig_num = max_num + 1

    return {
        "centro_operacion": co_norm,
        "ultimo_rm": ultimo_rm_str,
        "ultimo_numero": max_num,
        "siguiente_numero": sig_num,
        "siguiente_rm": f"RM-{sig_num:08d}"
    }


def cifrar_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def extraer_correos_validos(texto_correos: str) -> List[str]:
    if not texto_correos:
        return []
    encontrados = re.findall(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', str(texto_correos))
    limpios = []
    for c in encontrados:
        c_clean = c.strip().rstrip('.')
        if "@" in c_clean and "pendiente@" not in c_clean.lower() and c_clean not in limpios:
            limpios.append(c_clean)
    return limpios


def normalizar_palabras_nombre(texto: str) -> set:
    if not texto:
        return set()
    sin_tildes = ''.join(
        c for c in unicodedata.normalize('NFKD', str(texto))
        if not unicodedata.combining(c)
    )
    palabras = re.findall(r'[a-zA-Z]{3,}', sin_tildes.lower())
    return set(palabras)


def buscar_correo_comercial_inteligente(nombre_vendedor_siesa: str, usuarios_lista, db: Session = None) -> str:
    if not nombre_vendedor_siesa or "BAMOCOL" in nombre_vendedor_siesa.upper():
        return ""

    palabras_siesa = normalizar_palabras_nombre(nombre_vendedor_siesa)
    if not palabras_siesa:
        return ""

    for u in usuarios_lista:
        if u.username == "admin":
            continue
        palabras_usuario = normalizar_palabras_nombre(u.nombre_completo)
        if not palabras_usuario:
            continue
        coincidencias = palabras_siesa.intersection(palabras_usuario)
        if coincidencias == palabras_usuario or len(coincidencias) >= 2:
            return u.correo

    if db is not None:
        otro_cli = db.query(models.Cliente).filter(
            models.Cliente.nombre_comercial.ilike(nombre_vendedor_siesa.strip()),
            models.Cliente.correo_comercial != ""
        ).first()
        if otro_cli and otro_cli.correo_comercial:
            return otro_cli.correo_comercial

    return ""


def enviar_correo_generico(destinatarios: List[str], asunto: str, cuerpo: str, ruta_pdf: str = None):
    correos_expandidos = []
    for item in destinatarios:
        for correo_valido in extraer_correos_validos(item):
            if correo_valido not in correos_expandidos:
                correos_expandidos.append(correo_valido)

    if not correos_expandidos:
        return

    try:
        msg = EmailMessage()
        asunto_limpio = " ".join(asunto.splitlines()).strip()
        msg["Subject"] = asunto_limpio
        msg["From"] = EMAIL_SENDER
        msg["To"] = ", ".join(correos_expandidos)
        msg.set_content(cuerpo)

        if ruta_pdf and os.path.exists(ruta_pdf):
            with open(ruta_pdf, 'rb') as f:
                pdf_data = f.read()
            msg.add_attachment(
                pdf_data,
                maintype='application',
                subtype='pdf',
                filename=os.path.basename(ruta_pdf)
            )

        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.send_message(msg)
        print(f"[OK] Correo '{asunto_limpio}' enviado a: {correos_expandidos}")
    except Exception as e:
        print(f"[ERROR] Falló envío de correo '{asunto}': {e}")


def enviar_correo_pdf_background(ruta_pdf: str, numero_rm: str, cliente_nombre: str, fecha_str: str, destinatarios: List[str]):
    asunto = f"BAMOCOL - Soporte Remisión Digital {numero_rm} - {cliente_nombre.upper()}"
    cuerpo = f"""Cordial saludo,

Adjuntamos el soporte digital en formato PDF para la remisión {numero_rm} del cliente {cliente_nombre}, cerrada el {fecha_str}.

Este documento incluye el registro de actividades, insumos entregados, cuadrilla operativa (conductores y auxiliares), firma de conformidad y evidencia fotográfica georreferenciada.

Atentamente,
Dirección de Operaciones BAMOCOL S.A.
www.bamocol.com"""
    enviar_correo_generico(destinatarios, asunto, cuerpo, ruta_pdf)


def guardar_archivo_base64(datos_base64: str, carpeta: str, extension: str = "jpg") -> str:
    if not datos_base64:
        return None
    if "," in datos_base64:
        datos_base64 = datos_base64.split(",")[1]
    nombre_archivo = f"{uuid.uuid4().hex}.{extension}"
    ruta_relativa = os.path.join(carpeta, nombre_archivo).replace("\\", "/")
    with open(ruta_relativa, "wb") as fh:
        fh.write(base64.b64decode(datos_base64))
    return ruta_relativa


@asynccontextmanager
async def lifespan(app: FastAPI):
    models.Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        migraciones = [
            "ALTER TABLE ordenes ADD COLUMN centro_operacion VARCHAR DEFAULT '001'",
            "ALTER TABLE ordenes ADD COLUMN conductores VARCHAR DEFAULT ''",
            "ALTER TABLE ordenes ADD COLUMN auxiliares VARCHAR DEFAULT ''",
            "ALTER TABLE ordenes ADD COLUMN kits_programados INTEGER DEFAULT 1",
            "ALTER TABLE remisiones ADD COLUMN centro_operacion VARCHAR DEFAULT '001'",
            "ALTER TABLE remisiones ADD COLUMN conductores VARCHAR DEFAULT ''",
            "ALTER TABLE remisiones ADD COLUMN auxiliares VARCHAR DEFAULT ''",
            "ALTER TABLE remisiones ADD COLUMN kits_entregados INTEGER DEFAULT 0",
            "ALTER TABLE remisiones ADD COLUMN papel_gastado INTEGER DEFAULT 0",
            "ALTER TABLE remisiones ADD COLUMN quimico_gastado INTEGER DEFAULT 0"
        ]
        for sql in migraciones:
            try:
                db.execute(text(sql))
                db.commit()
            except Exception:
                db.rollback()

        admin_existe = db.query(models.Usuario).first()
        if not admin_existe:
            admin_inicial = models.Usuario(
                username="admin",
                nombre_completo="Administrador General BAMOCOL",
                correo="sistemas@bamocol.com",
                password_hash=cifrar_password("bamocol2026"),
                rol="ADMIN",
                activo=True
            )
            db.add(admin_inicial)
            db.commit()

        usuarios_actuales = db.query(models.Usuario).all()
        for cli in db.query(models.Cliente).all():
            if cli.nombre_comercial and not cli.correo_comercial:
                correo_det = buscar_correo_comercial_inteligente(cli.nombre_comercial, usuarios_actuales, db)
                if correo_det:
                    cli.correo_comercial = correo_det

        # Normalizar placas existentes y limpiar textos de kits en remisiones.sitio
        for o in db.query(models.Orden).all():
            if o.vehiculo_placa:
                o.vehiculo_placa = normalizar_placa(o.vehiculo_placa)
        for r in db.query(models.Remision).all():
            if r.vehiculo_placa:
                r.vehiculo_placa = normalizar_placa(r.vehiculo_placa)
            if r.sitio and ("INSUMOS:" in r.sitio.upper() or "KIT(S)" in r.sitio.upper() or r.sitio == "En Campo"):
                r.sitio = ""
        for v in db.query(models.Vehiculo).all():
            if v.placa:
                v.placa = normalizar_placa(v.placa)
        db.commit()
    finally:
        db.close()
    yield


app = FastAPI(title="BAMOCOL - API Backend v2.7", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")


@app.get("/favicon.ico", include_in_schema=False)
async def ignorar_favicon():
    return Response(status_code=204)


# ==================== AUTENTICACIÓN, ROLES Y RECUPERACIÓN ====================

@app.post("/api/auth/login", response_model=schemas.UsuarioResponse)
def iniciar_sesion(credenciales: schemas.LoginRequest, db: Session = Depends(get_db)):
    ident = credenciales.identificador.strip().lower()
    hash_ingresado = cifrar_password(credenciales.password.strip())

    usuario = db.query(models.Usuario).filter(
        or_(
            models.Usuario.username.ilike(ident),
            models.Usuario.correo.ilike(ident)
        )
    ).first()

    if not usuario or usuario.password_hash != hash_ingresado:
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos.")

    if not usuario.activo:
        raise HTTPException(status_code=403, detail="Este usuario se encuentra desactivado.")

    return usuario


@app.post("/api/auth/recuperar")
def recuperar_usuario_y_clave(req: schemas.RecuperarRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    correo_limpio = req.correo.strip().lower()
    usuario = db.query(models.Usuario).filter(models.Usuario.correo.ilike(correo_limpio)).first()

    if not usuario:
        raise HTTPException(status_code=404, detail="No existe ningún usuario registrado con ese correo electrónico.")

    clave_temporal = f"Bamocol{secrets.randbelow(9000) + 1000}*"
    usuario.password_hash = cifrar_password(clave_temporal)
    db.commit()

    asunto = "BAMOCOL - Recuperación de Usuario y Contraseña"
    cuerpo = f"""Hola {usuario.nombre_completo},

Has solicitado recordar tu usuario y restablecer tu contraseña para el Panel Administrativo de Remisión Digital BAMOCOL.

Tus datos de acceso son:
- Nombre de Usuario: {usuario.username}
- Rol Asignado: {usuario.rol}
- Nueva Contraseña Temporal: {clave_temporal}

Te recomendamos cambiar esta contraseña desde la pestaña 'Mi Cuenta' una vez ingreses al sistema.

Atentamente,
Área de Sistemas - BAMOCOL S.A."""

    background_tasks.add_task(enviar_correo_generico, [usuario.correo], asunto, cuerpo, None)
    return {"mensaje": f"Se enviaron tu usuario ({usuario.username}) y una clave temporal al correo {usuario.correo}."}


@app.put("/api/usuarios/{usuario_id}/cambiar_password")
def cambiar_mi_password(usuario_id: int, req: schemas.CambiarPasswordRequest, db: Session = Depends(get_db)):
    u = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if u.password_hash != cifrar_password(req.password_actual.strip()):
        raise HTTPException(status_code=400, detail="La contraseña actual no es correcta.")

    u.password_hash = cifrar_password(req.password_nueva.strip())
    db.commit()
    return {"mensaje": "Contraseña actualizada exitosamente."}


@app.get("/api/usuarios", response_model=List[schemas.UsuarioResponse])
def listar_usuarios(db: Session = Depends(get_db)):
    return db.query(models.Usuario).order_by(models.Usuario.id.asc()).all()


@app.post("/api/usuarios", response_model=schemas.UsuarioResponse)
def crear_usuario(nuevo: schemas.UsuarioCreate, db: Session = Depends(get_db)):
    existe = db.query(models.Usuario).filter(
        or_(
            models.Usuario.username.ilike(nuevo.username.strip()),
            models.Usuario.correo.ilike(nuevo.correo.strip())
        )
    ).first()
    if existe:
        raise HTTPException(status_code=400, detail="El nombre de usuario o el correo ya están registrados.")

    u = models.Usuario(
        username=nuevo.username.strip().lower(),
        nombre_completo=nuevo.nombre_completo.strip(),
        correo=nuevo.correo.strip().lower(),
        password_hash=cifrar_password(nuevo.password.strip()),
        rol=nuevo.rol,
        activo=True
    )
    db.add(u)
    db.commit()
    db.refresh(u)

    usuarios_todos = db.query(models.Usuario).all()
    for cli in db.query(models.Cliente).all():
        if cli.nombre_comercial and not cli.correo_comercial:
            correo_det = buscar_correo_comercial_inteligente(cli.nombre_comercial, usuarios_todos, db)
            if correo_det:
                cli.correo_comercial = correo_det
    db.commit()

    return u


@app.delete("/api/usuarios/{usuario_id}")
def eliminar_usuario(usuario_id: int, db: Session = Depends(get_db)):
    u = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if u.username == "admin":
        raise HTTPException(status_code=400, detail="No se puede eliminar la cuenta principal admin.")
    db.delete(u)
    db.commit()
    return {"mensaje": "Usuario eliminado correctamente."}

@app.put("/api/usuarios/{usuario_id}", response_model=schemas.UsuarioResponse)
def actualizar_usuario(usuario_id: int, datos: dict, db: Session = Depends(get_db)):
    u = db.query(models.Usuario).filter(models.Usuario.id == usuario_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    nuevo_username = (datos.get("username") or u.username).strip().lower()
    nuevo_correo = (datos.get("correo") or u.correo).strip().lower()
    nuevo_nombre = (datos.get("nombre_completo") or u.nombre_completo).strip()
    nuevo_rol = (datos.get("rol") or u.rol).strip().upper()
    nueva_pass = (datos.get("password") or "").strip()

    # Verificar que el username o correo no estén ocupados por otro ID distinto
    duplicado = db.query(models.Usuario).filter(
        models.Usuario.id != usuario_id,
        or_(
            models.Usuario.username.ilike(nuevo_username),
            models.Usuario.correo.ilike(nuevo_correo)
        )
    ).first()
    if duplicado:
        raise HTTPException(status_code=400, detail="Ese nombre de usuario o correo ya pertenece a otra cuenta.")

    if u.username == "admin" and nuevo_rol != "ADMIN":
        raise HTTPException(status_code=400, detail="La cuenta principal @admin debe conservar siempre el rol ADMIN.")

    u.username = nuevo_username if u.username != "admin" else "admin"
    u.nombre_completo = nuevo_nombre
    u.correo = nuevo_correo
    u.rol = nuevo_rol
    if nueva_pass:
        u.password_hash = cifrar_password(nueva_pass)

    db.commit()
    db.refresh(u)

    # Re-vincular automáticamente clientes cuyo comercial coincida con este usuario actualizado
    usuarios_todos = db.query(models.Usuario).all()
    for cli in db.query(models.Cliente).all():
        if cli.nombre_comercial:
            correo_det = buscar_correo_comercial_inteligente(cli.nombre_comercial, usuarios_todos, db)
            if correo_det:
                cli.correo_comercial = correo_det
    db.commit()

    return u


@app.put("/api/vehiculos/{placa_original}", response_model=schemas.VehiculoResponse)
def actualizar_vehiculo(placa_original: str, datos: dict, db: Session = Depends(get_db)):
    placa_busq = normalizar_placa(placa_original)
    veh = db.query(models.Vehiculo).filter(models.Vehiculo.placa == placa_busq).first()
    if not veh:
        raise HTTPException(status_code=404, detail="Vehículo no encontrado.")

    nueva_placa = normalizar_placa(datos.get("placa") or veh.placa)
    if not nueva_placa:
        raise HTTPException(status_code=400, detail="La placa no puede estar vacía.")

    if nueva_placa != placa_busq:
        existe_otra = db.query(models.Vehiculo).filter(models.Vehiculo.placa == nueva_placa).first()
        if existe_otra:
            raise HTTPException(status_code=400, detail=f"La placa {nueva_placa} ya está registrada en otro vehículo.")
        # Actualizar órdenes pendientes que tuvieran la placa anterior
        ordenes_placa = db.query(models.Orden).filter(models.Orden.vehiculo_placa == placa_busq).all()
        for o in ordenes_placa:
            o.vehiculo_placa = nueva_placa
        veh.placa = nueva_placa

    veh.sucursal = (datos.get("sucursal") or veh.sucursal or "CALI").strip()
    veh.marca = (datos.get("marca") or "").strip()
    veh.linea_vehiculo = (datos.get("linea_vehiculo") or "").strip()
    veh.tipo = (datos.get("tipo") or "Bañero").strip()
    veh.capacidad_desechos_m3 = float(datos.get("capacidad_desechos_m3") or 0)
    veh.capacidad_agua_m3 = float(datos.get("capacidad_agua_m3") or 0)
    veh.estado = (datos.get("estado") or veh.estado or "Activo").strip()

    db.commit()
    db.refresh(veh)
    return veh


@app.get("/api/admin/backup_db")
def descargar_backup_base_datos():
    """Permite al Administrador descargar una copia de seguridad inmediata de bamocol_orm.db."""
    ruta_db = "bamocol_orm.db"
    if not os.path.exists(ruta_db):
        raise HTTPException(status_code=404, detail="No se encontró el archivo de base de datos.")
    fecha_hoy = datetime.now().strftime("%Y-%m-%d_%H%M")
    return FileResponse(
        ruta_db,
        media_type="application/octet-stream",
        filename=f"Backup_BAMOCOL_{fecha_hoy}.db"
    )

@app.get("/api/admin/backup_pdfs")
def descargar_backup_pdfs_por_mes(mes: str = "", db: Session = Depends(get_db)):
    import zipfile
    import shutil

    mes_limpio = mes.strip() if mes and mes.strip() else datetime.now().strftime("%Y-%m")
    if not re.match(r"^\d{4}-\d{2}$", mes_limpio):
        raise HTTPException(status_code=400, detail="Formato de mes inválido. Use YYYY-MM.")

    carpeta_mes = os.path.join("uploads", "pdfs", mes_limpio)
    os.makedirs(carpeta_mes, exist_ok=True)

    remisiones_todas = db.query(models.Remision).all()
    archivos_para_zip = []

    for r in remisiones_todas:
        if not r.hora_final or not r.pdf_url:
            continue
        if r.hora_final.strftime("%Y-%m") == mes_limpio and os.path.exists(r.pdf_url):
            nombre_pdf = os.path.basename(r.pdf_url)
            ruta_en_mes = os.path.join(carpeta_mes, nombre_pdf)
            if not os.path.exists(ruta_en_mes):
                try:
                    shutil.copy2(r.pdf_url, ruta_en_mes)
                except Exception:
                    pass
            archivos_para_zip.append((r.pdf_url, nombre_pdf))

    if not archivos_para_zip:
        for nombre_f in os.listdir(carpeta_mes):
            if nombre_f.lower().endswith(".pdf"):
                archivos_para_zip.append((os.path.join(carpeta_mes, nombre_f), nombre_f))

    if not archivos_para_zip:
        raise HTTPException(status_code=404, detail=f"No hay archivos PDF registrados en el mes {mes_limpio}.")

    memoria_zip = io.BytesIO()
    agregados = set()
    with zipfile.ZipFile(memoria_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for ruta_origen, nombre_archivo in archivos_para_zip:
            if nombre_archivo not in agregados and os.path.exists(ruta_origen):
                zf.write(ruta_origen, arcname=f"{mes_limpio}/{nombre_archivo}")
                agregados.add(nombre_archivo)

    memoria_zip.seek(0)
    headers = {
        "Content-Disposition": f'attachment; filename="Backup_PDFs_BAMOCOL_{mes_limpio}.zip"'
    }
    return StreamingResponse(memoria_zip, media_type="application/zip", headers=headers)


@app.post("/api/admin/reiniciar_piloto")
def reiniciar_datos_piloto(db: Session = Depends(get_db)):
    try:
        db.query(models.Foto).delete()
        db.query(models.Firma).delete()
        db.query(models.RemisionServicio).delete()
        db.query(models.Remision).delete()
        db.query(models.Orden).delete()
        db.commit()
        return {
            "mensaje": "Tablero de Órdenes y Remisiones reiniciado a cero. Se conservaron todos los Clientes, Vehículos y Usuarios."
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Error al reiniciar datos de prueba: {str(e)}")


# ==================== SINCRONIZACIÓN DE REMISIONES, KITS E INVENTARIO ====================

@app.post("/api/sync/remision_completa")
async def recibir_remision_completa(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    archivos_temporales = []
    try:
        datos = await request.json()
        numero_rm = datos.get("numero_rm")
        cliente = datos.get("cliente", "Sin Cliente")
        vehiculo_placa = normalizar_placa(datos.get("vehiculo_placa") or "LFL553")
        linea_servicio = datos.get("linea_servicio", "Aseo Sanitario")
        hora_final_str = datos.get("hora_final", "")

        if not numero_rm:
            raise HTTPException(status_code=400, detail="Falta el número de RM")

        orden = db.query(models.Orden).filter(
            models.Orden.numero_rm == numero_rm,
            models.Orden.vehiculo_placa == vehiculo_placa
        ).first()
        if not orden:
            orden = db.query(models.Orden).filter(models.Orden.numero_rm == numero_rm).first()

        co_actual = normalizar_co(orden.centro_operacion if orden and orden.centro_operacion else datos.get("centro_operacion", "001"))
        conductores_str = datos.get("conductores", "").strip() or (orden.conductores if orden and orden.conductores else "")
        auxiliares_str = datos.get("auxiliares", "").strip() or (orden.auxiliares if orden and orden.auxiliares else "")

        if orden:
            orden.estado = "Cerrada"
            if orden.linea_servicio:
                linea_servicio = orden.linea_servicio
            if conductores_str:
                orden.conductores = conductores_str
            if auxiliares_str:
                orden.auxiliares = auxiliares_str

        existe = db.query(models.Remision).filter(models.Remision.numero_rm == numero_rm).first()
        if existe:
            db.commit()
            return {"mensaje": "La remisión ya había sido sincronizada previamente."}

        h_final = datetime.now()
        try:
            if hora_final_str:
                h_final = datetime.fromisoformat(hora_final_str)
        except Exception:
            pass

        kits_entregados = 0
        papel_gastado = 0
        quimico_gastado = 0

        nota_operario = datos.get("observaciones", "").strip()
        if linea_servicio == "Aseo Industrial":
            m3 = float(datos.get("m3_succionados", 0) or 0)
            h_sondeo = float(datos.get("horas_sondeo", 0) or 0)
            h_lavado = float(datos.get("horas_lavado", 0) or 0)
            observaciones_txt = f"Aseo Industrial | Succión: {m3} m³ | Sondeo: {h_sondeo} h | Lavado: {h_lavado} h"
            if nota_operario:
                observaciones_txt = f"{observaciones_txt} | Obs: {nota_operario}"
        elif linea_servicio == "Retiro de Baños":
            cant_prog = orden.cantidad_unidades if orden else 1
            unidades_ejecutadas = int(datos.get("unidades_ejecutadas", cant_prog))
            kits_entregados = 0
            papel_gastado = 0
            quimico_gastado = 0
            resumen_insumos = "Insumos: 0 Kits (Retiro de unidades)"
            if nota_operario:
                observaciones_txt = f"Retiro de Baños ({unidades_ejecutadas} retirados) | {nota_operario} | {resumen_insumos}"
            else:
                observaciones_txt = f"Retiro de Baños | {unidades_ejecutadas} Unidad(es) retirada(s) | {resumen_insumos}"
        else:
            cant_prog = orden.cantidad_unidades if orden else 1
            kits_prog = orden.kits_programados if (orden and orden.kits_programados is not None) else cant_prog
            unidades_ejecutadas = int(datos.get("unidades_ejecutadas", cant_prog))

            kits_entregados = max(0, min(unidades_ejecutadas, kits_prog))
            papel_gastado = kits_entregados * 2
            quimico_gastado = kits_entregados * 1

            resumen_insumos = f"Insumos: {kits_entregados} Kit(s) ({papel_gastado} Papel, {quimico_gastado} Químico)"
            prefijo_linea = "Instalación de Baños" if linea_servicio == "Instalación de Baños" else "Aseo Sanitario"
            if nota_operario:
                observaciones_txt = f"{prefijo_linea} | {nota_operario} | {resumen_insumos}"
            else:
                observaciones_txt = f"{prefijo_linea} | {unidades_ejecutadas} Unidad(es) atendida(s) | {resumen_insumos}"

        cliente_db = db.query(models.Cliente).filter(models.Cliente.nombre == cliente).first()
        correo_cli = cliente_db.correo if cliente_db and cliente_db.correo else ""
        correo_com = cliente_db.correo_comercial if cliente_db and cliente_db.correo_comercial else ""

        if not correo_com and cliente_db and cliente_db.nombre_comercial:
            usuarios_sis = db.query(models.Usuario).all()
            correo_com = buscar_correo_comercial_inteligente(cliente_db.nombre_comercial, usuarios_sis, db)
            if correo_com:
                cliente_db.correo_comercial = correo_com

        # Sitio / Obra en el PDF: SOLO usa la dirección física real (o queda vacío "" si no hay dirección)
        direccion_real_pdf = ""
        if orden and orden.direccion:
            direccion_real_pdf = limpiar_direccion_real(orden.direccion)
        if not direccion_real_pdf:
            direccion_real_pdf = limpiar_direccion_real(datos.get("direccion", ""))
        if not direccion_real_pdf and cliente_db and cliente_db.direccion:
            direccion_real_pdf = limpiar_direccion_real(cliente_db.direccion)

        remision_id = datos.get("id", f"{numero_rm}-{uuid.uuid4().hex[:6]}")
        nueva_remision = models.Remision(
            id=remision_id,
            numero_rm=numero_rm,
            centro_operacion=co_actual,
            sucursal=datos.get("sucursal", "CALI"),
            cliente=cliente,
            sitio=direccion_real_pdf,  # Vacío si no se registró dirección; jamás muestra el texto de Kits
            contacto=datos.get("contacto", "Cliente en Campo"),
            vehiculo_placa=vehiculo_placa,
            conductores=conductores_str,
            auxiliares=auxiliares_str,
            hora_inicial=h_final,
            hora_final=h_final,
            observaciones=observaciones_txt,
            estado="Cerrada",
            correo_cliente=correo_cli,
            correo_comercial=correo_com,
            kits_entregados=kits_entregados,
            papel_gastado=papel_gastado,
            quimico_gastado=quimico_gastado
        )
        db.add(nueva_remision)

        if linea_servicio == "Aseo Industrial":
            servicio_ind = models.RemisionServicio(
                servicio_id="ASEO_INDUSTRIAL",
                cantidad=float(datos.get("m3_succionados", 0) or 0),
                horas=float(datos.get("horas_sondeo", 0) or 0) + float(datos.get("horas_lavado", 0) or 0)
            )
            nueva_remision.servicios.append(servicio_ind)

        fotos = datos.get("fotos", [])
        for f in fotos:
            base64_data = f.get("base64_data")
            if base64_data:
                ruta_foto = guardar_archivo_base64(base64_data, "uploads/fotos", "jpg")
                archivos_temporales.append(ruta_foto)
                id_unico_foto = f"{numero_rm}-{f.get('id', 'foto')}-{uuid.uuid4().hex[:6]}"
                foto_db = models.Foto(
                    id=id_unico_foto,
                    tipo=f.get("tipo", "antes"),
                    fecha_hora=h_final,
                    lat=float(f.get("lat", 0.0) or 0.0),
                    lon=float(f.get("lon", 0.0) or 0.0),
                    precision_m=10.0,
                    hash_sha256="sha256-app",
                    url=ruta_foto
                )
                nueva_remision.fotos.append(foto_db)

        firmas = datos.get("firmas", [])
        for firma in firmas:
            base64_data = firma.get("base64_data")
            motivo_sin_firma = firma.get("sin_firma_motivo", "").strip()
            ruta_firma = None

            if base64_data:
                ruta_firma = guardar_archivo_base64(base64_data, "uploads/firmas", "png")
                archivos_temporales.append(ruta_firma)

            if motivo_sin_firma and not ruta_firma:
                nueva_remision.alertas = f"Sin firma en sitio: {motivo_sin_firma}"

            firma_db = models.Firma(
                rol=firma.get("rol", "cliente"),
                nombre=firma.get("nombre", "Cliente en Campo"),
                cargo=firma.get("cargo", "Recibe"),
                cedula=firma.get("cedula", "No registrada"),
                fecha_hora=h_final,
                imagen_url=ruta_firma,
                sin_firma_motivo=motivo_sin_firma if motivo_sin_firma else None
            )
            nueva_remision.firmas.append(firma_db)

        ruta_pdf_generado = pdf_generator.crear_pdf_remision(nueva_remision, linea_servicio)
        nueva_remision.pdf_url = ruta_pdf_generado

        carpeta_mes = os.path.join("uploads", "pdfs", h_final.strftime("%Y-%m"))
        os.makedirs(carpeta_mes, exist_ok=True)
        destino_mes = os.path.join(carpeta_mes, os.path.basename(ruta_pdf_generado))
        if os.path.exists(ruta_pdf_generado) and not os.path.exists(destino_mes):
            import shutil
            shutil.copy2(ruta_pdf_generado, destino_mes)
        

        for ruta_temp in archivos_temporales:
            if ruta_temp and os.path.exists(ruta_temp):
                try:
                    os.remove(ruta_temp)
                except Exception:
                    pass

        db.commit()

        lista_4_correos = [
            correo_cli,
            correo_com,
            CORREO_AUX_OPERATIVO,
            CORREO_CARTERA
        ]
        background_tasks.add_task(
            enviar_correo_pdf_background,
            ruta_pdf_generado,
            numero_rm,
            cliente,
            h_final.strftime('%Y-%m-%d %H:%M'),
            lista_4_correos
        )

        return {"mensaje": "Remisión sincronizada y PDF generado", "pdf_url": ruta_pdf_generado}

    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/remisiones")
def listar_remisiones(db: Session = Depends(get_db)):
    return db.query(models.Remision).order_by(models.Remision.hora_final.desc()).all()


@app.get("/api/inventario/kits_por_vehiculo")
def resumen_kits_por_vehiculo(fecha_desde: str = "", fecha_hasta: str = "", db: Session = Depends(get_db)):
    remisiones = db.query(models.Remision).all()
    ordenes_dict = {o.numero_rm: o for o in db.query(models.Orden).all()}
    resumen = {}

    for r in remisiones:
        fecha_str = r.hora_final.strftime('%Y-%m-%d') if r.hora_final else ""
        if fecha_desde and fecha_str < fecha_desde:
            continue
        if fecha_hasta and fecha_str > fecha_hasta:
            continue

        placa = normalizar_placa(r.vehiculo_placa) or "SIN PLACA"
        orden_orig = ordenes_dict.get(r.numero_rm)
        kits_prog = (orden_orig.kits_programados if (orden_orig and orden_orig.kits_programados is not None) else 0)
        kits_ent = getattr(r, "kits_entregados", 0) or 0
        papel = getattr(r, "papel_gastado", 0) or (kits_ent * 2)
        quimico = getattr(r, "quimico_gastado", 0) or kits_ent

        if placa not in resumen:
            resumen[placa] = {
                "vehiculo_placa": placa,
                "remisiones_atendidas": 0,
                "kits_programados": 0,
                "kits_entregados": 0,
                "kits_sobrantes_en_carro": 0,
                "papel_higienico_unidades": 0,
                "quimico_unidades": 0
            }

        resumen[placa]["remisiones_atendidas"] += 1
        resumen[placa]["kits_programados"] += kits_prog
        resumen[placa]["kits_entregados"] += kits_ent
        resumen[placa]["kits_sobrantes_en_carro"] += max(0, kits_prog - kits_ent)
        resumen[placa]["papel_higienico_unidades"] += papel
        resumen[placa]["quimico_unidades"] += quimico

    return list(resumen.values())


@app.get("/api/inventario/banos_en_servicio")
def inventario_banos_en_servicio(co: str = "", comercial: str = "", db: Session = Depends(get_db)):
    query = db.query(models.Orden).filter(models.Orden.estado != "Anulada")
    if co:
        query = query.filter(models.Orden.centro_operacion == normalizar_co(co))

    ordenes_todas = query.order_by(models.Orden.id.asc()).all()
    clientes_dict = {c.nombre: c for c in db.query(models.Cliente).all()}
    obras_map = {}
    hoy_dt = datetime.now().date()

    for o in ordenes_todas:
        linea = (o.linea_servicio or "Aseo Sanitario").strip()
        if linea == "Aseo Industrial":
            continue

        clave_obra = (o.pedido_documento or "").strip()
        if not clave_obra:
            dir_limpia = limpiar_direccion_real(o.direccion)
            clave_obra = f"OBRA-{o.cliente_nombre}-{dir_limpia or 'PRINCIPAL'}"

        cli_obj = clientes_dict.get(o.cliente_nombre)
        comercial_nombre = (cli_obj.nombre_comercial if cli_obj and cli_obj.nombre_comercial else "Sin asignar").strip()
        telefono_cli = (cli_obj.telefono if cli_obj and cli_obj.telefono else "No registrado").strip()
        dir_cli_default = limpiar_direccion_real(cli_obj.direccion if cli_obj else "")

        if clave_obra not in obras_map:
            obras_map[clave_obra] = {
                "clave_obra": clave_obra,
                "ultima_orden_id": o.id,
                "centro_operacion": o.centro_operacion or "001",
                "pedido_documento": o.pedido_documento or "Manual / Sin PD",
                "cliente_nombre": o.cliente_nombre,
                "telefono": telefono_cli,
                "comercial_asignado": comercial_nombre,
                "direccion": limpiar_direccion_real(o.direccion) or dir_cli_default,
                "banos_activos": 0,
                "fecha_instalacion": o.fecha or "Sin fecha",
                "origen_instalacion": "Instalación directa" if linea == "Instalación de Baños" else "Registro Siesa",
                "ultima_rm": o.numero_rm,
                "ultima_fecha": o.fecha or "Sin fecha",
                "ultimo_movimiento": linea,
                "dias_sin_servicio": 0
            }

        item = obras_map[clave_obra]
        item["ultima_orden_id"] = o.id
        dir_orden_actual = limpiar_direccion_real(o.direccion)
        if dir_orden_actual:
            item["direccion"] = dir_orden_actual

        if linea == "Instalación de Baños" and item["origen_instalacion"] != "Instalación directa" and o.fecha:
            item["fecha_instalacion"] = o.fecha
            item["origen_instalacion"] = "Instalación directa"

        item["ultima_rm"] = o.numero_rm
        if o.fecha:
            item["ultima_fecha"] = o.fecha
        item["ultimo_movimiento"] = linea

        cant = max(0, int(o.cantidad_unidades or 0))
        if linea == "Instalación de Baños":
            item["banos_activos"] += cant
        elif linea == "Retiro de Baños":
            item["banos_activos"] = max(0, item["banos_activos"] - cant)
        else:
            item["banos_activos"] = cant

    lista_obras = []
    comerciales_unicos = set()

    for v in obras_map.values():
        if v["banos_activos"] <= 0:
            continue
        if v["comercial_asignado"] and v["comercial_asignado"] != "Sin asignar":
            comerciales_unicos.add(v["comercial_asignado"])

        if comercial and v["comercial_asignado"].lower() != comercial.strip().lower():
            continue

        try:
            ult_dt = datetime.strptime(v["ultima_fecha"][:10], "%Y-%m-%d").date()
            v["dias_sin_servicio"] = max(0, (hoy_dt - ult_dt).days)
        except Exception:
            v["dias_sin_servicio"] = 0

        lista_obras.append(v)

    lista_obras.sort(key=lambda x: x["banos_activos"], reverse=True)

    total_banos = sum(x["banos_activos"] for x in lista_obras)
    clientes_con_banos = len(set(x["cliente_nombre"] for x in lista_obras))

    return {
        "total_banos_en_servicio": total_banos,
        "total_obras_activas": len(lista_obras),
        "total_clientes_activos": clientes_con_banos,
        "comerciales_disponibles": sorted(list(comerciales_unicos)),
        "detalle_obras": lista_obras
    }


@app.get("/api/inventario/alistamiento_almacen")
def obtener_alistamiento_almacen(fecha: str = "", co: str = "", db: Session = Depends(get_db)):
    query = db.query(models.Orden).filter(models.Orden.estado == "Programada")
    if co:
        query = query.filter(models.Orden.centro_operacion == normalizar_co(co))
    if fecha:
        query = query.filter(models.Orden.fecha == fecha.strip())

    ordenes_pendientes = query.order_by(models.Orden.fecha.asc(), models.Orden.vehiculo_placa.asc()).all()
    agrupado = {}

    for o in ordenes_pendientes:
        linea = (o.linea_servicio or "Aseo Sanitario").strip()
        if linea == "Aseo Industrial":
            continue

        placa_norm = normalizar_placa(o.vehiculo_placa) or "SIN PLACA ASIGNADA"
        fecha_ord = (o.fecha or "Sin fecha").strip()
        clave = f"{fecha_ord}_{placa_norm}"

        if clave not in agrupado:
            agrupado[clave] = {
                "clave": clave,
                "fecha": fecha_ord,
                "vehiculo_placa": placa_norm,
                "centro_operacion": o.centro_operacion or "001",
                "conductores": o.conductores or "",
                "total_remisiones": 0,
                "total_banos_asignados": 0,
                "total_kits_apartar": 0,
                "papel_apartar_rollos": 0,
                "quimico_apartar_unidades": 0,
                "detalle_rms": []
            }

        item = agrupado[clave]
        if o.conductores and not item["conductores"]:
            item["conductores"] = o.conductores

        cant_banos = max(0, int(o.cantidad_unidades or 0))
        kits_ord = o.kits_programados if o.kits_programados is not None else (0 if linea == "Retiro de Baños" else cant_banos)

        item["total_remisiones"] += 1
        item["total_banos_asignados"] += cant_banos
        item["total_kits_apartar"] += kits_ord
        item["papel_apartar_rollos"] += (kits_ord * 2)
        item["quimico_apartar_unidades"] += kits_ord
        item["detalle_rms"].append(f"{o.numero_rm} ({cant_banos}B)")

    lista_resultado = list(agrupado.values())
    lista_resultado.sort(key=lambda x: (x["fecha"], x["vehiculo_placa"]))
    return lista_resultado


@app.get("/api/remisiones/exportar_excel")
def exportar_excel_conciliacion(fecha_desde: str = "", fecha_hasta: str = "", db: Session = Depends(get_db)):
    remisiones = db.query(models.Remision).order_by(models.Remision.hora_final.desc()).all()
    ordenes_dict = {o.numero_rm: o for o in db.query(models.Orden).all()}
    filas = []

    for r in remisiones:
        fecha_cierre_str = r.hora_final.strftime('%Y-%m-%d') if r.hora_final else ""
        if fecha_desde and fecha_cierre_str < fecha_desde:
            continue
        if fecha_hasta and fecha_cierre_str > fecha_hasta:
            continue

        orden_orig = ordenes_dict.get(r.numero_rm)
        pedido_siesa = orden_orig.pedido_documento if orden_orig else ""
        co_str = r.centro_operacion or (orden_orig.centro_operacion if orden_orig else "001")
        linea = orden_orig.linea_servicio if orden_orig else ("Aseo Industrial" if "Industrial" in (r.observaciones or "") else "Aseo Sanitario")
        unidades_prog = orden_orig.cantidad_unidades if orden_orig else 1
        kits_prog = (orden_orig.kits_programados if (orden_orig and orden_orig.kits_programados is not None) else unidades_prog)
        kits_gastados = getattr(r, "kits_entregados", 0) or 0
        papel_gastado = getattr(r, "papel_gastado", 0) or (kits_gastados * 2)
        quimico_gastado = getattr(r, "quimico_gastado", 0) or kits_gastados
        dir_obra = limpiar_direccion_real(r.sitio) or (limpiar_direccion_real(orden_orig.direccion) if orden_orig else "")

        filas.append({
            "C.O.": co_str,
            "N° Remisión (RM)": r.numero_rm,
            "Pedido Siesa": pedido_siesa,
            "Fecha/Hora Cierre": r.hora_final.strftime('%Y-%m-%d %H:%M') if r.hora_final else "",
            "Línea de Servicio": linea,
            "Cliente": r.cliente,
            "Dirección / Obra": dir_obra,
            "Placa Vehículo": normalizar_placa(r.vehiculo_placa),
            "Conductor(es)": r.conductores or "No registrado",
            "Auxiliar(es) Operativo(s)": r.auxiliares or "No registrado",
            "Baños Programados": unidades_prog,
            "Kits Programados": kits_prog,
            "Kits Consumidos Reales": kits_gastados,
            "Papel Higiénico (Rollos)": papel_gastado,
            "Químico (Unidades)": quimico_gastado,
            "Kits Sobrantes en Vehículo": max(0, kits_prog - kits_gastados),
            "Detalle Ejecutado / Novedades": r.observaciones or "",
            "Recibido Por": r.contacto or "",
            "Alerta / Sin Firma": r.alertas or "Con Firma en Sitio",
            "Estado": r.estado,
            "Archivo PDF Backup": r.pdf_url or ""
        })

    df_export = pd.DataFrame(filas)
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_export.to_excel(writer, index=False, sheet_name="Conciliacion_Siesa")
    output.seek(0)

    nombre_descarga = f"Conciliacion_BAMOCOL_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
    headers = {"Content-Disposition": f'attachment; filename="{nombre_descarga}"'}
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers
    )


@app.post("/api/remisiones/{numero_rm}/reenviar_correo")
def reenviar_correo_remision(numero_rm: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    rem = db.query(models.Remision).filter(models.Remision.numero_rm == numero_rm).first()
    if not rem or not rem.pdf_url or not os.path.exists(rem.pdf_url):
        raise HTTPException(status_code=404, detail="No se encontró el archivo PDF en el servidor.")

    cliente_db = db.query(models.Cliente).filter(models.Cliente.nombre == rem.cliente).first()
    correo_cli = cliente_db.correo if cliente_db and cliente_db.correo else (rem.correo_cliente or "")
    correo_com = cliente_db.correo_comercial if cliente_db and cliente_db.correo_comercial else (rem.correo_comercial or "")

    if not correo_com and cliente_db and cliente_db.nombre_comercial:
        usuarios_sis = db.query(models.Usuario).all()
        correo_com = buscar_correo_comercial_inteligente(cliente_db.nombre_comercial, usuarios_sis, db)
        if correo_com:
            cliente_db.correo_comercial = correo_com

    rem.correo_cliente = correo_cli
    rem.correo_comercial = correo_com
    db.commit()

    lista_4_correos = [correo_cli, correo_com, CORREO_AUX_OPERATIVO, CORREO_CARTERA]
    fecha_str = rem.hora_final.strftime('%Y-%m-%d %H:%M') if rem.hora_final else datetime.now().strftime('%Y-%m-%d %H:%M')
    background_tasks.add_task(enviar_correo_pdf_background, rem.pdf_url, rem.numero_rm, rem.cliente, fecha_str, lista_4_correos)

    return {"mensaje": f"Reenviando soporte PDF de {numero_rm} a los 4 destinatarios."}


@app.get("/api/clientes", response_model=list[schemas.ClienteResponse])
def listar_clientes(db: Session = Depends(get_db)):
    return db.query(models.Cliente).order_by(models.Cliente.nombre.asc()).all()


@app.post("/api/clientes", response_model=schemas.ClienteResponse)
def crear_cliente(cliente: schemas.ClienteCreate, db: Session = Depends(get_db)):
    db_cliente = models.Cliente(**cliente.dict())
    try:
        db.add(db_cliente)
        db.commit()
        db.refresh(db_cliente)
        return db_cliente
    except Exception:
        db.rollback()
        raise HTTPException(status_code=400, detail="El cliente o NIT ya está registrado.")


@app.put("/api/clientes/{cliente_id}", response_model=schemas.ClienteResponse)
def actualizar_cliente(cliente_id: int, datos: schemas.ClienteCreate, db: Session = Depends(get_db)):
    cli = db.query(models.Cliente).filter(models.Cliente.id == cliente_id).first()
    if not cli:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    nombre_anterior = cli.nombre
    cli.nombre = datos.nombre.strip()
    cli.nit = datos.nit.strip()
    cli.correo = datos.correo.strip()
    cli.telefono = datos.telefono.strip() if datos.telefono else ""
    cli.direccion = datos.direccion.strip() if datos.direccion else ""
    cli.nombre_comercial = datos.nombre_comercial.strip() if datos.nombre_comercial else ""
    cli.correo_comercial = datos.correo_comercial.strip() if datos.correo_comercial else ""

    if nombre_anterior != cli.nombre:
        ordenes_asociadas = db.query(models.Orden).filter(models.Orden.cliente_nombre == nombre_anterior).all()
        for o in ordenes_asociadas:
            o.cliente_nombre = cli.nombre

    db.commit()
    db.refresh(cli)
    return cli

@app.put("/api/pedidos/direccion")
def actualizar_direccion_por_pedido(datos: dict, db: Session = Depends(get_db)):
    """Actualiza la dirección independiente de un Pedido específico (PD-...) sin afectar las demás obras del mismo cliente."""
    pedido_doc = (datos.get("pedido_documento") or "").strip()
    cliente_nombre = (datos.get("cliente_nombre") or "").strip()
    nueva_dir = (datos.get("direccion") or "").strip()

    if not pedido_doc:
        raise HTTPException(status_code=400, detail="Falta el número de Pedido documento.")

    ordenes_pedido = db.query(models.Orden).filter(
        models.Orden.pedido_documento == pedido_doc,
        models.Orden.cliente_nombre == cliente_nombre
    ).all()

    for o in ordenes_pedido:
        o.direccion = nueva_dir

    db.commit()
    return {"mensaje": f"Dirección de la obra {pedido_doc} actualizada en {len(ordenes_pedido)} remisión(es)."}


@app.put("/api/clientes/{cliente_id}/obras_pedidos")
def actualizar_direcciones_por_pedido_cliente(cliente_id: int, req: ActualizarObrasClienteRequest, db: Session = Depends(get_db)):
    """
    Permite que un cliente Multi-Obra (como CONSORCIO AV CAÑASGORDAS) guarde
    una dirección independiente para cada uno de sus Pedidos Siesa (PD-...).
    """
    cli = db.query(models.Cliente).filter(models.Cliente.id == cliente_id).first()
    if not cli:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    pedidos_actualizados = 0
    for pedido_doc, nueva_dir in req.direcciones_por_pedido.items():
        pedido_limpio = (pedido_doc or "").strip()
        dir_limpia = (nueva_dir or "").strip()
        if not pedido_limpio:
            continue
        ordenes_pedido = db.query(models.Orden).filter(
            models.Orden.cliente_nombre == cli.nombre,
            models.Orden.pedido_documento == pedido_limpio
        ).all()
        for o in ordenes_pedido:
            o.direccion = dir_limpia
        pedidos_actualizados += 1

    db.commit()
    return {"mensaje": f"Se actualizaron las direcciones independientes de {pedidos_actualizados} Pedido(s) / Obra(s) para {cli.nombre}."}


@app.get("/api/vehiculos", response_model=list[schemas.VehiculoResponse])
def listar_vehiculos(db: Session = Depends(get_db)):
    return db.query(models.Vehiculo).order_by(models.Vehiculo.placa.asc()).all()


@app.post("/api/vehiculos", response_model=schemas.VehiculoResponse)
def crear_vehiculo(vehiculo: schemas.VehiculoCreate, db: Session = Depends(get_db)):
    datos_v = vehiculo.dict()
    datos_v["placa"] = normalizar_placa(datos_v.get("placa", ""))
    db_vehiculo = models.Vehiculo(**datos_v)
    try:
        db.add(db_vehiculo)
        db.commit()
        db.refresh(db_vehiculo)
        return db_vehiculo
    except Exception:
        db.rollback()
        raise HTTPException(status_code=400, detail="La placa ya se encuentra registrada.")


@app.get("/api/ordenes", response_model=list[schemas.OrdenResponse])
def listar_ordenes(db: Session = Depends(get_db)):
    return db.query(models.Orden).order_by(models.Orden.id.desc()).all()


@app.get("/api/ordenes/siguiente_rm/{co}")
def obtener_siguiente_rm_co(co: str, db: Session = Depends(get_db)):
    return calcular_siguiente_rm_por_co(db, co)


@app.post("/api/ordenes", response_model=schemas.OrdenResponse)
def crear_orden_manual(orden: schemas.OrdenCreate, db: Session = Depends(get_db)):
    co_norm = normalizar_co(orden.centro_operacion)
    orden.centro_operacion = co_norm

    info_sig = calcular_siguiente_rm_por_co(db, co_norm)

    if orden.numero_rm and orden.numero_rm.strip():
        orden.numero_rm = normalizar_formato_rm(orden.numero_rm)
    else:
        orden.numero_rm = info_sig["siguiente_rm"]

    existe = db.query(models.Orden).filter(
        models.Orden.numero_rm == orden.numero_rm,
        models.Orden.centro_operacion == co_norm
    ).first()
    if existe:
        raise HTTPException(
            status_code=400,
            detail=f"El {orden.numero_rm} ya existe en el C.O. {co_norm} (Estado: {existe.estado}) y no se puede reutilizar."
        )

    datos_orden = orden.dict()
    datos_orden["vehiculo_placa"] = normalizar_placa(datos_orden.get("vehiculo_placa", ""))
    datos_orden["direccion"] = limpiar_direccion_real(datos_orden.get("direccion", ""))
    linea = datos_orden.get("linea_servicio", "Aseo Sanitario")
    if linea in ["Retiro de Baños", "Aseo Industrial"]:
        datos_orden["kits_programados"] = 0
    elif datos_orden.get("kits_programados") is None:
        datos_orden["kits_programados"] = datos_orden.get("cantidad_unidades", 1)

    if not datos_orden.get("sitio"):
        if linea == "Instalación de Baños":
            k = datos_orden["kits_programados"]
            datos_orden["sitio"] = f"[INSTALACIÓN] Entregar {datos_orden['cantidad_unidades']} Baño(s) + {k} Kit(s)"
        elif linea == "Retiro de Baños":
            datos_orden["sitio"] = f"[RETIRO] Recoger {datos_orden['cantidad_unidades']} Baño(s) en obra (0 Kits)"

    db_orden = models.Orden(**datos_orden)
    try:
        db.add(db_orden)
        db.commit()
        db.refresh(db_orden)
        return db_orden
    except Exception:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"El consecutivo {orden.numero_rm} ya está en uso.")


@app.put("/api/ordenes/{orden_id}", response_model=schemas.OrdenResponse)
def editar_orden_pendiente(orden_id: int, datos: schemas.OrdenCreate, db: Session = Depends(get_db)):
    orden = db.query(models.Orden).filter(models.Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    direccion_limpia = limpiar_direccion_real(datos.direccion or "")

    orden.centro_operacion = normalizar_co(datos.centro_operacion)
    # Nota: Respetamos la fecha contable original de Siesa si viene de un Pedido Siesa,
    # o actualizamos si es manual / reprogramación explícita
    if datos.fecha:
        orden.fecha = datos.fecha
    orden.linea_servicio = datos.linea_servicio
    orden.cliente_nombre = datos.cliente_nombre
    orden.sitio = datos.sitio or ""
    orden.direccion = direccion_limpia
    orden.vehiculo_placa = normalizar_placa(datos.vehiculo_placa or "")
    orden.conductores = (datos.conductores or "").strip()
    orden.auxiliares = (datos.auxiliares or "").strip()
    orden.cantidad_unidades = datos.cantidad_unidades

    if datos.linea_servicio in ["Retiro de Baños", "Aseo Industrial"]:
        orden.kits_programados = 0
    else:
        orden.kits_programados = datos.kits_programados if datos.kits_programados is not None else datos.cantidad_unidades

    # Si tiene un Pedido Siesa (PD-...) específico, solo propaga la dirección a órdenes de ESE MISMO Pedido (nunca a otros pedidos del cliente)
    if orden.pedido_documento and direccion_limpia:
        otras_del_mismo_pedido = db.query(models.Orden).filter(
            models.Orden.pedido_documento == orden.pedido_documento,
            models.Orden.id != orden.id,
            models.Orden.estado == "Programada"
        ).all()
        for otra in otras_del_mismo_pedido:
            if not limpiar_direccion_real(otra.direccion):
                otra.direccion = direccion_limpia

    db.commit()
    db.refresh(orden)
    return orden


@app.put("/api/ordenes/{orden_id}/anular")
def anular_orden(orden_id: int, db: Session = Depends(get_db)):
    orden = db.query(models.Orden).filter(models.Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    orden.estado = "Anulada"
    db.commit()
    return {"mensaje": f"Remisión {orden.numero_rm} (C.O. {orden.centro_operacion}) anulada. El consecutivo quedó quemado permanentemente."}

@app.post("/api/ordenes/importar")
async def importar_excel_siesa(file: UploadFile = File(...), db: Session = Depends(get_db)):
    try:
        contents = await file.read()
        df = pd.read_excel(io.BytesIO(contents))

        if not any("nro documento" in str(c).strip().lower() for c in df.columns):
            df = pd.read_excel(io.BytesIO(contents), header=1)

        df.columns = [str(c).strip() for c in df.columns]
        df = df.fillna("")

        col_nro_doc = next((c for c in df.columns if "nro documento" in c.lower()), None)
        if not col_nro_doc:
            raise HTTPException(status_code=400, detail="El Excel no contiene la columna 'Nro documento' de Siesa.")

        ordenes_creadas = 0
        ordenes_enriquecidas = 0
        clientes_nuevos = 0
        clientes_actualizados = 0
        numeros_rm_por_co_excel = {}

        usuarios_sistema = db.query(models.Usuario).all()

        for rm, group in df.groupby(col_nro_doc, sort=False):
            rm_str = normalizar_formato_rm(rm)
            if not rm_str:
                continue

            primera_fila = group.iloc[0]
            co_fila = normalizar_co(obtener_columna_flexible(primera_fila, ["C.O.", "C.O", "CO"], "001"))

            num_entero = extraer_numero_rm(rm_str)
            if num_entero > 0:
                numeros_rm_por_co_excel.setdefault(co_fila, set()).add(num_entero)

            # Extraer la nueva columna 'Desc. sucursal despacho' de Siesa
            sucursal_despacho_siesa = obtener_columna_flexible(
                primera_fila,
                ["Desc. sucursal despacho", "DesC. Sucursal despacho", "Desc sucursal despacho", "Sucursal despacho desc"],
                ""
            ).strip()

            existe = db.query(models.Orden).filter(models.Orden.numero_rm == rm_str).first()
            if existe:
                # Si la RM ya existía en el tablero pero no tenía dirección, le asigna la de 'Desc. sucursal despacho'
                if sucursal_despacho_siesa and (not existe.direccion or existe.direccion.strip() in ["", "Sin dirección"]):
                    existe.direccion = sucursal_despacho_siesa
                    ordenes_enriquecidas += 1
                continue

            fecha_limpia = obtener_columna_flexible(primera_fila, ["Fecha"], "")[:10]
            nombre_cliente = obtener_columna_flexible(
                primera_fila,
                ["Razón social cliente despacho", "Razón social", "Razon social", "Cliente"],
                "Sin Cliente"
            ).strip()
            placa = normalizar_placa(obtener_columna_flexible(primera_fila, ["PLACA 1", "Placa", "PLACA"], ""))
            pedido_doc = obtener_columna_flexible(primera_fila, ["Pedido documento", "Pedido"], "").strip()

            celular_siesa = limpiar_celular(obtener_columna_flexible(
                primera_fila,
                ["Celular tercero factura", "Celular tercero", "Celular", "Teléfono"],
                ""
            ))
            email_raw_siesa = obtener_columna_flexible(
                primera_fila,
                ["E-mail", "E.mail", "Email", "Correo"],
                ""
            )
            lista_emails_siesa = extraer_correos_validos(email_raw_siesa)
            email_siesa_limpio = "; ".join(lista_emails_siesa)

            comercial_siesa = obtener_columna_flexible(
                primera_fila,
                ["Nombre vendedor", "Nombre", "Vendedor", "Comercial"],
                ""
            ).strip()

            correo_comercial_detectado = buscar_correo_comercial_inteligente(comercial_siesa, usuarios_sistema, db)

            direccion_cliente = ""
            if nombre_cliente:
                cliente_db = db.query(models.Cliente).filter(models.Cliente.nombre == nombre_cliente).first()
                if not cliente_db:
                    nuevo_cli = models.Cliente(
                        nombre=nombre_cliente,
                        nit=f"PEND-{uuid.uuid4().hex[:6].upper()}",
                        correo=email_siesa_limpio if email_siesa_limpio else "pendiente@cliente.com",
                        telefono=celular_siesa if celular_siesa else "No registrado",
                        direccion="",
                        nombre_comercial=comercial_siesa if comercial_siesa else "Sin asignar",
                        correo_comercial=correo_comercial_detectado
                    )
                    db.add(nuevo_cli)
                    db.flush()
                    clientes_nuevos += 1
                else:
                    direccion_cliente = cliente_db.direccion or ""
                    hubo_cambio = False

                    if celular_siesa and (not cliente_db.telefono or cliente_db.telefono in ["No registrado", "Sin teléfono", ""]):
                        cliente_db.telefono = celular_siesa
                        hubo_cambio = True

                    if lista_emails_siesa:
                        correos_actuales = extraer_correos_validos(cliente_db.correo or "")
                        nuevos_agregados = False
                        for c_nuevo in lista_emails_siesa:
                            if c_nuevo not in correos_actuales:
                                correos_actuales.append(c_nuevo)
                                nuevos_agregados = True
                        if nuevos_agregados:
                            cliente_db.correo = "; ".join(correos_actuales)
                            hubo_cambio = True

                    if comercial_siesa and (not cliente_db.nombre_comercial or cliente_db.nombre_comercial in ["Sin asignar", ""]):
                        cliente_db.nombre_comercial = comercial_siesa
                        hubo_cambio = True

                    if correo_comercial_detectado and not cliente_db.correo_comercial:
                        cliente_db.correo_comercial = correo_comercial_detectado
                        hubo_cambio = True

                    if hubo_cambio:
                        clientes_actualizados += 1

            # Jerarquía inteligente de Dirección de Obra por Pedido (PD-...):
            # 1. Si el Pedido (PD-...) ya tuvo una dirección personalizada/editada en el panel, la conserva.
            # 2. Si no, toma directamente 'Desc. sucursal despacho' del Excel de Siesa.
            # 3. Como último respaldo, usa la dirección general del cliente.
            direccion_obra_previa = ""
            if pedido_doc:
                orden_previa_mismo_pedido = db.query(models.Orden).filter(
                    models.Orden.pedido_documento == pedido_doc,
                    models.Orden.direccion != "",
                    models.Orden.direccion != "Sin dirección"
                ).order_by(models.Orden.id.desc()).first()
                if orden_previa_mismo_pedido and orden_previa_mismo_pedido.direccion:
                    direccion_obra_previa = orden_previa_mismo_pedido.direccion.strip()

            if direccion_obra_previa:
                direccion_final_orden = direccion_obra_previa
            elif sucursal_despacho_siesa:
                direccion_final_orden = sucursal_despacho_siesa
            else:
                direccion_final_orden = direccion_cliente

            col_desc = next((c for c in group.columns if "desc. item" in c.lower() or "desc item" in c.lower()), None)
            if not col_desc:
                col_desc = next((c for c in group.columns if "desc" in c.lower() and "sucursal" not in c.lower()), None)

            descripciones_todas = " ".join(group[col_desc].astype(str)).upper() if col_desc else ""

            es_industrial = "INDUSTRIAL" in descripciones_todas
            es_retiro = "RETIRO" in descripciones_todas or "RECOGIDA" in descripciones_todas
            es_instalacion = "INSTALACION" in descripciones_todas or "INSTALACIÓN" in descripciones_todas or "ENTREGA" in descripciones_todas

            if es_industrial:
                linea_servicio = "Aseo Industrial"
            elif es_retiro:
                linea_servicio = "Retiro de Baños"
            elif es_instalacion:
                linea_servicio = "Instalación de Baños"
            else:
                linea_servicio = "Aseo Sanitario"

            banos_mensualidad = 0
            kits_insumos = 0
            tiene_fila_kit = False
            detalles_industrial = []

            for _, fila in group.iterrows():
                desc_item = obtener_columna_flexible(fila, ["Desc. item", "Desc. Item", "Descripcion"], "").upper()
                cant_fila = extraer_entero_seguro(fila, ["Cantidad"], 1)
                um_fila = obtener_columna_flexible(fila, ["U.M.", "U.M", "UM"], "UND").strip()

                if "KIT" in desc_item or "INSUMO" in desc_item:
                    tiene_fila_kit = True
                    kits_insumos += cant_fila
                elif any(k in desc_item for k in ["MENSUALIDAD", "USP", "EVENTO", "ALQUILER", "ORINAL", "RETIRO", "INSTALAC"]):
                    banos_mensualidad += cant_fila
                elif es_industrial:
                    detalles_industrial.append(f"{cant_fila} {um_fila} ({desc_item})")
                    banos_mensualidad += cant_fila

            if es_industrial:
                cantidad_unidades = max(1, banos_mensualidad)
                kits_programados = 0
                sitio_resumen = " | ".join(detalles_industrial) if detalles_industrial else "Servicio Aseo Industrial"
            elif es_retiro:
                cantidad_unidades = banos_mensualidad if banos_mensualidad > 0 else 1
                kits_programados = 0
                sitio_resumen = f"[RETIRO] Recoger {cantidad_unidades} Baño(s) en obra (0 Kits)"
            elif es_instalacion:
                cantidad_unidades = banos_mensualidad if banos_mensualidad > 0 else (kits_insumos if kits_insumos > 0 else 1)
                kits_programados = kits_insumos if tiene_fila_kit else cantidad_unidades
                sitio_resumen = f"[INSTALACIÓN] Entregar {cantidad_unidades} Baño(s) + {kits_programados} Kit(s)"
            else:
                cantidad_unidades = banos_mensualidad if banos_mensualidad > 0 else (kits_insumos if kits_insumos > 0 else 1)
                kits_programados = kits_insumos if tiene_fila_kit else 0
                if kits_programados > 0:
                    sitio_resumen = f"Insumos: {kits_programados} Kit(s) ({kits_programados * 2} Papel + {kits_programados} Químico)"
                else:
                    sitio_resumen = "Servicio sin Kit de insumos en RM"

            nueva_orden = models.Orden(
                centro_operacion=co_fila,
                numero_rm=rm_str,
                pedido_documento=pedido_doc,
                fecha=fecha_limpia,
                linea_servicio=linea_servicio,
                cliente_nombre=nombre_cliente,
                sitio=sitio_resumen,
                direccion=direccion_final_orden,
                vehiculo_placa=placa,
                conductores="",
                auxiliares="",
                cantidad_unidades=cantidad_unidades,
                kits_programados=kits_programados,
                estado="Programada"
            )
            db.add(nueva_orden)
            ordenes_creadas += 1

        db.commit()

        # Auditoría inteligente de saltos en el consecutivo RM
        alertas_huecos = []
        for co_eval, set_excel in numeros_rm_por_co_excel.items():
            if not set_excel:
                continue
            existentes_co = db.query(models.Orden.numero_rm).filter(models.Orden.centro_operacion == co_eval).all()
            set_total_registrados = set(extraer_numero_rm(r[0]) for r in existentes_co if extraer_numero_rm(r[0]) > 0)
            set_unido = set_excel.union(set_total_registrados)

            min_excel = min(set_excel)
            max_excel = max(set_excel)
            rango_esperado = set(range(min_excel, max_excel + 1))
            faltantes = sorted(list(rango_esperado - set_unido))

            if faltantes:
                muestra = ", ".join(f"RM-{n:08d}" for n in faltantes[:6])
                extra = f" (+{len(faltantes) - 6} más)" if len(faltantes) > 6 else ""
                alertas_huecos.append(
                    f"⚠️ C.O. {co_eval}: Faltan {len(faltantes)} consecutivo(s) entre RM-{min_excel:08d} y RM-{max_excel:08d} que no están ni en este Excel ni en el sistema ({muestra}{extra})."
                )

        nota_enriq = f", {ordenes_enriquecidas} órdenes existentes actualizadas con dirección de sucursal" if ordenes_enriquecidas > 0 else ""
        mensaje_base = f"Se importaron {ordenes_creadas} remisiones con su ubicación de 'Desc. sucursal despacho' ({clientes_nuevos} clientes nuevos y {clientes_actualizados} actualizados{nota_enriq})."
        if alertas_huecos:
            mensaje_base += "\n\n" + "\n".join(alertas_huecos)

        return {
            "mensaje": mensaje_base,
            "alerta_consecutivo": len(alertas_huecos) > 0
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Error leyendo el Excel: {str(e)}")

@app.get("/api/rutas/{placa}")
def descargar_ruta_conductor(placa: str, fecha: str = "", db: Session = Depends(get_db)):
    placa_buscada = normalizar_placa(placa)
    ordenes_programadas = db.query(models.Orden).filter(
        models.Orden.estado == "Programada"
    ).all()

    rutas_placa = [o for o in ordenes_programadas if normalizar_placa(o.vehiculo_placa) == placa_buscada]

    # Filtrar únicamente la ruta del día activo para no mezclar días anteriores ni futuros en el celular
    hoy_str = datetime.now().strftime("%Y-%m-%d")
    fecha_objetivo = fecha.strip() if fecha.strip() else hoy_str

    rutas_dia = [o for o in rutas_placa if (o.fecha or "") == fecha_objetivo]

    # Si hoy ya no tiene pendientes pero solo tiene cargada la ruta de una única fecha próxima, toma esa fecha activa
    if not rutas_dia and not fecha.strip() and rutas_placa:
        fechas_futuras = sorted(list(set(o.fecha for o in rutas_placa if (o.fecha or "") >= hoy_str)))
        if fechas_futuras:
            fecha_objetivo = fechas_futuras[0]
            rutas_dia = [o for o in rutas_placa if (o.fecha or "") == fecha_objetivo]

    resultados = []
    for r in rutas_dia:
        cliente = db.query(models.Cliente).filter(models.Cliente.nombre == r.cliente_nombre).first()
        telefono = cliente.telefono if cliente and cliente.telefono else "No registrado"
        direccion = r.direccion if r.direccion else (cliente.direccion if cliente and cliente.direccion else "")
        kits_prog = r.kits_programados if r.kits_programados is not None else r.cantidad_unidades
        linea_actual = r.linea_servicio if r.linea_servicio else "Aseo Sanitario"

        sitio_txt = r.sitio or f"Entregar {kits_prog} Kit(s) ({kits_prog * 2} Papel + {kits_prog} Químico)"
        if linea_actual == "Instalación de Baños" and "[INSTALAC" not in sitio_txt.upper():
            sitio_txt = f"[INSTALACIÓN] {sitio_txt}"
        elif linea_actual == "Retiro de Baños" and "[RETIRO" not in sitio_txt.upper():
            sitio_txt = f"[RETIRO] {sitio_txt}"

        resultados.append({
            "centro_operacion": r.centro_operacion or "001",
            "numero_rm": r.numero_rm,
            "fecha": r.fecha or fecha_objetivo,
            "cliente_nombre": r.cliente_nombre,
            "sitio": sitio_txt,
            "direccion": direccion if direccion else "Sin dirección",
            "estado": r.estado,
            "cantidad_unidades": r.cantidad_unidades,
            "kits_programados": kits_prog,
            "telefono": telefono,
            "conductores": r.conductores or "",
            "auxiliares": r.auxiliares or "",
            "linea_servicio": linea_actual
        })
    return resultados


# ==================== SERVIDOR UNIFICADO DEL PANEL WEB ====================

DIST_DIR = os.path.join(os.path.dirname(__file__), "bamocol-web", "dist")
if os.path.exists(os.path.join(DIST_DIR, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(DIST_DIR, "assets")), name="web_assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def servir_panel_web(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("uploads/"):
        raise HTTPException(status_code=404, detail="Ruta API no encontrada")

    archivo_dist = os.path.join(DIST_DIR, full_path)
    if full_path and os.path.exists(archivo_dist) and os.path.isfile(archivo_dist):
        return FileResponse(archivo_dist)

    index_file = os.path.join(DIST_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)

    return Response(
        content="Panel Web BAMOCOL listo para publicar. Ejecuta 'npm run build' dentro de C:\\bamocol-api\\bamocol-web.",
        media_type="text/plain"
    )