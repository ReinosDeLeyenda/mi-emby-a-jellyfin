import tkinter as tk
from tkinter import ttk
import settings
from tab_migrador_usuarios import TabMigradorUsuarios
from tab_migrador_global import TabMigradorGlobal
from tab_migrador_series import TabMigradorSeries
from tab_diagnostico import TabDiagnostico
from tab_visor_cuentas import TabVisorCuentas
from tab_comparador_libs import TabComparadorLibs

class MediaSuiteApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Media Server Suite -> Jellyfin")
        self.root.geometry("1080x680")

        header = ttk.Frame(root, padding=(12, 8))
        header.pack(fill=tk.X)

        info = (
            f"Jellyfin: {settings.JELLYFIN_BASE or 'No conf.'}   |   "
            f"Emby: {settings.EMBY_BASE or 'No conf.'}   |   "
            f"Plex: {settings.PLEX_BASE or 'No conf.'}"
        )
        ttk.Label(header, text=info, font=("Segoe UI", 9, "bold"), foreground="#444444").pack(side=tk.LEFT)

        notebook = ttk.Notebook(root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        tab1 = ttk.Frame(notebook)
        tab2 = ttk.Frame(notebook)
        tab3 = ttk.Frame(notebook)
        tab4 = ttk.Frame(notebook)
        tab5 = ttk.Frame(notebook)
        tab6 = ttk.Frame(notebook)

        notebook.add(tab1, text="  1. Migrador de Usuarios  ")
        notebook.add(tab2, text="  2. Historial Completo  ")
        notebook.add(tab3, text="  3. Migrador de Series  ")
        notebook.add(tab4, text="  4. Diagnóstico de Metadatos  ")
        notebook.add(tab5, text="  5. Visor de Cuentas  ")
        notebook.add(tab6, text="  6. Comparador Bibliotecas  ")

        TabMigradorUsuarios(tab1)
        TabMigradorGlobal(tab2)
        TabMigradorSeries(tab3)
        TabDiagnostico(tab4)
        TabVisorCuentas(tab5)
        TabComparadorLibs(tab6)

if __name__ == "__main__":
    root = tk.Tk()
    app = MediaSuiteApp(root)
    root.mainloop()