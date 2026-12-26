"use strict";
(function (raiz) {
  const ascii = (texto) => Uint8Array.from(texto, (caracter) => caracter.charCodeAt(0));

  function crearDesdeJpegs(paginas) {
    if (!Array.isArray(paginas) || paginas.length < 1 || paginas.length > 20) {
      throw new Error("El PDF debe tener entre 1 y 20 páginas.");
    }

    const objetos = [];
    objetos.push([1, [ascii("<< /Type /Catalog /Pages 2 0 R >>")]]);
    const referencias = paginas.map((_, i) => `${3 + 3 * i} 0 R`).join(" ");
    objetos.push([2, [ascii(`<< /Type /Pages /Kids [${referencias}] /Count ${paginas.length} >>`)]]);
    let bytesJpeg = 0;

    paginas.forEach((pagina, i) => {
      const jpeg = pagina.bytes;
      const ancho = pagina.ancho, alto = pagina.alto;
      if (!(jpeg instanceof Uint8Array) || jpeg.length < 4
          || jpeg[0] !== 0xff || jpeg[1] !== 0xd8
          || jpeg[jpeg.length - 2] !== 0xff || jpeg[jpeg.length - 1] !== 0xd9) {
        throw new Error(`La imagen de la página ${i + 1} no es un JPEG válido.`);
      }
      if (jpeg.length > 5 * 1024 * 1024 || (bytesJpeg += jpeg.length) > 40 * 1024 * 1024) {
        throw new Error("Las fotos ocupan demasiado espacio. Reduce la cantidad de páginas e inténtalo de nuevo.");
      }
      if (!Number.isInteger(ancho) || !Number.isInteger(alto)
          || ancho < 1 || alto < 1 || ancho > 1800 || alto > 1800) {
        throw new Error(`La página ${i + 1} tiene dimensiones no admitidas.`);
      }

      const paginaId = 3 + 3 * i, imagenId = paginaId + 1, contenidoId = paginaId + 2;
      const anchoPapel = 595.28, altoPapel = 841.89;
      const escala = Math.min(anchoPapel / ancho, altoPapel / alto);
      const anchoDibujo = (ancho * escala).toFixed(3), altoDibujo = (alto * escala).toFixed(3);
      const x = ((anchoPapel - ancho * escala) / 2).toFixed(3);
      const y = ((altoPapel - alto * escala) / 2).toFixed(3);
      const contenido = ascii(`q ${anchoDibujo} 0 0 ${altoDibujo} ${x} ${y} cm /Im0 Do Q`);
      objetos.push([paginaId, [ascii(
        `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${anchoPapel} ${altoPapel}] `
        + `/Resources << /XObject << /Im0 ${imagenId} 0 R >> >> /Contents ${contenidoId} 0 R >>`
      )]]);
      objetos.push([imagenId, [
        ascii(`<< /Type /XObject /Subtype /Image /Width ${ancho} /Height ${alto} `
          + `/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`),
        jpeg,
        ascii("\nendstream"),
      ]]);
      objetos.push([contenidoId, [
        ascii(`<< /Length ${contenido.length} >>\nstream\n`), contenido, ascii("\nendstream"),
      ]]);
    });

    const partes = [ascii("%PDF-1.4\n%FirmaDNIe\n")], offsets = [0];
    let longitud = partes[0].length;
    for (const [identificador, cuerpo] of objetos) {
      offsets[identificador] = longitud;
      const inicio = ascii(`${identificador} 0 obj\n`);
      const fin = ascii("\nendobj\n");
      partes.push(inicio, ...cuerpo, fin);
      longitud += inicio.length + cuerpo.reduce((n, parte) => n + parte.length, 0) + fin.length;
    }
    const inicioXref = longitud;
    let xref = `xref\n0 ${objetos.length + 1}\n0000000000 65535 f \n`;
    for (let i = 1; i <= objetos.length; i++) {
      if (!offsets[i]) throw new Error("No se pudo crear la tabla interna del PDF.");
      xref += `${"0".repeat(Math.max(0, 10 - String(offsets[i]).length))}${offsets[i]} 00000 n \n`;
    }
    xref += `trailer\n<< /Size ${objetos.length + 1} /Root 1 0 R >>\nstartxref\n${inicioXref}\n%%EOF\n`;
    partes.push(ascii(xref));
    longitud += partes[partes.length - 1].length;
    const pdf = new Uint8Array(longitud);
    let posicion = 0;
    for (const parte of partes) {
      pdf.set(parte, posicion);
      posicion += parte.length;
    }
    return pdf;
  }

  raiz.FirmaPDF = { crearDesdeJpegs };
})(typeof window === "undefined" ? globalThis : window);
