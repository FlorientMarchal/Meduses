"""Load trajectory CSVs into the normalised point table used by the pipeline.

Every dataset is reduced to one row per trajectory point with the columns
``traj_id, time, lat, lon, category`` (plus the optional ``group`` column when a
dataset is split into several independent graphs). ``time`` is numeric and
increases along each trajectory, in the direction the flows will be drawn.
Source columns listed in ``InputSpec.keep_columns`` are carried along unchanged
as ``source:<name>`` columns, e.g. to export the points with their graph nodes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.api.types import union_categoricals

SOURCE_PREFIX = "source:"  # prefix of the source columns carried through the pipeline (InputSpec.keep_columns)


@dataclass
class TimeSpec:
    """How the source time column becomes the numeric ``time`` column.

    format:     "numeric" or "datetime".
    origin:     optional source column holding a per-row reference time
                (e.g. the observation date of a back-tracked trajectory).
    direction:  "backward" (default) -> origin - time, "forward" -> time - origin.
                Flows are drawn in increasing ``time`` order.
    unit:       pandas timedelta unit used to express datetime differences.
    max_duration:
                optional cut: points with a ``time`` above this value are dropped
                (e.g. 90 keeps the first 90 days after the origin).
    datetime_format:
                strftime format of datetime columns; "ISO8601" (default) accepts any
                ISO 8601 variant quickly, "mixed" parses each value separately (slow).
    """

    column: str = "time"
    format: str = "numeric"
    origin: str | None = None
    direction: str = "backward"
    unit: str = "D"
    max_duration: float | None = None
    datetime_format: str | None = "ISO8601"


@dataclass
class InputSpec:
    path: Path
    traj_id: str = "label"
    lat: str = "lat"
    lon: str = "lon"
    category: str | None = None
    group_by: str | None = None
    filters: dict[str, list] = field(default_factory=dict)
    time: TimeSpec = field(default_factory=TimeSpec)
    min_points: int = 2
    chunksize: int = 2_000_000
    keep_columns: list[str] = field(default_factory=list)  # source columns carried unchanged, as "source:<name>"


def read_points(spec: InputSpec) -> pd.DataFrame:
    """Read ``spec.path`` and return the normalised point table.

    The CSV is read in chunks and each chunk is reduced to numeric columns right
    away, so large inputs (e.g. the 2.7 GB Pelagia file) fit in memory.
    """
    return points_from_chunks(_read_filtered(spec), spec)


def points_from_chunks(raw_chunks, spec: InputSpec) -> pd.DataFrame:
    """The normalised point table of source rows (DataFrames with the source columns of ``spec``, already
    filtered): ``read_points`` without the reading, e.g. for a table uploaded to a web application."""
    chunks = [_normalise_chunk(chunk, spec) for chunk in raw_chunks if len(chunk)]
    if not chunks:
        raise ValueError(f"No rows of {spec.path} match the filters {spec.filters}.")
    groups = union_categoricals([chunk.pop("group").astype("category") for chunk in chunks]) if spec.group_by else None
    points = pd.concat(chunks, ignore_index=True)
    if groups is not None:
        points.insert(0, "group", groups)
    if spec.time.format == "datetime" and not spec.time.origin:
        # chunks hold absolute times: express them relative to the dataset start
        sign = -1.0 if spec.time.direction == "backward" else 1.0
        points["time"] -= sign * (sign * points["time"]).min()
    if spec.time.max_duration is not None:
        points = points[points["time"] <= spec.time.max_duration]
    points = points.dropna(subset=["traj_id", "time", "lat", "lon"])
    return prepare_points(points, spec.min_points)


def combine_groups(points: pd.DataFrame) -> pd.DataFrame:
    """Points of several groups as one set of trajectories: trajectory ids are only unique within a group, so
    trajectory ``t`` of group ``g`` becomes ``g/t`` (``traj_id``); its id within the group is kept as
    ``group_traj_id``, and unused group categories are dropped."""
    points = points.copy()
    points["group"] = points["group"].astype("category").cat.remove_unused_categories()
    points["group_traj_id"] = points["traj_id"]
    points["traj_id"] = points["group"].astype(str) + "/" + points["traj_id"].astype(str)
    return points


def list_groups(spec: InputSpec) -> list:
    """Values of the ``group_by`` column (restricted by its filter), read without loading the points.

    Parquet only: lets each group be read on its own with a pushed-down filter.
    """
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    # dictionary-encoded: identifiers repeat on every row, decoding them as strings is slow
    column = pq.read_table(spec.path, columns=[spec.group_by], read_dictionary=[spec.group_by]).column(0)
    groups = sorted(pc.unique(column).to_pylist())
    wanted = spec.filters.get(spec.group_by)
    if wanted is not None:
        wanted = {str(value) for value in wanted}
        groups = [g for g in groups if str(g) in wanted]
    return groups


def prepare_points(points: pd.DataFrame, min_points: int = 2) -> pd.DataFrame:
    """Sort points along their trajectories and drop short trajectories."""
    keys = ["group", "traj_id"] if "group" in points.columns else ["traj_id"]
    points = points.sort_values(keys + ["time"], kind="stable").reset_index(drop=True)
    sizes = points.groupby(keys, sort=False)["time"].transform("size")
    return points[sizes >= min_points].reset_index(drop=True)


def _read_filtered(spec: InputSpec):
    columns = {spec.traj_id, spec.lat, spec.lon, spec.time.column, *spec.filters, *spec.keep_columns}
    for optional in (spec.category, spec.group_by, spec.time.origin):
        if optional:
            columns.add(optional)
    if Path(spec.path).suffix == ".parquet":
        yield from _read_parquet(spec, sorted(columns))
        return
    # group identifiers (e.g. "Jellyfish_record_188901") repeat on every row: keep them as categories
    dtype = {spec.group_by: "category"} if spec.group_by else None
    for chunk in pd.read_csv(spec.path, usecols=sorted(columns), dtype=dtype, chunksize=spec.chunksize):
        for column, values in spec.filters.items():
            # compare as text: identifiers such as observation ids are matched exactly
            chunk = chunk[chunk[column].astype(str).isin([str(value) for value in values])]
        if len(chunk):
            yield chunk


def _read_parquet(spec: InputSpec, columns: list[str]):
    """Parquet counterpart of the CSV reader: filters are pushed down to pyarrow,
    so only the matching rows of the requested columns are ever loaded."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.dataset as ds

    dataset = ds.dataset(spec.path, format="parquet")
    condition = None
    for column, values in spec.filters.items():
        # filter values come from YAML (often text): cast them to the column type
        wanted = pa.array([str(value) for value in values]).cast(dataset.schema.field(column).type)
        clause = pc.field(column).isin(wanted)
        condition = clause if condition is None else condition & clause
    for batch in dataset.to_batches(columns=columns, filter=condition, batch_size=spec.chunksize):
        if batch.num_rows:
            chunk = batch.to_pandas()
            if spec.group_by:
                chunk[spec.group_by] = chunk[spec.group_by].astype("category")
            yield chunk


def _normalise_chunk(raw: pd.DataFrame, spec: InputSpec) -> pd.DataFrame:
    points = pd.DataFrame(
        {
            "traj_id": raw[spec.traj_id].to_numpy(),
            "time": _numeric_time(raw, spec.time),
            "lat": raw[spec.lat].astype(float).to_numpy(),
            "lon": raw[spec.lon].astype(float).to_numpy(),
            "category": raw[spec.category].astype(str).to_numpy() if spec.category else "all",
        }
    )
    for column in spec.keep_columns:
        points[SOURCE_PREFIX + column] = raw[column].to_numpy()
    if spec.group_by:
        points.insert(0, "group", raw[spec.group_by].array)
    return points


def _numeric_time(raw: pd.DataFrame, spec: TimeSpec) -> np.ndarray:
    if spec.format == "numeric":
        time = raw[spec.column].astype(float)
        origin = raw[spec.origin].astype(float) if spec.origin else 0.0
        delta = time - origin
    elif spec.format == "datetime":
        time = pd.to_datetime(raw[spec.column], format=spec.datetime_format, utc=True)
        origin = (
            pd.to_datetime(raw[spec.origin], format=spec.datetime_format, utc=True)
            if spec.origin
            else pd.Timestamp(0, tz="UTC")  # made relative to the dataset start in read_points
        )
        delta = (time - origin) / pd.Timedelta(1, unit=spec.unit)
    else:
        raise ValueError(f"Unknown time format: {spec.format!r}")
    if spec.direction == "backward":
        delta = -delta
    elif spec.direction != "forward":
        raise ValueError(f"Unknown time direction: {spec.direction!r}")
    return np.asarray(delta, dtype=float)
