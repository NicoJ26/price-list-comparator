import { useMemo, useState } from "react";
import type { Coincidencia, ComparisonResponse } from "../services/comparisonApi";

const fmt = (n: number | null | undefined) =>
  n == null
    ? "—"
    : n.toLocaleString("es-AR", {
        style: "currency",
        currency: "ARS",
      });

// Minúsculas y sin tildes, para que "cafe" encuentre "Café"
const normalizar = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();

const soloDigitos = (s: string) => s.replace(/\D/g, "");
const esNumerico = (s: string) => /^[\d.,$]+$/.test(s);

function coincideBusqueda(c: Coincidencia, tokens: string[]): boolean {
  if (!tokens.length) return true;

  const texto = normalizar(
    `${c.codigo ?? ""} ${c.descripcion_a} ${c.descripcion_b}`
  );
  // "1250.50" -> "125050" (precio anterior y nuevo)
  const precios = [c.precio_a, c.precio_b].map((p) => soloDigitos(p.toFixed(2)));

  // Todas las palabras escritas tienen que coincidir
  return tokens.every((token) => {
    if (texto.includes(token)) return true;
    if (esNumerico(token)) {
      const digitos = soloDigitos(token);
      return digitos.length > 0 && precios.some((p) => p.includes(digitos));
    }
    return false;
  });
}

export default function ComparisonResults({ data }: { data: ComparisonResponse }) {
  const [soloCambios, setSoloCambios] = useState(true);
  const [busqueda, setBusqueda] = useState("");
  const { resumen } = data;

  const base = soloCambios ? data.cambios : data.coincidencias;

  const filas = useMemo(() => {
    const tokens = normalizar(busqueda).split(/\s+/).filter(Boolean);
    return base.filter((c) => coincideBusqueda(c, tokens));
  }, [base, busqueda]);

  return (
    <section className="cmp">
      {data.advertencias.map((a) => (
        <p key={a} className="cmp-warning">⚠ {a}</p>
      ))}

      <div className="cmp-summary">
        <div><strong>{resumen.con_cambio_de_precio}</strong> con cambio</div>
        <div className="up"><strong>{resumen.suben}</strong> suben</div>
        <div className="down"><strong>{resumen.bajan}</strong> bajan</div>
        <div><strong>{resumen.sin_cambio}</strong> sin cambio</div>
        <div><strong>{resumen.solo_en_a}</strong> solo en anterior</div>
        <div><strong>{resumen.solo_en_b}</strong> solo en nueva</div>
      </div>

      <div className="cmp-toolbar">
        <div className="cmp-search">
          <input
            type="text"
            value={busqueda}
            onChange={(e) => setBusqueda(e.target.value)}
            placeholder="Buscar por código, nombre o precio..."
            aria-label="Buscar en los resultados"
          />
          {busqueda && (
            <button
              type="button"
              className="cmp-search-clear"
              onClick={() => setBusqueda("")}
              aria-label="Limpiar búsqueda"
            >
              ✕
            </button>
          )}
        </div>

        <label className="cmp-toggle">
          <input
            type="checkbox"
            checked={soloCambios}
            onChange={(e) => setSoloCambios(e.target.checked)}
          />
          Mostrar solo los que cambiaron de precio
        </label>
      </div>

      <p className="cmp-count">
        Mostrando {filas.length} de {base.length} productos
      </p>

      <div className="table-scroll">
        <table className="cmp-table">
          <thead>
            <tr>
              <th>Código</th>
              <th>Producto</th>
              <th>Precio anterior</th>
              <th>Precio nuevo</th>
              <th>Diferencia</th>
              <th>Variación</th>
            </tr>
          </thead>
          <tbody>
            {filas.map((c, i) => (
              <tr key={`${c.codigo}-${i}`} className={`row-${c.estado}`}>
                <td>{c.codigo ?? "—"}</td>
                <td>
                  {c.descripcion_b || c.descripcion_a}
                  {c.revisar && (
                    <span
                      className="badge"
                      title={`Emparejado por similitud (${c.similitud}%)`}
                    >
                      revisar
                    </span>
                  )}
                </td>
                <td>{fmt(c.precio_a)}</td>
                <td>{fmt(c.precio_b)}</td>
                <td>
                  {c.estado === "subio" ? "▲ " : c.estado === "bajo" ? "▼ " : ""}
                  {fmt(c.diferencia)}
                </td>
                <td>{c.variacion_pct !== null ? `${c.variacion_pct}%` : "—"}</td>
              </tr>
            ))}
            {filas.length === 0 && (
              <tr>
                <td colSpan={6}>
                  {busqueda
                    ? `No hay resultados para "${busqueda}".`
                    : "No hay ítems para mostrar."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}