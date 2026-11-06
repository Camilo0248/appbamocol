import { useState, useEffect } from 'react'
import Select from 'react-select'
import './index.css'

// Detecta automáticamente si entra por el puerto 5173 local o desde cualquier red por el dominio público Ngrok
const API_BASE = import.meta.env.VITE_API_URL || (
  window.location.port === '5173'
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : window.location.origin
)

const LISTA_CO = [
  { codigo: '001', nombre: '001 - Cali' },
  { codigo: '002', nombre: '002 - Bogotá' },
  { codigo: '005', nombre: '005 - Aguachica' },
  { codigo: '006', nombre: '006 - Villavicencio' }
]

function App() {
  const [usuarioActivo, setUsuarioActivo] = useState(() => {
    const guardado = localStorage.getItem('bamocol_user')
    return guardado ? JSON.parse(guardado) : null
  })
  const [modoRecuperacion, setModoRecuperacion] = useState(false)
  const [loginForm, setLoginForm] = useState({ identificador: '', password: '' })
  const [correoRecuperar, setCorreoRecuperar] = useState('')
  const [procesandoAuth, setProcesandoAuth] = useState(false)

  const [vistaActual, setVistaActual] = useState('ordenes')

  // --- Modal Moderno Centrado ---
  const [modal, setModal] = useState({
    abierto: false,
    tipo: 'exito',
    titulo: '',
    mensaje: '',
    onConfirmar: null
  })

  const mostrarNotificacion = (titulo, mensaje, tipo = 'exito') => {
    setModal({ abierto: true, tipo, titulo, mensaje, onConfirmar: null })
  }

  const pedirConfirmacion = (titulo, mensaje, accionConfirmada) => {
    setModal({
      abierto: true,
      tipo: 'confirmar',
      titulo,
      mensaje,
      onConfirmar: accionConfirmada
    })
  }

  const cerrarModal = () => {
    setModal({ abierto: false, tipo: 'exito', titulo: '', mensaje: '', onConfirmar: null })
  }

  const desplazarAFormulario = (idContenedor) => {
    setTimeout(() => {
      const elemento = document.getElementById(idContenedor)
      if (elemento) {
        elemento.scrollIntoView({ behavior: 'smooth', block: 'center' })
      } else {
        window.scrollTo({ top: 0, behavior: 'smooth' })
      }
    }, 80)
  }

  // Estados para Órdenes, Consecutivo Híbrido por C.O., Remisiones, Kits e Inventario de Baños
  const [ordenes, setOrdenes] = useState([])
  const [remisiones, setRemisiones] = useState([])
  const [resumenKits, setResumenKits] = useState([])
  const [inventarioBanos, setInventarioBanos] = useState({
    total_banos_en_servicio: 0,
    total_obras_activas: 0,
    total_clientes_activos: 0,
    comerciales_disponibles: [],
    detalle_obras: []
  })
  const [busquedaInventario, setBusquedaInventario] = useState('')
  const [filtroComercialInv, setFiltroComercialInv] = useState('')
  const [cargandoOrdenes, setCargandoOrdenes] = useState(false)
  const [importandoExcel, setImportandoExcel] = useState(false)
  const [busquedaRM, setBusquedaRM] = useState('')
  const [filtroCO, setFiltroCO] = useState('')
  const [fechaDesde, setFechaDesde] = useState('')
  const [fechaHasta, setFechaHasta] = useState('')
  const [ordenEditandoId, setOrdenEditandoId] = useState(null)

  const [rmManualDesbloqueado, setRmManualDesbloqueado] = useState(false)
  const [infoConsecutivoCO, setInfoConsecutivoCO] = useState({
    siguiente_rm: 'RM-00139574',
    siguiente_numero: 139574,
    ultimo_rm: null
  })

  const [nuevaOrden, setNuevaOrden] = useState({
    centro_operacion: '001',
    numero_rm: '',
    pedido_documento: '',
    fecha: '',
    linea_servicio: 'Aseo Sanitario',
    cliente_nombre: '',
    sitio: '',
    direccion: '',
    vehiculo_placa: '',
    conductores: '',
    auxiliares: '',
    cantidad_unidades: 1,
    kits_programados: 1
  })

  // Estados para Clientes
  const [clientes, setClientes] = useState([])
  const [cargandoClientes, setCargandoClientes] = useState(false)
  const [busquedaCliente, setBusquedaCliente] = useState('')
  const [clienteEditandoId, setClienteEditandoId] = useState(null)
  const [nuevoCliente, setNuevoCliente] = useState({
    nombre: '', nit: '', correo: '', telefono: '', direccion: '', nombre_comercial: '', correo_comercial: ''
  })

  // Estados para Vehículos
  const [vehiculos, setVehiculos] = useState([])
  const [cargandoVehiculos, setCargandoVehiculos] = useState(false)
  const [nuevoVehiculo, setNuevoVehiculo] = useState({
    placa: '', sucursal: 'CALI', marca: '', linea_vehiculo: '', tipo: 'Bañero', capacidad_desechos_m3: 0, capacidad_agua_m3: 0
  })

  // Estados para Usuarios
  const [usuarios, setUsuarios] = useState([])
  const [nuevoUsuario, setNuevoUsuario] = useState({
    username: '', nombre_completo: '', correo: '', password: '', rol: 'OPERACIONES'
  })
  const [cambioClave, setCambioClave] = useState({ password_actual: '', password_nueva: '' })

  useEffect(() => {
    if (!usuarioActivo) return
    if (vistaActual === 'ordenes') cargarTableroPrincipal()
    if (vistaActual === 'inventario') {
      cargarInventarioBanos()
      cargarResumenKits()
    }
    if (vistaActual === 'clientes') cargarClientes()
    if (vistaActual === 'vehiculos') cargarVehiculos()
    if (vistaActual === 'usuarios' && usuarioActivo.rol === 'ADMIN') cargarUsuarios()
  }, [vistaActual, usuarioActivo])

  useEffect(() => {
    if (!usuarioActivo || ordenEditandoId) return
    consultarSiguienteRmPorCO(nuevaOrden.centro_operacion)
  }, [nuevaOrden.centro_operacion, ordenEditandoId, usuarioActivo])

  useEffect(() => {
    if (!usuarioActivo) return
    cargarResumenKits()
  }, [fechaDesde, fechaHasta, remisiones.length])

  useEffect(() => {
    if (!usuarioActivo) return
    cargarInventarioBanos()
  }, [filtroCO, ordenes.length])

  const cargarResumenKits = () => {
    const params = new URLSearchParams()
    if (fechaDesde) params.append('fecha_desde', fechaDesde)
    if (fechaHasta) params.append('fecha_hasta', fechaHasta)
    fetch(`${API_BASE}/api/inventario/kits_por_vehiculo?${params.toString()}`)
      .then(r => r.ok ? r.json() : [])
      .then(data => setResumenKits(Array.isArray(data) ? data : []))
      .catch(() => {})
  }

  const cargarInventarioBanos = () => {
    const params = new URLSearchParams()
    if (filtroCO) params.append('co', filtroCO)
    fetch(`${API_BASE}/api/inventario/banos_en_servicio?${params.toString()}`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data) setInventarioBanos(data)
      })
      .catch(() => {})
  }

  const consultarSiguienteRmPorCO = (coCodigo) => {
    fetch(`${API_BASE}/api/ordenes/siguiente_rm/${coCodigo}`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data) {
          setInfoConsecutivoCO(data)
          setNuevaOrden(prev => ({ ...prev, numero_rm: data.siguiente_rm }))
          setRmManualDesbloqueado(false)
        }
      })
      .catch(() => {})
  }

  const manejarLogin = (e) => {
    e.preventDefault()
    setProcesandoAuth(true)
    fetch(`${API_BASE}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(loginForm)
    })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || "Error al iniciar sesión")
        return data
      })
      .then(user => {
        localStorage.setItem('bamocol_user', JSON.stringify(user))
        setUsuarioActivo(user)
        setLoginForm({ identificador: '', password: '' })
      })
      .catch(err => mostrarNotificacion("Acceso Denegado", err.message, "error"))
      .finally(() => setProcesandoAuth(false))
  }

  const manejarRecuperacion = (e) => {
    e.preventDefault()
    setProcesandoAuth(true)
    fetch(`${API_BASE}/api/auth/recuperar`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ correo: correoRecuperar })
    })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || "No se pudo procesar la solicitud")
        mostrarNotificacion("Recuperación Enviada", data.mensaje, "exito")
        setModoRecuperacion(false)
        setCorreoRecuperar('')
      })
      .catch(err => mostrarNotificacion("Error de Recuperación", err.message, "error"))
      .finally(() => setProcesandoAuth(false))
  }

  const cerrarSesion = () => {
    localStorage.removeItem('bamocol_user')
    setUsuarioActivo(null)
    setVistaActual('ordenes')
  }

  const cargarTableroPrincipal = async () => {
    setCargandoOrdenes(true)
    try {
      const [resRem, resOrd, resCli, resVeh, resKits, resBanos] = await Promise.all([
        fetch(`${API_BASE}/api/remisiones`).then(r => r.ok ? r.json() : []),
        fetch(`${API_BASE}/api/ordenes`).then(r => r.ok ? r.json() : []),
        fetch(`${API_BASE}/api/clientes`).then(r => r.ok ? r.json() : []),
        fetch(`${API_BASE}/api/vehiculos`).then(r => r.ok ? r.json() : []),
        fetch(`${API_BASE}/api/inventario/kits_por_vehiculo`).then(r => r.ok ? r.json() : []),
        fetch(`${API_BASE}/api/inventario/banos_en_servicio`).then(r => r.ok ? r.json() : null)
      ])
      setRemisiones(Array.isArray(resRem) ? resRem : [])
      setOrdenes(Array.isArray(resOrd) ? resOrd : [])
      setClientes(Array.isArray(resCli) ? resCli : [])
      setVehiculos(Array.isArray(resVeh) ? resVeh : [])
      setResumenKits(Array.isArray(resKits) ? resKits : [])
      if (resBanos) setInventarioBanos(resBanos)
      if (!ordenEditandoId) {
        consultarSiguienteRmPorCO(nuevaOrden.centro_operacion)
      }
    } catch (e) {
      console.error("Error cargando tablero:", e)
    }
    setCargandoOrdenes(false)
  }

  const cargarClientes = () => {
    setCargandoClientes(true)
    fetch(`${API_BASE}/api/clientes`).then(r => r.json()).then(data => {
      setClientes(Array.isArray(data) ? data : [])
      setCargandoClientes(false)
    })
  }

  const cargarVehiculos = () => {
    setCargandoVehiculos(true)
    fetch(`${API_BASE}/api/vehiculos`).then(r => r.json()).then(data => {
      setVehiculos(Array.isArray(data) ? data : [])
      setCargandoVehiculos(false)
    })
  }

  const cargarUsuarios = () => {
    fetch(`${API_BASE}/api/usuarios`).then(r => r.json()).then(data => {
      setUsuarios(Array.isArray(data) ? data : [])
    })
  }

  const manejarImportacionExcel = (e) => {
    const file = e.target.files[0]
    if (!file) return
    setImportandoExcel(true)
    const formData = new FormData()
    formData.append("file", file)

    fetch(`${API_BASE}/api/ordenes/importar`, { method: 'POST', body: formData })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail)
        const tipoModal = data.alerta_consecutivo ? "error" : "exito"
        const tituloModal = data.alerta_consecutivo
          ? "⚠️ Importación con Alerta de Consecutivo RM"
          : "Importación Siesa Exitosa"
        mostrarNotificacion(tituloModal, data.mensaje, tipoModal)
        cargarTableroPrincipal()
      })
      .catch(err => mostrarNotificacion("Error al Importar Excel", err.message, "error"))
      .finally(() => { setImportandoExcel(false); e.target.value = "" })
  }

  const guardarOrdenEnServidor = () => {
    const url = ordenEditandoId ? `${API_BASE}/api/ordenes/${ordenEditandoId}` : `${API_BASE}/api/ordenes`
    const metodo = ordenEditandoId ? 'PUT' : 'POST'

    const sinKits = nuevaOrden.linea_servicio === 'Aseo Industrial' || nuevaOrden.linea_servicio === 'Retiro de Baños'
    const payloadOrden = {
      ...nuevaOrden,
      kits_programados: sinKits ? 0 : nuevaOrden.kits_programados
    }

    fetch(url, {
      method: metodo,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payloadOrden)
    })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || "Error al guardar")
        return data
      })
      .then((ordenProcesada) => {
        mostrarNotificacion(
          ordenEditandoId ? "Orden Actualizada" : "Ruta Programada",
          ordenEditandoId
            ? `Los cambios en la remisión ${ordenProcesada.numero_rm} (C.O. ${ordenProcesada.centro_operacion}) fueron guardados y asignados a la placa ${ordenProcesada.vehiculo_placa || 'Sin placa'}.`
            : `La ruta ${ordenProcesada.numero_rm} (${ordenProcesada.linea_servicio}) fue asignada al vehículo ${ordenProcesada.vehiculo_placa}.`,
          "exito"
        )
        cancelarEdicionOrden()
        cargarTableroPrincipal()
      })
      .catch(err => mostrarNotificacion("No se pudo guardar", err.message, "error"))
  }

  const manejarEnvioOrdenManual = (e) => {
    e.preventDefault()
    if (!nuevaOrden.cliente_nombre) {
      mostrarNotificacion("Falta Cliente", "Por favor busca y selecciona un cliente para programar la ruta.", "error")
      return
    }

    if (!ordenEditandoId && rmManualDesbloqueado && nuevaOrden.numero_rm !== infoConsecutivoCO.siguiente_rm) {
      pedirConfirmacion(
        `¿Confirmar cambio de consecutivo en C.O. ${nuevaOrden.centro_operacion}?`,
        `El siguiente consecutivo automático para el C.O. ${nuevaOrden.centro_operacion} es ${infoConsecutivoCO.siguiente_rm}, pero ingresaste manualmente ${nuevaOrden.numero_rm}. ¿Confirmas que este número coincide exactamente con Siesa?`,
        () => guardarOrdenEnServidor()
      )
      return
    }

    guardarOrdenEnServidor()
  }

  const iniciarEdicionOrden = (ord) => {
    setVistaActual('ordenes')
    setOrdenEditandoId(ord.id)
    setRmManualDesbloqueado(false)
    const cantBanos = ord.cantidad_unidades || 1
    const cantKits = ord.kits_programados !== undefined && ord.kits_programados !== null ? ord.kits_programados : cantBanos
    setNuevaOrden({
      centro_operacion: ord.centro_operacion || '001',
      numero_rm: ord.numero_rm || '',
      pedido_documento: ord.pedido_documento || '',
      fecha: ord.fecha || '',
      linea_servicio: ord.linea_servicio || 'Aseo Sanitario',
      cliente_nombre: ord.cliente_nombre || '',
      sitio: ord.sitio || '',
      direccion: ord.direccion || '',
      vehiculo_placa: ord.vehiculo_placa || '',
      conductores: ord.conductores || '',
      auxiliares: ord.auxiliares || '',
      cantidad_unidades: cantBanos,
      kits_programados: cantKits
    })
    desplazarAFormulario('form-orden')
  }

  const programarMovimientoDesdeInventario = (obra, tipoMovimiento) => {
    setVistaActual('ordenes')
    setOrdenEditandoId(null)
    setRmManualDesbloqueado(false)
    const hoy = new Date().toISOString().slice(0, 10)
    const esRetiro = tipoMovimiento === 'Retiro de Baños'
    const cantSugerida = esRetiro ? obra.banos_activos : 1

    setNuevaOrden(prev => ({
      ...prev,
      centro_operacion: obra.centro_operacion || '001',
      pedido_documento: obra.pedido_documento !== 'Manual / Sin PD' ? obra.pedido_documento : '',
      fecha: hoy,
      linea_servicio: tipoMovimiento,
      cliente_nombre: obra.cliente_nombre,
      direccion: obra.direccion || '',
      cantidad_unidades: cantSugerida,
      kits_programados: esRetiro ? 0 : cantSugerida
    }))
    desplazarAFormulario('form-orden')
  }

  const cancelarEdicionOrden = () => {
    const coActual = nuevaOrden.centro_operacion || '001'
    setOrdenEditandoId(null)
    setRmManualDesbloqueado(false)
    setNuevaOrden({
      centro_operacion: coActual,
      numero_rm: infoConsecutivoCO.siguiente_rm || '',
      pedido_documento: '',
      fecha: '',
      linea_servicio: 'Aseo Sanitario',
      cliente_nombre: '',
      sitio: '',
      direccion: '',
      vehiculo_placa: '',
      conductores: '',
      auxiliares: '',
      cantidad_unidades: 1,
      kits_programados: 1
    })
    consultarSiguienteRmPorCO(coActual)
  }

  const anularOrden = (id, numRm) => {
    pedirConfirmacion(
      `¿Anular Remisión ${numRm || ''}?`,
      "El número de RM quedará quemado permanentemente en ese Centro de Operación para respetar el consecutivo oficial de Siesa.",
      () => {
        fetch(`${API_BASE}/api/ordenes/${id}/anular`, { method: 'PUT' })
          .then(async res => { if (!res.ok) throw new Error("Error anulando la orden"); return res.json() })
          .then(data => {
            mostrarNotificacion("Remisión Anulada", data.mensaje, "exito")
            cargarTableroPrincipal()
          })
          .catch(err => mostrarNotificacion("Error", err.message, "error"))
      }
    )
  }

  const reenviarCorreo = (numeroRm) => {
    fetch(`${API_BASE}/api/remisiones/${numeroRm}/reenviar_correo`, { method: 'POST' })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || "No se pudo reenviar")
        mostrarNotificacion("Enviando Correo", data.mensaje, "exito")
      })
      .catch(err => mostrarNotificacion("Error de Envío", err.message, "error"))
  }

  const descargarExcelConciliacion = () => {
    const params = new URLSearchParams()
    if (fechaDesde) params.append("fecha_desde", fechaDesde)
    if (fechaHasta) params.append("fecha_hasta", fechaHasta)
    window.open(`${API_BASE}/api/remisiones/exportar_excel?${params.toString()}`, '_blank')
  }

  const alSeleccionarCliente = (nombreCliente) => {
    const c = clientes.find(cli => cli.nombre === nombreCliente)
    let direccionSugerida = c && c.direccion ? c.direccion : ''
    if (!direccionSugerida) {
      const ordenPreviaConDir = ordenes.find(
        o => o.cliente_nombre === nombreCliente && o.direccion && o.direccion.trim() !== '' && o.direccion !== 'Sin dirección'
      )
      if (ordenPreviaConDir) {
        direccionSugerida = ordenPreviaConDir.direccion
      }
    }
    setNuevaOrden({ ...nuevaOrden, cliente_nombre: nombreCliente, direccion: direccionSugerida })
  }

  const manejarEnvioCliente = (e) => {
    e.preventDefault()
    const url = clienteEditandoId ? `${API_BASE}/api/clientes/${clienteEditandoId}` : `${API_BASE}/api/clientes`
    const metodo = clienteEditandoId ? 'PUT' : 'POST'

    fetch(url, {
      method: metodo,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(nuevoCliente)
    })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || "Error guardando cliente")
        return data
      })
      .then(() => {
        mostrarNotificacion(
          clienteEditandoId ? "Cliente Actualizado" : "Cliente Registrado",
          clienteEditandoId ? "Los datos de contacto y correos del cliente fueron actualizados." : "El cliente fue agregado al directorio corporativo.",
          "exito"
        )
        cancelarEdicionCliente()
        cargarClientes()
      })
      .catch(err => mostrarNotificacion("Error", err.message, "error"))
  }

  const iniciarEdicionCliente = (cli) => {
    setClienteEditandoId(cli.id)
    setNuevoCliente({
      nombre: cli.nombre || '',
      nit: cli.nit || '',
      correo: cli.correo || '',
      telefono: cli.telefono || '',
      direccion: cli.direccion || '',
      nombre_comercial: cli.nombre_comercial || '',
      correo_comercial: cli.correo_comercial || ''
    })
    desplazarAFormulario('form-cliente')
  }

  const cancelarEdicionCliente = () => {
    setClienteEditandoId(null)
    setNuevoCliente({ nombre: '', nit: '', correo: '', telefono: '', direccion: '', nombre_comercial: '', correo_comercial: '' })
  }

  const manejarEnvioVehiculo = (e) => {
    e.preventDefault()
    fetch(`${API_BASE}/api/vehiculos`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(nuevoVehiculo)
    })
      .then(async res => { if (!res.ok) throw new Error("La placa ya está registrada o hubo un error."); return res.json() })
      .then(() => {
        mostrarNotificacion("Vehículo Registrado", `La placa ${nuevoVehiculo.placa} fue añadida a la flota de BAMOCOL.`, "exito")
        setNuevoVehiculo({ placa: '', sucursal: 'CALI', marca: '', linea_vehiculo: '', tipo: 'Bañero', capacidad_desechos_m3: 0, capacidad_agua_m3: 0 })
        cargarVehiculos()
      })
      .catch(err => mostrarNotificacion("Error", err.message, "error"))
  }

  const manejarCrearUsuario = (e) => {
    e.preventDefault()
    fetch(`${API_BASE}/api/usuarios`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(nuevoUsuario)
    })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || "Error creando usuario")
        return data
      })
      .then((uCreado) => {
        mostrarNotificacion("Usuario Creado", `Se habilitó el acceso para @${uCreado.username} con rol ${uCreado.rol}.`, "exito")
        setNuevoUsuario({ username: '', nombre_completo: '', correo: '', password: '', rol: 'OPERACIONES' })
        cargarUsuarios()
      })
      .catch(err => mostrarNotificacion("Error", err.message, "error"))
  }

  const eliminarUsuario = (id, username) => {
    pedirConfirmacion(
      `¿Eliminar usuario @${username}?`,
      "Esta cuenta ya no podrá ingresar al panel administrativo de BAMOCOL.",
      () => {
        fetch(`${API_BASE}/api/usuarios/${id}`, { method: 'DELETE' })
          .then(async res => {
            const data = await res.json()
            if (!res.ok) throw new Error(data.detail)
            mostrarNotificacion("Usuario Eliminado", data.mensaje, "exito")
            cargarUsuarios()
          })
          .catch(err => mostrarNotificacion("Error", err.message, "error"))
      }
    )
  }

  const reiniciarDatosPiloto = () => {
    pedirConfirmacion(
      "🧹 ¿Reiniciar Órdenes y Remisiones de Prueba Piloto?",
      "Se eliminarán todas las órdenes y remisiones de prueba para arrancar limpio con el consecutivo oficial de Siesa. Tus Clientes, Vehículos y Usuarios NO se borrarán.",
      () => {
        fetch(`${API_BASE}/api/admin/reiniciar_piloto`, { method: 'POST' })
          .then(async res => {
            const data = await res.json()
            if (!res.ok) throw new Error(data.detail)
            mostrarNotificacion("Sistema Reiniciado para Producción", data.mensaje, "exito")
            cargarTableroPrincipal()
          })
          .catch(err => mostrarNotificacion("Error", err.message, "error"))
      }
    )
  }

  const manejarCambioClave = (e) => {
    e.preventDefault()
    fetch(`${API_BASE}/api/usuarios/${usuarioActivo.id}/cambiar_password`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cambioClave)
    })
      .then(async res => {
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail)
        mostrarNotificacion("Contraseña Actualizada", data.mensaje, "exito")
        setCambioClave({ password_actual: '', password_nueva: '' })
      })
      .catch(err => mostrarNotificacion("Error", err.message, "error"))
  }

  const renderizarModal = () => {
    if (!modal.abierto) return null
    const esAdvertencia = modal.tipo === 'error' || modal.tipo === 'confirmar'
    const icono = modal.tipo === 'exito' ? '✅' : modal.tipo === 'confirmar' ? '⚠️' : '❌'

    return (
      <div className="modal-backdrop" onClick={cerrarModal}>
        <div className={`modal-box ${esAdvertencia ? 'warn' : ''}`} onClick={e => e.stopPropagation()}>
          <div className="modal-icon">{icono}</div>
          <h3 className="modal-title">{modal.titulo}</h3>
          <p className="modal-msg" style={{ whiteSpace: 'pre-line' }}>{modal.mensaje}</p>
          <div className="modal-actions">
            {modal.tipo === 'confirmar' ? (
              <>
                <button className="btn sec sm" onClick={cerrarModal} style={{ minWidth: '120px' }}>
                  Cancelar
                </button>
                <button
                  className="btn sm"
                  style={{ background: '#C2410C', minWidth: '140px' }}
                  onClick={() => {
                    const fn = modal.onConfirmar
                    cerrarModal()
                    if (fn) fn()
                  }}
                >
                  Sí, Confirmar
                </button>
              </>
            ) : (
              <button className="btn sm" onClick={cerrarModal} style={{ minWidth: '150px' }}>
                Entendido
              </button>
            )}
          </div>
        </div>
      </div>
    )
  }

  if (!usuarioActivo) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px' }}>
        {renderizarModal()}
        <div className="card" style={{ maxWidth: '430px', width: '100%', padding: '28px' }}>
          <div className="eyebrow">BAÑO MÓVIL DE COLOMBIA S.A.</div>
          <h1 style={{ margin: '4px 0 6px 0', color: 'var(--accent)', fontSize: '26px' }}>BAMOCOL S.A.</h1>
          <p className="muted small" style={{ marginBottom: '12px' }}>Aseo Industrial y Sanidad Portátil · Panel Administrativo</p>

          {!modoRecuperacion ? (
            <form onSubmit={manejarLogin} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <label className="field">
                Usuario o Correo Electrónico
                <input
                  required
                  placeholder="Ej: admin o correo@bamocol.com"
                  value={loginForm.identificador}
                  onChange={e => setLoginForm({ ...loginForm, identificador: e.target.value })}
                />
              </label>
              <label className="field">
                Contraseña
                <input
                  required
                  type="password"
                  placeholder="••••••••"
                  value={loginForm.password}
                  onChange={e => setLoginForm({ ...loginForm, password: e.target.value })}
                />
              </label>
              <button className="btn block" type="submit" disabled={procesandoAuth} style={{ marginTop: '6px' }}>
                {procesandoAuth ? 'Verificando...' : 'Ingresar al Sistema'}
              </button>
              <button
                type="button"
                className="btn sec sm"
                onClick={() => setModoRecuperacion(true)}
                style={{ border: 'none', fontSize: '13px' }}
              >
                🔑 ¿Olvidaste tu usuario o contraseña?
              </button>
            </form>
          ) : (
            <form onSubmit={manejarRecuperacion} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div className="banner info small" style={{ display: 'block', lineHeight: '1.5' }}>
                Ingresa tu correo registrado. Te enviaremos un correo recordándote tu <b>Nombre de Usuario</b> y una <b>Contraseña Temporal</b>.
              </div>
              <label className="field">
                Correo Electrónico Registrado
                <input
                  required
                  type="email"
                  placeholder="tucorreo@bamocol.com"
                  value={correoRecuperar}
                  onChange={e => setCorreoRecuperar(e.target.value)}
                />
              </label>
              <button className="btn block" type="submit" disabled={procesandoAuth}>
                {procesandoAuth ? 'Enviando correo...' : '📧 Recuperar Usuario y Clave'}
              </button>
              <button type="button" className="btn sec sm" onClick={() => setModoRecuperacion(false)}>
                Volver al inicio de sesión
              </button>
            </form>
          )}
        </div>
      </div>
    )
  }

  const puedeEditarOperacion = usuarioActivo.rol === 'ADMIN' || usuarioActivo.rol === 'OPERACIONES'
  const termino = busquedaRM.toLowerCase()

  const ordenesPendientes = ordenes.filter(ord => {
    const cumpleCO = !filtroCO || (ord.centro_operacion || '001') === filtroCO
    const cumpleTexto =
      ord.numero_rm.toLowerCase().includes(termino) ||
      ord.cliente_nombre.toLowerCase().includes(termino) ||
      (ord.vehiculo_placa || '').toLowerCase().includes(termino) ||
      (ord.conductores || '').toLowerCase().includes(termino) ||
      (ord.pedido_documento || '').toLowerCase().includes(termino)
    return ord.estado !== 'Cerrada' && cumpleCO && cumpleTexto
  })

  const historialRemisiones = remisiones.filter(rem => {
    const cumpleCO = !filtroCO || (rem.centro_operacion || '001') === filtroCO
    const coincideTexto =
      rem.numero_rm.toLowerCase().includes(termino) ||
      rem.cliente.toLowerCase().includes(termino) ||
      (rem.vehiculo_placa || '').toLowerCase().includes(termino) ||
      (rem.conductores || '').toLowerCase().includes(termino)

    const fechaStr = rem.hora_final ? rem.hora_final.slice(0, 10) : ''
    const cumpleDesde = !fechaDesde || fechaStr >= fechaDesde
    const cumpleHasta = !fechaHasta || fechaStr <= fechaHasta
    return cumpleCO && coincideTexto && cumpleDesde && cumpleHasta
  })

  const obrasInventarioFiltradas = (inventarioBanos.detalle_obras || []).filter(obra => {
    const q = busquedaInventario.toLowerCase()
    const cumpleCO = !filtroCO || (obra.centro_operacion || '001') === filtroCO
    const cumpleComercial = !filtroComercialInv || (obra.comercial_asignado || '') === filtroComercialInv
    const cumpleBusqueda =
      obra.cliente_nombre.toLowerCase().includes(q) ||
      (obra.pedido_documento || '').toLowerCase().includes(q) ||
      (obra.direccion || '').toLowerCase().includes(q) ||
      (obra.comercial_asignado || '').toLowerCase().includes(q)
    return cumpleCO && cumpleComercial && cumpleBusqueda
  })

  const totalBanosFiltrados = obrasInventarioFiltradas.reduce((acc, item) => acc + (item.banos_activos || 0), 0)

  const clientesFiltrados = clientes.filter(cli =>
    cli.nombre.toLowerCase().includes(busquedaCliente.toLowerCase()) ||
    (cli.nit || '').toLowerCase().includes(busquedaCliente.toLowerCase()) ||
    (cli.nombre_comercial || '').toLowerCase().includes(busquedaCliente.toLowerCase())
  )

  const opcionesClientes = clientes.map(c => ({
    value: c.nombre,
    label: c.nombre
  }))

  const obrasDelClienteActivo = (() => {
    if (!nuevaOrden.cliente_nombre) return []
    const mapaObras = new Map()

    const cliObj = clientes.find(c => c.nombre === nuevaOrden.cliente_nombre)
    if (cliObj && cliObj.direccion && cliObj.direccion.trim() !== '') {
      mapaObras.set(cliObj.direccion.trim(), 'Sede Principal Cliente')
    }

    ordenes.forEach(o => {
      if (
        o.cliente_nombre === nuevaOrden.cliente_nombre &&
        o.direccion &&
        o.direccion.trim() !== '' &&
        o.direccion.trim() !== 'Sin dirección'
      ) {
        const dirLimpia = o.direccion.trim()
        const etiquetaPedido = o.pedido_documento ? `Obra ${o.pedido_documento}` : 'Obra registrada'
        if (!mapaObras.has(dirLimpia)) {
          mapaObras.set(dirLimpia, etiquetaPedido)
        }
      }
    })

    return Array.from(mapaObras.entries()).map(([direccion, origen]) => ({ direccion, origen }))
  })()

  return (
    <div className="shell">
      {renderizarModal()}

      <aside className="aside">
        <div className="eyebrow">Aseo Industrial y Sanidad Portátil</div>
        <h1>BAMOCOL S.A.</h1>
        <p>Sistema de Gestión de Rutas, Remisiones Digitales y Siesa ERP.</p>
        
        <div className="card">
          <div className="lbl">Sesión Activa</div>
          <div>
            <b>{usuarioActivo.nombre_completo}</b>
            <div className="muted small" style={{ marginTop: '4px' }}>
              @{usuarioActivo.username} · <span className="chip good">{usuarioActivo.rol}</span>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '6px' }}>
            <button className={`btn ${vistaActual === 'ordenes' ? '' : 'sec'} sm`} onClick={() => setVistaActual('ordenes')}>
               Rutas y Remisiones
            </button>
            <button className={`btn ${vistaActual === 'inventario' ? '' : 'sec'} sm`} onClick={() => setVistaActual('inventario')}>
               Inventario en Campo
            </button>
            <button className={`btn ${vistaActual === 'clientes' ? '' : 'sec'} sm`} onClick={() => setVistaActual('clientes')}>
               Directorio de Clientes
            </button>
            {puedeEditarOperacion && (
              <button className={`btn ${vistaActual === 'vehiculos' ? '' : 'sec'} sm`} onClick={() => setVistaActual('vehiculos')}>
                 Flota de Vehículos
              </button>
            )}
            {usuarioActivo.rol === 'ADMIN' && (
              <button className={`btn ${vistaActual === 'usuarios' ? '' : 'sec'} sm`} onClick={() => setVistaActual('usuarios')}>
                 Usuarios y Roles
              </button>
            )}
            <button className={`btn ${vistaActual === 'cuenta' ? '' : 'sec'} sm`} onClick={() => setVistaActual('cuenta')}>
               Mi Cuenta / Clave
            </button>
            <button className="btn sec sm" onClick={cerrarSesion} style={{ color: '#FB923C', borderColor: '#9A3412' }}>
               Cerrar Sesión
            </button>
          </div>
        </div>
      </aside>

      <main className="app">
        <header className="top">
          <div className="t">
            <span className="e">BAMOCOL S.A. · Rol: {usuarioActivo.rol}</span>
            <span className="h">
              {vistaActual === 'ordenes' && 'Órdenes de Servicio y Conciliación Siesa'}
              {vistaActual === 'inventario' && 'Inventario de Baños en Servicio y Control de Kits'}
              {vistaActual === 'clientes' && 'Gestión de Clientes Corporativos'}
              {vistaActual === 'vehiculos' && 'Asignación de Flota'}
              {vistaActual === 'usuarios' && 'Administración de Usuarios y Roles'}
              {vistaActual === 'cuenta' && 'Seguridad de Mi Cuenta'}
            </span>
          </div>
        </header>

        <div className="body">
          
          {/* ================= MÓDULO DE ÓRDENES Y RUTAS ================= */}
          {vistaActual === 'ordenes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              
              {/* FILTRO DE BÚSQUEDA, C.O. Y EXPORTACIÓN EXCEL */}
              <div className="card">
                <div className="filter-bar">
                  <input 
                    type="text" 
                    className="search-input"
                    placeholder="🔍 Buscar por RM, Pedido, Placa, Conductor o Cliente..." 
                    value={busquedaRM} 
                    onChange={(e) => setBusquedaRM(e.target.value)} 
                  />
                  <select
                    value={filtroCO}
                    onChange={e => setFiltroCO(e.target.value)}
                    style={{ width: '155px', flex: '0 0 auto' }}
                  >
                    <option value="">Todos los C.O.</option>
                    {LISTA_CO.map(co => <option key={co.codigo} value={co.codigo}>C.O. {co.nombre}</option>)}
                  </select>
                  <div className="date-group">
                    <input
                      type="date"
                      className="date-input"
                      value={fechaDesde}
                      onChange={e => setFechaDesde(e.target.value)}
                      title="Fecha desde"
                    />
                    <input
                      type="date"
                      className="date-input"
                      value={fechaHasta}
                      onChange={e => setFechaHasta(e.target.value)}
                      title="Fecha hasta"
                    />
                    <button className="btn sm" type="button" onClick={descargarExcelConciliacion} style={{ whiteSpace: 'nowrap' }}>
                      📊 Exportar Excel Siesa
                    </button>
                  </div>
                </div>
              </div>

              {puedeEditarOperacion && (
                <div className="grid2">
                  {/* SUBIR EXCEL SIESA */}
                  <div className="card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center', gap: '8px' }}>
                    <div className="lbl">Importación Masiva Siesa (Con Auditoría de Consecutivo RM)</div>
                    <label className="btn" style={{ cursor: 'pointer', width: '100%', textAlign: 'center' }}>
                      {importandoExcel ? 'Procesando Excel...' : '📂 Subir Excel Siesa (.xlsx)'}
                      <input type="file" accept=".xlsx, .xls" style={{ display: 'none' }} onChange={manejarImportacionExcel} disabled={importandoExcel} />
                    </label>
                    <span className="muted small" style={{ textAlign: 'center' }}>
                      Detecta automáticamente <b>C.O.</b>, Celular, E-mail, Comercial, Baños, <b>Kits (2 Papel + 1 Químico)</b>, recuerda la dirección por <b>Pedido (PD-...)</b> y alerta si faltan consecutivos RM.
                    </span>
                  </div>
                  
                  {/* FORMULARIO MANUAL CON CONSECUTIVO HÍBRIDO POR C.O. Y CUADRILLA */}
                  <div
                    id="form-orden"
                    className="card"
                    style={{
                      overflow: 'visible',
                      border: ordenEditandoId ? '2px solid #58A618' : undefined,
                      boxShadow: ordenEditandoId ? '0 0 16px rgba(88, 166, 24, 0.25)' : undefined
                    }}
                  >
                    <div className="row">
                      <div className="lbl" style={{ color: ordenEditandoId ? '#A3E635' : undefined }}>
                        {ordenEditandoId
                          ? `✏️ Editando ${nuevaOrden.numero_rm} ${nuevaOrden.pedido_documento ? `(${nuevaOrden.pedido_documento})` : ''}`
                          : 'Programar Ruta / Instalación / Retiro'}
                      </div>
                      {!ordenEditandoId && (
                        <span className="muted small">
                          Último en C.O. {nuevaOrden.centro_operacion}: <b>{infoConsecutivoCO.ultimo_rm || 'Ninguno'}</b>
                        </span>
                      )}
                    </div>
                    <form onSubmit={manejarEnvioOrdenManual} style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                      
                      {/* Fila 1: Centro de Operación + Línea de Servicio (4 tipos) */}
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <select
                          required
                          value={nuevaOrden.centro_operacion}
                          onChange={e => setNuevaOrden({ ...nuevaOrden, centro_operacion: e.target.value })}
                          style={{ flex: 1, fontWeight: '700' }}
                        >
                          {LISTA_CO.map(co => <option key={co.codigo} value={co.codigo}>C.O. {co.nombre}</option>)}
                        </select>

                        <select 
                          required 
                          value={nuevaOrden.linea_servicio} 
                          onChange={e => {
                            const nuevaLinea = e.target.value
                            const sinKits = nuevaLinea === 'Aseo Industrial' || nuevaLinea === 'Retiro de Baños'
                            setNuevaOrden({
                              ...nuevaOrden,
                              linea_servicio: nuevaLinea,
                              kits_programados: sinKits ? 0 : nuevaOrden.cantidad_unidades
                            })
                          }} 
                          style={{ flex: 1.3, fontWeight: '600' }}
                        >
                          <option value="Aseo Sanitario"> Aseo Sanitario </option>
                          <option value="Instalación de Baños"> Instalación de Baños </option>
                          <option value="Retiro de Baños"> Retiro de Baños </option>
                          <option value="Aseo Industrial"> Aseo Industrial </option>
                        </select>
                      </div>

                      {/* Fila 2: Consecutivo RM Automático + Pedido Obra */}
                      <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                        <input 
                          type="text" 
                          className="mono"
                          placeholder="RM Siesa" 
                          value={nuevaOrden.numero_rm} 
                          disabled={!!ordenEditandoId || !rmManualDesbloqueado}
                          onChange={e => setNuevaOrden({...nuevaOrden, numero_rm: e.target.value.toUpperCase()})} 
                          style={{ flex: 1, fontWeight: '700' }}
                        />
                        {!ordenEditandoId && (
                          <button
                            type="button"
                            className="btn sec sm"
                            onClick={() => {
                              if (rmManualDesbloqueado) {
                                setNuevaOrden({ ...nuevaOrden, numero_rm: infoConsecutivoCO.siguiente_rm })
                              }
                              setRmManualDesbloqueado(!rmManualDesbloqueado)
                            }}
                            title="Desbloquear solo si necesitas alinear el consecutivo con un salto en Siesa"
                            style={{ whiteSpace: 'nowrap', padding: '0 10px' }}
                          >
                            {rmManualDesbloqueado ? '🔒 Usar Automático' : '🔓 Ajustar RM'}
                          </button>
                        )}
                        <input
                          type="text"
                          className="mono"
                          placeholder="Pedido (Ej: PD -00013569)"
                          title="Pedido Siesa de la Obra (Opcional)"
                          value={nuevaOrden.pedido_documento}
                          onChange={e => setNuevaOrden({ ...nuevaOrden, pedido_documento: e.target.value.toUpperCase() })}
                          style={{ flex: 1 }}
                        />
                      </div>

                      {/* Fila 3: Buscador de Cliente */}
                      <Select 
                        options={opcionesClientes}
                        placeholder="Buscar y seleccionar cliente..."
                        isSearchable={true}
                        value={opcionesClientes.find(op => op.value === nuevaOrden.cliente_nombre) || null}
                        onChange={(op) => alSeleccionarCliente(op ? op.value : '')}
                        noOptionsMessage={() => "No se encontraron clientes"}
                        styles={{
                          control: (baseStyles) => ({
                            ...baseStyles,
                            backgroundColor: '#122118',
                            borderColor: '#264030',
                            borderRadius: '10px',
                            color: 'white',
                            minHeight: '40px'
                          }),
                          singleValue: (baseStyles) => ({ ...baseStyles, color: 'white' }),
                          input: (baseStyles) => ({ ...baseStyles, color: 'white' }),
                          menu: (baseStyles) => ({ ...baseStyles, backgroundColor: '#122118', zIndex: 9999 }),
                          option: (baseStyles, state) => ({
                            ...baseStyles,
                            backgroundColor: state.isFocused ? '#0B5D2A' : '#122118',
                            color: 'white'
                          })
                        }}
                      />

                      {/* Fila 4: Dirección Multi-Obra y Placa */}
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <input 
                          type="text" 
                          placeholder={
                            obrasDelClienteActivo.length > 0
                              ? `Dirección / Obra (${obrasDelClienteActivo.length} guardada(s) para este cliente)`
                              : "Dirección / Obra (Se guardará para este Pedido Siesa)"
                          }
                          list="lista-obras-cliente"
                          value={nuevaOrden.direccion} 
                          onChange={e => setNuevaOrden({...nuevaOrden, direccion: e.target.value})} 
                          style={{ flex: 2 }} 
                        />
                        <datalist id="lista-obras-cliente">
                          {obrasDelClienteActivo.map((item, idx) => (
                            <option key={idx} value={item.direccion}>
                              {item.origen}
                            </option>
                          ))}
                        </datalist>

                        <input 
                          type="text" 
                          placeholder="Placa (Ej: LFL553)" 
                          required
                          list="lista-placas"
                          value={nuevaOrden.vehiculo_placa} 
                          onChange={e => setNuevaOrden({...nuevaOrden, vehiculo_placa: e.target.value.toUpperCase()})} 
                          style={{ flex: 1 }} 
                        />
                        <datalist id="lista-placas">
                          {vehiculos.map(v => <option key={v.placa} value={v.placa} />)}
                        </datalist>
                      </div>

                      {/* Fila 5: Conductor(es) y Auxiliar(es) Operativo(s) */}
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <input
                          type="text"
                          placeholder="Conductor(es) (Ej: Juan Pérez)"
                          value={nuevaOrden.conductores}
                          onChange={e => setNuevaOrden({ ...nuevaOrden, conductores: e.target.value })}
                          style={{ flex: 1 }}
                        />
                        <input
                          type="text"
                          placeholder="Auxiliar(es) (Ej: Carlos Soto)"
                          value={nuevaOrden.auxiliares}
                          onChange={e => setNuevaOrden({ ...nuevaOrden, auxiliares: e.target.value })}
                          style={{ flex: 1 }}
                        />
                      </div>

                      {/* Fila 6: Fecha, Cantidad de Baños y Kits de Insumo */}
                      <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                        <input
                          type="date"
                          required
                          value={nuevaOrden.fecha}
                          onChange={e => setNuevaOrden({ ...nuevaOrden, fecha: e.target.value })}
                          style={{ flex: 1.5 }}
                        />
                        <input
                          type="number"
                          min="1"
                          placeholder="Baños"
                          title="Cantidad de Baños / Unidades"
                          required
                          value={nuevaOrden.cantidad_unidades}
                          onChange={e => {
                            const cant = parseInt(e.target.value) || 1
                            const llevaKits = nuevaOrden.linea_servicio === 'Aseo Sanitario' || nuevaOrden.linea_servicio === 'Instalación de Baños'
                            setNuevaOrden({
                              ...nuevaOrden,
                              cantidad_unidades: cant,
                              kits_programados: llevaKits ? cant : 0
                            })
                          }}
                          style={{ flex: 1 }}
                        />
                        {(nuevaOrden.linea_servicio === 'Aseo Sanitario' || nuevaOrden.linea_servicio === 'Instalación de Baños') && (
                          <input
                            type="number"
                            min="0"
                            placeholder="Kits"
                            title="Kits de Insumo (1 Kit = 2 Papeles + 1 Químico)"
                            value={nuevaOrden.kits_programados}
                            onChange={e => setNuevaOrden({ ...nuevaOrden, kits_programados: Math.max(0, parseInt(e.target.value) || 0) })}
                            style={{ flex: 1 }}
                          />
                        )}
                      </div>

                      {nuevaOrden.linea_servicio !== 'Aseo Industrial' && (
                        <div className="muted small" style={{ fontSize: '11.5px' }}>
                          {nuevaOrden.linea_servicio === 'Retiro de Baños' ? (
                            <span>🟠 <b>Retiro de Obra:</b> Se descontarán <b>{nuevaOrden.cantidad_unidades} baño(s)</b> del inventario activo de esta obra (<b>0 Kits consumidos</b> · 1 foto por baño).</span>
                          ) : (
                            <span> <b>Insumos asignados:</b> {nuevaOrden.kits_programados} Kit(s) = <b>{nuevaOrden.kits_programados * 2} Rollos Papel Higiénico</b> + <b>{nuevaOrden.kits_programados} Químico(s)</b></span>
                          )}
                        </div>
                      )}

                      <div style={{ display: 'flex', gap: '8px' }}>
                        {ordenEditandoId && (
                          <button className="btn sec sm" type="button" onClick={cancelarEdicionOrden} style={{ flex: 1 }}>Cancelar</button>
                        )}
                        <button className="btn sm" type="submit" style={{ flex: 2 }}>
                          {ordenEditandoId ? '💾 Guardar Cambios en Orden' : 'Programar Ruta'}
                        </button>
                      </div>
                    </form>
                  </div>
                </div>
              )}

              {/* TABLA PENDIENTES */}
              <div className="card">
                <div className="row">
                  <div className="lbl">Rutas Pendientes por Ejecutar</div>
                  <span className="chip">{ordenesPendientes.length} En Tablero</span>
                </div>
                {cargandoOrdenes ? <div className="muted small">Cargando...</div> : (
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead><tr><th>C.O. / N° RM</th><th>Fecha</th><th>Cliente / Obra y Detalle</th><th>Vehículo / Insumos</th><th>Acciones</th></tr></thead>
                      <tbody>
                        {ordenesPendientes.length === 0 ? <tr><td colSpan="5" className="muted small" style={{textAlign:'center'}}>No hay resultados.</td></tr> : (
                          ordenesPendientes.map(ord => {
                            const kitsOrd = ord.kits_programados !== undefined && ord.kits_programados !== null ? ord.kits_programados : ord.cantidad_unidades
                            return (
                              <tr key={ord.id}>
                                <td style={{fontWeight: '600'}} className="mono">
                                  <span className="chip" style={{ fontSize: '11px', padding: '2px 7px', marginBottom: '3px' }}>C.O. {ord.centro_operacion || '001'}</span><br/>
                                  {ord.numero_rm}<br/>
                                  <span className="muted small">{ord.pedido_documento || 'Manual'}</span>
                                </td>
                                <td>{ord.fecha}</td>
                                <td>
                                  <b>{ord.cliente_nombre}</b>
                                  {ord.direccion ? (
                                    <div className="muted small">📍 {ord.direccion}</div>
                                  ) : (
                                    <div className="small" style={{ color: '#F59E0B', fontWeight: '600' }}>
                                      📍 Sin dirección de obra (Asignar en Editar)
                                    </div>
                                  )}
                                  {ord.sitio && <div className="muted small">{ord.sitio}</div>}
                                </td>
                                <td className="mono">
                                  {ord.vehiculo_placa ? (
                                    <b>{ord.vehiculo_placa}</b>
                                  ) : (
                                    <span className="chip warn" style={{ fontSize: '11px', padding: '2px 7px' }}>⚠️ Asignar Placa</span>
                                  )}
                                  {' · '}
                                  <span className="muted small">
                                    {ord.linea_servicio === 'Aseo Industrial'
                                      ? '🏭 Industrial'
                                      : ord.linea_servicio === 'Instalación de Baños'
                                        ? `Instalar ${ord.cantidad_unidades} Baño(s) ·  ${kitsOrd} Kit(s)`
                                        : ord.linea_servicio === 'Retiro de Baños'
                                          ? `Retirar ${ord.cantidad_unidades} Baño(s) · 0 Kits`
                                          : `${ord.cantidad_unidades} Baño(s) ·  ${kitsOrd} Kit(s)`}
                                  </span>
                                  {(ord.conductores || ord.auxiliares) && (
                                    <div className="muted small" style={{ fontFamily: 'var(--sans)', marginTop: '2px' }}>
                                       {ord.conductores || 'S/C'} {ord.auxiliares ? `/ Aux: ${ord.auxiliares}` : ''}
                                    </div>
                                  )}
                                </td>
                                <td>
                                  {ord.estado === 'Anulada' ? (
                                    <span className="chip warn">Anulada (RM Quemado)</span>
                                  ) : puedeEditarOperacion ? (
                                    <div style={{ display: 'flex', gap: '6px' }}>
                                      <button onClick={() => iniciarEdicionOrden(ord)} className="btn sec sm" style={{ padding: '0 10px', minHeight: '32px' }}>✏️ Editar</button>
                                      <button onClick={() => anularOrden(ord.id, ord.numero_rm)} className="btn sm" style={{ background: '#C2410C', padding: '0 10px', minHeight: '32px' }}>Anular</button>
                                    </div>
                                  ) : (
                                    <span className="chip">Programada</span>
                                  )}
                                </td>
                              </tr>
                            )
                          })
                        )}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* TABLA EJECUTADAS */}
              <div className="card">
                <div className="row">
                  <div className="lbl">Historial de Remisiones Ejecutadas (Backup PDFs y Conciliación)</div>
                  <span className="chip good">{historialRemisiones.length} Cerradas</span>
                </div>
                {cargandoOrdenes ? <div className="muted small">Cargando...</div> : (
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead><tr><th>C.O. / N° RM</th><th>Cliente / Detalle Ejecutado</th><th>Vehículo / Cuadrilla</th><th>Fecha Cierre</th><th>Soporte y Envío</th></tr></thead>
                      <tbody>
                        {historialRemisiones.length === 0 ? <tr><td colSpan="5" className="muted small" style={{textAlign:'center'}}>No hay remisiones cerradas en este filtro.</td></tr> : (
                          historialRemisiones.map(rem => (
                            <tr key={rem.id}>
                              <td className="mono" style={{fontWeight: '600'}}>
                                <span className="chip" style={{ fontSize: '11px', padding: '2px 7px', marginBottom: '3px' }}>C.O. {rem.centro_operacion || '001'}</span><br/>
                                {rem.numero_rm}
                              </td>
                              <td>
                                <b>{rem.cliente}</b>
                                {rem.observaciones && <div className="muted small">{rem.observaciones}</div>}
                                {rem.alertas && <div className="small" style={{ color: '#D97706', fontWeight: '600' }}>⚠️ {rem.alertas}</div>}
                              </td>
                              <td>
                                <span className="mono" style={{ fontWeight: '600' }}>{rem.vehiculo_placa}</span>
                                {(rem.conductores || rem.auxiliares) && (
                                  <div className="muted small">
                                     <b>Cond:</b> {rem.conductores || 'N/A'}<br/>
                                     <b>Aux:</b> {rem.auxiliares || 'N/A'}
                                  </div>
                                )}
                              </td>
                              <td>{rem.hora_final ? new Date(rem.hora_final).toLocaleString() : 'N/A'}</td>
                              <td>
                                {rem.pdf_url ? (
                                  <div style={{ display: 'flex', gap: '6px' }}>
                                    <a 
                                      href={`${API_BASE}/${rem.pdf_url}`} 
                                      target="_blank" 
                                      rel="noopener noreferrer" 
                                      className="btn sm" 
                                      style={{ minHeight: '32px', padding: '0 10px', textDecoration: 'none', fontSize: '13px' }}
                                    >
                                       Ver PDF
                                    </a>
                                    <button
                                      onClick={() => reenviarCorreo(rem.numero_rm)}
                                      className="btn sec sm"
                                      style={{ minHeight: '32px', padding: '0 10px', fontSize: '13px' }}
                                    >
                                      📧 Reenviar
                                    </button>
                                  </div>
                                ) : (
                                  <span className="chip good">{rem.estado}</span>
                                )}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

            </div>
          )}

{/* ================= NUEVO MÓDULO DEDICADO: INVENTARIO EN CAMPO Y KITS ================= */}
          {vistaActual === 'inventario' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>

              {/* BARRA SUPERIOR DE FILTROS E INDICADORES DEL INVENTARIO */}
              <div className="card">
                <div className="filter-bar">
                  <input
                    type="text"
                    className="search-input"
                    placeholder="🔍 Buscar en inventario por Cliente, Pedido (PD-...), Ubicación o Comercial..."
                    value={busquedaInventario}
                    onChange={e => setBusquedaInventario(e.target.value)}
                  />
                  <select
                    value={filtroCO}
                    onChange={e => setFiltroCO(e.target.value)}
                    style={{ width: '155px', flex: '0 0 auto' }}
                  >
                    <option value="">Todos los C.O.</option>
                    {LISTA_CO.map(co => <option key={co.codigo} value={co.codigo}>C.O. {co.nombre}</option>)}
                  </select>
                  <select
                    value={filtroComercialInv}
                    onChange={e => setFiltroComercialInv(e.target.value)}
                    style={{ width: '240px', flex: '0 0 auto' }}
                  >
                    <option value="">👤 Todos los Comerciales</option>
                    {(inventarioBanos.comerciales_disponibles || []).map(com => (
                      <option key={com} value={com}>
                        {com.toUpperCase().includes('BAMOCOL') ? 'BAMOCOL (Venta Directa)' : com}
                      </option>
                    ))}
                  </select>
                </div>

                <div style={{ display: 'flex', gap: '10px', marginTop: '12px', flexWrap: 'wrap' }}>
                  <span className="chip good" style={{ fontSize: '14px', padding: '6px 14px', fontWeight: '700' }}>
                     {totalBanosFiltrados} Baño(s) Asignados en Servicio
                  </span>
                  <span className="chip" style={{ fontSize: '13px', padding: '6px 14px' }}>
                    🏗️ {obrasInventarioFiltradas.length} Obra(s) / Pedido(s) Activos
                  </span>
                  <span className="chip" style={{ fontSize: '13px', padding: '6px 14px' }}>
                     {new Set(obrasInventarioFiltradas.map(o => o.cliente_nombre)).size} Cliente(s) Activos
                  </span>
                </div>
              </div>

              {/* TABLA PRINCIPAL DE INVENTARIO DE BAÑOS EN CAMPO */}
              <div className="card">
                <div className="row" style={{ marginBottom: '6px' }}>
                  <div>
                    <div className="lbl"> Control de Baños Instalados por Cliente y Obra (Pedido Siesa)</div>
                    <span className="muted small">
                      Resumen consolidado por obra activa con fechas de instalación, último aseo, ubicación y comercial.
                    </span>
                  </div>
                </div>

                <div>
                  <table style={{ width: '100%', tableLayout: 'fixed', borderCollapse: 'collapse' }}>
                    <thead>
                      <tr>
                        <th style={{ width: '25%' }}>Cliente / Pedido Obra</th>
                        <th style={{ width: '13%', textAlign: 'center' }}>Baños Asignados</th>
                        <th style={{ width: '19%' }}>Instalación / Últ. Aseo</th>
                        <th style={{ width: '19%' }}>Ubicación Instalada</th>
                        <th style={{ width: '14%' }}>Comercial Asignado</th>
                        <th style={{ width: '10%', textAlign: 'right' }}>Acciones</th>
                      </tr>
                    </thead>
                    <tbody>
                      {obrasInventarioFiltradas.length === 0 ? (
                        <tr>
                          <td colSpan="6" className="muted small" style={{ textAlign: 'center', padding: '20px' }}>
                            No se encontraron baños en servicio con los filtros seleccionados.
                          </td>
                        </tr>
                      ) : (
                        obrasInventarioFiltradas.map(obra => {
                          const comRaw = obra.comercial_asignado || 'Sin asignar'
                          const nombreComercialLimpio = comRaw.toUpperCase().includes('BAMOCOL')
                            ? ' BAMOCOL (Directo)'
                            : comRaw

                          return (
                            <tr key={obra.clave_obra} style={{ verticalAlign: 'middle' }}>
                              {/* Columna 1: Cliente, Pedido y Teléfono */}
                              <td style={{ whiteSpace: 'normal', wordBreak: 'break-word', paddingRight: '10px' }}>
                                <div style={{ fontWeight: '700', fontSize: '13.5px', lineHeight: '1.3', color: '#F3F4F6' }}>
                                  {obra.cliente_nombre}
                                </div>
                                <div className="mono muted small" style={{ marginTop: '4px', whiteSpace: 'nowrap' }}>
                                  C.O. {obra.centro_operacion} · <b style={{ color: '#A7F3D0' }}>{obra.pedido_documento}</b>
                                </div>
                                {obra.telefono && obra.telefono !== 'No registrado' && (
                                  <div className="muted small" style={{ marginTop: '2px', whiteSpace: 'nowrap' }}>
                                    📞 {obra.telefono}
                                  </div>
                                )}
                              </td>

                              {/* Columna 2: Baños Asignados (Sin partir línea) */}
                              <td style={{ textAlign: 'center', whiteSpace: 'nowrap' }}>
                                <span
                                  className="chip good"
                                  style={{
                                    fontSize: '13px',
                                    fontWeight: '700',
                                    padding: '5px 12px',
                                    whiteSpace: 'nowrap'
                                  }}
                                >
                                   {obra.banos_activos} Baño(s)
                                </span>
                              </td>

                              {/* Columna 3: Fechas y RM (En 3 renglones limpios sin partir guiones) */}
                              <td className="mono small" style={{ whiteSpace: 'nowrap' }}>
                                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                                  <div style={{ whiteSpace: 'nowrap' }}>
                                     <b>Inicio:</b> {obra.fecha_instalacion}
                                  </div>
                                  <div className="muted" style={{ whiteSpace: 'nowrap' }}>
                                     <b>Últ. Aseo:</b> {obra.ultima_fecha}
                                  </div>
                                  <div className="muted" style={{ fontSize: '11.5px', whiteSpace: 'nowrap' }}>
                                     Ref: <b>{obra.ultima_rm}</b>
                                  </div>
                                  {obra.dias_sin_servicio > 10 && (
                                    <div>
                                      <span className="chip warn" style={{ fontSize: '10.5px', padding: '1px 7px', whiteSpace: 'nowrap' }}>
                                        ⚠️ {obra.dias_sin_servicio} días sin aseo
                                      </span>
                                    </div>
                                  )}
                                </div>
                              </td>

                              {/* Columna 4: Ubicación Instalada */}
                              <td style={{ whiteSpace: 'normal', wordBreak: 'break-word', paddingRight: '8px' }}>
                                {obra.direccion ? (
                                  <div style={{ fontSize: '13px', lineHeight: '1.35' }}>
                                    📍 {obra.direccion}
                                  </div>
                                ) : (
                                  <div className="small" style={{ color: '#F59E0B', fontWeight: '600', lineHeight: '1.3' }}>
                                    📍 Sin ubicación<br/>
                                    <span className="muted" style={{ fontWeight: '400', fontSize: '11.5px' }}>(Asignar en orden)</span>
                                  </div>
                                )}
                              </td>

                              {/* Columna 5: Comercial Asignado */}
                              <td style={{ whiteSpace: 'normal' }}>
                                <div
                                  style={{
                                    background: 'rgba(11, 93, 42, 0.35)',
                                    border: '1px solid #1E462D',
                                    borderRadius: '8px',
                                    padding: '5px 9px',
                                    fontSize: '11.5px',
                                    fontWeight: '600',
                                    lineHeight: '1.3',
                                    color: '#D1FAE5',
                                    display: 'inline-block'
                                  }}
                                >
                                  {nombreComercialLimpio}
                                </div>
                              </td>

                              {/* Columna 6: Botones de Acción */}
                              <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                                {puedeEditarOperacion && (
                                  <div style={{ display: 'flex', flexDirection: 'column', gap: '5px', alignItems: 'flex-end' }}>
                                    <button
                                      type="button"
                                      className="btn sec sm"
                                      onClick={() => programarMovimientoDesdeInventario(obra, 'Instalación de Baños')}
                                      style={{ minHeight: '28px', width: '92px', padding: '0 8px', fontSize: '12px', color: '#86EFAC', borderColor: '#15803D' }}
                                    >
                                        Instalar
                                    </button>
                                    <button
                                      type="button"
                                      className="btn sec sm"
                                      onClick={() => programarMovimientoDesdeInventario(obra, 'Retiro de Baños')}
                                      style={{ minHeight: '28px', width: '92px', padding: '0 8px', fontSize: '12px', color: '#FBBF24', borderColor: '#B45309' }}
                                    >
                                        Retirar
                                    </button>
                                  </div>
                                )}
                              </td>
                            </tr>
                          )
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* TABLA DE CONTROL DE KITS E INSUMOS POR VEHÍCULO */}
              <div className="card">
                <div className="row">
                  <div className="lbl"> Control de Kits e Insumos por Vehículo (1 Kit = 2 Papeles + 1 Químico)</div>
                  <span className="chip good">{resumenKits.length} Vehículo(s) con Movimientos</span>
                </div>
                <div style={{ overflowX: 'auto' }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Placa Vehículo</th>
                        <th>RMs Cerradas</th>
                        <th>Kits Despachados (Siesa)</th>
                        <th>Kits Entregados (Real)</th>
                        <th>Papel Higiénico Gastado</th>
                        <th>Químico Gastado</th>
                        <th>Kits Sobrantes en Camión</th>
                      </tr>
                    </thead>
                    <tbody>
                      {resumenKits.length === 0 ? (
                        <tr>
                          <td colSpan="7" className="muted small" style={{ textAlign: 'center' }}>
                            Aún no hay remisiones cerradas para contabilizar gasto de kits por vehículo.
                          </td>
                        </tr>
                      ) : (
                        resumenKits.map(item => (
                          <tr key={item.vehiculo_placa}>
                            <td className="mono" style={{ fontWeight: '700' }}>🚛 {item.vehiculo_placa}</td>
                            <td className="mono">{item.remisiones_atendidas}</td>
                            <td className="mono">{item.kits_programados} Kit(s)</td>
                            <td className="mono"><b>{item.kits_entregados} Kit(s)</b></td>
                            <td className="mono">{item.papel_higienico_unidades} Rollos</td>
                            <td className="mono">{item.quimico_unidades} Unid.</td>
                            <td>
                              {item.kits_sobrantes_en_carro > 0 ? (
                                <span className="chip warn">⚠️ Sobran {item.kits_sobrantes_en_carro} Kit(s)</span>
                              ) : (
                                <span className="chip good">Al día (0 sobrantes)</span>
                              )}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

            </div>
          )}

          {/* ================= MÓDULO DE CLIENTES ================= */}
          {vistaActual === 'clientes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {puedeEditarOperacion && (
                <div
                  id="form-cliente"
                  className="card"
                  style={{
                    border: clienteEditandoId ? '2px solid #58A618' : undefined,
                    boxShadow: clienteEditandoId ? '0 0 16px rgba(88, 166, 24, 0.25)' : undefined
                  }}
                >
                  <div className="lbl" style={{ color: clienteEditandoId ? '#A3E635' : undefined }}>
                    {clienteEditandoId ? '✏️ Editando Cliente (Cruce exacto con Siesa)' : 'Registrar Nuevo Cliente'}
                  </div>
                  <form onSubmit={manejarEnvioCliente} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                    <div className="grid2">
                      <label className="field">Razón Social (Igual a Siesa) <input required value={nuevoCliente.nombre} onChange={e => setNuevoCliente({...nuevoCliente, nombre: e.target.value})} placeholder="Ej. CLARIOS ANDINA S.A.S" /></label>
                      <label className="field">NIT <input required value={nuevoCliente.nit} onChange={e => setNuevoCliente({...nuevoCliente, nit: e.target.value})} placeholder="Ej. 900.123.456-7" /></label>
                    </div>
                    <div className="grid2">
                      <label className="field">Correo(s) del Cliente (Permite varios separados por ;) <input required type="text" value={nuevoCliente.correo} onChange={e => setNuevoCliente({...nuevoCliente, correo: e.target.value})} placeholder="recepcion@cliente.com; facturacion@cliente.com" /></label>
                      <label className="field">Teléfono / Celular Tercero (Visible en App) <input value={nuevoCliente.telefono} onChange={e => setNuevoCliente({...nuevoCliente, telefono: e.target.value})} placeholder="Ej. 315 000 0000" /></label>
                    </div>
                    <label className="field">Dirección Sede Principal (Opcional si maneja múltiples obras por Pedido) <input value={nuevoCliente.direccion} onChange={e => setNuevoCliente({...nuevoCliente, direccion: e.target.value})} placeholder="Dirección principal o fiscal" /></label>
                    
                    <div className="banner info" style={{ display: 'block' }}><b>Asignación Comercial (Segundo destinatario del PDF)</b></div>
                    <div className="grid2">
                      <label className="field">Nombre Comercial (Nombre vendedor Siesa) <input value={nuevoCliente.nombre_comercial} onChange={e => setNuevoCliente({...nuevoCliente, nombre_comercial: e.target.value})} placeholder="Ej. ACOSTA ARIAS MONICA IVONNE" /></label>
                      <label className="field">Correo Comercial <input type="email" value={nuevoCliente.correo_comercial} onChange={e => setNuevoCliente({...nuevoCliente, correo_comercial: e.target.value})} placeholder="comercial@bamocol.com" /></label>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                      {clienteEditandoId && (
                        <button className="btn sec sm" type="button" onClick={cancelarEdicionCliente}>Cancelar Edición</button>
                      )}
                      <button className="btn sm" type="submit">
                        {clienteEditandoId ? '💾 Actualizar Datos del Cliente' : 'Guardar Cliente'}
                      </button>
                    </div>
                  </form>
                </div>
              )}

              <div className="card" style={{ flex: 1 }}>
                <div className="row">
                  <div className="lbl">Directorio Activo ({clientesFiltrados.length})</div>
                  <input 
                    type="text" 
                    placeholder="🔍 Buscar cliente o comercial..." 
                    value={busquedaCliente} 
                    onChange={e => setBusquedaCliente(e.target.value)} 
                    style={{ width: '260px' }}
                  />
                </div>
                {cargandoClientes ? <div className="muted small">Cargando...</div> : (
                  <div>
                    <table style={{ width: '100%', tableLayout: 'fixed' }}>
                      <thead>
                        <tr>
                          <th style={{ width: '25%' }}>Razón Social</th>
                          <th style={{ width: '16%' }}>Teléfono / Sede</th>
                          <th style={{ width: '26%' }}>Correo Cliente</th>
                          <th style={{ width: '21%' }}>Comercial Asignado</th>
                          <th style={{ width: '110px', textAlign: 'right' }}>Acción</th>
                        </tr>
                      </thead>
                      <tbody>
                        {clientesFiltrados.length === 0 ? (
                          <tr>
                            <td colSpan="5" className="muted small" style={{ textAlign: 'center' }}>
                              No hay clientes registrados.
                            </td>
                          </tr>
                        ) : (
                          clientesFiltrados.map(cli => (
                            <tr key={cli.id}>
                              <td style={{ fontWeight: '500', whiteSpace: 'normal', wordBreak: 'break-word' }}>
                                {cli.nombre}<br/>
                                <span className="mono muted small">{cli.nit}</span>
                              </td>
                              <td style={{ whiteSpace: 'normal', wordBreak: 'break-word' }}>
                                {cli.telefono || 'No registrado'}<br/>
                                <span className="muted small">{cli.direccion || 'Por Pedido (Multi-Obra)'}</span>
                              </td>
                              <td style={{ whiteSpace: 'normal', wordBreak: 'break-all', fontSize: '13px' }}>
                                {cli.correo}
                              </td>
                              <td style={{ whiteSpace: 'normal' }}>
                                <span
                                  className="chip"
                                  style={{
                                    whiteSpace: 'normal',
                                    display: 'inline-block',
                                    lineHeight: '1.25',
                                    textAlign: 'left'
                                  }}
                                >
                                  {cli.nombre_comercial || 'Sin asignar'}
                                </span>
                                {cli.correo_comercial && (
                                  <div className="muted small" style={{ marginTop: '4px', wordBreak: 'break-all' }}>
                                    📧 {cli.correo_comercial}
                                  </div>
                                )}
                              </td>
                              <td style={{ textAlign: 'right' }}>
                                {puedeEditarOperacion && (
                                  <button
                                    className="btn sec sm"
                                    style={{ minHeight: '32px', padding: '0 10px' }}
                                    onClick={() => iniciarEdicionCliente(cli)}
                                  >
                                    ✏️ Editar
                                  </button>
                                )}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ================= MÓDULO DE VEHÍCULOS ================= */}
          {vistaActual === 'vehiculos' && puedeEditarOperacion && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div className="card">
                <div className="lbl">Registrar Vehículo a la Flota</div>
                <form onSubmit={manejarEnvioVehiculo} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div className="grid2">
                    <label className="field">Placa <input required className="mono" value={nuevoVehiculo.placa} onChange={e => setNuevoVehiculo({...nuevoVehiculo, placa: e.target.value.toUpperCase()})} placeholder="VKK768" /></label>
                    <label className="field">Sucursal <select value={nuevoVehiculo.sucursal} onChange={e => setNuevoVehiculo({...nuevoVehiculo, sucursal: e.target.value})}><option value="CALI">001 - Cali</option><option value="BOGOTA">002 - Bogotá</option><option value="AGUACHICA">005/006 - Aguachica</option></select></label>
                  </div>
                  <div className="grid2">
                    <label className="field">Marca <input required value={nuevoVehiculo.marca} onChange={e => setNuevoVehiculo({...nuevoVehiculo, marca: e.target.value})} placeholder="Ej. Chevrolet" /></label>
                    <label className="field">Línea <input required value={nuevoVehiculo.linea_vehiculo} onChange={e => setNuevoVehiculo({...nuevoVehiculo, linea_vehiculo: e.target.value})} placeholder="Ej. NHR" /></label>
                  </div>
                  <div className="grid2">
                    <label className="field">Tipo de Vehículo
                      <select value={nuevoVehiculo.tipo} onChange={e => setNuevoVehiculo({...nuevoVehiculo, tipo: e.target.value})}>
                        <option value="Bañero">Bañero (Aseo Sanitario)</option>
                        <option value="Septiquero">Septiquero (Aseo Industrial)</option>
                        <option value="Aquatec">Aquatec</option>
                      </select>
                    </label>
                  </div>
                  <div className="grid2">
                    <label className="field">Cap. Desechos (m³) <input required type="number" step="0.1" value={nuevoVehiculo.capacidad_desechos_m3} onChange={e => setNuevoVehiculo({...nuevoVehiculo, capacidad_desechos_m3: parseFloat(e.target.value)})} /></label>
                    <label className="field">Cap. Agua (m³) <input required type="number" step="0.1" value={nuevoVehiculo.capacidad_agua_m3} onChange={e => setNuevoVehiculo({...nuevoVehiculo, capacidad_agua_m3: parseFloat(e.target.value)})} /></label>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button className="btn sm" type="submit">Registrar Vehículo</button>
                  </div>
                </form>
              </div>

              <div className="card">
                <div className="row">
                  <div className="lbl">Flota Registrada</div>
                  <span className="chip">{vehiculos.length} Vehículos</span>
                </div>
                <table>
                  <thead><tr><th>Placa</th><th>Detalles</th><th>Capacidad</th><th>Estado</th></tr></thead>
                  <tbody>
                    {vehiculos.map(v => (
                      <tr key={v.placa}>
                        <td className="mono" style={{fontWeight: '600'}}>{v.placa}</td>
                        <td><span className="muted small">{v.tipo} · {v.marca} {v.linea_vehiculo}</span></td>
                        <td className="mono small">{v.capacidad_desechos_m3} / {v.capacidad_agua_m3}</td>
                        <td><span className="chip good">{v.estado}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* ================= MÓDULO DE USUARIOS Y ROLES ================= */}
          {vistaActual === 'usuarios' && usuarioActivo.rol === 'ADMIN' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div className="card">
                <div className="lbl">Crear Nuevo Usuario del Sistema</div>
                <form onSubmit={manejarCrearUsuario} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div className="grid2">
                    <label className="field">Nombre de Usuario (Login) <input required value={nuevoUsuario.username} onChange={e => setNuevoUsuario({...nuevoUsuario, username: e.target.value.toLowerCase()})} placeholder="Ej: karol.comercial" /></label>
                    <label className="field">Nombre Completo <input required value={nuevoUsuario.nombre_completo} onChange={e => setNuevoUsuario({...nuevoUsuario, nombre_completo: e.target.value})} placeholder="Ej: RODRIGUEZ RENGIFO KAROL LIZETTE" /></label>
                  </div>
                  <div className="grid2">
                    <label className="field">Correo Electrónico (Recibe PDFs si es comercial) <input required type="email" value={nuevoUsuario.correo} onChange={e => setNuevoUsuario({...nuevoUsuario, correo: e.target.value})} placeholder="usuario@bamocol.com" /></label>
                    <label className="field">Contraseña Inicial <input required type="password" value={nuevoUsuario.password} onChange={e => setNuevoUsuario({...nuevoUsuario, password: e.target.value})} placeholder="Mínimo 6 caracteres" /></label>
                  </div>
                  <label className="field">Rol de Acceso en BAMOCOL
                    <select value={nuevoUsuario.rol} onChange={e => setNuevoUsuario({...nuevoUsuario, rol: e.target.value})}>
                      <option value="OPERACIONES">OPERACIONES (Programar rutas, subir Excel, editar clientes)</option>
                      <option value="CONSULTA">CONSULTA - Cartera / Comercial (Ver PDFs, exportar Excel, reenviar correos)</option>
                      <option value="ADMIN">ADMIN (Control total y gestión de usuarios)</option>
                    </select>
                  </label>
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button className="btn sm" type="submit">Crear Usuario</button>
                  </div>
                </form>
              </div>

              <div className="card">
                <div className="lbl">Usuarios Registrados ({usuarios.length})</div>
                <table>
                  <thead><tr><th>Usuario</th><th>Nombre Completo</th><th>Correo</th><th>Rol</th><th>Acción</th></tr></thead>
                  <tbody>
                    {usuarios.map(u => (
                      <tr key={u.id}>
                        <td className="mono" style={{fontWeight: '600'}}>@{u.username}</td>
                        <td>{u.nombre_completo}</td>
                        <td>{u.correo}</td>
                        <td><span className="chip good">{u.rol}</span></td>
                        <td>
                          {u.username !== 'admin' && (
                            <button className="btn sec sm" onClick={() => eliminarUsuario(u.id, u.username)} style={{ minHeight: '30px', padding: '0 10px', color: '#FB923C' }}>Eliminar</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* HERRAMIENTA DE LIMPIEZA POST-PILOTO PARA EL ADMINISTRADOR */}
              <div className="card" style={{ borderColor: '#9A3412' }}>
                <div className="row">
                  <div>
                    <div className="lbl" style={{ color: '#FB923C' }}>🧹 Mantenimiento Post-Prueba Piloto</div>
                    <span className="muted small">
                      Usa este botón cuando termines la prueba piloto con el primer vehículo para borrar las órdenes y remisiones de prueba sin perder tus Clientes, Vehículos ni Usuarios.
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn sm"
                    style={{ background: '#C2410C' }}
                    onClick={reiniciarDatosPiloto}
                  >
                    🧹 Limpiar Órdenes y RMs de Prueba Piloto
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* ================= MÓDULO MI CUENTA ================= */}
          {vistaActual === 'cuenta' && (
            <div className="card" style={{ maxWidth: '520px' }}>
              <div className="lbl">Actualizar Mi Contraseña</div>
              <form onSubmit={manejarCambioClave} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <label className="field">Contraseña Actual
                  <input required type="password" value={cambioClave.password_actual} onChange={e => setCambioClave({...cambioClave, password_actual: e.target.value})} />
                </label>
                <label className="field">Nueva Contraseña
                  <input required type="password" value={cambioClave.password_nueva} onChange={e => setCambioClave({...cambioClave, password_nueva: e.target.value})} />
                </label>
                <button className="btn sm" type="submit">Guardar Nueva Contraseña</button>
              </form>
            </div>
          )}

        </div>
      </main>
    </div>
  )
}

export default App