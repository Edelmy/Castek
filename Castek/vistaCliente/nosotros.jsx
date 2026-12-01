import React, { useEffect, useState } from "react";
import Navbar from "../components/Navbar";
import { pedir } from "../api";            // MODIFICADO: para leer el texto/imagen que edita el administrador
import "../styles/nosotros.css";

function Nosotros() {
  // MODIFICADO: descripción e imagen del negocio (las edita el Administrador en Admin > Nosotros)
  const [info, setInfo] = useState(null);
  useEffect(() => {
    pedir("/nosotros").then(({ ok, datos }) => ok && setInfo(datos));
  }, []);

  return (
    <div className="contenedor">
      <Navbar />

      {/* Imagen con la palabra NOSOTROS */}
      <div className="imagen-nosotros">
      </div>

      {/* Historia */}
      <section className="seccion-historia">
        <h2>Historia que da Dulzura</h2>

        <div className="historia-local">
          {/* MODIFICADO: pequeña descripción del negocio + imagen decorativa */}
          {info && (
            <div className="nosotros-contenido">
              <p className="nosotros-texto">{info.descripcion}</p>
              <img className="nosotros-imagen" src={info.imagen} alt="Castek Sweet" />
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

export default Nosotros;
