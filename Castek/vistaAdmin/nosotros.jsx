import { useEffect, useMemo, useState } from "react";
import { Layout } from "../vistaVendedor/registrarCompra";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";

const MAX_FOTO = 5 * 1024 * 1024;   // 5 MB, igual que en Flask
const MAX_TEXTO = 800;

// MODIFICADO (NUEVO): el Administrador edita lo que ven los clientes en el módulo "Nosotros":
// la descripción del negocio y la imagen decorativa (de las ya guardadas o una nueva).
export default function NosotrosAdmin() {
  const [descripcion, setDescripcion] = useState("");
  const [galeria, setGaleria] = useState([]);     // imágenes que se pueden elegir
  const [elegida, setElegida] = useState("");     // ruta de la imagen elegida de la galería
  const [archivo, setArchivo] = useState(null);   // imagen nueva (aún sin subir)
  const [claveArchivo, setClaveArchivo] = useState(0);
  const [error, setError] = useState("");
  const [guardando, setGuardando] = useState(false);
  const { exito } = useAvisos();

  const cargar = () =>
    pedir("/admin/nosotros").then(({ ok, datos }) => {
      if (!ok) return setError(datos.error);
      setDescripcion(datos.descripcion);
      setGaleria(datos.galeria);
      setElegida(datos.imagen);
    });
  useEffect(() => { cargar(); }, []);

  // Vista previa: la imagen nueva si hay, si no la elegida de la galería
  const vistaNueva = useMemo(() => (archivo ? URL.createObjectURL(archivo) : null), [archivo]);
  useEffect(() => () => { if (vistaNueva) URL.revokeObjectURL(vistaNueva); }, [vistaNueva]);

  function elegirArchivo(e) {
    const f = e.target.files[0];
    if (!f) return setArchivo(null);
    if (!["image/png", "image/jpeg", "image/webp", "image/gif"].includes(f.type)) {
      setError("La imagen debe ser png, jpg, webp o gif"); setArchivo(null); setClaveArchivo((n) => n + 1); return;
    }
    if (f.size > MAX_FOTO) {
      setError("La imagen pesa más de 5 MB"); setArchivo(null); setClaveArchivo((n) => n + 1); return;
    }
    setError(""); setArchivo(f);
  }

  async function guardar(e) {
    e.preventDefault();
    setError("");
    const texto = descripcion.trim();
    if (texto.length < 20) return setError("La descripción debe tener al menos 20 caracteres");
    const datos = new FormData();
    datos.append("descripcion", texto);
    if (archivo) datos.append("imagen", archivo); else datos.append("imagen_ruta", elegida);
    setGuardando(true);
    const { ok, datos: r } = await pedir("/admin/nosotros", "PUT", datos);
    setGuardando(false);
    if (!ok) return setError(r.error);
    exito("El módulo Nosotros se actualizó correctamente");
    setArchivo(null); setClaveArchivo((n) => n + 1);
    cargar();
  }

  return (
    <Layout titulo="Nosotros" rol="admin">
      <form className="editor-nosotros" onSubmit={guardar}>
        <label>
          Descripción del negocio
          <textarea rows="6" maxLength={MAX_TEXTO} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} required />
          <small>{descripcion.length}/{MAX_TEXTO} caracteres</small>
        </label>

        <fieldset>
          <legend>Imagen decorativa</legend>
          <div className="galeria">
            {galeria.map((ruta) => (
              <label key={ruta} className={!archivo && elegida === ruta ? "elegida" : ""}>
                <input type="radio" name="imagen" checked={!archivo && elegida === ruta}
                       onChange={() => { setElegida(ruta); setArchivo(null); setClaveArchivo((n) => n + 1); }} />
                <img src={ruta} alt="" />
              </label>
            ))}
          </div>
          <label className="subir">
            …o sube una imagen nueva
            <input key={claveArchivo} type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={elegirArchivo} />
          </label>
        </fieldset>

        <div className="vista-nosotros">
          <h3>Así se verá para los clientes</h3>
          <div className="nosotros-contenido">
            <p className="nosotros-texto">{descripcion || "…"}</p>
            <img className="nosotros-imagen" src={vistaNueva || elegida} alt="Vista previa" />
          </div>
        </div>

        {error && <p className="msj">{error}</p>}
        <button className="boton" disabled={guardando}>{guardando ? "Guardando…" : "Guardar cambios"}</button>
      </form>
    </Layout>
  );
}
