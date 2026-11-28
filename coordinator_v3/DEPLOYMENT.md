# Подготовка пилота Coordinator V3

Практические уточнения после принятой офлайн-приёмки Ubuntu 24.04 приведены в
разделе «Проверено на VPS» ниже. **До первого запуска unit учтите создание
runtime-каталога перед rootless Docker, сохранение этого каталога и readiness.**
Окончательный допуск и подключение трёх Worker: [ADMISSION.md](ADMISSION.md).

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

4. В `/etc/coordinator-v3/settings` задайте `V3_BASE_SHA` (доверенный main), `V3_QA_IMAGE`, `DOCKER_HOST` (сокет rootless Docker) и `COORDINATOR_ACTORS` (список логинов через пробел, заключённый в кавычки). Подготовьте `workers.json` и `github-reader` с правами 0600 для systemd LoadCredential. Скопируйте [unit](deploy/coordinator-v3.service) и проверьте его через `systemd-analyze verify`.
5. До подключения Worker выполните preflight под тем же UID и ограничениями, что в unit. Он запускается как `ExecStartPre`. Для отдельного прогона скопируйте unit под именем `coordinator-v3-preflight.service`, замените основную `ExecStart` командой из `ExecStartPre`, удалите исходную `ExecStartPre`, добавьте `Type=oneshot` и уберите `Restart=on-failure`. В журнале должны быть подтверждены SQLite/WAL, создание и чтение синтетического Git-кандидата/refs, приватный временный каталог и реальный Python/браузерный запуск из закреплённого Docker-образа. Незакреплённый или недоступный образ блокирует старт по unit.
6. Проверьте отдельные служебные полномочия. Reader получает только нужное чтение Issues, коммитов и прав инициатора. У publisher должна быть возможность писать Issues и только ветку результата. `publish` сверяет `/user` с ожидаемым логином перед записью. Для пилота используйте отдельного ограниченного служебного пользователя с пользовательским токеном и его настроенный Git credential helper. Сверьте фактический Git-аккаунт и защиту `main` с администратором. Файлы токенов храните с правами 0600. Выпуск и ротация краткоживущих GitHub App installation tokens находятся за границей этого пилота.

## HTTPS и диагностика

Используйте [шаблон nginx](deploy/nginx.conf) с сертификатом для своего hostname. До старта выполните `nginx -t`, затем проверьте из среды владельца доверенную цепочку TLS, доступность только четырёх POST-эндпоинтов, ответы для чужого и отозванного токена, отказ для тела свыше 128 КиБ и срабатывание лимитов. Backend слушает loopback. Nginx буферизует запрос и ограничивает время чтения, размер, запросы и соединения. Backend проверяет Bearer до чтения JSON и ограничивает число обработчиков. Для ротации измените только нужный токен и перезапустите unit. Сохранённые аренды остаются действительными до своего deadline.

`status` показывает `awaiting_github`, `ready`, состояния Worker и шагов. Допуск действителен до 30 секунд с начала последней полной сверки. При известной недоступности GitHub отзыв выполняется в SQLite. Уже выданный turn подчиняется аренде и отмене. Сервис ограничивает частоту запросов, число активных запусков и страницы REST. При превышении ограничений выдача ждёт следующей успешной сверки. Следите за возрастом допуска, `needs_review`, свободным местом и состоянием `posting`. В пилоте сроки хранения согласуются вручную, автоматического удаления истории нет.

## Резервная копия и восстановление

Остановите сервер и команды оператора. Сделайте закрытую копию SQLite через `sqlite3 ... ".backup /защищённое-место/queue.sqlite"` и копию всего bare Git store с refs и журналами из каталога состояния. Redispatch-данные из этого состояния нельзя переносить на другую активную копию сервиса. Worker отдельно сохраняет локальный SQLite. Личные каталоги Codex и авторизация остаются в средах владельцев.

Восстанавливайте SQLite и Git из одного окна в закрытый каталог под тем же UID. Выполните `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, `git fsck --full`, preflight и `status`. При старте допуски отзываются. У просроченных аренд проверяйте локальный исход, затем фиксируйте итог через `review-job`. Отсутствие маркера комментария при `posting` требует ручной сверки. Перед повторной эксплуатацией проверьте процедуру восстановления на отдельном офлайн-каталоге.

При обновлении с `e4c4a86` новые таблицы создаются автоматически. Ранее импортированные pending-запуски, для которых отсутствует ID исходной команды, блокируются после сверки. Сначала разберите их аренды и состояние, затем используйте новый request key для новой принятой задачи. Существующие результаты остаются в истории.

## Проверено на VPS 28 ноября 2026

Принятый оператором объём: [отчёт #19](https://github.com/cryptospacerus-maker/forY-cassa-/issues/19#issuecomment-7240720940).
Размещённый код — `476444397c48183d04a3e856e742a33af93fa93f`, без изменений ядра.
Ubuntu 24.04.4, KVM, 2 vCPU, около 3,82 ГиБ фактической RAM; Docker 29.10.1
rootless, cgroup v2/systemd. Пройдены 90 регрессионных тестов без пропусков,
24 HTTPS-проверки, лимиты соединений 4/IP и 16 всего, восстановление и reboot.
Это доказательство одного последовательного синтетического контура. Для первого
пилота разрешается только **один run за раз**; MAX_ACTIVE_RUNS=8 не является
настройкой ресурсного допуска. Параллельная нагрузка не принята.

### Порядок rootless Docker и runtime

Штатный пакет docker-ce-rootless-extras использует поддерживаемый AppArmor-путь.
Если preflight требует nf_tables, загрузите модуль `modprobe nf_tables`; не
используйте skip-iptables и не отключайте userns/AppArmor/seccomp.
Убедитесь в делегировании cpu/memory/pids и в реальных cgroup-лимитах контейнера.

RootlessKit копирует /run в свой namespace. Первое фактическое испытание показало,
что Docker не видит позднее созданный `/run/coordinator-v3/.../case`.
**Создайте общий приватный каталог до старта rootless daemon**:

```ini
# /etc/tmpfiles.d/coordinator-v3.conf
d /run/coordinator-v3 0700 coordinator coordinator -
```

Примените `systemd-tmpfiles --create /etc/tmpfiles.d/coordinator-v3.conf`. Для
основного unit и отдельного preflight добавьте drop-in:

```ini
[Service]
RuntimeDirectoryPreserve=yes
```

Сохраните bind только нужного rootless socket из инструкции выше. Read-only bind
Unix socket не делает Docker API доступным только для чтения: это полномочие
доверенного координатора; QA socket не получает. Если daemon уже работал до
создания каталога, перезапустите его **только на остановленном пустом контуре**.
Проверьте oneshot дважды и после reboot: git/sqlite/temp=ok, container_probe=true.
Общий runtime нельзя удалять при работе daemon; согласуйте его очистку при
остановленном контуре. PrivateTmp/ProtectSystem/ProtectHome остаются включены.

На принятом хосте дополнительно ограничен dedicated user slice: MemoryHigh=2G,
MemoryMax=2560M, MemorySwapMax=0, TasksMax=512. Unit координатора: MemoryHigh=384M,
MemoryMax=512M, MemorySwapMax=0, TasksMax=128, CPUQuota=100%. Подставляйте верный
UID, не применяйте ограничения к чужим пользователям. Проверяйте после reboot.
QA сохраняет исходные CPU=1, RAM=768m, memory-swap=768m, PID=128, shm=128m,
tmpfs=96m, network=none, UID 65532, readonly/cap-drop/no-new-privileges.

### Готовность HTTP-службы

Type=simple может объявить службу active раньше появления HTTP listener.
В принятой конфигурации ExecStartPost запускает root-owned read-only helper,
который до 10 секунд ждёт POST /v1/register → 401 на loopback без токена.
Он не регистрирует Worker, не делает claim и не вызывает CLI. В preflight
oneshot такую проверку не добавляйте: он не поднимает HTTP-сервер.
После restart проверьте readiness, затем 401/200 при ротации тестового токена.
Без backend nginx возвращает контролируемый 503. Production и тестовая служба
не должны одновременно занимать 8763 или один runtime жизненного цикла.

### HTTPS, когда имя из письма не разрешается

Имя VM в панели провайдера само по себе не подтверждает публичный DNS.
У принятого VPS оно вернуло NXDOMAIN; проверенный адрес API —
`https://48.102.3.196`. Web UI по этому адресу не предусмотрен.
Использован отдельный Certbot 5.10.0 и доверенный IP certificate Let’s Encrypt,
HTTP-01 webroot, профиль shortlived. Для другого хоста используйте его IP и
подтвердите управление адресом; не переносите приватный TLS-ключ между владельцами.
[Официальные требования IP certificates](https://letsencrypt.org/2026/03/11/shorter-certs-certbot/).

Для IP нужен Certbot с поддержкой IP/webroot (5.4+); старый пакет Ubuntu 2.9
не подходит. Используется `certonly --required-profile shortlived --webroot
--webroot-path /var/www/acme --ip-address <IP>`. Сначала staging/dry-run, затем
production. Не используйте curl -k. Сертификат действует около 160 часов:
автоматическое продление обязательно. Принятый таймер проверяет его каждые
6 часов с jitter до 15 минут. Старый timer с неподходящим Certbot отключается
только после подготовки замены; не оставляйте два конкурирующих renewal-клиента.

В ограниченном Certbot unit `nginx -t` не мог открыть `/run/nginx.pid` на запись.
Проверка перенесена в ExecReload nginx:

```ini
[Service]
ExecReload=
ExecReload=/usr/sbin/nginx -t
ExecReload=/usr/sbin/nginx -s reload
```

Deploy-hook вызывает `systemctl reload nginx.service`. Certbot сохраняет
ProtectSystem=strict и доступ на запись только к своим config/work/log/webroot.
Проверьте `renew --dry-run --run-deploy-hooks --no-random-sleep-on-renew` под
теми же ограничениями. Успешный ACME dry-run не доказывает успешный hook:
отдельно проверьте журнал hook и результат nginx reload. Случайную задержку
убирают только для детерминированного испытания, не ради ослабления защиты.

### Восстановление и граница доказательств

Согласованная копия SQLite+bare Git сохранена вне VPS и проверена восстановлением;
отдельно сохранена несекретная конфигурация. В data/config архивы не включены
GitHub/Worker credentials, приватные ключи и личные Codex auth. Их восстановление
и ротацию администратор планирует отдельно. Одной копии на самом VPS недостаточно.
Полная потеря хоста/VNC rescue и импорт QA image из внешнего архива не испытаны.
При cold restore нужно восстановить прежний image ID либо отдельно утвердить
пересобранный образ и повторить QA. Измерение проверки данных не равно RTO VPS.
Перед следующим run нужны новый snapshot и согласованный срок хранения.
