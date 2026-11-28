# Changelog

## 1.1.0 — 2026-11-29

- Длинные блоки кода сохраняют весь текст, язык и разметку при разбиении на сообщения.
- Ответы в MAX могут цитировать исходное сообщение с учётом `reply_to_mode`. Hermes получает текст входящей цитаты.
- Штатный стриминг Hermes обновляет одно сообщение. Продолжение длинного ответа отправляется после генерации.

## 1.0.3 — 2026-11-28

- Тег релиза берётся из версии плагина. CI проверяет совпадение версий в манифесте, Python-метаданных и `uv.lock`.
- Зависимости для разработки зафиксированы из публичного PyPI.
- Добавлены инструкции по установке, обновлению, тестированию и оформлению баг-репортов.
- CI проверяет все стабильные теги Hermes Agent серии `v0.23.*`.

## 1.0.2 — 2026-11-28

- Поддержка Hermes Agent 0.23.5. Кнопки подтверждения, уточнения и выбора модели учитывают права Hermes.
- Первая команда `/whoami` отвечает сразу после запуска системы. Ограничение действует на повторные запросы.
- CI проверяет загрузку и работу плагина с Hermes Agent 0.23.0 и 0.23.5.
- Python-код собран в пакете `max_platform/`. Отправка и редактирование используют общий механизм разбиения и отправки сообщений.
- Код без указания языка отображается с корректной HTML-разметкой. Cron-отправка применяет тот же лимит вложений, что и шлюз.
- Ответы с одним вложением не показывают локальный путь к файлу. После частичной доставки плагин не отправляет полученные фрагменты повторно.

## 1.0.1 — 2026-11-15

- «Сделать глобальной» в пикере передаёт провайдера (`/model --global --provider <slug> <model>`): раньше
  выбор модели из строки другого провайдера отклонялся с «not found in this provider's model listing»,
  потому что команда проверялась по текущему провайдеру сессии.

## 1.0.0 — 2026-11-15

- Long polling (`GET /updates`) with a persisted marker and per-update dedup journal.
- Outbound text with MAX HTML rendering and source-level 4000-character splitting.
- Inbound/outbound media: images, video, audio and documents via `POST /uploads`.
- Group chats with mention gating and chat+sender allowlists.
- Inline-keyboard exec approvals, clarify prompts and choice pickers via `POST /answers`.
- Typing indicators, reconnect backoff/watchdog and partial-send continuation.
- Standalone sender for cron / `hermes send`.
