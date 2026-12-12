import sys
import tkinter as tk
from tkinter import messagebox

try:
    import config
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "Error de configuración",
        "No se encontró 'config.py'.\nAsegúrate de que esté en la misma carpeta."
    )
    sys.exit(1)


def construir_url(base, puerto):
    if not base:
        return ""
    base = base.rstrip("/")
    return f"{base}:{puerto}" if puerto else base


EMBY_BASE = construir_url(getattr(config, "EMBY_URL", ""), getattr(config, "EMBY_PORT", ""))
EMBY_KEY = getattr(config, "EMBY_API_KEY", "")

JELLYFIN_BASE = construir_url(getattr(config, "JELLYFIN_URL", ""), getattr(config, "JELLYFIN_PORT", ""))
JELLYFIN_KEY = getattr(config, "JELLYFIN_API_KEY", "")

PLEX_BASE = construir_url(getattr(config, "PLEX_URL", ""), getattr(config, "PLEX_PORT", 32400))
PLEX_TOKEN = getattr(config, "PLEX_TOKEN", "")

TEMP_PASSWORD = getattr(config, "TEMP_PASSWORD", "123456")

EMBY_HEADERS = {
    "X-Emby-Token": EMBY_KEY,
    "Content-Type": "application/json",
}

JF_HEADERS = {
    "Authorization": f'MediaBrowser Token="{JELLYFIN_KEY}"',
    "Content-Type": "application/json",
}

PLEX_HEADERS = {
    "X-Plex-Token": PLEX_TOKEN,
}

TMDB_API_KEY = getattr(config, "TMDB_API_KEY", "")

def _clave_orden(val):
    s = str(val).strip()
    if s in ("", "—", "N/A"):
        return (2, 0, "")
    if s.isdigit():
        return (0, int(s), "")
    return (1, 0, s.lower())

def habilitar_orden_treeview(tree):
    def ordenar_por(col, reverso):
        datos = [(tree.set(k, col), k) for k in tree.get_children("")]
        datos.sort(key=lambda t: _clave_orden(t[0]), reverse=reverso)
        for index, (_, k) in enumerate(datos):
            tree.move(k, "", index)
        for c in tree["columns"]:
            titulo_limpio = tree.heading(c, "text").replace(" ▲", "").replace(" ▼", "")
            if c == col:
                titulo_limpio += " ▼" if reverso else " ▲"
            tree.heading(c, text=titulo_limpio, command=lambda _c=c: ordenar_por(_c, not reverso if _c == col else False))

    for col in tree["columns"]:
        tree.heading(col, command=lambda _c=col: ordenar_por(_c, False))