import os
import re
from datetime import datetime
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch

os.makedirs("uploads/pdfs", exist_ok=True)

VERDE_OSCURO = colors.HexColor("#0B5D2A")
VERDE_LIMA = colors.HexColor("#58A618")
VERDE_FONDO_SUAVE = colors.HexColor("#EAF4EC")
GRIS_BORDE = colors.HexColor("#C8D6CE")

MAPA_CO = {
    "001": "001 - CALI",
    "002": "002 - BOGOTÁ",
    "005": "005 - AGUACHICA",
    "006": "006 - AGUACHICA"
}

def limpiar_nombre_archivo(texto: str) -> str:
    if not texto:
        return "SIN_DATO"
    limpio = re.sub(r'[^a-zA-Z0-9_-]', '_', str(texto).strip())
    return re.sub(r'_+', '_', limpio).strip('_')[:35]

def crear_pdf_remision(remision_db, linea_servicio: str = "Aseo Sanitario") -> str:
    """Genera el PDF corporativo de BAMOCOL con C.O., Conductores y Auxiliares."""
    fecha_corta = remision_db.hora_final.strftime('%Y-%m-%d') if remision_db.hora_final else datetime.now().strftime('%Y-%m-%d')
    cliente_limpio = limpiar_nombre_archivo(remision_db.cliente)
    servicio_limpio = limpiar_nombre_archivo(linea_servicio)

    co_codigo = getattr(remision_db, "centro_operacion", "001") or "001"
    co_nombre = MAPA_CO.get(co_codigo, f"C.O. {co_codigo}")

    nombre_archivo = f"CO{co_codigo}_{remision_db.numero_rm}_{cliente_limpio}_{servicio_limpio}_{fecha_corta}.pdf"
    ruta_pdf = f"uploads/pdfs/{nombre_archivo}"

    doc = SimpleDocTemplate(
        ruta_pdf,
        pagesize=letter,
        rightMargin=32, leftMargin=32,
        topMargin=32, bottomMargin=32
    )
    elementos = []
    estilos = getSampleStyleSheet()

    estilo_titulo_emp = ParagraphStyle(
        'TituloBamocol',
        parent=estilos['Normal'],
        fontSize=14,
        leading=17,
        textColor=VERDE_OSCURO,
        fontName='Helvetica-Bold'
    )
    estilo_eslogan = ParagraphStyle(
        'EsloganBamocol',
        parent=estilos['Normal'],
        fontSize=10,
        leading=13,
        textColor=VERDE_LIMA,
        fontName='Helvetica-Bold'
    )
    estilo_info_emp = ParagraphStyle(
        'InfoBamocol',
        parent=estilos['Normal'],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#4A5A50")
    )
    estilo_seccion = ParagraphStyle(
        'SeccionBamocol',
        parent=estilos['Heading3'],
        fontSize=11,
        textColor=VERDE_OSCURO,
        spaceBefore=8,
        spaceAfter=6
    )

    # 1. Encabezado Corporativo Enmarcado Completo
    bloque_empresa = [
        Paragraph("BAÑO MÓVIL DE COLOMBIA S.A. - BAMOCOL S.A.", estilo_titulo_emp),
        Paragraph("Aseo Industrial y Sanidad Portátil", estilo_eslogan),
        Paragraph("NIT 805.009.601-8 · Sede Ppal. Cali CL 25 # 6-74 · Tel: (602) 882 1313 · www.bamocol.com", estilo_info_emp)
    ]

    caja_rm = Paragraph(
        f"<font color='#0B5D2A' size='8'><b>C.O. {co_nombre}</b></font><br/>"
        f"<font color='#102118' size='13'><b>{remision_db.numero_rm}</b></font><br/>"
        f"<font color='#58A618' size='8'><b>{linea_servicio.upper()}</b></font>",
        estilos['Normal']
    )

    if os.path.exists("logo_bamocol.png"):
        img_logo = Image("logo_bamocol.png", width=1.3 * inch, height=0.85 * inch)
        tabla_header = Table([[img_logo, bloque_empresa, caja_rm]], colWidths=[1.4 * inch, 4.1 * inch, 1.7 * inch])
    else:
        tabla_header = Table([[bloque_empresa, caja_rm]], colWidths=[5.5 * inch, 1.7 * inch])

    tabla_header.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 1.5, VERDE_OSCURO),
        ('LINEBEFORE', (-1, 0), (-1, 0), 1.5, VERDE_OSCURO),
        ('BACKGROUND', (-1, 0), (-1, 0), VERDE_FONDO_SUAVE),
        ('LINEBELOW', (0, 0), (-1, 0), 3, VERDE_LIMA),
        ('PADDING', (0, 0), (-1, -1), 8),
    ]))
    elementos.append(tabla_header)
    elementos.append(Spacer(1, 0.14 * inch))

    # 2. Tabla de Datos Generales, Cuadrilla Operativa y Detalle
    fecha_hora_str = remision_db.hora_final.strftime('%Y-%m-%d %H:%M') if remision_db.hora_final else "N/A"
    detalle_operativo = remision_db.observaciones if remision_db.observaciones else linea_servicio
    conductores_str = getattr(remision_db, "conductores", "") or "No especificado"
    auxiliares_str = getattr(remision_db, "auxiliares", "") or "No especificado"

    datos_generales = [
        ["Cliente:", Paragraph(f"<b>{remision_db.cliente or 'N/A'}</b>", estilos['Normal']), "Fecha / Hora:", fecha_hora_str],
        ["Sitio / Obra:", Paragraph(str(remision_db.sitio or "En Campo"), estilos['Normal']), "Placa / C.O.:", f"{remision_db.vehiculo_placa or 'N/A'} ({co_nombre})"],
        ["Conductor(es):", Paragraph(str(conductores_str), estilos['Normal']), "Auxiliar(es):", Paragraph(str(auxiliares_str), estilos['Normal'])],
        ["Recibe en Sitio:", Paragraph(str(remision_db.contacto or "Cliente"), estilos['Normal']), "Estado:", str(remision_db.estado or "Cerrada")],
        ["Detalle / Obs.:", Paragraph(str(detalle_operativo), estilos['Normal']), "Línea:", linea_servicio]
    ]

    tabla_datos = Table(datos_generales, colWidths=[1.2 * inch, 2.8 * inch, 1.1 * inch, 2.1 * inch])
    tabla_datos.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), VERDE_FONDO_SUAVE),
        ('BACKGROUND', (2, 0), (2, -1), VERDE_FONDO_SUAVE),
        ('TEXTCOLOR', (0, 0), (0, -1), VERDE_OSCURO),
        ('TEXTCOLOR', (2, 0), (2, -1), VERDE_OSCURO),
        ('GRID', (0, 0), (-1, -1), 0.6, GRIS_BORDE),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('PADDING', (0, 0), (-1, -1), 5),
    ]))
    elementos.append(tabla_datos)
    elementos.append(Spacer(1, 0.14 * inch))

    # 3. Evidencia Fotográfica en Cuadrícula
    elementos.append(Paragraph("EVIDENCIA FOTOGRÁFICA GEORREFERENCIADA", estilo_seccion))
    filas_fotos = []
    fila_actual = []

    for foto in remision_db.fotos:
        if foto.url and os.path.exists(foto.url):
            try:
                img = Image(foto.url, width=3.2 * inch, height=2.15 * inch)
                etiqueta = Paragraph(
                    f"<font color='#0B5D2A'><b>{str(foto.tipo).upper()}</b></font> · GPS: {foto.lat:.5f}, {foto.lon:.5f}",
                    estilos['Normal']
                )
                celda = [etiqueta, Spacer(1, 0.04 * inch), img]
                fila_actual.append(celda)

                if len(fila_actual) == 2:
                    filas_fotos.append(fila_actual)
                    fila_actual = []
            except Exception as e:
                print(f"[WARN] No se pudo incrustar foto {foto.url}: {e}")

    if len(fila_actual) == 1:
        fila_actual.append("")
        filas_fotos.append(fila_actual)

    if filas_fotos:
        tabla_fotos = Table(filas_fotos, colWidths=[3.6 * inch, 3.6 * inch])
        tabla_fotos.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ]))
        elementos.append(tabla_fotos)
    else:
        elementos.append(Paragraph("Sin registro fotográfico adjunto.", estilos['Normal']))

    elementos.append(Spacer(1, 0.1 * inch))

    # 4. Firma del Cliente o Constancia de Servicio sin Encargado
    elementos.append(Paragraph("CONFORMIDAD Y RECEPCIÓN DEL SERVICIO", estilo_seccion))
    firmas_data = []
    for firma in remision_db.firmas:
        if firma.imagen_url and os.path.exists(firma.imagen_url):
            try:
                img_firma = Image(firma.imagen_url, width=2.2 * inch, height=0.95 * inch)
                texto_firma = Paragraph(
                    f"<b>Recibido por:</b> {firma.nombre or 'Cliente en Campo'}<br/>"
                    f"<b>Cédula / NIT:</b> {firma.cedula or 'No registrada'}<br/>"
                    f"<b>Cargo:</b> {firma.cargo or 'Recibe en Obra'} · <b>Fecha/Hora:</b> {fecha_hora_str}<br/>"
                    f"<font size='8' color='#4A5A50'><i>El cliente certifica que el servicio de BAMOCOL S.A. fue realizado a satisfacción.</i></font>",
                    estilos['Normal']
                )
                firmas_data.append([img_firma, texto_firma])
            except Exception as e:
                print(f"[WARN] Error leyendo firma {firma.imagen_url}: {e}")
        else:
            sello_contingencia = Paragraph(
                "<font color='#B45309'><b>SERVICIO EJECUTADO<br/>SIN FIRMA EN SITIO</b></font>",
                estilos['Normal']
            )
            texto_motivo = Paragraph(
                f"<b>Motivo reportado en campo:</b> {firma.sin_firma_motivo or 'Sin encargado en el sitio al momento de la visita.'}<br/>"
                f"<b>Fecha/Hora de visita:</b> {fecha_hora_str}<br/>"
                f"<font size='8' color='#4A5A50'><i>Ejecución validada mediante registro fotográfico con coordenadas GPS y marca de tiempo.</i></font>",
                estilos['Normal']
            )
            firmas_data.append([sello_contingencia, texto_motivo])

    if firmas_data:
        tabla_firmas = Table(firmas_data, colWidths=[2.5 * inch, 4.7 * inch])
        tabla_firmas.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOX', (0, 0), (-1, -1), 0.8, VERDE_OSCURO),
            ('BACKGROUND', (0, 0), (0, -1), VERDE_FONDO_SUAVE),
            ('PADDING', (0, 0), (-1, -1), 8),
        ]))
        elementos.append(tabla_firmas)

    doc.build(elementos)
    return ruta_pdf