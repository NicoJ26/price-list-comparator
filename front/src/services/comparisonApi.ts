export type EstadoPrecio = "subio" | "bajo" | "igual";

export interface ExtractionResult {
  type: string;
  full_text: string;
  total_pages?: number;
  pages?: { page: number; text: string }[];
  tables?: any[];
  paragraphs?: string[];
}

export interface Coincidencia {
  codigo: string | null;
  descripcion_a: string;
  descripcion_b: string;
  precio_a: number;
  precio_b: number;
  diferencia: number;
  variacion_pct: number | null;
  estado: EstadoPrecio;
  emparejado_por: "codigo" | "descripcion";
  similitud: number;
  revisar: boolean;
}

export interface ItemSuelto {
  codigo: string | null;
  descripcion: string;
  precio: number;
}

export interface ComparisonResponse {
  archivo_a: string;
  archivo_b: string;
  extraccion_a: ExtractionResult;
  extraccion_b: ExtractionResult;
  resumen: {
    total_a: number;
    total_b: number;
    coincidencias: number;
    con_cambio_de_precio: number;
    suben: number;
    bajan: number;
    sin_cambio: number;
    solo_en_a: number;
    solo_en_b: number;
  };
  cambios: Coincidencia[];
  coincidencias: Coincidencia[];
  solo_en_a: ItemSuelto[];
  solo_en_b: ItemSuelto[];
  advertencias: string[];
}

const API_URL = (
  import.meta.env.VITE_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

export async function compareDocuments(
  fileA: File,
  fileB: File
): Promise<ComparisonResponse> {
  const form = new FormData();
  form.append("file_a", fileA);
  form.append("file_b", fileB);

  const res = await fetch(`${API_URL}/api/compare`, {
    method: "POST",
    body: form,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(err?.detail ?? "No se pudo comparar los documentos.");
  }

  return res.json();
}