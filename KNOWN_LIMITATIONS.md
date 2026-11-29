# Known limitations

- Nominatim returned HTTP 200 during the latest direct check with the current identifiable User-Agent; the earlier reported 403 is not reproducible now, so its historical cause cannot be established. Search remains vulnerable to third-party outages; locally listed places still work.
- The PWD-identified Kasba Ghat section is mapped as an approximate 750 m chainage corridor along OSM geometry; it is not a surveyed centerline. Routes within the disclosed 100 m alignment tolerance receive a source-backed warning.
- Sanaga Bend/Rangtoli remains documented but unmapped: the official PWD GIS record reports only the placeholder coordinate 30,79. Neither official section has site-level crash counts.
- Combined road-risk scores are absent because the 5,948 road segments contain landslide exposure only and supplied accident records lack geocoded crash points or road-linked counts. This explanation appears on the methodology page; no disabled composite layer is shown on the map.
- Annual accident figures are aggregates; they are not crash-level records, route probabilities or independently verified official counts.
- The road graph is static and undirected and has no validated one-way/access restrictions, live closures, speeds or traffic.
- Road snapping can be several hundred metres for some settlement reference points. API snap distance is returned for each route.
- Exposure is incomplete for some graph edges; unknown values remain explicit and are excluded from the measured index.
- Susceptibility is experimental, inventory-dependent and not a real-time forecast or safety guarantee.
- The account store is a local JSON file and is not suitable for multi-instance or public account service. Use a managed database and account protections before public use.
- A public deployment requires a hosting account/domain configuration and production secrets; this repository has not been deployed to a public host.
