# Manifeste du pack

`manifest.json` est généré et mis à jour par `tools/publish_pack.py` (publication initiale) et `tools/add_mod.py` (ajout/retrait de mods). Ne pas l'éditer à la main.

- `files[]` : les 528 fichiers de base (477 mods, 50 resourcepacks, 1 shaderpack) avec `path`, `size`, `sha256`, `url` (asset de la release `pack-v1`) et `asset`.
- `bundle` : archive `bd_overrides_<sha12>.zip` contenant `config/`, `defaultconfigs/`, `essential/`, `kubejs/`, `resourcepacks/` et `shaderpacks/` du pack d'origine.

L'installateur et `BeyondDepth.exe --sync` lisent ce fichier à chaque lancement (avec cache local pour le mode hors-ligne).
