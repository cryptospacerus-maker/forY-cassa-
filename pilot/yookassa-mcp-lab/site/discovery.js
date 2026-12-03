const aliases = {
  category: {
    outerwear: /пальто|верхн[яеую]+ одежд/,
    dresses: /плать\p{L}*/,
    jackets: /жакет\p{L}*|пиджак\p{L}*/,
    trousers: /брюк\p{L}*|штан\p{L}*/,
    blouses: /блуз\p{L}*|рубаш\p{L}*/,
    bags: /сум\p{L}*/,
    perfume: /парфюм\p{L}*|духи/,
  },
  color: {
    "Чёрный": /черн\p{L}*/,
    "Бордовый": /бордов\p{L}*/,
    "Графитовый": /графитов\p{L}*/,
    "Молочный": /молочн\p{L}*/,
    "Янтарный": /янтарн\p{L}*/,
  },
  line: { nuit: /nuit|ню[дт]/i, ligne: /ligne|линь/i, voile: /voile|вуаль/i },
};
const filler = /^(хочу|найди|нужен|нужно|нужна|покажи|мне|на|для|такое|такая|такой|же|похожее|похожую|похожий|но|в|цвета|цвет|размер|размера|размере|до|за|не|дороже|руб|рублей|тысяч|тысячи|тыс|₽)$/i;
const facets = { category: "Категория", color: "Цвет", line: "Коллекция", size: "Размер", maximum: "Бюджет", excludedColor: "Исключить цвет", terms: "Описание" };
const sizePattern = /(?<![\p{L}\p{N}])(XS|S|M|L|XL|XXL|М|Л)(?![\p{L}\p{N}])/iu;
const literalProductTerms = /^(миди|мини|макси|шел[кч]\p{L}*|шерст\p{L}*|хлоп\p{L}*|кож\p{L}*|лен|льня\p{L}*|бархат\p{L}*|атлас\p{L}*|син\p{L}*|зелен\p{L}*|беж\p{L}*|бел\p{L}*|красн\p{L}*|розов\p{L}*|сер\p{L}*)$/iu;

function normalized(text) {
  return text.toLowerCase().replaceAll("ё", "е");
}

export function parseQuery(message) {
  let text = normalized(message);
  const filters = {};
  const budget = /(?:до|не дороже|максимум)\s+(\d+(?:[\s\u00a0]\d{3})*)(?:[,.](\d{1,2}))?\s*(тыс[яа-я]*|[кk])?/iu;
  const amount = text.match(budget);
  if (amount) {
    const rubles = Number(amount[1].replace(/\s/g, "") + (amount[2] ? "." + amount[2] : ""));
    const minor = Math.round(rubles * (amount[3] ? 100000 : 100));
    if (Number.isSafeInteger(minor)) {
      filters.maximum = minor;
      text = text.replace(budget, " ");
    }
  }
  const size = text.match(sizePattern);
  if (size) {
    filters.size = size[1].toUpperCase().replace("М", "M").replace("Л", "L");
    text = text.replace(sizePattern, " ");
  }
  for (const [type, values] of Object.entries(aliases)) {
    for (const [value, words] of Object.entries(values)) {
      const match = new RegExp(`(?<![\\p{L}])(?:${words.source})(?![\\p{L}])`, "iu");
      const exclusion = type === "color" && new RegExp(`(?:^|\\s)(?:не|кроме)\\s+(?:${words.source})(?![\\p{L}])`, "iu");
      if (exclusion && exclusion.test(text)) {
        filters.excludedColor = value;
        text = text.replace(exclusion, " ");
        continue;
      }
      if (match.test(text)) {
        filters[type] = value;
        text = text.replace(match, " ");
        break;
      }
    }
  }
  const terms = (text.match(/[\p{L}\p{N}]+/gu) || []).filter(term => !filler.test(term));
  if (terms.length) filters.terms = terms;
  return filters;
}

function matchesWords(product, terms) {
  const values = normalized([product.name, product.description, product.material].join(" "));
  return terms.every(term => values.includes(term));
}

export function findProducts(catalog, filters, source) {
  const similarTo = catalog[source];
  return Object.entries(catalog).filter(([id, product]) =>
    id !== source && (!filters.category || product.category === filters.category) &&
    (!filters.color || product.color === filters.color) && product.color !== filters.excludedColor &&
    (!filters.line || product.line === filters.line) &&
    (!filters.size || Object.hasOwn(product.variants, filters.size)) &&
    (filters.maximum === undefined || product.minor <= filters.maximum) &&
    (!filters.terms || matchesWords(product, filters.terms))
  ).sort(([, left], [, right]) => {
    const similarity = product =>
      2 * Number(product.line === similarTo?.line) + Number(product.color === similarTo?.color);
    return similarity(right) - similarity(left);
  });
}

const savedKey = "bellezza-preferred-size";
const sizes = new Set(["XS", "S", "M", "L", "XL", "XXL"]);

export function setupDiscovery({products, element, action, categories, productCard, navigate}) {
  const $ = id => document.getElementById(id);
  const field = $("discovery-query");
  const sizeSelect = $("product-option");
  let filters = {};
  let source;
  let active;
  let pending = 0;
  let interpreted = false;
  let visibleVoice;

  function savedSize() {
    try {
      const value = localStorage.getItem(savedKey);
      return sizes.has(value) ? value : null;
    } catch { return null; }
  }

  function showPreference() {
    const saved = savedSize();
    $("discovery-preference").hidden = !saved;
    $("discovery-saved-size").textContent = saved ? `Сохранён размер ${saved}` : "";
  }

  function removeFilter(key) {
    pending++;
    interpreted = false;
    delete filters[key];
    render();
  }

  function render() {
    const found = findProducts(products, filters, source);
    const grid = $("discovery-grid");
    const numeric = new Intl.NumberFormat("ru");
    $("discovery-summary").textContent = found.length
      ? `${interpreted ? "Условия уточнены помощником. " : ""}Найдено: ${found.length}. Выберите товар или измените условия.`
      : "Точного совпадения нет. Можно изменить или убрать одно из условий.";
    $("discovery-filters").replaceChildren(...Object.entries(filters).map(([key, value]) => {
      const label = key === "category" ? categories[value] : key === "maximum"
        ? `до ${numeric.format(value / 100)} ₽` : Array.isArray(value) ? value.join(" ") : value;
      const button = action(`${facets[key]}: ${label} ×`, "discovery-chip", () => removeFilter(key));
      button.setAttribute("aria-label", `Убрать условие ${facets[key]}: ${label}`);
      return button;
    }));
    grid.replaceChildren(...found.map(([id, product]) => {
      const card = productCard(id, product);
      const details = card.querySelector(".product-content");
      const size = filters.size && product.variants[filters.size];
      details.append(element("p", size ? `${product.color} · ${size}` : product.color, "discovery-caption"));
      card.addEventListener("click", () => { active = {id, size: filters.size}; });
      return card;
    }));
  }

  async function search(query, inherited = {}, related) {
    const sequence = ++pending;
    source = related;
    interpreted = false;
    const parsed = parseQuery(query);
    filters = {...inherited, ...parsed};
    if (parsed.excludedColor && parsed.excludedColor === filters.color) delete filters.color;
    const sameCategory = !parsed.category || parsed.category === inherited.category;
    const inheritedTerms = sameCategory && !parsed.terms?.some(term => /^(миди|мини|макси)$/.test(term))
      ? inherited.terms || [] : [];
    const combinedTerms = [...new Set([...inheritedTerms, ...(parsed.terms || [])])];
    if (combinedTerms.length) filters.terms = combinedTerms;
    else delete filters.terms;
    render();
    navigate("search");
    // Literal filters provide immediate results. Ask the live model only where
    // catalogue terms did not resolve the wording, and keep explicit conditions.
    if (!parsed.terms || findProducts(products, filters, source).length || !window.bellezzaAssistant) return;
    let waitingForModel = true;
    requestAnimationFrame(() => {
      if (sequence === pending && waitingForModel) $("discovery-summary").textContent = "Помощник уточняет условия запроса…";
    });
    const meaning = await window.bellezzaAssistant.interpret(query);
    waitingForModel = false;
    if (sequence !== pending) return;
    if (meaning && Object.keys(meaning).length) {
      const {terms, ...literal} = filters;
      const requiredTerms = terms.filter(term => inheritedTerms.includes(term) || literalProductTerms.test(term));
      if (requiredTerms.length) literal.terms = requiredTerms;
      const understood = {...meaning, ...literal};
      if (findProducts(products, understood, source).length) {
        filters = understood;
        interpreted = true;
      }
    }
    render();
  }

  function fromCard(query = "") {
    if (!active?.id || !products[active.id]) return;
    const product = products[active.id];
    const variant = sizeSelect.value;
    const inherited = {category: product.category, color: product.color};
    if (sizes.has(variant)) inherited.size = variant;
    if (/миди/i.test(product.description)) inherited.terms = ["миди"];
    search(query, inherited, active.id);
  }

  $("discovery-form").addEventListener("submit", event => {
    event.preventDefault();
    if (field.value.trim()) search(field.value.trim());
  });
  const related = $("discovery-context");
  $("discovery-similar").addEventListener("click", () => {
    related.hidden = !related.hidden;
    if (!related.hidden) $("discovery-change").focus();
  });
  $("discovery-refine").addEventListener("click", () => fromCard($("discovery-change").value));
  $("discovery-change").addEventListener("keydown", event => {
    if (event.key === "Enter") fromCard(event.currentTarget.value);
  });
  $("discovery-save-size").addEventListener("click", () => {
    if (!sizes.has(sizeSelect.value)) return sizeSelect.focus();
    try { localStorage.setItem(savedKey, sizeSelect.value); } catch { return; }
    showPreference();
  });
  $("discovery-clear-size").addEventListener("click", () => {
    try { localStorage.removeItem(savedKey); } catch { return; }
    showPreference();
  });
  $("discovery-recommend").addEventListener("click", () => search("", {size: savedSize()}));
  $("discovery-buy").addEventListener("click", () => {
    if (!sizeSelect.value) {
      sizeSelect.focus();
      sizeSelect.reportValidity();
      return;
    }
    window.bellezzaAssistant?.prepare(active.id, sizeSelect.value);
  });

  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const voice = $("discovery-voice");
  const voiceStatus = $("discovery-voice-status");
  if (Recognition && window.isSecureContext) {
    voice.hidden = false;
    voice.addEventListener("click", () => {
      if (visibleVoice) {
        visibleVoice.stop();
        return;
      }
      const recognition = new Recognition();
      visibleVoice = recognition;
      recognition.lang = "ru-RU";
      recognition.interimResults = false;
      voiceStatus.hidden = false;
      voiceStatus.textContent = "Произнесите запрос. Перед поиском его можно отредактировать.";
      recognition.onresult = event => {
        field.value = event.results[0][0].transcript.slice(0, field.maxLength);
        voiceStatus.textContent = "Проверьте текст запроса и нажмите «Найти».";
        field.focus();
      };
      recognition.onerror = () => { voiceStatus.textContent = "Голосовой ввод недоступен. Введите запрос в строке."; };
      recognition.onend = () => {
        visibleVoice = null;
        voice.setAttribute("aria-pressed", "false");
      };
      try {
        recognition.start();
        voice.setAttribute("aria-pressed", "true");
      } catch {
        recognition.onend();
        recognition.onerror();
      }
    });
  }

  return {
    render,
    renderProduct(key) {
      const choice = active?.id === key ? active.size : null;
      active = {id: key, size: choice};
      if (choice && Object.hasOwn(products[key].variants, choice)) sizeSelect.value = choice;
      $("discovery-save-size").hidden = products[key].option !== "Размер";
      $("discovery-buy").hidden = !window.bellezzaAssistant;
      $("discovery-change").value = "";
      related.hidden = true;
      showPreference();
    },
  };
}
