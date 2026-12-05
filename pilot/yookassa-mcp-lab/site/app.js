import { findProducts, setupDiscovery } from "./discovery.js?v=13";

"use strict";

const collections = {
  nuit: { name: "Nuit", caption: "Пальто и вечерние платья." },
  ligne: { name: "Ligne", caption: "Жакеты, брюки и сумки." },
  voile: { name: "Voile", caption: "Шёлковые блузы и парфюм." },
  atelier: { name: "Atelier", caption: "Строгий крой, плотные ткани и аксессуары." },
  rive: { name: "Rive", caption: "Лён, лёгкие силуэты и одежда на каждый день." },
};
const catalogGrid = document.querySelector("#catalog-products");
const categoryFilter = document.querySelector("#catalog-category");
let products;
try {
  const response = await fetch("catalog.json?v=7");
  if (!response.ok) throw new Error();
  products = await response.json();
} catch {
  catalogGrid.textContent = "Каталог не загрузился. Обновите страницу.";
  document.querySelector("#catalog-view").hidden = false;
  document.querySelector("#store-view").hidden = true;
  throw new Error("Bellezza catalogue is unavailable");
}
const frameLabels = { front: "Вид спереди", back: "Вид сзади", model: "На модели", detail: "Крупный план" };
const categories = {
  outerwear: "Верхняя одежда", dresses: "Платья", jackets: "Жакеты",
  trousers: "Брюки", blouses: "Блузы", bags: "Сумки", perfume: "Парфюм",
};
const orderStatuses = { paid: "Оплачен", awaiting_payment: "Ожидает оплаты" };
const paymentStatuses = { succeeded: "Успешен", pending: "Ожидает оплаты", waiting_for_capture: "Ожидает подтверждения", canceled: "Отменён" };
const outcomes = {
  matched: "Данные совпадают",
  mismatch: "Найдено расхождение",
  insufficient_data: "Не хватает данных",
  tool_error: "Ошибка источника платежей",
};
const savedKey = "bellezza-demo-v1";
const rounds = window.reconciliationDemo;
const cartView = document.querySelector("#cart-view");
const cartContents = document.querySelector("#cart-content");
const orderField = document.querySelector("#order-id");
const reportPanel = document.querySelector("#report");
const toast = document.querySelector("#toast");
const formatMoney = new Intl.NumberFormat("ru-RU", {
  style: "currency", currency: "RUB", minimumFractionDigits: 0, maximumFractionDigits: 2,
});
let state = readState();
let activeCartOrder = null;
let toastTimer;
let pendingOrder;
let selectedProduct;
const sections = [...document.querySelectorAll("[data-view]")];
const productGallery = document.querySelector("#product-gallery");
const galleryDialog = document.querySelector("#gallery-dialog");
const cartNotice = document.querySelector("#cart-notice");
const purchaseStatus = document.querySelector("#cart-purchases-status");
const cartPurchases = document.querySelector("#cart-purchases");
const cartStatus = document.querySelector("#cart-order-status");
const fulfillment = {paid: "Оплачен", packed: "Собран", shipping: "В доставке", pickup: "В пункте получения Bellezza"};
const pickupDate = new Intl.DateTimeFormat("ru-RU", {day: "numeric", month: "long", timeZone: "UTC"});
let featuredPurchase = null;
let customerOrders = [];
let ordersRequest;

function readState() {
  try {
    const saved = JSON.parse(localStorage.getItem(savedKey));
    if (saved?.cart && saved.orders) {
      saved.cart = Object.fromEntries(Object.entries(saved.cart).filter(([key, count]) => {
        const [product, variant] = key.split("/");
        return Object.hasOwn(products, product) && Object.hasOwn(products[product].variants, variant)
          && Number.isInteger(count) && count > 0 && count <= 20;
      }));
      return saved;
    }
  } catch {
    // The demo remains available when the browser blocks storage.
  }
  return { cart: {}, orders: {}, sequence: 2000 };
}

function saveState() {
  try {
    localStorage.setItem(savedKey, JSON.stringify(state));
  } catch {
    // Current-tab state is enough for the demo.
  }
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function action(label, className, callback) {
  const button = element("button", label, className);
  button.type = "button";
  button.addEventListener("click", callback);
  return button;
}

function money(minor) {
  return formatMoney.format(minor / 100);
}

function quantity() {
  return Object.values(state.cart).reduce((total, count) => total + count, 0);
}

function indicateCart() {
  const count = quantity();
  document.querySelector("#cart-count").textContent = count;
  document.querySelector("#open-cart").setAttribute("aria-label", `Корзина, товаров: ${count}`);
}

function showToast(message) {
  clearTimeout(toastTimer);
  toast.hidden = false;
  toast.textContent = message;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 2500);
}

function changeQuantity(key, delta) {
  const count = Math.min(20, (state.cart[key] || 0) + delta);
  if (count > 0) state.cart[key] = count;
  else delete state.cart[key];
  saveState();
  indicateCart();
  if (!cartView.hidden) renderCart();
}

function cartItem(key) {
  const [slug, variant] = key.split("/");
  const product = products[slug];
  return { ...product, slug, variant: product.variants[variant] };
}

function createOrder() {
  if (!quantity()) return;
  const amount = Object.entries(state.cart).reduce(
    (total, [key, count]) => total + cartItem(key).minor * count, 0,
  );
  state.sequence += 1;
  const id = `ORD-${state.sequence}`;
  state.orders[id] = { id, status: "awaiting_payment", amount_minor: amount, currency: "RUB", payment_id: null };
  activeCartOrder = id;
  state.cart = {};
  saveState();
  indicateCart();
  renderCart();
}

function simulatePayment(id) {
  const order = state.orders[id];
  order.payment_id = `demo-cart-${id.slice(4)}`;
  saveState();
  renderCart();
}

function showOrder(id) {
  pendingOrder = id;
  if (location.hash === "#orders") updateRoute(true);
  else location.hash = "orders";
}

function renderCart() {
  const selectedOrder = state.orders[activeCartOrder];
  cartContents.replaceChildren();
  if (selectedOrder) {
    const actions = element("div", null, "cart-actions");
    const paymentMessage = selectedOrder.payment_id
      ? "Имитатор вернул успешный платёж. Заказ по сценарию всё ещё ожидает оплаты."
      : "Для заказа можно имитировать успешный платёж и затем проверить расхождение.";
    cartContents.append(element("p", `Заказ ${selectedOrder.id} на ${money(selectedOrder.amount_minor)}`, "cart-total"),
      element("p", paymentMessage, "cart-info"), actions);
    if (!selectedOrder.payment_id) {
      actions.append(action("Имитировать оплату", "button button-dark", () => simulatePayment(selectedOrder.id)));
    }
    actions.append(action("Сверить заказ", "button button-outline", () => showOrder(selectedOrder.id)));
    return;
  }
  if (!quantity()) {
    cartContents.append(element("p", "Вы пока ничего не добавили.", "cart-info"));
    return;
  }

  let sum = 0;
  Object.entries(state.cart).forEach(([key, count]) => {
    const product = cartItem(key);
    sum += product.minor * count;
    const line = element("div", null, "cart-line");
    const minus = action("−", "qty-button", () => changeQuantity(key, -1));
    minus.setAttribute("aria-label", `Уменьшить количество: ${product.name}, ${product.variant}`);
    const plus = action("+", "qty-button", () => changeQuantity(key, 1));
    plus.disabled = count >= 20;
    plus.setAttribute("aria-label", `Увеличить количество: ${product.name}, ${product.variant}`);
    const title = element("div", null, "cart-item-name");
    const itemLink = element("a", product.name);
    itemLink.href = `browse.php?product=${product.slug}`;
    const image = element("img", null, "cart-photo");
    const cover = products[product.slug].frames.includes("front") ? "front" : "model";
    image.src = `assets/${product.slug}-${cover}.webp?v=7`;
    image.alt = "";
    title.append(itemLink, element("small", `${product.option}: ${product.variant}`));
    const quantityControls = element("div", null, "cart-qty");
    quantityControls.append(minus, element("span", String(count)), plus);
    line.append(image, title, element("span", money(product.minor * count)), quantityControls);
    cartContents.append(line);
  });
  const total = element("div", null, "cart-total");
  total.append(element("span", "Итого"), element("strong", money(sum)));
  cartContents.append(total);
  const form = element("form", null, "cart-actions");
  form.method = "post";
  form.action = "checkout/";
  for (const [name, value] of Object.entries({ step: "prepare", source: "cart", cart: JSON.stringify(state.cart) })) {
    const field = element("input");
    field.type = "hidden";
    field.name = name;
    field.value = value;
    form.append(field);
  }
  const button = element("button", "Перейти к тестовой оплате 10 ₽", "button button-dark");
  button.type = "submit";
  form.append(button);
  cartContents.append(element("p", "Для проверки в ЮКассе используется фиксированная сумма 10 ₽.", "cart-info"), form,
    action("Создать заказ в демо", "button button-outline", createOrder));
}

function fulfillmentText(order) {
  const stage = fulfillment[order.stage];
  if (order.stage !== "pickup" || !order.pickup_until) return stage;
  return `${stage}. Заберите заказ до ${pickupDate.format(new Date(order.pickup_until))}.`;
}

function renderPurchases() {
  purchaseStatus.hidden = customerOrders.length > 0;
  purchaseStatus.textContent = "Оплаченных заказов пока нет.";
  cartPurchases.replaceChildren(...customerOrders.map(order => {
    const card = element("article", null, "purchase-card");
    const title = element("h3", order.id === featuredPurchase ? "Поздравляем с покупкой!" : "Ваш заказ");
    const progress = element("ol", null, "purchase-progress");
    const current = Object.keys(fulfillment).indexOf(order.stage);
    for (const [index, [stage, label]] of Object.entries(fulfillment).entries()) {
      const step = element("li", stage === "pickup" ? "В пункте получения" : label,
        index <= current ? "complete" : "");
      if (index === current) step.setAttribute("aria-current", "step");
      progress.append(step);
    }
    const items = order.items.map(item => `${item.name} · ${item.size} · ${item.quantity} шт.`);
    card.append(title, element("p", `Заказ ${order.id}`, "purchase-number"),
      element("p", items.join(" / "), "purchase-items"), progress,
      element("p", fulfillmentText(order), "purchase-stage"));
    return card;
  }));
}

function removePurchasedItems(order) {
  const applied = state.appliedPurchases || [];
  if (applied.includes(order.id)) return;
  for (const [key, count] of Object.entries(order.cart)) {
    if (!Object.hasOwn(state.cart, key)) continue;
    const remaining = state.cart[key] - count;
    if (remaining > 0) state.cart[key] = remaining;
    else delete state.cart[key];
  }
  state.appliedPurchases = [...applied.slice(-23), order.id];
  saveState();
  indicateCart();
}

function refreshCustomerOrders() {
  if (ordersRequest) return ordersRequest;
  ordersRequest = (async () => {
    const response = await fetch("checkout/?format=orders", {cache: "no-store", signal: AbortSignal.timeout(6000)});
    if (!response.ok) throw new Error("Order status unavailable");
    const data = await response.json();
    const orders = data.orders.filter(order => Object.hasOwn(fulfillment, order.stage));
    const purchased = orders.find(order => order.id === featuredPurchase);
    if (purchased) removePurchasedItems(purchased);
    customerOrders = orders;
    cartStatus.hidden = orders.length === 0;
    document.querySelector("#cart-order-label").textContent = orders.length ? fulfillment[orders[0].stage] : "";
    const stage = Object.keys(fulfillment).indexOf(orders[0]?.stage);
    cartStatus.querySelectorAll(".order-chip-line i").forEach((segment, index) => {
      segment.classList.toggle("complete", index <= stage);
    });
    if (orders.length) cartStatus.setAttribute("aria-label", `Статус заказа: ${fulfillmentText(orders[0]).replace(/\.$/, "")}. Открыть корзину.`);
    renderPurchases();
    if (purchased && !cartView.hidden) renderCart();
    return orders;
  })().catch(error => {
    purchaseStatus.hidden = false;
    purchaseStatus.textContent = "Не удалось обновить заказы. Попробуйте обновить страницу.";
    throw error;
  }).finally(() => { ordersRequest = null; });
  return ordersRequest;
}

function openCart(added = false) {
  activeCartOrder = null;
  const url = new URL("./#cart", location.href);
  if (!cartView.hidden && featuredPurchase) url.searchParams.set("purchase", featuredPurchase);
  if (new URL(location.href).searchParams.has("assistant-debug")) url.searchParams.set("assistant-debug", "1");
  if (url.href !== location.href) history.pushState(null, "", url);
  updateRoute(true);
  cartNotice.textContent = added ? "Товар добавлен в корзину." : "";
  cartNotice.hidden = !added;
}

async function orderAnswer(query) {
  try {
    const orders = await refreshCustomerOrders();
    const id = query.match(/TEST-(?:\d{1,12}-)?[a-f0-9]{16}\b/i)?.[0];
    const order = id ? orders.find(item => item.id.toLowerCase() === id.toLowerCase()) : orders[0];
    if (!order) return "В этом браузере пока нет подтверждённого заказа. Его статус появится в корзине после оплаты.";
    const items = order.items.map(item => item.name).join(", ");
    return `Заказ ${order.id} (${items}). ${fulfillmentText(order).replace(/\.$/, "")}.`;
  } catch {
    return "Статус заказа сейчас недоступен. Попробуйте открыть корзину чуть позже.";
  }
}

function orderReport(id) {
  if (Object.hasOwn(rounds, id)) return rounds[id];
  const order = state.orders[id];
  if (!order) return rounds.unknown;
  if (!order.payment_id) return { ...rounds["ORD-1003"], order };
  const payment = { ...rounds["ORD-1002"].payment, id: order.payment_id, amount_minor: order.amount_minor };
  return { ...rounds["ORD-1002"], order, payment };
}

function fact(title, primary, detail) {
  const box = element("div", null, "fact");
  box.append(element("h3", title), element("strong", primary));
  if (detail) box.append(element("span", detail));
  return box;
}

function runReport(id) {
  const report = orderReport(id);
  const title = element("h2", outcomes[report.outcome]);
  reportPanel.dataset.outcome = report.outcome;
  reportPanel.replaceChildren(element("p", "Локальный имитатор MCP", "source-label"), title,
    element("p", report.reason));
  if (report.order) {
    const order = report.order;
    const payment = report.payment;
    const facts = element("div", null, "facts");
    facts.append(
      fact("Заказ магазина", orderStatuses[order.status] || order.status, `${order.id}, ${money(order.amount_minor)}`),
      payment
        ? fact("Связанный платёж", paymentStatuses[payment.status] || payment.status, `${payment.id}, ${money(payment.amount_minor)}`)
        : fact("Связанный платёж", "Статус неизвестен", order.payment_id || "ID не указан"),
    );
    reportPanel.append(facts);
  }
  const next = element("div", null, "next-step");
  next.append(element("strong", "Что проверить"), element("p", report.next_step));
  reportPanel.append(next);
  reportPanel.getAnimations().forEach((animation) => { animation.currentTime = 0; });
  document.querySelectorAll("[data-example]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.example === id));
  });
}

function productCard(key, product) {
  const link = element("a", null, "product-card");
  link.href = `browse.php?product=${key}`;
  const photo = element("span", null, "card-photo");
  const image = element("img");
  const cover = product.frames.includes("front") ? "front" : "model";
  image.src = `assets/${key}-${cover}.webp?v=7`;
  image.alt = "";
  image.loading = "lazy";
  image.width = 700;
  image.height = 700;
  photo.append(image);
  const content = element("div", null, "product-content");
  content.append(element("span", categories[product.category]), element("h2", product.name),
    element("strong", money(product.minor)));
  link.append(photo, content);
  return link;
}

function renderCatalog(line) {
  const collection = collections[line];
  document.querySelector("#catalog-title").textContent = collection?.name || "Каталог";
  document.querySelector("#catalog-caption").textContent = collection?.caption || "Одежда, сумки и парфюм.";
  document.querySelectorAll("[data-filter]").forEach((link) => {
    if (link.dataset.filter === (line || "all")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  const category = categoryFilter.value;
  const cards = Object.entries(products)
    .filter(([, product]) => (!line || line === product.line) && (category === "all" || product.category === category))
    .map(([key, product]) => discovery.comparableCard(key, productCard(key, product)));
  catalogGrid.replaceChildren(...cards);
  if (!cards.length) catalogGrid.append(element("p", "В этой коллекции нет товаров выбранной категории."));
}

function renderProduct(key) {
  selectedProduct = key;
  const product = products[key];
  const line = collections[product.line].name;
  document.querySelector("#product-back").href = `browse.php?collection=${product.line}`;
  document.querySelector("#product-back").textContent = `Каталог / ${line}`;
  document.querySelector("#product-line").textContent = categories[product.category];
  document.querySelector("#product-title").textContent = product.name;
  document.querySelector("#product-price").textContent = money(product.minor);
  document.querySelector("#product-color").textContent = `Цвет: ${product.color}`;
  document.querySelector("#product-description").textContent = product.description;
  document.querySelector("#product-material").textContent = product.material;
  const attributes = [
    ["Артикул", key.toUpperCase()],
    ["Коллекция", line],
    ["Цвет", product.color],
    [product.option, Object.values(product.variants).join(", ")],
    ["Страна производства", product.countryOfOrigin || "Не указана"],
  ];
  document.querySelector("#product-attributes").replaceChildren(...attributes.map(([label, value]) => {
    const row = element("div");
    row.append(element("dt", label), element("dd", value));
    return row;
  }));
  const similar = findProducts(products, {category: product.category}, key).slice(0, 8);
  document.querySelector("#product-related-grid").replaceChildren(...similar.map(([id, item]) => productCard(id, item)));
  document.querySelector("#product-related-link").href = `browse.php?collection=${product.line}`;
  document.querySelector("#product-material-label").textContent = product.category === "perfume" ? "Флакон и хранение" : "Материал и уход";
  document.querySelector("#product-option-label").textContent = product.option;
  const options = Object.entries(product.variants).map(([id, label]) => new Option(label, id));
  if (options.length > 1) {
    const placeholder = {Размер: "Выберите размер", Объём: "Выберите объём", Исполнение: "Выберите вариант"};
    options.unshift(new Option(placeholder[product.option] || "Выберите вариант", "", true, true));
  }
  document.querySelector("#product-option").replaceChildren(...options);
  discovery.renderProduct(key);

  const frames = ["model", "front", "back", "detail"].filter((frame) => product.frames.includes(frame));
  const mainImage = element("img");
  mainImage.width = mainImage.height = 600;
  const main = action(null, "gallery-tile gallery-main", () => {
    const enlarged = document.querySelector("#gallery-image");
    enlarged.src = mainImage.src;
    enlarged.alt = mainImage.alt;
    document.querySelector("#gallery-caption").textContent = main.dataset.caption;
    discovery.closeOverlay();
    galleryDialog.showModal();
  });
  main.append(mainImage);
  const thumbnails = element("div", null, "gallery-thumbnails");
  const buttons = frames.map(frame => {
    const label = frameLabels[frame];
    const image = element("img");
    image.src = `assets/${key}-${frame}.webp?v=7`;
    image.alt = "";
    image.width = image.height = 96;
    const button = action(null, "gallery-tile gallery-thumbnail", () => selectFrame(frame));
    button.setAttribute("aria-label", label);
    button.append(image);
    return button;
  });
  function selectFrame(frame) {
    const label = frameLabels[frame];
    mainImage.src = `assets/${key}-${frame}.webp?v=7`;
    mainImage.alt = `${product.name}, ${label.toLowerCase()}`;
    main.dataset.caption = label;
    main.setAttribute("aria-label", `Увеличить фото: ${label.toLowerCase()}`);
    buttons.forEach((button, index) => button.setAttribute("aria-pressed", String(frames[index] === frame)));
  }
  thumbnails.append(...buttons);
  productGallery.replaceChildren(main, thumbnails);
  selectFrame(frames[0]);
}

function updateRoute(focus = false) {
  const [path, slug] = (location.hash.slice(1) || document.body.dataset.route || "").split("/");
  let view = "store";
  let nav = path;
  if (path === "piece" && Object.hasOwn(products, slug)) {
    view = "product";
    nav = "catalog";
    renderProduct(slug);
  } else if (path === "catalog" || path === "line") {
    view = nav = "catalog";
    renderCatalog(Object.hasOwn(collections, slug) ? slug : "");
  } else if (path === "search") {
    view = "search";
    discovery.render();
  } else if (path === "cart") {
    view = "cart";
    const purchase = new URL(location.href).searchParams.get("purchase");
    if (purchase !== featuredPurchase) {
      featuredPurchase = purchase;
      if (customerOrders.length) renderPurchases();
    }
    const purchased = customerOrders.find(order => order.id === featuredPurchase);
    if (purchased) removePurchasedItems(purchased);
    renderCart();
    refreshCustomerOrders().catch(() => {});
  } else if (["runway", "about", "orders"].includes(path)) {
    view = path;
  }
  if (view !== "cart") cartNotice.hidden = true;
  sections.forEach((section) => { section.hidden = section.dataset.view !== view; });
  discovery.contextualOffer(view, slug);
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === nav) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
  if (view === "store" && path === "collections") {
    document.querySelector("#collections").scrollIntoView();
    if (focus) document.querySelector("#collections-title").focus({ preventScroll: true });
  } else {
    window.scrollTo({ top: 0, behavior: "instant" });
    if (focus) document.querySelector(`#${view}-view h1`)?.focus({ preventScroll: true });
  }
  const heading = document.querySelector(`#${view}-view h1`).textContent;
  document.title = view === "store" ? "Bellezza" : `${heading} | Bellezza`;
  const canonical = document.querySelector("link[rel=canonical]");
  const relative = view === "product" ? `browse.php?product=${slug}`
    : view === "catalog" ? `browse.php?collection=${Object.hasOwn(collections, slug) ? slug : "all"}` : "./";
  canonical.href = new URL(relative, canonical.href).href;
  if (view === "orders" && pendingOrder) {
    orderField.value = pendingOrder;
    runReport(pendingOrder);
    pendingOrder = null;
  }
}

document.querySelector("#product-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const size = new FormData(event.currentTarget).get("size");
  const key = `${selectedProduct}/${size}`;
  if ((state.cart[key] || 0) >= 20) {
    showToast("В корзине уже 20 вещей этого размера");
    return;
  }
  changeQuantity(key, 1);
  openCart(true);
});

document.querySelector("#open-cart").addEventListener("click", event => {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
  event.preventDefault();
  openCart();
});
cartStatus.addEventListener("click", () => openCart());
categoryFilter.addEventListener("change", () => updateRoute());
document.querySelector("#close-gallery").addEventListener("click", () => galleryDialog.close());
galleryDialog.addEventListener("click", (event) => {
  if (event.target === galleryDialog) galleryDialog.close();
});
document.querySelector("#lookup-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const id = orderField.value.trim().toUpperCase();
  if (id) runReport(id);
});
document.querySelectorAll("[data-example]").forEach((button) => {
  button.setAttribute("aria-pressed", "false");
  button.addEventListener("click", () => {
    orderField.value = button.dataset.example;
    runReport(orderField.value);
  });
});
window.addEventListener("hashchange", () => {
  categoryFilter.value = "all";
  updateRoute(true);
});
function navigateProductOrCollection(route, href) {
  if (document.body.classList.contains("b2-rehearsal")) {
    if (location.hash === `#${route}`) updateRoute(true);
    else location.hash = route;
    return;
  }
  const url = new URL(href);
  if (new URLSearchParams(location.search).has("assistant-debug")) url.searchParams.set("assistant-debug", "1");
  url.hash = route;
  if (url.href !== location.href) history.pushState(null, "", url);
  categoryFilter.value = "all";
  updateRoute(true);
}
window.addEventListener("popstate", () => updateRoute());
document.addEventListener("click", event => {
  const link = event.target.closest("a[href^='browse.php?']");
  if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const params = new URL(link.href).searchParams;
  const product = params.get("product");
  const collection = params.get("collection");
  const route = product ? `piece/${product}` : collection === "all" ? "catalog" : `line/${collection}`;
  event.preventDefault();
  navigateProductOrCollection(route, link.href);
});
const discovery = setupDiscovery({
  products, element, action, categories, productCard, categoryFilter, orderAnswer, openCart,
  navigate: route => {
    if (route.startsWith("piece/")) {
      navigateProductOrCollection(route, new URL(`browse.php?product=${route.slice(6)}`, location.href).href);
      return;
    }
    if (location.hash === `#${route}`) updateRoute(true);
    else location.hash = route;
  },
});
indicateCart();
updateRoute();
document.body.classList.add("store-ready");
refreshCustomerOrders().catch(() => {});
function syncCart() {
  state = readState();
  indicateCart();
  if (!cartView.hidden) renderCart();
}
window.addEventListener("storage", event => {
  if (event.key === savedKey || event.key === null) syncCart();
});
window.addEventListener("pageshow", event => {
  if (!event.persisted) return;
  syncCart();
  refreshCustomerOrders().catch(() => {});
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshCustomerOrders().catch(() => {});
});
setInterval(() => {
  if (!document.hidden && (customerOrders.length || !cartView.hidden)) refreshCustomerOrders().catch(() => {});
}, 30000);
