# Screener FCF por acción · SoyRGB

Webapp del screener de flujo de caja libre por acción de la serie de Cazadores del Profit en Substack.

- **Filtros** del artículo 3 (P/FCF, crecimiento de ventas y BPA a 3 años, margen neto, ROIC, capitalización), con umbrales que cambian según el régimen macro.
- **Cinco trampas** del artículo 2, medidas con los 10-K de cada empresa: recorte de capex, FCF no recurrente, capital de trabajo, recompras sin crecimiento y ciclo.
- **Checklist y veredicto**: falla 1 punto → *con cuidado*; fallan 2 o más → *siguiente candidata*.

## Cómo funciona

```
GitHub · Actions, L–V 22:40 UTC (17:40 Cancún)
  ├─ pipeline/fetch_inputs.py   Finviz Elite (export, cap > $10B) + mapa de tickers SEC + FRED
  ├─ pipeline/sec_extract.py    10-K de la SEC (XBRL companyfacts), con caché de 7 días
  ├─ pipeline/compute.py        historial de FCF y señales de las trampas
  └─ pipeline/build_data.py     régimen macro + unión → site/data.json
        ↓ GitHub Pages
https://rafargb-tech.github.io/fcf-screener/data.json
        ↓ (lo lee el navegador del lector)
soyrgb.com · herramientas · index.html
```

- **El token de Finviz solo está en el secreto `FINVIZ_AUTH`.** Los secretos no se ven aunque el repo sea público, ni en el código ni en los registros de Actions. La web solo recibe `data.json` ya calculado.
- **La web vive en soyrgb.com.** El `index.html` se sube una vez a la sección de herramientas y lee los datos de GitHub Pages, que sirve con `Access-Control-Allow-Origin: *`.
- Los datos no se commitean: cada ejecución publica una versión nueva en Pages, así el repo no crece cada día.
- Solo hay que volver a subir `site/index.html` a soyrgb.com si cambia el diseño o la lógica. Los datos se actualizan solos.

## Puesta en marcha (una vez)

1. **Secreto**: Settings → Secrets and variables → Actions → *New repository secret* → `FINVIZ_AUTH` = token de Finviz Elite.
2. **Pages**: Settings → Pages → *Source*: **GitHub Actions**.
3. **Primera ejecución**: Actions → *Actualizar datos del screener FCF* → *Run workflow* (3–5 min la primera vez).
4. Comprueba que abre `https://rafargb-tech.github.io/fcf-screener/data.json`.
5. **En soyrgb.com**: subir `site/index.html` como página independiente, p. ej. `soyrgb.com/herramientas/screener-fcf/index.html`.
   Mejor como fichero suelto que pegado dentro de una página de WordPress: así el CSS del tema no choca con el de la app.

## Si se quiere dentro de una página de WordPress (con menú y pie del sitio)

Bloque **HTML personalizado** apuntando al fichero subido:

```html
<iframe id="soyrgb-fcf" src="/herramientas/screener-fcf/?embed=1" title="Screener FCF por acción" loading="lazy"
        style="width:100%;border:0;min-height:900px;display:block"></iframe>
<script>
window.addEventListener("message", function (e) {
  if (e.origin !== location.origin) return;
  if (e.data && e.data.type === "soyrgb-fcf-height") {
    document.getElementById("soyrgb-fcf").style.height = e.data.height + "px";
  }
});
</script>
```

- El iframe ajusta su altura solo y la ficha de cada empresa se despliega bajo su fila.
- Tema fijo: `?embed=1&theme=light` o `&theme=dark`. Sin parámetro, oscuro por defecto y recuerda la elección del lector.

## Correr en local

```bash
pip install requests pandas
FINVIZ_AUTH=tu_token bash pipeline/run.sh
cd site && python3 -m http.server 8000   # http://localhost:8000 (en localhost lee el data.json local)
```

## Límites conocidos

- El FCF de las trampas es del último ejercicio fiscal (10-K), no de los últimos 12 meses; el P/FCF de los filtros sí es de 12 meses (Finviz).
- Empresas con etiquetas XBRL propias (p. ej. capex con nombre propio) pueden salir con “sin dato”.
- Emisores extranjeros con 20-F/40-F no tienen análisis de trampas. Bancos, aseguradoras y brókers quedan fuera.
- El régimen macro es una heurística (Fed, inflación, curva, high yield, desempleo/Sahm) y los umbrales por régimen son un punto de partida.

Herramienta educativa. No es una recomendación de inversión.
