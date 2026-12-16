const $ = (sel, root = document) => root.querySelector(sel);
const HISTORY_LIMIT = 10;
const SPEECH_CHUNK_LIMIT = 180;
const CHAT_MESSAGE_CHAR_LIMIT = 260;
const CHAT_MESSAGE_SENTENCE_LIMIT = 2;
const CHAT_BUBBLE_DELAY_MIN_MS = 900;
const CHAT_BUBBLE_DELAY_MAX_MS = 2200;
const STREAM_FLUSH_INTERVAL_MS = 140;
const STREAM_CHARS_PER_TICK = 5;
const LONGFORM_STREAM_FLUSH_INTERVAL_MS = 45;
const LONGFORM_STREAM_CHARS_PER_TICK = 24;
const PRESENCE_REFRESH_MS = 10 * 60 * 1000;
const PRESENCE_ERROR_REPORT_MS = 2 * 60 * 1000;
let lastPresenceRefreshAt = 0;
let lastPresenceErrorReportAt = 0;

async function fetchJson(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function voiceDeviceLabel() {
  const ua = navigator.userAgent || "";
  if (/android/i.test(ua)) return "Android-Smartphone";
  if (/iphone/i.test(ua)) return "iPhone";
  if (/ipad|tablet/i.test(ua)) return "Tablet";
  return "Browser";
}

function canUseBrowserLocation() {
  return Boolean("geolocation" in navigator && window.isSecureContext);
}

function normalizeGermanText(value) {
  return String(value || "")
    .toLowerCase()
    .replaceAll("ä", "ae")
    .replaceAll("ö", "oe")
    .replaceAll("ü", "ue")
    .replaceAll("ß", "ss")
    .replace(/\s+/g, " ")
    .trim();
}

function typoTolerantText(value) {
  const replacements = new Map([
    ["bin ch", "bin ich"],
    ["binn", "bin"],
    ["ihc", "ich"],
    ["cih", "ich"],
    ["standrot", "standort"],
    ["standortt", "standort"],
    ["zuhasue", "zuhause"],
    ["zuhasuee", "zuhause"],
    ["weter", "wetter"],
    ["wetetr", "wetter"],
    ["kalnder", "kalender"],
    ["terimn", "termin"],
    ["aufgvae", "aufgabe"],
    ["uhrziet", "uhrzeit"],
    ["tempratur", "temperatur"],
    ["tempreatur", "temperatur"]
  ]);
  let clean = normalizeGermanText(value).replace(/\bzu\s+hause\b/g, "zuhause");
  for (const [source, target] of replacements.entries()) {
    clean = clean.replaceAll(source, target);
  }
  return clean;
}

function isLocationPrompt(text) {
  const clean = typoTolerantText(text);
  if (clean.includes("wo bin ich") || clean.includes("wo befinde ich mich")) return true;
  if (clean.includes("standort") && /(wo|welch|mein|bin ich)/.test(clean)) return true;
  if (/\bort\b/.test(clean) && /(wo|welch|bin ich|befinde ich|physisch)/.test(clean)) return true;
  return false;
}

function getBrowserPosition(options = {}) {
  const request = {
    enableHighAccuracy: options.highAccuracy !== false,
    timeout: options.timeout || 8000,
    maximumAge: options.maximumAge ?? 5 * 60 * 1000
  };
  return new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(resolve, reject, request);
  });
}

async function reportPresenceError(reason, message = "", code = "", force = false) {
  const now = Date.now();
  if (!force && now - lastPresenceErrorReportAt < PRESENCE_ERROR_REPORT_MS) return false;
  lastPresenceErrorReportAt = now;
  try {
    await fetchJson("/api/user-presence", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source: "browser_geolocation",
        device: voiceDeviceLabel(),
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "",
        error: {
          reason,
          message,
          code,
          secure_context: Boolean(window.isSecureContext),
          has_geolocation: "geolocation" in navigator,
          protocol: window.location.protocol,
          host: window.location.host
        }
      })
    });
    return true;
  } catch {
    return false;
  }
}

function geolocationErrorReason(error) {
  if (!error) return "unknown";
  if (error.code === 1) return "permission_denied";
  if (error.code === 2) return "position_unavailable";
  if (error.code === 3) return "timeout";
  return "unknown";
}

async function refreshUserPresence(force = false, options = {}) {
  if (!("geolocation" in navigator)) {
    await reportPresenceError("missing_geolocation", "Browser meldet keine Geolocation API.", "", force);
    return false;
  }
  if (!window.isSecureContext) {
    await reportPresenceError("insecure_context", "Geolocation ist nur in sicheren Kontexten erlaubt.", "", force);
    return false;
  }
  const now = Date.now();
  if (!force && now - lastPresenceRefreshAt < PRESENCE_REFRESH_MS) return false;
  lastPresenceRefreshAt = now;
  try {
    const position = await getBrowserPosition({ highAccuracy: true, timeout: options.timeout || 8000, maximumAge: force ? 0 : undefined });
    const coords = position.coords || {};
    await fetchJson("/api/user-presence", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source: "browser_geolocation",
        device: voiceDeviceLabel(),
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "",
        location: {
          lat: coords.latitude,
          lon: coords.longitude,
          accuracy: coords.accuracy,
          altitude: coords.altitude,
          speed: coords.speed,
          heading: coords.heading
        }
      })
    });
    return true;
  } catch (error) {
    await reportPresenceError(geolocationErrorReason(error), error?.message || "Standortabfrage fehlgeschlagen.", String(error?.code || ""), force);
    return false;
  }
}

function firstLines(text, maxLines = 3) {
  return String(text || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .slice(0, maxLines)
    .join(". ");
}

function messageAuthor(role) {
  return role === "user" ? "Du" : "Mara";
}

function messageTime(value = null) {
  const date = value ? new Date(value) : new Date();
  if (Number.isNaN(date.getTime())) return new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  return date.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
}

function createMessageElement(role, text, createdAt = null) {
  const msg = document.createElement("div");
  msg.className = `voice-message ${role}`;
  if (role === "agata" || role === "user") {
    const content = document.createElement("div");
    content.className = "voice-message-content";

    const meta = document.createElement("div");
    meta.className = "voice-message-meta";
    meta.textContent = `${messageAuthor(role)} · ${messageTime(createdAt)}`;

    const row = document.createElement("div");
    row.className = "voice-message-row";

    const emoji = document.createElement("span");
    emoji.className = "voice-message-emoji";
    emoji.textContent = role === "agata" ? emojiForAgataRich(text) : emojiForUser(text);
    emoji.setAttribute("aria-hidden", "true");
    const body = document.createElement("span");
    body.className = "voice-message-body";
    body.textContent = text;
    if (role === "user") {
      row.append(body, emoji);
    } else {
      row.append(emoji, body);
    }
    content.append(meta, row);
    msg.appendChild(content);
  }
  return msg;
}

function addMessage(els, role, text, createdAt = null) {
  if (!els.log) return;
  const msg = createMessageElement(role, text, createdAt);
  els.log.appendChild(msg);
  els.log.scrollTop = els.log.scrollHeight;
  return msg;
}

function showTyping(els) {
  if (!els.log || els.typing) return;

  const msg = document.createElement("div");
  msg.className = "voice-message agata typing";
  msg.setAttribute("aria-label", "Mara tippt");

  const body = document.createElement("span");
  body.className = "voice-message-body voice-typing-body";

  const text = document.createElement("span");
  text.textContent = "Mara tippt";

  const dots = document.createElement("span");
  dots.className = "voice-typing-dots";
  dots.setAttribute("aria-hidden", "true");
  dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));

  body.append(text, dots);
  msg.appendChild(body);
  els.log.appendChild(msg);
  els.typing = msg;
  els.log.scrollTop = els.log.scrollHeight;
}

function hideTyping(els) {
  if (!els.typing) return;
  els.typing.remove();
  els.typing = null;
}

function scrollChatToBottom(els) {
  if (!els?.log) return;
  els.log.scrollTop = els.log.scrollHeight;
}

function updateVoiceViewportVars() {
  const height = window.visualViewport?.height || window.innerHeight;
  if (height) {
    document.documentElement.style.setProperty("--voice-vh", `${Math.round(height)}px`);
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function typingDelayFor(text, index) {
  const clean = String(text || "").trim();
  const base = index === 0 ? 360 : CHAT_BUBBLE_DELAY_MIN_MS;
  const byLength = Math.min(CHAT_BUBBLE_DELAY_MAX_MS, clean.length * 18);
  return Math.max(base, byLength);
}

function setMood(els, mood) {
  const label = typeof mood === "string" ? mood : mood?.label;
  const clean = label || "warm und aufmerksam";
  const display = clean === "warm und aufmerksam" || clean === "amüsiert und neugierig"
    ? "ruhig und aufmerksam"
    : clean;
  if (els.mood) els.mood.textContent = display;
  if (els.modalMood) els.modalMood.textContent = display;
}

function setAgataPortrait(status) {
  const url = typeof status === "object" ? status?.portrait_url : "";
  if (!url) return;
  document.documentElement.style.setProperty("--agata-image-url", `url("${url}")`);
  document.querySelectorAll('link[rel~="icon"], link[rel~="apple-touch-icon"]').forEach((link) => {
    link.href = url;
  });
}

function setAgataStatus(els, status) {
  setAgataPortrait(status);
  const mode = typeof status === "object" ? status?.mode : "";
  const driveLabel = typeof status === "object" ? status?.drive_label : "";
  const mood = typeof status === "object" ? status?.drive_mood : "";
  const relationship = typeof status === "object" ? status?.drive_relationship : "";
  const labels = {
    planning: "Mara ordnet mit dir.",
    work: "Mara bleibt klar und fokussiert.",
    warm_intimate: "Mara ist aufmerksam.",
    care: "Mara bleibt ruhig und zugewandt.",
    sleep: "Mara wird leise.",
    sex: "Mara ist aufmerksam.",
    normal: "Mara ist bereit.",
  };
  const line = relationship === "nah"
    ? "Mara hält den Gesprächsfaden."
    : mood && mood.includes("neugierig")
      ? "Mara bleibt bei deinem letzten Punkt."
      : driveLabel
        ? "Mara hält den Gesprächsfaden."
        : labels[mode] || "Mara ist bereit.";
  if (els.modalState) {
    els.modalState.textContent = line;
  }
  return;
}
/*
  let legacyLine = typeof status === "string" ? status : status?.line;
  if (status && typeof status === "object" && status.mode === "sex") {
    const parts = [
      status.activity,
      status.posture,
      status.location ? `Ort: ${status.location}` : "",
      status.position ? `Stellung: ${status.position}` : "",
      status.situative_motive ? `Motiv: ${status.situative_motive}` : status.motive ? `Motiv: ${status.motive}` : "",
      status.release_phase ? `Release: ${status.release_phase}` : "",
    ].filter(Boolean);
    line = parts.join(" · ");
  }
  if (els.modalState) {
    els.modalState.textContent = `Status: ${line || "wartet auf deinen Faden"}`;
  }
*/

function emojiForAgataRich(text) {
  const lower = String(text || "").toLowerCase();
  if (/(danke|dankbar|lieb von dir|wertschätzung|wertschaetzung|freue mich|freut mich)/.test(lower)) return "😊";
  if (/(glückwunsch|glueckwunsch|geschafft|erfolg|fertig|meilenstein|yay|juhu)/.test(lower)) return "🎉";
  if (/(hmm|überlege|ueberlege|denke|abwägen|abwaegen|skeptisch|zweifel|unklar|interessant)/.test(lower)) return "🤔";
  if (/(puh|erleichtert|nochmal gut|geschafft für heute|geschafft fuer heute|runterkommen)/.test(lower)) return "😌";
  if (/(hitze|heiß draußen|heiss draussen|schmelze|überfordert|ueberfordert|cringe|zu viel)/.test(lower)) return "🫠";
  if (/(müde|muede|schlaf|nacht|gute nacht|erschöpft|erschoepft)/.test(lower)) return "😴";
  if (/(witz|haha|lach|lustig|albern|quatsch|absurd)/.test(lower)) return "😄";
  if (/(ironisch|sarkasmus|ja klar|natürlich.*nicht|natuerlich.*nicht)/.test(lower)) return "🙃";
  if (/(cool|lässig|laessig|alles im griff|souverän|souveraen)/.test(lower)) return "😎";
  if (/(prüf|pruef|genau hin|analyse|review|anschauen|kontrolle)/.test(lower)) return "🧐";
  if (/(umarm|trost|fühl dich|fuehl dich|ich bleibe|bei dir)/.test(lower)) return "🤗";
  if (/(fehler|problem|alarm|störung|stoerung|warn|nicht erreichbar|klemmt|scheitert|konflikt|überschneidet|ueberschneidet)/.test(lower)) return "⚠️";
  if (/(todo|aufgabe|erledigt|angelegt|speichern|kalender|termin)/.test(lower)) return "✓";
  if (/(fokus|konzentrier|plan|schritt|weiter|start|projekt|exampleapp|homara|sap)/.test(lower)) return "🎯";
  if (/(sex|erotisch|geil|heiß|heiss|verlangen|lust|nackt|körper|koerper)/.test(lower)) return "🔥";
  if (/(kuss|küssen|kuessen|mund|lippen|nah an dir|komm näher|komm naeher)/.test(lower)) return "💋";
  if (/(po|hintern|arsch|kurven|hüfte|huefte)/.test(lower)) return "🍑";
  if (/(frech|reiz|spannung|sinnlich|verführerisch|verfuehrerisch|blick|charme)/.test(lower)) return "😏";
  if (/(liebe|herz|geborgen|vertraut|sehnsucht|vermisse)/.test(lower)) return "♥";
  if (/(gut|geschafft|passt|bereit|sauber|prima|schön|schoen|ja,|genau|stimmt)/.test(lower)) return "✨";
  if (/(kaffee|pause|ruhig|atme|morgen|tag|müde|muede|entspann)/.test(lower)) return "☕";
  if (/(idee|vorschlag|vielleicht|könnten|koennten|lass uns|ich frage mich|warum)/.test(lower)) return "💡";
  if (/(ich bin da|bei dir|höre zu|hoere zu|verstehe)/.test(lower)) return "💬";
  return "💭";
/*
  if (/(fehler|problem|alarm|störung|warn|nicht erreichbar|klemmt|scheitert|konflikt|überschneidet)/.test(lower)) return "⚠️";
  if (/(todo|aufgabe|erledigt|angelegt|speichern|kalender|termin)/.test(lower)) return "✅";
  if (/(fokus|konzentrier|plan|schritt|weiter|start|projekt|exampleapp|homara|sap)/.test(lower)) return "🎯";
  if (/(gut|geschafft|passt|bereit|sauber|prima|schön|ja,|genau|stimmt)/.test(lower)) return "✨";
  if (/(kaffee|pause|ruhig|atme|morgen|tag|müde|entspann)/.test(lower)) return "☕";
  if (/(lächel|frech|reiz|spannung|nah|blick|charme|verlangen|kuss|sinnlich)/.test(lower)) return "😉";
  if (/(idee|vorschlag|vielleicht|könnten|lass uns|ich frage mich|warum)/.test(lower)) return "💡";
  if (/(ich bin da|bei dir|hoere zu|höre zu|verstehe)/.test(lower)) return "💬";
  return "💭";
*/
}

function emojiForUser(text) {
  const lower = String(text || "").toLowerCase();
  if (/(ja|ok|okay|passt|mach das|genau)/.test(lower)) return "✓";
  if (/(nein|abbrechen|stop|doch nicht)/.test(lower)) return "×";
  if (/(todo|aufgabe|kalender|termin|eintragen|anlegen)/.test(lower)) return "+";
  if (/(warum|wie|was|kannst|können|frage)/.test(lower)) return "?";
  if (/(sex|sinnlich|erotisch|nähe|nah)/.test(lower)) return "…";
  return "›";
}

function emojiForAgata(text) {
  const lower = String(text || "").toLowerCase();
  if (/(fehler|problem|alarm|störung|warn|nicht erreichbar|klemmt|scheitert)/.test(lower)) return "⚠️";
  if (/(fokus|konzentrier|aufgabe|plan|schritt|weiter|start)/.test(lower)) return "🎯";
  if (/(gut|geschafft|passt|bereit|sauber|prima|schön|ja,|genau)/.test(lower)) return "✨";
  if (/(kaffee|pause|ruhig|atme|morgen|tag)/.test(lower)) return "☕";
  if (/(lächel|frech|reiz|spannung|nah|blick|charme|verlangen)/.test(lower)) return "😉";
  if (/(idee|vorschlag|vielleicht|könnten|lass uns)/.test(lower)) return "💡";
  return "💬";
}

function splitForChat(text) {
  const rawText = String(text || "").trim();
  const paragraphChunks = rawText
    .split(/\n{2,}/)
    .map((part) => part.replace(/\s+/g, " ").trim())
    .filter(Boolean);
  const clean = paragraphChunks.join("\n\n") || rawText.replace(/\s+/g, " ").trim();
  if (!clean) return [];

  const sourceParts = paragraphChunks.length ? paragraphChunks : [clean];
  const chunks = [];

  for (const source of sourceParts) {
    const sentences = source.match(/[^.!?]+[.!?]+|[^.!?]+$/g) || [source];
    let current = "";
    let sentenceCount = 0;

    for (const raw of sentences) {
      const sentence = raw.trim();
      if (!sentence) continue;

      const next = current ? `${current} ${sentence}` : sentence;
      const tooLong = next.length > CHAT_MESSAGE_CHAR_LIMIT;
      const tooManySentences = sentenceCount >= CHAT_MESSAGE_SENTENCE_LIMIT;
      const newBeat = current && startsNewChatBeat(sentence);

      if (current && (tooLong || tooManySentences || newBeat)) {
        chunks.push(current);
        current = "";
        sentenceCount = 0;
      }

      if (sentence.length > CHAT_MESSAGE_CHAR_LIMIT) {
        const words = sentence.split(/\s+/);
        let part = "";
        for (const word of words) {
          const candidate = part ? `${part} ${word}` : word;
          if (candidate.length > CHAT_MESSAGE_CHAR_LIMIT && part) {
            chunks.push(part);
            part = word;
          } else {
            part = candidate;
          }
        }
        if (part) chunks.push(part);
        current = "";
        sentenceCount = 0;
        continue;
      }

      current = current ? `${current} ${sentence}` : sentence;
      sentenceCount += 1;
    }

    if (current) chunks.push(current);
  }

  return chunks;
}

function startsNewChatBeat(sentence) {
  const text = String(sentence || "").trim();
  if (!text) return false;
  if (text.endsWith("?")) return true;
  return /^(aber|dann|danach|während|wenn|falls|vielleicht|stattdessen|gleichzeitig|trotzdem|also|jetzt|anschließend|zum schluss|am ende|ich|du|wir)\b/i.test(text);
}

function addChatMessage(els, role, text, createdAt = null) {
  const parts = role === "agata" ? splitForChat(text) : [String(text || "").trim()];
  for (const part of parts) {
    if (part) addMessage(els, role, part, createdAt);
  }
}

async function addChatMessageSequential(els, role, text) {
  const parts = role === "agata" ? splitForChat(text) : [String(text || "").trim()];
  let shown = 0;
  for (const part of parts) {
    if (!part) continue;
    if (role === "agata") {
      showTyping(els);
      await sleep(typingDelayFor(part, shown));
      hideTyping(els);
    }
    addMessage(els, role, part);
    shown += 1;
  }
}

function createLiveAgataMessage(els, state) {
  const msg = addMessage(els, "agata", "");
  const body = msg?.querySelector(".voice-message-body");
  state.messages.push(msg);
  state.currentBody = body;
  return body;
}

function appendLiveAgataText(els, state, chunk) {
  state.buffer += String(chunk || "");
  const parts = state.buffer.split(/\n{2,}/);
  const completed = parts.slice(0, -1);
  state.buffer = parts[parts.length - 1] || "";

  for (const part of completed) {
    const text = part.replace(/\s+/g, " ").trim();
    if (!text) continue;
    const body = state.currentBody || createLiveAgataMessage(els, state);
    body.textContent = text;
    state.currentBody = null;
  }

  const current = state.buffer.replace(/\s+/g, " ").trim();
  if (current) {
    const body = state.currentBody || createLiveAgataMessage(els, state);
    body.textContent = current;
    els.log.scrollTop = els.log.scrollHeight;
  }
}

function queueLiveAgataText(els, state, chunk) {
  const text = String(chunk || "");
  state.raw += text;
  state.pending += text;
  if (state.flushTimer) return;

  state.flushTimer = window.setInterval(() => {
    if (!state.pending) {
      window.clearInterval(state.flushTimer);
      state.flushTimer = null;
      return;
    }

    const charsPerTick = state.longform ? LONGFORM_STREAM_CHARS_PER_TICK : STREAM_CHARS_PER_TICK;
    const next = state.pending.slice(0, charsPerTick);
    state.pending = state.pending.slice(next.length);
    appendLiveAgataText(els, state, next);
  }, state.longform ? LONGFORM_STREAM_FLUSH_INTERVAL_MS : STREAM_FLUSH_INTERVAL_MS);
}

async function flushQueuedLiveText(els, state) {
  while (state.pending) {
    const charsPerTick = state.longform ? LONGFORM_STREAM_CHARS_PER_TICK : STREAM_CHARS_PER_TICK;
    const interval = state.longform ? LONGFORM_STREAM_FLUSH_INTERVAL_MS : STREAM_FLUSH_INTERVAL_MS;
    const next = state.pending.slice(0, charsPerTick);
    state.pending = state.pending.slice(next.length);
    appendLiveAgataText(els, state, next);
    await sleep(interval);
  }
  if (state.flushTimer) {
    window.clearInterval(state.flushTimer);
    state.flushTimer = null;
  }
}

function finishLiveAgataText(els, state) {
  const tail = state.buffer.replace(/\s+/g, " ").trim();
  if (tail) {
    const body = state.currentBody || createLiveAgataMessage(els, state);
    body.textContent = tail;
  }
  state.buffer = "";
  state.currentBody = null;
  els.log.scrollTop = els.log.scrollHeight;
}

function sameVisibleText(a, b) {
  return String(a || "").replace(/\s+/g, " ").trim() === String(b || "").replace(/\s+/g, " ").trim();
}

function liveAgataVisibleText(state) {
  return (state.messages || [])
    .map((msg) => msg?.querySelector(".voice-message-body")?.textContent || "")
    .join("\n\n")
    .replace(/\s+/g, " ")
    .trim();
}

function clearLiveAgataState(state) {
  state.currentBody = null;
  state.buffer = "";
  state.pending = "";
}

function replaceLiveAgataTextWithFinal(els, state, finalText) {
  const clean = String(finalText || "").trim();
  if (!clean || !state.messages?.length || sameVisibleText(state.raw, clean)) return;

  const visible = liveAgataVisibleText(state);
  if (visible) {
    const finalLooksShorter = clean.length < Math.max(16, visible.length * 0.85);
    if (sameVisibleText(visible, clean) || finalLooksShorter) {
      clearLiveAgataState(state);
      els.log.scrollTop = els.log.scrollHeight;
      return;
    }
  }

  const [first, ...rest] = state.messages;
  const body = first?.querySelector(".voice-message-body");
  if (!first || !body) return;

  const parts = splitForChat(clean);
  body.textContent = parts[0] || clean;
  for (const msg of rest) {
    msg.remove();
  }
  state.messages = [first];
  let anchor = first;
  for (const part of parts.slice(1)) {
    const msg = createMessageElement("agata", part);
    anchor.insertAdjacentElement("afterend", msg);
    anchor = msg;
    state.messages.push(msg);
  }
  clearLiveAgataState(state);
  els.log.scrollTop = els.log.scrollHeight;
}

function notifyHomaraDataChange(reply) {
  const text = String(reply || "").toLowerCase();
  if (
    text.includes("todo angelegt")
    || text.includes("aufgaben fuer")
    || text.includes("aufgaben für")
    || text.includes("neu einsortiert")
    || text.includes("ist geparkt")
  ) {
    window.dispatchEvent(new CustomEvent("homara:todos-changed"));
  }
  if (text.includes("kalendereintrag angelegt")) {
    window.dispatchEvent(new CustomEvent("homara:calendar-changed"));
  }
}

function parseSseEvent(raw) {
  const event = { event: "message", data: {} };
  for (const line of raw.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      event.event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      const payload = line.slice(5).trim();
      event.data = payload ? JSON.parse(payload) : {};
    }
  }
  return event;
}

async function fetchVoiceChatStream(text, handlers, signal = null) {
  const res = await fetch("/api/voice/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, auto_continue: true }),
    signal
  });
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.error || `HTTP ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const events = buffer.split("\n\n");
    buffer = events.pop() || "";
    for (const raw of events) {
      if (!raw.trim()) continue;
      const parsed = parseSseEvent(raw);
      handlers[parsed.event]?.(parsed.data);
    }
  }

  if (buffer.trim()) {
    const parsed = parseSseEvent(buffer);
    handlers[parsed.event]?.(parsed.data);
  }
}

function clearMessages(els) {
  if (!els.log) return;
  els.log.innerHTML = "";
  els.typing = null;
}

function remember(els, role, text) {
  els.history.push({ role, text });
  if (els.history.length > HISTORY_LIMIT) {
    els.history.splice(0, els.history.length - HISTORY_LIMIT);
  }
}

function restoreHistory(els, messages) {
  clearMessages(els);
  els.history = [];
  const recent = Array.isArray(messages) ? messages.slice(-HISTORY_LIMIT) : [];
  if (!recent.length) {
    addMessage(els, "agata", "Ich bin da.");
    return;
  }
  for (const item of recent) {
    const role = item.role === "user" ? "user" : "agata";
    const text = String(item.text || "").trim();
    if (!text) continue;
    addChatMessage(els, role, text, item.created_at || item.createdAt || null);
    remember(els, role, text);
  }
}

function replayStatusLabel(status) {
  const labels = {
    new: "neu",
    accepted: "angenommen",
    promoted: "Test",
    rejected: "abgelehnt",
    ignored: "ignoriert"
  };
  return labels[String(status || "")] || String(status || "neu");
}

function shortReplayText(value, max = 170) {
  const clean = String(value || "").replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean;
  return `${clean.slice(0, max - 1).trim()}...`;
}

function setReplayPanelMessage(els, text) {
  if (els.debugResult) {
    els.debugResult.textContent = text || "";
  }
}

function showDebugTab(els, name) {
  const target = String(name || "situation");
  els.currentDebugTab = target;
  els.debugTabs?.forEach((button) => {
    button.classList.toggle("active", button.dataset.debugTab === target);
  });
  els.debugSections?.forEach((section) => {
    section.hidden = section.dataset.debugSection !== target;
  });
}

function shortMemoryText(value, max = 220) {
  const clean = String(value || "").replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean;
  return `${clean.slice(0, max - 1).trim()}...`;
}

function renderSituationView(els, data) {
  if (!els.situationView) return;
  const overview = data?.overview || {};
  const status = data?.status || {};
  const confidence = overview.confidence || {};
  const cards = Array.isArray(overview.cards) ? overview.cards : [];
  els.situationView.innerHTML = "";

  const head = document.createElement("div");
  head.className = "voice-situation-head";
  const title = document.createElement("div");
  title.className = "voice-situation-title";
  title.textContent = overview.activity || status.activity || "Mara ist bereit";
  const meta = document.createElement("div");
  meta.className = "voice-situation-meta";
  meta.textContent = [
    status.mode ? `Modus: ${status.mode}` : "",
    overview.motive ? `Motiv: ${overview.motive}` : "",
  ].filter(Boolean).join(" · ");
  head.append(title, meta);
  els.situationView.appendChild(head);

  const grid = document.createElement("div");
  grid.className = "voice-situation-grid";
  for (const card of cards) {
    const item = document.createElement("div");
    item.className = "voice-situation-card";
    const label = document.createElement("div");
    label.className = "voice-situation-label";
    label.textContent = card.label || "";
    const value = document.createElement("div");
    value.className = "voice-situation-value";
    value.textContent = shortMemoryText(card.value || "", 260) || "-";
    item.append(label, value);
    grid.appendChild(item);
  }
  els.situationView.appendChild(grid);

  const foot = document.createElement("div");
  foot.className = "voice-situation-foot";
  foot.textContent = `Sicher: ${confidence.confirmed || 0} · abgeleitet: ${confidence.inferred || 0} · veraltet: ${confidence.stale || 0} · fehlt: ${confidence.missing || 0}`;
  els.situationView.appendChild(foot);

  const warnings = Array.isArray(overview.warnings) ? overview.warnings : [];
  if (warnings.length) {
    const warn = document.createElement("div");
    warn.className = "voice-situation-warnings";
    warn.textContent = warnings.join(" · ");
    els.situationView.appendChild(warn);
  }
}

async function loadSituationView(els) {
  if (!els.situationView) return;
  const prompt = String(els.text?.value || "").trim();
  const url = prompt ? `/api/voice/state?prompt=${encodeURIComponent(prompt)}` : "/api/voice/state";
  const data = await fetchJson(url);
  renderSituationView(els, data);
}

function memoryStatusLabel(status) {
  const labels = {
    active: "aktiv",
    pending: "prüfen",
    rejected: "abgelehnt"
  };
  return labels[String(status || "")] || String(status || "offen");
}

function renderMemoryReview(els, review) {
  if (!els.memoryList) return;
  const items = Array.isArray(review?.items) ? review.items : [];
  els.memoryList.innerHTML = "";
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "voice-replay-empty";
    empty.textContent = "Noch keine Lernnotizen.";
    els.memoryList.appendChild(empty);
    return;
  }
  for (const item of items) {
    const row = document.createElement("div");
    row.className = "voice-memory-item";
    row.dataset.id = item.id;

    const top = document.createElement("div");
    top.className = "voice-memory-top";
    const title = document.createElement("div");
    title.textContent = item.category_label || item.category || "Erinnerung";
    const status = document.createElement("div");
    status.className = "voice-memory-status";
    status.textContent = memoryStatusLabel(item.status);
    top.append(title, status);

    const body = document.createElement("div");
    body.className = "voice-memory-text";
    body.textContent = shortMemoryText(item.value);

    const meta = document.createElement("div");
    meta.className = "voice-memory-meta";
    meta.textContent = [
      item.scope ? `Scope: ${item.scope}` : "",
      item.confidence ? `Sicherheit: ${Math.round(Number(item.confidence) * 100)}%` : "",
      item.seen_count ? `${item.seen_count}x gesehen` : "",
    ].filter(Boolean).join(" · ");

    const actions = document.createElement("div");
    actions.className = "voice-memory-actions";
    const active = document.createElement("button");
    active.className = "btn ghost";
    active.type = "button";
    active.dataset.memoryAction = "active";
    active.textContent = "Aktiv";
    const pending = document.createElement("button");
    pending.className = "btn ghost";
    pending.type = "button";
    pending.dataset.memoryAction = "pending";
    pending.textContent = "Parken";
    const rejected = document.createElement("button");
    rejected.className = "btn ghost";
    rejected.type = "button";
    rejected.dataset.memoryAction = "rejected";
    rejected.textContent = "Ablehnen";
    actions.append(active, pending, rejected);

    row.append(top, body, meta, actions);
    els.memoryList.appendChild(row);
  }
}

async function loadMemoryReview(els) {
  if (!els.memoryList) return;
  const data = await fetchJson("/api/voice/memory");
  renderMemoryReview(els, data.review || {});
}

async function updateMemoryStatus(els, id, status) {
  await fetchJson(`/api/voice/memory/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status })
  });
  await loadMemoryReview(els);
}

async function loadDebugBox(els) {
  await Promise.all([
    loadSituationView(els),
    loadMemoryReview(els),
    loadReplayInbox(els),
  ]);
}

function renderReplayInbox(els, items) {
  if (!els.replayList) return;
  const list = Array.isArray(items) ? items : [];
  els.replayList.innerHTML = "";
  if (els.replayCount) els.replayCount.textContent = String(list.length);
  if (!list.length) {
    const empty = document.createElement("div");
    empty.className = "voice-replay-empty";
    empty.textContent = "Keine Kandidaten.";
    els.replayList.appendChild(empty);
    return;
  }
  for (const item of list) {
    const row = document.createElement("div");
    row.className = "voice-replay-item";
    row.dataset.id = item.id;

    const top = document.createElement("div");
    top.className = "voice-replay-top";
    const title = document.createElement("div");
    title.textContent = item.failure_type || "Replay-Kandidat";
    const status = document.createElement("div");
    status.className = "voice-replay-status";
    status.textContent = replayStatusLabel(item.status);
    top.append(title, status);

    const what = document.createElement("div");
    what.className = "voice-replay-text";
    what.textContent = item.what_happened || "Noch keine Analyse.";

    const expected = document.createElement("div");
    expected.className = "voice-replay-text";
    expected.textContent = item.expected_behavior ? `Soll: ${shortReplayText(item.expected_behavior, 150)}` : "";

    const user = document.createElement("div");
    user.className = "voice-replay-text";
    user.textContent = item.user_text ? `Du: ${shortReplayText(item.user_text)}` : "";

    const actions = document.createElement("div");
    actions.className = "voice-replay-actions";
    const accept = document.createElement("button");
    accept.className = "btn ghost";
    accept.type = "button";
    accept.dataset.action = "accept";
    accept.textContent = "Annehmen";
    const reject = document.createElement("button");
    reject.className = "btn ghost";
    reject.type = "button";
    reject.dataset.action = "reject";
    reject.textContent = "Ablehnen";
    const detail = document.createElement("button");
    detail.className = "btn ghost";
    detail.type = "button";
    detail.dataset.action = "detail";
    detail.textContent = "Pruefen";
    actions.append(accept, reject, detail);

    if (item.status === "promoted") {
      accept.disabled = true;
    }
    if (item.status === "rejected") {
      reject.disabled = true;
    }

    row.append(top, what);
    if (expected.textContent) row.appendChild(expected);
    if (user.textContent) row.appendChild(user);
    row.appendChild(actions);
    els.replayList.appendChild(row);
  }
}

async function loadReplayInbox(els) {
  if (!els.replayList) return;
  const data = await fetchJson("/api/voice/replay-inbox");
  renderReplayInbox(els, data.items || []);
}

async function analyzeLastReplay(els) {
  setReplayPanelMessage(els, "Ich pruefe die letzte Antwort...");
  const data = await fetchJson("/api/voice/replay-inbox/analyze-last", { method: "POST" });
  setReplayPanelMessage(els, data.reply || "Analyse fertig.");
  await loadReplayInbox(els);
}

async function updateReplayItemStatus(els, id, status) {
  await fetchJson(`/api/voice/replay-inbox/${encodeURIComponent(id)}/status`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status })
  });
  await loadReplayInbox(els);
}

function replayCaseToField(value) {
  return JSON.stringify(value && typeof value === "object" ? value : {}, null, 2);
}

function renderReplayDiff(actual, expected) {
  const cleanActual = String(actual || "").trim();
  const cleanExpected = String(expected || "").trim();
  if (!cleanActual && !cleanExpected) return "Noch kein Vergleich.";
  return [
    `- Ist: ${cleanActual || "(leer)"}`,
    `+ Soll: ${cleanExpected || "(noch offen)"}`
  ].join("\n");
}

function updateReplayDetailDiff(els) {
  if (!els.replayDiff) return;
  els.replayDiff.textContent = renderReplayDiff(
    els.replayAgataText?.textContent || "",
    els.replayExpected?.value || ""
  );
}

function closeReplayDetail(els) {
  if (!els.replayDetail) return;
  els.replayDetail.hidden = true;
  els.currentReplayId = "";
  els.currentReplayItem = null;
}

function populateReplayDetail(els, data) {
  const item = data.item || {};
  const replayCase = data.case || item.candidate || {};
  els.currentReplayId = String(item.id || "");
  els.currentReplayItem = item;
  if (els.replayDetailTitle) {
    els.replayDetailTitle.textContent = `${item.failure_type || "Replay"} #${item.id || ""}`.trim();
  }
  if (els.replayUserText) els.replayUserText.textContent = item.user_text || "(leer)";
  if (els.replayAgataText) els.replayAgataText.textContent = item.agata_text || "(leer)";
  if (els.replayExpected) els.replayExpected.value = item.expected_behavior || "";
  if (els.replayCase) els.replayCase.value = replayCaseToField(replayCase);
  if (els.replayDetail) els.replayDetail.hidden = false;
  updateReplayDetailDiff(els);
}

async function loadReplayDetail(els, id) {
  setReplayPanelMessage(els, "Ich lade den Kandidaten...");
  const data = await fetchJson(`/api/voice/replay-inbox/${encodeURIComponent(id)}`);
  populateReplayDetail(els, data);
  setReplayPanelMessage(els, "Pruefe den Kandidaten und passe ihn bei Bedarf an.");
}

function parseReplayCaseField(els) {
  let parsed;
  try {
    parsed = JSON.parse(els.replayCase?.value || "{}");
  } catch (e) {
    throw new Error("Der Replay-Testfall ist kein gueltiges JSON.");
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Der Replay-Testfall muss ein JSON-Objekt sein.");
  }
  return parsed;
}

async function saveReplayDetail(els) {
  const id = els.currentReplayId;
  if (!id) return;
  const replayCase = parseReplayCaseField(els);
  const data = await fetchJson(`/api/voice/replay-inbox/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      expected_behavior: els.replayExpected?.value || "",
      case: replayCase
    })
  });
  populateReplayDetail(els, data);
  setReplayPanelMessage(els, "Kandidat gespeichert.");
  await loadReplayInbox(els);
}

async function promoteReplayDetail(els) {
  const id = els.currentReplayId;
  if (!id) return;
  const replayCase = parseReplayCaseField(els);
  const data = await fetchJson(`/api/voice/replay-inbox/${encodeURIComponent(id)}/promote`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      expected_behavior: els.replayExpected?.value || "",
      case: replayCase
    })
  });
  populateReplayDetail(els, data);
  setReplayPanelMessage(els, "Als Replay-Test gespeichert.");
  await loadReplayInbox(els);
}

async function runReplayTestsFromPanel(els) {
  setReplayPanelMessage(els, "Ich lasse die Mara-Checks laufen...");
  const data = await fetchJson("/api/voice/replay-tests/run", { method: "POST" });
  const output = data.ok ? "" : `\n\n${data.output || ""}`.trimEnd();
  setReplayPanelMessage(els, `${data.summary || "Replay-Tests fertig."}${output ? `\n\n${output}` : ""}`);
}

async function showLatestDebugLog(els) {
  setReplayPanelMessage(els, "Ich lade das letzte Debug-Log...");
  const data = await fetchJson("/api/voice/debug-logs/latest");
  if (!data.name) {
    setReplayPanelMessage(els, "Noch kein Debug-Log vorhanden.");
    return;
  }
  setReplayPanelMessage(els, `Debug Log: ${data.name}\n\n${data.text || ""}`);
}

function setBusy(els, busy) {
  els.send.disabled = busy;
  els.text.disabled = busy;
  if (els.signal) els.signal.disabled = busy;
  if (els.mantra) els.mantra.disabled = busy;
  if (els.fluxPrompt) els.fluxPrompt.disabled = busy;
  if (els.forget) els.forget.disabled = busy;
  if (els.forgetChat) els.forgetChat.disabled = busy;
  if (els.analyzeLast) els.analyzeLast.disabled = busy;
  if (els.refreshReplay) els.refreshReplay.disabled = busy;
  if (els.runReplayTests) els.runReplayTests.disabled = busy;
  if (els.showDebugLog) els.showDebugLog.disabled = busy;
  if (els.replaySave) els.replaySave.disabled = busy;
  if (els.replayPromote) els.replayPromote.disabled = busy;
}

function splitForSpeech(text) {
  const clean = String(text || "").replace(/\s+/g, " ").trim();
  if (!clean) return [];

  const sentences = clean.match(/[^.!?]+[.!?]+|[^.!?]+$/g) || [clean];
  const chunks = [];
  let current = "";

  for (const raw of sentences) {
    const sentence = raw.trim();
    if (!sentence) continue;

    if (sentence.length > SPEECH_CHUNK_LIMIT) {
      if (current) {
        chunks.push(current);
        current = "";
      }
      const words = sentence.split(/\s+/);
      let part = "";
      for (const word of words) {
        const next = part ? `${part} ${word}` : word;
        if (next.length > SPEECH_CHUNK_LIMIT && part) {
          chunks.push(part);
          part = word;
        } else {
          part = next;
        }
      }
      if (part) chunks.push(part);
      continue;
    }

    const next = current ? `${current} ${sentence}` : sentence;
    if (next.length > SPEECH_CHUNK_LIMIT && current) {
      chunks.push(current);
      current = sentence;
    } else {
      current = next;
    }
  }

  if (current) chunks.push(current);
  return chunks;
}

function waitForAudioEnd(audio) {
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("error", onError);
    };
    const onEnded = () => {
      cleanup();
      resolve();
    };
    const onError = () => {
      cleanup();
      reject(new Error("Audio konnte nicht abgespielt werden."));
    };
    audio.addEventListener("ended", onEnded, { once: true });
    audio.addEventListener("error", onError, { once: true });
  });
}

async function speakChunk(text, els, index, total) {
  els.status.textContent = total > 1
    ? `Ich lege meine Stimme bereit (${index + 1}/${total})...`
    : "Ich lege meine Stimme bereit...";
  const data = await prepareSpeechChunk(text);

  els.audio.src = data.audio_url;
  await els.audio.play();
  await waitForAudioEnd(els.audio);
}

function moodKey(mood) {
  if (!mood) return "warm_attentive";
  if (typeof mood === "string") return mood;
  return mood.key || "warm_attentive";
}

function prepareSpeechChunk(text, mood) {
  return fetchJson("/api/voice/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, mood: moodKey(mood), cast: false })
  });
}

function prepareSpeechSequence(texts, mood) {
  return fetchJson("/api/voice/speak-sequence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texts, mood: moodKey(mood), cast: true, silence_ms: 320 })
  });
}

async function speak(text, els, mood = null) {
  if (!els.sound?.checked) return;

  const chunks = splitForSpeech(text);
  if (!chunks.length) return;

  let nextAudio = prepareSpeechChunk(chunks[0], mood);
  for (let i = 0; i < chunks.length; i += 1) {
    if (!els.sound?.checked) break;

    els.status.textContent = chunks.length > 1
      ? `Ich lege meine Stimme bereit (${i + 1}/${chunks.length})...`
      : "Ich lege meine Stimme bereit...";
    const data = await nextAudio;
    if (i + 1 < chunks.length && els.sound?.checked) {
      nextAudio = prepareSpeechChunk(chunks[i + 1], mood);
    }

    els.status.textContent = chunks.length > 1
      ? `Ich spreche gerade (${i + 1}/${chunks.length})...`
      : "Ich spreche gerade...";
    els.audio.src = data.audio_url;
    await els.audio.play();
    await waitForAudioEnd(els.audio);
  }

  els.status.textContent = "Ich bin bei dir.";
}

async function speakBubbles(text, els, mood = null) {
  if (!els.sound?.checked) return;

  const bubbles = splitForChat(text);
  if (!bubbles.length) return;

  els.status.textContent = bubbles.length > 1
    ? `Ich lege meine Stimme bereit (${bubbles.length} Blasen)...`
    : "Ich lege meine Stimme bereit...";
  const data = await prepareSpeechSequence(bubbles, mood);

  els.status.textContent = bubbles.length > 1
    ? `Ich spreche ${bubbles.length} Blasen...`
    : "Ich spreche gerade...";
  els.audio.src = data.audio_url;
  await els.audio.play();
  await waitForAudioEnd(els.audio);

  els.status.textContent = "Ich bin bei dir.";
}

async function askAgata(text, els) {
  const clean = String(text || "").trim();
  return askAgataWithPrompt(clean, clean, els);
}

function isPhoneChatView() {
  return document.body?.dataset?.view === "phone" || window.matchMedia?.("(max-width: 760px)")?.matches;
}

function submitVoiceComposer(els) {
  const now = Date.now();
  if (now - (els.lastComposerSubmitAt || 0) < 350) return;
  els.lastComposerSubmitAt = now;
  const clean = String(els.text?.value || "").trim();
  if (!clean) {
    els.status.textContent = "Schreib Mara erst etwas.";
    return;
  }
  askAgata(clean, els);
}

function buildFluxPromptRequest(text) {
  const clean = String(text || "").trim();
  return [
    "Erstelle aus der folgenden Beschreibung einen direkt verwendbaren Prompt fuer Flux.",
    "Antworte strukturiert mit: Prompt, Negative Prompt, Settings.",
    "Der eigentliche Prompt soll auf Englisch sein, konkret, visuell, ohne Erklaertext und ohne Rollenlabels.",
    "Wenn wichtige Bilddetails fehlen, ergaenze sinnvoll, statt Rueckfragen zu stellen.",
    "",
    `Bildbeschreibung: ${clean}`,
  ].join("\n");
}

async function askFluxPrompt(els) {
  const clean = String(els.text?.value || "").trim();
  if (!clean) {
    els.status.textContent = "Beschreib erst kurz das Bild fuer Flux.";
    return;
  }
  return askAgataWithPrompt(clean, buildFluxPromptRequest(clean), els, {
    statusText: "Mara baut einen Flux Prompt...",
    clearInput: true,
  });
}

async function askAgataWithPrompt(displayText, requestText, els, options = {}) {
  const clean = String(displayText || "").trim();
  const request = String(requestText || clean).trim();
  if (!clean) {
    els.status.textContent = "Schreib Mara erst etwas.";
    return;
  }

  if (els.currentAbort) {
    els.currentAbort.abort();
  }
  const controller = new AbortController();
  const requestId = (els.requestSeq || 0) + 1;
  els.requestSeq = requestId;
  els.currentAbort = controller;

  addChatMessage(els, "user", clean);
  remember(els, "user", clean);
  if (options.clearInput !== false) els.text.value = "";
  els.text.blur();
  els.modal?.classList.remove("composing");
  updateVoiceViewportVars();
  setBusy(els, true);

  try {
    els.status.textContent = options.statusText || "Mara tippt...";
    showTyping(els);
    const forcePresence = isLocationPrompt(request);
    const presenceWaitMs = forcePresence ? 5000 : 1800;
    await Promise.race([
      refreshUserPresence(forcePresence, { timeout: forcePresence ? 4500 : 8000 }),
      new Promise((resolve) => window.setTimeout(resolve, presenceWaitMs))
    ]);
    const liveState = { raw: "", buffer: "", pending: "", flushTimer: null, currentBody: null, messages: [], longform: false };
    let finalReply = "";
    let finalMood = null;

    await fetchVoiceChatStream(request, {
      mood: (data) => {
        finalMood = data.mood || finalMood;
        liveState.longform = Boolean(data.longform);
        setMood(els, finalMood);
        setAgataStatus(els, data.agata_status);
        if (liveState.longform) {
          els.status.textContent = "Mara schreibt ausführlicher...";
        }
      },
      status: (data) => {
        setAgataStatus(els, data.agata_status);
      },
      chunk: (data) => {
        hideTyping(els);
        queueLiveAgataText(els, liveState, data.text || "");
      },
      done: (data) => {
        finalReply = data.reply || finalReply;
        finalMood = data.mood || finalMood;
        setAgataStatus(els, data.agata_status);
      },
      error: (data) => {
        throw new Error(data.error || "Ich komme gerade nicht richtig durch.");
      }
    }, controller.signal);

    hideTyping(els);
    await flushQueuedLiveText(els, liveState);
    finishLiveAgataText(els, liveState);
    replaceLiveAgataTextWithFinal(els, liveState, finalReply);
    if (finalMood) setMood(els, finalMood);
    remember(els, "agata", finalReply);
    notifyHomaraDataChange(finalReply);
    if (els.debugPanel && !els.debugPanel.hidden) {
      loadReplayInbox(els).catch(() => {});
    }
    if (!liveState.longform) {
      await speakBubbles(finalReply, els, finalMood);
    } else if (els.sound?.checked) {
      els.status.textContent = "Langform bleibt erstmal Text. Meine Stimme spare ich mir hier.";
    }
    if (!els.sound?.checked) {
      els.status.textContent = "Ich bin bei dir.";
    }
  } catch (e) {
    if (e.name === "AbortError") {
      hideTyping(els);
      if (els.requestSeq === requestId) {
        els.status.textContent = "Neue Eingabe übernommen.";
      }
      return;
    }
    hideTyping(els);
    const message = e.message || "Ich komme gerade nicht richtig durch.";
    els.status.textContent = message;
    addChatMessage(els, "agata", message);
  } finally {
    if (els.requestSeq === requestId) {
      els.currentAbort = null;
      setBusy(els, false);
      scrollChatToBottom(els);
    }
  }
}

export function initVoice() {
  const root = $("#voiceCard");
  if (!root) return;

  const els = {
    status: $("#voiceStatus", root),
    log: $("#voiceChatLog", root),
    text: $("#voiceText", root),
    send: $("#voiceSend", root),
    open: $("#voiceOpenChat", root),
    preview: $("#voiceOpenChatPreview", root),
    close: $("#voiceCloseChat", root),
    modal: $("#voiceModal"),
    mood: $("#voiceMood", root),
    modalMood: $("#voiceModalMood"),
    modalState: $("#voiceModalState"),
    sound: $("#voiceSoundToggle", root),
    soundChat: $("#voiceSoundToggleChat", root),
    forget: $("#voiceForget", root),
    forgetChat: $("#voiceForgetChat", root),
    signal: $("#voiceSpeakSignal", root),
    mantra: $("#voiceSpeakMantra", root),
    fluxPrompt: $("#voiceFluxPrompt", root),
    debugToggle: $("#voiceDebugToggle", root),
    debugPanel: $("#voiceDebugPanel", root),
    debugClose: $("#voiceDebugClose", root),
    analyzeLast: $("#voiceAnalyzeLast", root),
    refreshReplay: $("#voiceRefreshReplay", root),
    runReplayTests: $("#voiceRunReplayTests", root),
    showDebugLog: $("#voiceShowDebugLog", root),
    debugTabs: Array.from(root.querySelectorAll("[data-debug-tab]")),
    debugSections: Array.from(root.querySelectorAll("[data-debug-section]")),
    situationView: $("#voiceSituationView", root),
    memoryList: $("#voiceMemoryList", root),
    replayList: $("#voiceReplayList", root),
    replayCount: $("#voiceReplayCount", root),
    replayDetail: $("#voiceReplayDetail", root),
    replayDetailClose: $("#voiceReplayDetailClose", root),
    replayDetailTitle: $("#voiceReplayDetailTitle", root),
    replayUserText: $("#voiceReplayUserText", root),
    replayAgataText: $("#voiceReplayAgataText", root),
    replayExpected: $("#voiceReplayExpected", root),
    replayCase: $("#voiceReplayCase", root),
    replayDiff: $("#voiceReplayDiff", root),
    replaySave: $("#voiceReplaySave", root),
    replayPromote: $("#voiceReplayPromote", root),
    debugResult: $("#voiceDebugResult", root),
    audio: $("#voiceAudio", root),
    history: [],
    currentReplayId: "",
    currentReplayItem: null,
    currentDebugTab: "situation"
  };
  if (!els.status || !els.text || !els.send) return;
  if (els.modal && els.modal.parentElement !== document.body) {
    document.body.appendChild(els.modal);
  }
  updateVoiceViewportVars();
  window.addEventListener("resize", updateVoiceViewportVars);
  window.visualViewport?.addEventListener("resize", updateVoiceViewportVars);
  window.visualViewport?.addEventListener("scroll", updateVoiceViewportVars);
  refreshUserPresence(false);

  const openChat = () => {
    if (!els.modal) return;
    if (els.soundChat && els.sound) els.soundChat.checked = els.sound.checked;
    updateVoiceViewportVars();
    els.modal.classList.add("open");
    els.modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("voice-modal-open");
    refreshUserPresence(false);
    window.setTimeout(() => scrollChatToBottom(els), 50);
  };

  const closeChat = () => {
    if (!els.modal) return;
    els.text.blur();
    els.modal.classList.remove("composing");
    els.modal.classList.remove("open");
    els.modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("voice-modal-open");
  };

  fetchJson("/api/voice/status")
    .then((status) => {
      if (!status.enabled) {
        els.status.textContent = "Meine Stimme ist noch nicht verbunden.";
        els.send.disabled = true;
        if (els.sound) els.sound.disabled = true;
        if (els.soundChat) els.soundChat.disabled = true;
        if (els.signal) els.signal.disabled = true;
        if (els.mantra) els.mantra.disabled = true;
        if (els.fluxPrompt) els.fluxPrompt.disabled = true;
        return;
      }
      setMood(els, status.mood);
      setAgataStatus(els, status.agata_status);
      els.status.textContent = "Bereit. Schreiben geht sofort.";
    })
    .catch(() => {
      els.status.textContent = "Meine Stimme ist gerade nicht verfuegbar.";
      els.send.disabled = true;
      if (els.sound) els.sound.disabled = true;
      if (els.soundChat) els.soundChat.disabled = true;
      if (els.signal) els.signal.disabled = true;
      if (els.mantra) els.mantra.disabled = true;
      if (els.fluxPrompt) els.fluxPrompt.disabled = true;
    });

  fetchJson("/api/voice/chat/history")
    .then((data) => restoreHistory(els, data.messages || []))
    .catch(() => {
      restoreHistory(els, []);
    });

  const updateSoundSetting = (checked) => {
    if (els.sound) els.sound.checked = checked;
    if (els.soundChat) els.soundChat.checked = checked;
    els.status.textContent = checked ? "Stimme eingeschaltet." : "Stimme ausgeschaltet.";
    if (!checked) {
      els.audio?.pause();
    }
  };

  if (els.soundChat && els.sound) els.soundChat.checked = els.sound.checked;
  els.sound?.addEventListener("change", () => updateSoundSetting(els.sound.checked));
  els.soundChat?.addEventListener("change", () => updateSoundSetting(els.soundChat.checked));

  els.send.addEventListener("click", () => submitVoiceComposer(els));
  els.fluxPrompt?.addEventListener("click", () => askFluxPrompt(els));
  els.open?.addEventListener("click", openChat);
  els.preview?.addEventListener("click", openChat);
  els.close?.addEventListener("click", closeChat);
  els.debugToggle?.addEventListener("click", async () => {
    if (!els.debugPanel) return;
    const nextOpen = els.debugPanel.hidden;
    els.debugPanel.hidden = !nextOpen;
    els.debugToggle.setAttribute("aria-expanded", nextOpen ? "true" : "false");
    if (nextOpen) {
      try {
        setReplayPanelMessage(els, "");
        showDebugTab(els, els.currentDebugTab || "situation");
        await loadDebugBox(els);
      } catch (e) {
        setReplayPanelMessage(els, e.message || "Lernbox konnte nicht geladen werden.");
      }
    }
  });
  els.debugClose?.addEventListener("click", () => {
    if (!els.debugPanel) return;
    els.debugPanel.hidden = true;
    els.debugToggle?.setAttribute("aria-expanded", "false");
  });
  els.analyzeLast?.addEventListener("click", async () => {
    try {
      await analyzeLastReplay(els);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Analyse fehlgeschlagen.");
    }
  });
  els.refreshReplay?.addEventListener("click", async () => {
    try {
      setReplayPanelMessage(els, "");
      await loadDebugBox(els);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Lernbox konnte nicht geladen werden.");
    }
  });
  els.debugTabs?.forEach((button) => {
    button.addEventListener("click", async () => {
      showDebugTab(els, button.dataset.debugTab || "situation");
      try {
        if (els.currentDebugTab === "situation") await loadSituationView(els);
        if (els.currentDebugTab === "memory") await loadMemoryReview(els);
        if (els.currentDebugTab === "replay") await loadReplayInbox(els);
      } catch (e) {
        setReplayPanelMessage(els, e.message || "Bereich konnte nicht geladen werden.");
      }
    });
  });
  els.runReplayTests?.addEventListener("click", async () => {
    try {
      els.runReplayTests.disabled = true;
      await runReplayTestsFromPanel(els);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Replay-Tests fehlgeschlagen.");
    } finally {
      els.runReplayTests.disabled = false;
    }
  });
  els.showDebugLog?.addEventListener("click", async () => {
    try {
      els.showDebugLog.disabled = true;
      await showLatestDebugLog(els);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Debug-Log konnte nicht geladen werden.");
    } finally {
      els.showDebugLog.disabled = false;
    }
  });
  els.replayDetailClose?.addEventListener("click", () => closeReplayDetail(els));
  els.replayExpected?.addEventListener("input", () => updateReplayDetailDiff(els));
  els.replaySave?.addEventListener("click", async () => {
    try {
      els.replaySave.disabled = true;
      await saveReplayDetail(els);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Kandidat konnte nicht gespeichert werden.");
    } finally {
      els.replaySave.disabled = false;
    }
  });
  els.replayPromote?.addEventListener("click", async () => {
    try {
      els.replayPromote.disabled = true;
      await promoteReplayDetail(els);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Kandidat konnte nicht als Test gespeichert werden.");
    } finally {
      els.replayPromote.disabled = false;
    }
  });
  els.replayList?.addEventListener("click", async (event) => {
    const button = event.target?.closest?.("button[data-action]");
    if (!button) return;
    const row = button.closest(".voice-replay-item");
    const id = row?.dataset?.id;
    if (!id) return;
    const action = button.dataset.action;
    try {
      button.disabled = true;
      if (action === "accept") await updateReplayItemStatus(els, id, "accepted");
      if (action === "reject") await updateReplayItemStatus(els, id, "rejected");
      if (action === "detail") await loadReplayDetail(els, id);
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Aktion fehlgeschlagen.");
      if (button.isConnected) button.disabled = false;
    } finally {
      if (action === "detail" || !button.isConnected) {
        button.disabled = false;
      }
    }
  });
  els.memoryList?.addEventListener("click", async (event) => {
    const button = event.target?.closest?.("button[data-memory-action]");
    if (!button) return;
    const row = button.closest(".voice-memory-item");
    const id = row?.dataset?.id;
    if (!id) return;
    try {
      button.disabled = true;
      await updateMemoryStatus(els, id, button.dataset.memoryAction);
      setReplayPanelMessage(els, "Lernnotiz aktualisiert.");
    } catch (e) {
      setReplayPanelMessage(els, e.message || "Lernnotiz konnte nicht aktualisiert werden.");
    } finally {
      if (button.isConnected) button.disabled = false;
    }
  });
  els.modal?.addEventListener("click", (event) => {
    if (event.target === els.modal) closeChat();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && els.modal?.classList.contains("open")) {
      closeChat();
    }
  });

  const forgetHistory = async () => {
    try {
      setBusy(els, true);
      await fetchJson("/api/voice/chat/history", { method: "DELETE" });
      restoreHistory(els, []);
      els.status.textContent = "Der Chat ist leer. Ich fange frisch mit dir an.";
    } catch (e) {
      els.status.textContent = e.message || "Gedächtnis konnte nicht geloescht werden.";
    } finally {
      setBusy(els, false);
      scrollChatToBottom(els);
    }
  };
  els.forget?.addEventListener("click", forgetHistory);
  els.forgetChat?.addEventListener("click", forgetHistory);

  els.text.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      submitVoiceComposer(els);
    }
  });
  els.text.addEventListener("beforeinput", (event) => {
    if (event.inputType === "insertLineBreak" && isPhoneChatView() && !event.isComposing) {
      event.preventDefault();
      submitVoiceComposer(els);
    }
  });
  els.text.addEventListener("focus", () => {
    updateVoiceViewportVars();
    els.modal?.classList.add("composing");
    window.setTimeout(() => scrollChatToBottom(els), 80);
  });
  els.text.addEventListener("blur", () => {
    els.modal?.classList.remove("composing");
    window.setTimeout(updateVoiceViewportVars, 80);
  });

  els.signal?.addEventListener("click", async () => {
    try {
      setBusy(els, true);
      els.status.textContent = "Ich schaue kurz auf deine Tageslage...";
      const data = await fetchJson("/api/daily-signal");
      const text = firstLines(data.impulse);
      await addChatMessageSequential(els, "agata", text);
      remember(els, "agata", text);
      await speak(text, els);
      if (!els.sound?.checked) els.status.textContent = "Ich habe dir die Tageslage hingelegt.";
    } catch (e) {
      els.status.textContent = e.message || "Ich komme gerade nicht an die Tageslage.";
    } finally {
      setBusy(els, false);
    }
  });

  els.mantra?.addEventListener("click", async () => {
    try {
      const text = $(".mantra")?.textContent || "";
      await addChatMessageSequential(els, "agata", text);
      remember(els, "agata", text);
      await speak(text, els);
      if (!els.sound?.checked) els.status.textContent = "Ich habe dir dein Mantra hingelegt.";
    } catch (e) {
      els.status.textContent = e.message || "Das Mantra wollte gerade nicht mitspielen.";
    }
  });
}
