from hotel_agent.providers import ProviderRegistry


class FakeProvider:
    def __init__(self,name,rows):
        self.name=name
        self.rows=rows

    def search(self,query):
        return self.rows


def test_registry_queries_multiple_sources_and_deduplicates_urls():
    registry=ProviderRegistry([
        FakeProvider("source_a",[
            {"url":"https://example.test/hotel","title":"Hotel A"},
        ]),
        FakeProvider("source_b",[
            {"url":"https://example.test/hotel/","title":"Duplicate"},
            {"url":"https://other.test/hotel","title":"Hotel B"},
        ]),
    ])
    results=registry.search("Goa hotels")
    assert len(results)==2
    assert {row["provider"] for row in results}=={"source_a","source_b"}
    assert len(registry.last_diagnostics)==2


def test_registry_records_provider_failure_without_failing_other_sources():
    class BrokenProvider:
        name="broken"
        def search(self,query):
            raise TimeoutError()

    registry=ProviderRegistry([
        BrokenProvider(),
        FakeProvider("working",[{"url":"https://working.test/hotel"}]),
    ])
    results=registry.search("Goa hotels")
    assert len(results)==1
    assert results[0]["provider"]=="working"
    assert any(item["status"]=="error" for item in registry.last_diagnostics)
