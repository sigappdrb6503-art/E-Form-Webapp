import dash
from dash import html, dcc
import dash_bootstrap_components as dbc
import datetime
import pytz
from dash.dependencies import Input, Output, State
from dash import ctx
from dash.exceptions import PreventUpdate
import os
from dotenv import load_dotenv
from supabase import create_client, Client
import random
import requests
import logging
import time
from dateutil import parser as date_parser

# Load environment variables from .env file
load_dotenv()

app = dash.Dash(
    __name__,
    external_stylesheets=[
        dbc.themes.FLATLY,
        "/assets/custom.css",
        "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.2/css/all.min.css"  # Tambahkan baris ini!
    ],
    suppress_callback_exceptions=True
)
app.config.suppress_callback_exceptions = True
server = app.server

current_year = datetime.datetime.now().year
tahun_options = [{"label": str(y), "value": str(y)} for y in range(current_year, current_year - 3, -1)]
triwulan_options = [
    {"label": "Triwulan I", "value": "Triwulan I"},
    {"label": "Triwulan II", "value": "Triwulan II"},
    {"label": "Triwulan III", "value": "Triwulan III"},
    {"label": "Triwulan IV", "value": "Triwulan IV"},
]

# === KONFIGURASI SUPABASE & FONNTE ===
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

FONNTE_TOKEN = os.getenv("FONNTE_TOKEN")

OTP_DURATION = 180  # 3 menit dalam detik

# === UTILITY FUNCTIONS ===
def generate_otp():
    """Generate 6-digit OTP code"""
    return "{:06d}".format(random.randint(0, 999999))

def send_wa_fonnte(no_wa, message):
    """Send WhatsApp message via Fonnte API"""
    url = "https://api.fonnte.com/send"
    headers = {"Authorization": FONNTE_TOKEN}
    payload = {
        "target": no_wa,
        "message": message,
        "countryCode": "62",
    }
    try:
        resp = requests.post(url, headers=headers, data=payload, timeout=10)
        return resp.status_code == 200
    except Exception as e:
        logging.error(f"Error sending WhatsApp: {e}")
        return False

def save_otp_to_db(usaha_id, otp_code, expires_at, no_wa):
    """Save OTP to database"""
    now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
    data = {
        "usaha_id": usaha_id,
        "otp_code": otp_code,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "is_verified": False,
        "no_wa": no_wa
    }
    try:
        resp = supabase.table("otp_verifikasi").insert(data).execute()
        return hasattr(resp, "data") and resp.data
    except Exception as e:
        logging.error(f"Error saving OTP: {e}")
        return False

def get_usaha_data(usaha_id):
    """Get usaha and KBLI data by usaha_id"""
    try:
        # Get usaha data
        usaha_resp = supabase.table("usaha").select(
            "usaha_id,nama_usaha,alamat_usaha,kel_usaha_kode,no_wa"
        ).eq("usaha_id", usaha_id).single().execute()
        
        usaha = getattr(usaha_resp, "data", {}) or {}
        if not usaha:
            return None
            
        # Get KBLI data
        kbli_resp = supabase.table("kbli").select(
            "lapus_kode,lapus_ket,kel_usaha_kode,kel_usaha_ket"
        ).eq("kel_usaha_kode", usaha.get("kel_usaha_kode")).single().execute()
        
        kbli = getattr(kbli_resp, "data", {}) or {}
        
        kategori = f"[{kbli.get('lapus_kode','')}] - {kbli.get('lapus_ket','')}" if kbli else ""
        kelompok = f"[{kbli.get('kel_usaha_kode','')}] - {kbli.get('kel_usaha_ket','')}" if kbli else ""
        
        return {
            "usaha_id": usaha.get("usaha_id", ""),
            "nama": usaha.get("nama_usaha", ""),
            "alamat": usaha.get("alamat_usaha", ""),
            "kategori": kategori,
            "kelompok": kelompok,
            "no_wa": usaha.get("no_wa", "")
        }
    except Exception as e:
        logging.error(f"Error getting usaha data: {e}")
        return None

def verify_otp_code(usaha_id, otp_code):
    """Verify OTP code and return verification result"""
    try:
        now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        
        # Get latest OTP for this usaha_id
        resp = supabase.table("otp_verifikasi").select("*").eq(
            "usaha_id", usaha_id
        ).eq("otp_code", otp_code).eq("is_verified", False).order(
            "created_at", desc=True
        ).limit(1).execute()
        
        otp_data = resp.data[0] if hasattr(resp, "data") and resp.data else None
        
        if not otp_data:
            return {"success": False, "message": "Kode OTP yang anda masukkan salah. Cek ulang pesan WhatsApp anda dan masukkan kode OTP yang benar."}
        
        # Check if OTP is expired
        expires_at = date_parser.parse(otp_data["expires_at"])
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=datetime.UTC)
            
        if now > expires_at:
            return {"success": False, "message": "OTP kedaluwarsa. Klik Kirim Ulang Kode.", "expired": True}
        
        # Mark OTP as verified
        supabase.table("otp_verifikasi").update({"is_verified": True}).eq(
            "otp_id", otp_data["otp_id"]
        ).execute()
        
        return {"success": True, "message": "OTP berhasil diverifikasi"}
        
    except Exception as e:
        logging.error(f"Error verifying OTP: {e}")
        return {"success": False, "message": "Terjadi kesalahan saat verifikasi OTP"}

def check_duplicate_submission(usaha_id, tahun, triwulan):
    """Check if submission already exists for usaha_id, tahun, and triwulan"""
    try:
        resp = supabase.table("pendapatan").select("*").eq(
            "usaha_id", usaha_id
        ).eq("tahun", tahun).eq("triwulan", triwulan).execute()
        
        existing_data = resp.data if hasattr(resp, "data") else []
        return len(existing_data) > 0
    except Exception as e:
        logging.error(f"Error checking duplicate submission: {e}")
        return False

def format_ribuan_spasi(val):
    """Format number with space thousands separator"""
    if not val:
        return "-"
    digits = "".join([c for c in str(val) if c.isdigit()])
    if not digits:
        return "-"
    parts = []
    while len(digits) > 3:
        parts.insert(0, digits[-3:])
        digits = digits[:-3]
    if digits:
        parts.insert(0, digits)
    return " ".join(parts)

# === LAYOUT FUNCTIONS ===
def get_usaha_options():
    """Get usaha options for dropdown"""
    try:
        data = supabase.table("usaha").select("usaha_id,nama_usaha").execute()
        usaha_list = data.data if hasattr(data, "data") else []
        return [{"label": f"{u['nama_usaha']} [{u['usaha_id']}]", "value": u["usaha_id"]} for u in usaha_list]
    except Exception as e:
        logging.error(f"Error getting usaha options: {e}")
        return []

def get_form_content():
    """Main form content"""
    return dbc.Container(
        dbc.Card(
            dbc.CardBody([
                # Stores for state management
                dcc.Store(id="usaha-data", data={}),
                dcc.Store(id="otp-session", data={"active": False, "start_time": None, "usaha_id": None}),
                
                html.H2(
                    [
                        html.Span(
                            "SIGAP - PDRB",
                            style={
                                "fontSize": "2.7rem",
                                "fontWeight": "800",
                                "color": "#1e3a8a"
                            }
                        ),
                        html.Br(),
                        html.Span(
                            "Sistem Informasi Pengumpulan Data Pendukung PDRB",
                            style={
                                "fontSize": "1.15rem",
                                "fontWeight": "500",
                                "color": "#475569"
                            }
                        )
                    ],
                    className="mb-4 text-center custom-title",
                    style={
                        "fontWeight": "700",
                        "fontSize": "2.1rem",
                        "lineHeight": "1.2",
                        "letterSpacing": "0.01em"
                    }
                ),
                dbc.Form([
                    # === SECTION 1: Informasi Dasar Usaha ===
                    dbc.Card([
                        dbc.CardHeader(
                            html.H5("🏢 1. Informasi Dasar Usaha", className="mb-0 text-center"),
                            className="bg-light"
                        ),
                        dbc.CardBody([
                            dbc.Row([
                                dbc.Col([
                                    dbc.Label("Responden Usaha", className="custom-label"),
                                    dcc.Dropdown(
                                        id="dropdown-usaha",
                                        options=get_usaha_options(),
                                        placeholder="Cari dan pilih nama usaha...",
                                        searchable=True,
                                        clearable=False,
                                        style={"width": "100%"},
                                        className="custom-input"
                                    ),
                                ], xs=12, sm=9),
                                dbc.Col([
                                    dbc.Label(" "),
                                    dbc.Button("Kirim OTP", id="btn-kirim-otp", color="primary", 
                                             className="custom-btn", style={"width": "100%", "minWidth": "120px"}),
                                ], xs=12, sm=3),
                            ], className="mb-4", align="end"),
                            dbc.Row([
                                dbc.Col([
                                    dbc.Label("Nama Usaha", className="custom-label"),
                                    dbc.InputGroup([
                                        dbc.InputGroupText(html.I(className="fa-solid fa-id-badge")),
                                        dbc.Input(
                                            id="input-nama-usaha",
                                            type="text",
                                            disabled=True,
                                            className="custom-input",
                                            placeholder="Nama Usaha"
                                        ),
                                    ], style={"background": "#f8f9fa", "borderRadius": "0.5rem"}),
                                ], xs=12, sm=6),
                                dbc.Col([
                                    dbc.Label("Alamat Usaha", className="custom-label"),
                                    dbc.InputGroup([
                                        dbc.InputGroupText(html.I(className="fa-solid fa-location-dot")),
                                        dbc.Input(
                                            id="input-alamat-usaha",
                                            type="text",
                                            disabled=True,
                                            className="custom-input",
                                            placeholder="Alamat Usaha"
                                        ),
                                    ], style={"background": "#f8f9fa", "borderRadius": "0.5rem"}),
                                ], xs=12, sm=6),
                            ], className="mb-3"),
                            dbc.Row([
                                dbc.Col([
                                    dbc.Label("Kategori Lapangan Usaha", className="custom-label"),
                                    dbc.InputGroup([
                                        dbc.InputGroupText(html.I(className="fa-solid fa-industry")),
                                        dbc.Input(
                                            id="input-kategori-lapangan",
                                            type="text",
                                            disabled=True,
                                            className="custom-input",
                                            placeholder="Kategori Lapangan Usaha"
                                        ),
                                    ], style={"background": "#f8f9fa", "borderRadius": "0.5rem"}),
                                ], xs=12, sm=6),
                                dbc.Col([
                                    dbc.Label("Kegiatan Utama Usaha", className="custom-label"),
                                    dbc.InputGroup([
                                        dbc.InputGroupText(html.I(className="fa-solid fa-gear")),
                                        dbc.Input(
                                            id="input-kelompok-usaha",
                                            type="text",
                                            disabled=True,
                                            className="custom-input",
                                            placeholder="Kegiatan Utama Usaha"
                                        ),
                                    ], style={"background": "#f8f9fa", "borderRadius": "0.5rem"}),
                                ], xs=12, sm=6),
                            ], className="mb-0"),
                        ])
                    ], className="mb-4", color="secondary", outline=True, style={"borderRadius": "0.8rem"}),
                    
                    # === SECTION 2: Periode Pelaporan ===
                    dbc.Card([
                        dbc.CardHeader(
                            html.H5("📅 2. Periode Pelaporan", className="mb-0 text-center"),
                            className="bg-light"
                        ),
                        dbc.CardBody([
                            dbc.Row([
                                dbc.Col([
                                    dbc.Label("Tahun", className="custom-label"),
                                    dbc.Row([
                                        dbc.Col(
                                            html.Div(
                                                html.I(className="fa-solid fa-calendar-check"),
                                                style={
                                                    "background": "#f1f3f6",
                                                    "border": "1px solid #ced4da",
                                                    "height": "40px",
                                                    "width": "40px",
                                                    "display": "flex",
                                                    "alignItems": "center",
                                                    "justifyContent": "center",
                                                    "borderRadius": "0.5rem",
                                                }
                                            ),
                                            width="auto"
                                        ),
                                        dbc.Col(
                                            dcc.Dropdown(
                                                id="dropdown-tahun",
                                                options=[
                                                    {"label": str(y), "value": str(y)} for y in range(current_year, current_year - 3, -1)
                                                ],
                                                placeholder="Klik Untuk Pilih Tahun",
                                                className="custom-input",
                                                style={
                                                    "height": "40px",
                                                    "fontSize": "1rem",
                                                    "backgroundColor": "#fff",
                                                }
                                            ),
                                            width=True
                                        ),
                                    ], className="g-2", align="center"),
                                ], xs=12, sm=6),
                                dbc.Col([
                                    dbc.Label("Triwulan", className="custom-label"),
                                    dbc.Row([
                                        dbc.Col(
                                            html.Div(
                                                html.I(className="fa-solid fa-layer-group"),
                                                style={
                                                    "background": "#f1f3f6",
                                                    "border": "1px solid #ced4da",
                                                    "height": "40px",
                                                    "width": "40px",
                                                    "display": "flex",
                                                    "alignItems": "center",
                                                    "justifyContent": "center",
                                                    "borderRadius": "0.5rem",
                                                }
                                            ),
                                            width="auto"
                                        ),
                                        dbc.Col(
                                            dcc.Dropdown(
                                                id="dropdown-triwulan",
                                                options=[
                                                    {"label": "Triwulan I (Jan - Mar)", "value": "Triwulan I"},
                                                    {"label": "Triwulan II (Apr - Jun)", "value": "Triwulan II"},
                                                    {"label": "Triwulan III (Jul - Sep)", "value": "Triwulan III"},
                                                    {"label": "Triwulan IV (Okt - Des)", "value": "Triwulan IV"},
                                                ],
                                                placeholder="Klik Untuk Pilih Triwulan",
                                                className="custom-input",
                                                style={
                                                    "height": "40px",
                                                    "fontSize": "1rem",
                                                    "backgroundColor": "#fff",
                                                }
                                            ),
                                            width=True
                                        ),
                                    ], className="g-2", align="center"),
                                ], xs=12, sm=6),
                            ], className="mb-3"),
                            
                            dbc.Row([
                                dbc.Col([
                                    dbc.Label("Nilai Produksi/Pendapatan", className="custom-label"),
                                    dbc.InputGroup([
                                        dbc.InputGroupText("Rp."),
                                        dbc.Input(
                                            id="input-nilai-output",
                                            type="text",
                                            min=0,
                                            placeholder="Masukkan nilai angka",
                                            className="custom-input"
                                        ),
                                    ]),
                                ], xs=12, sm=9),
                                dbc.Col([
                                    dbc.Label(" "),
                                    dbc.Button("Review", id="btn-review", color="primary", 
                                             className="custom-btn", style={"width": "100%", "minWidth": "120px"}),
                                ], xs=12, sm=3),
                            ], className="mb-0", align="end"),
                        ])
                    ], className="mb-4", color="secondary", outline=True, style={"borderRadius": "0.8rem"}),
                    
                    # === MODALS ===
                    get_otp_modal(),
                    get_review_modal(),
                    get_submit_modal(),
                    get_duplicate_alert_modal(),
                ], className="mt-4", style={"gap": "1.2rem"}),
                # === FOOTER SOCIAL MEDIA & COPYRIGHT ===
                html.Div(
                    [
                        html.Div(
                            "BPS Kabupaten Tana Tidung on Social Media:",
                            style={
                                "textAlign": "center",
                                "fontWeight": "600",
                                "fontSize": "1.05rem",
                                "color": "#26334a",
                                "marginBottom": "20px",
                                "marginTop": "18px"
                            }
                        ),
                        html.Div([
                            html.A(
                                html.I(className="fab fa-facebook fa-2x"),
                                href="https://www.facebook.com/share/1By5892T3A/",
                                target="_blank",
                                style={"color": "#1877f3", "margin": "0 18px", "padding": "0 4px"}
                            ),
                            html.A(
                                html.I(className="fab fa-instagram fa-2x"),
                                href="https://www.instagram.com/bpsktt/",
                                target="_blank",
                                style={"color": "#E4405F", "margin": "0 18px", "padding": "0 4px"}
                            ),
                            html.A(
                                html.I(className="fab fa-whatsapp fa-2x"),
                                href="https://wa.me/6282256772460",
                                target="_blank",
                                style={"color": "#25D366", "margin": "0 18px", "padding": "0 4px"}
                            ),
                        ],
                        style={
                            "display": "flex",
                            "justifyContent": "center",
                            "alignItems": "center",
                            "gap": "12px",
                            "marginBottom": "8px"
                        }),
                        html.Div(
                            [
                                html.Span("© 2025 "),
                                html.Span("BPS Kabupaten Tana Tidung", style={"fontWeight": "600"}),
                                html.Span(" | "),
                                html.Span("SIGAP - PDRB", style={"fontWeight": "600"}),
                                html.Span(" | v1.0.0"),
                                html.Span(" | Update: 25/08/2025"),
                            ],
                            style={
                                "textAlign": "center",
                                "fontSize": "0.98rem",
                                "color": "#6c757d",
                                "marginTop": "24px",
                                "marginBottom": "-8px",
                                "paddingBottom": "2px"
                            }
                        ),
                    ],
                    style={
                        "marginTop": "32px",
                        "marginBottom": "-8px",
                        "paddingLeft": "8px",
                        "paddingRight": "8px"
                    }
                ),
            ],
            style={
                "paddingLeft": "8px",
                "paddingRight": "8px",
                "paddingTop": "8px",
                "paddingBottom": "8px"
            }),
            className="mt-5 mx-auto custom-card",
            style={
                "maxWidth": "700px",
                "padding": "32px 24px",
                "width": "100%",
                "border": "2.5px solid #0d6efd",
                "boxShadow": "0 4px 24px 0 rgba(44, 142, 214, 0.08)",
                "borderRadius": "1.2rem",
                "background": "#fff"
            },
        ),
        fluid=True,
        className="p-4"
    )

def get_otp_modal():
    """OTP verification modal"""
    return dbc.Modal([
        dbc.ModalHeader(
            html.Div("Verifikasi Kode OTP", className="w-100 text-center fw-bold", style={"fontSize": "1.2rem"})
        ),
        dbc.ModalBody([
            html.Div("Masukkan kode OTP yang dikirim ke Whatsapp anda:",
                    className="w-100 text-center mb-3", style={"fontSize": "1rem"}),
            dbc.Alert(id="otp-alert", color="danger", is_open=False, className="mb-2"),
            dbc.Input(
                id="input-otp",
                type="password",
                inputMode="numeric",
                pattern="[0-9]*",
                placeholder="Kode OTP (angka saja)",
                className="custom-input",
                maxLength=6,
                autoComplete="one-time-code",
                 style={"textAlign": "center"}
            ),
            html.Div(id="otp-timer", className="text-center mt-2 fw-bold", style={"color": "#007bff"}),
        ]),
        dbc.ModalFooter([
            dbc.Button("Verifikasi", id="btn-verifikasi-otp", color="success", className="custom-btn"),
            dbc.Button("Batal", id="btn-batal-otp", color="danger", className="custom-btn"),
            dbc.Button("Kirim Ulang Kode", id="btn-resend-otp", color="warning", 
                      className="custom-btn", style={"display": "none"}),
        ]),
        dcc.Interval(id="otp-interval", interval=1000, n_intervals=0, disabled=True),
    ], id="modal-otp", is_open=False, centered=True)

def get_review_modal():
    """Review data modal"""
    return dbc.Modal([
        dbc.ModalHeader(
            html.Div("Review Data", className="w-100 text-center fw-bold", style={"fontSize": "1.2rem"})
        ),
        dbc.ModalBody(id="modal-review-content"),
        dbc.ModalFooter([
            dbc.Button("Tutup", id="btn-tutup-modal-review", color="danger", className="custom-btn"),
            dbc.Button("Submit", id="btn-submit", color="success", className="custom-btn"),
        ]),
    ], id="modal-review", is_open=False, centered=True)

def get_submit_modal():
    """Submit confirmation modal"""
    return dbc.Modal([
        dbc.ModalHeader("Konfirmasi Submit"),
        dbc.ModalBody("Apakah anda yakin ingin mengsubmit data yang anda telah isi?"),
        dbc.ModalFooter([
            dbc.Button("Ya, submit", id="btn-ya-submit", color="success", className="custom-btn"),
            dbc.Button("Batalkan", id="btn-batal-submit", color="secondary", className="custom-btn"),
        ]),
    ], id="modal-submit", is_open=False, centered=True)

def get_duplicate_alert_modal():
    """Duplicate submission alert modal"""
    return dbc.Modal([
        dbc.ModalHeader([
            html.I(className="fas fa-exclamation-triangle text-warning me-2"),
            "Data Sudah Ada"
        ]),
        dbc.ModalBody([
            html.P("Data pendapatan untuk usaha ini pada tahun dan triwulan yang dipilih sudah pernah disubmit sebelumnya.", 
                   className="mb-3"),
            html.P("Silakan pilih kombinasi usaha, tahun, dan triwulan yang berbeda.", 
                   className="mb-0 text-muted")
        ]),
        dbc.ModalFooter([
            dbc.Button("Tutup", id="btn-tutup-duplicate-alert", color="primary", className="custom-btn"),
        ]),
    ], id="modal-duplicate-alert", is_open=False, centered=True)

def get_thankyou_content():
    """Thank you page content"""
    svg = '''
    <div style="display:flex;justify-content:center;">
    <svg width="120" height="120" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect width="120" height="120" rx="24" fill="#F4F8FB"/>
      <g>
        <rect x="25" y="40" width="70" height="40" rx="8" fill="#E3EAF3"/>
        <path d="M25 40L60 70L95 40" stroke="#B6D7A8" stroke-width="3" fill="none"/>
        <rect x="25" y="40" width="70" height="40" rx="8" stroke="#B6D7A8" stroke-width="2"/>
        <polyline points="48,62 60,74 80,54" fill="none" stroke="#43C463" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      </g>
    </svg>
    </div>
    '''
    return html.Div(
        style={
            "display": "flex", "flexDirection": "column", "alignItems": "center",
            "justifyContent": "center", "height": "80vh", "background": "#fafbfc"
        },
        children=[
            dcc.Markdown(svg, dangerously_allow_html=True),
            html.H2("Thank You!", style={
                "fontWeight": "700", "fontSize": "2.5rem", "marginBottom": "0.5rem",
                "color": "#2d3a4a", "textAlign": "center"
            }),
            html.P("Your submission has been received.", style={
                "fontSize": "1.2rem", "color": "#6c757d", "textAlign": "center"
            }),
        ]
    )

def serve_layout():
    """Main layout function"""
    return html.Div([
        dcc.Location(id="url", refresh=True),
        html.Div(id="main-content"),
    ])

app.layout = serve_layout

# === CALLBACKS ===

@app.callback(
    Output("main-content", "children"),
    Input("url", "pathname"),
)
def display_page(pathname):
    """Route handler for different pages"""
    if pathname == "/thankyou":
        return get_thankyou_content()
    return get_form_content()

@app.callback(
    [Output("modal-otp", "is_open"),
     Output("otp-session", "data"),
     Output("otp-alert", "is_open"),
     Output("otp-alert", "children")],
    [Input("btn-kirim-otp", "n_clicks"),
     Input("btn-resend-otp", "n_clicks")],
    [State("dropdown-usaha", "value"),
     State("otp-session", "data")],
    prevent_initial_call=True
)
def send_otp(kirim_clicks, resend_clicks, usaha_id, otp_session):
    """Handle OTP sending (both initial and resend)"""
    if not usaha_id:
        return False, otp_session, True, "Silakan pilih usaha terlebih dahulu."
    
    # Get usaha data including WhatsApp number
    usaha_data = get_usaha_data(usaha_id)
    if not usaha_data or not usaha_data.get("no_wa"):
        return False, otp_session, True, "Nomor WhatsApp tidak ditemukan."
    
    # Generate and send OTP
    otp_code = generate_otp()
    message = f"Kode OTP verifikasi SIGAP: {otp_code}\nJangan berikan kode ini kepada siapapun. Berlaku 3 menit."
    
    if not send_wa_fonnte(usaha_data["no_wa"], message):
        return False, otp_session, True, "Gagal mengirim OTP. Coba lagi."
    
    # Save OTP to database
    now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
    expires_at = now + datetime.timedelta(seconds=OTP_DURATION)
    
    if not save_otp_to_db(usaha_id, otp_code, expires_at, usaha_data["no_wa"]):
        return False, otp_session, True, "Gagal menyimpan OTP."
    
    # Update OTP session
    new_session = {
        "active": True,
        "start_time": now.isoformat(),
        "usaha_id": usaha_id
    }
    
    return True, new_session, False, ""

@app.callback(
    [Output("otp-timer", "children"),
     Output("btn-verifikasi-otp", "disabled"),
     Output("btn-resend-otp", "style"),
     Output("otp-interval", "disabled")],
    [Input("otp-interval", "n_intervals"),
     Input("modal-otp", "is_open")],
    [State("otp-session", "data"),
     State("input-otp", "value")],
)
def update_otp_timer(n_intervals, modal_open, otp_session, otp_value):
    """Update OTP timer and button states"""
    if not modal_open or not otp_session.get("active") or not otp_session.get("start_time"):
        return "", True, {"display": "none"}, True
    
    try:
        start_time = date_parser.parse(otp_session["start_time"])
        if start_time.tzinfo is None:
            start_time = start_time.replace(tzinfo=datetime.UTC)
    except:
        return "", True, {"display": "none"}, True
    
    now = datetime.datetime.now(datetime.UTC)
    elapsed = (now - start_time).total_seconds()
    remaining = max(0, OTP_DURATION - elapsed)
    
    if remaining == 0:
        # Timer expired
        return "00:00", True, {"display": "inline-block"}, True
    
    # Timer still running
    minutes = int(remaining // 60)
    seconds = int(remaining % 60)
    timer_text = f"{minutes:02d}:{seconds:02d}"
    
    # Enable verify button only if OTP is 6 digits
    verify_disabled = not (otp_value and len(str(otp_value)) == 6 and str(otp_value).isdigit())
    
    return timer_text, verify_disabled, {"display": "none"}, False

@app.callback(
    [Output("usaha-data", "data"),
     Output("modal-otp", "is_open", allow_duplicate=True),
     Output("otp-session", "data", allow_duplicate=True),
     Output("input-otp", "value"),
     Output("otp-alert", "is_open", allow_duplicate=True),
     Output("otp-alert", "children", allow_duplicate=True)],
    [Input("btn-verifikasi-otp", "n_clicks"),
     Input("btn-batal-otp", "n_clicks")],
    [State("input-otp", "value"),
     State("otp-session", "data"),
     State("usaha-data", "data")],
    prevent_initial_call=True
)
def handle_otp_verification(verify_clicks, cancel_clicks, otp_value, otp_session, current_usaha_data):
    """Handle OTP verification and cancellation"""
    trigger = ctx.triggered_id
    
    if trigger == "btn-batal-otp":
        # Cancel OTP process
        inactive_session = {"active": False, "start_time": None, "usaha_id": None}
        return current_usaha_data, False, inactive_session, "", False, ""
    
    if trigger == "btn-verifikasi-otp":
        if not otp_session.get("active") or not otp_session.get("usaha_id"):
            return current_usaha_data, True, otp_session, otp_value, True, "Sesi OTP tidak valid."
        
        if not otp_value or len(str(otp_value)) != 6 or not str(otp_value).isdigit():
            return current_usaha_data, True, otp_session, otp_value, True, "Kode OTP harus 6 digit angka."
        
        # Verify OTP
        verification_result = verify_otp_code(otp_session["usaha_id"], str(otp_value))
        
        if verification_result["success"]:
            # OTP verified successfully
            usaha_data = get_usaha_data(otp_session["usaha_id"])
            inactive_session = {"active": False, "start_time": None, "usaha_id": None}
            return usaha_data, False, inactive_session, "", False, ""
        else:
            # OTP verification failed
            if verification_result.get("expired"):
                # Update session to show resend button
                expired_session = otp_session.copy()
                expired_session["active"] = False
                return current_usaha_data, True, expired_session, otp_value, True, verification_result["message"]
            else:
                # Wrong OTP, keep session active
                return current_usaha_data, True, otp_session, otp_value, True, verification_result["message"]
    
    return current_usaha_data, dash.no_update, otp_session, otp_value, False, ""

@app.callback(
    [Output("input-nama-usaha", "value"),
     Output("input-alamat-usaha", "value"),
     Output("input-kategori-lapangan", "value"),
     Output("input-kelompok-usaha", "value")],
    Input("usaha-data", "data"),
)
def fill_usaha_fields(usaha_data):
    """Fill usaha fields after successful OTP verification"""
    if not usaha_data:
        return "", "", "", ""
    
    return (
        usaha_data.get("nama", ""),
        usaha_data.get("alamat", ""),
        usaha_data.get("kategori", ""),
        usaha_data.get("kelompok", "")
    )

@app.callback(
    Output("input-nilai-output", "value"),
    Input("input-nilai-output", "value"),
    prevent_initial_call=True
)
def format_nilai_output(value):
    """Format currency input with space separators"""
    if value is None or value == "":
        return ""
    
    # Remove all non-digit characters
    digits = "".join([c for c in str(value) if c.isdigit()])
    if not digits:
        return ""
    
    # Format with space separators
    formatted = ""
    while len(digits) > 3:
        formatted = " " + digits[-3:] + formatted
        digits = digits[:-3]
    formatted = digits + formatted
    
    return formatted.strip()

@app.callback(
    [Output("modal-review", "is_open"),
     Output("modal-review-content", "children")],
    [Input("btn-review", "n_clicks"),
     Input("btn-tutup-modal-review", "n_clicks")],
    [State("modal-review", "is_open"),
     State("usaha-data", "data"),
     State("dropdown-tahun", "value"),
     State("dropdown-triwulan", "value"),
     State("input-nilai-output", "value")],
    prevent_initial_call=True
)
def toggle_review_modal(review_clicks, close_clicks, is_open, usaha_data, tahun, triwulan, nilai):
    """Handle review modal display"""
    trigger = ctx.triggered_id

    if trigger == "btn-tutup-modal-review":
        return False, dash.no_update

    if trigger == "btn-review":
        nilai_formatted = format_ribuan_spasi(nilai) if nilai else "-"
        if nilai_formatted != "-":
            nilai_formatted = f"Rp. {nilai_formatted}"

        # Helper for aligned label : value with colon always aligned, each field in its own card
        def review_row(label, value):
            return dbc.Row([
                dbc.Col(html.Div(label, style={"fontWeight": 600, "color": "#26334a"}), width=4, xs=4, sm=4, md=4, lg=4, style={"textAlign": "left", "paddingRight": 0}),
                dbc.Col(html.Div(":", style={"fontWeight": 600, "color": "#26334a"}), width=1, xs=1, sm=1, md=1, lg=1, style={"textAlign": "center", "padding": 0}),
                dbc.Col(html.Div(value, style={"fontWeight": 500, "color": "#222"}), width=7, xs=7, sm=7, md=7, lg=7, style={"textAlign": "left", "paddingLeft": 0}),
            ], className="mb-2", align="center")

        content = [
            dbc.Card([
                dbc.CardHeader(
                    html.Div("1. Informasi Dasar Usaha", className="fw-bold text-center", style={"fontSize": "1.08rem"})
                ),
                dbc.CardBody([
                    review_row("Nama", usaha_data.get("nama", "-") if usaha_data else "-"),
                    review_row("Alamat", usaha_data.get("alamat", "-") if usaha_data else "-"),
                    review_row("Kategori", usaha_data.get("kategori", "-") if usaha_data else "-"),
                    review_row("Kelompok", usaha_data.get("kelompok", "-") if usaha_data else "-"),
                ]),
            ], className="mb-3 shadow-sm", color="primary", outline=True, style={"borderRadius": "0.8rem"}),
            dbc.Card([
                dbc.CardHeader(
                    html.Div("2. Periode Pelaporan", className="fw-bold text-center", style={"fontSize": "1.08rem"})
                ),
                dbc.CardBody([
                    review_row("Tahun", tahun or "-"),
                    review_row("Triwulan", triwulan or "-"),
                    review_row("Pendapatan", nilai_formatted),
                ]),
            ], className="mb-0 shadow-sm", color="primary", outline=True, style={"borderRadius": "0.8rem"}),
        ]

        return True, content

    return is_open, dash.no_update

@app.callback(
    [Output("modal-submit", "is_open"),
     Output("modal-duplicate-alert", "is_open")],
    [Input("btn-submit", "n_clicks"),
     Input("btn-batal-submit", "n_clicks"),
     Input("btn-tutup-duplicate-alert", "n_clicks")],
    [State("modal-submit", "is_open"),
     State("modal-duplicate-alert", "is_open"),
     State("usaha-data", "data"),
     State("dropdown-tahun", "value"),
     State("dropdown-triwulan", "value")],
    prevent_initial_call=True
)
def handle_submit_modal(submit_clicks, cancel_clicks, close_duplicate_clicks, 
                       submit_modal_open, duplicate_modal_open, usaha_data, tahun, triwulan):
    """Handle submit confirmation modal and duplicate check"""
    trigger = ctx.triggered_id
    
    if trigger == "btn-submit" and submit_clicks:
        # Check for duplicate submission before showing confirmation
        if usaha_data and usaha_data.get("usaha_id") and tahun and triwulan:
            if check_duplicate_submission(usaha_data.get("usaha_id"), tahun, triwulan):
                # Show duplicate alert instead of submit confirmation
                return False, True
        # No duplicate found, show submit confirmation
        return True, False
    
    if trigger == "btn-batal-submit" and cancel_clicks:
        return False, False
    
    if trigger == "btn-tutup-duplicate-alert" and close_duplicate_clicks:
        return False, False
    
    return submit_modal_open, duplicate_modal_open

@app.callback(
    Output("url", "pathname"),
    Input("btn-ya-submit", "n_clicks"),
    [State("usaha-data", "data"),
     State("dropdown-tahun", "value"),
     State("dropdown-triwulan", "value"),
     State("input-nilai-output", "value")],
    prevent_initial_call=True
)
def submit_data(confirm_clicks, usaha_data, tahun, triwulan, nilai):
    """Handle actual data submission and redirect"""
    if not confirm_clicks:
        raise PreventUpdate
    
    # Validate all required data is present
    if not (usaha_data and usaha_data.get("usaha_id") and tahun and triwulan and nilai):
        logging.error("Missing required data for submission")
        raise PreventUpdate
    
    try:
        # Use Indonesia Central Time (WITA, Asia/Makassar, UTC+8)
        tz = pytz.timezone("Asia/Makassar")
        now = datetime.datetime.now(tz)
        submitted_at = now.strftime("%Y-%m-%d %H:%M")
        
        # Clean numerical value
        nilai_clean = "".join([c for c in str(nilai) if c.isdigit()])
        
        if not nilai_clean:
            logging.error("Invalid nilai_output value")
            raise PreventUpdate
        
        # Insert to pendapatan table
        result = supabase.table("pendapatan").insert({
            "usaha_id": usaha_data.get("usaha_id"),
            "tahun": tahun,
            "triwulan": triwulan,
            "nilai_output": nilai_clean,
            "submitted_at": submitted_at
        }).execute()
        
        # Check if insertion was successful
        if hasattr(result, "data") and result.data:
            logging.info(f"Data submitted successfully for usaha_id: {usaha_data.get('usaha_id')}")
            return "/thankyou"
        else:
            logging.error("Failed to insert data to database")
            raise PreventUpdate
            
    except Exception as e:
        logging.error(f"Error submitting data: {e}")
        raise PreventUpdate

# Reset all states when returning to main page
@app.callback(
    [Output("dropdown-usaha", "value"),
     Output("usaha-data", "data", allow_duplicate=True),
     Output("otp-session", "data", allow_duplicate=True),
     Output("dropdown-tahun", "value"),
     Output("dropdown-triwulan", "value"),
     Output("input-nilai-output", "value", allow_duplicate=True),
     Output("modal-otp", "is_open", allow_duplicate=True),
     Output("modal-review", "is_open", allow_duplicate=True),
     Output("modal-submit", "is_open", allow_duplicate=True),
     Output("modal-duplicate-alert", "is_open", allow_duplicate=True),
     Output("input-otp", "value", allow_duplicate=True),
     Output("otp-alert", "is_open", allow_duplicate=True)],
    Input("url", "pathname"),
    prevent_initial_call=True
)
def reset_form_on_page_change(pathname):
    """Reset all form states when navigating to main page"""
    if pathname == "/" or pathname is None:
        inactive_session = {"active": False, "start_time": None, "usaha_id": None}
        return None, {}, inactive_session, None, None, "", False, False, False, False, "", False
    
    # Return no_update for other paths to avoid unnecessary updates
    return (dash.no_update, dash.no_update, dash.no_update, dash.no_update, 
            dash.no_update, dash.no_update, dash.no_update, dash.no_update, 
            dash.no_update, dash.no_update, dash.no_update, dash.no_update)

if __name__ == "__main__":
    app.run(debug=True)
