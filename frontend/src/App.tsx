import { useState } from "react";
import "./App.css";
import { compareDocuments } from "./services/comparisonApi";
import type {
  ComparisonResponse,
  ExtractionResult,
} from "./services/comparisonApi";
import ComparisonResults from "./components/ComparisonResults";

interface DocumentResult {
  filename: string;
  result: ExtractionResult;
}

function App() {
  const [previousFile, setPreviousFile] = useState<File | null>(null);
  const [newFile, setNewFile] = useState<File | null>(null);

  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [previousResult, setPreviousResult] =
    useState<DocumentResult | null>(null);
  const [newResult, setNewResult] = useState<DocumentResult | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const resetResults = () => {
    setComparison(null);
    setPreviousResult(null);
    setNewResult(null);
    setError("");
  };

  const handleProcess = async () => {
    if (!previousFile || !newFile) {
      setError("Tenés que seleccionar los dos documentos.");
      return;
    }

    setLoading(true);
    resetResults();

    try {
      const data = await compareDocuments(previousFile, newFile);
      setComparison(data);
      setPreviousResult({ filename: data.archivo_a, result: data.extraccion_a });
      setNewResult({ filename: data.archivo_b, result: data.extraccion_b });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Ocurrió un error al procesar los documentos."
      );
    } finally {
      setLoading(false);
    }
  };

  const renderTables = (tables: any[] = []) => {
    if (!tables.length) {
      return <p className="empty-message">No se detectaron tablas.</p>;
    }

    return tables.map((table, index) => {
      const rows = Array.isArray(table) ? table : table.rows || [];

      return (
        <div className="table-result" key={index}>
          <h4>Tabla {index + 1}</h4>

          <div className="table-scroll">
            <table>
              <tbody>
                {rows.map((row: any[], rowIndex: number) => (
                  <tr key={rowIndex}>
                    {row.map((cell: any, cellIndex: number) => (
                      <td key={cellIndex}>{cell ?? ""}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      );
    });
  };

  const renderResult = (result: DocumentResult | null, title: string) => {
    if (!result) return null;

    return (
      <section className="result-card">
        <div className="result-header">
          <div>
            <span className="result-label">DOCUMENTO PROCESADO</span>
            <h3>{title}</h3>
            <p>{result.filename}</p>
          </div>
          <span className="success-status">Correcto</span>
        </div>

        <div className="result-stats">
          <div>
            <span>Páginas</span>
            <strong>{result.result.total_pages ?? "-"}</strong>
          </div>
          <div>
            <span>Tablas detectadas</span>
            <strong>{result.result.tables?.length ?? 0}</strong>
          </div>
          <div>
            <span>Formato</span>
            <strong>{result.result.type.toUpperCase()}</strong>
          </div>
        </div>

        <div className="result-section">
          <h4>Texto extraído</h4>
          <pre className="extracted-text">
            {result.result.full_text || "No se encontró texto."}
          </pre>
        </div>

        <div className="result-section">
          <h4>Tablas extraídas</h4>
          {renderTables(result.result.tables)}
        </div>
      </section>
    );
  };

  return (
    <main className="app-container">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">PC</div>
          <span>PriceCompare</span>
        </div>
        <span className="local-badge">Sistema local</span>
      </header>

      <section className="hero">
        <span className="eyebrow">CONTROL DE PRECIOS</span>
        <h1>Compará tus listas de precios</h1>
        <p>
          Cargá dos documentos y detectá qué productos cambiaron de precio.
        </p>
      </section>

      <section className="upload-section">
        <div className="section-heading">
          <div>
            <span className="step-label">PASO 01</span>
            <h2>Cargar documentos</h2>
          </div>
          <span className="format-label">PDF y DOCX · Máximo 20 MB</span>
        </div>

        <div className="upload-grid">
          <label className="upload-card">
            <div className="upload-icon">01</div>
            <span className="file-type">LISTA ANTERIOR</span>
            <h3>Documento anterior</h3>
            <p>Seleccioná la lista de precios que querés utilizar como referencia.</p>

            <div className="file-selector">
              <span>{previousFile ? previousFile.name : "Seleccionar archivo"}</span>
              <span className="select-arrow">+</span>
            </div>

            <input
              type="file"
              accept=".pdf,.docx"
              onChange={(e) => {
                setPreviousFile(e.target.files?.[0] || null);
                resetResults();
              }}
            />
          </label>

          <label className="upload-card">
            <div className="upload-icon">02</div>
            <span className="file-type">LISTA NUEVA</span>
            <h3>Documento actualizado</h3>
            <p>Seleccioná la nueva lista para identificar sus productos y precios.</p>

            <div className="file-selector">
              <span>{newFile ? newFile.name : "Seleccionar archivo"}</span>
              <span className="select-arrow">+</span>
            </div>

            <input
              type="file"
              accept=".pdf,.docx"
              onChange={(e) => {
                setNewFile(e.target.files?.[0] || null);
                resetResults();
              }}
            />
          </label>
        </div>

        {error && <div className="error-message">{error}</div>}

        <button
          className="process-button"
          onClick={handleProcess}
          disabled={!previousFile || !newFile || loading}
        >
          {loading ? "Comparando documentos..." : "Comparar documentos"}
          {!loading && <span>→</span>}
        </button>

        <p className="security-note">
          Tus documentos se procesan localmente en tu computadora.
        </p>
      </section>

      {comparison && (
        <section className="results-section">
          <div className="section-heading">
            <div>
              <span className="step-label">PASO 02</span>
              <h2>Cambios de precio</h2>
            </div>
          </div>

          <ComparisonResults data={comparison} />
        </section>
      )}

      {(previousResult || newResult) && (
        <section className="results-section">
          <details className="extraction-details">
            <summary>Ver detalle de la extracción de cada documento</summary>
            {renderResult(previousResult, "Lista anterior")}
            {renderResult(newResult, "Lista nueva")}
          </details>
        </section>
      )}

      <footer>
        <span>PriceCompare</span>
        <span>Herramienta local de comparación de precios</span>
      </footer>
    </main>
  );
}

export default App;