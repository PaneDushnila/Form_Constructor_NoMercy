from typing import Literal

from pydantic import BaseModel, ConfigDict


class ClientErrorEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["runtime_error", "unhandled_rejection", "network_error"]
    area: Literal["forms", "editor", "public", "results", "auth", "profile", "other"]
    name: Literal[
        "Error",
        "TypeError",
        "RangeError",
        "ReferenceError",
        "SyntaxError",
        "URIError",
        "AggregateError",
        "DOMException",
        "ApiError",
        "Other",
    ]
