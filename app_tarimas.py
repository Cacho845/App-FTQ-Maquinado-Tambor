import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import json
import urllib.parse
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

# =========================================================
# CONFIGURACIÓN Y CATÁLOGOS DE PLANTA
# =========================================================
st.set_page_config(page_title="Liberación de Tarimas", page_icon="📦", layout="centered")

# CSS: Desactiva eventos táctiles y selección directamente en el input oculto de los desplegables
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

# JavaScript: Anula .focus() a nivel de prototipo en inputs de selectbox/multiselect para Android e iOS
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

# Zona horaria oficial para Pachuca, Hidalgo
ZONA_HORARIA_MX = ZoneInfo("America/Mexico_City")

# Capacidad fija de piezas por pallet por modelo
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

# Códigos de defecto ordenados numéricamente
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

NOMBRE_PARTE_CONTENCION = "CONTENCIÓN (10130746)"

def obtener_fecha_y_turno_auto():
    ahora = datetime.now(ZONA_HORARIA_MX)
    hora_actual = ahora.time()
    
    # REGLA DÍA OPERATIVO: De 00:00 a 08:59 hrs la fecha pertenece al día operativo anterior
    if hora_actual < dtime(9, 0):
        fecha_dt = ahora - timedelta(days=1)
    else:
        fecha_dt = ahora
        
    fecha_formateada = fecha_dt.strftime("%d/%m/%Y")
    
    # REGLA DE TURNO CON VENTANA DE TOLERANCIA
    if dtime(9, 0) <= hora_actual < dtime(17, 0):
        turno = "1"
    elif dtime(17, 0) <= hora_actual or hora_actual < dtime(0, 30):
        turno = "2"
    else:
        turno = "3"
        
    return fecha_formateada, turno

def construir_mensaje_whatsapp(fecha, turno, inspector, resumen_modelos, total_lib, h_verde, h_amarilla, total_pzas_rech, tarimas_h_blanca):
    lineas = [
        "\U0001F4E6 *REPORTE DE LIBERACIÓN Y CONTENCIÓN*",
        f"\U0001F4C5 *Fecha:* {fecha} | \U0001F552 *Turno:* {turno}",
        f"\U0001F477 *Inspector:* {inspector}"
    ]
    
    if resumen_modelos:
        lineas.extend([
            "",
            "\U0001F4CB *Tarimas Liberadas por Modelo:*"
        ])
        for mod, datos in resumen_modelos.items():
            if datos["tarimas_lib"] > 0:
                lineas.append(f"\u25AA *#{mod}:* {datos['tarimas_lib']} tarimas ({datos['pzas_lib']} pzas)")
            elif datos["pzas_rech"] > 0:
                lineas.append(f"\u25AA *#{mod}:* 0 tarimas liberadas ({datos['pzas_rech']} pzas rechazadas)")

    lineas.extend([
        "",
        f"\u2705 *Total Tarimas Liberadas:* {total_lib}",
        f"\U0001F7E2 *Hojas Verdes:* {h_verde}",
        f"\U0001F7E1 *Hojas Amarillas:* {h_amarilla}"
    ])
    
    if total_pzas_rech > 0:
        lineas.append(f"\u26A0 *Total Piezas Rechazadas:* {total_pzas_rech}")

    lineas.extend([
        "",
        f"\u2B1C *Contención 10130746 (Hoja Blanca):* {tarimas_h_blanca} tarimas"
    ])
        
    return "\n".join(lineas)

# =========================================================
# CONEXIÓN OPTIMIZADA A GOOGLE SHEETS (8 HORAS EN CACHÉ)
# =========================================================
@st.cache_resource(ttl=28800)
def conectar_google_sheets():
    SPREADSHEET_ID_TARIMAS = st.secrets["SPREADSHEET_ID_TARIMAS"]
    gcp_data = st.secrets["GCP_SERVICE_ACCOUNT"]
    
    if isinstance(gcp_data, str):
        GCP_CREDS = json.loads(gcp_data)
    else:
        GCP_CREDS = dict(gcp_data)

    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    credentials = Credentials.from_service_account_info(GCP_CREDS, scopes=scopes)
    gc = gspread.authorize(credentials)
    return gc.open_by_key(SPREADSHEET_ID_TARIMAS).sheet1

try:
    sheet = conectar_google_sheets()
except Exception as e:
    st.error(f"⚠️ Error al conectar con Google Sheets: {e}")
    st.stop()

# =========================================================
# INTERFAZ DE USUARIO
# =========================================================
st.title("📦 Registro de Liberación de Tarimas")
st.caption("Captura rápida para inspectores de calidad")

# 1. INFORMACIÓN GENERAL
st.subheader("1. Información General")

col_insp, col_modo = st.columns(2)
with col_insp:
    inspector = st.selectbox("Inspector de Calidad", INSPECTORES)
    if inspector == "Otro":
        inspector = st.text_input("Escribe tu nombre:")

with col_modo:
    modo_tiempo = st.radio(
        "Modo Fecha y Turno:",
        ["⚡ Automático (Ahora)", "✏️ Manual (Extemporáneo)"],
        horizontal=True
    )

if modo_tiempo == "⚡ Automático (Ahora)":
    fecha_reg, turno_reg = obtener_fecha_y_turno_auto()
    st.info(f"📅 **Fecha Operativa:** `{fecha_reg}` | 🕒 **Turno Detectado:** `{turno_reg}`")
else:
    col_f, col_t = st.columns(2)
    with col_f:
        fecha_input = st.date_input(
            "Fecha de Inspección", 
            value=datetime.now(ZONA_HORARIA_MX),
            format="DD/MM/YYYY"
        )
        fecha_reg = fecha_input.strftime("%d/%m/%Y")
    with col_t:
        turno_reg = st.selectbox("Turno", ["1", "2", "3"])

st.divider()

# 2. SELECCIÓN DE MODELOS LIBERADOS
st.subheader("2. Selecciona los Números de Parte Inspeccionados")
opciones_modelos = list(CAPACIDAD_PALLET.keys()) + ["Otro"]
modelos_seleccionados = st.multiselect(
    "Puedes elegir varios modelos a la vez (o dejar vacío si solo reportas Hoja Blanca):",
    options=opciones_modelos,
    placeholder="Toca aquí para elegir números de parte..."
)

# Manejo de modelo personalizado ("Otro")
modelos_activos = []
capacidad_dinamica = dict(CAPACIDAD_PALLET)

for mod in modelos_seleccionados:
    if mod == "Otro":
        c_otro_mod, c_otro_cap = st.columns([1.5, 1])
        with c_otro_mod:
            nuevo_modelo = st.text_input("Escribe el nuevo # de Parte:", key="nuevo_modelo_txt").strip().upper()
        with c_otro_cap:
            nueva_cap = st.number_input("Pzas por pallet:", min_value=1, value=20, step=1, key="nueva_cap_num")
        if nuevo_modelo:
            capacidad_dinamica[nuevo_modelo] = nueva_cap
            if nuevo_modelo not in modelos_activos:
                modelos_activos.append(nuevo_modelo)
    else:
        if mod not in modelos_activos:
            modelos_activos.append(mod)

# 3. CAPTURA DETALLADA POR MODELO
registros_capturados = []
resumen_por_modelo = {}
total_tarimas_liberadas = 0
total_piezas_rechazadas = 0

if modelos_activos:
    st.divider()
    st.subheader("3. Conteo de Tarimas y Rechazos por Modelo")

    for modelo in modelos_activos:
        cap_pzas = capacidad_dinamica[modelo]
        resumen_por_modelo[modelo] = {"tarimas_lib": 0, "pzas_lib": 0, "pzas_rech": 0}
        
        with st.expander(f"📌 **Modelo #{modelo}** ({cap_pzas} pzas/pallet)", expanded=True):
            col_t1, col_t2 = st.columns(2)
            
            with col_t1:
                t_paso1 = st.number_input(
                    f"Tarimas Pasaron 1ra Rev. ({modelo})",
                    min_value=0, value=0, step=1, key=f"t1_{modelo}"
                )
            with col_t2:
                t_paso2 = st.number_input(
                    f"Tarimas Pasaron 2da Rev. ({modelo})",
                    min_value=0, value=0, step=1, key=f"t2_{modelo}"
                )

            tarimas_lib_modelo = t_paso1 + t_paso2
            total_tarimas_liberadas += tarimas_lib_modelo
            resumen_por_modelo[modelo]["tarimas_lib"] = tarimas_lib_modelo
            resumen_por_modelo[modelo]["pzas_lib"] = tarimas_lib_modelo * cap_pzas

            # --- SECCIÓN DE RECHAZOS (POR PIEZAS POR DEFECTO O POR TARIMAS) ---
            st.markdown("---")
            col_r_modo, col_r_cant = st.columns([1.2, 1])
            
            with col_r_modo:
                unidad_rechazo = st.radio(
                    f"Captura de rechazo ({modelo}):",
                    ["🔢 Por Piezas", "📦 Por Tarimas"],
                    horizontal=True,
                    key=f"unidad_rech_{modelo}"
                )

            # OPCIÓN A: RECHAZO POR PIEZAS
            if unidad_rechazo == "🔢 Por Piezas":
                with col_r_cant:
                    num_lotes_def = st.number_input(
                        "¿Cuántos defectos distintos hubo?",
                        min_value=0, value=0, step=1,
                        help="Deja en 0 si no hubo piezas rechazadas. Pon 1 si todas las piezas rechazadas tienen el mismo defecto.",
                        key=f"lotes_def_{modelo}"
                    )

                if num_lotes_def > 0:
                    st.warning(f"⚠️ Captura la cantidad de piezas y el defecto para **{modelo}**:")
                    for i in range(1, num_lotes_def + 1):
                        c_pzas, c_cod = st.columns([1, 2])
                        with c_pzas:
                            pzas_rech_lote = st.number_input(
                                f"Piezas Rechazadas #{i}",
                                min_value=1, value=1, step=1,
                                key=f"pzas_r_{modelo}_{i}"
                            )
                        with c_cod:
                            cod_def = st.selectbox(
                                f"Defecto #{i} ({modelo})",
                                options=[""] + list(DEFECTOS_OP60.keys()),
                                format_func=lambda x: f"{x} - {DEFECTOS_OP60[x]}" if x in DEFECTOS_OP60 else "Selecciona defecto...",
                                key=f"def_pzas_{modelo}_{i}"
                            )
                        
                        cod_num = cod_def if cod_def else "Sin seleccionar"
                        desc_def = DEFECTOS_OP60.get(cod_def, "Sin seleccionar") if cod_def else "Sin seleccionar"
                        
                        resumen_por_modelo[modelo]["pzas_rech"] += pzas_rech_lote
                        total_piezas_rechazadas += pzas_rech_lote

                        registros_capturados.append({
                            "Fecha": fecha_reg,
                            "Turno": turno_reg,
                            "Inspector": inspector,
                            "#Parte": modelo,
                            "Pzas_x_Pallet": cap_pzas,
                            "Tarimas": 0,
                            "1era revisión": 0,
                            "2da revisión": 0,
                            "Rechazado": pzas_rech_lote,
                            "Descripcion_Defecto": desc_def,
                            "Cod_Defecto": cod_num
                        })

            # OPCIÓN B: RECHAZO POR TARIMAS COMPLETAS
            else:
                with col_r_cant:
                    t_rech = st.number_input(
                        f"Tarimas Rechazadas ({modelo})",
                        min_value=0, value=0, step=1,
                        key=f"tr_{modelo}"
                    )

                if t_rech > 0:
                    st.warning(f"⚠️ Asigna el código de defecto para las **{t_rech}** tarima(s) rechazada(s):")
                    for i in range(1, t_rech + 1):
                        cod_def = st.selectbox(
                            f"Código de Defecto - Tarima Rechazada #{i} ({modelo})",
                            options=[""] + list(DEFECTOS_OP60.keys()),
                            format_func=lambda x: f"{x} - {DEFECTOS_OP60[x]}" if x in DEFECTOS_OP60 else "Selecciona defecto...",
                            key=f"def_tar_{modelo}_{i}"
                        )
                        cod_num = cod_def if cod_def else "Sin seleccionar"
                        desc_def = DEFECTOS_OP60.get(cod_def, "Sin seleccionar") if cod_def else "Sin seleccionar"
                        
                        resumen_por_modelo[modelo]["pzas_rech"] += cap_pzas
                        total_piezas_rechazadas += cap_pzas

                        registros_capturados.append({
                            "Fecha": fecha_reg,
                            "Turno": turno_reg,
                            "Inspector": inspector,
                            "#Parte": modelo,
                            "Pzas_x_Pallet": cap_pzas,
                            "Tarimas": 1,
                            "1era revisión": 0,
                            "2da revisión": 0,
                            "Rechazado": cap_pzas,
                            "Descripcion_Defecto": desc_def,
                            "Cod_Defecto": cod_num
                        })

            # 1. Fila para Aceptadas en 1ra Revisión
            if t_paso1 > 0:
                registros_capturados.append({
                    "Fecha": fecha_reg,
                    "Turno": turno_reg,
                    "Inspector": inspector,
                    "#Parte": modelo,
                    "Pzas_x_Pallet": cap_pzas,
                    "Tarimas": t_paso1,
                    "1era revisión": t_paso1 * cap_pzas,
                    "2da revisión": 0,
                    "Rechazado": 0,
                    "Descripcion_Defecto": "N/A",
                    "Cod_Defecto": "N/A"
                })

            # 2. Fila para Aceptadas en 2da Revisión
            if t_paso2 > 0:
                registros_capturados.append({
                    "Fecha": fecha_reg,
                    "Turno": turno_reg,
                    "Inspector": inspector,
                    "#Parte": modelo,
                    "Pzas_x_Pallet": cap_pzas,
                    "Tarimas": t_paso2,
                    "1era revisión": 0,
                    "2da revisión": t_paso2 * cap_pzas,
                    "Rechazado": 0,
                    "Descripcion_Defecto": "N/A",
                    "Cod_Defecto": "N/A"
                })

# 4. RESUMEN DE LIBERACIÓN, ETIQUETADO Y CONTENCIÓN (HOJA BLANCA)
st.divider()
st.subheader("4. Etiquetado de Liberación y Contención")

col_tot, col_hv, col_ha = st.columns(3)
with col_tot:
    st.metric(
        label="📦 Total Tarimas Liberadas",
        value=f"{total_tarimas_liberadas}",
        help="Suma automática de tarimas aprobadas en 1ra y 2da revisión."
    )
with col_hv:
    hoja_verde = st.number_input(
        "🟢 Con Hoja Verde",
        min_value=0, value=0, step=1,
        key="cant_hoja_verde"
    )
with col_ha:
    hoja_amarilla = st.number_input(
        "🟡 Con Hoja Amarilla",
        min_value=0, value=0, step=1,
        key="cant_hoja_amarilla"
    )

st.markdown("---")
st.markdown("#### ⬜ Actividad de Contención (Material Emplayado - 10130746)")
hoja_blanca = st.number_input(
    "Tarimas colocadas con Hoja Blanca al final del turno (1 hoja = 1 tarima):",
    min_value=0, value=0, step=1,
    help="Se registrará en una fila exclusiva como CONTENCIÓN (10130746).",
    key="cant_hoja_blanca"
)

# 5. CONFIRMACIÓN Y GUARDADO
st.divider()
st.subheader("5. Confirmar y Registrar en Google Sheets")

# Si se reportaron tarimas de Hoja Blanca, añadir fila exclusiva para CONTENCIÓN (10130746)
if hoja_blanca > 0:
    registros_capturados.append({
        "Fecha": fecha_reg,
        "Turno": turno_reg,
        "Inspector": inspector,
        "#Parte": NOMBRE_PARTE_CONTENCION,
        "Pzas_x_Pallet": CAPACIDAD_PALLET.get("10130746", 15),
        "Tarimas": hoja_blanca,
        "1era revisión": 0,
        "2da revisión": 0,
        "Rechazado": 0,
        "Descripcion_Defecto": "N/A",
        "Cod_Defecto": "N/A"
    })

defectos_pendientes = any(
    r["Rechazado"] > 0 and (r["Cod_Defecto"] == "Sin seleccionar" or r["Descripcion_Defecto"] == "Sin seleccionar")
    for r in registros_capturados
)

if inspector == "Seleccionar..." or not inspector.strip():
    st.error("⚠️ Por favor selecciona tu nombre de inspector en la Sección 1 antes de guardar.")
elif "Otro" in modelos_seleccionados and not any(m not in CAPACIDAD_PALLET for m in modelos_activos):
    st.error("⚠️ Escribe el nuevo número de parte en la Sección 2 antes de continuar.")
elif defectos_pendientes:
    st.error("⚠️ Asigna el código de defecto para todos los rechazos capturados antes de enviar.")
elif len(registros_capturados) == 0:
    st.info("💡 Ingresa al menos 1 tarima liberada, 1 rechazo o tarimas de contención (Hoja Blanca) para registrar.")
else:
    # Asignar Hoja_Verde y Hoja_Amarilla SOLO en la primera fila distinta a CONTENCIÓN (10130746)
    # y Hoja_Blanca SOLO en la fila exclusiva de CONTENCIÓN (10130746)
    etiquetas_regulares_asignadas = False
    for r in registros_capturados:
        if r["#Parte"] == NOMBRE_PARTE_CONTENCION:
            r["Hoja_Verde"] = 0
            r["Hoja_Amarilla"] = 0
            r["Hoja_Blanca"] = hoja_blanca
        else:
            r["Hoja_Blanca"] = 0
            if not etiquetas_regulares_asignadas:
                r["Hoja_Verde"] = hoja_verde
                r["Hoja_Amarilla"] = hoja_amarilla
                etiquetas_regulares_asignadas = True
            else:
                r["Hoja_Verde"] = 0
                r["Hoja_Amarilla"] = 0

    df_resumen = pd.DataFrame(registros_capturados)
    st.dataframe(df_resumen, use_container_width=True)

    if st.button("🚀 Registrar Liberaciones", type="primary", use_container_width=True):
        with st.spinner("Guardando registros en Google Sheets..."):
            try:
                filas_insertar = []
                for r in registros_capturados:
                    fila = [
                        r["Fecha"],
                        r["Turno"],
                        r["Inspector"],
                        r["#Parte"],
                        r["Pzas_x_Pallet"],
                        r["Tarimas"],
                        r["1era revisión"],
                        r["2da revisión"],
                        r["Rechazado"],
                        r["Descripcion_Defecto"],
                        r["Cod_Defecto"],
                        r["Hoja_Verde"],
                        r["Hoja_Amarilla"],
                        r["Hoja_Blanca"]
                    ]
                    filas_insertar.append(fila)

                sheet.append_rows(
                    filas_insertar,
                    value_input_option="USER_ENTERED",
                    table_range="A1"
                )
                
                msg_wa = construir_mensaje_whatsapp(
                    fecha_reg, turno_reg, inspector,
                    resumen_por_modelo, total_tarimas_liberadas,
                    hoja_verde, hoja_amarilla, total_piezas_rechazadas,
                    hoja_blanca
                )
                st.session_state["ultimo_reporte_wa"] = msg_wa
                
                st.balloons()
                st.success("✅ ¡Registros guardados exitosamente en Google Sheets!")
            except Exception as e:
                st.error(f"Error al guardar los datos: {e}")

# Mostrar bloque de envío a WhatsApp una vez guardado el registro
if "ultimo_reporte_wa" in st.session_state:
    st.divider()
    st.subheader("📲 Enviar Resumen al Grupo de WhatsApp")
    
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
