/* GuardRAG — cliente de la interfaz.
 *
 * Dos decisiones de seguridad que conviene tener presentes al leer esto:
 *
 * 1. La clave de API vive SÓLO en memoria de la pestaña. No se usa localStorage
 *    ni sessionStorage: cualquier script que llegue a ejecutarse en el origen
 *    podría leerla, y quedaría en el disco después de cerrar el navegador. El
 *    costo es tener que pegarla en cada sesión, y es un costo aceptable para una
 *    consola de operación.
 *
 * 2. La respuesta del modelo NUNCA se inserta con innerHTML. Es contenido no
 *    confiable: si el modelo devolviera <img onerror=...>, innerHTML lo
 *    ejecutaría. Es el riesgo LLM02, manejo inseguro de la salida. Todo el texto
 *    entra por textContent y los nodos se construyen uno por uno.
 */

(() => {
  "use strict";

  const form = document.getElementById("ask-form");
  const question = document.getElementById("question");
  const apikey = document.getElementById("apikey");
  const submit = document.getElementById("submit");
  const result = document.getElementById("result");
  const counter = document.getElementById("counter");
  const statusLine = document.getElementById("status-line");
  const MAX = 1000;

  // --- utilidades ---------------------------------------------------------

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const clear = () => { result.textContent = ""; };

  // --- contador de caracteres ---------------------------------------------

  const updateCounter = () => {
    const n = question.value.length;
    counter.textContent = `${n} / ${MAX}`;
    counter.dataset.full = String(n >= MAX);
  };
  question.addEventListener("input", updateCounter);
  updateCounter();

  // Ctrl+Enter envía, que es lo que espera cualquiera que escriba en un textarea.
  question.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") form.requestSubmit();
  });

  // --- render -------------------------------------------------------------

  const VERDICTS = {
    grounded:   { label: "Fundamentada",  hint: "cada afirmación remite a un fragmento del corpus" },
    ungrounded: { label: "Sin fundamento", hint: "el corpus no cubre esta consulta" },
    blocked:    { label: "Bloqueada",      hint: "la consulta no pasó los guardrails" },
  };

  function renderVerdict(state, meta) {
    const bar = el("div", "verdict");
    bar.dataset.state = state;
    bar.appendChild(el("strong", null, VERDICTS[state].label));
    bar.appendChild(el("span", "meta", VERDICTS[state].hint));
    meta.forEach((item) => bar.appendChild(el("span", "meta", item)));
    return bar;
  }

  /* Convierte el texto de la respuesta en nodos, transformando las marcas [c40]
     en botones que llevan a su fragmento. El texto plano nunca toca innerHTML. */
  function renderAnswer(text, onJump) {
    const box = el("div", "answer");
    const pattern = /\[(c\d+)\]/g;
    let cursor = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > cursor) {
        box.appendChild(document.createTextNode(text.slice(cursor, match.index)));
      }
      const id = match[1];
      const mark = el("button", "mark", id);
      mark.type = "button";
      mark.title = `Ver el fragmento ${id}`;
      mark.addEventListener("click", () => onJump(id));
      box.appendChild(mark);
      cursor = pattern.lastIndex;
    }
    box.appendChild(document.createTextNode(text.slice(cursor)));
    return box;
  }

  function renderEvidence(citations) {
    const section = el("section", "evidence");
    section.appendChild(el("h2", "eyebrow", `Evidencia · ${citations.length} fragmento${citations.length === 1 ? "" : "s"}`));
    citations.forEach((c) => {
      const card = el("article", "source");
      card.id = `src-${c.chunk_id}`;

      const head = el("div", "source-head");
      head.appendChild(el("span", "source-id", c.chunk_id));
      head.appendChild(el("span", "source-heading", c.heading || c.title));
      head.appendChild(el("span", null, c.source));
      head.appendChild(el("span", "source-score", `score ${c.score}`));

      card.appendChild(head);
      card.appendChild(el("p", null, c.snippet));
      section.appendChild(card);
    });
    return section;
  }

  function jumpTo(id) {
    document.querySelectorAll(".source").forEach((s) => { s.dataset.active = "false"; });
    const target = document.getElementById(`src-${id}`);
    if (!target) return;
    target.dataset.active = "true";
    target.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function renderError(title, detail, reasons) {
    clear();
    const box = el("div", "empty");
    box.appendChild(el("p", null, title));
    box.appendChild(el("p", "empty-sub", detail));
    if (reasons && reasons.length) {
      const list = el("ul", "reasons");
      reasons.forEach((r) => list.appendChild(el("li", null, r)));
      box.appendChild(list);
    }
    result.appendChild(box);
  }

  // --- envío --------------------------------------------------------------

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const key = apikey.value.trim();
    const text = question.value.trim();

    if (!key) {
      renderError("Falta la clave de API.",
        "Pegá tu clave en el campo de arriba. Empieza con grg_ y te la dio el script generate_api_key.py.");
      apikey.focus();
      return;
    }
    if (!text) { question.focus(); return; }

    submit.disabled = true;
    submit.textContent = "Consultando…";
    clear();
    result.appendChild(el("div", "empty", "Recuperando fragmentos y consultando al modelo…"));

    try {
      const response = await fetch("/v1/ask", {
        method: "POST",
        headers: { "content-type": "application/json", authorization: `Bearer ${key}` },
        body: JSON.stringify({ question: text }),
      });
      const data = await response.json();

      if (response.status === 401) {
        renderError("La clave no es válida.",
          "Verificá que sea la clave en claro y no el hash. El hash tiene 64 caracteres y va en el .env; la clave empieza con grg_.");
        return;
      }
      if (response.status === 403) {
        renderError("Esa clave no tiene permiso para consultar.",
          "Necesitás una credencial con el scope ask:read.");
        return;
      }
      if (response.status === 422 && data.error?.code === "blocked_by_guardrail") {
        clear();
        result.appendChild(renderVerdict("blocked", [`request ${data.error.request_id.slice(0, 8)}`]));
        const box = el("div", "answer");
        box.appendChild(el("p", null, "La consulta activó las reglas de detección de inyección de prompt y no se envió al modelo."));
        const list = el("ul", "reasons");
        (data.error.reasons || []).forEach((r) => list.appendChild(el("li", null, r)));
        box.appendChild(list);
        result.appendChild(box);
        return;
      }
      if (response.status === 429) {
        renderError("Demasiadas consultas seguidas.",
          `Esperá unos segundos y volvé a intentar. El límite es por credencial.`);
        return;
      }
      if (!response.ok) {
        renderError("El servicio devolvió un error.",
          `Código ${data.error?.code || response.status}. El detalle está en los logs del servidor, con el request_id.`);
        return;
      }

      // --- respuesta correcta ---
      clear();
      const state = data.grounded ? "grounded" : "ungrounded";
      result.appendChild(renderVerdict(state, [
        `confianza ${data.confidence}`,
        `${data.latency_ms} ms`,
        `${data.usage.input_tokens + data.usage.output_tokens} tokens`,
        data.provider,
      ]));
      result.appendChild(renderAnswer(data.answer, jumpTo));
      if (data.citations.length) result.appendChild(renderEvidence(data.citations));
      statusLine.textContent = `última consulta · ${data.request_id.slice(0, 8)}`;

    } catch (error) {
      renderError("No se pudo contactar al servicio.",
        "Verificá que la API esté levantada con make run y que estés en el mismo origen.");
    } finally {
      submit.disabled = false;
      submit.textContent = "Consultar";
    }
  });

  // --- estado del servicio -------------------------------------------------

  fetch("/readyz")
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((d) => { statusLine.textContent = `${d.index_chunks} fragmentos indexados · proveedor ${d.llm_provider}`; })
    .catch(() => { statusLine.textContent = "el índice no está disponible: ejecutá make ingest"; });
})();
