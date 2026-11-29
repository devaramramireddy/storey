from pathlib import Path

import polars as pl
import pytest

from storey_formula.functions import FType
from storey_semantic.model import (
    CalculatedColumn,
    Column,
    Dataset,
    Measure,
    Relationship,
    SemanticModel,
)

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"


def ftype(dtype: pl.DataType) -> FType:
    if dtype.is_numeric():
        return "number"
    if dtype == pl.Date:
        return "date"
    if dtype == pl.Boolean:
        return "boolean"
    if isinstance(dtype, pl.Datetime):
        return "datetime"
    return "string"


def to_parquet(name: str, out: Path) -> tuple[Path, list[Column]]:
    df = pl.read_csv(SAMPLES / f"{name}.csv", try_parse_dates=True)
    path = out / f"{name}.parquet"
    df.write_parquet(path)
    columns = [Column(c, ftype(t)) for c, t in df.schema.items()]
    return path, columns


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("semantic")


@pytest.fixture(scope="session")
def model(data_dir: Path) -> SemanticModel:
    tx_path, tx_cols = to_parquet("transactions", data_dir)
    pr_path, pr_cols = to_parquet("projects", data_dir)
    ld_path, ld_cols = to_parquet("leads", data_dir)
    transactions = Dataset(
        id="tx",
        name="Transactions",
        parquet_path=str(tx_path),
        columns=tx_cols,
        calculated=[
            CalculatedColumn("Price per sqft", "DIVIDE([price_aed], [area_sqft])"),
            CalculatedColumn("Is sold", '[status] = "Sold"'),
            CalculatedColumn("Sold price", "IF([Is sold], [price_aed], 0)"),
        ],
        measures=[
            Measure("Total Sales", "SUM([Sold price])", format="currency", currency="AED"),
            Measure("Deals", "COUNT([txn_id])"),
            Measure("Avg Price", "DIVIDE([Total Sales], [Deals])", format="currency"),
        ],
    )
    projects = Dataset(
        id="pr",
        name="Projects",
        parquet_path=str(pr_path),
        columns=pr_cols,
        calculated=[],
        measures=[Measure("Project count", "COUNT([project_id])")],
    )
    leads = Dataset(
        id="ld",
        name="Leads",
        parquet_path=str(ld_path),
        columns=ld_cols,
        calculated=[],
        measures=[Measure("Lead count", "COUNT([lead_id])")],
    )
    return SemanticModel(
        datasets=[transactions, projects, leads],
        relationships=[
            Relationship("tx", "project_id", "pr", "project_id", "many_to_one"),
            Relationship("ld", "project_id", "pr", "project_id", "many_to_one"),
        ],
    )


@pytest.fixture(scope="session")
def transactions_df() -> pl.DataFrame:
    return pl.read_csv(SAMPLES / "transactions.csv", try_parse_dates=True)


@pytest.fixture(scope="session")
def projects_df() -> pl.DataFrame:
    return pl.read_csv(SAMPLES / "projects.csv", try_parse_dates=True)
