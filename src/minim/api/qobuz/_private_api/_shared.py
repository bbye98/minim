from __future__ import annotations

from typing import TYPE_CHECKING

from ...._types import COLLECTION_TYPES
from ...._utility import join_values, validate_number
from ..._shared import ResourceAPI

if TYPE_CHECKING:
    from typing import Any

    from ...._types import Collection
    from .. import PrivateQobuzAPIClient


class PrivateQobuzResourceAPI(ResourceAPI):
    """
    Base class for Qobuz API resource endpoint groups.
    """

    _RELATIONSHIPS: set[str]

    _client: PrivateQobuzAPIClient

    __slots__ = ()

    @staticmethod
    def _prepare_album_ids(album_ids: str | Collection[str], /) -> str:
        """
        Validate, normalize, and serialize Qobuz album IDs.

        Parameters
        ----------
        album_ids : str or Collection[str]; positional-only
            Qobuz IDs of the albums.

        Returns
        -------
        album_ids : str
            Comma-separated string of album IDs.
        """
        if isinstance(album_ids, str):
            return PrivateQobuzResourceAPI._prepare_album_ids(
                album_ids.strip().split(",")
            )

        if not isinstance(album_ids, COLLECTION_TYPES):
            raise TypeError(
                "Qobuz album IDs must be provided as integers, "
                "strings, or collections of integers and/or strings."
            )

        for album_id in album_ids:
            PrivateQobuzResourceAPI._validate_album_id(album_id)
        return ",".join(album_ids)

    @staticmethod
    def _prepare_comma_separated_values(
        parameter: str,
        values: str | Collection[str],
        /,
        allowed_values: set[str],
    ) -> str:
        """
        Validate, normalize, and serialize comma-separated values.

        Parameters
        ----------
        parameter : str; positional-only
            Name of the parameter being prepared.

        values : str or Collection[str]; positional-only
            Comma-separated values.

        allowed_values : set[str]; positional-only
            Allowed values for the parameter.

        Returns
        -------
        values : str
            Comma-separated string of values.
        """
        if isinstance(values, str):
            values = values.strip().split(",")
        for value in values:
            if value not in allowed_values:
                raise ValueError(
                    f"Invalid {parameter} {value!r}. Valid values: "
                    f"{join_values(allowed_values)}."
                )
        return ",".join(values)

    @staticmethod
    def _prepare_qobuz_ids(
        qobuz_ids: int | str | Collection[int | str], /, *, data_type: type
    ) -> list[int]:
        """
        Validate, normalize, and serialize or prepare a collection of
        Qobuz IDs.

        Parameters
        ----------
        qobuz_ids : int, str, or Collection[int | str]; positional-only
            Qobuz IDs.

        data_type : type; keyword-only
            Data type of the return value.

            **Valid values**: :code:`str`, :code:`list`,
            :code:`dict` (only for tracks).

        Returns
        -------
        qobuz_ids : str
            Comma-separated string or list of Qobuz IDs.
        """
        if isinstance(qobuz_ids, str):
            return PrivateQobuzResourceAPI._prepare_qobuz_ids(
                qobuz_ids.split(","), data_type=data_type
            )

        if data_type is str:
            if isinstance(qobuz_ids, int):
                return str(qobuz_ids)

            PrivateQobuzResourceAPI._validate_qobuz_ids(qobuz_ids)
            return ",".join(str(qobuz_id) for qobuz_id in qobuz_ids)

        elif data_type is list:
            if isinstance(qobuz_ids, int):
                return [qobuz_ids]

            PrivateQobuzResourceAPI._validate_qobuz_ids(qobuz_ids)
            return [int(qobuz_id) for qobuz_id in qobuz_ids]

        else:
            if isinstance(qobuz_ids, int):
                return [{"track_id": qobuz_ids}]

            PrivateQobuzResourceAPI._validate_qobuz_ids(qobuz_ids)
            return [{"track_id": qobuz_id} for qobuz_id in qobuz_ids]

    @staticmethod
    def _validate_album_id(album_id: str, /) -> None:
        """
        Validate a Qobuz album ID.

        Parameters
        ----------
        album_id : str; positional-only
            Qobuz album ID.
        """
        if not isinstance(album_id, str):
            raise TypeError("Qobuz album IDs must be strings.")

        if not album_id.isalnum():
            raise ValueError(
                f"Qobuz album ID {album_id!r} is not alphanumeric."
            )

    @staticmethod
    def _validate_qobuz_ids(
        qobuz_ids: int | str | Collection[int | str],
        /,
        *,
        recursive: bool = True,
    ) -> None:
        """
        Validate one or more Qobuz IDs.

        Parameters
        ----------
        qobuz_ids : int, str, or Collection[int | str]; positional-only
            Qobuz IDs.
        """
        if not isinstance(qobuz_ids, int) and not qobuz_ids:
            raise ValueError("At least one Qobuz ID must be specified.")

        if isinstance(qobuz_ids, str):
            if recursive:
                PrivateQobuzResourceAPI._validate_qobuz_ids(
                    qobuz_ids.split(",")
                )
            elif not qobuz_ids.isdecimal():
                raise ValueError(f"Invalid Qobuz ID {qobuz_ids!r}.")

        elif not isinstance(qobuz_ids, int):
            if recursive:
                if not isinstance(qobuz_ids, str | COLLECTION_TYPES):
                    raise TypeError(
                        "Qobuz IDs must be provided as integers, "
                        "strings, or lists of integers and/or strings."
                    )

                for qobuz_id in qobuz_ids:
                    PrivateQobuzResourceAPI._validate_qobuz_ids(
                        qobuz_id, recursive=False
                    )
            else:
                raise ValueError(f"Invalid Qobuz ID {qobuz_ids!r}.")

    @classmethod
    def _prepare_expand(
        cls,
        expand: str | Collection[str],
        /,
        *,
        relationships: set[str] | None = None,
    ) -> str:
        """
        Validate, normalize, and serialize related resources.

        Parameters
        ----------
        expand : str or Collection[str]; positional-only
            Related resources to include metadata for in the response.

        resources : set[str]; keyword-only; optional
            Valid related resources. If not specified,
            :code:`cls._RELATIONSHIPS` is used.

        Returns
        -------
        expand : str
            Comma-separated string of related resources to include
            metadata for.
        """
        if relationships is None:
            relationships = getattr(cls, "_RELATIONSHIPS", {})
        if isinstance(expand, str):
            return cls._prepare_expand(expand.strip().split(","))

        if not isinstance(expand, str | COLLECTION_TYPES):
            raise TypeError("`expand` must be one or more strings.")

        for resource in expand:
            if resource not in relationships:
                raise ValueError(
                    f"Invalid related resource {resource!r}. Valid "
                    f"values: {join_values(relationships)}."
                )

        return ",".join(expand)

    def _get_paginated_resources(
        self,
        endpoint: str,
        /,
        *,
        limit: int | None = None,
        offset: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Get paginated Qobuz catalog information for one or more items of
        a resource type.

        Parameters
        ----------
        endpoint : str; positional-only
            API endpoint.

        limit : int; keyword-only; optional
            Maximum number of items to return.

            **Valid range**: :code:`1` to :code:`500`.

            **API default**: :code:`20`.

        offset : int; keyword-only; optional
            Index of the first item to return. Use with `limit` to get
            the next batch of items.

            **Minimum value**: :code:`0`.

            **API default**: :code:`0`.

        params : dict[str, Any]; keyword-only; optional
            Query parameters to include in the request. If not provided,
            an empty dictionary will be created.

            .. note::

               This `dict` is mutated in-place.

        Returns
        -------
        items : dict[str, Any]
            Page of Qobuz metadata for the items.
        """
        if params is None:
            params = {}
        if limit is not None:
            validate_number(
                "limit", limit, int, lower_bound=1, upper_bound=500
            )
            params["limit"] = limit
        if offset is not None:
            validate_number("offset", offset, int, lower_bound=0)
            params["offset"] = offset
        return self._client._request("GET", endpoint, params=params).json()
