import { money } from "@/lib/format";
import type { Libro } from "@/lib/libros";

const LOGO_URL = "/img/logo.png";
const LOGO_RATIO = 2013 / 1083;

function cargarImagenDataUrl(url: string): Promise<string | null> {
  return new Promise((resolve) => {
    const imagen = new Image();
    imagen.crossOrigin = "anonymous";
    imagen.onload = () => {
      try {
        const canvas = document.createElement("canvas");
        canvas.width = imagen.naturalWidth;
        canvas.height = imagen.naturalHeight;
        const contexto = canvas.getContext("2d");
        if (!contexto) {
          resolve(null);
          return;
        }
        contexto.drawImage(imagen, 0, 0);
        resolve(canvas.toDataURL("image/png"));
      } catch {
        resolve(null);
      }
    };
    imagen.onerror = () => resolve(null);
    imagen.src = url;
  });
}

function fechaLarga(): string {
  try {
    return new Intl.DateTimeFormat("es-CU", {
      day: "2-digit",
      month: "long",
      year: "numeric",
    }).format(new Date());
  } catch {
    return new Date().toLocaleDateString();
  }
}

function precioMonedaNacional(libro: Libro): string {
  const valor = libro.precio_cup_referencia ?? libro.precio ?? 0;
  return money(valor, "CUP");
}

export async function descargarPdfLibros(
  libros: Libro[],
  nombreArchivo = "catalogo-libros",
): Promise<void> {
  const [{ jsPDF }, autoTableModule] = await Promise.all([
    import("jspdf"),
    import("jspdf-autotable"),
  ]);
  const autoTable = autoTableModule.default;

  const doc = new jsPDF({ orientation: "portrait", unit: "pt", format: "a4" });
  const anchoPagina = doc.internal.pageSize.getWidth();
  const altoPagina = doc.internal.pageSize.getHeight();

  const logo = await cargarImagenDataUrl(LOGO_URL);
  const logoAlto = 46;
  const logoAncho = logoAlto * LOGO_RATIO;

  if (logo) {
    doc.addImage(logo, "PNG", 40, 32, logoAncho, logoAlto);
  }

  const textoX = logo ? 40 + logoAncho + 18 : 40;

  doc.setFont("helvetica", "bold");
  doc.setFontSize(17);
  doc.setTextColor(30, 58, 138);
  doc.text("Vargas Editorial", textoX, 52);

  doc.setFont("helvetica", "normal");
  doc.setFontSize(11);
  doc.setTextColor(100, 116, 139);
  doc.text("Catálogo de libros", textoX, 69);
  doc.setFontSize(9);
  doc.text(`Generado el ${fechaLarga()}`, textoX, 83);

  doc.setDrawColor(59, 130, 246);
  doc.setLineWidth(1.5);
  doc.line(40, 98, anchoPagina - 40, 98);

  const filas = libros.map((libro) => [
    libro.titulo || "—",
    libro.autor || "—",
    precioMonedaNacional(libro),
  ]);

  autoTable(doc, {
    startY: 112,
    head: [["Título", "Autor", "Precio (MN)"]],
    body: filas,
    theme: "grid",
    styles: {
      font: "helvetica",
      fontSize: 9,
      cellPadding: 5,
      textColor: [30, 41, 59],
      lineColor: [203, 213, 225],
      overflow: "linebreak",
    },
    headStyles: {
      fillColor: [59, 130, 246],
      textColor: 255,
      fontStyle: "bold",
      halign: "left",
    },
    alternateRowStyles: { fillColor: [239, 246, 255] },
    columnStyles: {
      0: { cellWidth: "auto" },
      1: { cellWidth: 150 },
      2: { cellWidth: 90, halign: "right" },
    },
    margin: { left: 40, right: 40 },
  });

  const totalPaginas = doc.getNumberOfPages();
  for (let pagina = 1; pagina <= totalPaginas; pagina += 1) {
    doc.setPage(pagina);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(148, 163, 184);
    doc.text(
      `Página ${pagina} de ${totalPaginas}`,
      anchoPagina - 40,
      altoPagina - 22,
      { align: "right" },
    );
  }

  doc.save(`${nombreArchivo}.pdf`);
}
