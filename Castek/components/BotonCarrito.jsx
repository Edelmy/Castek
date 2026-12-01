import { Link } from "react-router-dom";

// MODIFICADO (NUEVO): botón flotante del carrito con contador de artículos.
// Se ve en el Menú y en Favoritos (donde se eligen los productos). Al presionarlo lleva a /pedidos
// para finalizar la compra. El número es la suma de las cantidades que hay en el carrito.
export default function BotonCarrito({ carrito = {} }) {
  const cantidad = Object.values(carrito).reduce((suma, n) => suma + n, 0);

  return (
    <Link
      className="boton-carrito"
      to="/pedidos"
      aria-label={cantidad ? `Ver carrito: ${cantidad} artículos` : "Ver carrito (vacío)"}
      title="Ir a finalizar mi pedido"
    >
      <img src="/imagenes/carrito.png" alt="" />
      {/* key={cantidad}: al cambiar el número se reinicia la animación de "rebote" */}
      {cantidad > 0 && <span key={cantidad} className="contador-carrito">{cantidad > 99 ? "99+" : cantidad}</span>}
    </Link>
  );
}
