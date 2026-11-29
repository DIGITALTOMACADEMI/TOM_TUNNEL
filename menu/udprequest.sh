#!/bin/bash
# ═══════════════════════════════════════════════════════════
#  UDP REQUEST MENU  -  TOM_TUNNEL
#  Protocole UDP Request (port 65535) basé sur le binaire
#  udp-custom déjà fourni dans /module du projet.
#  Les comptes sont de vrais utilisateurs Linux (shell /bin/false)
#  avec mot de passe + date d'expiration.
#  Usage :  udprequest            -> menu interactif
#           udprequest --setup    -> installe/vérifie le service (sans menu)
# ═══════════════════════════════════════════════════════════

LN=$'\033[34m'
BG=$'\033[44m'
NC=$'\033[0m'
GR=$'\033[32m'
RD=$'\033[31m'
YW=$'\033[33m'

SERVER_HOST="https://raw.githubusercontent.com/DIGITALTOMACADEMI/TOM_TUNNEL/main"
UR_PORT=65535
UR_DIR="/etc/udp-request"
UR_BIN="$UR_DIR/udp-request"
UR_CFG="$UR_DIR/config.json"
UR_DB="$UR_DIR/users.db"          # format : username  expiry(YYYY-MM-DD)  created(YYYY-MM-DD)
UR_SVC="udp-request"
UR_SVC_FILE="/etc/systemd/system/${UR_SVC}.service"

if [[ $EUID -ne 0 ]]; then
  echo -e "${RD}Run as root.${NC}"
  exit 1
fi

mkdir -p "$UR_DIR"
touch "$UR_DB"
chmod 600 "$UR_DB"

TOP="${LN}┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓${NC}"
BOT="${LN}┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛${NC}"
END="${LN}●━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━●${NC}"

# ───────────────────────── Affichage ─────────────────────────
header() {
  clear
  local t="$1" w=48 l r
  l=$(( (w - ${#t}) / 2 ))
  r=$(( w - ${#t} - l ))
  echo -e "$TOP"
  printf "%s┃%s %s%*s%s%*s%s %s┃%s\n" "$LN" "$NC" "$BG" "$l" "" "$t" "$r" "" "$NC" "$LN" "$NC"
  echo -e "$BOT"
}

pause() {
  echo ""
  read -n 1 -s -r -p "  Press any key to return to menu..."
}

# ───────────────────────── Utilitaires ─────────────────────────
get_ip() {
  local ip s
  for s in ipv4.icanhazip.com api.ipify.org ifconfig.me/ip checkip.amazonaws.com; do
    ip=$(curl -4 -s --max-time 5 "$s" 2>/dev/null | tr -d '[:space:]')
    if [[ "$ip" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
      echo "$ip"; return
    fi
  done
  ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}'
}

db_has()    { awk -v u="$1" '$1==u{f=1} END{exit !f}' "$UR_DB"; }
db_exp()    { awk -v u="$1" '$1==u{print $2; exit}' "$UR_DB"; }
db_add()    { echo "$1 $2 $(date +%Y-%m-%d)" >> "$UR_DB"; }
db_set_exp() {
  local tmp; tmp=$(mktemp)
  awk -v u="$1" -v n="$2" '$1==u{$2=n} 1' "$UR_DB" > "$tmp" && cat "$tmp" > "$UR_DB"
  rm -f "$tmp"
}
db_del() {
  local tmp; tmp=$(mktemp)
  awk -v u="$1" '$1!=u' "$UR_DB" > "$tmp" && cat "$tmp" > "$UR_DB"
  rm -f "$tmp"
}
sys_user_exists() { id "$1" &>/dev/null; }

# ───────────────────── Service UDP Request ─────────────────────
ensure_deps() {
  # Ubuntu 20/22/24 & Debian : ss (iproute2), curl et wget peuvent manquer sur les images minimales
  local miss=()
  command -v ss   >/dev/null 2>&1 || miss+=(iproute2)
  command -v curl >/dev/null 2>&1 || miss+=(curl)
  command -v wget >/dev/null 2>&1 || miss+=(wget)
  if [[ ${#miss[@]} -gt 0 ]] && command -v apt-get >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y "${miss[@]}" >/dev/null 2>&1
  fi
}

install_binary() {
  local arch
  ensure_deps
  arch=$(uname -m)
  if [[ "$arch" != "x86_64" && "$arch" != "amd64" ]]; then
    UR_ERR="Le binaire fourni est x86_64 uniquement (architecture détectée : ${arch})."
    return 1
  fi
  [[ -x "$UR_BIN" ]] && return 0
  if [[ -x /etc/udp-custom/udp-custom ]]; then
    cp -f /etc/udp-custom/udp-custom "$UR_BIN"
  else
    wget -q -O "$UR_BIN" "${SERVER_HOST}/module/udp-custom-linux-amd64"
  fi
  if [[ ! -s "$UR_BIN" ]]; then
    rm -f "$UR_BIN"
    return 1
  fi
  chmod +x "$UR_BIN"
  "$UR_BIN" --version >/dev/null 2>&1 || {
    UR_ERR="Le binaire udp-custom téléchargé ne peut pas être exécuté."
    rm -f "$UR_BIN"
    return 1
  }
}

write_config() {
  local tmp
  tmp=$(mktemp "${UR_CFG}.XXXXXX") || return 1
  cat > "$tmp" <<EOF
{
  "listen": ":${UR_PORT}",
  "stream_buffer": 33554432,
  "receive_buffer": 83886080,
  "auth": {
    "mode": "passwords"
  }
}
EOF
  chmod 600 "$tmp"
  mv -f "$tmp" "$UR_CFG"
}

write_service() {
  local want
  want=$(cat <<EOF
[Unit]
Description=UDP Request (TOM_TUNNEL) - port ${UR_PORT}
After=network.target

[Service]
User=root
Type=simple
ExecStart=${UR_BIN} server --config ${UR_CFG}
WorkingDirectory=${UR_DIR}
Restart=always
RestartSec=2s

[Install]
WantedBy=multi-user.target
EOF
)
  if [[ "$(cat "$UR_SVC_FILE" 2>/dev/null)" != "$want" ]]; then
    echo "$want" > "$UR_SVC_FILE"
    systemctl daemon-reload
  fi
}

open_firewall() {
  # UFW
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow "${UR_PORT}/udp" >/dev/null 2>&1
  fi
  # firewalld
  if command -v firewall-cmd >/dev/null 2>&1 && systemctl is-active --quiet firewalld; then
    firewall-cmd --permanent --add-port="${UR_PORT}/udp" >/dev/null 2>&1
    firewall-cmd --reload >/dev/null 2>&1
  fi
  # iptables
  if command -v iptables >/dev/null 2>&1; then
    local changed=0
    if ! iptables -C INPUT -p udp --dport "$UR_PORT" -j ACCEPT >/dev/null 2>&1; then
      iptables -I INPUT -p udp --dport "$UR_PORT" -j ACCEPT >/dev/null 2>&1 && changed=1
    fi
    if [[ $changed -eq 1 ]]; then
      if command -v netfilter-persistent >/dev/null 2>&1; then
        netfilter-persistent save >/dev/null 2>&1
      elif command -v iptables-save >/dev/null 2>&1 && [[ -d /etc/iptables ]]; then
        iptables-save > /etc/iptables/rules.v4 2>/dev/null
      fi
    fi
  fi
}

port_listening() {
  # Colonne 4 = adresse locale (ss : State Recv-Q Send-Q Local Peer ; netstat : Proto Recv-Q Send-Q Local Foreign)
  if command -v ss >/dev/null 2>&1; then
    ss -lun 2>/dev/null | awk -v p="${UR_PORT}" '$4 ~ ("[:.]" p "$") {f=1} END{exit !f}'
  else
    netstat -lun 2>/dev/null | awk -v p="${UR_PORT}" '$4 ~ ("[:.]" p "$") {f=1} END{exit !f}'
  fi
}

# Renvoie 0 si le service est actif ET écoute réellement sur 65535/udp
ensure_service() {
  if ! install_binary; then
    UR_ERR="Binary udp-custom introuvable / téléchargement impossible."
    return 1
  fi
  write_config
  write_service
  open_firewall

  # Port déjà pris par un autre processus ?
  if port_listening && ! systemctl is-active --quiet "$UR_SVC"; then
    UR_ERR="Le port ${UR_PORT}/udp est déjà utilisé par un autre service."
    return 1
  fi

  systemctl enable "$UR_SVC" >/dev/null 2>&1 || true
  if ! systemctl restart "$UR_SVC" >/dev/null 2>&1; then
    UR_ERR="Échec du redémarrage de ${UR_SVC} (journalctl -u ${UR_SVC})."
    return 1
  fi

  local i
  for i in 1 2 3 4 5 6; do
    if systemctl is-active --quiet "$UR_SVC" && port_listening; then
      return 0
    fi
    sleep 1
  done
  UR_ERR="Le service ${UR_SVC} ne démarre pas sur ${UR_PORT}/udp (voir : journalctl -u ${UR_SVC} -n 20)."
  return 1
}

# Mode non interactif (utilisé par l'installeur)
if [[ "$1" == "--setup" ]]; then
  if ensure_service; then
    echo "[OK] UDP Request actif sur le port ${UR_PORT}/udp (transport UDP-Custom)"
    exit 0
  fi
  echo "[ERREUR] ${UR_ERR}"
  exit 1
fi

# ───────────────────────── Tableau ─────────────────────────
print_table() {
  local today i=1 u e left st col
  today=$(date +%Y-%m-%d)
  echo -e "$TOP"
  printf "${LN}┃${NC} %-4s %-22s %-12s %-6s %s\n" "No." "Username" "Expiry" "Days" "Status"
  echo -e "$END"
  while read -r u e _; do
    [[ -z "$u" ]] && continue
    left=$(( ( $(date -d "$e" +%s 2>/dev/null || echo 0) - $(date -d "$today" +%s) ) / 86400 ))
    if [[ "$e" < "$today" ]] || ! sys_user_exists "$u"; then
      st="Expiré"; col="$RD"
      [[ $left -lt 0 ]] && left=0
    else
      st="Actif"; col="$GR"
    fi
    printf "${LN}┃${NC} %-4s %-22s %-12s %-6s ${col}%s${NC}\n" "$i" "$u" "$e" "$left" "$st"
    ((i++))
  done < "$UR_DB"
  echo -e "$BOT"
}

# ───────────────────────── [01] Create ─────────────────────────
create_account() {
  header "CREATE UDP REQUEST ACCOUNT"
  echo -e "$TOP"
  local user pass days exp ip

  read -rp "  Enter Username          : " user
  if [[ -z "$user" ]]; then
    echo -e "\n${RD}  [ERROR] Username cannot be empty!${NC}"; pause; return
  fi
  if [[ ! "$user" =~ ^[a-z_][a-z0-9_.-]{0,31}$ ]]; then
    echo -e "\n${RD}  [ERROR] Invalid username (a-z, 0-9, _ . - ; max 32 chars; lowercase).${NC}"; pause; return
  fi
  if sys_user_exists "$user" || db_has "$user"; then
    echo -e "\n${RD}  [ERROR] Username '$user' already exists!${NC}"; pause; return
  fi

  read -rp "  Enter Password          : " pass
  if [[ -z "$pass" ]]; then
    echo -e "\n${RD}  [ERROR] Password cannot be empty!${NC}"; pause; return
  fi
  if [[ "$pass" == *:* || "$pass" =~ [[:space:]] ]]; then
    echo -e "\n${RD}  [ERROR] Password cannot contain spaces or ':'.${NC}"; pause; return
  fi

  read -rp "  Account Validity (days) : " days
  if [[ ! "$days" =~ ^[0-9]+$ || "$days" -le 0 || "$days" -gt 36500 ]]; then
    echo -e "\n${RD}  [ERROR] Validity must be a number between 1 and 36500.${NC}"; pause; return
  fi

  exp=$(date -d "+$days days" +%Y-%m-%d)

  # Création réelle du compte Linux (mot de passe + expiration)
  if ! useradd -e "$exp" -s /bin/false -M "$user" 2>/dev/null; then
    echo -e "\n${RD}  [ERROR] Could not create the Linux user.${NC}"; pause; return
  fi
  if ! printf '%s:%s\n' "$user" "$pass" | chpasswd 2>/dev/null; then
    userdel -f "$user" 2>/dev/null
    echo -e "\n${RD}  [ERROR] Could not set the password.${NC}"; pause; return
  fi
  db_add "$user" "$exp"

  echo -e "\n  ${YW}[*] Checking UDP Request service on port ${UR_PORT}...${NC}"
  if ensure_service; then
    echo -e "  ${GR}[OK] UDP Request is active on ${UR_PORT}/udp${NC}"
  else
    echo -e "  ${RD}[WARN] ${UR_ERR}${NC}"
  fi

  ip=$(get_ip)
  show_account "$user" "$pass" "$exp" "$days" "$ip"
}

# Fiche de compte structurée (même style que SSH / ZIVPN)
show_account() {
  local user="$1" pass="$2" exp="$3" days="$4" ip="$5" domain host svc_state
  domain=$(cat /etc/xray/domain 2>/dev/null | tr -d '[:space:]')
  host="${domain:-$ip}"
  if systemctl is-active --quiet "$UR_SVC" && port_listening; then
    svc_state="${GR}ACTIF${NC}"
  elif systemctl is-active --quiet "$UR_SVC"; then
    svc_state="${YW}DÉMARRÉ (écoute non confirmée)${NC}"
  else
    svc_state="${RD}INACTIF${NC}"
  fi
  sleep 1
  header "UDP REQUEST ACCOUNT DETAILS"
  echo -e "$TOP"
  echo -e "${LN}┃${NC} ${GR}User $user created successfully!${NC}"
  echo -e "${LN}┃${NC}"
  echo -e "${LN}┃${NC} Username    : $user"
  echo -e "${LN}┃${NC} Password    : $pass"
  echo -e "${LN}┃${NC} Validity    : $days day(s)"
  echo -e "${LN}┃${NC} Expiry Date : $exp"
  echo -e "$END"
  echo -e "${LN}┃${NC} Host/IP     : $ip"
  echo -e "${LN}┃${NC} Domain      : ${domain:--}"
  echo -e "${LN}┃${NC} Port        : ${UR_PORT}/UDP"
  echo -e "${LN}┃${NC} Service     : $svc_state"
  echo -e "$END"
  echo -e "${LN}┃${NC} UDP Custom (copier dans l'application)"
  echo -e "${LN}┃${NC} ${host}:${UR_PORT}@${user}:${pass}"
  echo -e "$END"
  echo -e "${LN}┃${NC} ${YW}Autorisez ${UR_PORT}/UDP dans le pare-feu du fournisseur VPS.${NC}"
  echo -e "$BOT"
  echo -e "$END"
  pause
}

# ───────────────────────── [02] Renew ─────────────────────────
renew_account() {
  header "RENEW UDP REQUEST ACCOUNT"
  if [[ ! -s "$UR_DB" ]]; then
    echo -e "${LN}┃${NC} [**] ${RD}No accounts found.${NC}"; pause; return
  fi
  print_table
  echo ""
  local user cur days today base new_exp pass
  read -rp "  Enter username to renew : " user
  if [[ -z "$user" ]]; then
    echo -e "  ${RD}Username cannot be empty.${NC}"; pause; return
  fi
  if ! db_has "$user"; then
    echo -e "  ${RD}Username '$user' not found in UDP Request accounts.${NC}"; pause; return
  fi
  read -rp "  Additional days         : " days
  if [[ ! "$days" =~ ^[0-9]+$ || "$days" -le 0 || "$days" -gt 36500 ]]; then
    echo -e "  ${RD}Invalid number of days.${NC}"; pause; return
  fi

  cur=$(db_exp "$user")
  today=$(date +%Y-%m-%d)
  # Compte encore valide : on prolonge depuis l'expiration ; déjà expiré : depuis aujourd'hui
  if [[ "$cur" < "$today" ]]; then base="$today"; else base="$cur"; fi
  new_exp=$(date -d "$base +$days days" +%Y-%m-%d)

  if sys_user_exists "$user"; then
    chage -E "$new_exp" "$user"
    usermod -U "$user" 2>/dev/null
  else
    # Le compte Linux a été purgé (expiration automatique) : on le recrée
    echo -e "  ${YW}The Linux account was removed after expiry. Set a password to recreate it.${NC}"
    read -rp "  New password            : " pass
    if [[ -z "$pass" || "$pass" == *:* || "$pass" =~ [[:space:]] ]]; then
      echo -e "  ${RD}Invalid password.${NC}"; pause; return
    fi
    if ! useradd -e "$new_exp" -s /bin/false -M "$user" 2>/dev/null || \
       ! printf '%s:%s\n' "$user" "$pass" | chpasswd 2>/dev/null; then
      userdel -f "$user" 2>/dev/null
      echo -e "  ${RD}Could not recreate the account.${NC}"; pause; return
    fi
  fi
  db_set_exp "$user" "$new_exp"
  ensure_service >/dev/null 2>&1

  header "RENEW UDP REQUEST ACCOUNT"
  echo -e "$TOP"
  echo -e "${LN}┃${NC} ${GR}User $user renewed successfully!${NC}"
  echo -e "${LN}┃${NC}"
  echo -e "${LN}┃${NC} Username   : $user"
  echo -e "${LN}┃${NC} Old expiry : $cur"
  echo -e "${LN}┃${NC} New expiry : $new_exp"
  echo -e "${LN}┃${NC} Day Added  : $days"
  echo -e "$BOT"
  echo -e "$END"
  pause
}

# ───────────────────────── [03] Delete ─────────────────────────
delete_account() {
  header "DELETE UDP REQUEST ACCOUNT"
  if [[ ! -s "$UR_DB" ]]; then
    echo -e "${LN}┃${NC} [**] ${RD}No accounts found.${NC}"; pause; return
  fi
  print_table
  echo ""
  local user
  read -rp "  Enter username to delete : " user
  if [[ -z "$user" ]]; then
    echo -e "  [**] ${RD}Username cannot be empty.${NC}"; pause; return
  fi
  # Sécurité : on ne supprime QUE les comptes créés via ce menu
  if ! db_has "$user"; then
    echo -e "  [**] ${RD}Username '$user' not found in UDP Request accounts.${NC}"; pause; return
  fi
  if sys_user_exists "$user"; then
    pkill -KILL -u "$user" 2>/dev/null
    userdel -f "$user" 2>/dev/null
  fi
  db_del "$user"
  echo -e "  [**] ${GR}User $user deleted successfully.${NC}"
  echo -e "$END"
  pause
}

# ───────────────────────── [04] List ─────────────────────────
list_accounts() {
  header "UDP REQUEST ACCOUNT LIST"
  if [[ ! -s "$UR_DB" ]]; then
    echo -e "${LN}┃${NC} [**] No accounts found."
  else
    print_table
  fi
  echo -e "$END"
  pause
}

# ───────────────────────── [05] Online ─────────────────────────
online_users() {
  header "UDP REQUEST STATUS"
  echo -e "$TOP"
  if systemctl is-active --quiet "$UR_SVC"; then
    echo -e "${LN}┃${NC} Service : ${GR}ACTIF${NC} (systemd)"
    echo -e "${LN}┃${NC} Port    : ${UR_PORT}/UDP (UDP-Custom)"
    if port_listening; then
      echo -e "${LN}┃${NC} Écoute  : ${GR}confirmée localement${NC}"
    else
      echo -e "${LN}┃${NC} Écoute  : ${YW}non confirmée${NC} (ss -lun | grep ${UR_PORT})"
    fi
  else
    echo -e "${LN}┃${NC} Service : ${RD}INACTIF${NC}"
    echo -e "${LN}┃${NC} Vérifiez : journalctl -u ${UR_SVC} -n 30"
  fi
  echo -e "$END"
  echo -e "${YW}Note : le moteur UDP-Custom ne fournit pas ici de sessions par utilisateur.${NC}"
  echo -e "${YW}Le nombre de connexions clientes ne peut donc pas être annoncé comme fiable.${NC}"
  echo -e "$BOT"
  pause
}

# ───────────────────────── Menu ─────────────────────────
menu_udprequest() {
  local opt
  while true; do
    header "UDP REQUEST MENU"
    echo -e "$TOP"
    echo -e "${LN}┃${NC} ${GR}[01]${NC} • Create Account     ${GR}[04]${NC} • List Accounts   ${LN}┃${NC}"
    echo -e "${LN}┃${NC} ${GR}[02]${NC} • Renew Account      ${GR}[05]${NC} • Online Users    ${LN}┃${NC}"
    echo -e "${LN}┃${NC} ${GR}[03]${NC} • Delete Account                            ${LN}┃${NC}"
    echo -e "${LN}┃${NC}                                                  ${LN}┃${NC}"
    echo -e "${LN}┃${NC} ${GR}[00]${NC} • Back to Main Menu                         ${LN}┃${NC}"
    echo -e "$BOT"
    echo -e "$END"
    echo ""
    read -rp "  Select menu : " opt
    case $opt in
      1 | 01) create_account ;;
      2 | 02) renew_account ;;
      3 | 03) delete_account ;;
      4 | 04) list_accounts ;;
      5 | 05) online_users ;;
      0 | 00) clear; menu; exit 0 ;;
      *) echo -e "${RD} [ERROR] Invalid selection!${NC}"; sleep 1 ;;
    esac
  done
}

menu_udprequest
