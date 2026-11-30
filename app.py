"""
Safe Yatra – Chamoli District Road Safety & Navigation System
Flask Backend · v3.1 (Geographical Accuracy & Audited Navigation Engine)
"""

import os
import json
import math
import hashlib
import hmac
import logging
import secrets
import time
import re
import csv
import threading
import uuid
from collections import defaultdict, deque
from datetime import timedelta
from pathlib import Path
from functools import wraps
from urllib.parse import urlparse
from types import SimpleNamespace
from flask import (Flask, jsonify, render_template, request, session, send_from_directory)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from database import (
    DatabaseIntegrityError,
    DatabaseUnavailable,
    SavedPlace,
    SavedRoute,
    SearchHistory,
    User,
    session_scope,
)

try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    logging.warning("NetworkX not installed. pip install networkx")

try:
    from shapely.geometry import shape, Point, mapping
    from shapely.strtree import STRtree
    HAS_SHAPELY = True
except ImportError:
    HAS_SHAPELY = False
    logging.warning("Shapely not installed. pip install shapely")

try:
    from scipy.spatial import KDTree
    HAS_KDTREE = True
except ImportError:
    HAS_KDTREE = False
    logging.warning("scipy not installed. pip install scipy")

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
IS_PRODUCTION = os.environ.get("APP_ENV", "").strip().lower() == "production"
configured_secret = os.environ.get("SECRET_KEY")
if IS_PRODUCTION and not configured_secret:
    raise RuntimeError("SECRET_KEY must be configured in the environment when APP_ENV=production")
app.secret_key = configured_secret or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true" if IS_PRODUCTION else "false").lower() in {"1", "true", "yes"},
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    MAX_CONTENT_LENGTH=4 * 1024 * 1024,
    DATABASE_URL=os.environ.get("DATABASE_URL"),
)
logging.basicConfig(level=logging.INFO)

BASE_DIR = Path(__file__).parent
DATA_DIR  = BASE_DIR / "static" / "data"
DISTRICT_ROADS_DATA = None
DISTRICT_EXPOSURE_DATA = None

# ── Chamoli District Center (Gopeshwar / Chamoli Town) ──────────────────────
CHAMOLI_LAT = 30.4088
CHAMOLI_LON = 79.3185
CHAMOLI_BBOX = [29.9255, 79.0759, 31.0723, 80.1020]  # [min_lat, min_lon, max_lat, max_lon]

# ─────────────────────────────────────────────────────────────────────────────
# 1. SPATIAL BOUNDARY VALIDATION (SHAPELY)
# ─────────────────────────────────────────────────────────────────────────────

CHAMOLI_POLYGON = None

def init_boundary_polygon():
    global CHAMOLI_POLYGON
    boundary_path = DATA_DIR / "chamoli_boundary.geojson"
    if boundary_path.exists() and HAS_SHAPELY:
        try:
            with open(boundary_path, encoding="utf-8") as f:
                d = json.load(f)
            if "features" in d and len(d["features"]) > 0:
                CHAMOLI_POLYGON = shape(d["features"][0]["geometry"])
                logging.info(f"Loaded Chamoli District boundary polygon (valid: {CHAMOLI_POLYGON.is_valid})")
        except Exception as e:
            logging.error(f"Failed to load Chamoli boundary: {e}")

init_boundary_polygon()

def _line_parts(geom):
    """Yield only non-empty line components from a clipped road geometry."""
    if geom.is_empty:
        return
    if geom.geom_type == "LineString":
        if len(geom.coords) >= 2:
            yield geom
    elif geom.geom_type in ("MultiLineString", "GeometryCollection"):
        for part in geom.geoms:
            yield from _line_parts(part)

def is_point_in_chamoli(lat: float, lon: float) -> tuple[bool, str]:
    """
    Check if a coordinate (lat, lon) is inside Chamoli District boundary.
    Returns (is_inside, message)
    """
    if CHAMOLI_POLYGON is None:
        in_bbox = (CHAMOLI_BBOX[0] <= lat <= CHAMOLI_BBOX[2] and 
                   CHAMOLI_BBOX[1] <= lon <= CHAMOLI_BBOX[3])
        return in_bbox, "Inside Chamoli bbox" if in_bbox else "Outside Chamoli District study area"

    pt = Point(lon, lat)  # Shapely uses (x, y) = (lon, lat)
    if CHAMOLI_POLYGON.covers(pt):
        return True, "Inside Chamoli District"

    return False, "Location lies outside Chamoli District study boundary"

# ─────────────────────────────────────────────────────────────────────────────
# 2. ROAD NETWORK GRAPH & KDTREE SPATIAL INDEXING
# ─────────────────────────────────────────────────────────────────────────────

ROAD_GRAPH = None
ROAD_NODES_LIST = []
ROAD_KDTREE = None

def haversine(lat1, lon1, lat2, lon2) -> float:
    """Accurate great-circle distance in meters between two coordinates."""
    R = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def init_road_network():
    global ROAD_GRAPH, ROAD_NODES_LIST, ROAD_KDTREE, DISTRICT_ROADS_DATA
    roads_path = DATA_DIR / "roads.geojson"
    if not roads_path.exists() or not HAS_NETWORKX:
        return
    if CHAMOLI_POLYGON is None or not HAS_SHAPELY:
        logging.error("Refusing to initialize routes without the Member 1 Chamoli boundary and Shapely.")
        return

    logging.info("Initializing Chamoli road network graph from OSM roads.geojson...")
    t0 = time.time()
    try:
        with open(roads_path, encoding="utf-8") as f:
            data = json.load(f)

        G = nx.Graph()
        node_map = {}
        nodes_list = []
        district_features = []

        for feat in data.get("features", []):
            geom_data = feat.get("geometry") or {}
            props = feat.get("properties", {})
            r_name = props.get("road_name") or "Connecting Road"
            r_type = props.get("road_type") or "road"
            try:
                raw_risk = float(props.get("risk_score") or 0)
                r_risk = raw_risk if raw_risk > 0 else None
            except (TypeError, ValueError):
                r_risk = None
            osm_id = props.get("osm_id")

            try:
                source_geom = shape(geom_data)
                district_geom = source_geom.intersection(CHAMOLI_POLYGON) if CHAMOLI_POLYGON is not None else source_geom
            except Exception:
                continue

            clipped_parts = list(_line_parts(district_geom))
            if not clipped_parts:
                continue
            if len(clipped_parts) == 1:
                clipped_geom = clipped_parts[0]
            else:
                from shapely.geometry import MultiLineString
                clipped_geom = MultiLineString(clipped_parts)
            district_features.append({
                "type": "Feature",
                "properties": props,
                "geometry": mapping(clipped_geom),
            })

            for line in clipped_parts:
                coords = list(line.coords)
                for i in range(len(coords) - 1):
                    lon1, lat1 = coords[i][:2]
                    lon2, lat2 = coords[i + 1][:2]
                    n1 = (round(lat1, 5), round(lon1, 5))
                    n2 = (round(lat2, 5), round(lon2, 5))
                    if n1 == n2:
                        continue

                    if n1 not in node_map:
                        node_map[n1] = len(nodes_list)
                        nodes_list.append(n1)
                    if n2 not in node_map:
                        node_map[n2] = len(nodes_list)
                        nodes_list.append(n2)

                    dist = haversine(lat1, lon1, lat2, lon2)
                    G.add_edge(n1, n2, distance=dist, risk_score=r_risk, initial_risk=r_risk,
                               exposure_score=None, exposure_segment_id=None, weight=dist,
                               road_name=r_name, road_type=r_type, osm_id=osm_id)

        DISTRICT_ROADS_DATA = {
            "type": "FeatureCollection",
            "name": data.get("name", "Chamoli OSM road network, clipped to Member 1 boundary"),
            "crs": data.get("crs"),
            "features": district_features,
        }

        # Join exposure fragments to the actual road portion using both OSM ID
        # and spatial proximity. Many fragments on the same OSM way have
        # different classes, so a way-wide maximum would mislabel its portions.
        exposure_path = DATA_DIR / "road_landslide_exposure.geojson"
        exposure_data = json.loads(exposure_path.read_text(encoding="utf-8")) if exposure_path.exists() else {}
        exposure_geometries = []
        exposure_properties = []
        for feature in exposure_data.get("features", []):
            try:
                properties = feature.get("properties", {})
                mean_susc = float(properties.get("mean_susc"))
                if not 1.0 <= mean_susc <= 5.0:
                    continue
                geom = shape(feature["geometry"])
                if CHAMOLI_POLYGON is not None:
                    geom = geom.intersection(CHAMOLI_POLYGON)
                if geom.is_empty or geom.length == 0:
                    continue
                exposure_geometries.append(geom)
                exposure_properties.append(properties)
            except (KeyError, TypeError, ValueError):
                continue

        exposure_tree = STRtree(exposure_geometries) if HAS_SHAPELY and exposure_geometries else None
        matched_edges = 0
        if exposure_tree is not None:
            for u, v, edge in G.edges(data=True):
                midpoint = Point((u[1] + v[1]) / 2, (u[0] + v[0]) / 2)
                candidate_indices = exposure_tree.query(midpoint, predicate="dwithin", distance=0.00002)
                candidates = [int(i) for i in candidate_indices
                              if str(exposure_properties[int(i)].get("osm_id")) == str(edge.get("osm_id"))]
                if not candidates:
                    continue
                chosen = min(candidates, key=lambda i: exposure_geometries[i].distance(midpoint))
                properties = exposure_properties[chosen]
                score = max(0.0, min(100.0, (float(properties["mean_susc"]) - 1.0) * 25.0))
                edge["exposure_score"] = score
                edge["exposure_segment_id"] = properties.get("seg_id")
                edge["risk_score"] = score
                matched_edges += 1

        ROAD_GRAPH = G
        ROAD_NODES_LIST = nodes_list
        if HAS_KDTREE and nodes_list:
            ROAD_KDTREE = KDTree(nodes_list)
        logging.info(f"Loaded district-clipped road network in {time.time() - t0:.2f}s: {len(G.nodes)} nodes, {len(G.edges)} edges; {matched_edges} edges matched to exposure fragments.")
    except Exception as e:
        logging.error(f"Error loading road network: {e}")

init_road_network()

def risk_edge_cost(distance_m, risk_index, risk_weight):
    """Distance cost with the documented exposure weighting; unknown stays distance-only."""
    if risk_index is None:
        return float(distance_m)
    return float(distance_m) * (1.0 + (float(risk_index) / 100.0) * 3.0 * float(risk_weight))

def update_road_graph_risks(G, risk_weight=1.0) -> bool:
    """
    Associates documented risk datasets (combined_risk.geojson, landslide_risk.geojson,
    accident_risk.geojson) to edges in G.
    Only runs when real risk data is present.
    Unknown edges have risk_score=None and distance-only cost. A measured zero
    remains a known value and contributes to route coverage.
    """
    if G is None or ROAD_KDTREE is None or not ROAD_NODES_LIST:
        return False

    # 1. Reset all edges to initial risk
    for u, v, d in G.edges(data=True):
        d["risk_score"] = d.get("initial_risk")
        d["risk_cost"] = d["distance"]

    has_data = False

    # The per-edge spatial join is prepared once at graph initialization. Keep
    # each road portion's own source seg_id/class instead of spreading a
    # way-wide maximum across unrelated segments with the same OSM ID.
    for _, _, edge in G.edges(data=True):
        score = edge.get("exposure_score")
        if score is not None:
            edge["risk_score"] = score
            has_data = True

    def raise_known_risk(edge, value):
        current = edge.get("risk_score")
        if current is None or value > current:
            edge["risk_score"] = value

    # 2. Check combined_risk.geojson
    comb = load_geojson("combined_risk.geojson")
    if comb and comb.get("status") != "unavailable" and len(comb.get("features", [])) > 0:
        for feat in comb["features"]:
            props = feat.get("properties", {})
            r_score = props.get("risk_score")
            if r_score is None:
                continue
            r_score = float(r_score)
            if 0 < r_score <= 1.0:
                r_score *= 100.0

            geom = feat.get("geometry", {})
            g_type = geom.get("type", "")
            coords = geom.get("coordinates", [])

            # Match by coordinates along LineString
            if g_type in ("LineString", "MultiLineString") and coords:
                line_pts = coords if g_type == "LineString" else [pt for line in coords for pt in line]
                for pt in line_pts:
                    lon, lat = pt[0], pt[1]
                    dist_deg, idx = ROAD_KDTREE.query((lat, lon))
                    matched_node = ROAD_NODES_LIST[idx]
                    dist_m = haversine(lat, lon, matched_node[0], matched_node[1])
                    if dist_m <= 100.0: # within 100 meters of road
                        for neighbor in G.neighbors(matched_node):
                            raise_known_risk(G[matched_node][neighbor], r_score)
                            has_data = True

            # Match by OSM ID if present
            feat_osm_id = props.get("osm_id")
            if feat_osm_id:
                for u, v, d in G.edges(data=True):
                    if d.get("osm_id") == feat_osm_id:
                        raise_known_risk(d, r_score)
                        has_data = True

            # Match by exact road_name if present and no geometry
            r_name = props.get("road_name")
            if r_name and not coords:
                for u, v, d in G.edges(data=True):
                    if d.get("road_name") == r_name:
                        raise_known_risk(d, r_score)
                        has_data = True

    # 3. Check landslide_risk.geojson
    ls = load_geojson("landslide_risk.geojson")
    if ls and ls.get("status") != "unavailable" and len(ls.get("features", [])) > 0:
        for feat in ls["features"]:
            props = feat.get("properties", {})
            r_score = props.get("risk_score")
            if r_score is None:
                continue
            else:
                r_score = float(r_score)
                if 0 < r_score <= 1.0: r_score *= 100.0

            geom = feat.get("geometry", {})
            if geom.get("type") == "Point" and geom.get("coordinates"):
                lon, lat = geom["coordinates"][0], geom["coordinates"][1]
                dist_deg, idx = ROAD_KDTREE.query((lat, lon))
                matched_node = ROAD_NODES_LIST[idx]
                if haversine(lat, lon, matched_node[0], matched_node[1]) <= 250.0:
                    for neighbor in G.neighbors(matched_node):
                        edge_data = G[matched_node][neighbor]
                        raise_known_risk(edge_data, r_score)
                        has_data = True

    # 4. Check accident_risk.geojson
    acc = load_geojson("accident_risk.geojson")
    if acc and acc.get("status") != "unavailable" and len(acc.get("features", [])) > 0:
        for feat in acc["features"]:
            props = feat.get("properties", {})
            r_score = props.get("risk_score")
            if r_score is None:
                continue
            else:
                r_score = float(r_score)
                if 0 < r_score <= 1.0: r_score *= 100.0

            geom = feat.get("geometry", {})
            if geom.get("type") == "Point" and geom.get("coordinates"):
                lon, lat = geom["coordinates"][0], geom["coordinates"][1]
                dist_deg, idx = ROAD_KDTREE.query((lat, lon))
                matched_node = ROAD_NODES_LIST[idx]
                if haversine(lat, lon, matched_node[0], matched_node[1]) <= 150.0:
                    for neighbor in G.neighbors(matched_node):
                        edge_data = G[matched_node][neighbor]
                        raise_known_risk(edge_data, r_score)
                        has_data = True

    # 5. Compute risk_cost for Dijkstra risk routing
    for u, v, d in G.edges(data=True):
        r = d.get("risk_score")
        d["risk_cost"] = risk_edge_cost(d["distance"], r, risk_weight)

    return has_data

def find_nearest_road_node(lat: float, lon: float) -> tuple[tuple[float, float], float]:
    """
    Find nearest node in road network.
    Returns ((node_lat, node_lon), distance_in_meters).
    """
    if ROAD_GRAPH is None or not ROAD_NODES_LIST:
        return None, float("inf")

    if ROAD_KDTREE is not None:
        dist_deg, idx = ROAD_KDTREE.query((lat, lon))
        node = ROAD_NODES_LIST[idx]
        dist_m = haversine(lat, lon, node[0], node[1])
        return node, dist_m
    else:
        best, best_d = None, float("inf")
        for n in ROAD_GRAPH.nodes:
            d = haversine(lat, lon, n[0], n[1])
            if d < best_d:
                best_d, best = d, n
        return best, best_d

# ─────────────────────────────────────────────────────────────────────────────
# 3. VERIFIED SETTLEMENTS DIRECTORY (FOR DISAMBIGUATION & ACCURACY)
# ─────────────────────────────────────────────────────────────────────────────

VERIFIED_CHAMOLI_SETTLEMENTS = [
    {
        "keywords": ["chamoli", "chamoli bazar", "chamoli town", "chamoli chauraha"],
        "name": "Chamoli (Bazar / NH-7 Junction)",
        "display_name": "Chamoli Town (NH-7 Junction / Alaknanda Confluence), Chamoli, Uttarakhand",
        "lat": 30.4036,
        "lon": 79.3306,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7 Corridor)"
    },
    {
        "keywords": ["gopeshwar", "gopeshwar town", "gopeshwar bus stand"],
        "name": "Gopeshwar (District HQ)",
        "display_name": "Gopeshwar, District Administrative Headquarters, Chamoli, Uttarakhand",
        "lat": 30.4182,
        "lon": 79.3321,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (HQ)"
    },
    {
        "keywords": ["joshimath", "jyotirmath"],
        "name": "Joshimath (Jyotirmath)",
        "display_name": "Joshimath Town (Badrinath Gateway), Joshimath Tehsil, Chamoli, Uttarakhand",
        "lat": 30.5556,
        "lon": 79.5613,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7)"
    },
    {
        "keywords": ["badrinath", "badrinath temple", "badrinath dham"],
        "name": "Badrinath Dham",
        "display_name": "Badrinath Temple Town, Joshimath Tehsil, Chamoli, Uttarakhand",
        "lat": 30.7423,
        "lon": 79.4930,
        "type": "pilgrimage",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7 terminus)"
    },
    {
        "keywords": ["auli", "auli ski", "auli resort"],
        "name": "Auli Ski Resort",
        "display_name": "Auli Hill Station & Ski Resort, Joshimath Tehsil, Chamoli, Uttarakhand",
        "lat": 30.5378,
        "lon": 79.5657,
        "type": "tourist",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (Joshimath-Auli Road)"
    },
    {
        "keywords": ["karnaprayag", "karnprayag", "karanprayag"],
        "name": "Karnaprayag",
        "display_name": "Karnaprayag (Alaknanda–Pindar Sangam), Chamoli, Uttarakhand",
        "lat": 30.2618,
        "lon": 79.2182,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7/NH-109 Junction)"
    },
    {
        "keywords": ["nandprayag", "nandaprayag"],
        "name": "Nandprayag",
        "display_name": "Nandprayag (Alaknanda–Nandakini Sangam), Chamoli, Uttarakhand",
        "lat": 30.3279,
        "lon": 79.3214,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7)"
    },
    {
        "keywords": ["pipalkoti", "peepalkoti"],
        "name": "Pipalkoti",
        "display_name": "Pipalkoti, Chamoli Tehsil, Chamoli, Uttarakhand",
        "lat": 30.4335,
        "lon": 79.4284,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7)"
    },
    {
        "keywords": ["gauchar", "gochar"],
        "name": "Gauchar",
        "display_name": "Gauchar Town (Airstrip / Fair Grounds), Karnaprayag Tehsil, Chamoli, Uttarakhand",
        "lat": 30.2889,
        "lon": 79.1571,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7)"
    },
    {
        "keywords": ["mana", "mana village"],
        "name": "Mana Village",
        "display_name": "Mana (Last Indian Village on NH-7), Joshimath Tehsil, Chamoli, Uttarakhand",
        "lat": 30.7681,
        "lon": 79.4939,
        "type": "village",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7)"
    },
    {
        "keywords": ["valley of flowers", "govindghat", "hemkund"],
        "name": "Govindghat (Valley of Flowers Base)",
        "display_name": "Govindghat (Valley of Flowers & Hemkund Sahib Trek Base), Chamoli, Uttarakhand",
        "lat": 30.6251,
        "lon": 79.5549,
        "type": "landmark",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-7)"
    },
    {
        "keywords": ["gairsain", "bhararisain"],
        "name": "Gairsain",
        "display_name": "Gairsain (Summer Capital area), Chamoli, Uttarakhand",
        "lat": 30.0546,
        "lon": 79.2900,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District (NH-109)"
    },
    {
        "keywords": ["tharali"],
        "name": "Tharali",
        "display_name": "Tharali, Pindar Valley, Chamoli, Uttarakhand",
        "lat": 30.1472,
        "lon": 79.5380,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District"
    },
    {
        "keywords": ["pokhari"],
        "name": "Pokhari",
        "display_name": "Pokhari, Chamoli, Uttarakhand",
        "lat": 30.3826,
        "lon": 79.2126,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District"
    },
    {
        "keywords": ["narayanbagar", "narainbagar", "narayan bagar"],
        "name": "Narayanbagar",
        "display_name": "Narayanbagar, Chamoli, Uttarakhand",
        "lat": 30.1596,
        "lon": 79.3774,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District",
        "coordinate_source": "OpenStreetMap / GeoNames locality reference (Mapcarta)",
        "coordinate_source_url": "https://mapcarta.com/37716424"
    },
    {
        "keywords": ["dewal"],
        "name": "Dewal",
        "display_name": "Dewal, Chamoli, Uttarakhand",
        "lat": 30.1085,
        "lon": 79.6256,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District",
        "coordinate_source": "OpenStreetMap / GeoNames locality reference (Mapcarta)",
        "coordinate_source_url": "https://mapcarta.com/37710936"
    },
    {
        "keywords": ["ghat", "nandanagar", "nanda nagar", "ghaat"],
        "name": "Nandanagar (Ghat)",
        "display_name": "Nandanagar (Ghat), Chamoli, Uttarakhand",
        "lat": 30.25848,
        "lon": 79.44812,
        "type": "town",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District",
        "coordinate_source": "OpenStreetMap locality node (Mapcarta)",
        "coordinate_source_url": "https://mapcarta.com/14888376"
    },
    {
        "keywords": ["tapovan", "tapoban"],
        "name": "Tapovan (Tapoban)",
        "display_name": "Tapovan (Tapoban), Joshimath, Chamoli, Uttarakhand",
        "lat": 30.48853,
        "lon": 79.62527,
        "type": "village",
        "in_chamoli": True,
        "boundary_status": "Inside Chamoli District",
        "coordinate_source": "OpenStreetMap village node (Mapcarta)",
        "coordinate_source_url": "https://mapcarta.com/33003950"
    }
]

# ─────────────────────────────────────────────────────────────────────────────
# 4. USER DATABASE & SESSIONS
# ─────────────────────────────────────────────────────────────────────────────

def _hash_pw(pw: str) -> str:
    return generate_password_hash(pw, method="scrypt")

def _verify_pw(pw: str, stored_hash: str) -> tuple[bool, bool]:
    """Verify modern hashes and migrate legacy unsalted SHA-256 on success."""
    if not isinstance(stored_hash, str):
        return False, False
    if stored_hash.startswith(("scrypt:", "pbkdf2:")):
        try:
            return check_password_hash(stored_hash, pw), False
        except (ValueError, TypeError):
            return False, False
    if re.fullmatch(r"[a-fA-F0-9]{64}", stored_hash):
        matches = hmac.compare_digest(hashlib.sha256(pw.encode()).hexdigest(), stored_hash.lower())
        return matches, matches
    return False, False


_DUMMY_PASSWORD_HASH = _hash_pw("safe-yatra-login-timing-placeholder")

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            return jsonify({"status": "error", "message": "Login required"}), 401
        return f(*args, **kwargs)
    return wrapper


_RATE_LIMITS: dict[str, deque] = defaultdict(deque)
_RATE_LIMIT_LOCK = threading.Lock()
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


def _allow_attempt(bucket: str, limit: int, seconds: int) -> bool:
    now = time.monotonic()
    with _RATE_LIMIT_LOCK:
        attempts = _RATE_LIMITS[bucket]
        while attempts and now - attempts[0] >= seconds:
            attempts.popleft()
        if len(attempts) >= limit:
            return False
        attempts.append(now)
        return True


def rate_limited(limit: int, seconds: int):
    def decorate(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            bucket = f"{request.endpoint}:{request.remote_addr or 'unknown'}"
            if not _allow_attempt(bucket, limit, seconds):
                response = jsonify({"status": "error", "message": "Too many attempts. Please wait and try again."})
                response.status_code = 429
                response.headers["Retry-After"] = str(seconds)
                return response
            return f(*args, **kwargs)
        return wrapper
    return decorate


def csrf_protected(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        origin = request.headers.get("Origin")
        if origin and urlparse(origin).netloc.lower() != request.host.lower():
            return jsonify({"status": "error", "message": "Cross-origin request rejected."}), 403
        if request.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
            return jsonify({"status": "error", "message": "Cross-origin request rejected."}), 403
        expected = session.get("csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token", "")
        if not expected or not supplied or not hmac.compare_digest(expected, supplied):
            return jsonify({"status": "error", "message": "Session security token expired. Refresh and try again."}), 403
        return f(*args, **kwargs)
    return wrapper


def _csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _normalized_email(value: object) -> str:
    return value.strip().casefold() if isinstance(value, str) else ""


def _valid_email(email: str) -> bool:
    return email.isascii() and len(email) <= 254 and bool(_EMAIL_RE.fullmatch(email))


def _session_user_id() -> uuid.UUID | None:
    value = (session.get("user") or {}).get("id")
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _set_database_user(dbs, user_id: uuid.UUID) -> None:
    if dbs.bind.dialect.name == "postgresql":
        dbs.execute(text("SELECT set_config('app.user_id', :user_id, true)"), {"user_id": str(user_id)})


def _find_user_by_email(dbs, email: str):
    if dbs.bind.dialect.name == "postgresql":
        row = dbs.execute(
            text("SELECT id, full_name, email, password_hash FROM public.safeyatra_user_by_email(:email)"),
            {"email": email},
        ).mappings().first()
        return SimpleNamespace(**dict(row)) if row else None
    return dbs.scalar(select(User).where(func.lower(User.email) == email))


def _serialize_place(place: SavedPlace) -> dict:
    return {"id": str(place.id), "name": place.name, "lat": place.latitude, "lon": place.longitude,
            "created_at": place.created_at.isoformat() if place.created_at else None}


def _serialize_route(route: SavedRoute) -> dict:
    return {"id": str(route.id), "start_name": route.start_name, "destination_name": route.destination_name,
            "source_lat": route.source_latitude, "source_lon": route.source_longitude,
            "destination_lat": route.destination_latitude, "destination_lon": route.destination_longitude,
            "distance_km": route.distance_km, "risk_score": route.exposure_index,
            "risk_coverage_pct": route.exposure_coverage, "route_type": route.route_type,
            "route_geometry": route.route_geometry,
            "created_at": route.created_at.isoformat() if route.created_at else None}


def _route_signature(feature: dict, context: dict, route_type: str) -> str:
    payload = json.dumps({"feature": feature, "context": context, "route_type": route_type}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hmac.new(app.secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _route_context_tokenize(response: dict, source_label: str, destination_label: str,
                            source_lat: float, source_lon: float, destination_lat: float, destination_lon: float) -> None:
    context = {"source_label": source_label[:160], "destination_label": destination_label[:160],
               "source_lat": source_lat, "source_lon": source_lon,
               "destination_lat": destination_lat, "destination_lon": destination_lon,
               "issued_at": int(time.time())}
    response["save_context"] = context
    for route_type in ("shortest", "alternative"):
        feature = (response.get("routes") or {}).get(route_type)
        if isinstance(feature, dict):
            feature.setdefault("properties", {})["save_token"] = _route_signature(feature, context, route_type)

# ─────────────────────────────────────────────────────────────────────────────
# 5. PAGE ROUTES
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    user = session.get("user")
    return render_template("index.html", user=user,
                           chamoli_lat=CHAMOLI_LAT, chamoli_lon=CHAMOLI_LON)

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/healthz")
def healthz():
    """Lightweight readiness check for production hosting probes."""
    ready = CHAMOLI_POLYGON is not None and ROAD_GRAPH is not None and ROAD_GRAPH.number_of_edges() > 0
    return jsonify({"status": "ok" if ready else "not_ready"}), 200 if ready else 503

@app.route("/sw.js")
def service_worker():
    """Serve the worker at the origin root so it can control the application."""
    response = send_from_directory(BASE_DIR / "static", "sw.js", mimetype="application/javascript", max_age=0)
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.route("/api/validate-location", methods=["POST"])
def api_validate_location():
    """Validate a user-requested device location without persisting it."""
    payload = request.get_json(silent=True) or {}
    try:
        lat, lon = float(payload["latitude"]), float(payload["longitude"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"status": "error", "message": "A valid latitude and longitude are required."}), 400
    if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"status": "error", "message": "The device returned invalid coordinates."}), 400
    inside, message = is_point_in_chamoli(lat, lon)
    return jsonify({"status": "ok" if inside else "outside", "inside_chamoli": inside, "message": message})

# ─────────────────────────────────────────────────────────────────────────────
# 6. DATASET APIS (REAL DATA ONLY)
# ─────────────────────────────────────────────────────────────────────────────

def load_geojson(filename: str):
    path = DATA_DIR / filename
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)

@app.route("/api/boundary")
def api_boundary():
    d = load_geojson("chamoli_boundary.geojson")
    if d is None:
        return jsonify({"status": "unavailable", "message": "Chamoli boundary file not found"}), 404
    return jsonify(d)

@app.route("/api/roads")
def api_roads():
    d = DISTRICT_ROADS_DATA
    if d is None:
        return jsonify({"status": "unavailable", "message": "Chamoli road network file not found"}), 404
    return jsonify(d)

@app.route("/api/road-exposure")
def api_road_exposure():
    global DISTRICT_EXPOSURE_DATA
    d = DISTRICT_EXPOSURE_DATA
    if d is None:
        source = load_geojson("road_landslide_exposure.geojson")
        if source and CHAMOLI_POLYGON is not None and HAS_SHAPELY:
            features = []
            for feature in source.get("features", []):
                try:
                    clipped = shape(feature["geometry"]).intersection(CHAMOLI_POLYGON)
                    parts = list(_line_parts(clipped))
                    if not parts:
                        continue
                    if len(parts) == 1:
                        geom = parts[0]
                    else:
                        from shapely.geometry import MultiLineString
                        geom = MultiLineString(parts)
                    item = dict(feature)
                    item["geometry"] = mapping(geom)
                    features.append(item)
                except Exception as exc:
                    logging.warning("Skipping invalid exposure geometry: %s", exc)
            DISTRICT_EXPOSURE_DATA = {
                "type": "FeatureCollection",
                "name": source.get("name", "Member 2 road landslide exposure, district-clipped"),
                "crs": source.get("crs"),
                "features": features,
            }
            d = DISTRICT_EXPOSURE_DATA
    if not d or not d.get("features"):
        return jsonify({"status": "unavailable", "features": []}), 404
    return jsonify(d)

@app.route("/api/analytics")
def api_analytics():
    def rows(filename):
        path = DATA_DIR / filename
        if not path.exists(): return []
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    yearly = rows("yearly_accident_analysis.csv")
    accident_summary = rows("accident_summary_statistics.csv")
    exposure = load_geojson("road_landslide_exposure.geojson") or {}
    counts = {}
    for feat in exposure.get("features", []):
        name = feat.get("properties", {}).get("landslide_exposure")
        if name: counts[name] = counts.get(name, 0) + 1
    metrics_path = DATA_DIR / "rf_metrics.json"
    try:
        with metrics_path.open(encoding="utf-8") as f: rf_metrics = json.load(f)
    except (OSError, ValueError): rf_metrics = None
    feature_importance = []
    importance_path = DATA_DIR / "rf_susceptibility_feature_importance.csv"
    if importance_path.exists():
        try:
            with importance_path.open(encoding="utf-8-sig", newline="") as f:
                feature_importance = list(csv.DictReader(f))
        except OSError:
            feature_importance = []
    return jsonify({"yearly_accidents": yearly, "accident_summary": accident_summary[0] if accident_summary else None, "road_exposure_classes": counts,
        "exposure_segments": len(exposure.get("features", [])), "rf_metrics": rf_metrics,
        "rf_feature_importance": feature_importance,
        "rf_preview": "/static/data/rf_susceptibility_classes.png" if (DATA_DIR / "rf_susceptibility_classes.png").exists() else None,
        "ahp_preview": "/static/data/ahp_susceptibility_classes.png" if (DATA_DIR / "ahp_susceptibility_classes.png").exists() else None})

@app.route("/api/landslide")
def api_landslide():
    d = load_geojson("landslide_risk.geojson")
    if d is None or d.get("status") == "unavailable" or len(d.get("features", [])) == 0:
        return jsonify({
            "status": "unavailable",
            "message": "Chamoli landslide risk dataset not available yet. Awaiting verified survey data from project team."
        }), 404
    return jsonify(d)

@app.route("/api/accidents")
def api_accidents():
    d = load_geojson("accident_risk.geojson")
    if d is None:
        d = {"type": "FeatureCollection", "features": []}
    inventory_path = DATA_DIR / "blackspot_inventory.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8")) if inventory_path.exists() else {"candidates": []}
    has_mapped_section = bool(d.get("features")) and d.get("status") != "unavailable"
    return jsonify({
        **d,
        "status": "partial_verified_blackspots" if has_mapped_section else "documented_candidates_unlocated",
        "message": ("One PWD-identified blackspot is shown as an approximate chainage corridor. The Sanaga Bend record is documented but not mapped because its official coordinate is a placeholder and its chainage cannot be matched to a verified road geometry." if has_mapped_section else "Two PWD-identified Chamoli blackspot sections are documented, but no usable site geometry is available to plot; no map markers or route warnings are inferred."),
        "documented_candidates": inventory.get("candidates", []),
        "data_limitations": ["These are official identified blackspot sections, not individual geocoded crash records; no accident count or crash probability is available."],
    })

@app.route("/api/combined-risk")
def api_combined_risk():
    d = load_geojson("combined_risk.geojson")
    if d is not None and d.get("status") != "unavailable" and len(d.get("features", [])) > 0:
        return jsonify(d)
    return jsonify({
        "type": "FeatureCollection", "features": [], "status": "unavailable",
        "district": "Chamoli", "state": "Uttarakhand",
        "message": "Combined road-risk segments are unavailable because the supplied 5,948 road segments contain landslide exposure only. The accident analysis provides annual district aggregates and named blackspots, but no geocoded crashes or road-linked accident counts; there is no valid join or basis for combined scores. The Member 2 landslide exposure layer remains available.",
        "available_inputs": {"road_landslide_exposure_segments": len((load_geojson("road_landslide_exposure.geojson") or {}).get("features", [])), "annual_accident_aggregates": True, "documented_blackspot_records": 2, "road_linked_accident_records": False},
    }), 200

@app.route("/api/statistics")
def api_statistics():
    """Returns actual statistics derived strictly from genuine Chamoli datasets."""
    roads_data = DISTRICT_ROADS_DATA
    total_road_km = None
    road_segments = None
    if roads_data and "features" in roads_data:
        road_segments = len(roads_data["features"])
        km = 0
        for feat in roads_data["features"]:
            try:
                geom = shape(feat["geometry"])
                for line in _line_parts(geom):
                    coords = list(line.coords)
                    for (lon1, lat1, *_), (lon2, lat2, *_) in zip(coords, coords[1:]):
                        km += haversine(lat1, lon1, lat2, lon2) / 1000
            except (KeyError, TypeError, ValueError):
                continue
        total_road_km = round(km, 1)

    ls_data = load_geojson("landslide_risk.geojson")
    ls_count = len(ls_data.get("features", [])) if (ls_data and ls_data.get("status") != "unavailable") else None

    acc_data = load_geojson("accident_risk.geojson")
    acc_data_available = bool(acc_data and acc_data.get("status") != "unavailable")
    acc_features = acc_data.get("features", []) if acc_data_available else []
    acc_count = sum(1 for feature in acc_features if (feature.get("geometry") or {}).get("type") == "Point") if acc_data_available else None
    blackspot_section_count = sum(1 for feature in acc_features if (feature.get("geometry") or {}).get("type") in {"LineString", "MultiLineString"}) if acc_data_available else None

    comb_data = load_geojson("combined_risk.geojson")
    comb_count = len(comb_data.get("features", [])) if (comb_data and comb_data.get("status") != "unavailable") else None
    exposure_data = load_geojson("road_landslide_exposure.geojson") or {}
    exposure_count = len(exposure_data.get("features", []))
    accident_summary_path = DATA_DIR / "accident_summary_statistics.csv"
    accident_total = None
    if accident_summary_path.exists():
        try:
            with accident_summary_path.open(encoding="utf-8-sig", newline="") as f:
                accident_rows = list(csv.DictReader(f))
            if accident_rows:
                accident_total = int(accident_rows[0]["total_accidents"])
        except (OSError, ValueError, KeyError):
            pass

    return jsonify({
        "study_area": "Chamoli District, Uttarakhand, India",
        "road_segments": road_segments,
        "total_road_km": total_road_km,
        "landslide_zones": ls_count,
        "accident_points": acc_count,
        "official_blackspot_sections_mapped": blackspot_section_count,
        "accident_total": accident_total,
        "combined_features": comb_count,
        "road_exposure_segments": exposure_count,
        "networkx_available": HAS_NETWORKX,
        "boundary_loaded": (DATA_DIR / "chamoli_boundary.geojson").exists(),
        "data_files": {
            "chamoli_boundary.geojson": CHAMOLI_POLYGON is not None and CHAMOLI_POLYGON.is_valid,
            "roads.geojson": (DATA_DIR / "roads.geojson").exists(),
            "landslide_risk.geojson": ls_count is not None and ls_count > 0,
            "accident_risk.geojson": acc_data_available,
            "combined_risk.geojson": comb_count is not None,
            "road_landslide_exposure.geojson": exposure_count > 0,
            "ahp_susceptibility_classes.png": (DATA_DIR / "ahp_susceptibility_classes.png").exists(),
            "rf_susceptibility_classes.png": (DATA_DIR / "rf_susceptibility_classes.png").exists(),
            "rf_susceptibility_probability.png": (DATA_DIR / "rf_susceptibility_probability.png").exists()
        }
    })

# ─────────────────────────────────────────────────────────────────────────────
# 7. GEOCODING SEARCH & REVERSE GEOCODING APIS (OSM NOMINATIM + CHAMOLI VALIDATION)
# ─────────────────────────────────────────────────────────────────────────────

_last_nominatim = 0.0
_nominatim_lock = threading.Lock()
_search_cache = {}
_reverse_cache = {}

def _request_nominatim(url):
    """Serialize public Nominatim requests to at most one per second per worker."""
    global _last_nominatim
    import urllib.request
    req = urllib.request.Request(url, headers={
        "User-Agent": "SafeYatra/4.0 (+https://github.com/manviirautela/safeyatramem3; educational Chamoli road-safety project)",
        "Accept": "application/json"
    })
    with _nominatim_lock:
        gap = time.monotonic() - _last_nominatim
        if gap < 1.0:
            time.sleep(1.0 - gap)
        _last_nominatim = time.monotonic()
        with urllib.request.urlopen(req, timeout=6) as resp:
            return json.loads(resp.read().decode("utf-8"))

def clean_location_label(name, village_town="", tehsil="", district="Chamoli", state="Uttarakhand"):
    """Builds a clean, non-duplicated hierarchical location label."""
    import unicodedata
    def norm(s):
        if not s:
            return ""
        s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode('utf-8')
        return s.strip()

    name_clean = norm(name)
    vt_clean = norm(village_town)
    tehsil_clean = norm(tehsil)
    dist_clean = norm(district)
    state_clean = norm(state)

    tokens = []
    for item in [name_clean, vt_clean, tehsil_clean, dist_clean, state_clean]:
        if not item:
            continue
        item_lower = item.lower()
        already = False
        for t in tokens:
            t_lower = t.lower()
            if item_lower == t_lower:
                already = True
                break
            if len(item_lower) >= 4 and item_lower in t_lower:
                already = True
                break
            if len(t_lower) >= 4 and t_lower in item_lower and "tehsil" not in item_lower:
                already = True
                break
        if not already:
            tokens.append(item)
    return ", ".join(tokens)

@app.route("/api/reverse-geocode")
def api_reverse_geocode():
    """Reverse geocodes a lat/lon coordinate into human-readable place name using OpenStreetMap Nominatim."""
    global _last_nominatim
    try:
        lat = float(request.args.get("lat"))
        lon = float(request.args.get("lon"))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Valid lat and lon query parameters required"}), 400
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return jsonify({"status": "error", "message": "Latitude/longitude are outside valid geographic ranges"}), 400

    cache_key = (round(lat, 4), round(lon, 4))
    if cache_key in _reverse_cache:
        return jsonify(_reverse_cache[cache_key])

    in_chamoli, status_msg = is_point_in_chamoli(lat, lon)

    # Do not send coordinates outside the study area to a third-party service.
    if not in_chamoli:
        return jsonify({"name": f"Location ({lat:.4f}, {lon:.4f})", "readable_label": "Outside Chamoli District",
                        "lat": lat, "lon": lon, "in_chamoli": False, "boundary_status": status_msg})

    import urllib.request, urllib.parse
    params = urllib.parse.urlencode({
        "lat": lat,
        "lon": lon,
        "format": "json",
        "addressdetails": 1,
        "zoom": 16
    })
    url = f"https://nominatim.openstreetmap.org/reverse?{params}"
    try:
        data = _request_nominatim(url)
        
        addr = data.get("address", {})
        road = addr.get("road") or addr.get("highway") or ""
        village_town = addr.get("village") or addr.get("town") or addr.get("suburb") or addr.get("city") or addr.get("hamlet") or ""
        tehsil = addr.get("county") if (addr.get("county") and "tehsil" in addr.get("county").lower()) else ""
        district = addr.get("county") or addr.get("state_district") or addr.get("district") or ("Chamoli" if in_chamoli else "")
        state = addr.get("state") or "Uttarakhand"
        
        # Build clean place name
        raw_name = data.get("namedetails", {}).get("name") or data.get("name") or road or village_town
        if not raw_name:
            raw_name = f"Location ({lat:.4f}, {lon:.4f})"
        
        import unicodedata
        clean_name = unicodedata.normalize('NFKD', str(raw_name)).encode('ascii', 'ignore').decode('utf-8').strip()
        readable_label = clean_location_label(clean_name, village_town, tehsil, district, state)

        result = {
            "name": clean_name,
            "readable_label": readable_label,
            "village_town": village_town,
            "tehsil": tehsil,
            "district": district,
            "state": state,
            "road": road,
            "lat": lat,
            "lon": lon,
            "in_chamoli": in_chamoli,
            "boundary_status": status_msg,
            "display_name": data.get("display_name", "")
        }
        _reverse_cache[cache_key] = result
        return jsonify(result)

    except Exception as e:
        logging.warning(f"Reverse geocode error: {e}")
        fallback = {
            "name": f"Location ({lat:.4f}, {lon:.4f})",
            "readable_label": f"Location ({lat:.4f}, {lon:.4f}), Chamoli, Uttarakhand",
            "village_town": "",
            "tehsil": "",
            "district": "Chamoli" if in_chamoli else "",
            "state": "Uttarakhand",
            "road": "",
            "lat": lat,
            "lon": lon,
            "in_chamoli": in_chamoli,
            "boundary_status": status_msg,
            "display_name": f"Coordinates: {lat:.4f}, {lon:.4f}"
        }
        return jsonify(fallback)

@app.route("/api/search")
def api_search():
    """Geocoding search API: queries genuine OpenStreetMap Nominatim with Chamoli viewbox prioritizing."""
    global _last_nominatim
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    if len(q) > 120:
        return jsonify({"status": "error", "message": "Search query must be 120 characters or fewer"}), 400

    # 1. Direct Coordinate parsing: "lat, lon"
    coord_match = re.match(r"^([-+]?\d{1,2}(?:\.\d+)?)[,\s]+([-+]?\d{1,3}(?:\.\d+)?)$", q)
    if coord_match:
        lat = float(coord_match.group(1))
        lon = float(coord_match.group(2))
        in_chamoli, status_msg = is_point_in_chamoli(lat, lon)
        if CHAMOLI_POLYGON is not None:
            in_chamoli = CHAMOLI_POLYGON.covers(Point(lon, lat))
        if not in_chamoli:
            return jsonify([])
        return jsonify([{
            "display_name": f"GPS ({lat:.4f}, {lon:.4f})",
            "name": f"Coordinates {lat:.4f}, {lon:.4f}",
            "clean_label": f"Coordinates {lat:.4f}, {lon:.4f}" + (", Chamoli, Uttarakhand" if in_chamoli else ""),
            "village_town": "",
            "tehsil": "",
            "district": "Chamoli" if in_chamoli else "",
            "state": "Uttarakhand",
            "lat": lat,
            "lon": lon,
            "type": "coordinate",
            "in_chamoli": in_chamoli,
            "boundary_status": status_msg
        }])

    clean_q = q.lower()
    if clean_q in _search_cache:
        return jsonify(_search_cache[clean_q])

    # Prefer the committed locality directory for exact names and prefixes.
    # This keeps core Chamoli search available when the external geocoder is
    # offline/rate-limited, while still validating every point against the polygon.
    if len(clean_q) >= 2:
        local = []
        for place in VERIFIED_CHAMOLI_SETTLEMENTS:
            aliases = [str(alias).lower() for alias in place.get("keywords", [])]
            exact = clean_q in aliases
            prefix = any(alias.startswith(clean_q) for alias in aliases)
            if not (exact or prefix):
                continue
            lat, lon = float(place["lat"]), float(place["lon"])
            if not is_point_in_chamoli(lat, lon)[0]:
                continue
            local.append({
                "display_name": place["display_name"],
                "name": place["name"],
                "clean_label": place["display_name"],
                "village_town": place["name"],
                "tehsil": "",
                "district": "Chamoli",
                "state": "Uttarakhand",
                "lat": lat,
                "lon": lon,
                "type": place.get("type", "place"),
                "in_chamoli": True,
                "boundary_status": "Inside Chamoli District",
                "coordinate_source": place.get("coordinate_source", "Committed project settlement reference"),
                "coordinate_source_url": place.get("coordinate_source_url")
            })
        local.sort(key=lambda result: (result["name"].lower() != clean_q, result["name"]))
        if local:
            _search_cache[clean_q] = local[:6]
            return jsonify(_search_cache[clean_q])

    # 2. Query OpenStreetMap Nominatim with Chamoli viewbox prioritizing
    import urllib.request, urllib.parse, unicodedata
    search_query = f"{q}, Uttarakhand, India"
    params = urllib.parse.urlencode({
        "q": search_query,
        "format": "json",
        "limit": 10,
        "addressdetails": 1,
        "countrycodes": "in",
        "viewbox": "79.0165,31.0803,80.0638,29.9322",
        "bounded": 1
    })
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    matches = []
    try:
        nom_results = _request_nominatim(url)
        
        seen_coords = set()

        for r in nom_results:
            lat = float(r["lat"])
            lon = float(r["lon"])
            coord_key = (round(lat, 3), round(lon, 3))
            if coord_key in seen_coords:
                continue
            seen_coords.add(coord_key)

            in_chamoli, boundary_msg = is_point_in_chamoli(lat, lon)
            if CHAMOLI_POLYGON is not None:
                in_chamoli = CHAMOLI_POLYGON.covers(Point(lon, lat))
                boundary_msg = "Inside Chamoli District" if in_chamoli else "Outside Chamoli District"
            addr = r.get("address", {})
            district = addr.get("county") or addr.get("state_district") or addr.get("district") or ("Chamoli" if in_chamoli else "")
            tehsil = addr.get("county") if (addr.get("county") and "tehsil" in addr.get("county").lower()) else ""
            village_town = addr.get("village") or addr.get("town") or addr.get("suburb") or addr.get("city") or addr.get("hamlet") or ""
            state = addr.get("state") or "Uttarakhand"
            
            # Clean place name
            raw_name = r.get("namedetails", {}).get("name") or r.get("name") or village_town or q
            clean_name = unicodedata.normalize('NFKD', str(raw_name)).encode('ascii', 'ignore').decode('utf-8').strip()
            if clean_name.lower() == "joshimath":
                clean_name = "Joshimath"
            elif clean_name.lower() == "chamoli" and r.get("type") in ["administrative", "county"]:
                clean_name = "Chamoli (District Centroid)"
            elif clean_name.lower().startswith("nandprayag governnment"):
                clean_name = "Nandprayag"

            clean_label = clean_location_label(clean_name, village_town, tehsil, district, state)
            display_name = r.get("display_name", "")

            if not in_chamoli:
                continue
            matches.append({
                "display_name": display_name,
                "name": clean_name,
                "clean_label": clean_label,
                "village_town": village_town,
                "tehsil": tehsil,
                "district": district,
                "state": state,
                "lat": lat,
                "lon": lon,
                "type": r.get("type", "place"),
                "in_chamoli": in_chamoli,
                "boundary_status": boundary_msg
            })

    except Exception as e:
        logging.warning(f"Nominatim search error: {e}")

    # Prioritize: 1) in_chamoli == True, 2) Chamoli in district / display_name
    matches.sort(key=lambda x: (
        not x["in_chamoli"],
        "chamoli" not in (x["district"] or "").lower() and "chamoli" not in x["display_name"].lower()
    ))
    
    final_results = matches[:8]
    if final_results:
        _search_cache[clean_q] = final_results
    return jsonify(final_results)

# ─────────────────────────────────────────────────────────────────────────────
# 8. ROUTE FINDER (REAL ROAD NETWORK DIJKSTRA ROUTING)
# ─────────────────────────────────────────────────────────────────────────────

def route_blackspot_warnings(route_feature):
    """Return warnings only when a route intersects an official, mappable blackspot corridor."""
    try:
        blackspots = load_geojson("accident_risk.geojson") or {}
        route_geom = shape(route_feature.get("geometry", {}))
        if route_geom.is_empty:
            return []
        from pyproj import Transformer
        from shapely import transform as transform_geom
        # UTM 44N is appropriate for Chamoli; measure proximity in metres.
        project = Transformer.from_crs("EPSG:4326", "EPSG:32644", always_xy=True).transform
        route_m = transform_geom(route_geom, project, interleaved=False)
        warnings = []
        for feature in blackspots.get("features", []):
            geom_data = feature.get("geometry")
            if not geom_data:
                continue
            blackspot_m = transform_geom(shape(geom_data), project, interleaved=False)
            # 100 m tolerates local OSM vs PWD chainage alignment differences.
            if route_m.distance(blackspot_m) <= 100:
                p = feature.get("properties", {})
                warnings.append({"id": p.get("id"), "name": p.get("name"), "road_name": p.get("road_name"),
                    "chainage_km": p.get("chainage_km"), "alignment_tolerance_m": 100,
                    "message": f"Route passes within 100 m of the officially identified {p.get('name', 'blackspot')}. The mapped corridor is approximate; this is not an accident probability."})
        return warnings
    except Exception as exc:
        logging.warning("Could not compare route to blackspot corridors: %s", exc)
        return []


@app.route("/api/find-route", methods=["POST"])
def api_find_route():
    if not HAS_NETWORKX:
        return jsonify({
            "status": "error",
            "message": "NetworkX is not available. Please install dependencies."
        }), 503

    if ROAD_GRAPH is None or len(ROAD_GRAPH.nodes) == 0:
        return jsonify({
            "status": "unavailable",
            "message": "Chamoli road network is not initialized. Check static/data/roads.geojson."
        }), 404

    body = _json_body()
    try:
        src_lat = float(body["source_lat"])
        src_lon = float(body["source_lon"])
        dst_lat = float(body["dest_lat"])
        dst_lon = float(body["dest_lon"])
    except (KeyError, ValueError, TypeError):
        return jsonify({
            "status": "error",
            "message": "Please provide valid source_lat, source_lon, dest_lat, dest_lon coordinates."
        }), 400

    try:
        lam = float(body.get("lambda", 0.5))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Risk weight must be a number between 0 and 1.5."}), 400
    if not math.isfinite(lam) or not 0 <= lam <= 1.5:
        return jsonify({"status": "error", "message": "Risk weight must be between 0 and 1.5."}), 400

    # 1. Geographical Boundary Validation
    src_in_chamoli, src_msg = is_point_in_chamoli(src_lat, src_lon)
    dst_in_chamoli, dst_msg = is_point_in_chamoli(dst_lat, dst_lon)

    boundary_warnings = []
    if not src_in_chamoli:
        boundary_warnings.append(f"Starting point: {src_msg}")
    if not dst_in_chamoli:
        boundary_warnings.append(f"Destination: {dst_msg}")
    if boundary_warnings:
        return jsonify({
            "status": "error",
            "message": "Both route endpoints must lie inside Chamoli District.",
            "boundary_warnings": boundary_warnings,
        }), 400

    # 2. Road Network Snapping
    src_node, src_snap_m = find_nearest_road_node(src_lat, src_lon)
    dst_node, dst_snap_m = find_nearest_road_node(dst_lat, dst_lon)

    if src_node is None or dst_node is None:
        return jsonify({
            "status": "error",
            "message": "Could not snap locations to Chamoli road network."
        }), 400

    if src_snap_m > 3500:
        return jsonify({
            "status": "error",
            "message": f"Starting point is too far from mapped roads ({src_snap_m/1000:.1f} km from nearest road). Chamoli coverage limit."
        }), 400

    if dst_snap_m > 3500:
        return jsonify({
            "status": "error",
            "message": f"Destination is too far from mapped roads ({dst_snap_m/1000:.1f} km from nearest road). Chamoli coverage limit."
        }), 400

    if src_node == dst_node:
        return jsonify({
            "status": "error",
            "message": "Start and destination resolve to the same mapped road point. Choose two distinct locations.",
        }), 400

    # 3. Update Road Graph Edge Risk Scores from Documented GIS Datasets
    has_real_risk_data = update_road_graph_risks(ROAD_GRAPH, lam)

    # 4. Dijkstra Pathfinding on Genuine OSM Geometry
    routes = {}
    try:
        path_nodes = nx.dijkstra_path(ROAD_GRAPH, src_node, dst_node, weight="distance")
        
        # Build coordinates without contiguous duplicates
        coords = []
        for n in path_nodes:
            pt = [n[1], n[0]] # [lon, lat]
            if not coords or coords[-1] != pt:
                coords.append(pt)

        # Consolidate segments by road name
        total_dist_m = 0
        road_segments = []
        last_road = None
        seg_dist = 0

        for i in range(len(path_nodes) - 1):
            e = ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]]
            d = e["distance"]
            total_dist_m += d
            r_name = e.get("road_name") or "Connecting Road"
            if r_name == last_road:
                seg_dist += d
            else:
                if last_road is not None:
                    road_segments.append({"road_name": last_road, "distance_m": round(seg_dist)})
                last_road = r_name
                seg_dist = d
        if last_road is not None:
            road_segments.append({"road_name": last_road, "distance_m": round(seg_dist)})

        total_km = round(total_dist_m / 1000, 2)

        # Major corridor names
        major_roads = []
        for s in road_segments:
            rn = s["road_name"]
            if rn not in major_roads and rn not in ("Connecting Road", "Unnamed Road"):
                major_roads.append(rn)
        corridor_str = " / ".join(major_roads[:3]) if major_roads else "Connecting Road Network"

        # Calculate path risk score strictly from surveyed road segments
        calc_risk_score = None
        calc_risk_coverage_pct = None
        if has_real_risk_data:
            surveyed_dist = sum(ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]]["distance"] 
                                for i in range(len(path_nodes)-1) 
                                if ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]].get("risk_score") is not None)
            if surveyed_dist > 0:
                calc_risk_coverage_pct = round(surveyed_dist / max(total_dist_m, 1) * 100, 1)
                weighted_sum = sum(ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]]["risk_score"] * ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]]["distance"]
                                   for i in range(len(path_nodes)-1)
                                   if ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]].get("risk_score") is not None)
                calc_risk_score = round(weighted_sum / surveyed_dist, 1)

        routes["shortest"] = {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {
                "type": "shortest",
                "geometry_type": "LineString",
                "coordinate_order": "[longitude, latitude]",
                "label": f"Route 1 · Primary Route ({corridor_str})",
                "route_name": f"Route 1 · Primary Highway ({corridor_str})",
                "distance_km": total_km,
                "distance_m": round(total_dist_m, 1),
                "segments": road_segments,
                "snap_src_m": round(src_snap_m),
                "snap_dst_m": round(dst_snap_m),
                "road_connectivity": "Verified Road Network (OSM)",
                "risk_score": calc_risk_score,
                "risk_coverage_pct": calc_risk_coverage_pct,
                "risk_status": f"Survey Risk Index: {calc_risk_score}" if calc_risk_score is not None else "Survey Pending",
                "selection_explanation": f"Optimal shortest path computed via Dijkstra algorithm along verified OpenStreetMap road geometry ({corridor_str}). Snapped within {round(src_snap_m)}m (A) and {round(dst_snap_m)}m (B).",
                "disclaimer": "Calculated along verified OpenStreetMap road geometry in Chamoli District."
            }
        }

        # Check for genuinely distinct alternative / safest route
        alt_nodes = None
        alt_is_risk_avoidance = False

        if has_real_risk_data and calc_risk_score is not None:
            try:
                candidate_alt = nx.dijkstra_path(ROAD_GRAPH, src_node, dst_node, weight="risk_cost")
                if candidate_alt != path_nodes:
                    e1 = set(tuple(sorted([path_nodes[i], path_nodes[i+1]])) for i in range(len(path_nodes)-1))
                    e2 = set(tuple(sorted([candidate_alt[i], candidate_alt[i+1]])) for i in range(len(candidate_alt)-1))
                    shared = sum(ROAD_GRAPH[u][v]["distance"] for u, v in e1.intersection(e2))
                    # Mountain corridors naturally share trunk-road segments.
                    # Permit up to 85% shared distance, then require a genuinely
                    # lower measured exposure index before making that claim.
                    if (shared / max(total_dist_m, 1)) * 100 <= 85.0:
                        alt_nodes = candidate_alt
                        alt_is_risk_avoidance = True
            except Exception:
                pass

        # If the unconstrained risk optimum is still the shortest path (or
        # shares too much of it), penalize the shortest path's edges and find
        # the best remaining route using the same exposure-weighted cost.
        # This exposes actual lower-exposure detours when the risk weight makes
        # them competitive, while preserving a distinct ordinary fallback.
        if alt_nodes is None and has_real_risk_data and calc_risk_score is not None and lam > 0:
            try:
                G_risk_alt = ROAD_GRAPH.copy()
                for u, v in zip(path_nodes, path_nodes[1:]):
                    G_risk_alt[u][v]["risk_cost"] *= 3.0
                candidate_alt = nx.dijkstra_path(G_risk_alt, src_node, dst_node, weight="risk_cost")
                e1 = {tuple(sorted((path_nodes[i], path_nodes[i+1]))) for i in range(len(path_nodes)-1)}
                e2 = {tuple(sorted((candidate_alt[i], candidate_alt[i+1]))) for i in range(len(candidate_alt)-1)}
                shared = sum(ROAD_GRAPH[u][v]["distance"] for u, v in e1.intersection(e2))
                if candidate_alt != path_nodes and shared / max(total_dist_m, 1) * 100 <= 85.0:
                    alt_nodes = candidate_alt
                    alt_is_risk_avoidance = True
            except Exception:
                pass

        if alt_nodes is None:
            G_alt = ROAD_GRAPH.copy()
            for i in range(len(path_nodes) - 1):
                u, v = path_nodes[i], path_nodes[i+1]
                G_alt[u][v]["distance"] = G_alt[u][v]["distance"] * 2.5
            try:
                candidate_alt = nx.dijkstra_path(G_alt, src_node, dst_node, weight="distance")
                e1 = set(tuple(sorted([path_nodes[i], path_nodes[i+1]])) for i in range(len(path_nodes)-1))
                e2 = set(tuple(sorted([candidate_alt[i], candidate_alt[i+1]])) for i in range(len(candidate_alt)-1))
                shared = sum(ROAD_GRAPH[u][v]["distance"] for u, v in e1.intersection(e2))
                if (shared / max(total_dist_m, 1)) * 100 <= 85.0:
                    alt_nodes = candidate_alt
            except Exception:
                alt_nodes = None
        
        if alt_nodes:
            alt_coords = []
            for n in alt_nodes:
                pt = [n[1], n[0]]
                if not alt_coords or alt_coords[-1] != pt:
                    alt_coords.append(pt)

            alt_dist_m = 0
            alt_segments = []
            alt_last_road = None
            alt_seg_dist = 0
            for i in range(len(alt_nodes) - 1):
                e = ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]]
                d = e["distance"]
                alt_dist_m += d
                r_name = e.get("road_name") or "Connecting Road"
                if r_name == alt_last_road:
                    alt_seg_dist += d
                else:
                    if alt_last_road is not None:
                        alt_segments.append({"road_name": alt_last_road, "distance_m": round(alt_seg_dist)})
                    alt_last_road = r_name
                    alt_seg_dist = d
            if alt_last_road is not None:
                alt_segments.append({"road_name": alt_last_road, "distance_m": round(alt_seg_dist)})

            alt_km = round(alt_dist_m / 1000, 2)
            alt_major = []
            for s in alt_segments:
                rn = s["road_name"]
                if rn not in alt_major and rn not in ("Connecting Road", "Unnamed Road"):
                    alt_major.append(rn)
            alt_corridor = " / ".join(alt_major[:3]) if alt_major else "Alternative Link Network"

            alt_risk_score = None
            alt_risk_coverage_pct = None
            if has_real_risk_data:
                alt_surveyed = sum(ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]]["distance"]
                                   for i in range(len(alt_nodes)-1)
                                   if ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]].get("risk_score") is not None)
                if alt_surveyed > 0:
                    alt_risk_coverage_pct = round(alt_surveyed / max(alt_dist_m, 1) * 100, 1)
                    alt_w = sum(ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]]["risk_score"] * ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]]["distance"]
                                for i in range(len(alt_nodes)-1)
                                if ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]].get("risk_score") is not None)
                    alt_risk_score = round(alt_w / alt_surveyed, 1)

            # Only call a path a risk-avoidance route when its measured
            # susceptibility index is actually lower than the shortest path.
            alt_is_risk_avoidance = bool(alt_is_risk_avoidance and
                calc_risk_score is not None and alt_risk_score is not None and
                calc_risk_coverage_pct == 100.0 and alt_risk_coverage_pct == 100.0 and
                alt_risk_score < calc_risk_score)

            alt_type_desc = "Lower mapped-exposure candidate" if alt_is_risk_avoidance else "Alternative secondary alignment"
            routes["alternative"] = {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": alt_coords},
                "properties": {
                    "type": "alternative",
                    "geometry_type": "LineString",
                    "coordinate_order": "[longitude, latitude]",
                    "label": f"Route 2 · {'Lower Exposure Candidate' if alt_is_risk_avoidance else 'Alternative Alignment'} ({alt_corridor})",
                    "route_name": f"Route 2 · {'Lower Exposure Candidate' if alt_is_risk_avoidance else 'Alternative'} ({alt_corridor})",
                    "distance_km": alt_km,
                    "distance_m": round(alt_dist_m, 1),
                    "segments": alt_segments,
                    "snap_src_m": round(src_snap_m),
                    "snap_dst_m": round(dst_snap_m),
                    "road_connectivity": "Verified Road Network (OSM)",
                    "risk_score": alt_risk_score,
                    "risk_coverage_pct": alt_risk_coverage_pct,
                    "risk_status": f"Survey Risk Index: {alt_risk_score}" if alt_risk_score is not None else "Survey Pending",
                    "selection_explanation": (f"{alt_type_desc} ({alt_km} km). Its measured susceptibility index is lower than the shortest route with complete mapped coverage." if alt_is_risk_avoidance else
                        f"Alternative alignment ({alt_km} km). A lower measured index was found, but mapped coverage is incomplete, so no lower-exposure claim is made." if calc_risk_score is not None and alt_risk_score is not None and alt_risk_score < calc_risk_score else
                        f"Alternative alignment ({alt_km} km). Its measured susceptibility index is not lower than the shortest route." if calc_risk_score is not None and alt_risk_score is not None else
                        f"Alternative alignment ({alt_km} km). Susceptibility coverage is incomplete, so a lower-exposure claim cannot be made."),
                    "disclaimer": "Alternative route follows verified OpenStreetMap secondary/connecting alignments."
                }
            }
        else:
            routes["alternative"] = None
            routes["corridor_note"] = f"Single Connected Mountain Corridor: This route traverses a single primary road corridor ({corridor_str}). No viable secondary road alternative exists in this mountain valley terrain."

    except nx.NetworkXNoPath:
        return jsonify({
            "status": "error",
            "message": "No connected road path exists between these two locations in the Chamoli road network."
        }), 404

    route_warnings = []
    for route_key, route_label in (("shortest", "Shortest route"), ("alternative", "Alternative route")):
        feature = routes.get(route_key)
        if not feature:
            continue
        props = feature.get("properties", {})
        blackspot_warnings = route_blackspot_warnings(feature)
        props["blackspot_warnings"] = blackspot_warnings
        for warning in blackspot_warnings:
            route_warnings.append(f"{route_label}: {warning['message']}")
        score = props.get("risk_score")
        coverage = props.get("risk_coverage_pct")
        if score is None:
            route_warnings.append(f"{route_label}: no matched landslide susceptibility values are available.")
        elif score >= 60:
            route_warnings.append(f"{route_label}: elevated mapped landslide exposure index ({score}/100). This is not a probability forecast.")
        if coverage is not None and coverage < 100:
            route_warnings.append(f"{route_label}: susceptibility values are attached to {coverage}% of mapped road distance; the rest has no matched value.")

    result = {
        "status": "ok",
        "routes": routes,
        "boundary_warnings": boundary_warnings,
        "route_warnings": route_warnings,
        "source": {"lat": src_lat, "lon": src_lon, "snap_distance_m": round(src_snap_m)},
        "destination": {"lat": dst_lat, "lon": dst_lon, "snap_distance_m": round(dst_snap_m)}
    }
    _route_context_tokenize(
        result,
        str(body.get("source_label") or "Starting point"),
        str(body.get("destination_label") or "Destination"),
        src_lat, src_lon, dst_lat, dst_lon,
    )
    return jsonify(result)

# ─────────────────────────────────────────────────────────────────────────────
# 9. AUTHENTICATION & USER MANAGEMENT
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/api/auth/signup", methods=["POST"])
@csrf_protected
@rate_limited(5, 3600)
def api_signup():
    data = _json_body()
    name = data.get("name", "").strip() if isinstance(data.get("name"), str) else ""
    email = _normalized_email(data.get("email"))
    pw = data.get("password") if isinstance(data.get("password"), str) else ""
    if not name or len(name) > 120 or not _valid_email(email) or not pw:
        return jsonify({"status": "error", "message": "Enter a name (up to 120 characters), valid email and password."}), 400
    if len(pw) < 12 or len(pw) > 256:
        return jsonify({"status": "error", "message": "Password must be between 12 and 256 characters."}), 400
    user = User(id=uuid.uuid4(), full_name=name, email=email, password_hash=_hash_pw(pw))
    try:
        with session_scope(app.config.get("DATABASE_URL"), user_id=user.id) as dbs:
            if dbs.bind.dialect.name != "postgresql" and dbs.scalar(select(User.id).where(func.lower(User.email) == email)):
                return jsonify({"status": "error", "message": "Email already registered"}), 409
            dbs.add(user)
    except DatabaseIntegrityError:
        return jsonify({"status": "error", "message": "Email already registered"}), 409
    session.clear()
    session["user"] = {"id": str(user.id), "email": email, "name": name}
    session.permanent = True
    _csrf_token()
    return jsonify({"status": "ok", "name": name, "email": email, "csrf_token": session["csrf_token"]})

@app.route("/api/auth/login", methods=["POST"])
@csrf_protected
@rate_limited(10, 300)
def api_login():
    data = _json_body()
    email = _normalized_email(data.get("email"))
    pw = data.get("password") if isinstance(data.get("password"), str) else ""
    if not _valid_email(email) or not pw or len(pw) > 256:
        return jsonify({"status": "error", "message": "Invalid email or password"}), 401
    with session_scope(app.config.get("DATABASE_URL")) as dbs:
        user = _find_user_by_email(dbs, email)
        # Keep response and expensive hash work similar for unknown accounts.
        stored_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
        valid_password, needs_rehash = _verify_pw(pw, stored_hash)
        if not user or not valid_password:
            return jsonify({"status": "error", "message": "Invalid email or password"}), 401
        if needs_rehash:
            _set_database_user(dbs, user.id)
            dbs.execute(update(User).where(User.id == user.id).values(password_hash=_hash_pw(pw), updated_at=func.now()))
        user_id, name = user.id, user.full_name
    session.clear()
    session["user"] = {"id": str(user_id), "email": email, "name": name}
    session.permanent = True
    _csrf_token()
    return jsonify({"status": "ok", "name": name, "email": email, "csrf_token": session["csrf_token"]})

@app.route("/api/auth/logout", methods=["POST"])
@csrf_protected
def api_logout():
    session.clear()
    return jsonify({"status": "ok"})

@app.route("/api/auth/me")
def api_me():
    u = session.get("user")
    if not u:
        return jsonify({"status": "guest", "csrf_token": _csrf_token()})
    user_id = _session_user_id()
    if user_id is None:
        session.clear()
        return jsonify({"status": "guest", "csrf_token": _csrf_token()})
    with session_scope(app.config.get("DATABASE_URL"), user_id=user_id) as dbs:
        user = dbs.get(User, user_id)
        if not user:
            session.clear()
            return jsonify({"status": "guest", "csrf_token": _csrf_token()})
        places = dbs.scalars(select(SavedPlace).where(SavedPlace.user_id == user_id).order_by(SavedPlace.created_at.desc()).limit(100)).all()
        routes = dbs.scalars(select(SavedRoute).where(SavedRoute.user_id == user_id).order_by(SavedRoute.created_at.desc()).limit(100)).all()
        searches = dbs.scalars(select(SearchHistory).where(SearchHistory.user_id == user_id).order_by(SearchHistory.created_at.desc()).limit(20)).all()
    return jsonify({
        "status": "ok",
        "name": user.full_name,
        "email": user.email,
        "csrf_token": _csrf_token(),
        "saved_places": [_serialize_place(row) for row in places],
        "saved_routes": [_serialize_route(row) for row in routes],
        "recent_searches": [row.query for row in searches],
        "search_history": [{"id": str(row.id), "query": row.query, "selected_location": row.selected_location,
                            "created_at": row.created_at.isoformat() if row.created_at else None} for row in searches],
    })

@app.route("/api/auth/save-place", methods=["POST"])
@login_required
@csrf_protected
def api_save_place():
    data = _json_body()
    name = data.get("name", "").strip() if isinstance(data.get("name"), str) else ""
    try:
        lat, lon = float(data["lat"]), float(data["lon"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"status": "error", "message": "A valid place name and coordinates are required."}), 400
    if not name or len(name) > 160 or not math.isfinite(lat) or not math.isfinite(lon) or not is_point_in_chamoli(lat, lon)[0]:
        return jsonify({"status": "error", "message": "Choose a named location inside Chamoli District."}), 400
    row = SavedPlace(id=uuid.uuid4(), user_id=_session_user_id(), name=name, latitude=lat, longitude=lon)
    with session_scope(app.config.get("DATABASE_URL"), user_id=_session_user_id()) as dbs:
        dbs.add(row)
    return jsonify({"status": "ok", "place": _serialize_place(row)})


@app.route("/api/auth/saved-places/<place_id>", methods=["DELETE"])
@login_required
@csrf_protected
def api_delete_saved_place(place_id):
    try:
        place_uuid = uuid.UUID(place_id)
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "Invalid place identifier."}), 400
    with session_scope(app.config.get("DATABASE_URL"), user_id=_session_user_id()) as dbs:
        row = dbs.scalar(select(SavedPlace).where(SavedPlace.id == place_uuid, SavedPlace.user_id == _session_user_id()))
        if not row:
            return jsonify({"status": "error", "message": "Saved place not found."}), 404
        dbs.delete(row)
    return jsonify({"status": "ok"})


@app.route("/api/auth/save-route", methods=["POST"])
@login_required
@csrf_protected
def api_save_route():
    data = _json_body()
    feature, context = data.get("route"), data.get("context")
    route_type = data.get("route_type")
    if route_type not in {"shortest", "alternative"} or not isinstance(feature, dict) or not isinstance(context, dict):
        return jsonify({"status": "error", "message": "A calculated route is required."}), 400
    properties = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
    issued_at = context.get("issued_at")
    if not isinstance(issued_at, int) or abs(time.time() - issued_at) > 3600:
        return jsonify({"status": "error", "message": "This route result has expired. Calculate the route again."}), 400
    supplied = properties.get("save_token", "")
    signed_feature = json.loads(json.dumps(feature))
    signed_feature.setdefault("properties", {}).pop("save_token", None)
    expected = _route_signature(signed_feature, context, route_type)
    if not isinstance(supplied, str) or not hmac.compare_digest(supplied, expected):
        return jsonify({"status": "error", "message": "This route result is invalid or expired. Calculate the route again."}), 400
    if feature.get("type") != "Feature" or not isinstance(feature.get("geometry"), dict):
        return jsonify({"status": "error", "message": "Route geometry is missing."}), 400
    props = signed_feature.get("properties", {})
    try:
        src_lat, src_lon = float(context["source_lat"]), float(context["source_lon"])
        dst_lat, dst_lon = float(context["destination_lat"]), float(context["destination_lon"])
        distance = float(props["distance_km"])
        exposure = props.get("risk_score")
        coverage = props.get("risk_coverage_pct")
        exposure = None if exposure is None else float(exposure)
        coverage = None if coverage is None else float(coverage)
    except (KeyError, TypeError, ValueError):
        return jsonify({"status": "error", "message": "Calculated route metrics are incomplete."}), 400
    values = [src_lat, src_lon, dst_lat, dst_lon, distance]
    if not all(math.isfinite(value) for value in values) or distance < 0 or not is_point_in_chamoli(src_lat, src_lon)[0] or not is_point_in_chamoli(dst_lat, dst_lon)[0]:
        return jsonify({"status": "error", "message": "Route endpoints or distance are invalid."}), 400
    if (exposure is not None and (not math.isfinite(exposure) or not 0 <= exposure <= 100)) or (coverage is not None and (not math.isfinite(coverage) or not 0 <= coverage <= 100)):
        return jsonify({"status": "error", "message": "Route exposure metrics are invalid."}), 400
    row = SavedRoute(
        id=uuid.uuid4(), user_id=_session_user_id(),
        start_name=str(context.get("source_label") or "Starting point")[:160],
        destination_name=str(context.get("destination_label") or "Destination")[:160],
        source_latitude=src_lat, source_longitude=src_lon,
        destination_latitude=dst_lat, destination_longitude=dst_lon,
        distance_km=distance, exposure_index=exposure, exposure_coverage=coverage,
        route_type=route_type, route_geometry=feature["geometry"],
    )
    with session_scope(app.config.get("DATABASE_URL"), user_id=_session_user_id()) as dbs:
        dbs.add(row)
    return jsonify({"status": "ok", "route": _serialize_route(row)})


@app.route("/api/auth/saved-routes/<route_id>", methods=["DELETE"])
@login_required
@csrf_protected
def api_delete_saved_route(route_id):
    try:
        route_uuid = uuid.UUID(route_id)
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "Invalid route identifier."}), 400
    with session_scope(app.config.get("DATABASE_URL"), user_id=_session_user_id()) as dbs:
        row = dbs.scalar(select(SavedRoute).where(SavedRoute.id == route_uuid, SavedRoute.user_id == _session_user_id()))
        if not row:
            return jsonify({"status": "error", "message": "Saved route not found."}), 404
        dbs.delete(row)
    return jsonify({"status": "ok"})


@app.route("/api/auth/search-history", methods=["DELETE"])
@login_required
@csrf_protected
def api_clear_search_history():
    with session_scope(app.config.get("DATABASE_URL"), user_id=_session_user_id()) as dbs:
        dbs.query(SearchHistory).filter(SearchHistory.user_id == _session_user_id()).delete(synchronize_session=False)
    return jsonify({"status": "ok"})

@app.route("/api/auth/log-search", methods=["POST"])
@login_required
@csrf_protected
def api_log_search():
    data = _json_body()
    q = data.get("query", "").strip() if isinstance(data.get("query"), str) else ""
    if _session_user_id() is None:
        return jsonify({"status": "ok"})
    if not q or len(q) > 240:
        return jsonify({"status": "error", "message": "Search query must be between 1 and 240 characters."}), 400
    selected = data.get("selected_location")
    if selected is not None:
        if not isinstance(selected, dict):
            return jsonify({"status": "error", "message": "Selected location is invalid."}), 400
        try:
            lat, lon = float(selected["lat"]), float(selected["lon"])
        except (KeyError, TypeError, ValueError):
            return jsonify({"status": "error", "message": "Selected location coordinates are invalid."}), 400
        if not math.isfinite(lat) or not math.isfinite(lon) or not is_point_in_chamoli(lat, lon)[0]:
            return jsonify({"status": "error", "message": "Selected location must be inside Chamoli District."}), 400
        selected = {"name": str(selected.get("name") or q)[:160], "lat": lat, "lon": lon}
    row = SearchHistory(id=uuid.uuid4(), user_id=_session_user_id(), query=q, selected_location=selected)
    with session_scope(app.config.get("DATABASE_URL"), user_id=_session_user_id()) as dbs:
        dbs.add(row)
    return jsonify({"status": "ok"})

# ─────────────────────────────────────────────────────────────────────────────
# 10. ERROR HANDLERS
# ─────────────────────────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Not found"}), 404
    return render_template("index.html",
                           user=session.get("user"),
                           chamoli_lat=CHAMOLI_LAT,
                           chamoli_lon=CHAMOLI_LON), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "Internal server error"}), 500

@app.errorhandler(DatabaseUnavailable)
def database_unavailable(e):
    return jsonify({"status": "error", "message": "Account storage is temporarily unavailable. Map, routing and GIS data remain available; please try account actions again shortly."}), 503

if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "false").strip().lower() in {"1", "true", "yes"}
    app.run(debug=debug, port=int(os.environ.get("PORT", "5000")), host="0.0.0.0")
