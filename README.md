# ScreenHelper

Локальный трекер экранного времени, приложений и сайтов для Linux (Fedora, KDE Plasma, Wayland).
Никакой сети, учётных записей и телеметрии — все данные лежат в `~/.local/share/screenhelper/stats.db`.

## Возможности

- **Сегодня:** экранное/активное время, простой, переключения, топ приложений, график по часам, кольцо категорий, таблица приложений.
- **Неделя:** сумма, среднее за день, самый активный день, график по дням, категории.
- **Сайты:** время по доменам из Firefox (например, `youtube.com`, `github.com`) — через локальное расширение и Native Messaging.
- **Хитмап:** сетка «день недели × час» за 7 / 14 / 30 дней, где видно именно когда ты активен.
- **Таймлайн:** интервалы активного окна за день с заголовками и состояниями.
- **Баланс и устройство:** индекс цифрового баланса (поздний экран, фрагментация, длинные блоки без перерыва, перерывы), разовый снимок CPU / RAM / батареи (UPower) / профиля питания KDE / активного вывода / топ процессов по памяти.
- Игнор-лист приватных приложений, ручные категории, пауза сбора, иконка в трее и CLI.

## Почему это почти не нагружает систему

На KDE Wayland обычные `xdotool`/`xprop` не работают, а `KWin.queryWindowInfo()` — тяжёлый
D-Bus-вызов (0.4–11 с, иногда отменяется KWin), поэтому опрашивать его нельзя.

Вместо этого используется **крошечный KWin-скрипт** (`kwin-script/`): он работает внутри
KWin и сам присылает JSON-событие через `org.screenhelper.Daemon.PushEvent` только когда
меняется активное окно, его заголовок, активность или рабочий стол. Панели, уведомления
и рабочий стол `plasmashell` отделены от обычных приложений (`type="desktop"` → «Рабочий стол»).
Блокировка экрана приходит по сигналу `ScreenSaver.ActiveChanged`, «показ рабочего стола» —
по сигналу KWin `showingDesktopChanged`, а простой без ввода — push-событиями Wayland
`ext_idle_notifier_v1` (`screenhelper/idle.py`, таймаут `idle_timeout` из настроек, учитывает
системные ингибиторы простоя при просмотре видео). Всё работает в главном цикле GLib без потоков
и опросов.
Расширение Firefox посылает домен только при смене вкладки/фокуса (плюс редкий heartbeat раз в 15 с
с дедупликацией) через локальный канал Native Messaging (без сети).

Итог в push-режиме: **опросов KWin нет вообще**, запись в SQLite только при смене окна/состояния
и раз в 15 с (checkpoint, чтобы данные были почти живыми), WAL + `synchronous=NORMAL`,
один D-Bus-коннект, GLib event loop. Замер на этой машине: **~0.01 с CPU на 30 с (0.03% ядра), ~16 МиБ RSS**.
В systemd-юните дополнительно заданы `Nice=10`, `CPUWeight=10`, `IOWeight=10`, `MemoryMax=96M`.
Снимок устройства и метрики баланса считаются **только когда открыта вкладка «Баланс и устройство»** (раз в 30 с).

Если KWin-скрипт не установлен, включается резервный режим с редким опросом.

## Установка (Fedora 45 KDE, Wayland)

```bash
cd ~/Рабочий\ стол/projects/ScreenHelper
bash scripts/setup.sh
```

`setup.sh` за один проход:
- установит KWin-скрипт в `~/.local/share/kwin/scripts/screenhelper` и включит его в `~/.config/kwinrc` (без перезапуска KWin);
- установит и запустит `systemd --user` демон (`screenhelper-daemon.service`);
- создаст пункт **ScreenHelper** в меню приложений KDE (`.desktop` + иконка);
- зарегистрирует Native Messaging host для расширения Firefox.

Повторный запуск `setup.sh` безопасен (демон перезапускается, дубликатов не возникает).

Зависимости уже есть в Fedora из коробки: `python3`, `python3-dbus`, `python3-pyside6`,
`python3-psutil`. Ничего доустанавливать не нужно.

### Включить учёт сайтов в Firefox (один раз)

1. Открой в Firefox `about:debugging#/runtime/this-firefox`.
2. Нажми **«Загрузить временное расширение»** и выбери
   `~/Рабочий стол/projects/ScreenHelper/firefox-extension/manifest.json`.
3. Вкладка **«Сайты»** начнёт заполняться доменами (приватные/incognito-вкладки не учитываются).

Расширение не имеет доступа к содержимому страниц: только `tabs` (URL активной вкладки) и `nativeMessaging`.
Данные идут этим же процессом в локальный D-Bus и никуда не уходят из машины.

## Запуск

- **Из меню KDE:** найди «ScreenHelper» в меню приложений (категория «Утилиты») — без терминала.
- **Из терминала из любого каталога:** `~/Рабочий\ стол/projects/ScreenHelper/scripts/launch.sh`
- **Из каталога проекта:** `python3 -m screenhelper`
- **Трей:** иконка с временем на экране за сегодня; клик сворачивает/открывает окно, в меню — «Пауза» и «Выход».
- **CLI:**
  - `python3 -m screenhelper.cli` — отчёт за сегодня
  - `python3 -m screenhelper.cli --days 7 --sites` — неделя + домены сайтов
  - `python3 -m screenhelper.cli --csv ~/stats.csv` — экспорт всех интервалов (включая домен)
  - `python3 -m screenhelper.cli --prune` — удалить записи старше 180 дней

Проверка демона: `systemctl --user status screenhelper-daemon --no-pager`.

## Как устроено

```
kwin-script/               KWin-скрипт (push событий активного окна)
firefox-extension/         расширение Firefox (active tab → домен)
assets/screenhelper.svg    иконка приложения
screenhelper.desktop       пункт меню KDE
scripts/setup.sh           полная установка
scripts/install_kwin_script.py
scripts/install_firefox_extension.py
scripts/native_host.py     Native Messaging host → D-Bus PushBrowserEvent
scripts/launch.sh          запуск GUI из любого каталога
screenhelper-daemon.service
screenhelper/
  config.py                пути, настройки, .desktop-метаданные, категории
  db.py                    SQLite (WAL), разбиение интервалов по полуночи, агрегация
  sources.py               KWinPushSource / KdeSource / X11Source
  idle.py                  push-монитор простоя Wayland ext_idle_notifier_v1 (ctypes + GLib)
  collector.py             смена интервалов, пауза, домены браузера, обработка сна
  daemon.py                D-Bus-служба org.screenhelper.Daemon
  wellbeing.py             индекс баланса и фрагментации
  device.py                разовый снимок CPU/RAM/UPower/процессов
  ui/main.py               PySide6 GUI + трей + 7 вкладок
  ui/charts.py             QtCharts (без анимаций)
  cli.py                   консольный отчёт и экспорт
```

Таблица `sessions`: `started_at`, `ended_at`, `duration`, `app_id`, `app_name`,
`window_title`, `category`, `state` (`active`/`idle`/`locked`), `activity`, `desktop`, `domain`,
`open` (1 — текущий живой интервал, обновляется на месте через `UPDATE`).
Экранное время = `active + idle`, активное = только `active`. Простой (`idle`) входит в экранное
время по часам и дням, но не засчитывается в статистику приложений, категорий, сайтов и ночной работы.

## Если нет данных

1. `systemctl --user status screenhelper-daemon` — должен быть `active (running)`.
2. `kreadconfig6 --file kwinrc --group Plugins --key screenhelperEnabled` — должно быть `true`.
3. В GUI → «Настройки» показано состояние демона, KWin-скрипта и Firefox host.
4. После ручного перезапуска демона KWin-скрипт перезагружается автоматически и сразу
   присылает текущее окно.

## Что дальше

- Цели и мягкие уведомления, фокус-сессии (Pomodoro), напоминания о перерывах 20-20-20.
- Недельный дайджест, отчёт по KDE Activities (UID уже сохраняется в БД), экспорт/импорт настроек.
- Постоянное расширение Firefox через packaged XPI и поддержка Chromium.
- Энергопотребление по процессам, «экран перед сном».
