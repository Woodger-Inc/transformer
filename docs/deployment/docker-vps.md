# Развёртывание Transformer через Docker Compose

> Тип: руководство. Сборка образа, первый запуск на Linux, перенос данных и обновление.

Flight и дочерние процессы Worker работают в одном контейнере. Для CPU и
NVIDIA GPU используется один образ. PostgreSQL подготовьте отдельно.
[OpenSearch](opensearch.md) нужен только для отчётов о показателях обучения.

Для сборки нужен Docker с поддержкой `linux/amd64`. На сервере нужны Linux
x86-64, [Docker Engine 28 или новее](https://docs.docker.com/engine/network/port-publishing/)
и Docker Compose с поддержкой
[`bind.create_host_path`](https://docs.docker.com/reference/compose-file/container-spec/#volumes).
Команды рассчитаны на обычный Docker без переназначения UID. Замените
`user@vps` своим SSH-адресом.

Если сервис уже работает, сначала прочитайте раздел
[об обновлении и откате](#обновление-и-откат).

## Сборка и передача

Выполните на машине сборки из чистого рабочего каталога репозитория.
Убедитесь, что `git status --short` ничего не выводит. Образ получает полный
SHA коммита для метрик и контрольных точек. Каталоги `.git`, `.venv`, данные
и локальный `.env` исключены из контекста сборки.

```bash
git status --short
docker build --platform linux/amd64 --load \
  --build-arg TRANSFORMER_GIT_COMMIT="$(git rev-parse HEAD)" \
  -t transformer:local .
docker run --rm transformer:local --version
docker image save transformer:local | gzip -1 | ssh user@vps 'docker image load'
ssh user@vps 'mkdir -p ~/transformer'
scp compose.yaml compose.gpu.yaml user@vps:transformer/
```

Дождитесь `Loaded image: transformer:local`. Из-за библиотек PyTorch и CUDA
образ занимает несколько гигабайт. Оставьте место для двух версий и данных
заданий. Compose использует загруженный образ без обращения к реестру.

## Подготовка хранилища

Подключитесь по SSH к серверу. На новой установке создайте четыре каталога
для пользователя контейнера с UID и GID `10001`.

```bash
cd ~/transformer
sudo install -d -m 0700 -o 10001 -g 10001 \
  /var/lib/transformer/{runtime,models,recovery,telemetry}
```

| Каталог на сервере | Путь в контейнере | Что хранится |
| --- | --- | --- |
| `runtime` | `/tmp/transformer` | `storage-epoch`, задания, результаты и блокировка |
| `models` | `/app/models` | Опубликованные модели |
| `recovery` | `/app/recovery` | Входы обучения и контрольные точки восстановления |
| `telemetry` | `/app/telemetry` | Файлы метрик до доставки |

Можно задать другой абсолютный корневой путь в `TRANSFORMER_DATA_DIR` в
`.env`. Создайте те же подкаталоги в выбранном месте. Используйте локальную
файловую систему с поддержкой блокировок, жёстких ссылок и `fsync`.
Compose не создаёт отсутствующие каталоги. На хостах с SELinux параметр
`z` меняет метки выделенных каталогов для доступа контейнеров сервиса и CLI.

### Перенос с systemd

**Не запускайте два экземпляра с одной базой.** Прекратите приём новых
заданий, дождитесь окончания текущих и остановите прежний сервис. Исключите
его автоматический запуск на время работы через Docker.

Сохраните согласованную резервную копию PostgreSQL и всех четырёх каталогов.
Для [стандартной установки systemd](systemd.md) перенесите содержимое
`/tmp/transformer` в `runtime`, а `models`, `recovery` и `telemetry` из
`/home/nerv/transformer` в одноимённые каталоги. Сохраните структуру, назначьте
владельцем копий и их содержимого `10001:10001`. Сделайте это до перезагрузки
хоста, которая может очистить `/tmp`.

В образе включена [проверка хранилища](../operations/flight-service.md#конфигурация-окружения)
через `TRANSFORMER_REQUIRE_STORAGE_MATCH=true`. При несовпадении
`runtime/storage-epoch` и записи в PostgreSQL сервис прервёт запуск.
Проверьте выбранную базу и восстановите соответствующие каталоги.
Проверка охватывает только идентификатор рабочего хранилища. Для
восстановления моделей нужна резервная копия.

## Подключение к PostgreSQL

Создайте `~/transformer/.env` с правами `0600`. Подставьте реквизиты роли
с доступом к [схеме public](../operations/database-migrations.md#схема-public).

```dotenv
POSTGRES_HOST=host.docker.internal
POSTGRES_PORT=5432
POSTGRES_DB=transformer
POSTGRES_USER=transformer
POSTGRES_PASSWORD='замените на пароль роли'
```

Пример рассчитан на PostgreSQL на том же сервере. База должна слушать адрес
шлюза Docker и разрешать подключения роли из подсети контейнера.
`localhost` внутри контейнера указывает на сам контейнер. Для отдельного
сервера базы укажите его частное DNS-имя или IP-адрес.

Для работы без OpenSearch оставьте все `OPENSEARCH_*` незаданными. Для HTTPS
подключите файл CA только для чтения и укажите путь внутри контейнера в
`OPENSEARCH_CA_FILE`. При переносе сохраните `OPENSEARCH_DEPLOYMENT_ID`.
Не переопределяйте в `.env` идентификатор сборки `TRANSFORMER_GIT_COMMIT`.

## Первый запуск

Проверьте конфигурацию без вывода паролей, затем проверьте и примените
[миграции](../operations/database-migrations.md). Сервис не применяет их
автоматически. Для существующей базы предварительно проверьте условия
перехода на схему `public` и последствия миграции `0031`.

```bash
cd ~/transformer
docker compose config --quiet
docker compose run --rm transformer db migrations status
```

Для новой базы или после проверки требуемых изменений примените миграции.

```bash
docker compose run --rm transformer db migrations apply
```

Если у клиента ещё нет [токена](../operations/api-access-tokens.md), выпустите
его и сразу сохраните выданное значение в хранилище секретов.

```bash
docker compose run --rm transformer auth tokens issue
```

Для CPU выполните одну команду.

```bash
docker compose up -d --wait
```

Для GPU подготовьте на хосте совместимый драйвер NVIDIA и
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
Для [доступа к GPU](https://docs.docker.com/compose/how-tos/gpu-support/)
добавьте в `.env` строку `COMPOSE_FILE=compose.yaml:compose.gpu.yaml`.
Так выбор GPU сохранится и для последующих обновлений. Проверьте устройства
и запустите сервис.

```bash
docker compose config --quiet
docker compose run --rm --entrypoint nvidia-smi transformer -L
docker compose up -d --wait
```

## Проверка доступа

```bash
docker compose ps
docker compose logs --tail=50 transformer
```

Дождитесь события `flight.service.serving`. Проверка состояния контейнера
открывает TCP-соединение с портом 8815. Через Flight-клиент с Bearer-токеном
вызовите `transformer.v24.health` и проверьте `ready`. Список доступных
устройств показывает `transformer.v24.capabilities`.

По умолчанию порт опубликован только на `127.0.0.1:8815` сервера.
Для доступа с рабочей машины откройте на ней SSH-туннель.

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8815:127.0.0.1:8815 user@vps
```

Подключите клиент к `127.0.0.1:8815`. Для подключения Inventory по частной
сети задайте `TRANSFORMER_BIND_IP` в `.env`, ограничьте доступ к порту
и настройте [TLS](../authentication.md#соединение-и-защита-токена).
Не передавайте токен открытым текстом через недоверенную сеть.

## Обновление и откат

Перед передачей новой версии сохраните прежний образ и конфигурацию на VPS.
Команды ниже используют стандартное имя образа `transformer:local`.

```bash
cd ~/transformer
docker image tag "$(docker compose images -q transformer)" transformer:previous
install -d -m 0700 previous
cp -p compose.yaml compose.gpu.yaml .env previous/
```

Повторите [сборку и передачу](#сборка-и-передача). Остановите отправку новых
заданий и дождитесь завершения активных. После перезапуска сервис
[не продолжит их автоматически](../operations/flight-service.md#запуск-и-остановка).
Остановите контейнер и сохраните резервную копию базы и четырёх каталогов.

```bash
docker compose stop transformer
```

После резервного копирования [проверьте миграции](#первый-запуск).
Выполняйте `apply` только при наличии ожидаемых изменений. Затем запустите
новый образ и [проверьте доступ](#проверка-доступа).

```bash
docker compose up -d --force-recreate --wait
```

Для отката остановите сервис. Если данные или схема несовместимы с предыдущим
образом, восстановите базу и каталоги из одной резервной копии. Затем верните
конфигурацию и образ и повторите проверку доступа.

```bash
cp -p previous/compose.yaml previous/compose.gpu.yaml previous/.env .
docker image tag transformer:previous transformer:local
docker compose up -d --force-recreate --wait
```
