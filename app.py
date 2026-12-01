import glob
import json   # MODIFICADO: guarda el texto/imagen del módulo Nosotros
import math   # MODIFICADO: validar que los números no sean NaN/infinito
import os
import re     # MODIFICADO: validar usuario y links
from dotenv import load_dotenv
load_dotenv() 
import shutil
import subprocess
import sys
import threading
import uuid
from datetime import date, datetime, time, timedelta
from functools import wraps
from getpass import getpass#es para no mostrar la contraseña mientras la escribe


import psycopg2#permite la conexión con Postgre
from flask import Flask, jsonify, request, send_from_directory, session #jsonify convierte datos en respuestas JSON para enviarlas a react
from flask_cors import CORS#hace que flask y react se comuniquen apesar de estar en puertos distintos
from werkzeug.security import check_password_hash, generate_password_hash

from cifrado import cifrar, descifrar   # cifrado de los datos del cliente (ver cifrado.py)

app = Flask(__name__)
app.secret_key = os.environ['FLASK_SECRET_KEY']# Clave para proteger la sesión (la cookie del usuario)
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024   # las imágenes subidas pueden pesar máximo 5 MB

# Carpeta donde se guardan las imágenes de referencia de las direcciones
CARPETA_IMAGENES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
EXTENSIONES = {'png', 'jpg', 'jpeg', 'webp', 'gif'}

# REGLA DE NEGOCIO: ¿todo pedido del cliente necesita su dirección registrada?
#   True  -> sí, siempre (PickUp y Domicilio)
#   False -> solo cuando pide entrega a domicilio
DIRECCION_EN_TODO_PEDIDO = True

# React corre en otro puerto (5173), así que hay que permitirle hablar con Flask
CORS(app, supports_credentials=True, origins=['http://localhost:5173'])


# MODIFICADO: si una imagen pesa más de 5 MB, Flask respondía con HTML y React no mostraba nada.
# Ahora responde JSON con el mensaje.
@app.errorhandler(413)
def archivo_muy_grande(_):
    return jsonify(error='El archivo pesa más de 5 MB'), 413


# Cada rol de la aplicación usa SU cuenta de PostgreSQL. Así la base de datos
# (y no solo Flask) impide lo que ese rol no puede hacer.
# Si algún día las cambias con ALTER ROLE, ponlas aquí o en variables de entorno.
HOST, PUERTO, BASE = 'localhost', 5432, 'castekDB'   # dónde está PostgreSQL y cómo se llama la base

CUENTAS = {
    'postgres':      ('postgres',        os.environ['PG_CLAVE_POSTGRES']),
    'auth':          ('castek_auth',     os.environ['PG_CLAVE_AUTH']),
    'Cliente':       ('castek_cliente',  os.environ['PG_CLAVE_CLIENTE']),
    'Vendedor':      ('castek_vendedor', os.environ['PG_CLAVE_VENDEDOR']),
    'Administrador': ('castek_admin',    os.environ['PG_CLAVE_ADMIN']),
}

def Conexion(cuenta='postgres'):
    # Abre la conexión a PostgreSQL con la cuenta indicada (ver CUENTAS)
    usuario, clave = CUENTAS[cuenta]
    try:
        return psycopg2.connect(host=HOST, port=PUERTO, dbname=BASE, user=usuario, password=clave)
    except UnicodeDecodeError:
        # En Windows en español, PostgreSQL manda sus errores con acentos (ó, é) y Python no
        # logra leerlos. Es decir: la conexión FALLÓ, pero el texto del error no se puede mostrar.
        raise SystemExit(
            f"\nNo se pudo conectar a PostgreSQL con el usuario '{usuario}'.\n"
            "Causas más comunes:\n"
            f"  1. La contraseña de '{usuario}' no es la que está en app.py (diccionario CUENTAS).\n"
            "  2. PostgreSQL está apagado (Servicios de Windows -> postgresql).\n"
            "  3. La base 'castekDB' no existe o se escribió distinto.\n"
        )


def conexion_de_sesion():
    # La conexión que corresponde al rol de quien tiene la sesión abierta
    conn = Conexion(session['rol'])
    # Le avisa a la base QUIÉN es la persona (sale de la sesión, nunca del navegador).
    # Los triggers de bitácora lo usan para anotar quién hizo cada cambio.
    cur = conn.cursor()
    cur.execute("SELECT set_config('app.id_usuario', %s, false)", (str(session['id']),))
    conn.commit()
    return conn


# UNA SESIÓN POR USUARIO
# Se recuerda en memoria qué cuentas están en uso: { nombre de usuario: {token, visto} }.
# La pantalla avisa cada ~45 s que sigue abierta; si pasan 3 minutos sin avisos (cerraron la
# pestaña sin salir) la cuenta se libera sola. Si Flask se reinicia, todos deben entrar de nuevo.
SESIONES = {}
CANDADO_SESIONES = threading.Lock()
LIBERAR_TRAS = timedelta(minutes=3)


@app.before_request
def vigilar_sesion():
    # Cada petición a /api renueva "visto". Si la sesión de esta cookie ya no es la vigente, se cierra.
    if 'id' not in session or not request.path.startswith('/api/'):
        return None
    with CANDADO_SESIONES:
        activa = SESIONES.get(session.get('usuario'))
        if activa is None or activa['token'] != session.get('token'):
            session.clear()
        else:
            activa['visto'] = datetime.now()
    return None


def cerrar_sesiones_de(id_usuario):
    # Cuando el administrador desactiva a alguien o le cambia la contraseña, su sesión abierta se cierra
    if id_usuario == session.get('id'):
        return
    with CANDADO_SESIONES:
        for nombre in [n for n, a in SESIONES.items() if a.get('id') == id_usuario]:
            del SESIONES[nombre]


# LOGIN
@app.post('/api/login')
def login():
    datos = request.get_json(silent=True) or {} # lo que manda React: {"usuario": "...", "password": "..."}  (MODIFICADO: ya no truena si llega vacío)
    usuario = (datos.get('usuario') or '').strip()
    password = datos.get('password') or ''
    if not usuario or not password:   # MODIFICADO: validación de campos vacíos
        return jsonify(error='Escribe tu usuario y tu contraseña'), 400

    conn = Conexion('auth')   # el "portero": solo puede consultar usuarios para el login
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id_usuario, u.nom_usua, u.contrasena, r.nom_rol
           FROM usuario u
           JOIN rol r ON r.id_rol = u.id_rol
           WHERE u.nom_usua = %s AND u.estado = TRUE""",
        (usuario,),
    )
    fila = cur.fetchone()      # None si el usuario no existe
    conn.close()

    # Se compara la contraseña escrita contra el HASH guardado en la base.
    if fila is None or not check_password_hash(fila[2], password):
        return jsonify(error='Usuario o contraseña incorrectos'), 401

    # Si esa cuenta ya está abierta en otro navegador/equipo, no se deja entrar.
    # (Desde el mismo navegador sí: la cookie trae el mismo token.)
    with CANDADO_SESIONES:
        activa = SESIONES.get(fila[1])
        en_uso = (activa is not None
                  and datetime.now() - activa['visto'] < LIBERAR_TRAS
                  and session.get('token') != activa['token'])
        if en_uso:
            return jsonify(error='Esta sesión está siendo utilizada por otra persona. '
                                 'Intenta más tarde o pide que cierre su sesión.'), 409
        token = uuid.uuid4().hex
        SESIONES[fila[1]] = {'token': token, 'visto': datetime.now(), 'id': fila[0]}

    # Se guarda en la sesión quién es y qué rol tiene.
    session.clear()
    session['token'] = token
    session['id'] = fila[0]
    session['usuario'] = fila[1]
    session['rol'] = fila[3]

    # NUEVO: si el administrador restableció su contraseña, debe cambiarla antes de usar el sistema
    debe_cambiar = debe_cambiar_password(fila[0])
    if debe_cambiar:
        session['debe_cambiar'] = True

    # React recibe el rol y con eso decide qué pantalla mostrar.
    return jsonify(usuario=fila[1], rol=fila[3], debe_cambiar=debe_cambiar)   # NUEVO: debe_cambiar
#-------------------------------------------------------------------------------------


# ESTA ES LA RUTA NUEVA: React la llama al abrir o recargar la página
# para saber si ya hay una sesión abierta y con qué rol.
@app.get('/api/me')
def me():
    if 'id' not in session:
        return jsonify(error='Sin sesión'), 401
    return jsonify(usuario=session['usuario'], rol=session['rol'], debe_cambiar=bool(session.get('debe_cambiar')))   # NUEVO: debe_cambiar


@app.post('/api/logout')
def logout():
    with CANDADO_SESIONES:   # libera la cuenta para que otra persona pueda entrar
        activa = SESIONES.get(session.get('usuario'))
        if activa and activa['token'] == session.get('token'):
            del SESIONES[session['usuario']]
    session.clear()
    return jsonify(mensaje='Sesión cerrada')


# ---------------------------------------------------------------- MENÚ
@app.get('/api/productos')
def productos():
    if 'id' not in session:
        return jsonify(error='Sin sesión'), 401

    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT pv.id_tipo_prod_vent, p.id_prod, p.nom_prod, pv.precio, t.nom_tipo_venta, p.stock, p.imagen
           FROM producto p
           JOIN presentprodvent pv ON pv.id_prod = p.id_prod
           JOIN tipoventa t        ON t.id_tipo_venta = pv.id_tipo_venta
           WHERE p.estado = TRUE
           ORDER BY p.id_prod"""
    )
    filas = cur.fetchall()
    conn.close()

    # id = la presentación (producto + cómo se vende). Es lo que usará el carrito.
    return jsonify([
        {'id': f[0], 'id_prod': f[1], 'nombre': f[2], 'precio': float(f[3]), 'tipo': f[4], 'stock': f[5],
         'imagen': f[6] or ''}
        for f in filas
    ])


# ---------------------------------------------------------------- AYUDAS
def solo_rol(*roles):
    # Decorador: la ruta solo funciona si hay sesión y el rol es uno de los indicados
    def decorador(funcion):
        @wraps(funcion)
        def envuelta(*args, **kwargs):
            if 'id' not in session:
                return jsonify(error='Sin sesión'), 401
            if session['rol'] not in roles:
                return jsonify(error='No tienes permiso para esto'), 403
            return funcion(*args, **kwargs)
        return envuelta
    return decorador


def mensaje_de(error):
    # Saca el texto que escribieron los triggers con RAISE EXCEPTION (ej. "Stock insuficiente...")
    return (error.diag.message_primary or str(error)) if hasattr(error, 'diag') else str(error)


def url_valida(texto):
    # MODIFICADO (NUEVO): el link de ubicación debe empezar con http:// o https:// (evita javascript: y texto suelto)
    return len(texto) <= 500 and bool(re.fullmatch(r'https?://[^\s/$.?#][^\s]*', texto))


def lineas_de_items(cur, items):
    # MODIFICADO (NUEVO): convierte [{id, cantidad}] en [(id_prod, id_tipo_venta, cantidad)] y junta los repetidos.
    # Lo usan los pedidos que registra el personal y la edición del administrador.
    juntas = {}
    for it in items:
        if not isinstance(it, dict):
            raise ValueError('Producto no válido')
        cantidad = int(it.get('cantidad', 0))
        if cantidad <= 0:
            raise ValueError('Cantidad no válida')
        cur.execute('SELECT id_prod, id_tipo_venta FROM presentprodvent WHERE id_tipo_prod_vent = %s', (it.get('id'),))
        pres = cur.fetchone()
        if pres is None:
            raise ValueError('Uno de los productos ya no existe')
        juntas[pres] = juntas.get(pres, 0) + cantidad
    return [(p, t, c) for (p, t), c in juntas.items()]


def datos_cliente(cur):
    # (id_client, id_direc) del cliente que tiene la sesión abierta, o None
    cur.execute('SELECT id_client, id_direc FROM cliente WHERE id_usuario = %s', (session['id'],))
    return cur.fetchone()


# ---------------------------------------------------------------- CREAR CUENTA (pública)
@app.post('/api/registro')
def registro():
    d = request.get_json() or {}
    usuario = d.get('usuario', '').strip()
    password = d.get('password', '')
    nombre = d.get('nombre', '').strip()
    if not usuario or not nombre or not d.get('ap', '').strip() or len(password) < 6:
        return jsonify(error='Escribe tu nombre, tu apellido paterno, un usuario y una contraseña de al menos 6 caracteres'), 400
    # MODIFICADO: validaciones nuevas
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,30}', usuario):
        return jsonify(error='El usuario debe tener de 3 a 30 caracteres (letras, números, punto, guion o guion bajo, sin espacios)'), 400
    tel = (d.get('telefono') or '').strip()
    if tel and not (tel.isdigit() and len(tel) == 10):
        return jsonify(error='El teléfono debe tener 10 dígitos'), 400

    conn = Conexion('auth')
    cur = conn.cursor()
    try:
        # La función de la base SIEMPRE crea el usuario con rol Cliente
        cur.execute(
            'SELECT registrar_cliente(%s, %s, %s, %s, %s, %s, %s, %s, %s)',
            (usuario, generate_password_hash(password), cifrar(nombre),
             cifrar(d.get('ap', '').strip() or None), cifrar(d.get('am', '').strip() or None),
             cifrar(d.get('telefono', '').strip() or None), cifrar(d.get('calle', '').strip() or None),
             cifrar(d.get('numero', '').strip() or None), cifrar(d.get('cruzamientos', '').strip() or None)),
        )
        conn.commit()
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return jsonify(error='Ese usuario ya existe, elige otro'), 409
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Cuenta creada, ya puedes iniciar sesión'), 201


# ---------------------------------------------------------------- PERFIL DEL CLIENTE
@app.get('/uploads/<nombre>')
def ver_imagen(nombre):
    return send_from_directory(CARPETA_IMAGENES, nombre)


@app.get('/api/perfil')
@solo_rol('Cliente')
def perfil_ver():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT c.nombre, c.ap, c.am, c.telefono, d.calle, d.numero, d.cruzamientos,
                  d.ima_ref, d.com_ref, d.link_ubi
           FROM cliente c LEFT JOIN direccion d ON d.id_direc = c.id_direc
           WHERE c.id_usuario = %s""",
        (session['id'],),
    )
    f = cur.fetchone()
    conn.close()
    if f is None:
        return jsonify(error='Tu cuenta no tiene registro de cliente'), 404
    claves = ['nombre', 'ap', 'am', 'telefono', 'calle', 'numero', 'cruzamientos', 'imagen', 'comentario', 'ubicacion']
    perfil = {k: (descifrar(v) or '') for k, v in zip(claves, f)}   # descifra los datos del cliente
    perfil['direccion_siempre'] = DIRECCION_EN_TODO_PEDIDO          # la pantalla del carrito usa esta regla
    return jsonify(perfil)


@app.put('/api/perfil')
@solo_rol('Cliente')
def perfil_guardar():
    f = request.form   # el formulario llega como FormData (porque puede traer una imagen)
    nombre = f.get('nombre', '').strip()
    calle = f.get('calle', '').strip()
    if not nombre or not calle:
        return jsonify(error='El nombre y la calle son obligatorios'), 400

    # MODIFICADO: validaciones nuevas (teléfono y link de ubicación)
    tel = f.get('telefono', '').strip()
    if tel and not (tel.isdigit() and len(tel) == 10):
        return jsonify(error='El teléfono debe tener 10 dígitos'), 400
    ubic = f.get('ubicacion', '').strip()
    if ubic and not url_valida(ubic):
        return jsonify(error='El link de la ubicación debe empezar con http:// o https://'), 400

    # Si subió una imagen nueva, se guarda con un nombre único
    # MODIFICADO: ahora se usa guardar_foto(), que además revisa que el contenido sea realmente una imagen
    imagen, error = guardar_foto(request.files.get('imagen'))
    if error:
        return jsonify(error=error), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cli = datos_cliente(cur)
        if cli is None:
            return jsonify(error='Tu cuenta no tiene registro de cliente'), 404
        id_client, id_direc = cli

        # Todo lo que se guarda del domicilio va cifrado (la ruta de la imagen no: es solo un nombre de archivo)
        datos_dir = (cifrar(calle), cifrar(f.get('numero', '').strip()), cifrar(f.get('cruzamientos', '').strip()),
                     cifrar(f.get('comentario', '').strip()), cifrar(f.get('ubicacion', '').strip()))
        if id_direc is None:
            cur.execute(
                """INSERT INTO direccion (calle, numero, cruzamientos, com_ref, link_ubi, ima_ref)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_direc""",
                datos_dir + (imagen,),
            )
            id_direc = cur.fetchone()[0]
        else:
            # Si no subió imagen nueva, se conserva la que ya tenía (COALESCE)
            cur.execute(
                """UPDATE direccion SET calle=%s, numero=%s, cruzamientos=%s, com_ref=%s, link_ubi=%s,
                          ima_ref = COALESCE(%s, ima_ref)
                   WHERE id_direc = %s""",
                datos_dir + (imagen, id_direc),
            )

        cur.execute(
            'UPDATE cliente SET nombre=%s, ap=%s, am=%s, telefono=%s, id_direc=%s WHERE id_client=%s',
            (cifrar(nombre), cifrar(f.get('ap', '').strip() or None), cifrar(f.get('am', '').strip() or None),
             cifrar(f.get('telefono', '').strip() or None), id_direc, id_client),
        )
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        borrar_foto(imagen)   # MODIFICADO: si falló, no dejar la imagen huérfana en el disco
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Datos guardados')


# ---------------------------------------------------------------- PEDIDOS DEL CLIENTE
@app.post('/api/pedidos')
@solo_rol('Cliente')
def pedido_crear():
    d = request.get_json() or {}
    items = d.get('items') or []
    tipo = d.get('tipo_entrega', 'pickup')
    try:
        fecha = date.fromisoformat(d.get('fecha_entrega', ''))
    except ValueError:
        return jsonify(error='Elige la fecha de entrega'), 400
    if fecha < date.today():
        return jsonify(error='La fecha de entrega no puede ser anterior a hoy'), 400
    if tipo not in ('pickup', 'domicilio'):
        return jsonify(error='Tipo de entrega no válido'), 400
    if not items:
        return jsonify(error='Tu pedido está vacío'), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cli = datos_cliente(cur)
        if cli is None:
            return jsonify(error='Tu cuenta no tiene registro de cliente'), 404
        id_client, id_direc = cli
        # Sin dirección completa (calle, número y cruzamientos) no se puede hacer el pedido
        if (DIRECCION_EN_TODO_PEDIDO or tipo == 'domicilio') and not direccion_completa(cur, id_direc):
            return jsonify(error='Para realizar un pedido primero registra tu dirección completa '
                                 '(calle, número y cruzamientos) en tu perfil', codigo='sin_direccion'), 400

        # La base exige que la entrega no sea anterior a "ahora"; si se pide para hoy, se toma el final del día
        entrega = datetime.combine(fecha, time(23, 59))
        cur.execute(
            """INSERT INTO pedidos (fecha_entrega, observaciones, tipo_entrega, id_client)
               VALUES (%s, %s, %s, %s) RETURNING id_ped""",
            (entrega, (d.get('observaciones') or '').strip() or None, tipo, id_client),
        )
        id_ped = cur.fetchone()[0]

        lineas = []
        for it in items:
            cantidad = int(it.get('cantidad', 0))
            if cantidad <= 0:
                raise ValueError('Cantidad no válida')
            # id = presentación (producto + cómo se vende). Aquí se saca cuál es cuál.
            cur.execute('SELECT id_prod, id_tipo_venta FROM presentprodvent WHERE id_tipo_prod_vent = %s', (it.get('id'),))
            pres = cur.fetchone()
            if pres is None:
                raise ValueError('Uno de los productos ya no existe')
            lineas.append((pres[0], pres[1], cantidad))

        # Los productos se insertan SIEMPRE ordenados por id_prod. Si dos pedidos se hacen a la vez
        # y cada uno recorre los productos en distinto orden, PostgreSQL puede trabarlos (deadlock).
        for id_prod, id_tipo, cantidad in sorted(lineas):
            # No se manda precio ni total: los calculan los triggers de la base de datos
            cur.execute(
                'INSERT INTO detallepedido (cantidad, id_prod, id_tipo_venta, id_ped) VALUES (%s, %s, %s, %s)',
                (cantidad, id_prod, id_tipo, id_ped),
            )
        conn.commit()
    except (psycopg2.Error, ValueError, TypeError) as e:
        conn.rollback()     # si algo falla (ej. no hay stock) no se guarda NADA del pedido
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_ped=id_ped), 201


def direccion_completa(cur, id_direc):
    # True solo si la dirección existe y tiene calle, número y cruzamientos (ya descifrados)
    if id_direc is None:
        return False
    cur.execute('SELECT calle, numero, cruzamientos FROM direccion WHERE id_direc = %s', (id_direc,))
    f = cur.fetchone()
    return f is not None and all((descifrar(x) or '').strip() for x in f)


@app.get('/api/pedidos')
@solo_rol('Cliente')
def pedidos_lista():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT p.id_ped, p.fecha_pedido, p.total, p.estatus
           FROM pedidos p JOIN cliente c ON c.id_client = p.id_client
           WHERE c.id_usuario = %s ORDER BY p.id_ped DESC""",
        (session['id'],),
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id_ped': f[0], 'fecha': f[1].strftime('%d/%m/%Y'), 'total': float(f[2]), 'estatus': f[3]}
        for f in filas
    ])


@app.get('/api/pedidos/<int:id_ped>')
@solo_rol('Cliente')
def pedido_ver(id_ped):
    conn = conexion_de_sesion()
    cur = conn.cursor()
    # El "AND c.id_usuario = ..." hace que un cliente NO pueda ver pedidos de otro
    cur.execute(
        """SELECT p.id_ped, p.fecha_pedido, p.fecha_entrega, p.total, p.estatus, p.tipo_entrega,
                  c.nombre, c.ap
           FROM pedidos p JOIN cliente c ON c.id_client = p.id_client
           WHERE p.id_ped = %s AND c.id_usuario = %s""",
        (id_ped, session['id']),
    )
    p = cur.fetchone()
    if p is None:
        conn.close()
        return jsonify(error='Pedido no encontrado'), 404
    cur.execute(
        """SELECT pr.nom_prod, tv.nom_tipo_venta, dp.cantidad, dp.precio_uni, dp.sub_total
           FROM detallepedido dp
           JOIN producto pr  ON pr.id_prod = dp.id_prod
           JOIN tipoventa tv ON tv.id_tipo_venta = dp.id_tipo_venta
           WHERE dp.id_ped = %s ORDER BY dp.id_det_ped""",
        (id_ped,),
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify(
        id_ped=p[0], fecha=p[1].strftime('%d/%m/%Y'), fecha_entrega=p[2].strftime('%d/%m/%Y'),
        total=float(p[3]), estatus=p[4], tipo_entrega=p[5], cliente=f'{descifrar(p[6])} {descifrar(p[7]) or ""}'.strip(),
        detalle=[{'producto': f[0], 'tipo': f[1], 'cantidad': f[2], 'precio': float(f[3]), 'subtotal': float(f[4])} for f in filas],
    )


# ---------------------------------------------------------------- FAVORITOS DEL CLIENTE
@app.get('/api/favoritos')
@solo_rol('Cliente')
def favoritos_lista():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT f.id_prod FROM favorito f JOIN cliente c ON c.id_client = f.id_client
           WHERE c.id_usuario = %s AND f.activo = TRUE""",
        (session['id'],),
    )
    ids = [f[0] for f in cur.fetchall()]
    conn.close()
    return jsonify(ids)


@app.put('/api/favoritos/<int:id_prod>')
@solo_rol('Cliente')
def favorito_cambiar(id_prod):
    activo = bool((request.get_json() or {}).get('activo'))
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cli = datos_cliente(cur)
        if cli is None:
            return jsonify(error='Tu cuenta no tiene registro de cliente'), 404
        # Si ya existía la fila solo cambia "activo"; si no, se crea. Nunca se borra nada.
        cur.execute(
            """INSERT INTO favorito (id_client, id_prod, activo) VALUES (%s, %s, %s)
               ON CONFLICT (id_client, id_prod) DO UPDATE SET activo = EXCLUDED.activo""",
            (cli[0], id_prod, activo),
        )
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='ok')


# ---------------------------------------------------------------- VENTAS (Vendedor y Administrador)
PERSONAL = ('Vendedor', 'Administrador')


@app.get('/api/clientes')
@solo_rol(*PERSONAL)
def clientes_lista():
    # Para elegir al cliente al registrar una venta (si no se elige, es venta de mostrador)
    conn = conexion_de_sesion()
    cur = conn.cursor()
    # MODIFICADO: ahora también trae teléfono y dirección (para rellenar el pedido automáticamente)
    cur.execute(
        """SELECT c.id_client, c.nombre, c.ap, c.telefono, d.calle, d.numero, d.cruzamientos
           FROM cliente c LEFT JOIN direccion d ON d.id_direc = c.id_direc
           WHERE c.estado = TRUE"""
    )
    filas = cur.fetchall()
    conn.close()
    lista = []
    for f in filas:
        calle, numero, cruz = (descifrar(x) or '' for x in f[4:7])
        lista.append({'id': f[0], 'nombre': f'{descifrar(f[1])} {descifrar(f[2]) or ""}'.strip(),
                      'telefono': descifrar(f[3]) or '', 'calle': calle, 'numero': numero, 'cruzamientos': cruz,
                      'direccion_completa': all((calle.strip(), numero.strip(), cruz.strip())),
                      'direccion_siempre': DIRECCION_EN_TODO_PEDIDO})   # la regla de negocio, para que React avise
    lista.sort(key=lambda c: c['nombre'].lower())      # se ordena aquí, ya descifrado
    return jsonify(lista)


@app.post('/api/ventas')
@solo_rol(*PERSONAL)
def venta_crear():
    d = request.get_json() or {}
    items = d.get('items') or []
    metodo = d.get('metodo_pago', 'efectivo')
    if metodo not in ('efectivo', 'transferencia'):
        return jsonify(error='Método de pago no válido'), 400
    if not items:
        return jsonify(error='Agrega al menos un producto'), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        lineas = []
        for it in items:
            cantidad = int(it.get('cantidad', 0))
            if cantidad <= 0:
                raise ValueError('Cantidad no válida')
            cur.execute('SELECT id_prod, id_tipo_venta FROM presentprodvent WHERE id_tipo_prod_vent = %s', (it.get('id'),))
            pres = cur.fetchone()
            if pres is None:
                raise ValueError('Uno de los productos ya no existe')
            lineas.append((pres[0], pres[1], cantidad))

        # El vendedor sale de la SESIÓN (no del navegador). El total lo calculan los triggers.
        cur.execute(
            'INSERT INTO venta (metodo_pago, id_usuario, id_client) VALUES (%s, %s, %s) RETURNING id_venta',
            (metodo, session['id'], d.get('id_client') or None),
        )
        id_venta = cur.fetchone()[0]
        for id_prod, id_tipo, cantidad in sorted(lineas):      # ordenados para evitar deadlocks
            cur.execute(
                'INSERT INTO detalleventa (cantidad, id_prod, id_tipo_venta, id_venta) VALUES (%s, %s, %s, %s)',
                (cantidad, id_prod, id_tipo, id_venta),
            )
        conn.commit()
    except (psycopg2.Error, ValueError, TypeError) as e:
        conn.rollback()      # si falla algo (ej. sin stock) no se guarda NADA de la venta
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_venta=id_venta), 201


@app.get('/api/ventas')
@solo_rol(*PERSONAL)
def ventas_lista():
    # Fechas AAAA-MM-DD (opcionales). El vendedor ve SOLO sus ventas; el administrador, todas.
    try:
        desde = date.fromisoformat(request.args.get('desde', '')) if request.args.get('desde') else None
        hasta = date.fromisoformat(request.args.get('hasta', '')) if request.args.get('hasta') else None
    except ValueError:
        return jsonify(error='Fecha no válida'), 400
    es_admin = session['rol'] == 'Administrador'

    conn = conexion_de_sesion()
    cur = conn.cursor()
    filtro_fechas = (desde, desde, hasta, hasta)
    if es_admin:
        cur.execute(
            """SELECT v.id_venta, v.fecha_vent, v.total, v.estado, v.metodo_pago, c.nombre, c.ap, u.nombre
               FROM venta v
               LEFT JOIN cliente c ON c.id_client = v.id_client
               JOIN usuario u      ON u.id_usuario = v.id_usuario
               WHERE (%s::date IS NULL OR v.fecha_vent >= %s::date)
                 AND (%s::date IS NULL OR v.fecha_vent < %s::date + 1)
               ORDER BY v.id_venta DESC""",
            filtro_fechas,
        )
    else:
        # El vendedor no puede leer la tabla usuario, así que su nombre sale de la sesión
        cur.execute(
            """SELECT v.id_venta, v.fecha_vent, v.total, v.estado, v.metodo_pago, c.nombre, c.ap, %s
               FROM venta v
               LEFT JOIN cliente c ON c.id_client = v.id_client
               WHERE (%s::date IS NULL OR v.fecha_vent >= %s::date)
                 AND (%s::date IS NULL OR v.fecha_vent < %s::date + 1)
                 AND v.id_usuario = %s
               ORDER BY v.id_venta DESC""",
            (session['usuario'],) + filtro_fechas + (session['id'],),
        )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id_venta': f[0], 'fecha': f[1].strftime('%d/%m/%Y %H:%M'), 'total': float(f[2]), 'activa': f[3],
         'metodo_pago': f[4], 'cliente': f'{descifrar(f[5])} {descifrar(f[6]) or ""}'.strip() if f[5] else 'Mostrador', 'vendedor': f[7]}
        for f in filas
    ])


@app.get('/api/ventas/<int:id_venta>')
@solo_rol(*PERSONAL)
def venta_ver(id_venta):
    es_admin = session['rol'] == 'Administrador'
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT v.id_venta, v.fecha_vent, v.total, v.estado, v.metodo_pago, c.nombre, c.ap
           FROM venta v LEFT JOIN cliente c ON c.id_client = v.id_client
           WHERE v.id_venta = %s AND (%s OR v.id_usuario = %s)""",
        (id_venta, es_admin, session['id']),
    )
    v = cur.fetchone()
    if v is None:
        conn.close()
        return jsonify(error='Venta no encontrada'), 404
    cur.execute(
        """SELECT pr.nom_prod, tv.nom_tipo_venta, dv.cantidad, dv.precio_uni, dv.sub_total
           FROM detalleventa dv
           JOIN producto pr  ON pr.id_prod = dv.id_prod
           JOIN tipoventa tv ON tv.id_tipo_venta = dv.id_tipo_venta
           WHERE dv.id_venta = %s ORDER BY dv.id_dv""",
        (id_venta,),
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify(
        id_venta=v[0], fecha=v[1].strftime('%d/%m/%Y %H:%M'), total=float(v[2]), activa=v[3], metodo_pago=v[4],
        cliente=f'{descifrar(v[5])} {descifrar(v[6]) or ""}'.strip() if v[5] else 'Mostrador',
        detalle=[{'producto': f[0], 'tipo': f[1], 'cantidad': f[2], 'precio': float(f[3]), 'subtotal': float(f[4])} for f in filas],
    )


@app.post('/api/ventas/<int:id_venta>/cancelar')
@solo_rol(*PERSONAL)
def venta_cancelar(id_venta):
    # Nunca se borra: se marca como cancelada y el trigger devuelve el stock.
    # "AND estado" evita cancelar dos veces (doble clic); el vendedor solo cancela las suyas.
    es_admin = session['rol'] == 'Administrador'
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute(
            'UPDATE venta SET estado = FALSE WHERE id_venta = %s AND estado AND (%s OR id_usuario = %s) RETURNING id_venta',
            (id_venta, es_admin, session['id']),
        )
        if cur.fetchone() is None:
            conn.rollback()
            return jsonify(error='La venta no existe, ya estaba cancelada o no es tuya'), 404
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Venta cancelada')


# ---------------------------------------------------------------- PEDIDOS (Vendedor y Administrador)
ESTATUS = ('pendiente', 'en_proceso', 'entregado', 'cancelado', 'no_entregado')


@app.get('/api/gestion/pedidos')
@solo_rol(*PERSONAL)
def gestion_pedidos():
    estatus = request.args.get('estatus') or None    # vacío = todos
    if estatus and estatus not in ESTATUS:
        return jsonify(error='Estatus no válido'), 400
    try:   # fechas AAAA-MM-DD (opcionales): se filtra por la fecha de ENTREGA
        desde = date.fromisoformat(request.args['desde']) if request.args.get('desde') else None
        hasta = date.fromisoformat(request.args['hasta']) if request.args.get('hasta') else None
    except ValueError:
        return jsonify(error='Fecha no válida'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT p.id_ped, c.nombre, c.ap, c.telefono, p.tipo_entrega, p.fecha_entrega, p.total, p.estatus,
                  p.danado, p.observaciones, d.calle, d.numero, d.cruzamientos, d.link_ubi
           FROM pedidos p
           JOIN cliente c        ON c.id_client = p.id_client
           LEFT JOIN direccion d ON d.id_direc = c.id_direc
           WHERE (%s::text IS NULL OR p.estatus = %s)
             AND (%s::date IS NULL OR p.fecha_entrega >= %s::date)
             AND (%s::date IS NULL OR p.fecha_entrega < %s::date + 1)
           ORDER BY (p.estatus IN ('pendiente', 'en_proceso')) DESC, p.fecha_entrega, p.id_ped""",
        (estatus, estatus, desde, desde, hasta, hasta),
    )
    filas = cur.fetchall()

    # Qué lleva cada pedido (una sola consulta para todos los pedidos de la lista)
    items = {}
    if filas:
        cur.execute(
            """SELECT dp.id_ped, dp.cantidad, pr.nom_prod, tv.nom_tipo_venta
               FROM detallepedido dp
               JOIN producto pr  ON pr.id_prod = dp.id_prod
               JOIN tipoventa tv ON tv.id_tipo_venta = dp.id_tipo_venta
               WHERE dp.id_ped = ANY(%s) ORDER BY dp.id_ped, pr.nom_prod""",
            ([f[0] for f in filas],),
        )
        for id_ped, cant, nombre, tipo in cur.fetchall():
            items.setdefault(id_ped, []).append({'cantidad': cant, 'producto': nombre, 'presentacion': tipo})
    conn.close()

    def direccion(f):
        partes = [descifrar(f[10]), descifrar(f[11]), descifrar(f[12])]
        return ', '.join(x for x in partes if x) or None

    return jsonify([
        {'id_ped': f[0], 'cliente': f'{descifrar(f[1])} {descifrar(f[2]) or ""}'.strip(), 'telefono': descifrar(f[3]), 'tipo_entrega': f[4],
         'fecha_entrega': f[5].strftime('%d/%m/%Y'), 'total': float(f[6]), 'estatus': f[7], 'danado': f[8],
         'observaciones': f[9], 'direccion': direccion(f) if f[4] == 'domicilio' else None, 'ubicacion': descifrar(f[13]),
         'productos': items.get(f[0], [])}
        for f in filas
    ])


@app.post('/api/gestion/pedidos')
@solo_rol(*PERSONAL)
def gestion_pedido_crear():
    # MODIFICADO (NUEVO): el Vendedor o el Administrador registran un pedido a nombre de un cliente.
    # La dirección NO se manda desde el navegador: sale de la base de datos (la del cliente elegido).
    d = request.get_json(silent=True) or {}
    items = d.get('items') or []
    tipo = d.get('tipo_entrega', 'pickup')
    try:
        id_client = int(d.get('id_client'))
    except (TypeError, ValueError):
        return jsonify(error='Elige al cliente del pedido'), 400
    try:
        fecha = date.fromisoformat(d.get('fecha_entrega') or '')
    except (TypeError, ValueError):
        return jsonify(error='Elige la fecha de entrega'), 400
    if fecha < date.today():
        return jsonify(error='La fecha de entrega no puede ser anterior a hoy'), 400
    if tipo not in ('pickup', 'domicilio'):
        return jsonify(error='Tipo de entrega no válido'), 400
    if not isinstance(items, list) or not items:
        return jsonify(error='Agrega al menos un producto al pedido'), 400
    observaciones = (d.get('observaciones') or '').strip()
    if len(observaciones) > 300:
        return jsonify(error='Las observaciones pueden tener máximo 300 caracteres'), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('SELECT id_direc FROM cliente WHERE id_client = %s AND estado = TRUE', (id_client,))
        fila = cur.fetchone()
        if fila is None:
            return jsonify(error='El cliente no existe o está desactivado'), 404
        # Misma regla de negocio que en el pedido del cliente
        if (DIRECCION_EN_TODO_PEDIDO or tipo == 'domicilio') and not direccion_completa(cur, fila[0]):
            return jsonify(error='Este cliente no tiene dirección completa (calle, número y cruzamientos). '
                                 'Regístrala primero en Clientes.', codigo='sin_direccion'), 400

        entrega = datetime.combine(fecha, time(23, 59))
        cur.execute(
            """INSERT INTO pedidos (fecha_entrega, observaciones, tipo_entrega, id_client)
               VALUES (%s, %s, %s, %s) RETURNING id_ped""",
            (entrega, observaciones or None, tipo, id_client),
        )
        id_ped = cur.fetchone()[0]
        # Ordenados por id_prod para evitar deadlocks (igual que en el pedido del cliente)
        for id_prod, id_tipo, cantidad in sorted(lineas_de_items(cur, items)):
            cur.execute(
                'INSERT INTO detallepedido (cantidad, id_prod, id_tipo_venta, id_ped) VALUES (%s, %s, %s, %s)',
                (cantidad, id_prod, id_tipo, id_ped),
            )
        conn.commit()
    except (psycopg2.Error, ValueError, TypeError) as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_ped=id_ped), 201


@app.put('/api/gestion/pedidos/<int:id_ped>/estatus')
@solo_rol(*PERSONAL)
def gestion_pedido_estatus(id_ped):
    d = request.get_json() or {}
    nuevo, actual = d.get('estatus'), d.get('actual')
    if nuevo not in ESTATUS or actual not in ESTATUS:
        return jsonify(error='Estatus no válido'), 400
    # MODIFICADO: cancelar un pedido es solo del Administrador (aunque alguien mande la petición a mano)
    if nuevo == 'cancelado' and session['rol'] != 'Administrador':
        return jsonify(error='Solo el administrador puede cancelar pedidos'), 403
    pago = d.get('metodo_pago') or 'efectivo'
    if nuevo == 'entregado' and pago not in ('efectivo', 'transferencia'):
        return jsonify(error='Método de pago no válido'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        # Al pasar a "entregado" el trigger t_pedido_a_venta crea la venta y lee el método de pago
        # de esta variable (true = solo vale dentro de esta transacción).
        cur.execute("SELECT set_config('app.metodo_pago', %s, true)", (pago,))
        # "AND estatus = actual": si otra persona ya lo cambió, este cambio no pisa el suyo.
        # El trigger devuelve el stock al cancelar / no entregar (salvo que esté dañado).
        cur.execute(
            """UPDATE pedidos SET estatus = %s, danado = COALESCE(%s, danado)
               WHERE id_ped = %s AND estatus = %s RETURNING id_ped""",
            (nuevo, d.get('danado'), id_ped, actual),
        )
        if cur.fetchone() is None:
            conn.rollback()
            return jsonify(error='Otra persona ya cambió este pedido. Actualiza la lista.'), 409
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Estatus actualizado')


# ---------------------------------------------------------------- ADMINISTRADOR
# Todas las rutas /api/admin/... usan la cuenta castek_admin. Nada se borra: "eliminar" = desactivar.
ADMIN = solo_rol('Administrador')


def correr(cur, conn, sql, params=()):
    # Ejecuta y confirma; si la base se niega (permiso, trigger, restricción) devuelve el mensaje
    try:
        cur.execute(sql, params)
        conn.commit()
        return None
    except psycopg2.Error as e:
        conn.rollback()
        return mensaje_de(e)


# ----- Editar pedidos (SOLO administrador) -----
@app.put('/api/admin/pedidos/<int:id_ped>')
@ADMIN
def admin_pedido_editar(id_ped):
    # MODIFICADO (NUEVO): el administrador puede cambiar el tipo de entrega y agregar más productos
    # a un pedido que todavía no se entrega. (Cancelar se hace con /api/gestion/pedidos/<id>/estatus.)
    d = request.get_json(silent=True) or {}
    tipo = d.get('tipo_entrega')
    agregar = d.get('agregar') or []
    if tipo not in (None, 'pickup', 'domicilio'):
        return jsonify(error='Tipo de entrega no válido'), 400
    if not isinstance(agregar, list):
        return jsonify(error='Productos no válidos'), 400
    if tipo is None and not agregar:
        return jsonify(error='No hay cambios que guardar'), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute(
            """SELECT p.estatus, p.tipo_entrega, c.id_direc
               FROM pedidos p JOIN cliente c ON c.id_client = p.id_client
               WHERE p.id_ped = %s FOR UPDATE OF p""",
            (id_ped,),
        )
        fila = cur.fetchone()
        if fila is None:
            return jsonify(error='Pedido no encontrado'), 404
        estatus, tipo_actual, id_direc = fila
        if estatus not in ('pendiente', 'en_proceso'):
            return jsonify(error='Solo se pueden editar pedidos pendientes o en preparación'), 409
        if tipo and tipo != tipo_actual:
            if tipo == 'domicilio' and not direccion_completa(cur, id_direc):
                return jsonify(error='El cliente no tiene dirección completa para una entrega a domicilio'), 400
            cur.execute('UPDATE pedidos SET tipo_entrega = %s WHERE id_ped = %s', (tipo, id_ped))
        for id_prod, id_tipo, cantidad in sorted(lineas_de_items(cur, agregar)):
            cur.execute('SELECT estado FROM producto WHERE id_prod = %s', (id_prod,))
            if not (cur.fetchone() or [False])[0]:
                raise ValueError('Uno de los productos no está disponible')
            # El trigger de la base descuenta el stock y recalcula el total del pedido
            cur.execute(
                'INSERT INTO detallepedido (cantidad, id_prod, id_tipo_venta, id_ped) VALUES (%s, %s, %s, %s)',
                (cantidad, id_prod, id_tipo, id_ped),
            )
        conn.commit()
    except (psycopg2.Error, ValueError, TypeError) as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Pedido actualizado')


# ----- Productos (una fila = producto + cómo se vende) -----
@app.get('/api/admin/productos')
@ADMIN
def admin_productos():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT pv.id_tipo_prod_vent, p.id_prod, p.nom_prod, p.descripcion, pv.precio,
                  t.id_tipo_venta, t.nom_tipo_venta, p.stock, p.estado, p.imagen
           FROM producto p
           JOIN presentprodvent pv ON pv.id_prod = p.id_prod
           JOIN tipoventa t        ON t.id_tipo_venta = pv.id_tipo_venta
           ORDER BY p.id_prod, t.id_tipo_venta"""
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id': f[0], 'id_prod': f[1], 'nombre': f[2], 'descripcion': f[3] or '', 'precio': float(f[4]),
         'id_tipo_venta': f[5], 'tipo': f[6], 'stock': f[7], 'activo': f[8], 'imagen': f[9] or ''}
        for f in filas
    ])


@app.get('/api/admin/tipos-venta')
@ADMIN
def admin_tipos_venta():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute('SELECT id_tipo_venta, nom_tipo_venta FROM tipoventa ORDER BY id_tipo_venta')
    filas = cur.fetchall()
    conn.close()
    return jsonify([{'id': f[0], 'nombre': f[1]} for f in filas])


# ----- Fotos de productos -----
FIRMAS_IMAGEN = {                     # los primeros bytes de un archivo dicen qué es en realidad
    'png': (b'\x89PNG\r\n\x1a\n',), 'jpg': (b'\xff\xd8\xff',), 'jpeg': (b'\xff\xd8\xff',),
    'gif': (b'GIF87a', b'GIF89a'), 'webp': (b'RIFF',),
}


def datos_de_peticion():
    # El formulario con foto llega como FormData (multipart); si no, llega como JSON
    if request.mimetype == 'multipart/form-data':
        return request.form
    return request.get_json(silent=True) or {}


def guardar_foto(archivo):
    # Guarda la foto subida en uploads/ con nombre único. Devuelve (ruta, error).
    if archivo is None or not archivo.filename:
        return None, None
    ext = archivo.filename.rsplit('.', 1)[-1].lower() if '.' in archivo.filename else ''
    if ext not in EXTENSIONES:
        return None, 'La foto debe ser png, jpg, jpeg, webp o gif'
    cabecera = archivo.stream.read(12)
    archivo.stream.seek(0)
    if not any(cabecera.startswith(f) for f in FIRMAS_IMAGEN[ext]) or (ext == 'webp' and cabecera[8:12] != b'WEBP'):
        return None, 'El archivo no es una imagen válida'
    os.makedirs(CARPETA_IMAGENES, exist_ok=True)
    nombre = f'{uuid.uuid4().hex}.{ext}'
    archivo.save(os.path.join(CARPETA_IMAGENES, nombre))
    return f'/uploads/{nombre}', None


def borrar_foto(ruta):
    # Borra del disco una foto que ya no se usa (solo si está dentro de uploads/)
    if ruta and ruta.startswith('/uploads/'):
        try:
            os.remove(os.path.join(CARPETA_IMAGENES, os.path.basename(ruta)))
        except OSError:
            pass


def leer_producto(d):
    # Valida lo que manda React. Devuelve (datos, error)
    nombre = (d.get('nombre') or '').strip()
    try:
        precio = float(d.get('precio'))
        stock = int(d.get('stock') or 0)
        tipo = int(d.get('id_tipo_venta'))
    except (TypeError, ValueError):
        return None, 'Revisa el precio, la existencia y la presentación'
    if not math.isfinite(precio):   # MODIFICADO: rechaza NaN / infinito
        return None, 'Revisa el precio, la existencia y la presentación'
    if not nombre or precio < 0 or stock < 0:
        return None, 'Escribe el nombre; el precio y la existencia no pueden ser negativos'
    return (nombre, (d.get('descripcion') or '').strip() or None, precio, stock, tipo), None


@app.post('/api/admin/productos')
@ADMIN
def admin_producto_crear():
    datos, error = leer_producto(datos_de_peticion())
    if error:
        return jsonify(error=error), 400
    nombre, descripcion, precio, stock, tipo = datos
    imagen, error = guardar_foto(request.files.get('imagen'))
    if error:
        return jsonify(error=error), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('INSERT INTO producto (nom_prod, descripcion, stock, imagen) VALUES (%s, %s, %s, %s) RETURNING id_prod',
                    (nombre, descripcion, stock, imagen))
        id_prod = cur.fetchone()[0]
        cur.execute('INSERT INTO presentprodvent (precio, id_tipo_venta, id_prod) VALUES (%s, %s, %s)',
                    (precio, tipo, id_prod))
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        borrar_foto(imagen)          # si falló, no dejar la foto huérfana en el disco
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_prod=id_prod), 201


@app.put('/api/admin/productos/<int:id_pres>')
@ADMIN
def admin_producto_editar(id_pres):
    d = datos_de_peticion()
    datos, error = leer_producto(d)
    if error:
        return jsonify(error=error), 400
    nombre, descripcion, precio, stock, tipo = datos
    nueva, error = guardar_foto(request.files.get('imagen'))
    if error:
        return jsonify(error=error), 400
    quitar = str(d.get('quitar_imagen') or '') == '1'
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('''SELECT p.id_prod, p.imagen FROM presentprodvent pv
                       JOIN producto p ON p.id_prod = pv.id_prod WHERE pv.id_tipo_prod_vent = %s''', (id_pres,))
        fila = cur.fetchone()
        if fila is None:
            borrar_foto(nueva)
            return jsonify(error='Producto no encontrado'), 404
        id_prod, anterior = fila
        # foto nueva -> reemplaza; "quitar" -> la borra; si no se toca, se conserva la que tenía
        imagen = nueva if nueva else (None if quitar else anterior)
        cur.execute('UPDATE producto SET nom_prod=%s, descripcion=%s, stock=%s, imagen=%s WHERE id_prod=%s',
                    (nombre, descripcion, stock, imagen, id_prod))
        cur.execute('UPDATE presentprodvent SET precio=%s, id_tipo_venta=%s WHERE id_tipo_prod_vent=%s',
                    (precio, tipo, id_pres))
        conn.commit()
        if imagen != anterior:
            borrar_foto(anterior)    # ya con todo guardado, se elimina la foto vieja del disco
    except psycopg2.Error as e:
        conn.rollback()
        borrar_foto(nueva)
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Producto actualizado')


@app.put('/api/admin/productos/<int:id_prod>/estado')
@ADMIN
def admin_producto_estado(id_prod):
    activo = bool((request.get_json() or {}).get('activo'))
    conn = conexion_de_sesion()
    cur = conn.cursor()
    error = correr(cur, conn, 'UPDATE producto SET estado = %s WHERE id_prod = %s', (activo, id_prod))
    conn.close()
    return (jsonify(error=error), 400) if error else jsonify(mensaje='ok')


# ----- Clientes -----
def leer_cliente(f):
    nombre = (f.get('nombre') or '').strip()
    if not nombre:
        return None, 'El nombre es obligatorio'
    tel = (f.get('telefono') or '').strip()
    if tel and not (tel.isdigit() and len(tel) == 10):
        return None, 'El teléfono debe tener 10 dígitos'
    limpio = lambda k: (f.get(k) or '').strip() or None
    # MODIFICADO: ahora también se leen el link de ubicación y el comentario de referencia
    ubicacion, comentario = limpio('ubicacion'), limpio('comentario')
    if ubicacion and not url_valida(ubicacion):
        return None, 'El link de la ubicación debe empezar con http:// o https://'
    if comentario and len(comentario) > 300:
        return None, 'El comentario de referencia puede tener máximo 300 caracteres'
    return {'nombre': nombre, 'ap': limpio('ap'), 'am': limpio('am'), 'telefono': tel or None,
            'calle': limpio('calle'), 'numero': limpio('numero'), 'cruzamientos': limpio('cruzamientos'),
            'ubicacion': ubicacion, 'comentario': comentario}, None


@app.get('/api/admin/clientes')
@ADMIN
def admin_clientes():
    q = (request.args.get('q') or '').strip().lower()
    conn = conexion_de_sesion()
    cur = conn.cursor()
    # Ya no se puede buscar con ILIKE en SQL: los datos están cifrados. Se traen, se descifran
    # y se filtra/ordena aquí (con pocos cientos de clientes es instantáneo).
    # MODIFICADO: se agregan d.ima_ref, d.com_ref y d.link_ubi (imagen, comentario y link de la dirección)
    cur.execute(
        """SELECT c.id_client, c.nombre, c.ap, c.am, c.telefono, c.estado, c.id_usuario IS NOT NULL,
                  d.calle, d.numero, d.cruzamientos, d.ima_ref, d.com_ref, d.link_ubi
           FROM cliente c LEFT JOIN direccion d ON d.id_direc = c.id_direc"""
    )
    filas = cur.fetchall()
    conn.close()
    clientes = []
    for f in filas:
        nombre, ap, am, tel, calle, numero, cruz = (descifrar(x) or '' for x in (f[1], f[2], f[3], f[4], f[7], f[8], f[9]))
        if q and not any(q in x.lower() for x in (nombre, ap, tel)):
            continue
        clientes.append({'id': f[0], 'nombre': nombre, 'ap': ap, 'am': am, 'telefono': tel, 'activo': f[5],
                         'tiene_cuenta': f[6], 'calle': calle, 'numero': numero, 'cruzamientos': cruz,
                         'direccion': ', '.join(x for x in (calle, numero, cruz) if x),
                         'imagen': f[10] or '', 'comentario': descifrar(f[11]) or '', 'ubicacion': descifrar(f[12]) or ''})
    clientes.sort(key=lambda c: (not c['activo'], c['nombre'].lower(), c['ap'].lower()))
    return jsonify(clientes)


@app.post('/api/admin/clientes')
@ADMIN
def admin_cliente_crear():
    peticion = datos_de_peticion()   # MODIFICADO: ahora puede llegar como FormData (trae imagen)
    d, error = leer_cliente(peticion)
    if error:
        return jsonify(error=error), 400
    imagen, error = guardar_foto(request.files.get('imagen'))
    if error:
        return jsonify(error=error), 400
    if (d['ubicacion'] or d['comentario'] or imagen) and not d['calle']:
        borrar_foto(imagen)
        return jsonify(error='Para guardar imagen, comentario o link de ubicación primero escribe la calle'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        id_direc = None
        if d['calle']:
            cur.execute('''INSERT INTO direccion (calle, numero, cruzamientos, com_ref, link_ubi, ima_ref)
                           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_direc''',
                        (cifrar(d['calle']), cifrar(d['numero']), cifrar(d['cruzamientos']),
                         cifrar(d['comentario']), cifrar(d['ubicacion']), imagen))
            id_direc = cur.fetchone()[0]
        cur.execute('INSERT INTO cliente (nombre, ap, am, telefono, id_direc) VALUES (%s, %s, %s, %s, %s) RETURNING id_client',
                    (cifrar(d['nombre']), cifrar(d['ap']), cifrar(d['am']), cifrar(d['telefono']), id_direc))
        nuevo = cur.fetchone()[0]
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        borrar_foto(imagen)
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id=nuevo), 201


@app.put('/api/admin/clientes/<int:id_client>')
@ADMIN
def admin_cliente_editar(id_client):
    peticion = datos_de_peticion()   # MODIFICADO: FormData (puede traer una imagen nueva)
    d, error = leer_cliente(peticion)
    if error:
        return jsonify(error=error), 400
    nueva, error = guardar_foto(request.files.get('imagen'))
    if error:
        return jsonify(error=error), 400
    quitar = str(peticion.get('quitar_imagen') or '') == '1'
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('''SELECT c.id_direc, d.ima_ref FROM cliente c
                       LEFT JOIN direccion d ON d.id_direc = c.id_direc WHERE c.id_client = %s''', (id_client,))
        fila = cur.fetchone()
        if fila is None:
            borrar_foto(nueva)
            return jsonify(error='Cliente no encontrado'), 404
        id_direc, anterior = fila
        # foto nueva -> reemplaza; "quitar" -> la borra; si no se toca, se conserva la que tenía
        imagen = nueva if nueva else (None if quitar else anterior)
        hay_extras = bool(d['ubicacion'] or d['comentario'] or imagen)
        if id_direc is None and hay_extras and not d['calle']:
            borrar_foto(nueva)
            return jsonify(error='Para guardar imagen, comentario o link de ubicación primero escribe la calle'), 400
        if d['calle'] and id_direc is None:
            cur.execute('''INSERT INTO direccion (calle, numero, cruzamientos, com_ref, link_ubi, ima_ref)
                           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_direc''',
                        (cifrar(d['calle']), cifrar(d['numero']), cifrar(d['cruzamientos']),
                         cifrar(d['comentario']), cifrar(d['ubicacion']), imagen))
            id_direc = cur.fetchone()[0]
        elif id_direc is not None:
            campos, valores = [], []
            if d['calle']:      # igual que antes: la dirección solo se cambia si se escribió la calle
                campos += ['calle=%s', 'numero=%s', 'cruzamientos=%s']
                valores += [cifrar(d['calle']), cifrar(d['numero']), cifrar(d['cruzamientos'])]
            if 'comentario' in peticion:
                campos.append('com_ref=%s'); valores.append(cifrar(d['comentario']))
            if 'ubicacion' in peticion:
                campos.append('link_ubi=%s'); valores.append(cifrar(d['ubicacion']))
            campos.append('ima_ref=%s'); valores.append(imagen)
            cur.execute(f'UPDATE direccion SET {", ".join(campos)} WHERE id_direc=%s', valores + [id_direc])
        cur.execute('UPDATE cliente SET nombre=%s, ap=%s, am=%s, telefono=%s, id_direc=%s WHERE id_client=%s',
                    (cifrar(d['nombre']), cifrar(d['ap']), cifrar(d['am']), cifrar(d['telefono']), id_direc, id_client))
        conn.commit()
        if imagen != anterior:
            borrar_foto(anterior)    # ya con todo guardado, se elimina la imagen vieja del disco
    except psycopg2.Error as e:
        conn.rollback()
        borrar_foto(nueva)
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Cliente actualizado')


@app.put('/api/admin/clientes/<int:id_client>/estado')
@ADMIN
def admin_cliente_estado(id_client):
    activo = bool((request.get_json() or {}).get('activo'))
    conn = conexion_de_sesion()
    cur = conn.cursor()
    error = correr(cur, conn, 'UPDATE cliente SET estado = %s WHERE id_client = %s', (activo, id_client))
    conn.close()
    return (jsonify(error=error), 400) if error else jsonify(mensaje='ok')


# ----- Usuarios (cuentas de acceso) -----
@app.get('/api/admin/usuarios')
@ADMIN
def admin_usuarios():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id_usuario, u.nom_usua, u.nombre, u.ap, u.telefono, r.nom_rol, u.estado
           FROM usuario u JOIN rol r ON r.id_rol = u.id_rol
           ORDER BY u.estado DESC, r.id_rol, u.nom_usua"""
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id': f[0], 'usuario': f[1], 'nombre': f'{descifrar(f[2])} {descifrar(f[3]) or ""}'.strip(), 'telefono': descifrar(f[4]) or '',
         'rol': f[5], 'activo': f[6], 'soy_yo': f[0] == session['id']}
        for f in filas
    ])


@app.post('/api/admin/usuarios')
@ADMIN
def admin_usuario_crear():
    d = request.get_json() or {}
    usuario, nombre, ap = (d.get('usuario') or '').strip(), (d.get('nombre') or '').strip(), (d.get('ap') or '').strip()
    rol, password = d.get('rol'), d.get('password') or ''
    if rol not in ('Administrador', 'Vendedor'):   # los clientes se registran solos en la pantalla de login
        return jsonify(error='Aquí solo se crean Administradores y Vendedores'), 400
    if not usuario or not nombre or not ap or len(password) < 6:
        return jsonify(error='Escribe nombre, apellido, usuario y una contraseña de al menos 6 caracteres'), 400
    # MODIFICADO: validaciones nuevas
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,30}', usuario):
        return jsonify(error='El usuario debe tener de 3 a 30 caracteres (letras, números, punto, guion o guion bajo, sin espacios)'), 400
    tel = (d.get('telefono') or '').strip()
    if tel and not (tel.isdigit() and len(tel) == 10):
        return jsonify(error='El teléfono debe tener 10 dígitos'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute(
            """INSERT INTO usuario (nombre, nom_usua, ap, telefono, contrasena, id_rol)
               VALUES (%s, %s, %s, %s, %s, (SELECT id_rol FROM rol WHERE nom_rol = %s))""",
            (nombre, usuario, ap, (d.get('telefono') or '').strip() or None, generate_password_hash(password), rol),
        )
        conn.commit()
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return jsonify(error='Ese usuario ya existe, elige otro'), 409
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Usuario creado'), 201


@app.put('/api/admin/usuarios/<int:id_usuario>/estado')
@ADMIN
def admin_usuario_estado(id_usuario):
    activo = bool((request.get_json() or {}).get('activo'))
    conn = conexion_de_sesion()
    cur = conn.cursor()
    error = correr(cur, conn, 'UPDATE usuario SET estado = %s WHERE id_usuario = %s', (activo, id_usuario))
    conn.close()
    if not error and not activo:
        cerrar_sesiones_de(id_usuario)
    return (jsonify(error=error), 400) if error else jsonify(mensaje='ok')


@app.put('/api/admin/usuarios/<int:id_usuario>/password')
@ADMIN
def admin_usuario_password(id_usuario):
    password = (request.get_json() or {}).get('password') or ''
    if len(password) < 6:
        return jsonify(error='La contraseña debe tener al menos 6 caracteres'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    error = correr(cur, conn, 'UPDATE usuario SET contrasena = %s WHERE id_usuario = %s',
                   (generate_password_hash(password), id_usuario))
    conn.close()
    if not error:
        cerrar_sesiones_de(id_usuario)
    return (jsonify(error=error), 400) if error else jsonify(mensaje='Contraseña restablecida')


# ----- Gastos -----
@app.get('/api/admin/gastos')
@ADMIN
def admin_gastos():
    try:
        desde = date.fromisoformat(request.args['desde']) if request.args.get('desde') else None
        hasta = date.fromisoformat(request.args['hasta']) if request.args.get('hasta') else None
    except ValueError:
        return jsonify(error='Fecha no válida'), 400
    tipo = request.args.get('tipo') or None    # vacío = todos
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT id_gas, fecha_gas, concepto, descripcion, tipo, monto FROM gastos
           WHERE estado
             AND (%s::date IS NULL OR fecha_gas >= %s::date) AND (%s::date IS NULL OR fecha_gas <= %s::date)
             AND (%s::text IS NULL OR tipo = %s)
           ORDER BY fecha_gas DESC, id_gas DESC""",
        (desde, desde, hasta, hasta, tipo, tipo),
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id': f[0], 'fecha': f[1].isoformat(), 'concepto': f[2], 'descripcion': f[3] or '', 'tipo': f[4], 'monto': float(f[5])}
        for f in filas
    ])


@app.post('/api/admin/gastos')
@ADMIN
def admin_gasto_crear():
    d = request.get_json() or {}
    concepto = (d.get('concepto') or '').strip()
    tipo = d.get('tipo', 'variable')
    try:
        monto = float(d.get('monto'))
        fecha = date.fromisoformat(d.get('fecha') or date.today().isoformat())
    except (TypeError, ValueError):
        return jsonify(error='Revisa el monto y la fecha'), 400
    if not math.isfinite(monto):   # MODIFICADO: rechaza NaN / infinito
        return jsonify(error='Revisa el monto y la fecha'), 400
    if not concepto or monto < 0 or tipo not in ('fijo', 'variable'):
        return jsonify(error='Escribe el concepto, un monto válido y el tipo (fijo o variable)'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('INSERT INTO gastos (concepto, descripcion, monto, fecha_gas, tipo) VALUES (%s, %s, %s, %s, %s) RETURNING id_gas',
                    (concepto, (d.get('descripcion') or '').strip() or None, monto, fecha, tipo))
        id_gas = cur.fetchone()[0]
        # Queda anotado QUIÉN registró el gasto
        cur.execute('INSERT INTO detallegasto (id_usuario, id_gas) VALUES (%s, %s)', (session['id'], id_gas))
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id=id_gas), 201


@app.post('/api/admin/gastos/<int:id_gas>/desactivar')
@ADMIN
def admin_gasto_desactivar(id_gas):
    conn = conexion_de_sesion()
    cur = conn.cursor()
    error = correr(cur, conn, 'UPDATE gastos SET estado = FALSE WHERE id_gas = %s AND estado', (id_gas,))
    conn.close()
    return (jsonify(error=error), 400) if error else jsonify(mensaje='Gasto eliminado')


# ----- Caja y utilidades -----
def rango_mes(texto):
    # "2026-11" -> (2026-11-01, 2026-11-30)
    try:
        inicio = date.fromisoformat((texto or date.today().strftime('%Y-%m')) + '-01')
    except ValueError:
        return None, None
    siguiente = date(inicio.year + (inicio.month == 12), inicio.month % 12 + 1, 1)
    return inicio, siguiente - timedelta(days=1)


@app.get('/api/admin/caja')
@ADMIN
def admin_caja():
    inicio, fin = rango_mes(request.args.get('mes'))
    if inicio is None:
        return jsonify(error='Mes no válido'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT COALESCE(SUM(total), 0) FROM venta
           WHERE estado AND fecha_vent >= %s AND fecha_vent < %s::date + 1""", (inicio, fin))
    ventas = float(cur.fetchone()[0])
    cur.execute('SELECT COALESCE(SUM(monto), 0) FROM gastos WHERE estado AND fecha_gas BETWEEN %s AND %s', (inicio, fin))
    gastos = float(cur.fetchone()[0])
    cur.execute(
        """SELECT id_corte, fecha_corte, monto_inicial, total_ventas, total_gastos, monto_final, observaciones
           FROM corte WHERE estado AND fecha_corte >= %s AND fecha_corte < %s::date + 1
           ORDER BY fecha_corte DESC""", (inicio, fin))
    cortes = [{'id': f[0], 'fecha': f[1].strftime('%d/%m/%Y %H:%M'), 'inicial': float(f[2]), 'ventas': float(f[3]),
               'gastos': float(f[4]), 'final': float(f[5]), 'observaciones': f[6] or ''} for f in cur.fetchall()]
    conn.close()
    return jsonify(ventas=ventas, gastos=gastos, utilidad=round(ventas - gastos, 2), cortes=cortes)


@app.post('/api/admin/corte')
@ADMIN
def admin_corte():
    d = request.get_json() or {}
    try:
        inicial = float(d.get('monto_inicial') or 0)
    except (TypeError, ValueError):
        return jsonify(error='Monto inicial no válido'), 400
    if not math.isfinite(inicial) or inicial < 0:   # MODIFICADO: también rechaza NaN / infinito
        return jsonify(error='El monto inicial no puede ser negativo ni inválido'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        # La base calcula ventas, gastos y monto final; y solo permite UN corte activo por día
        cur.execute('INSERT INTO corte (monto_inicial, observaciones) VALUES (%s, %s) RETURNING id_corte',
                    (inicial, (d.get('observaciones') or '').strip() or None))
        nuevo = cur.fetchone()[0]
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id=nuevo), 201


@app.post('/api/admin/respaldo')
@ADMIN
def admin_respaldo():
    # Copia de seguridad con pg_dump (viene con PostgreSQL). Se guarda en la carpeta "respaldos".
    exe = shutil.which('pg_dump')
    if exe is None:      # en Windows casi nunca está en el Path: se busca en la carpeta de instalación
        encontrados = sorted(glob.glob(r'C:\Program Files\PostgreSQL\*\bin\pg_dump.exe'))
        exe = encontrados[-1] if encontrados else None
    if exe is None:
        return jsonify(error='No encuentro pg_dump (viene con PostgreSQL). Agrega su carpeta bin al Path de Windows.'), 500
    carpeta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'respaldos')
    os.makedirs(carpeta, exist_ok=True)
    archivo = os.path.join(carpeta, f'castek_{datetime.now():%Y-%m-%d_%H-%M-%S}.sql')
    usuario, clave = CUENTAS['postgres']     # leer TODA la base requiere la cuenta principal
    resultado = subprocess.run(
        [exe, '-h', HOST, '-p', str(PUERTO), '-U', usuario, '-d', BASE, '-f', archivo],
        env={**os.environ, 'PGPASSWORD': clave, 'PGCLIENTENCODING': 'UTF8'}, capture_output=True,
    )
    if resultado.returncode != 0:
        if os.path.exists(archivo):
            os.remove(archivo)
        return jsonify(error='El respaldo falló. Revisa la contraseña de postgres en app.py y que PostgreSQL esté encendido.'), 500
    return jsonify(mensaje=f'Respaldo guardado: respaldos/{os.path.basename(archivo)}')


# ----- Reportes -----
@app.get('/api/admin/reportes/<tipo>')
@ADMIN
def admin_reporte(tipo):
    try:
        desde = date.fromisoformat(request.args['desde']) if request.args.get('desde') else date.today().replace(day=1)
        hasta = date.fromisoformat(request.args['hasta']) if request.args.get('hasta') else date.today()
    except ValueError:
        return jsonify(error='Fecha no válida'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    if tipo == 'caja':
        columnas = ['Fecha', 'Ingresos', 'Gastos', 'Utilidad']
        cur.execute(
            """WITH dias AS (SELECT generate_series(%s::date, %s::date, interval '1 day')::date AS dia),
                    v AS (SELECT fecha_vent::date AS dia, SUM(total) AS t FROM venta WHERE estado GROUP BY 1),
                    g AS (SELECT fecha_gas AS dia, SUM(monto) AS t FROM gastos WHERE estado GROUP BY 1)
               SELECT d.dia, COALESCE(v.t, 0), COALESCE(g.t, 0), COALESCE(v.t, 0) - COALESCE(g.t, 0)
               FROM dias d LEFT JOIN v ON v.dia = d.dia LEFT JOIN g ON g.dia = d.dia
               WHERE v.t IS NOT NULL OR g.t IS NOT NULL ORDER BY d.dia""", (desde, hasta))
        filas = [[f[0].strftime('%d/%m/%Y'), float(f[1]), float(f[2]), float(f[3])] for f in cur.fetchall()]
        dinero = [1, 2, 3]
    elif tipo == 'favoritos':
        columnas = ['Producto', 'Veces marcado como favorito']
        cur.execute(
            """SELECT p.nom_prod, COUNT(*) FROM favorito f JOIN producto p ON p.id_prod = f.id_prod
               WHERE f.activo AND p.estado GROUP BY p.nom_prod ORDER BY COUNT(*) DESC, p.nom_prod LIMIT 20""")
        filas = [[f[0], f[1]] for f in cur.fetchall()]
        dinero = []
    elif tipo == 'productos':
        columnas = ['Producto', 'Presentación', 'Unidades vendidas', 'Importe']
        cur.execute(
            """SELECT pr.nom_prod, tv.nom_tipo_venta, SUM(dv.cantidad), SUM(dv.sub_total)
               FROM detalleventa dv JOIN venta v ON v.id_venta = dv.id_venta
               JOIN producto pr ON pr.id_prod = dv.id_prod JOIN tipoventa tv ON tv.id_tipo_venta = dv.id_tipo_venta
               WHERE v.estado AND v.fecha_vent >= %s AND v.fecha_vent < %s::date + 1
               GROUP BY pr.nom_prod, tv.nom_tipo_venta ORDER BY SUM(dv.cantidad) DESC""", (desde, hasta))
        filas = [[f[0], f[1], int(f[2]), float(f[3])] for f in cur.fetchall()]
        dinero = [3]
    else:
        conn.close()
        return jsonify(error='Reporte desconocido'), 404
    conn.close()
    return jsonify(columnas=columnas, filas=filas, dinero=dinero)


# ---------------------------------------------------------------- NOSOTROS (texto e imagen editables por el administrador)
# MODIFICADO (NUEVO): se guarda en nosotros.json junto a app.py (no hace falta tocar la base de datos).
ARCHIVO_NOSOTROS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nosotros.json')
NOSOTROS_BASE = {
    'descripcion': 'En Castek Sweet preparamos pasteles, cheesecakes y postres artesanales con ingredientes de calidad '
                   'y mucho cariño. Cada pedido se hornea al momento para que llegue fresco a tu mesa. '
                   '¡Gracias por endulzar tus momentos con nosotros!',
    'imagen': '/imagenes/tiramisu.png',
}
# Imágenes decorativas que ya vienen con el proyecto (carpeta public/imagenes)
IMAGENES_DECORATIVAS = ['milhojas', 'tiramisu', 'cheesecake', 'cruffin', 'cupcake']


def leer_nosotros():
    try:
        with open(ARCHIVO_NOSOTROS, encoding='utf-8') as a:
            guardado = json.load(a)
        return {**NOSOTROS_BASE, **{k: guardado[k] for k in NOSOTROS_BASE if guardado.get(k)}}
    except (OSError, ValueError):
        return dict(NOSOTROS_BASE)


@app.get('/api/nosotros')
def nosotros_ver():
    if 'id' not in session:
        return jsonify(error='Sin sesión'), 401
    return jsonify(leer_nosotros())


def imagenes_para_nosotros(cur):
    # Imágenes que el administrador puede elegir: las decorativas del proyecto, las fotos de los productos
    # y la que esté puesta ahora. NO se ofrecen las imágenes de referencia de los clientes (son datos privados).
    rutas = [f'/imagenes/{n}.png' for n in IMAGENES_DECORATIVAS]
    cur.execute("SELECT DISTINCT imagen FROM producto WHERE imagen IS NOT NULL AND imagen <> '' ORDER BY imagen")
    rutas += [f[0] for f in cur.fetchall() if f[0].startswith('/uploads/')]
    actual = leer_nosotros()['imagen']
    if actual not in rutas:
        rutas.append(actual)
    return rutas


@app.get('/api/admin/nosotros')
@ADMIN
def admin_nosotros_ver():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    rutas = imagenes_para_nosotros(cur)
    conn.close()
    return jsonify(**leer_nosotros(), galeria=rutas)


@app.put('/api/admin/nosotros')
@ADMIN
def admin_nosotros_guardar():
    d = datos_de_peticion()     # llega como FormData (puede traer una imagen nueva)
    descripcion = (d.get('descripcion') or '').strip()
    if not 20 <= len(descripcion) <= 800:
        return jsonify(error='La descripción debe tener entre 20 y 800 caracteres'), 400

    actual = leer_nosotros()
    nueva, error = guardar_foto(request.files.get('imagen'))
    if error:
        return jsonify(error=error), 400
    imagen = nueva
    if imagen is None:
        elegida = (d.get('imagen_ruta') or '').strip()
        if elegida:
            conn = conexion_de_sesion()
            cur = conn.cursor()
            permitidas = imagenes_para_nosotros(cur)
            conn.close()
            if elegida not in permitidas:
                return jsonify(error='Esa imagen no está disponible'), 400
            imagen = elegida
        else:
            imagen = actual['imagen']

    try:   # se escribe en un archivo temporal y luego se reemplaza, para no dejar el archivo a medias
        temporal = ARCHIVO_NOSOTROS + '.tmp'
        with open(temporal, 'w', encoding='utf-8') as a:
            json.dump({'descripcion': descripcion, 'imagen': imagen}, a, ensure_ascii=False, indent=2)
        os.replace(temporal, ARCHIVO_NOSOTROS)
    except OSError:
        borrar_foto(nueva)
        return jsonify(error='No se pudo guardar. Revisa los permisos de la carpeta del proyecto.'), 500
    return jsonify(mensaje='Nosotros actualizado')



# ================================================================ FUNCIONES NUEVAS
# Todo lo de esta sección es NUEVO. No cambia ninguna consulta ni función que ya existía.
# Necesita las tablas de nuevas_funciones.sql.

# ---------------------------------------------------------------- CAMBIO DE CONTRASEÑA OBLIGATORIO
def debe_cambiar_password(id_usuario):
    # True si el administrador restableció la contraseña de esta cuenta y aún no la cambia.
    # Si la tabla todavía no existe (no se ha ejecutado nuevas_funciones.sql), simplemente responde False.
    conn = Conexion('auth')
    try:
        cur = conn.cursor()
        cur.execute('SELECT 1 FROM cambio_password_pendiente WHERE id_usuario = %s', (id_usuario,))
        return cur.fetchone() is not None
    except psycopg2.Error:
        return False
    finally:
        conn.close()


RUTAS_SIN_CAMBIO = ('/api/me', '/api/logout', '/api/cambiar-password')


@app.before_request
def exigir_cambio_password():
    # Mientras la persona tenga la contraseña temporal, el servidor solo le deja cambiarla o salir.
    # (No basta con esconder pantallas en React: aquí se bloquea cualquier otra petición.)
    if 'id' in session and session.get('debe_cambiar') and request.path.startswith('/api/') \
            and request.path not in RUTAS_SIN_CAMBIO:
        return jsonify(error='Debes cambiar tu contraseña antes de continuar', codigo='cambiar_password'), 403
    return None


@app.post('/api/cambiar-password')
def cambiar_password():
    if 'id' not in session:
        return jsonify(error='Sin sesión'), 401
    if not session.get('debe_cambiar'):
        return jsonify(error='No tienes un cambio de contraseña pendiente'), 400
    d = request.get_json(silent=True) or {}
    nueva = d.get('password') or ''
    if len(nueva) < 6:
        return jsonify(error='La contraseña debe tener al menos 6 caracteres'), 400
    if nueva != (d.get('repetir') or ''):
        return jsonify(error='Las contraseñas no coinciden'), 400

    conn = Conexion('auth')
    cur = conn.cursor()
    try:
        cur.execute('SELECT contrasena FROM usuario WHERE id_usuario = %s', (session['id'],))
        actual = cur.fetchone()
        if actual and check_password_hash(actual[0], nueva):
            return jsonify(error='La contraseña nueva debe ser distinta a la temporal'), 400
        cur.execute("SELECT set_config('app.id_usuario', %s, false)", (str(session['id']),))
        # La función de la base guarda el hash y quita la marca de "pendiente"
        cur.execute('SELECT cambiar_password_obligatorio(%s, %s)', (session['id'], generate_password_hash(nueva)))
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    session.pop('debe_cambiar', None)
    return jsonify(mensaje='Contraseña actualizada')


@app.put('/api/admin/clientes/<int:id_client>/password')
@ADMIN
def admin_cliente_password(id_client):
    # El administrador pone una contraseña temporal; el cliente la cambia al iniciar sesión.
    password = (request.get_json(silent=True) or {}).get('password') or ''
    if len(password) < 6:
        return jsonify(error='La contraseña temporal debe tener al menos 6 caracteres'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('SELECT id_usuario FROM cliente WHERE id_client = %s', (id_client,))
        fila = cur.fetchone()
        if fila is None:
            return jsonify(error='Cliente no encontrado'), 404
        if fila[0] is None:
            return jsonify(error='Este cliente no tiene una cuenta para iniciar sesión'), 400
        id_usuario = fila[0]
        cur.execute('UPDATE usuario SET contrasena = %s WHERE id_usuario = %s',
                    (generate_password_hash(password), id_usuario))
        cur.execute('INSERT INTO cambio_password_pendiente (id_usuario) VALUES (%s) ON CONFLICT (id_usuario) DO NOTHING',
                    (id_usuario,))
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    cerrar_sesiones_de(id_usuario)   # si tenía la sesión abierta, se cierra
    return jsonify(mensaje='Contraseña restablecida. El cliente deberá cambiarla al iniciar sesión')


# ---------------------------------------------------------------- ENCARGOS (productos sin existencia, para después)
ESTATUS_ENCARGO = ('pendiente', 'atendido', 'cancelado')


@app.post('/api/encargos')
@solo_rol('Cliente')
def encargo_crear():
    d = request.get_json(silent=True) or {}
    tipo = d.get('tipo_entrega', 'pickup')
    try:
        cantidad = int(d.get('cantidad', 0))
    except (TypeError, ValueError):
        cantidad = 0
    if cantidad <= 0:
        return jsonify(error='Escribe una cantidad válida'), 400
    try:
        fecha = date.fromisoformat(d.get('fecha_entrega') or '')
    except (TypeError, ValueError):
        return jsonify(error='Elige la fecha en que quieres tu encargo'), 400
    if fecha <= date.today():
        return jsonify(error='Un encargo es para una fecha posterior a hoy'), 400
    if tipo not in ('pickup', 'domicilio'):
        return jsonify(error='Tipo de entrega no válido'), 400
    observaciones = (d.get('observaciones') or '').strip()
    if len(observaciones) > 300:
        return jsonify(error='Los comentarios pueden tener máximo 300 caracteres'), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cli = datos_cliente(cur)
        if cli is None:
            return jsonify(error='Tu cuenta no tiene registro de cliente'), 404
        id_client, id_direc = cli
        # Misma regla de negocio que el pedido normal
        if (DIRECCION_EN_TODO_PEDIDO or tipo == 'domicilio') and not direccion_completa(cur, id_direc):
            return jsonify(error='Para hacer un encargo primero registra tu dirección completa '
                                 '(calle, número y cruzamientos) en tu perfil', codigo='sin_direccion'), 400
        cur.execute(
            """SELECT p.stock, p.estado FROM presentprodvent pv
               JOIN producto p ON p.id_prod = pv.id_prod WHERE pv.id_tipo_prod_vent = %s""",
            (d.get('id'),),
        )
        prod = cur.fetchone()
        if prod is None or not prod[1]:
            return jsonify(error='Ese producto ya no está disponible en el menú'), 404
        if prod[0] > 0:
            return jsonify(error='Este producto sí hay en existencia: agrégalo a tu pedido normal desde el menú'), 400
        cur.execute(
            """INSERT INTO encargo (id_client, id_tipo_prod_vent, cantidad, fecha_entrega, tipo_entrega, observaciones)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_encargo""",
            (id_client, d.get('id'), cantidad, fecha, tipo, observaciones or None),
        )
        id_encargo = cur.fetchone()[0]
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_encargo=id_encargo), 201


@app.get('/api/encargos')
@solo_rol('Cliente')
def encargos_lista():
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT e.id_encargo, pr.nom_prod, tv.nom_tipo_venta, e.cantidad, e.fecha_entrega, e.tipo_entrega,
                  e.estatus, e.id_ped
           FROM encargo e
           JOIN cliente c           ON c.id_client = e.id_client
           JOIN presentprodvent pv  ON pv.id_tipo_prod_vent = e.id_tipo_prod_vent
           JOIN producto pr         ON pr.id_prod = pv.id_prod
           JOIN tipoventa tv        ON tv.id_tipo_venta = pv.id_tipo_venta
           WHERE c.id_usuario = %s ORDER BY e.id_encargo DESC""",
        (session['id'],),
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id': f[0], 'producto': f[1], 'tipo': f[2], 'cantidad': f[3], 'fecha_entrega': f[4].strftime('%d/%m/%Y'),
         'tipo_entrega': f[5], 'estatus': f[6], 'id_ped': f[7]}
        for f in filas
    ])


@app.post('/api/encargos/<int:id_encargo>/cancelar')
@solo_rol('Cliente')
def encargo_cancelar_cliente(id_encargo):
    conn = conexion_de_sesion()
    cur = conn.cursor()
    # El "id_client IN (...)" evita que un cliente cancele encargos de otro
    error = None
    try:
        cur.execute(
            """UPDATE encargo SET estatus = 'cancelado'
               WHERE id_encargo = %s AND estatus = 'pendiente'
                 AND id_client IN (SELECT id_client FROM cliente WHERE id_usuario = %s)
               RETURNING id_encargo""",
            (id_encargo, session['id']),
        )
        if cur.fetchone() is None:
            conn.rollback()
            return jsonify(error='No se encontró un encargo pendiente para cancelar'), 404
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        error = mensaje_de(e)
    finally:
        conn.close()
    return (jsonify(error=error), 400) if error else jsonify(mensaje='Encargo cancelado')


@app.get('/api/gestion/encargos')
@solo_rol(*PERSONAL)
def gestion_encargos():
    estatus = request.args.get('estatus') or None    # vacío = todos
    if estatus and estatus not in ESTATUS_ENCARGO:
        return jsonify(error='Estatus no válido'), 400
    conn = conexion_de_sesion()
    cur = conn.cursor()
    cur.execute(
        """SELECT e.id_encargo, c.nombre, c.ap, c.telefono, pr.nom_prod, tv.nom_tipo_venta, e.cantidad,
                  e.fecha_entrega, e.tipo_entrega, e.observaciones, e.estatus, e.id_ped, pr.stock
           FROM encargo e
           JOIN cliente c           ON c.id_client = e.id_client
           JOIN presentprodvent pv  ON pv.id_tipo_prod_vent = e.id_tipo_prod_vent
           JOIN producto pr         ON pr.id_prod = pv.id_prod
           JOIN tipoventa tv        ON tv.id_tipo_venta = pv.id_tipo_venta
           WHERE (%s::text IS NULL OR e.estatus = %s)
           ORDER BY (e.estatus = 'pendiente') DESC, e.fecha_entrega, e.id_encargo""",
        (estatus, estatus),
    )
    filas = cur.fetchall()
    conn.close()
    return jsonify([
        {'id': f[0], 'cliente': f'{descifrar(f[1])} {descifrar(f[2]) or ""}'.strip(), 'telefono': descifrar(f[3]) or '',
         'producto': f[4], 'tipo': f[5], 'cantidad': f[6], 'fecha_entrega': f[7].strftime('%d/%m/%Y'),
         'tipo_entrega': f[8], 'observaciones': f[9] or '', 'estatus': f[10], 'id_ped': f[11], 'stock': f[12]}
        for f in filas
    ])


@app.post('/api/gestion/encargos')
@solo_rol(*PERSONAL)
def gestion_encargo_crear():
    # NUEVO: el Vendedor o el Administrador registran un encargo a nombre de un cliente
    # (por ejemplo, cuando el cliente lo pide por teléfono o en mostrador). Mismas reglas que el del cliente.
    d = request.get_json(silent=True) or {}
    tipo = d.get('tipo_entrega', 'pickup')
    try:
        id_client = int(d.get('id_client'))
    except (TypeError, ValueError):
        return jsonify(error='Elige al cliente del encargo'), 400
    try:
        cantidad = int(d.get('cantidad', 0))
    except (TypeError, ValueError):
        cantidad = 0
    if cantidad <= 0:
        return jsonify(error='Escribe una cantidad válida'), 400
    try:
        fecha = date.fromisoformat(d.get('fecha_entrega') or '')
    except (TypeError, ValueError):
        return jsonify(error='Elige la fecha del encargo'), 400
    if fecha <= date.today():
        return jsonify(error='Un encargo es para una fecha posterior a hoy'), 400
    if tipo not in ('pickup', 'domicilio'):
        return jsonify(error='Tipo de entrega no válido'), 400
    observaciones = (d.get('observaciones') or '').strip()
    if len(observaciones) > 300:
        return jsonify(error='Los comentarios pueden tener máximo 300 caracteres'), 400

    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute('SELECT id_direc FROM cliente WHERE id_client = %s AND estado = TRUE', (id_client,))
        fila = cur.fetchone()
        if fila is None:
            return jsonify(error='El cliente no existe o está desactivado'), 404
        if (DIRECCION_EN_TODO_PEDIDO or tipo == 'domicilio') and not direccion_completa(cur, fila[0]):
            return jsonify(error='Este cliente no tiene dirección completa (calle, número y cruzamientos). '
                                 'Regístrala primero en Clientes.', codigo='sin_direccion'), 400
        cur.execute(
            """SELECT p.stock, p.estado FROM presentprodvent pv
               JOIN producto p ON p.id_prod = pv.id_prod WHERE pv.id_tipo_prod_vent = %s""",
            (d.get('id'),),
        )
        prod = cur.fetchone()
        if prod is None or not prod[1]:
            return jsonify(error='Ese producto no está disponible en el menú'), 404
        if prod[0] > 0:
            return jsonify(error='Este producto sí hay en existencia: regístralo como pedido normal'), 400
        cur.execute(
            """INSERT INTO encargo (id_client, id_tipo_prod_vent, cantidad, fecha_entrega, tipo_entrega, observaciones)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_encargo""",
            (id_client, d.get('id'), cantidad, fecha, tipo, observaciones or None),
        )
        id_encargo = cur.fetchone()[0]
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_encargo=id_encargo), 201


@app.post('/api/gestion/encargos/<int:id_encargo>/convertir')
@solo_rol(*PERSONAL)
def gestion_encargo_convertir(id_encargo):
    # Cuando ya hay existencia, el encargo se vuelve un pedido normal (con los mismos triggers y reglas de siempre).
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute(
            """SELECT e.id_client, e.id_tipo_prod_vent, e.cantidad, e.fecha_entrega, e.tipo_entrega, e.observaciones,
                      c.id_direc, c.estado
               FROM encargo e JOIN cliente c ON c.id_client = e.id_client
               WHERE e.id_encargo = %s AND e.estatus = 'pendiente' FOR UPDATE OF e""",
            (id_encargo,),
        )
        fila = cur.fetchone()
        if fila is None:
            return jsonify(error='El encargo no existe o ya fue atendido o cancelado. Actualiza la lista.'), 409
        id_client, id_pres, cantidad, fecha, tipo, observaciones, id_direc, activo = fila
        if not activo:
            return jsonify(error='El cliente está desactivado'), 400
        if (DIRECCION_EN_TODO_PEDIDO or tipo == 'domicilio') and not direccion_completa(cur, id_direc):
            return jsonify(error='Este cliente no tiene dirección completa (calle, número y cruzamientos). '
                                 'Regístrala primero en Clientes.', codigo='sin_direccion'), 400
        entrega = datetime.combine(max(fecha, date.today()), time(23, 59))   # si la fecha ya pasó, se toma hoy
        cur.execute(
            """INSERT INTO pedidos (fecha_entrega, observaciones, tipo_entrega, id_client)
               VALUES (%s, %s, %s, %s) RETURNING id_ped""",
            (entrega, observaciones, tipo, id_client),
        )
        id_ped = cur.fetchone()[0]
        for id_prod, id_tipo, cant in lineas_de_items(cur, [{'id': id_pres, 'cantidad': cantidad}]):
            cur.execute('SELECT estado FROM producto WHERE id_prod = %s', (id_prod,))
            if not (cur.fetchone() or [False])[0]:
                raise ValueError('El producto no está disponible')
            # Si todavía no hay existencia, el trigger de la base rechaza esto y no se guarda nada
            cur.execute(
                'INSERT INTO detallepedido (cantidad, id_prod, id_tipo_venta, id_ped) VALUES (%s, %s, %s, %s)',
                (cant, id_prod, id_tipo, id_ped),
            )
        cur.execute("UPDATE encargo SET estatus = 'atendido', id_ped = %s WHERE id_encargo = %s", (id_ped, id_encargo))
        conn.commit()
    except (psycopg2.Error, ValueError, TypeError) as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(id_ped=id_ped), 201


@app.post('/api/gestion/encargos/<int:id_encargo>/cancelar')
@solo_rol(*PERSONAL)
def gestion_encargo_cancelar(id_encargo):
    conn = conexion_de_sesion()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE encargo SET estatus = 'cancelado' WHERE id_encargo = %s AND estatus = 'pendiente' RETURNING id_encargo",
                    (id_encargo,))
        if cur.fetchone() is None:
            conn.rollback()
            return jsonify(error='El encargo ya fue atendido o cancelado. Actualiza la lista.'), 409
        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        return jsonify(error=mensaje_de(e)), 400
    finally:
        conn.close()
    return jsonify(mensaje='Encargo cancelado')


# ---------------------------------------------------------------- CREAR USUARIOS (desde la terminal)
def crear_usuario():
    nombre = input('Nombre real (ej. Ana María): ').strip()
    nom_usua = input('Usuario para iniciar sesión (ej. ana): ').strip()
    ap = input('Apellido paterno: ').strip()
    rol = input('Rol (Administrador / Vendedor / Cliente): ').strip()
    password = getpass('Contraseña: ')

    conn = Conexion()
    cur = conn.cursor()
    cur.execute('SELECT id_rol FROM rol WHERE nom_rol = %s', (rol,))
    fila = cur.fetchone()
    if fila is None:
        print('Ese rol no existe. Revisa que esté escrito igual que en la tabla rol.')
        conn.close()
        return

    if rol == 'Cliente':          # los datos personales del cliente se guardan cifrados
        nombre, ap = cifrar(nombre), cifrar(ap)
    cur.execute(
        'INSERT INTO usuario (nombre, nom_usua, ap, contrasena, id_rol) VALUES (%s, %s, %s, %s, %s) RETURNING id_usuario',
        (nombre, nom_usua, ap, generate_password_hash(password), fila[0]),   # se guarda el hash, no la contraseña
    )
    id_usuario = cur.fetchone()[0]

    # Si es Cliente, también se crea su registro en la tabla cliente, unido a su cuenta.
    # Las dos inserciones se confirman juntas: o se crean las dos o no se crea ninguna.
    if rol == 'Cliente':
        cur.execute(
            'INSERT INTO cliente (nombre, ap, id_usuario) VALUES (%s, %s, %s)',
            (nombre, ap, id_usuario),
        )

    conn.commit()
    conn.close()
    print('Usuario creado' + (' (con su registro de cliente)' if rol == 'Cliente' else ''))


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'crear-usuario':
        crear_usuario()
    else:
        app.run(debug=True, port=5000)