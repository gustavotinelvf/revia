# ReVia

**Intelligent Vehicle Routing and Optimization**

ReVia is a logistics planning and vehicle routing optimization
system focused on heterogeneous and finite vehicle fleets.

The project addresses the Heterogeneous Vehicle Routing Problem
(HVRP), aiming to minimize total operational costs while
considering vehicle-specific capacities, operational costs,
delivery demands, and geographical constraints.

## Main Objectives

- Model heterogeneous vehicle fleets.
- Represent delivery demands and geographical locations.
- Optimize vehicle allocation and delivery sequences.
- Minimize total estimated operational costs.
- Identify deliveries that cannot be served.
- Evaluate solutions using reproducible experiments.

## Initial Scope

- Single depot.
- Finite heterogeneous fleet.
- Configurable vehicle capacities.
- Vehicle-specific fixed and variable costs.
- Depot departure and return.
- Unserved delivery identification.
- Road-network-based distance and travel cost estimation.

## Architecture

ReVia initially follows a modular monolithic architecture,
with separation between:

- Backend
- Optimization Engine
- Frontend
- Data and Infrastructure

## Technologies

Under evaluation:

- Python
- FastAPI
- Google OR-Tools
- PostgreSQL
- React
- TypeScript
- OpenStreetMap
- OSRM / GraphHopper

## Project Status

Under active development. The project currently includes the core HVRP
domain model, the initial synthetic benchmark (`hvrp-small-v1`) and its
JSON loader, environment-based application configuration, an automated
unit test suite, and a GitHub Actions CI workflow. The HVRP solver
integration and business API functionality remain under development.

## Environment Setup and Execution

> **Note:** The instructions below describe how to configure and run the
> backend service locally in development and production modes. Production
> deployment, persistence, and routing API endpoints are not yet
> implemented.

### Prerequisites

- **Python 3.14** (`>=3.14,<3.15`, as declared in `backend/pyproject.toml`)
- **uv** (Python package and project manager)
- **Git**

### Development

1. Clone the repository and enter the `backend/` directory:

   ```bash
   git clone <repository-url>
   cd revia/backend
   ```

2. Install runtime and development dependencies (`pytest`, `ruff`):

   ```bash
   uv sync --dev
   ```

3. Create a local `.env` file from the tracked template `.env.example`:

   Linux / macOS:

   ```bash
   cp .env.example .env
   ```

   Windows (PowerShell):

   ```powershell
   Copy-Item .env.example .env
   ```

   By default, `backend/.env.example` configures `ENVIRONMENT=development`
   and `DEBUG=true`. Local `.env` files (`.env` and `.env.*`) are ignored
   by Git (`.gitignore`), while `.env.example` remains versioned as the
   reference template.

4. Start the API server with automatic reload enabled:

   ```bash
   uv run uvicorn app.main:app --reload
   ```

5. Access the running service:
   - API root: `http://127.0.0.1:8000/`
   - Health check: `http://127.0.0.1:8000/health`
   - Swagger UI (OpenAPI documentation): `http://127.0.0.1:8000/docs`

### Production

In production mode, provide configuration directly through operating
system or runtime environment variables instead of relying on a local
`.env` file (do not place a `.env` file in the `backend/` working
directory in production).

1. From `backend/`, install only runtime dependencies:

   ```bash
   uv sync --locked --no-dev
   ```

2. Define the required environment variables with `ENVIRONMENT=production`
   and `DEBUG=false`, then start Uvicorn **without** `--reload`:

   Linux / macOS (Bash):

   ```bash
   export ENVIRONMENT=production
   export DEBUG=false
   uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

   Windows (PowerShell):

   ```powershell
   $env:ENVIRONMENT="production"
   $env:DEBUG="false"
   uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

3. **Initialization safety validation:** `Settings` validates the
   combination of `ENVIRONMENT` and `DEBUG` using Pydantic during
   application initialization.
   - `ENVIRONMENT=development`: `DEBUG` may be `true` or `false`.
   - `ENVIRONMENT=production`: `DEBUG` must be `false`.
   - Starting the application with `ENVIRONMENT=production` and
     `DEBUG=true` raises a `ValidationError`
     (`DEBUG cannot be enabled when ENVIRONMENT is 'production'.`) and
     aborts initialization immediately.

### Environment Variables

All environment variables currently implemented in
`backend/app/config/settings.py`:

| Variable          | Type                                   | Default (`Settings`)                             | Allowed Values / Notes                                            | Purpose                                                               |
| ----------------- | -------------------------------------- | ------------------------------------------------ | ----------------------------------------------------------------- | --------------------------------------------------------------------- |
| `APP_NAME`        | `str`                                  | `"ReVia API"`                                    | Any string                                                        | Application title shown in FastAPI and OpenAPI/Swagger metadata       |
| `APP_DESCRIPTION` | `str`                                  | `"Intelligent Vehicle Routing and Optimization"` | Any string                                                        | Application description shown in FastAPI and OpenAPI/Swagger metadata |
| `APP_VERSION`     | `str`                                  | `"0.1.0"`                                        | Any string                                                        | Application version exposed in FastAPI and OpenAPI/Swagger metadata   |
| `ENVIRONMENT`     | `Literal["development", "production"]` | `"development"`                                  | `"development"` or `"production"` only                            | Selects the runtime environment mode; other values fail validation    |
| `DEBUG`           | `bool`                                 | `False` (`true` in `.env.example`)               | `true` / `false` (`false` required when `ENVIRONMENT=production`) | Enables or disables FastAPI debug mode                                |

Variables not declared in `Settings` are ignored (`extra="ignore"`).
OS environment variables take precedence over values in `.env`.

## Documentation

Technical documentation is maintained in LaTeX and will be
published in the `docs/` directory.

## License

To be defined.
