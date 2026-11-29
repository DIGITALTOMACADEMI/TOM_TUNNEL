#!/bin/bash
# ═══════════════════════════════════════════════════════════
#  SETUP UDP REQUEST  -  TOM_TUNNEL
#  Installe le service UDP Request (UDP-Custom, port 65535/udp)
#  Compatible : Ubuntu 20.04 / 22.04 / 24.04 et Debian 10+ (x86_64)
#  Le menu (menu/udprequest.sh) contient la logique du service ;
#  ce script prépare le système puis lance : udprequest --setup
# ═══════════════════════════════════════════════════════════
export DEBIAN_FRONTEND=noninteractive
export SERVER_HOST="https://raw.githubusercontent.com/DIGITALTOMACADEMI/TOM_TUNNEL/main"
UR_CMD="/usr/local/sbin/udprequest"

check_system() {
    if [ "$EUID" -ne 0 ]; then
        echo "[ERREUR] Lancez ce script en root."; exit 1
    fi
    if [ ! -f /etc/os-release ]; then
        echo "[ERREUR] Système non détecté."; exit 1
    fi
    . /etc/os-release
    case "$ID" in
        ubuntu|debian) ;;
        *) echo "[ERREUR] OS non supporté : $ID (Ubuntu 20/22/24 ou Debian uniquement)."; exit 1 ;;
    esac
    case "$(uname -m)" in
        x86_64|amd64) ;;
        *) echo "[ERREUR] Architecture $(uname -m) non supportée (binaire x86_64 uniquement)."; exit 1 ;;
    esac
    echo "[INFO] Système détecté : $PRETTY_NAME"
}

install_deps() {
    apt-get update -y >/dev/null 2>&1
    # iproute2 fournit « ss » (vérification de l'écoute UDP), curl/wget pour les téléchargements
    apt-get install -y iproute2 curl wget ca-certificates >/dev/null 2>&1
}

install_menu_script() {
    wget -q -O "$UR_CMD" "${SERVER_HOST}/menu/udprequest.sh"
    if [ ! -s "$UR_CMD" ]; then
        echo "[ERREUR] Impossible de télécharger menu/udprequest.sh"; exit 1
    fi
    chmod +x "$UR_CMD"
    # Compatibilité avec install_perso.sh (qui place les commandes dans /usr/bin)
    ln -sf "$UR_CMD" /usr/bin/udprequest 2>/dev/null || true
}

main() {
    check_system
    install_deps
    install_menu_script
    "$UR_CMD" --setup
}

main
