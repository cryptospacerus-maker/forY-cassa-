"use strict";

const collections = {
  nuit: { name: "Nuit", caption: "Чёрная шерсть. Длинная линия." },
  ligne: { name: "Ligne", caption: "Крой решает всё." },
  voile: { name: "Voile", caption: "Свет на белом шёлке." },
};
const products = {
  coat: {
    name: "Пальто Nuit", line: "nuit", minor: 6900000, sizes: ["XS", "S", "M", "L"],
    description: "Длинное двубортное пальто с чётким плечом.",
    material: "Шерсть. Сухая чистка.", model: "Адут Акеч",
  },
  jacket: {
    name: "Жакет Ligne", line: "ligne", minor: 4900000, sizes: ["XS", "S", "M", "L"],
    description: "Прямой жакет с узкими лацканами.",
    material: "Костюмная шерсть. Сухая чистка.", model: "Виттория Черетти",
  },
  shirt: {
    name: "Блуза Voile", line: "voile", minor: 2890000, sizes: ["XS", "S", "M", "L"],
    description: "Лёгкая блуза с воротником-стойкой.",
    material: "Шёлк. Деликатная химчистка.", model: "Лю Вэнь",
  },
};
const galleryViews = [
  { key: "front", label: "Спереди" },
  { key: "back", label: "Сзади" },
  { key: "model", label: "На модели" },
  { key: "detail", label: "Деталь" },
];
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
const cartDialog = document.querySelector("#cart");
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
const productImage = document.querySelector("#product-image");
const photoCaption = document.querySelector("#photo-caption");
const thumbnails = document.querySelector("#thumbnails");

function readState() {
  try {
    const saved = JSON.parse(localStorage.getItem(savedKey));
    if (saved && saved.cart && saved.orders) return saved;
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
  if (cartDialog.open) renderCart();
}

function cartItem(key) {
  const [product, size] = key.split("/");
  return { ...products[product], size };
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
  cartDialog.close();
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
    cartContents.append(element("p", "Выберите товар в коллекции.", "cart-info"));
    return;
  }

  let sum = 0;
  Object.entries(state.cart).forEach(([key, count]) => {
    const product = cartItem(key);
    sum += product.minor * count;
    const line = element("div", null, "cart-line");
    const minus = action("−", "qty-button", () => changeQuantity(key, -1));
    minus.setAttribute("aria-label", `Уменьшить количество: ${product.name}, ${product.size}`);
    const plus = action("+", "qty-button", () => changeQuantity(key, 1));
    plus.disabled = count >= 20;
    plus.setAttribute("aria-label", `Увеличить количество: ${product.name}, ${product.size}`);
    const title = element("div");
    title.append(element("strong", product.name), element("small", `Размер ${product.size}`));
    line.append(title, element("span", money(product.minor * count)),
      minus, element("span", String(count)), plus);
    cartContents.append(line);
  });
  const total = element("div", null, "cart-total");
  total.append(element("span", "Итого"), element("strong", money(sum)));
  cartContents.append(total);
  if (new URLSearchParams(location.search).get("checkout") === "test") {
    const form = element("form", null, "cart-actions");
    form.method = "post";
    form.action = "checkout/";
    for (const [name, value] of Object.entries({ step: "prepare", cart: JSON.stringify(state.cart) })) {
      const field = element("input");
      field.type = "hidden";
      field.name = name;
      field.value = value;
      form.append(field);
    }
    const button = element("button", "Перейти к тестовой оплате 10 ₽", "button button-dark");
    button.type = "submit";
    form.append(button);
    cartContents.append(element("p", "ЮКасса проведёт тестовый платёж на 10 ₽.", "cart-info"), form);
    return;
  }
  cartContents.append(element("p", "Заказ сохранится в этом браузере. Оплата имитируется.", "cart-info"),
    action("Создать тестовый заказ", "button button-dark", createOrder));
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

function renderCatalog(line) {
  const collection = collections[line];
  document.querySelector("#catalog-title").textContent = collection?.name || "Каталог";
  document.querySelector("#catalog-caption").textContent = collection?.caption || "Три линии Bellezza.";
  document.querySelectorAll("[data-filter]").forEach((link) => {
    if (link.dataset.filter === (line || "all")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  const cards = Object.entries(products)
    .filter(([, product]) => !line || line === product.line)
    .map(([key, product]) => {
      const link = element("a", null, "product-card");
      link.href = `#piece/${key}`;
      const photo = element("span", null, "card-photo");
      const image = element("img");
      image.src = `assets/${key}-front.webp`;
      image.alt = product.name;
      image.width = image.height = 600;
      photo.append(image);
      const content = element("div", null, "product-content");
      content.append(element("span", collections[product.line].name), element("h2", product.name),
        element("strong", money(product.minor)));
      link.append(photo, content);
      return link;
    });
  document.querySelector("#catalog-products").replaceChildren(...cards);
}

function showFrame(key, view) {
  const product = products[key];
  const caption = view.key === "model" ? `${product.model}. ИИ-визуализация образа.` : view.label;
  productImage.src = `assets/${key}-${view.key}.webp`;
  productImage.alt = `${product.name}. ${caption}`;
  photoCaption.textContent = caption;
  thumbnails.querySelectorAll("button").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.frame === view.key));
  });
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    productImage.getAnimations().forEach((animation) => animation.cancel());
    productImage.animate([{ opacity: .4 }, { opacity: 1 }], { duration: 230 });
  }
}

function renderProduct(key) {
  selectedProduct = key;
  const product = products[key];
  const line = collections[product.line].name;
  document.querySelector("#product-back").href = `#line/${product.line}`;
  document.querySelector("#product-back").textContent = `Коллекция ${line}`;
  document.querySelector("#product-line").textContent = line;
  document.querySelector("#product-title").textContent = product.name;
  document.querySelector("#product-description").textContent = product.description;
  document.querySelector("#product-price").textContent = money(product.minor);
  document.querySelector("#product-material").textContent = product.material;
  document.querySelector(".product-details").open = false;
  thumbnails.replaceChildren(...galleryViews.map((view) => {
    const button = action(null, "", () => showFrame(key, view));
    button.dataset.frame = view.key;
    const image = element("img");
    image.src = `assets/${key}-${view.key}.webp`;
    image.alt = "";
    button.append(image, element("span", view.label));
    return button;
  }));
  document.querySelector("#sizes").replaceChildren(...product.sizes.map((size) => {
    const label = element("label");
    const input = element("input");
    input.type = "radio";
    input.name = "size";
    input.value = size;
    input.required = true;
    label.append(input, element("span", size));
    return label;
  }));
  showFrame(key, galleryViews[0]);
}

function updateRoute(focus = false) {
  const [path, slug] = location.hash.slice(1).split("/");
  let view = "store";
  let nav = path;
  if (path === "piece" && Object.hasOwn(products, slug)) {
    view = "product";
    nav = "catalog";
    renderProduct(slug);
  } else if (path === "catalog" || path === "line") {
    view = nav = "catalog";
    renderCatalog(Object.hasOwn(collections, slug) ? slug : "");
  } else if (["runway", "about", "orders"].includes(path)) {
    view = path;
  }
  sections.forEach((section) => { section.hidden = section.dataset.view !== view; });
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
  showToast("Добавлено в корзину");
});

document.querySelector("#open-cart").addEventListener("click", () => {
  activeCartOrder = null;
  renderCart();
  cartDialog.showModal();
});
document.querySelector("#close-cart").addEventListener("click", () => cartDialog.close());
cartDialog.addEventListener("click", (event) => {
  if (event.target === cartDialog) cartDialog.close();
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
window.addEventListener("hashchange", () => updateRoute(true));
indicateCart();
updateRoute();
