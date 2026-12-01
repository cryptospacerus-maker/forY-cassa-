"use strict";

const products = {
  mug: { name: "Кружка «Прилив»", minor: 75000 },
  bowl: { name: "Пиала «Отмель»", minor: 129000 },
  vase: { name: "Ваза «Берег»", minor: 184000 },
};
const orderStatuses = { paid: "Оплачен", awaiting_payment: "Ожидает оплаты" };
const paymentStatuses = { succeeded: "Успешен", pending: "Ожидает оплаты", waiting_for_capture: "Ожидает подтверждения", canceled: "Отменён" };
const outcomes = {
  matched: "Данные совпадают",
  mismatch: "Найдено расхождение",
  insufficient_data: "Не хватает данных",
  tool_error: "Ошибка источника платежей",
};
const savedKey = "litora-demo-v1";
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

function createOrder() {
  if (!quantity()) return;
  const amount = Object.entries(state.cart).reduce(
    (total, [key, count]) => total + products[key].minor * count, 0,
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
  if (location.hash === "#orders") updateRoute();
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
      actions.append(action("Имитировать оплату", "button button-primary", () => simulatePayment(selectedOrder.id)));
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
    const product = products[key];
    sum += product.minor * count;
    const line = element("div", null, "cart-line");
    const minus = action("−", "qty-button", () => changeQuantity(key, -1));
    minus.setAttribute("aria-label", `Уменьшить количество: ${product.name}`);
    const plus = action("+", "qty-button", () => changeQuantity(key, 1));
    plus.disabled = count >= 20;
    plus.setAttribute("aria-label", `Увеличить количество: ${product.name}`);
    line.append(element("strong", product.name), element("span", money(product.minor * count)),
      minus, element("span", String(count)), plus);
    cartContents.append(line);
  });
  const total = element("div", null, "cart-total");
  total.append(element("span", "Итого"), element("strong", money(sum)));
  cartContents.append(total, element("p", "Заказ сохранится в этом браузере. Оплата имитируется.", "cart-info"),
    action("Создать тестовый заказ", "button button-primary", createOrder));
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

function updateRoute() {
  const hash = location.hash.slice(1);
  const orders = hash === "orders";
  const current = orders || hash === "catalog" ? hash : "store";
  document.querySelector("#store-view").hidden = orders;
  document.querySelector("#orders-view").hidden = !orders;
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === current) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
  if (current === "catalog") {
    requestAnimationFrame(() => document.querySelector("#catalog").scrollIntoView());
  } else {
    window.scrollTo({ top: 0, behavior: "instant" });
  }
  if (orders && pendingOrder) {
    orderField.value = pendingOrder;
    runReport(pendingOrder);
    pendingOrder = null;
    document.querySelector("#orders-title").focus();
  }
}

document.querySelectorAll("[data-add]").forEach((button) => button.addEventListener("click", () => {
  const key = button.dataset.add;
  if ((state.cart[key] || 0) >= 20) {
    showToast("В корзине уже 20 штук этого товара");
    return;
  }
  changeQuantity(key, 1);
  showToast(`${products[key].name} добавлена в корзину`);
}));

document.querySelectorAll("[data-filter]").forEach((button) => button.addEventListener("click", () => {
  const filter = button.dataset.filter;
  document.querySelectorAll("[data-filter]").forEach((option) => {
    option.setAttribute("aria-pressed", String(option === button));
  });
  document.querySelectorAll("[data-category]").forEach((card) => {
    card.hidden = filter !== "all" && card.dataset.category !== filter;
  });
}));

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
window.addEventListener("hashchange", updateRoute);
indicateCart();
updateRoute();
