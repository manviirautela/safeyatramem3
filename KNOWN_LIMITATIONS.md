# Known limitations

- Nominatim returned HTTP 200 during the latest direct check with the current identifiable User-Agent; the earlier reported 403 is not reproducible now, so its historical cause cannot be established. Search remains vulnerable to third-party outages; locally listed places still work.
- The two Member 2 blackspot candidates lack coordinates and a chainage origin. They are exposed by the API as documented candidates but no point markers or route proximity warnings are fabricated.
- Annual accident figures are aggregates; they are not crash-level records, route probabilities or independently verified official counts.
- The road graph is static and undirected and has no validated one-way/access restrictions, live closures, speeds or traffic.
- Road snapping can be several hundred metres for some settlement reference points. API snap distance is returned for each route.
- Exposure is incomplete for some graph edges; unknown values remain explicit and are excluded from the measured index.
- Susceptibility is experimental, inventory-dependent and not a real-time forecast or safety guarantee.
- The account store is a local JSON file and is not suitable for multi-instance or public account service. Use a managed database and account protections before public use.
- A public deployment requires a hosting account/domain configuration and production secrets; this repository has not been deployed to a public host.
