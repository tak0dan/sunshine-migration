# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Переходьте між Сонцями Sunshine OS (лише на базі Arch), збирайте **власне Сонце** з доповнень інших Сонць або змінюйте лише **вигляд** системи.
Кожна зміна має план, який можна прочитати наперед, точку відновлення, журнал, що переживає переривання, і скасування.

> Не плутайте з `sunshine-migrate`: той виконує дрібні одноразові виправлення після оновлення. `sunshine-migration` змінює саме Сонце, яким ви користуєтесь.

Команди: `status`, `list`, `features`, `plan СОНЦЕ`, `apply СОНЦЕ`, `build --features a,b --moons all`, `feature add|remove`, `look СОНЦЕ|custom|undo`, `verify`, `undo`, `resume`.
Параметри: `--json --yes --dry-run --offline --purge --no-snapshot --no-rollback --refresh --root DIR --keep-look --identity SUN|custom|neutral|keep`.

* Доповнення: `nix-management` (Sirius), `immutability` і `steam-console` (Betelgeuse), `tor-bridging` і `pentesting` (Polaris), `developer-tools` (Capella), `builders` (Canopus), `recovery` (Eliz), `portage-layer` (Priorus) і всі місяці (Moons).
* Залишаючи Betelgeuse, спершу вимикається режим лише для читання; залишаючи Polaris, спершу вимикається приватний режим (мережа та SSH працюють). Пакети видаляються лише ті, що встановила міграція (або з `--purge`).
* Вигляд — теж доповнення: шпалери лише для середовищ стільниці (не для віконних менеджерів), логотип fastfetch через `sunshine-fastfetch`, `PRETTY_NAME="Sunshine OS x86_64 (Назва)"`, кольори завантаження. Справжнє Сонце (`VARIANT_ID`) не змінюється. Власна назва не може бути порожньою, `SunshineOS` чи назвою вбудованого Сонця.
* Ваші змінені файли зберігаються як `<файл>.pre-migration`; `look undo` повертає попередній вигляд.

Стан: версія 0.1.0; опубліковано в `repo-2026d` з 2026-12-25, встановлені системи отримують через `sunshine-update`, ISO 13.4.8.1.18 не містить. 59 модульних тестів проходять (4 пропущено: потрібні Pillow, копія SunshineOS або uid 0). Запуску у віртуальній машині не зафіксовано. Ліцензія: GPL-3.0-or-later. Докладніше (англійською): [README.md](README.md).
