import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import xml.etree.ElementTree as ET
import requests
import settings

class TabMigradorUsuarios:
    def __init__(self, parent):
        self.parent = parent
        self.jf_users = {}
        self.jf_libraries = []
        self.lib_vars = {}
        self.source_users = []
        self._construir_ui()

    def _construir_ui(self):
        frame_top = ttk.LabelFrame(self.parent, text="Configuración de Migración de Usuarios", padding=10)
        frame_top.pack(fill=tk.X, padx=10, pady=8)

        ttk.Label(frame_top, text="Origen:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.origen_var = tk.StringVar(value="Plex")
        cb_origen = ttk.Combobox(frame_top, textvariable=self.origen_var, values=["Plex", "Emby"], state="readonly", width=15)
        cb_origen.grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        cb_origen.bind("<<ComboboxSelected>>", lambda e: self.iniciar_carga())

        self.btn_cargar = ttk.Button(frame_top, text="↻ Cargar Usuarios y Bibliotecas", command=self.iniciar_carga)
        self.btn_cargar.grid(row=0, column=2, padx=15, pady=5)

        self.btn_crear = ttk.Button(frame_top, text="▶ Migrar Seleccionados a Jellyfin", command=self.iniciar_creacion, state=tk.DISABLED)
        self.btn_crear.grid(row=0, column=3, padx=5, pady=5)

        perm_frame = ttk.LabelFrame(self.parent, text="Permisos y Bibliotecas para las cuentas creadas", padding=10)
        perm_frame.pack(fill=tk.X, padx=10, pady=(0, 8))

        top_perm = ttk.Frame(perm_frame)
        top_perm.pack(fill=tk.X)

        ttk.Label(
            top_perm,
            text="✔ Borrado de archivos bloqueado por defecto (EnableContentDeletion = False)",
            foreground="#1b7a2e",
            font=("Segoe UI", 9, "bold")
        ).pack(side=tk.LEFT)

        ttk.Label(top_perm, text=f"Contraseña temporal: '{settings.TEMP_PASSWORD}'", foreground="#555").pack(side=tk.RIGHT)

        self.libs_container = ttk.Frame(perm_frame)
        self.libs_container.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(self.libs_container, text="Pulsa 'Cargar Usuarios y Bibliotecas' para elegir carpetas permitidas.", foreground="#666").pack(anchor=tk.W)

        table_frame = ttk.Frame(self.parent, padding=(10, 0, 10, 8))
        table_frame.pack(fill=tk.BOTH, expand=True)

        cols = ("seleccionar", "nombre", "info", "tipo", "estado_jf")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="extended")

        for col, txt, w in [
            ("seleccionar", "Migrar", 65),
            ("nombre", "Usuario Origen", 200),
            ("info", "Correo / ID", 240),
            ("tipo", "Rol / Tipo", 150),
            ("estado_jf", "Estado en Jellyfin", 180),
        ]:
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor=tk.CENTER if col in ("seleccionar", "tipo") else tk.W)

        scroll_y = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        settings.habilitar_orden_treeview(self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<ButtonRelease-1>", self.toggle_seleccion)

        log_frame = ttk.LabelFrame(self.parent, text="Registro de Actividad", padding=8)
        log_frame.pack(fill=tk.X, padx=10, pady=(0, 10))

        self.log_area = scrolledtext.ScrolledText(log_frame, height=6, state=tk.DISABLED, font=("Consolas", 9))
        self.log_area.pack(fill=tk.X)

    def log(self, msg):
        def _append():
            self.log_area.config(state=tk.NORMAL)
            self.log_area.insert(tk.END, msg + "\n")
            self.log_area.see(tk.END)
            self.log_area.config(state=tk.DISABLED)
        self.parent.after(0, _append)

    def toggle_seleccion(self, event):
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return
        valores = list(self.tree.item(item_id, "values"))
        if valores[4] == "Ya existe en Jellyfin":
            return
        valores[0] = "☑" if valores[0] == "☐" else "☐"
        self.tree.item(item_id, values=valores)

    def iniciar_carga(self):
        self.btn_cargar.config(state=tk.DISABLED)
        self.btn_crear.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        threading.Thread(target=self._cargar_datos, daemon=True).start()
    def _cargar_datos(self):
        try:
            origen = self.origen_var.get()
            self.log(f"Consultando usuarios/bibliotecas de Jellyfin y cuentas de {origen}...")

            r_jf = requests.get(f"{settings.JELLYFIN_BASE}/Users", headers=settings.JF_HEADERS, timeout=15)
            r_jf.raise_for_status()
            self.jf_users = {u["Name"].lower(): u for u in r_jf.json()}

            r_libs = requests.get(f"{settings.JELLYFIN_BASE}/Library/VirtualFolders", headers=settings.JF_HEADERS, timeout=15)
            r_libs.raise_for_status()
            self.jf_libraries = [{"Id": lib["ItemId"], "Name": lib["Name"]} for lib in r_libs.json() if "ItemId" in lib]

            encontrados = {}
            if origen == "Plex":
                if not settings.PLEX_TOKEN:
                    self.log("[AVISO] PLEX_TOKEN no configurado en config.py.")
                else:
                    headers = {"X-Plex-Token": settings.PLEX_TOKEN, "Accept": "application/json"}
                    r_home = requests.get("https://plex.tv", headers=headers, timeout=15)
                    if r_home.status_code == 200:
                        for u in r_home.json().get("users", []):
                            nombre = u.get("title") or u.get("username") or f"User_{u.get('id')}"
                            encontrados[nombre.lower()] = {
                                "nombre": nombre,
                                "info": u.get("email") or "Gestionado (Plex Home)",
                                "tipo": "Admin Plex" if u.get("admin") else "Plex Home"
                            }
                    r_friends = requests.get("https://plex.tv", headers={"X-Plex-Token": settings.PLEX_TOKEN}, timeout=15)
                    if r_friends.status_code == 200:
                        for user_el in ET.fromstring(r_friends.text).findall("User"):
                            nombre = user_el.attrib.get("title") or user_el.attrib.get("username")
                            if nombre and nombre.lower() not in encontrados:
                                encontrados[nombre.lower()] = {
                                    "nombre": nombre,
                                    "info": user_el.attrib.get("email", "N/A"),
                                    "tipo": "Amigo / Compartido"
                                }
            else:
                if not settings.EMBY_BASE or not settings.EMBY_KEY:
                    self.log("[AVISO] Emby no configurado en config.py.")
                else:
                    r_emby = requests.get(f"{settings.EMBY_BASE}/Users", headers=settings.EMBY_HEADERS, timeout=15)
                    r_emby.raise_for_status()
                    for u in r_emby.json():
                        nombre = u["Name"]
                        es_admin = u.get("Policy", {}).get("IsAdministrator", False)
                        encontrados[nombre.lower()] = {
                            "nombre": nombre,
                            "info": f"ID Emby: {u['Id'][:12]}...",
                            "tipo": "Admin Emby" if es_admin else "Usuario Emby"
                        }

            self.source_users = list(encontrados.values())
            self.parent.after(0, self._actualizar_ui_cargada)
        except Exception as e:
            self.log(f"[ERROR] {e}")
        finally:
            self.parent.after(0, lambda: self.btn_cargar.config(state=tk.NORMAL))

    def _actualizar_ui_cargada(self):
        for widget in self.libs_container.winfo_children():
            widget.destroy()
        self.lib_vars.clear()

        if self.jf_libraries:
            ttk.Label(self.libs_container, text="Bibliotecas permitidas:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 8))
            for lib in self.jf_libraries:
                var = tk.BooleanVar(value=True)
                self.lib_vars[lib["Id"]] = var
                ttk.Checkbutton(self.libs_container, text=lib["Name"], variable=var).pack(side=tk.LEFT, padx=6)

        for idx, u in enumerate(self.source_users):
            existe = u["nombre"].lower() in self.jf_users
            check = "—" if existe else "☑"
            estado = "Ya existe en Jellyfin" if existe else "Pendiente de crear"
            self.tree.insert("", tk.END, iid=str(idx), values=(check, u["nombre"], u["info"], u["tipo"], estado))

        self.log(f"Cargadas {len(self.source_users)} cuentas de {self.origen_var.get()} y {len(self.jf_libraries)} bibliotecas.")
        if self.source_users:
            self.btn_crear.config(state=tk.NORMAL)

    def iniciar_creacion(self):
        seleccionados = [
            (item_id, self.tree.item(item_id, "values")[1])
            for item_id in self.tree.get_children()
            if self.tree.item(item_id, "values")[0] == "☑"
        ]
        if not seleccionados:
            messagebox.showinfo("Nada seleccionado", "Marca con ☑ al menos un usuario pendiente de crear.")
            return

        libs_habilitadas = [lib_id for lib_id, var in self.lib_vars.items() if var.get()]
        if self.lib_vars and not libs_habilitadas:
            if not messagebox.askyesno("Sin bibliotecas", "No has marcado ninguna biblioteca. El usuario entrará vacío. ¿Continuar?"):
                return

        self.btn_crear.config(state=tk.DISABLED)
        threading.Thread(target=self._crear_en_jellyfin, args=(seleccionados, libs_habilitadas), daemon=True).start()

    def _crear_en_jellyfin(self, seleccionados, libs_habilitadas):
        creados = 0
        for item_id, username in seleccionados:
            try:
                res = requests.post(
                    f"{settings.JELLYFIN_BASE}/Users/New",
                    json={"Name": username, "Password": settings.TEMP_PASSWORD},
                    headers=settings.JF_HEADERS,
                    timeout=15
                )
                res.raise_for_status()
                nuevo_usuario = res.json()

                policy = nuevo_usuario.get("Policy", {})
                policy["IsAdministrator"] = False
                policy["EnableContentDeletion"] = False
                policy["EnableContentDeletionFromFolders"] = []
                policy["EnableAllFolders"] = False
                policy["EnabledFolders"] = libs_habilitadas

                r_pol = requests.post(
                    f"{settings.JELLYFIN_BASE}/Users/{nuevo_usuario['Id']}/Policy",
                    json=policy,
                    headers=settings.JF_HEADERS,
                    timeout=15
                )
                r_pol.raise_for_status()

                creados += 1
                self.log(f"[CREADO] '{username}' -> Sin permisos de borrado | {len(libs_habilitadas)} bibliotecas asignadas.")
                self.parent.after(0, self._marcar_creado, item_id)
            except Exception as e:
                self.log(f"[ERROR] No se pudo crear '{username}': {e}")

        self.log(f"--- Proceso finalizado: {creados}/{len(seleccionados)} cuentas creadas ---")
        self.parent.after(0, lambda: self.btn_crear.config(state=tk.NORMAL))

    def _marcar_creado(self, item_id):
        vals = list(self.tree.item(item_id, "values"))
        vals[0] = "—"
        vals[4] = "Ya existe en Jellyfin"
        self.tree.item(item_id, values=vals)
