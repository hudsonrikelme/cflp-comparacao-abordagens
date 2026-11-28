def select_next_assignment(assignments: List[List[int]], remaining_customers: List[int], remaining_capacities: List[int], customer_demands: List[int], assignment_costs: List[List[int]], facility_opening_costs: List[int], open_facilities: List[bool]) -> Tuple[int, int]:
    """
    Constructive heuristic for the Capacitated Facility Location Problem.
    Assigns the next customer to a facility with available capacity and low cost.
    The total cost is the sum of the assignment costs plus the opening cost of every facility used at least once.
    The caller ships min(customer_demands[customer], remaining_capacities[facility]) units, so a customer whose demand exceeds the chosen facility capacity stays in the list with a reduced demand and is served again later.

    Args:
        assignments: Current assignments of customers to facilities.
        remaining_customers: List of customer indices whose demand is not yet fully met.
        remaining_capacities: Remaining capacities of facilities.
        customer_demands: Demand still unmet for each customer.
        assignment_costs: 2D list of unit assignment costs (facility-to-customer).
        facility_opening_costs: Fixed cost charged the first time a facility is used.
        open_facilities: Whether each facility is already open, meaning its opening cost is already paid.

    Returns:
        A tuple containing:
        - The selected customer index.
        - The selected facility index (or None if no feasible assignment exists).
    """
    unique_customers = []
    seen = set()

    for customer in remaining_customers:
        if customer in seen:
            continue
        if 0 <= customer < len(customer_demands):
            if customer_demands[customer] > 0:
                unique_customers.append(customer)
                seen.add(customer)

    if not unique_customers:
        return None, None

    total_demand = max(
        1,
        sum(customer_demands[customer] for customer in unique_customers)
    )

    facilities = []
    for facility, capacity in enumerate(remaining_capacities):
        if capacity <= 0:
            continue
        if facility >= len(assignment_costs):
            continue
        if facility >= len(facility_opening_costs):
            continue
        if facility >= len(open_facilities):
            continue

        anticipated_volume = max(1, min(capacity, total_demand))
        opening_share = 0.0

        if not open_facilities[facility]:
            opening_share = (
                float(facility_opening_costs[facility]) /
                float(anticipated_volume)
            )

        facilities.append((facility, capacity, opening_share))

    if not facilities:
        return None, None

    customer_records = []

    for customer in unique_customers:
        demand = customer_demands[customer]
        options = []

        for facility, capacity, opening_share in facilities:
            if customer >= len(assignment_costs[facility]):
                continue

            shipped = min(demand, capacity)
            if shipped <= 0:
                continue

            unit_cost = float(assignment_costs[facility][customer])
            landed_cost = unit_cost + opening_share
            demand_fit = float(shipped) / float(max(1, demand))
            capacity_fit = float(shipped) / float(max(1, capacity))

            options.append({
                "facility": facility,
                "landed_cost": landed_cost,
                "assignment_cost": unit_cost,
                "demand_fit": demand_fit,
                "capacity_fit": capacity_fit,
            })

        if not options:
            continue

        options.sort(
            key=lambda option: (
                option["landed_cost"],
                option["assignment_cost"],
                -option["demand_fit"],
                -option["capacity_fit"],
                option["facility"],
            )
        )

        best = options[0]
        best_cost = best["landed_cost"]

        if len(options) > 1:
            second_cost = options[1]["landed_cost"]
            regret = max(0.0, second_cost - best_cost)
            relative_regret = regret / max(1.0, abs(best_cost))
        else:
            relative_regret = 1.0

        urgency = float(demand) / float(total_demand)
        flexibility_pressure = 1.0 / float(len(options))

        scarcity_priority = (
            2.0 * flexibility_pressure +
            urgency +
            relative_regret
        )

        customer_records.append(
            (
                -scarcity_priority,
                best_cost,
                -best["demand_fit"],
                -best["capacity_fit"],
                best["assignment_cost"],
                best["facility"],
                customer,
            )
        )

    if not customer_records:
        return None, None

    customer_records.sort()
    selected = customer_records[0]

    return selected[6], selected[5]

