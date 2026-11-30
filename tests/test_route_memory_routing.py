import unittest

import networkx as nx

import app as webapp


class RouteMemoryTests(unittest.TestCase):
    def setUp(self):
        self.client = webapp.app.test_client()

    def route(self, source, destination, risk_weight=0.5):
        response = self.client.post("/api/find-route", json={
            "source_lat": source[0], "source_lon": source[1],
            "dest_lat": destination[0], "dest_lon": destination[1],
            "lambda": risk_weight,
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["status"], "ok")
        return response.get_json()

    def test_required_chamoli_route_pairs_follow_graph_edges(self):
        places = {
            "Gopeshwar": (30.4182, 79.3321), "Auli": (30.5378, 79.5657),
            "Pokhari": (30.3826, 79.2126), "Karnaprayag": (30.2618, 79.2182),
            "Joshimath": (30.5556, 79.5613), "Chamoli": (30.4036, 79.3306),
            "Gairsain": (30.0546, 79.2900), "Nandprayag": (30.3279, 79.3214),
            "Nandanagar": (30.25848, 79.44812),
        }
        pairs = [
            ("Gopeshwar", "Auli"), ("Pokhari", "Karnaprayag"),
            ("Joshimath", "Chamoli"), ("Karnaprayag", "Gairsain"),
            ("Chamoli", "Gopeshwar"), ("Nandprayag", "Nandanagar"),
        ]
        for source_name, destination_name in pairs:
            with self.subTest(source=source_name, destination=destination_name):
                result = self.route(places[source_name], places[destination_name])
                shortest = result["routes"]["shortest"]
                coords = shortest["geometry"]["coordinates"]
                self.assertGreaterEqual(len(coords), 2)
                for first, second in zip(coords, coords[1:]):
                    u = (round(first[1], 5), round(first[0], 5))
                    v = (round(second[1], 5), round(second[0], 5))
                    self.assertTrue(webapp.ROAD_GRAPH.has_edge(u, v), (source_name, destination_name, u, v))
                alternative = result["routes"].get("alternative")
                if alternative:
                    self.assertNotEqual(alternative["geometry"], shortest["geometry"])

    def test_route_searches_do_not_mutate_shared_graph_weights(self):
        graph = webapp.ROAD_GRAPH
        snapshot = [(id(data), data.copy()) for _, _, data in graph.edges(data=True)]
        self.route((30.3826, 79.2126), (30.2618, 79.2182), 0.0)
        self.route((30.3826, 79.2126), (30.2618, 79.2182), 1.5)
        self.assertEqual(len(snapshot), graph.number_of_edges())
        for (u, v, data), (expected_id, expected) in zip(graph.edges(data=True), snapshot):
            self.assertEqual(id(data), expected_id)
            self.assertEqual(data, expected)
            self.assertNotIn("risk_cost", data)
            self.assertNotIn("weight", data)

    def test_request_weight_callable_is_pure_and_unknown_edges_remain_distance_only(self):
        graph = nx.Graph()
        graph.add_edge("a", "b", distance=1000.0, risk_score=50.0)
        graph.add_edge("b", "c", distance=800.0, risk_score=None)
        risk_weight = webapp._route_weight(0.5)
        self.assertEqual(risk_weight("a", "b", graph["a"]["b"]), 1750.0)
        self.assertEqual(risk_weight("b", "c", graph["b"]["c"]), 800.0)
        penalized = webapp._route_weight(0.5, webapp._path_edge_set(["a", "b"]), penalty=3.0)
        self.assertEqual(penalized("a", "b", graph["a"]["b"]), 5250.0)
        self.assertEqual(graph["a"]["b"]["distance"], 1000.0)

    def test_concurrent_route_request_is_rejected_with_retryable_status(self):
        self.assertTrue(webapp.ROUTE_REQUEST_GATE.acquire(blocking=False))
        try:
            response = self.client.post("/api/find-route", json={
                "source_lat": 30.4182, "source_lon": 79.3321,
                "dest_lat": 30.5378, "dest_lon": 79.5657,
            })
        finally:
            webapp.ROUTE_REQUEST_GATE.release()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["code"], "route_engine_busy")
        self.assertEqual(response.headers.get("Retry-After"), "2")

    def test_road_endpoints_keep_all_data_without_retaining_duplicate_feature_cache(self):
        roads = self.client.get("/api/roads")
        exposure = self.client.get("/api/road-exposure")
        analytics = self.client.get("/api/analytics")
        self.assertEqual(roads.status_code, 200)
        self.assertGreater(len(roads.get_json()["features"]), 1000)
        self.assertEqual(exposure.status_code, 200)
        self.assertEqual(len(exposure.get_json()["features"]), 5948)
        self.assertEqual(analytics.status_code, 200)
        self.assertEqual(analytics.get_json()["exposure_segments"], 5948)
        self.assertFalse(hasattr(webapp, "DISTRICT_ROADS_DATA"))
        self.assertFalse(hasattr(webapp, "DISTRICT_EXPOSURE_DATA"))


if __name__ == "__main__":
    unittest.main()
