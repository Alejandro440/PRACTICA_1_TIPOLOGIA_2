"""
Script asíncrono con Playwright para extraer información detallada
de cada trabajo académico listado en 'trabajos.csv'.

El script accede a cada URL individual de publicación y obtiene campos
como título, autores, fecha, tipo de trabajo, titulación, palabras clave,
resumen y enlace al PDF.

Los datos se guardan en 'trabajos_detalle.csv' y los errores en
'trabajos_fallidos.csv'.

Este es el cuarto nivel del scraping de UpCommons.
Usa concurrencia controlada mediante asyncio para procesar varios trabajos
en paralelo. La ejecución multiproceso completa se deja como mejora futura.

Los mensajes impresos por consola se usan únicamente para verificar
que la extracción está funcionando correctamente.
"""

import asyncio
import pandas as pd
from playwright.async_api import async_playwright
from tqdm.asyncio import tqdm_asyncio
import re

CSV_ENTRADA = "trabajos.csv"
CSV_SALIDA = "trabajos_detalle.csv"
CSV_ERRORES = "trabajos_fallidos.csv"
BASE_URL = "https://upcommons.upc.edu"

CONCURRENCIA_TOTAL = 6
TIMEOUT = 60000
PAUSA_RENDER = 1000
PRINT_EVERY = 50

SEL_BLOQUE = "#main-content ds-publication"
SEL_TITULO = "#main-content ds-item-page-title-field h1 span"
SEL_PDF = "#main-content ds-file-download-link a[href$='.pdf']"
SEL_AUTORES = "#main-content div.autoria ds-metadata-representation-list a"
SEL_META = "#main-content div.autoria ds-generic-item-page-field"
SEL_ABSTRACT = "#main-content div.descripcio ds-item-page-truncatable-field:nth-child(2) p"
SEL_KEYWORDS_BLOCK = "#main-content div.descripcio ds-generic-item-page-field"
SEL_H2 = "#main-content h2"

CAMPOS = {
    "fecha": ["data", "fecha", "publication"],
    "work_type": ["tipus", "tipo", "document"],
    "degree": ["titulació", "titulacion", "degree"],
    "keywords": ["paraules", "palabras", "keywords", "matèries", "materias", "subjects"],
}


async def extraer_datos(page, row, errores):
    """
    Extrae todos los datos relevantes de una publicación individual.
    Se accede a la URL, se espera el renderizado completo y se extraen
    los diferentes campos según los selectores definidos.

    page: instancia Playwright activa.
    row: fila del CSV de entrada con centro, carrera, título y URL.
    errores: lista donde se registran las URL con fallos.
    """
    url_item = row["url"]
    centro = row.get("centro", "")
    carrera = row.get("carrera", "")
    titulo_lista = row.get("titulo", "")

    # Se inicializa el diccionario con todos los campos esperados.
    # Algunos valores se completarán más adelante si se encuentran.
    datos = {
        "centro": centro,
        "degree": carrera,
        "title": titulo_lista,
        "item_id": None,
        "authors": [],
        "fecha": None,
        "work_type": None,
        "keywords": [],
        "abstract": None,
        "url_item": url_item,
        "url_pdf": None,
    }

    # 1. Intentar cargar la página del trabajo.
    # Se espera al bloque principal que contiene toda la información.
    try:
        await page.goto(url_item, timeout=TIMEOUT)
        await page.wait_for_selector(SEL_BLOQUE, timeout=TIMEOUT)
        await page.wait_for_timeout(PAUSA_RENDER)  # da tiempo al renderizado Angular
    except Exception as e:
        # Si la página no carga correctamente, se registra el error
        errores.append({"url": url_item, "centro": centro, "carrera": carrera, "motivo": f"load: {e}"})
        return datos

    try:
        # 2. Extraer identificador único UPC del trabajo.
        # Se obtiene directamente de la URL (porción final tras /publication/).
        m = re.search(r"/entities/publication/([a-z0-9-]+)", url_item)
        if m:
            datos["item_id"] = f"upc-{m.group(1)}"

        # 3. Extraer título completo del trabajo.
        # En la mayoría de los casos está dentro de <h1><span>.
        t = await page.text_content(SEL_TITULO)
        if t:
            datos["title"] = t.strip()

        # 4. Localizar el enlace al PDF.
        # No todos los registros lo tienen. El enlace está dentro del bloque
        # de descargas de la columna derecha. Se busca cualquier enlace con
        # “/bitstreams/.../download”.
        try:
            pdf_block = await page.query_selector(
                "#main-content div.col-xs-12.col-md-4 ds-item-page-file-section"
            )
            if pdf_block:
                links = await pdf_block.query_selector_all("a")
                for link in links:
                    href = await link.get_attribute("href")
                    if href and "/bitstreams/" in href and href.endswith("/download"):
                        datos["url_pdf"] = href if href.startswith("http") else f"{BASE_URL}{href}"
                        break
        except Exception as e:
            print(f"Error buscando PDF en {url_item}: {e}")

        # 5. Extraer autores.
        # Se buscan todos los enlaces dentro del bloque de autoría, ya que cada autor
        # suele ser un <a> con su nombre.
        try:
            autores = await page.eval_on_selector_all(
                "#main-content div.autoria a",
                "els => els.map(e => e.textContent.trim()).filter(t => t.length > 0)"
            )
            if autores:
                datos["authors"] = autores
        except Exception as e:
            print(f"Error extrayendo autores en {url_item}: {e}")

        # 6. Extraer metadatos generales: fecha y titulación.
        # Cada campo se encuentra en un bloque ds-generic-item-page-field.
        # Se hace una búsqueda por palabras clave multilingües.
        meta_fields = await page.query_selector_all(SEL_META)
        for campo in meta_fields:
            texto = (await campo.text_content() or "").lower().strip()
            if not texto:
                continue

            # Fecha de publicación
            if any(p in texto for p in CAMPOS["fecha"]):
                match = re.search(r"\d{4}", texto)
                datos["fecha"] = match.group(0) if match else texto.split(":")[-1].strip()

            # Titulación (nombre de la carrera)
            elif any(p in texto for p in CAMPOS["degree"]):
                datos["degree"] = texto.split(":")[-1].strip()

        # 7. Extraer palabras clave (keywords o materias).
        # Se analizan todos los bloques de descripción que contengan términos
        # como "palabras clave", "paraules", "matèries" o "subjects".
        kw_fields = await page.query_selector_all(SEL_KEYWORDS_BLOCK)
        for f in kw_fields:
            txt = (await f.text_content() or "").lower()
            if any(k in txt for k in CAMPOS["keywords"]):
                kws = await f.eval_on_selector_all("a", "els => els.map(e => e.textContent.trim())")
                datos["keywords"].extend(kws)
        # Se eliminan duplicados manteniendo el orden.
        datos["keywords"] = list(dict.fromkeys(datos["keywords"]))

        # 8. Extraer el resumen o abstract.
        # Algunos trabajos no lo incluyen, por lo que se hace de forma opcional
        # sin bloquear el proceso si el selector no aparece.
        try:
            abs_el = await page.query_selector("#main-content div.descripcio p")
            if abs_el:
                abs_text = await abs_el.text_content()
                if abs_text:
                    datos["abstract"] = abs_text.strip()
        except Exception as e:
            print(f"Error extrayendo abstract en {url_item}: {e}")

        # 9. Extraer tipo de documento (por ejemplo, "Trabajo final de grado").
        # Este campo suele encontrarse debajo de un encabezado <h2> cuyo texto
        # contiene las palabras "tipo", "tipus" o "document".
        h2_elems = await page.query_selector_all(SEL_H2)
        for h in h2_elems:
            h_text = (await h.text_content() or "").lower()
            if any(word in h_text for word in CAMPOS["work_type"]):
                sibling = await h.evaluate_handle(
                    "(el) => el.nextElementSibling && el.nextElementSibling.textContent"
                )
                if sibling:
                    valor = (await sibling.json_value() or "").strip()
                    # Si aparece entre paréntesis, se extrae solo el contenido interior.
                    if "(" in valor and ")" in valor:
                        valor = re.search(r"\((.*?)\)", valor).group(1)
                    datos["work_type"] = valor
                    break

    except Exception as e:
        # Si ocurre cualquier error en la fase de extracción, se registra.
        errores.append({"url": url_item, "centro": centro, "carrera": carrera, "motivo": f"extract: {e}"})
        print(f"Error general en {url_item}: {e}")

    return datos


def imprimir_muestra(datos, indice):
    """
    Imprime una muestra de los datos extraídos para comprobar visualmente
    que el proceso funciona correctamente y los campos contienen información válida.
    """
    print("\n------------------- MUESTRA DE DATOS -------------------")
    print(f"Nº: {indice}")
    print(f"Centro: {datos['centro']}")
    print(f"Carrera: {datos['degree']}")
    print(f"Título: {datos['title']}")
    print(f"Autores: {', '.join(datos['authors']) if datos['authors'] else 'N/D'}")
    print(f"Fecha: {datos['fecha']}")
    print(f"Tipo: {datos['work_type']}")
    print(f"Keywords: {', '.join(datos['keywords']) if datos['keywords'] else 'N/D'}")
    resumen = (
        datos['abstract'][:200] + ("..." if len(datos['abstract']) > 200 else "")
        if datos['abstract'] else "N/D"
    )
    print(f"Abstract: {resumen}")
    print(f"PDF: {datos['url_pdf']}")
    print(f"URL: {datos['url_item']}")
    print("--------------------------------------------------------\n")


async def worker(name, browser, queue, resultados, errores, sem, pbar):
    """
    Cada tarea concurrente (worker) toma un trabajo de la cola, lo procesa
    con extraer_datos() y añade el resultado o el error a las listas globales.
    """
    page = await browser.new_page()
    while queue:
        row = queue.pop(0)
        async with sem:
            datos = await extraer_datos(page, row, errores)
            resultados.append(datos)
            pbar.update(1)
            idx = len(resultados)
            if idx == 1 or idx % PRINT_EVERY == 0:
                imprimir_muestra(datos, idx)
    await page.close()


async def main():
    """
    Carga la lista de trabajos desde el CSV, coordina la concurrencia
    y gestiona la extracción detallada de metadatos para cada publicación.
    """
    trabajos = pd.read_csv(CSV_ENTRADA)
    trabajos = trabajos.dropna(subset=["url"])
    queue = trabajos.to_dict("records")
    resultados, errores = [], []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=30)
        sem = asyncio.Semaphore(CONCURRENCIA_TOTAL)
        with tqdm_asyncio(total=len(queue), desc="Procesando trabajos") as pbar:
            tasks = [
                asyncio.create_task(worker(f"P{j+1}", browser, queue, resultados, errores, sem, pbar))
                for j in range(CONCURRENCIA_TOTAL)
            ]
            await asyncio.gather(*tasks)
        await browser.close()

    pd.DataFrame(resultados).to_csv(CSV_SALIDA, index=False)
    if errores:
        pd.DataFrame(errores).to_csv(CSV_ERRORES, index=False)
        print(f"\n{len(errores)} errores guardados en {CSV_ERRORES}")
    print(f"Guardados {len(resultados)} registros en {CSV_SALIDA}")


if __name__ == "__main__":
    asyncio.run(main())

