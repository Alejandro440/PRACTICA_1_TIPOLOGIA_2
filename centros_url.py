"""
Script asíncrono con Playwright para extraer los nombres y URLs
de los centros o carreras desde UpCommons (UPC).

El resultado se guarda en un archivo CSV llamado 'centros.csv'.

Este script automatiza la navegación web utilizando
selectores CSS y Playwright. La parte más compleja del desarrollo
ha sido identificar correctamente la paginación del sitio, ya que la
plataforma UpCommons utiliza una estructura interna de componentes
Angular y varios bloques de navegación. Por ello, se definió un
selector preciso que apunta únicamente al bloque superior de
paginación, que es donde está la información objetivo.
"""

import asyncio
import pandas as pd
from playwright.async_api import async_playwright
from tqdm.asyncio import tqdm_asyncio

# URL base de la página de búsqueda de comunidades en UpCommons.
BASE_URL = "https://upcommons.upc.edu/communities/d1253b23-2497-41b9-8b29-d76f66a2a997/search"

# Selector CSS del bloque superior donde se encuentra la paginación.
SELECTOR_PAGINACION = (
    "#main-content > div > ds-community-page > ds-themed-community-page > "
    "div > div > div > div > header > div > div:nth-child(2)"
)

# Selector CSS de los enlaces a los centros dentro del listado principal.
SELECTOR_CARRERAS = '#p-cmscm > ul a[href^="/communities/"]'


async def main():
    """
    Función principal.
    Abre el navegador, recorre las páginas de resultados y guarda los nombres
    y URLs de los centros en un archivo CSV.
    """

    # Inicia el entorno de Playwright, responsable de controlar el navegador.
    async with async_playwright() as p:
        # Lanza una instancia del navegador Chromium.
        # headless=False permite observar el proceso. Si se desea oculto, usar headless=True.
        browser = await p.chromium.launch(headless=False)
        # Crea una nueva pestaña.
        page = await browser.new_page()

        print(f"Cargando {BASE_URL}")
        # Carga la página principal y espera a que termine la actividad de red.
        await page.goto(BASE_URL, wait_until="networkidle", timeout=0)

        # Paso 1: Detectar el número total de páginas ===
        # Esta etapa fue la más delicada del desarrollo, ya que el sitio tiene varios bloques
        # de paginación y no todos corresponden a la lista de interés.
        # Se espera a que el bloque de paginación correcto esté presente.
        await page.wait_for_selector(SELECTOR_PAGINACION, timeout=10000)

        # Ejecuta un pequeño script JavaScript en la página para identificar
        # los números de página disponibles.
        # Se filtran los elementos no numéricos como "Siguiente" o "Anterior".
        # (aprender a insertar este código ha sido un infierno)
        page_numbers = await page.eval_on_selector_all(
            f"{SELECTOR_PAGINACION} a.page-link",
            """
            els => els
                .map(e => e.textContent.trim())          // Obtiene el texto de cada enlace
                .filter(t => /^[0-9]+$/.test(t))         // Conserva solo los valores numéricos
                .map(Number)                             // Convierte los textos en números
            """
        )

        # Si se detectan números, se toma el mayor (última página).
        # Si no hay paginación visible, se asume que solo existe una página.
        total_pages = max(page_numbers) if page_numbers else 1
        print(f"Total detectadas: {total_pages}")

        # Paso 2: Recorrer todas las páginas y extraer datos ===
        # En este bloque se recorren secuencialmente todas las páginas detectadas
        # y se recopilan los nombres y URLs de cada centro.
        registros = []

        # tqdm_asyncio muestra una barra de progreso en consola durante el bucle para no desesperarse.
        for i in tqdm_asyncio(range(1, total_pages + 1), desc="paginas"):
            # Construye la URL correspondiente a cada página añadiendo el número como parámetro.
            url = f"{BASE_URL}?cmscm.page={i}"
            await page.goto(url, wait_until="networkidle", timeout=0)

            # Espera a que se carguen los enlaces de carreras.
            await page.wait_for_selector(SELECTOR_CARRERAS, timeout=10000)
            carreras = page.locator(SELECTOR_CARRERAS)
            count = await carreras.count()  # Número de enlaces encontrados.

            # Itera sobre todos los enlaces y extrae el texto y la dirección.
            for j in range(count):
                href = await carreras.nth(j).get_attribute("href")
                texto = (await carreras.nth(j).text_content() or "").strip()

                # Solo se guardan los registros válidos (con texto y enlace presentes).
                if href and texto:
                    # como el enlace es relativo, se completa con el dominio principal (si es necesario).
                    full = href if href.startswith("http") else f"https://upcommons.upc.edu{href}"
                    registros.append({"nombre": texto, "url": full})

        # === Paso 3: Guardar los resultados en un archivo CSV ===
        # Convierte la lista de diccionarios en una tabla con pandas.
        df = pd.DataFrame(registros)
        # Exporta la tabla al archivo centros.csv sin incluir índices.
        df.to_csv("centros.csv", index=False)
        print(f"\nGuardado {len(df)} entradas en centros.csv")

        # Cierra el navegador al finalizar.
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
