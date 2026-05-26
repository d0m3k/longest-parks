# /// script
# dependencies = [
#   "requests",
#   "shapely",
#   "pyproj",
# ]
# ///

import os
import json
import requests
from shapely.geometry import Polygon, MultiPolygon, LineString
from shapely.ops import transform, unary_union
import pyproj

CACHE_FILE = "osm_cache.json"
OVERPASS_URL = "https://overpass.kumi.systems/api/interpreter"

OVERPASS_QUERY = """[out:json][timeout:180];
area["ISO3166-1"="PL"]->.searchArea;
(
  way["leisure"="park"](area.searchArea);
  relation["leisure"="park"](area.searchArea);
  way["name"="Młynówka Królewska"](area.searchArea);
  relation["name"="Młynówka Królewska"](area.searchArea);
  way["name"="Park Młynówka Królewska"](area.searchArea);
  relation["name"="Park Młynówka Królewska"](area.searchArea);
);
out geom;"""

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) OSM Park Script',
    'Accept': '*/*',
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
}

if os.path.exists(CACHE_FILE):
    print(f"Wczytuję dane z lokalnego cache: '{CACHE_FILE}'...")
    with open(CACHE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
else:
    print("Cache nie istnieje. Pobieranie danych z OpenStreetMap (mirror)...")
    response = requests.post(OVERPASS_URL, data=OVERPASS_QUERY.encode('utf-8'), headers=HEADERS)

    if response.status_code != 200:
        print(f"Błąd Overpass API: {response.status_code}")
        exit()

    data = response.json()
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Dane zapisane do '{CACHE_FILE}'.")

elements = data.get('elements', [])
print(f"Przetwarzanie {len(elements)} obiektów z bazy danych...")

wgs84 = pyproj.CRS('EPSG:4326')
puwg1992 = pyproj.CRS('EPSG:2180')
project = pyproj.Transformer.from_crs(wgs84, puwg1992, always_xy=True).transform

grouped_parks = {}

for el in elements:
    if el['type'] == 'node':
        continue
        
    tags = el.get('tags', {})
    raw_name = tags.get('name', '')
    
    if not raw_name:
        continue
        
    if "młynówka" in raw_name.lower() and "królewska" in raw_name.lower():
        name = "Młynówka Królewska"
    else:
        name = raw_name
        
    try:
        geom = None
        if el['type'] == 'way' and 'geometry' in el:
            coords = [(pt['lon'], pt['lat']) for pt in el['geometry']]
            if len(coords) >= 4 and coords[0] == coords[-1]:
                geom = Polygon(coords)
            elif len(coords) >= 2:
                geom = LineString(coords)
                
        elif el['type'] == 'relation' and 'members' in el:
            member_geoms = []
            for member in el['members']:
                if member['type'] == 'way' and 'geometry' in member:
                    coords = [(pt['lon'], pt['lat']) for pt in member['geometry']]
                    if len(coords) >= 4 and coords[0] == coords[-1]:
                        member_geoms.append(Polygon(coords))
                    elif len(coords) >= 2:
                        member_geoms.append(LineString(coords))
            if member_geoms:
                geom = unary_union(member_geoms)

        if geom and geom.is_valid:
            geom_metric = transform(project, geom)
            if name not in grouped_parks:
                grouped_parks[name] = []
            grouped_parks[name].append(geom_metric)
    except Exception:
        continue

parks_list = []

for name, geoms in grouped_parks.items():
    try:
        buffered_geoms = [g.buffer(25) for g in geoms]
        merged_buffers = unary_union(buffered_geoms)
        
        if isinstance(merged_buffers, MultiPolygon):
            distinct_complexes = list(merged_buffers.geoms)
        else:
            distinct_complexes = [merged_buffers]
            
        for complex_poly in distinct_complexes:
            bbox = complex_poly.minimum_rotated_rectangle
            if not isinstance(bbox, Polygon):
                continue
                
            coords = list(bbox.exterior.coords)
            len1 = ((coords[1][0] - coords[0][0])**2 + (coords[1][1] - coords[0][1])**2)**0.5
            len2 = ((coords[2][0] - coords[1][0])**2 + (coords[2][1] - coords[1][1])**2)**0.5
            
            box_length = max(len1, len2)
            box_width = min(len1, len2)
            
            if box_width == 0:
                continue
            
            if box_length / box_width > 4:
                real_length_meters = (complex_poly.length - (2 * box_width)) / 2.0
            else:
                real_length_meters = box_length
                
            if real_length_meters > 500:
                parks_list.append({
                    'name': name,
                    'length_km': real_length_meters / 1000.0
                })
    except Exception:
        continue

longest_parks = sorted(parks_list, key=lambda x: x['length_km'], reverse=True)[:10]

print("\n=== TOP 10 NAJDŁUŻSZYCH PARKÓW W POLSCE (OSTATECZNE STARCIE) ===")
print(f"{'Lp.':<4}{'Nazwa parku':<60}{'Szacowana długość':<15}")
print("-" * 85)
for i, park in enumerate(longest_parks, 1):
    print(f"{i:<4}{park['name']:<60}{park['length_km']:.2f} km")
