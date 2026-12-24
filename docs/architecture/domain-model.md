# ReVia --- Consolidated Domain Model Specification

> **Target path:** `docs/architecture/domain-model.md`\
> **Project:** ReVia --- Intelligent Vehicle Routing and Optimization\
> **Naming note:** ReTour remains under evaluation. ReVia is retained in
> all documents and identifiers until a final decision is confirmed.\
> **Document status:** Consolidated MVP conceptual baseline --- pending
> alignment with the SRS and mathematical specification.\
> **Primary references:** ReVia Software Requirements Specification (SRS
> v0.1) and `docs/mathematical-model/hvrp-model.md` (v1.0).

------------------------------------------------------------------------

## 1. Purpose and scope

This document defines the conceptual domain model and architectural
boundaries for the ReVia MVP. It is the design reference to consult
before implementing domain entities, persistence schemas, solver
integrations, or API endpoints.

The MVP addresses a static, single-depot, heterogeneous vehicle routing
problem (HVRP), with one capacity dimension per planning scenario. The
model deliberately excludes multiple depots, multidimensional capacity,
time windows, driver management, fleet maintenance, and a generic
pricing/rules framework.

This document is a conceptual specification, not a claim that the
described components have already been implemented.

### 1.1 Core design principles

1.  **Separate operational data from mathematical input.** Users manage
    depots, vehicles, deliveries, and planning scenarios. The
    optimization engine receives a self-contained, immutable, normalized
    `HVRPProblem`.
2.  **Preserve execution history.** Every optimization run records an
    immutable snapshot of the effective inputs and technical execution
    metadata. Later catalog or scenario edits must not change historical
    runs.
3.  **Keep external services outside the domain.** Geocoding, postal
    lookup, road routing, HTTP clients, caches, and map geometries
    belong to infrastructure. The domain consumes provider-independent
    values such as `Location` and `TravelMatrix`.
4.  **Keep benchmarks independent of operational infrastructure.**
    Benchmark instances use static data and must not require FastAPI,
    PostgreSQL, or live geographic services.
5.  **Avoid premature generalization.** Future capabilities should not
    become MVP abstractions unless a current requirement needs them.

------------------------------------------------------------------------

## 2. Architecture and dependency boundaries

ReVia uses a **layered modular monolith**. The optimization engine is an
isolated module within the application, not a separate microservice.

``` mermaid
flowchart TB
    API["Presentation / API<br/>FastAPI routes and Pydantic DTOs"]
    APP["Application<br/>Use cases and orchestration"]
    DOMAIN["Domain<br/>Entities, value objects, invariants, pure services"]
    OPT["Optimization boundary<br/>HVRPProblem, solver port, SolverConfig"]
    ORT["OR-Tools adapter"]
    INFRA["Infrastructure<br/>Persistence and geographic adapters"]
    EVAL["Evaluation<br/>Static benchmark instances and runner"]

    API --> APP
    APP --> DOMAIN
    APP --> OPT
    APP --> INFRA
    ORT --> OPT
    INFRA --> DOMAIN
    EVAL --> DOMAIN
    EVAL --> OPT
```

The diagram expresses dependency direction at a conceptual level.
Concrete Python imports must be checked during implementation; the
diagram does not authorize infrastructure dependencies inside the
domain.

### 2.1 Responsibilities

  -----------------------------------------------------------------------
  Module / layer          Responsibilities        Must not own
  ----------------------- ----------------------- -----------------------
  **Domain**              Business entities,      HTTP, ORM, database
                          value objects,          sessions, network I/O,
                          invariants, unit        OR-Tools classes
                          normalization rules,    
                          cost calculation,       
                          solution validation     

  **Application**         Use-case orchestration, Concrete database or
                          transaction boundaries, provider
                          loading catalogs,       implementations
                          assembling scenarios,   
                          readiness checks,       
                          snapshots, invoking     
                          providers and solver    

  **Optimization**        Immutable mathematical  Catalog CRUD, HTTP,
                          input contract, solver  persistence, geocoding
                          port, technical solver  
                          configuration,          
                          translation between the 
                          contract and            
                          solver-specific         
                          structures              

  **Infrastructure**      SQLAlchemy              Decisions about
                          repositories,           business policy
                          PostgreSQL, geocoding   
                          and routing clients,    
                          caching, optional route 
                          geometry retrieval      

  **Presentation / API**  FastAPI routes,         Direct database
                          request/response DTOs,  queries, solver
                          parsing and HTTP error  internals, duplicated
                          translation             business rules

  **Evaluation**          Static benchmark        Operational database,
                          instances, benchmark    live geographic APIs,
                          execution, validation,  API endpoints
                          runtime and             
                          optimality-gap          
                          reporting               
  -----------------------------------------------------------------------

### 2.2 Domain services

The following services should remain small, deterministic, and free of
I/O:

-   **`UnitNormalizer`:** converts compatible quantities to the
    scenario's selected internal unit. It is not a general-purpose
    dimensional-analysis framework.
-   **`OperationalCostCalculator`:** recomputes route and plan costs
    from distance, vehicle cost profiles, and any applicable
    unserved-delivery penalties.
-   **`SolutionValidator`:** independently checks a solver output
    against the mathematical and domain constraints. A solver must not
    be the sole judge of its own output.

The validator should operate on the problem contract and a normalized
candidate result. It must not depend on OR-Tools.

------------------------------------------------------------------------

## 3. Conceptual domain model

The model separates global catalogs, scenario-specific participation,
immutable optimization execution records, and the mathematical solver
contract.

``` mermaid
classDiagram
    class Depot {
        <<Aggregate Root>>
        depot_id
        name
        location: Location
        status: ActiveStatus
    }
    class Vehicle {
        <<Aggregate Root>>
        vehicle_id
        label
        license_plate: optional
        capacity: Quantity
        cost_profile: VehicleCostProfile
        status: ActiveStatus
    }
    class Delivery {
        <<Aggregate Root>>
        delivery_id
        reference_code: optional
        location: Location
        demand: Quantity
        priority: optional
        status: ActiveStatus
    }
    class PlanningScenario {
        <<Aggregate Root>>
        scenario_id
        name
        region_label: optional
        depot_id
        capacity_dimension
        internal_unit
        default_penalty: optional Money
    }
    class ScenarioVehicle {
        <<Association Entity>>
        scenario_id
        vehicle_id
    }
    class ScenarioDelivery {
        <<Association Entity>>
        scenario_id
        delivery_id
        is_mandatory
        penalty_override: optional Money
    }
    class OptimizationRun {
        <<Aggregate Root>>
        run_id
        scenario_id
        executed_at
        input_snapshot
        execution_metadata
        result
    }
    class OptimizationResult {
        <<Immutable Result>>
        status
        routes
        unserved_deliveries
        metrics
        validation_report
    }
    class Route {
        <<Result Entity>>
        vehicle_id
        origin_depot_id
        destination_depot_id
        total_distance
        total_load
        cost_breakdown
    }
    class RouteStop {
        <<Value Object>>
        sequence_order
        delivery_id
        demand
        cumulative_load
        leg_distance
    }
    class HVRPProblem {
        <<Immutable Solver Contract>>
        depot
        vehicles
        deliveries
        mandatory_delivery_ids
        penalties
        travel_matrix
    }

    PlanningScenario "1" *-- "0..*" ScenarioVehicle
    ScenarioVehicle "0..*" --> "1" Vehicle
    PlanningScenario "1" *-- "0..*" ScenarioDelivery
    ScenarioDelivery "0..*" --> "1" Delivery
    PlanningScenario "0..*" --> "1" Depot
    PlanningScenario "1" --> "0..*" OptimizationRun
    OptimizationRun "1" *-- "1" OptimizationResult
    OptimizationResult "1" *-- "0..*" Route
    Route "1" *-- "1..*" RouteStop
    OptimizationRun "1" --> "1" HVRPProblem : frozen normalized input
```

### 3.1 Global catalog entities

  -----------------------------------------------------------------------
  Concept                             Responsibility and principal
                                      attributes
  ----------------------------------- -----------------------------------
  **`Depot`**                         Physical depot used as the route
                                      origin and return point.
                                      Attributes: `depot_id`, `name`,
                                      `location`, active/inactive status.

  **`Vehicle`**                       Fleet resource with its own
                                      capacity and cost profile.
                                      Attributes: `vehicle_id`, `label`,
                                      optional `license_plate`,
                                      `capacity`, `cost_profile`,
                                      active/inactive status.

  **`Delivery`**                      Registered delivery request.
                                      Attributes: `delivery_id`, optional
                                      external reference, `location`,
                                      `demand`, optional priority,
                                      active/inactive status.
  -----------------------------------------------------------------------

A catalog entity's active/inactive status describes its lifecycle in the
catalog. It does not indicate whether a vehicle or delivery participates
in a particular scenario or optimization result.

### 3.2 Scenario and association entities

**`PlanningScenario`** is the editable planning workspace. It references
exactly one depot in the MVP, a set of available vehicles, a set of
deliveries, one capacity dimension, and one internal unit for that
dimension. It may define a default penalty for optional deliveries.

**`ScenarioVehicle`** associates a vehicle with a scenario. The pair
`(scenario_id, vehicle_id)` must be unique. Only active vehicles may be
selected. Scenario-specific vehicle cost overrides are excluded from the
MVP.

**`ScenarioDelivery`** associates a delivery with a scenario. The pair
`(scenario_id, delivery_id)` must be unique. It contains:

-   `is_mandatory`: whether the delivery must be served in this
    scenario;
-   `penalty_override`: optional penalty for leaving this delivery
    unserved.

The same delivery may be mandatory in one scenario and optional in
another. Whether a delivery was served is a property of an optimization
result, not a mutable status on the global `Delivery`.

### 3.3 Optimization execution and result

**`OptimizationRun`** is the historical record of one execution. It
references the scenario and owns:

-   an immutable `RunInputSnapshot`;
-   execution metadata, including solver name/version, effective
    technical configuration, start/end timestamps, and elapsed time;
-   one immutable `OptimizationResult`, including unsuccessful outcomes
    where applicable.

The snapshot must preserve the effective depot, selected vehicles and
their capacities/cost profiles, selected deliveries and demands,
mandatory flags, resolved penalties, normalized mathematical input, and
travel-matrix provenance or content hash. It must not rely on reading
current catalog records to reconstruct a historical run.

**`OptimizationResult`** is an immutable result object, not a separate
catalog aggregate. It contains a result status, routes, unserved
deliveries, metrics, and a validation report where a candidate solution
exists.

**`Route`** represents one vehicle's closed route for a result. A route
starts and ends at the scenario's depot and contains one or more
delivery stops. At most one route may be produced per vehicle in the
MVP.

**`RouteStop`** records the ordered delivery visit. Its cumulative
physical load is recalculated from the actual visit sequence. It must
never be copied from the MTZ auxiliary variable `L_ik`, which is a
mathematical potential and not necessarily the physical cumulative load.

**`UnservedDelivery`** records a delivery omitted from a feasible
result, including its demand and applied penalty. It may include
structured, verifiable diagnostic codes. Speculative causal explanations
are not represented as established facts.

### 3.4 Mathematical optimization contract

**`HVRPProblem`** is an immutable, self-contained mathematical input
contract. It contains normalized vehicle capacities and costs, delivery
demands, the depot, the mandatory-delivery set, applicable
optional-delivery penalties, and a complete directed `TravelMatrix`.

The solver must not receive editable ORM entities, HTTP DTOs, address
strings, or provider-specific objects.

**`SolverConfig`** contains technical execution settings such as time
limit and random seed. It belongs to the optimization boundary, not the
core business domain. The effective configuration and solver version are
recorded as execution metadata in `OptimizationRun` for reproducibility.

**`HVRPSolver`** is a solver port with a conceptual operation equivalent
to:

`solve(problem: HVRPProblem, config: SolverConfig) -> SolverOutput`

The concrete OR-Tools adapter is the only module that should import
OR-Tools.

------------------------------------------------------------------------

## 4. Value objects and domain concepts

  -----------------------------------------------------------------------------
  Value object / concept     Principal data          Invariants and purpose
  -------------------------- ----------------------- --------------------------
  **`Location`**             Optional `Address`,     At least an address or
                             optional `Coordinates`, coordinates must be
                             geocoding state         supplied at registration.
                                                     Coordinates are required
                                                     before matrix
                                                     generation/optimization.

  **`Address`**              Structured postal       Human-readable location
                             fields and/or formatted data; may be sent to a
                             address                 geocoding provider.

  **`Coordinates`**          Latitude, longitude     Latitude in `[-90, 90]`;
                                                     longitude in
                                                     `[-180, 180]`.

  **`CapacityDimension`**    `MASS`, `VOLUME`,       Exactly one capacity
                             `UNIT_COUNT`            dimension per scenario in
                                                     the MVP.

  **`UnitOfMeasure`**        Supported unit          Must be compatible with
                             identifier              the scenario's capacity
                                                     dimension. Supported units
                                                     must be explicitly
                                                     enumerated.

  **`Quantity`**             Positive numeric value, Used for vehicle capacity
                             unit, dimension         and delivery demand.
                                                     Values must be strictly
                                                     positive and
                                                     dimension-compatible.

  **`Money`**                Exact decimal amount    Non-negative for costs and
                             and currency            penalties. Currency must
                                                     be consistent within a
                                                     scenario/run.

  **`VehicleCostProfile`**   Fixed cost, variable    Represents
                             cost per distance,      vehicle-specific fixed and
                             distance unit           per-distance costs. Both
                                                     costs are non-negative.

  **`TravelMatrix`**         Ordered location        Immutable and complete for
                             identifiers, directed   all distinct directed
                             distances, optional     pairs required by the
                             directed durations,     problem. Distances are
                             units, provenance       non-negative and finite.
                                                     Asymmetry is preserved.

  **`OptimizationStatus`**   `OPTIMAL`, `FEASIBLE`,  Describes the
                             `INFEASIBLE`,           solver/result outcome;
                             `NO_SOLUTION`, `FAILED` meanings are defined in
                                                     Section 5.

  **`CostBreakdown`**        Fixed, variable,        Decomposition of the
                             penalty, total cost     mathematical objective.

  **`PlanMetrics`**          Total distance, cost    Derived metrics for
                             breakdown, vehicles     display and plan
                             used/available,         comparison. Definitions
                             served/unserved counts  and denominators must be
                             and demand, utilization explicit.
                             metrics                 

  **`ValidationReport`**     Validity flag and       Output of independent
                             structured violations   validation. Prefer stable
                                                     violation codes with
                                                     contextual data over
                                                     free-form strings alone.

  **`RunInputSnapshot`**     Frozen effective inputs Supports auditability and
                             and normalized problem  reproducibility.
  -----------------------------------------------------------------------------

### 4.1 Quantity and unit policy

A scenario selects one capacity dimension and one internal unit. All
vehicle capacities and delivery demands in that scenario must use
compatible dimensions and be normalized before the solver is called.

The MVP does not require arbitrary dimensional algebra. It requires only
explicit, tested conversions for the supported units. Conversion
precision and rounding rules must be documented for each supported unit.

### 4.2 Monetary precision and solver numeric representation

Domain-level money should use exact decimal representation (for example,
Python `Decimal`) rather than binary floating-point arithmetic.

The OR-Tools adapter may require integer-valued objective coefficients
and dimension values. Therefore, the adapter must use an explicit
scaling policy for distances, demands, and costs. The policy must
define:

-   the scale factor and supported precision for each quantity;
-   rounding behavior;
-   overflow bounds for integer coefficients and accumulated objective
    values;
-   how the reported objective is independently recomputed from original
    domain values.

This scaling policy is a technical decision to document and test before
solver integration. The solver's integer objective must not silently
become the authoritative financial total.

### 4.3 Travel matrix and geographic services

The domain consumes a provider-independent `TravelMatrix`. It stores
directed road-network distances and may store travel durations.
Distance, time, and monetary cost remain separate concepts.

Infrastructure responsibilities:

-   **Geocoding:** address to coordinates.
-   **Postal assistance:** address/CEP lookup where useful; it is not a
    road-routing engine.
-   **Routing matrix:** road-network distances and optionally durations
    between locations.
-   **Route geometry:** detailed polylines/GeoJSON for map display,
    fetched only for selected route legs when needed.

OpenStreetMap is a geographic data source. Nominatim is a geocoding
service. OSRM and GraphHopper are routing options. Provider selection,
hosting, rate limits, terms of use, caching, and operational costs
remain open for a later integration decision.

------------------------------------------------------------------------

## 5. Status semantics

The lifecycle of an execution and the outcome of its optimization must
not be conflated.

### 5.1 Run lifecycle

The application may track execution lifecycle states such as:

-   `PENDING`: accepted but not started;
-   `RUNNING`: currently executing;
-   `COMPLETED`: execution ended and an optimization outcome was
    recorded;
-   `FAILED`: execution could not complete because of an unexpected
    technical failure.

These are application/execution lifecycle states, not mathematical
feasibility statuses.

### 5.2 Optimization outcome

`OptimizationStatus` describes the solver's outcome:

  -----------------------------------------------------------------------
  Status                              Meaning
  ----------------------------------- -----------------------------------
  `OPTIMAL`                           A feasible solution was found and
                                      optimality was proven by the
                                      selected method.

  `FEASIBLE`                          A feasible candidate solution was
                                      found, but optimality was not
                                      proven.

  `INFEASIBLE`                        The method established that no
                                      solution satisfies the modeled
                                      constraints.

  `NO_SOLUTION`                       No feasible candidate was returned
                                      before termination; infeasibility
                                      was not proven.

  `FAILED`                            The solver adapter or execution
                                      failed unexpectedly and did not
                                      produce a trustworthy optimization
                                      outcome.
  -----------------------------------------------------------------------

A time limit with no incumbent is `NO_SOLUTION`, not automatically
`INFEASIBLE`. A time limit with a valid incumbent is normally
`FEASIBLE`, unless optimality has been proven.

The application should retain the solver's native termination reason as
diagnostic metadata, mapped carefully to these domain-facing statuses.

------------------------------------------------------------------------

## 6. Relationships and lifecycle rules

  -------------------------------------------------------------------------------
  Relationship            Cardinality             Rule
  ----------------------- ----------------------- -------------------------------
  `PlanningScenario` →    Many scenarios to one   Exactly one depot per scenario
  `Depot`                 depot                   in the MVP.

  `PlanningScenario` →    One scenario to zero or Unique
  `ScenarioVehicle` →     more associations; each `(scenario_id, vehicle_id)`;
  `Vehicle`               association to one      only active vehicles can be
                          vehicle                 selected.

  `PlanningScenario` →    One scenario to zero or Unique
  `ScenarioDelivery` →    more associations; each `(scenario_id, delivery_id)`;
  `Delivery`              association to one      per-scenario mandatory flag and
                          delivery                penalty override.

  `PlanningScenario` →    One to many             A scenario may be executed
  `OptimizationRun`                               repeatedly.

  `OptimizationRun` →     One to one              Immutable and owned by the run.
  `RunInputSnapshot`                              

  `OptimizationRun` →     One to one after an     Result is immutable. Technical
  `OptimizationResult`    outcome is recorded     failure may leave a run with
                                                  failure metadata and no valid
                                                  candidate routes.

  `OptimizationResult` →  Zero to at most the     At most one route per vehicle.
  `Route`                 number of available     
                          vehicles                

  `Route` → `RouteStop`   One to one or more      Every mobilized route serves at
                                                  least one delivery. Stops are
                                                  ordered.

  `OptimizationResult` →  Zero to the number of   For a feasible result, served
  `UnservedDelivery`      scenario deliveries     and unserved deliveries form a
                                                  disjoint partition of the
                                                  scenario's delivery set.
  -------------------------------------------------------------------------------

Physical deletion of catalog entities should be restricted when
referenced by scenarios or historical runs. Deactivation is preferred.
Historical snapshots must remain readable even if the live catalog
entity is later deactivated.

------------------------------------------------------------------------

## 7. Domain invariants and validation gates

Validation occurs at different stages. Registration should not require
every field needed for optimization, but the solver must receive a
complete valid mathematical problem.

### 7.1 Gate 1 --- Catalog registration

1.  Identifiers are unique within their respective catalogs.
2.  Vehicle capacity is strictly positive.
3.  Delivery demand is strictly positive, consistent with the current
    load-based MTZ formulation.
4.  Fixed and variable vehicle costs are non-negative.
5.  A depot/delivery location contains at least an address or valid
    coordinates.
6.  Configured penalties are non-negative and use the scenario currency.
7.  Referenced catalog records should be deactivated rather than
    physically deleted.
8.  A `Quantity` has a supported unit and a dimension consistent with
    its declared value.

An address-only location is valid at registration and may remain pending
geocoding.

### 7.2 Gate 2 --- Optimization readiness

Before creating the `HVRPProblem`:

1.  The scenario references exactly one valid depot.
2.  The scenario has at least one delivery.
3.  All selected vehicles and deliveries are active at snapshot time.
4.  If mandatory deliveries exist but no vehicles are available,
    readiness validation should report the obvious infeasibility
    condition before invoking the solver.
5.  All vehicle capacities and delivery demands match the scenario's
    capacity dimension.
6.  All quantities are normalized to the scenario's internal unit.
7.  The depot and every delivery have valid coordinates.
8.  The directed travel matrix contains a finite, non-negative distance
    for every required distinct ordered pair.
9.  Every optional delivery has an explicitly resolved non-negative
    penalty. Resolution order is:
    -   `ScenarioDelivery.penalty_override`, if present;
    -   otherwise `PlanningScenario.default_penalty`;
    -   otherwise readiness validation fails.
10. Mandatory deliveries do not require a penalty.

No automatic penalty formula is defined in the MVP.

### 7.3 Gate 3 --- Independent solution validation

For `OPTIMAL` or `FEASIBLE` results, `SolutionValidator` checks:

1.  **Delivery partition:** each scenario delivery occurs exactly once
    either in one route stop or in the unserved-delivery collection,
    never both.
2.  **Mandatory fulfillment:** no mandatory delivery is unserved.
3.  **Fleet boundary:** every route uses a vehicle selected in the
    scenario.
4.  **Single route per vehicle:** no vehicle appears in more than one
    route.
5.  **Closed route:** each route starts and ends at the scenario depot
    and has at least one delivery stop.
6.  **Capacity:** the sum of demands on a route does not exceed the
    assigned vehicle's capacity.
7.  **Cumulative load:** each stop's physical cumulative load equals the
    sum of demands from the first stop through that stop.
8.  **Directed distance:** each leg is evaluated using the correct
    origin-to-destination matrix entry.
9.  **Cost consistency:** fixed cost is charged once per used vehicle;
    variable cost is recomputed from the route's distance and vehicle
    rate; penalties are applied only to unserved optional deliveries.
10. **Metrics consistency:** aggregate metrics agree with the validated
    routes and unserved-delivery records.

A result with `INFEASIBLE` or `NO_SOLUTION` must not be represented as a
valid feasible route plan. `NO_SOLUTION` must not be described as proof
of infeasibility.

### 7.4 Diagnostics discipline

Diagnostics should distinguish:

-   **Solver outcomes:** status, objective where available, bound/gap if
    provided, termination reason.
-   **Deterministic checks:** directly provable facts, such as a
    delivery demand exceeding every available vehicle capacity or total
    mandatory demand exceeding aggregate fleet capacity.
-   **Unverified hypotheses:** not presented as causal explanations. If
    future diagnostic analysis generates hypotheses, they must be
    explicitly labeled and kept separate from proven facts.

The MVP should prefer stable diagnostic codes and contextual values over
a large generic diagnostic framework.

------------------------------------------------------------------------

## 8. Optimization execution flow

``` mermaid
sequenceDiagram
    actor User
    participant API as FastAPI
    participant App as Application Use Case
    participant Repo as Repository Ports
    participant Geo as Geographic Provider Ports
    participant Domain as Domain Services
    participant Solver as HVRPSolver
    participant DB as Infrastructure Persistence

    User->>API: Request optimization run
    API->>App: ExecuteOptimizationCommand
    App->>Repo: Load scenario and referenced catalog data
    App->>App: Validate optimization readiness
    opt Coordinates are missing and geocoding is requested
        App->>Geo: Geocode address
        Geo-->>App: Coordinates
        App->>Repo: Persist resolved location data
    end
    App->>Geo: Request directed travel matrix
    Geo-->>App: TravelMatrix
    App->>Domain: Normalize quantities and resolve effective penalties
    Domain-->>App: Normalized values
    App->>App: Create immutable HVRPProblem and RunInputSnapshot
    App->>Solver: solve(problem, config)
    Solver-->>App: SolverOutput and execution metadata
    opt Candidate solution exists
        App->>Domain: Build result, recompute loads and costs
        App->>Domain: Validate candidate solution
        Domain-->>App: ValidationReport
    end
    App->>DB: Persist run, snapshot, outcome and metadata
    DB-->>App: Persisted run identifier
    App-->>API: Run response
    API-->>User: Result or execution outcome
```

### 8.1 Important flow rules

-   The solver receives only the normalized mathematical contract.
-   The application coordinates geocoding and matrix acquisition; the
    domain does not make network calls.
-   The travel provider returns distance/time data, not monetary costs.
-   The cost calculator recomputes costs from domain values.
-   Detailed route geometry is optional presentation data and may be
    fetched on demand for selected route legs.
-   Benchmarks bypass the API, database, and live geographic providers
    by supplying a static `HVRPProblem`.

------------------------------------------------------------------------

## 9. Traceability and cross-document alignment

The following mappings are conceptual and must be checked against the
exact identifiers and wording in the current SRS before being treated as
a formal traceability baseline.

  -----------------------------------------------------------------------
  Requirement / model concern         Main domain concepts
  ----------------------------------- -----------------------------------
  Vehicle catalog, identity,          `Vehicle`, `VehicleCostProfile`,
  lifecycle                           `RunInputSnapshot`

  Vehicle capacity and units          `Quantity`, `CapacityDimension`,
                                      `UnitNormalizer`

  Depot catalog and route             `Depot`, `PlanningScenario`,
  origin/return                       `Route`

  Delivery catalog, demand and        `Delivery`, `Location`, `Quantity`
  location                            

  Delivery priority                   `Delivery.priority` (stored only;
                                      no MVP optimization effect)

  Scenario and selected fleet         `PlanningScenario`,
                                      `ScenarioVehicle`

  Scenario delivery set and mandatory `PlanningScenario`,
  status                              `ScenarioDelivery`

  HVRP assignment, capacity and route `HVRPProblem`, `HVRPSolver`,
  constraints                         `Route`, `RouteStop`,
                                      `SolutionValidator`

  Fixed, variable and penalty         `VehicleCostProfile`, scenario
  objective terms                     penalty configuration,
                                      `CostBreakdown`

  Unserved delivery reporting         `UnservedDelivery`,
                                      `OptimizationResult`

  Execution history and comparison    `OptimizationRun`,
                                      `RunInputSnapshot`, `PlanMetrics`

  Map visualization                   Geographic infrastructure adapters
                                      and route geometry retrieval

  Solver/provider independence        Optimization contract and ports

  Reproducibility and runtime         Run snapshot and execution metadata
  reporting                           

  Automated benchmark evaluation      `BenchmarkInstance`,
                                      `BenchmarkRunner`,
                                      `SolutionValidator`
  -----------------------------------------------------------------------

### 9.1 Explicit cross-document tensions

  ----------------------------------------------------------------------------------
  Topic                   Current understanding             Required follow-up
  ----------------------- --------------------------------- ------------------------
  Penalty ownership       Per-delivery override belongs to  Confirm this precedence
                          `ScenarioDelivery`; scenario      in the SRS and
                          default belongs to                mathematical
                          `PlanningScenario`. No run-level  specification.
                          penalty override is part of the   
                          current baseline.                 

  Mandatory/optional      `ScenarioDelivery.is_mandatory`   Ensure the mathematical
  semantics               determines membership in the      model and SRS use the
                          mandatory set.                    same rule.

  Unserved deliveries     The model may allow optional      Align SRS wording if it
                          deliveries to be omitted with an  currently describes
                          explicit penalty.                 omissions only as
                                                            resource/constraint
                                                            failures.

  Priority                Priority may be stored, but it    Clarify the
                          has no mathematical effect in the requirement's MVP
                          MVP.                              acceptance criterion and
                                                            defer optimization
                                                            semantics.

  Directed distances      `TravelMatrix` is directed and    Close the corresponding
                          may be asymmetric.                SRS open item in a later
                                                            SRS revision.

  Address-only            Allowed at registration;          Ensure registration and
  registration            coordinates are required before   optimization-readiness
                          routing/optimization.             requirements state these
                                                            separate gates.
  ----------------------------------------------------------------------------------

### 9.2 Decisions intentionally left open

1.  **Priority semantics:** scale and future mathematical effect.
2.  **Tie-breaking:** whether to prefer shorter distance or a
    deterministic canonical route when multiple solutions have the same
    objective. Do not write strict route-equality tests until this is
    decided.
3.  **Geocoding trigger:** user action, asynchronous registration
    workflow, or on-demand at optimization time.
4.  **Geographic provider:** OSRM versus GraphHopper, plus geocoding and
    postal-assistance providers.
5.  **Numeric scaling for OR-Tools:** scale factors, rounding, and
    overflow policy.
6.  **Project name:** ReVia versus ReTour, before public package/API
    naming is finalized.
7.  **Exact solver strategy:** whether a separate exact method is
    required for proving benchmark optima, rather than relying on the
    initial OR-Tools RoutingModel adapter.

No implementation should silently invent decisions for these items.

------------------------------------------------------------------------

## 10. Suggested Python module organization

The following is a target organization, not an instruction to create
every file immediately. It should be introduced incrementally and
adjusted only when actual responsibilities require it.

``` text
backend/
├── app/
│   ├── main.py
│   ├── domain/
│   │   ├── entities/
│   │   │   ├── depot.py
│   │   │   ├── vehicle.py
│   │   │   ├── delivery.py
│   │   │   ├── scenario.py
│   │   │   └── optimization_run.py
│   │   ├── value_objects/
│   │   │   ├── location.py
│   │   │   ├── quantity.py
│   │   │   ├── money.py
│   │   │   ├── travel_matrix.py
│   │   │   └── result.py
│   │   ├── services/
│   │   │   ├── unit_normalizer.py
│   │   │   ├── cost_calculator.py
│   │   │   └── solution_validator.py
│   │   └── exceptions.py
│   ├── optimization/
│   │   ├── contracts.py
│   │   ├── ports.py
│   │   └── adapters/
│   │       └── ortools_solver.py
│   ├── application/
│   │   ├── ports/
│   │   │   ├── repositories.py
│   │   │   └── geographic.py
│   │   └── use_cases/
│   │       ├── manage_catalog.py
│   │       ├── manage_scenario.py
│   │       ├── run_optimization.py
│   │       └── compare_runs.py
│   ├── infrastructure/
│   │   ├── persistence/
│   │   └── geographic/
│   │       ├── static_matrix.py
│   │       ├── geocoding/
│   │       └── routing/
│   └── api/
│       ├── dependencies.py
│       ├── schemas/
│       └── routes/
├── evaluation/
│   ├── models.py
│   ├── runner.py
│   └── instances/
│       └── reference_5_deliveries.py
└── tests/
    ├── unit/
    │   ├── domain/
    │   └── optimization/
    ├── benchmarks/
    └── integration/
```

Dependency rules:

-   `app/domain` imports only the Python standard library.
-   `app/optimization/contracts.py` and `ports.py` do not import
    OR-Tools.
-   Only the concrete OR-Tools adapter imports OR-Tools.
-   `evaluation/` may use domain and optimization contracts/adapters,
    but must not depend on API or operational persistence.
-   Application use cases depend on ports, not concrete infrastructure
    implementations.

------------------------------------------------------------------------

## 11. Incremental implementation roadmap

This roadmap is a proposed dependency order. It does not mean
implementation should begin before the conceptual model and
cross-document decisions are reviewed.

  --------------------------------------------------------------------------
                          Step Milestone             Main outcome
  ---------------------------- --------------------- -----------------------
                         **1** Core value objects    Implement and test
                               and domain exceptions `Quantity`, units,
                                                     `Money`, cost profile,
                                                     location, coordinates,
                                                     and directed
                                                     `TravelMatrix`.

                         **2** Catalog entities and  Implement depot,
                               scenario associations vehicle, delivery,
                                                     scenario, and scenario
                                                     association invariants.

                         **3** Result model and pure Implement route/result
                               domain services       structures, unit
                                                     normalization, cost
                                                     calculation, and
                                                     independent solution
                                                     validation.

                         **4** Solver contract and   Define `HVRPProblem`,
                               benchmark             `SolverConfig`, solver
                               specification         output contract, and
                                                     the static reference
                                                     benchmark.

                         **5** Solver adapter        Implement an initial
                                                     OR-Tools adapter;
                                                     document which outcomes
                                                     prove optimality and
                                                     which are only
                                                     feasible.

                         **6** In-memory application Orchestrate scenario
                               use cases             loading, readiness
                                                     validation, matrix
                                                     injection, solving,
                                                     result validation, and
                                                     run recording without
                                                     database or HTTP.

                         **7** Persistence           Add
                                                     PostgreSQL/SQLAlchemy
                                                     mappings and
                                                     migrations; verify
                                                     historical snapshot
                                                     immutability.

                         **8** API                   Expose use cases
                                                     through FastAPI and
                                                     Pydantic DTOs.

                         **9** Geographic            Add selected geocoding
                               integrations          and road-routing
                                                     providers behind ports,
                                                     with caching and
                                                     provider-specific
                                                     tests.
  --------------------------------------------------------------------------

The initial domain implementation should remain small. Do not create
placeholder modules for every future capability merely to match this
tree.

------------------------------------------------------------------------

## 12. Benchmark reference and solver verification policy

The current synthetic reference instance contains one depot, two
heterogeneous vehicles, five deliveries, and a directed distance matrix.
Its documented reference solution is:

  Vehicle     Route                          Load    Distance             Cost
  ----------- ---------------------- ------------ ----------- ----------------
  V1          D → C3 → C4 → C5 → D         340 kg       21 km       R\$ 142.00
  V2          D → C1 → C2 → D              300 kg       13 km        R\$ 79.50
  **Total**                            **640 kg**   **34 km**   **R\$ 221.50**

There are multiple route representations with the same optimal objective
because the V2 route can be reversed without changing its distance.
Regression tests should compare objective values and feasibility, not
demand one exact route ordering, until a tie-breaking policy is defined.

The benchmark matrix is synthetic. It is directed and includes a
triangle-inequality violation; it is suitable as a controlled
mathematical test instance but must not be described as a realistic
shortest-road-path matrix.

The benchmark's optimal objective is a reference value to be checked by
an independent exact verification procedure. The initial OR-Tools
RoutingModel adapter must not be assumed to prove global optimality
merely because it returns the reference objective. Record separately:

-   objective value of the returned candidate;
-   whether the candidate passes `SolutionValidator`;
-   solver termination status;
-   best bound or optimality gap, if the chosen method exposes them;
-   runtime and solver configuration.

Penalty sensitivity cases should be maintained as separate benchmark
scenarios. They must not be mixed into the mandatory-delivery baseline.

------------------------------------------------------------------------

*End of Consolidated Domain Model Specification.*
