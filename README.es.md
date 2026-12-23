# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Migra un sistema Sunshine OS de un sol a otro (solo base Arch), crea un **sol personalizado** con los complementos de los soles, o cambia solo el **aspecto** del sistema.
Cada cambio tiene un plan que se puede leer antes, un punto de restauración, un diario que sobrevive a una interrupción y un deshacer.

> No lo confundas con `sunshine-migrate`, que ejecuta pequeñas correcciones puntuales tras una actualización. `sunshine-migration` cambia el sol que usas.

Comandos: `status`, `list`, `features`, `plan SOL`, `apply SOL`, `build --features a,b --moons all`, `feature add|remove`, `look SOL|custom|undo`, `verify`, `undo`, `resume`.
Opciones: `--json --yes --dry-run --offline --purge --no-snapshot`.

* Complementos: `nix-management` (Sirius), `immutability` y `steam-console` (Betelgeuse), `tor-bridging` y `pentesting` (Polaris), `developer-tools` (Capella), `builders` (Canopus), `recovery` (Eliz), `portage-layer` (Priorus) y todas las lunas.
* Al dejar Betelgeuse se desactiva primero la protección de solo lectura; al dejar Polaris se apaga primero el modo privado (la red y SSH siguen funcionando). Solo se eliminan paquetes que instaló la migración (o con `--purge`).
* El aspecto también es un complemento: fondos de pantalla solo para entornos de escritorio (no gestores de ventanas), logotipo de fastfetch mediante `sunshine-fastfetch`, `PRETTY_NAME="Sunshine OS x86_64 (Nombre)"`, colores de arranque. El sol real (`VARIANT_ID`) no cambia. El nombre propio no puede estar vacío, ser `SunshineOS` ni el de un sol incluido.
* Tus archivos modificados se conservan como `<archivo>.pre-migration`; `look undo` restaura el aspecto anterior.

Licencia: GPL-3.0-or-later. Más detalles (en inglés): [README.md](README.md).
