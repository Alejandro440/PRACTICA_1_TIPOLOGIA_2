"""
Script asíncrono con Playwright para recorrer los centros listados en 'centros.csv'
y extraer, desde cada uno, las carreras asociadas (grados, másteres, etc.).

El resultado se guarda en un archivo CSV llamado 'carreras.csv'.

Este script continúa la tarea del script anterior. Se reutiliza la misma lógica
de detección de paginación, adaptada ahora al contexto de las páginas de cada centro.
El principal reto es identificar correctamente el bloque donde se listan las carreras,
ya que la estructura varía entre centros y depende del renderizado dinámico de Angular.
"""

import asyncio
import pandas as pd
from playwright.async_api import async_playwright
from tqdm.asyncio import tqdm_asyncio

# Archivo con la lista de centros (generado por el script anterior)
CSV_ENTRADA = "centros.csv"

# Archivo de salida con la lista de carreras obtenidas
CSV_SALIDA = "carreras.csv"

# Selector CSS del bloque de paginación (idéntico al utilizado en el script de centros).
# Se reutiliza la misma lógica para determinar cuántas páginas existen.
SELECTOR_PAGINACION = (
    "#main-content > div > ds-community-page > ds-themed-community-page > "
    "div > div > div > div > header > div > div:nth-child(2)"
)

# Selector del bloque general que contiene los listados de carreras.
SELECTOR_BLOQUE = "#p-cmcl"

# Selector que identifica los enlaces de carreras o colecciones dentro del bloque.
SELECTOR_TODOS = "#p-cmcl a[href^='/communities/'], #p-cmcl a[href^='/collections/']"


async def procesar_centro(page, nombre_centro, url_centro):
    """
    Accede a la página de un centro concreto, detecta si hay varias páginas de resultados,
    y extrae los nombres y enlaces de todas las carreras asociadas.

    Parámetros:
        page: instancia de Playwright ya abierta en el navegador.
        nombre_centro: nombre del centro que se está procesando.
        url_centro: dirección URL del centro.

    Retorna:
        Lista de diccionarios con los campos: centro, nombre, url.
    """

    registros = []
    print(f"\nCentro: {nombre_centro}")
    await page.goto(url_centro, wait_until="domcontentloaded", timeout=0)

    # == Paso 1: Detectar número de páginas ==
    # Se recicla la lógica utilizada en el script de centros.
    # Se localiza el bloque de paginación y se obtienen los números de página disponibles.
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
        # Si no existe paginación visible, se asume que solo hay una página.
        total_pages = 1

    print(f"Páginas detectadas: {total_pages}")

    # -- Paso 2: Recorrer todas las páginas del bloque general ---
    for i in range(1, total_pages + 1):
        # Construye la URL de la página correspondiente, incluyendo el número de página.
        url_page = f"{url_centro}?cmcl.page={i}"
        await page.goto(url_page, wait_until="domcontentloaded", timeout=0)

        try:
            # Espera a que el bloque principal se haya cargado completamente.
            await page.wait_for_selector(SELECTOR_BLOQUE, timeout=15000)
            # Pausa breve para asegurar el renderizado completo del contenido Angular.
            await page.wait_for_timeout(2500)
        except Exception:
            print(f"   No se encontró el bloque general en página {i}")
            continue

        # Localiza todos los enlaces dentro del bloque especificado.
        enlaces = page.locator(SELECTOR_TODOS)
        count = await enlaces.count()

        if count == 0:
            print(f"   Sin enlaces visibles en página {i}")
            continue

        print(f"   {count} enlaces encontrados en página {i}")

        # Recorre los enlaces encontrados y guarda su texto y URL.
        for j in range(count):
            href = await enlaces.nth(j).get_attribute("href")
            texto = (await enlaces.nth(j).text_content() or "").strip()
            if href and texto:
                # Completa la URL en caso de ser relativa.
                full = href if href.startswith("http") else f"https://upcommons.upc.edu{href}"
                registros.append({
                    "centro": nombre_centro,
                    "nombre": texto,
                    "url": full
                })

    return registros


async def main():
    """
    Función principal del script.
    Carga la lista de centros desde el archivo CSV de entrada,
    recorre cada uno y extrae sus carreras asociadas.
    """

    # Carga el archivo con la lista de centros .
    centros = pd.read_csv(CSV_ENTRADA)
    resultados = []

    # Inicia el entorno de Playwright y lanza un navegador Chromium (todavía no usamos multiproceso).
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=50)
        page = await browser.new_page()

        # Itera por cada centro en el CSV mostrando una barra de progreso tqdm como en el script anterior.
        for _, row in tqdm_asyncio(centros.iterrows(), total=len(centros), desc="Procesando centros"):
            nombre = str(row["nombre"])
            url = str(row["url"])
            try:
                registros = await procesar_centro(page, nombre, url)
                resultados.extend(registros)
            except Exception as e:
                print(f"   Error en centro {nombre}: {e}")

        # Cierra el navegador al finalizar.
        await browser.close()

    # Convierte los resultados a un DataFrame y los exporta al nuevo CSV.
    df = pd.DataFrame(resultados)
    df.to_csv(CSV_SALIDA, index=False)
    print(f"\nGuardadas {len(df)} carreras en {CSV_SALIDA}")


if __name__ == "__main__":
    asyncio.run(main())
