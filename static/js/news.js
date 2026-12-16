let _inited = false;
let _timer = null;

const elList = () => document.getElementById("newsList");

async function loadNews() {
  const list = elList();
  if (!list) return;

  try {
    const r = await fetch("/api/news", { cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);

    const data = await r.json();
    if (!Array.isArray(data)) return;

    list.innerHTML = "";

    data.forEach((item) => {
      const div = document.createElement("div");
      div.className = "news-item";
      div.textContent = "• " + (item.title || "");

      div.addEventListener("click", () => {
        if (item.link) {
          window.open(item.link, "_blank", "noopener");
        }
      });

      list.appendChild(div);
    });

  } catch (e) {
    console.warn("News load failed:", e);
    list.innerHTML = "<div class='news-item'>Nachrichten nicht verfügbar.</div>";
  }
}

export function initNews() {
  if (!elList()) return;
  if (_inited) return;
  _inited = true;

  loadNews();

  if (!_timer) {
    _timer = setInterval(loadNews, 600000); // 10 Minuten
  }
}