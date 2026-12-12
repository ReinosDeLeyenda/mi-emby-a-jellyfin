import sys
import requests

try:
    import config
except ImportError:
    print("Error: No se encontró el archivo 'config.py'.")
    print("Por favor, copia 'config.py.dist' como 'config.py' y configura tus datos.")
    sys.exit(1)

# Construir las direcciones completas limpiando posibles barras finales
EMBY_BASE = f"{config.EMBY_URL.rstrip('/')}:{config.EMBY_PORT}" if config.EMBY_PORT else config.EMBY_URL.rstrip('/')
JELLYFIN_BASE = f"{config.JELLYFIN_URL.rstrip('/')}:{config.JELLYFIN_PORT}" if config.JELLYFIN_PORT else config.JELLYFIN_URL.rstrip('/')

emby_headers = {"X-Emby-Token": config.EMBY_API_KEY, "Content-Type": "application/json"}
jf_headers = {
    "X-Emby-Token": config.JELLYFIN_API_KEY,
    "Content-Type": "application/json",
}


def get_emby_users():
    res = requests.get(f"{EMBY_BASE}/Users", headers=emby_headers)
    res.raise_for_status()
    return res.json()


def get_jellyfin_users():
    res = requests.get(f"{JELLYFIN_BASE}/Users", headers=jf_headers)
    res.raise_for_status()
    return {u["Name"].lower(): u for u in res.json()}


def create_jellyfin_user(username):
    payload = {"Name": username, "Password": config.TEMP_PASSWORD}
    res = requests.post(
        f"{JELLYFIN_BASE}/Users/New", json=payload, headers=jf_headers
    )
    res.raise_for_status()
    return res.json()


def build_jellyfin_media_index(admin_user_id):
    """Crea un índice en memoria de todo el contenido de Jellyfin por ProviderIds (TMDB, IMDB, TVDB)"""
    print("Indexando biblioteca de Jellyfin para emparejar contenido...")
    params = {
        "Recursive": "true",
        "Fields": "ProviderIds",
        "IncludeItemTypes": "Movie,Episode",
    }
    res = requests.get(
        f"{JELLYFIN_BASE}/Users/{admin_user_id}/Items",
        params=params,
        headers=jf_headers,
    )
    res.raise_for_status()

    index = {}
    for item in res.json().get("Items", []):
        providers = item.get("ProviderIds", {})
        for prov_name, prov_id in providers.items():
            key = f"{prov_name.lower()}:{prov_id}"
            index[key] = item["Id"]
    print(f"Se han indexado {len(index)} identificadores externos en Jellyfin.\n")
    return index


def get_emby_user_watched_items(emby_user_id):
    """Obtiene películas y episodios vistos o con progreso en Emby"""
    params = {
        "Recursive": "true",
        "Fields": "ProviderIds,UserData",
        "IncludeItemTypes": "Movie,Episode",
    }
    res = requests.get(
        f"{EMBY_BASE}/Users/{emby_user_id}/Items",
        params=params,
        headers=emby_headers,
    )
    res.raise_for_status()

    watched_or_in_progress = []
    for item in res.json().get("Items", []):
        user_data = item.get("UserData", {})
        if (
            user_data.get("Played")
            or user_data.get("PlaybackPositionTicks", 0) > 0
        ):
            watched_or_in_progress.append(item)
    return watched_or_in_progress


def sync_user_data(jf_user_id, jf_item_id, user_data):
    """Actualiza el estado de visto y progreso en Jellyfin"""
    if user_data.get("Played"):
        requests.post(
            f"{JELLYFIN_BASE}/Users/{jf_user_id}/PlayedItems/{jf_item_id}",
            headers=jf_headers,
        )

    payload = {
        "Played": user_data.get("Played", False),
        "PlaybackPositionTicks": user_data.get("PlaybackPositionTicks", 0),
        "IsFavorite": user_data.get("IsFavorite", False),
        "PlayCount": user_data.get("PlayCount", 0),
    }
    requests.post(
        f"{JELLYFIN_BASE}/Users/{jf_user_id}/Items/{jf_item_id}/UserData",
        json=payload,
        headers=jf_headers,
    )


def main():
    emby_users = get_emby_users()
    jf_users = get_jellyfin_users()

    admin_jf_id = next(
        (
            u["Id"]
            for u in jf_users.values()
            if u.get("Policy", {}).get("IsAdministrator")
        ),
        None,
    )
    if not admin_jf_id:
        print("Error: No se encontró un administrador en Jellyfin.")
        return

    jf_media_index = build_jellyfin_media_index(admin_jf_id)

    for e_user in emby_users:
        username = e_user["Name"]
        e_user_id = e_user["Id"]
        print(f"--- Procesando usuario: {username} ---")

        if username.lower() in jf_users:
            jf_user = jf_users[username.lower()]
            print(f"El usuario '{username}' ya existe en Jellyfin.")
        else:
            jf_user = create_jellyfin_user(username)
            print(
                f"Usuario '{username}' creado en Jellyfin con contraseña temporal."
            )

        jf_user_id = jf_user["Id"]

        emby_items = get_emby_user_watched_items(e_user_id)
        print(f"Encontrados {len(emby_items)} elementos con historial en Emby.")

        synced_count = 0
        for item in emby_items:
            providers = item.get("ProviderIds", {})
            matched_jf_id = None

            for prov_name, prov_id in providers.items():
                key = f"{prov_name.lower()}:{prov_id}"
                if key in jf_media_index:
                    matched_jf_id = jf_media_index[key]
                    break

            if matched_jf_id:
                sync_user_data(jf_user_id, matched_jf_id, item.get("UserData", {}))
                synced_count += 1

        print(
            f"Sincronizados {synced_count}/{len(emby_items)} elementos para"
            f" {username}.\n"
        )

    print("¡Migración completada!")


if __name__ == "__main__":
    main()
