"""Hands versions of Argus projects to the Data Hub (spec data-hub, decision 27): the two domains do not know each other."""

from __future__ import annotations

from arp.config import Settings
from arp.core.auth import Principal
from arp.domains.argus.projects import datasets, store
from arp.domains.argus.projects.model import Project
from arp.domains.data_hub.states import released_values, views
from arp.domains.data_hub.states.released_values import HandedOver
from arp.domains.data_hub.states.store import DatasetHead, Person


def _handed_over(project: Project, dataset: datasets.Dataset) -> HandedOver:
    own = [value for value in dataset.values if value.calculation is None]  # what a calculation made stays in the project
    counts = dataset.counts.model_copy(update={"approved": dataset.counts.approved - (len(dataset.values) - len(own))})
    head = DatasetHead(project_id=project.project_id, project=project.name, addon_id=dataset.addon_id, year=dataset.year, version=dataset.version,
                       **counts.model_dump())  # fmt: skip
    return HandedOver(head=head, values=[value.model_dump(mode="json", exclude={"calculation"}) for value in own])


def take(project: Project, dataset: datasets.Dataset, user: Principal, settings: Settings) -> tuple[list[views.HubLoad], str]:
    """The loads and the name of the state that took the version in."""
    return released_values.take(settings.postgres_dsn, _handed_over(project, dataset), Person.of(user))


def received(settings: Settings) -> list[views.ReceivedDataset]:
    projects = {project.project_id: project for project in store.list_projects()}
    newest = [_handed_over(projects[project_id], dataset) for project_id, dataset in datasets.newest_datasets(settings) if project_id in projects]
    return released_values.received(settings.postgres_dsn, newest)
