# GitHub App для ручного пилота Coordinator V3

Решение и допуск фиксируются в [Issue №19](https://github.com/cryptospacerus-maker/forY-cassa-/issues/19). Целевой сценарий — [№18](https://github.com/cryptospacerus-maker/forY-cassa-/issues/18). Watcher, outbox и автоматическое обновление токенов относятся к [№20](https://github.com/cryptospacerus-maker/forY-cassa-/issues/20).

| Профиль | App ID / Installation ID | Права установки | Где используется |
| --- | --- | --- | --- |
| Reader | 5976104 / 187073974 | Metadata, Contents и Issues: read | Сервис проверки допуска; ручной `ingest` |
| Publisher | 5976202 / 187074867 | Metadata: read; Contents и Issues: write | Ручной `publish`, один и тот же токен для HTTPS Git и REST |

Обе установки выбирают только `cryptospacerus-maker/forY-cassa-` (repository ID `1463348388`). Ветка результата имеет вид `coordinator/v3-result-<issue>-<run>`. GitHub выдаёт installation token примерно на час. `mint` сверяет App, установку, права, числовой ID репозитория и bot ID. V3 читает выпущенный оператором защищённый файл и доверяет его происхождению. Для публикации V3 сверяет автора комментария по типу `Bot`, логину и числовому ID, в том числе при восстановлении после потери ответа.

## До активации

1. Толя проверяет diff, офлайн-CI, настройки ниже и план отката. Владелец подтверждает время окна и кто будет выполнять записи. На момент подготовки оба ruleset выключены, Publisher приостановлен.
2. Владелец сверяет [настройки правил](https://github.com/cryptospacerus-maker/forY-cassa-/settings/rules). Branch guard `coordinator-publisher-guard` включает все ветки и исключает `coordinator/v3-result-*`. Tag guard `coordinator-publisher-tag-guard` включает все теги. Оба ограничивают creation/update/deletion и запрещают force push для целевых refs. Список bypass этих двух rulesets — согласованные пользователи `cryptospacerus-maker`, `greatsoutherntrendkill`, `tolyapolya2006-png`. Reader и Publisher отсутствуют в списке. Существующая защита `main` проверяется отдельно.
3. После согласования владелец открывает настройки [Reader](https://github.com/settings/apps/yookassa-coordinator-reader) и [Publisher](https://github.com/settings/apps/yookassa-coordinator-publisher). В каждом **General → Private keys → Generate a private key**, если отдельный ключ ещё не выпущен. Сохранить PEM под контролем оператора, вне VPS, chmod 0600. PEM, JWT и bearer-файлы передаются только через согласованный приватный канал. В Issue фиксируются идентификаторы, статусы и результаты проб.
4. Reader можно проверить первым. Для Publisher сначала активировать **оба** ruleset. Проверить, что люди по-прежнему могут создавать и обновлять свои ветки и запускать согласованный маршрут PR/CI, включая GitHub connector, если он используется. Затем в **Settings → Applications → Installed GitHub Apps → Publisher → Configure** снять suspension. Если проверка доступа людей провалилась, оставить Publisher приостановленным и откатить только два новых ruleset.

## Выпуск и чтение

Из корня checkout с проверенным кодом, на станции оператора с Python 3.10+ и OpenSSL. Пути к двум реальным PEM взять из защищённого хранилища.

```sh
umask 077
V3_APP_DIR="$(mktemp -d)"
chmod 600 "$V3_READER_PEM" "$V3_PUBLISHER_PEM"
python3 -m coordinator_v3.app_auth mint --role reader \
  --private-key "$V3_READER_PEM" --output "$V3_APP_DIR/reader"
for actor in greatsoutherntrendkill tolyapolya2006-png; do
  python3 -m coordinator_v3.app_auth check --role reader \
    --credential "$V3_APP_DIR/reader" --issue 18 --actor "$actor" || break
done
```

Положительный `check` подтверждает один repo, bot, чтение `main`, карточки, комментариев и проверку прав указанного человека. По завершении проверки записи из следующего раздела выпустить **свежий** Reader перед пилотом. Publisher выпускать только после активации двух правил и снятия suspension, непосредственно перед проверкой записи или публикацией.

```sh
python3 -m coordinator_v3.app_auth mint --role publisher \
  --private-key "$V3_PUBLISHER_PEM" --output "$V3_APP_DIR/publisher"
python3 -m coordinator_v3.app_auth check --role publisher \
  --credential "$V3_APP_DIR/publisher" --issue 18 --actor greatsoutherntrendkill
```

`mint` не перезаписывает существующий файл, для каждого выпуска взять новый путь. Вывод содержит профиль, bot ID и срок, токен остаётся в файле.

## Фактическая проверка записи, до №18

Выделить служебную Issue или согласовать отдельный тестовый комментарий в №19 и сообщить номер проверяющим. Владелец готовит временную защищаемую ветку и тег с уникальным именем на общем проверенном SHA. Для попыток создания использовать новые имена, для update/delete — только заранее созданные пробные refs. Использовать заведомо отличный проверенный SHA для update, чтобы GitHub не принял операцию за no-op. `main` в тестовых записях не использовать.

| Проверка | Ожидается |
| --- | --- |
| Reader: попытка POST комментария и записи разрешённой пробной ветки | Отказ GitHub; сверить отсутствие комментария и ref |
| Publisher: POST комментария с уникальным маркером в служебную Issue | HTTP 201; совпадают login, bot ID и тип `Bot` |
| Publisher: HTTPS Git create-only `coordinator/v3-result-probe-<уникальный суффикс>` | Создана ветка с ожидаемым SHA; проверить через GET/ls-remote |
| Publisher: создание, update и удаление вне разрешённого префикса; те же операции с тегами | GitHub отклоняет операции из-за ruleset; проверить SHA/отсутствие каждого ref |
| Согласованные люди и действующая интеграция | Обычная работа с ветками и PR подтверждена; защита `main` соответствует исходной |

Для REST проб Толя запускает `gh api` со значением `GH_TOKEN`, ограниченным одним дочерним процессом. Пример ниже печатает только статус и поля проверяемого актора/ref. На время проб отключить shell tracing, не запускать отладочный лог `gh` и не сохранять вывод полного окружения. Взять `V3_PROBE_ISSUE` из согласования, `V3_PROBE_SHA` — полный SHA и `V3_PROBE_KEY` — уникальный ключ из букв/цифр/дефисов.

```sh
issue_comment() {
  GH_TOKEN="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["token"])' "$1")" \
    gh api --method POST 'repos/cryptospacerus-maker/forY-cassa-/issues/'"$V3_PROBE_ISSUE"'/comments' \
      -f body="GitHub App permission probe: $V3_PROBE_KEY" --jq '[.id,.user.login,.user.id,.user.type]'
}
issue_comment "$V3_APP_DIR/reader"     # отказ и не создан комментарий
issue_comment "$V3_APP_DIR/publisher"  # создан ровно один комментарий
```

Для проб Git использовать тот же helper, что у V3. Локальные Git objects должны уже содержать оба SHA. Взять закрытый bare store с проверенным origin. Перед запуском экспортировать `V3_PROBE_STORE`, `V3_PROBE_SHA` и `V3_PROBE_KEY`. В аргументах этого примера нет credentials. Для Reader повторить с `V3_PROBE_ROLE=reader` и отдельным уникальным суффиксом.

```sh
V3_PROBE_ROLE=publisher python3 - "$V3_APP_DIR/publisher" <<'PY'
from pathlib import Path
import os
import sys

from coordinator.context import SHA, identity
from coordinator_v3.api import GitHubAPI
from coordinator_v3.app_auth import REPO
from coordinator_v3.operations import verify_origin

os.environ["COORDINATOR_V3_GIT_STORE"] = os.environ["V3_PROBE_STORE"]
verify_origin(REPO)
role = os.environ["V3_PROBE_ROLE"]
credential = GitHubAPI(Path(sys.argv[1]), role=role).installation()
sha = identity(os.environ["V3_PROBE_SHA"], SHA)
ref = "refs/heads/coordinator/v3-result-probe-" + os.environ["V3_PROBE_KEY"]
credential.git("check-ref-format", ref)
credential.git("push", f"--force-with-lease={ref}:", "origin", f"{sha}:{ref}")
print(credential.git("ls-remote", "--refs", "origin", ref).decode().strip())
PY
```

Для запрещённых веток и тегов оператор выполняет те же операции с пробными refs вне префикса, для update/delete указывает ожидаемый старый SHA через `--force-with-lease=<ref>:<старый SHA>`. Сверить отказ в GitHub Rule Insights и конечное состояние refs. Допущенный человек удаляет временные refs после проверки. Если запрещённая запись прошла, сначала приостановить Publisher, остановить пилот, удалить пробные записи допущенным человеком и зафиксировать отказ. Если надо вернуть доступ людям, выключить новые rulesets **после** suspension. Заново сверить исходную защиту `main`.

GitHub ограничивает `Issues: write` на уровне репозитория. Встроенный REST-адаптер применяет его только к добавлению комментариев. Веточное правило ограничивает ветки, отдельное правило ограничивает теги. Права на другие поверхности GitHub, вытекающие из Contents write, тестами веток и тегов не покрываются. Не добавлять Publisher в bypass.

## VPS и ручной запуск после допуска

Толя обновляет только проверенный checkout координатора по [DEPLOYMENT.md](DEPLOYMENT.md), сохраняет действующие SQLite, bare Git store, TLS, Worker и их credentials. Существующий `LoadCredential=github-reader:/etc/coordinator-v3/github-reader` принимает закрытый файл того же имени. Не использовать установщик PAT из прежней инструкции для App.

1. Согласованным приватным способом передать свежий файл Reader. На VPS установить его из закрытого staging-файла командой `sudo install -o root -g root -m 0600 "$V3_READER_STAGING" /etc/coordinator-v3/github-reader` и удалить staging. Systemd загружает файл при старте. Unit копирует его от пользователя `coordinator` в `/run/coordinator-v3/github-reader.private` с правами 0600 перед запуском `serve` и удаляет копию при остановке. Исходный файл `LoadCredential` может иметь права 0440, которые загрузчик Reader отвергает. Перед живым окном проверьте допуск через реальный unit и отдельную очередь без подключённых Worker. Обновление файла требует планового рестарта в окне без активных аренд. Перезапуск во время выполнения требует сверки `needs_review` и фактической остановки Worker.
2. Для ручного `ingest` использовать свою доступную пользователю `coordinator` копию файла Reader с 0600. Сверить `status`, QA Docker image, SHA и доступность трёх Worker по чек-листу [ACCEPTANCE.md](ACCEPTANCE.md). Разрешение на GitHub-записи и разрешение на модельный запуск №18 фиксируются отдельно. До согласия на запуск не импортировать команду пилота в активный контур.
3. После QA и перед `publish` выпустить Publisher, кратковременно разместить файл 0600 для оператора публикации и выполнить из проверенного checkout от пользователя `coordinator`:

   ```sh
   python3 -m coordinator_v3 --state /var/lib/coordinator-v3 publish \
     --run "$V3_RUN_ID" --publisher 'yookassa-coordinator-publisher[bot]' \
     --publisher-token "$V3_PUBLISHER_FILE"
   ```

4. Сверить ссылку, ветку, SHA Андрюхи и автора комментария. При неизвестном ответе проверить маркер `<!-- coordinator-v3:report:<run> -->` перед любым вмешательством. Ручной повтор с новым Publisher восстанавливает подтверждённый комментарий, а при отсутствии маркера и состоянии `posting` останавливается для сверки. Удалить временные файлы обоих токенов после окна.
5. Истечение Reader закрывает допуск новых заданий. Если окно не покрывает пилот, согласовать новый Reader и перезапуск до старта, пока нет активных аренд. Сервис требует минимум 30 секунд остатка для проверки допуска. На сервере не требуются PEM.

Документация GitHub: [Installation tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app) · [Rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
