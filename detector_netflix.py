import os
import ctypes
import shutil
import subprocess
import tempfile
import threading
import warnings
import tkinter as tk
from tkinter import messagebox, scrolledtext

warnings.filterwarnings("ignore")

try:
    import cv2
    import numpy as np
    import easyocr
    HAS_VISION = True
except ImportError:
    HAS_VISION = False

class DetectorNetflixMixin:
    def _obtener_ocr_reader(self):
        if not getattr(self, "_ocr_reader", None):
            self._ocr_reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        return self._ocr_reader

    def _es_ficha_animacion(self, item_srv, item_type, ids_dict, api_key):
        """Comprueba si la ficha es de Animación usando los géneros de Emby/JF y, si hay clave, TMDB"""
        generos_srv = [g.lower() for g in item_srv.get("Genres", [])]
        if generos_srv:
            return any(k in g for g in generos_srv for k in ("animat", "animac", "anime"))
        return self._es_ficha_animacion_tmdb(item_type, ids_dict, api_key)

    def _es_ficha_animacion_tmdb(self, item_type, ids_dict, api_key):
        """Devuelve True si la ficha de TMDB tiene género Animación (ID 16), False si es imagen real, None si no se puede comprobar"""
        if not api_key or not ids_dict or not ids_dict.get("Tmdb"):
            return None
        cache = getattr(self, "_tmdb_anim_cache", None)
        if cache is None:
            self._tmdb_anim_cache = {}
            cache = self._tmdb_anim_cache

        ep = "movie" if item_type == "Movie" else "tv"
        key = (ep, str(ids_dict["Tmdb"]))
        if key in cache:
            return cache[key]

        try:
            import requests
            r = requests.get(
                f"https://themoviedb.org{ep}/{ids_dict['Tmdb']}",
                params={"api_key": api_key, "language": "es-ES"},
                timeout=4
            )
            if r.status_code == 200:
                generos = [g.get("id") for g in r.json().get("genres", [])]
                es_anim = 16 in generos
                cache[key] = es_anim
                return es_anim
        except Exception:
            pass
        cache[key] = None
        return None

    def _obtener_etiqueta_unidad(self, ruta):
        if not ruta or os.name != "nt":
            return ""
        unidad = os.path.splitdrive(ruta)[0]
        if not unidad:
            return ""
        unidad_raiz = unidad + "\\"
        vol_name_buf = ctypes.create_unicode_buffer(1024)
        fs_name_buf = ctypes.create_unicode_buffer(1024)
        res = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(unidad_raiz),
            vol_name_buf, ctypes.sizeof(vol_name_buf),
            None, None, None,
            fs_name_buf, ctypes.sizeof(fs_name_buf)
        )
        return vol_name_buf.value.strip() if res else ""

    def _es_ruta_animacion(self, ruta):
        if not ruta:
            return False, ""
        palabras_clave = ("animacion", "animación", "anime", "dibujos", "cartoons", "animation")
        ruta_low = ruta.lower()
        for kw in palabras_clave:
            if kw in ruta_low:
                return True, f"Carpeta '{kw}'"
        etiqueta = self._obtener_etiqueta_unidad(ruta)
        if etiqueta:
            etiqueta_low = etiqueta.lower()
            for kw in palabras_clave:
                if kw in etiqueta_low:
                    return True, f"Disco '{etiqueta}'"
        return False, etiqueta

    def _buscar_ffmpeg(self):
        ff = shutil.which("ffmpeg")
        if ff:
            return ff
        rutas_comunes = (
            r"C:\Program Files\Jellyfin\Server\ffmpeg.exe",
            r"C:\ProgramData\Jellyfin\Server\ffmpeg.exe",
            r"C:\Users\%USERNAME%\AppData\Local\Programs\Emby-Server\system\ffmpeg.exe",
        )
        for r in rutas_comunes:
            exp = os.path.expandvars(r)
            if os.path.exists(exp):
                return exp
        return None
    def _tiene_rojo_netflix(self, frame):
        h, w, _ = frame.shape
        centro = frame[int(h * 0.3):int(h * 0.7), int(w * 0.3):int(w * 0.7)]
        hsv = cv2.cvtColor(centro, cv2.COLOR_BGR2HSV)
        mask1 = cv2.inRange(hsv, np.array((0, 150, 100)), np.array((10, 255, 255)))
        mask2 = cv2.inRange(hsv, np.array((170, 150, 100)), np.array((180, 255, 255)))
        mask = mask1 | mask2
        return ((np.count_nonzero(mask) / mask.size) * 100) > 1.5

    def _obtener_primer_video(self, ruta):
        exts = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".webm", ".flv"}
        if not ruta or not os.path.exists(ruta):
            return None
        if os.path.isfile(ruta):
            return ruta if os.path.splitext(ruta).lower() in exts else None
        for raiz, _, ficheros in os.walk(ruta):
            for f in sorted(ficheros):
                if os.path.splitext(f).lower() in exts:
                    return os.path.join(raiz, f)
        return None

    def _extraer_frames_seguros(self, ruta_video):
        frames = list()
        ffmpeg_bin = self._buscar_ffmpeg()
        if ffmpeg_bin:
            with tempfile.TemporaryDirectory() as tmpdir:
                patron = os.path.join(tmpdir, "frame_%02d.jpg")
                cmd = (
                    ffmpeg_bin, "-hide_banner", "-loglevel", "error",
                    "-i", ruta_video, "-t", "4", "-vf", "fps=1,scale=640:-1", "-q:v", "2", patron
                )
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
                for idx, fname in enumerate(sorted(os.listdir(tmpdir)), start=1):
                    img = cv2.imread(os.path.join(tmpdir, fname))
                    if img is not None:
                        frames.append((float(idx), img))
            if frames:
                return frames
        return frames

    def _analizar_video_netflix(self, ruta_video, carpeta_capturas=None):
        frames = self._extraer_frames_seguros(ruta_video)
        if not frames:
            return "ERROR: Códec no soportado o vídeo ilegible"

        reader = self._obtener_ocr_reader()
        es_ocr = False
        es_rojo = False
        textos = list()
        frame_guardado = None

        for seg, frame in frames:
            if self._tiene_rojo_netflix(frame):
                es_rojo = True
                if frame_guardado is None:
                    frame_guardado = frame.copy()

            h_f, w_f = frame.shape[:2]
            if w_f > 640:
                frame = cv2.resize(frame, (640, int(h_f * 640 / w_f)))
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            for t in reader.readtext(gray, detail=0, allowlist="NETFLIXnetflix "):
                txt = t.strip()
                if len(txt) > 2:
                    textos.append(f"[{seg}s]: {txt}")
                    if "netflix" in txt.lower():
                        es_ocr = True
                        frame_guardado = frame.copy()
            if es_ocr:
                break

        if frame_guardado is not None and carpeta_capturas:
            subcarpeta = "confirmados" if es_ocr else "posible_netflix"
            destino_dir = os.path.join(carpeta_capturas, subcarpeta)
            os.makedirs(destino_dir, exist_ok=True)
            img_name = os.path.splitext(os.path.basename(ruta_video)) + ".jpg"
            cv2.imwrite(os.path.join(destino_dir, img_name), frame_guardado)

        if es_ocr:
            return "✔ CONFIRMADO NETFLIX (Logo texto detectado)"
        if es_rojo:
            return "⚠ PROBABLE NETFLIX (Movido a posible_netflix)"
        resumen = " | ".join(textos[:2]) if textos else "Sin logo/texto"
        return f"✖ NO parece Netflix ({resumen})"

    def iniciar_escaneo_netflix_carpeta(self):
        if not HAS_VISION:
            messagebox.showerror("Faltan librerías", "Instala: pip install opencv-python numpy easyocr")
            return
        visibles_ids = self.tree.get_children()
        if not visibles_ids:
            messagebox.showinfo("Tabla vacía", "No hay elementos visibles en el filtro actual.")
            return
        items_a_revisar = [self.discrepancias[int(iid)] for iid in visibles_ids]
        filtro_actual = self.filtro_var.get()
        if not messagebox.askyesno("Confirmar", f"¿Analizar primeros 4s de {len(items_a_revisar)} elementos en '{filtro_actual}'?"):
            return
        self._lanzar_hilo_netflix(items_a_revisar, filtro_actual)

    def comprobar_netflix_seleccion(self):
        if not HAS_VISION:
            messagebox.showerror("Faltan librerías", "Instala: pip install opencv-python numpy easyocr")
            return
        sel = self.tree.selection()
        if not sel:
            return
        items_a_revisar = [self.discrepancias[int(iid)] for iid in sel]
        self._lanzar_hilo_netflix(items_a_revisar, "Selección manual")

    def _lanzar_hilo_netflix(self, items_a_revisar, etiqueta_filtro):
        self.btn_analizar.config(state=tk.DISABLED)
        self.progress.config(mode="indeterminate")
        self.progress.start(10)
        self.status_var.set("Cargando motor OCR y preparando análisis visual...")
        threading.Thread(target=self._ejecutar_escaneo_netflix, args=(items_a_revisar, etiqueta_filtro), daemon=True).start()

    def _ejecutar_escaneo_netflix(self, items_a_revisar, etiqueta_filtro):
        try:
            total = len(items_a_revisar)
            self.parent.after(0, lambda: (self.progress.stop(), self.progress.config(mode="determinate", maximum=total, value=0)))
            carpeta_capturas = os.path.join(os.path.dirname(os.path.abspath(__file__)), "capturas_netflix")
            lineas_netflix = list()
            lineas_resto = list()

            for idx, item in enumerate(items_a_revisar, start=1):
                titulo_disco = item.get("archivo", "Desconocido")
                ruta_item = item.get("ruta", "")
                es_anim, origen_anim = self._es_ruta_animacion(ruta_item)
                tag_anim = f" [ANIMACIÓN: {origen_anim}]" if es_anim else ""

                self.parent.after(0, lambda v=idx, t=total, n=titulo_disco: (
                    self.progress.config(value=v),
                    self.status_var.set(f"Escaneando inicio [{v}/{t}]: {n}")
                ))

                primer_video = self._obtener_primer_video(ruta_item)
                if not primer_video:
                    lineas_resto.append(f"[{idx}/{total}] {titulo_disco}{tag_anim}  -->  [Sin vídeo]\n")
                    continue

                resultado = self._analizar_video_netflix(primer_video, carpeta_capturas)
                item["netflix_info"] = f"{resultado}{tag_anim}"
                linea = f"[{idx}/{total}] {titulo_disco}{tag_anim} ({os.path.basename(primer_video)})\n   --> {resultado}\n"
                if "CONFIRMADO NETFLIX" in resultado or "PROBABLE NETFLIX" in resultado:
                    lineas_netflix.append(linea)
                else:
                    lineas_resto.append(linea)

            def mostrar_ventana():
                win = tk.Toplevel(self.parent)
                win.title(f"Diagnóstico Netflix ({etiqueta_filtro}) - {len(lineas_netflix)} de {total}")
                win.geometry("880x520")
                txt = scrolledtext.ScrolledText(win, font=("Consolas", 9))
                txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
                txt.insert(tk.END, f"=== DETECTADOS COMO NETFLIX ({len(lineas_netflix)}) ===\n\n")
                txt.insert(tk.END, "".join(lineas_netflix) if lineas_netflix else "Ninguno.\n")
                txt.insert(tk.END, f"\n=== RESTO ({len(lineas_resto)}) ===\n\n")
                txt.insert(tk.END, "".join(lineas_resto))
                txt.config(state=tk.DISABLED)

            self.parent.after(0, mostrar_ventana)
            self.parent.after(0, lambda: self.status_var.set(f"Escaneo Netflix finalizado: {len(lineas_netflix)} de {total}."))
        except Exception as e:
            self.parent.after(0, lambda: messagebox.showerror("Error", str(e)))
        finally:
            self.parent.after(0, lambda: (self.progress.stop(), self.btn_analizar.config(state=tk.NORMAL)))
