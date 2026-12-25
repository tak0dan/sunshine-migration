# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Faites passer un système Sunshine OS d'une Sun à une autre (base Arch uniquement), composez une **Sun personnalisée** à partir des extensions des Suns, ou changez seulement l'**apparence** du système.
Chaque changement a un plan lisible à l'avance, un point de restauration, un journal qui survit à une interruption et une annulation.

> À ne pas confondre avec `sunshine-migrate`, qui exécute de petites corrections ponctuelles après une mise à jour. `sunshine-migration` change la Sun que vous utilisez.

Commandes : `status`, `list`, `features`, `plan SUN`, `apply SUN`, `build --features a,b --moons all`, `feature add|remove`, `look SUN|custom|undo`, `verify`, `undo`, `resume`.
Options : `--json --yes --dry-run --offline --purge --no-snapshot --no-rollback --refresh --root DIR --keep-look --identity SUN|custom|neutral|keep`.

* Extensions : `nix-management` (Sirius), `immutability` et `steam-console` (Betelgeuse), `tor-bridging` et `pentesting` (Polaris), `developer-tools` (Capella), `builders` (Canopus), `recovery` (Eliz), `portage-layer` (Priorus) et toutes les Moons.
* En quittant Betelgeuse, la lecture seule est d'abord désactivée ; en quittant Polaris, le mode privé est d'abord coupé (réseau et SSH continuent de fonctionner). Seuls les paquets installés par la migration sont retirés (ou avec `--purge`).
* L'apparence est aussi une extension : fonds d'écran uniquement pour les environnements de bureau (pas les gestionnaires de fenêtres), logo fastfetch via `sunshine-fastfetch`, `PRETTY_NAME="Sunshine OS x86_64 (Nom)"`, couleurs de démarrage. La vraie Sun (`VARIANT_ID`) ne change pas. Le nom personnalisé ne peut être ni vide, ni `SunshineOS`, ni celui d'une Sun intégrée.
* Vos fichiers modifiés sont conservés en `<fichier>.pre-migration` ; `look undo` rétablit l'apparence précédente.

État : version 0.1.0 ; publiée dans `repo-2026d` depuis le 2026-12-25, les systèmes installés la reçoivent avec `sunshine-update`, l'ISO 13.4.8.1.18 ne l'inclut pas. 59 tests unitaires réussis (4 ignorés : ils demandent Pillow, une copie de SunshineOS ou uid 0). Aucune exécution dans une machine virtuelle n'est enregistrée. Licence : GPL-3.0-or-later. Détails (en anglais) : [README.md](README.md).
