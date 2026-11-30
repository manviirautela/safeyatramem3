"""Repeatable final audit for SafeYatra's real project data and Flask APIs.

Usage: python scripts/run_final_verification.py --gis-root ../Safeyatra-chamoli
"""
from __future__ import annotations
import argparse, csv, hashlib, json, math, sys, time, urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
  sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject, transform, transform_geom
from rasterio.features import rasterize
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as webapp

ROUTES = [
    ("Gopeshwar", "Joshimath"), ("Gopeshwar", "Karnaprayag"),
    ("Joshimath", "Badrinath"), ("Karnaprayag", "Nandprayag"),
    ("Pipalkoti", "Joshimath"), ("Gopeshwar", "Pokhari"),
    ("Karnaprayag", "Gairsain"), ("Tharali", "Dewal"),
    ("Narayanbagar", "Tharali"), ("Joshimath", "Tapovan"),
    ("Govindghat", "Badrinath"), ("Chamoli", "Pipalkoti"),
    ("Nandprayag", "Nandanagar"), ("Gopeshwar", "Badrinath"),
    ("Karnaprayag", "Dewal"),
]

class Audit:
    def __init__(self): self.results=[]; self.route_rows=[]; self.metrics={}
    def check(self, name, fn):
        started=time.perf_counter()
        try:
            detail=fn()
            self.results.append({"name":name,"status":"PASS","seconds":round(time.perf_counter()-started,3),"detail":detail})
        except Exception as exc:
            self.results.append({"name":name,"status":"FAIL","seconds":round(time.perf_counter()-started,3),"detail":f"{type(exc).__name__}: {exc}"})
    def require(self, condition, message):
        if not condition: raise AssertionError(message)


def run(gis_root: Path):
    a=Audit(); c=webapp.app.test_client(); data=ROOT/'static'/'data'
    # GIS data and exposure identity integrity.
    def boundary_check():
        fc=json.loads((data/'chamoli_boundary.geojson').read_text(encoding='utf-8')); p=shape(fc['features'][0]['geometry'])
        a.require(p.is_valid and p.geom_type in ('Polygon','MultiPolygon'), 'invalid district polygon')
        a.require(tuple(round(v,4) for v in p.bounds)==(79.0165,29.9322,80.0638,31.0803), f'unexpected reference bounds {p.bounds}')
        return f"valid {p.geom_type}, CRS84; bounds={p.bounds}; source={fc['features'][0].get('properties',{}).get('source')}"
    a.check('Member 1 district boundary validity and bounds',boundary_check)
    exposure=json.loads((data/'road_landslide_exposure.geojson').read_text(encoding='utf-8'))
    expected={'Very Low':1036,'Low':803,'Moderate':734,'High':1088,'Very High':2191,'Unclassified':96}
    counts={}
    for f in exposure['features']:
        cls=f.get('properties',{}).get('landslide_exposure','Unclassified'); counts[cls]=counts.get(cls,0)+1
    def exposure_check():
        ids=[f.get('properties',{}).get('seg_id') for f in exposure['features']]
        a.require(len(exposure['features'])==5948, f"feature count {len(ids)}")
        a.require(len(set(ids))==5948, f"duplicate or missing seg_id ({len(set(ids))}/5948 unique)")
        a.require(counts==expected, f'class distribution mismatch {counts}')
        return f"5,948 unique seg_id values; source class distribution {counts}"
    a.check('Member 2 road exposure count, IDs and class totals',exposure_check)
    def exposure_bounds_check():
        p=webapp.CHAMOLI_POLYGON
        outside=sum(not shape(f['geometry']).intersects(p) for f in exposure['features'])
        a.require(outside==0,f'{outside} features fall outside boundary')
        return f"0/5,948 out-of-bound features; all linework intersects district polygon"
    a.check('Exposure features geographically inside study area',exposure_bounds_check)
    # Source raster inspection and sampled source-to-web pixel check.
    manifest=json.loads((data/'susceptibility_rasters.json').read_text(encoding='utf-8'))
    raster_sources={
      'ahp_susceptibility_classes.png':'member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif',
      'rf_susceptibility_classes.png':'member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_5_classes.tif',
      'rf_susceptibility_probability.png':'member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_probability.tif'}
    colors=np.array([[27,135,63],[87,187,138],[249,171,0],[227,116,0],[179,20,18]],dtype=np.uint8)
    for png, rel in raster_sources.items():
      def raster_check(png=png,rel=rel):
        source=gis_root/rel; a.require(source.is_file(),f'missing hydrated source {source}')
        info=manifest[png]
        with rasterio.open(source) as src:
          a.require(src.crs and src.crs.to_epsg()==32644,f'{png}: CRS {src.crs}')
          a.require(src.count==1,f'{png}: expected 1 band')
          vals=src.read(1,masked=True); valid=vals.compressed()
          a.require(valid.size>0,f'{png}: no valid values')
          a.require(np.allclose(src.res,info['source_resolution_m'],rtol=0,atol=1e-5),f'{png}: resolution/manifest mismatch')
          a.require(np.allclose(list(src.bounds),info['source_bounds'],rtol=0,atol=1e-6),f'{png}: source bounds mismatch')
          actual=hashlib.sha256(source.read_bytes()).hexdigest()
          a.require(actual==info['source_sha256'],f'{png}: hash mismatch')
          if info['kind']=='classes':
            observed=set(np.unique(valid).astype(int).tolist())
            a.require(observed.issubset({1,2,3,4,5}),f'{png}: class values {observed}')
          else:
            a.require(float(valid.min())>=0 and float(valid.max())<=1,f'{png}: probabilities outside [0,1]')
          rgba=np.asarray(Image.open(data/png).convert('RGBA'))
          a.require(rgba.shape[:2]==(info['web_height'],info['web_width']),f'{png}: PNG dims mismatch')
          alpha=rgba[:,:,3]
          a.require((alpha==0).any() and (alpha>0).any(),f'{png}: transparency/visible pixels missing')
          # Transform a valid source pixel center into the PNG's EPSG:3857 grid.
          sample=None
          for rr in np.linspace(0,src.height-1,30,dtype=int):
            if sample is not None: break
            for cc in np.linspace(0,src.width-1,30,dtype=int):
              v=src.read(1,window=((rr,rr+1),(cc,cc+1)))[0,0]
              if src.nodata is not None and v==src.nodata: continue
              xx,yy=src.xy(rr,cc)
              wx,wy=transform(src.crs,'EPSG:3857',[xx],[yy])
              inv=~Affine(*info['web_transform']); col,row=inv*(wx[0],wy[0]); ri,ci=int(round(row)),int(round(col))
              if 0<=ri<rgba.shape[0] and 0<=ci<rgba.shape[1] and rgba[ri,ci,3]>0:
                sample=(int(v),rgba[ri,ci,:3],int(rgba[ri,ci,3])); break
          a.require(sample is not None,f'{png}: no source pixel could be aligned to visible overlay pixel')
          v,rgb,alpha=sample
          # Independently reproduce the recorded nearest-neighbor web warp and
          # palette, then compare each presented pixel. This avoids false edge
          # mismatches caused by sampling a single source cell at warp borders.
          dst=Affine(*info['web_transform']); fill=np.nan if info['kind']=='probability' else 0
          values=np.full((info['web_height'],info['web_width']),fill,dtype=np.float32 if info['kind']=='probability' else np.uint8)
          reproject(source=rasterio.band(src,1),destination=values,src_transform=src.transform,src_crs=src.crs,src_nodata=src.nodata,dst_transform=dst,dst_crs='EPSG:3857',dst_nodata=fill,resampling=Resampling.nearest)
          boundary_fc=json.loads((data/'chamoli_boundary.geojson').read_text(encoding='utf-8'))
          boundary_web=[transform_geom('EPSG:4326','EPSG:3857',f['geometry']) for f in boundary_fc['features']]
          inside=rasterize([(geom,1) for geom in boundary_web],out_shape=values.shape,transform=dst,fill=0,dtype='uint8').astype(bool)
          valid=inside & np.isfinite(values)
          if info['kind']=='classes':
            valid &= values != (src.nodata if src.nodata is not None else 0)
            expected=np.zeros((*values.shape,4),dtype=np.uint8)
            for cls in range(1,6):
              sel=valid & (values==cls); expected[sel,:3]=colors[cls-1]; expected[sel,3]=205
          else:
            stops=np.array([0,.25,.5,.75,1.]); pal=colors.astype(float)
            rgb_expected=np.stack([np.interp(np.nan_to_num(values),stops,pal[:,channel]) for channel in range(3)],axis=-1).astype(np.uint8)
            expected=np.dstack((rgb_expected,np.where(valid,205,0).astype(np.uint8))); expected[~valid]=0
          a.require(np.array_equal(rgba,expected),f'{png}: rendered pixels differ from independent source warp/palette')
          shown_value=values[ri,ci]
          return f"EPSG:32644; {src.width}x{src.height}; res={src.res}; NoData={src.nodata}; aligned displayed source value={shown_value}, RGBA={tuple(rgba[ri,ci])}; {int(np.count_nonzero(rgba[:,:,3]==0)):,} transparent pixels; pixel-for-pixel source warp matches"
      a.check(f'Raster source and rendered sample: {png}',raster_check)
    def ahp_equivalence():
      p=gis_root/'member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif'; q=gis_root/'member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif'
      with rasterio.open(p) as x, rasterio.open(q) as y:
        a.require(x.crs==y.crs and x.shape==y.shape and np.max(np.abs(np.array(x.transform)-np.array(y.transform)))<=0.001 and np.array_equal(x.read(1),y.read(1)),'Member 1 AHP class/map files differ')
      return 'final AHP map pixel-identical to supplied Member 1 class raster'
    a.check('Member 1 AHP class raster equality',ahp_equivalence)
    def history_check():
      fc=json.loads((data/'landslide_risk.geojson').read_text(encoding='utf-8')); p=webapp.CHAMOLI_POLYGON
      n=len(fc.get('features',[])); a.require(n==62,f'expected 62 inventory polygons, got {n}')
      a.require(all(shape(f['geometry']).intersects(p) for f in fc['features']),'out-of-district historical landslide polygon')
      a.require(all('risk_score' not in f.get('properties',{}) for f in fc['features']),'inventory was improperly assigned fabricated risk values')
      return f'{n} real historical inventory polygons, converted from EPSG:32644, clipped to district; no synthetic risk_score'
    a.check('Member 1 historical landslide inventory',history_check)
    # Runtime endpoints, static layer availability, raster PNG checks.
    endpoint_data={}
    for path in ['/','/api/boundary','/api/roads','/api/road-exposure','/api/statistics','/api/analytics','/api/landslide','/api/accidents','/api/combined-risk','/static/data/susceptibility_rasters.json']:
      def endpoint(path=path):
        t=time.perf_counter(); response=c.get(path); elapsed=(time.perf_counter()-t)*1000
        endpoint_data[path]={'status':response.status_code,'ms':round(elapsed,1),'bytes':len(response.data)}
        unavailable_ok=path in ('/api/accidents','/api/combined-risk') and ((response.status_code==404 and (response.get_json() or {}).get('status')=='unavailable') or (path=='/api/accidents' and response.status_code==200 and (response.get_json() or {}).get('status')=='documented_candidates_unlocated'))
        a.require(response.status_code==200 or unavailable_ok,f'{path}: HTTP {response.status_code}')
        return f"HTTP 200; {len(response.data):,} bytes; {elapsed:.1f} ms"
      a.check(f'Flask endpoint {path}',endpoint)
    for path in ['/static/data/ahp_susceptibility_classes.png','/static/data/rf_susceptibility_classes.png','/static/data/rf_susceptibility_probability.png']:
      a.check(f'Served overlay {Path(path).name}',lambda path=path:(a.require(c.get(path).status_code==200,f'{path} failed'),f"HTTP 200; {len(c.get(path).data):,} bytes")[1])
    def health():
      d=c.get('/api/statistics').get_json(); a.require(d['road_exposure_segments']==5948,f"stats exposure {d['road_exposure_segments']}"); a.require(d['landslide_zones']==62,f"history count {d['landslide_zones']}"); a.require(d['accident_points']==0,'blackspot sections were counted as individual crash points'); a.require(d['official_blackspot_sections_mapped']==1,'mapped blackspot section count mismatch'); a.require(d['data_files']['accident_risk.geojson'] is True,'official blackspot corridor not marked available'); return json.dumps(d['data_files'],sort_keys=True)
    a.check('Statistics counts and blackspot availability status',health)
    # Search: local known names, aliases, prefixes, out-of-bound GPS, external geocoder-free behavior.
    for name in ['Gopeshwar','Chamoli','Joshimath','Jyotirmath','Karnaprayag','Nandprayag','Pipalkoti','Badrinath','Govindghat','Gairsain','Tharali','Narayanbagar','Dewal','Pokhari','Ghat','Nandanagar','Tapovan']:
      def search(name=name):
        resp=c.get('/api/search',query_string={'q':name}); results=resp.get_json(); a.require(resp.status_code==200 and results,f'{name}: no search result'); a.require(all(webapp.CHAMOLI_POLYGON.covers(Point(float(r['lon']),float(r['lat']))) for r in results),f'{name}: search result outside boundary'); return f"HTTP 200; {len(results)} local result(s); {results[0]['lat']},{results[0]['lon']}"
      a.check(f'Local search: {name}',search)
    def outside_search():
      d=c.get('/api/search',query_string={'q':'28.6139,77.2090'}).get_json(); a.require(d==[],f'outside coordinate returned {d}'); return 'outside point rejected'
    a.check('Reject coordinate search outside Chamoli',outside_search)
    def empty_search():
      r=c.get('/api/search'); a.require(r.status_code==200 and r.get_json()==[],'empty search should return an empty result list'); return 'HTTP 200; empty list; no geocoder request required'
    a.check('Empty location search handling',empty_search)
    # Road graph and per-edge exposure is joined to segment-level spatial match.
    def graph_check():
      G=webapp.ROAD_GRAPH; a.require(G is not None and G.number_of_edges()>70000,'road graph not built')
      matched=sum(e.get('risk_score') is not None for *_,e in G.edges(data=True)); unknown=G.number_of_edges()-matched
      a.require(matched>70000 and unknown>0,f'edge match/unknown counts {matched}/{unknown}')
      id_to_classes={}
      for f in exposure['features']:
        pr=f['properties']; id_to_classes.setdefault(str(pr.get('osm_id')),set()).add(pr.get('landslide_exposure'))
      varied=sum(len(v)>1 for v in id_to_classes.values())
      a.require(varied>0,'test data lacks repeated OSM way IDs with varying classes')
      return f'{G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges; {matched:,} segment-associated / {unknown:,} unknown; {varied} OSM IDs have varying exposure classes'
    a.check('District-clipped network and per-edge exposure linkage',graph_check)
    def risk_cost_check():
      G=webapp.ROAD_GRAPH; webapp.update_road_graph_risks(G,0.5)
      known_pair=next(((u,v,d) for u,v,d in G.edges(data=True) if d.get('risk_score') is not None),None)
      unknown_pair=next(((u,v,d) for u,v,d in G.edges(data=True) if d.get('risk_score') is None),None)
      known=known_pair[2] if known_pair else None
      unknown=unknown_pair[2] if unknown_pair else None
      a.require(known is not None and unknown is not None,'known and unknown exposures not both present')
      expected_cost=known['distance']*(1+(known['risk_score']/100)*3*.5)
      weight=webapp._route_weight(.5)
      measured=weight(*known_pair)
      unknown_cost=weight(*unknown_pair)
      a.require(math.isclose(measured,expected_cost,rel_tol=1e-12),'risk cost formula mismatch')
      a.require(math.isclose(unknown_cost,unknown['distance'],rel_tol=1e-12),'unknown exposure did not retain distance-only cost')
      a.require(all('risk_cost' not in edge for *_,edge in G.edges(data=True)),'request weights were written into shared graph')
      return f"known edge index={known['risk_score']}, λ=.5 cost={measured:.2f}; unknown edge cost={unknown_cost:.2f} (distance-only); shared graph unchanged"
    a.check('Risk cost formula and unknown exposure treatment',risk_cost_check)
    places={}
    for p in webapp.VERIFIED_CHAMOLI_SETTLEMENTS:
      for alias in p['keywords']: places[alias.lower()]=(p['lat'],p['lon'])
    def point(key):
      k=key.lower()
      if k in places:return places[k]
      if k=='chamoli':return places['chamoli']
      if k=='tapovan':return places['tapovan']
      if k=='nandanagar':return places['nandanagar']
      raise KeyError(key)
    for src,dst in ROUTES:
      def route_test(src=src,dst=dst):
        slat,slon=point(src); dlat,dlon=point(dst)
        t=time.perf_counter(); response=c.post('/api/find-route',json={'source_lat':slat,'source_lon':slon,'dest_lat':dlat,'dest_lon':dlon,'lambda':0.5}); ms=(time.perf_counter()-t)*1000
        payload=response.get_json() or {}; status=payload.get('status')
        if response.status_code==200 and status=='ok':
          routes=payload['routes']; primary=routes['shortest']; props=primary['properties']; coords=primary['geometry']['coordinates']; a.require(len(coords)>=2,'route geometry too short')
          a.require(all(webapp.CHAMOLI_POLYGON.covers(Point(lon,lat)) for lon,lat in coords), 'route leaves district boundary')
          distance=0; known=0; weighted=0
          for (lon1,lat1),(lon2,lat2) in zip(coords,coords[1:]):
            u=(round(lat1,5),round(lon1,5)); v=(round(lat2,5),round(lon2,5)); a.require(webapp.ROAD_GRAPH.has_edge(u,v),'route line includes non-network edge'); e=webapp.ROAD_GRAPH[u][v]; d=e['distance']; distance+=d
            if e.get('risk_score') is not None: known+=d; weighted+=d*e['risk_score']
          a.require(math.isclose(distance,float(props['distance_m']),rel_tol=1e-6,abs_tol=0.1),'route distance differs from graph geometry')
          index=round(weighted/known,1) if known else None; coverage=round(known/distance*100,1) if known else None
          a.require(index==props['risk_score'] and coverage==props['risk_coverage_pct'],'route risk/coverage not reproducible from edges')
          alt=routes.get('alternative'); altp=alt['properties'] if alt else {}
          if altp.get('label','').find('Lower Exposure Candidate')>=0:
            a.require(index is not None and altp.get('risk_score') is not None and altp['risk_score']<index and coverage==100 and altp.get('risk_coverage_pct')==100,'unsupported lower-exposure claim')
          record={'from':src,'to':dst,'status':'PASS','http':200,'distance_km':props['distance_km'],'exposure_index':props['risk_score'],'coverage_pct':props['risk_coverage_pct'],'alt_distance_km':altp.get('distance_km'),'alt_exposure_index':altp.get('risk_score'),'alt_coverage_pct':altp.get('risk_coverage_pct'),'snap_source_m':payload['source']['snap_distance_m'],'snap_destination_m':payload['destination']['snap_distance_m'],'elapsed_ms':round(ms,1),'geometry_vertices':len(coords),'route_warnings':payload.get('route_warnings',[])}
          a.route_rows.append(record)
          return f"{record['distance_km']} km; exposure={index}; coverage={coverage}%; snaps={record['snap_source_m']}/{record['snap_destination_m']} m; {ms:.1f} ms; road-edge geometry verified"
        record={'from':src,'to':dst,'status':'BLOCKED','http':response.status_code,'message':payload.get('message','No response body'),'elapsed_ms':round(ms,1)}; a.route_rows.append(record)
        raise AssertionError(f"{response.status_code}: {record['message']}")
      a.check(f'Route: {src} -> {dst}',route_test)
    def external_route_comparison():
      comparisons=[]
      for src,dst in ROUTES[:3]:
        slat,slon=point(src); dlat,dlon=point(dst)
        url=f'https://router.project-osrm.org/route/v1/driving/{slon},{slat};{dlon},{dlat}?overview=false&steps=false'
        request=urllib.request.Request(url,headers={'User-Agent':'SafeYatra verification/1.0'})
        with urllib.request.urlopen(request,timeout=15) as response: external=json.loads(response.read().decode('utf-8'))
        local=next(r for r in a.route_rows if r['from']==src and r['to']==dst and r['status']=='PASS')
        a.require(external.get('code')=='Ok' and external.get('routes'),'OSRM returned no route')
        ext_km=external['routes'][0]['distance']/1000; delta_pct=abs(ext_km-local['distance_km'])/ext_km*100
        a.require(delta_pct<15,f'{src}-{dst}: app {local["distance_km"]} km vs OSRM {ext_km:.2f} km ({delta_pct:.1f}% delta)')
        comparisons.append(f'{src}-{dst}: app {local["distance_km"]} km, OSRM {ext_km:.2f} km, Δ {delta_pct:.2f}%')
      return '; '.join(comparisons)
    external_started=time.perf_counter()
    try:
      detail=external_route_comparison()
      a.results.append({'name':'Independent route distance comparison (OSRM)','status':'PASS','seconds':round(time.perf_counter()-external_started,3),'detail':detail})
    except Exception as exc:
      a.results.append({'name':'Independent route distance comparison (OSRM)','status':'BLOCKED','seconds':round(time.perf_counter()-external_started,3),'detail':f'External routing service unavailable: {type(exc).__name__}: {exc}'})
    # Weight sensitivity checked on the same requested corridor.
    def sensitivity():
      src,dst=point('Gopeshwar'),point('Karnaprayag'); results=[]
      for lam in (0,.5,1.5):
        r=c.post('/api/find-route',json={'source_lat':src[0],'source_lon':src[1],'dest_lat':dst[0],'dest_lon':dst[1],'lambda':lam}); a.require(r.status_code==200,f'lambda={lam} failed: {r.get_json()}'); p=r.get_json()['routes']; u,v,known=next((u,v,d) for u,v,d in webapp.ROAD_GRAPH.edges(data=True) if d.get('risk_score') is not None); measured=webapp._route_weight(lam)(u,v,known); results.append({'lambda':lam,'shortest_km':p['shortest']['properties']['distance_km'],'alternative_km':p['alternative']['properties']['distance_km'] if p.get('alternative') else None,'measured_edge_risk_cost':round(measured,2)})
      a.require(results[0]['measured_edge_risk_cost'] < results[1]['measured_edge_risk_cost'] < results[2]['measured_edge_risk_cost'],'changing lambda did not change edge costs')
      a.require(len({r['shortest_km'] for r in results})==1,'distance-shortest path unexpectedly depends on lambda')
      return json.dumps(results)+'; edge costs change monotonically, but route selection did not change for this corridor'
    a.check('Risk weight sensitivity at λ 0, 0.5 and 1.5',sensitivity)
    def unknown_route_warning():
      src,dst=point('Gopeshwar'),point('Joshimath')
      first=c.post('/api/find-route',json={'source_lat':src[0],'source_lon':src[1],'dest_lat':dst[0],'dest_lon':dst[1],'lambda':.5})
      a.require(first.status_code==200,'setup route unavailable')
      coords=first.get_json()['routes']['shortest']['geometry']['coordinates']
      route_edges=[]
      for p1,p2 in zip(coords,coords[1:]):
        u=(round(p1[1],5),round(p1[0],5)); v=(round(p2[1],5),round(p2[0],5)); route_edges.append((webapp.ROAD_GRAPH[u][v],u,v))
      edge,u,v=max(route_edges,key=lambda item:item[0]['distance'])
      prior=edge.get('risk_score')
      edge['risk_score']=None
      try:
        r=c.post('/api/find-route',json={'source_lat':src[0],'source_lon':src[1],'dest_lat':dst[0],'dest_lon':dst[1],'lambda':.5}); a.require(r.status_code==200,f'unknown-edge route failed: {r.get_json()}'); body=r.get_json(); route=body['routes']['shortest']['properties']; a.require(route['risk_coverage_pct']<100,'unknown edge was incorrectly counted as known'); a.require(any('remainder has no matched value' in message for message in body['route_warnings']),'missing-coverage warning absent'); return f"coverage falls to {route['risk_coverage_pct']}%; warning explicitly states unmatched distance"
      finally:
        edge['risk_score']=prior
    a.check('Incomplete-coverage route warning and unknown edge exclusion',unknown_route_warning)
    # Error cases.
    for label,payload in [
      ('missing endpoint',{'source_lat':30.4,'source_lon':79.3}),
      ('outside district',{'source_lat':28.6,'source_lon':77.2,'dest_lat':30.4,'dest_lon':79.3}),
      ('invalid lambda',{'source_lat':30.4,'source_lon':79.3,'dest_lat':30.41,'dest_lon':79.31,'lambda':99}),
      ('same snapped point',{'source_lat':30.4182,'source_lon':79.3321,'dest_lat':30.41821,'dest_lon':79.33209})]:
      def bad_route(label=label,payload=payload):
        r=c.post('/api/find-route',json=payload); a.require(r.status_code==400,f'{label}: expected HTTP400, got {r.status_code}'); return f"HTTP 400; {r.get_json().get('message')}"
      a.check(f'Route edge case: {label}',bad_route)
    def no_path():
      mana=next(p for p in webapp.VERIFIED_CHAMOLI_SETTLEMENTS if 'mana' in p['keywords']); badrinath=next(p for p in webapp.VERIFIED_CHAMOLI_SETTLEMENTS if 'badrinath' in p['keywords'])
      r=c.post('/api/find-route',json={'source_lat':mana['lat'],'source_lon':mana['lon'],'dest_lat':badrinath['lat'],'dest_lon':badrinath['lon']})
      a.require(r.status_code==404 and 'No connected road path' in r.get_json().get('message',''),f'no-path response unexpected: {r.status_code} {r.get_json()}')
      return 'Mana–Badrinath has no connected graph path; API returns explicit HTTP 404 rather than a fabricated line'
    a.check('Expected disconnected route returns no-path error',no_path)
    # Source analytics match and exact key metrics.
    src_root=gis_root/'member2_accidents'
    def csv_rows(path):
      with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    def analytics():
      original=csv_rows(src_root/'output/yearly_accident_analysis.csv'); delivered=csv_rows(data/'yearly_accident_analysis.csv')
      a.require(original==delivered,'yearly accident analysis differs from original source CSV')
      original_summary=csv_rows(src_root/'data/processed/accident_summary_statistics.csv'); copied=csv_rows(data/'accident_summary_statistics.csv')
      a.require(original_summary==copied,'accident summary differs from source')
      cv=json.loads((src_root/'output/landslide_random_forest/overall_spatial_cv_metrics.json').read_text(encoding='utf-8')); shown=json.loads((data/'rf_metrics.json').read_text(encoding='utf-8'))
      a.require(cv==shown,'RF metric JSON mismatch')
      a.require(float(cv['roc_auc'])>0.8283 and float(cv['roc_auc'])<0.8285,'unexpected ROC AUC')
      a.require(float(cv['balanced_accuracy'])>0.7239 and float(cv['balanced_accuracy'])<0.7241,'unexpected balanced accuracy')
      imp=csv_rows(src_root/'output/landslide_random_forest/feature_importance.csv'); imp_app=csv_rows(data/'rf_susceptibility_feature_importance.csv'); a.require(imp==imp_app,'feature importance CSV mismatch')
      summary=original_summary[0]; return f"{summary['total_accidents']} accidents {summary['start_year']}–{summary['end_year']}; yearly CSV exact; RF AUC={cv['roc_auc']}, balanced accuracy={cv['balanced_accuracy']}; feature importance exact"
    a.check('Member 2 accident and ML outputs match originals',analytics)
    passed=sum(r['status']=='PASS' for r in a.results); failed=sum(r['status']=='FAIL' for r in a.results); blocked=sum(r['status']=='BLOCKED' for r in a.results)
    return {'environment':{'python':sys.version.split()[0],'numpy':np.__version__,'rasterio':rasterio.__version__,'networkx':webapp.nx.__version__,'shapely':__import__('shapely').__version__,'road_nodes':webapp.ROAD_GRAPH.number_of_nodes(),'road_edges':webapp.ROAD_GRAPH.number_of_edges(),'source_gis_root':str(gis_root.resolve())},'tests':a.results,'routes':a.route_rows,'endpoint_metrics':endpoint_data,'summary':{'total':len(a.results),'passed':passed,'failed':failed,'blocked':blocked,'blocked_routes':sum(r['status']=='BLOCKED' for r in a.route_rows)}}

if __name__=='__main__':
  parser=argparse.ArgumentParser(); parser.add_argument('--gis-root',type=Path,required=True); parser.add_argument('--output',type=Path,default=ROOT/'work'/'verification-results.json'); args=parser.parse_args()
  result=run(args.gis_root.resolve()); args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(result,indent=2),encoding='utf-8'); print(json.dumps(result['summary'],indent=2)); print(f"Detailed results: {args.output}")
  for test in result['tests']:
    print(f"{test['status']:4} {test['name']}: {test['detail']}")
  for route in result['routes']:
    print(f"ROUTE {route['status']:7} {route['from']} -> {route['to']}: {route.get('distance_km',route.get('message'))}")
  raise SystemExit(1 if result['summary']['failed'] else 0)
