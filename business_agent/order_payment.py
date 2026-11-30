"""Read-only reconciliation of one order and its linked payment."""

from collections.abc import Callable
from dataclasses import dataclass


PAYMENT_STATUSES = frozenset({"succeeded", "pending", "waiting_for_capture", "canceled"})


@dataclass(frozen=True)
class Order:
    id: str
    status: str
    amount_minor: int
    currency: str
    payment_id: str | None


@dataclass(frozen=True)
class Payment:
    id: str
    order_id: str | None
    status: str
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class Review:
    outcome: str
    reason: str
    next_step: str
    order: Order | None = None
    payment: Payment | None = None


class PaymentSourceError(Exception):
    """The payment source returned a tool error or an unusable response."""


def reconcile(
    order_id: str,
    find_order: Callable[[str], Order | None],
    find_payment: Callable[[str], Payment | None],
    *,
    trust_order_payment_id: bool = False,
) -> Review:
    """Reconcile a payment. Enable trust only when find_order verifies the stored link."""
    try:
        order = find_order(order_id)
    except TimeoutError:
        return Review("tool_error", "Источник заказов не ответил вовремя.",
                      "Повторить запрос по тому же заказу.")
    if order is None or order.id != order_id:
        return Review("insufficient_data", "Заказ с указанным номером не получен.",
                      "Проверить номер заказа в системе магазина.")
    if not order.payment_id:
        return Review("insufficient_data", "В заказе отсутствует ID связанного платежа.",
                      "Найти ожидаемый ID платежа в истории заказа.", order)

    try:
        payment = find_payment(order.payment_id)
    except TimeoutError:
        return Review("tool_error", "Источник платежей не ответил вовремя.",
                      "Повторить сверку. Статус платежа пока неизвестен.", order)
    except PaymentSourceError:
        return Review("tool_error", "Источник платежей недоступен или вернул непригодный ответ.",
                      "Повторить сверку. Статус платежа пока неизвестен.", order)
    if payment is None:
        return Review("insufficient_data", "По связанному ID не получена запись о платеже.",
                      "Проверить ID платежа в истории заказа.", order)
    if payment.order_id is None and not trust_order_payment_id:
        return Review("insufficient_data", "В данных платежа отсутствует идентификатор заказа.",
                      "Проверить привязку платежа в системе магазина.", order)
    if payment.id != order.payment_id or payment.order_id not in (None, order.id):
        return Review("insufficient_data", "Полученная запись не подтверждает связь с заказом.",
                      "Сверить привязку платежа в системе магазина.", order)

    if (order.amount_minor, order.currency) != (payment.amount_minor, payment.currency):
        return Review("mismatch", "Сумма или валюта связанного платежа отличается от заказа.",
                      "Сверить реквизиты заказа и платежа до подтверждения оплаты.", order, payment)
    if order.status not in {"paid", "awaiting_payment"} or payment.status not in PAYMENT_STATUSES:
        return Review("insufficient_data", "Источник вернул статус вне контракта сверки.",
                      "Уточнить смысл статуса в системе-источнике.", order, payment)
    if order.status == "awaiting_payment" and payment.status == "succeeded":
        return Review("mismatch", "Платёж успешен, а заказ всё ещё ожидает оплаты.",
                      "Проверить, обработала ли система магазина событие об успешной оплате.", order, payment)
    if order.status == "paid" and payment.status != "succeeded":
        return Review("mismatch", "Заказ отмечен оплаченным, а связанный платёж не подтверждён как успешный.",
                      "Проверить, на каком основании заказ отмечен оплаченным.", order, payment)
    if order.status == "paid":
        return Review("matched", "Заказ оплачен. Статусы, сумма и валюта согласуются.",
                      "Сверка завершена.", order, payment)
    return Review("matched", "Заказ ожидает оплаты. Связанный платёж ещё не подтверждён как успешный.",
                  "Сверить заказ снова при обновлении статуса платежа.", order, payment)
