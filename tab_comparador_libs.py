import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import xml.etree.ElementTree as ET
import requests
import settings

class TabComparadorLibs:
    def __init__(self, parent):
        self.parent = parent
        self.comparaciones = []
        self.usar_plex = bool(settings.PLEX_BASE and settings.PLEX_TOKEN)
        self._construir_ui()

    def _construir_ui(self):
        header = ttk.Frame(self.parent, padding=(12, 10))
        header.pack(fill=tk.X)

        titulo = "Comparador de Bibliotecas y Proveedores (Emby / Jellyfin" + (" / Plex)" if self.usar_plex else ")")
        ttk.Label(header, text=titulo, font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT)

        self.btn_clonar = ttk.Button(
            header, text="⚡ Igualar Proveedores (Emby -> JF)", command=self.iniciar_sincronizacion, state=tk.DISABLED
        )
        self.btn_clonar.pack(side=tk.RIGHT, padx=(5, 0))

        self.btn_cargar = ttk.Button(
            header, text="↻ Analizar Bibliotecas", command=self.iniciar_analisis
        )
        self.btn_cargar.pack(side=tk.RIGHT)

        filter_frame = ttk.Frame(self.parent, padding=(12, 0, 12, 8))
        filter_frame.pack(fill=tk.X)

        ttk.Label(filter_frame, text="Filtrar:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.filtro_var = tk.StringVar(value="Todas")
        cb_filtro = ttk.Combobox(
            filter_frame,
            textvariable=self.filtro_var,
            values=["Todas", "Iguales (Verde)", "Con diferencias", "Faltan en JF"],
            state="readonly",
            width=20
        )
        cb_filtro.pack(side=tk.LEFT, padx=8)
        cb_filtro.bind("<<ComboboxSelected>>", lambda e: self._aplicar_filtro())

        tk.Label(filter_frame, text="  ✔ Igual / Equivalente  ", bg="#d4edda", fg="#155724", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=6)
        tk.Label(filter_frame, text="  ⚠ Diferente  ", bg="#fff3cd", fg="#856404", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=4)
        tk.Label(filter_frame, text="  ✖ Falta en JF  ", bg="#f8d7da", fg="#721c24", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=4)

        table_frame = ttk.Frame(self.parent, padding=(10, 0, 10, 8))
        table_frame.pack(fill=tk.BOTH, expand=True)

        cols_base = [
            ("biblioteca", "Biblioteca", 155, tk.W),
            ("tipo_emby", "Tipo Emby", 85, tk.CENTER),
            ("emby_prov", "Proveedores Emby", 210, tk.W),
            ("tipo_jf", "Tipo JF", 85, tk.CENTER),
            ("jf_prov", "Proveedores Jellyfin", 210, tk.W),
        ]
        if self.usar_plex:
            cols_base.extend([
                ("tipo_plex", "Tipo Plex", 85, tk.CENTER),
                ("plex_prov", "Agente Plex", 140, tk.W),
            ])
        cols_base.append(("estado", "Diagnóstico", 190, tk.W))

        self.columnas_activas = [c[0] for c in cols_base]
        self.tree = ttk.Treeview(table_frame, columns=self.columnas_activas, show="headings", selectmode="extended")

        self.tree.tag_configure("igual", background="#d4edda", foreground="#155724")
        self.tree.tag_configure("distinta", background="#fff3cd", foreground="#856404")
        self.tree.tag_configure("falta", background="#f8d7da", foreground="#721c24")

        for col, txt, w, anc in cols_base:
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=anc)

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        settings.habilitar_orden_treeview(self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self.mostrar_detalle)

        detail_frame = ttk.LabelFrame(self.parent, text="Detalle completo de proveedores e idioma", padding=8)
        detail_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        self.txt_detalle = scrolledtext.ScrolledText(detail_frame, height=6, state=tk.DISABLED, font=("Consolas", 9), bg="#f4f4f4")
        self.txt_detalle.pack(fill=tk.X)

        self.status_var = tk.StringVar(value="Pulsa 'Analizar Bibliotecas' para comparar los servidores configurados.")
        ttk.Label(self.parent, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(10, 4)).pack(fill=tk.X)

    def iniciar_analisis(self):
        self.btn_cargar.config(state=tk.DISABLED)
        self.btn_clonar.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.status_var.set("Leyendo configuración de bibliotecas en los servidores...")
        threading.Thread(target=self._ejecutar_analisis, daemon=True).start()
    def _extraer_mapa_fetchers(self, lib_options):
        mapa = {}
        resumen = []
        detalle = []
        for t in lib_options.get("TypeOptions", []):
            tipo_item = t.get("Type", "")
            fetchers = t.get("MetadataFetchers", [])
            if fetchers:
                mapa[tipo_item] = fetchers
                resumen.append(f"{tipo_item}: {', '.join(fetchers)}")
                detalle.append(f"  - {tipo_item}: {' > '.join(fetchers)}")
        return mapa, " | ".join(resumen) or "Sin proveedores", "\n".join(detalle) or "  (Ninguno)"

    def _son_equivalentes(self, e_mapa, j_mapa):
        if not e_mapa and not j_mapa:
            return True
        for tipo, e_list in e_mapa.items():
            if not e_list:
                continue
            j_list = [f for f in j_mapa.get(tipo, []) if f != "Missing Episode Fetcher"]
            if not j_list or j_list[0] != e_list[0]:
                return False
            for f in e_list:
                if f not in j_list:
                    return False
        return True

    def _obtener_bibliotecas_plex(self):
        if not self.usar_plex:
            return {}, {}
        by_name = {}
        by_path = {}
        try:
            r = requests.get(f"{settings.PLEX_BASE}/library/sections", headers=settings.PLEX_HEADERS, timeout=10)
            if r.status_code == 200:
                root_xml = ET.fromstring(r.text)
                for d in root_xml.findall("Directory"):
                    info = {
                        "name": d.attrib.get("title", ""),
                        "type": d.attrib.get("type", "N/A"),
                        "agent": d.attrib.get("agent", "N/A").replace("tv.plex.agents.", ""),
                        "lang": d.attrib.get("language", "auto")
                    }
                    by_name[info["name"].lower()] = info
                    for loc in d.findall("Location"):
                        p = loc.attrib.get("path", "").lower()
                        if p:
                            by_path[p] = info
        except Exception:
            pass
        return by_name, by_path
    def _ejecutar_analisis(self):
        try:
            r_e = requests.get(f"{settings.EMBY_BASE}/Library/VirtualFolders", headers=settings.EMBY_HEADERS, timeout=15)
            r_e.raise_for_status()
            emby_libs = r_e.json()

            r_j = requests.get(f"{settings.JELLYFIN_BASE}/Library/VirtualFolders", headers=settings.JF_HEADERS, timeout=15)
            r_j.raise_for_status()
            jf_libs = r_j.json()

            plex_by_name, plex_by_path = self._obtener_bibliotecas_plex()

            jf_by_name = {lib["Name"].lower(): lib for lib in jf_libs}
            jf_by_path = {loc.lower(): lib for lib in jf_libs for loc in lib.get("Locations", [])}

            resultados = []
            for e_lib in emby_libs:
                if e_lib.get("CollectionType", "").lower() in ("playlists", "boxsets"):
                    continue

                nombre = e_lib.get("Name", "Sin nombre")
                e_locs = [l.lower() for l in e_lib.get("Locations", [])]
                e_tipo = e_lib.get("CollectionType") or "mixed"

                j_lib = jf_by_name.get(nombre.lower()) or next((jf_by_path[l] for l in e_locs if l in jf_by_path), None)
                p_lib = plex_by_name.get(nombre.lower()) or next((plex_by_path[l] for l in e_locs if l in plex_by_path), None)

                e_opts = e_lib.get("LibraryOptions", {})
                e_mapa, e_res, e_det = self._extraer_mapa_fetchers(e_opts)
                e_lang = e_opts.get("PreferredMetadataLanguage") or "auto"

                p_tipo = p_lib["type"] if p_lib else "—"
                p_res = f"{p_lib['agent']} ({p_lib['lang']})" if p_lib else "No en Plex"
                detalle_plex = f"\n\nPLEX ({p_lib['name']} | Tipo: {p_tipo} | Idioma: {p_lib['lang']}):\n  - Agente: {p_lib['agent']}" if (self.usar_plex and p_lib) else ""

                if not j_lib:
                    resultados.append({
                        "tag": "falta",
                        "nombre": nombre,
                        "tipo_emby": e_tipo,
                        "emby_res": e_res,
                        "tipo_jf": "—",
                        "jf_res": "— No existe en Jellyfin —",
                        "tipo_plex": p_tipo,
                        "plex_res": p_res,
                        "estado": "✖ Falta en Jellyfin",
                        "detalle": f"EMBY ({nombre} | Tipo: {e_tipo} | Idioma: {e_lang}):\n{e_det}\n\nJELLYFIN:\n  No encontrada.{detalle_plex}",
                        "e_lib": e_lib,
                        "j_lib": None
                    })
                    continue

                j_tipo = j_lib.get("CollectionType") or "mixed"
                j_opts = j_lib.get("LibraryOptions", {})
                j_mapa, j_res, j_det = self._extraer_mapa_fetchers(j_opts)
                j_lang = j_opts.get("PreferredMetadataLanguage") or "auto"

                equivalentes = self._son_equivalentes(e_mapa, j_mapa)

                if equivalentes and e_lang == j_lang and e_tipo == j_tipo:
                    tag = "igual"
                    estado = "✔ Igual (Tipo y scrapers)"
                elif e_tipo != j_tipo:
                    tag = "distinta"
                    estado = f"⚠ Tipo distinto ({e_tipo} vs {j_tipo})"
                elif equivalentes and e_lang != j_lang:
                    tag = "distinta"
                    estado = f"⚠ Idioma distinto ({e_lang} vs {j_lang})"
                elif "TheTVDB" in e_res and "TheTVDB" not in j_res:
                    tag = "distinta"
                    estado = "⚠ Falta TheTVDB en JF"
                else:
                    tag = "distinta"
                    estado = "⚠ Prioridad/Scrapers distintos"

                resultados.append({
                    "tag": tag,
                    "nombre": nombre if nombre == j_lib["Name"] else f"{nombre} / {j_lib['Name']}",
                    "tipo_emby": e_tipo,
                    "emby_res": e_res,
                    "tipo_jf": j_tipo,
                    "jf_res": j_res,
                    "tipo_plex": p_tipo,
                    "plex_res": p_res,
                    "estado": estado,
                    "detalle": (
                        f"EMBY ({e_lib['Name']} | Tipo: {e_tipo} | Idioma: {e_lang}):\n{e_det}\n\n"
                        f"JELLYFIN ({j_lib['Name']} | Tipo: {j_tipo} | Idioma: {j_lang}):\n{j_det}{detalle_plex}"
                    ),
                    "e_lib": e_lib,
                    "j_lib": j_lib
                })

            self.comparaciones = resultados
            self.parent.after(0, self._finalizar_analisis)
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error", f"No se pudieron leer las bibliotecas:\n{e}"))
        finally:
            self.parent.after(0, lambda: self.btn_cargar.config(state=tk.NORMAL))

    def _finalizar_analisis(self):
        self._aplicar_filtro()
        if any(c["j_lib"] for c in self.comparaciones):
            self.btn_clonar.config(state=tk.NORMAL)

    def _aplicar_filtro(self):
        self.tree.delete(*self.tree.get_children())
        filtro = self.filtro_var.get()
        iguales = sum(1 for c in self.comparaciones if c["tag"] == "igual")
        distintas = sum(1 for c in self.comparaciones if c["tag"] == "distinta")
        faltan = sum(1 for c in self.comparaciones if c["tag"] == "falta")

        for idx, c in enumerate(self.comparaciones):
            if filtro == "Iguales (Verde)" and c["tag"] != "igual":
                continue
            if filtro == "Con diferencias" and c["tag"] != "distinta":
                continue
            if filtro == "Faltan en JF" and c["tag"] != "falta":
                continue

            vals = [c["nombre"], c["tipo_emby"], c["emby_res"], c["tipo_jf"], c["jf_res"]]
            if self.usar_plex:
                vals.extend([c["tipo_plex"], c["plex_res"]])
            vals.append(c["estado"])

            self.tree.insert("", tk.END, iid=str(idx), values=tuple(vals), tags=(c["tag"],))

        self.status_var.set(f"Total: {len(self.comparaciones)} | ✔ Iguales: {iguales} | ⚠ Diferentes: {distintas} | ✖ Faltan: {faltan}")

    def mostrar_detalle(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.comparaciones[int(sel[0])]
        self.txt_detalle.config(state=tk.NORMAL)
        self.txt_detalle.delete("1.0", tk.END)
        self.txt_detalle.insert(tk.END, item["detalle"])
        self.txt_detalle.config(state=tk.DISABLED)

    def iniciar_sincronizacion(self):
        sel = self.tree.selection()
        objetivos = [self.comparaciones[int(i)] for i in sel] if sel else [c for c in self.comparaciones if c["tag"] == "distinta"]
        objetivos = [o for o in objetivos if o["j_lib"] is not None]

        if not objetivos:
            messagebox.showinfo("Todo igualado", "No hay bibliotecas diferentes pendientes de igualar.")
            return

        alcance = "las bibliotecas seleccionadas" if sel else f"las {len(objetivos)} bibliotecas diferentes"
        if not messagebox.askyesno(
            "Confirmar clonado de proveedores",
            f"Se copiará el orden de proveedores de metadatos e idioma desde Emby hacia Jellyfin en {alcance}.\n\n¿Continuar?"
        ):
            return

        self.btn_clonar.config(state=tk.DISABLED)
        threading.Thread(target=self._ejecutar_clonado, args=(objetivos,), daemon=True).start()

    def _ejecutar_clonado(self, objetivos):
        aplicadas = 0
        for obj in objetivos:
            try:
                e_opts = obj["e_lib"].get("LibraryOptions", {})
                j_lib = obj["j_lib"]
                j_opts = j_lib.get("LibraryOptions", {})

                j_opts["PreferredMetadataLanguage"] = e_opts.get("PreferredMetadataLanguage", j_opts.get("PreferredMetadataLanguage"))
                j_opts["MetadataCountryCode"] = e_opts.get("MetadataCountryCode", j_opts.get("MetadataCountryCode"))

                e_types = {t["Type"]: t for t in e_opts.get("TypeOptions", [])}
                for jt in j_opts.get("TypeOptions", []):
                    et = e_types.get(jt["Type"])
                    if et:
                        jt["MetadataFetchers"] = et.get("MetadataFetchers", jt.get("MetadataFetchers", []))
                        jt["MetadataFetcherOrder"] = et.get("MetadataFetcherOrder", jt.get("MetadataFetcherOrder", []))

                payload = {"Id": j_lib["ItemId"], "LibraryOptions": j_opts}
                r = requests.post(
                    f"{settings.JELLYFIN_BASE}/Library/VirtualFolders/LibraryOptions",
                    json=payload,
                    headers=settings.JF_HEADERS,
                    timeout=15
                )
                r.raise_for_status()
                aplicadas += 1
            except Exception:
                pass

        self.parent.after(0, lambda: messagebox.showinfo("Completado", f"Proveedores e idioma sincronizados en {aplicadas}/{len(objetivos)} bibliotecas."))
        self.parent.after(0, self.iniciar_analisis)