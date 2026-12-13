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
from diag_reparar import RepararMixin
from diag_renombrar import RenombrarMixin
from diag_auditoria_disco import AuditoriaDiscoMixin
from diag_consultas import ConsultasMixin
from diag_motor import MotorComparacionMixin
from diag_duplicados import DuplicadosMixin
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

class TabDiagnostico(DetectorNetflixMixin, TooltipDetalleMixin, OpcionesAPIsMixin, RepararMixin, RenombrarMixin, AuditoriaDiscoMixin, ConsultasMixin, MotorComparacionMixin, DuplicadosMixin):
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

        ttk.Button(
            right_bar, text="👯 Buscar Duplicados", command=self.iniciar_busqueda_duplicados, width=24
        ).pack(fill=tk.X, pady=(0, 6))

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
                "Ambos dudosos / Revisar",
                "Auto-reparables (API)",
                "Renombrables (ES + ID)",
                "Auto-reparables + Renombrables"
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
            ("faltan", "Ignorados / Estado", 150, True),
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




    def _aplicar_filtro(self):
        self.tree.delete(*self.tree.get_children())
        filtro = self.filtro_var.get()
        for idx, d in enumerate(self.discrepancias):
            coincide = (
                filtro == "Todos" or
                (filtro == "Solo Series" and d.get("tipo") == "Series") or (filtro == "Series con exceso de capítulos" and d.get("exceso_eps")) or (filtro == "Episodios mal nombrados" and d.get("mal_nombrados")) or (filtro == "Archivos corruptos / 0 bytes" and d.get("corruptos")) or
                (filtro == "Solo Películas" and d.get("tipo") == "Movie") or
                (filtro == "Auto-reparables (API)" and bool(d.get("reparable"))) or
                (filtro == "Renombrables (ES + ID)" and bool(d.get("nuevo_nombre"))) or
                (filtro == "Auto-reparables + Renombrables" and (bool(d.get("reparable")) or bool(d.get("nuevo_nombre")))) or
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

