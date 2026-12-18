"""Типы вложенных колонок после сверки с канонической схемой входа Flight."""

from typing import Literal, Protocol

import pyarrow as pa


class InputColumn(Protocol):
    @property
    def null_count(self) -> int: ...


class InputRows(InputColumn, Protocol):
    def flatten(self) -> pa.FloatArray | pa.UInt32Array: ...


class _Chunk(Protocol):
    @property
    def values(self) -> InputRows: ...


class InputChunks(InputColumn, Protocol):
    @property
    def offsets(self) -> pa.Int32Array: ...

    def flatten(self) -> InputRows: ...

    def __getitem__(self, index: int) -> _Chunk: ...


class _FeatureBlock(InputColumn, Protocol):
    def field(self, name: Literal["nativeRows", "observationOffsets"]) -> InputChunks: ...


class FeatureBlocks(InputColumn, Protocol):
    def field(self, index: int) -> _FeatureBlock: ...
