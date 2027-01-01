# ScreenHelper

![Platform](https://img.shields.io/badge/platform-Linux-1793D1?logo=linux&logoColor=white)
![KDE Plasma](https://img.shields.io/badge/KDE%20Plasma-6%20%2F%20Wayland-1D99F3?logo=kde&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Qt](https://img.shields.io/badge/PySide6-QtCharts-41CD52?logo=qt&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

**Локальный трекер экранного времени, приложений и сайтов для Linux с почти нулевой фоновой нагрузкой.**
Работает в фоне как push-сервис без постоянного опроса окон и без сети. Все данные хранятся только на вашем компьютере в SQLite (`~/.local/share/screenhelper/stats.db`).

> **English summary:** ScreenHelper is a privacy-first, offline screen-time tracker for Linux (best on **KDE Plasma 6 / Wayland**, fallback for X11). A tiny KWin script pushes window events over D-Bus instead of polling, idle detection uses Wayland's `ext_idle_notifier_v1`, and an optional Firefox extension reports only active-tab domains via Native Messaging. Includes a PySide6/QtCharts GUI with 7 tabs, a tray icon, and a CLI with CSV export. No accounts, no telemetry, no network requests. Licensed under MIT.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/screenshots/today-dark.png">
    <img src="assets/screenshots/today-light.png" alt="Экран ScreenHelper — Сегодня" width="900">
  </picture>
</p>

---

## Содержание

- [Возможности](#возможности)
- [Скриншоты](#скриншоты)
- [Поддерживаемые системы](#поддерживаемые-системы)
- [Быстрая установка](#быстрая-установка)
- [Сайты в Firefox](#сайты-в-firefox)
- [Запуск и использование](#запуск-и-использование)
- [Настройки и приватность](#настройки-и-приватность)
- [Архитектура и нагрузка](#архитектура-и-нагрузка)
- [Частые вопросы](#частые-вопросы)
- [Удаление](#удаление)
- [Разработка и структура](#разработка-и-структура)

## Возможности

- **Сегодня:** экранное и активное время, простой, число переключений, динамика по часам, кольцевая диаграмма категорий, рейтинг приложений с иконками.
- **Неделя:** сумма за 7 дней, среднее за день, самый активный день, столбчатый график по дням и категории.
- **Сайты:** время по доменам из Firefox (`github.com`, `youtube.com` и т. д.) через локальное расширение и Native Messaging — без передачи данных по сети.
- **Хитмап:** сетка «день недели × час» за 7, 14 или 30 дней — видно, в какое время суток вы реально работаете за компьютером.
- **Таймлайн:** хронологическая лента интервалов за день с приложениями, заголовками окон и состояниями.
- **Баланс и устройство:** индекс цифрового баланса (0–100), поздний экран (22:00–06:00), самый длинный фокус-блок, перерывы, переключения в час, а также разовый снимок системы: загрузка CPU, RAM, батарея (UPower), профиль питания, активный монитор и топ процессов по памяти. Снимок считается только при открытой вкладке.
- **Настройки и приватность:** 8 встроенных категорий + свои правила, игнор-лист приложений, отключение записи заголовков окон, порог простоя, пауза сбора.
- **Трей и живой внешний вид:** иконка в системном трее с подсказкой по времени за сегодня, меню быстрой паузы, автоматическое следование светлой/тёмной теме Plasma в реальном времени.
- **CLI:** отчёты за любой период в терминале и экспорт интервалов в CSV.

## Скриншоты

| Сегодня (тёмная тема) | Неделя |
| :---: | :---: |
| ![Сегодня — тёмная тема](assets/screenshots/today-dark.png) | ![Неделя](assets/screenshots/week.png) |
| **Хитмап активности** | **Таймлайн за день** |
| ![Хитмап](assets/screenshots/heatmap.png) | ![Таймлайн](assets/screenshots/timeline.png) |
| **Баланс и устройство** | **Настройки** |
| ![Баланс и устройство](assets/screenshots/balance.png) | ![Настройки](assets/screenshots/settings.png) |

<details>
<summary><b>Ещё скриншоты в тёмной теме</b></summary>

| Неделя (тёмная тема) | Баланс и устройство (тёмная тема) |
| :---: | :---: |
| ![Неделя — тёмная тема](assets/screenshots/week-dark.png) | ![Баланс — тёмная тема](assets/screenshots/balance-dark.png) |

</details>

## Поддерживаемые системы

Основная и лучше всего тестированная среда — **KDE Plasma 6 на Wayland** (разработано и проверено на Fedora 45, Plasma 6.8, Python 3.15). На остальных системах поведение зависит от доступности оконного API:

| Окружение | Статус | Как работает сбор |
| :--- | :---: | :--- |
| **KDE Plasma 6, Wayland** | ✅ Основной режим | Push-события от KWin-скрипта по D-Bus, простой через Wayland `ext_idle_notifier_v1` (учитывает блокировки простоя видеоплееров/презентаций), блокировка экрана по сигналу `ScreenSaver.ActiveChanged`. Опроса KWin нет. |
| **KDE Plasma 5 / 6, X11** | ✅ Работает | С установленным скриптом — события KWin; без него или при его отказе — редкий резервный опрос через KWin D-Bus, простой через `ext_idle_notifier_v1` (на Wayland) или пороги сессии. |
| **Другие DE / WM на X11** (Xfce, Cinnamon, MATE, i3 и др.) | ⚠️ Резервный режим | Опрос `_NET_ACTIVE_WINDOW` через `xprop` раз в `interval` секунд (по умолчанию 2 с). Простой и блокировка берутся из `org.freedesktop.ScreenSaver` (`GetSessionIdleTime`) — нужен запущенный скринсейвер, реализующий этот интерфейс (например, XScreenSaver). |
| **Wayland вне KDE** (GNOME, Sway, Hyprland и др.) | ❌ Не поддерживается | Нет ни KWin, ни общедоступного протокола для чтения активного окна других приложений. Демон запишет в журнал `Источник активного окна недоступен`. Само GUI и просмотр уже собранных данных открываются. |
| **Windows / macOS** | ❌ Не поддерживается | Приложение использует D-Bus, KWin и протоколы Wayland. |

**Прочие требования:**
- **systemd** (user-сервис для фонового демона — стандарт в Fedora, Ubuntu, Debian, Arch и openSUSE). Без systemd демон можно запускать вручную или добавить в автозапуск DE.
- **Firefox 115+** — только если нужна вкладка «Сайты». Без расширения приложение полностью работает для окон и приложений. Chromium/Chrome/Brave пока не поддерживаются.
- Зависимости Python:
  - **демону** нужны только системные `dbus-python` и `GLib` через PyGObject — ни PySide6, ни psutil ему не требуются;
  - **GUI** дополнительно требует `PySide6` с модулем `QtCharts`, `psutil` и `dbus-python`.

## Быстрая установка

### Шаг 1. Установите зависимости

Выберите свой дистрибутив:

<details open>
<summary><b>Fedora 40+ (проверено на Fedora 45) — всё из штатных пакетов</b></summary>

```bash
sudo dnf install git python3-pyside6 python3-dbus python3-psutil python3-gobject-base
# утилита xprop нужна только для резервного режима на X11 (обычно уже установлена):
sudo dnf install xprop
```

Пакет `python3-pyside6` в Fedora уже включает `QtCharts`, а `python3-gobject-base` даёт `GLib` без лишних GUI-зависимостей.
</details>

<details>
<summary><b>Arch Linux</b></summary>

```bash
sudo pacman -S --needed git pyside6 python-dbus python-psutil python-gobject
# для резервного режима на X11:
sudo pacman -S --needed xorg-xprop
```
</details>

<details>
<summary><b>Debian / Ubuntu и другие дистрибутивы (PySide6 через venv)</b></summary>

В некоторых версиях Debian/Ubuntu штатный пакет PySide6 не включает `QtCharts` или его нет в стабильном выпуске. Надёжный универсальный способ — поставить `dbus` и `GLib` из системных пакетов, а PySide6 и psutil — в виртуальное окружение с доступом к системным пакетам (`--system-site-packages`), чтобы не компилировать `dbus-python` вручную:

```bash
# Debian / Ubuntu:
sudo apt install git python3-dbus python3-gi python3-venv
# для X11-режима (xprop): sudo apt install x11-utils
# для openSUSE вместо apt используйте: sudo zypper install git python3-dbus-python python3-gobject

python3 -m venv --system-site-packages ~/.local/share/screenhelper-venv
~/.local/share/screenhelper-venv/bin/pip install PySide6 psutil
```

`scripts/launch.sh` автоматически находит `~/.local/share/screenhelper-venv` и запускает через него GUI — как из меню приложений, так и из терминала. Демон продолжает работать под системным Python (PySide6 ему не нужен). При желании путь к другому интерпретатору можно указать переменной окружения `SCREENHELPER_PYTHON`.

Если в вашем дистрибутиве есть готовые пакеты с `QtCharts` (например, в новых выпусках Debian/Ubuntu ищите `python3-pyside6` и `python3-pyside6.qtcharts` или `python3-psutil`), можно установить их через пакетный менеджер и пропустить создание venv.
</details>

### Шаг 2. Скачайте проект и запустите установщик

Через `git` (замените `YOUR_USERNAME` на имя владельца репозитория):

```bash
git clone https://github.com/YOUR_USERNAME/ScreenHelper.git
cd ScreenHelper
bash scripts/setup.sh
```

Или без `git`: на странице репозитория нажмите **Code → Download ZIP**, распакуйте архив и выполните `bash scripts/setup.sh` в распакованной папке.

`setup.sh` выполняет все действия автоматически и безопасен при повторном запуске:
1. Копирует и загружает KWin-скрипт в `~/.local/share/kwin/scripts/screenhelper` и включает его в `~/.config/kwinrc` **без перезапуска сессии и KWin**. Если сейчас запущен не KDE — пропускает активацию скрипта, не прерывая установку.
2. Создаёт симлинк `~/.local/share/screenhelper-app` на папку проекта (путь без пробелов и кириллицы — надёжно для systemd и Native Messaging).
3. Устанавливает, включает в автозагрузку и запускает systemd user-сервис `screenhelper-daemon.service`.
4. Создаёт ярлык **ScreenHelper** в меню приложений и копирует иконку в `hicolor`.
5. Регистрирует Native Messaging host в `~/.mozilla/native-messaging-hosts/screenhelper.json` для Firefox.
6. Создаёт запись автозапуска `~/.config/autostart/screenhelper.desktop`. При входе в систему GUI запустится в трее — без всплывающего окна. Режим переключается галочкой **«Запускать при входе в систему (в трей)»** на вкладке **Настройки** (или команда `python3 scripts/install_autostart.py --disable`).

> **Важно:** не удаляйте и не перемещайте папку проекта после установки — на неё указывают симлинк `~/.local/share/screenhelper-app` и KWin-скрипт. Если вы всё-таки переместили папку, просто один раз выполните `bash scripts/setup.sh` из нового расположения — пути обновятся.

### Установка зависимостей через pip (альтернатива пакетному менеджеру)

Если в вашем дистрибутиве нет нужных пакетов или вы хотите изолировать зависимости, проект содержит `requirements.txt` и `pyproject.toml`:

```bash
python3 -m venv --system-site-packages ~/.local/share/screenhelper-venv
~/.local/share/screenhelper-venv/bin/pip install -r requirements.txt
```

Затем укажите путь к этому интерпретатору переменной `SCREENHELPER_PYTHON` перед запуском `setup.sh`:
```bash
SCREENHELPER_PYTHON=~/.local/share/screenhelper-venv/bin/python3 bash scripts/setup.sh
```

`scripts/launch.sh` автоматически найдёт `~/.local/share/screenhelper-venv/bin/python3` и запустит через него GUI — как из меню приложений, так и из терминала.

### Шаг 3. (Необязательно) Включите учёт сайтов

См. следующий раздел [Сайты в Firefox](#сайты-в-firefox). Без расширения учёт приложений, окон, простоя и блокировок уже полностью работает.

## Сайты в Firefox

Расширение пока не опубликовано в магазине дополнений и подписано только локальным ID (`screenhelper@local`), поэтому в стандартном Firefox оно загружается как **временное**:

1. Выполните `bash scripts/setup.sh` (если ещё не делали) — он создаст манифест Native Messaging host.
2. Откройте в Firefox страницу **`about:debugging#/runtime/this-firefox`**.
3. Нажмите **«Загрузить временное расширение…»** (*Load Temporary Add-on…*).
4. Скопируйте в терминале полный путь к манифесту расширения:
   ```bash
   readlink -f ~/.local/share/screenhelper-app/firefox-extension/manifest.json
   ```
5. В диалоге выбора файла в Firefox нажмите `Ctrl+L` (строка адреса), вставьте скопированный полный путь вида `/home/ваш_ник/.local/share/screenhelper-app/firefox-extension/manifest.json` и нажмите Enter.
6. Вкладка **«Сайты»** в ScreenHelper начнёт заполняться в течение нескольких секунд работы в браузере.

**Особенности учёта сайтов:**
- **Только домены, без содержимого:** расширение видит URL активной вкладки, но имеет доступ только к разрешениям `tabs` и `nativeMessaging` — оно не читает текст страниц, формы, пароли или cookies. Из URL извлекается только доменное имя в нижнем регистре без префикса `www.` (например, `github.com` или `music.youtube.com` — поддомены, отличные от `www.`, учитываются отдельно).
- **Только реальный просмотр:** домен привязывается к интервалу, только когда окно Firefox находится в фокусе. Учитываются только страницы `http://` и `https://` (`about:blank`, `file://` и внутренние страницы браузера домена не дают).
- **Приватные окна не учитываются:** вкладки в режиме инкогнито игнорируются расширением явно.
- **Экономная отправка:** события отправляются при смене вкладки, URL или фокуса окна, плюс heartbeat раз в 15 секунд с дедупликацией (не чаще одного повтора в 20 секунд, если ничего не менялось). Общение с демоном идёт локально: `stdin/stdout` процесса `scripts/native_host.py` → D-Bus. Если расширение перестало присылать данные, домен «отвязывается» от сессии через 90 секунд.
- **Перезапуск Firefox:** временное расширение в Firefox автоматически отключается после перезапуска браузера. Чтобы продолжить учёт сайтов, повторите шаги 2–4 выше (нажмите «Загрузить временное расширение…» и снова выберите `manifest.json` — данные и native host сохраняются). Собранная ранее статистика никуда не исчезает.

## Запуск и использование

**Фоновый демон работает самостоятельно** — он стартует при входе в графическую сессию и собирает статистику, даже когда окно GUI закрыто. Окно нужно только для просмотра данных и настроек.

- **Из меню приложений:** раздел «Утилиты» → **ScreenHelper** (или команда `gtk-launch screenhelper`).
- **Из терминала (из любой папки):**
  ```bash
  bash ~/.local/share/screenhelper-app/scripts/launch.sh
  ```
- **Системный трей:** иконка в системном трее с подсказкой по времени на экране за сегодня; клик сворачивает/открывает окно, в меню — «Пауза» и «Выход». Закрытие окна крестиком при работающем трее сворачивает его в трей, а сбор продолжается в демоне.

При входе в графическую сессию (или после перезапуска KDE) приложение запускается автоматически в трее: запись автозапуска уже создана. Окно открывается по клику на иконку в трее или по ярлыку из меню приложений; повторный запуск (например, клик по ярлыку в меню) не создаёт вторую копию — он активирует уже запущенное окно.

### Командная строка (CLI)

CLI читает ту же базу SQLite и поддерживает игнор-лист:

```bash
cd ~/.local/share/screenhelper-app

python3 -m screenhelper.cli                     # отчёт за сегодня
python3 -m screenhelper.cli --days 7            # последние 7 дней (включая сегодня)
python3 -m screenhelper.cli --days 7 --sites    # + топ доменов сайтов
python3 -m screenhelper.cli --csv ~/stats.csv   # экспорт всех интервалов в CSV (UTF-8)
python3 -m screenhelper.cli --prune             # удалить из БД записи старше 180 дней
```

При экспорте CSV текстовые значения, начинающиеся с `=`, `+`, `-`, `@`, табуляции или перевода строки (в том числе после ведущих пробелов), экранируются ведущим апострофом, чтобы табличные редакторы не восприняли их как формулы.

Проверка состояния демона:

```bash
systemctl --user status screenhelper-daemon
journalctl --user -u screenhelper-daemon -b --no-pager
```

## Настройки и приватность

Настройки меняются в GUI на вкладке **«Настройки»** (демон подхватывает их автоматически в течение нескольких секунд, перезапуск не нужен) или напрямую в файле `~/.config/screenhelper/config.json`.

| Ключ в `config.json` | Поле в GUI | По умолчанию | Описание |
| :--- | :--- | :---: | :--- |
| `interval` | Интервал резервного опроса, с | `2.0` | От `0.5` до `30` с. Используется только в резервном режиме опроса (в push-режиме KWin окна не опрашиваются вовсе). |
| `idle_timeout` | Порог простоя (без ввода), с | `120` | От `10` до `3600` с без ввода с клавиатуры/мыши до перехода в `idle`. На Wayland учитывает системные ингибиторы простоя (видео, презентации). |
| `capture_titles` | Сохранять заголовки окон в таймлайне | `true` | Если выключить — заголовки окон (названия документов, вкладок, писем) не сохраняются в БД, записываются только приложения и время. |
| `ignored_apps` | Игнорируемые приложения | `[]` | Массив подстрок (без учёта регистра), сравнивается с `app_id` и названием приложения. Совпадающие приложения не записываются в БД. |
| `category_overrides` | Категории вручную | `{}` | Словарь `{"ключ": "Категория"}`. В GUI каждая строка пишется как `ключ=Категория`, например `myide=Разработка`. Допустимы только: `Работа`, `Разработка`, `Браузер`, `Общение`, `Медиа`, `Игры`, `Система`, `Прочее`. |
| `daily_goal_hours` | Дневная цель, ч | `8.0` | От `0.5` до `24` ч. Сохраняется в конфиг; отображение прогресса цели на дашборде и уведомления запланированы в развитии. |

Тонкости поведения настроек:
- **Игнор-лист** (`ignored_apps`) применяется при сборе: совпадающие приложения не записываются в локальную БД. Если приложение добавили в игнор-лист, пока оно открыто, его живой интервал удаляется при следующем обновлении настроек демоном. Ранее собранные записи не удаляются автоматически, но скрываются при чтении из всех вкладок, графиков и CLI. Если убрать приложение из игнор-листа, новые интервалы снова начнут записываться. Например, чтобы не считать время на фоне рабочего стола, добавьте `__desktop__`.
- **Ручные категории** применяются при разрешении метаданных окна — то есть к **новым** записям (уже записанные интервалы сохраняют свою категорию). При совпадении нескольких правил побеждает первое вхождение по подстроке (без учёта регистра) в полях `app_id`, имени приложения, `WM_CLASS` и `.desktop`-файла.
- **Галочка «Запускать при входе в систему (в трей)»** на вкладке **Настройки** управляет записью автозапуска `~/.config/autostart/screenhelper.desktop`. В отличие от остальных настроек, она не хранится в `config.json`.

### Как считаются состояния

| Состояние | Когда ставится | Входит в «Экранное время» | Входит в «Активное время» и статистику приложений |
| :--- | :--- | :---: | :---: |
| `active` | Обычная работа, ввод в пределах `idle_timeout`, экран не заблокирован | ✅ | ✅ |
| `idle` | Нет ввода дольше `idle_timeout`, экран не заблокирован | ✅ (и в графики по часам/дням/хитмап) | ❌ (не накручивает приложения, категории, сайты и ночной экран) |
| `locked` | Экран заблокирован (`ScreenSaver.ActiveChanged`) | ❌ | ❌ (учитывается отдельно) |

Отдельно учитываются **«Рабочий стол»** (`__desktop__` — фон рабочего стола или режим «Показать рабочий стол», категория «Система») и специальная защита от сна ноутбука: если между тиками цикла прошло больше 60 секунд, демон считает, что система спала, и не приписывает это время последнему окну.

### Приватность

- **Ноль сети:** в коде нет сетевых клиентов, аналитики, аккаунтов и внешних серверов. Единственный внешний канал обмена — локальная шина D-Bus и локальный `stdin/stdout` между Firefox и `native_host.py`.
- **Всё на диске в двух местах:**
  - база данных: `~/.local/share/screenhelper/stats.db` (SQLite в режиме WAL; состояние паузы хранится в ней в таблице `kv`);
  - конфигурация: `~/.config/screenhelper/config.json`.
- **Никаких кейлоггеров:** отслеживается только факт простоя из протокола Wayland / ScreenSaver, сами нажатия клавиш нигде не читаются и не сохраняются.
- Каталог данных имеет права `0700`, а файлы `stats.db`, `-wal` и `-shm` — `0600`; права исправляются в том числе у уже существующих файлов. База данных принадлежит вашему пользователю — любой другой локальный пользователь без доступа к вашей домашней папке её не прочитает. Регулярное резервное копирование достаточно делать для файла `stats.db`.

## Архитектура и нагрузка

На Wayland нельзя «просто опрашивать активное окно» раз в секунду: D-Bus-вызов `KWin.queryWindowInfo()` в KWin 6 тяжёлый и при частом вызове может зависать. ScreenHelper построен по **событийной (push) модели**:

```text
┌───────────────────────────────┐   PushEvent (JSON)    ┌──────────────────────┐
│ KWin script (внутри KWin)     │ ────────────────────► │                      │
│ windowActivated / caption…    │   только по событию   │                      │
└───────────────────────────────┘                       │                      │
┌───────────────────────────────┐   idled / resumed     │  screenhelper.daemon │
│ Wayland ext_idle_notifier_v1  │ ────────────────────► │  (GLib main loop,    │
│ (ctypes, без потоков)         │                       │   один поток D-Bus,  │
└───────────────────────────────┘                       │   без опросов KWin)  │
┌───────────────────────────────┐   PushBrowserEvent    │                      │
│ Firefox extension             │ ─► native_host.py ──► │                      │
└───────────────────────────────┘   (Native Messaging)  └──────────┬───────────┘
                                                                   │ INSERT при смене
┌───────────────────────────────┐                                  │ + UPDATE живой
│ D-Bus сигналы (без опросов):  │                                  │ строки раз в 15 с
│ ScreenSaver, KWin             │ ─────────────────────────────────┤
│ (locked / showingDesktop)     │                                  ▼
└───────────────────────────────┘                        SQLite (WAL, NORMAL)
                                                                   ▲
                                                          только чтение
                                                                   │
┌───────────────────────────────┐                        ┌─────────┴──────────┐
│ systemd user unit             │                        │ GUI (PySide6) / CLI│
│ Nice=10, MemoryMax=96M        │                        │ (обновление раз    │
└───────────────────────────────┘                        │  в 30 с, не в фоне)│
                                                         └────────────────────┘
```

Что делает его лёгким:
- **Push вместо polling:** скрипт внутри KWin сам присылает JSON через `org.screenhelper.Daemon.PushEvent` при смене активного окна, заголовка активного окна, виртуального рабочего стола или KDE Activity (debounce 80 мс внутри KWin). Панели, уведомления и подсказки отфильтровываются; окно рабочего стола `plasmashell` преобразуется в «Рабочий стол».
- **Простой без потоков и опросов:** `WaylandIdleMonitor` общается с композитором через `libwayland-client.so.0` прямо из главного цикла GLib (`GLib.io_add_watch`), вызывая `get_idle_notification` — поэтому видеоплееры и презентации с ингибитором простоя не дают ложный `idle`.
- **Минимум записей в SQLite:**
  - один текущий интервал — это **одна строка** с `open=1`, которая обновляется через `UPDATE` раз в 15 секунд, а не новые строки каждую секунду;
  - изменение заголовка (например, название песни в плеере) обновляет текущую строку, не дробя интервал;
  - мерцания фокуса `A → B → A` короче 1 секунды (Alt+Tab, всплывающее меню) склеиваются в исходный интервал;
  - интервалы автоматически разрезаются по локальной полуночи, а длительные интервалы при чтении раскладываются по правильным часам;
  - SQLite работает в `WAL` с `synchronous=NORMAL`, конфиг читается с диска только при изменении его `mtime`.
- **Страховки:** если KWin-скрипт разгрузился (например, после перезапуска KWin), демон обнаруживает это при проверке раз в 5 минут и сам перезагружает скрипт через `org.kde.kwin.Scripting`. При корректной остановке (`SIGTERM`/`SIGINT` обрабатываются в цикле GLib) открытый интервал закрывается за миллисекунды, а `close_stale_open()` при следующем старте закрывает зависшие строки после аварийного выключения питания.
- **Лимиты systemd:** в юните заданы `Nice=10`, `CPUWeight=10`, `IOWeight=10` и `MemoryMax=96M` — демон не мешает даже под полной нагрузкой CPU.

Замеры на живой сессии Fedora 45 (Plasma 6.8, Wayland):
- **Демон:** ~0.01–0.03 с процессорного времени за 30 секунд (**~0.03% одного ядра**), потребление памяти ~18–20 МиБ RSS, **0 новых строк** в БД за полминуты неизменного окна (только фоновые `UPDATE` одной живой строки раз в 15 с).
- **GUI в простое:** ~0.00 с CPU за 15 секунд и менее 2 пробуждений в секунду (таймер обновления открытой вкладки — раз в 30 с).

## Частые вопросы

**Демон работает, но данные не появляются / на вкладке «Настройки» стоит `—` у KWin-скрипта.**
Проверьте по порядку:
1. Статус сервиса:
   ```bash
   systemctl --user status screenhelper-daemon
   ```
2. Включён ли скрипт в `kwinrc`:
   ```bash
   kreadconfig6 --file kwinrc --group Plugins --key screenhelperEnabled
   ```
   Должно вернуть `true`.
3. Загружен ли скрипт в текущий сеанс KWin (можно перезагрузить принудительно без перезапуска сессии):
   ```bash
   python3 ~/.local/share/screenhelper-app/scripts/install_kwin_script.py
   ```
4. Журнал демона (там видно выбранный источник — `KWinPushSource (push, без опросов)` или резервный):
   ```bash
   journalctl --user -u screenhelper-daemon -b --no-pager
   ```

**На вкладке «Сайты» пусто.**
- Вкладка работает только с Firefox 115+. Расширение не запущено или слетело после перезапуска Firefox? Откройте `about:debugging#/runtime/this-firefox` и загрузите `manifest.json` снова (см. [Сайты в Firefox](#сайты-в-firefox)).
- Проверьте, что native host манифест существует и указывает на исполняемый файл:
  ```bash
  cat ~/.mozilla/native-messaging-hosts/screenhelper.json
  ls -l ~/.local/share/screenhelper-app/scripts/native_host.py
  ```
  В поле `"path"` должен быть путь через `~/.local/share/screenhelper-app/scripts/native_host.py`, а у самого скрипта — бит исполнения (`-rwxr-xr-x`). Если скрипт потерял права — выполните `chmod +x ~/.local/share/screenhelper-app/scripts/native_host.py` или просто перезапустите `python3 ~/.local/share/screenhelper-app/scripts/install_firefox_extension.py`.
- Учитываются только вкладки `http(s)://` в сфокусированном окне Firefox вне режима инкогнито. Если расширение не может подключиться к native host, в консоли расширения (`about:debugging` → **Inspect** у ScreenHelper → вкладка Console) Firefox напишет причину (`Native host has exited`, `File not found` и т. п.).

**Мне не нужен «Рабочий стол» или какие-то утилиты в статистике.**
Добавьте их в «Настройки → Игнорируемые приложения» через запятую (например, `__desktop__, plasmashell`). Новые интервалы этих приложений не будут записываться в БД, а уже собранные сразу исчезнут из всех графиков и таблиц.

**Хочу учитывать другой браузер (LibreWolf / Zen / Chromium).**
- Для форков Firefox расширение использует ID `screenhelper@local` — большинство форков, читающих `~/.mozilla/native-messaging-hosts`, подхватят его без правок. Если форк хранит native-messaging-манифесты в своём каталоге (например, `~/.librewolf/native-messaging-hosts/`), скопируйте туда `screenhelper.json`. Поддержка зависит от политики конкретной сборки браузера.
- Для Chromium/Chrome сейчас поддержки нет (понадобится вариант манифеста в `~/.config/google-chrome/NativeMessagingHosts/` с `allowed_origins` и адаптация `background.js` под `chrome.*`). Это в планах.

**Как перенести статистику на другой компьютер или сделать бэкап?**
Скопируйте файл `~/.local/share/screenhelper/stats.db` (при остановленном демоне — `systemctl --user stop screenhelper-daemon`, либо вместе с файлами `-wal` и `-shm`). Конфиг — в `~/.config/screenhelper/config.json`. Для табличного анализа проще всего выгрузить CSV: `python3 -m screenhelper.cli --csv stats.csv`.

## Удаление

Остановить сервис и убрать интеграцию с системой (данные при этом сохранятся):

```bash
systemctl --user disable --now screenhelper-daemon.service

rm -f ~/.config/systemd/user/screenhelper-daemon.service
rm -f ~/.local/share/applications/screenhelper.desktop
rm -f ~/.config/autostart/screenhelper.desktop
rm -f ~/.local/share/icons/hicolor/scalable/apps/screenhelper.svg
rm -f ~/.mozilla/native-messaging-hosts/screenhelper.json
rm -f ~/.local/share/screenhelper-app

# выключить KWin-скрипт и удалить его из сеанса KWin
kwriteconfig6 --file kwinrc --group Plugins --key screenhelperEnabled false
python3 - <<'PY'
import dbus
from dbus.mainloop.glib import DBusGMainLoop
DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
if bus.name_has_owner("org.kde.KWin"):
    sc = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
    if sc.isScriptLoaded("screenhelper"):
        sc.unloadScript("screenhelper")
PY
rm -rf ~/.local/share/kwin/scripts/screenhelper

# перечитать кэш ярлыков
update-desktop-database ~/.local/share/applications 2>/dev/null || true
systemctl --user daemon-reload
```

Также удалите временное расширение в Firefox на странице `about:debugging#/runtime/this-firefox` (кнопка **Remove / Удалить**) и саму папку с клоном проекта.

Если нужно **безвозвратно стереть всю накопленную статистику и настройки**, дополнительно выполните (действие необратимо!):

```bash
rm -f ~/.local/share/screenhelper/stats.db*
rm -rf ~/.config/screenhelper
# если создавали виртуальное окружение для PySide6:
rm -rf ~/.local/share/screenhelper-venv
```

## Разработка и структура

Стек: **Python 3.10+**, **PySide6 (QtWidgets + QtCharts)**, **SQLite (stdlib `sqlite3`, WAL)**, **dbus-python**, **PyGObject (`GLib` / `GLibUnix`)**, **ctypes** (`libwayland-client.so.0`) — без тяжёлых фреймворков и сторонних сервисов.

```text
.
├── assets/
│   ├── screenhelper.svg             иконка приложения
│   └── screenshots/                 скриншоты для README
├── firefox-extension/
│   ├── manifest.json                MV2, только permissions: tabs, nativeMessaging
│   └── background.js                активный домен → native host (дедуп, heartbeat 15 с)
├── kwin-script/
│   ├── metadata.json                пакет KWin/Script
│   └── contents/code/main.js        push-события окон через callDBus, debounce 80 мс
├── scripts/
│   ├── setup.sh                     полная установка пользователя (без root, кроме зависимостей)
│   ├── install_kwin_script.py       установка и загрузка KWin-скрипта без перезапуска KWin
│   ├── install_firefox_extension.py регистрация Native Messaging host
│   ├── install_autostart.py    включение/отключение автозапуска (в трей)
│   ├── native_host.py               мост Firefox Native Messaging ↔ D-Bus
│   └── launch.sh                    запуск GUI из любого каталога (с поддержкой venv)
├── screenhelper/
│   ├── __main__.py                  вход `python3 -m screenhelper` (GUI)
│   ├── daemon.py                    `python3 -m screenhelper.daemon`, служба org.screenhelper.Daemon
│   ├── collector.py                 интервалы, склейка мерцаний, живые строки, домены, сон
│   ├── sources.py                   KWinPushSource / KdeSource / X11Source / NullSource
│   ├── idle.py                      Wayland ext_idle_notifier_v1 через ctypes + GLib
│   ├── db.py                        схема SQLite, миграции, агрегации summarize
│   ├── autostart.py                запись XDG Autostart (запуск GUI в трее при входе)
│   ├── config.py                    настройки, категории, разрешение .desktop-метаданных
│   ├── wellbeing.py                 индекс баланса и фокус-метрики
│   ├── device.py                    снимок CPU/RAM/UPower/процессов (psutil + D-Bus)
│   ├── format.py                    форматирование длительностей и дат
│   ├── cli.py                       консольные отчёты, CSV и очистка старых записей
│   └── ui/
│       ├── main.py                  7 вкладок, темы Plasma, трей, настройки
│       └── charts.py                QtCharts без анимаций, под тему
├── screenhelper-daemon.service      шаблон systemd user-юнита
├── screenhelper.desktop             шаблон ярлыка меню приложений
└── LICENSE                          MIT
```

**Схема таблицы `sessions` в SQLite:**
`id`, `started_at` (unix ts, float), `ended_at`, `duration` (сек), `app_id`, `app_name`, `window_title`, `category`, `state` (`active` / `idle` / `locked`), `activity` (KDE Activity), `desktop` (имя рабочего стола), `domain`, `open` (`1` — текущий живой интервал, обновляется через `UPDATE`).
Дополнительно есть таблица `kv` (флаг паузы сбора). Все интервалы при записи и чтении разбиваются по границам локального дня/часа, поэтому переходы через полночь не смещают статистику.

**Полезно при разработке:**
- Демон имеет встроенный режим самозавершения для тестов (не конфликтует с основным, если остановить сервис):
  ```bash
  systemctl --user stop screenhelper-daemon
  python3 -m screenhelper.daemon --duration 10 --verbose
  systemctl --user start screenhelper-daemon
  ```
- Можно проверить сбор без единого окна GUI вообще — демон работает на голом `dbus-python` + `GLib`.
- Если дорабатываете GUI, учитывайте, что исключения внутри слотов Qt по умолчанию только печатаются в stderr — для тестов перехватывайте `sys.excepthook`.

### Идеи для дальнейшего развития (roadmap)

- Отображение дневной цели на дашборде и мягкие уведомления (цель превышена, давно пора сделать перерыв, напоминание 20-20-20).
- Подписанная постоянная версия расширения Firefox (XPI) — чтобы не перезагружать временное расширение после перезапуска браузера.
- Поддержка Chromium-семейства (Chrome, Chromium, Brave, Vivaldi) через Native Messaging и отдельную вкладку/источники браузеров.
- Поддержка Wayland вне KDE (например, через протоколы `ext_foreign_toplevel_list_v1` / `wlr-foreign-toplevel-management` там, где композитор их предоставляет).
- Экспорт/импорт настроек и периодический недельный дайджест.

## Лицензия

Проект распространяется под лицензией **MIT** — см. файл [LICENSE](LICENSE).
