from sqlalchemy import Column, Integer, String, Float, Boolean, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from database import Base

class Remision(Base):
    __tablename__ = "remisiones"

    id = Column(String, primary_key=True, index=True)
    numero_rm = Column(String, unique=True, index=True)
    sucursal = Column(String)
    cliente = Column(String)
    sitio = Column(String)
    contacto = Column(String)
    vehiculo_placa = Column(String)
    aux1_id = Column(String, nullable=True)
    aux2_id = Column(String, nullable=True)
    hora_inicial = Column(DateTime)
    hora_final = Column(DateTime)
    lat_inicio = Column(Float, nullable=True)
    lon_inicio = Column(Float, nullable=True)
    distancia_geocerca = Column(Float, nullable=True)
    dano = Column(Boolean, default=False)
    descripcion_dano = Column(String, nullable=True)
    observaciones = Column(String, nullable=True)
    estado = Column(String)
    alertas = Column(String, nullable=True)
    pdf_url = Column(String, nullable=True)
    correo_cliente = Column(String, nullable=True)
    correo_comercial = Column(String, nullable=True)
    correo_supervisor = Column(String, nullable=True)
    
    servicios = relationship("RemisionServicio", back_populates="remision", cascade="all, delete-orphan")
    unidades = relationship("RemisionUnidad", back_populates="remision", cascade="all, delete-orphan")
    insumos = relationship("RemisionInsumo", back_populates="remision", cascade="all, delete-orphan")
    fotos = relationship("Foto", back_populates="remision", cascade="all, delete-orphan")
    firmas = relationship("Firma", back_populates="remision", cascade="all, delete-orphan")
    

class RemisionServicio(Base):
    __tablename__ = "remision_servicio"
    id = Column(Integer, primary_key=True, index=True)
    remision_id = Column(String, ForeignKey("remisiones.id"))
    servicio_id = Column(String)
    cantidad = Column(Float)
    viajes = Column(Integer, nullable=True)
    horas = Column(Float, nullable=True)
    remision = relationship("Remision", back_populates="servicios")

class RemisionUnidad(Base):
    __tablename__ = "remision_unidad"
    id = Column(Integer, primary_key=True, index=True)
    remision_id = Column(String, ForeignKey("remisiones.id"))
    tipo_unidad = Column(String)
    propietario = Column(String)
    accion = Column(String)
    cantidad = Column(Integer)
    remision = relationship("Remision", back_populates="unidades")

class RemisionInsumo(Base):
    __tablename__ = "remision_insumo"
    id = Column(Integer, primary_key=True, index=True)
    remision_id = Column(String, ForeignKey("remisiones.id"))
    insumo_id = Column(String)
    cantidad = Column(Float)
    remision = relationship("Remision", back_populates="insumos")

class Foto(Base):
    __tablename__ = "fotos"
    id = Column(String, primary_key=True, index=True)
    remision_id = Column(String, ForeignKey("remisiones.id"))
    tipo = Column(String)
    fecha_hora = Column(DateTime)
    lat = Column(Float)
    lon = Column(Float)
    precision_m = Column(Float)
    direccion = Column(String, nullable=True)
    hash_sha256 = Column(String)
    sospechosa = Column(Boolean, default=False)
    url = Column(String)
    remision = relationship("Remision", back_populates="fotos")

class Firma(Base):
    __tablename__ = "firmas"
    id = Column(Integer, primary_key=True, index=True)
    remision_id = Column(String, ForeignKey("remisiones.id"))
    rol = Column(String)
    nombre = Column(String)
    cargo = Column(String)
    cedula = Column(String, nullable=True)
    imagen_url = Column(String, nullable=True)
    fecha_hora = Column(DateTime)
    sin_firma_motivo = Column(String, nullable=True)
    remision = relationship("Remision", back_populates="firmas")

class Cliente(Base):
    __tablename__ = "clientes"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, index=True)
    nit = Column(String, unique=True, index=True)
    correo = Column(String)
    telefono = Column(String, nullable=True)
    direccion = Column(String, nullable=True)
    # --- NUEVOS CAMPOS ---
    nombre_comercial = Column(String, nullable=True)
    correo_comercial = Column(String, nullable=True)

class Vehiculo(Base):
    __tablename__ = "vehiculos"

    placa = Column(String, primary_key=True, index=True)
    sucursal = Column(String)
    marca = Column(String)
    linea_vehiculo = Column(String)
    tipo = Column(String) # Ej: Bañero, Septiquero
    capacidad_desechos_m3 = Column(Float)
    capacidad_agua_m3 = Column(Float)
    estado = Column(String, default="Activo") 


class Orden(Base):
    __tablename__ = "ordenes"

    id = Column(Integer, primary_key=True, index=True)
    numero_rm = Column(String, unique=True, index=True) # Guarda el RM consecutivo
    pedido_documento = Column(String, nullable=True) # Guarda el PD de Siesa
    fecha = Column(String)
    linea_servicio = Column(String)
    cliente_nombre = Column(String)
    sitio = Column(String, nullable=True)
    direccion = Column(String, nullable=True)
    vehiculo_placa = Column(String, nullable=True)
    cantidad_unidades = Column(Integer, default=1) # Cantidad de baños
    estado = Column(String, default="Programada") # "Programada", "Cerrada", "Anulada"


class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    nombre_completo = Column(String)
    correo = Column(String, unique=True, index=True)
    password_hash = Column(String)
    rol = Column(String, default="OPERACIONES") # "ADMIN", "OPERACIONES", "CONSULTA"
    activo = Column(Boolean, default=True)