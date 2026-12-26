"use strict";
/* Adapta el panel al móvil. Se carga antes que app.js y cambia el servidor local por el puente con la app (Puente). */
const movil = (() => {
  const real = window.fetch.bind(window), pendientes = new Map(), TROZO = 3 * 1024 * 1024;
  const $ = (id) => document.getElementById(id);
  const nodo = (tipo, texto, props) => Object.assign(document.createElement(tipo), { textContent: texto }, props);
  const json = (datos) => new Response(JSON.stringify(datos), { headers: { "Content-Type": "application/json" } });
  function dibujo(contenido, caja, clase) {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", caja); s.setAttribute("class", clase); s.setAttribute("aria-hidden", "true");
    s.innerHTML = contenido; // siempre dibujos escritos aquí, nunca datos
    return s;
  }
  let siguiente = 0;

  async function enviar(cuerpo) {
    const id = String(++siguiente), b = new Uint8Array(await new Response(cuerpo).arrayBuffer());
    for (let i = 0; i < b.length; i += TROZO) {
      let t = "";
      for (let j = i; j < Math.min(b.length, i + TROZO); j += 32768) t += String.fromCharCode(...b.subarray(j, Math.min(b.length, i + TROZO, j + 32768)));
      Puente.trozo(id, btoa(t));
    }
    return id;
  }
  async function pedir(ruta, cuerpo) {
    const id = await enviar(cuerpo);
    await new Promise((listo) => { pendientes.set(id, listo); Puente.pedir(id, ruta); });
    return real(`/movil/r/${id}`);
  }

  /* Catálogo: mismo filtro que buscar() en catalogo.py */
  let datos;
  const llano = (t) => t.toLowerCase().replace(/@/g, "a").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  async function organismos(buscar) {
    datos = datos || await (await real("/datos.json")).json();
    const palabras = llano(buscar.trim()).split(/[^a-z0-9]+/).filter(Boolean);
    return json({ comunidades: datos.comunidades, organismos: buscar.trim().length > 80 ? [] : datos.organismos.filter((f) => {
      const texto = llano([f.nombre, f.categoria, f.ambito, f.descripcion].join(" "));
      return palabras.every((p) => texto.includes(p));
    }) });
  }

  let paginas = 0;
  window.fetch = async (ruta, { method, body } = {}) => {
    const url = new URL(ruta, location.href);
    if (url.pathname === "/api/entrar") return json({ token: "" });
    if (url.pathname === "/api/biometria") return json({ id: null });
    if (url.pathname === "/api/organismos") return organismos(url.searchParams.get("buscar") || "");
    // La página se pinta con el visor del sistema: aquí no hace falta traer otra vez el PDF.
    if (url.pathname === "/api/documento" && method === "GET") return new Response("", { headers: { "Content-Type": "application/pdf" } });
    if (url.pathname === "/api/firmar" || url.pathname === "/api/pin") {
      const can = $(url.pathname === "/api/pin" ? "can-pin" : "can-firma");
      body = JSON.stringify({ ...JSON.parse(body), can: can.value });
      const r = await pedir(url.pathname, body);
      if (r.ok) for (const c of document.querySelectorAll(".can input")) c.value = "";
      return r;
    }
    const r = await pedir(url.pathname, body);
    if (url.pathname === "/api/documento" && r.ok) paginas = (await r.clone().json()).paginas;
    return r;
  };

  /* Los enlaces de descarga no funcionan en la app: se guardan con el selector de carpetas de Android. */
  const blobs = new Map(), crear = URL.createObjectURL.bind(URL), quitar = URL.revokeObjectURL.bind(URL);
  URL.createObjectURL = (b) => { const u = crear(b); blobs.set(u, b); return u; };
  URL.revokeObjectURL = (u) => { blobs.delete(u); quitar(u); };
  document.addEventListener("click", async (ev) => {
    const a = ev.target.closest("a[download]");
    if (!a || !blobs.has(a.href)) return;
    ev.preventDefault();
    Puente.guardar(await enviar(blobs.get(a.href)), a.download);
  });

  /* Visor: Android no enseña PDF dentro de una página, así que se ven sus páginas como imágenes. */
  const visor = nodo("div", "", { id: "visor", tabIndex: 0 });
  visor.setAttribute("role", "region");
  visor.setAttribute("aria-label", "Documento que vas a firmar");
  const vaciar = visor.removeAttribute.bind(visor);
  visor.removeAttribute = (n) => { if (n === "src") visor.replaceChildren(); else vaciar(n); };
  let vez = 0;
  Object.defineProperty(visor, "src", { set() {
    vez++;
    visor.replaceChildren(...Array.from({ length: paginas }, (_, i) => nodo("img", "", { loading: "lazy", alt: `Página ${i + 1} de ${paginas}`, src: `/movil/pagina/${i}?${vez}` })));
    visor.scrollTop = 0;
  } });
  $("visor").replaceWith(visor);

  /* Número CAN: abre el canal inalámbrico con el DNI. */
  for (const [form, pin, id] of [["form-firma", "caja-pin", "can-firma"], ["form-pin", null, "can-pin"]]) {
    const caja = nodo("label", "Número CAN ", { className: "can", hidden: true });
    const campo = nodo("input", "", { id, type: "text", inputMode: "numeric", pattern: "[0-9]{6}", maxLength: 6, autocomplete: "off", title: "6 números" });
    caja.append(campo, nodo("span", "6 números, en la parte delantera del DNI, abajo a la derecha.", { className: "nota" }));
    if (pin) $(pin).before(caja); else $(form).prepend(caja);
  }
  const tarjeta = $("tarjeta");
  function pintarCan() {
    const nfc = tarjeta.value === "nfc";
    for (const c of document.querySelectorAll(".can")) { c.hidden = !nfc; c.querySelector("input").required = nfc; }
  }
  new MutationObserver(pintarCan).observe(tarjeta, { childList: true });
  tarjeta.addEventListener("change", pintarCan);

  /* Aviso a pantalla completa mientras se lee el DNI */
  const capa = nodo("dialog", "", { id: "acercar" });
  const titulo = nodo("h2", ""), texto = nodo("p", ""), cancelar = nodo("button", "Cancelar", { type: "button", className: "enlace" });
  capa.setAttribute("aria-live", "assertive");
  capa.append(dibujo('<g fill="none" stroke="var(--tinta)" stroke-width="4"><rect x="38" y="14" width="50" height="92" rx="10"/><path d="M57 96h12"/></g><g transform="rotate(-8 60 60)"><rect x="16" y="42" width="62" height="40" rx="6" fill="var(--panel)"/><rect x="24" y="52" width="13" height="19" rx="2" fill="#fff"/><rect x="44" y="54" width="12" height="10" rx="2" fill="#ffd23f"/></g><g fill="none" stroke="var(--rosa)" stroke-width="5" stroke-linecap="round"><path class="onda" d="M95 46q9 14 0 28"/><path class="onda" d="M105 38q14 22 0 44"/></g>', "0 0 120 120", "movil-nfc"), titulo, texto, cancelar);
  document.body.append(capa);
  cancelar.onclick = () => Puente.cancelar();
  capa.addEventListener("cancel", (ev) => { ev.preventDefault(); if (!cancelar.hidden) Puente.cancelar(); });
  function aviso(paso) {
    if (!paso) { if (capa.open) capa.close(); return; }
    titulo.textContent = paso === "acerca" ? "Acerca el DNI" : "Leyendo el DNI…";
    texto.textContent = paso === "acerca" ? "Apóyalo en la parte de atrás del móvil y no lo muevas hasta que termine." : "No lo muevas ni lo saques. Puede tardar unos segundos.";
    cancelar.hidden = paso !== "acerca";
    if (!capa.open) capa.showModal();
  }

  /* Lo que en el móvil no existe o se dice de otra manera. Sin Internet: ni anulación ni catálogo en línea. */
  const enLinea = $("en-linea").closest("label"), abiertos = $("form-buscar-datos"); // app.js los usa: se ocultan, no se quitan
  enLinea.classList.add("no-movil");
  abiertos.classList.add("no-movil");
  enLinea.after(nodo("p", "Esta app no tiene acceso a Internet: no puede preguntar si el DNI está anulado. Para eso, usa la versión de ordenador.", { className: "nota" }));
  abiertos.after(nodo("a", "Abrir el catálogo de datos.gob.es", { href: "https://datos.gob.es/es/catalogo", target: "_blank", rel: "noopener noreferrer", className: "principal" }));
  // Va dentro de una caja porque app.js cambia las clases de estos elementos: título, texto, estado, botón, error y nota.
  const bio = nodo("div", "", { className: "no-movil" }), titulo2 = $("bio-estado").previousElementSibling.previousElementSibling;
  titulo2.before(bio);
  for (let i = 0; i < 6; i++) bio.append(bio.nextElementSibling);
  bio.before(nodo("p", "En el móvil te protege el bloqueo de pantalla. La app pide el PIN del DNI en cada firma y no lo guarda.", { className: "nota" }));
  for (let e = $("tecnico").nextElementSibling; e; e = e.nextElementSibling) e.classList.add("no-movil"); // API local: aquí no hay servidor
  $("ayuda").firstElementChild.after(
    nodo("h3", "Firmar con el móvil"),
    nodo("p", "Con un DNI 3.0 o 4.0 (los expedidos desde 2015) y un móvil con NFC no necesitas lector: apoya el DNI en la parte de atrás, sin funda, y no lo muevas. Cada móvil tiene la antena en un sitio; si no lo encuentra, muévelo despacio."),
    nodo("p", "También vale un lector USB de contacto conectado al móvil o la tableta con un adaptador USB-C (OTG). Aquí no hay que instalar controladores: lo que sigue sobre controladores es para la versión de ordenador."),
    nodo("p", "Lee el DNI con jMulticard, biblioteca libre del Gobierno de España (LGPL 2.1 o EUPL 1.1). También usa PdfBox-Android, ZXing (Apache 2.0) y BouncyCastle (MIT).", { className: "nota" }));
  $("releer").textContent = "Actualizar";
  $("firmar-pdf-escaneado").closest("section").lastElementChild.textContent = "Crear el PDF no lo firma ni lo convierte en documento oficial. Pulsa «Continuar para firmar» si quieres firmarlo con tu DNI.";
  for (const s of document.querySelectorAll(".soltar span")) if (s.textContent.includes("arrástralo")) s.textContent = "de tu móvil o tableta";

  /* Barra inferior: lo de cada día a la vista y el resto en «Más» */
  const raiz = document.documentElement, ICONOS = {
    firmar: '<path d="M4 20l1-5L16 4l4 4L9 19z M13 7l4 4"/>',
    escanear: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
    comprobar: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9.500-4.500-1.500-8-4.500-8-9.500V6z M8.500 12l2.500 2.500 4.500-5"/>',
    tramites: '<path d="M3 9l9-5 9 5z M5 20h14 M7 10v7 M12 10v7 M17 10v7"/>',
    claves: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9 M16 7l3 3"/>',
    pin: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    detalles: '<path d="M4 6h16 M4 12h16 M4 18h10"/>',
    ayuda: '<circle cx="12" cy="12" r="9"/><path d="M9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.700.400-1 .900-1 1.700 M12 17v.010"/>',
    mas: '<path d="M4 7h16 M4 12h16 M4 17h16"/>',
  };
  const icono = (n) => dibujo(ICONOS[n], "0 0 24 24", "icono");
  const barra = nodo("div", "", { className: "barra" }), nav = document.querySelector("nav");
  const mas = nodo("dialog", "", { id: "mas" }), otras = nodo("nav", ""), abrirMas = nodo("button", "", { type: "button" });
  const cerrar = nodo("button", "Cerrar", { type: "button", className: "enlace cerrar" });
  const boton = (vista, texto, detalle) => {
    const b = nav.querySelector(`[data-vista=${vista}]`) || otras.querySelector(`[data-vista=${vista}]`);
    b.textContent = ""; // sin replaceChildren: en WebView antiguos lo añade app.js, que carga después
    b.append(icono(vista), nodo("span", texto));
    if (detalle) b.append(nodo("small", detalle));
    b.addEventListener("click", () => {
      raiz.dataset.vista = vista;
      if (mas.open) mas.close();
      if (detalle) abrirMas.setAttribute("aria-current", "true"); else abrirMas.removeAttribute("aria-current");
      window.scrollTo(0, 0);
    });
    return b;
  };
  otras.setAttribute("aria-label", "Más secciones");
  mas.setAttribute("aria-label", "Más secciones");
  otras.append(boton("ayuda", "Ayuda", "Cómo firmar y qué hacer si algo falla"), boton("claves", "Claves", "Consigue tu PIN, Cl@ve o certificado"),
    boton("pin", "Seguridad", "Cambia el PIN de tu DNI"), boton("detalles", "Actividad", "Lo que has hecho y datos técnicos"));
  nav.append(boton("escanear", "Foto"), boton("comprobar", "Comprobar"), boton("firmar", "Firmar"), boton("tramites", "Trámites"));
  abrirMas.append(icono("mas"), nodo("span", "Más"));
  abrirMas.setAttribute("aria-haspopup", "dialog");
  abrirMas.onclick = () => mas.showModal();
  cerrar.onclick = () => mas.close();
  mas.onclick = (ev) => { if (ev.target === mas) mas.close(); }; // tocar fuera
  mas.append(nodo("h2", "Más"), otras, cerrar);
  barra.append(nav, abrirMas);
  document.body.append(barra, mas);
  raiz.dataset.vista = "firmar";

  /* Pasos de la firma, según lo que app.js tenga a la vista */
  const pasos = nodo("ol", "", { className: "pasos" });
  pasos.append(...["Elige", "Revisa y firma", "Guarda"].map((t) => nodo("li", t)));
  $("firmar").firstElementChild.after(pasos);
  function pintarPasos() {
    const n = !$("hecho").hidden ? 2 : !$("paso-firma").hidden ? 1 : 0;
    const paso = ["elige", "revisa", "hecho"][n];
    [...pasos.children].forEach((li, i) => {
      li.classList.toggle("hecho", i < n);
      if (i === n) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    if (raiz.dataset.paso === paso) return;
    raiz.dataset.paso = paso;
    window.scrollTo(0, 0);
  }
  for (const id of ["hecho", "paso-firma"]) new MutationObserver(pintarPasos).observe($(id), { attributeFilter: ["hidden"] });
  pintarPasos();

  /* Las ondas de seguridad del DNI, en la tarjeta, el fondo y el sello */
  const ondas = (n, ancho, alto, color) => Array.from({ length: n }, (_, i) => {
    let d = "";
    for (let x = 0; x <= ancho; x += 6) d += `${x ? "L" : "M"}${x} ${(alto / 2 + Math.sin(x / 27 + i * .16) * (i - n / 2) * alto / n + Math.sin(x / 61) * alto / 7).toFixed(1)}`;
    return `<path d="${d}" fill="none" stroke="${color}" stroke-width=".8"/>`;
  }).join("");
  document.querySelector(".dni").prepend(dibujo(ondas(20, 240, 150, "#e58bb0") + `<g transform="matrix(-1 0 0 1 240 0)">${ondas(20, 240, 150, "#6cc3c6")}</g>`, "0 0 240 150", "trama"));
  const fondo = dibujo(ondas(22, 402, 340, "var(--panel-linea)"), "0 0 400 340", "fondo-trama");
  fondo.setAttribute("preserveAspectRatio", "none");
  $("dispositivo").prepend(fondo);
  const petalos = Array.from({ length: 12 }, (_, i) => `<ellipse cx="66" cy="66" rx="62" ry="30" transform="rotate(${i * 15} 66 66)" fill="none" stroke="var(--rosa)" stroke-width="1.500"/>`).join("");
  $("hecho").prepend(dibujo(`${petalos}<circle cx="66" cy="66" r="36" fill="var(--accion)"/><path class="marca-ok" pathLength="1" d="M50 67l12 12 21-25"/>`, "0 0 132 132", "sello"));

  /* Con el teclado abierto se esconde la barra (movil.css) */
  const seEscribe = (e) => e.matches("input:not([type=checkbox]):not([type=file])");
  document.addEventListener("focusin", (ev) => raiz.classList.toggle("escribiendo", seEscribe(ev.target)));
  document.addEventListener("focusout", () => raiz.classList.remove("escribiendo"));

  /* Botón Atrás: cierra lo abierto o vuelve a Firmar. Devuelve false si ya no queda nada que cerrar. */
  function atras() {
    if (capa.open) { if (!cancelar.hidden) Puente.cancelar(); return true; }
    if (mas.open) { mas.close(); return true; }
    if (raiz.dataset.vista === "firmar") return false;
    nav.querySelector("[data-vista=firmar]").click();
    return true;
  }

  return { listo(id) { pendientes.get(id)(); pendientes.delete(id); }, aviso, atras };
})();
window.movil = movil;
