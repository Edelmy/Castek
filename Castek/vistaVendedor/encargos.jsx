import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Layout } from "./registrarCompra";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";
import CampoNumero from "../components/CampoNumero";
import "../styles/encargos.css";

const textoEstatus = { pendiente: "Pendiente", atendido: "Convertido en pedido", cancelado: "Cancelado" };

const mañana = new Date(Date.now() + 86400000).toLocaleDateString("sv-SE");   // un encargo es para una fecha posterior a hoy

// NUEVO: formulario para que el Vendedor o el Administrador registren un encargo a nombre de un cliente.
// Solo se pueden encargar productos que hoy están agotados (los demás se piden como pedido normal).
function NuevoEncargo({ onCreado, onCerrar }) {
  const [clientes, setClientes] = useState([]);
  const [productos, setProductos] = useState([]);
  const [idClient, setIdClient] = useState("");
  const [idPres, setIdPres] = useState("");
  const [cantidad, setCantidad] = useState("1");
  const [entrega, setEntrega] = useState("pickup");
  const [fecha, setFecha] = useState("");
  const [obs, setObs] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const { exito } = useAvisos();

  useEffect(() => {
    pedir("/clientes").then(({ ok, datos }) => ok && setClientes(datos));
    pedir("/productos").then(({ ok, datos }) => ok && setProductos(datos.filter((p) => p.stock <= 0)));   // solo agotados
  }, []);

  const cliente = clientes.find((c) => String(c.id) === String(idClient));
  const exigeDireccion = !!cliente && (cliente.direccion_siempre !== false || entrega === "domicilio");
  const faltaDireccion = exigeDireccion && !cliente.direccion_completa;

  async function guardar(e) {
    e.preventDefault();
    setError("");
    if (!cliente) return setError("Elige al cliente del encargo");
    if (!idPres) return setError("Elige el producto agotado que se va a encargar");
    if (!(Number(cantidad) > 0)) return setError("Escribe una cantidad válida");
    if (!fecha || fecha < mañana) return setError("Elige una fecha posterior a hoy");
    setEnviando(true);
    const { ok, datos } = await pedir("/gestion/encargos", "POST", {
      id_client: cliente.id, id: Number(idPres), cantidad: Number(cantidad), fecha_entrega: fecha, tipo_entrega: entrega, observaciones: obs,
    });
    setEnviando(false);
    if (!ok) return setError(datos.error);
    exito("Encargo registrado");
    onCreado();
  }

  return (
    <form className="formulario-pedido" onSubmit={guardar}>
      <h2>Nuevo encargo</h2>
      <div className="herramientas">
        <label>Cliente
          <select value={idClient} onChange={(e) => setIdClient(e.target.value)} required>
            <option value="">— Elige un cliente —</option>
            {clientes.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
          </select>
        </label>
        <label>Teléfono <input value={cliente?.telefono ?? ""} readOnly placeholder="Automático" /></label>
        <label>Producto agotado
          <select value={idPres} onChange={(e) => setIdPres(e.target.value)} required>
            <option value="">— Elige —</option>
            {productos.map((p) => <option key={p.id} value={p.id}>{p.nombre} ({p.tipo})</option>)}
          </select>
        </label>
        <label>Cantidad <CampoNumero tipo="entero" value={cantidad} onChange={(e) => setCantidad(e.target.value)} /></label>
      </div>

      {productos.length === 0 && <p className="msj">Por ahora todos los productos tienen existencia: regístralos como pedido normal.</p>}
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
        <label>Fecha deseada <input type="date" min={mañana} value={fecha} onChange={(e) => setFecha(e.target.value)} required /></label>
        <label>Comentarios <input value={obs} maxLength="300" onChange={(e) => setObs(e.target.value)} placeholder="Opcional" /></label>
      </div>

      {error && <p className="msj">{error}</p>}
      <div className="herramientas">
        <button className="boton" type="submit" disabled={enviando || faltaDireccion}>Registrar encargo</button>
        <button className="boton secundario" type="button" onClick={onCerrar}>Cerrar</button>
      </div>
    </form>
  );
}

// NUEVO: el Vendedor y el Administrador ven los encargos de los clientes (productos agotados pedidos
// para una fecha futura). Cuando ya hay existencia, "Convertir en pedido" crea el pedido normal.
export default function Encargos({ rol = "vendedor" }) {
  const [lista, setLista] = useState([]);
  const [estatus, setEstatus] = useState("pendiente");
  const [error, setError] = useState("");
  const [nuevo, setNuevo] = useState(false);   // muestra u oculta el formulario "Nuevo encargo"
  const { exito, confirmar } = useAvisos();
  const base = rol === "admin" ? "/admin" : "/vendedor";

  const cargar = useCallback(async () => {
    const { ok, datos } = await pedir(`/gestion/encargos?estatus=${estatus}`);
    if (ok) setLista(datos); else setError(datos.error);
  }, [estatus]);
  useEffect(() => { cargar(); }, [cargar]);

  async function convertir(en) {
    setError("");
    if (!(await confirmar({ titulo: "¿Convertir en pedido?", mensaje: `${en.cantidad} × ${en.producto} para ${en.cliente}. Se descontará de la existencia.`, confirmar: "Convertir" }))) return;
    const { ok, datos } = await pedir(`/gestion/encargos/${en.id}/convertir`, "POST");
    if (!ok) setError(datos.error); else exito(`Pedido #${datos.id_ped} creado a partir del encargo`);
    cargar();
  }

  async function cancelar(en) {
    setError("");
    if (!(await confirmar({ titulo: "¿Cancelar el encargo?", mensaje: `${en.cantidad} × ${en.producto} de ${en.cliente}`, peligro: true, confirmar: "Sí, cancelar", cancelar: "No" }))) return;
    const { ok, datos } = await pedir(`/gestion/encargos/${en.id}/cancelar`, "POST");
    if (!ok) setError(datos.error); else exito("Encargo cancelado");
    cargar();
  }

  return (
    <Layout titulo="Encargos" rol={rol}>
      <div className="herramientas">
        <label>Mostrar
          <select value={estatus} onChange={(e) => setEstatus(e.target.value)}>
            <option value="pendiente">Pendientes</option>
            <option value="atendido">Convertidos en pedido</option>
            <option value="cancelado">Cancelados</option>
            <option value="">Todos</option>
          </select>
        </label>
        <button className="boton" onClick={() => setNuevo(!nuevo)}>{nuevo ? "Cerrar formulario" : "Nuevo encargo"}</button>
      </div>
      {nuevo && <NuevoEncargo onCerrar={() => setNuevo(false)} onCreado={() => { setNuevo(false); cargar(); }} />}
      {error && <p className="msj">{error}</p>}
      {lista.length === 0 && !error && (
        <p>No hay encargos con este filtro. Aparecen aquí cuando un cliente encarga un producto agotado desde el menú; cada encargo pendiente tiene el botón "Convertir en pedido".</p>
      )}

      <div className="tabla-encargos">
      <table>
        <thead>
          <tr><th>Cliente</th><th>Teléfono</th><th>Producto</th><th>Cant.</th><th>Existencia hoy</th><th>Fecha deseada</th><th>Entrega</th><th>Comentarios</th><th>Estatus</th><th>Acciones</th></tr>
        </thead>
        <tbody>
          {lista.map((en) => (
            <tr key={en.id}>
              <td>{en.cliente}</td>
              <td>{en.telefono}</td>
              <td>{en.producto} ({en.tipo})</td>
              <td>{en.cantidad}</td>
              <td>{en.stock <= 0 ? "AGOTADO" : en.stock}</td>
              <td>{en.fecha_entrega}</td>
              <td>{en.tipo_entrega === "domicilio" ? "Domicilio" : "PickUp"}</td>
              <td>{en.observaciones || "—"}</td>
              <td>{textoEstatus[en.estatus]}{en.id_ped && <> (<Link to={`${base}/recibo/${en.id_ped}`}>#{en.id_ped}</Link>)</>}</td>
              <td>
                {en.estatus === "pendiente" && (
                  <>
                    <button onClick={() => convertir(en)} disabled={en.stock < en.cantidad} title={en.stock < en.cantidad ? "Aún no hay existencia suficiente" : ""}>Convertir en pedido</button>
                    <button className="peligro" onClick={() => cancelar(en)}>Cancelar</button>
                  </>
                )}
              </td>
            </tr>
          ))}
          {lista.length === 0 && <tr className="relleno"><td colSpan="10" /></tr>}
        </tbody>
      </table>
      </div>
    </Layout>
  );
}
