#!/usr/bin/env python3
"""Actualiza data/ripte.json con la tabla oficial del RIPTE.

Fuente: https://www.argentina.gob.ar/trabajo/seguridadsocial/ripte
Uso:    python scripts/actualizar_ripte.py            (descarga la página)
        python scripts/actualizar_ripte.py --html f   (usa un HTML local, para pruebas)

Reglas de seguridad: si algo no cierra (mes salteado, salto de monto absurdo,
meses ya cargados que cambian, página con otro formato), el script termina con
error y NO modifica el archivo. En GitHub eso se ve como una corrida en rojo.
"""
import argparse, json, re, sys, urllib.request
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

URL = "https://www.argentina.gob.ar/trabajo/seguridadsocial/ripte"
ARCHIVO = Path(__file__).resolve().parent.parent / "data" / "ripte.json"

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
         "julio": 7, "agosto": 8, "setiembre": 9, "septiembre": 9, "octubre": 10,
         "noviembre": 11, "diciembre": 12}


class Falla(Exception):
    pass


# ── Lectura de la página ─────────────────────────────────────────────────────
class LectorTablas(HTMLParser):
    """Junta todas las tablas de la página como listas de filas de texto."""
    def __init__(self):
        super().__init__()
        self.tablas, self._t, self._f, self._c = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._t = []
        elif tag == "tr" and self._t is not None:
            self._f = []
        elif tag in ("td", "th") and self._f is not None:
            self._c = []

    def handle_data(self, data):
        if self._c is not None:
            self._c.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._c is not None and self._f is not None:
            self._f.append(" ".join("".join(self._c).split()))
            self._c = None
        elif tag == "tr" and self._f is not None and self._t is not None:
            if self._f:
                self._t.append(self._f)
            self._f = None
        elif tag == "table" and self._t is not None:
            self.tablas.append(self._t)
            self._t = None


def numero(txt):
    """'$ 1.633.547' -> 1633547.0 ; '$1.837.609,35' -> 1837609.35"""
    s = re.sub(r"[^\d,.\-]", "", txt)
    if not s:
        raise Falla(f"Número ilegible: {txt!r}")
    return float(s.replace(".", "").replace(",", "."))


def mes_clave(txt):
    m = re.match(r"\s*([A-Za-zÁÉÍÓÚáéíóú]+)\s*/\s*(\d{4})", txt)
    if not m:
        raise Falla(f"Mes ilegible: {txt!r}")
    nombre = m.group(1).lower().translate(str.maketrans("áéíóú", "aeiou"))
    if nombre not in MESES:
        raise Falla(f"Mes desconocido: {txt!r}")
    return f"{m.group(2)}-{MESES[nombre]:02d}"


def leer_tabla(html):
    lector = LectorTablas()
    lector.feed(html)
    for tabla in lector.tablas:
        enc = " ".join(tabla[0]).lower() if tabla else ""
        if "monto" in enc and "mes" in enc:
            filas = {}
            for f in tabla[1:]:
                if len(f) < 4:
                    continue
                k = mes_clave(f[0])
                filas[k] = (round(numero(f[1]), 2), round(numero(f[3]), 2))
            if not filas:
                raise Falla("La tabla del RIPTE no tiene filas de datos.")
            return filas
    raise Falla("No encontré la tabla del RIPTE (¿cambió el formato de la página?).")


# ── Cálculo de la tasa mensual (columna H del Excel) ─────────────────────────
def sumar_meses(k, n):
    y, m = map(int, k.split("-"))
    x = y * 12 + m - 1 + n
    return f"{x // 12}-{x % 12 + 1:02d}"


def calcular_tasas(RM):
    """E = cadena de variaciones del monto; F = máximo acumulado (índice no
    decreciente); G = variación de F; H(m) = G(m-3).  Igual que la hoja RIPTE."""
    claves = sorted(RM)
    E = F = 100.0
    RT = {}
    for ant, k in zip(claves, claves[1:]):
        E = E * RM[k] / RM[ant]
        nuevo = max(F, E)
        g = nuevo / F - 1
        F = nuevo
        RT[sumar_meses(k, 3)] = g
    # La hoja arranca la columna H en 1994-11
    return {k: v for k, v in RT.items() if k >= "1994-11"}


# ── Actualización con controles ──────────────────────────────────────────────
def actualizar(datos, oficial):
    RI, RM, RT = datos["RI"], datos["RM"], datos["RT"]
    ultimo = max(RM)
    nuevos = []
    for k in sorted(oficial):
        monto, ind = oficial[k]
        if k in RM:
            if abs(RM[k] - monto) > 0.011 or abs(RI[k] - ind) > 0.011:
                raise Falla(f"El mes {k} ya cargado no coincide con la página oficial "
                            f"(monto {RM[k]} vs {monto}; índice {RI[k]} vs {ind}). "
                            "Revisar a mano: puede haber sido corregido.")
        elif k > ultimo:
            nuevos.append(k)
    if not nuevos:
        return False, []
    esperado = sumar_meses(ultimo, 1)
    for k in nuevos:
        if k != esperado:
            raise Falla(f"Falta el mes {esperado} antes de {k}. No se cargan meses salteados.")
        monto, ind = oficial[k]
        prev = max(RM)
        r_monto = monto / RM[prev]
        r_ind = ind / RI[prev]
        if not (0.95 < r_monto < 1.30):
            raise Falla(f"Variación de monto sospechosa en {k}: {r_monto - 1:+.2%}")
        if not (0.95 < r_ind < 1.30):
            raise Falla(f"Variación de índice sospechosa en {k}: {r_ind - 1:+.2%}")
        if abs(r_monto - r_ind) > 0.005:
            raise Falla(f"En {k} el monto ({r_monto - 1:+.2%}) y el índice ({r_ind - 1:+.2%}) "
                        "no variaron parecido.")
        RM[k], RI[k] = monto, ind
        esperado = sumar_meses(k, 1)
    # Recalcular todas las tasas y comprobar que las ya cargadas no cambian
    nuevas = calcular_tasas(RM)
    for k, v in RT.items():
        if k in nuevas and abs(nuevas[k] - v) > 1e-12:
            raise Falla(f"La tasa ya cargada de {k} cambiaría ({v} -> {nuevas[k]}). Revisar.")
    datos["RT"] = nuevas
    datos["actualizado"] = max(RM)
    datos["verificado"] = date.today().isoformat()
    return True, nuevos


def guardar(datos, ruta):
    out = {"fuente": URL, "actualizado": datos["actualizado"], "verificado": datos["verificado"]}
    for bloque in ("RI", "RM", "RT"):
        out[bloque] = {k: datos[bloque][k] for k in sorted(datos[bloque])}
    txt = json.dumps(out, ensure_ascii=False, indent=0, separators=(",", ":"))
    ruta.write_text(txt + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", help="usar este archivo HTML en lugar de descargar la página")
    ap.add_argument("--archivo", default=str(ARCHIVO))
    a = ap.parse_args()
    ruta = Path(a.archivo)
    try:
        if a.html:
            html = Path(a.html).read_text(encoding="utf-8")
        else:
            req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (calculador-lrt)"})
            html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        oficial = leer_tabla(html)
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        cambio, nuevos = actualizar(datos, oficial)
    except Falla as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    if not cambio:
        print("Sin meses nuevos. Archivo sin cambios.")
        return
    guardar(datos, ruta)
    print("Meses agregados:", ", ".join(nuevos))


if __name__ == "__main__":
    main()
