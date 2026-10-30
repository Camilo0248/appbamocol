from fastapi import FastAPI, Depends, BackgroundTasks, File, UploadFile, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response, StreamingResponse
from typing import List
from sqlalchemy.orm import Session
from sqlalchemy import or_, text
from contextlib import asynccontextmanager
from datetime import datetime
import os
import re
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

# --- 2 CORREOS FIJOS DE LA EMPRESA ---
CORREO_AUX_OPERATIVO = "operaciones@bamocol.com"
CORREO_CARTERA = "cartera@bamocol.com"

BASE_CONSECUTIVOS_CO = {
    "001": 139574,
    "002": 1,
    "005": 1,
    "006": 1
}


def normalizar_co(valor) -> str:
    if not valor:
        return "001"
    limpio = str(valor).strip().split(".")[0]
    limpio = re.sub(r'[^0-9]', '', limpio)
    if not limpio:
        return "001"
    return limpio.zfill(3)


def normalizar_formato_rm(valor_rm) -> str:
    """Asegura que cualquier RM (manual o desde Excel Siesa) tenga formato estándar RM-XXXXXXXX."""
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


def calcular_siguiente_rm_por_co(db: Session, co: str):
    co_norm = normalizar_co(co)
    ordenes_co = db.query(models.Orden.numero_rm).filter(models.Orden.centro_operacion == co_norm).all()
    max_num = 0
    ultimo_rm_str = None

    for (num_rm,) in ordenes_co:
        if num_rm:
            m = re.search(r'(\d+)$', num_rm)
            if m:
                n = int(m.group(1))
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


def enviar_correo_generico(destinatarios: List[str], asunto: str, cuerpo: str, ruta_pdf: str = None):
    destinatarios_limpios = list(set([
        c.strip() for c in destinatarios
        if c and "@" in c and "pendiente@" not in c.lower()
    ]))
    if not destinatarios_limpios:
        return

    try:
        msg = EmailMessage()
        # Limpiamos saltos de línea del asunto para evitar errores de cabecera SMTP
        asunto_limpio = " ".join(asunto.splitlines()).strip()
        msg["Subject"] = asunto_limpio
        msg["From"] = EMAIL_SENDER
        msg["To"] = ", ".join(destinatarios_limpios)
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
        print(f"[OK] Correo '{asunto_limpio}' enviado a: {destinatarios_limpios}")
    except Exception as e:
        print(f"[ERROR] Falló envío de correo '{asunto}': {e}")


def enviar_correo_pdf_background(ruta_pdf: str, numero_rm: str, cliente_nombre: str, fecha_str: str, destinatarios: List[str]):
    asunto = f"BAMOCOL - Soporte Remisión Digital {numero_rm} - {cliente_nombre.upper()}"
    cuerpo = f"""Cordial saludo,

Adjuntamos el soporte digital en formato PDF para la remisión {numero_rm} del cliente {cliente_nombre}, cerrada el {fecha_str}.

Este documento incluye el registro de actividades, cuadrilla operativa (conductores y auxiliares), firma de conformidad y evidencia fotográfica georreferenciada.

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
            "ALTER TABLE remisiones ADD COLUMN centro_operacion VARCHAR DEFAULT '001'",
            "ALTER TABLE remisiones ADD COLUMN conductores VARCHAR DEFAULT ''",
            "ALTER TABLE remisiones ADD COLUMN auxiliares VARCHAR DEFAULT ''"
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
    finally:
        db.close()
    yield


app = FastAPI(title="BAMOCOL - API Backend v2.2", lifespan=lifespan)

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


# ==================== SINCRONIZACIÓN DE REMISIONES Y EXPORTACIÓN EXCEL ====================

@app.post("/api/sync/remision_completa")
async def recibir_remision_completa(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    archivos_temporales = []
    try:
        datos = await request.json()
        numero_rm = datos.get("numero_rm")
        cliente = datos.get("cliente", "Sin Cliente")
        vehiculo_placa = (datos.get("vehiculo_placa") or "LFL553").strip().upper()
        linea_servicio = datos.get("linea_servicio", "Aseo Sanitario")
        hora_final_str = datos.get("hora_final", "")

        if not numero_rm:
            raise HTTPException(status_code=400, detail="Falta el número de RM")

        # Buscamos la orden priorizando cruce exacto con placa para heredar su C.O. real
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

        nota_operario = datos.get("observaciones", "").strip()
        if linea_servicio == "Aseo Industrial":
            m3 = float(datos.get("m3_succionados", 0) or 0)
            h_sondeo = float(datos.get("horas_sondeo", 0) or 0)
            h_lavado = float(datos.get("horas_lavado", 0) or 0)
            observaciones_txt = f"Aseo Industrial | Succión: {m3} m³ | Sondeo: {h_sondeo} h | Lavado: {h_lavado} h"
            if nota_operario:
                observaciones_txt = f"{observaciones_txt} | Obs: {nota_operario}"
        else:
            cant_prog = orden.cantidad_unidades if orden else 1
            if nota_operario:
                observaciones_txt = f"Aseo Sanitario | {nota_operario}"
            else:
                observaciones_txt = f"Aseo Sanitario | {cant_prog} Unidad(es) atendida(s)"

        cliente_db = db.query(models.Cliente).filter(models.Cliente.nombre == cliente).first()
        correo_cli = cliente_db.correo if cliente_db and cliente_db.correo else ""
        correo_com = cliente_db.correo_comercial if cliente_db and cliente_db.correo_comercial else ""

        remision_id = datos.get("id", f"{numero_rm}-{uuid.uuid4().hex[:6]}")
        nueva_remision = models.Remision(
            id=remision_id,
            numero_rm=numero_rm,
            centro_operacion=co_actual,
            sucursal=datos.get("sucursal", "CALI"),
            cliente=cliente,
            sitio=datos.get("sitio", ""),
            contacto=datos.get("contacto", "Cliente en Campo"),
            vehiculo_placa=vehiculo_placa,
            conductores=conductores_str,
            auxiliares=auxiliares_str,
            hora_inicial=h_final,
            hora_final=h_final,
            observaciones=observaciones_txt,
            estado="Cerrada",
            correo_cliente=correo_cli,
            correo_comercial=correo_com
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

        # Generamos el PDF que consolida fotos, marcas de agua y firma como backup definitivo
        ruta_pdf_generado = pdf_generator.crear_pdf_remision(nueva_remision, linea_servicio)
        nueva_remision.pdf_url = ruta_pdf_generado

        # Eliminamos las imágenes temporales del disco para optimizar el almacenamiento del servidor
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

        filas.append({
            "C.O.": co_str,
            "N° Remisión (RM)": r.numero_rm,
            "Pedido Siesa": pedido_siesa,
            "Fecha/Hora Cierre": r.hora_final.strftime('%Y-%m-%d %H:%M') if r.hora_final else "",
            "Línea de Servicio": linea,
            "Cliente": r.cliente,
            "Placa Vehículo": r.vehiculo_placa,
            "Conductor(es)": r.conductores or "No registrado",
            "Auxiliar(es) Operativo(s)": r.auxiliares or "No registrado",
            "Cant. Programada Siesa": unidades_prog,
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


@app.get("/api/vehiculos", response_model=list[schemas.VehiculoResponse])
def listar_vehiculos(db: Session = Depends(get_db)):
    return db.query(models.Vehiculo).order_by(models.Vehiculo.placa.asc()).all()


@app.post("/api/vehiculos", response_model=schemas.VehiculoResponse)
def crear_vehiculo(vehiculo: schemas.VehiculoCreate, db: Session = Depends(get_db)):
    db_vehiculo = models.Vehiculo(**vehiculo.dict())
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
    """Devuelve el consecutivo sugerido para el Centro de Operación (001, 002, 005, 006)."""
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

    db_orden = models.Orden(**orden.dict())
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

    orden.centro_operacion = normalizar_co(datos.centro_operacion)
    orden.fecha = datos.fecha
    orden.linea_servicio = datos.linea_servicio
    orden.cliente_nombre = datos.cliente_nombre
    orden.sitio = datos.sitio or ""
    orden.direccion = datos.direccion or ""
    orden.vehiculo_placa = (datos.vehiculo_placa or "").strip().upper()
    orden.conductores = (datos.conductores or "").strip()
    orden.auxiliares = (datos.auxiliares or "").strip()
    orden.cantidad_unidades = datos.cantidad_unidades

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

        if "Nro documento" not in df.columns:
            df = pd.read_excel(io.BytesIO(contents), header=1)

        df.columns = [str(c).strip() for c in df.columns]
        df = df.fillna("")

        if "Nro documento" not in df.columns:
            raise HTTPException(status_code=400, detail="El Excel no contiene la columna 'Nro documento' de Siesa.")

        ordenes_creadas = 0
        clientes_nuevos = 0

        for rm, group in df.groupby("Nro documento"):
            rm_str = normalizar_formato_rm(rm)
            if not rm_str:
                continue

            primera_fila = group.iloc[0]
            co_fila = normalizar_co(primera_fila.get("C.O.", "001"))

            existe = db.query(models.Orden).filter(models.Orden.numero_rm == rm_str).first()
            if existe:
                continue

            fecha_limpia = str(primera_fila.get("Fecha", ""))[:10]
            nombre_cliente = str(primera_fila.get("Razón social cliente despacho", "Sin Cliente")).strip()
            placa = str(primera_fila.get("PLACA 1", "")).strip().upper()
            pedido_doc = str(primera_fila.get("Pedido documento", "")).strip()

            direccion_cliente = ""
            if nombre_cliente:
                cliente_db = db.query(models.Cliente).filter(models.Cliente.nombre == nombre_cliente).first()
                if not cliente_db:
                    nuevo_cli = models.Cliente(
                        nombre=nombre_cliente,
                        nit=f"PEND-{uuid.uuid4().hex[:6].upper()}",
                        correo="pendiente@cliente.com",
                        telefono="No registrado",
                        direccion="",
                        nombre_comercial="Sin asignar",
                        correo_comercial=""
                    )
                    db.add(nuevo_cli)
                    db.flush()
                    clientes_nuevos += 1
                else:
                    direccion_cliente = cliente_db.direccion or ""

            descripciones = " ".join(group["Desc. item"].astype(str)).upper()
            es_industrial = "INDUSTRIAL" in descripciones or "U.M." in group.columns
            linea_servicio = "Aseo Industrial" if es_industrial else "Aseo Sanitario"

            sitio_resumen = ""
            cantidad_unidades = 1
            try:
                if es_industrial and "U.M." in group.columns:
                    detalles_ind = []
                    for _, fila in group.iterrows():
                        um = str(fila.get("U.M.", "")).strip()
                        cant = fila.get("Cantidad", 1)
                        desc = str(fila.get("Desc. item", "")).strip()
                        detalles_ind.append(f"{cant} {um} ({desc})")
                    sitio_resumen = " | ".join(detalles_ind)
                    cantidad_unidades = int(pd.to_numeric(group["Cantidad"], errors="coerce").fillna(1).sum())
                else:
                    cantidad_unidades = int(pd.to_numeric(group["Cantidad"], errors="coerce").fillna(1).max())
            except Exception:
                cantidad_unidades = 1

            nueva_orden = models.Orden(
                centro_operacion=co_fila,
                numero_rm=rm_str,
                pedido_documento=pedido_doc,
                fecha=fecha_limpia,
                linea_servicio=linea_servicio,
                cliente_nombre=nombre_cliente,
                sitio=sitio_resumen,
                direccion=direccion_cliente,
                vehiculo_placa=placa,
                conductores="",
                auxiliares="",
                cantidad_unidades=cantidad_unidades,
                estado="Programada"
            )
            db.add(nueva_orden)
            ordenes_creadas += 1

        db.commit()
        return {"mensaje": f"Se importaron {ordenes_creadas} rutas de Siesa ({clientes_nuevos} clientes nuevos auto-registrados). El consecutivo de cada C.O. fue actualizado."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Error leyendo el Excel: {str(e)}")


@app.get("/api/rutas/{placa}")
def descargar_ruta_conductor(placa: str, db: Session = Depends(get_db)):
    rutas = db.query(models.Orden).filter(
        models.Orden.vehiculo_placa == placa.strip().upper(),
        models.Orden.estado == "Programada"
    ).all()

    resultados = []
    for r in rutas:
        cliente = db.query(models.Cliente).filter(models.Cliente.nombre == r.cliente_nombre).first()
        telefono = cliente.telefono if cliente and cliente.telefono else "No registrado"
        direccion = r.direccion if r.direccion else (cliente.direccion if cliente and cliente.direccion else "Sin dirección")

        resultados.append({
            "centro_operacion": r.centro_operacion or "001",
            "numero_rm": r.numero_rm,
            "cliente_nombre": r.cliente_nombre,
            "sitio": r.sitio or "",
            "direccion": direccion,
            "estado": r.estado,
            "cantidad_unidades": r.cantidad_unidades,
            "telefono": telefono,
            "conductores": r.conductores or "",
            "auxiliares": r.auxiliares or "",
            "linea_servicio": r.linea_servicio if r.linea_servicio else "Aseo Sanitario"
        })
    return resultados