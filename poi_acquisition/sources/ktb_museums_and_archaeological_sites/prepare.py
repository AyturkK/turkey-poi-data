from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import DOWNLOADED_FILE_PATH

PROCESSED_DATA_DIR = DATA_DIR / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)


def _merge_first_two_columns(df, worksheet, skiprows):
    for merged_range in worksheet.merged_cells.ranges:
        min_col, min_row, max_col, max_row = merged_range.bounds

        # First two cols only
        if min_col != max_col or min_col > 2:
            continue

        # Excel row number to df index
        start = min_row - (skiprows + 1)
        end = max_row - (skiprows + 1 + 1)

        #print("starting row: ", min_row, "ending row: ", max_row, "column: ", min_col)
        
        if start < 0 or start >= len(df):
            continue

        column = df.columns[min_col - 1]
        
        df.loc[start:end, column] = worksheet.cell(
            row=min_row,
            column=min_col,
        ).value


if __name__ == "__main__":
    print(f"Preparing KTB Museums and Archaeological Sites data from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_DATA_DIR}'...")
    
    import pandas as pd
    from openpyxl import load_workbook
    
    workbook = load_workbook(DOWNLOADED_FILE_PATH, data_only=True)

    # PROCESS MUSEUMS
    
    worksheet = workbook["müze listesi"]

    skiprows = 2

    df = pd.read_excel(
        DOWNLOADED_FILE_PATH,
        sheet_name="müze listesi",
        skiprows=skiprows,
        usecols="A:C",
        header=None,
        engine="openpyxl",
    )

    df = df.iloc[:, :3]

    columns = [
        "province",
        "museum_directorate",
        "affiliated_unit",
    ]

    _merge_first_two_columns(df, worksheet, skiprows)

    df = df.rename(columns=dict(zip(df.columns[: len(columns)], columns)))

    df[["province", "museum_directorate"]] = df[["province", "museum_directorate"]].ffill()
    
    df = df.dropna(subset=["affiliated_unit"])

    str_cols = df.select_dtypes(include=["object", "string"]).columns
    df[str_cols] = df[str_cols].apply(lambda s: s.str.strip())

    df.to_csv(PROCESSED_DATA_DIR / "museums.csv", index=False)

    print("mueseums.csv saved", flush=True)


    
    # PROCESS ARCHAEOLOGICAL SITES
    worksheet = workbook["örenyeri listesi"]

    skiprows = 2

    df = pd.read_excel(
        DOWNLOADED_FILE_PATH,
        sheet_name="örenyeri listesi",
        skiprows=skiprows,
        usecols="A:C",
        header=None,
        engine="openpyxl",
    )

    df = df.iloc[:, :3]

    columns = [
        "province",
        "museum_directorate",
        "affiliated_unit",
    ]

    _merge_first_two_columns(df, worksheet, skiprows)

    df = df.rename(columns=dict(zip(df.columns[: len(columns)], columns)))

    df[["province", "museum_directorate"]] = df[["province", "museum_directorate"]].ffill()
    
    df = df.dropna(subset=["affiliated_unit"])

    str_cols = df.select_dtypes(include=["object", "string"]).columns
    df[str_cols] = df[str_cols].apply(lambda s: s.str.strip())

    df.to_csv(PROCESSED_DATA_DIR / "archaeological_sites.csv", index=False)

    print("archaeological_sites.csv saved", flush=True)

    # PROCESS MAUSOLEUMS
    worksheet = workbook["türbe listesi"]

    skiprows = 2
    
    df = pd.read_excel(
        DOWNLOADED_FILE_PATH,
        sheet_name="türbe listesi",
        skiprows=skiprows,
        usecols="A:C",
        header=None,
        engine="openpyxl",
    )

    _merge_first_two_columns(df, worksheet, skiprows)

    df = df.iloc[:, 1:]
    
    columns = [
        "museum_directorate",
        "mausoleum_name",
    ]

    df = df.rename(columns=dict(zip(df.columns[: len(columns)], columns)))

    df["museum_directorate"] = df["museum_directorate"].ffill()
    
    df = df.dropna(subset=["mausoleum_name"])

    str_cols = df.select_dtypes(include=["object", "string"]).columns
    df[str_cols] = df[str_cols].apply(lambda s: s.str.strip())

    df.to_csv(PROCESSED_DATA_DIR / "mausoleums.csv", index=False)

    print("mauseloums.csv saved", flush=True)

    write_metadata(
        PROCESSED_DATA_DIR / "museums_and_archaeological_sites.meta.json",
        DatasetMetadata(
            source_id="ktb_museums_and_archaeological_sites",
            source_url="https://kvmgm.ktb.gov.tr/",
            retrieved_at=infer_retrieved_at([DOWNLOADED_FILE_PATH]),
            prepared_at=utc_now(),
        ),
    )