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
from pathlib import Path
from functools import wraps
from flask import (Flask, jsonify, render_template, request, session)
from werkzeug.security import check_password_hash, generate_password_hash

try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    logging.warning("NetworkX not installed. pip install networkx")

try:
    from shapely.geometry import shape, Point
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
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() in {"1", "true", "yes"},
)
logging.basicConfig(level=logging.INFO)

BASE_DIR = Path(__file__).parent
DATA_DIR  = BASE_DIR / "static" / "data"
USERS_FILE = BASE_DIR / "users.json"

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
    global ROAD_GRAPH, ROAD_NODES_LIST, ROAD_KDTREE
    roads_path = DATA_DIR / "roads.geojson"
    if not roads_path.exists() or not HAS_NETWORKX:
        return

    logging.info("Initializing Chamoli road network graph from OSM roads.geojson...")
    t0 = time.time()
    try:
        with open(roads_path, encoding="utf-8") as f:
            data = json.load(f)

        G = nx.Graph()
        node_map = {}
        nodes_list = []

        for feat in data.get("features", []):
            coords = feat.get("geometry", {}).get("coordinates", [])
            props = feat.get("properties", {})
            r_name = props.get("road_name") or "Connecting Road"
            r_type = props.get("road_type") or "road"
            r_risk = float(props.get("risk_score") or 0)
            osm_id = props.get("osm_id")

            for i in range(len(coords) - 1):
                lon1, lat1 = coords[i]
                lon2, lat2 = coords[i + 1]
                n1 = (round(lat1, 5), round(lon1, 5))
                n2 = (round(lat2, 5), round(lon2, 5))

                if n1 not in node_map:
                    node_map[n1] = len(nodes_list)
                    nodes_list.append(n1)
                if n2 not in node_map:
                    node_map[n2] = len(nodes_list)
                    nodes_list.append(n2)

                dist = haversine(lat1, lon1, lat2, lon2)
                G.add_edge(n1, n2, distance=dist, risk_score=r_risk, initial_risk=r_risk, weight=dist,
                           road_name=r_name, road_type=r_type, osm_id=osm_id)

        ROAD_GRAPH = G
        ROAD_NODES_LIST = nodes_list
        if HAS_KDTREE and nodes_list:
            ROAD_KDTREE = KDTree(nodes_list)
        logging.info(f"Loaded road network in {time.time() - t0:.2f}s: {len(G.nodes)} nodes, {len(G.edges)} edges.")
    except Exception as e:
        logging.error(f"Error loading road network: {e}")

init_road_network()

def update_road_graph_risks(G, risk_weight=1.0) -> bool:
    """
    Associates documented risk datasets (combined_risk.geojson, landslide_risk.geojson,
    accident_risk.geojson) to edges in G.
    Only runs when real risk data is present.
    If no risk data is present, all edges have risk_score=0, risk_cost=distance.
    """
    if G is None or ROAD_KDTREE is None or not ROAD_NODES_LIST:
        return False

    # 1. Reset all edges to initial risk
    for u, v, d in G.edges(data=True):
        d["risk_score"] = float(d.get("initial_risk", 0))
        d["risk_cost"] = d["distance"]

    has_data = False

    # Member 2's audited road-to-raster overlay: 5,948 real road pieces.
    # Join on source OSM way id and retain the highest susceptibility value
    # where the same OSM way was sampled in multiple raster pieces.
    exposure = load_geojson("road_landslide_exposure.geojson")
    if exposure and exposure.get("features"):
        by_osm = {}
        for feat in exposure["features"]:
            p = feat.get("properties", {})
            try:
                score = max(0.0, min(100.0, (float(p["mean_susc"]) - 1.0) * 25.0))
                oid = str(p.get("osm_id"))
                by_osm[oid] = max(by_osm.get(oid, 0.0), score)
            except (KeyError, TypeError, ValueError):
                continue
        for _, _, edge in G.edges(data=True):
            score = by_osm.get(str(edge.get("osm_id")))
            if score is not None:
                edge["risk_score"] = score
                edge["risk_cost"] = edge["distance"] * (1 + 0.5 * score / 100.0)
        has_data = bool(by_osm)

    # 2. Check combined_risk.geojson
    comb = load_geojson("combined_risk.geojson")
    if comb and comb.get("status") != "unavailable" and len(comb.get("features", [])) > 0:
        has_data = True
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
                            edge_data = G[matched_node][neighbor]
                            edge_data["risk_score"] = max(edge_data.get("risk_score", 0), r_score)

            # Match by OSM ID if present
            feat_osm_id = props.get("osm_id")
            if feat_osm_id:
                for u, v, d in G.edges(data=True):
                    if d.get("osm_id") == feat_osm_id:
                        d["risk_score"] = max(d.get("risk_score", 0), r_score)

            # Match by exact road_name if present and no geometry
            r_name = props.get("road_name")
            if r_name and not coords:
                for u, v, d in G.edges(data=True):
                    if d.get("road_name") == r_name:
                        d["risk_score"] = max(d.get("risk_score", 0), r_score)

    # 3. Check landslide_risk.geojson
    ls = load_geojson("landslide_risk.geojson")
    if ls and ls.get("status") != "unavailable" and len(ls.get("features", [])) > 0:
        has_data = True
        for feat in ls["features"]:
            props = feat.get("properties", {})
            r_score = props.get("risk_score")
            if r_score is None:
                susc = (props.get("susceptibility") or props.get("hazard_level") or "").lower()
                if "very high" in susc: r_score = 85.0
                elif "high" in susc: r_score = 70.0
                elif "moderate" in susc: r_score = 50.0
                elif "low" in susc: r_score = 30.0
                else: r_score = 60.0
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
                        edge_data["risk_score"] = max(edge_data.get("risk_score", 0), r_score)

    # 4. Check accident_risk.geojson
    acc = load_geojson("accident_risk.geojson")
    if acc and acc.get("status") != "unavailable" and len(acc.get("features", [])) > 0:
        has_data = True
        for feat in acc["features"]:
            props = feat.get("properties", {})
            r_score = props.get("risk_score")
            if r_score is None:
                sev = (props.get("severity") or "").lower()
                r_score = 80.0 if "grievous" in sev or "fatal" in sev else 55.0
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
                        edge_data["risk_score"] = max(edge_data.get("risk_score", 0), r_score)

    # 5. Compute risk_cost for Dijkstra risk routing
    for u, v, d in G.edges(data=True):
        r = d.get("risk_score", 0)
        if r > 0:
            d["risk_cost"] = d["distance"] * (1.0 + (r / 100.0) * 3.0 * risk_weight)
        else:
            d["risk_cost"] = d["distance"]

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
    }
]

# ─────────────────────────────────────────────────────────────────────────────
# 4. USER STORE & SESSIONS
# ─────────────────────────────────────────────────────────────────────────────

def _load_users():
    if not USERS_FILE.exists():
        return {}
    with open(USERS_FILE, encoding="utf-8") as f:
        return json.load(f)

def _save_users(users):
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)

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

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            return jsonify({"status": "error", "message": "Login required"}), 401
        return f(*args, **kwargs)
    return wrapper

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
    d = load_geojson("roads.geojson")
    if d is None:
        return jsonify({"status": "unavailable", "message": "Chamoli road network file not found"}), 404
    return jsonify(d)

@app.route("/api/road-exposure")
def api_road_exposure():
    d = load_geojson("road_landslide_exposure.geojson")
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
    return jsonify({"yearly_accidents": yearly, "accident_summary": accident_summary[0] if accident_summary else None, "road_exposure_classes": counts,
        "exposure_segments": len(exposure.get("features", [])), "rf_metrics": rf_metrics,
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
    if d is None or d.get("status") == "unavailable" or len(d.get("features", [])) == 0:
        return jsonify({
            "status": "unavailable",
            "message": "Chamoli accident records dataset not available yet. Awaiting verified traffic police/MoRTH records."
        }), 404
    return jsonify(d)

@app.route("/api/combined-risk")
def api_combined_risk():
    d = load_geojson("combined_risk.geojson")
    if d is None or d.get("status") == "unavailable" or len(d.get("features", [])) == 0:
        return jsonify({
            "status": "unavailable",
            "message": "Chamoli combined risk dataset not available yet. Multi-criteria model awaiting survey inputs."
        }), 404
    return jsonify(d)

@app.route("/api/statistics")
def api_statistics():
    """Returns actual statistics derived strictly from genuine Chamoli datasets."""
    roads_data = load_geojson("roads.geojson")
    total_road_km = None
    road_segments = None
    if roads_data and "features" in roads_data:
        road_segments = len(roads_data["features"])
        km = 0
        for feat in roads_data["features"]:
            coords = feat.get("geometry", {}).get("coordinates", [])
            for i in range(len(coords) - 1):
                lon1, lat1 = coords[i]
                lon2, lat2 = coords[i+1]
                km += haversine(lat1, lon1, lat2, lon2) / 1000
        total_road_km = round(km, 1)

    ls_data = load_geojson("landslide_risk.geojson")
    ls_count = len(ls_data.get("features", [])) if (ls_data and ls_data.get("status") != "unavailable") else None

    acc_data = load_geojson("accident_risk.geojson")
    acc_count = len(acc_data.get("features", [])) if (acc_data and acc_data.get("status") != "unavailable") else None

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
        "accident_total": accident_total,
        "combined_features": comb_count,
        "road_exposure_segments": exposure_count,
        "networkx_available": HAS_NETWORKX,
        "boundary_loaded": (DATA_DIR / "chamoli_boundary.geojson").exists(),
        "data_files": {
            "chamoli_boundary.geojson": (DATA_DIR / "chamoli_boundary.geojson").exists(),
            "roads.geojson": (DATA_DIR / "roads.geojson").exists(),
            "landslide_risk.geojson": ls_count is not None,
            "accident_risk.geojson": acc_count is not None,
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
_search_cache = {}
_reverse_cache = {}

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

    cache_key = (round(lat, 4), round(lon, 4))
    if cache_key in _reverse_cache:
        return jsonify(_reverse_cache[cache_key])

    in_chamoli, status_msg = is_point_in_chamoli(lat, lon)

    # Respect Nominatim rate limit (1 req/sec)
    gap = time.time() - _last_nominatim
    if gap < 1.0:
        time.sleep(1.0 - gap)
    _last_nominatim = time.time()

    import urllib.request, urllib.parse
    params = urllib.parse.urlencode({
        "lat": lat,
        "lon": lon,
        "format": "json",
        "addressdetails": 1,
        "zoom": 16
    })
    url = f"https://nominatim.openstreetmap.org/reverse?{params}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "SafeYatra-Chamoli/3.1 (education-research; road-risk-mapping)"
    })

    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode())
        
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

    # 2. Query OpenStreetMap Nominatim with Chamoli viewbox prioritizing
    gap = time.time() - _last_nominatim
    if gap < 1.0:
        time.sleep(1.0 - gap)
    _last_nominatim = time.time()

    import urllib.request, urllib.parse, unicodedata
    search_query = f"{q}, Uttarakhand, India"
    params = urllib.parse.urlencode({
        "q": search_query,
        "format": "json",
        "limit": 10,
        "addressdetails": 1,
        "countrycodes": "in",
        "viewbox": "79.0759,31.0723,80.1020,29.9255",
        "bounded": 1
    })
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "SafeYatra-Chamoli/3.1 (education-research; road-risk-mapping)"
    })

    matches = []
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            nom_results = json.loads(resp.read().decode())
        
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

    body = request.get_json(force=True, silent=True) or {}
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

    lam = float(body.get("lambda", 0.5))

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
                                if ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]].get("risk_score", 0) > 0)
            if surveyed_dist > 0:
                calc_risk_coverage_pct = round(surveyed_dist / max(total_dist_m, 1) * 100, 1)
                weighted_sum = sum(ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]]["risk_score"] * ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]]["distance"]
                                   for i in range(len(path_nodes)-1)
                                   if ROAD_GRAPH[path_nodes[i]][path_nodes[i+1]].get("risk_score", 0) > 0)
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

        if has_real_risk_data and calc_risk_score is not None and calc_risk_score > 40:
            try:
                candidate_alt = nx.dijkstra_path(ROAD_GRAPH, src_node, dst_node, weight="risk_cost")
                if candidate_alt != path_nodes:
                    e1 = set(tuple(sorted([path_nodes[i], path_nodes[i+1]])) for i in range(len(path_nodes)-1))
                    e2 = set(tuple(sorted([candidate_alt[i], candidate_alt[i+1]])) for i in range(len(candidate_alt)-1))
                    shared = sum(ROAD_GRAPH[u][v]["distance"] for u, v in e1.intersection(e2))
                    if (shared / max(total_dist_m, 1)) * 100 <= 60.0:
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
                if (shared / max(total_dist_m, 1)) * 100 <= 60.0:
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
                                   if ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]].get("risk_score", 0) > 0)
                if alt_surveyed > 0:
                    alt_risk_coverage_pct = round(alt_surveyed / max(alt_dist_m, 1) * 100, 1)
                    alt_w = sum(ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]]["risk_score"] * ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]]["distance"]
                                for i in range(len(alt_nodes)-1)
                                if ROAD_GRAPH[alt_nodes[i]][alt_nodes[i+1]].get("risk_score", 0) > 0)
                    alt_risk_score = round(alt_w / alt_surveyed, 1)

            # Only call a path a risk-avoidance route when its measured
            # susceptibility index is actually lower than the shortest path.
            alt_is_risk_avoidance = bool(alt_is_risk_avoidance and
                calc_risk_score is not None and alt_risk_score is not None and
                alt_risk_score < calc_risk_score)

            alt_type_desc = "Risk-avoiding safer corridor" if alt_is_risk_avoidance else "Alternative secondary alignment"
            routes["alternative"] = {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": alt_coords},
                "properties": {
                    "type": "alternative",
                    "geometry_type": "LineString",
                    "coordinate_order": "[longitude, latitude]",
                    "label": f"Route 2 · {'Safest Route' if alt_is_risk_avoidance else 'Alternative Alignment'} ({alt_corridor})",
                    "route_name": f"Route 2 · {'Safest Bypass' if alt_is_risk_avoidance else 'Alternative'} ({alt_corridor})",
                    "distance_km": alt_km,
                    "distance_m": round(alt_dist_m, 1),
                    "segments": alt_segments,
                    "snap_src_m": round(src_snap_m),
                    "snap_dst_m": round(dst_snap_m),
                    "road_connectivity": "Verified Road Network (OSM)",
                    "risk_score": alt_risk_score,
                    "risk_coverage_pct": alt_risk_coverage_pct,
                    "risk_status": f"Survey Risk Index: {alt_risk_score}" if alt_risk_score is not None else "Survey Pending",
                    "selection_explanation": (f"{alt_type_desc} ({alt_km} km). Its measured susceptibility index is lower than the shortest route." if alt_is_risk_avoidance else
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
        score = props.get("risk_score")
        coverage = props.get("risk_coverage_pct")
        if score is None:
            route_warnings.append(f"{route_label}: no matched landslide susceptibility values are available.")
        elif score >= 60:
            route_warnings.append(f"{route_label}: elevated mapped landslide exposure index ({score}/100). This is not a probability forecast.")
        if coverage is not None and coverage < 100:
            route_warnings.append(f"{route_label}: susceptibility values are attached to {coverage}% of mapped road distance; the rest has no matched value.")

    return jsonify({
        "status": "ok",
        "routes": routes,
        "boundary_warnings": boundary_warnings,
        "route_warnings": route_warnings,
        "source": {"lat": src_lat, "lon": src_lon, "snap_distance_m": round(src_snap_m)},
        "destination": {"lat": dst_lat, "lon": dst_lon, "snap_distance_m": round(dst_snap_m)}
    })

# ─────────────────────────────────────────────────────────────────────────────
# 9. AUTHENTICATION & USER MANAGEMENT
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/api/auth/signup", methods=["POST"])
def api_signup():
    data = request.get_json(force=True, silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    pw = data.get("password") or ""
    if not name or not email or not pw:
        return jsonify({"status": "error", "message": "All fields required"}), 400
    if len(pw) < 6:
        return jsonify({"status": "error", "message": "Password must be ≥ 6 characters"}), 400
    users = _load_users()
    if email in users:
        return jsonify({"status": "error", "message": "Email already registered"}), 409
    users[email] = {
        "name": name,
        "email": email,
        "pw_hash": _hash_pw(pw),
        "saved_places": [],
        "saved_routes": [],
        "recent_searches": [],
        "created": int(time.time())
    }
    _save_users(users)
    session["user"] = {"email": email, "name": name}
    return jsonify({"status": "ok", "name": name, "email": email})

@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    pw = data.get("password") or ""
    users = _load_users()
    u = users.get(email)
    valid_password, needs_rehash = _verify_pw(pw, u.get("pw_hash", "") if u else "")
    if not u or not valid_password:
        return jsonify({"status": "error", "message": "Invalid email or password"}), 401
    if needs_rehash:
        u["pw_hash"] = _hash_pw(pw)
        _save_users(users)
    session["user"] = {"email": email, "name": u["name"]}
    return jsonify({"status": "ok", "name": u["name"], "email": email})

@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.pop("user", None)
    return jsonify({"status": "ok"})

@app.route("/api/auth/me")
def api_me():
    u = session.get("user")
    if not u:
        return jsonify({"status": "guest"})
    users = _load_users()
    full = users.get(u["email"], {})
    return jsonify({
        "status": "ok",
        "name": u["name"],
        "email": u["email"],
        "saved_places": full.get("saved_places", []),
        "saved_routes": full.get("saved_routes", []),
        "recent_searches": full.get("recent_searches", [])[-10:]
    })

@app.route("/api/auth/save-place", methods=["POST"])
@login_required
def api_save_place():
    data = request.get_json(force=True, silent=True) or {}
    email = session["user"]["email"]
    users = _load_users()
    place = {"name": data.get("name", ""), "lat": data.get("lat"), "lon": data.get("lon")}
    users[email].setdefault("saved_places", []).append(place)
    _save_users(users)
    return jsonify({"status": "ok"})

@app.route("/api/auth/log-search", methods=["POST"])
def api_log_search():
    data = request.get_json(force=True, silent=True) or {}
    q = data.get("query", "").strip()
    if not q:
        return jsonify({"status": "ok"})
    u = session.get("user")
    if u:
        users = _load_users()
        recents = users[u["email"]].setdefault("recent_searches", [])
        if q not in recents:
            recents.insert(0, q)
        users[u["email"]]["recent_searches"] = recents[:20]
        _save_users(users)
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

if __name__ == "__main__":
    app.run(debug=True, port=5000)
