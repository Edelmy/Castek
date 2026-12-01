import { useCallback, useEffect, useState } from "react";
import { Layout } from "./registrarCompra";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";
import FiltroFechas from "../components/FiltroFechas";
import CampoNumero from "../components/CampoNumero";   // MODIFICADO: cantidades solo numéricas en los formularios nuevos

// [valor en la base de datos, texto que se ve]
const estados = [
  ["pendiente", "Pendiente"],
  ["en_proceso", "En preparación"],
  ["entregado", "Entregado"],
  ["cancelado", "Cancelado"],
  ["no_entregado", "No entregado"],
];
const FINALES = ["entregado", "cancelado", "no_entregado"];   // ya no se pueden cambiar

const hoy = new Date().toLocaleDateString("sv-SE");   // MODIFICADO: AAAA-MM-DD, para el mínimo de la fecha de entrega

// ---------------------------------------------------------------------------------------------
// MODIFICADO (NUEVO): formulario para que el Vendedor o el Administrador registren un pedido.
// Se elige al cliente de una lista y su teléfono y dirección se rellenan solos con lo guardado
// en la base de datos (no se pueden escribir aquí: se cambian en Clientes).
// ---------------------------------------------------------------------------------------------
function NuevoPedido({ onCreado, onCerrar }) {
  const [clientes, setClientes] = useState([]);
  const [productos, setProductos] = useState([]);
  const [idClient, setIdClient] = useState("");
  const [entrega, setEntrega] = useState("pickup");
  const [fecha, setFecha] = useState("");
  const [obs, setObs] = useState("");
  const [lineas, setLineas] = useState({});          // { id de presentación: cantidad }
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const { exito } = useAvisos();

  useEffect(() => {
    pedir("/clientes").then(({ ok, datos }) => ok && setClientes(datos));
    pedir("/productos").then(({ ok, datos }) => ok && setProductos(datos));
  }, []);

  const cliente = clientes.find((c) => String(c.id) === String(idClient));
  // Misma regla que el pedido del cliente: sin dirección completa no se puede pedir
  const exigeDireccion = !!cliente && (cliente.direccion_siempre !== false || entrega === "domicilio");
  const faltaDireccion = exigeDireccion && !cliente.direccion_completa;

  const poner = (p, texto) => {
    const n = Math.min(Number(texto) || 0, p.stock);   // nunca más que lo que hay en existencia
    setLineas((l) => { const { [p.id]: _, ...resto } = l; return n > 0 ? { ...resto, [p.id]: n } : resto; });
  };
  const items = productos.filter((p) => lineas[p.id]);
  const articulos = items.reduce((s, p) => s + lineas[p.id], 0);
  const total = items.reduce((s, p) => s + p.precio * lineas[p.id], 0);

  async function guardar(e) {
    e.preventDefault();
    setError("");
    if (!cliente) return setError("Elige al cliente del pedido");
    if (!fecha) return setError("Elige la fecha de entrega");
    if (fecha < hoy) return setError("La fecha de entrega no puede ser anterior a hoy");
    if (items.length === 0) return setError("Agrega al menos un producto");
    setEnviando(true);
    // Solo se manda quién, qué y cuánto. La dirección, los precios y el total salen de la base de datos.
    const { ok, datos } = await pedir("/gestion/pedidos", "POST", {
      id_client: cliente.id,
      tipo_entrega: entrega,
      fecha_entrega: fecha,
      observaciones: obs,
      items: items.map((p) => ({ id: p.id, cantidad: lineas[p.id] })),
    });
    setEnviando(false);
    if (!ok) return setError(datos.error);
    exito(`Pedido #${datos.id_ped} registrado`);
    onCreado();
  }

  return (
    <form className="formulario-pedido" onSubmit={guardar}>
      <h2>Nuevo pedido</h2>
      <div className="herramientas">
        <label>Cliente
          <select value={idClient} onChange={(e) => setIdClient(e.target.value)} required>
            <option value="">— Elige un cliente —</option>
            {clientes.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
          </select>
        </label>
        <label>Teléfono <input value={cliente?.telefono ?? ""} readOnly placeholder="Automático" /></label>
        <label>Calle <input value={cliente?.calle ?? ""} readOnly placeholder="Automático" /></label>
        <label>Núm. <input value={cliente?.numero ?? ""} readOnly placeholder="Automático" /></label>
        <label>Cruzamientos <input value={cliente?.cruzamientos ?? ""} readOnly placeholder="Automático" /></label>
      </div>

      {faltaDireccion && (
        <p className="msj pendiente">Este cliente no tiene dirección completa (calle, número y cruzamientos). Regístrala primero en Clientes.</p>
      )}

      <div className="herramientas">
        <label>Tipo de entrega
          <select value={entrega} onChange={(e) => setEntrega(e.target.value)}>
            <option value="pickup">PickUp</option>
            <option value="domicilio">Domicilio</option>
          </select>
        </label>
        <label>Fecha de entrega <input type="date" min={hoy} value={fecha} onChange={(e) => setFecha(e.target.value)} required /></label>
        <label>Observaciones <input value={obs} maxLength="300" onChange={(e) => setObs(e.target.value)} placeholder="Opcional" /></label>
      </div>

      <table>
        <thead><tr><th>Producto</th><th>Presentación</th><th>Precio</th><th>Disponibles</th><th>Cantidad</th></tr></thead>
        <tbody>
          {productos.map((p) => (
            <tr key={p.id}>
              <td>{p.nombre}</td><td>{p.tipo}</td><td>${p.precio.toFixed(2)}</td>
              <td>{p.stock <= 0 ? "AGOTADO" : p.stock}</td>
              <td>
                {p.stock > 0
                  ? <CampoNumero tipo="entero" className="campo-cantidad" value={lineas[p.id] ?? ""} onChange={(e) => poner(p, e.target.value)} placeholder="0" />
                  : "—"}
              </td>
            </tr>
          ))}
          {productos.length === 0 && <tr className="relleno"><td colSpan="5" /></tr>}
        </tbody>
        <tfoot>
          <tr><td colSpan="4">Total de artículos: {articulos}</td><td>${total.toFixed(2)}</td></tr>
        </tfoot>
      </table>

      {error && <p className="msj">{error}</p>}
      <div className="herramientas">
        <button className="boton" disabled={enviando || !cliente || !fecha || items.length === 0 || faltaDireccion}>
          {enviando ? "Guardando…" : "Registrar pedido"}
        </button>
        <button type="button" className="boton secundario" onClick={onCerrar}>Cerrar</button>
      </div>
    </form>
  );
}

// ---------------------------------------------------------------------------------------------
// MODIFICADO (NUEVO): ventana para que SOLO el Administrador edite un pedido que aún no se entrega:
// agregar más productos disponibles, cambiar el tipo de entrega o cancelarlo.
// ---------------------------------------------------------------------------------------------
function EditarPedido({ pedido, onCerrar, onGuardado, onCancelar }) {
  const [productos, setProductos] = useState([]);
  const [tipo, setTipo] = useState(pedido.tipo_entrega);
  const [nuevos, setNuevos] = useState({});            // { id de presentación: cantidad } (solo lo que se agrega)
  const [elegido, setElegido] = useState("");
  const [cantidad, setCantidad] = useState("1");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const { exito } = useAvisos();

  useEffect(() => {
    pedir("/productos").then(({ ok, datos }) => ok && setProductos(datos.filter((p) => p.stock > 0)));
  }, []);

  const producto = productos.find((p) => String(p.id) === String(elegido));
  const lista = productos.filter((p) => nuevos[p.id]);
  const extra = lista.reduce((s, p) => s + p.precio * nuevos[p.id], 0);
  const sinCambios = tipo === pedido.tipo_entrega && lista.length === 0;

  function agregar() {
    setError("");
    const n = Number(cantidad);
    if (!producto) return setError("Elige un producto");
    if (!Number.isInteger(n) || n <= 0) return setError("La cantidad debe ser mayor a 0");
    const total = (nuevos[producto.id] || 0) + n;
    if (total > producto.stock) return setError(`Solo hay ${producto.stock} disponibles de ${producto.nombre}`);
    setNuevos((l) => ({ ...l, [producto.id]: total }));
    setElegido(""); setCantidad("1");
  }
  const quitar = (id) => setNuevos(({ [id]: _, ...resto }) => resto);

  async function guardar() {
    setError("");
    setEnviando(true);
    const { ok, datos } = await pedir(`/admin/pedidos/${pedido.id_ped}`, "PUT", {
      tipo_entrega: tipo !== pedido.tipo_entrega ? tipo : undefined,
      agregar: lista.map((p) => ({ id: p.id, cantidad: nuevos[p.id] })),
    });
    setEnviando(false);
    if (!ok) return setError(datos.error);
    exito(`Pedido #${pedido.id_ped} actualizado`);
    onGuardado();
  }

  return (
    <div className="fondo-modal" onMouseDown={(e) => e.target === e.currentTarget && onCerrar()}>
      <div className="modal ancho" role="dialog" aria-modal="true" aria-label={`Editar pedido ${pedido.id_ped}`}>
        <h2>Editar pedido #{pedido.id_ped}</h2>
        <p><b>{pedido.cliente}</b> · entrega {pedido.fecha_entrega}</p>

        <div className="detalle-pedido">
          {pedido.productos.map((x, i) => <div key={i}>{x.cantidad} × {x.producto}</div>)}
          {lista.map((p) => (
            <div key={p.id} className="linea-nueva">
              + {nuevos[p.id]} × {p.nombre}
              <button type="button" onClick={() => quitar(p.id)} aria-label="Quitar">✕</button>
            </div>
          ))}
          <small>Total actual: ${pedido.total.toFixed(2)}{extra > 0 && ` + $${extra.toFixed(2)} por lo nuevo`}</small>
        </div>

        <label>Tipo de entrega
          <select value={tipo} onChange={(e) => setTipo(e.target.value)}>
            <option value="pickup">PickUp</option>
            <option value="domicilio">Domicilio</option>
          </select>
        </label>

        <div className="agregar-producto">
          <select value={elegido} onChange={(e) => setElegido(e.target.value)} aria-label="Producto a agregar">
            <option value="">— Agregar un producto —</option>
            {productos.map((p) => <option key={p.id} value={p.id}>{p.nombre} ({p.tipo}) · ${p.precio.toFixed(2)} · quedan {p.stock}</option>)}
          </select>
          <CampoNumero tipo="entero" className="campo-cantidad" value={cantidad} onChange={(e) => setCantidad(e.target.value)} aria-label="Cantidad" />
          <button type="button" className="boton" onClick={agregar}>Agregar</button>
        </div>

        {error && <p className="msj">{error}</p>}
        <div className="botones-modal">
          <button className="boton" onClick={guardar} disabled={enviando || sinCambios}>{enviando ? "Guardando…" : "Guardar cambios"}</button>
          <button className="boton peligro" onClick={onCancelar}>Cancelar pedido</button>
          <button className="boton secundario" onClick={onCerrar}>Cerrar</button>
        </div>
      </div>
    </div>
  );
}

export default function Pedidos({ rol = "vendedor" }) {
  const [filtro, setFiltro] = useState("");        // "" = todos
  const [pedidos, setPedidos] = useState([]);
  const { exito, confirmar } = useAvisos();
  const [error, setError] = useState("");
  const [desde, setDesde] = useState("");
  const [hasta, setHasta] = useState("");
  const [cobrando, setCobrando] = useState(null);  // pedido que se va a marcar como entregado (pide el método de pago)
  const [nuevoAbierto, setNuevoAbierto] = useState(false);   // MODIFICADO: formulario "Nuevo pedido"
  const [editando, setEditando] = useState(null);            // MODIFICADO: pedido que edita el administrador

  const cargar = useCallback(async () => {
    const { ok, datos } = await pedir(`/gestion/pedidos?estatus=${filtro}&desde=${desde}&hasta=${hasta}`);
    if (ok) { setPedidos(datos); setError(""); } else setError(datos.error);
  }, [filtro, desde, hasta]);

  useEffect(() => {
    cargar();
    const reloj = setInterval(cargar, 20000);   // se actualiza solo cada 20 s (llegan pedidos nuevos)
    return () => clearInterval(reloj);
  }, [cargar]);

  async function cambiar(p, nuevo, metodo_pago) {
    if (nuevo === p.estatus) return;
    // MODIFICADO: solo el administrador puede cancelar (el servidor también lo revisa)
    if (nuevo === "cancelado" && rol !== "admin") return setError("Solo el administrador puede cancelar pedidos");
    // Al entregar se crea la venta: primero se pregunta cómo pagó
    if (nuevo === "entregado" && !metodo_pago) return setCobrando(p);
    let danado = null;
    if (nuevo === "cancelado") {
      const seguro = await confirmar({
        titulo: `¿Cancelar el pedido #${p.id_ped}?`,
        mensaje: "Los productos regresan al inventario.",
        confirmar: "Sí, cancelar pedido", cancelar: "No, volver", peligro: true,
      });
      if (!seguro) return;
    }
    if (nuevo === "no_entregado") {
      // Si el producto se dañó NO regresa al inventario
      danado = await confirmar({
        titulo: "¿El producto se dañó?",
        mensaje: "Si se dañó, NO regresa al inventario.\nSi no, regresa al inventario.",
        confirmar: "Sí, se dañó", cancelar: "No, regresa al inventario", peligro: true,
      });
    }
    const { ok, datos } = await pedir(`/gestion/pedidos/${p.id_ped}/estatus`, "PUT", { estatus: nuevo, actual: p.estatus, danado, metodo_pago });
    if (!ok) setError(datos.error);
    else { setError(""); exito(`Pedido #${p.id_ped} actualizado`); }
    cargar();
  }

  // MODIFICADO: cancelar desde la ventana de edición (cierra la ventana primero)
  async function cancelarDesdeEdicion() {
    const p = editando;
    setEditando(null);
    await cambiar(p, "cancelado");
  }

  return (
    <Layout titulo="Pedidos" rol={rol}>
      <div className="filtros">
        <button className={filtro === "" ? "activo" : ""} onClick={() => setFiltro("")}>Todos</button>
        {estados.map(([valor, texto]) => (
          <button key={valor} className={filtro === valor ? "activo" : ""} onClick={() => setFiltro(valor)}>
            {texto}
          </button>
        ))}
        {/* MODIFICADO: Vendedor y Administrador pueden agregar pedidos */}
        <button className="agregar-pedido" onClick={() => setNuevoAbierto((a) => !a)}>
          {nuevoAbierto ? "✕ Cerrar formulario" : "＋ Agregar pedido"}
        </button>
      </div>

      {nuevoAbierto && (
        <NuevoPedido onCerrar={() => setNuevoAbierto(false)} onCreado={() => { setNuevoAbierto(false); cargar(); }} />
      )}

      <FiltroFechas desde={desde} hasta={hasta} setDesde={setDesde} setHasta={setHasta} cantidad={pedidos.length} nombre="pedidos (por fecha de entrega)" />
      {error && <p className="msj">{error}</p>}

      {cobrando && (
        <div className="fondo-modal">
          <div className="modal">
            <p>Pedido #{cobrando.id_ped} entregado: ${cobrando.total.toFixed(2)}<br />¿Cómo pagó el cliente?</p>
            {["efectivo", "transferencia"].map((m) => (
              <button key={m} className="boton" onClick={() => { const p = cobrando; setCobrando(null); cambiar(p, "entregado", m); }}>
                {m === "efectivo" ? "Efectivo" : "Transferencia"}
              </button>
            ))}
            <button onClick={() => setCobrando(null)}>Cancelar</button>
          </div>
        </div>
      )}

      {/* MODIFICADO: ventana de edición (solo se abre con el botón Editar, que solo ve el administrador) */}
      {editando && rol === "admin" && (
        <EditarPedido
          pedido={editando}
          onCerrar={() => setEditando(null)}
          onGuardado={() => { setEditando(null); cargar(); }}
          onCancelar={cancelarDesdeEdicion}
        />
      )}

      <table>
        <thead>
          <tr>
            <th>N.º pedido</th><th>Cliente</th><th>Productos</th><th>Entrega</th>
            <th>Fecha de entrega</th><th>Total</th><th>Estado</th>
            {rol === "admin" && <th>Acciones</th>}
          </tr>
        </thead>
        <tbody>
          {pedidos.map((p) => (
            <tr key={p.id_ped}>
              <td>#{p.id_ped}</td>
              <td title={p.observaciones || ""}>{p.cliente}<br /><small>{p.telefono}</small></td>
              <td>
                {p.productos.map((x, i) => <div key={i}>{x.cantidad} × {x.producto}</div>)}
                {p.observaciones && <small>Nota: {p.observaciones}</small>}
              </td>
              <td title={p.direccion || ""}>
                {p.tipo_entrega === "pickup" ? "PickUp" : "Domicilio"}
                {p.direccion && <><br /><small>{p.direccion}</small></>}
                {p.ubicacion && <><br /><a href={p.ubicacion} target="_blank" rel="noreferrer">Ver mapa</a></>}
              </td>
              <td>{p.fecha_entrega}</td>
              <td>${p.total.toFixed(2)}</td>
              <td>
                <select value={p.estatus} disabled={FINALES.includes(p.estatus)} onChange={(e) => cambiar(p, e.target.value)}>
                  {/* MODIFICADO: "Cancelado" solo se puede elegir como administrador */}
                  {estados.map(([valor, texto]) => <option key={valor} value={valor} disabled={valor === "cancelado" && rol !== "admin"}>{texto}</option>)}
                </select>
                {p.danado && <small> (dañado)</small>}
              </td>
              {rol === "admin" && (
                <td>
                  {/* MODIFICADO: botón Editar (agregar productos / cambiar tipo de entrega) */}
                  {!FINALES.includes(p.estatus) && (
                    <button onClick={() => setEditando(p)}>Editar</button>
                  )}
                  {!FINALES.includes(p.estatus) && (
                    <button className="peligro" onClick={() => cambiar(p, "cancelado")}>Cancelar</button>
                  )}
                </td>
              )}
            </tr>
          ))}
          {pedidos.length === 0 && <tr className="relleno"><td colSpan={rol === "admin" ? 8 : 7} /></tr>}
        </tbody>
      </table>
    </Layout>
  );
}
