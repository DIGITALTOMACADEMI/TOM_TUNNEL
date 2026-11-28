"""UDP REQUEST (port 65535) pour le bot TOM_TUNNEL.

Ce module partage exactement la même base de comptes et le même service que
le menu Bash `udprequest` (menu/udprequest.sh) :
  - base       : /etc/udp-request/users.db   (« utilisateur  expiration  création »)
  - service    : udp-request  (udp-custom sur le port 65535/udp)
  - comptes    : vrais utilisateurs Linux (shell /bin/false, mot de passe, expiration)
Un compte créé dans le bot apparaît donc dans le menu, et inversement.
"""

import html
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import psutil

PORT = 65535
DB_DIR = Path("/etc/udp-request")
DB_FILE = DB_DIR / "users.db"
SETUP_CMDS = ("/usr/local/sbin/udprequest", "/usr/bin/udprequest")
USER_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}$")


def _esc(v):
    return html.escape(str(v if v is not None else ""), quote=False)


def _run(args, input_text=None, timeout=30):
    try:
        return subprocess.run(
            args,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _valid_user(user):
    return bool(USER_RE.fullmatch((user or "").strip()))


def _valid_password(password):
    return (
        bool(password)
        and len(password) <= 128
        and ":" not in password
        and not re.search(r"\s", password)
    )


def _valid_days(days):
    try:
        n = int(str(days).strip())
        return n if 1 <= n <= 36500 else None
    except (TypeError, ValueError):
        return None


def _sys_user_exists(user):
    r = _run(["id", "--", user], timeout=5)
    return bool(r and r.returncode == 0)


# ───────────────────────── Base de comptes ─────────────────────────

def _read_db():
    """Retourne une liste de [user, expiry, created]."""
    rows = []
    try:
        for line in DB_FILE.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and _valid_user(parts[0]):
                rows.append([parts[0], parts[1], parts[2] if len(parts) > 2 else ""])
    except OSError:
        pass
    return rows


def _write_db(rows):
    DB_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DB_FILE.with_suffix(".tmp")
    tmp.write_text(
        "".join(f"{u} {e} {c}".rstrip() + "\n" for u, e, c in rows),
        encoding="utf-8",
    )
    os.chmod(tmp, 0o600)
    os.replace(tmp, DB_FILE)


def _find(user):
    for row in _read_db():
        if row[0] == user:
            return row
    return None


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def _status(user, expiry):
    if not expiry or expiry < _today() or not _sys_user_exists(user):
        return "Expiré"
    return "Actif"


# ───────────────────────── Service / IP ─────────────────────────

def _port_listening():
    for c in psutil.net_connections(kind="udp"):
        if c.laddr and c.laddr.port == PORT:
            return True
    return False


def _ensure_service():
    """Installe/vérifie UDP-Custom via le script partagé du menu."""
    for cmd in SETUP_CMDS:
        if os.access(cmd, os.X_OK):
            r = _run([cmd, "--setup"], timeout=90)
            if r and r.returncode == 0:
                return True, ""
            err = ((r.stdout + r.stderr).strip() if r else "délai dépassé")
            return False, err[-300:] or "échec du setup"
    return False, "script /usr/local/sbin/udprequest introuvable (mettez à jour via le menu)."


def _public_ip():
    for url in (
        "https://ipv4.icanhazip.com",
        "https://api.ipify.org",
        "https://checkip.amazonaws.com",
    ):
        r = _run(["curl", "-4", "-fsS", "--max-time", "5", url], timeout=8)
        ip = (r.stdout.strip() if r and r.returncode == 0 else "")
        if re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}", ip):
            return ip
    return "N/A"


# ───────────────────────── Actions ─────────────────────────

def create_udprequest_account(user, password, days, created_by_id=None):
    user = str(user or "").strip()
    password = str(password or "")

    if not _valid_user(user):
        return False, (
            "❌ Nom d'utilisateur invalide "
            "(minuscules, chiffres, _ . - ; 32 caractères max)."
        )
    if not _valid_password(password):
        return False, (
            "❌ Mot de passe invalide : ni espaces, ni « : », "
            "128 caractères max."
        )
    n = _valid_days(days)
    if n is None:
        return False, "❌ La durée doit être comprise entre 1 et 36500 jours."
    if _find(user) or _sys_user_exists(user):
        return False, f"❌ Le nom <code>{_esc(user)}</code> existe déjà."

    expiry = (datetime.now() + timedelta(days=n)).strftime("%Y-%m-%d")

    r = _run(["useradd", "-e", expiry, "-s", "/bin/false", "-M", user], timeout=15)
    if not r or r.returncode != 0:
        return False, "❌ Impossible de créer l'utilisateur Linux."
    r = _run(["chpasswd"], input_text=f"{user}:{password}\n", timeout=15)
    if not r or r.returncode != 0:
        _run(["userdel", "-f", user], timeout=15)
        return False, "❌ Impossible de définir le mot de passe."

    rows = _read_db()
    rows.append([user, expiry, _today()])
    _write_db(rows)

    ok, err = _ensure_service()
    ip = _public_ip()

    text = (
        "Nom d'utilisateur :\n"
        f"<code>{_esc(user)}</code>\n\n"
        "Mot de passe :\n"
        f"<code>{_esc(password)}</code>\n\n"
        "Adresse IP du serveur :\n"
        f"<code>{_esc(ip)}</code>\n\n"
        f"Port: <code>{PORT}</code>\n\n"
        f"📅 Valable jusqu'au : <code>{expiry}</code>"
    )
    if not ok:
        text += (
            "\n\n⚠️ Compte créé, mais le service UDP Request n'est pas "
            f"opérationnel : <code>{_esc(err)}</code>"
        )
    return True, text


def renew_udprequest_account(user, days):
    user = str(user or "").strip()
    if not _valid_user(user):
        return False, "❌ Nom d'utilisateur invalide."
    n = _valid_days(days)
    if n is None:
        return False, "❌ Durée invalide (1 à 36500 jours)."

    rows = _read_db()
    row = next((r for r in rows if r[0] == user), None)
    if not row:
        return False, (
            f"❌ Compte UDP Request <code>{_esc(user)}</code> introuvable."
        )

    old_exp = row[1]
    try:
        base = datetime.strptime(old_exp, "%Y-%m-%d")
        if base.strftime("%Y-%m-%d") < _today():
            base = datetime.now()
    except ValueError:
        base = datetime.now()
    new_exp = (base + timedelta(days=n)).strftime("%Y-%m-%d")

    if not _sys_user_exists(user):
        return False, (
            f"❌ Le compte Linux <code>{_esc(user)}</code> a été purgé après "
            "expiration. Supprimez-le puis recréez-le (avec un mot de passe)."
        )

    r = _run(["chage", "-E", new_exp, user], timeout=15)
    if not r or r.returncode != 0:
        return False, "❌ Impossible de modifier l'expiration du compte Linux."
    _run(["usermod", "-U", user], timeout=15)

    row[1] = new_exp
    _write_db(rows)
    _ensure_service()

    return True, (
        "✅ <b>UDP REQUEST RENOUVELÉ</b>\n"
        f"👤 <code>{_esc(user)}</code>\n"
        f"📅 <code>{_esc(old_exp)}</code> → <code>{new_exp}</code>"
    )


def delete_udprequest_account(user):
    user = str(user or "").strip()
    if not _valid_user(user):
        return False, "❌ Nom d'utilisateur invalide."

    rows = _read_db()
    # Sécurité : on ne supprime que les comptes créés via UDP Request
    if not any(r[0] == user for r in rows):
        return False, (
            f"❌ Compte UDP Request <code>{_esc(user)}</code> introuvable."
        )

    if _sys_user_exists(user):
        _run(["pkill", "-KILL", "-u", user], timeout=10)
        _run(["userdel", "-f", user], timeout=15)

    _write_db([r for r in rows if r[0] != user])
    return True, f"🗑️ <b>Compte UDP Request <code>{_esc(user)}</code> supprimé.</b>"


def get_udprequest_usernames():
    return sorted(r[0] for r in _read_db())


def get_udprequest_account_details(user):
    user = str(user or "").strip()
    if not _valid_user(user):
        return False, "❌ Nom d'utilisateur invalide."
    row = _find(user)
    if not row:
        return False, (
            f"❌ Compte UDP Request <code>{_esc(user)}</code> introuvable."
        )
    status = _status(user, row[1])
    icon = "🟢" if status == "Actif" else "🔴"
    return True, (
        "┏━━━━━━━━━━━━━━━━━━━━━━━━━━┓\n"
        "┃ <b>UDP REQUEST ACCOUNT</b>\n"
        "┗━━━━━━━━━━━━━━━━━━━━━━━━━━┛\n"
        f"👤 <b>Username:</b> <code>{_esc(user)}</code>\n"
        f"📅 <b>Expiry:</b> <code>{_esc(row[1])}</code>\n"
        f"{icon} <b>Status:</b> {status}\n"
        f"🖥️ <b>IP:</b> <code>{_esc(_public_ip())}</code>\n"
        f"📡 <b>Port:</b> <code>{PORT}/UDP</code>"
    )


def list_udprequest_accounts():
    rows = sorted(_read_db())
    if not rows:
        return "📋 Aucun compte UDP Request trouvé."
    lines = ["📋 <b>LISTE DES COMPTES UDP REQUEST</b>", ""]
    for user, exp, _ in rows:
        status = _status(user, exp)
        icon = "🟢" if status == "Actif" else "🔴"
        lines.append(
            f"{icon} <code>{_esc(user)}</code> | "
            f"Exp: <code>{_esc(exp)}</code> | {status}"
        )
    lines.append(f"\n📊 <b>Total:</b> {len(rows)}")
    return "\n".join(lines)


def get_online_users():
    """Affiche l'état réel du service UDP; pas de faux décompte SSH."""
    active = _run(["systemctl", "is-active", "--quiet", "udp-request"], timeout=5)
    listening = _port_listening()
    if active and active.returncode == 0 and listening:
        return (
            "📶 <b>UDP REQUEST — ÉTAT DU SERVICE</b>\n\n"
            "🟢 Service : <b>ACTIF</b>\n"
            f"📡 Port : <code>{PORT}/UDP-Custom/UDP</code>\n"
            "🟢 Écoute UDP locale : <b>confirmée</b>\n\n"
            "ℹ️ Le moteur actuel ne fournit pas de compteur fiable des sessions "
            "par utilisateur. Aucun faux nombre de clients n'est affiché."
        )
    return (
        "📶 <b>UDP REQUEST — ÉTAT DU SERVICE</b>\n\n"
        "🔴 Service ou écoute UDP indisponible.\n"
        "Consultez <code>journalctl -u udp-request -n 30</code>."
    )
