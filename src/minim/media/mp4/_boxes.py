from __future__ import annotations

import struct
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import TYPE_CHECKING, ClassVar

from ..._types import ORDERED_COLLECTION_TYPES, BytesLike
from ..._utility import (
    as_buffer,
    coerce_number,
    join_values,
    normalize_string,
    validate_number,
    validate_type,
)
from .._shared import NULPadding
from ..metadata._shared import Position

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any, NoReturn, Self

    from ..._types import OrderedCollection


class MP4Box(ABC):
    """
    Abstract base class for MP4 boxes, without slots.
    """

    _REGISTRY: ClassVar[dict[bytes, type[MP4Box]]] = {}

    _fourcc: bytes
    _payload: bytes | list[MP4Box]

    __slots__ = ()

    def __init_subclass__(
        cls, *, register: bool = True, **kwargs: Any
    ) -> None:
        super().__init_subclass__(**kwargs)

        if register:
            for req_attr in ("_fourcc", "_payload"):
                if not hasattr(cls, req_attr):
                    raise ValueError(
                        f"Subclass {cls.__name__} must define {req_attr!r}."
                    )

            cls._REGISTRY[cls._fourcc] = cls

    @classmethod
    @abstractmethod
    def _from_stream(
        cls,
        stream: memoryview,
        /,
        *,
        parent: MP4Box | None,
        strict: bool,
    ) -> tuple[Self, int, bool, int]:
        """
        Instantiate an MP4 box object from a bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the MP4 box data.

        parent : MP4Box or None; keyword-only
            Unused keyword argument included only for compatibility.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        box : MP4Box
            MP4 box.

        box_length : int
            Length of the MP4 box, in bytes.

        has_extended_header : bool
            Whether the MP4 box has an extended header.

        offset : int
            Offset to the start of the MP4 box payload.
        """
        obj = cls.__new__(cls)
        obj._parent = parent
        match box_length := int.from_bytes(stream[:4]):
            case 0:
                box_length = len(stream)
                has_extended_header = False
                offset = 8
            case 1:
                box_length = int.from_bytes(stream[8:16])
                has_extended_header = True
                offset = 16
            case _:
                has_extended_header = False
                offset = 8
        return obj, box_length, has_extended_header, offset

    @classmethod
    def _get_class(cls, fourcc: bytes, /) -> Self:
        """
        Get the class corresponding to a four-character code.

        Parameters
        ----------
        fourcc : bytes; positional-only
            Four-character code.

        Returns
        -------
        cls : MP4Box
            MP4 box class.
        """
        return cls._REGISTRY.get(fourcc, UnknownMP4Box)

    @classmethod
    def from_stream(
        cls,
        stream: BytesLike,
        /,
        *,
        parent: MP4Box | None = None,
        strict: bool = True,
    ) -> Self:
        """
        Instantiate an MP4 box object from a bytes-like object.

        Parameters
        ----------
        stream : bytes-like; positional-only
            Bytes-like object containing the MP4 box data.

        parent : MP4Box or None; keyword-only; optional
            Parent box.

        strict : bool; keyword-only; default: :code:`True`
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        box : MP4Box
            MP4 box.
        """
        stream = as_buffer(stream)
        if stream[4:8] != cls._fourcc:
            raise ValueError(
                f"`stream` does not contain a MP4 {cls._fourcc} box."
            )

        return cls._from_stream(stream, parent=parent, strict=strict)

    @property
    def _box_length(self) -> int:
        """
        Box length, in bytes.
        """
        return self._payload_length + 8 * (
            1 + (self._payload_length > 0xFFFFFFFF)
        )

    @property
    @abstractmethod
    def _payload_length(self) -> int:
        """
        Box payload length, including the full box header when
        applicable, in bytes.
        """
        ...

    @abstractmethod
    def serialize(self) -> bytes:
        """
        Serialize the MP4 box to a bytestream.

        Returns
        -------
        stream : bytes
            Bytestream containing the MP4 box.
        """
        ...


class SlottedMP4Box(MP4Box, register=False):
    """
    Abstract base class for MP4 boxes, with slots.
    """

    _FULL_BOX_HEADER: ClassVar[struct.Struct] = struct.Struct(">B3s")

    _is_full: bool
    _is_top_level: bool

    __slots__ = ("_flags", "_parent", "_version")

    @classmethod
    @abstractmethod
    def _from_stream(
        cls,
        stream: memoryview,
        /,
        *,
        parent: MP4Box | None,
        strict: bool,
    ) -> tuple[Self, int, bool, int]:
        """
        Instantiate an MP4 box object from a bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the MP4 box data.

        parent : MP4Box or None; keyword-only
            Unused keyword argument included only for compatibility.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        box : MP4Box
            MP4 box.

        box_length : int
            Length of the MP4 box, in bytes.

        has_extended_header : bool
            Whether the MP4 box has an extended header.

        offset : int
            Offset to the start of the MP4 box payload.
        """
        if strict and parent is not None and cls._is_top_level:
            raise ValueError(
                f"MP4 {cls._fourcc.decode()} box must be a top-level box."
            )

        obj, box_length, has_extended_header, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        if cls._is_full:
            obj._version, flags = cls._FULL_BOX_HEADER.unpack_from(
                stream, offset
            )
            obj._flags = int.from_bytes(flags)
            offset += 4
        else:
            obj._flags = None
            obj._version = None
        return obj, box_length, has_extended_header, offset

    @property
    def _parent_string(self) -> str | None:
        """
        String representation of parent MP4 box.
        """
        if self._parent is not None:
            return f"<{type(self._parent).__name__}>"

    @property
    def version(self) -> int | None:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Version.
        """
        return self._version

    @version.setter
    def version(self, value: int) -> None:
        if self._is_full:
            validate_number(
                "version", value, int, lower_bound=0, upper_bound=255
            )
        else:
            raise ValueError("Cannot set version for a non-full box.")
        self._version = value

    @property
    def flags(self) -> int | None:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Flags.
        """
        return self._flags

    @flags.setter
    def flags(self, value: int) -> None:
        if self._is_full:
            validate_number(
                "flags", value, int, lower_bound=0, upper_bound=0xFFFFFF
            )
        else:
            raise ValueError("Cannot set flags for a non-full box.")
        self._flags = value

    @property
    def parent(self) -> MP4ContainerBox | None:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Parent MP4 box.
        """
        return self._parent

    @parent.setter
    def parent(self, value: MP4ContainerBox | None) -> None:
        if self._is_top_level:
            if value is not None:
                raise ValueError("Cannot set parent for a top-level box.")
        else:
            validate_type("parent", value, MP4ContainerBox | None)

        if self._parent is not None:
            self._parent._payload.remove(self)
        self._parent = value
        if value is not None:
            value._payload.append(self)

    def serialize(self) -> bytes:
        """
        Serialize the MP4 box to a bytestream.

        Returns
        -------
        stream : bytes
            Bytestream containing the MP4 box.
        """
        payload = self._payload
        if isinstance(payload, list):
            payload = b"".join(pl.serialize() for pl in payload)
        if self._is_full:
            payload = (
                self._FULL_BOX_HEADER.pack(
                    self._version,
                    self._flags.to_bytes(length=3),
                )
                + payload
            )

        payload_length = self._payload_length
        if payload_length > 0xFFFFFFFF:
            return b"".join(
                (
                    b"\x00\x00\x00\x01",
                    self._fourcc,
                    (payload_length + 16).to_bytes(length=8),
                    payload,
                )
            )

        return b"".join(
            ((payload_length + 8).to_bytes(length=4), self._fourcc, payload)
        )


class MP4ContainerBox(SlottedMP4Box, register=False):
    """
    Abstract base class for MP4 container boxes.
    """

    __slots__ = ("_payload",)

    def __init__(
        self,
        payload: MP4Box | OrderedCollection[MP4Box],
        /,
        *,
        parent: MP4Box | None = None,
        version: int | None = None,
        flags: int | None = None,
    ) -> None:
        """
        Parameters
        ----------
        payload : MP4Box or OrderedCollection[MP4Box]; positional-only
            Child MP4 boxes.

        parent : MP4Box or None; keyword-only; optional
            Parent MP4 box.

        version : int; keyword-only; default: :code:`0`
            Version. Only applicable to full boxes.

        flags : int; keyword-only; default: :code:`0`
            Flags. Only applicable to full boxes.
        """
        self.payload = payload
        self.parent = parent
        self.version = version
        self.flags = flags

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(<{len(self._payload)} box(es)>, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls,
        stream: memoryview,
        /,
        *,
        parent: MP4Box | None,
        strict: bool,
    ) -> Self:
        """
        Instantiate an MP4 container box object from a bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the MP4 container box data.

        parent : MP4Box or None; keyword-only
            Parent MP4 box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        box : MP4ContainerBox
            MP4 container box.
        """
        if strict and parent is not None and cls._is_top_level:
            raise ValueError(
                f"MP4 {cls._fourcc.decode()} box must be a top-level box."
            )

        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        obj._payload = payload = []
        while offset < box_length:
            box = MP4Box._get_class(
                stream[offset + 4 : offset + 8]
            )._from_stream(stream[offset:], parent=obj, strict=strict)
            payload.append(box)
            offset += box._box_length
        return obj

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, including the full box header when
        applicable, in bytes.
        """
        return 4 * self._is_full + sum(pl._box_length for pl in self._payload)

    @property
    def payload(self) -> list[MP4Box]:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Box payload.
        """
        return self._payload.copy()

    @payload.setter
    def payload(self, value: MP4Box | OrderedCollection[MP4Box]) -> None:
        value = (
            list(value)
            if isinstance(value, ORDERED_COLLECTION_TYPES)
            else [value]
        )
        for idx, pl in enumerate(value):
            validate_type(f"payload[{idx}]", pl, MP4Box)

        for pl in self._payload:
            pl._parent = None
        self._payload = value
        for pl in value:
            pl._parent = self


class MP4dataBox(SlottedMP4Box):
    """
    Metadata (:code:`data`) box.
    """

    _STRUCT_TYPE_LOCALE: ClassVar[struct.Struct] = struct.Struct(">II")

    _fourcc: ClassVar[bytes] = b"data"
    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = False

    __slots__ = ("_data_type", "_locale", "_value")

    def __init__(
        self,
        data_type: int,
        locale: int,
        value: Any,
        *,
        parent: MP4Box | None = None,
    ) -> None:
        """
        Parameters
        ----------
        data_type : int
            Data type.

            **Valid range**: :code:`0` to :code:`4_294_967_295`.

        locale : int
            Locale.

            **Valid range**: :code:`0` to :code:`4_294_967_295`.

        value : Any
            Value.

        parent: MP4Box or None; keyword-only; optional
            Parent MP4 box.
        """
        self.parent = parent
        self.data_type = data_type
        self.locale = locale
        self.value = value
        self._flags = self._version = None

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(data_type={self._data_type}, "
            f"locale={self._locale}, value=<{len(self._value)} bytes>, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`MP4dataBox` object from a MP4 :code:`data`
        box bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the :code:`data` box.

        parent : MP4Box or None; keyword-only
            Parent MP4 box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        data_box : MP4dataBox
            MP4 :code:`data` box.
        """
        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        obj._data_type, obj._locale = cls._STRUCT_TYPE_LOCALE.unpack_from(
            stream, offset
        )
        if strict and parent is not None:
            if not isinstance(parent, MP4MetadataItemBox):
                raise ValueError(
                    "MP4 data box must be a child of a MP4 metadata item box."
                )

            if obj._data_type not in parent._data_types:
                raise ValueError(
                    f"Data type {obj._data_type!r} is incompatible with the "
                    f"parent {parent._fourcc.decode()} box."
                )

        obj._value = stream[offset + 8 : box_length].tobytes()
        return obj

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return b"".join(
            (
                self._data_type.to_bytes(length=4),
                self._locale.to_bytes(length=4),
                self._value,
            )
        )

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        return 8 + len(self._value)

    @property
    def data_type(self) -> int:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Data type.
        """
        return self._data_type

    @data_type.setter
    def data_type(self, value: int) -> None:
        if (parent := self._parent) is None:
            validate_number(
                "data_type", value, int, lower_bound=0, upper_bound=0xFFFFFFFF
            )
        elif value not in (data_types := parent._data_types):
            raise ValueError(
                f"Data type {value!r} is incompatible with the parent "
                f"{parent._fourcc.decode()} box. "
                f"Valid values: {join_values(data_types)}."
            )

        self._data_type = value

    @property
    def locale(self) -> int:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Locale.
        """
        return self._locale

    @locale.setter
    def locale(self, value: int) -> None:
        validate_number(
            "locale", value, int, lower_bound=0, upper_bound=0xFFFFFFFF
        )
        self._locale = value

    @SlottedMP4Box.parent.setter
    def parent(self, value: MP4MetadataItemBox | None) -> None:
        validate_type("parent", value, MP4MetadataItemBox | None)
        if value is not None and self._data_type not in value._data_types:
            raise ValueError(
                f"Data type {self._data_type} is incompatible with the "
                f"parent {value._fourcc.decode()} box."
            )

        if self._parent is not None:
            self._parent._payload.remove(self)
        self._parent = value
        if value is not None:
            value._payload.append(self)

    @property
    def value(self) -> bytes:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Value.
        """
        return self._value

    @value.setter
    def value(self, value_: Any) -> None:
        if self._parent is None:
            if (
                data_box_cls := MP4MetadataItemBox._TYPE_REGISTRY.get(
                    self._data_type
                )
            ) is not None:
                value_ = data_box_cls._prepare_user_value(value_)
            else:
                validate_type("value", value_, bytes)
        else:
            value_, data_type = self._parent._prepare_user_value(value_)
            if data_type is not None:
                self._data_type = data_type
        self._value = value_


class MP4freeBox(MP4Box, NULPadding):
    """
    Free space (:code:`free`) box.

    .. seealso::

       `Free space atom ('free') <https://developer.apple.com
       /documentation/quicktime-file-format/free_space_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"free"

    __slots__ = ("_parent",)

    def __init__(
        self, length: int = 0, /, *, parent: MP4Box | None = None
    ) -> None:
        """
        This class implements the following special methods:

        * :code:`__add__` – Merge two MP4 free box objects.

        * :code:`__iadd__` – Merge another MP4 free box object into the
          current one in-place.

        * :code:`__len__` – Return the length of the padding in the MP4
          free box.

        Parameters
        ----------
        length : int; positional-only; default: :code:`0`
            Padding length, in bytes.

        parent : MP4Box or None; keyword-only; optional
            Parent MP4 box.
        """
        super().__init__(length)
        self.parent = parent

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}({self._length}, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls,
        stream: memoryview,
        /,
        *,
        parent: MP4Box | None,
        strict: bool,
    ) -> Self:
        """
        Instantiate a :class:`MP4freeBox` object from a MP4 :code:`free`
        box bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytes-like object containing the MP4 :code:`free` box data.

        parent : MP4Box or None; keyword-only
            Parent MP4 box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        free_box : MP4freeBox
            MP4 :code:`free` box.
        """
        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        if strict and any(stream[offset:box_length]):
            raise ValueError("Non-zero bits found in MP4 free box.")

        obj._length = box_length - offset
        return obj

    @property
    def _parent_string(self) -> str | None:
        """
        String representation of parent MP4 box.
        """
        if self._parent is not None:
            return f"<{type(self._parent).__name__}>"

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return super().serialize()

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        return self._length

    @property
    def parent(self) -> MP4ContainerBox | None:
        """
        Parent MP4 box.
        """
        return self._parent

    @parent.setter
    def parent(self, value: MP4ContainerBox | None) -> None:
        validate_type("parent", value, MP4ContainerBox | None)
        if self._parent is not None:
            self._parent._payload.remove(self)
        self._parent = value
        if value is not None:
            value._payload.append(self)

    def serialize(self) -> bytes:
        """
        Serialize the MP4 :code:`free` box to a bytestream.

        Returns
        -------
        stream : bytes
            Bytestream containing the MP4 :code:`free` box.
        """
        payload = self._payload
        payload_length = self._payload_length

        if payload_length > 0xFFFFFFFF:
            return b"".join(
                (
                    b"\x00\x00\x00\x01",
                    self._fourcc,
                    (payload_length + 16).to_bytes(length=8),
                    payload,
                )
            )

        return b"".join(
            ((payload_length + 8).to_bytes(length=4), self._fourcc, payload)
        )


class MP4ftypBox(SlottedMP4Box):
    """
    File type compatibility (:code:`ftyp`) box.

    .. seealso::

       `File type compatibility atom ('ftyp')
       <https://developer.apple.com/documentation/quicktime-file-format
       /file_type_compatibility_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"ftyp"
    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = True

    __slots__ = ("_compatible_brands", "_major_brand", "_minor_version")

    def __init__(
        self,
        major_brand: bytes | bytearray,
        minor_version: int,
        compatible_brands: bytes
        | bytearray
        | OrderedCollection[bytes | bytearray],
    ) -> None:
        """
        Parameters
        ----------
        major_brand : bytes or bytearray
            Major brand identifier.

            **Examples**: :code:`b"M4A "`, :code:`b"qt  "`.

        minor_version : int
            Minor version number.

            **Valid range**: :code:`0` to :code:`0xFFFFFFFF`.

        compatible_brands : bytes, bytearray, or \
        OrderedCollection[bytes | bytearray]
            Compatible brand identifiers.

            **Examples**: :code:`b"isom"`, :code:`b"iso2"`.
        """
        self.compatible_brands = compatible_brands
        self.major_brand = major_brand
        self.minor_version = minor_version
        self._flags = self._parent = self._version = None

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(major_brand={self._major_brand!r}, "
            f"minor_version={self._minor_version}, "
            f"compatible_brands={self._compatible_brands!r})"
        )

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`MP4ftypBox` object from a MP4 :code:`ftyp`
        box bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the :code:`ftyp` box.

        parent : MP4Box or None; keyword-only
            Parent MP4 box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        ftyp_box : MP4ftypBox
            MP4 :code:`ftyp` box.
        """
        obj, box_length, has_extended_header, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        if strict:
            if has_extended_header:
                raise ValueError(
                    "MP4 ftyp box cannot have an extended header."
                )

            if box_length < 16:
                raise ValueError(
                    "MP4 ftyp box must be at least 16 bytes long."
                )

        end_offset = offset + 4
        obj._major_brand = stream[offset:end_offset].tobytes()
        offset = end_offset
        end_offset = offset + 4
        obj._minor_version = int.from_bytes(stream[offset:end_offset])
        obj._compatible_brands = [
            stream[i : i + 4].tobytes()
            for i in range(end_offset, box_length, 4)
        ]
        return obj

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return b"".join(
            (
                self._major_brand,
                self._minor_version.to_bytes(length=4),
                *self._compatible_brands,
            )
        )

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        return 8 + 4 * len(self._compatible_brands)

    @property
    def major_brand(self) -> bytes:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Major brand identifier.
        """
        return self._major_brand

    @major_brand.setter
    def major_brand(self, value: bytes | bytearray) -> None:
        validate_type("major_brand", value, bytes | bytearray)
        if len(value) != 4:
            raise ValueError("`major_brand` must be a 4-byte encoded string.")
        self._major_brand = bytes(value)

    @property
    def minor_version(self) -> int:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Minor version number.
        """
        return self._minor_version

    @minor_version.setter
    def minor_version(self, value: int) -> None:
        validate_number(
            "minor_version", value, int, lower_bound=0, upper_bound=0xFFFFFFFF
        )
        self._minor_version = value

    @property
    def compatible_brands(self) -> list[bytes]:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Compatible brand identifiers.
        """
        return self._compatible_brands.copy()

    @compatible_brands.setter
    def compatible_brands(
        self, value: bytes | bytearray | OrderedCollection[bytes | bytearray]
    ) -> None:
        value = (
            list(value)
            if isinstance(value, ORDERED_COLLECTION_TYPES)
            else [value]
        )
        for idx, brand in enumerate(value):
            validate_type(f"compatible_brands[{idx}]", brand, bytes)
            if len(brand) != 4:
                raise ValueError(
                    f"`compatible_brands[{idx}]` must be a 4-byte "
                    "encoded string."
                )
        self._compatible_brands = value


class MP4ilstBox(MP4ContainerBox):
    """
    Metadata item list (:code:`ilst`) box.

    .. seealso::

       `Metadata item list atom ('ilst') <https://developer.apple.com
       /documentation/quicktime-file-format/metadata_item_list_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"ilst"
    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = False

    __slots__ = ()

    # TODO: Special _from_stream() method to handle keyed metadata.


class MP4mdatBox(SlottedMP4Box):
    """
    Media data (:code:`mdat`) box.

    .. seealso::

       `Movie data atom ('mdat') <https://developer.apple.com
       /documentation/quicktime-file-format/movie_data_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"mdat"
    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = True

    __slots__ = ("_file_path", "_media_data")

    def __init__(self, media_data: bytes | bytearray, /) -> None:
        """
        Parameters
        ----------
        media_data : bytes or bytearray; positional-only
            Media data.
        """
        self.media_data = media_data
        self._file_path = self._flags = self._parent = self._version = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(<{self._payload_length} byte(s)>)"

    @classmethod
    def _from_stream(
        cls,
        stream: memoryview,
        /,
        *,
        parent: MP4Box | None,
        file_path: Path | None,
        file_offset: int | None,
        strict: bool,
    ) -> Self:
        """
        Instantiate a :class:`MP4mdatBox` object from a MP4 :code:`mdat`
        box bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the :code:`mdat` box.

        parent : MP4Box or None
            Parent MP4 box.

        file_path : Path; keyword-only
            Path to the MP4 file.

        file_offset : int; keyword-only
            Byte offset of the start of the :code:`mdat` box bytestream.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        mdat_box : MP4mdatBox
            MP4 :code:`mdat` box.
        """
        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )

        if file_path is not None and file_offset is not None:
            obj._media_data = (
                file_offset + offset,
                file_offset + box_length,
            )
            obj._file_path = file_path
        else:
            obj._media_data = stream[offset:].tobytes()
            obj._file_path = None
        return obj

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return self.media_data

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        media_data = self._media_data
        if isinstance(media_data, bytes):
            return len(media_data)

        return media_data[1] - media_data[0]

    @property
    def media_data(self) -> bytes:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Media data.
        """
        media_data = self._media_data
        if not isinstance(media_data, bytes):
            with open(self._file_path, "rb") as f:
                f.seek(media_data[0])
                self._media_data = media_data = f.read(
                    media_data[1] - media_data[0]
                )
        return media_data

    @media_data.setter
    def media_data(self, value: bytes | bytearray) -> None:
        validate_type("media_data", value, bytes | bytearray)
        self._media_data = bytes(value)


# class MP4mdiaBox(MP4ContainerBox):  # TODO
#     pass


class MP4meanBox(SlottedMP4Box):
    """
    Meaning (:code:`mean`) box.
    """

    _fourcc: ClassVar[bytes] = b"mean"
    _is_full: ClassVar[bool] = True
    _is_top_level: ClassVar[bool] = False

    __slots__ = ("_meaning",)

    def __init__(
        self,
        meaning: bytes | str,
        /,
        *,
        version: int = 0,
        flags: int = 0,
        parent: MP4Box | None = None,
    ) -> None:
        """
        Parameters
        ----------
        meaning : bytes or str; positional-only
            Metadata meaning.

        version : int; keyword-only; default: :code:`0`
            Version.

        flags : int; keyword-only; default: :code:`0`
            Flags.

        parent : MP4Box or None; keyword-only; default: :code:`None`
            Parent box.
        """
        self.parent = parent
        self.version = version
        self.flags = flags
        self.meaning = meaning

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(meaning={self.meaning!r}, "
            f"version={self.version}, flags={self.flags}, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`MP4meanBox` object from a MP4 box
        bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            MP4 box bytestream.

        parent : MP4Box or None; keyword-only
            Parent box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        mean_box : MP4meanBox
           MP4 :class:`mean` box.
        """
        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        obj._meaning = stream[offset:box_length].tobytes()
        return obj

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return (
            self._FULL_BOX_HEADER.pack(
                self._version, self._flags.to_bytes(length=3)
            )
            + self._meaning
        )

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        return 4 + len(self._meaning)

    @property
    def meaning(self) -> str:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Metadata meaning.
        """
        return self._meaning.decode()

    @meaning.setter
    def meaning(self, value: bytes | str) -> None:
        validate_type("meaning", value, bytes | str)
        if isinstance(value, str):
            value = normalize_string("meaning", value).encode()
        elif not value:
            raise ValueError("`meaning` cannot be an empty byte string.")
        self._meaning = value


class MP4metaBox(MP4ContainerBox):
    """
    Metadata (:code:`meta`) box.

    .. seealso::

       `Metadata atom ('meta') <https://developer.apple.com
       /documentation/quicktime-file-format/metadata_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"meta"
    _is_full: ClassVar[bool] = True
    _is_top_level: ClassVar[bool] = False

    __slots__ = ()


class MP4moovBox(MP4ContainerBox):
    """
    Movie (:code:`moov`) box.

    .. seealso::

       `Movie atom ('moov') <https://developer.apple.com/documentation
       /quicktime-file-format/movie_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"moov"
    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = True

    __slots__ = ()

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`MP4moovBox` object from a MP4 :code:`moov`
        box bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the :code:`moov` box.

        parent : MP4Box or None; keyword-only
            Parent MP4 box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        moov_box : MP4moovBox
            MP4 :code:`moov` box.
        """
        obj = super()._from_stream(stream, parent=parent, strict=strict)

        if strict and not any(
            isinstance(child, MP4mvhdBox) for child in obj._payload
        ):
            raise ValueError(
                "MP4 moov box bytestream does not contain a mvhd box."
            )

        return obj


class MP4mvhdBox(SlottedMP4Box):
    """
    Movie header (:code:`mvhd`) box.

    .. seealso::

       `Movie header atom ('mvhd') <https://developer.apple.com
       /documentation/quicktime-file-format/movie_header_atom>`_.
    """

    _EPOCH: ClassVar[datetime] = datetime(1904, 1, 1, tzinfo=UTC)
    _EPOCH_OFFSET: ClassVar[int] = -2_082_844_800
    _STRUCTS: ClassVar[dict[int, struct.Struct]] = {
        0: struct.Struct(">5IH10s9i7I"),
        1: struct.Struct(">QQIQIH10s9i7I"),
    }
    _TRANSFORMATION_MATRIX_COLUMNS_SCALE_MIN_MAX = (
        (0x10000, -32_768, 32_767.999_984_741_21),
        (0x10000, -32_768, 32_767.999_984_741_21),
        (0x40000000, -2, 1.999_999_999_068_677_4),
    )

    _fourcc: ClassVar[bytes] = b"mvhd"
    _is_full: ClassVar[bool] = True
    _is_top_level: ClassVar[bool] = False

    __slots__ = (
        "_creation_time",
        "_current_time",
        "_duration",
        "_flags",
        "_modification_time",
        "_next_track_id",
        "_poster_time",
        "_preferred_rate",
        "_preferred_volume",
        "_preview_duration",
        "_preview_time",
        "_selection_duration",
        "_selection_time",
        "_timescale",
        "_transformation_matrix",
        "_version",
    )

    def __init__(
        self,
        *,
        version: int = 0,
        flags: int = 0,
        creation_time: datetime = _EPOCH,
        modification_time: datetime = _EPOCH,
        timescale: int = 1_000,
        duration: int | None = None,
        preferred_rate: float = 1.0,
        preferred_volume: float = 1.0,
        transformation_matrix: OrderedCollection[OrderedCollection[float]] = (
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
        ),
        preview_time: int = 0,
        preview_duration: int = 0,
        poster_time: int = 0,
        selection_time: int = 0,
        selection_duration: int = 0,
        current_time: int = 0,
        next_track_id: int = 1,
        parent: MP4Box | None = None,
    ) -> None:
        """
        Parameters
        ----------
        version : int; keyword-only; default: :code:`0`
            Version.

        flags : int; keyword-only; default: :code:`0`
            Flags.

        creation_time : datetime; keyword-only; \
        default: :code:`datetime(1904, 1, 1)`
            Datetime of the creation of the :code:`moov` box.

        modification_time : datetime; keyword-only; \
        default: :code:`datetime(1904, 1, 1)`
            Datetime of the last change to the :code:`moov` box.

        timescale : int; keyword-only; default: :code:`1_000`
            Timescale, or the number of time units that pass per second 
            in its time coordinate system.

        duration : int; keyword-only; optional
            Duration, in seconds.

        preferred_rate : float; keyword-only; default: :code:`1.0`
            Preferred rate, or the fraction of the media's normal rate, 
            for playback.

        preferred_volume : float; keyword-only; default: :code:`1.0`
            Preferred volume, as a fraction of the media's normal 
            volume.

        transformation_matrix : OrderedCollection[OrderedCollection[float]]; \
        keyword-only; \
        default: :code:`((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))`
            Transformation matrix.

        preview_time : int; keyword-only; default: :code:`0`
            Time in the media at which the preview begins, in seconds.

        preview_duration : int; keyword-only; default: :code:`0`
            Duration of the preview, in seconds.

        poster_time : int; keyword-only; default: :code:`0`
            Time in the media at which the poster begins, in seconds.

        selection_time : int; keyword-only; default: :code:`0`
            Time in the media at which the selection begins, in seconds.

        selection_duration : int; keyword-only; default: :code:`0`
            Duration of the selection, in seconds.

        current_time : int; keyword-only; default: :code:`0`
            Current time in the media, in seconds.

        next_track_id : int; keyword-only; default: :code:`1`
            Track ID of the next track in the media.

        parent : MP4Box or None; keyword-only; default: :code:`None`
            Parent box.
        """
        self.parent = parent
        self.version = version
        self.flags = flags
        self.creation_time = creation_time
        self.modification_time = modification_time
        self.timescale = timescale
        if duration is None:
            duration = 0xFFFFFFFFFFFFFFFF if version else 0xFFFFFFFF
        self.duration = duration
        self.preferred_rate = preferred_rate
        self.preferred_volume = preferred_volume
        self.transformation_matrix = transformation_matrix
        self.preview_time = preview_time
        self.preview_duration = preview_duration
        self.poster_time = poster_time
        self.selection_time = selection_time
        self.selection_duration = selection_duration
        self.current_time = current_time
        self.next_track_id = next_track_id

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(version={self.version}, "
            f"flags={self.flags}, "
            f"creation_time={self.creation_time!r}, "
            f"modification_time={self.modification_time!r}, "
            f"timescale={self.timescale}, duration={self.duration}, "
            f"preferred_rate={self.preferred_rate}, "
            f"preferred_volume={self.preferred_volume}, "
            f"transformation_matrix={self.transformation_matrix!r}, "
            f"preview_time={self.preview_time}, "
            f"preview_duration={self.preview_duration}, "
            f"poster_time={self.poster_time}, "
            f"selection_time={self.selection_time}, "
            f"selection_duration={self.selection_duration}, "
            f"current_time={self.current_time}, "
            f"next_track_id={self.next_track_id}, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`MP4mvhdBox` object from a MP4 box
        bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            MP4 box bytestream.

        parent : MP4Box or None; keyword-only
            Parent box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        mvhd_box : MP4mvhdBox
           MP4 :class:`mvhd` box.
        """
        obj, _, has_extended_header, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        if obj._version not in cls._STRUCTS:
            raise ValueError(
                "Invalid MP4 mvhd box version. "
                f"Valid values: {join_values(cls._STRUCTS)}."
            )

        if strict:
            if has_extended_header:
                raise ValueError(
                    "MP4 mvhd box cannot have an extended header."
                )

            if obj._flags != 0:
                raise ValueError("Non-zero bits found in MP4 mvhd box flags.")

        (
            obj._creation_time,
            obj._modification_time,
            obj._timescale,
            obj._duration,
            obj._preferred_rate,
            obj._preferred_volume,
            reserved,
            a,
            b,
            u,
            c,
            d,
            v,
            x,
            y,
            w,
            obj._preview_time,
            obj._preview_duration,
            obj._poster_time,
            obj._selection_time,
            obj._selection_duration,
            obj._current_time,
            obj._next_track_id,
        ) = cls._STRUCTS[obj._version].unpack_from(stream, offset)

        if strict:
            if reserved != 10 * b"\x00":
                raise ValueError(
                    "Non-zero bits found in MP4 mvhd box reserved field."
                )

            if not obj._next_track_id:
                raise ValueError("MP4 mvhd box next track ID cannot be zero.")

        obj._transformation_matrix = ((a, b, u), (c, d, v), (x, y, w))
        return obj

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return self._FULL_BOX_HEADER.pack(
            self._version, self._flags.to_bytes(length=3)
        ) + self._STRUCTS[self._version].pack(
            self._creation_time,
            self._modification_time,
            self._timescale,
            self._duration,
            self._preferred_rate,
            self._preferred_volume,
            10 * b"\x00",
            *self._transformation_matrix[0],
            *self._transformation_matrix[1],
            *self._transformation_matrix[2],
            self._preview_time,
            self._preview_duration,
            self._poster_time,
            self._selection_time,
            self._selection_duration,
            self._current_time,
            self._next_track_id,
        )

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        return 112 if self._version else 100

    @SlottedMP4Box.version.setter
    def version(self, value: int) -> None:
        if value not in self._STRUCTS:
            raise ValueError(
                "Invalid MP4 mvhd box version. "
                f"Valid values: {join_values(self._STRUCTS)}."
            )

        self._version = value

    @property
    def creation_time(self) -> datetime:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Datetime of the creation of the :code:`moov` box.
        """
        return datetime.fromtimestamp(
            self._creation_time + self._EPOCH_OFFSET, tz=UTC
        )

    @creation_time.setter
    def creation_time(self, value: datetime) -> None:
        validate_type("creation_time", value, datetime)
        value = round(value.timestamp()) - self._EPOCH_OFFSET
        validate_number(
            "creation_time",
            value,
            int,
            lower_bound=0,
            upper_bound=0xFFFFFFFFFFFFFFFF if self._version else 0xFFFFFFFF,
        )
        self._creation_time = value

    @property
    def modification_time(self) -> datetime:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Datetime of the last change to the :code:`moov` box.
        """
        return datetime.fromtimestamp(
            self._modification_time + self._EPOCH_OFFSET, tz=UTC
        )

    @modification_time.setter
    def modification_time(self, value: datetime) -> None:
        validate_type("modification_time", value, datetime)
        value = round(value.timestamp()) - self._EPOCH_OFFSET
        validate_number(
            "modification_time",
            value,
            int,
            lower_bound=0,
            upper_bound=0xFFFFFFFFFFFFFFFF if self._version else 0xFFFFFFFF,
        )
        self._modification_time = value

    @property
    def timescale(self) -> int:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Timescale, or the number of time units that pass per second in
        its time coordinate system.
        """
        return self._timescale

    @timescale.setter
    def timescale(self, value: int) -> None:
        validate_number(
            "timescale", value, int, lower_bound=1, upper_bound=0xFFFFFFFF
        )
        self._timescale = value

    @property
    def duration(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Duration, in seconds.
        """
        return self._duration / self._timescale

    @duration.setter
    def duration(self, value: float) -> None:
        validate_number(
            "duration",
            value,
            float,
            lower_bound=0,
            upper_bound=(0xFFFFFFFFFFFFFFFF if self._version else 0xFFFFFFFF)
            / self._timescale,
        )
        self._duration = round(value * self._timescale)

    @property
    def preferred_rate(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Preferred rate, or the fraction of the media's normal rate, for
        playback.
        """
        return self._preferred_rate / 0x10000

    @preferred_rate.setter
    def preferred_rate(self, value: float) -> None:
        validate_number(
            "preferred_rate",
            value,
            float,
            lower_bound=0,
            upper_bound=65_535.999_984_741_21,
        )
        self._preferred_rate = round(value * 0x10000)

    @property
    def preferred_volume(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Preferred volume, as a fraction of the media's normal volume.
        """
        return self._preferred_volume / 256

    @preferred_volume.setter
    def preferred_volume(self, value: float) -> None:
        validate_number(
            "preferred_volume",
            value,
            float,
            lower_bound=0,
            upper_bound=255.996_093_75,
        )
        self._preferred_volume = round(value * 256)

    @property
    def transformation_matrix(
        self,
    ) -> tuple[
        tuple[float, float, float],
        tuple[float, float, float],
        tuple[float, float, float],
    ]:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Transformation matrix.
        """
        return tuple(
            (row[0] / 0x10000, row[1] / 0x10000, row[2] / 0x40000000)
            for row in self._transformation_matrix
        )

    @transformation_matrix.setter
    def transformation_matrix(
        self, value: OrderedCollection[OrderedCollection[float]]
    ) -> None:
        if (
            not isinstance(value, ORDERED_COLLECTION_TYPES)
            or len(value) != 3
            or not all(
                isinstance(row, ORDERED_COLLECTION_TYPES) and len(row) == 3
                for row in value
            )
        ):
            raise ValueError(
                "`transformation_matrix` must be a 3-by-3 matrix of numbers."
            )

        matrix = []
        for row_idx, row in enumerate(value):
            encoded_row = []
            for col_idx, (col, (scale, minimum, maximum)) in enumerate(
                zip(row, self._TRANSFORMATION_MATRIX_COLUMNS_SCALE_MIN_MAX)
            ):
                validate_number(
                    f"transformation_matrix[{row_idx}][{col_idx}]",
                    col,
                    int | float,
                    lower_bound=minimum,
                    upper_bound=maximum,
                )
                encoded_row.append(round(col * scale))
            matrix.append(encoded_row)
        self._transformation_matrix = matrix

    @property
    def preview_time(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Time in the media at which the preview begins, in seconds.
        """
        return self._preview_time / self._timescale

    @preview_time.setter
    def preview_time(self, value: float) -> None:
        validate_number(
            "preview_time",
            value,
            float,
            lower_bound=0,
            upper_bound=0xFFFFFFFF / self._timescale,
        )
        self._preview_time = round(value * self._timescale)

    @property
    def preview_duration(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Duration of the preview, in seconds.
        """
        return self._preview_duration / self._timescale

    @preview_duration.setter
    def preview_duration(self, value: float) -> None:
        validate_number(
            "preview_duration",
            value,
            float,
            lower_bound=0,
            upper_bound=0xFFFFFFFF / self._timescale,
        )
        self._preview_duration = round(value * self._timescale)

    @property
    def poster_time(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Time in the media at which the poster begins, in seconds.
        """
        return self._poster_time / self._timescale

    @poster_time.setter
    def poster_time(self, value: float) -> None:
        validate_number(
            "poster_time",
            value,
            float,
            lower_bound=0,
            upper_bound=0xFFFFFFFF / self._timescale,
        )
        self._poster_time = round(value * self._timescale)

    @property
    def selection_time(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Time in the media at which the current selection begins, in
        seconds.
        """
        return self._selection_time / self._timescale

    @selection_time.setter
    def selection_time(self, value: float) -> None:
        validate_number(
            "selection_time",
            value,
            float,
            lower_bound=0,
            upper_bound=0xFFFFFFFF / self._timescale,
        )
        self._selection_time = round(value * self._timescale)

    @property
    def selection_duration(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Duration of the current selection, in seconds.
        """
        return self._selection_duration / self._timescale

    @selection_duration.setter
    def selection_duration(self, value: float) -> None:
        validate_number(
            "selection_duration",
            value,
            float,
            lower_bound=0,
            upper_bound=0xFFFFFFFF / self._timescale,
        )
        self._selection_duration = round(value * self._timescale)

    @property
    def current_time(self) -> float:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Current time position within the media, in seconds.
        """
        return self._current_time / self._timescale

    @current_time.setter
    def current_time(self, value: float) -> None:
        validate_number(
            "current_time",
            value,
            float,
            lower_bound=0,
            upper_bound=0xFFFFFFFF / self._timescale,
        )
        self._current_time = round(value * self._timescale)

    @property
    def next_track_id(self) -> int:
        """
        :bdg-primary:`get` :bdg-secondary:`set`
        Track ID of the next track in the media.
        """
        return self._next_track_id

    @next_track_id.setter
    def next_track_id(self, value: int) -> None:
        validate_number(
            "next_track_id", value, int, lower_bound=1, upper_bound=0xFFFFFFFF
        )
        self._next_track_id = value


class MP4nameBox(SlottedMP4Box):
    """
    Name (:code:`name`) box.

    .. seealso::

       `Name atom ('name') <https://developer.apple.com
       /documentation/quicktime-file-format/name_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"name"
    _is_full: ClassVar[bool] = True
    _is_top_level: ClassVar[bool] = False

    __slots__ = ("_name",)

    def __init__(
        self,
        name: bytes | str,
        /,
        *,
        version: int = 0,
        flags: int = 0,
        parent: MP4Box | None = None,
    ) -> None:
        """
        Parameters
        ----------
        name : bytes or str; positional-only
            Metadata name.

        version : int; keyword-only; default: :code:`0`
            Version.

        flags : int; keyword-only; default: :code:`0`
            Flags.

        parent : MP4Box or None; keyword-only; default: :code:`None`
            Parent box.
        """
        self.parent = parent
        self.version = version
        self.flags = flags
        self.name = name

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(name={self.name!r}, "
            f"version={self.version}, flags={self.flags}, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`MP4nameBox` object from a MP4 box
        bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            MP4 box bytestream.

        parent : MP4Box or None; keyword-only
            Parent box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        name_box : MP4nameBox
           MP4 :class:`name` box.
        """
        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        obj._name = stream[offset:box_length].tobytes()
        return obj

    @property
    def _payload(self) -> bytes:
        """
        Box payload.
        """
        return (
            self._FULL_BOX_HEADER.pack(
                self._version, self._flags.to_bytes(length=3)
            )
            + self._name
        )

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        return 4 + len(self._name)

    @property
    def name(self) -> str:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Metadata name.
        """
        return self._name.decode()

    @name.setter
    def name(self, value: bytes | str) -> None:
        validate_type("name", value, bytes | str)
        if isinstance(value, str):
            value = normalize_string("name", value).encode()
        elif not value:
            raise ValueError("`name` cannot be an empty byte string.")
        self._name = value


# class MP4trakBox(MP4ContainerBox):  # TODO
#     pass


class MP4udtaBox(MP4ContainerBox):
    """
    User data (:code:`udta`) box.

    .. seealso::

       `User data atom ('udta') <https://developer.apple.com
       /documentation/quicktime-file-format/user_data_atom>`_.
    """

    _fourcc: ClassVar[bytes] = b"udta"
    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = False

    __slots__ = ()


class MP4MetadataItemBox(MP4ContainerBox, register=False):
    """
    Metadata item box.
    """

    _TYPE_REGISTRY: ClassVar[dict[int, type[MP4MetadataItemBox]]] = {}

    # https://developer.apple.com/documentation/quicktime-file-format
    # /well-known_types
    _data_types: ClassVar[range | set[int] | dict[int, Any]]

    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = False

    __slots__ = ()

    def __init_subclass__(
        cls,
        *,
        register: bool = True,
        register_type: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init_subclass__(register=register, **kwargs)

        if register_type:
            cls._TYPE_REGISTRY |= dict.fromkeys(cls._data_types, cls)

    @classmethod
    @abstractmethod
    def _prepare_user_value(cls, value: Any, /) -> tuple[bytes, int | None]:
        """
        Validate and normalize a user-specified metadata item value.

        Parameters
        ----------
        value : Any; positional-only
            User-specified metadata item value.

        Returns
        -------
        value : bytes
            Normalized metadata item value.

        data_type : int or None
            Associated data type of the metadata item value, if
            determinable.
        """
        ...

    @classmethod
    @abstractmethod
    def _stringify_data_box_value(cls, data_box: MP4dataBox, /) -> bytes | str:
        """
        Stringify a metadata item value.

        Parameters
        ----------
        data_box : MP4dataBox; positional-only
            MP4 :code:`data` box to stringify.

        Returns
        -------
        value : bytes or str
            Stringified metadata item value.
        """
        ...

    def _normalize_values(self) -> list[bytes | str]:
        """
        Convert metadata item values to (byte)strings.

        Returns
        -------
        values : list[bytes | str]
            Valid metadata item values as (byte)strings.
        """
        return [
            self._stringify_data_box_value(pl)
            for pl in self._payload
            if isinstance(pl, MP4dataBox) and pl._data_type in self._data_types
        ]

    @property
    def data(self) -> list[bytes | str]:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Metadata item data.
        """
        return self._normalize_values()

    @data.setter
    def data(self, value: Any, /) -> None:
        if not isinstance(value, list):
            value = [value]

        payload = []
        for val in value:
            if isinstance(val, MP4dataBox):
                if val._data_type not in self._data_types:
                    raise ValueError(
                        f"Data type {val._data_type!r} is incompatible "
                        f"with the parent {self._fourcc.decode()} box."
                    )

                if val._parent is not None:
                    val._parent._payload.remove(val)
                val._parent = self
            else:
                val, data_type = self._prepare_user_value(val)
                if data_type is None:
                    raise ValueError(
                        "The data types of user-specified values for "
                        f"{self._fourcc.decode()} boxes, when not "
                        "MP4dataBox objects, must be determinable."
                    )

                val = MP4dataBox(
                    data_type=data_type, locale=0, value=val, parent=self
                )
            payload.append(val)

        for pl in self._payload:
            pl._parent = None
        self._payload = payload


class MP4PositionMetadataItemBox(MP4MetadataItemBox, register=False):
    """
    Position metadata item box.
    """

    _STRUCT_PACK_PAYLOAD: ClassVar[struct.Struct] = struct.Struct(">2xHH2x")
    _STRUCT_UNPACK_PAYLOAD: ClassVar[struct.Struct] = struct.Struct(">2xHH")

    _data_types: ClassVar[set[int]] = {0}

    __slots__ = ()

    @classmethod
    def _prepare_user_value(
        cls,
        value: bytes
        | int
        | str
        | tuple[int | str, int | str | None]
        | Position,
        /,
    ) -> tuple[bytes, int]:
        """
        Validate and normalize a user-specified position metadata item 
        value.

        Parameters
        ----------
        value : bytes | int | str \
        | tuple[int | str, int | str | None] | Position; positional-only
            User-specified position metadata item value.

        Returns
        -------
        value : bytes
            Normalized position metadata item value.

        data_type : int
            Associated data type (:code:`0`) of the position metadata 
            item value.
        """
        if isinstance(value, bytes):
            length = len(value)
            if length not in {6, 8}:
                raise ValueError(
                    f"{cls._fourcc.decode()} box payload must be 6 or "
                    "8 bytes long."
                )

            if value[:2] != b"\x00\x00":
                raise ValueError(
                    "Non-zero bits found in reserved first two "
                    f"bytes of {cls._fourcc.decode()} box "
                    f"payload."
                )

            if length == 8 and value[6:] != b"\x00\x00":
                raise ValueError(
                    "Non-zero bits found in reserved last two "
                    f"bytes of {cls._fourcc.decode()} box "
                    f"payload."
                )

            number, total = cls._STRUCT_UNPACK_PAYLOAD.unpack(value)
            if total and number > total:
                raise ValueError(
                    f"Position number {number} cannot be greater than "
                    f"the total {total}."
                )

            if length != 8:
                value += b"\x00\x00"
            return value, 0

        position = Position._from(
            value,
            name=f"Non-bytes {cls._fourcc.decode()} box payloads",
            strict=True,
        )
        return cls._STRUCT_PACK_PAYLOAD.pack(
            position.number, position.total or 0
        ), 0

    @classmethod
    def _stringify_data_box_value(cls, data_box: MP4dataBox, /) -> str:
        """
        Stringify a position metadata item value.

        Parameters
        ----------
        data_box : MP4dataBox; positional-only
            MP4 :code:`data` box to stringify.

        Returns
        -------
        value : str or None
            Stringified position metadata item value.
        """
        number, total = cls._STRUCT_UNPACK_PAYLOAD.unpack_from(data_box._value)
        return f"{number}/{total}" if total else str(number)


class MP4TextMetadataItemBox(
    MP4MetadataItemBox, register=False, register_type=True
):
    """
    Text metadata item box.
    """

    _data_types: ClassVar[dict[int, str]] = {
        1: "utf-8",
        2: "utf-16be",
        3: "shift_jis",
    }

    __slots__ = ()

    @classmethod
    def _prepare_user_value(
        cls, value: bytes | str, /
    ) -> tuple[bytes, int | None]:
        """
        Validate and normalize the text metadata item value.

        Parameters
        ----------
        value : bytes or str; positional-only
            Text metadata item value.

        Returns
        -------
        value : bytes
            Normalized text metadata item value.

        data_type : int or None
            Associated data type of the text metadata item value, if
            determinable.
        """
        validate_type("value", value, bytes | str)
        if isinstance(value, str):
            try:
                return value.encode("utf-8"), 1
            except UnicodeEncodeError:
                return value.encode("utf-16be"), 2
        return value, None

    @classmethod
    def _stringify_data_box_value(cls, data_box: MP4dataBox, /) -> str:
        """
        Stringify a text metadata item value.

        Parameters
        ----------
        data_box : MP4dataBox; positional-only
            MP4 :code:`data` box to stringify.

        Returns
        -------
        value : str or None
            Stringified text metadata item value.
        """
        return data_box._value.decode(cls._data_types[data_box._data_type])


class MP4IntegerMetadataItemBox(
    MP4MetadataItemBox, register=False, register_type=True
):
    """
    Integer metadata item box.
    """

    _lower_bound: ClassVar[int | float]
    _upper_bound: ClassVar[int]

    _data_types: ClassVar[dict[int, bool]] = {
        21: True,
        22: False,
        65: True,
        66: True,
        67: True,
        74: True,
        75: False,
        76: False,
        77: False,
        78: False,
    }

    __slots__ = ()

    @classmethod
    def _prepare_user_value(
        cls, value: bytes | int | str, /
    ) -> tuple[bytes, int | None]:
        """
        Validate and normalize the integer metadata item value.

        Parameters
        ----------
        value : bytes, int, or str; positional-only
            Integer metadata item value.

        Returns
        -------
        value : int
            Normalized integer metadata item value.

        data_type : int or None
            Associated data type of the integer metadata item value, if
            determinable.
        """
        value = coerce_number(
            "value",
            value,
            int,
            lower_bound=cls._lower_bound,
            upper_bound=cls._upper_bound,
        )
        signed = cls._lower_bound < 0
        return value.to_bytes(
            max(1, (value.bit_length() + (8 if signed else 7)) // 8),
            signed=signed,
        ), 21 if signed else 22

    @classmethod
    def _stringify_data_box_value(cls, data_box: MP4dataBox, /) -> str:
        """
        Stringify an integer metadata item value.

        Parameters
        ----------
        data_box : MP4dataBox; positional-only
            MP4 :code:`data` box to stringify.

        Returns
        -------
        value : str or None
            Stringified integer metadata item value.
        """
        return str(
            int.from_bytes(
                data_box._value, signed=cls._data_types[data_box._data_type]
            )
        )


class MP4FreeformMetadataItemBox(MP4MetadataItemBox):
    """
    Freeform metadata item (:code:`----`) box.
    """

    _fourcc: ClassVar[bytes] = b"----"
    _data_types: ClassVar[range] = range(0xFFFFFFFF)

    __slots__ = ()

    @classmethod
    def _prepare_user_value(cls, value: Any, /) -> NoReturn:
        """
        Validate and normalize a user-specified freeform metadata item
        value.

        Parameters
        ----------
        value : Any; positional-only
            Unused positional argument included only for compatibility.
        """
        raise TypeError(
            "Values for freeform metadata item ('----') boxes must be "
            "provided as MP4dataBox objects."
        )

    @classmethod
    def _stringify_data_box_value(cls, data_box: MP4dataBox, /) -> bytes | str:
        """
        Stringify a freeform metadata item value.

        Parameters
        ----------
        data_box : MP4dataBox; positional-only
            MP4 :code:`data` box to stringify.

        Returns
        -------
        value : str or None
            Stringified freeform metadata item value.
        """
        if (
            data_box_cls := cls._TYPE_REGISTRY.get(data_box._data_type)
        ) is not None:
            return data_box_cls._stringify_data_box_value(data_box)

        return data_box._value

    @property
    def meaning(self) -> str | None:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Metadata meaning.
        """
        return (
            None
            if (
                mean_box := next(
                    (pl for pl in self._payload if isinstance(pl, MP4meanBox)),
                    None,
                )
            )
            is None
            else mean_box.meaning
        )

    @meaning.setter
    def meaning(self, value: bytes | str | MP4meanBox) -> None:
        if (
            mean_box_idx := next(
                (
                    idx
                    for idx, pl in enumerate(self._payload)
                    if isinstance(pl, MP4meanBox)
                ),
                -1,
            )
        ) == -1:
            if isinstance(value, MP4meanBox):
                if value._parent is not None:
                    value._parent._payload.remove(value)
                value._parent = self
            else:
                value = MP4meanBox(value, parent=self)
            self._payload.insert(0, value)
        elif isinstance(value, MP4meanBox):
            self._payload[mean_box_idx].parent = None
            self._payload[mean_box_idx] = value
            if value._parent is not None:
                value._parent._payload.remove(value)
            value._parent = self
        else:
            self._payload[mean_box_idx].meaning = value

    @property
    def name(self) -> str | None:
        """
        :bdg-primary:`get` :bdg-secondary:`set` Metadata name.
        """
        return (
            None
            if (
                name_box := next(
                    (pl for pl in self._payload if isinstance(pl, MP4nameBox)),
                    None,
                )
            )
            is None
            else name_box.name
        )

    @name.setter
    def name(self, value: bytes | str | MP4nameBox) -> None:
        if (
            name_box_idx := next(
                (
                    idx
                    for idx, pl in enumerate(self._payload)
                    if isinstance(pl, MP4nameBox)
                ),
                -1,
            )
        ) == -1:
            if isinstance(value, MP4nameBox):
                if value._parent is not None:
                    value._parent._payload.remove(value)
                value._parent = self
            else:
                value = MP4nameBox(value, parent=self)
            self._payload.insert(
                next(
                    (
                        idx
                        for idx, pl in enumerate(self._payload)
                        if isinstance(pl, MP4meanBox)
                    ),
                    -1,
                )
                + 1,
                value,
            )
        elif isinstance(value, MP4nameBox):
            self._payload[name_box_idx].parent = None
            self._payload[name_box_idx] = value
            if value._parent is not None:
                value._parent._payload.remove(value)
            value._parent = self
        else:
            self._payload[name_box_idx].name = value


# class MP4KeyedMetadataItemBox(MP4MetadataItemBox):
#     """
#     Keyed metadata item box.
#     """

#     _data_types: ClassVar[range] = range(0xFFFFFFFF)

#     __slots__ = ("_fourcc", "_key")


class MP4diskBox(MP4PositionMetadataItemBox):
    """
    Disc number (:code:`disk`) box.
    """

    _fourcc: ClassVar[bytes] = b"disk"

    __slots__ = ()


class MP4trknBox(MP4PositionMetadataItemBox):
    """
    Track number (:code:`trkn`) box.
    """

    _fourcc: ClassVar[bytes] = b"trkn"

    __slots__ = ()


class MP4aARTBox(MP4TextMetadataItemBox):
    """
    Album artist (:code:`aART`) box.
    """

    _fourcc: ClassVar[bytes] = b"aART"

    __slots__ = ()


class MP4cprtBox(MP4TextMetadataItemBox):
    """
    Copyright (:code:`cprt`) box.
    """

    _fourcc: ClassVar[bytes] = b"cprt"

    __slots__ = ()


class MP4descBox(MP4TextMetadataItemBox):
    """
    Description (:code:`desc`) box.
    """

    _fourcc: ClassVar[bytes] = b"desc"

    __slots__ = ()


class MP4keywBox(MP4TextMetadataItemBox):
    """
    Keywords (:code:`keyw`) box.
    """

    _fourcc: ClassVar[bytes] = b"keyw"

    __slots__ = ()


class MP4ldesBox(MP4TextMetadataItemBox):
    """
    Long description/synopsis (:code:`ldes`) box.
    """

    _fourcc: ClassVar[bytes] = b"ldes"

    __slots__ = ()


class MP4soaaBox(MP4TextMetadataItemBox):
    """
    Sort album artist (:code:`soaa`) box.
    """

    _fourcc: ClassVar[bytes] = b"soaa"

    __slots__ = ()


class MP4soalBox(MP4TextMetadataItemBox):
    """
    Sort album (:code:`soal`) box.
    """

    _fourcc: ClassVar[bytes] = b"soal"

    __slots__ = ()


class MP4soarBox(MP4TextMetadataItemBox):
    """
    Sort artist (:code:`soar`) box.
    """

    _fourcc: ClassVar[bytes] = b"soar"

    __slots__ = ()


class MP4socoBox(MP4TextMetadataItemBox):
    """
    Sort composer (:code:`soco`) box.
    """

    _fourcc: ClassVar[bytes] = b"soco"

    __slots__ = ()


class MP4sonmBox(MP4TextMetadataItemBox):
    """
    Sort title (:code:`sonm`) box.
    """

    _fourcc: ClassVar[bytes] = b"sonm"

    __slots__ = ()


class MP4tvenBox(MP4TextMetadataItemBox):
    """
    TV episode (:code:`tven`) box.
    """

    _fourcc: ClassVar[bytes] = b"tven"

    __slots__ = ()


class MP4tvnnBox(MP4TextMetadataItemBox):
    """
    TV network (:code:`tvnn`) box.
    """

    _fourcc: ClassVar[bytes] = b"tvnn"

    __slots__ = ()


class MP4tvshBox(MP4TextMetadataItemBox):
    """
    TV show (:code:`tvsh`) box.
    """

    _fourcc: ClassVar[bytes] = b"tvsh"

    __slots__ = ()


class MP4CARTBox(MP4TextMetadataItemBox):
    """
    Artist (:code:`\xa9ART`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9ART"

    __slots__ = ()


class MP4CalbBox(MP4TextMetadataItemBox):
    """
    Album (:code:`\xa9alb`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9alb"

    __slots__ = ()


class MP4CcmtBox(MP4TextMetadataItemBox):
    """
    Comment (:code:`\xa9cmt`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9cmt"

    __slots__ = ()


class MP4CdayBox(MP4TextMetadataItemBox):
    """
    Release date (:code:`\xa9day`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9day"

    __slots__ = ()


class MP4CgenBox(MP4TextMetadataItemBox):
    """
    Genre (:code:`\xa9gen`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9gen"

    __slots__ = ()


class MP4CgrpBox(MP4TextMetadataItemBox):
    """
    Grouping (:code:`\xa9grp`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9grp"

    __slots__ = ()


class MP4ClyrBox(MP4TextMetadataItemBox):
    """
    Lyrics (:code:`\xa9lyr`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9lyr"

    __slots__ = ()


class MP4CnamBox(MP4TextMetadataItemBox):
    """
    Title (:code:`\xa9nam`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9nam"

    __slots__ = ()


class MP4CtooBox(MP4TextMetadataItemBox):
    """
    Encoder (:code:`\xa9too`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9too"

    __slots__ = ()


class MP4CwrtBox(MP4TextMetadataItemBox):
    """
    Composer (:code:`\xa9wrt`) box.
    """

    _fourcc: ClassVar[bytes] = b"\xa9wrt"

    __slots__ = ()


class MP4covrBox(MP4MetadataItemBox, register_type=True):
    """
    Artwork cover (:code:`covr`) box.
    """

    _fourcc: ClassVar[bytes] = b"covr"
    _data_types: ClassVar[set[int]] = {13, 14, 27}

    __slots__ = ()

    @classmethod
    def _prepare_user_value(cls, value: bytes, /) -> tuple[bytes, int | None]:
        """
        Validate and normalize a user-specified image metadata item
        value.

        Parameters
        ----------
        value : bytes; positional-only
            User-specified image metadata item value.

        Returns
        -------
        value : bytes
            Normalized image metadata item value.

        data_type : int
            Associated data type of the position metadata item value.
        """
        validate_type("value", value, bytes)
        if value.startswith(b"\xff\xd8\xff"):
            return bytes, 13
        elif value.startswith(b"\x89PNG\r\n\x1a\n"):
            return bytes, 14
        elif value.startswith(b"BM"):
            return bytes, 27
        else:
            raise ValueError(
                "MP4 artwork covers must be JPEG, PNG, or BMP images."
            )

    @classmethod
    def _stringify_data_box_value(cls, data_box: MP4dataBox, /) -> bytes:
        """
        Stringify an image metadata item value.

        Parameters
        ----------
        data_box : MP4dataBox; positional-only
            MP4 :code:`data` box to stringify.

        Returns
        -------
        value : bytes
            Stringified image metadata item value.
        """
        return data_box._value


class MP4cpilBox(MP4IntegerMetadataItemBox):
    """
    Compilation (:code:`cpil`) box.
    """

    _fourcc: ClassVar[bytes] = b"cpil"
    _lower_bound: ClassVar[float] = -5e-324
    _upper_bound: ClassVar[int] = 1

    __slots__ = ()


class MP4hdvdBox(MP4IntegerMetadataItemBox):
    """
    HD video (:code:`hdvd`) box.
    """

    _fourcc: ClassVar[bytes] = b"hdvd"
    _lower_bound: ClassVar[float] = -5e-324
    _upper_bound: ClassVar[int] = 1

    __slots__ = ()


class MP4pgapBox(MP4IntegerMetadataItemBox):
    """
    Gapless playback (:code:`pgap`) box.
    """

    _fourcc: ClassVar[bytes] = b"pgap"
    _lower_bound: ClassVar[float] = -5e-324
    _upper_bound: ClassVar[int] = 1

    __slots__ = ()


class MP4stikBox(MP4IntegerMetadataItemBox):
    """
    Media type (:code:`stik`) box.
    """

    _fourcc: ClassVar[bytes] = b"stik"
    _lower_bound: ClassVar[float] = -5e-324
    _upper_bound: ClassVar[int] = 0x7F

    __slots__ = ()


class MP4tmpoBox(MP4IntegerMetadataItemBox):
    """
    Tempo (:code:`tmpo`) box.
    """

    _fourcc: ClassVar[bytes] = b"tmpo"
    _lower_bound: ClassVar[float] = -5e-324
    _upper_bound: ClassVar[int] = 0x7FFF

    __slots__ = ()


class MP4tvesBox(MP4IntegerMetadataItemBox):
    """
    Sort TV episode (:code:`tves`) box.
    """

    _fourcc: ClassVar[bytes] = b"tves"
    _lower_bound: ClassVar[int] = -0x80000000
    _upper_bound: ClassVar[int] = 0x7FFFFFFF

    __slots__ = ()


class MP4tvsnBox(MP4IntegerMetadataItemBox):
    """
    TV season (:code:`tvsn`) box.
    """

    _fourcc: ClassVar[bytes] = b"tvsn"
    _lower_bound: ClassVar[int] = 0
    _upper_bound: ClassVar[int] = 0xFFFFFFFF

    __slots__ = ()


class UnknownMP4Box(SlottedMP4Box, register=False):
    """
    Unknown MP4 box.
    """

    _is_full: ClassVar[bool] = False
    _is_top_level: ClassVar[bool] = False

    __slots__ = ("_fourcc", "_payload")

    def __init__(
        self,
        fourcc: bytes,
        payload: bytes | bytearray | MP4Box | OrderedCollection[MP4Box],
        *,
        parent: MP4Box | None = None,
    ) -> None:
        """
        Parameters
        ----------
        fourcc : bytes
            Four-character code.

        payload : bytes, bytearray, MP4Box, or OrderedCollection[MP4Box]
            Box payload, including the version and flags for full boxes.

        parent : MP4Box or None; keyword-only; optional
            Parent box.
        """
        self.parent = parent
        self._flags = self._version = None

        validate_type("fourcc", fourcc, bytes)
        if len(fourcc) != 4:
            raise ValueError("`fourcc` must be a 4-byte encoded string.")
        self._fourcc = fourcc

        match payload:
            case list() | tuple():
                for idx, box in enumerate(payload):
                    validate_type(f"box[{idx}]", box, MP4Box)
                self._payload = list(payload)
            case MP4Box():
                self._payload = [payload]
            case bytes() | bytearray():
                self._payload = bytes(payload)
            case _:
                raise TypeError(
                    "`payload` must be a bytes object, a bytearray, or "
                    "one or more MP4Box objects."
                )

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(fourcc={self._fourcc!r}, "
            f"payload=<{self._payload_length} byte(s)>, "
            f"parent={self._parent_string})"
        )

    @classmethod
    def _from_stream(
        cls, stream: memoryview, /, *, parent: MP4Box | None, strict: bool
    ) -> Self:
        """
        Instantiate a :class:`UnknownMP4Box` object from a MP4 box
        bytestream.

        Parameters
        ----------
        stream : memoryview; positional-only
            Bytestream containing the MP4 box data.

        parent : MP4Box or None; keyword-only
            Parent box.

        strict : bool; keyword-only
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        box : UnknownMP4Box
            Unknown MP4 box.
        """
        obj, box_length, _, offset = super()._from_stream(
            stream, parent=parent, strict=strict
        )
        obj._fourcc = stream[4:8].tobytes()
        obj._payload = stream[offset:box_length].tobytes()
        return obj

    @classmethod
    def from_stream(
        cls,
        stream: BytesLike,
        /,
        *,
        parent: MP4Box | None = None,
        strict: bool = True,
    ) -> Self:
        """
        Instantiate a :class:`UnknownMP4Box` object from a bytes-like
        object.

        Parameters
        ----------
        stream : BytesLike; positional-only
            Bytes-like object containing the MP4 box data.

        parent : MP4Box or None; keyword-only; optional
            Parent box.

        strict : bool; keyword-only; default: :code:`True`
            Whether to ensure metadata strictly adheres to the MP4
            specifications.

        Returns
        -------
        box : UnknownMP4Box
            Unknown MP4 box.
        """
        return cls._from_stream(
            as_buffer(stream), parent=parent, strict=strict
        )

    @property
    def _payload_length(self) -> int:
        """
        Box payload length, in bytes.
        """
        payload = self._payload
        if isinstance(payload, bytes):
            return len(payload)

        return sum(pl._box_length for pl in payload)

    @property
    def fourcc(self) -> bytes:
        """
        :bdg-primary:`get` :bdg-secondary-line:`set` Four-character code.
        """
        return self._fourcc

    @property
    def payload(self) -> bytes | list[MP4Box]:
        """
        :bdg-primary:`get` :bdg-secondary-line:`set` Box payload.
        """
        payload = self._payload
        if isinstance(payload, bytes):
            return self._payload

        return self._payload.copy()
