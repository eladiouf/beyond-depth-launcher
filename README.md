# Beyond Depth — Installateur tout-en-un

Installateur Windows pour le modpack **Beyond Depth** (Minecraft 1.20.1 / Forge 47.4.29) : Java 17 détecté sur le PC ou portable, Freesm Launcher préconfiguré, 478 mods (dont Chunky 1.3.146) + configurations, compte hors-ligne automatique et **mise à jour des mods à chaque lancement via GitHub Releases**.

## Pour les joueurs (amis)

1. Télécharge **`BeyondDepth-Setup.exe`** :
   👉 https://github.com/eladiouf/beyond-depth-launcher/releases/latest/download/BeyondDepth-Setup.exe
2. Double-clique dessus. Si Windows affiche un avertissement SmartScreen (l'exécutable n'est pas signé), clique sur **Informations complémentaires → Exécuter quand même**.
3. Choisis ton pseudo en jeu, clique sur **Installer Beyond Depth**, puis attends.
4. Clique sur **Lancer Beyond Depth** (ou utilise le raccourci **Beyond Depth** créé sur le Bureau).

> 👑 Au lancement de l'installateur, un écran d'accueil proclame : **« Eladiouf est votre maître ! »**

### Tu as déjà installé Beyond Depth ?

**Ne réinstalle rien.** Relance simplement le raccourci **Beyond Depth** : la mise à jour des mods se fait automatiquement au lancement.

Si tu rouvres `BeyondDepth-Setup.exe` sur un PC où Beyond Depth est déjà installé, il **détecte l'installation** et affiche :

- **« Installation détectée »** et l'état **« Mise à jour disponible »** ou **« À jour »** ;
- **« Appliquer la mise à jour et jouer »** : vérifie les mods, applique uniquement les différences, puis lance le jeu ;
- **« Appliquer la mise à jour sans lancer le jeu »** / **« Réparer l'installation (sans réinstaller) »**.

Dans tous les cas, **Java 17 (déjà installé sur le PC ou portable), Freesm Launcher, le compte (y compris un compte Ely.by ajouté ensuite), les réglages et les fichiers déjà valides sont conservés** : seuls les mods/fichiers manquants ou modifiés sont récupérés, et les mods retirés du pack sont nettoyés. Le chemin de Java choisi est mémorisé dans `cache/java.json` et utilisé par Freesm (`JavaPath`).

> 🎮 **Serveur préchargé :** depuis la v1.3.0, le serveur **VeryCloud — Beyond Depth** (`game.verycloud.fr:25577`) est ajouté automatiquement dans la liste **Multiplayer** (`servers.dat`) dès l'installation. Les autres serveurs déjà présents sont conservés. Si tu avais déjà Beyond Depth avant la v1.3.0, relance `BeyondDepth-Setup.exe` (mise à jour sans réinstallation du pack) ou ajoute simplement `game.verycloud.fr:25577` dans Multiplayer.

Ensuite, à chaque lancement, l'application :

- vérifie les 478 mods + resourcepacks + shaderpack par empreinte SHA-256 ;
- affiche **« Tout est à jour »** ou **« Mise à jour appliquée »** (avec le nombre de fichiers récupérés) ;
- télécharge uniquement les fichiers manquants ou modifiés ;
- retire les anciens mods retirés du pack ;
- met à jour les configurations si besoin ;
- lance Minecraft directement sur Beyond Depth.

> **Compte :** aucun compte Microsoft n'est nécessaire. L'installateur crée un compte hors-ligne avec ton pseudo. Pour un skin **Ely.by**, tu peux plus tard ouvrir Freesm Launcher (`%LOCALAPPDATA%\BeyondDepth\Launcher\freesmlauncher.exe`), ajouter ton compte Ely.by et le définir par défaut : l'instance Beyond Depth l'utilisera.
>
> **PC :** Windows 10/11 64 bits. Le pack alloue 8 Go de RAM : 16 Go de RAM système sont recommandés (ferme les navigateurs lourds avant de jouer). Le premier lancement télécharge Forge et les bibliothèques Minecraft (2 à 4 minutes).

## Ce que fait l'installateur

| Étape | Détail |
|---|---|
| Java 17 | **Vérifie d'abord si Java 17 (64 bits) est déjà installé sur le PC** (`JAVA_HOME`, `PATH`, dossiers Oracle / Adoptium / Microsoft / Zulu / Corretto / BellSoft / Semeru / `.jdks`, etc.). S'il est trouvé et compatible, il est **réutilisé sans rien télécharger**. Sinon, télécharge Eclipse Temurin JRE 17 (Windows x64) et l'extrait dans `%LOCALAPPDATA%\BeyondDepth\Java` — aucun droit administrateur. |
| Freesm Launcher | Télécharge Freesm Launcher 3.0.0 portable (SHA-256 vérifié) dans `%LOCALAPPDATA%\BeyondDepth\Launcher`. |
| Pack Beyond Depth | Lit `pack/manifest.json` et télécharge les 529 fichiers (478 mods, 50 resourcepacks, 1 shaderpack) + l'archive des configurations (KubeJS, configs, etc.). |
| Configuration | Crée le compte hors-ligne, l'instance Forge 47.4.29, ajoute le serveur `game.verycloud.fr:25577` dans `servers.dat` (fusion sans écraser les serveurs existants), crée les raccourcis Bureau/Menu Démarrer et installe l'application `BeyondDepth.exe`. |

L'application `BeyondDepth.exe` sert à la fois d'installateur, de hub, de vérificateur de mods (`--sync`) et de lanceur (`--play`).

### Désinstallation manuelle

Supprime le dossier `%LOCALAPPDATA%\BeyondDepth` et le raccourci **Beyond Depth** du Bureau. Aucune entrée de registre n'est créée.

## Ajouter / retirer un mod (côté admin)

Les fichiers du pack sont hébergés dans les **GitHub Releases** (pas dans l'historique Git, pour éviter la limite de 100 Mo/fichier et garder le dépôt léger). Le fichier **`pack/manifest.json`** est la source de vérité : chaque lancement le lit et compare les hash SHA-256.

Prérequis : Python 3.10+ et un accès Git avec tes identifiants GitHub (`git credential`).

```powershell
# Ajouter un ou plusieurs mods (ils vont dans mods/)
python tools/add_mod.py --add "C:\Downloads\nouveau_mod.jar"

# Ajouter tous les .jar d'un dossier
python tools/add_mod.py --add-dir "C:\Downloads\nouveaux_mods"

# Retirer un mod
python tools/add_mod.py --remove "mods/ancien_mod.jar"

# Lister le contenu du pack
python tools/add_mod.py --list
```

Le script :

1. envoie le fichier comme asset de la release `pack-v1` ;
2. met à jour `pack/manifest.json` (chemin, taille, SHA-256, URL) ;
3. commit et pousse le manifeste sur `main`.

Dès le prochain lancement, l'updater des joueurs télécharge le nouveau mod (et supprime les mods retirés) avant de démarrer le jeu. Un remplacement de mod (même nom, nouveau contenu) est détecté automatiquement par le changement de SHA-256.

> Les assets déjà publiés ne sont jamais supprimés lors d'un retrait : les joueurs qui ont l'ancien manifeste en cache hors-ligne ne cassent rien, et la release peut contenir jusqu'à 1000 assets (530 actuellement).

## Architecture du dépôt

```
app/
  main.py            # point d'entrée : installateur, hub, --sync, --play, --cli-install
  sources.py         # URLs/versions épinglées (Freesm, Java, GitHub)
  paths.py           # chemins (%LOCALAPPDATA%\BeyondDepth), dossiers connus Windows
  net.py             # HTTP, manifeste, téléchargements vérifiés SHA-256
  sync.py            # vérification / mise à jour / nettoyage du pack
  java_detect.py     # détection d'un Java 17 64 bits déjà installé sur le PC (JAVA_HOME, PATH, dossiers)
  servers.py         # préchargement du serveur VeryCloud dans servers.dat (NBT, sans écraser l'existant)
  installer.py       # étapes : Java 17 (réutilisé ou installé), Freesm, pack, configuration
  freesm_setup.py    # freesmlauncher.cfg, accounts.json hors-ligne, instance, raccourcis
  ui_common.py       # thème (nuit / or / turquoise)
  ui_main.py         # interface personnalisée de l'installateur + hub
  ui_sync.py         # fenêtre de vérification/mise à jour + lancement
assets/              # icône, logo, visuel de l'installateur
pack/manifest.json   # manifeste du pack (fichiers + bundle overrides)
tools/
  publish_pack.py    # publication initiale : overrides.zip + 529 fichiers + manifeste
  add_mod.py         # ajout/retrait de mods et mise à jour du manifeste
  build_exe.ps1      # compilation PyInstaller → dist/BeyondDepth.exe
```

### Reconstruction de l'exécutable

```powershell
pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1
```

Le binaire est produit dans `dist/BeyondDepth.exe` (≈ 33 Mo). Pour publier une nouvelle version, copie-le sous le nom `BeyondDepth-Setup.exe` dans une release GitHub (tag `vX.Y.Z`) : le lien `releases/latest/download/BeyondDepth-Setup.exe` pointera automatiquement dessus.

### Commandes utiles

```powershell
# Installation sans interface (tests / debug) dans un dossier dédié
$env:BEYOND_DEPTH_DIR = "C:\Temp\BeyondDepthTest"
python run.py --cli-install --username TestJoueur

# Vérifier / mettre à jour les mods sans interface
python run.py --version

# Installer depuis les sources avec le dossier par défaut
python run.py
```

Variables d'environnement utiles (tests) : `BEYOND_DEPTH_DIR` (dossier d'installation), `BEYOND_DEPTH_NO_SHORTCUTS=1` (ne pas créer de raccourcis), `BEYOND_DEPTH_SKIP_SYNC=1` (utilisé par `--play` pour éviter une double vérification dans le pré-lancement Freesm).

## Sécurité et limites

- Tous les téléchargements (Java, Freesm, bundle de configs, chaque mod) sont vérifiés par **SHA-256** et écrits atomiquement (`.part` puis remplacement).
- Le manifeste et les assets sont publics ; aucune donnée personnelle n'est collectée par l'installateur. Le pseudo choisi reste en local.
- L'exécutable n'est pas signé par un certificat commercial : SmartScreen peut afficher un avertissement au premier téléchargement.
- Les mods appartiennent à leurs auteurs respectifs et conservent leurs licences ; ce dépôt ne fait que distribu­er le pack pour une petite communauté privée. Si un auteur demande le retrait d'un mod, retire-le avec `tools/add_mod.py --remove`.
- GitHub Releases peut être lent ou indisponible selon la connexion ; en mode hors-ligne, l'updater réutilise le dernier manifeste en cache si tous les fichiers locaux sont valides.
