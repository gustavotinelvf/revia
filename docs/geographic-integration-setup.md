# ReVia — Local Geographic Services Setup (Phase 1)

This guide explains how to configure the geographic providers used by ReVia's backend (`Geoapify` for forward geocoding and self-hosted `OSRM` for snapping, directed distance/duration matrices, and GeoJSON route geometries).

## 1. Environment Variables

All geographic configuration is centralized in `backend/app/config/settings.py`.
In `development`, values can be placed in an untracked `backend/.env` file (copied from `backend/.env.example`), with OS environment variables taking precedence.
In `production`, `.env` files are ignored and all variables must come from the runtime environment.

| Variable | Default | Description |
| --- | --- | --- |
| `GEOAPIFY_API_KEY` | *(unset / `None`)* | Secret API key for Geoapify Forward Geocoding (`SecretStr`, never logged or committed). |
| `GEOAPIFY_BASE_URL` | `https://api.geoapify.com` | Geoapify HTTP(S) base URL without trailing slash or query parameters. |
| `GEOAPIFY_TIMEOUT_SECONDS` | `10.0` | Request timeout in seconds `(0, 120]`. |
| `OSRM_BASE_URL` | `http://localhost:5000` | Self-hosted OSRM HTTP(S) base URL. |
| `OSRM_TIMEOUT_SECONDS` | `15.0` | Request timeout in seconds `(0, 300]`. |

### Geoapify Setup

1. Create an API key in the Geoapify dashboard.
2. Copy `backend/.env.example` to `backend/.env` (ignored by `.gitignore`).
3. Set `GEOAPIFY_API_KEY=<your-key>` locally. Never commit real keys.
4. Always build geocoding queries using only geographic fields (`build_geocoding_address`), omitting recipient names, phone numbers, emails, or delivery notes.

## 2. Self-Hosted OSRM Setup (Pinned Image)

Validated Docker image from the Jacobina POC:

```text
ghcr.io/project-osrm/osrm-backend:26.10.0-debian
```

### Preparing OSM Data and Starting OSRM

Assuming your regional `.osm.pbf` extract (for example, `bahia-latest.osm.pbf`) is stored in `./osrm-data`:

```bash
# 1. Extract road graph with the standard car profile (note: driving != heavy-truck limits)
docker run --rm -t -v "$(pwd)/osrm-data:/data" \
  ghcr.io/project-osrm/osrm-backend:26.10.0-debian \
  osrm-extract -p /opt/car.lua /data/bahia-latest.osm.pbf

# 2. Prepare Contraction Hierarchies (recommended for /table distance annotations)
docker run --rm -t -v "$(pwd)/osrm-data:/data" \
  ghcr.io/project-osrm/osrm-backend:26.10.0-debian \
  osrm-contract /data/bahia-latest.osrm

# 3. Serve OSRM locally on http://localhost:5000
docker run --rm -t -p 5000:5000 -v "$(pwd)/osrm-data:/data" \
  ghcr.io/project-osrm/osrm-backend:26.10.0-debian \
  osrm-routed --algorithm ch /data/bahia-latest.osrm
```

### Quick Smoke Checks

```bash
# Snapping (/nearest) — coordinates are ALWAYS longitude,latitude
curl "http://localhost:5000/nearest/v1/driving/-40.5117,-11.1806?number=1"

# Directed matrix (/table) — explicit distance & duration annotations, no fallback_speed
curl "http://localhost:5000/table/v1/driving/-40.5117,-11.1806;-40.5191,-11.1842?annotations=distance,duration"

# Route geometry (/route) — full GeoJSON LineString
curl "http://localhost:5000/route/v1/driving/-40.5117,-11.1806;-40.5191,-11.1842?overview=full&geometries=geojson"
```

## 3. Running Offline Tests

All Phase 1 geographic tests use mocked HTTP transports (`httpx.MockTransport`) and run without internet access or Docker:

```bash
cd backend
uv run pytest tests/unit/geographic tests/unit/infrastructure/geographic tests/unit/config/test_settings.py
uv run pytest
uv run ruff check app/geographic app/infrastructure/geographic app/config/settings.py tests/unit/geographic tests/unit/infrastructure/geographic tests/unit/config/test_settings.py
```

## 4. Known Phase 1 Operational Caveats

- OSRM's `driving` profile models passenger cars, not heavy-truck restrictions (weight, height, axle, hazmat).
- Unreachable pairs returned as `null` by OSRM `/table` are preserved as `None` in `DistanceMatrix` and rejected explicitly by `DistanceMatrix.to_travel_matrix(...)` rather than replaced with straight-line distances.
- Asynchronous batch geocoding (Geoapify Batch API) is not implemented in Phase 1.
