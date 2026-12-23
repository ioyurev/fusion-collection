# Инструкции для Fusion Collection

## Контроль качества и команды разработки

Все команды выполняются из корня `fusion-collection`:

- Запуск приложения из исходников (со сплэш-экраном): `.\run.cmd` (или `uv run python -m fusion_collection`)
- Сборка исполняемого дистрибутива PyInstaller: `.\build.cmd`
- Обязательные проверки качества:
  - `uv run ruff check . --fix`
  - `PYTHONUTF8=1 uv run mypy . --pretty`
  - `uv run vulture`
  - `uv run pytest`

## Архитектурные и аппаратные инварианты

1. **Критическое ограничение безопасности ЦАП `ADAM-4021` (`+0.001 В`):**
   При подаче строгого нуля (`0.000 В`) с модуля `ADAM-4021` на управляющий вход силового блока печи ВТА силовая часть переходит в режим короткого замыкания и выбивает вводные автоматы. Поэтому к любому задаваемому напряжению `ADAM-4021` (включая `0.0 В` при сбросе и остановке нагрева) обязательно прибавляется смещение `SAFE_ZERO_OFFSET_V = 0.001` В. Удалять это смещение категорически запрещено.
2. **Проверка конфигурации модулей (`$AA2`) без молчаливой перезаписи:**
   При несоответствии настроек модулей `ADAM-4011`/`4021` требованиям программы приложение обязано сначала предупредить пользователя с показом полной распарсенной конфигурации и предложить применить требуемую конфигурацию (`%AANNTTCCFF`).
3. **Постоянный мониторинг и диагностика обрыва термопар:**
   Опрос модулей и показ живых данных (включая текущие выбранные типы термопар для каждого канала) работают непрерывно с момента подключения к оборудованию, в том числе вне записи измерения. При обрыве термопары (`abs(emf) >= 65.5` мВ) выводится канальное предупреждение без автоматического отключения нагрева (`format_open_tc_warning`), все зависящие от оборванного канала поля в UI (`Термопара 1`, `Температура`, `Скорость dT/dt`, `Термопара 2`, `Сигнал ДТА`) отображают статус `Ошибка`, а в журнал фиксируются только фронты смены состояния (`report_open_tc_transition`).
4. **Потоковая рабочая папка в AppData и формат сохранения `.fus`:**
   Во время активной записи отсчёты потоково сохраняются в рабочую папку `%APPDATA%/fusion-collection/recovery/` (`StagingDirWriter.create`) в распакованной структуре контейнера `.fus` (`manifest.json`, построчно буферизируемый `data.csv` с `os.fsync` каждые 10 с и `target.json`). При штатном завершении (`finalize_locked_file` / `save`) папка упаковывается в `.fus` через `fusion-common` и удаляется только после успешной записи; при старте `MainWindow` очищает пустые/битые папки (`prune_invalid_sessions`) и предлагает восстановить незавершённые записи (`find_pending_sessions`).
5. **Декомпозиция GUI (`main_window_ui.py`, `session_controller.py`, `calibration_dialogs.py`, `ui_helpers.py`):**
   Декларативный каркас меню и приборной панели вынесен в базовый класс `MainWindowUi` (`main_window_ui.py`), управление жизненным циклом записи и восстановлением сессий — в `session_controller.py`, диалоги калибровки — в `calibration_dialogs.py`, общие хелперы локализации, парсинга чисел и темы графиков — в `ui_helpers.py`, а диалог восстановления `prompt_recover_session` — в `dialogs.py`.

## Ловушки среды (`Gotchas`)

- **Восстановление `.venv` при `unadvertised object` на `gitflic.ru`:** сервер `gitflic.ru` может отвергать запрос старого коммита `fusion-common` из `uv.lock`. Не запускайте `uv run --no-sync --directory .` при отсутствующем `.venv` (создаст пустой каталог без пакетов); восстанавливайте окружение через `uv sync --frozen` с одноразовой подменой URL только на время команды (`GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=url.https://github.com/ioyurev/fusion-common.git.insteadOf`, `GIT_CONFIG_VALUE_0=ssh://git@gitflic.ru/i-o-yurev/fusion-common.git`).
- **GUI-тесты PySide6 на Windows (`QT_QPA_PLATFORM=offscreen`):** используйте сессионную фикстуру `qapp` (`tests/conftest.py`) и `deleteLater()` у тестовых окон; для отложенного запуска `AcquisitionLoop` запрещён неотменяемый `QTimer.singleShot` (вызывает `QThread: Destroyed while thread '' is still running` / `0xC0000409` во время teardown) — используйте управляемый `self._startup_timer.stop()` в `closeEvent`.
- **Совместимость `qapp` с `vulture`:** `autouse`-фикстура `qapp` в `tests/conftest.py` должна приниматься параметром хотя бы в GUI-тестах `tests/test_fusion_collection.py`, иначе `vulture` сообщает `unused function 'qapp'`.
- **Тихая перезапись `uv.lock` хуком `mypy`:** локальный хук `uv run mypy .` в `.pre-commit-config.yaml` при наличии незакоммиченных правок в `pyproject.toml` автоматически пересинхронизирует `uv.lock`. При адресных коммитах проверяйте `git status --short` и не индексируйте `uv.lock` без явного согласования.
- **Контрольная сборка перед релизом и исключение `mypy`/`librt`:** `hook-pydantic` в PyInstaller подтягивает `pydantic.mypy` вместе со связкой `mypy`/`librt`/`ast_serialize` из dev-окружения, поэтому в `build.cmd` и `.github/workflows/release.yml` обязательно сохраняйте `--exclude-module mypy --exclude-module librt`. До постановки тегов `v*` выполняйте полную контрольную сборку в изолированную временную папку (`fusion-splash`, `pyinstaller`, `pyi-set_version`, `fusion-docs`, `zip-dist`, `installer`) и дымовой запуск `.exe` с `QT_QPA_PLATFORM=offscreen` и отдельным `APPDATA` (проверяя отсутствие `_internal/mypy`, `_internal/librt` и ошибок в логе).
- **Перехват исключений в Qt-слотах и чистые конструкторы виджетов:** необработанные исключения внутри Qt-слотов не валят `pytest` без перехвата `sys.excepthook` — сохраняйте `autouse`-фикстуру `fail_on_unhandled_qt_exception` в `tests/conftest.py`. В `__init__` не публикуйте `self` во внешние виджеты до создания всех атрибутов и оборачивайте `setRange`/`setValue` в `blockSignals(True)`.
