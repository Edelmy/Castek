import { useCallback, useEffect, useState } from "react";
import { Layout } from "../vistaVendedor/registrarCompra";
import { pedir } from "../api";
import CampoNumero from "../components/CampoNumero";
import { useAvisos } from "../components/Avisos";

const mesActual = new Date().toLocaleDateString("sv-SE").slice(0, 7); // AAAA-MM
const dinero = (n) => `$${n.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const nombreMes = (aaaamm) => new Date(`${aaaamm}-01T00:00`).toLocaleDateString("es-MX", { month: "long", year: "numeric" });

export default function Caja() {
  const [mes, setMes] = useState(mesActual);
  const [datos, setDatos] = useState({ ventas: 0, gastos: 0, utilidad: 0, cortes: [] });
  const [inicial, setInicial] = useState("0");
  const [obs, setObs] = useState("");
  const [error, setError] = useState("");
  const { exito, info, confirmar } = useAvisos();

  const cargar = useCallback(async () => {
    const { ok, datos: d } = await pedir(`/admin/caja?mes=${mes}`);
    if (ok) setDatos(d); else setError(d.error);
  }, [mes]);

  useEffect(() => { cargar(); }, [cargar]);

  async function hacerCorte(e) {
    e.preventDefault();
    setError("");
    const { ok, datos: d } = await pedir("/admin/corte", "POST", { monto_inicial: inicial, observaciones: obs });
    if (!ok) return setError(d.error);
    exito("Corte de hoy registrado");
    setObs("");
    cargar();
  }

  async function respaldar() {
    const seguro = await confirmar({
      titulo: "¿Respaldar la base de datos?",
      mensaje: "Se generará ahora una copia de seguridad completa.",
      confirmar: "Sí, respaldar",
    });
    if (!seguro) return;
    setError(""); info("Generando respaldo…");
    const { ok, datos: d } = await pedir("/admin/respaldo", "POST");
    if (ok) exito(d.mensaje); else setError(d.error);
  }

  return (
    <Layout titulo="Caja y utilidades" rol="admin">
      <div className="herramientas">
        <label>Mes <input type="month" value={mes} onChange={(e) => setMes(e.target.value)} /></label>
      </div>

      <h2 className="titulo-reporte">{mes ? nombreMes(mes) : ""}</h2>
      <div className="cifras">
        <div>Ventas<b>{dinero(datos.ventas)}</b></div>
        <div>Gastos<b>{dinero(datos.gastos)}</b>
          <small>{datos.ventas > 0 ? `${Math.round((datos.gastos / datos.ventas) * 100)}% de las ventas` : "Sin ventas en el mes"}</small>
        </div>
        <div className={datos.utilidad >= 0 ? "bueno" : "malo"}>Utilidad real<b>{dinero(datos.utilidad)}</b>
          <small>{datos.utilidad >= 0 ? "El mes va en ganancia" : "Los gastos superan a las ventas"}</small>
        </div>
      </div>
      <p className="leyenda">Utilidad real = Ventas − Gastos (las ventas canceladas y los gastos eliminados no cuentan).</p>

      <section className="cierre">
        <h2>Corte de caja de hoy</h2>
        <form className="herramientas" onSubmit={hacerCorte}>
          <label>Dinero con el que se abrió la caja <CampoNumero tipo="decimal" value={inicial} onChange={(e) => setInicial(e.target.value)} /></label>
          <label>Observaciones <input value={obs} onChange={(e) => setObs(e.target.value)} /></label>
          <button className="boton">Hacer corte de hoy</button>
        </form>
        <table className="reporte">
          <thead>
            <tr><th>Fecha</th><th className="num">Inicial</th><th className="num">Ventas</th><th className="num">Gastos</th><th className="num">Monto final</th><th>Observaciones</th></tr>
          </thead>
          <tbody>
            {datos.cortes.map((c) => (
              <tr key={c.id}>
                <td>{c.fecha}</td><td className="num">{dinero(c.inicial)}</td><td className="num">{dinero(c.ventas)}</td>
                <td className="num">{dinero(c.gastos)}</td><td className="num"><b>{dinero(c.final)}</b></td><td>{c.observaciones}</td>
              </tr>
            ))}
            {datos.cortes.length === 0 && <tr><td colSpan="6" className="sin-filas">Aún no hay cortes de caja en este mes</td></tr>}
          </tbody>
        </table>
      </section>

      <section className="cierre">
        <h2>Cierre de mes</h2>
        <p>Genera una copia de seguridad de la base de datos al terminar el mes.</p>
        <button className="boton" onClick={respaldar}>Respaldar base de datos</button>
      </section>

      {error && <p className="msj">{error}</p>}
    </Layout>
  );
}
