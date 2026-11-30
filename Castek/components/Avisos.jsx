import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import "../styles/avisos.css";

// Sistema de mensajes de toda la aplicación:
//   - Avisos emergentes (toasts): exito("Guardado"), error("..."), advertencia("..."), info("...")
//   - Ventana de confirmación con diseño (reemplaza a window.confirm):
//       if (await confirmar({ titulo: "¿Cancelar?", mensaje: "...", peligro: true })) { ... }
// Se usa en cualquier pantalla con:  const { exito, confirmar } = useAvisos();

const Contexto = createContext(null);
const ICONOS = { exito: "✓", error: "✕", advertencia: "!", info: "i" };
const DURACION = { exito: 3500, info: 4000, advertencia: 6000, error: 6000 }; // milisegundos

export function AvisosProvider({ children }) {
  const [avisos, setAvisos] = useState([]);
  const [dialogo, setDialogo] = useState(null);
  const contador = useRef(0);

  const quitar = useCallback((id) => setAvisos((a) => a.filter((x) => x.id !== id)), []);

  const avisar = useCallback((tipo, texto) => {
    if (!texto) return;
    const id = ++contador.current;
    setAvisos((a) => [...a.slice(-3), { id, tipo, texto }]);   // máximo 4 a la vez
    setTimeout(() => quitar(id), DURACION[tipo]);
  }, [quitar]);

  // Devuelve una promesa: true si el usuario aceptó, false si canceló
  const confirmar = useCallback(
    (opciones) => new Promise((resolver) => setDialogo({ ...opciones, resolver })),
    []
  );

  const cerrarDialogo = useCallback((respuesta) => {
    setDialogo((actual) => { actual?.resolver(respuesta); return null; });
  }, []);

  // Con Escape se cierra la ventana (cuenta como "cancelar")
  useEffect(() => {
    if (!dialogo) return;
    const tecla = (e) => e.key === "Escape" && cerrarDialogo(false);
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [dialogo, cerrarDialogo]);

  const valor = useMemo(() => ({
    exito: (t) => avisar("exito", t),
    error: (t) => avisar("error", t),
    advertencia: (t) => avisar("advertencia", t),
    info: (t) => avisar("info", t),
    confirmar,
  }), [avisar, confirmar]);

  return (
    <Contexto.Provider value={valor}>
      {children}

      <div className="avisos-pila" aria-live="polite">
        {avisos.map((a) => (
          <div key={a.id} className={`aviso-toast ${a.tipo}`} role={a.tipo === "error" ? "alert" : "status"}>
            <span className="aviso-icono-mini">{ICONOS[a.tipo]}</span>
            <p>{a.texto}</p>
            <button onClick={() => quitar(a.id)} aria-label="Cerrar">✕</button>
          </div>
        ))}
      </div>

      {dialogo && (
        <div className="aviso-fondo" onMouseDown={(e) => e.target === e.currentTarget && cerrarDialogo(false)}>
          <div className="aviso-dialogo" role="alertdialog" aria-modal="true" aria-labelledby="aviso-titulo">
            <div className={`aviso-icono ${dialogo.peligro ? "peligro" : ""}`}>{dialogo.peligro ? "!" : "?"}</div>
            <h2 id="aviso-titulo">{dialogo.titulo}</h2>
            {dialogo.mensaje && <p>{dialogo.mensaje}</p>}
            <div className="aviso-botones">
              <button className="aviso-btn secundario" onClick={() => cerrarDialogo(false)}>
                {dialogo.cancelar ?? "Cancelar"}
              </button>
              <button autoFocus className={`aviso-btn ${dialogo.peligro ? "peligro" : ""}`} onClick={() => cerrarDialogo(true)}>
                {dialogo.confirmar ?? "Aceptar"}
              </button>
            </div>
          </div>
        </div>
      )}
    </Contexto.Provider>
  );
}

export const useAvisos = () => useContext(Contexto);
