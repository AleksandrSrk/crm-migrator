from abc import ABC, abstractmethod
from typing import Any


class BaseMapper(ABC):
    @abstractmethod
    def to_dto(self, data: dict) -> Any:
        pass
