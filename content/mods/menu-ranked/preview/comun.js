// Piezas comunes de las maquetas: escala, barra superior e iconos secundarios.
// Los iconos son trazados de 24×24 pensados para pasarse tal cual a <Path Data="..."> en XAML.
const ICONOS = {
  aprender: "M3 5c3-1.5 6-1.5 9 0v14c-3-1.5-6-1.5-9 0zM21 5c-3-1.5-6-1.5-9 0v14c3-1.5 6-1.5 9 0z",
  coop: "M8 11a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7zm8 0a3 3 0 1 1 0-6 3 3 0 0 1 0 6zM1 20c0-4 3-6 7-6s7 2 7 6zm15-6c4 0 7 2 7 6h-6c0-2-.4-4-1-6z",
  editor: "M14 3l7 7-3 3-2-2-9 9-3-3 9-9-2-2z",
  mods: "M4 8h4a2.5 2.5 0 1 1 5 0h4v4a2.5 2.5 0 1 1 0 5v4h-4a2.5 2.5 0 1 0-5 0H4v-4a2.5 2.5 0 1 0 0-5z",
  contenido: "M12 2l3 6.5 7 .8-5.2 4.8 1.5 7L12 17.6 5.7 21.1l1.5-7L2 9.3l7-.8z",
  salir: "M11 2h2v10h-2zM6.3 5.3l1.4 1.4A7 7 0 1 0 16.3 6.7l1.4-1.4A9 9 0 1 1 6.3 5.3z",
  opciones: "M10 2h4l.6 3 2.4 1.4 2.9-1 2 3.4-2.3 2v2.4l2.3 2-2 3.4-2.9-1-2.4 1.4-.6 3h-4l-.6-3L7 17.6l-2.9 1-2-3.4 2.3-2v-2.4l-2.3-2 2-3.4 2.9 1L9.4 5zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  xbox: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 4c2 0 4 2 5 3-2-1-4 1-5 3-1-2-3-4-5-3 1-1 3-3 5-3zm-6 5c2 0 5 4 6 6-2 2-4 3-6 2-2-2-1-6 0-8zm12 0c1 2 2 6 0 8-2 1-4 0-6-2 1-2 4-6 6-6z",
  noticias: "M4 4h16v16H4zm2 2v12h12V6zm2 2h8v2H8zm0 4h8v2H8z",
  invitar: "M3 5h18v14H3zm2 2v.5l7 5 7-5V7z",
};

// Los secundarios, en el orden del menú original. "nombre" = x:Name del botón en el XAML.
const SECUNDARIOS = [
  { id: "aprender", tip: "Aprende a jugar", nombre: "ButtonLearnDialog" },
  { id: "coop", tip: "Campañas cooperativas", nombre: "ButtonCoop" },
  { id: "editor", tip: "Editores", nombre: "ButtonEditor" },
  { id: "mods", tip: "Mods", nombre: "ButtonMods" },
  { id: "contenido", tip: "Más contenido", nombre: "ButtonMoreContent", nuevo: true },
];

const svg = (id) => `<svg viewBox="0 0 24 24"><path d="${ICONOS[id]}"/></svg>`;

function dock(el) {
  const sep = el.dataset.sep !== "no";
  el.innerHTML = SECUNDARIOS.map((s) =>
    `<div class="ico" title="${s.nombre}">${svg(s.id)}<span class="tip">${s.tip}</span>${s.nuevo ? '<span class="nuevo">NUEVO</span>' : ""}</div>`
  ).join("") + (sep ? '<div class="sep"></div>' : "") +
    `<div class="ico salir" title="ButtonExit">${svg("salir")}<span class="tip">Salir</span></div>`;
}

function barra(el) {
  el.innerHTML = `
    <div class="iconos2">
      <div class="mini" title="ButtonOptionsDialog">${svg("opciones")}</div>
      <div class="mini" title="ButtonLogin">${svg("xbox")}</div>
      <div class="mini" title="ButtonNews">${svg("noticias")}</div>
      <div class="mini" title="ButtonInvite">${svg("invitar")}</div>
    </div>
    <div class="avatar" title="ButtonImage / UserIcon">🐑</div>
    <div class="quien">
      <div class="nombre" title="ButtonPlayerStats">ZOEN</div>
      <div class="monedas"><span>⚔ 27</span><span>🥩 14</span><span>🪵 9</span><span>🪙 4</span><span>⬢ 0</span></div>
      <div class="estado" title="TextBlockXboxTag">Aún no inicias sesión en Xbox Network</div>
    </div>`;
}

function escalar() {
  const e = document.querySelector(".escenario");
  const k = Math.min(innerWidth / 1920, innerHeight / 1080);
  e.style.transform = `scale(${k})`;
}

document.querySelectorAll("[data-dock]").forEach(dock);
document.querySelectorAll("[data-barra]").forEach(barra);
addEventListener("resize", escalar);
escalar();
