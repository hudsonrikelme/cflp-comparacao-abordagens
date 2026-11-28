template_program = '''
import numpy as np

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
    # Iterate over all remaining customers
    for customer in remaining_customers:
        # Iterate over all facilities to find the one with the lowest cost and available capacity
        min_cost = float('inf')
        selected_facility = None

        for facility in range(len(remaining_capacities)):
            if remaining_capacities[facility] > 0:
                # Cost of shipping as much as possible to this customer
                quantity = min(customer_demands[customer], remaining_capacities[facility])
                cost = assignment_costs[facility][customer] * quantity

                # Charge the opening cost only if the facility is not open yet
                if not open_facilities[facility]:
                    cost += facility_opening_costs[facility]

                if cost < min_cost:
                    min_cost = cost
                    selected_facility = facility

        # If a feasible facility is found, return the customer and facility
        if selected_facility is not None:
            return customer, selected_facility

    # If no feasible assignment is found, return None
    return None, None
'''

task_description = '''
Given facilities with opening costs and capacities, and customers with demands, iteratively assign customers to facilities while respecting capacity constraints and minimizing the total cost, which is the sum of the assignment costs and the opening costs of the used facilities. A customer demand may be split across several facilities. Design a novel algorithm to select the next assignment in each step.
'''