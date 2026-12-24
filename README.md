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

<text>Under development — requirements and mathematical modeling.</text>

## Documentation

Technical documentation is maintained in LaTeX and will be
published in the `docs/` directory.

## License

To be defined.
