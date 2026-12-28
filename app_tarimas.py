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
    "M0304": 20,
    "653169": 20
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

    c.setDash(3, 3)
    c.setStrokeColorRGB(0.5, 0.5, 0.5)
    c.line(page_w / 2, 0, page_w / 2, page_h)
    c.line(0, page_h / 2, page_w, page_h / 2)
    c.setDash()
    c.setStrokeColorRGB(0, 0, 0)

    posiciones = [
        (margen_x, page_h - margen_y - alto_etq),
        (margen_x + ancho_etq, page_h - margen_y - alto_etq),
        (margen_x, margen_y),
        (margen_x + ancho_etq, margen_y)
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

def construir_mensaje_whatsapp(fecha, turno, inspector, resumen_lineas, resumen_modelos, total_lib, h_verde, h_amarilla, total_pzas_rech, tarimas_h_blanca):
    lineas = [
        "\U0001F4E6 *REPORTE DE CIERRE DE TURNO*",
        f"\U0001F4C5 *Fecha Operativa:* {fecha} | \U0001F552 *Turno:* {turno}",
        f"\U0001F477 *Inspector:* {inspector}"
    ]

    if resumen_lineas:
        lineas.extend(["", "\U0001F3ED *Tarimas Liberadas por Línea:*"])
        for lin, datos in resumen_lineas.items():
            lineas.append(f"\u25AA *Línea {lin}:* {datos['tarimas_lib']} tarimas ({datos['pzas_lib']} pzas)")
            for mod, md in datos.get("modelos", {}).items():
                etq_tar = "tarima" if md["tarimas_lib"] == 1 else "tarimas"
                lineas.append(f"   - #{mod}: {md['tarimas_lib']} {etq_tar} ({md['pzas_lib']} pzas)")

    if resumen_modelos:
        lineas.extend(["", "\U0001F4CB *Total Tarimas por Modelo:*"])
        for mod, datos in resumen_modelos.items():
            if datos["tarimas_lib"] > 0:
                etq_tar = "tarima" if datos["tarimas_lib"] == 1 else "tarimas"
                lineas.append(f"\u25AA *#{mod}:* {datos['tarimas_lib']} {etq_tar} ({datos['pzas_lib']} pzas)")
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
        if ws.col_count < len(ENCABEZADOS_HOJA):
            ws.add_cols(len(ENCABEZADOS_HOJA) - ws.col_count)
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

    cantidad_pzas = st.number_input(
        "Cantidad de piezas en la tarima",
        min_value=1,
        value=pzas_defecto,
        step=1,
        key=f"cant_pzas_tar_{modelo_sel}"
    )

    st.markdown("---")
    st.markdown("#### 📷 Material doc. No (SAP - 10 dígitos)")
    modo_sap = st.radio(
        "¿Cómo deseas ingresar el código SAP?",
        ["📷 Tomar foto al código", "⌨️ Digitar 10 dígitos"],
        horizontal=True,
        key="modo_sap"
    )

    if modo_sap == "📷 Tomar foto al código":
        if PYZBAR_DISPONIBLE:
            foto_sap = st.camera_input("Enfoca el código de barras de la hoja de SAP", key="cam_sap")
            if foto_sap is not None:
                codigo_leido = leer_codigo_de_barras(foto_sap)
                if codigo_leido:
                    solo_digitos = "".join(ch for ch in codigo_leido if ch.isdigit())
                    st.session_state["sap_doc_input"] = solo_digitos[:10]
                    st.success(f"✅ Código detectado: `{solo_digitos[:10]}`")
                else:
                    st.warning("No se detectó el código en la foto. Intenta de nuevo o escríbelo abajo.")
        else:
            st.warning("El lector por cámara (`pyzbar`) no está instalado en el servidor. Digita los 10 dígitos abajo.")

    material_doc = st.text_input(
        "Número de Material Doc. SAP (exactamente 10 dígitos):",
        max_chars=10,
        key="sap_doc_input",
        placeholder="Ej. 4901234567"
    ).strip()

    st.markdown("---")
    st.markdown("#### ✅ Checklist de Liberación")
    marcar_todo = st.toggle("Marcar todo OK", value=False, key="toggle_todo_ok")

    chk1 = st.checkbox("1. Número de parte único en tarima (Sin mezcla)", value=marcar_todo, key="chk1")
    chk2 = st.checkbox("2. Coincidencia de NP estampado vs Rotulado", value=marcar_todo, key="chk2")
    chk3 = st.checkbox("3. Cubierta completa de inhibidor Corrosión", value=marcar_todo, key="chk3")
    chk4 = st.checkbox("4. Dimensional dentro de especificación", value=marcar_todo, key="chk4")
    chk5 = st.checkbox("5. Visual: Maquinado / fundición OK", value=marcar_todo, key="chk5")
    chk6 = st.checkbox("6. Visual pintura en óptimas condiciones", value=marcar_todo, key="chk6")
    chk7 = st.checkbox('7. Estiba segura y "Estándar Pack"', value=marcar_todo, key="chk7")

    st.markdown("---")
    estatus_final = st.radio("Estatus Final de la Tarima:", ["OK", "Retorno"], horizontal=True, key="estatus_final")

    cod_def_sel = "N/A"
    desc_def_sel = "N/A"
    if estatus_final == "Retorno":
        cod_sel = st.selectbox(
            "Código de Defecto (Retorno):",
            options=[""] + list(DEFECTOS_OP60.keys()),
            format_func=lambda x: f"{x} - {DEFECTOS_OP60[x]}" if x in DEFECTOS_OP60 else "Selecciona defecto...",
            key="def_retorno"
        )
        cod_def_sel = cod_sel if cod_sel else "Sin seleccionar"
        desc_def_sel = DEFECTOS_OP60.get(cod_sel, "Sin seleccionar") if cod_sel else "Sin seleccionar"

    comentarios = st.text_input("Comentarios (opcional):", key="coment_tar")

    if st.button("🚀 Guardar Tarima", type="primary", use_container_width=True):
        if inspector == "Seleccionar..." or not inspector.strip():
            st.error("⚠️ Selecciona tu nombre de inspector.")
        elif not modelo:
            st.error("⚠️ Especifica el número de parte.")
        elif len(material_doc) != 10 or not material_doc.isdigit():
            st.error("⚠️ El Material doc. No de SAP debe tener exactamente 10 dígitos numéricos.")
        elif estatus_final == "Retorno" and cod_def_sel == "Sin seleccionar":
            st.error("⚠️ Selecciona un código de defecto para el estatus Retorno.")
        else:
            with st.spinner("Validando y guardando en Google Sheets..."):
                try:
                    col_sap = sheet.col_values(17)
                    if material_doc in col_sap:
                        st.error(f"⛔ El Material doc. No `{material_doc}` ya fue registrado anteriormente.")
                    else:
                        rev1 = cantidad_pzas if (estatus_final == "OK" and tipo_rev == "1ra Revisión") else 0
                        rev2 = cantidad_pzas if (estatus_final == "OK" and tipo_rev == "2da Revisión") else 0
                        rech = cantidad_pzas if estatus_final == "Retorno" else 0
                        estado_impresa = "NO" if estatus_final == "OK" else "N/A"

                        fila = [
                            fecha_reg, turno_reg, inspector, modelo, pzas_defecto,
                            1, rev1, rev2, rech,
                            desc_def_sel, cod_def_sel,
                            0, 0, 0,
                            hora_reg, linea, material_doc, estatus_final,
                            "OK" if chk1 else "NG",
                            "OK" if chk2 else "NG",
                            "OK" if chk3 else "NG",
                            "OK" if chk4 else "NG",
                            "OK" if chk5 else "NG",
                            "OK" if chk6 else "NG",
                            "OK" if chk7 else "NG",
                            comentarios,
                            estado_impresa
                        ]
                        sheet.append_row(fila, value_input_option="USER_ENTERED", table_range="A1")
                        st.success(f"✅ Tarima `{modelo}` (SAP: `{material_doc}`) guardada correctamente.")
                        st.rerun()
                except Exception as e:
                    st.error(f"Error al guardar: {e}")

    st.divider()
    pendientes_imp = obtener_etiquetas_pendientes(sheet)
    n_pend = len(pendientes_imp)
    st.subheader(f"🖨️ Etiquetas Pendientes por Imprimir ({n_pend})")

    if n_pend > 0:
        lote_imprimir = pendientes_imp[:4]
        for idx, etq in enumerate(lote_imprimir, 1):
            st.caption(f"{idx}. **#{etq['modelo']}** | {etq['cantidad']} pzas | Línea {etq['linea']} | SAP: `{etq['material_doc']}`")

        if n_pend >= 4:
            st.success("🎉 ¡Ya tienes 4 etiquetas listas para imprimir en una sola hoja Carta!")
        else:
            st.info(f"Puedes generar el PDF ahora mismo con {n_pend} etiqueta(s) o esperar a juntar 4.")

        pdf_bytes = generar_pdf_etiquetas_4_en_1(lote_imprimir)
        c_pdf1, c_pdf2 = st.columns(2)
        with c_pdf1:
            st.download_button(
                label=f"📄 Descargar PDF ({len(lote_imprimir)} etiqueta(s))",
                data=pdf_bytes,
                file_name=f"etiquetas_{fecha_reg.replace('/', '')}_T{turno_reg}.pdf",
                mime="application/pdf",
                type="primary",
                use_container_width=True
            )
        with c_pdf2:
            if st.button("✅ Marcar como impresas", use_container_width=True):
                try:
                    for etq in lote_imprimir:
                        sheet.update_cell(etq["row_num"], 27, "SI")
                    st.success("Etiquetas marcadas como impresas.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error al actualizar estado: {e}")
    else:
        st.caption("No hay etiquetas pendientes por imprimir.")

# =========================================================
# PESTAÑA 2: CONTENCIÓN HOJA BLANCA (1 EN 1)
# =========================================================
with tab_cont:
    st.subheader("⬜ Registrar Tarima de Contención (10130746)")
    st.caption("Cada registro equivale a 1 tarima con Hoja Blanca.")

    insp_cont = st.selectbox("Inspector", INSPECTORES, key="insp_cont")
    if insp_cont == "Otro":
        insp_cont = st.text_input("Escribe tu nombre:", key="insp_cont_otro")

    cant_blanca = st.number_input("Tarimas con Hoja Blanca a registrar ahora:", min_value=1, value=1, step=1, key="cant_hb_unit")
    fecha_c, turno_c, hora_c = obtener_fecha_turno_hora()

    if st.button("⬜ Guardar Hoja Blanca", type="primary", use_container_width=True):
        if insp_cont == "Seleccionar..." or not insp_cont.strip():
            st.error("⚠️ Selecciona tu nombre de inspector.")
        else:
            try:
                fila_cont = [
                    fecha_c, turno_c, insp_cont, NOMBRE_PARTE_CONTENCION,
                    CAPACIDAD_PALLET.get("10130746", 15), cant_blanca,
                    0, 0, 0, "N/A", "N/A",
                    0, 0, cant_blanca,
                    hora_c, "-", "CONTENCION", "OK",
                    "-", "-", "-", "-", "-", "-", "-",
                    "Contención material emplayado", "N/A"
                ]
                sheet.append_row(fila_cont, value_input_option="USER_ENTERED", table_range="A1")
                st.success(f"✅ Se registró {cant_blanca} tarima(s) de Contención (Hoja Blanca).")
            except Exception as e:
                st.error(f"Error al guardar contención: {e}")

# =========================================================
# PESTAÑA 3: CIERRE DE TURNO Y REPORTE WHATSAPP
# =========================================================
with tab_cierre:
    st.subheader("📲 Cierre de Turno y Reporte para WhatsApp")
    fecha_auto, turno_auto, _ = obtener_fecha_turno_hora()

    c_cf, c_ct, c_ci = st.columns(3)
    with c_cf:
        fecha_rep = st.text_input("Fecha Operativa", value=fecha_auto, key="fecha_rep")
    with c_ct:
        turno_rep = st.selectbox("Turno", ["1", "2", "3"], index=["1", "2", "3"].index(turno_auto), key="turno_rep")
    with c_ci:
        insp_rep = st.selectbox("Inspector", INSPECTORES, key="insp_rep")

    c_hv, c_ha = st.columns(2)
    with c_hv:
        hv_cierre = st.number_input("🟢 Hojas Verdes (Pend. SAP)", min_value=0, value=0, step=1, key="hv_cierre")
    with c_ha:
        ha_cierre = st.number_input("🟡 Hojas Amarillas (Pend. Corrección)", min_value=0, value=0, step=1, key="ha_cierre")

    if st.button("📊 Generar Resumen del Turno", type="primary", use_container_width=True):
        if insp_rep == "Seleccionar...":
            st.error("⚠️ Selecciona el inspector para el reporte.")
        else:
            try:
                datos = sheet.get_all_records()
                df = pd.DataFrame(datos)
                if df.empty:
                    st.warning("Aún no hay registros en la hoja Tarima_x_Tarima.")
                else:
                    df_turno = df[
                        (df["Fecha"].astype(str).str.strip() == str(fecha_rep).strip()) &
                        (df["Turno"].astype(str).str.strip() == str(turno_rep).strip())
                    ].copy()

                    df_reg = df_turno[
                        (df_turno["#Parte"] != NOMBRE_PARTE_CONTENCION) &
                        (df_turno["#Parte"] != "CIERRE_TURNO")
                    ].copy()

                    resumen_lineas = {}
                    resumen_mod = {}
                    total_lib = 0
                    total_rech = 0
                    total_hb = int(pd.to_numeric(df_turno["Hoja_Blanca"], errors="coerce").fillna(0).sum())

                    # Desglose por Línea y Modelo (solo tarimas liberadas OK)
                    df_ok = df_reg[df_reg["Estatus_Final"] == "OK"]
                    for lin, grp in df_ok.groupby("Linea"):
                        lin_str = str(lin).strip()
                        if not lin_str or lin_str == "-":
                            continue
                        t_lin = int(pd.to_numeric(grp["Tarimas"], errors="coerce").fillna(0).sum())
                        p_lin = int(
                            pd.to_numeric(grp["1era revisión"], errors="coerce").fillna(0).sum() +
                            pd.to_numeric(grp["2da revisión"], errors="coerce").fillna(0).sum()
                        )
                        modelos_lin = {}
                        for mod_l, grp_m in grp.groupby("#Parte"):
                            t_ml = int(pd.to_numeric(grp_m["Tarimas"], errors="coerce").fillna(0).sum())
                            p_ml = int(
                                pd.to_numeric(grp_m["1era revisión"], errors="coerce").fillna(0).sum() +
                                pd.to_numeric(grp_m["2da revisión"], errors="coerce").fillna(0).sum()
                            )
                            modelos_lin[str(mod_l)] = {"tarimas_lib": t_ml, "pzas_lib": p_ml}

                        resumen_lineas[lin_str] = {
                            "tarimas_lib": t_lin,
                            "pzas_lib": p_lin,
                            "modelos": modelos_lin
                        }

                    # Total por Modelo
                    for mod, grp in df_reg.groupby("#Parte"):
                        t_lib = int(pd.to_numeric(grp[grp["Estatus_Final"] == "OK"]["Tarimas"], errors="coerce").fillna(0).sum())
                        p_lib = int(
                            pd.to_numeric(grp["1era revisión"], errors="coerce").fillna(0).sum() +
                            pd.to_numeric(grp["2da revisión"], errors="coerce").fillna(0).sum()
                        )
                        p_rech = int(pd.to_numeric(grp["Rechazado"], errors="coerce").fillna(0).sum())
                        resumen_mod[str(mod)] = {"tarimas_lib": t_lib, "pzas_lib": p_lib, "pzas_rech": p_rech}
                        total_lib += t_lib
                        total_rech += p_rech

                    if hv_cierre > 0 or ha_cierre > 0:
                        fila_cierre = [
                            fecha_rep, turno_rep, insp_rep, "CIERRE_TURNO",
                            0, 0, 0, 0, 0, "N/A", "N/A",
                            hv_cierre, ha_cierre, 0,
                            datetime.now(ZONA_HORARIA_MX).strftime("%H:%M"),
                            "-", "-", "CIERRE", "-", "-", "-", "-", "-", "-", "-",
                            "Pendientes fin de turno", "N/A"
                        ]
                        sheet.append_row(fila_cierre, value_input_option="USER_ENTERED", table_range="A1")

                    msg_wa = construir_mensaje_whatsapp(
                        fecha_rep, turno_rep, insp_rep,
                        resumen_lineas, resumen_mod, total_lib,
                        hv_cierre, ha_cierre, total_rech, total_hb
                    )
                    st.session_state["ultimo_reporte_wa"] = msg_wa
                    st.session_state["ultimo_resumen_lineas"] = resumen_lineas
                    st.session_state["ultimo_resumen_modelos"] = resumen_mod
                    st.success("✅ Resumen generado correctamente.")
            except Exception as e:
                st.error(f"Error al leer Google Sheets: {e}")

    # Tablas de vista previa en pantalla
    if "ultimo_resumen_lineas" in st.session_state and st.session_state["ultimo_resumen_lineas"]:
        st.markdown("#### 🏭 Tarimas por Línea y Modelo")
        filas_lin = []
        for lin, d in st.session_state["ultimo_resumen_lineas"].items():
            detalle_mod = ", ".join([
                f"#{m}: {md['tarimas_lib']} tar. ({md['pzas_lib']} pzas)"
                for m, md in d.get("modelos", {}).items()
            ])
            filas_lin.append({
                "Línea": lin,
                "Total Tarimas": d["tarimas_lib"],
                "Total Piezas": d["pzas_lib"],
                "Detalle por Modelo": detalle_mod
            })
        st.dataframe(pd.DataFrame(filas_lin), use_container_width=True, hide_index=True)

    if "ultimo_resumen_modelos" in st.session_state and st.session_state["ultimo_resumen_modelos"]:
        st.markdown("#### 📋 Total Tarimas por Modelo")
        df_mod_view = pd.DataFrame([
            {"#Parte": mod, "Tarimas Liberadas": d["tarimas_lib"], "Piezas Liberadas": d["pzas_lib"], "Piezas Retorno/Rechazo": d["pzas_rech"]}
            for mod, d in st.session_state["ultimo_resumen_modelos"].items()
        ])
        st.dataframe(df_mod_view, use_container_width=True, hide_index=True)

    if "ultimo_reporte_wa" in st.session_state:
        texto_wa = st.session_state["ultimo_reporte_wa"]
        st.code(texto_wa, language=None)
        texto_codificado = urllib.parse.quote(texto_wa.encode("utf-8"))
        url_wa = f"https://api.whatsapp.com/send?text={texto_codificado}"
        st.link_button(
            "📤 Abrir WhatsApp y Enviar al Grupo",
            url=url_wa,
            type="primary",
            use_container_width=True
        )
