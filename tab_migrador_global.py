import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import requests
import settings
from estimador import EstimadorTiempo

class TabMigradorGlobal:
    def __init__(self, parent):
        self.parent = parent

        header = ttk.Frame(parent, padding=(15, 10))
        header.pack(fill="x")
        ttk.Label(header, text="Migración de historial completo (Emby -> Jellyfin)", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(header, text="Sincroniza películas, series, favoritos y tiempos para usuarios ya existentes (no crea cuentas).", foreground="#555").pack(anchor="w")

        prog_frame = ttk.Frame(parent, padding=(15, 5))
        prog_frame.pack(fill="x")

        self.status_var = tk.StringVar(value="Listo para iniciar.")
        ttk.Label(prog_frame, textvariable=self.status_var, font=("Segoe UI", 9, "bold")).pack(anchor="w")

        self.progress = ttk.Progressbar(prog_frame, orient="horizontal", mode="determinate")
        self.progress.pack(fill="x", pady=(5, 0))

        log_frame = ttk.Frame(parent, padding=(15, 10))
        log_frame.pack(fill="both", expand=True)

        self.log_area = scrolledtext.ScrolledText(log_frame, state="disabled", font=("Consolas", 9))
        self.log_area.pack(fill="both", expand=True)

        btn_frame = ttk.Frame(parent, padding=(15, 10))
        btn_frame.pack(fill="x")

        self.start_btn = ttk.Button(btn_frame, text="▶ Iniciar Migración de Historial", command=self.start_migration_thread)
        self.start_btn.pack(side="right")

    def log(self, message):
        def _append():
            self.log_area.configure(state="normal")
            self.log_area.insert(tk.END, message + "\n")
            self.log_area.see(tk.END)
            self.log_area.configure(state="disabled")
        self.parent.after(0, _append)

    def set_status(self, text):
        self.parent.after(0, lambda: self.status_var.set(text))

    def set_progress(self, value, maximum=None):
        def _update():
            if maximum is not None:
                self.progress["maximum"] = maximum
            self.progress["value"] = value
        self.parent.after(0, _update)

    def start_migration_thread(self):
        self.start_btn.configure(state="disabled")
        self.progress["value"] = 0
        threading.Thread(target=self.run_migration, daemon=True).start()

    def build_jellyfin_media_index(self, admin_user_id):
        self.set_status("Indexando biblioteca de Jellyfin...")
        self.log("Indexando biblioteca de Jellyfin por bloques...")

        index = {}
        start_index = 0
        batch_size = 500
        total_records = None
        estimador = None

        while True:
            params = {
                "Recursive": "true",
                "Fields": "ProviderIds",
                "IncludeItemTypes": "Movie,Episode",
                "StartIndex": start_index,
                "Limit": batch_size,
                "EnableTotalRecordCount": "true",
            }
            res = requests.get(
                f"{settings.JELLYFIN_BASE}/Users/{admin_user_id}/Items",
                params=params,
                headers=settings.JF_HEADERS,
                timeout=60,
            )
            res.raise_for_status()
            data = res.json()

            if total_records is None:
                total_records = data.get("TotalRecordCount", 0)
                self.log(f"Total de películas/episodios en Jellyfin: {total_records}")
                self.set_progress(0, max(total_records, 1))
                estimador = EstimadorTiempo(total_records, self.log)

            items = data.get("Items", [])
            if not items:
                break

            for item in items:
                for prov_name, prov_id in item.get("ProviderIds", {}).items():
                    index[f"{prov_name.lower()}:{prov_id}"] = item["Id"]

            start_index += len(items)
            self.set_progress(start_index)
            self.set_status(f"Indexando Jellyfin: {start_index}/{total_records} elementos...")
            if estimador:
                estimador.comprobar(start_index)

            if start_index >= total_records:
                break

        self.log(f"Se han indexado {len(index)} identificadores externos en Jellyfin.\n")
        return index

    def get_emby_user_watched_items(self, emby_user_id):
        watched_or_in_progress = []
        start_index = 0
        batch_size = 500

        while True:
            params = {
                "Recursive": "true",
                "Fields": "ProviderIds,UserData",
                "IncludeItemTypes": "Movie,Episode",
                "Filters": "IsPlayed,IsResumable,IsFavorite",
                "StartIndex": start_index,
                "Limit": batch_size,
            }
            res = requests.get(
                f"{settings.EMBY_BASE}/Users/{emby_user_id}/Items",
                params=params,
                headers=settings.EMBY_HEADERS,
                timeout=60,
            )
            res.raise_for_status()
            data = res.json()
            items = data.get("Items", [])
            if not items:
                break

            for item in items:
                ud = item.get("UserData", {})
                if ud.get("Played") or ud.get("PlaybackPositionTicks", 0) > 0 or ud.get("IsFavorite"):
                    watched_or_in_progress.append(item)

            start_index += len(items)
            if start_index >= data.get("TotalRecordCount", start_index):
                break

        return watched_or_in_progress

    def sync_user_data(self, jf_user_id, jf_item_id, user_data):
        if user_data.get("Played"):
            requests.post(
                f"{settings.JELLYFIN_BASE}/Users/{jf_user_id}/PlayedItems/{jf_item_id}",
                headers=settings.JF_HEADERS,
                timeout=20,
            )

        payload = {
            "Played": user_data.get("Played", False),
            "PlaybackPositionTicks": user_data.get("PlaybackPositionTicks", 0),
            "IsFavorite": user_data.get("IsFavorite", False),
            "PlayCount": user_data.get("PlayCount", 0),
        }
        requests.post(
            f"{settings.JELLYFIN_BASE}/Users/{jf_user_id}/Items/{jf_item_id}/UserData",
            json=payload,
            headers=settings.JF_HEADERS,
            timeout=20,
        )

    def run_migration(self):
        try:
            self.set_status("Conectando con Emby y Jellyfin...")
            emby_users = requests.get(f"{settings.EMBY_BASE}/Users", headers=settings.EMBY_HEADERS, timeout=20).json()
            jf_users_raw = requests.get(f"{settings.JELLYFIN_BASE}/Users", headers=settings.JF_HEADERS, timeout=20).json()
            jf_users = {u["Name"].lower(): u for u in jf_users_raw}

            admin_jf_id = next((u["Id"] for u in jf_users.values() if u.get("Policy", {}).get("IsAdministrator")), None)
            if not admin_jf_id:
                self.log("Error: No se encontró un administrador en Jellyfin.")
                return

            jf_media_index = self.build_jellyfin_media_index(admin_jf_id)
            total_users = len(emby_users)

            for idx, e_user in enumerate(emby_users, start=1):
                username = e_user["Name"]
                if username.lower() not in jf_users:
                    self.log(f"[OMITIDO] '{username}' no existe en Jellyfin (créalo primero en la pestaña 1).")
                    continue

                self.log(f"--- Procesando historial ({idx}/{total_users}): {username} ---")
                jf_user = jf_users[username.lower()]

                emby_items = self.get_emby_user_watched_items(e_user["Id"])
                total_items = len(emby_items)
                self.log(f"Encontrados {total_items} elementos con actividad en Emby.")
                self.set_progress(0, max(total_items, 1))
                estimador = EstimadorTiempo(total_items, self.log)
                synced_count = 0

                for item_idx, item in enumerate(emby_items, start=1):
                    matched_jf_id = next(
                        (jf_media_index[f"{k.lower()}:{v}"] for k, v in item.get("ProviderIds", {}).items() if f"{k.lower()}:{v}" in jf_media_index),
                        None,
                    )
                    if matched_jf_id:
                        self.sync_user_data(jf_user["Id"], matched_jf_id, item.get("UserData", {}))
                        synced_count += 1

                    estimador.comprobar(item_idx)
                    if item_idx % 10 == 0 or item_idx == total_items:
                        self.set_progress(item_idx)
                        self.set_status(f"Usuario {idx}/{total_users} ({username}): {item_idx}/{total_items}...")

                self.log(f"Sincronizados {synced_count}/{total_items} elementos para {username}.\n")

            self.set_status("¡Migración de historial completada!")
            self.parent.after(0, lambda: messagebox.showinfo("Completado", "¡La migración de historial ha finalizado!"))

        except Exception as err:
            self.log(f"\n[ERROR] {err}")
            self.set_status("Error durante la migración.")
        finally:
            self.parent.after(0, lambda: self.start_btn.configure(state="normal"))