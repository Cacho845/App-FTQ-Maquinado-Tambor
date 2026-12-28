import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import json
import io
import urllib.parse
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

# Librerías para PDF 4-en-1 y QR
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
import qrcode

# Librería opcional para leer código de barras desde foto
try:
    from PIL import Image
    from pyzbar.pyzbar import decode as zbar_decode
    PYZBAR_DISPONIBLE = True
except Exception:
    PYZBAR_DISPONIBLE = False

# =========================================================
# CONFIGURACIÓN GENERAL Y BLOQUEO DE TECLADO MÓVIL
# =========================================================
st.set_page_config(page_title="Liberación Tarima x Tarima", page_icon="📦", layout="centered")

st.markdown(
    """
    <style>
    div[data-baseweb="select"] input {
        pointer-events: none !important;
        caret-color: transparent !important;
        user-select: none !important;
        -webkit-user-select: none !important;
        opacity: 0 !important;
        width: 0px !important;
    }
    </style>
    """,
    unsafe_allow_html=True
)

components.html(
    """
    <script>
    const doc = window.parent.document;
    const win = window.parent;
    if (!win._bloqueoNativoTeclado) {
        const origFocus = win.HTMLElement.prototype.focus;
        win.HTMLElement.prototype.focus = function() {
            if (this.tagName === 'INPUT' && this.closest('div[data-baseweb="select"]')) {
                this.setAttribute('readonly', 'readonly');
                this.setAttribute('inputmode', 'none');
                return;
            }
            return origFocus.apply(this, arguments);
        };
        const blindarInputs = () => {
            doc.querySelectorAll('div[data-baseweb="select"] input').forEach(inp => {
                inp.setAttribute('readonly', 'readonly');
                inp.setAttribute('inputmode', 'none');
                inp.setAttribute('tabindex', '-1');
            });
        };
        const observer = new MutationObserver(blindarInputs);
        observer.observe(doc.body, { childList: true, subtree: true });
        blindarInputs();
        win._bloqueoNativoTeclado = true;
    }
    </script>
    """,
    height=0,
    width=0
)

# =========================================================
# CATÁLOGOS DE PLANTA
# =========================================================
ZONA_HORARIA_MX = ZoneInfo("America/Mexico_City")
NOMBRE_HOJA_NUEVA = "Tarima_x_Tarima"
NOMBRE_PARTE_CONTENCION = "CONTENCIÓN (10130746)"

LINEAS = ["1", "2", "3A", "3B"]

CAPACIDAD_PALLET = {
    "107150": 20,
    "107453": 20,
    "107193": 19,
    "107638": 15,
    "107164": 25,
    "10130750": 20,
    "10130754": 25,
    "10130748": 20,
    "10130746": 15,
    "10130752": 19,
    "M0304": 20
}

INSPECTORES = [
    "Seleccionar...",
    "Eladio García",
    "Valeria Neria",
    "Sebastián Rosales",
    "Armando Rosales",
    "Alexis Hernández",
    "Itzel Juárez",
    "Berenice Hernández",
    "Otro"
]

DEFECTOS_OP60 = {
    "1601": "Marca de pintura (Molde de fundición)",
    "1602": "Fracturas/Uniones",
    "1603": "Rechupes",
    "1604": "Falta de material",
    "1605": "Inclusión escoria",
    "1606": "Erosión",
    "1607": "Golpes",
    "1608": "Leyendas incompletas o faltantes",
    "1609": "Gas",
    "1610": "Inclusión de arena",
    "1611": "Exceso de material",
    "1612": "Esmerilado sin granallar",
    "1626": "Falla en balanceo por peso (sin corte)",
    "1650": "Oxido en casting",
    "2613": "Caída",
    "2614": "Piloto cerrado",
    "2615": "Piloto abierto",
    "2616": "Pista cerrada",
    "2617": "Pista abierta",
    "2618": "Ovalamiento / Conicidad",
    "2619": "Espesor de brida",
    "2620": "Ajuste por ingeniería",
    "2621": "Golpes / incrustación",
    "2622": "Marcaje de fecha juliana incorrecto",
    "2623": "Cinturón abierto",
    "2624": "Cinturón cerrado",
    "2627": "Falla en balanceo por peso (con corte)",
    "2628": "Profundidad de corte en balanceo",
    "2629": "Corte con escalón o mayor a 120°",
    "2630": "Doble corte en balanceo ≠ 180°",
    "2631": "Falla en ajuste",
    "2632": "Vibración / Rugosidad",
    "2633": "Barrenado incompleto",
    "2634": "Diámetro de ranura fuera de especificación",
    "2635": "Posición de barrenos NG",
    "2636": "Altura fuera de especificación",
    "2637": "Inserto roto",
    "2638": "Falla en chaflán",
    "2639": "Rayas en pista",
    "2640": "Rayas en brida",
    "2641": "Oxido",
    "2642": "Runout",
    "2644": "Falla en balanceo TRU TURN",
    "2645": "Pieza sin estatus",
    "2646": "Falla en pintura",
    "2648": "Marcaje de fecha juliana ilegible",
    "2649": "Marcaje de fecha juliana incompleto",
    "2651": "Marcaje de fecha juliana encimado"
}

ENCABEZADOS_HOJA = [
    "Fecha", "Turno", "Inspector", "#Parte", "Pzas_x_Pallet",
    "Tarimas", "1era revisión", "2da revisión", "Rechazado",
    "Descripcion_Defecto", "Cod_Defecto", "Hoja_Verde", "Hoja_Amarilla",
    "Hoja_Blanca", "Hora", "Linea", "Material_Doc_SAP", "Estatus_Final",
    "CHK_NP_Unico", "CHK_NP_Estampado", "CHK_Inhibidor", "CHK_Dimensional",
    "CHK_Visual_Maq_Fund", "CHK_Visual_Pintura", "CHK_Estiba_Pack",
    "Comentarios", "Impresa"
]

# =========================================================
# FUNCIONES AUXILIARES
# =========================================================
def obtener_fecha_turno_hora():
    """
    Turnos exactos:
    - Turno 1: 07:00 a 14:59
    - Turno 2: 15:00 a 22:29
    - Turno 3: 22:30 a 06:59 (de 00:00 a 06:59 cuenta con la fecha en que inició el turno)
    """
    ahora = datetime.now(ZONA_HORARIA_MX)
    hora_actual = ahora.time()
    hora_str = ahora.strftime("%H:%M")

    # Si es entre 00:00 y 06:59, la fecha operativa es la del día anterior
    if hora_actual < dtime(7, 0):
        fecha_dt = ahora - timedelta(days=1)
    else:
        fecha_dt = ahora

    fecha_str = fecha_dt.strftime("%d/%m/%Y")

    if dtime(7, 0) <= hora_actual < dtime(15, 0):
        turno = "1"
    elif dtime(15, 0) <= hora_actual < dtime(22, 30):
        turno = "2"
    else:
        turno = "3"

    return fecha_str, turno, hora_str

def generar_pdf_etiquetas_4_en_1(lista_etiquetas):
    """Genera un PDF tamaño Carta con 1, 2, 3 o 4 etiquetas F-QA-04-010-Rev B en cuadrícula 2x2."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    page_w, page_h = letter

    margen_x = 6 * mm
    margen_y = 6 * mm
    ancho_etq = (page_w - 2 * margen_x) / 2
    alto_etq = (page_h - 2 * margen_y) / 2

    # Líneas punteadas de corte al centro
    c.setDash(3, 3)
    c.setStrokeColorRGB(0.5, 0.5, 0.5)
    c.line(page_w / 2, 0, page_w / 2, page_h)
    c.line(0, page_h / 2, page_w, page_h / 2)
    c.setDash()
    c.setStrokeColorRGB(0, 0, 0)

    posiciones = [
        (margen_x, page_h - margen_y - alto_etq),                  # Superior izquierda
        (margen_x + ancho_etq, page_h - margen_y - alto_etq),      # Superior derecha
        (margen_x, margen_y),                                      # Inferior izquierda
        (margen_x + ancho_etq, margen_y)                           # Inferior derecha
    ]

    for i, etq in enumerate(lista_etiquetas[:4]):
        x0, y0 = posiciones[i]
        pad = 3 * mm
        w = ancho_etq - 2 * pad
        h = alto_etq - 2 * pad
        x = x0 + pad
        y = y0 + pad

        c.setLineWidth(1.2)
        c.rect(x, y, w, h)

        c.setFont("Helvetica-BoldOblique", 8)
        c.drawString(x + 3 * mm, y + h - 7 * mm, "MAT FOUNDRY")
        c.setFont("Helvetica", 6)
        c.drawString(x + 3 * mm, y + h - 9.8 * mm, "MEXICO")

        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(x + w * 0.56, y + h - 8.5 * mm, "PRODUCTO APROBADO")

        c.setFont("Helvetica-Bold", 8)
        c.drawString(x + w - 24 * mm, y + h - 14.5 * mm, f"Línea: {etq['linea']}")
        c.line(x + w - 15 * mm, y + h - 15.2 * mm, x + w - 3 * mm, y + h - 15.2 * mm)

        c.setFont("Helvetica-Bold", 8)
        c.drawString(x + 4 * mm, y + h - 22 * mm, f"Fecha:  {etq['fecha']}")
        c.line(x + 15 * mm, y + h - 23 * mm, x + w * 0.58, y + h - 23 * mm)

        c.drawString(x + w * 0.65, y + h - 22 * mm, f"TURNO: {etq['turno']}")
        c.line(x + w * 0.77, y + h - 23 * mm, x + w - 4 * mm, y + h - 23 * mm)

        c.drawString(x + 4 * mm, y + h - 31 * mm, f"No. PARTE:  {etq['modelo']}")
        c.line(x + 21 * mm, y + h - 32 * mm, x + w * 0.58, y + h - 32 * mm)

        c.drawString(x + w * 0.65, y + h - 31 * mm, f"HORA: {etq['hora']}")
        c.line(x + w * 0.75, y + h - 32 * mm, x + w - 4 * mm, y + h - 32 * mm)

        c.setFont("Helvetica-Bold", 7)
        c.drawString(x + 4 * mm, y + h - 41 * mm, "PIEZA FUNDICIÓN / CASTING")
        c.ellipse(x + 42 * mm, y + h - 42.5 * mm, x + 50 * mm, y + h - 37.5 * mm, fill=0)

        c.drawString(x + 54 * mm, y + h - 41 * mm, "PIEZA MAQUINADA")
        c.ellipse(x + 79 * mm, y + h - 42.5 * mm, x + 87 * mm, y + h - 37.5 * mm, fill=1)

        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(x + 4 * mm, y + h - 55 * mm, "CANTIDAD DE PIEZAS:")
        c.rect(x + 34 * mm, y + h - 61 * mm, 24 * mm, 13 * mm)
        c.setFont("Helvetica-Bold", 16)
        c.drawCentredString(x + 46 * mm, y + h - 56.5 * mm, str(etq["cantidad"]))

        c.setFont("Helvetica-Bold", 7)
        c.drawString(x + 60 * mm, y + h - 55 * mm, "LOTE/SAP:")
        c.rect(x + 60 * mm, y + h - 65 * mm, w - 63 * mm, 8.5 * mm)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(x + 60 * mm + (w - 63 * mm) / 2, y + h - 62 * mm, etq["material_doc"])

        qr_data = f"{etq['modelo']}|{etq['cantidad']}|T{etq['turno']}|L{etq['linea']}|{etq['fecha']} {etq['hora']}|SAP:{etq['material_doc']}|{etq['inspector']}"
        qr_img = qrcode.make(qr_data)
        qr_buf = io.BytesIO()
        qr_img.save(qr_buf, format="PNG")
        qr_buf.seek(0)
        c.drawImage(ImageReader(qr_buf), x + w - 26 * mm, y + 18 * mm, width=22 * mm, height=22 * mm)

        c.setFont("Helvetica-Bold", 7)
        c.drawString(x + 4 * mm, y + 32 * mm, "COMENTARIOS:")
        coment = (etq.get("comentarios") or "").strip()
        c.setFont("Helvetica", 7)
        c.drawString(x + 4 * mm, y + 27 * mm, coment[:42])
        c.line(x + 4 * mm, y + 25.5 * mm, x + w - 29 * mm, y + 25.5 * mm)
        c.drawString(x + 4 * mm, y + 21 * mm, f"Mat. Doc SAP: {etq['material_doc']}")
        c.line(x + 4 * mm, y + 19.5 * mm, x + w - 29 * mm, y + 19.5 * mm)

        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(x + 4 * mm, y + 11 * mm, "INSPECTOR DE CALIDAD:")
        c.setFont("Helvetica", 8)
        c.drawString(x + 38 * mm, y + 11 * mm, etq["inspector"])
        c.line(x + 36 * mm, y + 9.5 * mm, x + w - 4 * mm, y + 9.5 * mm)

        c.setFont("Helvetica-Bold", 6)
        c.drawCentredString(x + w * 0.62, y + 6.5 * mm, "NOMBRE Y FIRMA")
        c.drawRightString(x + w - 3 * mm, y + 2.5 * mm, "F-QA-04-010-Rev B")

    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.getvalue()

def leer_codigo_de_barras(uploaded_img):
    if not PYZBAR_DISPONIBLE or uploaded_img is None:
        return None
    try:
        img = Image.open(uploaded_img)
        resultados = zbar_decode(img)
        if resultados:
            return resultados[0].data.decode("utf-8").strip()
    except Exception:
        return None
    return None

def obtener_etiquetas_pendientes(ws):
    """Lee de Google Sheets todas las tarimas OK con Impresa = 'NO' para no perder la cola al recargar."""
    try:
        valores = ws.get_all_values()
        if len(valores) <= 1:
            return []
        headers = valores[0]
        if "Impresa" not in headers:
            return []
        pendientes = []
        idx_imp = headers.index("Impresa")
        idx_est = headers.index("Estatus_Final")
        for num_fila, row in enumerate(valores[1:], start=2):
            row_padded = row + [""] * (len(headers) - len(row))
            if row_padded[idx_est] == "OK" and row_padded[idx_imp].strip().upper() == "NO":
                pendientes.append({
                    "row_num": num_fila,
                    "fecha": row_padded[0],
                    "turno": row_padded[1],
                    "inspector": row_padded[2],
                    "modelo": row_padded[3],
                    "cantidad": row_padded[6] if row_padded[6] != "0" else row_padded[7],
                    "hora": row_padded[14],
                    "linea": row_padded[15],
                    "material_doc": row_padded[16],
                    "comentarios": row_padded[25]
                })
        return pendientes
    except Exception:
        return []

def construir_mensaje_whatsapp(fecha, turno, inspector, resumen_modelos, total_lib, h_verde, h_amarilla, total_pzas_rech, tarimas_h_blanca):
    lineas = [
        "\U0001F4E6 *REPORTE DE LIBERACIÓN Y CONTENCIÓN*",
        f"\U0001F4C5 *Fecha:* {fecha} | \U0001F552 *Turno:* {turno}",
        f"\U0001F477 *Inspector:* {inspector}"
    ]

    if resumen_modelos:
        lineas.extend(["", "\U0001F4CB *Tarimas Liberadas por Modelo:*"])
        for mod, datos in resumen_modelos.items():
            if datos["tarimas_lib"] > 0:
                lineas.append(f"\u25AA *#{mod}:* {datos['tarimas_lib']} tarimas ({datos['pzas_lib']} pzas)")
            elif datos["pzas_rech"] > 0:
                lineas.append(f"\u25AA *#{mod}:* 0 tarimas liberadas ({datos['pzas_rech']} pzas rechazadas)")

    lineas.extend([
        "",
        f"\u2705 *Total Tarimas Liberadas:* {total_lib}",
        f"\U0001F7E2 *Hojas Verdes (Pend. SAP):* {h_verde}",
        f"\U0001F7E1 *Hojas Amarillas (Pend. Corrección):* {h_amarilla}"
    ])

    if total_pzas_rech > 0:
        lineas.append(f"\u26A0 *Total Piezas Retorno/Rechazo:* {total_pzas_rech}")

    lineas.extend([
        "",
        f"\u2B1C *Contención 10130746 (Hoja Blanca):* {tarimas_h_blanca} tarimas"
    ])
    return "\n".join(lineas)

# =========================================================
# CONEXIÓN A GOOGLE SHEETS (PESTAÑA Tarima_x_Tarima)
# =========================================================
@st.cache_resource(ttl=28800)
def conectar_hoja_tarima_x_tarima():
    SPREADSHEET_ID_TARIMAS = st.secrets["SPREADSHEET_ID_TARIMAS"]
    gcp_data = st.secrets["GCP_SERVICE_ACCOUNT"]
    GCP_CREDS = json.loads(gcp_data) if isinstance(gcp_data, str) else dict(gcp_data)

    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    credentials = Credentials.from_service_account_info(GCP_CREDS, scopes=scopes)
    gc = gspread.authorize(credentials)
    wb = gc.open_by_key(SPREADSHEET_ID_TARIMAS)

    try:
        ws = wb.worksheet(NOMBRE_HOJA_NUEVA)
        # Asegurar encabezado "Impresa" en la columna AA si la hoja ya existía sin él
        header_row = ws.row_values(1)
        if "Impresa" not in header_row:
            ws.update_cell(1, 27, "Impresa")
    except gspread.WorksheetNotFound:
        ws = wb.add_worksheet(title=NOMBRE_HOJA_NUEVA, rows=5000, cols=len(ENCABEZADOS_HOJA))
        ws.append_row(ENCABEZADOS_HOJA, value_input_option="USER_ENTERED")
    return ws

try:
    sheet = conectar_hoja_tarima_x_tarima()
except Exception as e:
    st.error(f"⚠️ Error al conectar con Google Sheets: {e}")
    st.stop()

# =========================================================
# INTERFAZ PRINCIPAL
# =========================================================
st.title("📦 Liberación Tarima x Tarima")
st.caption("Trazabilidad SAP + Checklist F-QA-04-010-Rev B + Impresión 4 en 1")

tab_reg, tab_cont, tab_cierre = st.tabs([
    "📋 1. Registrar Tarima",
    "⬜ 2. Contención (Hoja Blanca)",
    "📲 3. Cierre de Turno / WhatsApp"
])

# =========================================================
# PESTAÑA 1: REGISTRO INDIVIDUAL DE TARIMA
# =========================================================
with tab_reg:
    c_i1, c_i2 = st.columns(2)
    with c_i1:
        inspector = st.selectbox("Inspector de Calidad", INSPECTORES, key="insp_reg")
        if inspector == "Otro":
            inspector = st.text_input("Escribe tu nombre:", key="insp_otro")
    with c_i2:
        linea = st.selectbox("Línea", LINEAS, key="linea_reg")

    # Modo Automático o Extemporáneo (sin tolerancia en turnos)
    modo_tiempo = st.radio(
        "Modo Fecha y Turno:",
        ["⚡ Automático (Ahora)", "✏️ Manual (Extemporáneo)"],
        horizontal=True,
        key="modo_tiempo_reg"
    )

    if modo_tiempo == "⚡ Automático (Ahora)":
        fecha_reg, turno_reg, hora_reg = obtener_fecha_turno_hora()
        st.info(f"📅 **Fecha:** `{fecha_reg}` | 🕒 **Turno:** `{turno_reg}` | ⏰ **Hora:** `{hora_reg}`")
    else:
        c_f, c_t, c_h = st.columns(3)
        with c_f:
            fecha_input = st.date_input("Fecha Operativa", value=datetime.now(ZONA_HORARIA_MX), format="DD/MM/YYYY", key="f_manual")
            fecha_reg = fecha_input.strftime("%d/%m/%Y")
        with c_t:
            turno_reg = st.selectbox("Turno", ["1", "2", "3"], key="t_manual")
        with c_h:
            hora_input = st.time_input("Hora", value=datetime.now(ZONA_HORARIA_MX).time(), key="h_manual")
            hora_reg = hora_input.strftime("%H:%M")

    c_mod, c_rev = st.columns([1.4, 1])
    with c_mod:
        opciones_mod = list(CAPACIDAD_PALLET.keys()) + ["Otro"]
        modelo_sel = st.selectbox("Número de Parte", opciones_mod, key="mod_reg")
        if modelo_sel == "Otro":
            modelo = st.text_input("Nuevo # de Parte:", key="mod_otro").strip().upper()
            pzas_defecto = st.number_input("Capacidad del pallet:", min_value=1, value=20, step=1, key="cap_otro")
        else:
            modelo = modelo_sel
            pzas_defecto = CAPACIDAD_PALLET[modelo_sel]
    with c_rev:
        tipo_rev = st.radio("Revisión:", ["1ra Revisión", "2da Revisión"], horizontal=True, key="tipo_rev")
