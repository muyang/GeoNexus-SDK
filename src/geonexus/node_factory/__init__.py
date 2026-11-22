"""Opt-in resource-to-node factory and governed execution helpers."""

from .callables import callable_resource
from .factory import FactoryNode, local_capacity
from .models import Inventory, ResourceSpec

__all__ = ["FactoryNode", "Inventory", "ResourceSpec", "local_capacity", "callable_resource"]
