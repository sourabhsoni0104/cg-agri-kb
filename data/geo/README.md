# Geographic reference data

| File | What | Source | Licence |
|---|---|---|---|
| `cg_districts_2021.geojson` | 28 district polygons of Chhattisgarh (2021), simplified (0.003 degrees), with the project's `district_code` | geoBoundaries IND ADM2, release 9469f09, built from the Local Government Directory (lgdirectory.gov.in) via Pathways Data | Open Data Commons ODbL 1.0 (attribution, share-alike for derived databases) |
| `india_states_2011.geojson` | India state outlines for the locator inset, simplified (0.02 degrees) | geoBoundaries IND ADM1 (DataMeet India community, Election Commission of India) | CC BY 2.5 IN |
| `district_hq.csv` | Headquarters town, coordinates and revenue division of all 33 districts | This project, approximate town centres; every point checked to lie inside its district polygon (or its 2021 parent's) | project |

The five districts created in 2022 (Sakti, Sarangarh-Bilaigarh,
Khairagarh-Chhuikhadan-Gandai, Mohla-Manpur-Ambagarh Chowki,
Manendragarh-Chirmiri-Bharatpur) have no polygon in the 2021 boundary set.
Maps draw them inside their 2021 parent (`predecessor_district_code` in
`src/normalisation/districts.csv`) and show each one as a headquarters point,
so a value is never attached to a boundary it does not belong to.

The India outline extends to 37.08 N and includes the whole of Jammu and
Kashmir and Ladakh as depicted by the Government of India. These boundaries
are for illustration in an academic project and are not an authoritative
depiction; for official use, the Survey of India's published boundaries apply.

Regenerate the two GeoJSON files from the geoBoundaries release with
`python -m scripts.build_geo` (downloads about 95 MB once into `.assets/`).
