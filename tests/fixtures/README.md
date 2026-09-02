# Test fixture: `carto-mini`

A 660 m square cut from the example city's Carto export (the
`carto-example-data.zip` on the Releases page), used by the end-to-end
tests. It has the layout of a real export:

```
carto-mini/
├── GeoJSON/   Zoning_Boundary, Building_Boundary, Network_Centerline,
│              Route_Centerline, POI_Location  (EPSG:4326, properties trimmed)
└── GeoTIFF/   Elevation.tif (3.5 m), Depth.tif (7 m)  (EPSG:32631 windows)
```

Only the properties the renderer reads are kept, coordinates are rounded
to 6 decimals and lines are clipped to the box, which brings the whole
thing to about 650 KB. Regenerate it with:

```bash
python scripts/make_fixture.py --data Carto --out tests/fixtures/carto-mini
```

The data is licensed under CC BY 4.0, see `LICENSE-ASSETS`.
