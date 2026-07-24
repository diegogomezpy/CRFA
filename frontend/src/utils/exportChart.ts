// Rasterize a rendered Recharts SVG chart to a downloadable PNG.
//
// An <svg> loaded as an <img> renders in isolation: external CSS and CSS
// variables (var(--border), themed text colors) are NOT applied. So we clone the
// live SVG and inline its on-screen computed styles first, then rasterize onto a
// canvas over a theme-matched background. Recharts draws its legend as sibling
// HTML (outside the SVG), so we redraw it from the series data.

const STYLE_PROPS = [
  "fill", "fill-opacity", "stroke", "stroke-width", "stroke-dasharray",
  "stroke-opacity", "stroke-linecap", "stroke-linejoin", "opacity",
  "color", "font-family", "font-size", "font-weight", "text-anchor",
];

function inlineStyles(src: Element, clone: Element): void {
  const cs = getComputedStyle(src);
  const decl = STYLE_PROPS.map((p) => `${p}:${cs.getPropertyValue(p)}`).join(";");
  const prev = clone.getAttribute("style");
  clone.setAttribute("style", prev ? `${prev};${decl}` : decl);
  for (let i = 0; i < src.children.length; i++) {
    inlineStyles(src.children[i], clone.children[i]);
  }
}

function pageBackground(): string {
  const body = getComputedStyle(document.body).backgroundColor;
  if (body && body !== "transparent" && body !== "rgba(0, 0, 0, 0)") return body;
  return getComputedStyle(document.documentElement).getPropertyValue("--bg").trim() || "#ffffff";
}

export interface LegendItem { name: string; color: string; }

function drawLegend(
  ctx: CanvasRenderingContext2D, legend: LegendItem[],
  width: number, height: number, textColor: string,
): void {
  ctx.font = "12px system-ui, -apple-system, 'Segoe UI', sans-serif";
  ctx.textBaseline = "middle";
  const swatch = 16, gap = 6, itemGap = 20;
  const widths = legend.map((l) => swatch + gap + ctx.measureText(l.name).width);
  const total = widths.reduce((a, b) => a + b, 0) + itemGap * (legend.length - 1);
  let x = Math.max(8, (width - total) / 2);
  const y = height - 11;
  for (let i = 0; i < legend.length; i++) {
    ctx.strokeStyle = legend[i].color;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + swatch, y);
    ctx.stroke();
    ctx.fillStyle = textColor;
    ctx.fillText(legend[i].name, x + swatch + gap, y);
    x += widths[i] + itemGap;
  }
}

/** Export the first <svg> inside `container` as a downloaded PNG. */
export async function downloadChartPng(
  container: HTMLElement,
  filename: string,
  opts: { legend?: LegendItem[]; scale?: number } = {},
): Promise<void> {
  const { legend = [], scale = 2 } = opts;
  // Recharts tags both the chart and each legend icon as <svg class="recharts-surface">,
  // so pick the largest svg — the chart — rather than the first in DOM order.
  const svgs = Array.from(container.querySelectorAll("svg"));
  if (svgs.length === 0) throw new Error("no chart to export");
  const svg = svgs.reduce((best, s) => {
    const a = s.getBoundingClientRect();
    const b = best.getBoundingClientRect();
    return a.width * a.height > b.width * b.height ? s : best;
  }, svgs[0]);

  const rect = svg.getBoundingClientRect();
  const width = Math.ceil(rect.width);
  const height = Math.ceil(rect.height);

  const clone = svg.cloneNode(true) as SVGSVGElement;
  inlineStyles(svg, clone);
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");

  const svgStr = new XMLSerializer().serializeToString(clone);
  const img = new Image();
  img.width = width;
  img.height = height;
  await new Promise<void>((resolve, reject) => {
    img.onload = () => resolve();
    img.onerror = () => reject(new Error("chart render failed"));
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svgStr);
  });

  const canvas = document.createElement("canvas");
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("canvas unsupported");
  ctx.scale(scale, scale);
  ctx.fillStyle = pageBackground();
  ctx.fillRect(0, 0, width, height);
  ctx.drawImage(img, 0, 0, width, height);
  if (legend.length) {
    drawLegend(ctx, legend, width, height, getComputedStyle(container).color || "#333");
  }

  const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, "image/png"));
  if (!blob) throw new Error("PNG encoding failed");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
