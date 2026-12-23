"""Public facade for the Data Hub bounded context."""

from __future__ import annotations

from arp.db.origin_facts import copies_of, origin_facts
from arp.domains.data_hub.backbone import CodeView, DuplicateCode, MissingFile, import_backbone
from arp.domains.data_hub.backbone import lookup as lookup_backbone_code
from arp.domains.data_hub.changes import merge_companies, merge_preview, undo_change
from arp.domains.data_hub.library import collections as library_collections
from arp.domains.data_hub.library import document as library_document
from arp.domains.data_hub.library import hidden as library_hidden
from arp.domains.data_hub.library import intake as library_intake
from arp.domains.data_hub.library import passages as library_passages
from arp.domains.data_hub.library import search as library_search
from arp.domains.data_hub.portfolios import documents as portfolio_documents
from arp.domains.data_hub.portfolios import facts as portfolio_facts
from arp.domains.data_hub.portfolios import labels as portfolio_labels
from arp.domains.data_hub.portfolios import summary as portfolio_summary
from arp.domains.data_hub.portfolios.held_companies import HeldCompany, HeldOn, held_companies
from arp.domains.data_hub.portfolios.labels import UnknownPortfolio
from arp.domains.data_hub.semantic.action_executors import register_default_action_executors
from arp.domains.data_hub.semantic.actions import PostgresActionStore
from arp.domains.data_hub.semantic.facts import PostgresFactSource
from arp.domains.data_hub.semantic.holdings import PortfolioHoldingsSource
from arp.domains.data_hub.semantic.metric_source import PostgresMetricSource
from arp.domains.data_hub.semantic.operations import DataHubOperationsSource
from arp.domains.data_hub.semantic.resolver import PostgresEntityResolver, legacy_keys, stw_company_uuid
from arp.holdings import security_master
from arp.portfolio.climate.factors import ClimateFactors, climate_factors
from arp.publish.facts import PublishStore
from arp.publish.reader import facts_as_of
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.issuer_sectors import IssuerSectorStore
from arp.storage.portfolio_store_factory import build_portfolio_store
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

DOMAIN_NAME = "data_hub"

__all__ = [
    "DOMAIN_NAME",
    "ClimateFactors",
    "CodeView",
    "DuplicateCode",
    "DataHubOperationsSource",
    "HeldCompany",
    "HeldOn",
    "IdentifierMapStore",
    "IssuerSectorStore",
    "MissingFile",
    "PortfolioHoldingsSource",
    "PostgresPortfolioStore",
    "PostgresActionStore",
    "PostgresEntityResolver",
    "PostgresFactSource",
    "PostgresMetricSource",
    "PublishStore",
    "UnknownPortfolio",
    "build_portfolio_store",
    "climate_factors",
    "copies_of",
    "library_collections",
    "library_document",
    "library_hidden",
    "library_intake",
    "library_passages",
    "library_search",
    "facts_as_of",
    "held_companies",
    "import_backbone",
    "legacy_keys",
    "lookup_backbone_code",
    "merge_companies",
    "merge_preview",
    "origin_facts",
    "portfolio_documents",
    "portfolio_facts",
    "portfolio_labels",
    "portfolio_summary",
    "register_default_action_executors",
    "security_master",
    "stw_company_uuid",
    "undo_change",
]
