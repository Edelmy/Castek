import { useCallback, useEffect, useMemo, useState } from "react";
import { Layout } from "../vistaVendedor/registrarCompra";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";
import CampoNumero from "../components/CampoNumero";

const MAX_FOTO = 5 * 1024 * 1024;   // MODIFICADO: 5 MB, igual que en Flask

// MODIFICADO: se agregan ubicacion (link) y comentario al formulario
const vacio = { nombre: "", ap: "", am: "", telefono: "", calle: "", numero: "", cruzamientos: "", ubicacion: "", comentario: "" };

export default function Clientes() {
  const [clientes, setClientes] = useState([]);
  const [busca, setBusca] = useState("");
  const [form, setForm] = useState(vacio);
  const [editando, setEditando] = useState(null);
  const [abierto, setAbierto] = useState(false);   // muestra u oculta el formulario
  const { exito } = useAvisos();
  const [error, setError] = useState("");

  // MODIFICADO: imagen de referencia (nueva, actual y "quitar"), igual que la foto de Productos
  const [archivo, setArchivo] = useState(null);
  const [fotoActual, setFotoActual] = useState("");
  const [quitar, setQuitar] = useState(false);
  const [claveArchivo, setClaveArchivo] = useState(0);   // truco para vaciar el <input type="file">
  const vistaPrevia = useMemo(() => (archivo ? URL.createObjectURL(archivo) : null), [archivo]);
  useEffect(() => () => { if (vistaPrevia) URL.revokeObjectURL(vistaPrevia); }, [vistaPrevia]);

  const cargar = useCallback(async () => {
    const { ok, datos } = await pedir(`/admin/clientes?q=${encodeURIComponent(busca)}`);
    if (ok) setClientes(datos);
  }, [busca]);

  useEffect(() => { cargar(); }, [cargar]);

  const cambiar = (e) => setForm({ ...form, [e.target.name]: e.target.value });
  const cerrar = () => {
    setForm(vacio); setEditando(null); setAbierto(false); setError("");
    setArchivo(null); setFotoActual(""); setQuitar(false); setClaveArchivo((n) => n + 1);
  };

  // MODIFICADO: valida tipo y tamaño de la imagen antes de subirla
  function elegirFoto(e) {
    const f = e.target.files[0];
    if (!f) return setArchivo(null);
    if (!["image/png", "image/jpeg", "image/webp", "image/gif"].includes(f.type)) {
      setError("La imagen debe ser png, jpg, webp o gif"); setArchivo(null); setClaveArchivo((n) => n + 1); return;
    }
    if (f.size > MAX_FOTO) {
      setError("La imagen pesa más de 5 MB"); setArchivo(null); setClaveArchivo((n) => n + 1); return;
    }
    setError(""); setArchivo(f); setQuitar(false);
  }

  async function guardar(e) {
    e.preventDefault();
    setError("");
    // MODIFICADO: validaciones antes de enviar
    if (form.ubicacion.trim() && !/^https?:\/\/\S+$/i.test(form.ubicacion.trim())) {
      return setError("El link de la ubicación debe empezar con http:// o https://");
    }
    if ((form.ubicacion.trim() || form.comentario.trim() || archivo) && !form.calle.trim()) {
      return setError("Para guardar imagen, comentario o link de ubicación primero escribe la calle");
    }
    // MODIFICADO: con imagen de por medio los datos viajan como FormData (igual que Productos)
    const datosForm = new FormData();
    Object.entries(form).forEach(([k, v]) => datosForm.append(k, (v ?? "").toString().trim()));
    if (archivo) datosForm.append("imagen", archivo);
    if (quitar) datosForm.append("quitar_imagen", "1");
    const { ok, datos } = editando
      ? await pedir(`/admin/clientes/${editando}`, "PUT", datosForm)
      : await pedir("/admin/clientes", "POST", datosForm);
    if (!ok) return setError(datos.error);
    exito(editando ? "Cliente actualizado correctamente" : "Cliente registrado correctamente");
    cerrar();
    cargar();
  }

  const editar = (c) => {
    setEditando(c.id);
    setForm({ nombre: c.nombre, ap: c.ap, am: c.am, telefono: c.telefono, calle: c.calle, numero: c.numero, cruzamientos: c.cruzamientos,
              ubicacion: c.ubicacion, comentario: c.comentario });
    setArchivo(null); setQuitar(false); setFotoActual(c.imagen || ""); setClaveArchivo((n) => n + 1);   // MODIFICADO
    setAbierto(true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  async function alternar(c) {
    const { ok, datos } = await pedir(`/admin/clientes/${c.id}/estado`, "PUT", { activo: !c.activo });
    if (!ok) setError(datos.error);
    else exito(c.activo ? "Cliente desactivado" : "Cliente activado");
    cargar();
  }

  // NUEVO: el administrador pone una contraseña temporal; el cliente deberá cambiarla al iniciar sesión
  async function restablecer(c) {
    const nueva = window.prompt(`Contraseña temporal para ${c.nombre} ${c.ap} (mínimo 6 caracteres).\nAl iniciar sesión, el cliente deberá cambiarla:`);
    if (!nueva) return;
    if (nueva.length < 6) return setError("La contraseña debe tener al menos 6 caracteres");
    setError("");
    const { ok, datos } = await pedir(`/admin/clientes/${c.id}/password`, "PUT", { password: nueva });
    if (ok) exito(`Contraseña de ${c.nombre} restablecida. Deberá cambiarla al entrar`); else setError(datos.error);
  }

  return (
    <Layout titulo="Clientes" rol="admin">
      <div className="herramientas">
        <input placeholder="Buscar por nombre, apellido o teléfono..." value={busca} onChange={(e) => setBusca(e.target.value)} />
        <button className="boton" onClick={() => (abierto ? cerrar() : setAbierto(true))}>
          {abierto ? "Cerrar formulario" : "Agregar cliente"}
        </button>
      </div>

      {abierto && (
        <form className="herramientas" onSubmit={guardar}>
          <label>Nombre <input name="nombre" value={form.nombre} onChange={cambiar} required /></label>
          <label>Apellido paterno <input name="ap" value={form.ap} onChange={cambiar} /></label>
          <label>Apellido materno <input name="am" value={form.am} onChange={cambiar} /></label>
          <label>Teléfono <CampoNumero tipo="telefono" name="telefono" value={form.telefono} onChange={cambiar} pattern="[0-9]{10}" title="10 dígitos" /></label>
          <label>Calle <input name="calle" value={form.calle} onChange={cambiar} /></label>
          <label>Núm. <input name="numero" value={form.numero} onChange={cambiar} /></label>
          <label>Cruzamientos <input name="cruzamientos" value={form.cruzamientos} onChange={cambiar} /></label>
          {/* MODIFICADO: link de ubicación, comentario e imagen de referencia (se pueden modificar) */}
          <label>Link de la ubicación <input name="ubicacion" type="url" value={form.ubicacion} onChange={cambiar} placeholder="https://maps.app.goo.gl/..." /></label>
          <label>Comentario de referencia <input name="comentario" maxLength="300" value={form.comentario} onChange={cambiar} placeholder="Ej. Casa blanca con portón negro" /></label>
          <label>Imagen de referencia
            <input key={claveArchivo} type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={elegirFoto} />
          </label>
          {(vistaPrevia || (fotoActual && !quitar)) && (
            <img className="miniatura grande" alt="Vista previa" src={vistaPrevia || fotoActual} />
          )}
          {editando && fotoActual && !archivo && (
            <label className="casilla">
              <input type="checkbox" checked={quitar} onChange={(e) => setQuitar(e.target.checked)} /> Quitar imagen
            </label>
          )}
          <button className="boton">{editando ? "Guardar cambios" : "Guardar cliente"}</button>
        </form>
      )}
      {error && <p className="msj">{error}</p>}

      <table>
        <thead>
          {/* MODIFICADO: nueva columna "Referencia" (link de ubicación e imagen) */}
          <tr><th>Nombre</th><th>Apellido</th><th>Teléfono</th><th>Dirección</th><th>Referencia</th><th>Cuenta</th><th>Acciones</th></tr>
        </thead>
        <tbody>
          {clientes.map((c) => (
            <tr key={c.id} className={c.activo ? "" : "inactiva"}>
              <td>{c.nombre}</td>
              <td>{c.ap} {c.am}</td>
              <td>{c.telefono}</td>
              <td>{c.direccion}</td>
              <td className="celda-referencia">
                {c.ubicacion && <a href={c.ubicacion} target="_blank" rel="noreferrer">Ver ubicación</a>}
                {c.imagen && (
                  <a href={c.imagen} target="_blank" rel="noreferrer" title="Abrir imagen de referencia">
                    <img className="miniatura" src={c.imagen} alt="Referencia" />
                  </a>
                )}
                {c.comentario && <small>{c.comentario}</small>}
                {!c.ubicacion && !c.imagen && !c.comentario && <small>—</small>}
              </td>
              <td>{c.tiene_cuenta ? "Sí" : "No"}</td>
              <td>
                <button onClick={() => editar(c)}>Editar</button>
                {c.tiene_cuenta && <button onClick={() => restablecer(c)}>Restablecer contraseña</button>}   {/* NUEVO */}
                <button className={c.activo ? "peligro" : ""} onClick={() => alternar(c)}>
                  {c.activo ? "Desactivar" : "Activar"}
                </button>
              </td>
            </tr>
          ))}
          {clientes.length === 0 && <tr className="relleno"><td colSpan="7" /></tr>}
        </tbody>
      </table>
    </Layout>
  );
}
