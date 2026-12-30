from __future__ import annotations

from typing import TYPE_CHECKING

from ...._utility import normalize_string, validate_number
from ..._shared import ResourceAPI

if TYPE_CHECKING:
    from typing import Any, ClassVar

    from .. import DiscogsAPIClient


class DiscogsResourceAPI(ResourceAPI):
    """
    Base class for Discogs API resource endpoint groups.
    """

    _CONDITIONS: ClassVar[set[str]] = {
        "Mint (M)",
        "Near Mint (NM or M-)",
        "Very Good Plus (VG+)",
        "Very Good (VG)",
        "Good Plus (G+)",
        "Good (G)",
        "Fair (F)",
        "Poor (P)",
    }
    _ADDITIONAL_SLEEVE_CONDITIONS: ClassVar[set[str]] = {
        "Generic",
        "Not Graded",
        "No Cover",
    }
    _CURRENCIES: ClassVar[set[str]] = {
        "USD",
        "GBP",
        "EUR",
        "CAD",
        "AUD",
        "JPY",
        "CHF",
        "MXN",
        "BRL",
        "NZD",
        "SEK",
        "ZAR",
    }

    _client: DiscogsAPIClient

    __slots__ = ()

    def _get_paginated_resources(
        self,
        endpoint: str,
        /,
        *,
        limit: int | None = None,
        page: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Get paginated Discogs catalog information for one or more items
        of a resource type.

        Parameters
        ----------
        endpoint : str; positional-only
            API endpoint.

        limit : int; keyword-only; optional
            Maximum number of items to return.

            **Valid range**: :code:`1` to :code:`100`.

            **API default**: :code:`50`.

        page : int; keyword-only; optional
            Page number. Use with `limit` to get the next page of items.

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
                "limit", limit, int, lower_bound=1, upper_bound=100
            )
            params["per_page"] = limit
        if page is not None:
            validate_number("page", page, int, lower_bound=0)
            params["page"] = page
        return self._client._request("GET", endpoint, params=params).json()

    def _resolve_username(self, username: str | None = None, /) -> str:
        """
        Resolve or validate a username for a Discogs API request.

        Parameters
        ----------
        username : str; positional-only; optional
            Username. If not specified, the username of the current user
            is used. Only optional when authenticated.

        Return
        ------
        username : str
            Username.
        """
        if username is None:
            try:
                return self._client._identity["username"]
            except RuntimeError:
                raise RuntimeError(
                    "`username` must be specified when unauthenticated."
                ) from None
        else:
            return normalize_string("username", username)
