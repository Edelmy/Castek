import { useCallback, useEffect, useState } from "react";
import { Layout } from "./registrarCompra";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";
import FiltroFechas from "../components/FiltroFechas";

// [valor en la base de datos, texto que se ve]
const estados = [
  ["pendiente", "Pendiente"],
  ["en_proceso", "En preparación"],
  ["entregado", "Entregado"],
  ["cancelado", "Cancelado"],
  ["no_entregado", "No entregado"],
];
const FINALES = ["entregado", "cancelado", "no_entregado"];   // ya no se pueden cambiar

export default function Pedidos({ rol = "vendedor" }) {
  const [filtro, setFiltro] = useState("");        // "" = todos
  const [pedidos, setPedidos] = useState([]);
  const { exito, confirmar } = useAvisos();
  const [error, setError] = useState("");
  const [desde, setDesde] = useState("");
  const [hasta, setHasta] = useState("");
  const [cobrando, setCobrando] = useState(null);  // pedido que se va a marcar como entregado (pide el método de pago)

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
    else exito(`Pedido #${p.id_ped} actualizado`);
    cargar();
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
      </div>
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
                  {estados.map(([valor, texto]) => <option key={valor} value={valor}>{texto}</option>)}
                </select>
                {p.danado && <small> (dañado)</small>}
              </td>
              {rol === "admin" && (
                <td>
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
