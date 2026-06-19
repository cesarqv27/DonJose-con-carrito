from flask import Flask, render_template, request, redirect, url_for, session, flash
from functools import wraps
import sqlite3, hashlib, os
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'clave-super-secreta-2024')
DB = 'database.db'
UPLOAD_FOLDER = os.path.join('static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

ESTADOS_PEDIDO = ['pendiente', 'preparando', 'entregado', 'cancelado']


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXT


def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                rol TEXT DEFAULT 'cliente'
            );
            CREATE TABLE IF NOT EXISTS productos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                precio REAL NOT NULL,
                stock INTEGER DEFAULT 0,
                imagen TEXT,
                creado TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS servicios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                precio REAL NOT NULL,
                duracion TEXT,
                imagen TEXT,
                creado TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                email TEXT,
                telefono TEXT,
                direccion TEXT,
                foto TEXT,
                creado TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS pedidos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario_id INTEGER NOT NULL,
                cliente_nombre TEXT NOT NULL,
                cliente_email TEXT,
                cliente_telefono TEXT NOT NULL,
                cliente_direccion TEXT NOT NULL,
                total REAL NOT NULL,
                estado TEXT DEFAULT 'pendiente',
                fecha TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
            );
            CREATE TABLE IF NOT EXISTS pedido_detalle (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pedido_id INTEGER NOT NULL,
                producto_id INTEGER NOT NULL,
                producto_nombre TEXT NOT NULL,
                cantidad INTEGER NOT NULL,
                precio_unitario REAL NOT NULL,
                subtotal REAL NOT NULL,
                FOREIGN KEY (pedido_id) REFERENCES pedidos(id),
                FOREIGN KEY (producto_id) REFERENCES productos(id)
            );
        ''')

        # Migraciones suaves para bases existentes.
        for tabla, col in [('productos','imagen'),('servicios','imagen'),('clientes','foto')]:
            try:
                conn.execute(f'ALTER TABLE {tabla} ADD COLUMN {col} TEXT')
            except sqlite3.OperationalError:
                pass

        admin_pw = hashlib.sha256('admin123'.encode()).hexdigest()
        cliente_pw = hashlib.sha256('cliente123'.encode()).hexdigest()
        conn.execute('INSERT OR IGNORE INTO usuarios (nombre,email,password,rol) VALUES (?,?,?,?)',
            ('Administrador','admin@demo.com', admin_pw,'admin'))
        conn.execute('INSERT OR IGNORE INTO usuarios (nombre,email,password,rol) VALUES (?,?,?,?)',
            ('Cliente Demo','cliente@demo.com', cliente_pw,'cliente'))

        total_productos = conn.execute('SELECT COUNT(*) FROM productos').fetchone()[0]
        if total_productos == 0:
            conn.executemany('''
                INSERT INTO productos (nombre, descripcion, precio, stock, imagen)
                VALUES (?,?,?,?,NULL)
            ''', [
                ('Arroz costeño 1 kg', 'Bolsa de arroz para consumo diario.', 4.50, 25),
                ('Azúcar rubia 1 kg', 'Azúcar rubia para bebidas y cocina.', 3.80, 18),
                ('Aceite vegetal 1 L', 'Aceite para preparación de alimentos.', 8.90, 12),
                ('Leche evaporada', 'Lata de leche evaporada familiar.', 4.20, 30),
                ('Fideos tallarín', 'Paquete de fideos para sopa o tallarines.', 3.50, 20),
                ('Detergente 900 g', 'Detergente para lavado de ropa.', 7.90, 10),
            ])


def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()


def normalize_rol(rol):
    """Convierte roles antiguos a los nombres nuevos."""
    if rol == 'usuario':
        return 'cliente'
    return rol or 'cliente'


def save_image(file, prefix='img'):
    if file and file.filename and allowed_file(file.filename):
        ext = file.filename.rsplit('.', 1)[1].lower()
        import uuid
        filename = f"{prefix}_{uuid.uuid4().hex[:8]}.{ext}"
        path = os.path.join(UPLOAD_FOLDER, filename)
        file.save(path)
        return filename
    return None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login', next=request.path))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login', next=request.path))

        if session.get('user_rol') != 'admin':
            flash('No tienes permisos para entrar al panel administrativo.', 'error')
            return redirect(url_for('tienda'))

        return f(*args, **kwargs)
    return decorated


def get_cart():
    carrito = session.get('carrito', {})
    if not isinstance(carrito, dict):
        carrito = {}
    # Normalizar claves y cantidades para evitar datos viejos/rotos en sesión.
    limpio = {}
    for key, value in carrito.items():
        try:
            product_id = str(int(key))
            cantidad = int(value)
            if cantidad > 0:
                limpio[product_id] = cantidad
        except (TypeError, ValueError):
            continue
    session['carrito'] = limpio
    return limpio


def set_cart(carrito):
    session['carrito'] = {str(k): int(v) for k, v in carrito.items() if int(v) > 0}
    session.modified = True


def cart_count():
    return sum(get_cart().values())


def get_cart_items():
    carrito = get_cart()
    if not carrito:
        return [], 0

    ids = [int(pid) for pid in carrito.keys()]
    placeholders = ','.join('?' for _ in ids)
    with get_db() as conn:
        productos = conn.execute(f'''
            SELECT id, nombre, descripcion, precio, stock, imagen
            FROM productos
            WHERE id IN ({placeholders})
        ''', ids).fetchall()

    items = []
    total = 0.0
    for p in productos:
        cantidad = min(carrito.get(str(p['id']), 0), max(p['stock'], 0))
        if cantidad <= 0:
            continue
        subtotal = float(p['precio']) * cantidad
        total += subtotal
        items.append({
            'id': p['id'],
            'nombre': p['nombre'],
            'descripcion': p['descripcion'],
            'precio': float(p['precio']),
            'stock': p['stock'],
            'imagen': p['imagen'],
            'cantidad': cantidad,
            'subtotal': subtotal,
        })
    return items, total


@app.context_processor
def inject_globals():
    return {
        'carrito_cantidad': cart_count(),
        'es_admin': session.get('user_rol') == 'admin',
        'es_cliente': session.get('user_rol') == 'cliente',
    }


# ── TIENDA PÚBLICA ──
@app.route('/')
def index():
    with get_db() as conn:
        destacados = conn.execute('''
            SELECT id, nombre, descripcion, precio, stock, imagen
            FROM productos
            WHERE COALESCE(stock,0) > 0
            ORDER BY id DESC
            LIMIT 4
        ''').fetchall()
        total_productos = conn.execute('SELECT COUNT(*) FROM productos WHERE COALESCE(stock,0) > 0').fetchone()[0]
    return render_template('index.html', destacados=destacados, total_productos=total_productos)


@app.route('/tienda')
def tienda():
    q = request.args.get('q', '').strip()
    params = []
    sql = '''
        SELECT id, nombre, descripcion, precio, stock, imagen
        FROM productos
        WHERE COALESCE(stock,0) > 0
    '''
    if q:
        sql += ' AND (LOWER(nombre) LIKE ? OR LOWER(COALESCE(descripcion,"")) LIKE ?)'
        params.extend([f'%{q.lower()}%', f'%{q.lower()}%'])
    sql += ' ORDER BY nombre ASC'
    with get_db() as conn:
        productos = conn.execute(sql, params).fetchall()
    return render_template('tienda.html', productos=productos, q=q)


@app.route('/carrito')
def carrito():
    items, total = get_cart_items()
    return render_template('carrito.html', items=items, total=total)


@app.route('/carrito/agregar/<int:producto_id>', methods=['POST'])
def carrito_agregar(producto_id):
    try:
        cantidad = max(1, int(request.form.get('cantidad', 1)))
    except ValueError:
        cantidad = 1

    with get_db() as conn:
        producto = conn.execute('SELECT id, nombre, stock FROM productos WHERE id=?', (producto_id,)).fetchone()

    if not producto or producto['stock'] <= 0:
        flash('Ese producto no está disponible.', 'error')
        return redirect(request.referrer or url_for('tienda'))

    carrito_actual = get_cart()
    key = str(producto_id)
    nueva_cantidad = carrito_actual.get(key, 0) + cantidad
    carrito_actual[key] = min(nueva_cantidad, producto['stock'])
    set_cart(carrito_actual)
    flash(f'{producto["nombre"]} agregado al carrito.', 'success')
    return redirect(request.referrer or url_for('tienda'))


@app.route('/carrito/actualizar/<int:producto_id>', methods=['POST'])
def carrito_actualizar(producto_id):
    try:
        cantidad = int(request.form.get('cantidad', 1))
    except ValueError:
        cantidad = 1

    with get_db() as conn:
        producto = conn.execute('SELECT id, stock FROM productos WHERE id=?', (producto_id,)).fetchone()

    carrito_actual = get_cart()
    key = str(producto_id)
    if cantidad <= 0 or not producto:
        carrito_actual.pop(key, None)
    else:
        carrito_actual[key] = min(cantidad, producto['stock'])
    set_cart(carrito_actual)
    flash('Carrito actualizado.', 'success')
    return redirect(url_for('carrito'))


@app.route('/carrito/eliminar/<int:producto_id>', methods=['POST'])
def carrito_eliminar(producto_id):
    carrito_actual = get_cart()
    carrito_actual.pop(str(producto_id), None)
    set_cart(carrito_actual)
    flash('Producto eliminado del carrito.', 'success')
    return redirect(url_for('carrito'))


@app.route('/carrito/vaciar', methods=['POST'])
def carrito_vaciar():
    session.pop('carrito', None)
    flash('Carrito vaciado.', 'success')
    return redirect(url_for('carrito'))


@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    if session.get('user_rol') == 'admin':
        flash('Estás usando una cuenta administradora. Para comprar, usa una cuenta de cliente.', 'error')
        return redirect(url_for('tienda'))

    items, total = get_cart_items()
    if not items:
        flash('Tu carrito está vacío.', 'error')
        return redirect(url_for('tienda'))

    with get_db() as conn:
        user = conn.execute('SELECT id, nombre, email FROM usuarios WHERE id=?', (session['user_id'],)).fetchone()

    if request.method == 'POST':
        telefono = request.form.get('telefono', '').strip()
        direccion = request.form.get('direccion', '').strip()
        if not telefono or not direccion:
            flash('Completa teléfono y dirección para confirmar tu pedido.', 'error')
            return render_template('checkout.html', items=items, total=total, user=user)

        try:
            with get_db() as conn:
                conn.execute('BEGIN')

                # Revalidar stock justo antes de guardar el pedido.
                for item in items:
                    stock_actual = conn.execute('SELECT stock FROM productos WHERE id=?', (item['id'],)).fetchone()
                    if not stock_actual or stock_actual['stock'] < item['cantidad']:
                        raise ValueError(f"Stock insuficiente para {item['nombre']}.")

                cur = conn.execute('''
                    INSERT INTO pedidos (usuario_id, cliente_nombre, cliente_email, cliente_telefono, cliente_direccion, total, estado)
                    VALUES (?,?,?,?,?,?,?)
                ''', (user['id'], user['nombre'], user['email'], telefono, direccion, total, 'pendiente'))
                pedido_id = cur.lastrowid

                for item in items:
                    conn.execute('''
                        INSERT INTO pedido_detalle (pedido_id, producto_id, producto_nombre, cantidad, precio_unitario, subtotal)
                        VALUES (?,?,?,?,?,?)
                    ''', (pedido_id, item['id'], item['nombre'], item['cantidad'], item['precio'], item['subtotal']))
                    conn.execute('UPDATE productos SET stock = stock - ? WHERE id=?', (item['cantidad'], item['id']))

                conn.commit()

            session.pop('carrito', None)
            flash('Pedido confirmado correctamente.', 'success')
            return redirect(url_for('pedido_confirmado', id=pedido_id))

        except ValueError as e:
            flash(str(e), 'error')
            return redirect(url_for('carrito'))
        except sqlite3.Error:
            flash('No se pudo registrar el pedido. Inténtalo nuevamente.', 'error')

    return render_template('checkout.html', items=items, total=total, user=user)


@app.route('/pedido/confirmado/<int:id>')
@login_required
def pedido_confirmado(id):
    return pedido_detalle(id, modo='cliente')


@app.route('/mis-pedidos')
@login_required
def mis_pedidos():
    if session.get('user_rol') == 'admin':
        return redirect(url_for('pedidos'))
    with get_db() as conn:
        pedidos = conn.execute('''
            SELECT id, total, estado, fecha
            FROM pedidos
            WHERE usuario_id=?
            ORDER BY id DESC
        ''', (session['user_id'],)).fetchall()
    return render_template('mis_pedidos.html', pedidos=pedidos)


# ── AUTH ──
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        pw = hash_pw(request.form['password'])
        with get_db() as conn:
            user = conn.execute('SELECT * FROM usuarios WHERE email=? AND password=?',(email,pw)).fetchone()
        if user:
            rol = normalize_rol(user['rol'])
            session['user_id'] = user['id']
            session['user_nombre'] = user['nombre']
            session['user_rol'] = rol

            next_url = request.args.get('next')
            if next_url and next_url.startswith('/') and not next_url.startswith('//'):
                return redirect(next_url)
            if rol == 'admin':
                return redirect(url_for('dashboard'))
            return redirect(url_for('tienda'))
        flash('Correo o contraseña incorrectos','error')
    return render_template('login.html')


@app.route('/registro', methods=['GET','POST'])
def registro():
    if session.get('user_id'):
        return redirect(url_for('dashboard') if session.get('user_rol') == 'admin' else url_for('tienda'))

    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        password2 = request.form.get('password2', '').strip()

        if not nombre or not email or not password:
            flash('Completa todos los campos obligatorios.', 'error')
            return render_template('registro.html', item=request.form)
        if password != password2:
            flash('Las contraseñas no coinciden.', 'error')
            return render_template('registro.html', item=request.form)
        if len(password) < 4:
            flash('La contraseña debe tener al menos 4 caracteres.', 'error')
            return render_template('registro.html', item=request.form)

        try:
            with get_db() as conn:
                cur = conn.execute('''
                    INSERT INTO usuarios (nombre,email,password,rol)
                    VALUES (?,?,?,?)
                ''', (nombre, email, hash_pw(password), 'cliente'))
                user_id = cur.lastrowid
            session['user_id'] = user_id
            session['user_nombre'] = nombre
            session['user_rol'] = 'cliente'
            flash('Cuenta creada. Ya puedes confirmar tu compra.', 'success')
            return redirect(url_for('checkout') if get_cart() else url_for('tienda'))
        except sqlite3.IntegrityError:
            flash('Ese correo ya está registrado. Inicia sesión o usa otro correo.', 'error')

    return render_template('registro.html', item=None)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


# ── DASHBOARD ADMIN ──
@app.route('/dashboard')
@admin_required
def dashboard():
    with get_db() as conn:
        stats = {
            'productos': conn.execute('SELECT COUNT(*) FROM productos').fetchone()[0],
            'servicios': conn.execute('SELECT COUNT(*) FROM servicios').fetchone()[0],
            'clientes':  conn.execute('SELECT COUNT(*) FROM clientes').fetchone()[0],
            'usuarios':  conn.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0],
            'pedidos': conn.execute('SELECT COUNT(*) FROM pedidos').fetchone()[0],
            'pedidos_pendientes': conn.execute("SELECT COUNT(*) FROM pedidos WHERE estado='pendiente'").fetchone()[0],
            'ventas_total': conn.execute("SELECT COALESCE(SUM(total),0) FROM pedidos WHERE estado != 'cancelado'").fetchone()[0],
            'stock_bajo': conn.execute('SELECT COUNT(*) FROM productos WHERE COALESCE(stock,0) <= 5').fetchone()[0],
            'sin_stock': conn.execute('SELECT COUNT(*) FROM productos WHERE COALESCE(stock,0) = 0').fetchone()[0],
            'valor_inventario': conn.execute('SELECT COALESCE(SUM(COALESCE(precio,0) * COALESCE(stock,0)),0) FROM productos').fetchone()[0],
            'precio_promedio': conn.execute('SELECT COALESCE(AVG(precio),0) FROM productos').fetchone()[0],
        }
        ultimos_productos = conn.execute('''
            SELECT id, nombre, descripcion, precio, stock, imagen, creado
            FROM productos
            ORDER BY id DESC
            LIMIT 5
        ''').fetchall()
        productos_stock_bajo = conn.execute('''
            SELECT id, nombre, precio, stock, imagen
            FROM productos
            WHERE COALESCE(stock,0) <= 5
            ORDER BY stock ASC, id DESC
            LIMIT 5
        ''').fetchall()
        ultimos_pedidos = conn.execute('''
            SELECT id, cliente_nombre, total, estado, fecha
            FROM pedidos
            ORDER BY id DESC
            LIMIT 5
        ''').fetchall()

    return render_template(
        'dashboard.html',
        stats=stats,
        ultimos_productos=ultimos_productos,
        productos_stock_bajo=productos_stock_bajo,
        ultimos_pedidos=ultimos_pedidos,
        fecha_actual=datetime.now().strftime('%d/%m/%Y')
    )


# ── PEDIDOS ADMIN ──
@app.route('/pedidos')
@admin_required
def pedidos():
    estado = request.args.get('estado', '').strip()
    params = []
    sql = '''
        SELECT p.id, p.cliente_nombre, p.cliente_email, p.cliente_telefono,
               p.total, p.estado, p.fecha, u.email AS usuario_email
        FROM pedidos p
        LEFT JOIN usuarios u ON u.id = p.usuario_id
    '''
    if estado in ESTADOS_PEDIDO:
        sql += ' WHERE p.estado=?'
        params.append(estado)
    sql += ' ORDER BY p.id DESC'
    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return render_template('pedidos.html', pedidos=rows, estados=ESTADOS_PEDIDO, estado=estado)


@app.route('/pedidos/<int:id>')
@admin_required
def pedido_admin_detalle(id):
    return pedido_detalle(id, modo='admin')


@app.route('/pedidos/estado/<int:id>', methods=['POST'])
@admin_required
def pedido_estado(id):
    estado = request.form.get('estado')
    if estado not in ESTADOS_PEDIDO:
        flash('Estado inválido.', 'error')
        return redirect(url_for('pedido_admin_detalle', id=id))
    with get_db() as conn:
        conn.execute('UPDATE pedidos SET estado=? WHERE id=?', (estado, id))
    flash('Estado del pedido actualizado.', 'success')
    return redirect(url_for('pedido_admin_detalle', id=id))


def pedido_detalle(id, modo='cliente'):
    with get_db() as conn:
        pedido = conn.execute('''
            SELECT p.*, u.email AS usuario_email
            FROM pedidos p
            LEFT JOIN usuarios u ON u.id = p.usuario_id
            WHERE p.id=?
        ''', (id,)).fetchone()
        if not pedido:
            flash('Pedido no encontrado.', 'error')
            return redirect(url_for('pedidos') if session.get('user_rol') == 'admin' else url_for('mis_pedidos'))

        if session.get('user_rol') != 'admin' and pedido['usuario_id'] != session.get('user_id'):
            flash('No tienes permiso para ver este pedido.', 'error')
            return redirect(url_for('mis_pedidos'))

        detalles = conn.execute('''
            SELECT * FROM pedido_detalle
            WHERE pedido_id=?
            ORDER BY id ASC
        ''', (id,)).fetchall()
    return render_template('pedido_detalle.html', pedido=pedido, detalles=detalles, estados=ESTADOS_PEDIDO, modo=modo)


# ── CRUD USUARIOS ──
@app.route('/usuarios')
@admin_required
def usuarios():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM usuarios ORDER BY id DESC').fetchall()
    return render_template('tabla.html', titulo='Usuarios', items=rows,
        columnas=['ID','Nombre','Correo','Rol'],
        campos_key=['id','nombre','email','rol'],
        crear_url=url_for('usuario_crear'), entidad='usuario', con_imagen=False)


@app.route('/usuarios/crear', methods=['GET','POST'])
@admin_required
def usuario_crear():
    if request.method == 'POST':
        nombre = request.form['nombre'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password'].strip()
        rol = request.form['rol']

        if not password:
            flash('La contraseña es obligatoria para crear un usuario', 'error')
            return render_template('form.html', titulo='Nuevo Usuario', entidad='usuario',
                campos=usuario_campos(), accion=url_for('usuario_crear'),
                item=request.form, con_imagen=False)

        try:
            with get_db() as conn:
                conn.execute(
                    'INSERT INTO usuarios (nombre,email,password,rol) VALUES (?,?,?,?)',
                    (nombre, email, hash_pw(password), rol)
                )
            flash('Usuario creado', 'success')
            return redirect(url_for('usuarios'))

        except sqlite3.IntegrityError:
           flash('Ese correo ya está registrado. Usa otro correo.', 'error')
           return render_template('form.html', titulo='Nuevo Usuario', entidad='usuario',
           campos=usuario_campos(), accion=url_for('usuario_crear'),
            item=request.form, con_imagen=False)

    return render_template('form.html', titulo='Nuevo Usuario', entidad='usuario',
        campos=usuario_campos(), accion=url_for('usuario_crear'), item=None, con_imagen=False)


@app.route('/usuarios/editar/<int:id>', methods=['GET','POST'])
@admin_required
def usuario_editar(id):
    with get_db() as conn:
        item = conn.execute('SELECT * FROM usuarios WHERE id=?', (id,)).fetchone()

    if not item:
        flash('Usuario no encontrado', 'error')
        return redirect(url_for('usuarios'))

    if request.method == 'POST':
        nombre = request.form['nombre'].strip()
        email = request.form['email'].strip().lower()
        rol = request.form['rol']
        password = request.form.get('password', '').strip()

        try:
            with get_db() as conn:
                conn.execute(
                    'UPDATE usuarios SET nombre=?, email=?, rol=? WHERE id=?',
                    (nombre, email, rol, id)
                )

                if password:
                    conn.execute(
                        'UPDATE usuarios SET password=? WHERE id=?',
                        (hash_pw(password), id)
                    )

            flash('Usuario actualizado', 'success')
            return redirect(url_for('usuarios'))

        except sqlite3.IntegrityError:
            flash('Ese correo ya está registrado por otro usuario.', 'error')
            return render_template('form.html', titulo='Editar Usuario', entidad='usuario',
                campos=usuario_campos(), accion=url_for('usuario_editar', id=id),
                item=request.form, con_imagen=False)

    return render_template('form.html', titulo='Editar Usuario', entidad='usuario',
        campos=usuario_campos(), accion=url_for('usuario_editar', id=id), item=item, con_imagen=False)


@app.route('/usuarios/eliminar/<int:id>', methods=['POST'])
@admin_required
def usuario_eliminar(id):
    with get_db() as conn:
        conn.execute('DELETE FROM usuarios WHERE id=?',(id,))
    flash('Usuario eliminado','success')
    return redirect(url_for('usuarios'))


def usuario_campos():
    return [
        {'name':'nombre','label':'Nombre','type':'text','required':True},
        {'name':'email','label':'Correo','type':'email','required':True},
        {'name':'password','label':'Contraseña','type':'password','required':False},
        {'name':'rol','label':'Rol','type':'select','opciones':['admin','cliente'],'required':True},
    ]


# ── CRUD PRODUCTOS ──
@app.route('/productos')
@admin_required
def productos():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM productos ORDER BY id DESC').fetchall()
    return render_template('tabla.html', titulo='Productos', items=rows,
        columnas=['Imagen','ID','Nombre','Descripción','Precio','Stock','Creado'],
        campos_key=['imagen','id','nombre','descripcion','precio','stock','creado'],
        crear_url=url_for('producto_crear'), entidad='producto', con_imagen=True, img_col='imagen')


@app.route('/productos/crear', methods=['GET','POST'])
@admin_required
def producto_crear():
    if request.method == 'POST':
        imagen = save_image(request.files.get('imagen'), 'prod')
        with get_db() as conn:
            conn.execute('INSERT INTO productos (nombre,descripcion,precio,stock,imagen) VALUES (?,?,?,?,?)',
                (request.form['nombre'],request.form['descripcion'],
                 request.form['precio'],request.form['stock'], imagen))
        flash('Producto creado','success')
        return redirect(url_for('productos'))
    return render_template('form.html', titulo='Nuevo Producto', entidad='producto',
        campos=producto_campos(), accion=url_for('producto_crear'), item=None, con_imagen=True, img_col='imagen')


@app.route('/productos/editar/<int:id>', methods=['GET','POST'])
@admin_required
def producto_editar(id):
    with get_db() as conn:
        item = conn.execute('SELECT * FROM productos WHERE id=?',(id,)).fetchone()
        if not item:
            flash('Producto no encontrado', 'error')
            return redirect(url_for('productos'))
        if request.method == 'POST':
            imagen = save_image(request.files.get('imagen'), 'prod')
            if not imagen:
                imagen = item['imagen']
            conn.execute('UPDATE productos SET nombre=?,descripcion=?,precio=?,stock=?,imagen=? WHERE id=?',
                (request.form['nombre'],request.form['descripcion'],
                 request.form['precio'],request.form['stock'],imagen,id))
            flash('Producto actualizado','success')
            return redirect(url_for('productos'))
    return render_template('form.html', titulo='Editar Producto', entidad='producto',
        campos=producto_campos(), accion=url_for('producto_editar',id=id), item=item, con_imagen=True, img_col='imagen')


@app.route('/productos/eliminar/<int:id>', methods=['POST'])
@admin_required
def producto_eliminar(id):
    with get_db() as conn:
        row = conn.execute('SELECT imagen FROM productos WHERE id=?',(id,)).fetchone()
        if row and row['imagen']:
            try: os.remove(os.path.join(UPLOAD_FOLDER, row['imagen']))
            except OSError: pass
        conn.execute('DELETE FROM productos WHERE id=?',(id,))
    flash('Producto eliminado','success')
    return redirect(url_for('productos'))


def producto_campos():
    return [
        {'name':'nombre','label':'Nombre del producto','type':'text','required':True},
        {'name':'descripcion','label':'Descripción','type':'textarea','required':False},
        {'name':'precio','label':'Precio (S/.)','type':'number','required':True},
        {'name':'stock','label':'Stock (unidades)','type':'number','required':True},
    ]


# ── CRUD SERVICIOS ──
@app.route('/servicios')
@admin_required
def servicios():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM servicios ORDER BY id DESC').fetchall()
    return render_template('tabla.html', titulo='Servicios', items=rows,
        columnas=['Imagen','ID','Nombre','Descripción','Precio','Duración','Creado'],
        campos_key=['imagen','id','nombre','descripcion','precio','duracion','creado'],
        crear_url=url_for('servicio_crear'), entidad='servicio', con_imagen=True, img_col='imagen')


@app.route('/servicios/crear', methods=['GET','POST'])
@admin_required
def servicio_crear():
    if request.method == 'POST':
        imagen = save_image(request.files.get('imagen'), 'serv')
        with get_db() as conn:
            conn.execute('INSERT INTO servicios (nombre,descripcion,precio,duracion,imagen) VALUES (?,?,?,?,?)',
                (request.form['nombre'],request.form['descripcion'],
                 request.form['precio'],request.form['duracion'], imagen))
        flash('Servicio creado','success')
        return redirect(url_for('servicios'))
    return render_template('form.html', titulo='Nuevo Servicio', entidad='servicio',
        campos=servicio_campos(), accion=url_for('servicio_crear'), item=None, con_imagen=True, img_col='imagen')


@app.route('/servicios/editar/<int:id>', methods=['GET','POST'])
@admin_required
def servicio_editar(id):
    with get_db() as conn:
        item = conn.execute('SELECT * FROM servicios WHERE id=?',(id,)).fetchone()
        if not item:
            flash('Servicio no encontrado', 'error')
            return redirect(url_for('servicios'))
        if request.method == 'POST':
            imagen = save_image(request.files.get('imagen'), 'serv')
            if not imagen:
                imagen = item['imagen']
            conn.execute('UPDATE servicios SET nombre=?,descripcion=?,precio=?,duracion=?,imagen=? WHERE id=?',
                (request.form['nombre'],request.form['descripcion'],
                 request.form['precio'],request.form['duracion'],imagen,id))
            flash('Servicio actualizado','success')
            return redirect(url_for('servicios'))
    return render_template('form.html', titulo='Editar Servicio', entidad='servicio',
        campos=servicio_campos(), accion=url_for('servicio_editar',id=id), item=item, con_imagen=True, img_col='imagen')


@app.route('/servicios/eliminar/<int:id>', methods=['POST'])
@admin_required
def servicio_eliminar(id):
    with get_db() as conn:
        row = conn.execute('SELECT imagen FROM servicios WHERE id=?',(id,)).fetchone()
        if row and row['imagen']:
            try: os.remove(os.path.join(UPLOAD_FOLDER, row['imagen']))
            except OSError: pass
        conn.execute('DELETE FROM servicios WHERE id=?',(id,))
    flash('Servicio eliminado','success')
    return redirect(url_for('servicios'))


def servicio_campos():
    return [
        {'name':'nombre','label':'Nombre del servicio','type':'text','required':True},
        {'name':'descripcion','label':'Descripción','type':'textarea','required':False},
        {'name':'precio','label':'Precio (S/.)','type':'number','required':True},
        {'name':'duracion','label':'Duración','type':'text','required':False},
    ]


# ── CRUD CLIENTES ADMIN ──
@app.route('/clientes')
@admin_required
def clientes():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM clientes ORDER BY id DESC').fetchall()
    return render_template('tabla.html', titulo='Clientes', items=rows,
        columnas=['Foto','ID','Nombre','Correo','Teléfono','Dirección','Creado'],
        campos_key=['foto','id','nombre','email','telefono','direccion','creado'],
        crear_url=url_for('cliente_crear'), entidad='cliente', con_imagen=True, img_col='foto')


@app.route('/clientes/crear', methods=['GET','POST'])
@admin_required
def cliente_crear():
    if request.method == 'POST':
        foto = save_image(request.files.get('foto'), 'cli')
        with get_db() as conn:
            conn.execute('INSERT INTO clientes (nombre,email,telefono,direccion,foto) VALUES (?,?,?,?,?)',
                (request.form['nombre'],request.form['email'],
                 request.form['telefono'],request.form['direccion'], foto))
        flash('Cliente creado','success')
        return redirect(url_for('clientes'))
    return render_template('form.html', titulo='Nuevo Cliente', entidad='cliente',
        campos=cliente_campos(), accion=url_for('cliente_crear'), item=None, con_imagen=True, img_col='foto')


@app.route('/clientes/editar/<int:id>', methods=['GET','POST'])
@admin_required
def cliente_editar(id):
    with get_db() as conn:
        item = conn.execute('SELECT * FROM clientes WHERE id=?', (id,)).fetchone()

        if not item:
            flash('Cliente no encontrado', 'error')
            return redirect(url_for('clientes'))

        if request.method == 'POST':
            foto = save_image(request.files.get('foto'), 'cli')

            if not foto:
                foto = item['foto']

            conn.execute(
                'UPDATE clientes SET nombre=?, email=?, telefono=?, direccion=?, foto=? WHERE id=?',
                (
                    request.form['nombre'],
                    request.form['email'],
                    request.form['telefono'],
                    request.form['direccion'],
                    foto,
                    id
                )
            )

            flash('Cliente actualizado', 'success')
            return redirect(url_for('clientes'))

    return render_template(
        'form.html',
        titulo='Editar Cliente',
        entidad='cliente',
        campos=cliente_campos(),
        accion=url_for('cliente_editar', id=id),
        item=item,
        con_imagen=True,
        img_col='foto'
    )


@app.route('/clientes/eliminar/<int:id>', methods=['POST'])
@admin_required
def cliente_eliminar(id):
    with get_db() as conn:
        row = conn.execute('SELECT foto FROM clientes WHERE id=?',(id,)).fetchone()
        if row and row['foto']:
            try: os.remove(os.path.join(UPLOAD_FOLDER, row['foto']))
            except OSError: pass
        conn.execute('DELETE FROM clientes WHERE id=?',(id,))
    flash('Cliente eliminado','success')
    return redirect(url_for('clientes'))


def cliente_campos():
    return [
        {'name':'nombre','label':'Nombre completo','type':'text','required':True},
        {'name':'email','label':'Correo electrónico','type':'email','required':False},
        {'name':'telefono','label':'Teléfono','type':'text','required':False},
        {'name':'direccion','label':'Dirección','type':'text','required':False},
    ]


init_db()

if __name__ == '__main__':
    app.run(debug=True)
