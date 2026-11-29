"""Run 30 more real endpoint pairs against the committed Chamoli OSM graph."""
import argparse, json, math, sys, time
from pathlib import Path
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as webapp

PAIRS = [
 ("Chamoli","Gopeshwar"),("Gopeshwar","Joshimath"),("Gopeshwar","Karnaprayag"),
 ("Joshimath","Badrinath"),("Karnaprayag","Nandprayag"),("Pipalkoti","Joshimath"),
 ("Gopeshwar","Pokhari"),("Karnaprayag","Gairsain"),("Tharali","Dewal"),
 ("Narayanbagar","Tharali"),("Joshimath","Tapovan"),("Govindghat","Badrinath"),
 ("Chamoli","Pipalkoti"),("Nandprayag","Nandanagar"),("Gopeshwar","Badrinath"),
 ("Karnaprayag","Dewal"),("Auli","Joshimath"),("Auli","Badrinath"),
 ("Gauchar","Karnaprayag"),("Gauchar","Pipalkoti"),("Gopeshwar","Gairsain"),
 ("Gopeshwar","Narayanbagar"),("Gopeshwar","Tharali"),("Pokhari","Karnaprayag"),
 ("Pokhari","Nandprayag"),("Nandanagar","Narayanbagar"),("Nandanagar","Tharali"),
 ("Nandprayag","Pipalkoti"),("Dewal","Narayanbagar"),("Gairsain","Dewal"),
]

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--output',default='work/extended-route-results.json'); args=parser.parse_args()
    client=webapp.app.test_client()
    places={alias.lower():p for p in webapp.VERIFIED_CHAMOLI_SETTLEMENTS for alias in p['keywords']}
    rows=[]
    for src,dst in PAIRS:
        a,b=places[src.lower()],places[dst.lower()]
        t=time.perf_counter(); res=client.post('/api/find-route',json={'source_lat':a['lat'],'source_lon':a['lon'],'dest_lat':b['lat'],'dest_lon':b['lon'],'lambda':.5}); elapsed=(time.perf_counter()-t)*1000
        item={'from':src,'to':dst,'status':'PASS' if res.status_code==200 else 'DATA_UNAVAILABLE','http':res.status_code,'elapsed_ms':round(elapsed,1)}
        body=res.get_json() or {}
        if res.status_code==200 and body.get('status')=='ok':
            routes=body['routes']; shortest=routes['shortest']; props=shortest['properties']; coords=shortest['geometry']['coordinates']; distance=known=weighted=0.0
            valid=True
            for lon,lat in coords: valid &= webapp.CHAMOLI_POLYGON.covers(Point(lon,lat))
            for (lon1,lat1),(lon2,lat2) in zip(coords,coords[1:]):
                u=(round(lat1,5),round(lon1,5)); v=(round(lat2,5),round(lon2,5))
                if not webapp.ROAD_GRAPH.has_edge(u,v): valid=False; continue
                edge=webapp.ROAD_GRAPH[u][v]; d=edge['distance']; distance+=d
                if edge.get('risk_score') is not None: known+=d; weighted+=d*edge['risk_score']
            if not valid or not math.isclose(distance,props['distance_m'],rel_tol=1e-6,abs_tol=.1): item['status']='FAIL'
            alt=routes.get('alternative'); ap=alt['properties'] if alt else None
            alt_valid=True
            if alt:
                alt_coords=alt['geometry']['coordinates']; alt_distance=0.0; alt_known=0.0; alt_weighted=0.0
                for lon,lat in alt_coords: alt_valid &= webapp.CHAMOLI_POLYGON.covers(Point(lon,lat))
                for (lon1,lat1),(lon2,lat2) in zip(alt_coords,alt_coords[1:]):
                    u=(round(lat1,5),round(lon1,5)); v=(round(lat2,5),round(lon2,5))
                    if not webapp.ROAD_GRAPH.has_edge(u,v): alt_valid=False; continue
                    edge=webapp.ROAD_GRAPH[u][v]; d=edge['distance']; alt_distance += d
                    if edge.get('risk_score') is not None: alt_known += d; alt_weighted += d*edge['risk_score']
                alt_valid &= math.isclose(alt_distance,ap['distance_m'],rel_tol=1e-6,abs_tol=.1)
                alt_index=round(alt_weighted/alt_known,1) if alt_known else None
                alt_coverage=round(alt_known/alt_distance*100,1) if alt_known else None
                alt_valid &= alt_index==ap.get('risk_score') and alt_coverage==ap.get('risk_coverage_pct')
                if not alt_valid: item['status']='FAIL'
            if ap and 'Lower Exposure Candidate' in ap['label']:
                assert props['risk_coverage_pct']==100 and ap['risk_coverage_pct']==100 and ap['risk_score']<props['risk_score']
            item.update(distance_km=props['distance_km'],exposure_index=props['risk_score'],coverage_pct=props['risk_coverage_pct'],alternative_km=ap and ap['distance_km'],alternative_index=ap and ap['risk_score'],alternative_label=ap and ap['label'],lower_exposure_candidate=bool(ap and 'Lower Exposure Candidate' in ap['label']),snaps_m=[body['source']['snap_distance_m'],body['destination']['snap_distance_m']],vertices=len(coords),geometry_on_graph=valid,alternative_geometry_on_graph=alt_valid if alt else None)
        else: item['detail']=body.get('message')
        rows.append(item); print(f"{item['status']} {src} -> {dst} {item.get('distance_km',item.get('detail'))}")
    result={'total':len(rows),'passed':sum(x['status']=='PASS' for x in rows),'failed':sum(x['status']=='FAIL' for x in rows),'unavailable':sum(x['status']=='DATA_UNAVAILABLE' for x in rows),'routes':rows}
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(result,indent=2),encoding='utf-8'); print(json.dumps({k:v for k,v in result.items() if k!='routes'})); return 1 if result['failed'] else 0

if __name__=='__main__': raise SystemExit(main())
