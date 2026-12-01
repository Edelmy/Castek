import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Navbar from "../components/Navbar";
import FlechaVolver from "../components/FlechaVolver";
import CampoNumero from "../components/CampoNumero";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";
import "../styles/carrito.css";
import "../styles/encargos.css";   // NUEVO: acomodo del formulario y la tabla

const hoy = new Date().toLocaleDateString("sv-SE");
const mañana = new Date(Date.now() + 86400000).toLocaleDateString("sv-SE");   // un encargo es para una fecha posterior a hoy
const textoEstatus = { pendiente: "Pendiente", atendido: "Convertido en pedido", cancelado: "Cancelado" };

// NUEVO: encargos. Productos que hoy están agotados se pueden apartar para una fecha futura.
// No descuentan existencia: cuando ya hay, el personal los convierte en un pedido normal.
export default function Encargos({ productos }) {
  const [params] = useSearchParams();
  const [encargos, setEncargos] = useState([]);
  const [idPres, setIdPres] = useState(params.get("producto") || "");   // viene del botón "Encargar" del menú
  const [cantidad, setCantidad] = useState("1");
  const [fecha, setFecha] = useState("");
  const [entrega, setEntrega] = useState("pickup");
  const [comentarios, setComentarios] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const { exito, confirmar } = useAvisos();

  const agotados = productos.filter((p) => p.stock <= 0);

  const cargar = useCallback(async () => {
    const { ok, datos } = await pedir("/encargos");
    if (ok) setEncargos(datos);
  }, []);
  useEffect(() => { cargar(); }, [cargar]);

  async function guardar(e) {
    e.preventDefault();
    setError("");
    if (!idPres) return setError("Elige el producto que quieres encargar");
    if (!(Number(cantidad) > 0)) return setError("Escribe una cantidad válida");
    if (!fecha || fecha < mañana) return setError("Elige una fecha posterior a hoy");
    setEnviando(true);
    const { ok, datos } = await pedir("/encargos", "POST", {
      id: Number(idPres), cantidad: Number(cantidad), fecha_entrega: fecha, tipo_entrega: entrega, observaciones: comentarios,
    });
    setEnviando(false);
    if (!ok) return setError(datos.error);
    exito("¡Encargo registrado! Te lo prepararemos para la fecha elegida.");
    setIdPres(""); setCantidad("1"); setFecha(""); setComentarios("");
    cargar();
  }

  async function cancelar(en) {
    if (!(await confirmar({ titulo: "¿Cancelar este encargo?", mensaje: `${en.cantidad} × ${en.producto}`, peligro: true, confirmar: "Sí, cancelar", cancelar: "No" }))) return;
    const { ok, datos } = await pedir(`/encargos/${en.id}/cancelar`, "POST");
    if (!ok) setError(datos.error); else exito("Encargo cancelado");
    cargar();
  }

  return (
    <>
      <Navbar />
      <FlechaVolver to="/menu" texto="Volver al menú" />
      <main className="pedido encargos">
        <form onSubmit={guardar}>
          <label htmlFor="producto">Producto:</label>
          <select id="producto" value={idPres} onChange={(e) => setIdPres(e.target.value)}>
            <option value="">— Elige —</option>
            {agotados.map((p) => <option key={p.id} value={p.id}>{p.nombre} ({p.tipo})</option>)}
          </select>

          <label htmlFor="cantidad">Cantidad:</label>
          <CampoNumero id="cantidad" tipo="entero" value={cantidad} onChange={(e) => setCantidad(e.target.value)} />

          <label htmlFor="entrega">Tipo de entrega:</label>
          <select id="entrega" value={entrega} onChange={(e) => setEntrega(e.target.value)}>
            <option value="pickup">PickUp</option>
            <option value="domicilio">Domicilio</option>
          </select>

          <label htmlFor="fecha">Fecha deseada:</label>
          <input id="fecha" type="date" min={mañana} value={fecha} onChange={(e) => setFecha(e.target.value)} />

          <label htmlFor="comentarios">Comentarios:</label>
          <input id="comentarios" value={comentarios} maxLength="300" onChange={(e) => setComentarios(e.target.value)} />

          <button className="boton ancho" type="submit" disabled={enviando}>
            Hacer encargo
          </button>
          {agotados.length === 0 && <p className="ancho">Por ahora todos los productos tienen existencia: pídelos desde el menú.</p>}
          {error && <p className="error-pedido ancho">{error}{" "}
            {error.includes("dirección") && <Link to="/registro">Agregar mi dirección</Link>}</p>}
        </form>

        <section>
          <h2>Mis encargos</h2>
          <p>Estos productos no tienen existencia hoy. No se cobran ni se descuentan: cuando estén listos te avisamos y se convierten en pedido.</p>
          <div className="tabla-encargos">
          <table>
            <thead><tr><th>Producto</th><th>Cant.</th><th>Fecha deseada</th><th>Entrega</th><th>Estatus</th></tr></thead>
            <tbody>
              {encargos.map((en) => (
                <tr key={en.id}>
                  <td>
                    {en.estatus === "pendiente" && <button onClick={() => cancelar(en)} aria-label="Cancelar encargo">✕</button>}
                    {en.producto} ({en.tipo})
                  </td>
                  <td>{en.cantidad}</td>
                  <td>{en.fecha_entrega}</td>
                  <td>{en.tipo_entrega === "domicilio" ? "Domicilio" : "PickUp"}</td>
                  <td>{textoEstatus[en.estatus]}{en.id_ped && <> (<Link to={`/recibo/${en.id_ped}`}>#{en.id_ped}</Link>)</>}</td>
                </tr>
              ))}
              <tr className="relleno"><td /><td /><td /><td /><td /></tr>
            </tbody>
          </table>
          </div>
        </section>
      </main>
    </>
  );
}
