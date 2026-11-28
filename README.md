# TOM_TUNNEL
- TOM_TUNNEL — Free Script
This script is provided free of charge and may be used without a license or domain/IP registration. It is intended for testing purposes only. The author and distributor accept no responsibility for losses, damages, or legal issues arising from its use. Use at your own risk.

### TELEGRAM
- https://t.me/tom_tunneltunnelpro

## Default Ports

| Service  | Transport |   TLS       |   NTLS      |
|----------|-----------|-------------|-------------|
| VLESS    | gRPC      | 443         | -           |
| VLESS    | WebSocket | 443         | 80          |
| VMESS    | gRPC      | 443         | -           |
| VMESS    | WebSocket | 443         | 80          |
| Trojan   | gRPC      | 443         | -           |
| Trojan   | WebSocket | 443         | 80          |
| SOCKS    | gRPC      | 443         | -           |
| SOCKS    | WebSocket | 443         | 80          |
| SSH      | WebSocket | 443         | 80          |
| SQUID    | -         | 3128, 8080  | -           |
| OpenVPN  | TCP/UDP   | 1194        | 2200        |
| OHP      | TCP       | -           | 8000        |
| ZIVPN    | UDP       | 5667        | 5667        |
| UDP REQUEST (UDP-Custom) | UDP | 65535 | 65535 |
| SLDNS    | -         | ALL PORT    | ALL PORT    |


## Custom path or NO path info 
- Allow configuration of custom paths or no path only for the following ports:
  
| Protocol | Type | Port |     Custom Path    |   Multi-Path Support   |
| -------- | ---- | ---- | ------------------ | -----------------------|
| VMESS    | TLS  | 2083 | / or `/<anytext>`  |  ✅ Yes `/<any>/<any>`   |
| VMESS    | NTLS | 2082 | / or `/<anytext>`  |  ✅ Yes `/<any>/<any>`   |
| VLESS    | TLS  | 2087 | / or `/<anytext>`  |  ✅ Yes `/<any>/<any>`   |
| VLESS    | NTLS | 2086 | / or `/<anytext>`  |  ✅ Yes `/<any>/<any>`   |

## Protocols & Multi-Path Support (WebSocket TLS & Non-TLS)

| Protocol       | Example Path       | Port TLS/NTLS  |   Multi-Path Support    |
|----------------|--------------------|----------------|-------------------------|
| **VMess (WS)** |      `/vmess`      |   443/80       | ⚠️ Partial (some port) |
| **VLESS (WS)** |      `/vless`      |   443/80       | ⚠️ Partial (some port) |
| **Trojan (WS)**|      `/trws`       |   443/80       | ⚠️ Partial (some port) |
| **Socks (WS)** |      `/ssws`       |   443/80       | ⚠️ Partial (some port) |
| **SSH (WS)**   |      `/<anypath>`  |   443/80       | ✅ Yes                 |



## Info:  
- ✅ All working: The tunnel works fully without issues.  
- ⚠️ Partial: Some features (e.g., SSH over WebSocket) may not work properly.  

## Systèmes supportés (VPS x86_64, KVM/LXC — OpenVZ non supporté)
- Ubuntu 20.04 ✅
- Ubuntu 22.04 ✅
- Ubuntu 24.04 ✅ (SSH corrigé : `ssh.socket` désactivé, ports et `PasswordAuthentication` écrits explicitement)
- Debian 10 / 11 / 12 ✅ (Debian 13 : non testé, accepté avec avertissement)

Le script détecte la version au lancement et refuse les autres distributions.

## Installation

🚀 Installation automatique

<pre>
<code>wget -O /root/tom_tunnel.sh https://raw.githubusercontent.com/DIGITALTOMACADEMI/TOM_TUNNEL/main/tom_tunnel.sh &amp;&amp; chmod +x /root/tom_tunnel.sh &amp;&amp; bash /root/tom_tunnel.sh</code>
</pre>⚡ Installation rapide

wget -qO- https://raw.githubusercontent.com/DIGITALTOMACADEMI/TOM_TUNNEL/main/tom_tunnel.sh | bash

Après l'installation, utilisez la commande suivante pour ouvrir le menu :

menu

## TOM_TUNNEL Web Panel

The web panel provides a professional administration interface with:
- **Super Admin** → creates Admins and Resellers, full control
- **Admin** → manages resellers and their protocol quotas
- **Reseller** → creates VPN accounts based on assigned bouquet (protocol quotas)
- Server-side timestamps (no device-time manipulation)
- JWT authentication with 24h sessions

To install the web panel, run the menu (`menu`) and select `[18] TOM_TUNNEL WEB`.

### Known Bugs (will fix later, too lazy now 😅)
- Active user count for Xray (VLESS, VMess, Trojan, SOCKS) not displayed correctly
- Automatic deletion of expired accounts not working
 
## Changelog

### 📅 [2025-09-03]
- Initial script release
  
### 📅 [2025-09-04]
- Added support for custom multipath
- Fixed gRPC connection issues
- Updated Nginx configuration (single file)
- Fixed issue where user data could not be saved to JSON file

### 📅 [2025-09-06]  
- Added automatic blocking of torrent sites (BitTorrent traffic, trackers, etc.)  
- Added automatic blocking of adult (pornographic) sites  
- Added ad-blocking functionality (ads, popups, tracking scripts)

### 📅 [2025-09-10]  
- Add new ports for VMESS & VLESS.
- Support custom paths or no path for a specific port.
- Remove NetGuard, Use Default host blocker
- Remove Xray multi-path on ports 443 and 80

### 📅 2025-09-11
- Added OpenVPN support (TCP / UDP / SSL)
- Added Squid Proxy (3128 / 8080)
- Added OHP (Open HTTP Puncher) over TCP

### 📅 2025-09-12
- Added support for ZIVPN panel
- Added support for SlowDNS

### 📅 2025-09-13
- Fixed bug in SSH WebSocket
- Fixed bug in SlowDNS
- Added support for UDP Custom
- Added auto delete expiry account

### 📅 2025-09-16
- Updated from stunnel4 to stunnel5
