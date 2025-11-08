PRACTICA 1 — Tipologia i cicle de vida de les dades

Scraping con Python y Playwright para recopilar, desde UPCommons (UPC), la relación de centros → titulaciones → trabajos y los metadatos de cada publicación (título, autores, fecha, tipo, palabras clave, resumen, enlace al PDF).

La parte más delicada ha sido la paginación: UPCommons utiliza componentes Angular con varios bloques de navegación. En todos los scripts se reutiliza un selector de paginación estable y se parametriza el número de página por querystring.

------------------------------------------------------------

Pipeline

1) Centros  
   Recorre la página de comunidades y extrae nombre y URL de cada centro.  
   Salida: centros.csv

2) Carreras  
   Entra en cada centro y lista sus titulaciones/colecciones.  
   Salida: carreras.csv

3) Trabajos  
   Para cada titulación, enumera las publicaciones (URL y título).  
   Salida: trabajos.csv

4) Detalle de trabajos  
   Visita cada publicación y extrae metadatos (autores, fecha, tipo, materias/keywords, resumen y enlace al PDF).  
   Salida: trabajos_detalle.csv  
   Errores: trabajos_fallidos.csv

Nota: En el último script se usa concurrencia asíncrona controlada. El multiproceso real se deja como mejora posterior.

------------------------------------------------------------

Estructura (propuesta simple)

.
├── scraper_centros.py
├── scraper_carreras.py
├── scraper_trabajos.py
├── scraper_trabajos_detalle.py
├── centros.csv
├── carreras.csv
├── trabajos.csv
├── trabajos_detalle.csv
└── trabajos_fallidos.csv

------------------------------------------------------------

Requisitos

- Python 3.10+
- Dependencias:
  pip install playwright pandas tqdm
  playwright install

Se usa Chromium en modo no headless por claridad durante el desarrollo. Puede cambiarse a headless=True.

------------------------------------------------------------

Ejecución

Ejecutar en orden; cada fase consume la salida de la anterior:

python scraper_centros.py
python scraper_carreras.py
python scraper_trabajos.py
python scraper_trabajos_detalle.py

Los scripts muestran barras de progreso (tqdm) y algunas impresiones controladas para verificar que la extracción es correcta.

------------------------------------------------------------

Notas técnicas

- Paginación: se detecta leyendo los botones numéricos del bloque superior y construyendo las URLs con parámetros (?cmscm.page=…, ?cmcl.page=…, ?coll.page=…). Esta lógica se recicla entre scripts para evitar errores con paginaciones similares que no corresponden al listado objetivo.
- Selectores: se priorizan selectores generales para resistir cambios menores en la capa Angular.
- Robustez: si una publicación no tiene un campo, el script no se bloquea; registra None y continúa.
- Registro de errores: las URLs problemáticas se guardan en trabajos_fallidos.csv para reintentos posteriores.

------------------------------------------------------------

Autores

Eduardo López  
Alejandro Alonso

