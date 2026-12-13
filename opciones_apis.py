from datetime import date
import json
import os
import re
import tkinter as tk
from tkinter import ttk, messagebox
import requests
import settings

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api_cache.json")

class OpcionesAPIsMixin:
    def _registrar_peticion_api(self, proveedor):
        """Incrementa el contador diario real del proveedor (OMDb, TMDB, Trakt, Simkl) en api_cache.json"""
        self._cargar_cache_disco()
        hoy = date.today().isoformat()
        stats = getattr(self, "_api_usage_stats", None)
        if not isinstance(stats, dict) or stats.get("fecha") != hoy:
            stats = {"fecha": hoy, "OMDb": 0, "TMDB": 0, "Trakt": 0, "Simkl": 0, "TVDB": 0}
        stats[proveedor] = stats.get(proveedor, 0) + 1
        self._api_usage_stats = stats
        self._guardar_cache_disco()

    def _obtener_stats_hoy(self):
        self._cargar_cache_disco()
        hoy = date.today().isoformat()
        stats = getattr(self, "_api_usage_stats", None)
        if not isinstance(stats, dict) or stats.get("fecha") != hoy:
            return {"fecha": hoy, "OMDb": 0, "TMDB": 0, "Trakt": 0, "Simkl": 0, "TVDB": 0}
        return stats

    def _cargar_cache_disco(self):
        if getattr(self, "_cache_disco_cargada", False):
            return
        self._cache_disco_cargada = True
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if "_stats_hoy" in raw:
                    self._api_usage_stats = raw["_stats_hoy"]
                for k_str, val in raw.items():
                    if k_str == "_stats_hoy":
                        continue
                    partes = k_str.split("::", 1)
                    if len(partes) == 2:
                        self.tmdb_cache[(partes[0], partes[1])] = val
            except Exception:
                pass

    def _guardar_cache_disco(self):
        try:
            serializable = {}
            if getattr(self, '_api_usage_stats', None):
                serializable['_stats_hoy'] = self._api_usage_stats
            for k, val in self.tmdb_cache.items():
                if isinstance(k, tuple) and len(k) == 2 and val is not None:
                    serializable[f"{k[0]}::{k[1]}"] = val
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(serializable, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
    def _cargar_claves_extra(self):
        """Carga OMDb y TVDB desde config.py si existen"""
        cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.py")
        if not os.path.exists(cfg_path):
            return
        with open(cfg_path, "r", encoding="utf-8") as f:
            txt = f.read()
        for var in ("TMDB_API_KEY", "OMDB_API_KEY", "TVDB_API_KEY", "TRAKT_CLIENT_ID", "SIMKL_CLIENT_ID"):
            m = re.search(rf'^{var}\s*=\s*["\']([^"\']*)["\']', txt, flags=re.MULTILINE)
            if m and not getattr(settings, var, None):
                setattr(settings, var, m.group(1).strip())

    def _guardar_claves_en_config(self, claves_dict):
        cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.py")
        if not os.path.exists(cfg_path):
            return
        with open(cfg_path, "r", encoding="utf-8") as f:
            contenido = f.read()

        for var, val in claves_dict.items():
            setattr(settings, var, val)
            if re.search(rf"^{var}\s*=", contenido, flags=re.MULTILINE):
                contenido = re.sub(
                    rf'^{var}\s*=.*$',
                    f'{var} = "{val}"',
                    contenido,
                    flags=re.MULTILINE
                )
            else:
                contenido = contenido.rstrip() + f'\n{var} = "{val}"\n'

        with open(cfg_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(contenido)

    def abrir_ventana_opciones(self):
        self._cargar_claves_extra()
        win = tk.Toplevel(self.parent)
        win.title("Opciones - Configuración de APIs de Metadatos")
        win.geometry("560x530")
        win.resizable(False, False)
        win.transient(self.parent)
        win.grab_set()

        frame = ttk.Frame(win, padding=15)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text="Configura las API Keys gratuitas (deja vacía la que no uses):",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor=tk.W, pady=(0, 12))

        campos = (
            ("TMDB API Key (v3):", "TMDB_API_KEY", "themoviedb.org (Películas y Series)"),
            ("OMDb API Key:", "OMDB_API_KEY", "omdbapi.com (Solo pide email, consulta por IMDb ID)"),
            ("TheTVDB API Key (v4):", "TVDB_API_KEY", "thetvdb.com (Series y Anime)"),
            ("Trakt.tv Client ID:", "TRAKT_CLIENT_ID", "trakt.tv/oauth/applications (Consulta por TVDB, TMDB e IMDb)"),
            ("Simkl Client ID:", "SIMKL_CLIENT_ID", "https://simkl.com (Especializada en Anime y Series)"),
        )
        vars_ui = dict()

        for etiqueta, attr, ayuda in campos:
            row = ttk.Frame(frame)
            row.pack(fill=tk.X, pady=4)
            ttk.Label(row, text=etiqueta, width=22, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
            v = tk.StringVar(value=getattr(settings, attr, "") or "")
            vars_ui[attr] = v
            ttk.Entry(row, textvariable=v, width=42).pack(side=tk.LEFT, padx=(4, 0))
            ttk.Label(frame, text=f"   ↳ {ayuda}", foreground="#666666", font=("Segoe UI", 8)).pack(anchor=tk.W, pady=(0, 4))

        # Panel de consumo diario de peticiones API
        stats = self._obtener_stats_hoy()
        stats_box = ttk.LabelFrame(frame, text=f"Consumo real de peticiones API hoy ({stats['fecha']}) [Sin caché]", padding=8)
        stats_box.pack(fill=tk.X, pady=(10, 4))

        lbl_stats_var = tk.StringVar(
            value=(
                f"OMDb: {stats.get('OMDb', 0)} / 1000    |    "
                f"TMDB: {stats.get('TMDB', 0)}    |    "
                f"Trakt: {stats.get('Trakt', 0)}    |    "
                f"Simkl: {stats.get('Simkl', 0)}"
            )
        )
        ttk.Label(stats_box, textvariable=lbl_stats_var, font=("Consolas", 9, "bold"), foreground="#1a5fb4").pack(side=tk.LEFT)

        def reset_stats():
            self._api_usage_stats = {"fecha": date.today().isoformat(), "OMDb": 0, "TMDB": 0, "Trakt": 0, "Simkl": 0, "TVDB": 0}
            self._guardar_cache_disco()
            lbl_stats_var.set("OMDb: 0 / 1000    |    TMDB: 0    |    Trakt: 0    |    Simkl: 0")

        ttk.Button(stats_box, text="Reiniciar", command=reset_stats, width=10).pack(side=tk.RIGHT)

        def guardar():
            nuevas = {k: v.get().strip() for k, v in vars_ui.items()}
            try:
                self._guardar_claves_en_config(nuevas)
                self.tmdb_cache.clear(); self._guardar_cache_disco()
                messagebox.showinfo("Guardado", "Claves API guardadas en config.py.\nPulsa '▶ Analizar' para aplicarlas.", parent=win)
                win.destroy()
            except Exception as e:
                messagebox.showerror("Error", f"No se pudo guardar en config.py:\n{e}", parent=win)

        btn_bar = ttk.Frame(frame, padding=(0, 14, 0, 0))
        btn_bar.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Button(btn_bar, text="Cancelar", command=win.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btn_bar, text="💾 Guardar Opciones", command=guardar).pack(side=tk.RIGHT)

    def _consultar_omdb_imdb(self, imdb_id):
        self._cargar_cache_disco()
        api_key = getattr(settings, "OMDB_API_KEY", "")
        if not api_key or not imdb_id:
            return None
        key = ("omdb", str(imdb_id))
        if key in self.tmdb_cache:
            return self.tmdb_cache[key]
        try:
            r = requests.get(
                "https://omdbapi.com",
                params={"i": imdb_id, "apikey": api_key},
                timeout=4
            )
            if r.status_code == 200:
                d = r.json()
                if d.get("Response") == "True":
                    titulo = d.get("Title", "")
                    anio_m = re.search(r"(\d{4})", str(d.get("Year", "")))
                    anio = int(anio_m.group(1)) if anio_m else None
                    rt_m = re.search(r"(\d+)", str(d.get("Runtime", "")))
                    runtime = int(rt_m.group(1)) if rt_m else None
                    generos = [g.strip().lower() for g in d.get("Genre", "").split(",") if g.strip()]
                    info = {"title_es": titulo, "year": anio, "runtime": runtime, "genres": generos}
                    self.tmdb_cache[key] = info
                    self._guardar_cache_disco()
                    return info
        except Exception:
            pass
        self.tmdb_cache[key] = None
        return None

    def _consultar_simkl(self, item_type, ids_dict):
        client_id = getattr(settings, "SIMKL_CLIENT_ID", "")
        if not client_id or not ids_dict:
            return None
        self._cargar_cache_disco()

        params = {"client_id": client_id, "extended": "full"}
        id_tag = None
        for k_srv, k_simkl in (("Tvdb", "tvdb"), ("Imdb", "imdb"), ("IMDB", "imdb"), ("Tmdb", "tmdb")):
            if ids_dict.get(k_srv):
                params[k_simkl] = str(ids_dict[k_srv])
                id_tag = f"{k_simkl}_{ids_dict[k_srv]}"
                break
        if not id_tag:
            return None

        cache_key = (f"simkl_{item_type}", id_tag)
        if cache_key in self.tmdb_cache:
            return self.tmdb_cache[cache_key]

        try:
            r = requests.get("https://simkl.com", params=params, timeout=4)
            if r.status_code == 200:
                resultados = r.json()
                if resultados:
                    d = resultados[0]
                    es_anime = d.get("type") == "anime"
                    generos = [g.lower() for g in d.get("genres", [])]
                    if es_anime and "animation" not in generos:
                        generos.append("animation")
                    info = {
                        "title_es": d.get("title", ""),
                        "year": d.get("year"),
                        "runtime": d.get("runtime"),
                        "genres": generos,
                    }
                    self.tmdb_cache[cache_key] = info
                    self._guardar_cache_disco()
                    return info
        except Exception:
            pass
        return None

    def _consultar_trakt(self, item_type, ids_dict):
        client_id = getattr(settings, "TRAKT_CLIENT_ID", "")
        if not client_id or not ids_dict:
            return None
        self._cargar_cache_disco()

        id_type, id_val = None, None
        for k_srv, k_trakt in (("Tvdb", "tvdb"), ("Imdb", "imdb"), ("IMDB", "imdb"), ("Tmdb", "tmdb")):
            if ids_dict.get(k_srv):
                id_type, id_val = k_trakt, str(ids_dict[k_srv])
                break
        if not id_type:
            return None

        trakt_type = "movie" if item_type == "Movie" else "show"
        cache_key = (f"trakt_{trakt_type}_{id_type}", id_val)
        if cache_key in self.tmdb_cache:
            return self.tmdb_cache[cache_key]

        try:
            headers = {
                "Content-Type": "application/json",
                "trakt-api-version": "2",
                "trakt-api-key": client_id,
            }
            r = requests.get(
                f"https://trakt.tv{id_type}/{id_val}",
                params={"type": trakt_type, "extended": "full"},
                headers=headers,
                timeout=4
            )
            if r.status_code == 200:
                resultados = r.json()
                if resultados and trakt_type in resultados[0]:
                    d = resultados[0][trakt_type]
                    info = {
                        "title_es": d.get("title", ""),
                        "year": d.get("year"),
                        "runtime": d.get("runtime"),
                        "genres": [g.lower() for g in d.get("genres", [])],
                    }
                    self.tmdb_cache[cache_key] = info
                    self._guardar_cache_disco()
                    return info
        except Exception:
            pass
        return None
