from fastapi import FastAPI, Depends, BackgroundTasks # <- AÑADIMOS BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Depends, HTTPException, Body
from pydantic import BaseModel
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, BackgroundTasks, File, UploadFile, Form, HTTPException
import os
import base64
import uuid
from fastapi import File, UploadFile, Form
import shutil
import pandas as pd
import io
import models
import schemas
from typing import Dict, Any
from database import engine, get_db, SessionLocal
import pdf_generator # <- Importamos tu nuevo generador de PDF
import smtplib
from fastapi import Request
from email.message import EmailMessage

# Crear carpetas para las fotos y PDFs de BAMOCOL
os.makedirs("uploads/fotos", exist_ok=True)
os.makedirs("uploads/firmas", exist_ok=True)
os.makedirs("uploads/pdfs", exist_ok=True) # <- Carpeta para los PDFs

# --- Configuración de Correo BAMOCOL ---
SMTP_SERVER = "blanco.dongee.com"
SMTP_PORT = 465
EMAIL_SENDER = "Notificaciones@bamocol.com" # -> ¡PON TU CORREO AQUÍ!
EMAIL_PASSWORD = "Bamocolnotificaciones" # -> ¡PON TU CONTRASEÑA DE APLICACIÓN AQUÍ!

def generar_y_enviar_correo(remision_db, destinatarios: list):
    """Tarea en segundo plano: Genera el PDF y lo envía por correo electrónico."""
    if not destinatarios:
        return

    try:
        # 1. Llamar al generador para crear el archivo PDF
        ruta_pdf = pdf_generator.crear_pdf_remision(remision_db)
        
        # 2. Armar el correo
        msg = EmailMessage()
        msg["Subject"] = f"BAMOCOL - Soporte Remisión Digital {remision_db.numero_rm}"
        msg["From"] = EMAIL_SENDER
        msg["To"] = ", ".join(destinatarios)
        
        cuerpo = f"""Cordial saludo,

Adjuntamos el soporte digital en formato PDF para la remisión {remision_db.numero_rm} del cliente {remision_db.cliente}, generada el {remision_db.hora_final.strftime('%Y-%m-%d %H:%M')}.

Este documento incluye el registro de actividades, cantidades, firmas y evidencia fotográfica georreferenciada.

Atentamente,
Dirección de Operaciones BAMOCOL"""
        msg.set_content(cuerpo)

        # 3. Adjuntar el archivo PDF
        with open(ruta_pdf, 'rb') as f:
            pdf_data = f.read()
        msg.add_attachment(pdf_data, maintype='application', subtype='pdf', filename=f"Remision_{remision_db.numero_rm}.pdf")

       # 4. Enviar a través de cPanel (Puerto 465 usa SMTP_SSL directo)
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.send_message(msg)
        print(f"[OK] Correo con PDF enviado exitosamente a {destinatarios} desde cPanel")
    except Exception as e:
        print(f"[ERROR] Tarea en segundo plano falló: {e}")

def guardar_archivo_base64(datos_base64: str, carpeta: str) -> str:
    if not datos_base64: return None
    if "," in datos_base64:
        datos_base64 = datos_base64.split(",")[1]
    nombre_archivo = f"{uuid.uuid4().hex}.jpg"
    ruta_relativa = os.path.join(carpeta, nombre_archivo)
    with open(ruta_relativa, "wb") as fh:
        fh.write(base64.b64decode(datos_base64))
    return ruta_relativa

@asynccontextmanager
async def lifespan(app: FastAPI):
    models.Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title="BAMOCOL - API Backend v1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ÚNICA RUTA DE SINCRONIZACIÓN BLINDADA (Reemplaza las duplicadas que tengas abajo)
@app.post("/api/sync/remision_completa")
async def recibir_remision_completa(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Recibe el JSON dinámico de Android, guarda las fotos y firmas en disco, y cierra la remisión."""
    try:
        datos = await request.json()
        numero_rm = datos.get("numero_rm")
        cliente = datos.get("cliente", "Sin Cliente")
        vehiculo_placa = datos.get("vehiculo_placa", "LFL553")
        hora_final_str = datos.get("hora_final", "")

        if not numero_rm:
            raise HTTPException(status_code=400, detail="Falta el número de RM")

        # 1. Buscar la orden programada y cerrarla
        orden = db.query(models.Orden).filter(models.Orden.numero_rm == numero_rm).first()
        if orden:
            orden.estado = "Cerrada"
            
        # 2. Registrarla en el Historial de Remisiones
        existe = db.query(models.Remision).filter(models.Remision.numero_rm == numero_rm).first()
        if not existe:
            from datetime import datetime
            h_final = datetime.now()
            try:
                if hora_final_str:
                    h_final = datetime.fromisoformat(hora_final_str)
            except:
                pass

            remision_id = datos.get("id", f"{numero_rm}-{uuid.uuid4().hex[:6]}")
            nueva_remision = models.Remision(
                id=remision_id,
                numero_rm=numero_rm,
                sucursal=datos.get("sucursal", "CALI"),
                cliente=cliente,
                sitio=datos.get("sitio", ""),
                vehiculo_placa=vehiculo_placa,
                hora_final=h_final,
                estado="Cerrada"
            )
            db.add(nueva_remision)
            
            # 3. Guardar las fotos enviadas por Android en "uploads/fotos"
            fotos = datos.get("fotos", [])
            for f in fotos:
                base64_data = f.get("base64_data")
                if base64_data:
                    ruta_foto = guardar_archivo_base64(base64_data, "uploads/fotos")
                    foto_db = models.Foto(
                        id=f.get("id", f"foto-{uuid.uuid4().hex[:6]}"),
                        tipo=f.get("tipo", "antes"),
                        fecha_hora=h_final,
                        lat=f.get("lat", 0.0),
                        lon=f.get("lon", 0.0),
                        url=ruta_foto
                    )
                    nueva_remision.fotos.append(foto_db)

            # 4. Guardar las firmas enviadas por Android en "uploads/firmas"
            firmas = datos.get("firmas", [])
            for firma in firmas:
                base64_data = firma.get("base64_data")
                if base64_data:
                    ruta_firma = guardar_archivo_base64(base64_data, "uploads/firmas")
                    firma_db = models.Firma(
                        rol=firma.get("rol", "cliente"),
                        nombre=firma.get("nombre", "Cliente App"),
                        cargo=firma.get("cargo", "Recibe"),
                        fecha_hora=h_final,
                        imagen_url=ruta_firma
                    )
                    nueva_remision.firmas.append(firma_db)

            db.commit()
            print(f"[OK] Remisión {numero_rm} procesada: fotos y firmas guardadas en disco.")
        
        return {"mensaje": "Remisión sincronizada y archivos guardados con éxito"}
        
    except Exception as e:
        db.rollback()
        print(f"[ERROR] Falló al guardar archivos en servidor: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
@app.get("/api/asignaciones/{vehiculo_placa}")
def obtener_ruta_movil(vehiculo_placa: str):
    # Por ahora enviamos datos de prueba para verificar que Android y Python se comunican.
    return {
        "estado": "success",
        "vehiculo": vehiculo_placa,
        "total_asignaciones": 2,
        "data": [
            {
                "id": "1",
                "numero_rm": "RM-001",
                "cliente": "Constructora Alfa",
                "sitio": "Obra Centro",
                "vehiculo_placa": vehiculo_placa,
                "estado": "Pendiente"
            },
            {
                "id": "2",
                "numero_rm": "RM-002",
                "cliente": "Ingenieros Beta",
                "sitio": "Vía Principal",
                "vehiculo_placa": vehiculo_placa,
                "estado": "Pendiente"
            }
        ]
    }

@app.post("/api/remision/completar")
async def completar_remision_con_archivos(
    numero_rm: str = Form(...),
    cliente: str = Form(...),
    foto: UploadFile = File(...),
    firma: UploadFile = File(...)
):
    """
    Recibe los datos básicos de la remisión y guarda los archivos físicos 
    enviados desde la aplicación móvil.
    """
    try:
        # 1. Asegurar que las carpetas existen
        os.makedirs("uploads/fotos", exist_ok=True)
        os.makedirs("uploads/firmas", exist_ok=True)

        # 2. Generar nombres únicos para los archivos
        foto_filename = f"foto_{numero_rm}_{uuid.uuid4().hex}.jpg"
        firma_filename = f"firma_{numero_rm}_{uuid.uuid4().hex}.png"
        
        ruta_foto = os.path.join("uploads/fotos", foto_filename)
        ruta_firma = os.path.join("uploads/firmas", firma_filename)

        # 3. Guardar la foto en el disco duro
        with open(ruta_foto, "wb") as buffer:
            shutil.copyfileobj(foto.file, buffer)
            
        # 4. Guardar la firma en el disco duro
        with open(ruta_firma, "wb") as buffer:
            shutil.copyfileobj(firma.file, buffer)

        # En el futuro, aquí puedes agregar la lógica para vincular estas rutas 
        # a tu base de datos PostgreSQL.

        return {
            "estado": "success",
            "mensaje": f"Remisión {numero_rm} completada correctamente.",
            "archivos": {
                "foto": ruta_foto,
                "firma": ruta_firma
            }
        }
        
    except Exception as e:
        print(f"[ERROR] Falló la carga de archivos: {str(e)}")
        return {"estado": "error", "mensaje": "Fallo al procesar los archivos en el servidor."} 

@app.get("/api/remisiones")
def listar_remisiones(db: Session = Depends(get_db)):
    """Devuelve la lista de todas las remisiones guardadas en la base de datos."""
    try:
        # Traemos todas las remisiones ordenadas por la más reciente
        remisiones = db.query(models.Remision).order_by(models.Remision.hora_final.desc()).all()
        return remisiones
    except Exception as e:
        return {"estado": "error", "mensaje": str(e)}
@app.get("/api/clientes", response_model=list[schemas.ClienteResponse])
def listar_clientes(db: Session = Depends(get_db)):
    """Devuelve la lista de clientes."""
    return db.query(models.Cliente).order_by(models.Cliente.nombre.asc()).all()

@app.post("/api/clientes", response_model=schemas.ClienteResponse)
def crear_cliente(cliente: schemas.ClienteCreate, db: Session = Depends(get_db)):
    """Guarda un cliente nuevo en la base de datos."""
    db_cliente = models.Cliente(**cliente.dict())
    try:
        db.add(db_cliente)
        db.commit()
        db.refresh(db_cliente)
        return db_cliente
    except Exception as e:
        db.rollback()
        # Si el NIT ya existe, lanzará un error que podemos manejar
        raise HTTPException(status_code=400, detail="El cliente o NIT ya está registrado.") 

@app.get("/api/vehiculos", response_model=list[schemas.VehiculoResponse])
def listar_vehiculos(db: Session = Depends(get_db)):
    """Devuelve la lista de vehículos."""
    return db.query(models.Vehiculo).order_by(models.Vehiculo.placa.asc()).all()

@app.post("/api/vehiculos", response_model=schemas.VehiculoResponse)
def crear_vehiculo(vehiculo: schemas.VehiculoCreate, db: Session = Depends(get_db)):
    """Guarda un vehículo nuevo."""
    db_vehiculo = models.Vehiculo(**vehiculo.dict())
    try:
        db.add(db_vehiculo)
        db.commit()
        db.refresh(db_vehiculo)
        return db_vehiculo
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail="La placa ya se encuentra registrada.")

@app.get("/api/ordenes", response_model=list[schemas.OrdenResponse])
def listar_ordenes(db: Session = Depends(get_db)):
    """Devuelve las rutas programadas ordenadas por fecha."""
    return db.query(models.Orden).order_by(models.Orden.fecha.desc()).all()

@app.post("/api/ordenes", response_model=schemas.OrdenResponse)
def crear_orden_manual(orden: schemas.OrdenCreate, db: Session = Depends(get_db)):
    """Guarda una ruta manual. Si no trae RM, calcula el siguiente consecutivo de Siesa."""
    if not orden.numero_rm:
        # Busca la última remisión creada
        last_rm = db.query(models.Orden).filter(models.Orden.numero_rm.like("RM-%")).order_by(models.Orden.numero_rm.desc()).first()
        if last_rm:
            try:
                # Extrae el número (ej: de RM-00139574 saca 139574) y le suma 1
                num = int(last_rm.numero_rm.split("-")[1])
                orden.numero_rm = f"RM-{num + 1:08d}"
            except:
                orden.numero_rm = "RM-00139574" # Número base de contingencia
        else:
            orden.numero_rm = "RM-00139574"
            
    db_orden = models.Orden(**orden.dict())
    try:
        db.add(db_orden)
        db.commit()
        db.refresh(db_orden)
        return db_orden
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail="Error al guardar la orden manual.")

@app.put("/api/ordenes/{orden_id}/anular")
def anular_orden(orden_id: int, db: Session = Depends(get_db)):
    """Anula una ruta. El RM se quema y no se vuelve a usar."""
    orden = db.query(models.Orden).filter(models.Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    
    orden.estado = "Anulada"
    db.commit()
    return {"mensaje": f"Remisión {orden.numero_rm} anulada exitosamente."}

@app.post("/api/ordenes/importar")
async def importar_excel_siesa(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Lee el Excel de Siesa y crea todas las rutas en 1 segundo."""
    try:
        contents = await file.read()
        df = pd.read_excel(io.BytesIO(contents))
        df = df.fillna("") # Limpiamos campos vacíos
        
        ordenes_creadas = 0
        
        # Agrupamos por Nro de documento para no duplicar si hay varias filas del mismo servicio
        for rm, group in df.groupby("Nro documento"):
            if not rm: continue
            
            # Verificamos si este RM ya se subió antes para no repetirlo
            existe = db.query(models.Orden).filter(models.Orden.numero_rm == str(rm)).first()
            if existe: continue
            
            primera_fila = group.iloc[0]
            fecha_limpia = str(primera_fila["Fecha"])[:10] # Formato YYYY-MM-DD
            
            # Tomamos la cantidad máxima de baños (ej: si son 2 USP ESTANDAR)
            cantidad_banos = 1
            try:
                cantidad_banos = int(group["Cantidad"].max())
            except:
                pass
            
            nueva_orden = models.Orden(
                numero_rm=str(rm),
                pedido_documento=str(primera_fila.get("Pedido documento", "")),
                fecha=fecha_limpia,
                linea_servicio="Aseo Sanitario",
                cliente_nombre=str(primera_fila.get("Razón social cliente despacho", "")),
                sitio="", # Siesa no lo especifica claro, se llena en campo
                direccion="",
                vehiculo_placa=str(primera_fila.get("PLACA 1", "")).strip(),
                cantidad_unidades=cantidad_banos,
                estado="Programada"
            )
            db.add(nueva_orden)
            ordenes_creadas += 1
            
        db.commit()
        return {"mensaje": f"Se importaron {ordenes_creadas} rutas exitosamente de Siesa."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Error leyendo el Excel: {str(e)}")

@app.get("/api/rutas/{placa}")
def descargar_ruta_conductor(placa: str, db: Session = Depends(get_db)):
    """El celular llama aquí para descargar su ruta del día con teléfonos y cantidades."""
    rutas = db.query(models.Orden).filter(
        models.Orden.vehiculo_placa == placa,
        models.Orden.estado == "Programada" # Solo mandamos las pendientes
    ).all()
    
    resultados = []
    for r in rutas:
        # Buscamos el teléfono cruzando datos con el directorio de clientes
        cliente = db.query(models.Cliente).filter(models.Cliente.nombre == r.cliente_nombre).first()
        telefono = cliente.telefono if cliente and cliente.telefono else "No registrado"
        
        resultados.append({
            "numero_rm": r.numero_rm,
            "cliente_nombre": r.cliente_nombre,
            "sitio": r.sitio,
            "direccion": r.direccion,
            "estado": r.estado,
            "cantidad_unidades": r.cantidad_unidades,
            "telefono": telefono
        })
    return resultados

# Añade esta ruta nueva. Aquí es donde Android manda el JSON final.
# Asegúrate de importar Request en la parte de arriba si no lo tienes:
# from fastapi import Request, HTTPException

# 1. Creamos el Molde Exacto de lo que envía Android
class SyncRemisionPayload(BaseModel):
    id: str
    numero_rm: str
    sucursal: str
    cliente: str
    sitio: str
    contacto: str
    vehiculo_placa: str
    estado: str
    hora_inicial: str
    hora_final: str
    fotos: List[Dict[str, Any]]
    firmas: List[Dict[str, Any]]

