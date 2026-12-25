# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Migra un sistema Sunshine OS de una Sun a otra (solo base Arch), crea una **Sun personalizada** con los complementos de las Suns, o cambia solo el **aspecto** del sistema.
Cada cambio tiene un plan que se puede leer antes, un punto de restauración, un diario que sobrevive a una interrupción y un deshacer.

> No lo confundas con `sunshine-migrate`, que ejecuta pequeñas correcciones puntuales tras una actualización. `sunshine-migration` cambia la Sun que usas.

Comandos: `status`, `list`, `features`, `plan SUN`, `apply SUN`, `build --features a,b --moons all`, `feature add|remove`, `look SUN|custom|undo`, `verify`, `undo`, `resume`.
Opciones: `--json --yes --dry-run --offline --purge --no-snapshot --no-rollback --refresh --root DIR --keep-look --identity SUN|custom|neutral|keep`.

* Complementos: `nix-management` (Sirius), `immutability` y `steam-console` (Betelgeuse), `tor-bridging` y `pentesting` (Polaris), `developer-tools` (Capella), `builders` (Canopus), `recovery` (Eliz), `portage-layer` (Priorus) y todas las Moons.
* Al dejar Betelgeuse se desactiva primero la protección de solo lectura; al dejar Polaris se apaga primero el modo privado (la red y SSH siguen funcionando). Solo se eliminan paquetes que instaló la migración (o con `--purge`).
* El aspecto también es un complemento: fondos de pantalla solo para entornos de escritorio (no gestores de ventanas), logotipo de fastfetch mediante `sunshine-fastfetch`, `PRETTY_NAME="Sunshine OS x86_64 (Nombre)"`, colores de arranque. La Sun real (`VARIANT_ID`) no cambia. El nombre propio no puede estar vacío, ser `SunshineOS` ni el de una Sun incluida.
* Tus archivos modificados se conservan como `<archivo>.pre-migration`; `look undo` restaura el aspecto anterior.

Estado: versión 0.1.0; publicada en `repo-2026d` desde el 2026-12-25, los sistemas instalados la reciben con `sunshine-update`, la ISO 13.4.8.1.18 no la incluye. 59 pruebas unitarias superadas (4 omitidas: necesitan Pillow, una copia de SunshineOS o uid 0). No consta ninguna ejecución en una máquina virtual. Licencia: GPL-3.0-or-later. Más detalles (en inglés): [README.md](README.md).
