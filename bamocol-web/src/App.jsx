import { useState, useEffect } from 'react'
import './index.css'

function App() {
  const [vistaActual, setVistaActual] = useState('ordenes')
  
  // Estados para Órdenes y Remisiones
  const [ordenes, setOrdenes] = useState([])
  const [remisiones, setRemisiones] = useState([])
  const [cargandoOrdenes, setCargandoOrdenes] = useState(false)
  const [importandoExcel, setImportandoExcel] = useState(false)
  const [busquedaRM, setBusquedaRM] = useState('') // Barra de búsqueda

  const [nuevaOrden, setNuevaOrden] = useState({
    fecha: '', linea_servicio: 'Aseo Sanitario', cliente_nombre: '', sitio: '', direccion: '', vehiculo_placa: '', cantidad_unidades: 1
  })

  // Estados para Clientes
  const [clientes, setClientes] = useState([])
  const [cargandoClientes, setCargandoClientes] = useState(false)
  const [nuevoCliente, setNuevoCliente] = useState({
    nombre: '', nit: '', correo: '', telefono: '', direccion: '', nombre_comercial: '', correo_comercial: ''
  })

  // Estados para Vehículos
  const [vehiculos, setVehiculos] = useState([])
  const [cargandoVehiculos, setCargandoVehiculos] = useState(false)
  const [nuevoVehiculo, setNuevoVehiculo] = useState({
    placa: '', sucursal: 'CALI', marca: '', linea_vehiculo: '', tipo: 'Bañero', capacidad_desechos_m3: 0, capacidad_agua_m3: 0
  })

  // Carga inicial
  useEffect(() => {
    if (vistaActual === 'ordenes') cargarTableroPrincipal()
    if (vistaActual === 'clientes') cargarClientes()
    if (vistaActual === 'vehiculos') cargarVehiculos()
  }, [vistaActual])

  const cargarTableroPrincipal = async () => {
    setCargandoOrdenes(true)
    try {
      const [resRem, resOrd, resCli, resVeh] = await Promise.all([
        fetch('http://127.0.0.1:8000/api/remisiones').then(r => r.ok ? r.json() : []),
        fetch('http://127.0.0.1:8000/api/ordenes').then(r => r.ok ? r.json() : []),
        fetch('http://127.0.0.1:8000/api/clientes').then(r => r.ok ? r.json() : []),
        fetch('http://127.0.0.1:8000/api/vehiculos').then(r => r.ok ? r.json() : [])
      ])
      setRemisiones(Array.isArray(resRem) ? resRem : [])
      setOrdenes(Array.isArray(resOrd) ? resOrd : [])
      setClientes(Array.isArray(resCli) ? resCli : [])
      setVehiculos(Array.isArray(resVeh) ? resVeh : [])
    } catch (e) {
      console.error("Error cargando tablero principal:", e)
    }
    setCargandoOrdenes(false)
  }

  const cargarClientes = () => {
    setCargandoClientes(true)
    fetch('http://127.0.0.1:8000/api/clientes').then(r => r.json()).then(data => { setClientes(Array.isArray(data) ? data : []); setCargandoClientes(false) })
  }

  const cargarVehiculos = () => {
    setCargandoVehiculos(true)
    fetch('http://127.0.0.1:8000/api/vehiculos').then(r => r.json()).then(data => { setVehiculos(Array.isArray(data) ? data : []); setCargandoVehiculos(false) })
  }

  // Lógica Excel y Órdenes
  const manejarImportacionExcel = (e) => {
    const file = e.target.files[0];
    if (!file) return;
    setImportandoExcel(true)
    const formData = new FormData();
    formData.append("file", file);

    fetch('http://127.0.0.1:8000/api/ordenes/importar', { method: 'POST', body: formData })
    .then(async res => {
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail)
      alert(data.mensaje)
      cargarTableroPrincipal()
    }).catch(err => alert("Error: " + err.message))
    .finally(() => { setImportandoExcel(false); e.target.value = "" })
  }

  const manejarEnvioOrdenManual = (e) => {
    e.preventDefault()
    fetch('http://127.0.0.1:8000/api/ordenes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(nuevaOrden) })
    .then(async res => { if (!res.ok) throw new Error("Error al guardar"); return res.json() })
    .then(() => { 
      alert("¡Ruta manual programada!")
      setNuevaOrden({ fecha: '', linea_servicio: 'Aseo Sanitario', cliente_nombre: '', sitio: '', direccion: '', vehiculo_placa: '', cantidad_unidades: 1 })
      cargarTableroPrincipal() 
    }).catch(err => alert("Error: " + err.message))
  }

  const anularOrden = (id) => {
    if (window.confirm("¿Está seguro de anular esta remisión? El RM quedará quemado permanentemente.")) {
      fetch(`http://127.0.0.1:8000/api/ordenes/${id}/anular`, { method: 'PUT' })
      .then(async res => { if (!res.ok) throw new Error("Error anulando"); return res.json() })
      .then(data => { alert(data.mensaje); cargarTableroPrincipal() })
      .catch(err => alert("Error: " + err.message))
    }
  }

  const alSeleccionarCliente = (nombreCliente) => {
    const c = clientes.find(c => c.nombre === nombreCliente)
    setNuevaOrden({ ...nuevaOrden, cliente_nombre: nombreCliente, direccion: c ? c.direccion : '' })
  }

  const manejarEnvioCliente = (e) => {
    e.preventDefault()
    fetch('http://127.0.0.1:8000/api/clientes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(nuevoCliente) })
    .then(async res => { if (!res.ok) throw new Error("Error guardando cliente"); return res.json() })
    .then(() => { alert("¡Cliente guardado!"); setNuevoCliente({ nombre: '', nit: '', correo: '', telefono: '', direccion: '', nombre_comercial: '', correo_comercial: '' }); cargarClientes() })
    .catch(err => alert("Error: " + err.message))
  }

  const manejarEnvioVehiculo = (e) => {
    e.preventDefault()
    fetch('http://127.0.0.1:8000/api/vehiculos', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(nuevoVehiculo) })
    .then(async res => { if (!res.ok) throw new Error("Error guardando vehículo"); return res.json() })
    .then(() => { alert("¡Vehículo guardado!"); setNuevoVehiculo({ placa: '', sucursal: 'CALI', marca: '', linea_vehiculo: '', tipo: 'Bañero', capacidad_desechos_m3: 0, capacidad_agua_m3: 0 }); cargarVehiculos() })
    .catch(err => alert("Error: " + err.message))
  }

  // --- Filtros de Búsqueda y Tablas ---
  const termino = busquedaRM.toLowerCase()
  
  // Tabla Arriba: Programadas y Anuladas (oculta Cerradas) + Filtro
  const ordenesPendientes = ordenes.filter(ord => 
    ord.estado !== 'Cerrada' && 
    (ord.numero_rm.toLowerCase().includes(termino) || ord.cliente_nombre.toLowerCase().includes(termino) || (ord.pedido_documento || '').toLowerCase().includes(termino))
  )

  // Tabla Abajo: Historial de Remisiones (Cerradas en App Android) + Filtro
  const historialRemisiones = remisiones.filter(rem => 
    rem.numero_rm.toLowerCase().includes(termino) || rem.cliente.toLowerCase().includes(termino) || rem.vehiculo_placa.toLowerCase().includes(termino)
  )

  return (
    <div className="shell">
      <aside className="aside">
        <div className="eyebrow muted">Dirección de Operaciones</div>
        <h1>Remisión digital BAMOCOL</h1>
        <p>Panel de administración central para la gestión de rutas, clientes y servicios.</p>
        
        <div className="card">
          <div className="lbl">Módulos Administrativos</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <button className={`btn ${vistaActual === 'ordenes' ? '' : 'sec'} sm`} onClick={() => setVistaActual('ordenes')}>Rutas y Órdenes</button>
            <button className={`btn ${vistaActual === 'clientes' ? '' : 'sec'} sm`} onClick={() => setVistaActual('clientes')}>Directorio de Clientes</button>
            <button className={`btn ${vistaActual === 'vehiculos' ? '' : 'sec'} sm`} onClick={() => setVistaActual('vehiculos')}>Flota de Vehículos</button>
          </div>
        </div>
        <p className="small">Conectado a la API Local (FastAPI)</p>
      </aside>

      <main className="app">
        <header className="top">
          <div className="t">
            <span className="e">Panel de Administración</span>
            <span className="h">
              {vistaActual === 'ordenes' && 'Órdenes de Servicio (Programación)'}
              {vistaActual === 'clientes' && 'Gestión de Clientes Corporativos'}
              {vistaActual === 'vehiculos' && 'Asignación de Flota'}
            </span>
          </div>
        </header>

        <div className="body" style={{ overflowY: 'auto' }}>
          
          {/* ================= MÓDULO DE ÓRDENES Y RUTAS ================= */}
          {vistaActual === 'ordenes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              
              {/* BARRA DE BÚSQUEDA */}
              <div className="card" style={{ padding: '12px' }}>
                <input 
                  type="text" 
                  placeholder="🔍 Buscar por N° RM, Pedido, Placa o Cliente..." 
                  value={busquedaRM} 
                  onChange={(e) => setBusquedaRM(e.target.value)} 
                  className="field" 
                  style={{ width: '100%', padding: '12px', fontSize: '15px' }} 
                />
              </div>

              {/* CONTROLES (IMPORTAR Y MANUAL) */}
              <div className="grid2">
                {/* BOTÓN IMPORTAR EXCEL */}
                <div className="card" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
                  <label className="btn" style={{ cursor: 'pointer', width: '100%', textAlign: 'center' }}>
                    {importandoExcel ? 'Procesando Excel...' : '📂 Subir Excel Siesa'}
                    <input type="file" accept=".xlsx, .xls" style={{ display: 'none' }} onChange={manejarImportacionExcel} disabled={importandoExcel} />
                  </label>
                </div>
                
                {/* FORMULARIO MANUAL */}
                <div className="card">
                   <div className="lbl">Programar Ruta Manual</div>
                   <form onSubmit={manejarEnvioOrdenManual} style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                     <select required value={nuevaOrden.cliente_nombre} onChange={e => alSeleccionarCliente(e.target.value)} style={{ padding: '6px' }}>
                        <option value="">Seleccione Cliente...</option>
                        {clientes.map(c => <option key={c.id} value={c.nombre}>{c.nombre}</option>)}
                      </select>
                      <select required value={nuevaOrden.vehiculo_placa} onChange={e => setNuevaOrden({...nuevaOrden, vehiculo_placa: e.target.value})} style={{ padding: '6px' }}>
                        <option value="">Vehículo asignado...</option>
                        {vehiculos.map(v => <option key={v.placa} value={v.placa}>{v.placa}</option>)}
                      </select>
                      <div style={{display:'flex', gap:'6px'}}>
                        <input type="date" required value={nuevaOrden.fecha} onChange={e => setNuevaOrden({...nuevaOrden, fecha: e.target.value})} style={{flex:1}} />
                        <input type="number" min="1" placeholder="Baños" required value={nuevaOrden.cantidad_unidades} onChange={e => setNuevaOrden({...nuevaOrden, cantidad_unidades: parseInt(e.target.value)})} style={{width:'80px'}} />
                      </div>
                      <button className="btn sec sm" type="submit">Programar Manual</button>
                   </form>
                </div>
              </div>

              {/* TABLA PENDIENTES */}
              <div className="card">
                <div className="row">
                  <div className="lbl">Rutas Pendientes por Ejecutar</div>
                  <span className="chip info">{ordenesPendientes.length} Programadas</span>
                </div>
                {cargandoOrdenes ? <div className="muted small">Cargando...</div> : (
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead><tr><th>N° RM / Pedido</th><th>Fecha</th><th>Cliente</th><th>Vehículo / Unidades</th><th>Acción</th></tr></thead>
                      <tbody>
                        {ordenesPendientes.length === 0 ? <tr><td colSpan="5" className="muted small" style={{textAlign:'center'}}>No hay resultados.</td></tr> : (
                          ordenesPendientes.map(ord => (
                            <tr key={ord.id}>
                              <td style={{fontWeight: '500'}} className="mono">{ord.numero_rm} <br/><span className="muted small">{ord.pedido_documento || 'Sin pedido'}</span></td>
                              <td>{ord.fecha}</td>
                              <td>{ord.cliente_nombre}</td>
                              <td className="mono">{ord.vehiculo_placa}<br/><span className="muted small">{ord.cantidad_unidades} Baño(s)</span></td>
                              <td>
                                {ord.estado === 'Anulada' ? (
                                  <span className="chip warn">Anulada</span>
                                ) : (
                                  <button onClick={() => anularOrden(ord.id)} className="btn sm" style={{ backgroundColor: '#C2410C', padding: '0 8px', minHeight: '30px' }}>Anular</button>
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

              {/* TABLA EJECUTADAS (HISTORIAL) */}
              <div className="card">
                <div className="row">
                  <div className="lbl">Historial de Remisiones Ejecutadas</div>
                  <span className="chip good">{historialRemisiones.length} Registros</span>
                </div>
                {cargandoOrdenes ? <div className="muted small">Cargando...</div> : (
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead><tr><th>N° RM</th><th>Cliente</th><th>Vehículo</th><th>Fecha Cierre</th><th>Estado</th></tr></thead>
                      <tbody>
                        {historialRemisiones.length === 0 ? <tr><td colSpan="5" className="muted small" style={{textAlign:'center'}}>No hay remisiones en el historial.</td></tr> : (
                          historialRemisiones.map(rem => (
                            <tr key={rem.id}>
                              <td className="mono" style={{fontWeight: '600'}}>{rem.numero_rm}</td>
                              <td>{rem.cliente}</td>
                              <td className="mono">{rem.vehiculo_placa}</td>
                              <td>{rem.hora_final ? new Date(rem.hora_final).toLocaleString() : 'N/A'}</td>
                              <td><span className={`chip ${rem.estado === 'Cerrada' ? 'good' : 'warn'}`}>{rem.estado}</span></td>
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

          {/* ================= MÓDULO DE CLIENTES ================= */}
          {vistaActual === 'clientes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div className="card">
                <div className="lbl">Registrar Nuevo Cliente</div>
                <form onSubmit={manejarEnvioCliente} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div className="grid2">
                    <label className="field">Razón Social <input required value={nuevoCliente.nombre} onChange={e => setNuevoCliente({...nuevoCliente, nombre: e.target.value})} placeholder="Ej. Constructora Alfa S.A.S" /></label>
                    <label className="field">NIT <input required value={nuevoCliente.nit} onChange={e => setNuevoCliente({...nuevoCliente, nit: e.target.value})} placeholder="Ej. 900.123.456-7" /></label>
                  </div>
                  <div className="grid2">
                    <label className="field">Correo de Facturación <input required type="email" value={nuevoCliente.correo} onChange={e => setNuevoCliente({...nuevoCliente, correo: e.target.value})} placeholder="facturacion@alfa.com" /></label>
                    <label className="field">Teléfono del Cliente <input value={nuevoCliente.telefono} onChange={e => setNuevoCliente({...nuevoCliente, telefono: e.target.value})} placeholder="Opcional" /></label>
                  </div>
                  <label className="field">Dirección <input value={nuevoCliente.direccion} onChange={e => setNuevoCliente({...nuevoCliente, direccion: e.target.value})} placeholder="Dirección principal de facturación" /></label>
                  
                  <div className="banner info" style={{ padding: '8px 12px', marginTop: '8px' }}><b>Asignación Comercial</b></div>
                  <div className="grid2">
                    <label className="field">Nombre Asesor <input value={nuevoCliente.nombre_comercial} onChange={e => setNuevoCliente({...nuevoCliente, nombre_comercial: e.target.value})} placeholder="Ej. Karol" /></label>
                    <label className="field">Correo Asesor <input type="email" value={nuevoCliente.correo_comercial} onChange={e => setNuevoCliente({...nuevoCliente, correo_comercial: e.target.value})} placeholder="comercial@bamocol.com" /></label>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '8px' }}>
                    <button className="btn sm" type="submit">Guardar Cliente</button>
                  </div>
                </form>
              </div>

              <div className="card" style={{ flex: 1, overflowY: 'auto' }}>
                <div className="row">
                  <div className="lbl">Directorio Activo</div>
                  <span className="chip">{Array.isArray(clientes) ? clientes.length : 0} Clientes</span>
                </div>
                {cargandoClientes ? <div className="muted small">Cargando...</div> : (
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead><tr><th>Razón Social</th><th>NIT</th><th>Correo Cliente</th><th>Asesor Asignado</th></tr></thead>
                      <tbody>
                        {(!Array.isArray(clientes) || clientes.length === 0) ? <tr><td colSpan="4" className="muted small" style={{textAlign:'center'}}>No hay clientes registrados.</td></tr> : (
                          clientes.map(cli => (
                            <tr key={cli.id}>
                              <td style={{fontWeight: '500'}}>{cli.nombre}</td><td className="mono muted">{cli.nit}</td><td>{cli.correo}</td><td><span className="chip info">{cli.nombre_comercial || 'Sin asignar'}</span></td>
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
          {vistaActual === 'vehiculos' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div className="card">
                <div className="lbl">Registrar Vehículo a la Flota</div>
                <form onSubmit={manejarEnvioVehiculo} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div className="grid2">
                    <label className="field">Placa <input required className="mono" value={nuevoVehiculo.placa} onChange={e => setNuevoVehiculo({...nuevoVehiculo, placa: e.target.value.toUpperCase()})} placeholder="AAA123" /></label>
                    <label className="field">Sucursal <select value={nuevoVehiculo.sucursal} onChange={e => setNuevoVehiculo({...nuevoVehiculo, sucursal: e.target.value})}><option value="CALI">Cali</option><option value="BOGOTA">Bogotá</option></select></label>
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

              <div className="card" style={{ flex: 1, overflowY: 'auto' }}>
                <div className="row">
                  <div className="lbl">Flota Registrada</div>
                  <span className="chip">{Array.isArray(vehiculos) ? vehiculos.length : 0} Vehículos</span>
                </div>
                {cargandoVehiculos ? <div className="muted small">Cargando...</div> : (
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead><tr><th>Placa</th><th>Detalles</th><th>Capacidad</th><th>Estado</th></tr></thead>
                      <tbody>
                        {(!Array.isArray(vehiculos) || vehiculos.length === 0) ? <tr><td colSpan="4" className="muted small" style={{textAlign:'center'}}>No hay vehículos.</td></tr> : (
                          vehiculos.map(v => (
                            <tr key={v.placa}>
                              <td className="mono" style={{fontWeight: '600'}}>{v.placa}</td>
                              <td><span className="muted small">{v.tipo} · {v.marca} {v.linea_vehiculo}</span></td>
                              <td className="mono small">{v.capacidad_desechos_m3} / {v.capacidad_agua_m3}</td>
                              <td><span className="chip good">{v.estado}</span></td>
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

        </div>
      </main>
    </div>
  )
}

export default App