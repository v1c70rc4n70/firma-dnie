"use strict";
const $ = (id) => document.getElementById(id);
if (!Element.prototype.replaceChildren) {
  Element.prototype.replaceChildren = function (...hijos) {
    while (this.firstChild) this.removeChild(this.firstChild);
    for (const hijo of hijos) this.appendChild(hijo);
  };
}
let token = location.hash.slice(1); // código de un solo uso; entrar() lo cambia por el de sesión
history.replaceState(null, "", "/");

let doc = null, tarjetas = [], trabajando = false, urls = [], temporizadorLectura;
const consultas = [];

async function api(ruta, cuerpo) {
  let r;
  try {
    r = await fetch(ruta, { method: cuerpo === undefined ? "GET" : "POST", headers: { "X-Token": token }, body: cuerpo });
  } catch {
    throw new Error("El programa se ha cerrado. Vuelve a abrirlo.");
  }
  if (r.headers.get("Content-Type") === "application/pdf") return r.blob();
  let datos;
  try { datos = await r.json(); } catch {
    throw new Error("El programa no responde bien. Cierra Firma DNIe y vuelve a abrirlo.");
  }
  if (!r.ok) throw Object.assign(new Error(datos.mensaje), { codigo: datos.codigo });
  return datos;
}

function movimientoReducido() {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
function desplazar(elemento, opciones) {
  if (typeof elemento.scrollIntoView !== "function") return;
  try { elemento.scrollIntoView(opciones); } catch { elemento.scrollIntoView(); }
}

/* Secciones */
for (const b of document.querySelectorAll("nav button")) b.onclick = () => {
  for (const o of document.querySelectorAll("nav button")) {
    if (o === b) o.setAttribute("aria-current", "page"); else o.removeAttribute("aria-current");
    $(o.dataset.vista).hidden = o !== b;
  }
  borrarPines();
  pararCamara();
  if (b.dataset.vista === "detalles") verTecnico();
  if (b.dataset.vista === "pin") verBiometria();
  if (b.dataset.vista === "tramites") cargarOrganismos();
  desplazar(b, { behavior: movimientoReducido() ? "auto" : "smooth", block: "nearest", inline: "center" });
};
function borrarPines() { for (const i of document.querySelectorAll("input[type=password]")) i.value = ""; }

/* Portada móvil: un movimiento corto y limitado evita animaciones pesadas. */
const portada = document.querySelector(".portada-movil");
let movimientoPendiente = false, posicionPuntero = null;
portada.addEventListener("pointermove", (ev) => {
  const caja = portada.getBoundingClientRect();
  posicionPuntero = {
    x: Math.max(-1, Math.min(1, (ev.clientX - caja.left) / caja.width * 2 - 1)),
    y: Math.max(-1, Math.min(1, (ev.clientY - caja.top) / caja.height * 2 - 1)),
  };
  if (movimientoPendiente) return;
  movimientoPendiente = true;
  const animar = window.requestAnimationFrame || ((tarea) => setTimeout(tarea, 16));
  animar(() => {
    movimientoPendiente = false;
    if (!posicionPuntero || movimientoReducido()) return;
    portada.style.setProperty("--puntero-x", `${posicionPuntero.x * 3}px`);
    portada.style.setProperty("--puntero-y", `${posicionPuntero.y * 2}px`);
  });
});
portada.addEventListener("pointerleave", () => {
  portada.style.setProperty("--puntero-x", "0px");
  portada.style.setProperty("--puntero-y", "0px");
});

/* Lector y tarjeta */
const elegida = () => tarjetas.find((t) => t.id === $("tarjeta").value);
function pintarTarjeta() {
  const t = elegida();
  const mensaje = !t ? "" : t.bloqueada ? "El PIN de esta tarjeta está bloqueado. Se arregla con tu huella en las máquinas de las comisarías."
    : t.ultimo_intento ? "Queda UN intento de PIN. Si no estás seguro, no pruebes."
    : t.pin_bajo ? "Ha habido un PIN fallado. A los 3 seguidos se bloquea." : "";
  $("aviso-pin").textContent = mensaje;
  $("aviso-pin").hidden = !mensaje;
  for (const l of document.querySelectorAll("[data-ultimo]")) {
    l.hidden = !t || !t.ultimo_intento;
    l.firstElementChild.required = !l.hidden;
    if (l.hidden) l.firstElementChild.checked = false;
  }
  $("caja-pin").hidden = !!(t && t.pin_externo);
  $("pin-firma").required = !(t && t.pin_externo);
  $("pin-externo").hidden = !(t && t.pin_externo);
  $("boton-firmar").disabled = $("boton-pin").disabled = trabajando || !t || t.bloqueada;
}
async function mirar() {
  if (document.visibilityState !== "visible") return;
  if (!trabajando) {
    let e;
    try { e = await api("/api/estado"); } catch (x) { e = { codigo: "error", mensaje: x.message, tarjetas: [] }; }
    if (!trabajando && e.codigo !== "ocupado") {
      const antes = $("tarjeta").value;
      const cambio = e.tarjetas.map((t) => t.id).join() !== tarjetas.map((t) => t.id).join();
      tarjetas = e.tarjetas;
      if (cambio) {
        apuntar(tarjetas.length ? `Tarjeta detectada: ${tarjetas.map((t) => t.nombre).join(", ")}` : "Sin tarjeta");
        $("tarjeta").replaceChildren(...tarjetas.map((t) => new Option(`${t.nombre} · ${t.lector}`, t.id)));
        if (tarjetas.some((t) => t.id === antes)) $("tarjeta").value = antes;
        borrarPines(); // otra tarjeta: el PIN escrito no era para ella
      }
      $("elegir-tarjeta").hidden = tarjetas.length < 2;
      poner(e.codigo, e.mensaje);
      pintarTarjeta();
    }
  }
  if (document.visibilityState === "visible") temporizadorLectura = setTimeout(mirar, 2000);
}
document.addEventListener("visibilitychange", () => {
  clearTimeout(temporizadorLectura);
  if (document.visibilityState === "visible") mirar();
  else pararCamara();
});
function poner(codigo, mensaje) {
  $("dispositivo").dataset.estado = codigo;
  if ($("estado").textContent !== mensaje) $("estado").textContent = mensaje;
}
$("tarjeta").onchange = () => { borrarPines(); pintarTarjeta(); };

async function conTarjeta(boton, texto, tarea) {
  const antes = boton.textContent;
  trabajando = true;
  boton.textContent = texto;
  poner("ocupado", "No saques el DNI. Si se abre otra ventana, pulsa Permitir.");
  pintarTarjeta();
  try { return await tarea(); } finally {
    trabajando = false;
    boton.textContent = antes;
    borrarPines();
    poner("listo", "Listo.");
    pintarTarjeta();
  }
}
const ultimo = (form) => form.querySelector("[data-ultimo] input").checked;

/* Firmar */
function urlDe(blob) { const u = URL.createObjectURL(blob); urls.push(u); return u; }
function limpiar() {
  urls.forEach(URL.revokeObjectURL); urls = []; doc = null;
  $("visor").removeAttribute("src"); $("descargar").removeAttribute("href");
  $("archivo").value = ""; $("leido").checked = false; $("error-firma").textContent = "";
  $("paso-firma").hidden = $("hecho").hidden = true; $("soltar").hidden = false;
}
$("otro").onclick = $("nuevo").onclick = limpiar;
async function prepararDocumento(f) {
  limpiar();
  try {
    const r = await api("/api/documento", f);
    // Se enseña lo que tiene el programa, que es exactamente lo que se va a firmar.
    const blob = await api("/api/documento");
    doc = { nombre: f.name, huella: r.huella };
    $("doc-nombre").textContent = f.name;
    const avisos = [...r.avisos];
    if (r.firmas.some((x) => !x.integra)) avisos.push("Ya lleva una firma que NO es válida. No lo firmes sin aclararlo.");
    else if (r.firmas.length && !r.firmas[r.firmas.length - 1].completo) avisos.push("Después de la última firma se añadió algo al documento. No lo firmes sin aclararlo.");
    else if (r.firmas.some((x) => !x.es_dnie)) avisos.push("Ya lleva una firma, pero no puedo confirmar de quién es. Míralo en Comprobar.");
    else if (r.firmas.length) avisos.push(`Ya lo ha firmado con DNIe: ${r.firmas.map((x) => x.nombre).join(", ")}. Tu firma se añade.`);
    $("doc-avisos").replaceChildren(...avisos.map((a) => nodo("li", a)));
    $("doc-tecnico").replaceChildren(tabla({ "SHA-256": r.huella, ...r.tecnico }), ...r.firmas.map(pintarFirma));
    $("visor").src = urlDe(blob);
    apuntar(`Documento abierto: ${f.name}`);
    $("soltar").hidden = true; $("paso-firma").hidden = false;
  } catch (e) { $("error-firma").textContent = e.message; }
}
$("archivo").onchange = async (ev) => {
  const f = ev.target.files[0];
  if (f) await prepararDocumento(f);
};
$("form-firma").onsubmit = async (ev) => {
  ev.preventDefault();
  if (trabajando || !doc) return;
  $("error-firma").textContent = "";
  const datos = { huella: doc.huella, tarjeta: $("tarjeta").value, pin: $("pin-firma").value, ultimo_intento: ultimo(ev.target) };
  try {
    const pdf = await conTarjeta($("boton-firmar"), "Firmando…", async () => {
      datos.biometria = await pedirHuella(`firmar ${datos.huella}`);
      return api("/api/firmar", JSON.stringify(datos));
    });
    const { firmas } = await api("/api/comprobar", pdf);
    $("hecho-firmas").replaceChildren(pintarFirma(firmas[firmas.length - 1]));
    $("descargar").href = urlDe(pdf);
    $("descargar").download = doc.nombre.replace(/\.pdf$/i, "") + "-firmado.pdf";
    $("paso-firma").hidden = true; $("hecho").hidden = false;
    apuntar(`Documento firmado: ${doc.nombre}`);
    $("descargar").focus();
  } catch (e) { $("error-firma").textContent = e.message; apuntar(`Firma no completada: ${e.message}`); }
};

/* PIN */
$("form-pin").onsubmit = async (ev) => {
  ev.preventDefault();
  if (trabajando) return;
  $("error-pin").textContent = $("ok-pin").textContent = "";
  if ($("pin-nuevo").value !== $("pin-repetido").value) {
    $("error-pin").textContent = "Los dos PIN nuevos no coinciden. No se ha cambiado nada.";
    return;
  }
  const datos = { tarjeta: $("tarjeta").value, pin: $("pin-actual").value, nuevo: $("pin-nuevo").value, ultimo_intento: ultimo(ev.target) };
  try {
    $("ok-pin").textContent = (await conTarjeta($("boton-pin"), "Cambiando…", async () => {
      datos.biometria = await pedirHuella("pin");
      return api("/api/pin", JSON.stringify(datos));
    })).mensaje;
    apuntar("PIN cambiado");
  } catch (e) { $("error-pin").textContent = e.message; apuntar(`PIN no cambiado: ${e.message}`); }
};

/* Huella o cara del equipo (WebAuthn): se suma al PIN, no lo sustituye */
const deB64 = (t) => Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const aB64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const pedirReto = async (para) => deB64((await api("/api/biometria/reto", JSON.stringify({ para }))).reto);
function fallo(e) {
  return new Error(e.name === "NotAllowedError" ? "No se ha confirmado tu huella o cara. No se ha hecho nada."
    : e.name === "NotSupportedError" || e.name === "SecurityError" ? "Este navegador o equipo no admite huella ni cara." : e.message);
}
async function probarHuella(id, para) {
  const challenge = await pedirReto(para);
  try {
    const { response: r } = await navigator.credentials.get({ publicKey: {
      challenge, rpId: "localhost", userVerification: "required", timeout: 60000, allowCredentials: [{ type: "public-key", id: deB64(id) }] } });
    return { cliente: aB64(r.clientDataJSON), autenticador: aB64(r.authenticatorData), firma: aB64(r.signature) };
  } catch (e) { throw fallo(e); }
}
async function pedirHuella(para) {
  const { id } = await api("/api/biometria");
  return id ? probarHuella(id, para) : null;
}
async function verBiometria() {
  $("error-bio").textContent = "";
  $("bio-boton").hidden = true;
  try {
    const { id } = await api("/api/biometria");
    const local = !!window.PublicKeyCredential
      && typeof PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable === "function"
      && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
    $("bio-estado").textContent = id ? "Activada: cada firma pide el PIN del DNI y tu huella, tu cara o el PIN del equipo."
      : local ? "Desactivada. Este equipo tiene lector de huella o cara." : "Desactivada. No veo lector de huella ni de cara en este equipo: necesitas una llave USB de seguridad.";
    $("bio-estado").className = `veredicto ${id ? "bien" : "ojo"}`;
    $("bio-boton").textContent = id ? "Desactivar" : "Activar";
    $("bio-boton").dataset.id = id || "";
    $("bio-boton").hidden = !window.PublicKeyCredential || !navigator.credentials
      || typeof navigator.credentials.create !== "function";
  } catch (e) { $("bio-estado").textContent = ""; $("error-bio").textContent = e.message; }
}
$("bio-boton").onclick = async () => {
  const b = $("bio-boton"), activa = b.dataset.id;
  b.disabled = true; $("error-bio").textContent = "";
  try {
    if (activa) await api("/api/biometria/desactivar", JSON.stringify({ biometria: await probarHuella(activa, "desactivar") }));
    else {
      const c = await navigator.credentials.create({ publicKey: {
        challenge: crypto.getRandomValues(new Uint8Array(32)), rp: { id: "localhost", name: "Firma DNIe" },
        user: { id: crypto.getRandomValues(new Uint8Array(16)), name: "Firma DNIe", displayName: "Firma DNIe" },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }, { type: "public-key", alg: -257 }],
        authenticatorSelection: { userVerification: "required", residentKey: "discouraged" }, timeout: 60000 } }).catch((e) => { throw fallo(e); });
      if (typeof c.response.getPublicKey !== "function") {
        throw new Error("Este navegador no permite usar la huella o la cara. Actualízalo y repítelo.");
      }
      const id = aB64(c.rawId), clave = aB64(c.response.getPublicKey());
      await api("/api/biometria/activar", JSON.stringify({ id, clave, biometria: await probarHuella(id, "activar") }));
    }
    apuntar(`Protección con huella ${activa ? "desactivada" : "activada"}`);
    await verBiometria();
  } catch (e) { $("error-bio").textContent = e.message; } finally { b.disabled = false; }
};

/* Buscador: filtra los trámites al escribir y, si se pide, pregunta al catálogo oficial */
const llano = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
let mapaCargado = false, consultaOrganismos = 0;
async function cargarOrganismos(buscar = "") {
  const consulta = ++consultaOrganismos;
  try {
    const { organismos, comunidades } = await api(`/api/organismos?buscar=${encodeURIComponent(buscar)}`);
    if (consulta !== consultaOrganismos) return;
    if (!mapaCargado) {
      $("mapa-espana").replaceChildren(...comunidades.map((c) => {
        const b = nodo("button", c.nombre, "mapa-region");
        b.type = "button";
        b.style.gridArea = c.posicion;
        b.setAttribute("aria-pressed", "false");
        b.onclick = () => {
          $("buscar").value = c.ambito;
          $("mapa-seleccion").textContent = `Organismos y servicios oficiales de ${c.nombre}.`;
          for (const region of $("mapa-espana").children) region.setAttribute("aria-pressed", String(region === b));
          cargarOrganismos(c.ambito);
        };
        return b;
      }));
      mapaCargado = true;
    }
    $("mapa-seleccion").textContent = buscar
      ? `Resultados para «${buscar}».`
      : "Selecciona una comunidad o busca un servicio.";
    $("lista-organismos").replaceChildren(...organismos.map((ficha) => {
      const li = document.createElement("li"), a = nodo("a", ficha.nombre, "enlace");
      a.href = ficha.enlace; a.target = "_blank"; a.rel = "noopener noreferrer";
      li.append(a, nodo("span", `${ficha.ambito} · ${ficha.descripcion}`));
      return li;
    }));
  } catch (e) {
    if (consulta !== consultaOrganismos) return;
    $("lista-organismos").replaceChildren(nodo("li", e.message));
  }
}
function buscarTramites(texto) {
  $("buscar").value = texto;
  $("buscar").dispatchEvent(new Event("input", { bubbles: true }));
  desplazar($("lista-organismos"), { behavior: movimientoReducido() ? "auto" : "smooth", block: "nearest" });
}
$("tramites").querySelectorAll("[data-busqueda]").forEach((b) => {
  b.onclick = () => buscarTramites(b.dataset.busqueda === "alertas" ? "notificaciones" : b.dataset.busqueda);
});
$("buscar").oninput = () => {
  const q = llano($("buscar").value.trim());
  for (const region of $("mapa-espana").children) region.setAttribute("aria-pressed", "false");
  for (const li of document.querySelectorAll("#lista-tramites li")) li.hidden = !llano(li.textContent).includes(q);
  for (const ul of document.querySelectorAll("#lista-tramites ul")) {
    ul.hidden = !ul.querySelector("li:not([hidden])");
    ul.previousElementSibling.hidden = ul.hidden;
  }
  cargarOrganismos($("buscar").value);
};
$("form-buscar").onsubmit = (ev) => {
  ev.preventDefault();
  cargarOrganismos($("buscar").value);
};
$("buscar-organismos").onclick = () => cargarOrganismos($("buscar").value);
$("tramites").addEventListener("click", (ev) => {
  const enlace = ev.target.closest("a[href]");
  if (!enlace || !enlace.href.startsWith("https://")) return;
  const nombre = enlace.textContent.trim().replace(/\s+/g, " ") || "Servicio oficial";
  let dominio;
  try { dominio = new URL(enlace.href).hostname; } catch { return; }
  consultas.unshift({ nombre, dominio, fecha: new Date() });
  consultas.splice(30);
  $("contador-historial").textContent = String(consultas.length);
  $("historial-consultas").replaceChildren(...consultas.map((consulta) => {
    const li = document.createElement("li");
    li.append(nodo("strong", consulta.nombre), nodo("span", `${consulta.dominio} · ${consulta.fecha.toLocaleTimeString("es-ES")}`, "nota"));
    return li;
  }));
});
$("form-buscar-datos").onsubmit = async (ev) => {
  ev.preventDefault();
  const b = $("boton-buscar");
  b.disabled = true; $("error-buscar").textContent = ""; $("fichas").replaceChildren();
  try {
    const { fichas } = await api("/api/datos", JSON.stringify({ texto: $("buscar-datos").value }));
    if (!fichas.length) $("error-buscar").textContent = "El catálogo no tiene nada con ese título.";
    for (const f of fichas) {
      const li = document.createElement("li"), a = document.createElement("a"), s = document.createElement("span");
      Object.assign(a, { href: f.enlace, target: "_blank", rel: "noopener noreferrer", textContent: f.titulo || "Sin título" });
      s.textContent = [f.resumen, f.formatos.length ? `Formatos: ${f.formatos.join(", ")}` : ""].filter(Boolean).join(" · ");
      li.append(a, s); $("fichas").append(li);
    }
  } catch (e) { $("error-buscar").textContent = e.message; } finally { b.disabled = false; }
};

/* Comprobar */
async function comprobar() {
  const f = $("archivo-comprobar").files[0];
  if (!f) return;
  $("nombre-comprobar").textContent = f.name;
  $("error-comprobar").textContent = "";
  $("firmas").replaceChildren(nodo("p", "Comprobando…"));
  try {
    const { firmas } = await api($("en-linea").checked ? "/api/comprobar-anulacion" : "/api/comprobar", f);
    apuntar(`Comprobado: ${f.name}, ${firmas.length} firma(s)`);
    $("firmas").replaceChildren(...(firmas.length ? firmas.map(pintarFirma) : [nodo("p", "Este PDF no lleva ninguna firma digital.")]));
  } catch (e) { $("firmas").replaceChildren(); $("error-comprobar").textContent = e.message; }
}
$("archivo-comprobar").onchange = $("en-linea").onchange = comprobar;

function nodo(tipo, texto, clase) {
  const n = document.createElement(tipo);
  n.textContent = texto; // nunca innerHTML: los nombres vienen de archivos ajenos
  if (clase) n.className = clase;
  return n;
}
function pintarFirma(f) {
  const caja = nodo("div", "", "firma");
  const [texto, clase] = !f.integra ? ["Firma NO válida: no te fíes de este documento", "mal"]
    : f.anulado === "si" ? ["DNI anulado: no te fíes de esta firma", "mal"]
    : !f.es_dnie ? ["Sin cambios desde la firma, pero no puedo confirmar quién firmó", "ojo"]
    : !f.completo ? ["Firma de DNIe válida. Después se añadieron otras firmas o datos", "ojo"]
    : ["Firma de DNIe válida y documento sin cambios", "bien"];
  caja.append(nodo("strong", f.nombre), nodo("p", texto, `veredicto ${clase}`), nodo("p", `Certificado emitido por ${f.emisor}`, "nota"));
  if (f.fecha) caja.append(nodo("p", `Fecha según el equipo que firmó: ${new Date(f.fecha).toLocaleString("es-ES")}`, "nota"));
  if (f.es_dnie) caja.append(nodo("p", { no: "La Policía confirma que el DNI no está anulado.", si: "La Policía indica que está anulado.",
    sin_respuesta: "No se ha podido consultar si el DNI está anulado.", sin_comprobar: "No se ha consultado si el DNI está anulado." }[f.anulado], "nota"));
  const mas = nodo("details", "");
  mas.append(nodo("summary", "Datos técnicos"), tabla(f.tecnico));
  caja.append(mas);
  return caja;
}

function tabla(datos) {
  const t = nodo("dl", "", "tabla");
  for (const [k, v] of Object.entries(datos)) t.append(nodo("dt", k), nodo("dd", v));
  return t;
}

/* Detalles: actividad de esta sesión (no se guarda en disco) y ficha técnica */
function apuntar(texto) {
  $("actividad").prepend(nodo("li", `${new Date().toLocaleTimeString("es-ES")}  ${texto}`));
}
async function verTecnico() {
  $("tecnico").replaceChildren(nodo("p", "Leyendo la tarjeta…"));
  try {
    const { bloques } = await api("/api/tecnico");
    const contenido = [];
    for (const bloque of bloques) contenido.push(nodo("h3", bloque.titulo), tabla(bloque.datos));
    $("tecnico").replaceChildren(...contenido);
  } catch (e) { $("tecnico").replaceChildren(nodo("p", e.message)); }
}
$("releer").onclick = verTecnico;

/* QR: los píxeles van solo al programa local */
let camara = null;
async function leerQR(origen, ancho, alto, maximo = 1600) {
  const escala = Math.min(1, maximo / Math.max(ancho, alto));
  const w = Math.max(1, Math.round(ancho * escala)), h = Math.max(1, Math.round(alto * escala));
  const lienzo = typeof OffscreenCanvas === "function" ? new OffscreenCanvas(w, h) : document.createElement("canvas");
  lienzo.width = w; lienzo.height = h;
  const c = lienzo.getContext("2d", { willReadFrequently: true });
  if (!c) throw new Error("Este navegador no permite leer imágenes para QR.");
  c.fillStyle = "#fff"; c.fillRect(0, 0, w, h); c.drawImage(origen, 0, 0, w, h);
  const rgba = c.getImageData(0, 0, w, h).data, gris = new Uint8Array(4 + w * h);
  new DataView(gris.buffer).setUint16(0, w); new DataView(gris.buffer).setUint16(2, h);
  for (let i = 0; i < w * h; i++) gris[4 + i] = (rgba[4 * i] * 3 + rgba[4 * i + 1] * 6 + rgba[4 * i + 2]) / 10;
  return (await api("/api/qr", gris)).codigos;
}
async function imagenDeArchivo(archivo) {
  if (typeof createImageBitmap === "function") {
    try { return await createImageBitmap(archivo); } catch { /* El navegador puede ofrecer Image como alternativa. */ }
  }
  const url = URL.createObjectURL(archivo);
  try {
    return await new Promise((resolve, reject) => {
      const imagen = new Image();
      imagen.onload = () => resolve(imagen);
      imagen.onerror = () => reject(new Error("Eso no es una imagen que pueda abrir el navegador."));
      imagen.src = url;
    });
  } finally { URL.revokeObjectURL(url); }
}

/* Fotos -> PDF: normalización y revisión visual ocurren dentro del navegador. */
const paginasEscaneadas = [];
let urlPdfEscaneado = null, blobPdfEscaneado = null;
function invalidarPdfEscaneado() {
  if (urlPdfEscaneado) URL.revokeObjectURL(urlPdfEscaneado);
  urlPdfEscaneado = null; blobPdfEscaneado = null;
  $("descargar-pdf-escaneado").hidden = $("firmar-pdf-escaneado").hidden = true;
  $("descargar-pdf-escaneado").removeAttribute("href");
}
function mostrarPaginas() {
  $("paginas-escaneo").replaceChildren(...paginasEscaneadas.map((pagina, indice) => {
    const li = nodo("li", "", "pagina-escaneo");
    const img = nodo("img", "");
    img.src = pagina.url;
    img.alt = `Vista previa de la página ${indice + 1}`;
    const texto = nodo("div", "", "pagina-info");
    texto.append(nodo("strong", `Página ${indice + 1}: ${pagina.nombre}`), nodo("span", pagina.aviso, "nota"));
    const quitar = nodo("button", "Quitar");
    quitar.type = "button";
    quitar.className = "enlace";
    quitar.setAttribute("aria-label", `Quitar página ${indice + 1}`);
    quitar.onclick = () => {
      URL.revokeObjectURL(pagina.url);
      invalidarPdfEscaneado();
      paginasEscaneadas.splice(indice, 1);
      mostrarPaginas();
    };
    li.append(img, texto, quitar);
    return li;
  }));
  $("crear-pdf").disabled = paginasEscaneadas.length === 0;
  $("vaciar-escaneo").disabled = paginasEscaneadas.length === 0;
  if (paginasEscaneadas.length) {
    $("estado-escaneo").textContent = `${paginasEscaneadas.length} de 20 páginas listas. Comprueba que el texto se lea antes de crear el PDF.`;
  } else {
    $("estado-escaneo").textContent = "Te aviso si una foto parece oscura o borrosa, pero revisa tú cada página.";
  }
}
function jpegDeCanvas(canvas) {
  if (typeof canvas.toBlob === "function") {
    return new Promise((resolve, reject) => canvas.toBlob(
      (blob) => blob ? resolve(blob) : reject(new Error("No he podido preparar esa foto.")),
      "image/jpeg", 0.82
    ));
  }
  const url = canvas.toDataURL("image/jpeg", 0.82);
  const datos = atob(url.slice(url.indexOf(",") + 1)), bytes = new Uint8Array(datos.length);
  for (let i = 0; i < datos.length; i++) bytes[i] = datos.charCodeAt(i);
  return Promise.resolve(new Blob([bytes], { type: "image/jpeg" }));
}
function blobBytes(blob) {
  if (typeof blob.arrayBuffer === "function") return blob.arrayBuffer();
  return new Promise((resolve, reject) => {
    const lector = new FileReader();
    lector.onload = () => resolve(lector.result);
    lector.onerror = () => reject(new Error("No he podido leer la foto en este navegador."));
    lector.readAsArrayBuffer(blob);
  });
}
async function revisarFoto(archivo) {
  if (!archivo.type.startsWith("image/") || archivo.size > 20 * 1024 * 1024) {
    throw new Error("Elige una imagen de hasta 20 MB; no se admiten PDF ni vídeos aquí.");
  }
  const imagen = await imagenDeArchivo(archivo);
  try {
    if (!imagen.width || !imagen.height || imagen.width * imagen.height > 50_000_000) {
      throw new Error("La foto tiene un tamaño que este dispositivo no puede procesar con seguridad.");
    }
    const escala = Math.min(1, 1800 / Math.max(imagen.width, imagen.height));
    const ancho = Math.max(1, Math.round(imagen.width * escala));
    const alto = Math.max(1, Math.round(imagen.height * escala));
    const canvas = document.createElement("canvas");
    canvas.width = ancho; canvas.height = alto;
    const contexto = canvas.getContext("2d", { willReadFrequently: true });
    if (!contexto) throw new Error("Este navegador no permite procesar la foto.");
    contexto.fillStyle = "#fff";
    contexto.fillRect(0, 0, ancho, alto);
    contexto.drawImage(imagen, 0, 0, ancho, alto);

    const muestra = document.createElement("canvas");
    muestra.width = 48; muestra.height = 48;
    const ctxMuestra = muestra.getContext("2d", { willReadFrequently: true });
    if (!ctxMuestra) throw new Error("Este navegador no permite revisar la iluminación.");
    ctxMuestra.drawImage(canvas, 0, 0, 48, 48);
    const datos = ctxMuestra.getImageData(0, 0, 48, 48).data;
    let luz = 0, contraste = 0, anteriores = new Uint8Array(48 * 48);
    for (let y = 0; y < 48; y++) for (let x = 0; x < 48; x++) {
      const i = y * 48 + x, p = i * 4;
      const gris = Math.round((datos[p] * 3 + datos[p + 1] * 6 + datos[p + 2]) / 10);
      anteriores[i] = gris; luz += gris;
      if (x) contraste += Math.abs(gris - anteriores[i - 1]);
      if (y) contraste += Math.abs(gris - anteriores[i - 48]);
    }
    luz /= 48 * 48;
    contraste /= 48 * 47 * 2;
    const avisos = [];
    if (luz < 55) avisos.push("Foto oscura: añade más luz y evita sombras.");
    else if (luz > 235) avisos.push("Foto muy clara: evita reflejos sobre el papel.");
    if (contraste < 2.2) avisos.push("Poco detalle visible: comprueba el enfoque y que el texto se lea.");
    if (!avisos.length) avisos.push("Se ve bien de luz y detalle. Comprueba que salen las cuatro esquinas y se lee el texto.");
    const blob = await jpegDeCanvas(canvas);
    return { nombre: archivo.name || "foto", bytes: new Uint8Array(await blobBytes(blob)), ancho, alto,
      aviso: avisos.join(" "), url: URL.createObjectURL(blob) };
  } finally {
    if (typeof imagen.close === "function") imagen.close();
  }
}
$("fotos-documento").onchange = async (ev) => {
  $("error-escaneo").textContent = "";
  const nuevas = Array.from(ev.target.files || []);
  if (paginasEscaneadas.length + nuevas.length > 20) {
    $("error-escaneo").textContent = "El máximo es 20 páginas por PDF.";
    ev.target.value = "";
    return;
  }
  invalidarPdfEscaneado();
  $("estado-escaneo").textContent = "Preparando fotos en este dispositivo…";
  for (const archivo of nuevas) {
    try { paginasEscaneadas.push(await revisarFoto(archivo)); }
    catch (e) { $("error-escaneo").textContent = e.message; }
    mostrarPaginas();
  }
  ev.target.value = "";
};
$("crear-pdf").onclick = () => {
  $("error-escaneo").textContent = "";
  try {
    const bytes = window.FirmaPDF.crearDesdeJpegs(paginasEscaneadas);
    if (bytes.length > 50 * 1024 * 1024) throw new Error("El PDF supera 50 MB. Quita algunas páginas y vuelve a intentarlo.");
    if (urlPdfEscaneado) URL.revokeObjectURL(urlPdfEscaneado);
    const pdf = new Blob([bytes], { type: "application/pdf" });
    blobPdfEscaneado = pdf;
    urlPdfEscaneado = URL.createObjectURL(pdf);
    $("descargar-pdf-escaneado").href = urlPdfEscaneado;
    $("descargar-pdf-escaneado").download = "documento-escaneado.pdf";
    $("descargar-pdf-escaneado").hidden = false;
    $("firmar-pdf-escaneado").hidden = false;
    $("estado-escaneo").textContent = `PDF creado en este dispositivo (${(bytes.length / 1024 / 1024).toFixed(1)} MB). Descárgalo y revísalo antes de firmar.`;
  } catch (e) { $("error-escaneo").textContent = e.message; }
};
$("vaciar-escaneo").onclick = () => {
  for (const pagina of paginasEscaneadas) URL.revokeObjectURL(pagina.url);
  paginasEscaneadas.length = 0;
  invalidarPdfEscaneado();
  $("error-escaneo").textContent = "";
  mostrarPaginas();
};
$("firmar-pdf-escaneado").onclick = async () => {
  if (!blobPdfEscaneado) return;
  let archivo;
  if (typeof File === "function") archivo = new File([blobPdfEscaneado], "documento-escaneado.pdf", { type: "application/pdf" });
  else {
    archivo = blobPdfEscaneado;
    Object.defineProperty(archivo, "name", { value: "documento-escaneado.pdf" });
  }
  document.querySelector('nav button[data-vista="firmar"]').click();
  await prepararDocumento(archivo);
};
function pintarQR(codigos) {
  $("qr-resultado").replaceChildren(...codigos.map((q) => {
    const caja = nodo("div", "", "firma");
    const [texto, clase] = q.oficial ? [`Lleva a una web oficial: ${q.dominio}`, "bien"]
      : q.dominio ? [`${q.dominio} no está en la lista de webs oficiales. No metas tus datos ahí.`, "mal"]
      : ["No es un enlace web", "ojo"];
    caja.append(nodo("p", texto, `veredicto ${clase}`), nodo("code", q.texto));
    if (q.oficial) {
      const a = nodo("a", "Abrir la web y comparar el documento", "principal");
      a.href = q.texto; a.target = "_blank"; a.rel = "noopener noreferrer";
      caja.append(nodo("p", "El código solo prueba a dónde lleva. El documento es auténtico si el que enseña esa web es idéntico al tuyo.", "nota"), a);
    } else if (!q.dominio) caja.append(nodo("p", "Si es el DNI del móvil (MiDNI), compruébalo con el lector de midni.gob.es: caduca en segundos.", "nota"));
    apuntar(`QR leído: ${q.dominio || "sin enlace"}${q.oficial ? " (oficial)" : ""}`);
    return caja;
  }));
}
$("qr-imagen").onchange = async (ev) => {
  const f = ev.target.files[0];
  if (!f) return;
  pararCamara(); $("error-qr").textContent = ""; $("qr-resultado").replaceChildren();
  try {
    const img = await imagenDeArchivo(f);
    const codigos = await leerQR(img, img.width, img.height);
    if (!codigos.length) throw new Error("No encuentro ningún código QR. Prueba con una foto más cerca y nítida.");
    pintarQR(codigos);
  } catch (e) { $("error-qr").textContent = e.message; }
  ev.target.value = "";
};
function pararCamara() {
  if (camara) camara.getTracks().forEach((t) => t.stop());
  camara = null; $("video").srcObject = null; $("video").hidden = true; $("qr-camara").textContent = "Usar la cámara";
}
$("qr-camara").onclick = async () => {
  if (camara) return pararCamara();
  $("error-qr").textContent = ""; $("qr-resultado").replaceChildren();
  try {
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") {
      throw new Error("Este navegador no permite acceder a la cámara. Elige una foto del código QR.");
    }
    const flujo = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } } });
    if ($("comprobar").hidden) return flujo.getTracks().forEach((t) => t.stop());
    camara = flujo; $("video").srcObject = flujo; $("video").hidden = false; $("qr-camara").textContent = "Parar la cámara";
    await $("video").play();
    while (camara === flujo) {
      const v = $("video"), codigos = v.videoWidth ? await leerQR(v, v.videoWidth, v.videoHeight, 960) : [];
      if (camara !== flujo) return;
      if (codigos.length) { pararCamara(); return pintarQR(codigos); }
      await new Promise((r) => setTimeout(r, 500));
    }
  } catch (e) {
    pararCamara();
    $("error-qr").textContent = e.name === "NotAllowedError" ? "No has dado permiso para usar la cámara." : e.name === "NotFoundError" ? "No encuentro ninguna cámara." : e.message;
  }
};

for (const z of document.querySelectorAll(".soltar")) {
  z.ondragover = () => z.classList.add("encima");
  z.ondragleave = z.ondrop = () => z.classList.remove("encima");
}
async function entrar() {
  try {
    token = (await api("/api/entrar", "")).token;
    mirar();
  } catch (e) { poner("error", e.message); }
}
entrar();
