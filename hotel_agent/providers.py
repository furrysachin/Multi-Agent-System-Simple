"""Parallel hotel-source discovery adapters.

A provider must be authorized to access its source. Partner APIs should implement
the SearchProvider contract in a separate module and be loaded explicitly via
HOTEL_PROVIDER_MODULES. This module never reverse-engineers protected endpoints.
"""
from __future__ import annotations

import importlib
import os
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Protocol


class SearchProvider(Protocol):
    name: str

    def search(self, query: str) -> list[dict]:
        """Return source documents with at least a canonical http(s) URL."""


class TavilyDiscoveryProvider:
    """Public-web discovery only; snippets are not accepted as price evidence."""

    name = "tavily"

    def search(self, query: str) -> list[dict]:
        from tavily import TavilyClient

        key = os.getenv("TAVILY_API_KEY")
        if not key:
            raise RuntimeError("TAVILY_API_KEY missing")
        response = TavilyClient(api_key=key).search(
            query=query, search_depth="advanced", max_results=8
        )
        return [
            {
                "url": item.get("url"),
                "title": item.get("title"),
                "provider": self.name,
                "source_type": "web_discovery",
            }
            for item in response.get("results", [])
            if item.get("url")
        ]


class ProviderRegistry:
    """Runs all configured search providers concurrently and de-duplicates URLs."""

    def __init__(self, providers: list[SearchProvider], timeout_seconds: float = 18):
        self.providers = providers
        self.timeout_seconds = timeout_seconds
        self.last_diagnostics: list[dict] = []

    def search(self, query: str) -> list[dict]:
        if not self.providers:
            self.last_diagnostics = [{"status": "not_configured"}]
            return []

        results: list[dict] = []
        diagnostics: list[dict] = []
        pool = ThreadPoolExecutor(
            max_workers=min(8, len(self.providers)),
            thread_name_prefix="hotel-provider",
        )
        futures = {
            pool.submit(provider.search, query): provider
            for provider in self.providers
        }
        done, pending = wait(futures, timeout=self.timeout_seconds)
        for future in done:
            provider = futures[future]
            try:
                rows = future.result()
                count = 0
                for row in rows or []:
                    if not isinstance(row, dict):
                        continue
                    url = str(row.get("url") or "").strip()
                    if not url.startswith(("https://", "http://")):
                        continue
                    results.append({
                        **row,
                        "provider": row.get("provider") or provider.name,
                    })
                    count += 1
                diagnostics.append({
                    "provider": provider.name, "status": "success",
                    "results_count": count,
                })
            except Exception as exc:
                diagnostics.append({
                    "provider": provider.name, "status": "error",
                    "error_class": type(exc).__name__,
                })
        for future in pending:
            provider = futures[future]
            future.cancel()
            diagnostics.append({
                "provider": provider.name, "status": "timeout",
                "error_class": "ProviderTimeout",
            })
        pool.shutdown(wait=False, cancel_futures=True)

        unique: dict[str, dict] = {}
        for row in results:
            unique.setdefault(row["url"].rstrip("/").casefold(), row)
        self.last_diagnostics = diagnostics
        return list(unique.values())


def load_provider_plugins() -> list[SearchProvider]:
    """Load explicitly configured module:factory providers.

    Each factory must return an object with name and search(query). Keep
    generated/partner clients in local Python modules and credentials in .env.
    """
    configured = os.getenv("HOTEL_PROVIDER_MODULES", "").strip()
    providers: list[SearchProvider] = []
    for entry in filter(None, (part.strip() for part in configured.split(","))):
        module_name, separator, factory_name = entry.partition(":")
        if not separator or not module_name or not factory_name:
            raise ValueError("HOTEL_PROVIDER_MODULES entries must be module:factory")
        factory = getattr(importlib.import_module(module_name), factory_name)
        provider = factory()
        if not getattr(provider, "name", None) or not callable(getattr(provider, "search", None)):
            raise TypeError(f"Invalid hotel provider plugin: {entry}")
        providers.append(provider)
    return providers


def build_provider_registry() -> ProviderRegistry:
    providers: list[SearchProvider] = [TavilyDiscoveryProvider()]
    providers.extend(load_provider_plugins())
    timeout = float(os.getenv("HOTEL_PROVIDER_TIMEOUT_SECONDS", "18"))
    return ProviderRegistry(providers, timeout_seconds=max(1, min(timeout, 60)))
