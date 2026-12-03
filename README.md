PriceCompare

Aplicación web para comparar dos listas de precios (PDF o Word) y detectar qué productos subieron, bajaron o se mantuvieron, cuáles son nuevos y cuáles dejaron de estar.

Cargás la lista anterior y la lista actualizada, y la app extrae los productos, los empareja y te muestra los cambios de precio con su diferencia y variación porcentual.

Funcionalidades

- Carga de dos documentos en formato PDF o Word (.docx) (hasta 20 MB cada uno).
- Extracción automática de tablas y texto de cada documento.
- Detección de columnas por encabezado: código, descripción y precio.
- Emparejamiento de productos por código y, si no hay código, por similitud de nombre.
- Resultado por producto: precio anterior, precio nuevo, diferencia y variación porcentual.
- Colores según el estado: rojo (subió), verde (bajó) y azul (sin cambio).
- Etiqueta "revisar" en los productos emparejados solo por similitud de nombre.
- Buscador por código, nombre o precio, y filtro para ver solo los productos que cambiaron.
- Resumen con la cantidad de productos que suben, bajan o no cambian, y los que aparecen en una sola lista.
- Vista de detalle con el texto y las tablas extraídas de cada documento, útil para depurar.

Tecnologías

- Backend	Python, FastAPI, Uvicorn
- Extracción de documentos	PyMuPDF (fitz), pdfplumber, lectura de .docx
- Comparación	rapidfuzz (similitud de texto)
- Frontend	React, TypeScript, Vite

Estructura del proyecto

```
price-list-comparator/
├── back/
│   ├── app/
│   │   ├── extractors/
│   │   │   ├── pdf_extractor.py      # Extrae texto y tablas de PDF
│   │   │   └── word_extractor.py     # Extrae texto y tablas de Word
│   │   ├── services/
│   │   │   ├── document_service.py   # Elige el extractor según la extensión
│   │   │   └── comparison_service.py # Detecta productos y compara precios
│   │   └── main.py                   # API FastAPI
│   └── requirements.txt
└── frontend/
    └── src/
        ├── components/
        │   └── ComparisonResults.tsx # Tabla de resultados, buscador y leyenda
        ├── services/
        │   └── comparisonApi.ts      # Llamadas a la API
        ├── App.tsx
        └── App.css
```
