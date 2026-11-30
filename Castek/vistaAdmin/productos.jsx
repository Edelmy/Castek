import { useCallback, useEffect, useMemo, useState } from "react";
import { Layout } from "../vistaVendedor/registrarCompra";
import { pedir } from "../api";
import CampoNumero from "../components/CampoNumero";
import { imagenDe } from "../vistaCliente/menu";
import { useAvisos } from "../components/Avisos";

const MAX_FOTO = 5 * 1024 * 1024;   // 5 MB, igual que en Flask

const vacio = { nombre: "", descripcion: "", id_tipo_venta: "", precio: "", stock: "" };

export default function Productos() {
  const [lista, setLista] = useState([]);
  const [tipos, setTipos] = useState([]);        // Pieza / Rebanada / Caja
  const [form, setForm] = useState(vacio);
  const [editando, setEditando] = useState(null); // id de la presentación que se edita
  const [error, setError] = useState("");
  const { exito } = useAvisos();
  const [archivo, setArchivo] = useState(null);      // foto nueva elegida (aún sin subir)
  const [fotoActual, setFotoActual] = useState("");  // foto que ya tiene el producto que se edita
  const [quitar, setQuitar] = useState(false);       // marcar para borrar la foto actual
  const [claveArchivo, setClaveArchivo] = useState(0); // truco para vaciar el <input type="file">

  // Vista previa: la foto recién elegida, o la que ya tiene el producto al editarlo
  const vistaPrevia = useMemo(() => (archivo ? URL.createObjectURL(archivo) : null), [archivo]);
  useEffect(() => () => { if (vistaPrevia) URL.revokeObjectURL(vistaPrevia); }, [vistaPrevia]);

  const cargar = useCallback(async () => {
    const { ok, datos } = await pedir("/admin/productos");
    if (ok) setLista(datos);
  }, []);

  useEffect(() => {
    cargar();
    pedir("/admin/tipos-venta").then(({ ok, datos }) => {
      if (ok) { setTipos(datos); setForm((f) => ({ ...f, id_tipo_venta: datos[0]?.id ?? "" })); }
    });
  }, [cargar]);

  const cambiar = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const limpiar = () => {
    setForm({ ...vacio, id_tipo_venta: tipos[0]?.id ?? "" });
    setEditando(null); setError("");
    setArchivo(null); setFotoActual(""); setQuitar(false); setClaveArchivo((n) => n + 1);
  };

  function elegirFoto(e) {
    const f = e.target.files[0];
    if (!f) return setArchivo(null);
    if (!["image/png", "image/jpeg", "image/webp", "image/gif"].includes(f.type)) {
      setError("La foto debe ser png, jpg, webp o gif"); setArchivo(null); setClaveArchivo((n) => n + 1); return;
    }
    if (f.size > MAX_FOTO) {
      setError("La foto pesa más de 5 MB"); setArchivo(null); setClaveArchivo((n) => n + 1); return;
    }
    setError(""); setArchivo(f); setQuitar(false);
  }

  async function guardar(e) {
    e.preventDefault();
    setError("");
    // Con foto de por medio los datos viajan como FormData (igual que el perfil del cliente)
    const datosForm = new FormData();
    Object.entries(form).forEach(([k, v]) => datosForm.append(k, v ?? ""));
    if (archivo) datosForm.append("imagen", archivo);
    if (quitar) datosForm.append("quitar_imagen", "1");
    const { ok, datos } = editando
      ? await pedir(`/admin/productos/${editando}`, "PUT", datosForm)
      : await pedir("/admin/productos", "POST", datosForm);
    if (!ok) return setError(datos.error);
    exito(editando ? "Producto actualizado correctamente" : "Producto agregado correctamente");
    limpiar();
    cargar();
  }

  const editar = (p) => {
    setEditando(p.id);
    setForm({ nombre: p.nombre, descripcion: p.descripcion, id_tipo_venta: p.id_tipo_venta, precio: p.precio, stock: p.stock });
    setArchivo(null); setQuitar(false); setFotoActual(p.imagen || ""); setClaveArchivo((n) => n + 1);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  async function alternar(p) {
    const { ok, datos } = await pedir(`/admin/productos/${p.id_prod}/estado`, "PUT", { activo: !p.activo });
    if (!ok) setError(datos.error);
    else exito(p.activo ? `${p.nombre} desactivado: ya no aparece en el menú` : `${p.nombre} activado: ya aparece en el menú`);
    cargar();
  }

  return (
    <Layout titulo="Productos" rol="admin">
      <form className="herramientas" onSubmit={guardar}>
        <label>Producto <input name="nombre" value={form.nombre} onChange={cambiar} required /></label>
        <label>Descripción <input name="descripcion" value={form.descripcion} onChange={cambiar} /></label>
        <label>Presentación
          <select name="id_tipo_venta" value={form.id_tipo_venta} onChange={cambiar}>
            {tipos.map((t) => <option key={t.id} value={t.id}>{t.nombre}</option>)}
          </select>
        </label>
        <label>Precio <CampoNumero tipo="decimal" name="precio" value={form.precio} onChange={cambiar} required /></label>
        <label>Existencia <CampoNumero tipo="entero" name="stock" value={form.stock} onChange={cambiar} /></label>
        <label>Foto
          <input key={claveArchivo} type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={elegirFoto} />
        </label>
        {(archivo || editando) && (
          <img className="miniatura grande" alt="Vista previa"
               src={vistaPrevia || imagenDe(form.nombre, quitar ? "" : fotoActual)} />
        )}
        {editando && fotoActual && !archivo && (
          <label className="casilla">
            <input type="checkbox" checked={quitar} onChange={(e) => setQuitar(e.target.checked)} /> Quitar foto
          </label>
        )}
        <button className="boton">{editando ? "Guardar cambios" : "Agregar producto"}</button>
        {editando && <button type="button" className="boton" onClick={limpiar}>Cancelar</button>}
      </form>
      {error && <p className="msj">{error}</p>}

      <table>
        <thead>
          <tr><th>Foto</th><th>Producto</th><th>Presentación</th><th>Precio</th><th>Existencia</th><th>Disponibilidad</th><th>Acciones</th></tr>
        </thead>
        <tbody>
          {lista.map((p) => (
            <tr key={p.id} className={p.activo ? "" : "inactiva"}>
              <td><img className="miniatura" src={imagenDe(p.nombre, p.imagen)} alt={p.nombre} /></td>
              <td title={p.descripcion}>{p.nombre}</td>
              <td>{p.tipo}</td>
              <td>${p.precio.toFixed(2)}</td>
              <td>{p.stock === 0 ? "AGOTADO" : p.stock}</td>
              <td>
                <button aria-pressed={p.activo} onClick={() => alternar(p)}>
                  {p.activo ? "Disponible" : "Desactivado"}
                </button>
              </td>
              <td><button onClick={() => editar(p)}>Editar</button></td>
            </tr>
          ))}
          {lista.length === 0 && <tr className="relleno"><td colSpan="7" /></tr>}
        </tbody>
      </table>
    </Layout>
  );
}
