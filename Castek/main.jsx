
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "./styles/mejoras.css";   // MODIFICADO: mejoras de diseño y movimiento (se carga al final para afinar el resto)

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
