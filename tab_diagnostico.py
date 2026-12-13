import xml.etree.ElementTree as ET
import os
import re
import csv
import difflib
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext, simpledialog
import requests
import settings
from estimador import EstimadorTiempo
from detector_netflix import DetectorNetflixMixin
from tooltip_detalle import TooltipDetalleMixin
from opciones_apis import OpcionesAPIsMixin
from detector_netflix import DetectorNetflixMixin

def similitud(a, b):
    a_clean = re.sub(r"[\(\[\{].*?[\)\]\}]|[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ]", " ", a.lower())
    b_clean = re.sub(r"[\(\[\{].*?[\)\]\}]|[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ]", " ", b.lower())
    a_clean = " ".join(a_clean.split())
    b_clean = " ".join(b_clean.split())
    if not a_clean or not b_clean:
        return 0.0
    return difflib.SequenceMatcher(None, a_clean, b_clean).ratio()

def limpiar_nombre_windows(nombre):
    return re.sub(r'[<>:"/\\|?*]', "", nombre).strip()

class TabDiagnostico(DetectorNetflixMixin, TooltipDetalleMixin, OpcionesAPIsMixin):
    def __init__(self, parent):
        self.parent = parent
        self.discrepancias = []
        self.tmdb_cache = {}
        self.usar_emby = bool(settings.EMBY_BASE and settings.EMBY_KEY)
        self.usar_jf = bool(settings.JELLYFIN_BASE and settings.JELLYFIN_KEY)
        self.usar_plex = bool(settings.PLEX_BASE and settings.PLEX_TOKEN)
        self._cargar_claves_extra()
        self._construir_ui()

    def _construir_ui(self):
        # Contenedor principal dividido: Área izquierda (tabla + filtros) y Barra derecha (botones en vertical)
        main_body = ttk.Frame(self.parent)
        main_body.pack(fill=tk.BOTH, expand=True)

        right_bar = ttk.LabelFrame(main_body, text="Acciones", padding=8)
        right_bar.pack(side=tk.LEFT, fill=tk.Y, padx=(8, 0), pady=8)

        left_area = ttk.Frame(main_body)
        left_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Botones apilados en vertical
        self.btn_analizar = ttk.Button(
            right_bar, text="▶ Analizar", command=self.iniciar_analisis, width=24
        )
        self.btn_analizar.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(
            right_bar, text="⚙ Opciones (APIs)", command=self.abrir_ventana_opciones, width=24
        ).pack(fill=tk.X, pady=(0, 6))

        ttk.Button(
            right_bar, text="🎬 Detectar Netflix (3s)", command=self.iniciar_escaneo_netflix_carpeta, width=24
        ).pack(fill=tk.X, pady=(0, 12))

        ttk.Separator(right_bar, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        self.btn_reparar = ttk.Button(
            right_bar, text="⚡ Auto-reparar Vacíos", command=self.iniciar_autoreparacion, state=tk.DISABLED, width=24
        )
        self.btn_reparar.pack(fill=tk.X, pady=(0, 6))

        self.btn_renombrar = ttk.Button(
            right_bar, text="🏷 Renombrar (ES + ID)", command=self.iniciar_renombrado, state=tk.DISABLED, width=24
        )
        self.btn_renombrar.pack(fill=tk.X, pady=(0, 6))

        self.btn_exportar = ttk.Button(
            right_bar, text="💾 Exportar CSV", command=self.exportar_csv, state=tk.DISABLED, width=24
        )
        self.btn_exportar.pack(fill=tk.X, pady=(0, 6))

        # Barra de filtro compacta arriba
        filter_frame = ttk.Frame(left_area, padding=(10, 8, 10, 6))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filtrar diagnóstico:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.filtro_var = tk.StringVar(value="Todos")
        cb_filtro = ttk.Combobox(
            filter_frame,
            textvariable=self.filtro_var,
            values=[
                "Todos",
                "Solo Series", "Series con exceso de capítulos", "Episodios mal nombrados", "Archivos corruptos / 0 bytes",
                "Solo Películas",
                "Falso positivo en EMBY",
                "Falso positivo en JELLYFIN",
                "Jellyfin sin IDs (sin escanear)",
                "Ambos dudosos / Revisar"
            ],
            state="readonly",
            width=32
        )
        cb_filtro.pack(side=tk.LEFT, padx=8)
        cb_filtro.bind("<<ComboboxSelected>>", lambda e: self._aplicar_filtro())

        self.progress = ttk.Progressbar(left_area, mode="indeterminate")
        self.progress.pack(fill=tk.X, padx=10)

        table_frame = ttk.Frame(left_area, padding=10)
        table_frame.pack(fill=tk.BOTH, expand=True)

        cols_def = [
            ("tipo", "Tipo", 55, False),
            ("anio_disco", "Año Disco", 72, False),
        ]
        if self.usar_emby:
            cols_def.append(("anio_emby", "Año Emby", 72, False))
        if self.usar_jf:
            cols_def.append(("anio_jf", "Año JF", 65, False))
        if self.usar_plex:
            cols_def.append(("anio_plex", "Año Plex", 68, False))

        cols_def.append(("ep_disco", "Ep. Disco", 68, False))
        if self.usar_emby:
            cols_def.append(("ep_emby", "Ep. Emby", 68, False))
        if self.usar_jf:
            cols_def.append(("ep_jf", "Ep. JF", 60, False))
        if self.usar_plex:
            cols_def.append(("ep_plex", "Ep. Plex", 65, False))

        cols_def.extend([
            ("archivo", "Nombre Real (Disco)", 180, True),
            ("emby", "En Emby", 160, True),
            ("jellyfin", "En Jellyfin", 160, True),
            ("razon", "Diagnóstico", 220, True),
            ("sugerencia", "Acción Recomendada (ES)", 220, True),
        ])

        columnas = [c[0] for c in cols_def]
        self.tree = ttk.Treeview(table_frame, columns=columnas, show="headings", selectmode="extended")

        for col, txt, w, estirar in cols_def:
            self.tree.heading(col, text=txt)
            self.tree.column(
                col,
                width=w,
                minwidth=w if not estirar else 100,
                stretch=estirar,
                anchor=tk.CENTER if not estirar else tk.W
            )

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        settings.habilitar_orden_treeview(self.tree)

        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.mostrar_detalle)

        self.context_menu = tk.Menu(self.parent, tearoff=0)
        self.context_menu.add_command(label="📂 Abrir ubicación del archivo", command=self.abrir_ubicacion_archivo)
        self.context_menu.add_command(label="📁 Abrir ubicación del directorio", command=self.abrir_ubicacion_directorio)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🔍 Ver episodios ignorados / mal nombrados / corruptos", command=self.ver_episodios_ignorados)
        self.context_menu.add_command(label="🎬 Comprobar si es de Netflix (3s)", command=self.comprobar_netflix_seleccion)
        self.tree.bind("<Button-3>", self.mostrar_menu_contextual)

        detail_frame = ttk.LabelFrame(self.parent, text="Detalle técnico (Metraje, Títulos ES y Rutas)", padding=8)
        detail_frame.pack(fill=tk.X, padx=10, pady=(0, 8))

        self.txt_detalle = tk.Text(detail_frame, height=8, wrap=tk.WORD, state=tk.DISABLED, bg="#f4f4f4", font=("Consolas", 9))
        self.txt_detalle.pack(fill=tk.X)
        self.tree.bind("<Motion>", self._on_tree_motion)
        self.tree.bind("<Leave>", self._ocultar_tooltip)

        self.status_var = tk.StringVar(value="Listo. Pulsa 'Analizar' para comenzar.")
        ttk.Label(
            self.parent, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(10, 3)
        ).pack(fill=tk.X)

    def configurar_tmdb_key(self):
        nueva = simpledialog.askstring(
            "Configurar API Key de TMDB",
            "Introduce tu API Key (v3) de TheMovieDB para comprobar metraje y títulos en español:",
            initialvalue=settings.TMDB_API_KEY,
            parent=self.parent
        )
        if nueva is None:
            return
        nueva = nueva.strip()
        settings.TMDB_API_KEY = nueva
        self.tmdb_cache.clear()

        # Guardar o actualizar en config.py
        try:
            cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.py")
            if os.path.exists(cfg_path):
                with open(cfg_path, "r", encoding="utf-8") as f:
                    contenido = f.read()
                if re.search(r"^TMDB_API_KEY\s*=", contenido, flags=re.MULTILINE):
                    contenido = re.sub(
                        r'^TMDB_API_KEY\s*=.*$',
                        f'TMDB_API_KEY = "{nueva}"',
                        contenido,
                        flags=re.MULTILINE
                    )
                else:
                    contenido = contenido.rstrip() + f'\n\n# --- CONFIGURACIÓN DE TMDB ---\nTMDB_API_KEY = "{nueva}"\n'
                with open(cfg_path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(contenido)
        except Exception as e:
            messagebox.showwarning("Aviso", f"Aplicada en sesión actual, pero no se pudo escribir en config.py:\n{e}")

        messagebox.showinfo("TMDB Actualizado", "Clave de TMDB guardada correctamente. Pulsa 'Analizar' para aplicarla.")

    def iniciar_analisis(self):
        self.btn_analizar.config(state=tk.DISABLED)
        self.btn_exportar.config(state=tk.DISABLED)
        self.btn_reparar.config(state=tk.DISABLED)
        self.btn_renombrar.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.progress.config(mode="indeterminate")
        self.progress.start(10)
        self.status_var.set("Consultando APIs de Emby, Jellyfin y TMDB (es-ES)...")
        threading.Thread(target=self._ejecutar_comparacion, daemon=True).start()
    def _get_items(self, base_url, headers):
        params = {
            "Recursive": "true",
            "IncludeItemTypes": "Movie,Series",
            "Fields": "Path,ProviderIds,OriginalTitle,RunTimeTicks,ProductionYear,PremiereDate,Genres"
        }
        res = requests.get(f"{base_url}/Items", params=params, headers=headers, timeout=40)
        res.raise_for_status()
        return res.json().get("Items", [])

    def _contar_eps_serie(self, base_url, headers, series_id):
        if not series_id:
            return 0
        try:
            r = requests.get(
                f"{base_url}/Items",
                params={"ParentId": series_id, "Recursive": "true", "IncludeItemTypes": "Episode", "Limit": 0},
                headers=headers,
                timeout=4
            )
            if r.status_code == 200:
                return r.json().get("TotalRecordCount", 0)
        except Exception:
            pass
        return 0

    def _consultar_tmdb_es(self, item_type, tmdb_id):
        self._cargar_cache_disco()
        if not settings.TMDB_API_KEY or not tmdb_id:
            return None
        endpoint_type = "movie" if item_type == "Movie" else "tv"
        key = (endpoint_type, str(tmdb_id))
        if key in self.tmdb_cache:
            return self.tmdb_cache[key]

        try:
            r = requests.get(
                f"https://themoviedb.org{endpoint_type}/{tmdb_id}",
                params={"api_key": settings.TMDB_API_KEY, "language": "es-ES"},
                timeout=4
            )
            if r.status_code == 200:
                d = r.json()
                titulo_es = d.get("title") or d.get("name") or ""
                fecha = d.get("release_date") or d.get("first_air_date") or ""
                anio = int(fecha[:4]) if len(fecha) >= 4 and fecha[:4].isdigit() else None
                runtime = d.get("runtime")
                if not runtime and d.get("episode_run_time"):
                    runtime = d["episode_run_time"][0]
                info = {"title_es": titulo_es, "year": anio, "runtime": runtime}
                self.tmdb_cache[key] = info
                self._guardar_cache_disco()
                return info
        except Exception:
            pass
        self.tmdb_cache[key] = None
        return None

    def _consultar_wikidata_imdb(self, imdb_id):
        if not imdb_id:
            return None
        key = ("wikidata", str(imdb_id))
        if key in self.tmdb_cache:
            return self.tmdb_cache[key]
        try:
            query = f"""
            SELECT ?itemLabel ?date ?duration WHERE {{
              ?item wdt:P345 "{imdb_id}".
              OPTIONAL {{ ?item wdt:P577 ?date. }}
              OPTIONAL {{ ?item wdt:P2047 ?duration. }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}
            }} LIMIT 1
            """
            r = requests.get(
                "https://wikidata.org",
                params={"query": query, "format": "json"},
                headers={"User-Agent": "MediaSuiteMigrator/1.0"},
                timeout=4
            )
            if r.status_code == 200:
                bindings = r.json().get("results", {}).get("bindings", [])
                if bindings:
                    b = bindings[0]
                    titulo = b.get("itemLabel", {}).get("value", "")
                    fecha = b.get("date", {}).get("value", "")
                    anio = int(fecha[:4]) if len(fecha) >= 4 and fecha[:4].isdigit() else None
                    dur = b.get("duration", {}).get("value")
                    runtime = int(round(float(dur))) if dur else None
                    info = {"title_es": titulo, "year": anio, "runtime": runtime}
                    self.tmdb_cache[key] = info
                self._guardar_cache_disco()
                return info
        except Exception:
            pass
        self.tmdb_cache[key] = None
        return None

    def _calcular_nuevo_nombre(self, path, titulo_ref, anio_ref, ids_ref):
        if not path or not titulo_ref or not ids_ref:
            return None
        base_name = os.path.basename(path)
        is_dir = os.path.isdir(path)
        stem, ext = (base_name, "") if is_dir else os.path.splitext(base_name)

        # Si está en una carpeta de Euskera, conservar el título original limpio del archivo/carpeta
        if "euskera" in path.lower():
            stem_sin_extras = re.sub(r"[\(\[\{].*?[\)\]\}]", "", stem).strip()
            if stem_sin_extras:
                titulo_ref = stem_sin_extras

        if re.search(r"\[(tmdb|tvdb|imdb)id-[^\]]+\]", stem, re.IGNORECASE):
            return None

        tag_id = ""
        if "Tmdb" in ids_ref:
            tag_id = f"[tmdbid-{ids_ref['Tmdb']}]"
        elif "Tvdb" in ids_ref:
            tag_id = f"[tvdbid-{ids_ref['Tvdb']}]"
        elif "Imdb" in ids_ref:
            tag_id = f"[imdbid-{ids_ref['Imdb']}]"
        else:
            return None

        extras = " ".join(re.findall(r"\[[^\]]+\]", stem))
        titulo_limpio = limpiar_nombre_windows(titulo_ref)
        anio_txt = f" ({anio_ref})" if anio_ref else ""

        partes = [f"{titulo_limpio}{anio_txt}", tag_id]
        if extras:
            partes.append(extras)
        nuevo_nombre = " ".join(partes) + ext

        if nuevo_nombre == base_name:
            return None
        return nuevo_nombre
    def _obtener_anios_plex_por_ruta(self):
        if not self.usar_plex:
            return {}
        mapa = {}
        try:
            r_sec = requests.get(f"{settings.PLEX_BASE}/library/sections", headers=settings.PLEX_HEADERS, timeout=4)
            if r_sec.status_code != 200:
                return {}
            for sec in ET.fromstring(r_sec.text).findall("Directory"):
                sec_key = sec.attrib.get("key")
                if not sec_key:
                    continue
                r_all = requests.get(f"{settings.PLEX_BASE}/library/sections/{sec_key}/all", headers=settings.PLEX_HEADERS, timeout=20)
                if r_all.status_code != 200:
                    continue
                root = ET.fromstring(r_all.text)
                for node in list(root.findall("Video")) + list(root.findall("Directory")):
                    year = node.attrib.get("year")
                    leaf = node.attrib.get("leafCount")
                    if not year and not leaf:
                        continue
                    dato = (year, leaf)
                    for part in node.findall(".//Part"):
                        p = part.attrib.get("file")
                        if p:
                            mapa[p.lower()] = dato
                    for loc in node.findall("Location"):
                        p = loc.attrib.get("path")
                        if p:
                            mapa[p.lower()] = dato
        except Exception:
            pass
        return mapa

    def _obtener_eps_oficiales_tmdb(self, tmdb_id):
        if not getattr(settings, "TMDB_API_KEY", None) or not tmdb_id:
            return None
        key = ("tv_eps", str(tmdb_id))
        if key in self.tmdb_cache:
            return self.tmdb_cache[key]
        try:
            r = requests.get(
                f"https://themoviedb.org{tmdb_id}",
                params={"api_key": settings.TMDB_API_KEY, "language": "es-ES"},
                timeout=4
            )
            if r.status_code == 200:
                total = r.json().get("number_of_episodes")
                self.tmdb_cache[key] = total
                return total
        except Exception:
            pass
        self.tmdb_cache[key] = None
        return None

    def _es_parte_adicional(self, filename):
        stem = os.path.splitext(filename)[0]
        patron_parte = r'(?:[\(\[\s._-])(?:(?:part|parte|pt|cd|disc|disco|dvd)[\s._-]*([2-9]|\d{2,})|([2-9]|\d{2,})\s*(?:of|de)\s*\d+)(?:[\)\]\s._-]|$)'
        patron_letra = r'(?:\d+x\d+|s\d+e\d+)[a-z](?:[\)\]\s._-]|$)'
        return bool(re.search(patron_parte, stem, re.IGNORECASE) or re.search(patron_letra, stem, re.IGNORECASE))

    def _normalizar_prefijo(self, texto):
        import unicodedata
        s = unicodedata.normalize("NFD", str(texto or "").lower())
        s = "".join(c for c in s if unicodedata.category(c) != "Mn")
        s = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", s)
        s = re.sub(r"[^a-z0-9]+", " ", s)
        return " ".join(s.split())

    def _detectar_mal_nombrados(self, folder_path, candidatos_titulo):
        if not folder_path or not os.path.isdir(folder_path):
            return []
        prefijos_validos = [self._normalizar_prefijo(t) for t in candidatos_titulo if t]
        prefijos_validos = [p for p in prefijos_validos if len(p) >= 2]
        if not prefijos_validos:
            return []

        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        malos = []
        try:
            for root, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts and not self._es_parte_adicional(f):
                        stem_norm = self._normalizar_prefijo(os.path.splitext(f)[0])
                        if not any(stem_norm.startswith(p) for p in prefijos_validos):
                            malos.append(os.path.join(root, f))
        except Exception:
            pass
        return sorted(malos)

    def _detectar_corruptos_serie(self, folder_path):
        if not folder_path or not os.path.isdir(folder_path):
            return []
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        corruptos = []
        try:
            for root, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts:
                        full = os.path.join(root, f)
                        try:
                            size_bytes = os.path.getsize(full)
                            if size_bytes < 1048576:  # Menos de 1 MB
                                corruptos.append(f"{full} ({round(size_bytes / 1024, 1)} KB)")
                        except Exception:
                            corruptos.append(f"{full} (Error de lectura)")
        except Exception:
            pass
        return sorted(corruptos)

    def _detectar_archivos_ignorados(self, folder_path, emby_sid, jf_sid):
        if not folder_path or not os.path.isdir(folder_path):
            return [], [], "—"
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        disco = {}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        try:
            for root, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts and not self._es_parte_adicional(f):
                        full = os.path.join(root, f)
                        disco[full.lower()] = full
        except Exception:
            return [], [], "—"

        if not disco:
            return [], [], "—"

        def _get_rutas_srv(base_url, headers, sid):
            if not sid:
                return set()
            try:
                r = requests.get(
                    f"{base_url}/Items",
                    params={"ParentId": sid, "Recursive": "true", "IncludeItemTypes": "Episode", "Fields": "Path"},
                    headers=headers,
                    timeout=8
                )
                if r.status_code == 200:
                    return {it["Path"].lower() for it in r.json().get("Items", []) if it.get("Path")}
            except Exception:
                pass
            return set()

        rutas_e = _get_rutas_srv(settings.EMBY_BASE, settings.EMBY_HEADERS, emby_sid)
        rutas_j = _get_rutas_srv(settings.JELLYFIN_BASE, settings.JF_HEADERS, jf_sid)

        faltan_e = sorted(disco[p] for p in (set(disco.keys()) - rutas_e)) if rutas_e else []
        faltan_j = sorted(disco[p] for p in (set(disco.keys()) - rutas_j)) if rutas_j else []

        etiquetas = []
        if faltan_e:
            ej_e = os.path.basename(faltan_e[0])
            etiquetas.append(f"Emby({len(faltan_e)}): {ej_e}")
        if faltan_j:
            ej_j = os.path.basename(faltan_j[0])
            etiquetas.append(f"JF({len(faltan_j)}): {ej_j}")

        resumen = " | ".join(etiquetas) if etiquetas else "—"
        return faltan_e, faltan_j, resumen

    def _obtener_anio_real_disco(self, path):
        if not path or not os.path.exists(path):
            return None
        try:
            if os.path.isfile(path):
                ts = min(os.path.getmtime(path), os.path.getctime(path))
                return datetime.fromtimestamp(ts).year
            exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
            min_ts = None
            for root, _, files in os.walk(path):
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts:
                        full = os.path.join(root, f)
                        ts = min(os.path.getmtime(full), os.path.getctime(full))
                        if min_ts is None or ts < min_ts:
                            min_ts = ts
            if min_ts is not None:
                return datetime.fromtimestamp(min_ts).year
            ts = min(os.path.getmtime(path), os.path.getctime(path))
            return datetime.fromtimestamp(ts).year
        except Exception:
            return None

    def _contar_videos_disco(self, folder_path):
        if not folder_path or not os.path.isdir(folder_path):
            return None
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        carpetas_ignorar = {"extras", "extra", "special features", "featurettes", "trailers", "behind the scenes", "deleted scenes", "interviews", "scenes", "shorts", "samples", "other", "bonus"}
        total = 0
        try:
            for _, dirs, files in os.walk(folder_path):
                dirs[:] = [d for d in dirs if d.lower() not in carpetas_ignorar]
                for f in files:
                    if os.path.splitext(f)[1].lower() in exts and not self._es_parte_adicional(f):
                        total += 1
            return total
        except Exception:
            return None

    def _ejecutar_comparacion(self):
        try:
            emby_items = self._get_items(settings.EMBY_BASE, settings.EMBY_HEADERS)
            jf_items = self._get_items(settings.JELLYFIN_BASE, settings.JF_HEADERS)



            jf_by_path = {item.get("Path"): item for item in jf_items if item.get("Path")}
            plex_years = self._obtener_anios_plex_por_ruta()
            resultados = []

            from concurrent.futures import ThreadPoolExecutor

            series_pairs = []
            for e_it in emby_items:
                if e_it.get("Type") == "Series":
                    p = e_it.get("Path")
                    j_it = jf_by_path.get(p) if p else None
                    if j_it:
                        series_pairs.append((e_it, j_it))

            ep_emby_map = {}
            ep_jf_map = {}
            if series_pairs:
                self.parent.after(0, lambda: self.status_var.set(f"Contando episodios en paralelo ({len(series_pairs)} series)..."))
                def _fetch_counts(pair):
                    e_s, j_s = pair
                    c_e = self._contar_eps_serie(settings.EMBY_BASE, settings.EMBY_HEADERS, e_s.get("Id"))
                    c_j = self._contar_eps_serie(settings.JELLYFIN_BASE, settings.JF_HEADERS, j_s.get("Id"))
                    e_pids = e_s.get("ProviderIds", {})
                    j_pids = j_s.get("ProviderIds", {})
                    ids_difieren = (e_pids.get("Tmdb") != j_pids.get("Tmdb")) or (e_pids.get("Tvdb") != j_pids.get("Tvdb"))
                    if getattr(settings, "TMDB_API_KEY", None) and (c_e != c_j or ids_difieren):
                        self._obtener_eps_oficiales_tmdb(e_pids.get("Tmdb"))
                        self._obtener_eps_oficiales_tmdb(j_pids.get("Tmdb"))
                    return e_s.get("Id"), c_e, j_s.get("Id"), c_j

                with ThreadPoolExecutor(max_workers=12) as pool:
                    for eid, ce, jid, cj in pool.map(_fetch_counts, series_pairs):
                        ep_emby_map[eid] = ce
                        ep_jf_map[jid] = cj

            total_emby = len(emby_items)
            for idx_e, e_item in enumerate(emby_items, start=1):
                if idx_e % 100 == 0 or idx_e == total_emby:
                    self.parent.after(0, lambda v=idx_e, t=total_emby: self.status_var.set(f"Comparando catálogos: {v}/{t} elementos..."))
                path = e_item.get("Path")
                if not path or path not in jf_by_path:
                    continue

                j_item = jf_by_path[path]
                e_ids = e_item.get("ProviderIds", {})
                j_ids = j_item.get("ProviderIds", {})

                sin_identificar = not j_ids
                id_igual = bool(
                    (e_ids.get("Tmdb") and j_ids.get("Tmdb") and str(e_ids.get("Tmdb")) == str(j_ids.get("Tmdb"))) or
                    (e_ids.get("Tvdb") and j_ids.get("Tvdb") and str(e_ids.get("Tvdb")) == str(j_ids.get("Tvdb"))) or
                    (e_ids.get("Imdb") and j_ids.get("Imdb") and str(e_ids.get("Imdb")) == str(j_ids.get("Imdb")))
                )
                id_distinto = (not id_igual) and (
                    (e_ids.get("Tmdb") and j_ids.get("Tmdb") and str(e_ids.get("Tmdb")) != str(j_ids.get("Tmdb"))) or
                    (e_ids.get("Tvdb") and j_ids.get("Tvdb") and str(e_ids.get("Tvdb")) != str(j_ids.get("Tvdb"))) or
                    (e_ids.get("Imdb") and j_ids.get("Imdb") and str(e_ids.get("Imdb")) != str(j_ids.get("Imdb")))
                )

                tipo_item = e_item.get("Type")
                ep_disco_val = self._contar_videos_disco(path) if tipo_item == "Series" else None
                ep_emby_val = ep_emby_map.get(e_item.get("Id")) if tipo_item == "Series" else None
                ep_jf_val = ep_jf_map.get(j_item.get("Id")) if tipo_item == "Series" else None

                oficial_e = self._obtener_eps_oficiales_tmdb(e_ids.get("Tmdb")) if (tipo_item == "Series" and ep_disco_val) else None
                oficial_j = self._obtener_eps_oficiales_tmdb(j_ids.get("Tmdb")) if (tipo_item == "Series" and ep_disco_val) else None

                desproporcion_e = bool(tipo_item == "Series" and ep_disco_val and oficial_e and oficial_e > (ep_disco_val * 3) + 6)
                desproporcion_j = bool(tipo_item == "Series" and ep_disco_val and oficial_j and oficial_j > (ep_disco_val * 3) + 6)
                exceso_emby = bool(tipo_item == "Series" and ep_disco_val and (
                    (oficial_e and ep_disco_val > oficial_e + 2) or
                    (not oficial_e and ep_emby_val is not None and ep_emby_val > 0 and ep_disco_val > ep_emby_val + 3)
                ))
                exceso_jf = bool(tipo_item == "Series" and ep_disco_val and (
                    (oficial_j and ep_disco_val > oficial_j + 2) or
                    (not oficial_j and ep_jf_val is not None and ep_jf_val > 0 and ep_disco_val > ep_jf_val + 3)
                ))
                faltan_e_list, faltan_j_list, faltan_fmt = [], [], "—"
                mal_nombrados_list = []
                if tipo_item == "Series":
                    if ep_disco_val and ((ep_emby_val is not None and ep_disco_val > ep_emby_val) or (ep_jf_val is not None and ep_disco_val > ep_jf_val)):
                        faltan_e_list, faltan_j_list, faltan_fmt = self._detectar_archivos_ignorados(path, e_item.get("Id"), j_item.get("Id"))
                    titulos_serie = [
                        os.path.basename(path),
                        e_item.get("Name", ""),
                        e_item.get("OriginalTitle", ""),
                        j_item.get("Name", ""),
                        j_item.get("OriginalTitle", "")
                    ]
                    mal_nombrados_list = self._detectar_mal_nombrados(path, titulos_serie)
                    if mal_nombrados_list and faltan_fmt == "—":
                        faltan_fmt = f"Prefijo({len(mal_nombrados_list)}): {os.path.basename(mal_nombrados_list[0])}"

                corruptos_list = []
                if tipo_item == "Series":
                    corruptos_list = self._detectar_corruptos_serie(path)
                else:
                    try:
                        if path and os.path.isfile(path):
                            sz = os.path.getsize(path)
                            ticks_chk = e_item.get("RunTimeTicks") or j_item.get("RunTimeTicks") or 0
                            if sz < 1048576 or ticks_chk <= 0:
                                corruptos_list.append(f"{path} ({round(sz / 1048576, 2)} MB | Ticks: {ticks_chk})")
                    except Exception:
                        pass

                exceso_eps = exceso_emby or exceso_jf or bool(faltan_e_list or faltan_j_list)
                tiene_mal_nombrados = bool(mal_nombrados_list)
                tiene_corruptos = bool(corruptos_list)

                if tiene_corruptos and faltan_fmt == "—":
                    faltan_fmt = f"Corrupto({len(corruptos_list)}): {os.path.basename(corruptos_list[0].split(' (')[0])}"

                if sin_identificar or id_distinto or exceso_eps or tiene_mal_nombrados or tiene_corruptos:
                    nombre_real = os.path.splitext(os.path.basename(path))[0]

                    ticks = e_item.get("RunTimeTicks") or j_item.get("RunTimeTicks") or 0
                    duracion_real = round(ticks / 600000000) if ticks > 0 else None
                    necesita_api_externa = sin_identificar or id_distinto
                    tmdb_e = (
                        self._consultar_tmdb_es(tipo_item, e_ids.get("Tmdb"))
                        or self._consultar_omdb_imdb(e_ids.get("Imdb") or e_ids.get("IMDB"))
                        or self._consultar_trakt(tipo_item, e_ids)
                        or self._consultar_simkl(tipo_item, e_ids)
                    ) if (necesita_api_externa and e_ids) else None
                    tmdb_j = (
                        self._consultar_tmdb_es(tipo_item, j_ids.get("Tmdb"))
                        or self._consultar_omdb_imdb(j_ids.get("Imdb") or j_ids.get("IMDB"))
                        or self._consultar_trakt(tipo_item, j_ids)
                        or self._consultar_simkl(tipo_item, j_ids)
                    ) if (necesita_api_externa and j_ids) else None

                    e_name_es = (tmdb_e["title_es"] if tmdb_e and tmdb_e["title_es"] else e_item.get("Name", ""))
                    j_name_es = (tmdb_j["title_es"] if tmdb_j and tmdb_j["title_es"] else j_item.get("Name", ""))
                    e_raw_year = e_item.get("ProductionYear") or (int(e_item["PremiereDate"][:4]) if e_item.get("PremiereDate") else None)
                    j_raw_year = j_item.get("ProductionYear") or (int(j_item["PremiereDate"][:4]) if j_item.get("PremiereDate") else None)
                    e_year = (tmdb_e["year"] if tmdb_e and tmdb_e["year"] else e_raw_year)
                    j_year = (tmdb_j["year"] if tmdb_j and tmdb_j["year"] else j_raw_year)

                    diff_min_e = abs(duracion_real - tmdb_e["runtime"]) if (tipo_item == "Movie" and duracion_real and tmdb_e and tmdb_e["runtime"]) else None
                    diff_min_j = abs(duracion_real - tmdb_j["runtime"]) if (tipo_item == "Movie" and duracion_real and tmdb_j and tmdb_j["runtime"]) else None

                    metraje_e_ok = diff_min_e is not None and diff_min_e <= 5
                    metraje_j_ok = diff_min_j is not None and diff_min_j <= 5
                    metraje_e_mal = diff_min_e is not None and diff_min_e > 12
                    metraje_j_mal = diff_min_j is not None and diff_min_j > 12

                    sim_emby = max(similitud(nombre_real, e_name_es), similitud(nombre_real, e_item.get("Name", "")), similitud(nombre_real, e_item.get("OriginalTitle", "")))
                    sim_jf = max(similitud(nombre_real, j_name_es), similitud(nombre_real, j_item.get("Name", "")), similitud(nombre_real, j_item.get("OriginalTitle", "")))

                    anio_archivo = self._obtener_anio_real_disco(path)

                    jf_imposible = bool(anio_archivo and j_year and int(j_year) > anio_archivo + 1)
                    emby_imposible = bool(anio_archivo and e_year and int(e_year) > anio_archivo + 1)

                    reparable = False
                    nuevo_nombre = None

                    es_anim, info_anim = self._es_ruta_animacion(path)
                    etiqueta_vol = self._obtener_etiqueta_unidad(path)

                    e_es_anim = self._es_ficha_animacion(e_item, tipo_item, e_ids, getattr(settings, "TMDB_API_KEY", None) if necesita_api_externa else None) if es_anim else None
                    j_es_anim = self._es_ficha_animacion(j_item, tipo_item, j_ids, getattr(settings, "TMDB_API_KEY", None) if necesita_api_externa else None) if es_anim else None
                    if e_es_anim is None and tmdb_e and tmdb_e.get("genres"):
                        e_es_anim = any("animat" in g for g in tmdb_e["genres"])
                    if j_es_anim is None and tmdb_j and tmdb_j.get("genres"):
                        j_es_anim = any("animat" in g for g in tmdb_j["genres"])

                    # PRIORIDAD 1: Si el disco/carpeta es de Animación, prohibir sugerencias de imagen real
                    if es_anim and e_es_anim is False and j_es_anim is False:
                        categoria = "Ambos dudosos / Revisar"
                        razon = f"⚠ [Disco Animación: {info_anim}] Ambos asignaron imagen real ('{e_name_es}' / '{j_name_es}')."
                        sugerencia = "Identificar manualmente como Anime/Animación"
                        nuevo_nombre = None
                        reparable = False
                    elif es_anim and e_es_anim is False and j_es_anim is True:
                        if desproporcion_j or jf_imposible or sim_jf < 0.55 or (diff_min_j is not None and diff_min_j > 15):
                            categoria = "Ambos dudosos / Revisar"
                            razon = f"⚠ [Disco Animación: {info_anim}] JF puso '{j_name_es}' (título/metraje no cuadra con disco); Emby puso imagen real."
                            sugerencia = "No usar ficha JF (título/duración distintos). Identificar manualmente."
                            nuevo_nombre = None
                        else:
                            categoria = "Falso positivo en EMBY"
                            razon = f"✔ [Disco Animación: {info_anim}] JF acertó animación ('{j_name_es}'); Emby puso imagen real ('{e_name_es}')."
                            nuevo_nombre = self._calcular_nuevo_nombre(path, j_name_es, j_year, j_ids)
                            sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar ficha JF: '{j_name_es}'"
                    elif es_anim and j_es_anim is False and e_es_anim is True:
                        if desproporcion_e or emby_imposible or sim_emby < 0.55 or (diff_min_e is not None and diff_min_e > 15):
                            categoria = "Ambos dudosos / Revisar"
                            razon = f"⚠ [Disco Animación: {info_anim}] Emby puso '{e_name_es}' (título/metraje no cuadra con disco); JF puso imagen real."
                            sugerencia = "No usar ficha Emby (título/duración distintos). Identificar manualmente."
                            nuevo_nombre = None
                            reparable = False
                        else:
                            categoria = "Falso positivo en JELLYFIN"
                            razon = f"✔ [Disco Animación: {info_anim}] Emby acertó animación ('{e_name_es}'); JF puso imagen real ('{j_name_es}')."
                            nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                            sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar ficha Emby: '{e_name_es}'"
                    elif es_anim and (e_es_anim is False or j_es_anim is False):
                        categoria = "Ambos dudosos / Revisar"
                        razon = f"⚠ [Disco Animación: {info_anim}] Uno puso imagen real y el otro no tiene género confirmado."
                        sugerencia = "Revisar e identificar manualmente como Anime/Animación"
                        nuevo_nombre = None
                        reparable = False
                    elif tiene_corruptos and not sin_identificar and not id_distinto:
                        categoria = "Archivos corruptos / 0 bytes"
                        razon = f"⚠ {len(corruptos_list)} archivo(s) corrupto(s) o < 1 MB detectado(s)."
                        sugerencia = "Clic derecho -> Ver episodios ignorados / mal nombrados / corruptos"
                    elif exceso_emby and not exceso_jf and j_ids:
                        categoria = "Falso positivo en EMBY"
                        lim_e = oficial_e if oficial_e else ep_emby_val
                        razon = f"⚠ Exceso capítulos en Emby: Disco tiene {ep_disco_val} ep. y Emby '{e_name_es}' solo {lim_e}."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, j_name_es, j_year, j_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar ficha JF: '{j_name_es}'"
                    elif exceso_jf and not exceso_emby and e_ids:
                        categoria = "Falso positivo en JELLYFIN"
                        lim_j = oficial_j if oficial_j else ep_jf_val
                        razon = f"⚠ Exceso capítulos en JF: Disco tiene {ep_disco_val} ep. y JF '{j_name_es}' solo {lim_j}."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar ficha Emby: '{e_name_es}'"
                    elif exceso_emby and exceso_jf:
                        categoria = "Ambos dudosos / Revisar"
                        lim_ref = oficial_e or oficial_j or max(ep_emby_val or 0, ep_jf_val or 0)
                        razon = f"⚠ Ambos falsos positivos: Disco tiene {ep_disco_val} ep. pero la ficha solo tiene {lim_ref}."
                        sugerencia = "Buscar manualmente la serie correcta con más episodios"
                    elif metraje_e_ok and metraje_j_mal:
                        categoria = "Falso positivo en JELLYFIN"
                        razon = f"✔ Metraje Emby ({tmdb_e['runtime']}m ≈ {duracion_real}m) vs JF ({tmdb_j['runtime']}m)."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar Emby: '{e_name_es}'"
                    elif metraje_j_ok and metraje_e_mal:
                        categoria = "Falso positivo en EMBY"
                        razon = f"✔ Metraje JF ({tmdb_j['runtime']}m ≈ {duracion_real}m) vs Emby ({tmdb_e['runtime']}m)."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, j_name_es, j_year, j_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar JF: '{j_name_es}'"
                    elif jf_imposible and not emby_imposible and e_ids:
                        categoria = "Falso positivo en JELLYFIN"
                        razon = f"⚠ Fecha imposible JF (archivo {anio_archivo}, JF {j_year})."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar Emby: '{e_name_es}'"
                    elif emby_imposible and not jf_imposible and j_ids:
                        categoria = "Falso positivo en EMBY"
                        razon = f"⚠ Fecha imposible EMBY (archivo {anio_archivo}, Emby {e_year})."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, j_name_es, j_year, j_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Usar JF: '{j_name_es}'"
                    elif sin_identificar:
                        categoria = "Jellyfin sin IDs (sin escanear)"
                        razon = f"JF sin IDs (Archivo: {duracion_real}m)" if duracion_real else "Jellyfin sin IDs asignados."
                        if (sim_emby >= 0.60 or metraje_e_ok) and e_ids and not emby_imposible and not metraje_e_mal:
                            reparable = True
                            nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                            sugerencia = f"Auto-reparar / Renombrar: {nuevo_nombre}" if nuevo_nombre else f"Auto-reparar ({e_ids})"
                        else:
                            sugerencia = "Revisar scrapers o identificar manualmente"
                    elif not id_igual and sim_emby < 0.45 and sim_jf >= 0.65 and not jf_imposible and not metraje_j_mal:
                        categoria = "Falso positivo en EMBY"
                        razon = "⚠ Falso positivo en EMBY (Jellyfin acertó)."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, j_name_es, j_year, j_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Corregir en EMBY ('{j_name_es}')"
                    elif not id_igual and sim_jf < 0.45 and sim_emby >= 0.65 and not emby_imposible and not metraje_e_mal:
                        categoria = "Falso positivo en JELLYFIN"
                        razon = "Falso positivo en JELLYFIN (Emby acertó)."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Identificar como '{e_name_es}'"
                    elif not sin_identificar and not id_distinto and not exceso_eps and tiene_mal_nombrados:
                        categoria = "Episodios mal nombrados"
                        razon = f"⚠ {len(mal_nombrados_list)} ep. no empiezan por el título de la serie."
                        sugerencia = "Clic derecho -> Ver episodios ignorados / mal nombrados"
                    else:
                        categoria = "Ambos dudosos / Revisar"
                        razon = f"Metraje disco: {duracion_real}m | Revisar IDs." if duracion_real else "IDs distintos y títulos ambiguos."
                        sugerencia = "Identificar manualmente en ambos servidores"

                    info_metraje = (
                        f"Duración real en disco: {duracion_real or '?'} min  |  "
                        f"Emby: {tmdb_e['runtime'] if tmdb_e and tmdb_e['runtime'] else '?'} min ('{e_name_es}')  |  "
                        f"JF: {tmdb_j['runtime'] if tmdb_j and tmdb_j['runtime'] else '?'} min ('{j_name_es}')"
                    )

                    resultados.append({
                        "categoria": categoria,
                        "tipo": tipo_item, "anio_disco": str(anio_archivo) if anio_archivo else "—",
                        "exceso_eps": exceso_eps, "mal_nombrados": tiene_mal_nombrados, "mal_nombrados_list": mal_nombrados_list, "corruptos": tiene_corruptos, "corruptos_list": corruptos_list, "faltan_fmt": faltan_fmt, "faltan_e_list": faltan_e_list, "faltan_j_list": faltan_j_list, "ep_disco": str(ep_disco_val) if ep_disco_val is not None else "—",
                        "ep_emby": str(ep_emby_val) if ep_emby_val is not None else "—",
                        "ep_jf": str(ep_jf_val) if ep_jf_val is not None else "—",
                        "ep_plex": str(plex_years.get(path.lower())[1]) if (tipo_item == "Series" and isinstance(plex_years.get(path.lower()), tuple) and plex_years.get(path.lower())[1]) else "—", "anio_emby": str(e_year) if e_year else "—", "anio_jf": str(j_year) if j_year else "—", "anio_plex": str(plex_years.get(path.lower())[0]) if (isinstance(plex_years.get(path.lower()), tuple) and plex_years.get(path.lower())[0]) else "—",
                        "archivo": nombre_real,
                        "emby": f"{e_name_es} ({e_year})".replace(" ()", ""),
                        "jellyfin": f"{j_name_es} ({j_year})".replace(" ()", ""),
                        "ruta": path,
                        "disco_etiqueta": etiqueta_vol,
                        "emby_ids": str(e_ids),
                        "jf_ids": str(j_ids),
                        "razon": razon,
                        "sugerencia": sugerencia,
                        "info_metraje": info_metraje,
                        "jf_id": j_item.get("Id"),
                        "raw_emby_ids": e_ids,
                        "reparable": reparable,
                        "nuevo_nombre": nuevo_nombre
                    })

            self.parent.after(0, self._finalizar_analisis, resultados, None)
        except Exception as e:
            self.parent.after(0, self._finalizar_analisis, [], str(e))
    def _finalizar_analisis(self, resultados, error):
        self.progress.stop()
        self.btn_analizar.config(state=tk.NORMAL)

        if error:
            self.status_var.set("Error durante el análisis.")
            messagebox.showerror("Error", f"No se pudo conectar:\n{error}")
            return

        self.discrepancias = resultados
        self._aplicar_filtro()
        if resultados:
            self.btn_exportar.config(state=tk.NORMAL)

        reparables = sum(1 for d in resultados if d["reparable"])
        renombrables = sum(1 for d in resultados if d["nuevo_nombre"])
        if reparables > 0:
            self.btn_reparar.config(state=tk.NORMAL)
        if renombrables > 0:
            self.btn_renombrar.config(state=tk.NORMAL)

        self.status_var.set(
            f"Discrepancias: {len(resultados)} | Auto-reparables API: {reparables} | Renombrables ES+ID: {renombrables}"
        )

    def iniciar_renombrado(self):
        sel = self.tree.selection()
        if sel:
            candidatos = [self.discrepancias[int(i)] for i in sel if self.discrepancias[int(i)]["nuevo_nombre"]]
        else:
            candidatos = [d for d in self.discrepancias if d["nuevo_nombre"]]

        if not candidatos:
            messagebox.showinfo("Sin candidatos", "No hay elementos con propuesta segura de renombrado en la selección.")
            return

        win = tk.Toplevel(self.parent)
        win.title(f"Vista Previa de Renombrado en Castellano ({len(candidatos)} elementos)")
        win.geometry("880x480")
        win.transient(self.parent)
        win.grab_set()

        ttk.Label(
            win,
            text="Se renombrarán en disco usando el título oficial en castellano (es-ES), año e ID:",
            font=("Segoe UI", 10, "bold"),
            padding=10
        ).pack(anchor=tk.W)

        txt = scrolledtext.ScrolledText(win, font=("Consolas", 9))
        txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        for c in candidatos:
            actual = os.path.basename(c["ruta"])
            txt.insert(tk.END, f"ACTUAL: {actual}\nNUEVO : {c['nuevo_nombre']}\n" + "-" * 75 + "\n")
        if mn:
            txt.insert(tk.END, f"=== NO EMPIEZAN POR EL TÍTULO DE LA SERIE ({len(mn)}) ===\n")
            for p in mn:
                txt.insert(tk.END, f" - {p}\n")
        if cr:
            txt.insert(tk.END, f"=== ARCHIVOS CORRUPTOS O < 1 MB ({len(cr)}) ===\n")
            for p in cr:
                txt.insert(tk.END, f" - {p}\n")
        txt.config(state=tk.DISABLED)

        btn_bar = ttk.Frame(win, padding=10)
        btn_bar.pack(fill=tk.X)

        def confirmar():
            win.destroy()
            self._ejecutar_renombrado(candidatos)

        ttk.Button(btn_bar, text="Cancelar", command=win.destroy).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(btn_bar, text=f"✔ Confirmar y Renombrar ({len(candidatos)})", command=confirmar).pack(side=tk.RIGHT)

    def _ejecutar_renombrado(self, candidatos):
        renombrados = 0
        errores = []
        for c in candidatos:
            ruta_origen = c["ruta"]
            carpeta = os.path.dirname(ruta_origen)
            ruta_destino = os.path.join(carpeta, c["nuevo_nombre"])
            try:
                if not os.path.exists(ruta_origen):
                    errores.append(f"No existe: {ruta_origen}")
                    continue
                if os.path.exists(ruta_destino):
                    errores.append(f"Ya existe destino: {ruta_destino}")
                    continue
                os.rename(ruta_origen, ruta_destino)
                renombrados += 1
            except Exception as e:
                errores.append(f"{os.path.basename(ruta_origen)}: {e}")

        msg = f"Renombrados correctamente en disco: {renombrados}/{len(candidatos)}."
        if errores:
            msg += f"\n\nErrores ({len(errores)}):\n" + "\n".join(errores[:10])
        msg += "\n\nRecuerda ejecutar 'Escanear archivos de biblioteca' en Emby y Jellyfin."
        messagebox.showinfo("Renombrado finalizado", msg)
        self.iniciar_analisis()
    def iniciar_autoreparacion(self):
        candidatos = [d for d in self.discrepancias if d["reparable"]]
        if not candidatos:
            return

        if not messagebox.askyesno(
            "Confirmar auto-reparación",
            f"Se van a inyectar los IDs de Emby en {len(candidatos)} elementos vacíos de Jellyfin y refrescar sus metadatos.\n\n¿Continuar?"
        ):
            return

        self.btn_reparar.config(state=tk.DISABLED)
        self.btn_analizar.config(state=tk.DISABLED)
        self.progress.config(mode="determinate", maximum=len(candidatos), value=0)
        threading.Thread(target=self._ejecutar_autoreparacion, args=(candidatos,), daemon=True).start()

    def _ejecutar_autoreparacion(self, candidatos):
        try:
            r_users = requests.get(f"{settings.JELLYFIN_BASE}/Users", headers=settings.JF_HEADERS, timeout=15)
            r_users.raise_for_status()
            admin_id = next((u["Id"] for u in r_users.json() if u.get("Policy", {}).get("IsAdministrator")), None)
            if not admin_id:
                raise RuntimeError("No se encontró un usuario administrador en Jellyfin.")

            total = len(candidatos)
            estimador = EstimadorTiempo(total, lambda msg: self.parent.after(0, lambda: self.status_var.set(msg)))
            reparados = 0
            errores = 0

            for idx, item in enumerate(candidatos, start=1):
                jf_item_id = item["jf_id"]
                try:
                    r_get = requests.get(
                        f"{settings.JELLYFIN_BASE}/Users/{admin_id}/Items/{jf_item_id}",
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    r_get.raise_for_status()
                    payload = r_get.json()

                    pids = payload.get("ProviderIds", {})
                    pids.update(item["raw_emby_ids"])
                    payload["ProviderIds"] = pids

                    r_post = requests.post(
                        f"{settings.JELLYFIN_BASE}/Items/{jf_item_id}",
                        json=payload,
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    r_post.raise_for_status()

                    requests.post(
                        f"{settings.JELLYFIN_BASE}/Items/{jf_item_id}/Refresh",
                        params={
                            "Recursive": "true",
                            "ImageRefreshMode": "Default",
                            "MetadataRefreshMode": "Default",
                            "ReplaceAllMetadata": "false",
                            "ReplaceAllImages": "false"
                        },
                        headers=settings.JF_HEADERS,
                        timeout=15
                    )
                    reparados += 1
                except Exception:
                    errores += 1

                estimador.comprobar(idx)
                self.parent.after(0, lambda v=idx, t=total, r=reparados: (
                    self.progress.config(value=v),
                    self.status_var.set(f"Auto-reparando: {v}/{t} procesados ({r} reparados)...")
                ))

            self.parent.after(0, lambda: messagebox.showinfo(
                "Auto-reparación completada",
                f"✔ Reparados: {reparados} | ✖ Errores: {errores}"
            ))
            self.parent.after(0, self.iniciar_analisis)
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error", f"Fallo en auto-reparación:\n{e}"))
            self.parent.after(0, lambda: self.btn_analizar.config(state=tk.NORMAL))

    def _aplicar_filtro(self):
        self.tree.delete(*self.tree.get_children())
        filtro = self.filtro_var.get()
        for idx, d in enumerate(self.discrepancias):
            coincide = (
                filtro == "Todos" or
                (filtro == "Solo Series" and d.get("tipo") == "Series") or (filtro == "Series con exceso de capítulos" and d.get("exceso_eps")) or (filtro == "Episodios mal nombrados" and d.get("mal_nombrados")) or (filtro == "Archivos corruptos / 0 bytes" and d.get("corruptos")) or
                (filtro == "Solo Películas" and d.get("tipo") == "Movie") or
                d["categoria"] == filtro
            )
            if coincide:
                vals = [d["tipo"], d.get("anio_disco", "—")]
                if self.usar_emby:
                    vals.append(d.get("anio_emby", "—"))
                if self.usar_jf:
                    vals.append(d.get("anio_jf", "—"))
                if self.usar_plex:
                    vals.append(d.get("anio_plex", "—"))
                vals.append(d.get("ep_disco", "—"))
                if self.usar_emby:
                    vals.append(d.get("ep_emby", "—"))
                if self.usar_jf:
                    vals.append(d.get("ep_jf", "—"))
                if self.usar_plex:
                    vals.append(d.get("ep_plex", "—"))
                vals.extend([d["archivo"], d.get("faltan_fmt", "—"), d["emby"], d["jellyfin"], d["razon"], d["sugerencia"]])
                self.tree.insert("", tk.END, iid=str(idx), values=tuple(vals))
        visibles = len(self.tree.get_children())
        self.status_var.set(f"Mostrando {visibles} de {len(self.discrepancias)} discrepancias (Filtro: {filtro}).")

    def ver_episodios_ignorados(self):
        sel = self.tree.selection()
        if not sel:
            return
        d = self.discrepancias[int(sel[0])]
        fe = d.get("faltan_e_list", [])
        fj = d.get("faltan_j_list", [])
        mn = d.get("mal_nombrados_list", [])
        cr = d.get("corruptos_list", [])
        if not fe and not fj and not mn and not cr:
            messagebox.showinfo("Sin archivos ignorados", "No se detectaron archivos omitidos ni mal nombrados en esta fila.")
            return

        win = tk.Toplevel(self.parent)
        win.title(f"Archivos ignorados - {d['archivo']}")
        win.geometry("820x460")
        txt = scrolledtext.ScrolledText(win, font=("Consolas", 9))
        txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        if fe:
            txt.insert(tk.END, f"=== IGNORADOS POR EMBY ({len(fe)}) ===\n")
            for p in fe:
                txt.insert(tk.END, f" - {p}\n")
            txt.insert(tk.END, "\n")
        if fj:
            txt.insert(tk.END, f"=== IGNORADOS POR JELLYFIN ({len(fj)}) ===\n")
            for p in fj:
                txt.insert(tk.END, f" - {p}\n")
        if mn:
            txt.insert(tk.END, f"=== NO EMPIEZAN POR EL TÍTULO DE LA SERIE ({len(mn)}) ===\n")
            for p in mn:
                txt.insert(tk.END, f" - {p}\n")
        if cr:
            txt.insert(tk.END, f"=== ARCHIVOS CORRUPTOS O < 1 MB ({len(cr)}) ===\n")
            for p in cr:
                txt.insert(tk.END, f" - {p}\n")
        txt.config(state=tk.DISABLED)

    def mostrar_menu_contextual(self, event):
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return
        if item_id not in self.tree.selection():
            self.tree.selection_set(item_id)
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def _obtener_ruta_seleccionada(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.discrepancias[int(sel[0])].get("ruta")

    def abrir_ubicacion_archivo(self):
        ruta = self._obtener_ruta_seleccionada()
        if not ruta:
            return
        ruta_norm = os.path.normpath(ruta)
        directorio = ruta_norm if os.path.isdir(ruta_norm) else os.path.dirname(ruta_norm)
        if os.path.exists(directorio):
            os.startfile(directorio)
        else:
            messagebox.showwarning("Ruta no encontrada", f"No se encontró en disco:\n{directorio}")

    def abrir_ubicacion_directorio(self):
        ruta = self._obtener_ruta_seleccionada()
        if not ruta:
            return
        ruta_norm = os.path.normpath(ruta)
        directorio = ruta_norm if os.path.isdir(ruta_norm) else os.path.dirname(ruta_norm)
        if os.path.exists(directorio):
            import subprocess
            subprocess.Popen(["explorer", "/select,", directorio])
        else:
            messagebox.showwarning("Directorio no encontrado", f"No se encontró el directorio:\n{directorio}")

    def _formatear_ficha_completa(self, item):
        ruta = item.get("ruta", "—")
        unidad = os.path.splitdrive(ruta)[0] if ruta and ruta != "—" else ""
        etiq = item.get("disco_etiqueta") or self._obtener_etiqueta_unidad(ruta)
        es_anim, info_anim = self._es_ruta_animacion(ruta)
        disco_str = f"{unidad}\\ [{etiq}]" if (unidad and etiq) else (f"{unidad}\\" if unidad else "Desconocido")
        if es_anim:
            disco_str += f"  -->  TIPO DETECTADO: ANIMACIÓN ({info_anim})"
        netflix_txt = item.get("netflix_info", "No analizado")
        return (
            f"Archivo/Carpeta : {item.get('archivo', '—')}  [{item.get('tipo', '?')}]\n"
            f"Disco Duro      : {disco_str}\n"
            f"Ruta completa   : {ruta}\n"
            f"Años (D/E/JF/Px): Disco {item.get('anio_disco','—')} | Emby {item.get('anio_emby','—')} | JF {item.get('anio_jf','—')} | Plex {item.get('anio_plex','—')}\n"
            f"Episodios       : Disco {item.get('ep_disco','—')} | Emby {item.get('ep_emby','—')} | JF {item.get('ep_jf','—')} | Plex {item.get('ep_plex','—')}\n"
            f"Metraje y Tít.  : {item.get('info_metraje', '—')}\n"
            f"IDs y Netflix   : Emby {item.get('emby_ids','{}')} | JF {item.get('jf_ids','{}')} | Netflix: {netflix_txt}\n"
            f"Diagnóstico     : {item.get('razon', '—')}  -->  {item.get('sugerencia', '—')}"
        )

    def mostrar_detalle(self, event):
        seleccion = self.tree.selection()
        if not seleccion:
            return
        item = self.discrepancias[int(seleccion[0])]
        texto = self._formatear_ficha_completa(item)
        self.txt_detalle.config(state=tk.NORMAL)
        self.txt_detalle.delete("1.0", tk.END)
        self.txt_detalle.insert(tk.END, texto)
        self.txt_detalle.config(state=tk.DISABLED)

    def exportar_csv(self):
        archivo = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("Archivo CSV", "*.csv")],
            initialfile="auditoria_metadatos.csv"
        )
        if not archivo:
            return
        with open(archivo, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["categoria", "tipo", "archivo", "emby", "jellyfin", "razon", "sugerencia", "info_metraje", "ruta", "emby_ids", "jf_ids"]
            )
            writer.writeheader()
            writer.writerows(self.discrepancias)
        messagebox.showinfo("Exportado", "Lista guardada correctamente.")
