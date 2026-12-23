# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Переходьте між сонцями Sunshine OS (лише на базі Arch), збирайте **власне сонце** з додатків інших сонць або змінюйте лише **вигляд** системи.
Кожна зміна має план, який можна прочитати наперед, точку відновлення, журнал, що переживає переривання, і скасування.

> Не плутайте з `sunshine-migrate`: той виконує дрібні одноразові виправлення після оновлення. `sunshine-migration` змінює саме сонце, яким ви користуєтесь.

Команди: `status`, `list`, `features`, `plan СОНЦЕ`, `apply СОНЦЕ`, `build --features a,b --moons all`, `feature add|remove`, `look СОНЦЕ|custom|undo`, `verify`, `undo`, `resume`.
Параметри: `--json --yes --dry-run --offline --purge --no-snapshot`.

* Додатки: `nix-management` (Sirius), `immutability` і `steam-console` (Betelgeuse), `tor-bridging` і `pentesting` (Polaris), `developer-tools` (Capella), `builders` (Canopus), `recovery` (Eliz), `portage-layer` (Priorus) і всі місяці.
* Залишаючи Betelgeuse, спершу вимикається режим лише для читання; залишаючи Polaris, спершу вимикається приватний режим (мережа та SSH працюють). Пакети видаляються лише ті, що встановила міграція (або з `--purge`).
* Вигляд — теж додаток: шпалери лише для середовищ стільниці (не для віконних менеджерів), логотип fastfetch через `sunshine-fastfetch`, `PRETTY_NAME="Sunshine OS x86_64 (Назва)"`, кольори завантаження. Справжнє сонце (`VARIANT_ID`) не змінюється. Власна назва не може бути порожньою, `SunshineOS` чи назвою вбудованого сонця.
* Ваші змінені файли зберігаються як `<файл>.pre-migration`; `look undo` повертає попередній вигляд.

Ліцензія: GPL-3.0-or-later. Докладніше (англійською): [README.md](README.md).
