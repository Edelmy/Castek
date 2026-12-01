import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Navbar from "../components/Navbar";
import FlechaVolver from "../components/FlechaVolver";
import { pedir } from "../api";
import { usePerfil } from "./registro";
import { useAvisos } from "../components/Avisos";
import "../styles/carrito.css";

export default function Carrito({ carrito, poner, productos, vaciar, recargar }) {
  const navigate = useNavigate();
  const { datos } = usePerfil(); // nombre y teléfono del cliente, desde la base
  const [entrega, setEntrega] = useState("pickup");
  const [fecha, setFecha] = useState("");
  const [comentarios, setComentarios] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const { exito } = useAvisos();

  // Regla: sin dirección completa no se puede hacer el pedido (el servidor también lo revisa).
  // "direccion_siempre" viene del servidor: true = todos los pedidos; false = solo a domicilio.
  const direccionCompleta = !!(datos?.calle && datos?.numero && datos?.cruzamientos);
  const exigeDireccion = !!datos && (datos.direccion_siempre !== false || entrega === "domicilio");
  const faltaDireccion = exigeDireccion && !direccionCompleta;
  const textoDireccion = direccionCompleta
    ? `${datos.calle} ${datos.numero}, ${datos.cruzamientos}`
    : "Sin dirección registrada";

  const hoy = new Date().toLocaleDateString("sv-SE"); // AAAA-MM-DD

  const items = productos
    .filter((p) => carrito[p.id])
    .map((p) => ({ ...p, cantidad: carrito[p.id] }));

  const articulos = items.reduce((s, i) => s + i.cantidad, 0);
  const total = items.reduce((s, i) => s + i.cantidad * i.precio, 0);

  async function hacerPedido() {
    setError("");
    setEnviando(true);
    // Solo se manda qué productos y cuántos. Los precios y el total los calcula la base de datos.
    const { ok, datos: r } = await pedir("/pedidos", "POST", {
      tipo_entrega: entrega,
      fecha_entrega: fecha,
      observaciones: comentarios,
      items: items.map((i) => ({ id: i.id, cantidad: i.cantidad })),
    });
    setEnviando(false);
    if (!ok) return setError(r.error);
    exito("¡Pedido realizado! Aquí está tu recibo.");
    vaciar();       // el carrito queda vacío
    recargar();     // el stock cambió, se vuelven a pedir los productos
    navigate(`/recibo/${r.id_ped}`);
  }

  return (
    <>
      <Navbar />
      <FlechaVolver to="/menu" texto="Volver al menú" />
      <main className="pedido">

        <form onSubmit={(e) => e.preventDefault()}>
          <label htmlFor="cliente">Cliente:</label>
          <input id="cliente" value={datos ? `${datos.nombre} ${datos.ap}` : ""} readOnly />

          <label htmlFor="telefono">Teléfono:</label>
          <input id="telefono" value={datos?.telefono ?? ""} readOnly />

          <label htmlFor="direccion">Dirección:</label>
          <input id="direccion" value={datos ? textoDireccion : ""} readOnly />

          <label htmlFor="entrega">Tipo de entrega:</label>
          <select id="entrega" value={entrega} onChange={(e) => setEntrega(e.target.value)}>
            <option value="pickup">PickUp</option>
            <option value="domicilio">Domicilio</option>
          </select>

          <label htmlFor="fecha">Fecha de entrega:</label>
          <input id="fecha" type="date" min={hoy} value={fecha} onChange={(e) => setFecha(e.target.value)} />

          <label htmlFor="comentarios">Comentarios:</label>
          <input id="comentarios" value={comentarios} maxLength="300" onChange={(e) => setComentarios(e.target.value)} />   {/* MODIFICADO: máximo 300 caracteres */}
        </form>

        <section>
          <table>
            <thead>
              <tr>
                <th>Producto</th><th>Cantidad</th><th>Precio Unitario</th><th>Total</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id}>
                  <td>
                    <button onClick={() => poner(i.id, 0)} aria-label="Quitar">✕</button>
                    {i.nombre}
                  </td>
                  <td>{i.cantidad}</td>
                  <td>${i.precio.toFixed(2)}</td>
                  <td>${(i.cantidad * i.precio).toFixed(2)}</td>
                </tr>
              ))}
              <tr className="relleno"><td /><td /><td /><td /></tr>
            </tbody>
            <tfoot>
              <tr>
                <td colSpan="3">Total de artículos: {articulos}</td>
                <td>${total.toFixed(2)}</td>
              </tr>
            </tfoot>
          </table>

          {faltaDireccion && (
            <p className="msj pendiente">
              <span>
                Para realizar tu pedido primero registra tu dirección completa (calle, número y cruzamientos).{" "}
                <Link to="/registro">Agregar mi dirección</Link>
              </span>
            </p>
          )}
          {error && !faltaDireccion && <p className="error-pedido">{error}</p>}
          <button className="boton" onClick={hacerPedido} disabled={enviando || items.length === 0 || !fecha || fecha < hoy || !datos || faltaDireccion}   /* MODIFICADO: fecha anterior a hoy tampoco */>
            Realizar pedido
          </button>
        </section>

      </main>
    </>
  );
}