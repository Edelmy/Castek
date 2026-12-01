import { useState } from "react";
import { pedir } from "../api";
import { useAvisos } from "../components/Avisos";
import BotonSalir from "../components/BotonSalir";
import "../styles/registro.css"; // el diseño de la tarjeta (el mismo que usa Login)
import "../styles/login.css";

// NUEVO: pantalla que se muestra cuando el administrador restableció la contraseña de la cuenta.
// Mientras no se cambie, el servidor no deja usar nada más (ver exigir_cambio_password en app.py).
// "alTerminar" lo manda App.jsx: quita la marca de "debe cambiar" y lleva a la persona a su pantalla.
export default function CambiarPassword({ alTerminar }) {
  const [password, setPassword] = useState("");
  const [repetir, setRepetir] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const { exito } = useAvisos();

  async function guardar(e) {
    e.preventDefault();
    setError("");
    if (password.length < 6) return setError("La contraseña debe tener al menos 6 caracteres");
    if (password !== repetir) return setError("Las contraseñas no coinciden");
    setEnviando(true);
    const { ok, datos } = await pedir("/cambiar-password", "POST", { password, repetir });
    setEnviando(false);
    if (!ok) return setError(datos.error);
    exito("Contraseña actualizada correctamente");
    alTerminar();
  }

  return (
    <>
      <header className="barra-cafe" />
      <nav className="barra-menu">
        <span className="logo">Castek<i>Sweet♡</i></span>
      </nav>

      <main className="registro login">
        <form className="perfil" onSubmit={guardar}>
          <svg viewBox="0 0 24 24">
            <circle cx="12" cy="12" r="12" fill="#A65E43" />
            <circle cx="12" cy="9" r="3.5" fill="white" />
            <path d="M6 19c0-3.5 2.7-5.5 6-5.5s6 2 6 5.5z" fill="white" />
          </svg>

          <h3>Crea tu nueva contraseña</h3>
          <p>El administrador restableció tu contraseña. Para continuar, elige una nueva que solo tú conozcas.</p>

          <label>
            🤎Nueva contraseña:
            <input type="password" minLength="6" value={password} onChange={(e) => setPassword(e.target.value)}
                   autoComplete="new-password" autoFocus required />
          </label>

          <label>
            🤎Repite la contraseña:
            <input type="password" minLength="6" value={repetir} onChange={(e) => setRepetir(e.target.value)}
                   autoComplete="new-password" required />
          </label>

          <button className="boton" type="submit" disabled={enviando}>Guardar contraseña</button>
          {error && <p className="error">{error}</p>}
          <BotonSalir>Cerrar sesión</BotonSalir>
        </form>
      </main>
    </>
  );
}
