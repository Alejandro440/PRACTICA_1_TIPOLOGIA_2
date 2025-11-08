"""
Script asíncrono con Playwright para recorrer las carreras listadas en 'carreras.csv'
y extraer los trabajos (publicaciones académicas) asociados a cada una.

El resultado se guarda en un archivo CSV llamado 'trabajos.csv'.

Este script representa la tercera etapa del proceso de scraping de UpCommons.
Reutiliza la misma lógica de paginación empleada en los dos scripts anteriores,
adaptada ahora a la estructura interna de las colecciones de trabajos.

Aunque Playwright permite paralelizar tareas, en esta versión se ejecuta de
forma secuencial por simplicidad. En futuras versiones se incorporará un
mecanismo multiproceso o multitarea para mejorar el rendimiento general,
similar al que se implementa en el siguiente script.
"""

import asyncio
import pandas as pd
from playwright.async_api import async_playwright
from tqdm.asyncio import tqdm_asyncio

# Archivo con la lista de carreras (generado en el paso anterior)
CSV_ENTRADA = "carreras.csv"

# Archivo de salida con las publicaciones obtenidas
CSV_SALIDA = "trabajos.csv"

# Selector CSS de la paginación (idéntico al utilizado en los scripts previos).
# Se recicla la misma lógica para detectar el número de páginas disponibles.
SELECTOR_PAGINACION = (
    "#main-content > div > ds-community-page > ds-themed-community-page > "
    "div > div > div > div > header > div > div:nth-child(2)"
)

# Selectores de los bloques de resultados y enlaces a publicaciones.
SELECTOR_RESULTADOS = "#search-content > ds-search-results"
SELECTOR_PUBLICACIONES = f"{SELECTOR_RESULTADOS} a[href^='/entities/publication/']"


async def procesar_carrera(page, nombre_centro, nombre_carrera, url_carrera):
    """
    Accede a la página de una carrera concreta, detecta el número de páginas de resultados
    y extrae los títulos y URLs de los trabajos académicos publicados.

    Parámetros:
        page: instancia de Playwright ya activa en el navegador.
        nombre_centro: nombre del centro al que pertenece la carrera.
        nombre_carrera: nombre de la carrera que se está procesando.
        url_carrera: dirección URL de la carrera.

    Retorna:
        Lista de diccionarios con los campos: centro, carrera, título y url.
    """

    registros = []
    print(f"\nCarrera: {nombre_carrera} ({nombre_centro})")
    await page.goto(url_carrera, wait_until="domcontentloaded", timeout=0)

    #Paso 1: Detección del número total de páginas
    # Se emplea nuevamente la misma estrategia de los scripts anteriores,
    # identificando la barra superior de paginación basada en Angular.
    try:
        await page.wait_for_selector(SELECTOR_PAGINACION, timeout=8000)
        page_numbers = await page.eval_on_selector_all(
            f"{SELECTOR_PAGINACION} a.page-link",
            """
            els => els
                .map(e => e.textContent.trim())
                .filter(t => /^[0-9]+$/.test(t))
                .map(Number)
            """
        )
        total_pages = max(page_numbers) if page_numbers else 1
    except Exception:
        total_pages = 1

    print(f"   Páginas detectadas: {total_pages}")

    # Paso 2: Recorrer todas las páginas de resultados
    # Cada carrera puede tener una o varias páginas de publicaciones asociadas.
    for i in range(1, total_pages + 1):
        # Construye la URL de cada página añadiendo el parámetro de paginación.
        url_page = f"{url_carrera}?coll.page={i}"
        await page.goto(url_page, wait_until="domcontentloaded", timeout=0)

        try:
            # Espera a que se cargue el bloque principal de resultados.
            await page.wait_for_selector(SELECTOR_RESULTADOS, timeout=15000)
            # Pausa breve para garantizar el renderizado de Angular.
            await page.wait_for_timeout(2500)
        except Exception:
            print(f"No se encontró el bloque de resultados en página {i}")
            continue

        # Localiza los enlaces de publicaciones dentro del bloque.
        enlaces = page.locator(SELECTOR_PUBLICACIONES)
        count = await enlaces.count()

        if count == 0:
            print(f"  Sin publicaciones visibles en página {i}")
            continue

        print(f" {count} publicaciones encontradas en página {i}")

        # Recorre todas las publicaciones encontradas y guarda los datos.
        for j in range(count):
            href = await enlaces.nth(j).get_attribute("href")
            texto = (await enlaces.nth(j).text_content() or "").strip()
            if href and texto:
                # Completa el enlace en caso de ser relativo.
                full = href if href.startswith("http") else f"https://upcommons.upc.edu{href}"
                registros.append({
                    "centro": nombre_centro,
                    "carrera": nombre_carrera,
                    "titulo": texto,
                    "url": full
                })

    return registros


async def main():
    """
    Función principal.
    Carga la lista de carreras desde el archivo CSV de entrada,
    recorre cada una y extrae las publicaciones académicas asociadas.
    """

    # Carga la lista de carreras con sus respectivas URLs.
    carreras = pd.read_csv(CSV_ENTRADA)
    resultados = []

    # Inicializa el entorno de Playwright y abre una sesión del navegador Chromium.
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=50)
        page = await browser.new_page()

        # Itera sobre cada carrera mostrando el progreso con tqdm.
        for _, row in tqdm_asyncio(carreras.iterrows(), total=len(carreras), desc="Procesando carreras"):
            centro = str(row.get("centro", ""))
            nombre = str(row.get("nombre", ""))
            url = str(row.get("url", ""))
            try:
                registros = await procesar_carrera(page, centro, nombre, url)
                resultados.extend(registros)
            except Exception as e:
                print(f"   Error en carrera {nombre}: {e}")

        # Cierra el navegador al finalizar.
        await browser.close()

    # Convierte los resultados a un DataFrame y los exporta a un archivo CSV.
    df = pd.DataFrame(resultados)
    df.to_csv(CSV_SALIDA, index=False)
    print(f"\nGuardadas {len(df)} publicaciones en {CSV_SALIDA}")


if __name__ == "__main__":
    asyncio.run(main())
