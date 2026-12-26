"""Catálogo local de organismos y servicios públicos.

No consulta ni inicia trámites: solo ofrece enlaces oficiales y permite filtrarlos.
"""
import re
import unicodedata


# Dominios de administraciones. Lo que no esté aquí no se da por oficial.
OFICIALES = (
    "gob.es", "redsara.es", "seg-social.es", "policia.es", "dnielectronico.es", "citapreviadnie.es", "fnmt.es", "boe.es", "consorseguros.es",
    "juntadeandalucia.es", "aragon.es", "saludinforma.es", "asturias.es", "astursalud.es", "caib.es", "ibsalut.es",
    "gobiernodecanarias.org", "cantabria.es", "scsalud.es", "jccm.es", "castillalamancha.es", "jcyl.es",
    "saludcastillayleon.es", "gencat.cat", "gva.es", "juntaex.es", "ses.es", "xunta.gal", "sergas.es", "sergas.gal",
    "comunidad.madrid", "madrid.org", "carm.es", "murciasalud.es", "navarra.es", "euskadi.eus", "larioja.org",
    "riojasalud.es", "ceuta.es", "melilla.es",
)

COMUNIDADES = (
    {"nombre": "Galicia", "ambito": "Galicia", "enlace": "https://www.xunta.gal/", "posicion": "galicia"},
    {"nombre": "Principado de Asturias", "ambito": "Principado de Asturias", "enlace": "https://asturias.es/", "posicion": "asturias"},
    {"nombre": "Cantabria", "ambito": "Cantabria", "enlace": "https://www.cantabria.es/", "posicion": "cantabria"},
    {"nombre": "País Vasco", "ambito": "País Vasco", "enlace": "https://www.euskadi.eus/", "posicion": "pais-vasco"},
    {"nombre": "Comunidad Foral de Navarra", "ambito": "Comunidad Foral de Navarra", "enlace": "https://www.navarra.es/", "posicion": "navarra"},
    {"nombre": "La Rioja", "ambito": "La Rioja", "enlace": "https://www.larioja.org/", "posicion": "rioja"},
    {"nombre": "Castilla y León", "ambito": "Castilla y León", "enlace": "https://www.jcyl.es/", "posicion": "castilla-leon"},
    {"nombre": "Aragón", "ambito": "Aragón", "enlace": "https://www.aragon.es/", "posicion": "aragon"},
    {"nombre": "Cataluña", "ambito": "Cataluña", "enlace": "https://web.gencat.cat/", "posicion": "cataluna"},
    {"nombre": "Comunidad de Madrid", "ambito": "Comunidad de Madrid", "enlace": "https://www.comunidad.madrid/", "posicion": "madrid"},
    {"nombre": "Extremadura", "ambito": "Extremadura", "enlace": "https://www.juntaex.es/", "posicion": "extremadura"},
    {"nombre": "Castilla-La Mancha", "ambito": "Castilla-La Mancha", "enlace": "https://www.castillalamancha.es/", "posicion": "castilla-la-mancha"},
    {"nombre": "Comunidad Valenciana", "ambito": "Comunidad Valenciana", "enlace": "https://www.gva.es/", "posicion": "valencia"},
    {"nombre": "Región de Murcia", "ambito": "Región de Murcia", "enlace": "https://www.carm.es/", "posicion": "murcia"},
    {"nombre": "Andalucía", "ambito": "Andalucía", "enlace": "https://www.juntadeandalucia.es/", "posicion": "andalucia"},
    {"nombre": "Illes Balears", "ambito": "Illes Balears", "enlace": "https://www.caib.es/", "posicion": "baleares"},
    {"nombre": "Canarias", "ambito": "Canarias", "enlace": "https://www.gobiernodecanarias.org/", "posicion": "canarias"},
    {"nombre": "Ceuta", "ambito": "Ceuta", "enlace": "https://www.ceuta.es/", "posicion": "ceuta"},
    {"nombre": "Melilla", "ambito": "Melilla", "enlace": "https://www.melilla.es/", "posicion": "melilla"},
)


ORGANISMOS = (
    {"nombre": "Cl@ve", "categoria": "Identidad", "ambito": "España",
     "enlace": "https://clave.gob.es/", "descripcion": "Acceso e identificación para servicios de la Administración"},
    {"nombre": "FNMT-RCM", "categoria": "Identidad", "ambito": "España",
     "enlace": "https://www.sede.fnmt.gob.es/", "descripcion": "Certificados electrónicos de persona física"},
    {"nombre": "Agencia Tributaria", "categoria": "Hacienda", "ambito": "España",
     "enlace": "https://sede.agenciatributaria.gob.es/", "descripcion": "Renta, impuestos, certificados y deudas"},
    {"nombre": "Dirección General de Tráfico", "categoria": "Movilidad", "ambito": "España",
     "enlace": "https://sede.dgt.gob.es/", "descripcion": "Permisos, vehículos, multas y puntos"},
    {"nombre": "Seguridad Social", "categoria": "Trabajo y pensiones", "ambito": "España",
     "enlace": "https://portal.seg-social.gob.es/", "descripcion": "Vida laboral, cotizaciones y prestaciones"},
    {"nombre": "SEPE", "categoria": "Trabajo y pensiones", "ambito": "España",
     "enlace": "https://sede.sepe.gob.es/", "descripcion": "Prestaciones por desempleo y empleo"},
    {"nombre": "Ministerio de Justicia", "categoria": "Justicia", "ambito": "España",
     "enlace": "https://sede.mjusticia.gob.es/", "descripcion": "Antecedentes, registros y certificados"},
    {"nombre": "Dirección General de la Policía", "categoria": "Seguridad", "ambito": "España",
     "enlace": "https://sede.policia.gob.es/", "descripcion": "DNI, pasaporte, antecedentes y denuncias"},
    {"nombre": "Catastro", "categoria": "Vivienda", "ambito": "España",
     "enlace": "https://www.sedecatastro.gob.es/", "descripcion": "Bienes inmuebles y certificados catastrales"},
    {"nombre": "Boletín Oficial del Estado", "categoria": "Normativa", "ambito": "España",
     "enlace": "https://www.boe.es/", "descripcion": "Normativa y anuncios oficiales"},
    {"nombre": "Servicio público de salud de Andalucía", "categoria": "Salud", "ambito": "Andalucía",
     "enlace": "https://www.sspa.juntadeandalucia.es/servicioandaluzdesalud/clicsalud/", "descripcion": "Citas médicas e historial sanitario"},
    {"nombre": "Salud Informa Aragón", "categoria": "Salud", "ambito": "Aragón",
     "enlace": "https://www.saludinforma.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Astursalud", "categoria": "Salud", "ambito": "Principado de Asturias",
     "enlace": "https://www.astursalud.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Servicio Canario de la Salud", "categoria": "Salud", "ambito": "Canarias",
     "enlace": "https://www3.gobiernodecanarias.org/sanidad/scs/", "descripcion": "Citas médicas e historial sanitario"},
    {"nombre": "Servicio Cántabro de Salud", "categoria": "Salud", "ambito": "Cantabria",
     "enlace": "https://www.scsalud.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Sanidad Castilla-La Mancha", "categoria": "Salud", "ambito": "Castilla-La Mancha",
     "enlace": "https://sanidad.castillalamancha.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Salud Castilla y León", "categoria": "Salud", "ambito": "Castilla y León",
     "enlace": "https://www.saludcastillayleon.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "La Meva Salut", "categoria": "Salud", "ambito": "Cataluña",
     "enlace": "https://lamevasalut.gencat.cat/", "descripcion": "Citas médicas e historial sanitario"},
    {"nombre": "Sanidad Comunitat Valenciana", "categoria": "Salud", "ambito": "Comunidad Valenciana",
     "enlace": "https://www.san.gva.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Servicio Extremeño de Salud", "categoria": "Salud", "ambito": "Extremadura",
     "enlace": "https://saludextremadura.ses.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Servicio Gallego de Salud", "categoria": "Salud", "ambito": "Galicia",
     "enlace": "https://www.sergas.gal/", "descripcion": "Citas médicas e historial sanitario"},
    {"nombre": "IB-Salut", "categoria": "Salud", "ambito": "Illes Balears",
     "enlace": "https://www.ibsalut.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Rioja Salud", "categoria": "Salud", "ambito": "La Rioja",
     "enlace": "https://www.riojasalud.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Servicio Madrileño de Salud", "categoria": "Salud", "ambito": "Comunidad de Madrid",
     "enlace": "https://www.comunidad.madrid/salud/cita-sanitaria", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "MurciaSalud", "categoria": "Salud", "ambito": "Región de Murcia",
     "enlace": "https://www.murciasalud.es/", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Navarra Salud", "categoria": "Salud", "ambito": "Comunidad Foral de Navarra",
     "enlace": "https://www.navarra.es/es/tramites/on/-/line/cita-previa-en-el-centro-de-salud", "descripcion": "Citas médicas e información sanitaria"},
    {"nombre": "Osakidetza", "categoria": "Salud", "ambito": "País Vasco",
     "enlace": "https://www.osakidetza.euskadi.eus/", "descripcion": "Citas médicas e historial sanitario"},
    {"nombre": "INGESA Ceuta", "categoria": "Salud", "ambito": "Ceuta",
     "enlace": "https://ingesa.sanidad.gob.es/", "descripcion": "Servicios sanitarios de Ceuta"},
    {"nombre": "INGESA Melilla", "categoria": "Salud", "ambito": "Melilla",
     "enlace": "https://ingesa.sanidad.gob.es/", "descripcion": "Servicios sanitarios de Melilla"},
)
ORGANISMOS += tuple(
    {"nombre": f"Gobierno de {comunidad['nombre']}", "categoria": "Gobierno autonómico",
     "ambito": comunidad["ambito"], "enlace": comunidad["enlace"],
     "descripcion": f"Portal oficial de la comunidad autónoma"}
    for comunidad in COMUNIDADES
)


def buscar(texto=""):
    """Filtra el catálogo por nombre, categoría o ámbito."""
    if not isinstance(texto, str):
        return []
    texto = texto.strip()
    if len(texto) > 80:
        return []
    if texto:
        texto = _normalizar(texto)
        consulta = re.sub(r"[^a-z0-9]+", " ", texto)
        palabras = consulta.split()
    else:
        palabras = []
    if palabras:
        return [ficha for ficha in ORGANISMOS if all(
            palabra in _normalizar(" ".join((ficha["nombre"], ficha["categoria"], ficha["ambito"], ficha["descripcion"])))
            for palabra in palabras
        )]
    return list(ORGANISMOS)


def _normalizar(texto):
    texto = texto.lower().replace("@", "a")
    return "".join(
        letra for letra in unicodedata.normalize("NFD", texto)
        if unicodedata.category(letra) != "Mn"
    )
