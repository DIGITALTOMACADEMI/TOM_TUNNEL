import html
import json
import logging
import os
import subprocess
import sys
import threading
import time

import telebot
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from modules import admin_core, ssh_core, system_core, udprequest_core, xray_core, zivpn_core

CONFIG_FILE = "/etc/tom_tunnel_bot/config.json"
STATE_FILE = "/etc/tom_tunnel_bot/state.json"
MENU_IMAGE_URL = "https://github.com/user-attachments/assets/3283223c-3cef-4f66-89b8-c061027fb12e"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("TOM_TUNNEL_BOT")


def load_config():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


config = load_config()
if not config.get("bot_token") or config.get("super_admin") is None:
    raise SystemExit("Configuration Telegram absente ou invalide : /etc/tom_tunnel_bot/config.json")

bot = telebot.TeleBot(config["bot_token"], parse_mode=None)

B = InlineKeyboardButton
SEP = "━━━━━━━━━━━━━━━━━━"
ICONS = {"ssh": "📡", "vmess": "🛡️", "vless": "🛡️",
         "trojan": "🔥", "socks": "🔌", "zivpn": "📱", "udprequest": "📶"}


# ───────────────────────── ÉTAT DU BOT (utilisateurs, maintenance) ─────────────────────────

_state_lock = threading.Lock()
_pending_announce = {}


def _load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = {}
    data.setdefault("users", [])
    data.setdefault("maintenance", False)
    return data


def _save_state(data):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, STATE_FILE)


def register_user(user_id):
    try:
        uid = int(user_id)
        with _state_lock:
            st = _load_state()
            if uid not in st["users"]:
                st["users"].append(uid)
                _save_state(st)
    except Exception as exc:
        log.warning("register_user: %s", exc)


def is_maintenance():
    with _state_lock:
        return bool(_load_state().get("maintenance"))


def toggle_maintenance():
    with _state_lock:
        st = _load_state()
        st["maintenance"] = not st["maintenance"]
        _save_state(st)
        return st["maintenance"]


def _recipients():
    with _state_lock:
        ids = set(_load_state()["users"])
    cfg = admin_core.get_config()
    if cfg.get("super_admin") is not None:
        ids.add(int(cfg["super_admin"]))
    for key in ("admins", "super_admins"):
        for a in cfg.get(key, []):
            try:
                ids.add(int(a))
            except (TypeError, ValueError):
                pass
    return sorted(ids)


# ───────────────────────── DROITS ─────────────────────────

def _is_super(user_id):
    try:
        return bool(admin_core.is_super_admin(int(user_id)))
    except Exception:
        return False


def is_admin(user_id):
    cfg = admin_core.get_config()
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    is_sup = uid == cfg.get("super_admin") or uid in cfg.get("super_admins", [])
    if is_maintenance() and not is_sup:
        return False
    return is_sup or uid in cfg.get("admins", [])


def _safe(v):
    return html.escape(str(v or ""), quote=False)


# ───────────────────────── STYLE DES MENUS ─────────────────────────

def home_markup(user_id=None):
    m = InlineKeyboardMarkup()
    m.row(B("📡 SSH / WS", callback_data="menu_ssh"),
          B("📱 ZIVPN", callback_data="menu_zivpn"))
    m.row(B("🛡️ VMESS", callback_data="menu_vmess"),
          B("🛡️ VLESS", callback_data="menu_vless"))
    m.row(B("🔥 TROJAN", callback_data="menu_trojan"),
          B("🔌 SOCKS", callback_data="menu_socks"))
    m.row(B("📶 UDP REQUEST", callback_data="menu_udprequest"))
    m.row(B("📊 Statut VPS", callback_data="menu_status"),
          B("🧹 Nettoyer logs", callback_data="menu_log"))
    m.row(B("👑 Administrateurs", callback_data="menu_admins"))
    if user_id is not None and _is_super(user_id):
        m.row(B("⚡ SUPER ADMIN", callback_data="menu_super"))
    m.row(B("🔄 Redémarrer le VPS", callback_data="action_reboot"))
    return m


def protocol_markup(proto):
    m = InlineKeyboardMarkup()
    m.row(B("➕ Créer", callback_data=f"add_{proto}"),
          B("🔄 Renouveler", callback_data=f"renew_{proto}"))
    m.row(B("🗑️ Supprimer", callback_data=f"del_{proto}"),
          B("📋 Liste", callback_data=f"list_{proto}"))
    if proto == "ssh":
        m.row(B("🔒 Verrouiller", callback_data="lock_ssh"),
              B("🔓 Déverrouiller", callback_data="unlock_ssh"))
    if proto == "udprequest":
        m.row(B("👥 En ligne", callback_data="online_udprequest"))
    m.row(B("🏠 Accueil", callback_data="action_home"))
    return m


def _answer(call, text=None):
    try:
        bot.answer_callback_query(call.id, text or "")
    except Exception:
        pass


def _show(call, text, markup):
    _answer(call)
    try:
        if call.message.content_type == "photo":
            bot.delete_message(call.message.chat.id, call.message.message_id)
            bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=markup)
        else:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id,
                                  parse_mode="HTML", reply_markup=markup)
    except Exception:
        bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=markup)


def _send_home(chat_id):
    caption = (
        "<b>╔══════════════════╗\n"
        "   💻 TOM_TUNNEL SERVER\n"
        "╚══════════════════╝</b>\n\n"
        "🟢 <i>Panneau de contrôle actif</i>\n"
        f"{SEP}\n"
        "▸ Sélectionnez un module ci-dessous"
    )
    try:
        bot.send_photo(chat_id, MENU_IMAGE_URL, caption=caption,
                       parse_mode="HTML", reply_markup=home_markup(chat_id))
    except Exception:
        bot.send_message(chat_id, caption, parse_mode="HTML", reply_markup=home_markup(chat_id))


def _ask(chat_id, prompt, handler, *args):
    msg = bot.send_message(chat_id, prompt, parse_mode="HTML")
    bot.register_next_step_handler(msg, handler, *args)


def _result(message, result):
    try:
        ok, text = result
    except Exception as exc:
        text = f"❌ Erreur interne : <code>{_safe(exc)}</code>"
    bot.send_message(message.chat.id, str(text), parse_mode="HTML", reply_markup=home_markup(message.chat.id))


@bot.message_handler(commands=["start"])
def start(message):
    register_user(message.from_user.id)
    if not is_admin(message.from_user.id):
        if is_maintenance():
            bot.reply_to(message, "🛠️ Bot en maintenance. Réessayez plus tard.")
        else:
            bot.reply_to(message, "⛔ Accès refusé.")
        return
    _send_home(message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "action_home")
def home(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    try:
        bot.delete_message(c.message.chat.id, c.message.message_id)
    except Exception:
        pass
    _send_home(c.message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data in {"menu_ssh", "menu_vmess", "menu_vless", "menu_trojan", "menu_socks", "menu_zivpn", "menu_udprequest"})
def protocol_menu(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c, "📡 Ouverture...")
    proto = c.data.split("_", 1)[1]
    _show(c,
          f"<b>{ICONS.get(proto, '📡')} MODULE {proto.upper()}</b>\n"
          f"{SEP}\n"
          f"▸ Choisissez une action :",
          protocol_markup(proto))


# ───────────────────────── SSH ─────────────────────────

@bot.callback_query_handler(func=lambda c: c.data == "add_ssh")
def add_ssh(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Nom d'utilisateur SSH :</b>", _ssh_user, c.from_user.id)


def _ssh_user(m, creator):
    text = (m.text or "").strip()
    if not text:
        bot.send_message(m.chat.id, "❌ Nom vide.", reply_markup=home_markup(m.chat.id))
        return
    _ask(m.chat.id, "🔑 <b>Mot de passe SSH :</b>", _ssh_pass, text, creator)


def _ssh_pass(m, user, creator):
    password = m.text or ""
    _ask(m.chat.id, "⏳ <b>Durée en jours :</b>", _ssh_days, user, password, creator)


def _ssh_days(m, user, password, creator):
    _result(m, ssh_core.create_ssh_account(user, password, (m.text or "").strip(), creator))


@bot.callback_query_handler(func=lambda c: c.data == "renew_ssh")
def renew_ssh(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur SSH :</b>", _ssh_renew_user)


def _ssh_renew_user(m):
    _ask(m.chat.id, "⏳ <b>Jours à ajouter :</b>", _ssh_renew_days, (m.text or "").strip())


def _ssh_renew_days(m, user):
    _result(m, ssh_core.renew_ssh_account(user, (m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data == "del_ssh")
def del_ssh(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur SSH à supprimer :</b>", _ssh_delete)


def _ssh_delete(m):
    _result(m, ssh_core.delete_ssh_account((m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data in {"lock_ssh", "unlock_ssh"})
def lock_ssh(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur SSH :</b>", _ssh_lock, c.data)


def _ssh_lock(m, action):
    user = (m.text or "").strip()
    result = ssh_core.lock_ssh_account(user) if action == "lock_ssh" else ssh_core.unlock_ssh_account(user)
    _result(m, result)


@bot.callback_query_handler(func=lambda c: c.data == "list_ssh")
def list_ssh(c):
    if not is_admin(c.from_user.id):
        return
    users = ssh_core.get_ssh_usernames()
    m = InlineKeyboardMarkup(row_width=1)
    for user in users:
        m.add(B(f"👤 {user}", callback_data=f"view_ssh_{user}"))
    m.add(B("🏠 Accueil", callback_data="action_home"))
    _show(c, "📋 <b>COMPTES SSH</b>\nSélectionnez un compte :" if users else "📋 Aucun compte SSH trouvé.", m)


@bot.callback_query_handler(func=lambda c: c.data.startswith("view_ssh_"))
def view_ssh(c):
    if not is_admin(c.from_user.id):
        return
    user = c.data[len("view_ssh_"):]
    ok, text = ssh_core.get_ssh_account_details(user)
    m = InlineKeyboardMarkup()
    m.row(B("🔙 Liste", callback_data="list_ssh"),
          B("🏠 Accueil", callback_data="action_home"))
    _show(c, text, m)


# ───────────────────────── XRAY ─────────────────────────

XRAY_PROTOCOLS = {"vless", "vmess", "trojan", "socks"}


def _proto_from_callback(c):
    return c.data.split("_", 1)[1]


@bot.callback_query_handler(func=lambda c: c.data in {"add_vless", "add_vmess", "add_trojan", "add_socks"})
def add_xray(c):
    if not is_admin(c.from_user.id):
        return
    proto = _proto_from_callback(c)
    _answer(c)
    _ask(c.message.chat.id, f"👤 <b>Nom d'utilisateur {proto.upper()} :</b>", _xray_user, proto, c.from_user.id)


def _xray_user(m, proto, creator):
    _ask(m.chat.id, "⏳ <b>Durée en jours :</b>", _xray_days, (m.text or "").strip(), proto, creator)


def _xray_days(m, user, proto, creator):
    _result(m, xray_core.create_xray_account(proto, user, (m.text or "").strip(), creator))


@bot.callback_query_handler(func=lambda c: c.data in {"renew_vless", "renew_vmess", "renew_trojan", "renew_socks"})
def renew_xray(c):
    if not is_admin(c.from_user.id):
        return
    proto = _proto_from_callback(c)
    _answer(c)
    _ask(c.message.chat.id, f"👤 <b>Utilisateur {proto.upper()} :</b>", _xray_renew_user, proto)


def _xray_renew_user(m, proto):
    _ask(m.chat.id, "⏳ <b>Jours à ajouter :</b>", _xray_renew_days, proto, (m.text or "").strip())


def _xray_renew_days(m, proto, user):
    _result(m, xray_core.renew_xray_account(proto, user, (m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data in {"del_vless", "del_vmess", "del_trojan", "del_socks"})
def del_xray(c):
    if not is_admin(c.from_user.id):
        return
    proto = _proto_from_callback(c)
    _answer(c)
    _ask(c.message.chat.id, f"👤 <b>Utilisateur {proto.upper()} à supprimer :</b>", _xray_delete, proto)


def _xray_delete(m, proto):
    _result(m, xray_core.delete_xray_account(proto, (m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data in {"list_vless", "list_vmess", "list_trojan", "list_socks"})
def list_xray(c):
    if not is_admin(c.from_user.id):
        return
    proto = _proto_from_callback(c)
    users = xray_core.get_xray_usernames(proto)
    m = InlineKeyboardMarkup(row_width=1)
    for user in users:
        m.add(B(f"👤 {user}", callback_data=f"view_{proto}_{user}"))
    m.add(B("🏠 Accueil", callback_data="action_home"))
    _show(c, f"📋 <b>COMPTES {proto.upper()}</b>\nSélectionnez un compte :" if users else f"📋 Aucun compte {proto.upper()} trouvé.", m)


@bot.callback_query_handler(func=lambda c: any(c.data.startswith(f"view_{p}_") for p in XRAY_PROTOCOLS))
def view_xray(c):
    if not is_admin(c.from_user.id):
        return
    _, proto, user = c.data.split("_", 2)
    ok, text = xray_core.get_xray_account_details(proto, user)
    m = InlineKeyboardMarkup()
    m.row(B("🔙 Liste", callback_data=f"list_{proto}"),
          B("🏠 Accueil", callback_data="action_home"))
    _show(c, text, m)


# ───────────────────────── ZIVPN ─────────────────────────

@bot.callback_query_handler(func=lambda c: c.data == "add_zivpn")
def add_zivpn(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Nom d'utilisateur ZIVPN :</b>", _z_user, c.from_user.id)


def _z_user(m, creator):
    _ask(m.chat.id, "🔑 <b>Mot de passe ZIVPN :</b>", _z_pass, (m.text or "").strip(), creator)


def _z_pass(m, user, creator):
    _ask(m.chat.id, "⏳ <b>Durée en jours :</b>", _z_days, user, m.text or "", creator)


def _z_days(m, user, password, creator):
    _result(m, zivpn_core.create_zivpn_account(user, password, (m.text or "").strip(), creator))


@bot.callback_query_handler(func=lambda c: c.data == "renew_zivpn")
def renew_zivpn(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur ZIVPN :</b>", _z_renew_user)


def _z_renew_user(m):
    _ask(m.chat.id, "⏳ <b>Jours à ajouter :</b>", _z_renew_days, (m.text or "").strip())


def _z_renew_days(m, user):
    _result(m, zivpn_core.renew_zivpn_account(user, (m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data == "del_zivpn")
def del_zivpn(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur ZIVPN à supprimer :</b>", _z_delete)


def _z_delete(m):
    _result(m, zivpn_core.delete_zivpn_account((m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data == "list_zivpn")
def list_zivpn(c):
    if not is_admin(c.from_user.id):
        return
    users = zivpn_core.get_zivpn_usernames()
    m = InlineKeyboardMarkup(row_width=1)
    for user in users:
        m.add(B(f"👤 {user}", callback_data=f"view_zivpn_{user}"))
    m.add(B("🏠 Accueil", callback_data="action_home"))
    _show(c, "📋 <b>COMPTES ZIVPN</b>\nSélectionnez un compte :" if users else "📋 Aucun compte ZIVPN trouvé.", m)


@bot.callback_query_handler(func=lambda c: c.data.startswith("view_zivpn_"))
def view_zivpn(c):
    if not is_admin(c.from_user.id):
        return
    user = c.data[len("view_zivpn_"):]
    ok, text = zivpn_core.get_zivpn_account_details(user)
    m = InlineKeyboardMarkup()
    m.row(B("🔙 Liste", callback_data="list_zivpn"),
          B("🏠 Accueil", callback_data="action_home"))
    _show(c, text, m)


# ───────────────────────── UDP REQUEST ─────────────────────────

@bot.callback_query_handler(func=lambda c: c.data == "add_udprequest")
def add_udprequest(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Nom d'utilisateur UDP REQUEST :</b>", _u_user, c.from_user.id)


def _u_user(m, creator):
    _ask(m.chat.id, "🔑 <b>Mot de passe UDP REQUEST :</b>", _u_pass, (m.text or "").strip(), creator)


def _u_pass(m, user, creator):
    _ask(m.chat.id, "⏳ <b>Durée de validité (jours) :</b>", _u_days, user, m.text or "", creator)


def _u_days(m, user, password, creator):
    _result(m, udprequest_core.create_udprequest_account(user, password, (m.text or "").strip(), creator))


@bot.callback_query_handler(func=lambda c: c.data == "renew_udprequest")
def renew_udprequest(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur UDP REQUEST :</b>", _u_renew_user)


def _u_renew_user(m):
    _ask(m.chat.id, "⏳ <b>Jours à ajouter :</b>", _u_renew_days, (m.text or "").strip())


def _u_renew_days(m, user):
    _result(m, udprequest_core.renew_udprequest_account(user, (m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data == "del_udprequest")
def del_udprequest(c):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, "👤 <b>Utilisateur UDP REQUEST à supprimer :</b>", _u_delete)


def _u_delete(m):
    _result(m, udprequest_core.delete_udprequest_account((m.text or "").strip()))


@bot.callback_query_handler(func=lambda c: c.data == "list_udprequest")
def list_udprequest(c):
    if not is_admin(c.from_user.id):
        return
    users = udprequest_core.get_udprequest_usernames()
    m = InlineKeyboardMarkup(row_width=1)
    for user in users:
        m.add(B(f"👤 {user}", callback_data=f"view_udprequest_{user}"))
    m.add(B("🏠 Accueil", callback_data="action_home"))
    _show(c, udprequest_core.list_udprequest_accounts() + "\n\nSélectionnez un compte :" if users
          else "📋 Aucun compte UDP Request trouvé.", m)


@bot.callback_query_handler(func=lambda c: c.data.startswith("view_udprequest_"))
def view_udprequest(c):
    if not is_admin(c.from_user.id):
        return
    user = c.data[len("view_udprequest_"):]
    ok, text = udprequest_core.get_udprequest_account_details(user)
    m = InlineKeyboardMarkup()
    m.row(B("🔙 Liste", callback_data="list_udprequest"),
          B("🏠 Accueil", callback_data="action_home"))
    _show(c, text, m)


@bot.callback_query_handler(func=lambda c: c.data == "online_udprequest")
def online_udprequest(c):
    if not is_admin(c.from_user.id):
        return
    m = InlineKeyboardMarkup()
    m.row(B("🔄 Actualiser", callback_data="online_udprequest"),
          B("🔙 Module", callback_data="menu_udprequest"))
    m.row(B("🏠 Accueil", callback_data="action_home"))
    _show(c, udprequest_core.get_online_users(), m)


# ───────────────────────── SYSTÈME ─────────────────────────

def _back_home_markup():
    m = InlineKeyboardMarkup()
    m.add(B("🏠 Accueil", callback_data="action_home"))
    return m


@bot.callback_query_handler(func=lambda c: c.data == "menu_status")
def status(c):
    if not is_admin(c.from_user.id):
        return
    _show(c, system_core.get_vps_status(), _back_home_markup())


@bot.callback_query_handler(func=lambda c: c.data == "menu_log")
def logs(c):
    if not is_admin(c.from_user.id):
        return
    _show(c, system_core.clean_system_logs(), _back_home_markup())


@bot.callback_query_handler(func=lambda c: c.data == "action_reboot")
def reboot(c):
    if not admin_core.is_super_admin(c.from_user.id):
        _answer(c, "⛔ Super Admin uniquement.")
        return
    _answer(c, "♻️ Reboot...")
    bot.send_message(c.message.chat.id, "♻️ <b>Reboot VPS lancé.</b>", parse_mode="HTML")
    subprocess.Popen(["systemctl", "reboot"])


 # ───────────────────────── ADMINS ─────────────────────────

@bot.callback_query_handler(func=lambda c: c.data == "menu_admins")
def admins(c):
    if not is_admin(c.from_user.id):
        return
    m = InlineKeyboardMarkup()
    m.row(B("📋 Liste", callback_data="list_admins"))
    if admin_core.is_super_admin(c.from_user.id):
        m.row(B("➕ Ajouter", callback_data="req_add_admin"),
              B("❌ Supprimer", callback_data="req_del_admin"))
        m.row(B("👑 Promouvoir", callback_data="req_promote_admin"))
    m.row(B("🏠 Accueil", callback_data="action_home"))
    _show(c, admin_core.list_admins(), m)


@bot.callback_query_handler(func=lambda c: c.data == "list_admins")
def list_admins(c):
    if not is_admin(c.from_user.id):
        return
    m = InlineKeyboardMarkup()
    m.add(B("🔙 Admins", callback_data="menu_admins"))
    _show(c, admin_core.list_admins(), m)


def _admin_id_prompt(c, prompt, handler):
    if not is_admin(c.from_user.id):
        return
    _answer(c)
    _ask(c.message.chat.id, prompt, handler, c.from_user.id)


@bot.callback_query_handler(func=lambda c: c.data == "req_add_admin")
def req_add_admin(c):
    _admin_id_prompt(c, "👤 <b>ID Telegram du nouvel admin :</b>", _process_add_admin)


def _process_add_admin(m, requester):
    target = (m.text or "").strip()
    if not target.isdigit():
        bot.send_message(m.chat.id, "❌ ID invalide.", reply_markup=home_markup(m.chat.id))
        return
    if admin_core.is_super_admin(requester):
        _result(m, admin_core.approve_new_admin(int(target)))
        return
    cfg = admin_core.get_config()
    super_id = cfg.get("super_admin")
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(B("✅ Approuver", callback_data=f"adm:add:{target}:{requester}"),
               B("❌ Refuser", callback_data=f"adm:cancel:{target}:{requester}"))
    bot.send_message(m.chat.id, "⏳ Demande envoyée au Super Admin.", reply_markup=home_markup(m.chat.id))
    bot.send_message(super_id,
                     f"⚠️ <b>DEMANDE ADMIN</b>\n\nAdmin <code>{requester}</code> demande l'ajout de <code>{target}</code>.",
                     parse_mode="HTML", reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data == "req_del_admin")
def req_del_admin(c):
    _admin_id_prompt(c, "👤 <b>ID Telegram à révoquer :</b>", _process_del_admin)


def _process_del_admin(m, requester):
    target = (m.text or "").strip()
    if not target.isdigit():
        bot.send_message(m.chat.id, "❌ ID invalide.", reply_markup=home_markup(m.chat.id))
        return
    if admin_core.is_super_admin(requester):
        _result(m, admin_core.remove_admin(int(target)))
        return
    super_id = admin_core.get_config().get("super_admin")
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(B("✅ Révoquer", callback_data=f"adm:revoke:{target}:{requester}"),
               B("❌ Annuler", callback_data=f"adm:cancel:{target}:{requester}"))
    bot.send_message(m.chat.id, "⏳ Demande envoyée au Super Admin.", reply_markup=home_markup(m.chat.id))
    bot.send_message(super_id,
                     f"⚠️ <b>DEMANDE RÉVOCATION</b>\n\nAdmin <code>{requester}</code> demande la révocation de <code>{target}</code>.",
                     parse_mode="HTML", reply_markup=markup)


@bot.callback_query_handler(func=lambda c: c.data == "req_promote_admin")
def req_promote(c):
    if not admin_core.is_super_admin(c.from_user.id):
        _answer(c, "⛔ Super Admin uniquement.")
        return
    _answer(c)
    _ask(c.message.chat.id, "👑 <b>ID Telegram à promouvoir :</b>", _process_promote)


def _process_promote(m):
    target = (m.text or "").strip()
    _result(m, admin_core.promote_admin_to_supreme(int(target)) if target.isdigit() else (False, "❌ ID invalide."))


@bot.callback_query_handler(func=lambda c: c.data.startswith("adm:"))
def admin_approval(c):
    if not admin_core.is_super_admin(c.from_user.id):
        _answer(c, "⛔ Super Admin uniquement.")
        return
    parts = c.data.split(":")
    if len(parts) != 4:
        _answer(c, "❌ Requête invalide.")
        return
    action, target, requester = parts[1], parts[2], parts[3]
    _answer(c)
    if action == "add":
        result = admin_core.approve_new_admin(target)
        text = "✅ Admin ajouté." if result[0] else f"❌ {result[1]}"
    elif action == "revoke":
        result = admin_core.remove_admin(target)
        text = "✅ Admin révoqué." if result[0] else f"❌ {result[1]}"
    else:
        text = "ℹ️ Demande annulée."
    try:
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
    except Exception:
        pass
    bot.send_message(c.message.chat.id, text, parse_mode="HTML")
    try:
        bot.send_message(int(requester), text, parse_mode="HTML", reply_markup=home_markup(int(requester)))
    except Exception:
        pass


# ───────────────────────── SUPER ADMIN UNIQUEMENT ─────────────────────────

SUPER_ONLY = "⛔ Super Admin uniquement."


def super_markup():
    maint = "🔴 ON" if is_maintenance() else "🟢 OFF"
    m = InlineKeyboardMarkup()
    m.row(B("📢 Annonce à tous", callback_data="sa_announce"),
          B("📩 Message direct", callback_data="sa_dm"))
    m.row(B("📈 Statistiques", callback_data="sa_stats"),
          B(f"🛠️ Maintenance : {maint}", callback_data="sa_maint"))
    m.row(B("♻️ Redémarrer le bot", callback_data="sa_restart"))
    m.row(B("🏠 Accueil", callback_data="action_home"))
    return m


def _super_text():
    return (
        "<b>⚡ ESPACE SUPER ADMIN</b>\n"
        f"{SEP}\n"
        "▸ Outils réservés au Super Admin :"
    )


def _announce_format(text):
    return (
        "<b>📢 ANNONCE</b>\n"
        f"{SEP}\n"
        f"{_safe(text)}\n"
        f"{SEP}\n"
        "<i>— TOM_TUNNEL</i>"
    )


def _broadcast(text, targets):
    sent = failed = 0
    for uid in targets:
        try:
            bot.send_message(uid, text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        time.sleep(0.05)
    return sent, failed


@bot.callback_query_handler(func=lambda c: c.data == "menu_super")
def menu_super(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    _show(c, _super_text(), super_markup())


# --- Annonce à tous ---

@bot.callback_query_handler(func=lambda c: c.data == "sa_announce")
def sa_announce(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    _answer(c)
    _ask(c.message.chat.id, "📢 <b>Écrivez le message d'annonce :</b>", _sa_announce_text)


def _sa_announce_text(m):
    if not _is_super(m.from_user.id):
        return
    text = (m.text or "").strip()
    if not text:
        bot.send_message(m.chat.id, "❌ Message vide.", reply_markup=super_markup())
        return
    if len(text) > 3500:
        bot.send_message(m.chat.id, "❌ Message trop long (3500 caractères max).", reply_markup=super_markup())
        return
    _pending_announce[m.from_user.id] = text
    kb = InlineKeyboardMarkup()
    kb.row(B("✅ Envoyer", callback_data="sa_send"),
           B("❌ Annuler", callback_data="sa_cancel"))
    bot.send_message(
        m.chat.id,
        f"👁️ <b>APERÇU</b>\n{SEP}\n{_announce_format(text)}\n{SEP}\n"
        f"👥 Destinataires : <b>{len(_recipients())}</b>",
        parse_mode="HTML", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data in {"sa_send", "sa_cancel"})
def sa_send(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    text = _pending_announce.pop(c.from_user.id, None)
    try:
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=None)
    except Exception:
        pass
    if c.data == "sa_cancel":
        _answer(c, "Annulé")
        bot.send_message(c.message.chat.id, "ℹ️ Annonce annulée.", reply_markup=super_markup())
        return
    if not text:
        _answer(c, "Aucune annonce en attente.")
        return
    _answer(c, "📤 Envoi en cours...")
    bot.send_message(c.message.chat.id, "⏳ <b>Envoi en cours...</b>", parse_mode="HTML")
    sent, failed = _broadcast(_announce_format(text), _recipients())
    bot.send_message(
        c.message.chat.id,
        f"✅ <b>Annonce envoyée</b>\n{SEP}\n📨 Réussis : <b>{sent}</b>\n⚠️ Échecs : <b>{failed}</b>",
        parse_mode="HTML", reply_markup=super_markup())


# --- Message direct ---

@bot.callback_query_handler(func=lambda c: c.data == "sa_dm")
def sa_dm(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    _answer(c)
    _ask(c.message.chat.id, "📩 <b>ID Telegram du destinataire :</b>", _sa_dm_id)


def _sa_dm_id(m):
    if not _is_super(m.from_user.id):
        return
    target = (m.text or "").strip()
    if not target.isdigit():
        bot.send_message(m.chat.id, "❌ ID invalide.", reply_markup=super_markup())
        return
    _ask(m.chat.id, "✏️ <b>Écrivez votre message :</b>", _sa_dm_text, int(target))


def _sa_dm_text(m, target):
    if not _is_super(m.from_user.id):
        return
    text = (m.text or "").strip()
    if not text or len(text) > 3500:
        bot.send_message(m.chat.id, "❌ Message vide ou trop long.", reply_markup=super_markup())
        return
    try:
        bot.send_message(
            target,
            f"<b>📩 MESSAGE DU SUPER ADMIN</b>\n{SEP}\n{_safe(text)}",
            parse_mode="HTML")
        bot.send_message(m.chat.id, f"✅ Message envoyé à <code>{target}</code>.",
                         parse_mode="HTML", reply_markup=super_markup())
    except Exception as exc:
        bot.send_message(m.chat.id, f"❌ Échec : <code>{_safe(exc)}</code>",
                         parse_mode="HTML", reply_markup=super_markup())


# --- Statistiques ---

def _count(fn, *args):
    try:
        return len(fn(*args))
    except Exception:
        return "?"


@bot.callback_query_handler(func=lambda c: c.data == "sa_stats")
def sa_stats(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    cfg = admin_core.get_config()
    text = (
        "<b>📈 STATISTIQUES</b>\n"
        f"{SEP}\n"
        f"👥 Utilisateurs du bot : <b>{len(_recipients())}</b>\n"
        f"👑 Super admins : <b>{len(set([cfg.get('super_admin')] + list(cfg.get('super_admins', []))) - {None})}</b>\n"
        f"🛡️ Admins : <b>{len(cfg.get('admins', []))}</b>\n"
        f"🛠️ Maintenance : <b>{'ON' if is_maintenance() else 'OFF'}</b>\n"
        f"{SEP}\n"
        f"📡 SSH : <b>{_count(ssh_core.get_ssh_usernames)}</b>\n"
        f"📱 ZIVPN : <b>{_count(zivpn_core.get_zivpn_usernames)}</b>\n"
        f"📶 UDP REQUEST : <b>{_count(udprequest_core.get_udprequest_usernames)}</b>\n"
        f"🛡️ VMESS : <b>{_count(xray_core.get_xray_usernames, 'vmess')}</b>\n"
        f"🛡️ VLESS : <b>{_count(xray_core.get_xray_usernames, 'vless')}</b>\n"
        f"🔥 TROJAN : <b>{_count(xray_core.get_xray_usernames, 'trojan')}</b>\n"
        f"🔌 SOCKS : <b>{_count(xray_core.get_xray_usernames, 'socks')}</b>"
    )
    m = InlineKeyboardMarkup()
    m.row(B("🔙 Super Admin", callback_data="menu_super"),
          B("🏠 Accueil", callback_data="action_home"))
    _show(c, text, m)


# --- Mode maintenance ---

@bot.callback_query_handler(func=lambda c: c.data == "sa_maint")
def sa_maint(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    state = toggle_maintenance()
    _answer(c, "🛠️ Maintenance activée" if state else "🟢 Maintenance désactivée")
    _show(c, _super_text(), super_markup())


# --- Redémarrage du bot ---

@bot.callback_query_handler(func=lambda c: c.data == "sa_restart")
def sa_restart(c):
    if not _is_super(c.from_user.id):
        _answer(c, SUPER_ONLY)
        return
    _answer(c, "♻️ Redémarrage...")
    bot.send_message(c.message.chat.id, "♻️ <b>Redémarrage du bot...</b>", parse_mode="HTML")
    time.sleep(1)
    os.execv(sys.executable, [sys.executable] + sys.argv)


@bot.message_handler(func=lambda m: True, content_types=["text"])
def fallback(message):
    if is_admin(message.from_user.id) and not (message.text or "").startswith("/"):
        bot.send_message(message.chat.id, "ℹ️ Aucune action en attente.", reply_markup=home_markup(message.chat.id))


if __name__ == "__main__":
    log.info("TOM_TUNNEL Telegram Bot démarrage")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
