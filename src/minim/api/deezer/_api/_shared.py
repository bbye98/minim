from __future__ import annotations

from typing import TYPE_CHECKING

from ...._types import COLLECTION_TYPES
from ...._utility import validate_number
from ..._shared import ResourceAPI

if TYPE_CHECKING:
    from typing import Any

    from ...._types import Collection
    from .. import DeezerAPIClient


class DeezerResourceAPI(ResourceAPI):
    """
    Base class for Deezer API resource endpoint groups.
    """

    _client: DeezerAPIClient

    __slots__ = ()

    @staticmethod
    def _prepare_deezer_ids(
        deezer_ids: int | str | Collection[int | str], /
    ) -> tuple[str, int]:
        """
        Validate, normalize, and serialize Deezer IDs.

        Parameters
        ----------
        deezer_ids : int, str, or Collection[int | str]; positional-only
            Deezer IDs.

        Returns
        -------
        deezer_ids : str
            Comma-separated string of Deezer IDs.

        num_ids : int
            Number of Deezer IDs.
        """
        if isinstance(deezer_ids, int):
            return str(deezer_ids), 1

        if isinstance(deezer_ids, str):
            return DeezerResourceAPI._prepare_deezer_ids(deezer_ids.split(","))

        DeezerResourceAPI._validate_deezer_ids(deezer_ids)
        return ",".join(str(deezer_id) for deezer_id in deezer_ids), len(
            deezer_ids
        )

    @staticmethod
    def _validate_deezer_ids(
        deezer_ids: int | str | Collection[int | str],
        /,
        *,
        recursive: bool = True,
    ) -> None:
        """
        Validate one or more Deezer IDs.

        Parameters
        ----------
        deezer_ids : int, str, or Collection[int | str]; positional-only
            Deezer IDs.

        recursive : bool; keyword-only; default: :code:`True`
            Whether to iterate over a collection of Deezer IDs.
        """
        if not isinstance(deezer_ids, int) and not deezer_ids:
            raise ValueError("At least one Deezer ID must be specified.")

        if isinstance(deezer_ids, str):
            if recursive:
                DeezerResourceAPI._validate_deezer_ids(deezer_ids.split(","))
            elif not (
                deezer_ids.lstrip("-").isdecimal() or deezer_ids == "me"
            ):
                raise ValueError(f"Invalid Deezer ID {deezer_ids!r}.")

        elif not isinstance(deezer_ids, int):
            if recursive:
                if not isinstance(deezer_ids, COLLECTION_TYPES):
                    raise TypeError(
                        "Deezer IDs must be provided as integers, "
                        "strings, or lists of integers and/or strings."
                    )

                for deezer_id in deezer_ids:
                    DeezerResourceAPI._validate_deezer_ids(
                        deezer_id, recursive=False
                    )
            else:
                raise ValueError(f"Invalid Deezer ID {deezer_ids!r}.")

    def _request_resource_relationship(
        self,
        method: str,
        resource_type: str,
        resource_id: int | str,
        relationship: str | None = None,
        /,
        *,
        limit: int | None = None,
        offset: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Get Deezer catalog information for a resource related to an
        item.

        Parameters
        ----------
        method : str
            HTTP method.

        resource_type : str; positional-only
            Resource type.

        resource_id : str; positional-only
            Deezer ID of the resource.

        relationship : str; positional-only
            Related resource type.

        limit : int; keyword-only; optional
            Maximum number of items to return.

            **Minimum value**: :code:`1`.

        offset : int; keyword-only; optional
            Index of the first item to return. Use with `limit` to get
            the next batch of items.

            **Minimum value**: :code:`0`.

        params : dict[str, Any]; keyword-only; optional
            Query parameters to include in the request. If not provided,
            an empty dictionary will be created.

            .. note::

               This `dict` is mutated in-place.

        Returns
        -------
        resource : dict[str, Any]
            Deezer metadata for the related resource.
        """
        self._validate_deezer_ids(resource_id, recursive=False)
        if params is None:
            params = {}
        if limit is not None:
            validate_number("limit", limit, int, lower_bound=1)
            params["limit"] = limit
        if offset is not None:
            validate_number("offset", offset, int, lower_bound=0)
            params["index"] = offset
        endpoint = f"{resource_type}/{resource_id}"
        if relationship is not None:
            endpoint += f"/{relationship}"
        return self._client._request(method, endpoint, params=params).json()
