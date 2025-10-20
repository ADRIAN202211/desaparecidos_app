# app_final.py
from flask import Flask, render_template_string, request, redirect, url_for, abort
import sqlite3
from datetime import datetime
from geopy.geocoders import Nominatim
import os

app = Flask(__name__)
DB_NAME = 'desaparecidos_full.db'

# -----------------------
# DB helpers & migration
# -----------------------
def get_conn():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def migrate_db():
    """Crea tablas si no existen y agrega columnas faltantes si la tabla ya existía."""
    conn = get_conn()
    c = conn.cursor()
    # Crear tabla reportes si no existe (con todas las columnas esperadas)
    c.execute('''
        CREATE TABLE IF NOT EXISTS reportes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            descripcion TEXT,
            ciudad_desaparicion TEXT,
            pais_desaparicion TEXT,
            ciudad_encontrado TEXT,
            pais_encontrado TEXT,
            contacto TEXT,
            lat_desaparicion REAL,
            lng_desaparicion REAL,
            lat_encontrado REAL,
            lng_encontrado REAL,
            fecha TEXT NOT NULL,
            status TEXT NOT NULL,
            imagen TEXT
        )
    ''')
    # Crear tabla pistas si no existe
    c.execute('''
        CREATE TABLE IF NOT EXISTS pistas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reporte_id INTEGER NOT NULL,
            descripcion TEXT,
            ciudad TEXT,
            pais TEXT,
            lat REAL,
            lng REAL,
            fecha TEXT NOT NULL,
            FOREIGN KEY(reporte_id) REFERENCES reportes(id)
        )
    ''')
    conn.commit()
    # Añadir columnas si faltan (compatibilidad con DB antigua)
    def ensure_column(table, column, definition):
        cols = [r['name'] for r in c.execute(f"PRAGMA table_info({table})").fetchall()]
        if column not in cols:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    # columnas extra en reportes (si alguna falta)
    ensure_column('reportes', 'ciudad_desaparicion', 'TEXT')
    ensure_column('reportes', 'pais_desaparicion', 'TEXT')
    ensure_column('reportes', 'ciudad_encontrado', 'TEXT')
    ensure_column('reportes', 'pais_encontrado', 'TEXT')
    ensure_column('reportes', 'lat_desaparicion', 'REAL')
    ensure_column('reportes', 'lng_desaparicion', 'REAL')
    ensure_column('reportes', 'lat_encontrado', 'REAL')
    ensure_column('reportes', 'lng_encontrado', 'REAL')
    ensure_column('reportes', 'imagen', 'TEXT')
    # columnas en pistas
    ensure_column('pistas', 'ciudad', 'TEXT')
    ensure_column('pistas', 'pais', 'TEXT')
    ensure_column('pistas', 'lat', 'REAL')
    ensure_column('pistas', 'lng', 'REAL')
    conn.commit()
    conn.close()

migrate_db()

# -----------------------
# Geocoding (por ciudad+pais)
# -----------------------
geolocator = Nominatim(user_agent="desaparecidos_system_v1")

def obtener_coordenadas(ciudad, pais):
    if not ciudad:
        return None, None
    try:
        q = f"{ciudad}, {pais}" if pais else ciudad
        loc = geolocator.geocode(q, timeout=10)
        if loc:
            return loc.latitude, loc.longitude
    except Exception:
        pass
    return None, None

# -----------------------
# Consultas
# -----------------------
def get_reportes():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM reportes ORDER BY fecha DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_report_by_id(report_id):
    conn = get_conn()
    r = conn.execute("SELECT * FROM reportes WHERE id=?", (report_id,)).fetchone()
    conn.close()
    return dict(r) if r else None

def get_pistas_for(reporte_id):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM pistas WHERE reporte_id=? ORDER BY fecha DESC", (reporte_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# -----------------------
# Rutas principales
# -----------------------
@app.route("/")
def home():
    reportes = get_reportes()
    pistas = []  # se cargan en detalle
    html = HOME_HTML
    return render_template_string(html, reportes=reportes, pistas=pistas)

# Crear nuevo reporte (POST desde home)
@app.route("/crear", methods=["POST"])
def crear():
    nombre = request.form.get('nombre','').strip()
    descripcion = request.form.get('descripcion','').strip()
    ciudad = request.form.get('ciudad_desaparicion','').strip()
    pais = request.form.get('pais_desaparicion','').strip()
    contacto = request.form.get('contacto','').strip()
    imagen = request.form.get('imagen','').strip()
    fecha = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    lat, lng = obtener_coordenadas(ciudad, pais)
    if lat is None or lng is None:
        lat, lng = 0, 0
    conn = get_conn()
    conn.execute("""
        INSERT INTO reportes (nombre, descripcion, ciudad_desaparicion, pais_desaparicion,
                              contacto, lat_desaparicion, lng_desaparicion, fecha, status, imagen)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (nombre, descripcion, ciudad, pais, contacto, lat, lng, fecha, "Desaparecido", imagen))
    conn.commit()
    conn.close()
    return redirect(url_for('home'))

# Ver detalle / historial de un reporte
@app.route("/reporte/<int:report_id>")
def reporte_detalle(report_id):
    r = get_report_by_id(report_id)
    if not r:
        abort(404)
    pistas = get_pistas_for(report_id)
    html = DETAIL_HTML
    return render_template_string(html, r=r, pistas=pistas)

# Editar reporte (GET muestra form; POST guarda)
@app.route("/editar/<int:report_id>", methods=["GET","POST"])
def editar(report_id):
    r = get_report_by_id(report_id)
    if not r:
        abort(404)
    if request.method == "POST":
        nombre = request.form.get('nombre','').strip()
        descripcion = request.form.get('descripcion','').strip()
        ciudad = request.form.get('ciudad_desaparicion','').strip()
        pais = request.form.get('pais_desaparicion','').strip()
        contacto = request.form.get('contacto','').strip()
        imagen = request.form.get('imagen','').strip()
        # Recalcular coords si ciudad/pais cambiaron
        lat, lng = obtener_coordenadas(ciudad, pais)
        if lat is None or lng is None:
            lat, lng = r.get('lat_desaparicion') or 0, r.get('lng_desaparicion') or 0
        conn = get_conn()
        conn.execute("""
            UPDATE reportes SET nombre=?, descripcion=?, ciudad_desaparicion=?, pais_desaparicion=?,
                               contacto=?, imagen=?, lat_desaparicion=?, lng_desaparicion=?
            WHERE id=?
        """, (nombre, descripcion, ciudad, pais, contacto, imagen, lat, lng, report_id))
        conn.commit()
        conn.close()
        return redirect(url_for('reporte_detalle', report_id=report_id))
    # GET -> mostrar formulario con valores
    html = EDIT_HTML
    return render_template_string(html, r=r)

# Eliminar reporte (también elimina pistas asociadas)
@app.route("/eliminar/<int:report_id>", methods=["POST"])
def eliminar(report_id):
    conn = get_conn()
    conn.execute("DELETE FROM pistas WHERE reporte_id=?", (report_id,))
    conn.execute("DELETE FROM reportes WHERE id=?", (report_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('home'))

# Marcar encontrado desde detalle (form)
@app.route("/encontrado/<int:report_id>", methods=["POST"])
def marcar_encontrado(report_id):
    ciudad = request.form.get('ciudad_encontrado','').strip()
    pais = request.form.get('pais_encontrado','').strip()
    lat, lng = obtener_coordenadas(ciudad, pais)
    conn = get_conn()
    conn.execute("""
        UPDATE reportes SET status='Encontrado',
            ciudad_encontrado=?, pais_encontrado=?, lat_encontrado=?, lng_encontrado=?
        WHERE id=?
    """, (ciudad, pais, lat, lng, report_id))
    conn.commit()
    conn.close()
    return redirect(url_for('reporte_detalle', report_id=report_id))

# Agregar pista (POST desde detalle)
@app.route("/pista/<int:report_id>", methods=["POST"])
def agregar_pista(report_id):
    descripcion = request.form.get('descripcion','').strip()
    ciudad = request.form.get('ciudad','').strip()
    pais = request.form.get('pais','').strip()
    lat, lng = obtener_coordenadas(ciudad, pais)
    fecha = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_conn()
    conn.execute("""
        INSERT INTO pistas (reporte_id, descripcion, ciudad, pais, lat, lng, fecha)
        VALUES (?,?,?,?,?,?,?)
    """, (report_id, descripcion, ciudad, pais, lat, lng, fecha))
    conn.commit()
    conn.close()
    return redirect(url_for('reporte_detalle', report_id=report_id))

# Editar pista
@app.route("/pista/editar/<int:pista_id>", methods=["GET","POST"])
def editar_pista(pista_id):
    conn = get_conn()
    p = conn.execute("SELECT * FROM pistas WHERE id=?", (pista_id,)).fetchone()
    if not p:
        conn.close()
        abort(404)
    p = dict(p)
    if request.method == "POST":
        descripcion = request.form.get('descripcion','').strip()
        ciudad = request.form.get('ciudad','').strip()
        pais = request.form.get('pais','').strip()
        lat, lng = obtener_coordenadas(ciudad, pais)
        conn.execute("""
            UPDATE pistas SET descripcion=?, ciudad=?, pais=?, lat=?, lng=?
            WHERE id=?
        """, (descripcion, ciudad, pais, lat, lng, pista_id))
        conn.commit()
        conn.close()
        return redirect(url_for('reporte_detalle', report_id=p['reporte_id']))
    conn.close()
    return render_template_string(EDIT_PISTA_HTML, p=p)

# Eliminar pista
@app.route("/pista/eliminar/<int:pista_id>", methods=["POST"])
def eliminar_pista(pista_id):
    conn = get_conn()
    row = conn.execute("SELECT reporte_id FROM pistas WHERE id=?", (pista_id,)).fetchone()
    if row:
        reporte_id = row['reporte_id']
        conn.execute("DELETE FROM pistas WHERE id=?", (pista_id,))
        conn.commit()
        conn.close()
        return redirect(url_for('reporte_detalle', report_id=reporte_id))
    conn.close()
    return redirect(url_for('home'))

# -----------------------
# HTML templates (string)
# -----------------------
# Nota: están en una única plantilla para que copies/pegues fácil.
HOME_HTML = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Plataforma Profesion. Desaparecidos</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
  <style>
    body{font-family:Arial;margin:0;background:#f0f2f5}
    header{background:#0b5dd7;color:#fff;padding:14px;text-align:center}
    .container{max-width:1100px;margin:18px auto;padding:0 12px}
    #map{height:520px;border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,0.15)}
    .card{background:#fff;padding:12px;border-radius:8px;margin-top:12px;box-shadow:0 1px 6px rgba(0,0,0,0.08)}
    form input, form textarea, form select{width:100%;padding:8px;margin-top:8px;border:1px solid #ccc;border-radius:6px}
    .list {display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px;margin-top:12px}
    .item img{max-width:100%;border-radius:6px}
    .legend{position:absolute;right:18px;top:18px;background:#fff;padding:10px;border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,0.2);z-index:1000}
    .legend div{margin:6px 0}
    a.button{display:inline-block;padding:6px 10px;background:#0b5dd7;color:#fff;border-radius:6px;text-decoration:none}
    .small{font-size:13px;color:#555}
  </style>
</head>
<body>
<header><h2>Plataforma Profesional de Desaparecidos</h2></header>
<div class="container">
  <div id="map"></div>

  <div class="card">
    <h3>Reportar persona desaparecida</h3>
    <form action="/crear" method="post">
      <input name="nombre" placeholder="Nombre completo" required>
      <textarea name="descripcion" placeholder="Descripción (ropa, edad, rasgos...)"></textarea>
      <select id="pais_desaparicion" name="pais_desaparicion" required>
        <option value="">Seleccione país</option>
        <option>Colombia</option>
        <option>Venezuela</option>
        <option>México</option>
        <option>Perú</option>
        <option>Argentina</option>
        <option>Chile</option>
        <option>Brasil</option>
        <option>Uruguay</option>
        <option>Paraguay</option>
        <option>Bolivia</option>
        <option>Ecuador</option>
        <option>Panamá</option>
        <option>Costa Rica</option>
        <option>Honduras</option>
        <option>Guatemala</option>
        <option>El Salvador</option>
        <option>República Dominicana</option>
      </select>
      <select id="ciudad_desaparicion" name="ciudad_desaparicion" required>
        <option value="">Seleccione ciudad</option>
      </select>
      <input name="contacto" placeholder="Contacto (teléfono/email)">
      <input name="imagen" placeholder="URL imagen (opcional)">
      <button class="button" type="submit" style="margin-top:10px">Crear reporte</button>
    </form>
  </div>

  <div class="card">
    <h3>Reportes recientes</h3>
    <div class="list">
      {% for r in reportes %}
        <div class="item card">
          <strong>{{ r['nombre'] }}</strong><br>
          <span class="small">Desapareció: {{r['ciudad_desaparicion']}}, {{r['pais_desaparicion']}}</span><br>
          <span class="small">Estado: {{ r['status'] }}</span><br>
          {% if r['imagen'] %}<img src="{{ r['imagen'] }}" alt="img">{% endif %}
          <div style="margin-top:8px">
            <a href="{{ url_for('reporte_detalle', report_id=r['id']) }}" class="button">Ver detalle</a>
            <a href="{{ url_for('editar', report_id=r['id']) }}" class="button" style="background:#2b6cb0">Editar</a>
            <form style="display:inline" action="{{ url_for('eliminar', report_id=r['id']) }}" method="post" onsubmit="return confirm('Eliminar este reporte?')">
              <button style="background:#e53e3e;color:#fff;border:none;padding:6px 10px;border-radius:6px;cursor:pointer">Eliminar</button>
            </form>
          </div>
        </div>
      {% endfor %}
    </div>
  </div>

</div>

<div class="legend">
  <div><span style="color:red">●</span> Desaparecido</div>
  <div><span style="color:green">●</span> Encontrado</div>
  <div><span style="color:orange">●</span> Pista</div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
  var map = L.map('map').setView([10, -60], 4);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png').addTo(map);

  var reportes = {{ reportes|tojson }};
  reportes.forEach(function(r){
    if (r.lat_desaparicion && r.lng_desaparicion && r.lat_desaparicion!=0 && r.lng_desaparicion!=0) {
      L.circleMarker([r.lat_desaparicion, r.lng_desaparicion], {color:'red', radius:8}).addTo(map)
        .bindPopup('<b>'+r.nombre+'</b><br>Desapareció: '+(r.ciudad_desaparicion||'')+', '+(r.pais_desaparicion||'')+'<br>Status: '+r.status);
    }
    if (r.lat_encontrado && r.lng_encontrado) {
      L.circleMarker([r.lat_encontrado, r.lng_encontrado], {color:'green', radius:8}).addTo(map)
        .bindPopup('<b>'+r.nombre+'</b><br>Encontrado en: '+(r.ciudad_encontrado||'')+', '+(r.pais_encontrado||''));
    }
  });

  const ciudadesPorPais = {
    "Colombia": ["Bogotá","Medellín","Cali","Barranquilla","Cartagena","Bucaramanga","Cúcuta","Santa Marta","Pereira","Ibagué","Manizales","Neiva"],
    "Venezuela": ["Caracas","Maracaibo","Valencia","Barquisimeto","Maracay","Ciudad Guayana","Mérida","Puerto La Cruz","San Cristóbal","Barcelona"],
    "México": ["Ciudad de México","Guadalajara","Monterrey","Cancún","Puebla","Tijuana","Mérida","León","Querétaro","Toluca"],
    "Perú": ["Lima","Arequipa","Cusco","Trujillo","Chiclayo","Piura","Iquitos","Huancayo","Puno","Tacna"],
    "Argentina": ["Buenos Aires","Córdoba","Rosario","Mendoza","La Plata","Tucumán","Mar del Plata","Salta","Santa Fe","Neuquén"],
    "Chile": ["Santiago","Valparaíso","Concepción","La Serena","Antofagasta","Temuco","Viña del Mar","Puerto Montt","Iquique","Rancagua"],
    "Brasil": ["São Paulo","Río de Janeiro","Brasília","Salvador","Fortaleza","Belo Horizonte","Curitiba","Manaos","Recife","Porto Alegre"],
    "Uruguay": ["Montevideo","Salto","Paysandú","Maldonado","Rivera","Tacuarembó","Durazno","Canelones","Colonia","Artigas"],
    "Paraguay": ["Asunción","Ciudad del Este","Encarnación","Concepción","Luque","San Lorenzo","Caaguazú","Villarrica","Itauguá","Paraguarí"],
    "Bolivia": ["La Paz","Santa Cruz","Cochabamba","Sucre","Oruro","Potosí","Tarija","Trinidad","Montero","Riberalta"],
    "Ecuador": ["Quito","Guayaquil","Cuenca","Santo Domingo","Machala","Manta","Loja","Ambato","Esmeraldas","Portoviejo"],
    "Panamá": ["Ciudad de Panamá","Colón","David","Santiago de Veraguas","La Chorrera","Chitré","Penonomé","Puerto Armuelles","Bocas del Toro"],
    "Costa Rica": ["San José","Alajuela","Cartago","Heredia","Liberia","Puntarenas","Limón","San Isidro","Golfito","Grecia"],
    "Honduras": ["Tegucigalpa","San Pedro Sula","La Ceiba","Choloma","Comayagua","El Progreso","Puerto Cortés","Santa Rosa de Copán","Danlí","Juticalpa"],
    "Guatemala": ["Ciudad de Guatemala","Quetzaltenango","Escuintla","Antigua Guatemala","Huehuetenango","Chiquimula","Jalapa","Totonicapán","Mazatenango","Santa Lucía Cotzumalguapa"],
    "El Salvador": ["San Salvador","Santa Ana","San Miguel","Sonsonate","Chalatenango","Usulután","La Libertad","La Unión","Cuscatancingo","Ahuachapán"],
    "República Dominicana": ["Santo Domingo","Santiago de los Caballeros","La Romana","San Pedro de Macorís","Puerto Plata","Higüey","San Francisco de Macorís","San Cristóbal","Baní","Moca"]
  };

  const paisSelect = document.getElementById('pais_desaparicion');
  const ciudadSelect = document.getElementById('ciudad_desaparicion');

  paisSelect.addEventListener('change', function() {
    const pais = this.value;
    ciudadSelect.innerHTML = '<option value="">Seleccione ciudad</option>';
    if (ciudadesPorPais[pais]) {
      ciudadesPorPais[pais].forEach(ciudad => {
        const opt = document.createElement('option');
        opt.value = ciudad;
        opt.text = ciudad;
        ciudadSelect.appendChild(opt);
      });
    }
  });
</script>
</body>
</html>



"""
DETAIL_HTML = """
<!doctype html>
<html><head>
<meta charset="utf-8"><title>Detalle - {{ r['nombre'] }}</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<style>
  body{font-family:Arial;background:#f2f4f8;margin:0}
  header{background:#0b5dd7;color:#fff;padding:12px;text-align:center}
  .container{max-width:900px;margin:18px auto;padding:12px}
  .card{background:#fff;padding:12px;border-radius:8px;box-shadow:0 1px 6px rgba(0,0,0,0.08)}
  #map{height:380px;border-radius:6px}
  .actions button{margin-right:8px}
  .pista{background:#fff3cd;padding:8px;border-radius:6px;margin-top:8px}
</style>
</head><body>
<header><h2>Detalle del reporte</h2></header>
<div class="container">
  <div class="card">
    <h3>{{ r['nombre'] }}</h3>
    <div id="map"></div>
    <p><strong>Descripción:</strong> {{ r['descripcion'] or 'Sin descripción' }}</p>
    <p><strong>Desapareció:</strong> {{ r['ciudad_desaparicion'] }}, {{ r['pais_desaparicion'] }} ({{ r['fecha'] }})</p>
    <p><strong>Estado:</strong> {{ r['status'] }}</p>
    {% if r['ciudad_encontrado'] %}
      <p><strong>Encontrado en:</strong> {{ r['ciudad_encontrado'] }}, {{ r['pais_encontrado'] }}</p>
    {% endif %}
    <p><strong>Contacto:</strong> {{ r['contacto'] or 'No disponible' }}</p>
    {% if r['imagen'] %}<img src="{{ r['imagen'] }}" style="max-width:220px;border-radius:8px;margin-top:8px">{% endif %}

    <div style="margin-top:12px" class="actions">
      <a href="{{ url_for('editar', report_id=r['id']) }}" class="button">Editar reporte</a>
      <form style="display:inline" action="{{ url_for('eliminar', report_id=r['id']) }}" method="post" onsubmit="return confirm('Eliminar este reporte y sus pistas?')">
        <button style="background:#e53e3e;color:#fff;border:none;padding:6px 10px;border-radius:6px;cursor:pointer">Eliminar</button>
      </form>
    </div>
  </div>

  <div class="card" style="margin-top:12px">
    <h4>Marcar encontrado</h4>
    <form action="{{ url_for('marcar_encontrado', report_id=r['id']) }}" method="post">
      <select id="pais_encontrado" name="pais_encontrado" required>
        <option value="">Seleccione país</option>
      </select>
      <select id="ciudad_encontrado" name="ciudad_encontrado" required>
        <option value="">Seleccione ciudad</option>
      </select>
      <button style="margin-top:8px">Actualizar estado a Encontrado</button>
    </form>
  </div>

  <div class="card" style="margin-top:12px">
    <h4>Agregar pista (vista/registro)</h4>
    <form action="{{ url_for('agregar_pista', report_id=r['id']) }}" method="post">
      <textarea name="descripcion" placeholder="Descripción de la pista" required></textarea>
      <select id="pais_pista" name="pais" required>
        <option value="">Seleccione país</option>
      </select>
      <select id="ciudad_pista" name="ciudad" required>
        <option value="">Seleccione ciudad</option>
      </select>
      <button style="margin-top:8px">Agregar pista</button>
    </form>
  </div>

  <div class="card" style="margin-top:12px">
    <h4>Historial de pistas</h4>
    {% for p in pistas %}
      <div class="pista">
        <strong>{{ p['fecha'] }}</strong> — {{ p['descripcion'] }} <br>
        <span class="small">Lugar: {{ p['ciudad'] }}, {{ p['pais'] }}</span>
        <div style="margin-top:6px">
          <a href="{{ url_for('editar_pista', pista_id=p['id']) }}" class="button">Editar pista</a>
          <form style="display:inline" action="{{ url_for('eliminar_pista', pista_id=p['id']) }}" method="post" onsubmit="return confirm('Eliminar pista?')">
            <button style="background:#e53e3e;color:#fff;border:none;padding:6px 10px;border-radius:6px;cursor:pointer">Eliminar</button>
          </form>
        </div>
      </div>
    {% else %}
      <p>No hay pistas registradas.</p>
    {% endfor %}
  </div>

</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
  var r = {{ r|tojson }};
  var pistas = {{ pistas|tojson }};
  var map = L.map('map').setView([4.5, -74.0], 5);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png').addTo(map);

  if (r.lat_desaparicion && r.lng_desaparicion && r.lat_desaparicion!=0 && r.lng_desaparicion!=0) {
    L.circleMarker([r.lat_desaparicion, r.lng_desaparicion], {color:'red', radius:8}).addTo(map)
     .bindPopup('<b>'+r.nombre+'</b><br>Desapareció: '+(r.ciudad_desaparicion||'')+', '+(r.pais_desaparicion||''));
    map.setView([r.lat_desaparicion, r.lng_desaparicion], 8);
  }
  if (r.lat_encontrado && r.lng_encontrado) {
    L.circleMarker([r.lat_encontrado, r.lng_encontrado], {color:'green', radius:8}).addTo(map)
     .bindPopup('<b>'+r.nombre+'</b><br>Encontrado en: '+(r.ciudad_encontrado||'')+', '+(r.pais_encontrado||''));
    map.setView([r.lat_encontrado, r.lng_encontrado], 8);
  }
  pistas.forEach(function(p){
    if (p.lat && p.lng) {
      L.circleMarker([p.lat, p.lng], {color:'orange', radius:6}).addTo(map)
        .bindPopup('<b>Pista</b><br>'+p.descripcion+'<br>'+p.ciudad+', '+p.pais);
    }
  });

  const ciudadesPorPais = {
    "Colombia": ["Bogotá","Medellín","Cali","Barranquilla","Cartagena","Bucaramanga","Cúcuta","Santa Marta","Pereira","Ibagué","Manizales","Neiva"],
    "Venezuela": ["Caracas","Maracaibo","Valencia","Barquisimeto","Maracay","Ciudad Guayana","Mérida","Puerto La Cruz","San Cristóbal","Barcelona"],
    "México": ["Ciudad de México","Guadalajara","Monterrey","Cancún","Puebla","Tijuana","Mérida","León","Querétaro","Toluca"],
    "Perú": ["Lima","Arequipa","Cusco","Trujillo","Chiclayo","Piura","Iquitos","Huancayo","Puno","Tacna"],
    "Argentina": ["Buenos Aires","Córdoba","Rosario","Mendoza","La Plata","Tucumán","Mar del Plata","Salta","Santa Fe","Neuquén"],
    "Chile": ["Santiago","Valparaíso","Concepción","La Serena","Antofagasta","Temuco","Viña del Mar","Puerto Montt","Iquique","Rancagua"],
    "Brasil": ["São Paulo","Río de Janeiro","Brasília","Salvador","Fortaleza","Belo Horizonte","Curitiba","Manaos","Recife","Porto Alegre"],
    "Uruguay": ["Montevideo","Salto","Paysandú","Maldonado","Rivera","Tacuarembó","Durazno","Canelones","Colonia","Artigas"],
    "Paraguay": ["Asunción","Ciudad del Este","Encarnación","Concepción","Luque","San Lorenzo","Caaguazú","Villarrica","Itauguá","Paraguarí"],
    "Bolivia": ["La Paz","Santa Cruz","Cochabamba","Sucre","Oruro","Potosí","Tarija","Trinidad","Montero","Riberalta"],
    "Ecuador": ["Quito","Guayaquil","Cuenca","Santo Domingo","Machala","Manta","Loja","Ambato","Esmeraldas","Portoviejo"],
    "Panamá": ["Ciudad de Panamá","Colón","David","Santiago de Veraguas","La Chorrera","Chitré","Penonomé","Puerto Armuelles","Bocas del Toro"],
    "Costa Rica": ["San José","Alajuela","Cartago","Heredia","Liberia","Puntarenas","Limón","San Isidro","Golfito","Grecia"],
    "Honduras": ["Tegucigalpa","San Pedro Sula","La Ceiba","Choloma","Comayagua","El Progreso","Puerto Cortés","Santa Rosa de Copán","Danlí","Juticalpa"],
    "Guatemala": ["Ciudad de Guatemala","Quetzaltenango","Escuintla","Antigua Guatemala","Huehuetenango","Chiquimula","Jalapa","Totonicapán","Mazatenango","Santa Lucía Cotzumalguapa"],
    "El Salvador": ["San Salvador","Santa Ana","San Miguel","Sonsonate","Chalatenango","Usulután","La Libertad","La Unión","Cuscatancingo","Ahuachapán"],
    "República Dominicana": ["Santo Domingo","Santiago de los Caballeros","La Romana","San Pedro de Macorís","Puerto Plata","Higüey","San Francisco de Macorís","San Cristóbal","Baní","Moca"]
  };

  const paisSelects = [document.getElementById('pais_encontrado'), document.getElementById('pais_pista')];
  const ciudadSelects = [document.getElementById('ciudad_encontrado'), document.getElementById('ciudad_pista')];

  paisSelects.forEach((paisSelect, idx) => {
    Object.keys(ciudadesPorPais).forEach(pais => {
      const opt = document.createElement('option');
      opt.value = pais;
      opt.text = pais;
      paisSelect.appendChild(opt);
    });
    paisSelect.addEventListener('change', function() {
      const ciudadSelect = ciudadSelects[idx];
      ciudadSelect.innerHTML = '<option value="">Seleccione ciudad</option>';
      if (ciudadesPorPais[this.value]) {
        ciudadesPorPais[this.value].forEach(c => {
          const opt = document.createElement('option');
          opt.value = c;
          opt.text = c;
          ciudadSelect.appendChild(opt);
        });
      }
    });
  });
</script>
</body></html>
"""


EDIT_HTML = """
<!doctype html>
<html><head><meta charset="utf-8"><title>Editar</title></head>
<body>
  <h2>Editar reporte</h2>
  <form action="" method="post">
    <input name="nombre" value="{{ r['nombre'] }}" required><br>
    <textarea name="descripcion">{{ r['descripcion'] }}</textarea><br>
    <input name="ciudad_desaparicion" value="{{ r['ciudad_desaparicion'] }}" required><br>
    <input name="pais_desaparicion" value="{{ r['pais_desaparicion'] }}" required><br>
    <input name="contacto" value="{{ r['contacto'] }}"><br>
    <input name="imagen" value="{{ r['imagen'] }}"><br>
    <button type="submit">Guardar</button>
  </form>
  <p><a href="{{ url_for('reporte_detalle', report_id=r['id']) }}">Volver</a></p>
</body></html>
"""

EDIT_PISTA_HTML = """
<!doctype html>
<html><head><meta charset="utf-8"><title>Editar pista</title></head>
<body>
  <h2>Editar pista</h2>
  <form action="" method="post">
    <textarea name="descripcion">{{ p['descripcion'] }}</textarea><br>
    <input name="ciudad" value="{{ p['ciudad'] }}" required><br>
    <input name="pais" value="{{ p['pais'] }}" required><br>
    <button type="submit">Guardar</button>
  </form>
  <p><a href="{{ url_for('reporte_detalle', report_id=p['reporte_id']) }}">Volver</a></p>
</body></html>
"""

# -----------------------
# Ejecutar app
# -----------------------
if __name__ == "__main__":
    # Si quieres reiniciar la DB rápidamente para pruebas, descomenta estas líneas:
    # if os.path.exists(DB_NAME):
    #     os.remove(DB_NAME)
    #     migrate_db()
    app.run(debug=True)