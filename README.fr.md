# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Faites passer un système Sunshine OS d'un soleil à un autre (base Arch uniquement), composez un **soleil personnalisé** à partir des modules des soleils, ou changez seulement l'**apparence** du système.
Chaque changement a un plan lisible à l'avance, un point de restauration, un journal qui survit à une interruption et une annulation.

> À ne pas confondre avec `sunshine-migrate`, qui exécute de petites corrections ponctuelles après une mise à jour. `sunshine-migration` change le soleil que vous utilisez.

Commandes : `status`, `list`, `features`, `plan SOLEIL`, `apply SOLEIL`, `build --features a,b --moons all`, `feature add|remove`, `look SOLEIL|custom|undo`, `verify`, `undo`, `resume`.
Options : `--json --yes --dry-run --offline --purge --no-snapshot`.

* Modules : `nix-management` (Sirius), `immutability` et `steam-console` (Betelgeuse), `tor-bridging` et `pentesting` (Polaris), `developer-tools` (Capella), `builders` (Canopus), `recovery` (Eliz), `portage-layer` (Priorus) et toutes les lunes.
* En quittant Betelgeuse, la lecture seule est d'abord désactivée ; en quittant Polaris, le mode privé est d'abord coupé (réseau et SSH continuent de fonctionner). Seuls les paquets installés par la migration sont retirés (ou avec `--purge`).
* L'apparence est aussi un module : fonds d'écran uniquement pour les environnements de bureau (pas les gestionnaires de fenêtres), logo fastfetch via `sunshine-fastfetch`, `PRETTY_NAME="Sunshine OS x86_64 (Nom)"`, couleurs de démarrage. Le vrai soleil (`VARIANT_ID`) ne change pas. Le nom personnalisé ne peut être ni vide, ni `SunshineOS`, ni celui d'un soleil intégré.
* Vos fichiers modifiés sont conservés en `<fichier>.pre-migration` ; `look undo` rétablit l'apparence précédente.

Licence : GPL-3.0-or-later. Détails (en anglais) : [README.md](README.md).
