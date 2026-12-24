# ReVia - Small Synthetic HVRP Benchmark (`hvrp-small-v1`)

> **Benchmark ID:** `hvrp-small-v1`
> **Dataset file:** `data/synthetic/hvrp-small-v1.json`
> **Problem class:** Static, single-depot Heterogeneous Vehicle Routing Problem (HVRP), all deliveries mandatory
> **References:** `docs/mathematical-model/hvrp-model.md`, `docs/architecture/domain-model.md`

---

## 1. Purpose of the Benchmark

`hvrp-small-v1` is a small, deterministic, synthetic benchmark designed to validate the correctness, feasibility enforcement, and cost accounting of ReVia's optimization boundary (`HVRPProblem`, `HVRPSolver`), independent `SolutionValidator`, and `OperationalCostCalculator`.

Because this benchmark lives in the isolated evaluation module and uses a static `TravelMatrix`, it executes without FastAPI, PostgreSQL, geocoding, or live road-routing services. It serves as a controlled verification baseline before testing larger instances or real road networks.

---

## 2. Instance Definition

- **Depot (`0`):** Single depot `D`, serving as both origin and return point for every route.
- **Fleet (`K`):** Finite heterogeneous fleet of 2 vehicles (`V1`, `V2`) with distinct capacities, fixed costs, and per-kilometer variable costs.
- **Deliveries (`N`):** 5 indivisible deliveries (`C1` to `C5`), all strictly mandatory (`M = N`).
- **Capacity dimension:** One-dimensional mass (`MASS`), expressed in kilograms (`kg`).
- **Distance metric:** Directed synthetic distance matrix in kilometers (`km`), preserving directional asymmetry (`d(i, j) != d(j, i)`).
- **Currency:** Brazilian Reais (`BRL`, denoted `R$`), represented as exact decimal values in domain and dataset specifications.

---

## 3. Vehicles and Deliveries

### Vehicles

| Vehicle             | Capacity (kg) | Fixed Cost (BRL) | Variable Cost (BRL/km) |
| ------------------- | ------------: | ---------------: | ---------------------: |
| `V1`                |           500 |           100.00 |                   2.00 |
| `V2`                |           300 |            60.00 |                   1.50 |
| **Total Available** |       **800** |                - |                      - |

### Deliveries

| Delivery         | Demand (kg) | Mandatory |
| ---------------- | ----------: | --------- |
| `C1`             |         120 | Yes       |
| `C2`             |         180 | Yes       |
| `C3`             |         100 | Yes       |
| `C4`             |         150 | Yes       |
| `C5`             |          90 | Yes       |
| **Total Demand** |     **640** | **5 / 5** |

Because total demand (`640 kg`) exceeds the largest individual vehicle capacity (`500 kg`) while remaining within total fleet capacity (`800 kg`), any feasible solution must mobilize **both** `V1` and `V2`.

---

## 4. Directed Distance Matrix

Rows represent origins (`i`) and columns represent destinations (`j`). All values are in kilometers (`km`).

| From / To | `D` | `C1` | `C2` | `C3` | `C4` | `C5` |
| --------- | --: | ---: | ---: | ---: | ---: | ---: |
| **`D`**   |   0 |    4 |    6 |    9 |    8 |    5 |
| **`C1`**  |   4 |    0 |    3 |    7 |    9 |    8 |
| **`C2`**  |   6 |    3 |    0 |    4 |    8 |    9 |
| **`C3`**  |   9 |    7 |    4 |    0 |    3 |    7 |
| **`C4`**  |   8 |    9 |    8 |    5 |    0 |    4 |
| **`C5`**  |   5 |    8 |    9 |    7 |    4 |    0 |

- **Intentional asymmetry:** `d(C3, C4) = 3 km`, whereas `d(C4, C3) = 5 km`. All other location pairs are symmetric.

---

## 5. Mathematical Objective and Its Terms

In this mandatory-delivery benchmark (`M = N`, so every delivery must be served and no optional-delivery penalty term is active), the HVRP objective minimizes total estimated operational cost:

$$\min \; Z = \sum_{k \in K} \sum_{(i, j) \in A} c_k \, d_{ij} \, x_{ijk} + \sum_{k \in K} f_k \, y_k$$

Where:

- **Variable travel cost** ($\sum_{k \in K} \sum_{(i, j) \in A} c_k \, d_{ij} \, x_{ijk}$): directed leg distance multiplied by the assigned vehicle's per-kilometer rate (`c_k`).
- **Fixed vehicle utilization cost** ($\sum_{k \in K} f_k \, y_k$): fixed mobilization cost (`f_k`) incurred once for each vehicle executing a route (`y_k = 1`).

Minimizing operational cost is **not** equivalent to minimizing total distance because `V1` (`2.00 BRL/km`, fixed `100.00 BRL`) and `V2` (`1.50 BRL/km`, fixed `60.00 BRL`) have different unit rates.

---

## 6. Reference Solution

One proven global optimal reference solution is:

| Vehicle   | Route Sequence             | Stops            | Load (kg) | Distance (km) | Total Cost (BRL) |
| --------- | -------------------------- | ---------------- | --------: | ------------: | ---------------: |
| `V1`      | `D -> C3 -> C4 -> C5 -> D` | `C3, C4, C5`     |       340 |            21 |           142.00 |
| `V2`      | `D -> C1 -> C2 -> D`       | `C1, C2`         |       300 |            13 |            79.50 |
| **Total** | -                          | **5 / 5 served** |   **640** |        **34** |       **221.50** |

### Equivalent Optimal Alternative (Non-Unique Sequence)

Because all distances among `{D, C1, C2}` are symmetric, reversing `V2`'s route to **`D -> C2 -> C1 -> D`** produces the exact same load (`300 kg`), distance (`13 km`), and total cost (`R$ 221.50`).

Conversely, reversing `V1`'s route to `D -> C5 -> C4 -> C3 -> D` increases `V1`'s distance from `21 km` to `23 km` (`5 + 4 + 5 + 9`) and its cost from `142.00 BRL` to `146.00 BRL` due to `d(C4, C3) = 5 km > 3 km = d(C3, C4)`. Thus, `V1`'s orientation is unique, while `V2` has two optimal orientations.

Automated tests must **not** require a single fixed route sequence for `V2` until a canonical tie-breaking policy is formally defined.

---

## 7. Capacity Verification

Every route strictly respects its vehicle's capacity, with physical cumulative loads computed directly from the visit sequence (never copied from the MTZ auxiliary variable `L_ik`):

- **`V1` (`Q = 500 kg`):**
  - After `C3`: `100 kg`
  - After `C4`: `100 + 150 = 250 kg`
  - After `C5`: `250 + 90 = 340 kg <= 500 kg` (utilization: `340 / 500 = 68.0%`)
- **`V2` (`Q = 300 kg`):**
  - Primary (`D -> C1 -> C2 -> D`): after `C1` = `120 kg`; after `C2` = `120 + 180 = 300 kg <= 300 kg` (utilization: `300 / 300 = 100.0%`)
  - Equivalent reverse (`D -> C2 -> C1 -> D`): after `C2` = `180 kg`; after `C1` = `180 + 120 = 300 kg <= 300 kg`
- **Fleet aggregate:** `340 + 300 = 640 kg` served across `800 kg` available (and mobilized) capacity (`80.0%` utilization).

---

## 8. Distance Calculations

Using the directed distance matrix (row = origin, column = destination):

- **`V1` (`D -> C3 -> C4 -> C5 -> D`):**
  - `d(D, C3) = 9 km`
  - `d(C3, C4) = 3 km`
  - `d(C4, C5) = 4 km`
  - `d(C5, D) = 5 km`
  - **Subtotal `V1`:** `9 + 3 + 4 + 5 = 21 km`
- **`V2` (`D -> C1 -> C2 -> D`):**
  - `d(D, C1) = 4 km`
  - `d(C1, C2) = 3 km`
  - `d(C2, D) = 6 km`
  - **Subtotal `V2`:** `4 + 3 + 6 = 13 km`
- **`V2` equivalent reverse (`D -> C2 -> C1 -> D`):**
  - `d(D, C2) + d(C2, C1) + d(C1, D) = 6 + 3 + 4 = 13 km`
- **Combined distance:** `21 + 13 = 34 km`

---

## 9. Cost Calculations

All monetary totals are computed in exact decimal arithmetic (`BRL`):

- **`V1`:**
  - Fixed cost: `100.00 BRL`
  - Variable cost: `21 km * 2.00 BRL/km = 42.00 BRL`
  - Total `V1`: `100.00 + 42.00 = 142.00 BRL`
- **`V2`:**
  - Fixed cost: `60.00 BRL`
  - Variable cost: `13 km * 1.50 BRL/km = 19.50 BRL`
  - Total `V2`: `60.00 + 19.50 = 79.50 BRL`

### Consolidated Cost Breakdown

| Component                  | `V1` (BRL) | `V2` (BRL) | Total (BRL) |
| -------------------------- | ---------: | ---------: | ----------: |
| Fixed cost                 |     100.00 |      60.00 |      160.00 |
| Variable cost              |      42.00 |      19.50 |       61.50 |
| **Total operational cost** | **142.00** |  **79.50** |  **221.50** |

**Reference optimal objective:** `R$ 221.50` (`BRL 221.50`).

---

## 10. Validation Rules for Candidate Solutions

Every candidate solution returned by any `HVRPSolver` must be independently verified by `SolutionValidator` and `OperationalCostCalculator` (never trusting raw solver internals alone):

1. **Exact delivery partition and mandatory fulfillment:** Every delivery in `{C1, C2, C3, C4, C5}` appears in exactly one `RouteStop` of exactly one `Route`. `unserved_deliveries` must be empty.
2. **Fleet membership and single-route limit:** Every route uses a vehicle in `{V1, V2}`, and each vehicle executes at most one route.
3. **Closed depot routes:** Every route starts at `D`, ends at `D`, and visits at least one delivery.
4. **Capacity compliance:** Sum of demands on `V1` is `<= 500 kg` and on `V2` is `<= 300 kg`.
5. **Exact cumulative load:** Each stop's reported `cumulative_load` equals the running sum of `q_i` from the first stop through that stop.
6. **Directed distance lookup:** Every leg distance matches `d(origin, destination)` in the directed matrix (sensitive to `C3 -> C4` vs. `C4 -> C3`).
7. **Independent financial recomputation:** Fixed, variable, and total costs are recomputed in exact `Decimal` from original domain values (not taken blindly from scaled integer solver objectives).
8. **Sequence tolerance in tests:** Regression tests verify feasibility and compare objective cost against `221.50 BRL`, allowing either optimal orientation of `V2` (`D -> C1 -> C2 -> D` or `D -> C2 -> C1 -> D`).

---

## 11. Known Mathematical Limitations

1. **Synthetic, non-geographic matrix:** The matrix is artificially constructed and must **not** be presented as a realistic shortest-road-path matrix.
2. **Triangle-inequality violation:** The matrix violates the triangle inequality on one ordered pair:
   - `d(C2, C4) = 8 km > d(C2, C3) + d(C3, C4) = 4 km + 3 km = 7 km`.
   - This does not invalidate `hvrp-small-v1` as a controlled mathematical HVRP benchmark, and the optimal routes do not traverse `C2 -> C4`.
3. **Multiplicity of optimal solutions:** Two distinct route plans achieve `221.50 BRL` (`V2` forward vs. reverse).
4. **Tiny problem scale:** With 5 deliveries and 2 vehicles, `hvrp-small-v1` validates correctness and cost accuracy, not solver scalability or production runtime performance.

---

## 12. Solver Verification Policy

- **Independent exact optimality proof:** For this small instance (`5` deliveries, `2` vehicles, `11` capacity-feasible partitions), the reference objective of `R$ 221.50` is independently verifiable by exact exhaustive enumeration over all feasible partitions and directed route permutations.
- **No false optimality claims from heuristic/CP solvers:** Returning `221.50 BRL` from an initial Google OR-Tools `RoutingModel` adapter confirms that the adapter found a valid candidate matching the reference objective, **not** that `RoutingModel` proved global optimality. Unless an exact optimization method proves optimality, the domain status for a valid candidate must be recorded as `FEASIBLE` (not `OPTIMAL`).
- **Required benchmark recording fields:** Every benchmark execution should record separately:
  - candidate objective value (recomputed in exact domain `Decimal`);
  - `SolutionValidator` pass/fail report and violation codes;
  - domain `OptimizationStatus` and native solver termination reason;
  - best lower bound or optimality gap (only when exposed by an exact method);
  - elapsed runtime and effective `SolverConfig`.

---

## 13. Explicit Out-of-Scope Features

The following features are deliberately excluded from `hvrp-small-v1` and reserved for separate future benchmarks or later project phases:

- Optional deliveries and unserved-delivery penalty sensitivity scenarios (must be maintained as separate benchmark instances, never mixed into this mandatory baseline).
- Multiple depots (MDVRP).
- Multidimensional capacity constraints (e.g., simultaneous weight and volume).
- Travel durations and time windows (VRPTW).
- Geographic coordinates, addresses, geocoding, road-routing APIs (OSRM/GraphHopper), and map polylines.
- Delivery priority optimization rules.
- Operational persistence (PostgreSQL/SQLAlchemy), HTTP APIs (FastAPI), and driver/fleet management.
