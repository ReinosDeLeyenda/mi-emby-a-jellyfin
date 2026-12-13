import xml.etree.ElementTree as ET
import requests
import settings

class ConsultasMixin:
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

