import os
import re
import difflib
from concurrent.futures import ThreadPoolExecutor
import settings

def similitud(a, b):
    a_clean = re.sub(r'[\(\[\{].*?[\)\]\}]|[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ]', ' ', a.lower())
    b_clean = re.sub(r'[\(\[\{].*?[\)\]\}]|[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ]', ' ', b.lower())
    a_clean = ' '.join(a_clean.split())
    b_clean = ' '.join(b_clean.split())
    if not a_clean or not b_clean:
        return 0.0
    return difflib.SequenceMatcher(None, a_clean, b_clean).ratio()

class MotorComparacionMixin:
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

