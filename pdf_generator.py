import os
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch

# Crear carpeta para los PDFs generados
os.makedirs("uploads/pdfs", exist_ok=True)

def crear_pdf_remision(remision_db) -> str:
    """Genera el PDF con los datos de la base de datos y retorna la ruta del archivo."""
    ruta_pdf = f"uploads/pdfs/{remision_db.numero_rm}.pdf"
    doc = SimpleDocTemplate(ruta_pdf, pagesize=letter)
    elementos = []
    estilos = getSampleStyleSheet()
    
    # 1. Encabezado BAMOCOL
    elementos.append(Paragraph(f"<b>BAÑO MÓVIL DE COLOMBIA S.A. - BAMOCOL S.A.</b>", estilos['Title']))
    elementos.append(Paragraph("NIT 805009601-8 · Sede Ppal. Cali CL 25 6-74 · Tel: 882 1313", estilos['Normal']))
    elementos.append(Spacer(1, 0.2 * inch))
    
    # 2. Datos Generales de la Remisión
    elementos.append(Paragraph(f"<b>REMISIÓN N°: {remision_db.numero_rm}</b>", estilos['Heading2']))
    datos_generales = [
        ["Cliente:", remision_db.cliente, "Sitio:", remision_db.sitio],
        ["Contacto:", remision_db.contacto, "Placa:", remision_db.vehiculo_placa],
        ["Inicio:", str(remision_db.hora_inicial)[:16], "Fin:", str(remision_db.hora_final)[:16]],
        ["Estado:", remision_db.estado, "Alertas:", remision_db.alertas or "Ninguna"]
    ]
    tabla_datos = Table(datos_generales, colWidths=[1*inch, 2.5*inch, 1*inch, 2.5*inch])
    tabla_datos.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.whitesmoke),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
    ]))
    elementos.append(tabla_datos)
    elementos.append(Spacer(1, 0.2 * inch))
    
    # 3. Firmas (Lectura del disco duro local)
    elementos.append(Paragraph("<b>En representación del Cliente:</b>", estilos['Heading3']))
    firmas_data = []
    for firma in remision_db.firmas:
        if firma.imagen_url and os.path.exists(firma.imagen_url):
            # Cargar imagen física
            img = Image(firma.imagen_url, width=2*inch, height=1*inch)
            firmas_data.append([img, f"Nombre: {firma.nombre}\nCargo: {firma.cargo}\nCédula: {firma.cedula}\nAutoriza tratamiento de datos"])
        else:
            firmas_data.append(["SIN FIRMA", f"Motivo: {firma.sin_firma_motivo}"])
            
    if firmas_data:
        tabla_firmas = Table(firmas_data, colWidths=[2.5*inch, 4.5*inch])
        tabla_firmas.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
        elementos.append(tabla_firmas)
        
    elementos.append(Spacer(1, 0.2 * inch))
    
    # 4. Evidencia Fotográfica (Lectura del disco duro local)
    elementos.append(Paragraph("<b>Evidencia Fotográfica:</b>", estilos['Heading3']))
    for foto in remision_db.fotos:
        if os.path.exists(foto.url):
            elementos.append(Paragraph(f"Tipo: {foto.tipo.upper()} (Precisión GPS: ±{foto.precision_m}m)", estilos['Normal']))
            elementos.append(Spacer(1, 0.05 * inch))
            # Cargar foto física manteniendo proporción
            elementos.append(Image(foto.url, width=3.5*inch, height=2.5*inch))
            elementos.append(Spacer(1, 0.1 * inch))
            
    doc.build(elementos)
    return ruta_pdf