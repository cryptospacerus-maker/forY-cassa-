# Окончательный допуск первого ручного пилота

Связи: [#19](https://github.com/cryptospacerus-maker/forY-cassa-/issues/19),
[#22](https://github.com/cryptospacerus-maker/forY-cassa-/issues/22),
[#23](https://github.com/cryptospacerus-maker/forY-cassa-/issues/23),
контрольный [#18](https://github.com/cryptospacerus-maker/forY-cassa-/issues/18).
Это инструкция и чек-лист. Она не выдаёт разрешение на модельный вызов.
Автономность #20 и слияние PR требуют отдельного поручения.

## Версия, роли и один run

Размещённый и офлайн-проверенный код: `476444397c48183d04a3e856e742a33af93fa93f`.
QA image: `sha256:2aa8d0cec4f12f4ba0f26c640d2c6e54b0461c3363a37463a9f60a0a0b9ebf85`.
Изменение code/base/image требует повторной сверки; нельзя подменить проверенный
SHA другим SHA при публикации. PR #24 — документальный протокол; до его merge
источник правил — согласованное решение #22 и явное поручение владельца.

Семён и Толя равноправно инициируют задачи. Толя — технический оператор:
ingest/status/publish, эксплуатация и аварийная остановка. Автором run остаётся
автор принятого комментария. Управленческая отмена и внешнее исправление — по
поручению владельца run; при аварии оператор пишет причину и уведомляет владельца.
Передача следующего действия не меняет исторического автора.

**Первый пилот: один run за раз.** Один оператор до ingest читает свежий status
и ручной журнал: Issue, согласованная версия, инициатор, comment ID, request key,
run ID, SHA, состояние доставки и следующий ответственный. Второй импорт запрещён,
пока первый активен, неизвестен его исход или осталась неразобранная lease/delivery.
При повторе другого инициатора возвращают ссылку на существующий run.
Один run может включать несколько обращений ролей и штатную доработку; это не
два вызова прежнего PoC и не фиксированный денежный бюджет.

MAX_ACTIVE_RUNS=8 и CLI lock не реализуют межавторский запрет или один run на
весь жизненный цикл. Management gateway пока не реализован. Не добавлять его
или watcher под видом допуска. В проверке needs_review смотрите resolution:
confirmed_stopped/confirmed_finished сохраняются в истории; неизвестный исход
нельзя признать остановленным только ради снятия блокировки.

## GitHub: отдельные reader и publisher

Не использовать личный GitHub коннектор как credential сервера. Два согласованных
служебных login и два разных секрета; private files 0600 под root-only 0700
`/etc/coordinator-v3`. Reader загружается unit через LoadCredential. Publisher
предоставляется только операторской публикации, не фоновой службе/QA/Worker.

| Роль | Минимальная планируемая область | Фактическая проверка |
|---|---|---|
| Reader | Metadata read, Contents read, Issues read для одного repo | /user и ожидаемый login; repo, git/ref/heads/main, Issue 18, comments и исходный command ID; permission обоих инициаторов |
| Publisher | Metadata read, Contents write, Issues write для одного repo | /user и ожидаемый login; те же чтения для перепроверки требований; отдельная безопасная пробная ветка/комментарий и проверка Git identity |
| Администратор | Настройка правил, сроков и выдача service credentials | Подтвердить ограничения без выдачи publisher прав администратора или bypass |

Инициаторы: greatsoutherntrendkill и tolyapolya2006-png. На точном маршруте
`GET /repos/cryptospacerus-maker/forY-cassa-/collaborators/<login>/permission`
ожидается write/maintain/admin. Не заменять реальную проверку fake-данными или
возможностями коннектора. Правильный HTTP 200 чтения не доказывает право записи. При 403/404 на permission endpoint не выдавайте
reader административные права ради pass: требуется разбор способа доступа.

### Ограничение текущего репозитория

Репозиторий публичный, owner — личный User. GitHub документирует ограничения
fine-grained PAT на запись outside/repository collaborators. Сначала проверить,
может ли выбранная служебная личность действительно выбрать owner/repo и нужные
permissions. Не вводить заведомо неподходящий FG token и не расширять его молча.
Classic public_repo имеет более широкую область; это отдельный выбор администратора
и владельцев с зафиксированными ограничениями service account. По умолчанию
такой fallback не принят. Installation token не является заменой user token
текущего publisher: V3 сверяет /user; выпуск/ротация App tokens относятся к #20.

[Ограничения PAT](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
и [права permission endpoint](https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user).

Contents write не ограничивается префиксом ветки. Publisher должен публиковать
только `coordinator/v3-result-*`, не иметь bypass защиты main и других веток.
Администратор проверяет policy/rulesets и её применимость к service identity.
Одного protected=true или dry-run/no-op push недостаточно для доказательства.
Не проверять запрет экспериментальной записью в main. Использовать отдельную
защищённую тестовую ветку с эквивалентной policy, затем сверить фактический отказ.
Не включать глобальную policy, мешающую другим задачам, без согласованного решения.

Факты подготовки: виден protected main, required checks пусты; rulesets=[];
расширенная protection недоступна коннектору. Это **не** подтверждение запрета
bypass. Service credentials/identities пока отсутствуют, реальные права не приняты.

### Безопасный ввод и испытание

Владелец создаёт token в своём GitHub, не присылает его в чат/Issue/скриншот.
Подготовлен локальный interactive helper: скрытый ввод getpass → SSH stdin →
проверка /user → root-only file. Секрет не попадает в argv/history/stdout; helper
не запускает службу, не заменяет существующий token и не принимает личность
владельца/инициатора вместо отдельного service login. Затем read-only helper
проверяет реальные endpoints; результат WRITE остаётся pending до write probe.
Файлы helpers доступны оператору в приватном пакете подготовки, не содержат токенов.

Порядок проверки после выдачи credentials:

1. Сверить срок, repo selection, заявленные scopes и две личности в UI владельца.
2. Прочитать endpoints reader и проверить обоих инициаторов, свежий main/Issue.
3. Согласовать точный probe ref/комментарий в #19; действием publisher проверить
   запись только в этом контуре, без модели, без ветки результата реального run.
4. Проверить запреты reader и publisher на отдельном защищённом probe ref.
   При неожиданно разрешённой записи остановить допуск и пересмотреть credential.
5. Удалять только собственный probe ref/комментарий с подтверждённым исходом;
   при unknown не повторять POST/DELETE, сначала сверить историю.
6. Сверить Git transport с той же publisher identity. Не передавать token в URL.
   Допустим закрытый helper/временное окружение отдельной публикации; не писать
   publisher token в общий settings, служебный unit, QA или Worker.

## Сервисные токены трёх Worker

| Владелец | Worker ID | Account alias | Роли |
|---|---|---|---|
| Толя | tolya | tolya-owner | developer / Тёма |
| Семён | semen | semen-owner | interface / Ксю |
| Третий, подтверждается отдельно | third | third-owner | analyst / Игорёк и tester / Андрюха |

Подготовлены три независимых случайных token, root-only master workers.json и
по одному delivery-файлу на Worker. Alias — служебная привязка, не доказательство
личности ChatGPT. У третьего один transport token и два разных CODEX_HOME/session.
У tokens нет автоматического expiry в V3: журнал выдачи/ручная ротация обязательны.
После пилота/при компрометации отозвать; при переносе окна проверить актуальность.

Каждый владелец получает только свой token; master workers.json не передаётся.
Для Толи доступен защищённый SSH-transfer прямо в private state/worker.token.
Для Семёна/третьего: владелец предоставляет публичный Ed25519 delivery key и
подтверждает fingerprint; оператор age-шифрует отдельный envelope этому ключу.
В envelope фиксированы worker/account/API URL/code SHA/CLI version, live=false.
Передать ciphertext и проверить SHA-256 через согласованный канал. Age шифрует,
но сам по себе не удостоверяет отправителя: получатель сверяет источник и hash.
Приватный delivery key остаётся у получателя. Не отправлять plaintext token в
GitHub, Telegram-группу, чат модели, screenshot, clipboard log или общий архив.

После локального расшифрования проверить свой worker/account, URL ниже и SHA,
записать только worker.token с 0600 в state 0700. Не исполнять команды из envelope.
В журнале выдачи сохранять только получателя/Worker, дату, подтверждение получения
и статус ротации. Получение token не разрешает Worker loop.

Все три пары token/worker/account проверены через HTTPS в отдельном пустом
контуре: register и empty claim успешны, чужие worker/account отвергаются.
Это проверка транспорта, не подтверждение готовности третьего владельца.
Толе доставлен только его token в private state/worker.token, 0600; turn=0.
Семёну и третьему фактическая выдача ещё не выполнена: нужны их подтверждённые
публичные delivery keys. Helper age проверен на фиктивных данных; личные
авторизации и приватные ключи владельцев для этого не использовались.

## Подключение владельцев

Общий URL API: `https://48.102.3.196`. Сертификат проверяется обычным trust store;
не использовать insecure TLS. Code SHA и CLI 0.172.0 должны совпасть с таблицей.

**Сейчас разрешена подготовка и отдельная register-only проверка**, когда оператор
открыл пустое окно подключения. Не использовать Worker.once/loop для smoke test:
они делают claim и могут немедленно вызвать модель. Пока production не включён,
503 — ожидаемый режим, не повод обходить защиту или переключать аккаунт.

Для каждого владельца определить проверенные абсолютные V3_CODE, V3_PY,
V3_CODEX_BIN и V3_STATE из его установки; не переустанавливать уже готовую среду.
У Толи это private source/runtime/toolchain/state в каталоге worker-private
проекта. У Семёна использовать пути его прошедшего 27 тестов установщика;
не подменять native CLI глобальным. Третью среду готовит основной Codex;
не создавать параллельную копию или auth вместо индивидуального владельца.

Для Толи, из корня существующего проекта:

```bash
V3_WORKER=tolya
V3_ACCOUNT=tolya-owner
V3_CODE="$PWD/worker-private/source"
V3_PY="$PWD/worker-private/tolya/runtime/bin/python"
V3_CODEX_BIN="$PWD/worker-private/toolchain/bin/codex"
V3_STATE="$PWD/worker-private/tolya/state"
```

Для Семёна: V3_WORKER=semen, V3_ACCOUNT=semen-owner; V3_CODE/V3_PY/V3_CODEX_BIN/
V3_STATE взять из его проверенной установки. До запуска проверить наличие всех
путей, SHA, CLI version и identity SQLite; не угадывать пути и не брать их из
чужого профиля. Согласованный state содержит codex/interface и work/interface.

Для третьего, после индивидуального подтверждения и
[локальной приёмки установщика PR #25](https://github.com/cryptospacerus-maker/forY-cassa-/pull/25):

```bash
V3_WORKER=third
V3_ACCOUNT=third-owner
V3_ROOT="$HOME/.local/share/coordinator-v3-third"
V3_CODE="$V3_ROOT/source-476444397c48183d04a3e856e742a33af93fa93f"
V3_PY="$V3_ROOT/runtime/bin/python"
V3_CODEX_BIN="$V3_ROOT/cli-0.172.0/bin/codex"
V3_STATE="$HOME/.local/state/coordinator-v3/third"
```

Опубликованный head установщика — 45c5b2d2a1814447fb63e2d50e60f101b4b2d2c8;
его native Mac/sandbox и личный владелец ещё не подтверждены. Установку и --check
завершить **до** добавления auth/token: установщик намеренно останавливается,
если они уже присутствуют. После входа/выдачи проверять статус вручную, не
переустанавливать профили и не убирать защиту установщика.

Перед подключением: проверить SHA checkout, --version, sandbox и для каждой роли
`CODEX_HOME="$V3_STATE/codex/<role>" "$V3_CODEX_BIN" login status`.
Статус должен быть Logged in using ChatGPT; содержимое auth.json не показывать.
Все auth/session/work остаются на машине владельца; общий OS UID не является
сильной изоляцией двух ролей. QA-контейнер на VPS не получает эти каталоги.

Register-only (из собственного checkout, без модели):

```bash
cd "$V3_CODE"
"$V3_PY" - "$V3_WORKER" "$V3_ACCOUNT" "$V3_STATE/worker.token" <<'PY'
import sys
from pathlib import Path
from coordinator_v3.transport import Client
worker, account, token_file = sys.argv[1:]
client = Client("https://48.102.3.196", Path(token_file).read_text().strip())
result = client("register", {"worker": worker, "account": account,
                             "version": "codex-cli 0.172.0"})
print("REGISTER: PASS", worker)
PY
```

Значения: Толя — tolya/tolya-owner; Семён — semen/semen-owner; третий —
third/third-owner. Оператор подтверждает регистрацию, роль и отсутствие jobs.
Эта проверка не подтверждает личный account, доступную модель или её квоту.

**Только после отдельного разрешения живого run** становится применима команда:

```bash
cd "$V3_CODE"
"$V3_PY" -m coordinator_v3 --state "$V3_STATE" worker \
  --id "$V3_WORKER" --account "$V3_ACCOUNT" --url https://48.102.3.196 \
  --token-file "$V3_STATE/worker.token" --codex "$V3_CODEX_BIN" --enable-live-cli
```

Один процесс на Worker, без автозапуска. Третий Worker обслуживает обе роли
последовательно. При недоступности владельца маршрут ждёт, не меняет аккаунт.

## Расходы, остановка и восстановление

Перед run каждый владелец лично подтверждает account, текущие включённые лимиты,
баланс/использование credits, auto reload и banked-reset permissions. Старые
скриншоты не считаются текущим лимитом. Только включённая подписка, без API keys,
покупок, auto reload и расходования дополнительных кредитов. При доступных
credits отключённое auto reload само по себе не запрещает их расход: нужен
проверяемый запрет credit-use либо нулевой баланс и согласованный режим остановки.
Указание в prompt «спроси перед оплатой» не является billing gate.
[Текущие правила credits](https://help.openai.com/en/articles/12642688-using-credits-for-flexible-usage-in-chatgpt-personal-plans).

Плановые лимиты ChatGPT могут быть общими с другой активностью аккаунта. По
разнице округлённых процентов нельзя вычислить точную цену одного run.
V3 хранит CLI usage samples; отсутствие sample не ноль, total=null не денежный
итог. Жёсткого финансового лимитера подписки в V3 нет. При quota/auth/unknown
остановить выдачу; не менять account, не покупать credits и не повторять turn.
История денежных операций старого PoC не просмотрена: владелец предоставляет
доступное подтверждение либо явно принимает это ограничение доказательств.
Никакая из этих проверок не требует повторять успешный create/resume PoC.

Стоп: изменение требований/прав/SHA, лишний run, квота/auth, неизвестный turn,
ошибка QA/изоляции/TLS, OOM, недоступность GitHub, неизвестная публикация.
При управленческой отмене нужно поручение владельца; при аварии оператор
останавливает точный run и уведомляет его. Порядок:

1. Отозвать выдачу/выполнить штатный cancel точного run, сохранить status.
2. Владельцы подтверждают остановку своих процессов и сохраняют local SQLite;
   Ctrl+C/остановка координатора сами по себе не доказывают отсутствие исхода.
3. При needs_review сверить outcome и записать только правдивое review-job.
   При posting проверить marker, publisher и SHA; не отправлять POST вслепую.
4. Остановить coordinator и операторские записи; сохранить SQLite+Git одним
   окном, закрытую off-host копию и нужную несекретную конфигурацию.
5. Восстановить одну копию, integrity/FK/fsck/preflight, отзыв допуска; не запускать
   вторую активную копию. Новый run — только после сверки и нового разрешения.

## Чек-лист GO/NO-GO для Issue 18

- [x] Инфраструктурная офлайн-приёмка принята владельцем в указанном объёме.
- [x] SHA кода и QA image закреплены; Docker/systemd/TLS/reboot/restore проверены.
- [x] Тёма и Ксю: CLI 0.172.0 и личный ChatGPT login подтверждены.
- [x] Подготовлены 3 разные пары service token/alias; изолированная проверка транспорта пройдена.
- [ ] Третий индивидуальный владелец, две роли, sandbox/auth/офлайн-проверки подтверждены.
- [ ] Настоящие отдельные GitHub identities/credentials и права чтения/записи проверены.
- [ ] Защита веток/отсутствие bypass publisher подтверждены администратором.
- [ ] Каждый владелец получил только свой service token и прошёл register-only.
- [ ] Актуальные account/Usage/credit controls и финансовая оговорка подтверждены.
- [ ] Issue 18/версия/критерии/проект lab согласованы; исходный main не изменился.
- [ ] Один инициатор, точный command comment ID/request key и журнал принятия готовы.
- [ ] Свежий status: нет другого активного run и неразобранных leases/delivery.
- [ ] Новый snapshot, срок хранения, контакт владельцев и аварийная процедура согласованы.
- [ ] Получено **отдельное явное разрешение** одного живого run, окно и stop conditions.

Любой незакрытый пункт — NO-GO. После разрешения оператор один раз ingest точного
комментария, контролирует status/report и публикует только QA-проверенный SHA
одним publish. Лишние пробы моделей и новый run для исправления без разрешения
не выполняются. После результата — остановка Worker, Usage/доставка/финансы,
handoff и отдельное решение о следующем run. Этот документ — подготовка допуска.
