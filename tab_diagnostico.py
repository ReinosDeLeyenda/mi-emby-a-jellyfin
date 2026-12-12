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

class TabDiagnostico:
    def __init__(self, parent):
        self.parent = parent
        self.discrepancias = []
        self.tmdb_cache = {}
        self._construir_ui()

    def _construir_ui(self):
        top_frame = ttk.Frame(self.parent, padding=10)
        top_frame.pack(fill=tk.X)

        tmdb_estado = "TMDB es-ES + Metraje: ACTIVO" if settings.TMDB_API_KEY else "TMDB_API_KEY no conf. (sin metraje)"
        self.lbl_titulo = ttk.Label(
            top_frame,
            text=f"Auditoría Cruzada ({tmdb_estado})",
            font=("Segoe UI", 10, "bold")
        )
        self.lbl_titulo.pack(side=tk.LEFT)

        ttk.Button(
            top_frame, text="🔑 API Key TMDB", command=self.configurar_tmdb_key
        ).pack(side=tk.LEFT, padx=(10, 0))

        self.btn_exportar = ttk.Button(
            top_frame, text="Exportar CSV", command=self.exportar_csv, state=tk.DISABLED
        )
        self.btn_exportar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_renombrar = ttk.Button(
            top_frame, text="🏷 Renombrar en Disco (ES + ID)", command=self.iniciar_renombrado, state=tk.DISABLED
        )
        self.btn_renombrar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_reparar = ttk.Button(
            top_frame, text="⚡ Auto-reparar Vacíos (API)", command=self.iniciar_autoreparacion, state=tk.DISABLED
        )
        self.btn_reparar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_analizar = ttk.Button(
            top_frame, text="▶ Analizar", command=self.iniciar_analisis
        )
        self.btn_analizar.pack(side=tk.RIGHT)

        filter_frame = ttk.Frame(self.parent, padding=(10, 0, 10, 6))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filtrar diagnóstico:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.filtro_var = tk.StringVar(value="Todos")
        cb_filtro = ttk.Combobox(
            filter_frame,
            textvariable=self.filtro_var,
            values=[
                "Todos",
                "Falso positivo en EMBY",
                "Falso positivo en JELLYFIN",
                "Jellyfin sin IDs (sin escanear)",
                "Ambos dudosos / Revisar"
            ],
            state="readonly",
            width=30
        )
        cb_filtro.pack(side=tk.LEFT, padx=8)
        cb_filtro.bind("<<ComboboxSelected>>", lambda e: self._aplicar_filtro())

        self.progress = ttk.Progressbar(self.parent, mode="indeterminate")
        self.progress.pack(fill=tk.X, padx=10)

        table_frame = ttk.Frame(self.parent, padding=10)
        table_frame.pack(fill=tk.BOTH, expand=True)

        columnas = ("tipo", "archivo", "emby", "jellyfin", "razon", "sugerencia")
        self.tree = ttk.Treeview(table_frame, columns=columnas, show="headings", selectmode="extended")

        for col, txt, w in [
            ("tipo", "Tipo", 60),
            ("archivo", "Nombre Real (Disco)", 185),
            ("emby", "En Emby", 175),
            ("jellyfin", "En Jellyfin", 175),
            ("razon", "Diagnóstico (Metraje/Fecha)", 215),
            ("sugerencia", "Acción Recomendada (ES)", 240),
        ]:
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=tk.CENTER if col == "tipo" else tk.W)

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.mostrar_detalle)

        detail_frame = ttk.LabelFrame(self.parent, text="Detalle técnico (Metraje, Títulos ES y Rutas)", padding=10)
        detail_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        self.txt_detalle = tk.Text(detail_frame, height=4, wrap=tk.WORD, state=tk.DISABLED, bg="#f4f4f4")
        self.txt_detalle.pack(fill=tk.X)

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

        estado = "TMDB es-ES + Metraje: ACTIVO" if nueva else "TMDB_API_KEY no conf. (sin metraje)"
        self.lbl_titulo.config(text=f"Auditoría Cruzada ({estado})")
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
            "Fields": "Path,ProviderIds,OriginalTitle,RunTimeTicks"
        }
        res = requests.get(f"{base_url}/Items", params=params, headers=headers, timeout=40)
        res.raise_for_status()
        return res.json().get("Items", [])

    def _consultar_tmdb_es(self, item_type, tmdb_id):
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
                timeout=8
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
    def _ejecutar_comparacion(self):
        try:
            emby_items = self._get_items(settings.EMBY_BASE, settings.EMBY_HEADERS)
            jf_items = self._get_items(settings.JELLYFIN_BASE, settings.JF_HEADERS)

            jf_by_path = {item.get("Path"): item for item in jf_items if item.get("Path")}
            resultados = []

            for e_item in emby_items:
                path = e_item.get("Path")
                if not path or path not in jf_by_path:
                    continue

                j_item = jf_by_path[path]
                e_ids = e_item.get("ProviderIds", {})
                j_ids = j_item.get("ProviderIds", {})

                sin_identificar = not j_ids
                id_distinto = (
                    (e_ids.get("Tmdb") and j_ids.get("Tmdb") and e_ids.get("Tmdb") != j_ids.get("Tmdb")) or
                    (e_ids.get("Imdb") and j_ids.get("Imdb") and e_ids.get("Imdb") != j_ids.get("Imdb"))
                )

                if sin_identificar or id_distinto:
                    tipo_item = e_item.get("Type")
                    nombre_real = os.path.splitext(os.path.basename(path))[0]

                    ticks = e_item.get("RunTimeTicks") or j_item.get("RunTimeTicks") or 0
                    duracion_real = round(ticks / 600000000) if ticks > 0 else None

                    tmdb_e = self._consultar_tmdb_es(tipo_item, e_ids.get("Tmdb"))
                    tmdb_j = self._consultar_tmdb_es(tipo_item, j_ids.get("Tmdb"))

                    e_name_es = (tmdb_e["title_es"] if tmdb_e and tmdb_e["title_es"] else e_item.get("Name", ""))
                    j_name_es = (tmdb_j["title_es"] if tmdb_j and tmdb_j["title_es"] else j_item.get("Name", ""))
                    e_year = (tmdb_e["year"] if tmdb_e and tmdb_e["year"] else e_item.get("ProductionYear"))
                    j_year = (tmdb_j["year"] if tmdb_j and tmdb_j["year"] else j_item.get("ProductionYear"))

                    diff_min_e = abs(duracion_real - tmdb_e["runtime"]) if (tipo_item == "Movie" and duracion_real and tmdb_e and tmdb_e["runtime"]) else None
                    diff_min_j = abs(duracion_real - tmdb_j["runtime"]) if (tipo_item == "Movie" and duracion_real and tmdb_j and tmdb_j["runtime"]) else None

                    metraje_e_ok = diff_min_e is not None and diff_min_e <= 5
                    metraje_j_ok = diff_min_j is not None and diff_min_j <= 5
                    metraje_e_mal = diff_min_e is not None and diff_min_e > 12
                    metraje_j_mal = diff_min_j is not None and diff_min_j > 12

                    sim_emby = max(similitud(nombre_real, e_name_es), similitud(nombre_real, e_item.get("Name", "")), similitud(nombre_real, e_item.get("OriginalTitle", "")))
                    sim_jf = max(similitud(nombre_real, j_name_es), similitud(nombre_real, j_item.get("Name", "")), similitud(nombre_real, j_item.get("OriginalTitle", "")))

                    anio_archivo = None
                    try:
                        if os.path.exists(path):
                            anio_archivo = datetime.fromtimestamp(os.path.getmtime(path)).year
                    except Exception:
                        pass

                    jf_imposible = bool(anio_archivo and j_year and int(j_year) > anio_archivo + 1)
                    emby_imposible = bool(anio_archivo and e_year and int(e_year) > anio_archivo + 1)

                    reparable = False
                    nuevo_nombre = None

                    if metraje_e_ok and metraje_j_mal:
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
                    elif sim_emby < 0.45 and sim_jf >= 0.65 and not jf_imposible and not metraje_j_mal:
                        categoria = "Falso positivo en EMBY"
                        razon = "⚠ Falso positivo en EMBY (Jellyfin acertó)."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, j_name_es, j_year, j_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Corregir en EMBY ('{j_name_es}')"
                    elif sim_jf < 0.45 and sim_emby >= 0.65 and not emby_imposible and not metraje_e_mal:
                        categoria = "Falso positivo en JELLYFIN"
                        razon = "Falso positivo en JELLYFIN (Emby acertó)."
                        nuevo_nombre = self._calcular_nuevo_nombre(path, e_name_es, e_year, e_ids)
                        sugerencia = f"Renombrar a: {nuevo_nombre}" if nuevo_nombre else f"Identificar como '{e_name_es}'"
                    else:
                        categoria = "Ambos dudosos / Revisar"
                        razon = f"Metraje disco: {duracion_real}m | Revisar IDs." if duracion_real else "IDs distintos y títulos ambiguos."
                        sugerencia = "Identificar manualmente en ambos servidores"

                    info_metraje = (
                        f"Duración real en disco: {duracion_real or '?'} min  |  "
                        f"TMDB Emby: {tmdb_e['runtime'] if tmdb_e and tmdb_e['runtime'] else '?'} min ('{e_name_es}')  |  "
                        f"TMDB JF: {tmdb_j['runtime'] if tmdb_j and tmdb_j['runtime'] else '?'} min ('{j_name_es}')"
                    )

                    resultados.append({
                        "categoria": categoria,
                        "tipo": tipo_item,
                        "archivo": nombre_real,
                        "emby": f"{e_name_es} ({e_year})".replace(" ()", ""),
                        "jellyfin": f"{j_name_es} ({j_year})".replace(" ()", ""),
                        "ruta": path,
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
            if filtro == "Todos" or d["categoria"] == filtro:
                self.tree.insert("", tk.END, iid=str(idx), values=(
                    d["tipo"], d["archivo"], d["emby"], d["jellyfin"], d["razon"], d["sugerencia"]
                ))
        visibles = len(self.tree.get_children())
        self.status_var.set(f"Mostrando {visibles} de {len(self.discrepancias)} discrepancias (Filtro: {filtro}).")

    def mostrar_detalle(self, event):
        seleccion = self.tree.selection()
        if not seleccion:
            return
        item = self.discrepancias[int(seleccion[0])]
        texto = (
            f"Ruta en disco:  {item['ruta']}\n"
            f"{item['info_metraje']}\n"
            f"IDs Emby/JF:    {item['emby_ids']}  |  {item['jf_ids']}   -->   {item['sugerencia']}"
        )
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
