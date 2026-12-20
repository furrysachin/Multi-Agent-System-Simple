from travel_planner.graph_topology import RESEARCH_AGENTS, add_travel_workflow_edges


class RecordingGraph:
    def __init__(self):
        self.edges = []

    def add_edge(self, source, destination):
        self.edges.append((source, destination))


def test_research_agents_fan_out_then_join_before_budget_and_writing():
    graph = RecordingGraph()
    add_travel_workflow_edges(graph, "END")

    fan_out = {(source, destination) for source, destination in graph.edges if source == "request_analyzer"}
    assert fan_out == {("request_analyzer", name) for name in RESEARCH_AGENTS}

    fan_in = [edge for edge in graph.edges if isinstance(edge[0], list)]
    assert fan_in == [(list(RESEARCH_AGENTS), "budget_agent")]
    assert ("budget_agent", "final_agent") in graph.edges
    assert ("final_agent", "verification_agent") in graph.edges
    assert ("verification_agent", "END") in graph.edges


def test_budget_agent_is_not_part_of_parallel_research_fan_out():
    assert "budget_agent" not in RESEARCH_AGENTS


def test_each_live_provider_domain_has_its_own_specialist_node():
    assert set(RESEARCH_AGENTS) == {
        "flight_agent",
        "accommodation_agent",
        "transport_agent",
        "food_agent",
        "sightseeing_agent",
        "weather_agent",
        "route_agent",
    }
    assert "free_provider_agent" not in RESEARCH_AGENTS
