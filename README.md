# hermes-max-plugin

Шлюз мессенджера [MAX](https://max.ru) для [Hermes Agent](https://github.com/NousResearch/hermes-agent):
long polling, текст, медиа в обе стороны, группы, кнопки подтверждений и белый
список по `user_id`. Совместимость проверяется в CI на стабильных выпусках Hermes Agent серии `v0.23.*`.

## Возможности

- Входящие: `GET /updates` с сохранённым `marker`, дедупликация, backoff, watchdog.
- HTML-разметка, включая длинные блоки кода. Каждый фрагмент укладывается в 4000 символов.
- Ответы с цитатой и постепенное обновление ответа через штатный стриминг Hermes.
- Медиа: приём `image`/`video`/`audio`/`file`, отправка через `POST /uploads`.
- Кнопки: подтверждения выполнения команд, clarify, choice picker (`POST /answers`).
- Группы: ответ только при обращении (упоминание, имя, алиас, ответ на сообщение бота, `/команда`).
- Белый список: `MAX_ALLOWED_USERS` — CSV `user_id`; незнакомец получает свой ID
  командой `/whoami`.

## Быстрая установка

Понадобятся настроенный [Hermes Agent](https://github.com/NousResearch/hermes-agent), Git и токен бота из
[кабинета MAX для бизнеса](https://business.max.ru/self). В примерах ниже используется стабильный
[релиз `v1.1.1`](https://github.com/zaharinea/hermes-max-plugin/releases/tag/v1.1.1).

### 1. Добавьте корневой сертификат

Если Hermes уже подключается к MAX, переходите к установке плагина.

```sh
hermes_home="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$hermes_home/max/certs"
max_ca="$hermes_home/max/certs/russian_trusted_root_ca_pem.crt"
curl -fsSL https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt \
  -o "$max_ca.download" &&
  printf '%s  %s\n' 936a43fea6e8e525bcc0f81acd9c3d21b4fc4b9b68acea7906d698005afc6504 "$max_ca.download" |
    shasum -a 256 -c - &&
  mv "$max_ca.download" "$max_ca"
```

### 2. Установите плагин

Hermes принимает полный SHA коммита. Получите его из тега релиза и установите плагин:

```sh
max_plugin_tag=v1.1.1
max_plugin_sha=$(git ls-remote --exit-code https://github.com/zaharinea/hermes-max-plugin.git \
  "refs/tags/$max_plugin_tag" "refs/tags/$max_plugin_tag^{}" | awk 'END { print $1 }')
test -n "$max_plugin_sha" &&
  hermes plugins install zaharinea/hermes-max-plugin --ref "$max_plugin_sha" --enable --yes-deps
```

### 3. Настройте бота и проверьте запуск

Добавьте `MAX_BOT_TOKEN` в `~/.hermes/.env` или в `.env` своего профиля Hermes:

```dotenv
MAX_BOT_TOKEN=токен_из_кабинета_MAX
MAX_ALLOWED_USERS=111111111
# Необязательно. Укажите chat_id для уведомлений и cron.
# MAX_HOME_CHANNEL=333333333
```

Если вы не знаете свой `user_id`, оставьте `MAX_ALLOWED_USERS` пустым на первый запуск.
Запустите шлюз командой `hermes gateway run`. Если шлюз уже настроен как служба, выполните `hermes gateway restart`.
Напишите боту `/whoami` в личном чате, добавьте полученный ID в `MAX_ALLOWED_USERS` и перезапустите шлюз.
После этого отправьте боту «Привет».

```sh
hermes plugins doctor "${HERMES_HOME:-$HOME/.hermes}/plugins/max-platform" --ci
hermes max-doctor
```

### Обновление

Выберите тег в [списке релизов](https://github.com/zaharinea/hermes-max-plugin/releases) и выполните:

```sh
max_plugin_tag=v1.1.1
max_plugin_sha=$(git ls-remote --exit-code https://github.com/zaharinea/hermes-max-plugin.git \
  "refs/tags/$max_plugin_tag" "refs/tags/$max_plugin_tag^{}" | awk 'END { print $1 }')
test -n "$max_plugin_sha" &&
  hermes plugins install zaharinea/hermes-max-plugin --ref "$max_plugin_sha" --force --enable --yes-deps &&
  hermes gateway restart
```

Настройки, токен и маркер опроса хранятся в профиле Hermes. После обновления повторите проверку запуска.

## Цитаты и стриминг

По умолчанию бот цитирует сообщение пользователя в первом фрагменте ответа. В `config.yaml` профиля Hermes
можно выбрать `all` для цитаты в каждом фрагменте или `off`, чтобы отключить исходящие цитаты.
Чтобы видеть ответ по мере генерации, включите штатный стриминг Hermes:

```yaml
gateway:
  platforms:
    max:
      reply_to_mode: first
streaming:
  enabled: true
```

Плагин обновляет первое сообщение на месте. Если ответ длиннее лимита MAX, продолжение приходит после завершения генерации.
Чтобы выключить стриминг только для MAX, задайте `display.platforms.max.streaming: false`.
Примените настройки командой `hermes gateway restart`.

## Диагностика MAX

Запустите `hermes max-doctor` в том же профиле, в котором работает бот. Команда показывает настройки профиля,
последнее состояние MAX в шлюзе, время успешного опроса и статус стриминга. Запросы к MAX проверяют сертификат,
токен и активную подписку webhook. Время последнего опроса появится после первого успешного опроса на `v1.1.1`.
Отчёт можно приложить к баг-репорту. В отчёт входят только имя профиля, время и результаты проверок.

## Переменные

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `MAX_BOT_TOKEN` | — | Токен бота (обязателен) |
| `MAX_ALLOWED_USERS` | пусто | CSV `user_id`; `*` — все |
| `MAX_ALLOW_ALL_USERS` | `false` | Разрешить всех (только для отладки) |
| `MAX_GROUP_ALLOWED_CHATS` | пусто | CSV `chat_id` групп; sender всё равно должен быть в allowlist |
| `MAX_REQUIRE_MENTION` | `true` | В группах отвечать только при обращении |
| `MAX_BOT_ALIASES` | пусто | Дополнительные имена бота для групп |
| `MAX_CA_CERT_PATH` | `$HERMES_HOME/max/certs/russian_trusted_root_ca_pem.crt` | PEM Минцифры |
| `MAX_API_BASE` | `https://platform-api2.max.ru` | База API |
| `MAX_HOME_CHANNEL` | пусто | `chat_id` для cron и уведомлений |
| `MAX_FORMAT` | `html` | `html`, `markdown` или `plain` |
| `MAX_NOTIFY` | `true` | Просить клиент уведомлять о сообщении |
| `MAX_POLL_TIMEOUT` | `30` | Таймаут long polling (0–90 с) |
| `MAX_POLL_LIMIT` | `100` | Апдейтов за запрос |
| `MAX_POLL_PAUSE_SECONDS` | `0.5` | Пауза между запросами (мин. 0.3) |
| `MAX_DEDUP_TTL_SECONDS` | `300` | Окно дедупликации |
| `MAX_BOOTSTRAP_MAX_AGE_SECONDS` | `300` | Первый холодный старт: не обрабатывать старое |
| `MAX_DOWNLOAD_MAX_MB` | `100` | Лимит входящего вложения |
| `MAX_SEND_RATE_PER_CHAT` | `2` | Сообщений в секунду в чат |
| `MAX_GLOBAL_RPS` | `30` | Запросов в секунду всего |
| `MAX_HTTP_TIMEOUT` | `30` | Таймаут HTTP (не polling) |
| `MAX_BACKOFF_BASE_SECONDS` | `1` | Начальный backoff |
| `MAX_BACKOFF_MAX_SECONDS` | `60` | Максимальный backoff |
| `MAX_CALLBACK_TTL_SECONDS` | `3600` | Срок жизни токена кнопки |
| `MAX_REVEAL_USER_ID_COOLDOWN` | `3600` | Пауза между ответами `/whoami` |
| `MAX_REGISTER_COMMANDS` | `true` | Показывать меню команд бота (`PATCH /me/commands`) |
| `MAX_DEBUG_UPDATES` | `false` | Писать тип и структуру каждого update (без текста), только для отладки |
| `MAX_USE_BUILTIN_TRANSCRIPTION` | `true` | Брать расшифровку из вложения MAX; `false` — всегда локальный STT |
| `MAX_SANITIZE_ERRORS` | `true` | Вырезать URL и токены из серверных ошибок до записи в лог |
| `MAX_STATE_PATH` | `$HERMES_HOME/max/state.json` | Файл marker/журнала |

## config.yaml

```yaml
gateway:
  platforms:
    max:
      enabled: true
      extra:
        allowed_users: "111111111"
        require_mention: true
        format: html
        ca_cert_path: "~/.hermes/max/certs/russian_trusted_root_ca_pem.crt"
```

`plugins.enabled` должен содержать `max-platform` (это делает
`hermes plugins enable max-platform`; при установке с `--enable` — сразу).

## Белый список и `/whoami`

Bot API MAX не отдаёт номер телефона. Владелец пишет боту `/whoami` и получает
свой `user_id`; его нужно внести в `MAX_ALLOWED_USERS`. Остальные сообщения
незнакомцев игнорируются молча. Кнопки подтверждений авторизуются только по
`MAX_ALLOWED_USERS` — членство в разрешённой группе прав на них не даёт.

## Группы

- Бот должен быть **администратором** группы/канала, иначе MAX не доставляет все
  события (`bot_added` → предупреждение в логе).
- `MAX_GROUP_ALLOWED_CHATS` сужает список групп; sender проверяется в любом случае.
- `MAX_REQUIRE_MENTION=true`: срабатывают `@username`, имя бота, алиасы, ответ на
  сообщение бота и команды, начинающиеся с `/`.

## Гарантии доставки

`marker` сохраняется после обработки батча, а каждый обработанный update
записывается в журнал `state.json` сразу. Доставка — **at-least-once**: после
падения возможен повтор последнего update (дубли режутся журналом), exactly-once
не гарантируется.

## Ограничения

- Голосовые при long polling могут приходить разреженно или не приходить вовсе —
  это ограничение MAX. Когда аудио доставляется, шлюз сначала берёт готовую
  расшифровку из поля `transcription` вложения (если MAX её прислал), а иначе
  отдаёт `audio` в автоматический STT Hermes (`MessageType.VOICE`). Аудиофайлы,
  отправленные документом, тоже распознаются, если MIME начинается с `audio/`.
- Лимиты MAX: 4000 символов, ~2 сообщения/с в чат, 30 rps глобально.
- Webhook не используется: long polling выбран из-за NAT и требования CA.

## Устранение неполадок

| Симптом | Причина / решение |
|---|---|
| `CERTIFICATE_VERIFY_FAILED`, `ssl_verify_result 20` | Нет Russian Trusted Root CA — скачать PEM и указать `MAX_CA_CERT_PATH` |
| `401` на `/me` | Неверный токен; в заголовке должен быть сырой токен без `Bearer` |
| Пустые `updates` | Бот не админ в группе; или `marker` ушёл вперёд (проверить `state.json`) |
| Кнопки не нажимаются | Проверить, что sender в `MAX_ALLOWED_USERS`; срок токена истёк |
| Плагин не загрузился | `hermes plugins list`, `hermes plugins doctor <путь> --ci` |

## Разработка

Исходный код находится в `max_platform/`. Корневой `__init__.py` служит точкой входа для Hermes.
Модуль `registration.py` регистрирует платформу, `adapter.py` обрабатывает события и отправляет ответы,
а `api.py` отвечает за запросы к MAX Bot API. Тесты находятся в `tests/`.

Команды тестов, порядок работы с PR и выпуск версий описаны в [CONTRIBUTING.md](CONTRIBUTING.md).
Для ручной проверки используйте [сквозные сценарии](docs/e2e-scenarios.md).
Ошибки можно описать в [баг-репорте](https://github.com/zaharinea/hermes-max-plugin/issues/new?template=bug_report.yml).

## Лицензия

MIT (см. `LICENSE`).
