# ReVia — Mathematical Model for the Heterogeneous Vehicle Routing Problem (HVRP)

> **Target repository path:** `docs/mathematical-model/hvrp-model.md`
> **Project:** ReVia — Intelligent Vehicle Routing and Optimization
> **Document status:** Version 1.0 (Audited baseline; pending domain decisions explicitly recorded in Section 16)
> **Primary requirements reference:** ReVia Software Requirements Specification (SRS v0.1)

---

## 1. Introduction and Modeling Objective

**ReVia** is a logistics planning and vehicle routing optimization system designed for **finite, heterogeneous vehicle fleets**. Given a single depot, a set of geographically distributed deliveries with known demands, a directed road-distance matrix, and a finite set of available vehicles with individual capacities and cost structures, ReVia computes a set of feasible routes that assigns deliveries to vehicles and sequences their visits.

The primary objective of the mathematical model specified in this document is to **minimize the estimated total operational cost**, composed of:

1. **Variable transportation costs**, proportional to the directed distance traveled by each vehicle and its specific cost per kilometer.
2. **Fixed vehicle utilization costs**, incurred whenever a vehicle is mobilized for a route.
3. **Unserved delivery penalties**, incurred whenever an optional delivery is omitted from the planned routes.

> [!IMPORTANT]
> **Cost minimization is not equivalent to distance minimization.** In a heterogeneous fleet, vehicles differ in both fixed dispatch costs and variable per-kilometer costs. A shorter total distance driven by an expensive vehicle can cost more than a slightly longer route executed by a cheaper vehicle, and omitting a vehicle altogether eliminates its entire fixed cost.

### Role of This Document in the ReVia Architecture

ReVia separates **road-network routing** from **combinatorial route optimization** (SRS Section 10.1):

- **Geocoding** converts textual addresses into geographic coordinates.
- **Road routing** (e.g., OSRM or GraphHopper over OpenStreetMap data) computes feasible shortest paths, travel distances, and travel times along the road network, producing the directed distance matrix $d_{ij}$ consumed by this model.
- **HVRP optimization** (specified here) decides *which vehicles to deploy*, *which deliveries to assign to each vehicle (or leave unserved)*, and *in what exact sequence to visit them*.

This Mixed-Integer Linear Programming (MILP) specification serves three engineering purposes:

1. **Formal source of truth** for the domain rules, feasibility conditions, and objective function before implementing the optimization engine.
2. **Traceable bridge** between the Software Requirements Specification (SRS) and the computational solver (Google OR-Tools).
3. **Exact verification baseline** against which heuristic or constraint-programming implementations can be validated on small deterministic benchmark instances.

---

## 2. Formal Definition of the Adopted HVRP Variant

The optimization problem adopted for the initial scope of ReVia is the **Fixed-Fleet Heterogeneous Vehicle Routing Problem with Directed Distances, Mandatory Deliveries, and Penalized Unserved Deliveries** — a variant of the classical **Heterogeneous Fixed Fleet Vehicle Routing Problem (HFFVRP / HVRPFD)** (Golden et al., 1984; Baldacci, Battarra, & Vigo, 2008).

Formally, the problem is defined on a complete directed graph without self-loops:

$$G = (N_0, A)$$

where:

- $N = \{1, 2, \dots, n\}$ is the finite set of delivery locations.
- $0$ represents the single depot.
- $N_0 = N \cup \{0\}$ is the set of all locations.
- $A = \{(i, j) \in N_0 \times N_0 : i \neq j\}$ is the set of valid directed arcs.

Each directed arc $(i, j) \in A$ has a known non-negative travel distance $d_{ij}$ (allowing asymmetry, $d_{ij} \neq d_{ji}$). Each delivery $i \in N$ has a strictly positive demand $q_i > 0$, a non-negative non-service penalty $p_i \ge 0$, and an optional membership in the subset $M \subseteq N$ of **mandatory deliveries**. A finite set $K$ of available heterogeneous vehicles is stationed at depot $0$, where each vehicle $k \in K$ has a strictly positive capacity $Q_k > 0$, a fixed utilization cost $f_k \ge 0$, and a variable travel cost per unit distance $c_k \ge 0$.

The problem seeks a collection of at most $|K|$ elementary directed cycles (routes), each starting and ending at depot $0$ and assigned to a distinct vehicle $k \in K$, together with a subset of unserved deliveries, such that:

1. Every mandatory delivery $i \in M$ is visited by **exactly one** vehicle.
2. Every optional delivery $i \in N \setminus M$ is either visited by **exactly one** vehicle or explicitly marked as **unserved**.
3. Every vehicle $k \in K$ performs **at most one** route, starting at $0$ and returning to $0$.
4. The sum of demands of the deliveries served by vehicle $k$ does not exceed its capacity $Q_k$.
5. No route contains disconnected subtours isolated from the depot.
6. The total estimated operational cost (variable travel costs + fixed vehicle costs + unserved delivery penalties) is minimized.

---

## 3. Assumptions and Limitations

### 3.1 Consolidated Modeling Assumptions

The formulation rests on the following assumptions, traced to the SRS domain constraints (`RD`) and business rules (`RN`):

1. **Single depot (`RD-005`, `RD-006`, `RN-008`, `RN-009`):** All routes originate and terminate at the same depot $0$.
2. **Finite, heterogeneous fleet (`RD-001`, `RD-002`):** The number of available vehicles $|K|$ is fixed per scenario, and each vehicle $k \in K$ has individual parameters $(Q_k, f_k, c_k)$.
3. **Scenario-level availability (`RF-OPT-002`, `RD-009`, `RN-005`):** Vehicle availability is resolved prior to optimization; unavailable vehicles are simply excluded from $K$.
4. **At most one route per vehicle:** Multi-trip operations (a vehicle returning to the depot to reload and depart again) are not permitted in the initial model.
5. **Indivisible deliveries (`RD-007`, `RN-007`):** Split deliveries are forbidden; each served delivery is fulfilled completely by a single vehicle in a single visit.
6. **Single normalized capacity dimension per scenario (`RD-003`, `RD-004`, `RN-003`, `RN-004`):** Each planning scenario uses one physical capacity dimension (e.g., mass, volume, or discrete units). Before invoking the mathematical model, all vehicle capacities $Q_k$ and delivery demands $q_i$ are converted into a single common internal unit for that scenario.
7. **Strictly positive demands and capacities (`RF-DEL-002`, `RN-002`):** Every delivery has $q_i > 0$ and every vehicle has $Q_k > 0$. As proven in Section 11, $q_i > 0$ is not only a business rule but a **strict mathematical requirement** for load-based Miller–Tucker–Zemlin (MTZ) subtour elimination.
8. **Directed (potentially asymmetric) distances:** Travel distances $d_{ij}$ are given by a directed matrix where $d_{ij}$ need not equal $d_{ji}$, reflecting one-way streets, turn restrictions, and road-network topology.
9. **Deterministic static inputs:** Demands, capacities, distances, and costs are known and fixed during optimization.
10. **Driver-independent optimization (SRS Section 11.2):** Driver scheduling, labor rules, and employee attributes are outside the optimization model.

### 3.2 Scope Exclusions and Known Limitations

The following features are explicitly outside the initial mathematical model (SRS Sections 3.4–3.5) and may be incorporated in future model revisions:

- Multiple depots (MDVRP).
- Split deliveries (SDVRP).
- Simultaneous multidimensional capacity constraints (e.g., weight *and* volume jointly).
- Time windows (VRPTW), service durations, or maximum route duration/distance limits.
- Pickup-and-delivery operations or backhauls.
- Vehicle-to-delivery compatibility or accessibility restrictions (beyond capacity).
- Dynamic re-optimization or stochastic travel times/demands.
- Continuous mileage-tiered or fuel-load-dependent variable cost functions (variable cost is modeled linearly in distance as $c_k d_{ij}$).

---

## 4. Sets and Indices

All sets and indices used throughout this specification are defined before first use in Table 1.

| Symbol | Definition | Remarks |
|---|---|---|
| $0$ | Depot index | Unique origin and destination of every route |
| $N$ | Set of deliveries, $N = \{1, 2, \dots, n\}$ | Finite, non-empty in active scenarios ($n = \lvert N \rvert$) |
| $N_0$ | Set of all locations, $N_0 = N \cup \{0\}$ | Includes the depot and all deliveries ($\lvert N_0 \rvert = n + 1$) |
| $A$ | Set of valid directed arcs, $A = \{(i, j) \in N_0 \times N_0 : i \neq j\}$ | Excludes self-loops $(i, i)$ and $(0, 0)$ |
| $K$ | Set of available vehicles in the scenario | Finite; unavailable vehicles are excluded from $K$ |
| $M$ | Set of mandatory deliveries, $M \subseteq N$ | Deliveries that cannot remain unserved ($M = N$ in mandatory mode; $M = \emptyset$ if all deliveries are optional) |
| $i, j$ | Location indices | $i, j \in N_0$ (or $i, j \in N$ where explicitly restricted) |
| $k$ | Vehicle index | $k \in K$ |

---

## 5. Parameters

All input parameters are known constants prior to optimization (Table 2).

| Symbol | Definition | Domain | Unit (General Model) | Unit (Reference Instance) |
|---|---|---|---|---|
| $d_{ij}$ | Directed travel distance from location $i$ to location $j$ | $d_{ij} \in \mathbb{R}_{\ge 0}, \; \forall (i,j) \in A$ | Scenario distance unit (e.g., $\text{km}$) | $\text{km}$ |
| $q_i$ | Demand of delivery $i$ | $q_i \in \mathbb{R}_{> 0}, \; \forall i \in N$ | Normalized scenario capacity unit | $\text{kg}$ |
| $Q_k$ | Capacity of vehicle $k$ | $Q_k \in \mathbb{R}_{> 0}, \; \forall k \in K$ | Normalized scenario capacity unit | $\text{kg}$ |
| $f_k$ | Fixed cost of mobilizing vehicle $k$ | $f_k \in \mathbb{R}_{\ge 0}, \; \forall k \in K$ | Currency unit | $\text{BRL}$ |
| $c_k$ | Variable operational cost per unit distance of vehicle $k$ | $c_k \in \mathbb{R}_{\ge 0}, \; \forall k \in K$ | Currency / distance unit | $\text{BRL/km}$ |
| $p_i$ | Penalty for leaving delivery $i$ unserved | $p_i \in \mathbb{R}_{\ge 0}, \; \forall i \in N$ | Currency unit | $\text{BRL}$ |

> [!NOTE]
> **Parameter conventions:**
> - For diagonal entries $(i, i)$ in tabular distance matrices, $d_{ii} = 0$, although self-loops are excluded from the arc set $A$.
> - Asymmetry is preserved: in general, $d_{ij} \neq d_{ji}$.
> - The formulation does **not** require $d_{ij}$ to satisfy the triangle inequality, although road-network shortest-path matrices produced by routing engines (OSRM, GraphHopper) naturally satisfy $d_{il} \le d_{ij} + d_{jl}$.
> - No default policy or formula for $p_i$ is fixed yet; $p_i$ is treated as a scenario input parameter (see Section 16).

---

## 6. Decision and Auxiliary Variables

### 6.1 Primary Decision Variables

| Variable | Definition | Domain |
|---|---|---|
| $x_{ijk}$ | Equals $1$ if vehicle $k$ traverses directed arc $(i, j)$ directly; $0$ otherwise | $x_{ijk} \in \{0, 1\}, \; \forall (i, j) \in A, \; k \in K$ |
| $y_k$ | Equals $1$ if vehicle $k$ is utilized in the plan; $0$ otherwise | $y_k \in \{0, 1\}, \; \forall k \in K$ |
| $u_i$ | Equals $1$ if delivery $i$ is left unserved; $0$ otherwise | $u_i \in \{0, 1\}, \; \forall i \in N$ |

### 6.2 Auxiliary Variables and Definitional Shorthand

| Symbol | Definition | Nature / Domain |
|---|---|---|
| $L_{ik}$ | Auxiliary continuous load-potential variable for delivery $i$ and vehicle $k$ used for MTZ subtour elimination | $L_{ik} \in \mathbb{R}_{\ge 0}, \; \forall i \in N, \; k \in K$ |
| $z_{ik}$ | **Definitional shorthand (linear expression):** $z_{ik} \triangleq \sum_{\substack{j \in N_0 \\ j \neq i}} x_{ijk}$, indicating whether vehicle $k$ serves delivery $i$ | Derived expression; takes values in $\{0, 1\}$ in every feasible integer solution |

> [!IMPORTANT]
> **Precision on $z_{ik}$ and $L_{ik}$:**
> - $z_{ik}$ does **not** introduce new independent degrees of freedom: it is a linear shorthand for the out-degree of delivery $i$ for vehicle $k$ (and, by flow conservation, equals its in-degree). Because Constraint (2) enforces $\sum_{k \in K} z_{ik} + u_i = 1$ with binary variables, $z_{ik} \in \{0, 1\}$ holds automatically for every feasible solution.
> - $L_{ik}$ is a **monotonic auxiliary potential** bounded below by the actual cumulative load delivered by vehicle $k$ up to stop $i$, and bounded above by $Q_k$ (when $z_{ik} = 1$). It is **not** forced to equal the exact physical cumulative load delivered up to stop $i$ (see Section 11.4).

---

## 7. Objective Function

The objective is to minimize the estimated total operational cost across the planning scenario:

$$\min \; Z = \underbrace{\sum_{k \in K} \sum_{(i, j) \in A} c_k \, d_{ij} \, x_{ijk}}_{\text{Variable travel cost}} + \underbrace{\sum_{k \in K} f_k \, y_k}_{\text{Fixed vehicle cost}} + \underbrace{\sum_{i \in N} p_i \, u_i}_{\text{Unserved delivery penalties}} \tag{1}$$

The three additive terms represent:

1. **Variable travel cost:** For each vehicle $k \in K$, every active directed arc $(i, j) \in A$ contributes $c_k d_{ij}$.
2. **Fixed vehicle cost:** Whenever vehicle $k$ is deployed ($y_k = 1$), its fixed cost $f_k$ is charged once; unused vehicles ($y_k = 0$) incur zero fixed cost.
3. **Unserved delivery penalties:** Whenever delivery $i$ is not included in any route ($u_i = 1$), its configured penalty $p_i$ is added to the objective. For mandatory deliveries ($i \in M$), Constraint (7) fixes $u_i = 0$, so their penalty term vanishes in every feasible solution.

---

## 8. Mathematical Formulation (Constraints)

Subject to the following constraints:

**Delivery assignment (service or explicit omission):**

$$\sum_{k \in K} \sum_{\substack{j \in N_0 \\ j \neq i}} x_{ijk} + u_i = 1 \qquad \forall i \in N \tag{2}$$

Using the shorthand $z_{ik} \triangleq \sum_{j \in N_0, \, j \neq i} x_{ijk}$, Constraint (2) is equivalently written as $\sum_{k \in K} z_{ik} + u_i = 1$.

**Strengthened vehicle capacity:**

$$\sum_{i \in N} q_i \, z_{ik} \le Q_k \, y_k \qquad \forall k \in K \tag{3}$$

**Flow conservation at delivery nodes:**

$$\sum_{\substack{j \in N_0 \\ j \neq i}} x_{jik} = \sum_{\substack{j \in N_0 \\ j \neq i}} x_{ijk} \qquad \forall i \in N, \; \forall k \in K \tag{4}$$

**Depot departure:**

$$\sum_{j \in N} x_{0jk} = y_k \qquad \forall k \in K \tag{5}$$

**Depot return (explicit; algebraically implied by (4) and (5)):**

$$\sum_{i \in N} x_{i0k} = y_k \qquad \forall k \in K \tag{6}$$

**Mandatory deliveries:**

$$u_i = 0 \qquad \forall i \in M \tag{7}$$

**MTZ load-potential bounds:**

$$q_i \, z_{ik} \le L_{ik} \le Q_k \, z_{ik} \qquad \forall i \in N, \; \forall k \in K \tag{8}$$

**Strengthened MTZ subtour elimination (load-potential progression):**

$$L_{jk} \ge L_{ik} + q_j \, z_{jk} - Q_k (1 - x_{ijk}) \qquad \forall i, j \in N, \; i \neq j, \; \forall k \in K \tag{9}$$

**Variable domains:**

$$x_{ijk} \in \{0, 1\} \qquad \forall (i, j) \in A, \; \forall k \in K \tag{10}$$

$$y_k \in \{0, 1\} \qquad \forall k \in K \tag{11}$$

$$u_i \in \{0, 1\} \qquad \forall i \in N \tag{12}$$

$$L_{ik} \ge 0 \qquad \forall i \in N, \; \forall k \in K \tag{13}$$

---

## 9. Intuitive Explanation of Each Constraint Group

### 9.1 Delivery Assignment — Constraint (2)
Each delivery $i \in N$ must either be left by exactly one vehicle along some outgoing arc (meaning that vehicle serves $i$, so $\sum_{k \in K} z_{ik} = 1$ and $u_i = 0$), or have no vehicle visit it at all ($\sum_{k \in K} z_{ik} = 0$ and $u_i = 1$). Because all variables are binary, no delivery can be visited twice or split across two vehicles (`RD-007`, `RN-007`).

### 9.2 Strengthened Vehicle Capacity — Constraint (3)
For every vehicle $k \in K$, the total demand of the deliveries assigned to $k$ cannot exceed its capacity $Q_k$ if $k$ is utilized ($y_k = 1$), and must equal $0$ if $k$ is not utilized ($y_k = 0$).

- **Why strengthen $Q_k$ to $Q_k y_k$?** Under $q_i > 0$, Constraints (8)–(9) already enforce both capacity and $z_{ik} = 0$ when $y_k = 0$ for *integer* solutions. However, writing $\sum_{i \in N} q_i z_{ik} \le Q_k y_k$ makes the link between vehicle deployment and payload explicit and **strictly tightens the linear programming (LP) relaxation**: in branch-and-bound, the solver can no longer assign fractional load to vehicle $k$ while keeping $y_k = 0$ to evade fixed cost $f_k$.
- **Optional MILP strengthening cut:** When solving this formulation directly with a MILP solver, the valid disaggregate inequality $z_{ik} \le y_k \; (\forall i \in N, k \in K)$ can further strengthen the LP relaxation without changing the integer feasible set.

### 9.3 Flow Conservation — Constraint (4)
Written *per vehicle $k$* and *per delivery $i$*, this constraint ensures route continuity: if vehicle $k$ arrives at delivery $i$, the **same** vehicle $k$ must also depart from $i$. It prevents routes from terminating abruptly at a customer or switching vehicles mid-delivery.

### 9.4 Depot Departure and Depot Return — Constraints (5) and (6)
- **Constraint (5)** links the vehicle utilization indicator $y_k$ to depot departures: an active vehicle ($y_k = 1$) leaves depot $0$ to some delivery $j \in N$ **exactly once** (preventing multi-trip routes and preventing empty "phantom" activations where $y_k = 1$ with no deliveries). An unused vehicle ($y_k = 0$) does not leave the depot.
- **Constraint (6)** explicitly states that every active vehicle returns to depot $0$ from some delivery $i \in N$ exactly once (`RD-006`, `RN-009`).
- **Algebraic redundancy note:** Summing Constraint (4) over all $i \in N$ for a fixed $k \in K$ yields:

$$\sum_{i \in N} x_{0ik} + \sum_{i \in N} \sum_{\substack{j \in N \\ j \neq i}} x_{jik} = \sum_{i \in N} x_{i0k} + \sum_{i \in N} \sum_{\substack{j \in N \\ j \neq i}} x_{ijk}$$

The two internal double sums over $N \times N$ ($i \neq j$) are identical and cancel out, giving $\sum_{i \in N} x_{0ik} = \sum_{i \in N} x_{i0k}$. Combined with (5), this automatically implies (6) even in the LP relaxation. Constraint (6) is retained explicitly in the specification for structural clarity and traceability to `RN-009`.

### 9.5 Mandatory Deliveries — Constraint (7)
Fixes $u_i = 0$ for every delivery $i \in M$, forcing $\sum_{k \in K} z_{ik} = 1$ in Constraint (2).

### 9.6 Subtour Elimination — Constraints (8) and (9)
Prevents disconnected loops among delivery nodes that satisfy flow conservation locally without being connected to depot $0$. A complete derivation, validity proof, and comparative analysis are given in Section 11.

---

## 10. Mandatory Deliveries and Unserved Delivery Policy

### 10.1 Operational Modes Supported by the Model

The model unifies two distinct operational regimes through the mandatory set $M \subseteq N$ and the penalty vector $p_i \ge 0$:

| Operational Mode | Model Configuration | Mathematical Behavior | Operational Interpretation |
|---|---|---|---|
| **Mandatory fulfillment mode** | $M = N$ | $u_i = 0 \; \forall i \in N$. Penalties $p_i$ have no effect on feasibility or cost. | Every delivery must be served. If no feasible allocation exists for the available fleet $K$, the model is **infeasible** and the system must report infeasibility explicitly rather than silently dropping deliveries. |
| **Economic optimization mode** | $M \subsetneq N$ (possibly $M = \emptyset$) | Deliveries in $M$ must be served; deliveries in $N \setminus M$ may set $u_i = 1$ at cost $p_i$. | An optional delivery $i \notin M$ is left unserved either when fleet capacity cannot accommodate it **or** when its marginal routing + fixed cost exceeds $p_i$. |

In both modes, any delivery with $u_i = 1$ in a returned solution must be **explicitly identified** alongside its demand (`RF-OPT-008`, `RN-012`) and remain **pending** in the operational workflow (never marked completed or deleted).

### 10.2 Necessary Feasibility Conditions

When $M \neq \emptyset$, the following conditions are **necessary** for the existence of a feasible solution:

1. **Individual fit:** For every mandatory delivery $i \in M$, there must exist at least one available vehicle capable of carrying it:
   $$q_i \le \max_{k \in K} Q_k \qquad \forall i \in M$$
2. **Aggregate capacity:** Total mandatory demand cannot exceed aggregate available fleet capacity:
   $$\sum_{i \in M} q_i \le \sum_{k \in K} Q_k$$

> [!NOTE]
> These two conditions are **necessary but not sufficient**. Because deliveries cannot be split (`RD-007`), a scenario can satisfy both inequalities and still be infeasible due to bin-packing conflicts (e.g., three mandatory deliveries of $200\text{ kg}$ each cannot fit into two vehicles of $300\text{ kg}$ each, even though $200 \le 300$ and $600 \le 600$).

Conversely, when $M = \emptyset$, the trivial solution $x_{ijk} = 0, y_k = 0, u_i = 1$ with cost $\sum_{i \in N} p_i$ is always feasible, guaranteeing that the problem has at least one feasible solution.

### 10.3 Alignment Note Regarding SRS Domain Constraint `RD-011`

> [!WARNING]
> **Documentation alignment required (SRS v0.1):** Domain constraint `RD-011` in SRS v0.1 currently states that a plan may contain unserved deliveries *"when constraints and available resources prevent their inclusion in a feasible solution"* (infeasibility-driven omission only). Because ReVia's mathematical model intentionally supports **economic optimization mode**—in which an optional delivery $i \notin M$ may be left unserved even when physically feasible, if its marginal cost exceeds $p_i$—the wording of `RD-011` should be updated in a future SRS revision to reflect both capacity-driven and penalty-driven (economic) omission for optional deliveries.

---

## 11. Subtour Elimination (Strengthened MTZ Formulation and Analysis)

### 11.1 Why Flow Conservation Alone Is Insufficient

Flow conservation (4) together with depot departure/return (5)–(6) guarantees that, for each vehicle $k$, every visited delivery has in-degree $1$ and out-degree $1$. However, this does **not** guarantee connectivity to the depot. A vehicle $k$ could simultaneously satisfy Constraints (2)–(7) by executing a valid route $0 \to C_3 \to 0$ together with a disconnected cycle $C_4 \to C_5 \to C_4$ (or even execute a disconnected cycle $C_4 \to C_5 \to C_4$ while $y_k = 0$ if capacity were not coupled to $y_k$). Subtour elimination constraints are required to guarantee that every active arc of vehicle $k$ lies on a single connected tour passing through depot $0$.

### 11.2 Adopted Formulation and Derivation of the Strengthened MTZ Inequality

We adopt a vehicle-indexed, load-based Miller–Tucker–Zemlin (MTZ) formulation (Miller, Tucker, & Zemlin, 1960; Desrochers & Laporte, 1991) using continuous auxiliary variables $L_{ik}$ subject to Constraints (8) and (9):

$$q_i \, z_{ik} \le L_{ik} \le Q_k \, z_{ik} \qquad \forall i \in N, \; \forall k \in K \tag{8}$$

$$L_{jk} \ge L_{ik} + q_j \, z_{jk} - Q_k (1 - x_{ijk}) \qquad \forall i, j \in N, \; i \neq j, \; \forall k \in K \tag{9}$$

#### Derivation from the Earlier Proposed MTZ Constraint

An earlier draft of the ReVia formulation proposed:

$$L_{jk} \ge L_{ik} + q_j - (Q_k + q_j)(1 - x_{ijk}) \tag{9a}$$

To understand why the Big-$M$ coefficient in (9a) had to be $Q_k + q_j$ (and not the naive $Q_k$), consider the case where vehicle $k$ visits $i$ at full capacity ($z_{ik} = 1, \, L_{ik} = Q_k$) and does **not** visit $j$ ($z_{jk} = 0$, which forces $L_{jk} = 0$ via (8), and implies $x_{ijk} = 0$). Substituting into $L_{jk} \ge L_{ik} + q_j - M(1 - x_{ijk})$ requires:

$$0 \ge Q_k + q_j - M \iff M \ge Q_k + q_j$$

If one naively used $M = Q_k$ alongside (8), then reaching full capacity at *any* stop $i$ would trigger $0 \ge q_j > 0$ for every unvisited customer $j$, **wrongly invalidating feasible (and optimal) solutions**—including the optimal solution of ReVia's own reference instance (Section 14), where vehicle `V2` reaches full capacity $300\text{ kg}$ at `C2` while not visiting `C3`.

Expanding (9a) reveals that when $x_{ijk} = 0$, the term $q_j$ cancels out completely:

$$L_{jk} \ge L_{ik} - Q_k + (Q_k + q_j) x_{ijk}$$

Notice that when $x_{ijk} = 0$ and vehicle $k$ **does** visit $j$ ($z_{jk} = 1$), we already know from (8) that $L_{jk} \ge q_j$, so $L_{ik} - L_{jk} \le Q_k - q_j$ always holds—meaning (9a) leaves a slack of $q_j$ unused in that case. Replacing the constant $+q_j$ with the linear term $+q_j z_{jk}$ and using coefficient $Q_k$ on $(1 - x_{ijk})$ yields **Constraint (9)**:

$$L_{jk} \ge L_{ik} + q_j \, z_{jk} - Q_k (1 - x_{ijk})$$

Because $z_{jk} = \sum_{h \in N_0, \, h \neq j} x_{jhk}$ is linear, Constraint (9) remains **100% linear**, introduces **no additional variables**, and is **strictly tighter** than (9a) in the LP relaxation (by $+q_j z_{jk}$ whenever $x_{ijk} = 0$ and $z_{jk} > 0$).

### 11.3 Proof of Validity and Complete Subtour Elimination

#### Part 1: Validity across all binary configurations (no valid solution is cut off)

Fix $k \in K$ and any distinct $i, j \in N$. Every feasible integer routing configuration falls into one of four mutually exclusive cases:

| Case | $x_{ijk}$ | $z_{ik}$ | $z_{jk}$ | Constraint (9) reduces to | Validity check using (8) |
|---|---:|---:|---:|---|---|
| **1** | $1$ | $1$ | $1$ | $L_{jk} \ge L_{ik} + q_j$ | Satisfied by assigning actual cumulative loads $L_{v_t k} = \sum_{s=1}^t q_{v_s}$ along any route with total load $\le Q_k$ |
| **2** | $0$ | $1$ | $0$ | $0 \ge L_{ik} - Q_k \iff L_{ik} \le Q_k$ | Guaranteed by upper bound $L_{ik} \le Q_k z_{ik} = Q_k$ (holds even if $q_j > Q_k$) |
| **3** | $0$ | $1$ | $1$ | $L_{jk} \ge L_{ik} + q_j - Q_k \iff L_{ik} - L_{jk} \le Q_k - q_j$ | Guaranteed since $L_{ik} \le Q_k$ and $L_{jk} \ge q_j$ |
| **4** | $0$ | $0$ | $\in\{0,1\}$ | $L_{jk} \ge q_j z_{jk} - Q_k$ | Guaranteed since $L_{jk} \ge q_j z_{jk}$ and $Q_k > 0$ |

Furthermore, if a delivery $i$ exceeds a smaller vehicle's capacity ($q_i > Q_k$), Constraint (8) gives $q_i z_{ik} \le L_{ik} \le Q_k z_{ik}$, which forces $z_{ik} = 0$ and $L_{ik} = 0$ without introducing inconsistency in Constraint (9) (Cases 2 and 4 both hold regardless of the magnitude of $q_i$ or $q_j$).

#### Part 2: Complete elimination of disconnected subtours (proof by contradiction)

**Theorem.** *Under Constraints (2), (4), (5), (8), (9), and the hypothesis $q_i > 0 \; \forall i \in N$, every feasible integer solution assigns to each vehicle $k \in K$ either the empty arc set (if $y_k = 0$) or exactly one elementary directed cycle passing through depot $0$ (if $y_k = 1$), with no disconnected subtours.*

**Proof.** Fix any vehicle $k \in K$.
1. By Constraint (2) and $x_{ijk}, u_i \in \{0, 1\}$, every delivery $i \in N$ has out-degree $z_{ik} \le 1$ for vehicle $k$. By flow conservation (4), its in-degree for vehicle $k$ also equals $z_{ik} \in \{0, 1\}$.
2. By Constraints (5)–(6), depot $0$ has out-degree $y_k \in \{0, 1\}$ and in-degree $y_k \in \{0, 1\}$.
3. Consequently, the subgraph induced by the active arcs of vehicle $k$ decomposes into vertex-disjoint directed cycles: at most one cycle passing through depot $0$ (present iff $y_k = 1$), plus zero or more cycles contained entirely within $N$.
4. Suppose for contradiction that there exists a disconnected cycle $v_1 \to v_2 \to \dots \to v_r \to v_1$ contained in $N$. Because self-loops are excluded from $A$, $r \ge 2$. Every node $v_t$ on this cycle has $x_{v_t, v_{t+1}, k} = 1$ and $z_{v_{t+1}, k} = 1$ (with $v_{r+1} \equiv v_1$).
5. Applying Constraint (9) to each arc $(v_t, v_{t+1})$ of the cycle yields:
   $$L_{v_{t+1}, k} \ge L_{v_t, k} + q_{v_{t+1}} \qquad \forall t \in \{1, \dots, r\}$$
6. Summing these $r$ inequalities around the closed cycle cancels all $L_{v_t, k}$ terms, leaving:
   $$0 \ge \sum_{t=1}^{r} q_{v_t}$$
7. Since $q_i > 0$ for every $i \in N$ and $r \ge 2$, the right-hand side is strictly positive, a contradiction. Hence no disconnected cycle can exist in $N$ (whether $y_k = 1$ or $y_k = 0$). $\blacksquare$

#### Counterexample Demonstrating Necessity of $q_i > 0$

If zero-demand deliveries were allowed ($q_a = q_b = 0$), a disconnected subtour $a \to b \to a$ with $x_{abk} = x_{bak} = 1$, $z_{ak} = z_{bk} = 1$, and $L_{ak} = L_{bk} = 0$ would satisfy (8) ($0 \le 0 \le Q_k$) and (9) ($0 \ge 0 + 0 - 0$) simultaneously. Thus, the SRS requirement of strictly positive demands (`RF-DEL-002`) is mathematically essential for this formulation.

### 11.4 Correct Interpretation of $L_{ik}$ (Monotonic Auxiliary Potential)

Because Constraint (9) is a **lower-bound inequality** ($L_{jk} \ge L_{ik} + q_j$ when $x_{ijk} = 1$) and $L_{ik}$ has a zero coefficient in the objective function (1), $L_{ik}$ is **not forced to equal the exact physical cumulative load** delivered by vehicle $k$ up to stop $i$.

For any feasible route $0 \to v_1 \to v_2 \to \dots \to v_m \to 0$ with total load $\Lambda_k = \sum_{s=1}^m q_{v_s} \le Q_k$, the exact cumulative loads $L_{v_t k}^* = \sum_{s=1}^t q_{v_s}$ always satisfy (8)–(9), **but** any shifted assignment $L_{v_t k} = L_{v_t k}^* + \delta_t$ with $0 \le \delta_1 \le \delta_2 \le \dots \le \delta_m \le Q_k - \Lambda_k$ is equally feasible. For instance, on a vehicle with $Q_k = 500\text{ kg}$ serving three stops of $(100, 150, 90)\text{ kg}$ (total $340\text{ kg}$), both $(100, 250, 340)$ and $(200, 350, 500)$ satisfy every constraint.

Therefore:
- $L_{ik}$ must be interpreted strictly as a **monotonic load-tracking potential** (an upper-bounded auxiliary variable satisfying $\sum_{s=1}^t q_{v_s} \le L_{v_t k} \le Q_k$).
- Actual cumulative route loads for reporting must always be computed directly from the active arc sequence $x_{ijk}$ and the demand parameters $q_i$, not read from the raw solver values of $L_{ik}$.

### 11.5 Comparison with Alternative Subtour Elimination Formulations

| Formulation | Auxiliary Variables | Subtour Constraints | Handles $q_i = 0$? | Key Trade-offs |
|---|---|---|---|---|
| **Adopted: Strengthened vehicle-indexed MTZ ($L_{ik}$)** | $\lvert N \rvert \cdot \lvert K \rvert$ | $\lvert N \rvert (\lvert N \rvert - 1) \lvert K \rvert$ | No ($q_i > 0$ required) | Tight per-vehicle Big-$M$ ($Q_k$ instead of $Q_{\max}$); clear per-vehicle structure; polynomial size |
| **Original draft MTZ ($L_{ik}$ with $Q_k + q_j$)** | $\lvert N \rvert \cdot \lvert K \rvert$ | $\lvert N \rvert (\lvert N \rvert - 1) \lvert K \rvert$ | No | Integer-equivalent to adopted (9), but looser LP relaxation by $q_j$ when $x_{ijk} = 0, z_{jk} = 1$ |
| **Compact single-index MTZ ($L_i$)** | $\lvert N \rvert$ | $\lvert N \rvert (\lvert N \rvert - 1)$ | No | **Mathematically valid for HVRP** (each delivery is served by at most one vehicle, using $q_i(1-u_i) \le L_i \le \sum_k Q_k z_{ik}$ and Big-$M$ based on $Q_{\max}$). Smaller model, but weaker LP relaxation when vehicle capacities differ widely |
| **Single-Commodity Flow (Gavish & Graves, 1978)** | $\lvert A \rvert \cdot \lvert K \rvert$ (or $\lvert A \rvert$) | $O(\lvert A \rvert \cdot \lvert K \rvert)$ | No (unless counting nodes) | Flow variable $w_{ijk}$ represents exact physical load carried on arc $(i,j)$; tighter LP relaxation than MTZ |
| **Generalized DFJ / Capacity-Cut Constraints** | None | $O(2^{\lvert N \rvert})$ | Yes | Tightest LP relaxation (standard in Branch-and-Cut), but exponential count requires lazy callback separation |
| **Visit-order MTZ ($o_{ik}$)** | $\lvert N \rvert \cdot \lvert K \rvert$ | $\lvert N \rvert (\lvert N \rvert - 1) \lvert K \rvert$ | **Yes** | Tracks stop index $1, \dots, \lvert N \rvert$ instead of load; requires separate capacity constraint (3) and would be appropriate if zero-demand stops are ever introduced |

> [!TIP]
> **Implementation note for Google OR-Tools:** Google OR-Tools' `RoutingModel` uses a Constraint Programming (CP) representation based on successor variables (`NextVar`) and cumulative route `Dimension`s rather than explicit binary arc variables $x_{ijk}$ and MTZ Big-$M$ constraints. Nevertheless, this MILP formulation remains directly executable in exact MILP solvers (e.g., OR-Tools `linear_solver` with SCIP/HiGHS/CBC) for **automated cross-validation** of the routing engine on small instances.

---

## 12. Variable Domains, Nature, and Model Size

Let $n = |N|$, $m = |M|$, and $v = |K|$. Since $|N_0| = n + 1$ and self-loops are excluded, $|A| = n(n + 1)$.

### 12.1 Summary of Variables

| Variable Family | Nature | Count (General) | Count (Reference: $n=5, v=2$) |
|---|---|---:|---:|
| $x_{ijk}$ | Binary $\{0, 1\}$ | $v \, n (n + 1)$ | $60$ |
| $y_k$ | Binary $\{0, 1\}$ | $v$ | $2$ |
| $u_i$ | Binary $\{0, 1\}$ | $n$ | $5$ |
| $L_{ik}$ | Continuous $\mathbb{R}_{\ge 0}$ | $v \, n$ | $10$ |
| **Total** | **$v n(n+1) + v + n$ binary, $vn$ continuous** | **$v n(n+2) + v + n$** | **$77$ ($67$ binary, $10$ continuous)** |

*(Note: $z_{ik}$ is a linear shorthand substituted into the constraints and adds $0$ variables.)*

### 12.2 Summary of Constraints

| Constraint Group | Equation | Count (General) | Count (Reference: $n=5, v=2, m=5$) | Redundancy Status |
|---|---|---:|---:|---|
| Delivery assignment | (2) | $n$ | $5$ | Essential |
| Strengthened vehicle capacity | (3) | $v$ | $2$ | Implied for integers by (8)–(9); retained for LP tightening |
| Flow conservation | (4) | $v \, n$ | $10$ | Essential |
| Depot departure | (5) | $v$ | $2$ | Essential |
| Depot return | (6) | $v$ | $2$ | Algebraically implied by (4)+(5); retained for clarity |
| Mandatory deliveries | (7) | $m$ | $5$ | Essential for $i \in M$ |
| MTZ lower & upper bounds | (8) | $2 \, v \, n$ | $20$ | Essential |
| Strengthened MTZ progression | (9) | $v \, n (n - 1)$ | $40$ | Essential |
| **Total** | — | **$v n^2 + 2 v n + 3 v + n + m$** | **$86$** | — |

---

## 13. Reference Instance

To validate the mathematical formulation and provide a deterministic benchmark for future solver tests, we define a small synthetic instance with $|N| = 5$ deliveries (`C1`–`C5`), $|K| = 2$ heterogeneous vehicles (`V1`, `V2`), and one depot (`D`, corresponding to index $0$).

All demands and capacities are expressed in kilograms ($\text{kg}$), distances in kilometers ($\text{km}$), and monetary values in Brazilian Reais ($\text{BRL}$, corresponding to `R$` in the Portuguese SRS).

### 13.1 Vehicles ($K = \{\text{V1}, \text{V2}\}$)

| Vehicle ($k$) | Capacity $Q_k$ ($\text{kg}$) | Fixed Cost $f_k$ ($\text{BRL}$) | Variable Cost $c_k$ ($\text{BRL/km}$) |
|---|---:|---:|---:|
| `V1` | $500$ | $100.00$ | $2.00$ |
| `V2` | $300$ | $60.00$ | $1.50$ |
| **Fleet Total** | **$800$** | — | — |

### 13.2 Deliveries ($N = \{\text{C1}, \text{C2}, \text{C3}, \text{C4}, \text{C5}\}$)

| Delivery ($i$) | Demand $q_i$ ($\text{kg}$) |
|---|---:|
| `C1` | $120$ |
| `C2` | $180$ |
| `C3` | $100$ |
| `C4` | $150$ |
| `C5` | $90$ |
| **Total Demand** | **$640$** |

Notice that total demand ($640\text{ kg}$) exceeds the capacity of either individual vehicle ($\max_k Q_k = 500\text{ kg}$), but is within total fleet capacity ($800\text{ kg}$). Consequently, serving all five deliveries strictly requires mobilizing **both** vehicles.

### 13.3 Directed Distance Matrix ($d_{ij}$, in $\text{km}$)

Rows represent origins ($i$) and columns represent destinations ($j$).

| Origin \ Destination | `D` | `C1` | `C2` | `C3` | `C4` | `C5` |
|---|---:|---:|---:|---:|---:|---:|
| **`D`** | $0$ | $4$ | $6$ | $9$ | $8$ | $5$ |
| **`C1`** | $4$ | $0$ | $3$ | $7$ | $9$ | $8$ |
| **`C2`** | $6$ | $3$ | $0$ | $4$ | $8$ | $9$ |
| **`C3`** | $9$ | $7$ | $4$ | $0$ | $3$ | $7$ |
| **`C4`** | $8$ | $9$ | $8$ | $5$ | $0$ | $4$ |
| **`C5`** | $5$ | $8$ | $9$ | $7$ | $4$ | $0$ |

#### Structural Properties Audited on This Synthetic Matrix

1. **Intentional asymmetry:** There is exactly one asymmetric pair:
   $$d_{\text{C3}, \text{C4}} = 3\text{ km} \neq 5\text{ km} = d_{\text{C4}, \text{C3}}$$
   All other pairs satisfy $d_{ij} = d_{ji}$. This directly tests orientation sensitivity in directed routing.
2. **Single triangle-inequality violation:** Checking all ordered triples $(i, j, l)$ reveals exactly one violation of the triangle inequality in this synthetic matrix:
   $$d_{\text{C2}, \text{C4}} = 8\text{ km} > d_{\text{C2}, \text{C3}} + d_{\text{C3}, \text{C4}} = 4 + 3 = 7\text{ km}$$
   This does **not** violate any assumption of the MILP formulation (and neither the optimal all-served solution nor the optimal single-omission solutions traverse arc `C2 → C4`), so the matrix is preserved unchanged for continuity with prior project benchmarks. In production matrices obtained from shortest-path road routing (OSRM/GraphHopper), the triangle inequality holds automatically.

---

## 14. Reference Optimal Solution and Detailed Cost Breakdown

Under mandatory fulfillment ($M = N$, i.e., all five deliveries served), the proven global minimum operational cost is **$\text{BRL } 221.50$**.

### 14.1 Primary Reference Optimal Solution

#### Vehicle `V1`
- **Route:** `D → C3 → C4 → C5 → D` *(unique optimal orientation for `{C3, C4, C5}`)*
- **Active arc variables:** $x_{\text{D},\text{C3},\text{V1}} = x_{\text{C3},\text{C4},\text{V1}} = x_{\text{C4},\text{C5},\text{V1}} = x_{\text{C5},\text{D},\text{V1}} = 1$; $y_{\text{V1}} = 1$.
- **Load:** $100 + 150 + 90 = 340\text{ kg} \le 500\text{ kg}$ ($68.0\%$ utilization).
- **Distance:** $d_{\text{D},\text{C3}} + d_{\text{C3},\text{C4}} + d_{\text{C4},\text{C5}} + d_{\text{C5},\text{D}} = 9 + 3 + 4 + 5 = 21\text{ km}$.
- **Variable cost:** $21 \times 2.00 = \text{BRL } 42.00$.
- **Fixed cost:** $\text{BRL } 100.00$.
- **Vehicle `V1` total:** **$\text{BRL } 142.00$**.

#### Vehicle `V2`
- **Route:** `D → C1 → C2 → D` *(symmetric optimal twin: `D → C2 → C1 → D`)*
- **Active arc variables:** $x_{\text{D},\text{C1},\text{V2}} = x_{\text{C1},\text{C2},\text{V2}} = x_{\text{C2},\text{D},\text{V2}} = 1$; $y_{\text{V2}} = 1$.
- **Load:** $120 + 180 = 300\text{ kg} \le 300\text{ kg}$ ($100.0\%$ utilization).
- **Distance:** $d_{\text{D},\text{C1}} + d_{\text{C1},\text{C2}} + d_{\text{C2},\text{D}} = 4 + 3 + 6 = 13\text{ km}$.
- **Variable cost:** $13 \times 1.50 = \text{BRL } 19.50$.
- **Fixed cost:** $\text{BRL } 60.00$.
- **Vehicle `V2` total:** **$\text{BRL } 79.50$**.

#### Consolidated Cost Summary

| Cost Component | `V1` | `V2` | Combined Total |
|---|---:|---:|---:|
| Variable travel cost | $\text{BRL } 42.00$ | $\text{BRL } 19.50$ | $\text{BRL } 61.50$ |
| Fixed vehicle cost | $\text{BRL } 100.00$ | $\text{BRL } 60.00$ | $\text{BRL } 160.00$ |
| Unserved delivery penalties | — | — | $\text{BRL } 0.00$ |
| **Total Operational Cost** | **$\text{BRL } 142.00$** | **$\text{BRL } 79.50$** | **$\text{BRL } 221.50$** |

- **Total distance:** $21 + 13 = 34\text{ km}$.
- **Fleet capacity utilization:** $640 / 800 = 80.0\%$.
- **Unserved deliveries:** none ($u_i = 0 \; \forall i \in N$).

### 14.2 Explicit Auxiliary Variable Values ($z_{ik}$ and $L_{ik}$)

One valid assignment of the auxiliary variables (corresponding to exact cumulative loads) is:

| Delivery ($i$) | $z_{i,\text{V1}}$ | $L_{i,\text{V1}}$ ($\text{kg}$) | $z_{i,\text{V2}}$ | $L_{i,\text{V2}}$ ($\text{kg}$) | $u_i$ |
|---|---:|---:|---:|---:|---:|
| `C1` | $0$ | $0$ | $1$ | $120$ | $0$ |
| `C2` | $0$ | $0$ | $1$ | $300$ | $0$ |
| `C3` | $1$ | $100$ | $0$ | $0$ | $0$ |
| `C4` | $1$ | $250$ | $0$ | $0$ | $0$ |
| `C5` | $1$ | $340$ | $0$ | $0$ | $0$ |

*(Note: As explained in Section 11.4, $L_{i,\text{V2}}$ is uniquely pinned to $(120, 300)$ because `V2` operates at $100\%$ capacity, whereas $L_{i,\text{V1}}$ has $160\text{ kg}$ of slack and could equally take shifted feasible values such as $(200, 350, 500)$.)*

### 14.3 Multiplicity of Optimal Solutions (Symmetry Note)

There are **two distinct global optima tied at $\text{BRL } 221.50$**:
- **Optimum A:** `V1: D → C3 → C4 → C5 → D` and `V2: D → C1 → C2 → D`.
- **Optimum B:** `V1: D → C3 → C4 → C5 → D` and `V2: D → C2 → C1 → D`.

Because all distances among $\{\text{D}, \text{C1}, \text{C2}\}$ are symmetric, reversing `V2`'s route preserves its $13\text{ km}$ length ($6 + 3 + 4 = 13\text{ km}$). Conversely, reversing `V1`'s route to `D → C5 → C4 → C3 → D` increases its distance from $21\text{ km}$ to $5 + 4 + 5 + 9 = 23\text{ km}$ ($\text{BRL } 146.00$) due to $d_{\text{C4},\text{C3}} = 5 > 3 = d_{\text{C3},\text{C4}}$, making `V1`'s orientation strictly unique.

---

## 15. Feasibility, Optimality Verification, and Penalty Sensitivity Analysis

> [!IMPORTANT]
> **Scope of verification claims:** All numerical optimality conclusions, break-even thresholds, and rankings in this section are **proven properties of the specific synthetic reference instance (Section 13)** under the exact stated conditions. They must not be generalized as universal properties of arbitrary HVRP instances; general properties of the mathematical model (such as subtour elimination and constraint validity) were established symbolically in Sections 9–11.

### 15.1 Exact Enumeration Procedure (All Deliveries Served: $M = N$)

Because the reference instance has only $n = 5$ deliveries and $v = 2$ vehicles, global optimality can be verified exactly by **complete enumeration** over the entire feasible solution space without relying on heuristics:

1. **Partition enumeration:** Generate all $2^5 = 32$ subsets $S_{\text{V1}} \subseteq N$ assigned to `V1`, with the complement $S_{\text{V2}} = N \setminus S_{\text{V1}}$ assigned to `V2`.
2. **Capacity filtering:** Retain every partition $(S_{\text{V1}}, S_{\text{V2}})$ satisfying $\sum_{i \in S_{\text{V1}}} q_i \le 500$ and $\sum_{i \in S_{\text{V2}}} q_i \le 300$. Equivalently, since $\sum_{i \in N} q_i = 640$, a partition is feasible if and only if $140 \le \sum_{i \in S_{\text{V2}}} q_i \le 300$. Exactly **11 of the 32 partitions** satisfy this condition.
3. **Exact Asymmetric TSP per vehicle:** For each feasible partition and each vehicle $k \in \{\text{V1}, \text{V2}\}$, evaluate all $|S_k|!$ directed visit permutations (at most $4! = 24$ per vehicle) to find the exact minimum directed tour length $D_k^*(S_k)$ and vehicle cost $f_k + c_k D_k^*(S_k)$.
4. **Global comparison:** Sum the exact vehicle costs across all 11 feasible partitions.

#### Complete Enumeration Table — All 11 Feasible Partitions ($M = N$)

| Rank | $S_{\text{V1}}$ (Load) | Optimal Route(s) for `V1` | Dist. `V1` | Cost `V1` | $S_{\text{V2}}$ (Load) | Optimal Route(s) for `V2` | Dist. `V2` | Cost `V2` | Total Dist. | **Total Cost** |
|---:|---|---|---:|---:|---|---|---:|---:|---:|---:|
| **1** | `{C3, C4, C5}` ($340\text{ kg}$) | `D→C3→C4→C5→D` | $21\text{ km}$ | $142.00$ | `{C1, C2}` ($300\text{ kg}$) | `D→C1→C2→D` or rev. | $13\text{ km}$ | $79.50$ | $34\text{ km}$ | **$\text{BRL } 221.50$** |
| 2 | `{C1, C3, C4, C5}` ($460\text{ kg}$) | `D→C1→C3→C4→C5→D` | $23\text{ km}$ | $146.00$ | `{C2}` ($180\text{ kg}$) | `D→C2→D` | $12\text{ km}$ | $78.00$ | $35\text{ km}$ | $\text{BRL } 224.00$ |
| 3 | `{C1, C2, C3}` ($400\text{ kg}$) | `D→C1→C2→C3→D` or rev. | $20\text{ km}$ | $140.00$ | `{C4, C5}` ($240\text{ kg}$) | `D→C4→C5→D` or rev. | $17\text{ km}$ | $85.50$ | $37\text{ km}$ | $\text{BRL } 225.50$ |
| 4 | `{C2, C3, C4}` ($430\text{ kg}$) | `D→C2→C3→C4→D` | $21\text{ km}$ | $142.00$ | `{C1, C5}` ($210\text{ kg}$) | `D→C1→C5→D` or rev. | $17\text{ km}$ | $85.50$ | $38\text{ km}$ | $\text{BRL } 227.50$ |
| 5 | `{C1, C2, C3, C5}` ($490\text{ kg}$) | `D→C1→C2→C3→C5→D` or rev. | $23\text{ km}$ | $146.00$ | `{C4}` ($150\text{ kg}$) | `D→C4→D` | $16\text{ km}$ | $84.00$ | $39\text{ km}$ | $\text{BRL } 230.00$ |
| 6 | `{C1, C2, C5}` ($390\text{ kg}$) | `D→C1→C2→C5→D` or rev. | $21\text{ km}$ | $142.00$ | `{C3, C4}` ($250\text{ kg}$) | `D→C3→C4→D` | $20\text{ km}$ | $90.00$ | $41\text{ km}$ | $\text{BRL } 232.00$ |
| 7 | `{C1, C4, C5}` ($360\text{ kg}$) | `D→C1→C4→C5→D` or rev. | $22\text{ km}$ | $144.00$ | `{C2, C3}` ($280\text{ kg}$) | `D→C2→C3→D` or rev. | $19\text{ km}$ | $88.50$ | $41\text{ km}$ | $\text{BRL } 232.50$ |
| 8 | `{C1, C3, C4}` ($370\text{ kg}$) | `D→C1→C3→C4→D` | $22\text{ km}$ | $144.00$ | `{C2, C5}` ($270\text{ kg}$) | `D→C2→C5→D` or rev. | $20\text{ km}$ | $90.00$ | $42\text{ km}$ | $\text{BRL } 234.00$ |
| 9 | `{C2, C3, C5}` ($370\text{ kg}$) | `D→C2→C3→C5→D` or rev. | $22\text{ km}$ | $144.00$ | `{C1, C4}` ($270\text{ kg}$) | `D→C1→C4→D` or rev. | $21\text{ km}$ | $91.50$ | $43\text{ km}$ | $\text{BRL } 235.50$ |
| 10 | `{C2, C4, C5}` ($420\text{ kg}$) | `D→C2→C4→C5→D` or rev. | $23\text{ km}$ | $146.00$ | `{C1, C3}` ($220\text{ kg}$) | `D→C1→C3→D` or rev. | $20\text{ km}$ | $90.00$ | $43\text{ km}$ | $\text{BRL } 236.00$ |
| 11 | `{C1, C2, C4}` ($450\text{ kg}$) | `D→C1→C2→C4→D` or rev. | $23\text{ km}$ | $146.00$ | `{C3, C5}` ($190\text{ kg}$) | `D→C3→C5→D` or rev. | $21\text{ km}$ | $91.50$ | $44\text{ km}$ | $\text{BRL } 237.50$ |

**Verification result:**
- **Condition:** All five deliveries are served ($u_i = 0 \; \forall i \in N$).
- **Proven conclusion:** **$\text{BRL } 221.50$ is the global optimum** (achieved by Rank 1, with two symmetric orientations for `V2`). The second-best feasible partition costs $\text{BRL } 224.00$ (gap of $\text{BRL } 2.50$), and the previously noted alternative of $\text{BRL } 225.50$ is Rank 3.
- **Feasibility check against MILP Constraints (2)–(13):** Every constraint—including strengthened capacity (3), MTZ bounds (8), and strengthened MTZ progression (9)—was verified explicitly on both optimal solutions (Optimum A and Optimum B).

### 15.2 Verification of Leaving `C2` Unserved and Break-Even Analysis

Consider the scenario in which **`C2` is optional** and the remaining four deliveries are mandatory:

$$M = \{\text{C1}, \text{C3}, \text{C4}, \text{C5}\}$$

If `C2` is left unserved ($u_{\text{C2}} = 1$), the remaining demand is $120 + 100 + 150 + 90 = 460\text{ kg} \le Q_{\text{V1}} = 500\text{ kg}$. Exhaustively enumerating all $2^4 = 16$ assignments of $\{\text{C1}, \text{C3}, \text{C4}, \text{C5}\}$ between `V1` and `V2` yields **11 capacity-feasible partitions**. The top three are:

| Rank | `V1` Route (Load, Dist., Cost) | `V2` Route (Load, Dist., Cost) | Operational Cost (excl. $p_{\text{C2}}$) |
|---:|---|---|---:|
| **1** | `D→C1→C3→C4→C5→D` ($460\text{ kg}$, $23\text{ km}$, $\text{BRL } 146.00$) | Unused ($0\text{ kg}$, $0\text{ km}$, $\text{BRL } 0.00$) | **$\text{BRL } 146.00$** |
| 2 | `D→C3→C4→C5→D` ($340\text{ kg}$, $21\text{ km}$, $\text{BRL } 142.00$) | `D→C1→D` ($120\text{ kg}$, $8\text{ km}$, $\text{BRL } 72.00$) | $\text{BRL } 214.00$ |
| 3 | `D→C1→C3→C4→D` ($370\text{ kg}$, $22\text{ km}$, $\text{BRL } 144.00$) | `D→C5→D` ($90\text{ kg}$, $10\text{ km}$, $\text{BRL } 75.00$) | $\text{BRL } 219.00$ |

Among all $4! = 24$ permutations for `V1` serving $\{\text{C1}, \text{C3}, \text{C4}, \text{C5}\}$, `D → C1 → C3 → C4 → C5 → D` ($4 + 7 + 3 + 4 + 5 = 23\text{ km}$) is the **unique** shortest directed tour (its reverse `D → C5 → C4 → C3 → C1 → D` is $25\text{ km}$ / $\text{BRL } 150.00$ due to $d_{\text{C4},\text{C3}} = 5 > 3$).

**Break-even proof (valid under $M = \{\text{C1}, \text{C3}, \text{C4}, \text{C5}\}$):**
- Best cost serving all 5 deliveries: $\text{BRL } 221.50$.
- Best cost leaving `C2` unserved: $146.00 + p_{\text{C2}}$.
- Setting $146.00 + p_{\text{C2}} = 221.50$ yields the exact global break-even threshold:
  $$p_{\text{C2}}^* = \text{BRL } 75.50$$
  - If $p_{\text{C2}} > 75.50$: serving all 5 deliveries is strictly optimal.
  - If $p_{\text{C2}} < 75.50$: omitting `C2` and idling `V2` is strictly optimal.
  - If $p_{\text{C2}} = 75.50$: both solutions tie at $\text{BRL } 221.50$.

### 15.3 Complete Single-Delivery Omission and Uniform Penalty Sensitivity ($M = \emptyset$)

To understand how the model behaves when **all deliveries are optional** ($M = \emptyset$), we exhaustively enumerated all $3^5 = 243$ assignments of the five deliveries to $\{\text{V1}, \text{V2}, \text{Unserved}\}$.

#### Single-Delivery Omission Comparison (Exactly 1 Delivery Unserved)

| Omitted Delivery | Remaining Demand | Min. Operational Cost | Savings vs. $\text{BRL } 221.50$ | Optimal Routes |
|---|---:|---:|---:|---|
| `C1` ($120\text{ kg}$) | $520\text{ kg}$ (needs 2 veh.) | $\text{BRL } 217.00$ | $\text{BRL } 4.50$ | `V1: D→C2→C3→C4→D` ($\text{BRL } 142.00$); `V2: D→C5→D` ($\text{BRL } 75.00$) |
| **`C2` ($180\text{ kg}$)** | **$460\text{ kg}$ (fits in `V1`)** | **$\text{BRL } 146.00$** | **$\text{BRL } 75.50$** | **`V1: D→C1→C3→C4→C5→D` ($\text{BRL } 146.00$); `V2`: unused** |
| `C3` ($100\text{ kg}$) | $540\text{ kg}$ (needs 2 veh.) | $\text{BRL } 211.50$ | $\text{BRL } 10.00$ | `V1: D→C1→C2→D` ($\text{BRL } 126.00$); `V2: D→C4→C5→D` ($\text{BRL } 85.50$) |
| **`C4` ($150\text{ kg}$)** | **$490\text{ kg}$ (fits in `V1`)** | **$\text{BRL } 146.00$** | **$\text{BRL } 75.50$** | **`V1: D→C1→C2→C3→C5→D` or rev. ($\text{BRL } 146.00$); `V2`: unused** |
| `C5` ($90\text{ kg}$) | $550\text{ kg}$ (needs 2 veh.) | $\text{BRL } 214.00$ | $\text{BRL } 7.50$ | `V1: D→C2→C3→C4→D` ($\text{BRL } 142.00$); `V2: D→C1→D` ($\text{BRL } 72.00$) |

> [!NOTE]
> **Structural insight from this instance:** Omitting `C2` or `C4` produces a dramatic, step-function drop in operational cost ($\text{BRL } 75.50$) compared to omitting `C1`, `C3`, or `C5` ($\text{BRL } 4.50$–$10.00$). The reason is discrete fleet sizing: only omitting a delivery with demand $\ge 140\text{ kg}$ reduces total demand to $\le 500\text{ kg}$, allowing `V1` to absorb all remaining deliveries alone and eliminating `V2`'s fixed cost ($\text{BRL } 60.00$) plus its travel cost.

#### Uniform Penalty Regimes ($M = \emptyset$, $p_i = p \; \forall i \in N$)

Across all $r \in \{0, 1, 2, 3, 4, 5\}$ unserved deliveries, the minimum operational cost $C_{\text{op}}^*(r)$ is:

| Unserved Count ($r$) | Best Omitted Subset(s) | Min. Operational Cost $C_{\text{op}}^*(r)$ | Total Cost $C_{\text{op}}^*(r) + r \cdot p$ |
|---:|---|---:|---|
| $0$ | $\emptyset$ | $\text{BRL } 221.50$ | $221.50$ |
| $1$ | `{'C2'}` or `{'C4'}` (tied) | $\text{BRL } 146.00$ | $146.00 + p$ |
| $2$ | `{'C4', 'C5'}` | $\text{BRL } 140.00$ | $140.00 + 2p$ |
| $3$ | `{'C3', 'C4', 'C5'}` | $\text{BRL } 79.50$ | $79.50 + 3p$ |
| $4$ | `{'C2', 'C3', 'C4', 'C5'}` | $\text{BRL } 72.00$ | $72.00 + 4p$ |
| $5$ | All deliveries | $\text{BRL } 0.00$ | $5p$ |

Taking the lower envelope $\min_{r \in \{0,\dots,5\}} \bigl(C_{\text{op}}^*(r) + r \cdot p\bigr)$ yields **three exact optimal regimes** for the uniform penalty $p$:

- **$p > \text{BRL } 75.50$:** Serve all $5$ deliveries ($r = 0$, total cost $\text{BRL } 221.50$).
- **$\text{BRL } 36.50 < p < \text{BRL } 75.50$:** Omit exactly $1$ delivery — tie between omitting `C2` or `C4` ($r = 1$, total cost $146.00 + p$).
- **$p < \text{BRL } 36.50$:** Omit all $5$ deliveries ($r = 5$, total cost $5p$), since $5p < 146.00 + p \iff p < 36.50$ (and $r = 2, 3, 4$ are strictly dominated across all $p \ge 0$).
- **Boundary points:** At $p = 75.50$, $r = 0$ and $r = 1$ tie at $\text{BRL } 221.50$; at $p = 36.50$, $r = 1$ and $r = 5$ tie at $\text{BRL } 182.50$.

This demonstrates why **penalty calibration is critical** in economic optimization mode: setting $p$ below the average per-delivery cost of the cheapest single-vehicle tour can cause the solver to leave the entire fleet idle.

---

## 16. Pending Decisions, Open Questions, and Recommendations for SRS Alignment

### 16.1 Unresolved Domain and Modeling Decisions

The following decisions are intentionally left open and must not be hard-coded with arbitrary defaults until formally decided:

1. **Default penalty policy for $p_i$:** How should penalties be configured in the product (e.g., manual per-delivery value, scenario-wide default, formula proportional to demand $q_i$, or automatic high-penalty mode for soft feasibility)? No default value is assumed here.
2. **Delivery priorities (`RF-DEL-004`):** The SRS requires storing a priority per delivery, and Section 14 flags its effect on optimization as pending. It remains to be defined whether priority tiers map to membership in $M$, scale the penalty parameter $p_i$, or induce a lexicographic/multi-objective hierarchy.
3. **Tie-breaking policy:** As demonstrated in Section 14.3 and Section 15.3, distinct routes (e.g., reversed symmetric tours or omitting `C2` vs. `C4`) can have identical total cost. A deterministic tie-breaking policy (e.g., minimizing total distance, balancing vehicle utilization, or canonical ID ordering) should be defined prior to automated regression testing.
4. **Infeasibility diagnostics (Mandatory Mode):** When $M = N$ (or $M \neq \emptyset$) is infeasible, define what diagnostic information the optimization engine should return (e.g., whether total mandatory demand exceeds fleet capacity, which deliveries exceed $\max_k Q_k$, or a suggested fallback run in economic mode).
5. **Solver scaling and optimality gap target:** While exact MILP solvers solve small instances to proven optimality, medium-to-large HVRP instances are $\mathcal{NP}$-hard and will rely on Google OR-Tools' metaheuristics (`RoutingModel`) with configurable time limits. Quantitative runtime and solution-quality targets (SRS Section 14) remain to be defined.

### 16.2 Recommendations for Future SRS Updates

Do not treat the items below as retroactively modifying SRS v0.1; they are tracked recommendations for the next SRS revision:

| SRS Reference | Current State in SRS v0.1 | Recommended Update |
|---|---|---|
| **`RD-011`** (p. 13) | States unserved deliveries occur only when constraints/resources prevent inclusion in a feasible solution | Expand wording to explicitly cover both **capacity-driven omission** and **economic (penalty-driven) omission** of optional deliveries, alongside mandatory fulfillment mode ($M = N$) |
| **Section 14 — Asymmetric distances** (p. 20) | Listed as an open item (*"Definição do tratamento de distâncias assimétricas"*) | Review and close as consolidated: the mathematical model formally adopts directed asymmetric distance matrices ($d_{ij} \neq d_{ji}$) |
| **`RF-DEL-002`** (p. 9) | Requires *"valor positivo"* for delivery demand | Confirm explicitly that *"estritamente positivo ($q_i > 0$)"* is enforced in validation, noting its direct dependency for load-based MTZ subtour elimination |
| **Section 14 — Delivery priorities** (p. 19) | Listed as an open item | Formalize how `RF-DEL-004` maps onto $M$ and/or $p_i$ before implementing domain entities |
| **Referências** (p. 21) | Empty section in v0.1 | Populate with the canonical VRP/HVRP literature and technical documentation listed in Section 17 |
| **Development Roadmap** (SRS Section 13.4 vs. Project Context Section 10) | SRS orders Mathematical Modeling before Domain Modeling; Project Context orders Domain Modeling before Mathematical Modeling | Align sequence across project documents (current progress follows the SRS order: requirements $\to$ mathematical modeling $\to$ domain modeling) |

---

## 17. References

1. **Dantzig, G. B., & Ramser, J. H. (1959).** The Truck Dispatching Problem. *Management Science*, 6(1), 80–91.
2. **Miller, C. E., Tucker, A. W., & Zemlin, R. A. (1960).** Integer Programming Formulation of Traveling Salesman Problems. *Journal of the Association for Computing Machinery (JACM)*, 7(4), 326–329.
3. **Gavish, B., & Graves, S. C. (1978).** *The Travelling Salesman Problem and Related Problems*. Working Paper OR 078-78, Operations Research Center, Massachusetts Institute of Technology.
4. **Golden, B., Assad, A., Levy, L., & Gheysens, F. (1984).** The Fleet Size and Mix Vehicle Routing Problem. *Computers & Operations Research*, 11(1), 49–66.
5. **Desrochers, M., & Laporte, G. (1991).** Improvements and extensions to the Miller–Tucker–Zemlin subtour elimination constraints. *Operations Research Letters*, 10(1), 27–36.
6. **Baldacci, R., Battarra, M., & Vigo, D. (2008).** Routing a Heterogeneous Fleet of Vehicles. In B. Golden, S. Raghavan, & E. Wasil (Eds.), *The Vehicle Routing Problem: Latest Advances and New Challenges* (pp. 3–27). Springer.
7. **Toth, P., & Vigo, D. (Eds.). (2014).** *Vehicle Routing: Problems, Methods, and Applications* (2nd ed.). MOS-SIAM Series on Optimization, Society for Industrial and Applied Mathematics (SIAM).
8. **Google OR-Tools Documentation.** *Vehicle Routing Problem (VRP) & Routing Library*. Available at: https://developers.google.com/optimization/routing
