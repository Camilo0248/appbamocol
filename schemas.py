from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime

# --- Sub-modelos (Tablas hijas) ---
class ServicioCreate(BaseModel):
    servicio_id: str
    cantidad: float
    viajes: Optional[int] = 0
    horas: Optional[float] = 0.0

class UnidadCreate(BaseModel):
    tipo_unidad: str
    propietario: str
    accion: str
    cantidad: int

class InsumoCreate(BaseModel):
    insumo_id: str
    cantidad: float

class FotoCreate(BaseModel):
    id: str
    tipo: str
    fecha_hora: datetime
    lat: float
    lon: float
    precision_m: float
    direccion: Optional[str] = None
    hash_sha256: str
    sospechosa: bool = False
    base64_data: str # La app móvil enviará la foto codificada en texto

class FirmaCreate(BaseModel):
    rol: str
    nombre: str
    cargo: str
    cedula: Optional[str] = None
    fecha_hora: datetime
    sin_firma_motivo: Optional[str] = None
    base64_data: Optional[str] = None 

# --- Modelo Principal (El paquete completo) ---
class RemisionCompletaCreate(BaseModel):
    id: str
    numero_rm: str
    sucursal: str
    cliente: str
    sitio: str
    contacto: str
    vehiculo_placa: str
    aux1_id: Optional[str] = None
    aux2_id: Optional[str] = None
    hora_inicial: datetime
    hora_final: datetime
    lat_inicio: Optional[float] = None
    lon_inicio: Optional[float] = None
    distancia_geocerca: Optional[float] = None
    dano: bool = False
    descripcion_dano: Optional[str] = None
    observaciones: Optional[str] = None
    estado: str
    alertas: Optional[str] = None
    correo_cliente: Optional[str] = None
    correo_comercial: Optional[str] = None
    correo_supervisor: Optional[str] = None
    
    # Relaciones anidadas
    servicios: List[ServicioCreate] = []
    unidades: List[UnidadCreate] = []
    insumos: List[InsumoCreate] = []
    fotos: List[FotoCreate] = []
    firmas: List[FirmaCreate] = [] 

class ClienteBase(BaseModel):
    nombre: str
    nit: str
    correo: str
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    # --- NUEVOS CAMPOS ---
    nombre_comercial: Optional[str] = None
    correo_comercial: Optional[str] = None

class ClienteCreate(ClienteBase):
    pass

class ClienteResponse(ClienteBase):
    id: int

    class Config:
        from_attributes = True

class VehiculoBase(BaseModel):
    placa: str
    sucursal: str
    marca: str
    linea_vehiculo: str
    tipo: str
    capacidad_desechos_m3: float
    capacidad_agua_m3: float
    estado: str = "Activo"

class VehiculoCreate(VehiculoBase):
    pass

class VehiculoResponse(VehiculoBase):
    class Config:
        from_attributes = True


class OrdenBase(BaseModel):
    numero_rm: Optional[str] = None
    pedido_documento: Optional[str] = None
    fecha: str
    linea_servicio: str
    cliente_nombre: str
    sitio: Optional[str] = ""
    direccion: Optional[str] = ""
    vehiculo_placa: Optional[str] = ""
    cantidad_unidades: int = 1
    estado: str = "Programada"

class OrdenCreate(OrdenBase):
    pass

class OrdenResponse(OrdenBase):
    id: int
    class Config:
        from_attributes = True


class LoginRequest(BaseModel):
    identificador: str # Puede ser el username o el correo
    password: str

class RecuperarRequest(BaseModel):
    correo: str

class CambiarPasswordRequest(BaseModel):
    password_actual: str
    password_nueva: str

class UsuarioCreate(BaseModel):
    username: str
    nombre_completo: str
    correo: str
    password: str
    rol: str = "OPERACIONES"

class UsuarioResponse(BaseModel):
    id: int
    username: str
    nombre_completo: str
    correo: str
    rol: str
    activo: bool

    class Config:
        from_attributes = True