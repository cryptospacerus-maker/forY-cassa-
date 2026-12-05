const aliases = {
  category: {
    outerwear: /пальто|верхн[яеую]+ одежд/,
    dresses: /плать\p{L}*/,
    jackets: /жакет\p{L}*|пиджак\p{L}*/,
    trousers: /брюк\p{L}*|штан\p{L}*/,
    blouses: /блуз\p{L}*|рубаш\p{L}*/,
    bags: /сумк\p{L}*|клатч\p{L}*/,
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
const filler = /^(хочу|чтобы|было|ищу|найди|нужен|нужно|нужна|покажи|подбери|подобрать|мне|на|для|из|с|со|такое|такая|такой|же|похожее|похожую|похожий|но|в|цвета|цвет|размер|размера|размере|до|за|не|кроме|дороже|руб|рублей|тысяч|тысячи|тыс|₽|есть|какие|какой|ли|тогда|а|подберите|пожалуйста|наличии|расскажи|про)$/i;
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

async function requestCatalogueModel(query, dialogue, search) {
  try {
    if (window.bellezzaAssistant) {
      return {filters: await window.bellezzaAssistant.interpret(query)};
    }
    const response = await fetch("assistant.php", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({query, dialogue, ...search}),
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

export async function searchCatalogue(catalogue, query, request = requestCatalogueModel) {
  const local = parseQuery(query);
  const localMatches = findProducts(catalogue, local);
  const {terms, ...conditions} = local;
  const pool = localMatches.length ? localMatches
    : Object.keys(conditions).length ? findProducts(catalogue, conditions) : [];
  const candidates = Object.keys(local).length ? pool.slice(0, 12).map(([id]) => id) : [];
  const model = await request(query, undefined, {mode: "search", candidates});
  const ranking = Array.isArray(model?.ranked_ids) ? [...new Set(model.ranked_ids.filter(id => candidates.includes(id)))] : [];
  const filtersFromModel = Object.fromEntries(Object.entries(model?.filters || {}).filter(([field, value]) =>
    Object.hasOwn(aliases, field) && typeof value === "string" && Object.hasOwn(aliases[field], value)));
  // A model suggestion cannot replace explicit constraints or hide an exact match.
  if (localMatches.length && Object.keys(local).length && (local.category || local.terms || ranking.length)) {
    return {filters: local, ranking, modelUsed: ranking.length > 0};
  }
  if (model?.intent === "outside" && !localMatches.length) return {filters: local, ranking, modelUsed: false};
  const useModel = Object.keys(filtersFromModel).length > 0;
  if (!useModel) {
    const fallback = await resolveCatalogQuery(catalogue, query, {}, undefined, async () => null);
    return {...fallback, ranking};
  }
  const filters = {...filtersFromModel, ...local};
  if (filters.color === filters.excludedColor) delete filters.color;
  if (filters.material === filters.excludedMaterial) delete filters.material;
  const requiredTerms = terms?.filter(term => literalProductTerms.test(term));
  if (requiredTerms?.length) filters.terms = requiredTerms;
  else if (local.category || local.terms) delete filters.terms;
  return {filters, ranking, modelUsed: true};
}

const colourAlternatives = {
  Белый: ["Молочный", "Бежевый"], Молочный: ["Белый", "Бежевый"], Бежевый: ["Молочный", "Коричневый"],
  Чёрный: ["Графитовый", "Тёмно-синий"], Серый: ["Графитовый"], Графитовый: ["Серый", "Чёрный"],
};
const styles = {
  soft: /мягч|мягк|нежн|светлее/,
  minimal: /лаконич|минимали|сдержан|спокойн/,
  accent: /акцент|выразительн|ярче|ярк/,
};
const showOptions = /(?:какие|где)\s+(?:еще\s+)?(?:вариант|цвет|модел)|другие цвет|что еще (?:есть|можно)|(?:покаж\p{L}*|дай)(?:\s+(?:мне|еще|другие|все)){0,2}\s+(?:вариант|модел)|покажи (?:все|еще)(?:\s|$)/u;
const stylingRequest = /(?:с чем|как)\s+(?:п(?:о)?носить|носить|сочетать|надеть)|что надеть|что (?:к|под) (?:нему|ней|платью|пальто)|(?:собер\p{L}*|собира\p{L}*|подбер\p{L}*|подб[ои]р\p{L}*|хочу|нуж\p{L}*)[^.?!]{0,40}(?:образ|комплект|сочетани)|(?:образ|комплект)[^.?!]{0,30}(?:на (?:вечер|ужин|свидание)|в офис|на работу)|(?:дополни|дополнить)\s+(?:образ|платье|пальто)/u;
const absentCategory = /(?:^|[^\p{L}])(?:обув\p{L}*|туфл\p{L}*|кроссов\p{L}*|сапог\p{L}*|серьг\p{L}*|украшени\p{L}*)(?!\p{L})/u;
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
  const asksOptions = showOptions.test(text);
  const localStyle = Object.keys(styles).find(style => styles[style].test(text));
  const stylingChange = /добав|замени|поменя|вместо|подбери|а если|а можно|подешевле/u.test(text);
  const explicitLook = stylingRequest.test(text) || Boolean(context.look && !asksOptions
    && (localStyle || stylingChange && (parsed.category || parsed.maximum !== undefined || absentCategory.test(text))));
  const hasSelectionChange = Object.keys(parsed).some(field => field !== "terms");
  const explicitRefinement = hasSelectionChange && !parsed.terms && Boolean(parsed.category || selection.category);
  const model = dialogue && !isService && !explicitLook && !asksOptions && !explicitRefinement ? await dialogue(query, {
    card: context.card,
    previous: context.previous,
    recent: context.recent,
    shown: context.shown,
    styling: Boolean(context.look),
    filters: Object.fromEntries(Object.entries(selection).filter(([field]) => filterStates.has(field))),
  }) : null;
  const shown = (context.shown || []).filter(id => Object.hasOwn(catalog, id)).slice(0, 3);
  const ordinal = text.match(/(?<!\p{L})(перв\p{L}*|втор\p{L}*|трет\p{L}*)(?!\p{L})/u)?.[0];
  const positions = {пер: 1, вто: 2, тре: 3};
  const position = positions[ordinal?.slice(0, 3)] || model?.position;
  const referenced = shown[position - 1];
  const words = new Set(text.match(/[\p{L}\p{N}]+/gu));
  const named = Object.entries(catalog).filter(([, product]) => {
    const [, ...modelName] = normalized(product.name).split(" ");
    return (!parsed.category || product.category === parsed.category) && modelName.every(word => words.has(word));
  });
  const namedId = named.length === 1 ? named[0][0] : undefined;
  if (isService || (!hasSelectionChange && !explicitLook && !asksOptions
      && ["service", "order", "outside", "greeting", "acknowledgement"].includes(model?.intent))) {
    return {intent: isService ? "service" : model.intent, filters: {}, modelUsed: Boolean(model)};
  }
  if (!explicitLook && (model?.intent === "compare" || /сравни|чем (?:они |эти )?отлича/u.test(text))) {
    const comparison = Number.isInteger(model.second_position) ? [referenced, shown[model.second_position - 1]]
      : referenced ? [context.card, referenced] : shown.slice(0, 2);
    const ids = [...new Set(comparison.filter(id => id && Object.hasOwn(catalog, id)))];
    return {intent: "compare", ids: ids.length > 1 ? ids : [], filters: {}, modelUsed: model?.intent === "compare"};
  }
  if (!explicitLook && (model?.intent === "select" || /возьму|беру|выбираю/u.test(text) && (position || namedId))) {
    const id = namedId || referenced || (!position ? context.id || (shown.length === 1 ? shown[0] : null) : null);
    const size = parsed.size || context.look?.filters.size || selection.size;
    return {intent: "select", id, size, filters: {}, modelUsed: model?.intent === "select"};
  }
  const advice = explicitLook || model?.intent === "advice";
  const localDetail = /какой материал|состав|из чего|сколько стоит|цена|уход|какие размеры|какая ткань|что за ткань/.test(text);
  if (!advice && (localDetail || model?.intent === "details" && !hasSelectionChange) && !asksOptions) {
    const scoped = findProducts(catalog, {category: parsed.category, line: parsed.line});
    const id = position ? referenced : namedId ? namedId : !parsed.category && !parsed.line ? context.id || context.card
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
  if (selection.category && !parsed.category) delete meaningful.category;
  if (advice) {
    const cardReference = card && /(?:этот|эту|это|эти|этого|этой)\s+(?:пальто|платье|жакет|блуз\p{L}*|брюки|сумк\p{L}*)/u.test(text)
      ? context.card : undefined;
    const anchor = namedId || referenced || cardReference || context.look?.source || context.id || shown[0] || context.card;
    const askedCategory = parsed.category || (model?.intent === "advice" ? model.filters?.category : undefined);
    const isAccessory = ["bags", "perfume"].includes(askedCategory);
    const asksCompanion = /(?:с чем|сочет|дополни|добав|замени|поменя|\sк\s)/u.test(text);
    const category = catalog[anchor] && askedCategory !== catalog[anchor].category && (isAccessory || asksCompanion)
      ? askedCategory : undefined;
    const style = localStyle || (Object.hasOwn(styles, model?.style) ? model.style : context.look?.style);
    const {terms, ...conditions} = parsed;
    const previous = cardReference && context.look?.source !== cardReference
      ? {size: selection.size} : context.look?.filters || selection;
    const filters = {...previous, ...meaningful, ...conditions};
    delete filters.terms;
    if (category && filters.category === category) filters.category = catalog[anchor].category;
    const accessoryColor = category ? conditions.color : undefined;
    if (category) {
      // A colour requested for an accessory does not replace the anchor's colour.
      const priorColor = previous.color;
      if (priorColor) filters.color = priorColor;
      else delete filters.color;
    }
    const source = catalog[anchor] && (namedId || referenced || cardReference || !(filters.category && filters.category !== catalog[anchor].category)
      && !(filters.color && filters.color !== catalog[anchor].color)) ? anchor : undefined;
    return {intent: "advice", source, filters, category, accessoryColor, style, missing: absentCategory.test(text), modelUsed};
  }
  if (options) {
    if (/какие\s+(?:еще\s+)?цвет|другие цвет/u.test(text)) {
      delete inherited.color;
      delete inherited.terms;
    }
    const filters = {...inherited, ...parsed};
    delete filters.terms;
    if (!Object.keys(filters).length && !shown.length) return {intent: "clarify", filters};
    return {intent: "options", filters, more: /еще|другие/u.test(text) ? shown : [], modelUsed};
  }
  if (absentCategory.test(text) && !parsed.category) return {intent: "unavailable", filters: {}};
  if (Object.keys(meaningful).length || model?.intent === "clarify" || model?.intent === "search"
      || hasSelectionChange && (inherited.category || parsed.category)) {
    const filters = {...inherited, ...meaningful, ...parsed};
    if (inherited.category && !parsed.category && (parsed.color || parsed.size || parsed.excludedColor)) {
      filters.category = inherited.category;
    }
    const required = parsed.terms?.filter(term => literalProductTerms.test(term));
    const namedTerms = parsed.terms?.filter(term => Object.values(catalog).some(product =>
      normalized(product.name).split(" ").slice(1).includes(term)));
    const exactTerms = [...new Set([...(required || []), ...(namedTerms || [])])];
    if (exactTerms.length) filters.terms = exactTerms;
    else if (!inherited.terms) delete filters.terms;
    else filters.terms = inherited.terms;
    if (parsed.excludedColor && parsed.excludedColor === filters.color) delete filters.color;
    if (parsed.excludedMaterial && parsed.excludedMaterial === filters.material) delete filters.material;
    if (model?.intent === "clarify" && !hasSelectionChange && !Object.keys(meaningful).length) {
      return {intent: "clarify", filters: {}, modelUsed};
    }
    return {intent: Object.keys(filters).length ? "find" : "clarify", filters, modelUsed};
  }
  if (/^(здравств|привет|добрый день|доброе утро)/.test(text)) return {intent: "greeting", filters: {}};
  if (/^(спасибо|благодарю)/.test(text)) return {intent: "acknowledgement", filters: {}};
  const result = await resolveCatalogQuery(catalog, query, inherited, undefined, dialogue ? async () => null : interpret);
  return {intent: Object.keys(result.filters).length ? "find" : "clarify", ...result};
}

const layers = {
  dresses: [["jackets", "outerwear"], ["bags"]],
  outerwear: [["dresses", "jackets"], ["bags"]],
  jackets: [["trousers"], ["blouses"]],
  trousers: [["blouses"], ["jackets"]],
  blouses: [["trousers"], ["jackets"]],
  bags: [["dresses"], ["jackets", "outerwear"]],
  perfume: [["dresses"], ["bags"]],
};
const softColors = ["Молочный", "Бежевый", "Розовый", "Голубой"];
const neutralColors = ["Чёрный", "Графитовый", "Серый", "Тёмно-синий", "Молочный", "Бежевый"];

function buildLook(catalog, request) {
  const {size, maximum, excludedColor, excludedMaterial, occasion} = request.filters;
  const fits = product => !size || product.option !== "Размер" || Object.hasOwn(product.variants, size);
  const pieces = findProducts(catalog, {excludedColor, excludedMaterial}).filter(([, product]) =>
    fits(product) && Object.keys(product.variants).length && Number.isSafeInteger(product.minor) && product.minor > 0);
  const anchorFilters = {...request.filters};
  delete anchorFilters.maximum;
  if (!request.source && !anchorFilters.category) anchorFilters.category = occasion === "Вечер" ? "dresses" : "trousers";
  const anchors = request.source ? pieces.filter(([id, product]) => id === request.source
      && (!anchorFilters.color || product.color === anchorFilters.color))
    : findProducts(catalog, anchorFilters).filter(([id]) => pieces.some(([piece]) => piece === id));
  const withinBudget = items => maximum === undefined || items.reduce((sum, [, product]) => sum + product.minor, 0) <= maximum;
  let best = [];
  let bestScore = -Infinity;
  for (const [rank, anchor] of anchors.entries()) {
    if (!withinBudget([anchor])) continue;
    const [anchorId, base] = anchor;
    const slots = request.category ? [[request.category]] : layers[base.category];
    const score = product => {
      const color = product.color;
      const style = request.style === "soft" ? Number(softColors.includes(color)) * 8
        : request.style === "accent" ? Number(!neutralColors.includes(color) && color !== base.color) * 8
        : Number(neutralColors.includes(color)) * 3;
      return style + Number(product.line === base.line) * 3
        + Number(occasion && containsFacet(product, "occasion", occasion)) * 3
        + Number(color === base.color);
    };
    const choices = slots.map(categories => [null, ...pieces.filter(([id, product]) =>
      id !== anchorId && categories.includes(product.category)
      && (!request.accessoryColor || product.color === request.accessoryColor))]);
    for (const first of choices[0]) {
      for (const second of choices[1] || [null]) {
        const items = [anchor, first, second].filter(Boolean);
        if (!withinBudget(items)) continue;
        const value = items.slice(1).reduce((sum, [, product]) => sum + score(product), 0) - rank * 2;
        if (items.length < best.length || items.length === best.length && value <= bestScore) continue;
        best = items;
        bestScore = value;
      }
    }
  }
  return request.missing ? [] : best.map(([id]) => id);
}

// Тёма proposes items, including clearly marked colour alternatives when necessary.
function tyoma(catalog, request) {
  if (request.intent === "advice") {
    return {ids: buildLook(catalog, request), filters: {}};
  }
  if (["details", "select"].includes(request.intent) && Object.hasOwn(catalog, request.id)) {
    return {ids: [request.id], filters: {}};
  }
  if (request.intent === "compare") return {ids: request.ids, filters: {}};
  if (!["find", "options"].includes(request.intent)) return {ids: [], filters: request.filters};
  const exact = findProducts(catalog, request.filters);
  if (exact.length || !request.filters.color) {
    const colors = new Set();
    const matches = request.more?.length ? exact.filter(([id]) => !request.more.includes(id)) : exact;
    const distinct = request.intent === "options" && !request.filters.color ? matches.filter(([, item]) => {
      if (colors.has(item.color)) return false;
      colors.add(item.color);
      return true;
    }) : matches;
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
  if (request.intent === "service") return "Bellezza — одежда с парижским кроем, сумки и парфюм. Могу показать коллекции или помочь подобрать вещи для конкретного случая.";
  if (request.intent === "acknowledgement") return "Пожалуйста! Если захотите сравнить варианты или уточнить размер, я помогу.";
  if (request.intent === "unavailable" || request.missing) {
    return "Такой категории в каталоге Bellezza нет. Могу подобрать одежду или сумку из нашей витрины.";
  }
  if (request.intent === "advice") {
    if (!ids.length) return "С этими условиями не нашлось основы для образа. Какое условие можно изменить?";
    const [base, ...pieces] = ids.map(id => catalog[id]);
    if (!pieces.length) return `Основа — «${base.name}». Подходящего дополнения по этим условиям пока нет.`;
    const total = rubles.format([base, ...pieces].reduce((sum, item) => sum + item.minor, 0) / 100);
    const additions = pieces.map(item => `«${item.name}»`).join(" и ");
    const accent = request.style === "soft" ? "Для более мягкого образа" : request.style === "accent"
      ? "Для более выразительного образа" : "Для этого образа";
    return `${accent} возьмём за основу «${base.name}» и добавим ${additions}. Вместе — ${total}. Хотите поменять одну из вещей?`;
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
    if (request.more?.length) return "Я уже показал варианты по этим условиям. Хотите посмотреть другие оттенки или фасоны?";
    if (request.filters.maximum !== undefined) return `До ${rubles.format(request.filters.maximum / 100)} с этими условиями ничего не нашёл. Хотите изменить бюджет или одну из характеристик?`;
    if (request.filters.size) return `С размером ${request.filters.size} вариантов не нашёл. Рассмотреть другой размер или фасон?`;
    return "В каталоге нет вариантов с такими условиями. Какое из них можно изменить?";
  }
  if (request.intent === "options") return `${ids.length === 1 ? "Вот подходящая модель" : "Вот подходящие модели"}: ${ids.map(id => catalog[id].name).join(", ")}. ${request.filters.size ? `Размер ${request.filters.size} есть в каталоге.` : "Какой вариант вам ближе?"}`;
  if (request.filters.color) return `Под ваш запрос ${ids.length === 1 ? "подходит" : "подходят"} ${ids.map(id => `«${catalog[id].name}»`).join(" и ")}.${request.filters.size ? ` Размер ${request.filters.size} есть в каталоге.` : ids.some(id => catalog[id].option === "Размер") ? " Какой размер вам нужен?" : ""}`;
  if (ids.every(id => catalog[id].option === "Размер") && !request.filters.size) {
    const sizes = [...new Set(ids.flatMap(id => Object.values(catalog[id].variants)))].join(", ");
    return `Показываю подходящие модели. Какой размер вам нужен? Среди этих вариантов есть ${sizes}.`;
  }
  return "Вот что подходит по вашим условиям.";
}

export async function answerCatalogQuestion(catalog, query, context = {}, interpret = interpretCatalogQuery, dialogue, orderAnswer) {
  const request = await igoryok(catalog, query, context, interpret, dialogue);
  if (request.intent === "order") {
    const message = orderAnswer ? await orderAnswer(query) : "Статус подтверждённого заказа можно посмотреть в корзине.";
    return {message, ids: [], order: true, context: {...context, order: true}, trace: ["Статус — из заказов Bellezza"]};
  }
  const candidates = tyoma(catalog, request);
  const ids = andryukha(catalog, candidates);
  const message = ksyu(catalog, request, ids, candidates.alternative);
  let next = context;
  if (["find", "options"].includes(request.intent)) {
    next = {...context, id: ids.length === 1 && !candidates.alternative ? ids[0] : null, filters: request.filters, shown: ids.length ? ids : context.shown, look: null};
  }
  if (request.intent === "select" && ids.length === 1) next = {...context, id: ids[0], look: null};
  if (request.intent === "advice" && ids.length) {
    next = {...context, id: ids[0], shown: ids, look: {source: ids[0], filters: request.filters, style: request.style}};
  }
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
      "Ксю — сформировала ответ по каталогу",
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
  let ranking = [];
  let searching = false;
  let searched = false;
  let visibleVoice;

  function removeFilter(key) {
    pending++;
    interpreted = false;
    searching = false;
    ranking = [];
    delete filters[key];
    render();
    updateComparisonEntry();
    offerSearchHelp();
    $("discovery-filters").querySelector("button")?.focus();
  }

  function searchMatches() {
    if (!searched) return [];
    const rank = new Map(ranking.map((id, index) => [id, index]));
    return findProducts(products, filters).sort(([a], [b]) =>
      (rank.get(a) ?? ranking.length) - (rank.get(b) ?? ranking.length));
  }

  function render() {
    const found = searchMatches();
    const grid = $("discovery-grid");
    const numeric = new Intl.NumberFormat("ru");
    let summary = "Введите запрос в строке поиска.";
    if (searched) {
      summary = found.length
        ? `${interpreted ? "Условия уточнены помощником. " : ""}Найдено: ${found.length}.`
        : "Точного совпадения нет. Можно изменить или убрать одно из условий.";
    }
    $("discovery-summary").textContent = searching ? "Умный помощник уточняет запрос…" : summary;
    grid.setAttribute("aria-busy", String(searching));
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
      return comparableCard(id, card);
    }));
  }

  async function search(query) {
    closeOverlay();
    const sequence = ++pending;
    filters = parseQuery(query);
    ranking = [];
    interpreted = false;
    searching = true;
    searched = true;
    navigate("search");
    const result = await searchCatalogue(products, query);
    if (sequence !== pending) return;
    filters = result.filters;
    ranking = result.ranking;
    interpreted = result.modelUsed;
    searching = false;
    render();
    updateComparisonEntry();
    offerSearchHelp();
  }

  $("discovery-form").addEventListener("submit", event => {
    event.preventDefault();
    const query = field.value.trim().replace(/\s+/gu, " ");
    if (query) search(query).catch(() => {
      searching = false;
      render();
    });
  });
  field.addEventListener("focus", closeOverlay);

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
  const searchLauncher = $("discovery-assistant");
  const comparison = $("catalog-comparison");
  const comparisonOpen = $("comparison-open");
  const comparisonPickers = [$("comparison-first"), $("comparison-second")];
  const hint = $("discovery-hint");
  const hintOpen = $("discovery-hint-open");
  const hintText = hintOpen.querySelector(".hint-text");
  const hintTyping = hintText.querySelector(".hint-typing");
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let overlay = null;
  let returnFocus;
  let offerTimer;
  let typingTimer;
  let selected = [];
  let compared = [];
  let hintAction;
  let prefilledQuestion;
  const seenOffers = new Set();
  let currentView;
  let currentLine;
  let currentProduct;

  function setOverlay(next, trigger) {
    clearTimeout(offerTimer);
    clearInterval(typingTimer);
    overlay = next;
    if (trigger) returnFocus = trigger;
    panel.hidden = next !== "chat";
    comparison.hidden = next !== "comparison";
    hint.hidden = next !== "hint";
    const chatOpen = String(next === "chat");
    launcher.setAttribute("aria-expanded", chatOpen);
    searchLauncher.setAttribute("aria-expanded", chatOpen);
    comparisonOpen.setAttribute("aria-expanded", String(next === "comparison"));
  }

  function closeOverlay(restoreFocus = false) {
    setOverlay(null);
    if (restoreFocus === true) {
      const target = returnFocus?.isConnected && !returnFocus.closest("[hidden]") ? returnFocus : launcher;
      target.focus({preventScroll: true});
    }
  }

  function openChat(trigger, prefill) {
    if (!chat.childElementCount && currentProduct) {
      const intro = element("div", null, "assistant-message assistant-intro");
      const id = currentProduct;
      showProducts(intro, findProducts(products, {category: products[id].category}, id).slice(0, 3).map(([key]) => key));
      intro.append(checkoutOffer(id, sizeSelect.value));
      chat.append(intro);
    }
    showIntro();
    if (prefill && (!question.value.trim() || question.value === prefilledQuestion)) {
      prefilledQuestion = prefill;
      question.value = prefill;
    }
    setOverlay("chat", trigger);
    question.focus({preventScroll: true});
  }

  function availableComparisonIds() {
    if (currentView === "search") return searchMatches().map(([id]) => id);
    if (currentView === "catalog") {
      const category = categoryFilter.value === "all" ? undefined : categoryFilter.value;
      return findProducts(products, {line: currentLine, category}).map(([id]) => id);
    }
    if (currentProduct) return [currentProduct, ...findProducts(products, {category: products[currentProduct].category},
      currentProduct).map(([id]) => id)];
    return [];
  }

  function updateComparisonEntry() {
    comparisonOpen.hidden = !["catalog", "product", "search"].includes(currentView)
      || (new Set([...selected, ...availableComparisonIds()])).size < 2;
    comparisonOpen.setAttribute("aria-label", selected.length
      ? `Сравнить товары, выбрано ${selected.length} из 2` : "Сравнить товары");
    document.querySelectorAll("[data-compare-product]").forEach(button => {
      const picked = selected.includes(button.dataset.compareProduct);
      button.setAttribute("aria-pressed", String(picked));
      button.textContent = picked ? "В сравнении" : "Сравнить";
    });
  }

  function renderComparison() {
    const pair = compared.map(id => products[id]);
    const options = [...new Set([...compared, ...availableComparisonIds(), ...Object.keys(products)])];
    comparisonPickers.forEach((select, index) => {
      select.replaceChildren(...options.filter(id => id !== compared[1 - index]).map(id =>
        new Option(products[id].name, id)));
      select.value = compared[index];
    });
    const table = element("table", null, "comparison-table");
    const head = element("thead");
    const headers = element("tr");
    const corner = element("th");
    corner.append(element("span", "Характеристика", "sr-only"));
    headers.append(corner);
    for (const [index, product] of pair.entries()) {
      const id = compared[index];
      const th = element("th");
      th.scope = "col";
      const link = element("a");
      link.href = `browse.php?product=${id}`;
      const photo = element("img");
      photo.src = `assets/${id}-${product.frames.includes("front") ? "front" : "model"}.webp?v=7`;
      photo.alt = "";
      photo.width = photo.height = 120;
      link.append(photo, element("span", product.name));
      th.append(link);
      headers.append(th);
    }
    head.append(headers);
    const body = element("tbody");
    const rows = [
      ["Цена", product => prices.format(product.minor / 100)],
      ["Цвет", product => product.color],
      ["Варианты в каталоге", product => Object.values(product.variants).join(", ")],
      ["Описание", product => product.description],
      ["Материал и уход", product => product.material],
    ];
    for (const [label, value] of rows) {
      const row = element("tr");
      const values = pair.map(value);
      if (values[0] !== values[1]) row.className = "comparison-difference";
      const name = element("th", label);
      name.scope = "row";
      row.append(name, ...values.map(text => element("td", text)));
      body.append(row);
    }
    table.append(head, body);
    $("comparison-content").replaceChildren(table);
  }

  function openComparison(trigger, explicit = []) {
    const preferred = currentProduct ? [currentProduct] : [];
    compared = [...new Set([...explicit, ...preferred, ...selected, ...availableComparisonIds()])]
      .filter(id => Object.hasOwn(products, id)).slice(0, 2);
    if (compared.length !== 2) return;
    renderComparison();
    setOverlay("comparison", trigger);
    $("comparison-title").focus({preventScroll: true});
  }

  function comparableCard(id, card) {
    const item = element("div", null, "comparable-card");
    const button = action("Сравнить", "compare-card-action", () => {
      if (selected.includes(id)) selected = selected.filter(key => key !== id);
      else selected = [...selected.slice(-1), id];
      updateComparisonEntry();
      if (selected.length === 2) openComparison(button, selected);
    });
    button.dataset.compareProduct = id;
    button.setAttribute("aria-label", `Сравнить: ${products[id].name}`);
    button.setAttribute("aria-pressed", String(selected.includes(id)));
    if (selected.includes(id)) button.textContent = "В сравнении";
    item.append(card, button);
    return item;
  }

  function showHint(text, onActivate, focusTarget, target = "catalog-assistant") {
    if (overlay !== null || document.hidden || document.querySelector("dialog[open]")
        || document.activeElement?.matches("input, textarea, select")) return;
    hintAction = onActivate;
    hintOpen.setAttribute("aria-label", text);
    hintOpen.setAttribute("aria-controls", target);
    hintText.dataset.label = text;
    hintTyping.textContent = motion.matches ? text : "";
    setOverlay("hint", focusTarget);
    if (motion.matches) return;
    let length = 0;
    typingTimer = setInterval(() => {
      hintTyping.textContent = text.slice(0, ++length);
      if (length === text.length) clearInterval(typingTimer);
    }, 22);
  }

  function offerSearchHelp() {
    if (currentView !== "search" || searching || !searched || searchMatches().length) return;
    showHint("Нет совпадений? Подберём похожее", () => openChat(launcher, field.value), launcher);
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
      const variant = size && Object.hasOwn(product.variants, size) ? size : undefined;
      link.append(image, element("strong", `${product.name}${variant ? " · " + product.variants[variant] : ""}`),
        element("span", product.color), element("span", prices.format(product.minor / 100)));
      link.addEventListener("click", event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        active = {id, size: variant};
        closeOverlay();
        navigate(`piece/${id}`);
      });
      cards.append(link);
    }
    parent.append(cards);
    if (ids.length > 1) {
      const compare = action("Сравнить два товара", "assistant-inline-compare", () => openComparison(compare, ids));
      compare.setAttribute("aria-controls", "catalog-comparison");
      parent.append(compare);
    }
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
        closeOverlay();
        window.bellezzaAssistant.prepare(id, variants.value);
        return;
      }
      cart.value = JSON.stringify({[`${id}/${variants.value}`]: 1});
    });
    return checkout;
  }

  function contextualOffer(view, slug) {
    clearTimeout(offerTimer);
    if (view !== currentView || slug !== (currentProduct || currentLine || undefined)) {
      if (currentView === "search" && view !== "search") {
        pending++;
        searching = false;
      }
      closeOverlay();
    }
    currentView = view;
    currentProduct = view === "product" ? slug : null;
    currentLine = view === "catalog" && Object.values(products).some(product => product.line === slug) ? slug : null;
    updateComparisonEntry();
    if (view === "search") {
      offerSearchHelp();
      return;
    }
    scheduleHint();
  }

  function scheduleHint() {
    clearTimeout(offerTimer);
    if (!["catalog", "product"].includes(currentView) || overlay) return;
    const key = `${currentView}/${currentProduct || currentLine || ""}/${categoryFilter.value}`;
    if (seenOffers.has(key)) return;
    offerTimer = setTimeout(() => {
      if (currentProduct && !comparisonOpen.hidden) {
        showHint("Сравнить с похожей моделью?", () => openComparison(comparisonOpen), comparisonOpen, "catalog-comparison");
      } else {
        const category = categories[categoryFilter.value]?.toLowerCase();
        const prefill = category ? `Подберите ${category} ` : "Подберите ";
        showHint("Подобрать по размеру или бюджету?", () => openChat(launcher, prefill), launcher);
      }
      if (overlay === "hint") seenOffers.add(key);
    }, 5000);
  }

  for (const event of ["pointerdown", "keydown", "wheel", "touchmove", "focusout"]) {
    document.addEventListener(event, scheduleHint, {passive: true});
  }

  function toggleChat(trigger) {
    if (overlay === "chat") closeOverlay(true);
    else openChat(trigger, trigger === searchLauncher ? field.value.trim() : undefined);
  }
  launcher.addEventListener("click", () => toggleChat(launcher));
  searchLauncher.addEventListener("click", () => toggleChat(searchLauncher));
  comparisonOpen.addEventListener("click", () => {
    if (overlay === "comparison") closeOverlay(true);
    else openComparison(comparisonOpen, currentView === "product" ? [] : selected);
  });
  comparisonPickers.forEach((select, index) => select.addEventListener("change", () => {
    compared[index] = select.value;
    renderComparison();
    select.focus({preventScroll: true});
  }));
  hintOpen.addEventListener("click", () => hintAction?.());
  $("discovery-hint-close").addEventListener("click", () => closeOverlay(true));
  $("catalog-assistant-close").addEventListener("click", () => closeOverlay(true));
  $("comparison-close").addEventListener("click", () => closeOverlay(true));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && overlay && !document.querySelector("dialog[open]")) closeOverlay(true);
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
  const productLauncher = $("catalog-assistant-product");
  productLauncher.addEventListener("click", () => openChat(productLauncher));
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
      const answer = await answerCatalogQuestion(products, query, context, interpretCatalogQuery, requestCatalogueModel, orderAnswer);
      if (answer.order) {
        context = answer.context;
        if (openCart) reply.append(action("Открыть корзину", "button button-outline", () => {
          closeOverlay();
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
    comparableCard,
    closeOverlay,
    contextualOffer,
    renderProduct(key) {
      const choice = active?.id === key ? active.size : null;
      active = {id: key, size: choice};
      if (choice && Object.hasOwn(products[key].variants, choice)) sizeSelect.value = choice;
    },
  };
}
