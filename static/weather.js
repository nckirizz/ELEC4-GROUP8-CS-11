/* Weather card: server first, then Open-Meteo straight from the browser if the server is refused. */
const RAIN_MM_WARNING = 5;
const WX_CODES = {0:"Clear",1:"Mostly clear",2:"Partly cloudy",3:"Cloudy",45:"Fog",48:"Fog",51:"Light drizzle",53:"Drizzle",
  55:"Heavy drizzle",61:"Light rain",63:"Rain",65:"Heavy rain",80:"Rain showers",81:"Rain showers",82:"Heavy showers",
  95:"Thunderstorm",96:"Thunderstorm",99:"Thunderstorm"};

// Plan B: ask Open-Meteo straight from the visitor's browser. The server's own request can be refused
// (HTTP 429) because Render shares its outgoing address with many apps, but each visitor has their own.
async function weatherFromBrowser() {
  const url = "https://api.open-meteo.com/v1/forecast?latitude=16.0214&longitude=120.2316&timezone=Asia%2FManila&forecast_days=7"
    + "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum";
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 5000);
  try {
    const res = await fetch(url, { signal: ctrl.signal });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const d = (await res.json()).daily;
    return { available: true, place: "Lingayen, Pangasinan", stale: false, viaBrowser: true,
      days: d.time.map((date, i) => ({ date, summary: WX_CODES[d.weather_code[i]] || "Mixed",
        high_c: d.temperature_2m_max[i], low_c: d.temperature_2m_min[i],
        rain_mm: d.precipitation_sum[i] || 0, rainy: (d.precipitation_sum[i] || 0) >= RAIN_MM_WARNING })) };
  } finally { clearTimeout(timer); }
}

const WX_ICON = (s) => /thunder/i.test(s) ? "\u26C8\uFE0F" : /rain|shower|drizzle/i.test(s) ? "\uD83C\uDF27\uFE0F" : /fog/i.test(s) ? "\uD83C\uDF2B\uFE0F"
  : /^cloudy/i.test(s) ? "\u2601\uFE0F" : /partly/i.test(s) ? "\u26C5" : /mostly clear/i.test(s) ? "\uD83C\uDF24\uFE0F" : "\u2600\uFE0F";
let MY_DAYS = new Set();

function showWeather(w, sfx) {
  sfx = sfx || "";
  const el = (id) => $(id + sfx), today = $("wx-today" + sfx);
  if (!w.available) {
    el("wx").innerHTML = ""; if (today) today.hidden = true;
    el("wx-note").textContent = w.message || "Weather is not available right now. The rest of the system is not affected.";
    return;
  }
  el("wx-place").textContent = "(" + w.place + ")";
  const dayName = (d) => new Date(d.date + "T00:00").toLocaleDateString("en-PH", { weekday: "short" });
  const t = w.days[0];
  if (today) {
  today.hidden = false;
  today.className = "wx-today" + (t.rainy ? " wet" : "");
  today.innerHTML = `<span class="big">${WX_ICON(t.summary)}</span>
    <div><div class="temp">${esc(Math.round(t.high_c))}&deg;C</div><small>Today: ${esc(t.summary)}, low ${esc(Math.round(t.low_c))}&deg;C</small></div>
    <div class="tip"><b>${t.rainy ? "Expect wet waste today" : "Good day for collection"}</b>
      ${t.rainy ? "Rain " + esc(t.rain_mm) + " mm: bring a raincoat, load biodegradables first, and keep recyclables covered."
                : "No heavy rain expected (" + esc(t.rain_mm) + " mm). Bring water and start early before the heat."}</div>`;
  }
  el("wx").innerHTML = w.days.slice(today ? 1 : 0).map((d) =>
    `<div class="${d.rainy ? "rain " : ""}${MY_DAYS.has(dayName(d)) ? "mine" : ""}"><b>${esc(dayName(d))} ${esc(new Date(d.date + "T00:00").getDate())}</b>
     <span class="ico">${WX_ICON(d.summary)}</span>${esc(Math.round(d.high_c))}&deg; <small>${esc(Math.round(d.low_c))}&deg; &middot; ${esc(d.rain_mm)} mm</small></div>`).join("");
  const wet = w.days.filter((d) => d.rainy).length;
  el("wx-note").textContent = (MY_DAYS.size ? "Green underline = a day you have a route. " : "")
    + (wet ? wet + " wet day(s) this week: schedule biodegradable pickups early, wet waste is heavier. " : "No heavy rain expected this week. ")
    + (w.stale ? "Showing the last saved forecast. " : "") + (w.viaBrowser ? "Loaded directly from Open-Meteo." : "");
}

async function loadWeather(sfx) {
  let w;
  try { w = await getJSON("/api/weather"); } catch (e) { w = { available: false }; }
  if (!w.available) {
    try { w = await weatherFromBrowser(); } catch (e) { /* keep the friendly message */ }
  }
  showWeather(w, sfx);
}

