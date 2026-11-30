# SafeYatra user guide

1. Open the home page and allow the OSM base tiles and project layers to load.
2. Use the layer panel to toggle the Chamoli boundary, OSM roads, road exposure, historical landslide polygons, AHP classes, RF classes and RF probability. Each susceptibility raster has its own legend and opacity control.
3. In Directions, search for a place or enter an in-boundary coordinate. Select autocomplete suggestions to set endpoints. Local project locations work without external geocoding; arbitrary locations may rely on Nominatim.
4. Choose the risk-weight setting and calculate. Compare the distance-shortest route with a graph-supported alternative. Review exposure index, mapped coverage and endpoint snap distances. Missing coverage is unknown, not zero.
5. Open Analytics for the supplied annual accident counts, road exposure class distribution, RF validation metrics and feature importance. Two documented blackspot candidates are unlocated and therefore do not appear as map markers.
6. Install on Android/Chromium from the **Install** prompt/button when offered. On iPhone/iPad Safari, use **Share → Add to Home Screen**. In Directions, choose **Use my location as start** and grant browser location permission; only a fix inside Chamoli is accepted. The location is checked when requested and held in the current page; if you calculate a route, its coordinates are sent to the route API, not added to account history.
7. Use **Save on this device** to save a destination or route comparison in the current browser's local storage. It is not synced to an account. Open Saved to review or remove device-local data. The app shell and some previously loaded public data may work offline, but new searches and route calculations need the internet; OSM tiles are not cached offline.

Interpret every mapped score as supplied susceptibility/exposure data, never as a guarantee of safety or current road conditions.
