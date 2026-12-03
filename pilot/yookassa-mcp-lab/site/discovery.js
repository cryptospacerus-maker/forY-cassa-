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
    "Бежевый": /бежев\p{L}*|беж/,
    "Оливковый": /оливков\p{L}*/,
    "Зелёный": /зелен\p{L}*/,
    "Тёмно-синий": /темно[- ]син\p{L}*|син\p{L}*/,
    "Голубой": /голуб\p{L}*/,
    "Коричневый": /коричнев\p{L}*|шоколад\p{L}*/,
    "Серый": /сер\p{L}*/,
    "Розовый": /розов\p{L}*/,
    "Сливовый": /сливов\p{L}*/,
  },
  line: { nuit: /nuit|ню[дт]/i, ligne: /ligne|линь/i, voile: /voile|вуаль/i,
    atelier: /atelier|ателье/i, rive: /rive|рив/i },
  material: {
    "Шерсть": /шерст\p{L}*/,
    "Шёлк": /шел(?:к|ч)\p{L}*/,
    "Лён": /лен|льн\p{L}*/,
    "Хлопок": /хлоп\p{L}*|деним\p{L}*|поплин\p{L}*/,
    "Кожа": /кож\p{L}*/,
    "Замша": /замш\p{L}*/,
    "Бархат": /бархат\p{L}*/,
    "Сатин": /сатин\p{L}*|атлас\p{L}*/,
    "Вискоза": /вискоз\p{L}*/,
  },
  length: {"Миди": /миди/, "Мини": /мини|коротко\p{L}*/, "Макси": /макси|длинно\p{L}*/},
  sleeve: {
    "Без рукавов": /без рукав\p{L}*|безрукав\p{L}*/,
    "Длинный рукав": /длинн\p{L}* рукав\p{L}*/,
  },
  occasion: {
    "Вечер": /на вечер|вечерн\p{L}*|на ужин|на свидание|на торжество|в театр/,
    "Офис": /в офис|для офиса|на работу|делов\p{L}*(?:\s+встреч\p{L}*)?|на собеседовани\p{L}*/,
    "На каждый день": /на каждый день|повседнев\p{L}*|на прогулку/,
  },
};
const filler = /^(хочу|ищу|найди|нужен|нужно|нужна|покажи|мне|на|для|из|с|со|такое|такая|такой|же|похожее|похожую|похожий|но|в|цвета|цвет|размер|размера|размере|до|за|не|кроме|дороже|руб|рублей|тысяч|тысячи|тыс|₽|есть|какие|какой|ли|тогда|а|подберите|пожалуйста|наличии|расскажи|про)$/i;
const facets = { category: "Категория", color: "Цвет", line: "Коллекция", size: "Размер", maximum: "Бюджет", excludedColor: "Исключить цвет", material: "Материал", excludedMaterial: "Исключить материал", length: "Длина", sleeve: "Рукав", occasion: "Повод", terms: "Описание" };
const sizePattern = /(?<![\p{L}\p{N}])(XS|S|M|L|XL|XXL|М|Л)(?![\p{L}\p{N}])/iu;
const literalProductTerms = /^(миди|мини|макси|шел[кч]\p{L}*|шерст\p{L}*|хлоп\p{L}*|кож\p{L}*|лен|льня\p{L}*|бархат\p{L}*|атлас\p{L}*|син\p{L}*|зелен\p{L}*|беж\p{L}*|бел\p{L}*|красн\p{L}*|розов\p{L}*|сер\p{L}*|x{2,}[sl]|\d+)$/iu;
const contextTerms = /^(что|то|нечто|надеть|одеться|куда|собираюсь|образ|вариант|подходящ\p{L}*)$/iu;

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
      const exclusion = ["color", "material"].includes(type) && new RegExp(`(?:^|\\s)(?:не|кроме|без)\\s+(?:из\\s+)?(?:${words.source})(?![\\p{L}])`, "iu");
      if (exclusion && exclusion.test(text)) {
        filters[type === "color" ? "excludedColor" : "excludedMaterial"] = value;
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
  const terms = (text.match(/[\p{L}\p{N}]+/gu) || [])
    .filter(term => !filler.test(term) && !(filters.occasion && contextTerms.test(term)));
  if (terms.length) filters.terms = terms;
  return filters;
}

function matchesWords(product, terms) {
  const values = normalized([product.name, product.description, product.material].join(" "));
  return terms.every(term => values.includes(term));
}

function containsFacet(product, type, value) {
  const pattern = aliases[type][value];
  if (!pattern) return false;
  const text = normalized(`${product.description} ${product.material}`);
  if (new RegExp(`(?<![\\p{L}])(?:${pattern.source})(?![\\p{L}])`, "u").test(text)) return true;
  if (type !== "occasion") return false;
  const categoriesByOccasion = {
    "Вечер": ["dresses", "bags", "perfume"],
    "Офис": ["jackets", "trousers", "blouses"],
    "На каждый день": ["outerwear", "trousers", "blouses", "bags"],
  };
  return categoriesByOccasion[value].includes(product.category);
}

export function findProducts(catalog, filters, source) {
  const similarTo = catalog[source];
  return Object.entries(catalog).filter(([id, product]) =>
    id !== source && (!filters.category || product.category === filters.category) &&
    (!filters.color || product.color === filters.color) && product.color !== filters.excludedColor &&
    (!filters.line || product.line === filters.line) &&
    (!filters.material || containsFacet(product, "material", filters.material)) &&
    (!filters.excludedMaterial || !containsFacet(product, "material", filters.excludedMaterial)) &&
    (!filters.length || containsFacet(product, "length", filters.length)) &&
    (!filters.sleeve || containsFacet(product, "sleeve", filters.sleeve)) &&
    (!filters.occasion || containsFacet(product, "occasion", filters.occasion)) &&
    (!filters.size || Object.hasOwn(product.variants, filters.size)) &&
    (filters.maximum === undefined || product.minor <= filters.maximum) &&
    (!filters.terms || matchesWords(product, filters.terms))
  ).sort(([, left], [, right]) => {
    const similarity = product =>
      2 * Number(product.line === similarTo?.line) + Number(product.color === similarTo?.color)
      + 4 * Number(Boolean(filters.occasion && new RegExp(aliases.occasion[filters.occasion].source, "u")
        .test(normalized(product.description))));
    return similarity(right) - similarity(left);
  });
}

export async function interpretCatalogQuery(query) {
  if (window.bellezzaAssistant) return window.bellezzaAssistant.interpret(query);
  try {
    const response = await fetch("assistant.php", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({query}),
      signal: AbortSignal.timeout(16000),
    });
    if (response.ok) return (await response.json()).filters;
  } catch {
    // The local catalogue remains usable when the model is unavailable.
  }
  return null;
}

export async function resolveCatalogQuery(products, query, inherited = {}, source, interpret = interpretCatalogQuery) {
  const parsed = parseQuery(query);
  const filters = {...inherited, ...parsed};
  if (parsed.excludedColor && parsed.excludedColor === filters.color) delete filters.color;
  const sameCategory = !parsed.category || parsed.category === inherited.category;
  const inheritedTerms = sameCategory && !parsed.terms?.some(term => /^(миди|мини|макси)$/.test(term))
    ? inherited.terms || [] : [];
  const combinedTerms = [...new Set([...inheritedTerms, ...(parsed.terms || [])])];
  if (combinedTerms.length) filters.terms = combinedTerms;
  else delete filters.terms;
  if (findProducts(products, filters, source).length && (parsed.terms || !parsed.occasion || parsed.category)) {
    return {filters, modelUsed: false};
  }
  if (!parsed.terms && !parsed.occasion) return {filters, modelUsed: false};

  const meaning = await interpret(query);
  const inferred = Object.fromEntries(Object.entries(meaning || {}).filter(([key, value]) =>
    Object.hasOwn(aliases, key) && typeof value === "string" && Object.hasOwn(aliases[key], value)));
  const modelUsed = Object.keys(inferred).length > 0;
  const text = normalized(query);
  if (!modelUsed && !filters.category) {
    if (/телефон\p{L}*/u.test(text) && /ключ\p{L}*/u.test(text)) inferred.category = "bags";
    else if (/как пахнет|с нотами|для аромата/u.test(text)) inferred.category = "perfume";
  }
  if (!Object.keys(inferred).length) return {filters, modelUsed: false};
  const {terms = [], ...literal} = filters;
  const requiredTerms = terms.filter(term => inheritedTerms.includes(term) || literalProductTerms.test(term));
  if (requiredTerms.length) literal.terms = requiredTerms;
  const understood = {...inferred, ...literal};
  return findProducts(products, understood, source).length
    ? {filters: understood, modelUsed} : {filters, modelUsed: false};
}

// Игорёк determines intent without letting model output write to the cart.
async function igoryok(catalog, query, context, interpret) {
  const text = normalized(query);
  if (/^(как (?:оплатить|купить|оформить)|где оплатить|оплата|как работает (?:оплата|юкасса))/.test(text)) {
    return {intent: "checkout", filters: {}, modelUsed: false};
  }
  if (/^(какие способы оплаты|какие карты|есть ли доставка|сколько стоит доставка|как вернуть|возврат|платеж прошел)/.test(text)) {
    return {intent: "unsupported", filters: {}, modelUsed: false};
  }
  const parsed = parseQuery(query);
  const asksProduct = /(?:какой материал|состав|из чего|сколько стоит|цена|уход|какие размеры)/.test(text);
  if (asksProduct) {
    const named = Object.entries(catalog).filter(([, product]) => text.includes(normalized(product.name)));
    if (named.length === 1) return {intent: "details", id: named[0][0], filters: {}, modelUsed: false};
    const ids = findProducts(catalog, {category: parsed.category, line: parsed.line}).map(([id]) => id);
    const identified = parsed.category || parsed.line ? (ids.length === 1 ? ids[0] : null) : context.id;
    return {intent: "details", id: identified, filters: {}, modelUsed: false};
  }
  const changesSelection = !parsed.category && !parsed.line && (parsed.size || parsed.color || parsed.maximum !== undefined);
  const inherited = changesSelection ? context.filters || {} : {};
  const result = await resolveCatalogQuery(catalog, query, inherited, undefined, interpret);
  return {intent: Object.keys(result.filters).length ? "find" : "clarify", ...result};
}

// Тёма proposes actual catalogue entries for the resolved intent.
function tyoma(catalog, request) {
  if (request.intent === "details" && Object.hasOwn(catalog, request.id)) return [request.id];
  if (request.intent !== "find") return [];
  return findProducts(catalog, request.filters).slice(0, 3).map(([id]) => id);
}

// Андрюха checks the reported variants, prices and active constraints.
function andryukha(catalog, request, candidates) {
  const allowed = new Set(findProducts(catalog, request.filters).map(([id]) => id));
  return candidates.filter(id => allowed.has(id) && Number.isSafeInteger(catalog[id].minor) &&
    catalog[id].minor > 0 && Object.keys(catalog[id].variants).length > 0);
}

// Ксю turns the verified result into the buyer-facing response.
function ksyu(catalog, request, ids) {
  if (request.intent === "checkout") return "Откройте карточку, выберите вариант и добавьте его в корзину. Для тестовой оплаты потребуется вход оператора.";
  if (request.intent === "unsupported") return "У меня нет подтверждённых сведений по этому вопросу. Могу помочь с товарами, размерами и переходом в тестовую корзину.";
  if (request.intent === "details") {
    if (!ids.length) return "О каком товаре вы хотите узнать? Откройте его карточку или назовите модель.";
    const product = catalog[ids[0]];
    const price = new Intl.NumberFormat("ru", {
      style: "currency", currency: "RUB", minimumFractionDigits: 0, maximumFractionDigits: 2,
    }).format(product.minor / 100);
    return `${product.name}, ${price}. ${product.material} В каталоге: ${Object.values(product.variants).join(", ")}.`;
  }
  if (request.intent === "clarify") return "Что подобрать? Можно указать вид вещи, цвет, размер и бюджет.";
  if (!ids.length) return "Точного совпадения нет. Можно уточнить товар или изменить одно из условий.";
  if (ids.every(id => catalog[id].option === "Размер") && !request.filters.size) {
    const sizes = [...new Set(ids.flatMap(id => Object.values(catalog[id].variants)))].join(", ");
    return `Какой размер вам нужен? Среди этих вариантов есть ${sizes}.`;
  }
  return request.modelUsed ? "Помощник уточнил условия. Проверьте варианты из каталога." : "Вот подходящие варианты из каталога.";
}

export async function answerCatalogQuestion(catalog, query, context = {}, interpret = interpretCatalogQuery) {
  const request = await igoryok(catalog, query, context, interpret);
  const candidates = tyoma(catalog, request);
  const ids = andryukha(catalog, request, candidates);
  return {
    message: ksyu(catalog, request, ids),
    ids,
    size: request.filters.size,
    context: request.intent === "find"
      ? {id: ids.length === 1 ? ids[0] : null, filters: request.filters} : context,
    trace: [
      `Игорёк — ${request.modelUsed ? "уточнил запрос через GigaChat" : "определил задачу и явные условия"}`,
      `Тёма — вариантов из каталога: ${candidates.length}`,
      `Андрюха — вариантов после проверки: ${ids.length}`,
      "Ксю — сформировала ответ покупателю",
    ],
  };
}

const savedKey = "bellezza-preferred-size";
const sizes = new Set(["XS", "S", "M", "L", "XL", "XXL"]);

export function setupDiscovery({products, element, action, categories, productCard, categoryFilter, navigate}) {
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
    const result = await resolveCatalogQuery(products, query, inherited, related, async value => {
      $("discovery-summary").textContent = "Помощник уточняет условия запроса…";
      return interpretCatalogQuery(value);
    });
    if (sequence !== pending) return;
    filters = result.filters;
    interpreted = result.modelUsed;
    render();
    navigate("search");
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

  const launcher = $("catalog-assistant-open");
  const panel = $("catalog-assistant");
  const question = $("catalog-assistant-question");
  const chat = $("catalog-assistant-chat");
  const form = $("catalog-assistant-form");
  const prompts = $("catalog-assistant-prompts");
  const submit = $("catalog-assistant-submit");
  const journal = $("catalog-assistant-trace");
  const prices = new Intl.NumberFormat("ru", {style: "currency", currency: "RUB", maximumFractionDigits: 0});
  let context = {};
  let offerTimer;
  const seenOffers = new Set();
  let dismissed = false;
  let currentProduct;

  function setPanel(open, moveFocus = false) {
    panel.hidden = !open;
    launcher.setAttribute("aria-expanded", String(open));
    if (moveFocus) (open ? question : launcher).focus({preventScroll: true});
  }

  function showProducts(parent, ids, size) {
    if (!ids.length) return;
    const cards = element("div", null, "assistant-results");
    for (const id of ids) {
      const product = products[id];
      const link = element("a", null, "assistant-result");
      const image = element("img");
      image.src = `assets/${id}-${product.frames.includes("model") ? "model" : "front"}.webp?v=7`;
      image.alt = "";
      image.loading = "lazy";
      link.href = `browse.php?product=${id}`;
      link.append(image, element("strong", `${product.name}${size ? " · " + size : ""}`),
        element("span", prices.format(product.minor / 100)));
      link.addEventListener("click", event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        active = {id, size};
        setPanel(false);
        navigate(`piece/${id}`);
      });
      cards.append(link);
    }
    parent.append(cards);
  }

  function showIntro() {
    if (chat.childElementCount) return;
    const intro = element("div", null, "assistant-message assistant-intro");
    showProducts(intro, ["dress", "bag", "shirt"].filter(id => products[id]));
    chat.append(intro);
  }

  function contextualOffer(view, slug) {
    clearTimeout(offerTimer);
    currentProduct = view === "product" ? slug : null;
    if (!["store", "catalog", "product"].includes(view) || dismissed) return;
    const category = categoryFilter.value === "all" ? undefined : categoryFilter.value;
    const line = view === "catalog" && products && slug ? slug : undefined;
    const key = `${view}/${slug || ""}/${category || ""}`;
    if (seenOffers.has(key)) return;
    offerTimer = setTimeout(() => {
      if (dismissed || submit.disabled || question.value.trim() || document.hidden
          || document.querySelector("dialog[open]") || document.activeElement?.matches("input, textarea, select")) return;
      if (chat.querySelector(".assistant-user-message")) return;
      seenOffers.add(key);
      if (view === "store") {
        showIntro();
      } else {
        const row = element("div", null, "assistant-message assistant-intro");
        if (view === "product") {
          const product = products[slug];
          row.append(element("p", "Посмотреть похожее или оформить этот товар?"));
          const recommended = findProducts(products, {category: product.category}, slug).slice(0, 3);
          showProducts(row, recommended.map(([id]) => id));
          const checkout = element("form", null, "assistant-offer-action");
          checkout.method = "post";
          checkout.action = "checkout/";
          const variants = element("select");
          variants.required = true;
          variants.setAttribute("aria-label", product.option);
          for (const [id, label] of Object.entries(product.variants)) variants.add(new Option(label, id));
          if (variants.length > 1) {
            variants.add(new Option(`Выберите вариант`, "", true, true), 0);
            if (sizeSelect.value) variants.value = sizeSelect.value;
          } else {
            variants.hidden = true;
          }
          const step = element("input");
          step.type = "hidden";
          step.name = "step";
          step.value = "prepare";
          const cart = element("input");
          cart.type = "hidden";
          cart.name = "cart";
          const proceed = element("button", "К тестовой оплате", "button button-dark");
          proceed.type = "submit";
          checkout.append(variants, step, cart, proceed);
          checkout.addEventListener("submit", event => {
            if (window.bellezzaAssistant) {
              event.preventDefault();
              setPanel(false);
              window.bellezzaAssistant.prepare(slug, variants.value);
              return;
            }
            cart.value = JSON.stringify({[`${slug}/${variants.value}`]: 1});
          });
          row.append(checkout);
        } else {
          const available = findProducts(products, {category, line});
          if (!available.length) return;
          available.sort(([, left], [, right]) => left.minor - right.minor);
          row.append(element("p", "Подобрать по размеру или бюджету? Вот варианты с более доступной ценой."));
          showProducts(row, available.slice(0, 3).map(([id]) => id));
        }
        chat.replaceChildren(row);
      }
      setPanel(true);
    }, view === "product" ? 5000 : 650);
  }

  for (const event of ["pointerdown", "keydown", "wheel", "touchmove", "focusout"]) {
    document.addEventListener(event, () => {
      if (currentProduct) contextualOffer("product", currentProduct);
    }, {passive: true});
  }
  launcher.addEventListener("click", () => {
    clearTimeout(offerTimer);
    showIntro();
    if (panel.hidden) setPanel(true, true);
    else $("catalog-assistant-close").click();
  });
  $("catalog-assistant-close").addEventListener("click", () => {
    dismissed = true;
    try { sessionStorage.setItem("bellezza-assistant-dismissed", "yes"); } catch {}
    setPanel(false, true);
  });
  panel.addEventListener("keydown", event => {
    if (event.key === "Escape") $("catalog-assistant-close").click();
  });
  $("catalog-assistant-product").addEventListener("click", () => {
    clearTimeout(offerTimer);
    question.placeholder = "Что изменить в этом товаре?";
    setPanel(true, true);
    if (!chat.childElementCount || chat.firstElementChild.classList.contains("assistant-intro")) {
      const intro = element("div", null, "assistant-message assistant-intro");
      const product = products[active.id];
      showProducts(intro, findProducts(products, {category: product.category}, active.id).slice(0, 3).map(([id]) => id));
      chat.replaceChildren(intro);
    }
  });
  for (const prompt of prompts.querySelectorAll("button")) {
    prompt.addEventListener("click", () => {
      if (submit.disabled) return;
      question.value = prompt.textContent;
      form.requestSubmit();
    });
  }
  question.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (question.value.trim() && !submit.disabled) form.requestSubmit();
    }
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const query = question.value.trim();
    if (!query || submit.disabled) return;
    clearTimeout(offerTimer);
    const productId = currentProduct;
    if (productId && productId !== context.card) {
      const {category, line, color} = products[productId];
      context = {id: productId, card: productId, filters: {category, line, color}};
    }
    submit.disabled = true;
    prompts.hidden = true;
    question.value = "";
    question.focus({preventScroll: true});
    const reply = element("div", null, "assistant-message");
    const message = element("p", "Подбираю…");
    reply.append(message);
    chat.append(element("p", query, "assistant-user-message"), reply);
    chat.scrollTop = chat.scrollHeight;
    try {
      const answer = await answerCatalogQuestion(products, query, context);
      context = {...answer.context, card: productId};
      message.textContent = answer.message;
      showProducts(reply, answer.ids, answer.size);
      journal.replaceChildren(...answer.trace.map(step => element("li", step)));
    } catch {
      message.textContent = "Не удалось ответить. Попробуйте ещё раз.";
    } finally {
      submit.disabled = false;
      chat.scrollTop = chat.scrollHeight;
    }
  });

  $("catalog-assistant-debug").hidden = !new URLSearchParams(location.search).has("assistant-debug");
  try { dismissed = sessionStorage.getItem("bellezza-assistant-dismissed") === "yes"; } catch {}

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
    contextualOffer,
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
