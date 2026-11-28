# Как внести изменения

Используйте Git, [uv](https://docs.astral.sh/uv/) и Python 3.12 или 3.13 для тестов плагина.
Для интеграционных тестов Hermes Agent нужен Python 3.14.

## Тесты плагина

Клонируйте свой форк и создайте ветку от актуальной `main`. В корне репозитория выполните:

```sh
uv sync --locked --extra dev --python 3.13
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync python -m pytest -q
```

Зависимости берутся из публичного PyPI по версиям и хешам в `uv.lock`.
При изменении зависимостей пересоберите lock-файл командой `uv lock --default-index https://pypi.org/simple`
и добавьте его в тот же PR.

## Тесты с Hermes Agent

Клонируйте [Hermes Agent](https://github.com/NousResearch/hermes-agent) отдельно на стабильном теге
серии `v0.23.*`. В CI тесты идут по всем стабильным тегам этой серии. Из корня плагина выполните:

```sh
HERMES_REPO="$HOME/Develop/github/hermes-agent"
uv sync --project "$HERMES_REPO" --python 3.14 --locked --group dev --no-install-project
HERMES_HOME="$(mktemp -d)" HERMES_REPO="$HERMES_REPO" \
  "$HERMES_REPO/.venv/bin/python" -m pytest -q
HERMES_HOME="$(mktemp -d)" PYTHONPATH="$HERMES_REPO" \
  "$HERMES_REPO/.venv/bin/python" -m hermes_cli.main plugins doctor . --ci
```

Интеграционные тесты загружают плагин через Hermes и подменяют ответы MAX API.
Токен бота и рабочий профиль Hermes для тестов не нужны.

## Pull request

- Опишите, какую проблему решает изменение и как её проверить.
- Добавьте регрессионный тест, если меняете поведение плагина. Изменения проходят через PR в `main`.
- Используйте сообщения коммитов в формате Conventional Commits, например `fix(max): исправить повторную отправку`.

## Выпуск версии

В PR для релиза обновите номер `X.Y.Z` в `plugin.yaml` и `pyproject.toml`, пересоберите `uv.lock`
и добавьте заметку в `CHANGELOG.md`. В CI команда ниже проверяет совпадение версий:

```sh
uv run --no-sync python .github/scripts/release_version.py
```

После слияния GitHub публикует отсутствующий тег `vX.Y.Z` на коммите `main`.
Если эта версия уже опубликована, новый релиз не создаётся.
