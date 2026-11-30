# Подготовка пилота Coordinator V3

До завершения финансовой сверки, повторного ревью и согласования доступа используйте только офлайн-проверки. Для пилота координатор работает на Linux с systemd, а Worker запускаются в средах владельцев. Тесты Git и SQLite не требуют GitHub-токенов или Codex.

## Подготовка сервиса и проверка C2

1. Установите Git, Python 3.10+, systemd и nginx. На согласованном Linux-хосте подготовьте выделенный rootless Docker для пользователя `coordinator`. Сокет rootful Docker не предоставляйте. Перед настройкой ingress сверьте поддерживаемые ограничения CPU, памяти и PID. Используйте [заданный образ V2](../coordinator_v2/sandbox/Dockerfile) и сохраните его итоговый локальный `sha256:` ID.
2. Разместите проверенный checkout по точному SHA в `/opt/coordinator-v3`, владелец root, код с доступом на чтение для сервиса. Администратор создаёт сервисного пользователя и приватный каталог `/var/lib/coordinator-v3` с режимом 0700. От его имени и с `umask 077` подготовьте bare Git store:

   ```bash
   git init --bare /var/lib/coordinator-v3/git
   git --git-dir=/var/lib/coordinator-v3/git remote add origin \
     https://github.com/cryptospacerus-maker/forY-cassa-.git
   git --git-dir=/var/lib/coordinator-v3/git fetch --no-tags origin \
     refs/heads/main:refs/remotes/origin/main
   ```

   Убедитесь, что каталог `git/` имеет режим 0700. V3 передаёт `--git-dir` к этому хранилищу для чтения и записи объектов и refs. SQLite и WAL находятся под `/var/lib/coordinator-v3`, временные файлы unit — в `/run/coordinator-v3`. Код и Git store могут обновляться независимо. Импорт сверяет адреса origin для чтения и записи и подгружает недостающий проверенный main.
3. Для rootless Docker с сокетом в `/run/user/<UID>/docker.sock` создайте drop-in unit. `ProtectHome=yes` скрывает `/run/user`, поэтому явно откройте только сокет. Подставьте числовой UID пользователя `coordinator` и одинаковые пути в drop-in и `DOCKER_HOST`:

   ```ini
   [Service]
   BindReadOnlyPaths=/run/user/1001/docker.sock:/run/coordinator-v3/docker.sock
   ```

   Установите `DOCKER_HOST=unix:///run/coordinator-v3/docker.sock`. До запуска unit rootless Docker должен уже слушать сокет. При отдельном приватном сокете вне `/run/user` можно указать доступный service user путь напрямую.

4. В `/etc/coordinator-v3/settings` задайте `V3_BASE_SHA` (доверенный main), `V3_QA_IMAGE`, `DOCKER_HOST` (сокет rootless Docker) и `COORDINATOR_ACTORS` (список логинов через пробел, заключённый в кавычки). Подготовьте `workers.json` и `github-reader` с правами 0600 для systemd LoadCredential. Скопируйте [unit](deploy/coordinator-v3.service) и проверьте его через `systemd-analyze verify`. При обновлении действующего unit сохраните его drop-in и проверьте через `systemctl cat coordinator-v3`, что итоговый `ExecStartPre` готовит приватный Reader 0600, а итоговый `ExecStart` читает его из `/run/coordinator-v3/github-reader.private`.
5. До подключения Worker выполните preflight под тем же UID и ограничениями, что в unit. Он запускается как `ExecStartPre`. Для отдельного прогона скопируйте unit под именем `coordinator-v3-preflight.service`, замените основную `ExecStart` командой из `ExecStartPre`, удалите исходную `ExecStartPre`, добавьте `Type=oneshot` и уберите `Restart=on-failure`. В журнале должны быть подтверждены SQLite/WAL, создание и чтение синтетического Git-кандидата/refs, приватный временный каталог и реальный Python/браузерный запуск из закреплённого Docker-образа. Незакреплённый или недоступный образ блокирует старт по unit.
6. Для ручного пилота см. [GitHub App](GITHUB_APP.md). Reader и Publisher используют отдельные короткоживущие installation credentials. Фоновое обновление токенов относится к Issue №20.

## HTTPS и диагностика

Используйте [шаблон nginx](deploy/nginx.conf) с сертификатом для своего hostname. До старта выполните `nginx -t`, затем проверьте из среды владельца доверенную цепочку TLS, доступность только четырёх POST-эндпоинтов, ответы для чужого и отозванного токена, отказ для тела свыше 128 КиБ и срабатывание лимитов. Backend слушает loopback. Nginx буферизует запрос и ограничивает время чтения, размер, запросы и соединения. Backend проверяет Bearer до чтения JSON и ограничивает число обработчиков. Для ротации измените только нужный токен и перезапустите unit. Сохранённые аренды остаются действительными до своего deadline.

`status` показывает `awaiting_github`, `ready`, состояния Worker и шагов. Допуск действителен до 30 секунд с начала последней полной сверки. При известной недоступности GitHub отзыв выполняется в SQLite. Уже выданный turn подчиняется аренде и отмене. Сервис ограничивает частоту запросов, число активных запусков и страницы REST. При превышении ограничений выдача ждёт следующей успешной сверки. Следите за возрастом допуска, `needs_review`, свободным местом и состоянием `posting`. В пилоте сроки хранения согласуются вручную, автоматического удаления истории нет.

## Разбор отказа QA

Для запусков из GitHub первая неуспешная проверка прекращает прогон до назначения доработки. Один цикл исправления возможен только с `ingest --allow-repair`, если это явно согласовано на этот запуск. Повторный импорт той же команды возвращает имеющийся запуск и сохраняет его политику.

При отказе контейнера V3 сохраняет приватный файл `qa-logs/<run>/<sha>-<check>-*.log` в каталоге состояния. Первая строка содержит SHA, ID образа, проверку, статус, код выхода, состояние контейнера и признак полноты вывода. Дальше идёт объединённый stdout/stderr (до 64 КиБ). При тайм-ауте или превышении лимита вывод отмечен как неполный. Публичный отчёт сохраняет только метаданные доказательства. SHA с итоговым статусом `failed` удерживается в локальной ссылке `refs/coordinator-v3-failures/<run>`.

Для повтора одного сохранённого кандидата используйте отдельную приватную копию Git-хранилища и исходный образ по точному ID. Из доверенной версии кода загрузите профиль на исходном базовом SHA. На диагностической машине запустите только нужную проверку:

```bash
export COORDINATOR_V3_GIT_STORE="/приватная-копия/git"
python3 - "$BASE_SHA" "$CANDIDATE_SHA" "$QA_IMAGE_ID" "$PRIVATE_LOG_DIR" <<'PY'
import json
import sys
from pathlib import Path
from coordinator_v2.runtime import DockerSandbox, Project

base, sha, image, target = sys.argv[1:]
project = Project.load(base, "lab")
(check,) = project.for_role("tester", {"browser"})
sandbox = DockerSandbox(image, project, base, failure_logs=Path(target))
if sandbox.image != image:
    raise SystemExit("Expected the original immutable Docker image ID")
evidence = sandbox.run(check, sha)
print(json.dumps(evidence.data(), ensure_ascii=False))
raise SystemExit(evidence.status != "pass")
PY
```

Для инцидента №7 базовый SHA — `1faef1a03d09d3d31b15305d4cb762c8133ef146`. Проверяйте отдельно кандидаты `20816ecd654704a77e62c877ab6c24123d9d21d1` и `30e9c0a00a2afe56d12558661b2a50a0fe9dac88`. Если объекта нет, восстановите его из архива и проверьте точный SHA. Если это невозможно, зафиксируйте отсутствие. Для сравнения повторите тот же браузерный тест на известном исправном кандидате, если такой сохранён. История SQLite исходного запуска остаётся закрытой. Следующие этапы проверяйте на копии состояния с локальным bare Git и имитатором GitHub, сохраняя различие между реальными доказательствами QA и тестовыми подстановками.

## Резервная копия и восстановление

Остановите сервер и команды оператора. Сделайте закрытую копию SQLite через `sqlite3 ... ".backup /защищённое-место/queue.sqlite"` и копию всего bare Git store с refs и журналами из каталога состояния. Redispatch-данные из этого состояния нельзя переносить на другую активную копию сервиса. Worker отдельно сохраняет локальный SQLite. Личные каталоги Codex и авторизация остаются в средах владельцев.

Восстанавливайте SQLite и Git из одного окна в закрытый каталог под тем же UID. Выполните `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, `git fsck --full`, preflight и `status`. При старте допуски отзываются. У просроченных аренд проверяйте локальный исход, затем фиксируйте итог через `review-job`. Отсутствие маркера комментария при `posting` требует ручной сверки. Перед повторной эксплуатацией проверьте процедуру восстановления на отдельном офлайн-каталоге.

При обновлении с `e4c4a86` новые таблицы создаются автоматически. Ранее импортированные pending-запуски, для которых отсутствует ID исходной команды, блокируются после сверки. Сначала разберите их аренды и состояние, затем используйте новый request key для новой принятой задачи. Существующие результаты остаются в истории.
