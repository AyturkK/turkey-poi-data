from pathlib import Path

import pandas as pd
import win32com.client

from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import PROJECT_ROOT
from .fetch import DOWNLOADS_DIR, FILE_NAMES


def read_excel_with_com(file_path, sheet_name):
    excel = win32com.client.DispatchEx("Excel.Application")
    excel.Visible = False
    excel.DisplayAlerts = False

    try:
        workbook = excel.Workbooks.Open(str(file_path), ReadOnly=True)

        worksheet = workbook.Worksheets(sheet_name)

        data = worksheet.UsedRange.Value

        workbook.Close(False)

        return pd.DataFrame(data)

    finally:
        excel.Quit()


def process_file(identifier: str, file_path: Path | str):
    if identifier == "national_parks":
        df = pd.read_excel(
            file_path,
            sheet_name="Milli Parklar",
            skiprows=7,
            header=None,
            engine="openpyxl",
        )

        df = df.rename(
            columns={
                0: "code",
                1: "province",
                2: "national_classification_code",
                3: "regional_directorate",
                4: "site_name",
                5: "number_of_national_parks",
                6: "area_ha",
                7: "proclamation_date",
                8: "longterm_development_plan",
                9: "latitude",
                10: "longitude",
                11: "altitude_mean_m",
                12: "cultural_value",
                13: "natural_value",
                14: "wetlands_value",
                15: "gological_value",
                16: "landscape_value",
                17: "recreational_value",
            }
        )

        df = df.iloc[:-6]

        df = df.replace(r"^\s*$", pd.NA, regex=True)

        df[["code", "province"]] = df[["code", "province"]].ffill()

        df = df.dropna(subset=["site_name"])

    elif identifier == "nature_parks":
        df = pd.read_excel(
            file_path,
            sheet_name="Tabiat Parkı",
            skiprows=7,
            header=None,
            engine="openpyxl",
        )

        df = df.rename(
            columns={
                0: "code",
                1: "province",
                2: "national_classification_code",
                3: "regional_directorate",
                4: "site_name",
                5: "number_of_nature_parks",
                6: "area_ha",
                7: "proclamation_date",
                8: "development_plan",
                9: "latitude",
                10: "longitude",
                11: "altitude_mean_m",
                12: "natural_value",
                13: "recreational_value",
            }
        )

        df = df.iloc[:-6]

        df = df.replace(r"^\s*$", pd.NA, regex=True)

        df[["code", "province"]] = df[["code", "province"]].ffill()

        df = df.dropna(subset=["site_name"])

    elif identifier == "natural_monuments":
        df = pd.read_excel(
            file_path,
            sheet_name="Tabiat Anıtları",
            skiprows=7,
            header=None,
            engine="openpyxl",
        )

        df = df.rename(
            columns={
                0: "code",
                1: "province",
                2: "national_classification_code",
                3: "regional_directorate",
                4: "site_name",
                5: "number_of_nature_monuments",
                6: "area_m2",
                7: "proclamation_date",
                8: "resource_value",
            }
        )

        df = df.iloc[:-2]

        df = df.replace(r"^\s*$", pd.NA, regex=True)

        df[["code", "province"]] = df[["code", "province"]].ffill()

        df = df.dropna(subset=["site_name"])

    elif identifier == "ramsar_sites":
        df = read_excel_with_com(file_path, sheet_name="Ramsar Alanları")
        df = df.iloc[5:-2, :17].reset_index(drop=True)

        df = df.rename(
            columns={
                0: "code",
                1: "province",
                2: "national_classification_code",
                3: "site_name",
                4: "number_of_ramsar_sites",
                5: "area_ha",
                6: "latitude",
                7: "longitude",
                8: "proclamation_date",
                9: "ramsar_sites_criteria",
                10: "TKA",
                11: "YHGS",
                12: "MP",
                13: "TP",
                14: "management_plan_available",
                15: "management_plan_year",
                16: "resource_value",
            }
        )

        df = df.replace(r"^\s*$", pd.NA, regex=True)

        df[["code", "province"]] = df[["code", "province"]].ffill()

        df = df.dropna(subset=["site_name"])

    elif identifier == "national_wetlands":
        df = read_excel_with_com(file_path, sheet_name="Sulak Alanlar")
        df = df.iloc[5:, :18].reset_index(drop=True)

        df = df.rename(
            columns={
                0: "code",
                1: "province",
                2: "national_classification_code",
                3: "site_name",
                4: "province_1",
                5: "province_2",
                6: "latitude",
                7: "longitude",
                8: "proclamation_year",
                9: "number_of_national_wetlands",
                10: "area_ha",
                11: "ramsar_sites_criteria",
                12: "TKA",
                13: "YHGS",
                14: "MP",
                15: "TP",
                16: "management_plan_available",
                17: "management_plan_year",
            }
        )

        df = df.iloc[:-20]

        df = df.replace(r"^\s*$", pd.NA, regex=True)

        df[["code", "province"]] = df[["code", "province"]].ffill()

        df = df.dropna(subset=["site_name"])

    elif identifier == "local_wetlands":
        df = pd.read_excel(
            file_path,
            sheet_name="Mahalli Sulak Alanlar",
            skiprows=5,
            header=None,
            engine="openpyxl",
        )

        df = df.rename(
            columns={
                0: "code",
                1: "province",
                2: "national_classification_code",
                3: "site_name",
                4: "proclamation_date",
                5: "number_of_local_wetlands",
                6: "area_ha",
            }
        )

        df = df.iloc[:-6]

        df = df.replace(r"^\s*$", pd.NA, regex=True)

        df[["code", "province"]] = df[["code", "province"]].ffill()

        df = df.dropna(subset=["site_name"])

    else:
        raise ValueError(f"Unknown identifier: {identifier}")

    processed_dir = (
        PROJECT_ROOT
        / "data"
        / "sources"
        / "dkmp_protected_areas"
        / "generated"
        / "processed"
    )
    processed_dir.mkdir(parents=True, exist_ok=True)

    df.to_csv(processed_dir / f"{identifier}.csv", index=False)


def write_protected_areas_metadata() -> Path:
    processed_dir = (
        PROJECT_ROOT
        / "data"
        / "sources"
        / "dkmp_protected_areas"
        / "generated"
        / "processed"
    )
    processed_dir.mkdir(parents=True, exist_ok=True)
    meta_path = processed_dir / "protected_areas.meta.json"
    write_metadata(
        meta_path,
        DatasetMetadata(
            source_id="dkmp_protected_areas",
            source_url="https://www.tarimorman.gov.tr/DKMP",
            retrieved_at=infer_retrieved_at(
                [DOWNLOADS_DIR / fname for fname in FILE_NAMES.values()]
            ),
            prepared_at=utc_now(),
            dataset_updated_at="2025",
            dataset_updated_at_source="filename_year",
        ),
    )
    return meta_path


if __name__ == "__main__":
    for identifier, file_name in FILE_NAMES.items():
        file_path = DOWNLOADS_DIR / file_name

        if not file_path.is_file():
            raise FileNotFoundError(
                f"{file_path} does not exist. Please run fetch.py first."
            )

        try:
            process_file(identifier, file_path)
        except Exception as e:
            print(f"Error processing {identifier}: {e}")

    write_protected_areas_metadata()
