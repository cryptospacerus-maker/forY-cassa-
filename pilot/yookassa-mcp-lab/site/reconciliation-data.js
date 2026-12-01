window.reconciliationDemo = {
  "ORD-1001": {
    "outcome": "matched",
    "reason": "Заказ оплачен. Статусы, сумма и валюта согласуются.",
    "next_step": "Сверка завершена.",
    "order": {
      "id": "ORD-1001",
      "status": "paid",
      "amount_minor": 129000,
      "currency": "RUB",
      "payment_id": "demo-p01"
    },
    "payment": {
      "id": "demo-p01",
      "order_id": null,
      "status": "succeeded",
      "amount_minor": 129000,
      "currency": "RUB"
    }
  },
  "ORD-1002": {
    "outcome": "mismatch",
    "reason": "Платёж успешен, а заказ всё ещё ожидает оплаты.",
    "next_step": "Проверить, обработала ли система магазина событие об успешной оплате.",
    "order": {
      "id": "ORD-1002",
      "status": "awaiting_payment",
      "amount_minor": 75000,
      "currency": "RUB",
      "payment_id": "demo-p02"
    },
    "payment": {
      "id": "demo-p02",
      "order_id": null,
      "status": "succeeded",
      "amount_minor": 75000,
      "currency": "RUB"
    }
  },
  "ORD-1003": {
    "outcome": "insufficient_data",
    "reason": "В заказе отсутствует ID связанного платежа.",
    "next_step": "Найти ожидаемый ID платежа в истории заказа.",
    "order": {
      "id": "ORD-1003",
      "status": "awaiting_payment",
      "amount_minor": 40000,
      "currency": "RUB",
      "payment_id": null
    },
    "payment": null
  },
  "unknown": {
    "outcome": "insufficient_data",
    "reason": "Заказ с указанным номером не получен.",
    "next_step": "Проверить номер заказа в системе магазина.",
    "order": null,
    "payment": null
  },
  "ORD-1004": {
    "outcome": "tool_error",
    "reason": "Источник платежей не ответил вовремя.",
    "next_step": "Повторить сверку. Статус платежа пока неизвестен.",
    "order": {
      "id": "ORD-1004",
      "status": "awaiting_payment",
      "amount_minor": 75000,
      "currency": "RUB",
      "payment_id": "demo-p04"
    },
    "payment": null
  }
};
