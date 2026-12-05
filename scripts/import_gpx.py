#!/usr/bin/env python3
"""Download selected public GPX tracks and store compact Leaflet polylines.

Tracks are unverified travel inspiration, not navigation advice.
Existing routes are retained if a download fails.
"""
import json
import math
import os
import io
import zipfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DATA = Path("places.json")
SOURCES = {
    "Anillo Vindio (Anillo de Picos)": [
        "https://edicionesdesnivel.com/static/pdf/Anillo-Vindio-por-Aliseda.gpx",
        "https://edicionesdesnivel.com/static/pdf/Anillo-Vindio-por-Aliseda_LoQ51dq.gpx",
    ],
    "Fishermen’s Trail – Porto Covo til Sagres": [
        "https://www.lonesomewoodtrails.com/generated/trails/rota-vicentina/rota-vicentina-full.gpx",
    ],
    "GR131 La Palma (El Bastón)": [
        "https://hiking-trails.com/wp-content/uploads/2026/03/GR-131-La-Palma.gpx",
    ],
    "Leutascher Geisterklamm": [
        "https://tirol.mapservices.eu/nefos_app/api/gpx/imx_xR7kIE5LaSrqNTM6/de/generate/32118038",
    ],
    "Congost de Mont-rebei og Pasarelas de Montfalcó": [
        "https://caminosnaturales.es/dam/caminos-naturales/caminos-naturales/Sector_II_Noreste/montfalco/s2_40gpx_143859.zip",
        "https://turismoribagorza.org/en/wp-content/Uploads/2025/06/natural_path_footbridges.gpx",
        "https://www.rutaspirineos.org/images/congost-de-mont-rebei/descargar.php?id=congost-de-mont-rebei&tipo=gpx",
    ],
    "Liechtenstein Trail": [
        "https://hiking-trails.com/wp-content/uploads/2024/04/Liechtenstein-trail.gpx",
    ],
    "Cathedral Cave og Slater's Bridge": [
        "https://www.walkingenglishman.com/lakes/lakes66elterwater/trackfile.gpx",
    ],
    "Parrizal de Beceite": [
        "https://campingelroble.com/wp-content/uploads/2024/10/parrizal-de-beceite-1.gpx",
        "https://entremontanas.com/wp-content/themes/Bigemployee-child/descargas/tracks/estrechos-del-parrizal.gpx",
    ],
    "Dahner Felsenland": [
        "https://www.wanderinstitut.de/gpx/dahner-felsenpfad.gpx",
    ],
    "Uracher Wasserfall": [
        "https://blumen-natur.de/wanderung_uracher_wasserfall.gpx",
    ],
    "Caminito del Rey": [
        "https://entremontanas.com/wp-content/themes/Bigemployee-child/descargas/tracks/el-caminito-del-rey.gpx",
    ],
    "Ruta del Cares": [
        "https://rutasdeasturias.com/downloads/track/1648762893/",
    ],
    "Stoos Ridge Hike": [
        "https://wegwandern.ch/gpx/klingenstockfronalpstock.gpx",
        "https://alsnuff.ch/wp-content/uploads/trackinfo/4826.gpx",
    ],
    "Bisse de Gorperi": [
        "https://www.valais.ch/api/v1/download/gpx?url=%2F%2Fassets.ctfassets.net%2Fukaa6ik2569a%2F3FiXfOBmhfYxvfeRHmuQdW%2F0b533ea66a514b6a1d57409136b82213%2F23_Niwaaerch_-_Gorperi_-_Undra.gpx",
    ],
    "Tre Cime di Lavaredo": [
        "https://www.outdooractive.com/download.tour.gpx?i=17892834&key=HFTHFSSU-EMWGMZCT-4OSSEDAU&project=api-dolomitisuperski",
    ],
    "Rifugio Giussani": [
        "https://www.outdooractive.com/download.tour.gpx?i=49552064&key=HFTHFSSU-EMWGMZCT-4OSSEDAU&project=api-dolomitisuperski",
    ],

}
# Each source must contain a GPS track, not arbitrary coordinates or a straight line.
MAX_BYTES = 18_000_000
MAX_RADIUS_KM = 8
MAX_POINTS = 1000


def km(a, b):
    la1, lo1 = a
    la2, lo2 = b
    r1, r2 = math.radians(la1), math.radians(la2)
    dlat = r2-r1
    dlon = math.radians(lo2-lo1)
    h = math.sin(dlat/2)**2 + math.cos(r1)*math.cos(r2)*math.sin(dlon/2)**2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def download(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "FamiliensFeriedrommer/1.0 (personal noncommercial trail map)",
        "Accept": "application/gpx+xml, application/xml, text/xml, */*",
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        if response.status != 200:
            raise ValueError("HTTP " + str(response.status))
        data = response.read(MAX_BYTES+1)
        if len(data) > MAX_BYTES:
            raise ValueError("GPX exceeds file size limit")
        return data


def parse_gpx(data):
    # Official Spanish authorities package their GPX in a ZIP.
    if data[:4] == bytes((80, 75, 3, 4)):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [x for x in archive.infolist() if x.filename.lower().endswith(".gpx") and x.file_size <= MAX_BYTES]
            if not entries:
                raise ValueError("No .gpx file inside ZIP")
            data = archive.read(sorted(entries, key=lambda x:x.file_size, reverse=True)[0])
    root = ET.fromstring(data)
    if not root.tag.lower().endswith("gpx"):
        raise ValueError("Not a GPX file")
    tracks = []
    for segment in root.iter():
        if segment.tag.split("}")[-1] not in ("trkseg", "rte"):
            continue
        points = []
        for pt in segment:
            if pt.tag.split("}")[-1] not in ("trkpt", "rtept"):
                continue
            try:
                a, b = float(pt.attrib["lat"]), float(pt.attrib["lon"])
            except (ValueError, KeyError):
                continue
            if -90 <= a <= 90 and -180 <= b <= 180:
                points.append([a, b])
        if len(points) > 1:
            tracks.append(points)
    if not tracks:
        raise ValueError("No track points")
    # A GPX may contain multiple stages. Connect only contiguous segments.
    if len(tracks) == 1:
        return tracks[0]
    connected = [tracks[0][0]]
    for segment in tracks:
        if km(connected[-1], segment[0]) > 1:
            # An unrelated or discontinuous segment must not become a false line.
            if len(segment) > len(connected):
                connected = segment[:]
            continue
        connected.extend(segment[1:] if connected[-1] == segment[0] else segment)
    return connected


def simplify(points):
    if len(points) <= MAX_POINTS:
        return points
    stride = math.ceil((len(points)-1)/(MAX_POINTS-1))
    selected = points[::stride]
    if selected[-1] != points[-1]:
        selected.append(points[-1])
    return selected


def main():
    places = json.loads(DATA.read_text(encoding="utf-8"))
    updated = 0
    for place in places:
        candidates = SOURCES.get(place["name"], [])
        if not candidates:
            continue
        if len((place.get("route") or {}).get("coordinates", [])) >= 2:
            print("ALREADY IMPORTED:", place["name"])
            continue
        for url in candidates:
            try:
                points = parse_gpx(download(url))
                reference = (float(place["lat"]), float(place["lng"]))
                nearest = min(km(reference, p) for p in points)
                if nearest > MAX_RADIUS_KM:
                    raise ValueError(f"Trail is {nearest:.1f} km away from place pin")
                length = sum(km(a, b) for a, b in zip(points, points[1:]))
                expected_bounds = {"GR131 La Palma (El Bastón)":(58,75), "Ruta del Cares":(7,30), "Stoos Ridge Hike":(3.5,8), "Bisse de Gorperi":(12,19), "Tre Cime di Lavaredo":(6,14), "Rifugio Giussani":(2,18)}
                if place["name"] in expected_bounds:
                    lo, hi = expected_bounds[place["name"]]
                    if not (lo <= length <= hi):
                        raise ValueError(f"GPX length {length:.1f} km does not match selected trail ({lo}-{hi} km)")
                if place["name"] == "Anillo Vindio (Anillo de Picos)":
                    if not (50 <= length <= 75) or km(points[0], points[-1]) > 1 or max(km(a,b) for a,b in zip(points,points[1:])) > 1:
                        raise ValueError("Anillo Vindio: unexpected length, loop closure or continuity")
                    if any(not (43.05 <= p[0] <= 43.40 and -5.20 <= p[1] <= -4.70) for p in points):
                        raise ValueError("Anillo Vindio: points outside Picos de Europa")
                if place["name"] == "Liechtenstein Trail" and not (55 <= length <= 90):
                    raise ValueError(f"Incomplete Liechtenstein Trail: {length:.1f} km")
                if place["name"] == "Fishermen’s Trail – Porto Covo til Sagres":
                    if not (150 <= length <= 180) or km(points[0], (37.852062, -8.790560)) > 1 or km(points[-1], (37.006418, -8.942290)) > 1:
                        raise ValueError("GPX does not match Porto Covo–Sagres")
                    if any(not (36.95 <= p[0] <= 37.90 and -9.05 <= p[1] <= -8.65) for p in points) or max(km(a,b) for a,b in zip(points,points[1:])) > 1:
                        raise ValueError("Unexpected location or discontinuity")
                elif not (0.15 <= length <= 90):
                    raise ValueError(f"Suspicious trail length: {length:.1f} km")
                if place["name"] == "GR131 La Palma (El Bastón)" and any(not (28.42 <= p[0] <= 28.86 and -18.02 <= p[1] <= -17.70) for p in points):
                    raise ValueError("GPX points outside La Palma bounds")
                points = simplify(points)
                place["route"] = {
                    **(place.get("route") or {}),
                    "coordinates": points,
                    "distanceKm": round(length, 1),
                    "confidence": "Foreløpig GPX – ikke kvalitetssikret",
                }
                place["routeUrl"] = url
                place["routeNote"] = ((place.get("routeNote") or "") +
                    " GPS-sporet er hentet automatisk og er ikke kontrollert mot gjeldende tilkomst, stengninger eller skilting.").strip()
                updated += 1
                print(f"IMPORTED {place['name']}: {len(points)} points, {length:.1f} km")
                if place["name"] == "Liechtenstein Trail" and len(points)>2:
                    # Keep geometry oriented north to south as specified by the video.
                    north = (47.21789,9.56981)
                    south = (47.0652,9.5001)
                    if km(points[0], north) > km(points[-1], north):
                        place["route"]["coordinates"].reverse()
                break
            except Exception as exc:
                print(f"FAILED {place['name']}: {url}: {exc}")
    if updated:
        DATA.write_text(json.dumps(places, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"GPX imports: {updated}")


if __name__ == "__main__":
    main()
