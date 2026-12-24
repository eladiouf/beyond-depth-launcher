"""Constantes de distribution (dépôt GitHub, Java, Freesm)."""

APP_NAME = "Beyond Depth"
APP_VERSION = "1.3.0"
PACK_VERSION = "13.0.9"
PACK_MC = "1.20.1"
PACK_FORGE = "47.4.29"

GITHUB_OWNER = "eladiouf"
GITHUB_REPO = "beyond-depth-launcher"
GITHUB_SLUG = f"{GITHUB_OWNER}/{GITHUB_REPO}"
GITHUB_BRANCH = "main"

MANIFEST_URL = f"https://raw.githubusercontent.com/{GITHUB_SLUG}/{GITHUB_BRANCH}/pack/manifest.json"
# API GitHub : pas de cache CDN de 5 min comme raw.githubusercontent.com, donc un mod ajouté
# est visible immédiatement par l'updater des joueurs.
MANIFEST_API_URL = f"https://api.github.com/repos/{GITHUB_SLUG}/contents/pack/manifest.json?ref={GITHUB_BRANCH}"
RELEASES_URL = f"https://github.com/{GITHUB_SLUG}/releases"
SETUP_DOWNLOAD_URL = f"{RELEASES_URL}/latest/download/BeyondDepth-Setup.exe"

# Freesm Launcher 3.0.0 — build Windows MSVC portable (archive officielle GitHub)
FREESM_VERSION = "3.0.0"
FREESM_ZIP_URL = (
    "https://github.com/FreesmTeam/FreesmLauncher/releases/download/3.0.0/"
    "FreesmLauncher-Windows-MSVC-Portable-3.0.0.zip"
)
FREESM_ZIP_SHA256 = "e60d341ed2aa93e7dbd35c4f7735628a1a80892248509261fe7e82647850917b"
FREESM_ZIP_SIZE = 25965425

# Eclipse Temurin JRE 17 LTS (Windows x64, portable, sans droits admin)
JAVA_MAJOR = 17
JAVA_ZIP_URL = (
    "https://github.com/adoptium/temurin17-binaries/releases/download/"
    "jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip"
)
JAVA_ZIP_SHA256 = "739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795"
JAVA_ZIP_SIZE = 43874958
JAVA_ZIP_NAME = "OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip"
ADOPTIUM_API_URL = (
    "https://api.adoptium.net/v3/assets/latest/17/hotspot"
    "?architecture=x64&image_type=jre&os=windows&vendor=eclipse"
)

INSTANCE_ID = "Beyond-Depth"
INSTANCE_NAME = "Beyond Depth"
MIN_MEM_MB = 1024
MAX_MEM_MB = 8192
TARGET_MOD_COUNT = 478

# Serveurs préchargés dans servers.dat (visibles directement dans Multiplayer)
DEFAULT_SERVERS = [
    {"ip": "game.verycloud.fr:25577", "name": "Beyond Depth — VeryCloud"},
]
