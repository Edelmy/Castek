import { useEffect, useState } from "react";
import { Layout } from "../vistaVendedor/registrarCompra";
import { pedir } from "../api";
import FiltroFechas from "../components/FiltroFechas";

// [clave en Flask, nombre de la pestaña, título al imprimir]
const tipos = [
  ["caja", "Caja", "Caja: ingresos, gastos y utilidad por día"],
  ["productos", "Ventas", "Ventas por producto"],
  ["favoritos", "Favoritos", "Productos favoritos de los clientes"],
];

const primerDia = new Date(new Date().getFullYear(), new Date().getMonth(), 1).toLocaleDateString("sv-SE");
const hoy = new Date().toLocaleDateString("sv-SE");

const dinero = (n) => `$${n.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const sumar = (filas, col) => filas.reduce((s, f) => s + f[col], 0);
const porcentaje = (parte, total) => (total > 0 ? Math.round((parte / total) * 100) : 0);
const fechaLarga = (iso) => (iso ? new Date(`${iso}T00:00`).toLocaleDateString("es-MX", { day: "numeric", month: "long", year: "numeric" }) : "");

// Barra horizontal: "valor" respecto a "maximo"
function Barra({ valor, maximo, color = "" }) {
  const ancho = maximo > 0 ? Math.max(2, Math.round((valor / maximo) * 100)) : 0;
  return <div className={`barra ${color}`}><span style={{ width: `${valor > 0 ? ancho : 0}%` }} /></div>;
}

function SinDatos() {
  return (
    <div className="vacio">
      <span>🧁</span>
      <p>No hay datos en este periodo</p>
      <small>Prueba con otro rango de fechas.</small>
    </div>
  );
}

// ---------- Caja: ingresos, gastos y utilidad por día ----------
function ReporteCaja({ filas }) {
  if (filas.length === 0) return <SinDatos />;
  const ingresos = sumar(filas, 1), gastos = sumar(filas, 2), utilidad = ingresos - gastos;
  const mayor = Math.max(...filas.flatMap((f) => [f[1], f[2]]));
  return (
    <>
      <div className="cifras">
        <div>Ingresos<b>{dinero(ingresos)}</b></div>
        <div>Gastos<b>{dinero(gastos)}</b></div>
        <div className={utilidad >= 0 ? "bueno" : "malo"}>
          Utilidad<b>{dinero(utilidad)}</b>
          <small>{ingresos > 0 ? `Margen del ${porcentaje(utilidad, ingresos)}%` : "Sin ingresos"}</small>
        </div>
        <div>Días con movimiento<b>{filas.length}</b></div>
      </div>

      <table className="reporte">
        <thead>
          <tr><th>Fecha</th><th className="num">Ingresos</th><th className="num">Gastos</th><th className="num">Utilidad</th><th>Ingresos vs. gastos</th></tr>
        </thead>
        <tbody>
          {filas.map((f, i) => (
            <tr key={i}>
              <td>{f[0]}</td>
              <td className="num">{dinero(f[1])}</td>
              <td className="num">{dinero(f[2])}</td>
              <td className={`num ${f[3] >= 0 ? "positivo" : "negativo"}`}><b>{dinero(f[3])}</b></td>
              <td className="celda-barras">
                <Barra valor={f[1]} maximo={mayor} color="verde" />
                <Barra valor={f[2]} maximo={mayor} color="roja" />
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td>Total</td><td className="num">{dinero(ingresos)}</td><td className="num">{dinero(gastos)}</td>
            <td className={`num ${utilidad >= 0 ? "positivo" : "negativo"}`}>{dinero(utilidad)}</td><td />
          </tr>
        </tfoot>
      </table>
      <p className="leyenda"><i className="punto verde" /> Ingresos <i className="punto roja" /> Gastos</p>
    </>
  );
}

// ---------- Ventas: qué se vendió ----------
function ReporteVentas({ filas }) {
  if (filas.length === 0) return <SinDatos />;
  const unidades = sumar(filas, 2), importe = sumar(filas, 3);
  const estrella = filas[0];                         // viene ordenado por unidades vendidas
  const mayor = Math.max(...filas.map((f) => f[3]));
  return (
    <>
      <div className="cifras">
        <div>Importe vendido<b>{dinero(importe)}</b></div>
        <div>Unidades vendidas<b>{unidades}</b></div>
        <div>Más vendido<b className="texto">{estrella[0]}</b><small>{estrella[2]} unidades ({estrella[1]})</small></div>
      </div>

      <table className="reporte">
        <thead>
          <tr><th>#</th><th>Producto</th><th>Presentación</th><th className="num">Unidades</th><th className="num">Importe</th><th>% del importe</th></tr>
        </thead>
        <tbody>
          {filas.map((f, i) => (
            <tr key={i}>
              <td>{i + 1}</td><td><b>{f[0]}</b></td><td>{f[1]}</td>
              <td className="num">{f[2]}</td><td className="num">{dinero(f[3])}</td>
              <td className="celda-barras">
                <Barra valor={f[3]} maximo={mayor} />
                <small>{porcentaje(f[3], importe)}%</small>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr><td colSpan="3">Total</td><td className="num">{unidades}</td><td className="num">{dinero(importe)}</td><td /></tr>
        </tfoot>
      </table>
    </>
  );
}

// ---------- Favoritos: ranking de productos ----------
const medallas = ["🥇", "🥈", "🥉"];

function ReporteFavoritos({ filas }) {
  if (filas.length === 0) return (
    <div className="vacio">
      <span>♡</span>
      <p>Todavía nadie marca favoritos</p>
      <small>Cuando los clientes marquen un ♡ en el menú aparecerán aquí.</small>
    </div>
  );
  const total = sumar(filas, 1);
  const mayor = filas[0][1];
  return (
    <>
      <div className="cifras">
        <div>Más querido<b className="texto">{filas[0][0]}</b><small>{filas[0][1]} {filas[0][1] === 1 ? "cliente" : "clientes"}</small></div>
        <div>Favoritos marcados<b>{total}</b></div>
        <div>Productos en el ranking<b>{filas.length}</b></div>
      </div>

      <table className="reporte">
        <thead>
          <tr><th>Lugar</th><th>Producto</th><th className="num">Clientes</th><th>Preferencia</th></tr>
        </thead>
        <tbody>
          {filas.map((f, i) => (
            <tr key={i}>
              <td className="medalla">{medallas[i] ?? i + 1}</td>
              <td><b>{f[0]}</b></td>
              <td className="num">{f[1]}</td>
              <td className="celda-barras">
                <Barra valor={f[1]} maximo={mayor} color="rosa" />
                <small>{porcentaje(f[1], total)}%</small>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export default function Reportes() {
  const [tipo, setTipo] = useState("caja");
  const [desde, setDesde] = useState(primerDia);
  const [hasta, setHasta] = useState(hoy);
  const [reporte, setReporte] = useState(null);   // { tipo, columnas, filas, dinero }
  const [error, setError] = useState("");
  const [cargando, setCargando] = useState(false);
  const [recarga, setRecarga] = useState(0);      // el botón "Actualizar" lo incrementa

  // El reporte se vuelve a generar solo al cambiar el tipo o las fechas
  useEffect(() => {
    if (tipo !== "favoritos" && desde > hasta) return;
    let vigente = true;                            // evita que una respuesta tardía pise a la más nueva
    setCargando(true);
    setError("");
    pedir(`/admin/reportes/${tipo}?desde=${desde}&hasta=${hasta}`).then(({ ok, datos }) => {
      if (!vigente) return;
      setCargando(false);
      if (ok) setReporte({ tipo, ...datos }); else { setReporte(null); setError(datos.error); }
    });
    return () => { vigente = false; };
  }, [tipo, desde, hasta, recarga]);

  const actual = reporte?.tipo === tipo ? reporte : null;
  const titulo = tipos.find(([clave]) => clave === tipo)[2];

  return (
    <Layout titulo="Reportes" rol="admin">
      <div className="filtros no-imprimir">
        {tipos.map(([clave, nombre]) => (
          <button key={clave} className={tipo === clave ? "activo" : ""} onClick={() => { setTipo(clave); setError(""); }}>
            {nombre}
          </button>
        ))}
      </div>

      <div className="herramientas no-imprimir">
        {tipo !== "favoritos" && <FiltroFechas desde={desde} hasta={hasta} setDesde={setDesde} setHasta={setHasta} />}
        <button className="boton" onClick={() => setRecarga((n) => n + 1)}>Actualizar</button>
        <button className="boton" onClick={() => window.print()} disabled={!actual}>🖨 Imprimir</button>
      </div>

      {/* Encabezado que solo aparece al imprimir */}
      <div className="solo-impresion">
        <h2>Castek Sweet · {titulo}</h2>
        {tipo !== "favoritos" && <p>Del {fechaLarga(desde)} al {fechaLarga(hasta)}</p>}
      </div>

      {error && <p className="msj">{error}</p>}
      {cargando && !actual && <p className="cargando">Generando reporte…</p>}

      {actual && (
        <section className="reporte-caja">
          <h2 className="titulo-reporte">{titulo}</h2>
          {tipo === "caja" && <ReporteCaja filas={actual.filas} />}
          {tipo === "productos" && <ReporteVentas filas={actual.filas} />}
          {tipo === "favoritos" && <ReporteFavoritos filas={actual.filas} />}
        </section>
      )}
    </Layout>
  );
}
