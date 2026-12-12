import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import xml.etree.ElementTree as ET
import requests
import settings
from estimador import EstimadorTiempo


class TabMigradorSeries:
    def __init__(self, parent):
        self.parent = parent
        self.jf_users = {}
        self.emby_users = {}
        self.plex_sections = {}

        self._construir_ui()
        threading.Thread(target=self._fetch_metadata_servers, daemon=True).start()

    def _construir_ui(self):
        frame_top = ttk.LabelFrame(self.parent, text="ConfiguraciÃ³n de MigraciÃ³n de Series", padding=10)
        frame_top.pack(fill=tk.X, padx=10, pady=8)

        ttk.Label(frame_top, text="Origen:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.origen_var = tk.StringVar(value="Plex")
        cb_origen = ttk.Combobox(frame_top, textvariable=self.origen_var, values=["Plex", "Emby"], state="readonly", width=15)
        cb_origen.grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        cb_origen.bind("<<ComboboxSelected>>", self._actualizar_opciones_origen)

        self.lbl_origen_extra = ttk.Label(frame_top, text="Biblioteca Plex:")
        self.lbl_origen_extra.grid(row=0, column=2, sticky=tk.W, padx=15, pady=5)
        self.cb_origen_extra = ttk.Combobox(frame_top, state="readonly", width=28)
        self.cb_origen_extra.grid(row=0, column=3, sticky=tk.W, padx=5, pady=5)

        ttk.Label(frame_top, text="Usuario Destino (Jellyfin):").grid(row=1, column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)
        self.cb_jf_user = ttk.Combobox(frame_top, state="readonly", width=28)
        self.cb_jf_user.grid(row=1, column=2, columnspan=2, sticky=tk.W, padx=15, pady=5)

        frame_opts = ttk.LabelFrame(self.parent, text="Opciones de SincronizaciÃ³n", padding=10)
        frame_opts.pack(fill=tk.X, padx=10, pady=5)

        self.var_vistos = tk.BooleanVar(value=True)
        self.var_progreso = tk.BooleanVar(value=True)
        self.var_simulacro = tk.BooleanVar(value=True)

        ttk.Checkbutton(frame_opts, text="Migrar episodios vistos", variable=self.var_vistos).pack(side=tk.LEFT, padx=10)
        ttk.Checkbutton(frame_opts, text="Migrar tiempo en progreso", variable=self.var_progreso).pack(side=tk.LEFT, padx=10)
        ttk.Checkbutton(frame_opts, text="Modo Simulacro (Dry-Run)", variable=self.var_simulacro).pack(side=tk.LEFT, padx=10)

        frame_act = ttk.Frame(self.parent, padding=10)
        frame_act.pack(fill=tk.X)

        self.btn_migrar = ttk.Button(frame_act, text="â–¶ Iniciar MigraciÃ³n de Series", command=self.iniciar_migracion)
        self.btn_migrar.pack(side=tk.LEFT)

        self.progress = ttk.Progressbar(frame_act, mode="determinate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=15)

        frame_log = ttk.LabelFrame(self.parent, text="Registro de Actividad", padding=10)
        frame_log.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        self.log_area = scrolledtext.ScrolledText(frame_log, state=tk.DISABLED, font=("Consolas", 9))
        self.log_area.pack(fill=tk.BOTH, expand=True)

    def log(self, mensaje):
        def _append():
            self.log_area.config(state=tk.NORMAL)
            self.log_area.insert(tk.END, mensaje + "\n")
            self.log_area.see(tk.END)
            self.log_area.config(state=tk.DISABLED)
        self.parent.after(0, _append)
    def _fetch_metadata_servers(self):
        if settings.JELLYFIN_BASE and settings.JELLYFIN_KEY:
            try:
                r = requests.get(f"{settings.JELLYFIN_BASE}/Users", headers=settings.JF_HEADERS, timeout=10)
                r.raise_for_status()
                self.jf_users = {u["Name"]: u["Id"] for u in r.json()}
                self.parent.after(0, lambda: self.cb_jf_user.config(values=list(self.jf_users.keys())))
                if self.jf_users:
                    self.parent.after(0, lambda: self.cb_jf_user.current(0))
                self.log(f"[OK] Jellyfin conectado ({len(self.jf_users)} usuarios).")
            except Exception as e:
                self.log(f"[ERROR] Jellyfin: {e}")

        if settings.EMBY_BASE and settings.EMBY_KEY:
            try:
                r = requests.get(f"{settings.EMBY_BASE}/Users", headers=settings.EMBY_HEADERS, timeout=10)
                r.raise_for_status()
                self.emby_users = {u["Name"]: u["Id"] for u in r.json()}
                self.log(f"[OK] Emby conectado ({len(self.emby_users)} usuarios).")
            except Exception as e:
                self.log(f"[ERROR] Emby: {e}")

        if settings.PLEX_BASE and settings.PLEX_TOKEN:
            try:
                r = requests.get(f"{settings.PLEX_BASE}/library/sections", headers=settings.PLEX_HEADERS, timeout=10)
                r.raise_for_status()
                root_xml = ET.fromstring(r.text)
                for directory in root_xml.findall("Directory"):
                    if directory.attrib.get("type") == "show":
                        self.plex_sections[directory.attrib["title"]] = directory.attrib["key"]
                self.log(f"[OK] Plex conectado ({len(self.plex_sections)} bibliotecas de series).")
            except Exception as e:
                self.log(f"[ERROR] Plex: {e}")

        self.parent.after(0, self._actualizar_opciones_origen)

    def _actualizar_opciones_origen(self, event=None):
        if self.origen_var.get() == "Plex":
            self.lbl_origen_extra.config(text="Biblioteca Plex:")
            vals = list(self.plex_sections.keys())
        else:
            self.lbl_origen_extra.config(text="Usuario Emby:")
            vals = list(self.emby_users.keys())

        self.cb_origen_extra.config(values=vals)
        if vals:
            self.cb_origen_extra.current(0)

    def iniciar_migracion(self):
        if not self.cb_jf_user.get() or not self.cb_origen_extra.get():
            messagebox.showwarning("Faltan datos", "Selecciona un origen y un usuario destino.")
            return
        self.btn_migrar.config(state=tk.DISABLED)
        self.progress["value"] = 0
        threading.Thread(target=self._proceso_migracion, daemon=True).start()

    def _obtener_indice_jellyfin(self, jf_user_id):
        self.log("Indexando episodios en Jellyfin...")
        params = {"Recursive": "true", "IncludeItemTypes": "Series,Episode", "Fields": "ProviderIds,UserData"}
        r = requests.get(f"{settings.JELLYFIN_BASE}/Users/{jf_user_id}/Items", params=params, headers=settings.JF_HEADERS, timeout=40)
        r.raise_for_status()
        items = r.json().get("Items", [])

        series_ids = {}
        for it in items:
            if it["Type"] == "Series":
                pids = it.get("ProviderIds", {})
                series_ids[it["Id"]] = [f"{k.lower()}:{v}" for k, v in pids.items() if k in ("Tvdb", "Tmdb", "Imdb")]

        ep_index = {}
        for it in items:
            if it["Type"] == "Episode":
                s_id, temp, ep = it.get("SeriesId"), it.get("ParentIndexNumber"), it.get("IndexNumber")
                if s_id in series_ids and temp is not None and ep is not None:
                    for clave in series_ids[s_id]:
                        ep_index[(clave, int(temp), int(ep))] = it
        return ep_index

    def _obtener_estados_emby(self, emby_user_id):
        params = {"Recursive": "true", "IncludeItemTypes": "Series,Episode", "Fields": "ProviderIds,UserData"}
        r = requests.get(f"{settings.EMBY_BASE}/Users/{emby_user_id}/Items", params=params, headers=settings.EMBY_HEADERS, timeout=40)
        r.raise_for_status()
        items = r.json().get("Items", [])

        series_ids = {
            it["Id"]: [f"{k.lower()}:{v}" for k, v in it.get("ProviderIds", {}).items() if k in ("Tvdb", "Tmdb", "Imdb")]
            for it in items if it["Type"] == "Series"
        }

        estados = []
        for it in items:
            if it["Type"] == "Episode":
                ud = it.get("UserData", {})
                visto, ticks = ud.get("Played", False), ud.get("PlaybackPositionTicks", 0)
                if not visto and ticks == 0:
                    continue
                s_id, temp, ep = it.get("SeriesId"), it.get("ParentIndexNumber"), it.get("IndexNumber")
                if s_id in series_ids and temp is not None and ep is not None:
                    estados.append({
                        "titulo": f"{it.get('SeriesName')} S{int(temp):02d}E{int(ep):02d}",
                        "claves": series_ids[s_id],
                        "temp": int(temp),
                        "ep": int(ep),
                        "visto": visto,
                        "ticks": ticks
                    })
        return estados
    def _obtener_estados_plex(self, section_key):
        r = requests.get(f"{settings.PLEX_BASE}/library/sections/{section_key}/all", headers=settings.PLEX_HEADERS, timeout=20)
        r.raise_for_status()
        shows_xml = ET.fromstring(r.text)

        estados = []
        for show in shows_xml.findall("Directory"):
            rating_key = show.attrib["ratingKey"]
            titulo_serie = show.attrib.get("title", "Desconocida")
            r_meta = requests.get(f"{settings.PLEX_BASE}/library/metadata/{rating_key}", headers=settings.PLEX_HEADERS, timeout=15)
            claves = [
                g.attrib["id"].replace("://", ":")
                for g in ET.fromstring(r_meta.text).findall(".//Guid")
                if "://" in g.attrib.get("id", "")
            ]
            if not claves:
                continue

            r_eps = requests.get(f"{settings.PLEX_BASE}/library/metadata/{rating_key}/allLeaves", headers=settings.PLEX_HEADERS, timeout=20)
            for video in ET.fromstring(r_eps.text).findall("Video"):
                visto = int(video.attrib.get("viewCount", 0)) > 0
                offset_ms = int(video.attrib.get("viewOffset", 0))
                if not visto and offset_ms == 0:
                    continue
                temp, ep = int(video.attrib.get("parentIndex", 0)), int(video.attrib.get("index", 0))
                estados.append({
                    "titulo": f"{titulo_serie} S{temp:02d}E{ep:02d}",
                    "claves": claves,
                    "temp": temp,
                    "ep": ep,
                    "visto": visto,
                    "ticks": offset_ms * 10000
                })
        return estados

    def _proceso_migracion(self):
        try:
            jf_user_id = self.jf_users[self.cb_jf_user.get()]
            origen = self.origen_var.get()
            extra = self.cb_origen_extra.get()
            simulacro = self.var_simulacro.get()

            jf_index = self._obtener_indice_jellyfin(jf_user_id)
            estados = (
                self._obtener_estados_emby(self.emby_users[extra])
                if origen == "Emby"
                else self._obtener_estados_plex(self.plex_sections[extra])
            )

            total = len(estados)
            self.log(f"Episodios con actividad en {origen}: {total}")
            self.parent.after(0, lambda: self.progress.config(maximum=max(total, 1)))

            estimador = EstimadorTiempo(total, self.log)
            migrados = 0
            no_encontrados = 0

            for i, st in enumerate(estados, start=1):
                self.parent.after(0, lambda v=i: self.progress.config(value=v))
                estimador.comprobar(i)
                jf_ep = next(
                    (jf_index[(c, st["temp"], st["ep"])] for c in st["claves"] if (c, st["temp"], st["ep"]) in jf_index),
                    None
                )

                if not jf_ep:
                    no_encontrados += 1
                    continue

                jf_item_id = jf_ep["Id"]
                jf_ud = jf_ep.get("UserData", {})
                accion = False

                if self.var_vistos.get() and st["visto"] and not jf_ud.get("Played", False):
                    if not simulacro:
                        requests.post(
                            f"{settings.JELLYFIN_BASE}/Users/{jf_user_id}/PlayedItems/{jf_item_id}",
                            headers=settings.JF_HEADERS,
                            timeout=10
                        )
                    accion = True
                elif self.var_progreso.get() and not st["visto"] and st["ticks"] > 0:
                    if abs(jf_ud.get("PlaybackPositionTicks", 0) - st["ticks"]) > 10000000:
                        if not simulacro:
                            requests.post(
                                f"{settings.JELLYFIN_BASE}/Users/{jf_user_id}/Items/{jf_item_id}/UserData",
                                headers=settings.JF_HEADERS,
                                json={"PlaybackPositionTicks": st["ticks"]},
                                timeout=10
                            )
                        accion = True

                if accion:
                    migrados += 1
                    tag = "[SIMULACRO]" if simulacro else "[MIGRADO]"
                    self.log(f"{tag} {st['titulo']}")

            self.log(f"--- FIN: {migrados} actualizados | {no_encontrados} sin coincidencia ---")
        except Exception as e:
            self.log(f"[ERROR] {e}")
        finally:
            self.parent.after(0, lambda: self.btn_migrar.config(state=tk.NORMAL))

