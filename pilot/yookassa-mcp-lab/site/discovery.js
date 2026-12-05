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
    "Белый": /бел(?:ый|ая|ое|ые|ого|ой|ому|ым|ую|ых|ыми)/,
    "Молочный": /молочн\p{L}*|слонов\p{L}* кост\p{L}*/,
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

async function requestCatalogueModel(query, dialogue, mode) {
  try {
    if (window.bellezzaAssistant) {
      return mode === "compose" ? null : {filters: await window.bellezzaAssistant.interpret(query)};
    }
    const response = await fetch("assistant.php", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({query, dialogue, mode}),
      signal: AbortSignal.timeout(16000),
    });
    if (response.ok) return await response.json();
  } catch {
    // The local catalogue remains usable when the model is unavailable.
  }
  return null;
}

export async function interpretCatalogQuery(query) {
  return (await requestCatalogueModel(query))?.filters;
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

const colourAlternatives = {
  Белый: ["Молочный", "Бежевый"], Молочный: ["Белый", "Бежевый"], Бежевый: ["Молочный", "Коричневый"],
  Чёрный: ["Графитовый", "Тёмно-синий"], Серый: ["Графитовый"], Графитовый: ["Серый", "Чёрный"],
};
const detailKinds = new Set(["price", "material", "variants", "colour", "description"]);
const filterStates = new Set([...Object.keys(aliases), "size", "maximum", "excludedColor", "excludedMaterial"]);
const rubles = new Intl.NumberFormat("ru", {style: "currency", currency: "RUB", maximumFractionDigits: 2});

// Игорёк resolves each chat turn against the preceding selection and the open card.
async function igoryok(catalog, query, context, interpret, dialogue) {
  const text = normalized(query);
  if (/test-(?:\d{1,12}-)?[a-f0-9]{16}\b/i.test(text)
      || (/заказ|покупк|посылк|платеж/.test(text) && /статус|где|когда|забрат|собран|достав|получ|прошел|оплачен/.test(text))
      || (context.order && /когда|забрать|получить|привезут|достав/.test(text))) {
    return {intent: "order", filters: {}};
  }
  if (/^(как (?:оплатить|купить|оформить)|где оплатить|оплата|как работает (?:оплата|юкасса))/.test(text)) {
    return {intent: "checkout", filters: {}};
  }
  if (/возврат|верну(?:ть|ться)\s+(?:товар|заказ|покупк|вещ)|обмен(?:ять|а)?\s+(?:товар|размер|покупк)|услови\p{L}* доставки|стоимост\p{L}* доставки|сколько стоит доставка|есть ли доставка|способ[ыа]? оплаты|какие карты/u.test(text)) {
    return {intent: "policy", topic: text, filters: {}};
  }
  const parsed = parseQuery(query);
  const selection = context.filters || {};
  const card = Object.hasOwn(catalog, context.card) ? catalog[context.card] : null;
  const isService = /про бренд|о марке|о бренде|история bellezz/.test(text)
    && !parsed.category;
  const model = dialogue && !isService ? await dialogue(query, {
    card: context.card,
    previous: context.previous,
    recent: context.recent,
    shown: context.shown,
    filters: Object.fromEntries(Object.entries(selection).filter(([field]) => filterStates.has(field))),
  }) : null;
  const shown = (context.shown || []).filter(id => Object.hasOwn(catalog, id)).slice(0, 3);
  const ordinal = text.match(/(?<!\p{L})(перв\p{L}*|втор\p{L}*|трет\p{L}*)(?!\p{L})/u)?.[0];
  const positions = {пер: 1, вто: 2, тре: 3};
  const position = Number.isInteger(model?.position) ? model.position : positions[ordinal?.slice(0, 3)];
  const referenced = shown[position - 1];
  if (isService || ["service", "order", "outside", "greeting", "acknowledgement"].includes(model?.intent)) {
    return {intent: isService ? "service" : model.intent, filters: {}, modelUsed: Boolean(model)};
  }
  if (model?.intent === "compare") {
    const comparison = Number.isInteger(model.second_position) ? [referenced, shown[model.second_position - 1]]
      : referenced ? [context.card, referenced] : shown.slice(0, 2);
    const ids = [...new Set(comparison.filter(id => id && Object.hasOwn(catalog, id)))];
    return {intent: "compare", ids: ids.length > 1 ? ids : [], filters: {}, modelUsed: true};
  }
  if (model?.intent === "select") {
    const id = referenced || (!position ? context.id || (shown.length === 1 ? shown[0] : null) : null);
    const size = parsed.size || selection.size;
    return {intent: "select", id, size, filters: {}, modelUsed: true};
  }
  const advice = model?.intent === "advice" || /с чем (?:носить|сочетать)|как (?:носить|сочетать)|подойдет ли|собери образ/.test(text);
  const localDetail = /какой материал|состав|из чего|сколько стоит|цена|уход|какие размеры|какая ткань|что за ткань/.test(text);
  const hasSelectionChange = Object.keys(parsed).some(field => field !== "terms");
  const asksOptions = /какие\s+(?:еще\s+)?(?:вариант|цвет|модел)|другие цвет|что еще (?:есть|можно)|покажи (?:все|еще)(?:\s|$)/.test(text);
  if ((localDetail || model?.intent === "details") && !asksOptions) {
    const named = Object.entries(catalog).filter(([, product]) => text.includes(normalized(product.name)));
    const scoped = findProducts(catalog, {category: parsed.category, line: parsed.line});
    const id = position ? referenced : named.length === 1 ? named[0][0] : !parsed.category && !parsed.line ? context.id || context.card
      : scoped.length === 1 ? scoped[0][0] : scoped.some(([id]) => id === context.card) ? context.card : null;
    return {intent: "details", id, filters: {}, detail: detailKinds.has(model?.detail) ? model.detail : undefined,
      modelUsed: model?.intent === "details"};
  }
  const options = asksOptions || (!hasSelectionChange && model?.intent === "options");
  const inherited = parsed.category && parsed.category !== (selection.category || card?.category)
    ? {} : {...(card ? {category: card.category} : {}), ...selection};
  const meaningful = Object.fromEntries(Object.entries(model?.filters || {}).filter(([key, value]) =>
    Object.hasOwn(aliases, key) && typeof value === "string" && Object.hasOwn(aliases[key], value)));
  const modelUsed = Boolean(model?.intent || Object.keys(meaningful).length);
  if (advice) {
    const source = referenced || context.id || context.card;
    const {terms, ...conditions} = parsed;
    if (conditions.category === catalog[source]?.category) delete conditions.category;
    return {intent: "advice", source, ids: shown, filters: {...meaningful, ...conditions}, modelUsed};
  }
  if (options) {
    delete inherited.color;
    delete inherited.terms;
    return {intent: "options", filters: inherited, modelUsed};
  }
  if (Object.keys(meaningful).length || model?.intent === "clarify" || model?.intent === "search"
      || dialogue && inherited.category && hasSelectionChange) {
    const filters = {...inherited, ...meaningful, ...parsed};
    if (inherited.category && !parsed.category && (parsed.color || parsed.size || parsed.excludedColor)) {
      filters.category = inherited.category;
    }
    const required = parsed.terms?.filter(term => literalProductTerms.test(term));
    if (required?.length) filters.terms = required;
    else if (!inherited.terms) delete filters.terms;
    else filters.terms = inherited.terms;
    if (parsed.excludedColor && parsed.excludedColor === filters.color) delete filters.color;
    if (parsed.excludedMaterial && parsed.excludedMaterial === filters.material) delete filters.material;
    if (model?.intent === "clarify" && !hasSelectionChange && !Object.keys(meaningful).length) {
      return {intent: "clarify", filters: {}, modelUsed};
    }
    return {intent: Object.keys(filters).length ? "find" : "clarify", filters, modelUsed};
  }
  const result = await resolveCatalogQuery(catalog, query, inherited, undefined, dialogue ? async () => null : interpret);
  return {intent: Object.keys(result.filters).length ? "find" : "clarify", ...result};
}

// Тёма proposes items, including clearly marked colour alternatives when necessary.
function tyoma(catalog, request) {
  if (request.intent === "advice") {
    const ids = Object.keys(request.filters).length
      ? findProducts(catalog, request.filters, request.source).slice(0, 3).map(([id]) => id)
      : request.ids.filter(id => id !== request.source);
    return {ids, filters: request.filters};
  }
  if (["details", "select"].includes(request.intent) && Object.hasOwn(catalog, request.id)) {
    return {ids: [request.id], filters: {}};
  }
  if (request.intent === "compare") return {ids: request.ids, filters: {}};
  if (!["find", "options"].includes(request.intent)) return {ids: [], filters: request.filters};
  const exact = findProducts(catalog, request.filters);
  if (exact.length || !request.filters.color) {
    const colors = new Set();
    const distinct = request.intent === "options" ? exact.filter(([, item]) => {
      if (colors.has(item.color)) return false;
      colors.add(item.color);
      return true;
    }) : exact;
    return {ids: distinct.slice(0, 3).map(([id]) => id), filters: request.filters};
  }
  const {color, ...filters} = request.filters;
  const candidates = findProducts(catalog, filters);
  const preferred = colourAlternatives[color] || [];
  candidates.sort(([, a], [, b]) => Number(preferred.includes(b.color)) - Number(preferred.includes(a.color))
    || preferred.indexOf(a.color) - preferred.indexOf(b.color));
  return {ids: candidates.slice(0, 3).map(([id]) => id), filters, alternative: Boolean(candidates.length)};
}

// Андрюха verifies prices, variants, and each condition used for this set of cards.
function andryukha(catalog, candidates) {
  const allowed = new Set(findProducts(catalog, candidates.filters).map(([id]) => id));
  return candidates.ids.filter(id => allowed.has(id) && Number.isSafeInteger(catalog[id].minor) &&
    catalog[id].minor > 0 && Object.keys(catalog[id].variants).length > 0);
}

// Ксю explains what the shop can offer with facts taken from the verified catalogue.
function ksyu(catalog, request, ids, alternative) {
  if (request.intent === "outside") return "Я могу помочь с ассортиментом Bellezza: подобрать вещь, сравнить варианты или уточнить характеристики.";
  if (request.intent === "greeting") return "Здравствуйте! Что вы хотели бы подобрать в Bellezza?";
  if (request.intent === "compare") {
    if (!ids.length) return "Какие две вещи сравнить? Можно указать их номера или названия.";
    return ids.map(id => {
      const item = catalog[id];
      return `${item.name}: ${item.color.toLowerCase()}, ${rubles.format(item.minor / 100)}. ${item.material}`;
    }).join(" ");
  }
  if (request.intent === "select") {
    return ids.length ? `Откройте карточку «${catalog[ids[0]].name}», чтобы проверить вариант и продолжить оформление.`
      : "Какой вариант вам подходит? Назовите модель или её номер.";
  }
  if (request.intent === "checkout") return "Откройте карточку, выберите вариант и добавьте его в корзину. Для тестовой оплаты потребуется вход оператора.";
  if (request.intent === "policy") {
    if (/возврат|верну|обмен/.test(request.topic)) return "На витрине Bellezza пока нет опубликованных условий возврата и обмена.";
    if (/доставк/.test(request.topic)) return "На витрине пока не указаны общие условия доставки. Статус уже оформленного заказа доступен в корзине.";
    return "На витрине доступна тестовая оплата через ЮКассу. Доступные способы покажет платёжная форма.";
  }
  if (request.intent === "service") return "Помогу разобраться с ассортиментом и оформлением Bellezza. Условия доставки и возврата пока не опубликованы на витрине.";
  if (request.intent === "acknowledgement") return "Пожалуйста! Если захотите сравнить варианты или уточнить размер, я помогу.";
  if (request.intent === "advice") {
    return ids.length ? "Вот варианты, которые можно рассмотреть для образа. Хотите сравнить их или подобрать дополнение?"
      : "Для какого случая собираете образ? Подскажу, какие сочетания посмотреть в Bellezza.";
  }
  if (request.intent === "details") {
    if (!ids.length) return "О каком товаре вы хотите узнать? Откройте его карточку или назовите модель.";
    const product = catalog[ids[0]];
    const price = rubles.format(product.minor / 100);
    const variants = Object.values(product.variants).join(", ");
    const facts = {price, material: product.material, variants, colour: product.color, description: product.description};
    return request.detail ? `${product.name}: ${facts[request.detail]}` : `${product.name}, ${price}. ${product.material} В каталоге: ${variants}.`;
  }
  if (request.intent === "clarify") return "Что вы ищете? Можете описать вещь или рассказать, для какого случая она нужна.";
  const colors = [...new Set(ids.map(id => catalog[id].color.toLowerCase()))].join(", ");
  if (alternative) return `Цвет «${request.filters.color.toLowerCase()}» с этими условиями не нашёл. Могу предложить другие оттенки: ${colors}.`;
  if (!ids.length) {
    if (request.filters.maximum !== undefined) return `До ${rubles.format(request.filters.maximum / 100)} с этими условиями ничего не нашёл. Хотите изменить бюджет или одну из характеристик?`;
    if (request.filters.size) return `С размером ${request.filters.size} вариантов не нашёл. Рассмотреть другой размер или фасон?`;
    return "В каталоге нет вариантов с такими условиями. Какое из них можно изменить?";
  }
  if (request.intent === "options") return `Вот несколько вариантов. Цвета на карточках: ${colors}. Какой вам ближе?`;
  if (request.filters.color) return `Нашёл в нужном цвете. ${ids.length === 1 ? "Посмотрите эту модель." : "Вот несколько моделей."}`;
  if (ids.every(id => catalog[id].option === "Размер") && !request.filters.size) {
    const sizes = [...new Set(ids.flatMap(id => Object.values(catalog[id].variants)))].join(", ");
    return `Показываю подходящие модели. Какой размер вам нужен? Среди этих вариантов есть ${sizes}.`;
  }
  return "Вот что подходит по вашим условиям.";
}

export async function answerCatalogQuestion(catalog, query, context = {}, interpret = interpretCatalogQuery, dialogue, compose, orderAnswer) {
  const request = await igoryok(catalog, query, context, interpret, dialogue);
  if (request.intent === "order") {
    const message = orderAnswer ? await orderAnswer(query) : "Статус подтверждённого заказа можно посмотреть в корзине.";
    return {message, ids: [], order: true, context: {...context, order: true}, trace: ["Статус — из заказов Bellezza"]};
  }
  const candidates = tyoma(catalog, request);
  const ids = andryukha(catalog, candidates);
  const fallback = ksyu(catalog, request, ids, candidates.alternative);
  const composeIntents = ["find", "options", "compare", "details", "select", "clarify", "greeting", "advice", "service", "acknowledgement"];
  const generated = compose && composeIntents.includes(request.intent)
    ? await compose(query, {
      outcome: request.intent,
      products: ids,
      card: request.source || context.card,
      alternative: Boolean(candidates.alternative),
      filters: Object.fromEntries(Object.entries(request.filters).filter(([field]) => filterStates.has(field))),
      recent: context.recent,
    }, "compose") : null;
  const generatedMessage = typeof generated?.message === "string" ? generated.message.trim() : "";
  const message = generatedMessage || fallback;
  let next = context;
  if (["find", "options"].includes(request.intent)) {
    next = {...context, id: ids.length === 1 && !candidates.alternative ? ids[0] : null, filters: request.filters, shown: ids};
  }
  if (request.intent === "select" && ids.length === 1) next = {...context, id: ids[0]};
  const size = request.intent === "select"
    ? (Object.hasOwn(catalog[ids[0]]?.variants || {}, request.size) ? request.size : undefined)
    : request.filters.size;
  return {
    message,
    ids,
    size,
    checkout: request.intent === "select" && ids.length === 1 ? ids[0] : null,
    context: next,
    trace: [
      `Игорёк — ${request.modelUsed ? "уточнил запрос через GigaChat" : "определил задачу и явные условия"}`,
      `Тёма — вариантов из каталога: ${candidates.ids.length}`,
      `Андрюха — вариантов после проверки: ${ids.length}`,
      generatedMessage ? "Ксю — сформулировала ответ через GigaChat" : "Ксю — сформировала ответ покупателю",
    ],
  };
}

export function setupDiscovery({products, element, action, categories, productCard, categoryFilter, navigate, orderAnswer, openCart}) {
  const $ = id => document.getElementById(id);
  const field = $("discovery-query");
  const sizeSelect = $("product-option");
  let filters = {};
  let active;
  let pending = 0;
  let interpreted = false;
  let visibleVoice;

  function removeFilter(key) {
    pending++;
    interpreted = false;
    delete filters[key];
    render();
  }

  function render() {
    const found = findProducts(products, filters);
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

  async function search(query) {
    const sequence = ++pending;
    const result = await resolveCatalogQuery(products, query, {}, undefined, async value => {
      $("discovery-summary").textContent = "Помощник уточняет условия запроса…";
      return interpretCatalogQuery(value);
    });
    if (sequence !== pending) return;
    filters = result.filters;
    interpreted = result.modelUsed;
    navigate("search");
  }

  $("discovery-form").addEventListener("submit", event => {
    event.preventDefault();
    if (field.value.trim()) search(field.value.trim());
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
  const reset = $("catalog-assistant-reset");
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
        element("span", product.color), element("span", prices.format(product.minor / 100)));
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

  function checkoutOffer(id, size) {
    const product = products[id];
    const checkout = element("form", null, "assistant-offer-action");
    checkout.method = "post";
    checkout.action = "checkout/";
    const variants = element("select");
    variants.required = true;
    variants.setAttribute("aria-label", product.option);
    for (const [variant, label] of Object.entries(product.variants)) variants.add(new Option(label, variant));
    if (variants.length > 1) {
      variants.add(new Option(`Выберите вариант`, "", true, true), 0);
      if (size && Object.hasOwn(product.variants, size)) variants.value = size;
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
        window.bellezzaAssistant.prepare(id, variants.value);
        return;
      }
      cart.value = JSON.stringify({[`${id}/${variants.value}`]: 1});
    });
    return checkout;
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
          row.append(checkoutOffer(slug, sizeSelect.value));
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
  reset.addEventListener("click", () => {
    context = {};
    chat.replaceChildren();
    journal.replaceChildren();
    question.value = "";
    prompts.hidden = false;
    showIntro();
    question.focus();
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
    const query = question.value.trim().replace(/\s+/gu, " ");
    if (!query || submit.disabled) return;
    clearTimeout(offerTimer);
    const productId = currentProduct;
    if (productId && productId !== context.card) {
      const filters = products[productId].option === "Размер" && sizeSelect.value ? {size: sizeSelect.value} : {};
      context = {id: productId, card: productId, filters, recent: context.recent};
    }
    submit.disabled = true;
    reset.disabled = true;
    prompts.hidden = true;
    question.value = "";
    question.focus({preventScroll: true});
    const reply = element("div", null, "assistant-message");
    const message = element("p", "Подбираю…");
    reply.append(message);
    chat.append(element("p", query, "assistant-user-message"), reply);
    chat.scrollTop = chat.scrollHeight;
    try {
      const answer = await answerCatalogQuestion(products, query, context, interpretCatalogQuery, requestCatalogueModel,
        requestCatalogueModel, orderAnswer);
      if (answer.order) {
        context = answer.context;
        if (openCart) reply.append(action("Открыть корзину", "button button-outline", () => {
          setPanel(false);
          openCart();
        }));
      } else {
        const recent = [...(context.recent || []), {role: "user", content: query},
          {role: "assistant", content: Array.from(answer.message).slice(0, 480).join("")}].slice(-8);
        context = {...answer.context, recent, previous: query, order: false};
      }
      message.textContent = answer.message;
      showProducts(reply, answer.ids, answer.size);
      if (answer.checkout) reply.append(checkoutOffer(answer.checkout, answer.size));
      journal.replaceChildren(...answer.trace.map(step => element("li", step)));
    } catch {
      message.textContent = "Не удалось ответить. Попробуйте ещё раз.";
    } finally {
      submit.disabled = false;
      reset.disabled = false;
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
    },
  };
}
