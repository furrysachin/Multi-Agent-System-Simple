from travel_planner.research import build_research_queries


def test_sightseeing_research_requires_exact_point_to_point_route_evidence():
    query = build_research_queries(
        origin="Pune",
        destination="Goa",
        dates="2027-01-05 to 2027-01-10",
        travelers=2,
    )["sightseeing"]

    assert "exact origin and destination points" in query
    assert "travel mode" in query
    assert "route provider" in query
    assert "source URL" in query
    assert "Distance/time not verified" in query


def test_sightseeing_research_forbids_general_knowledge_distance_estimates():
    query = build_research_queries(
        origin="Pune",
        destination="Goa",
        dates="2027-01-05 to 2027-01-10",
        travelers=2,
    )["sightseeing"]

    assert "never estimate a route from general knowledge" in query
    assert "city-centre geocodes" in query
    assert "never imply it is the accommodation" in query
