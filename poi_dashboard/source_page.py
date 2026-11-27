import importlib
from pathlib import Path

import pandas as pd
import streamlit as st

from poi_dashboard.paths import PBF_PATH, ROOT
from poi_dashboard.schema import POI_KEYS
from poi_dashboard import storage

# Streamlit may rerun this page while keeping imported helper modules in memory.
storage = importlib.reload(storage)
read_manifest = storage.read_manifest
read_sources = storage.read_sources
search_records = storage.search_records
summarize_csv = storage.summarize_csv
summarize_observations_csv = storage.summarize_observations_csv

@st.cache_data(show_spinner="Kaynak özeti hazırlanıyor…")
def cached_summary(
    source_id: str, path: str, size: int, modified_ns: int, profile_version: int
) -> dict:
    source_path = Path(path)
    if source_id == "osm_geofabrik_turkey":
        return summarize_csv(source_path, size, modified_ns, POI_KEYS)
    return summarize_observations_csv(source_path, size, modified_ns)


@st.cache_data(show_spinner=False)
def cached_records(
    source_id: str,
    path: str,
    size: int,
    modified_ns: int,
    query: str,
    quality_filter: str,
    category_filter: str,
    limit: int,
) -> list[dict]:
    return search_records(
        Path(path), source_id, query, POI_KEYS,
        limit=limit, quality_filter=quality_filter, category_filter=category_filter,
    )


def format_size(size: int) -> str:
    if size >= 1_000_000_000:
        return f"{size / 1_000_000_000:.1f} GB"
    return f"{size / 1_000_000:.0f} MB"


st.title("Kaynakları İncele")
st.caption("Her veri kaynağını ayrı incele; kayıtları eşleştirme sonraki aşamada yapılacak.")

sources = read_sources()
manifest = read_manifest()
if not sources:
    st.info("Henüz kaynak envanteri yok.")
    st.stop()

source_by_id = {source["source_id"]: source for source in sources}
source_ids = list(source_by_id)
selected_id = st.selectbox(
    "Veri kaynağı",
    source_ids,
    format_func=lambda source_id: source_by_id[source_id].get("title", source_id),
)
selected_source = source_by_id[selected_id]
processed_path = ROOT / selected_source["processed_file"]

if selected_source.get("status") == "downloaded":
    st.warning("Yeni ham kaynak edinildi; aşağıdaki işlenmiş kayıtlar önceki edinime ait olabilir.")

if not processed_path.is_file():
    st.info("Bu kaynak henüz indirilmedi veya hazırlanmadı. İndirme Yönetimi sayfasından başlatabilirsin.")
    st.stop()

file_stat = processed_path.stat()
summary = cached_summary(
    selected_id, str(processed_path), file_stat.st_size, file_stat.st_mtime_ns, 2
)
summary.setdefault("missing_coordinates", 0)
summary.setdefault("invalid_coordinates", 0)
summary.setdefault("duplicate_name_location", None)
summary.setdefault("quality_flags", {})

period = selected_source.get("data_period") or selected_source.get("snapshot_data_time_utc", "—")
updated = selected_source.get("portal_updated_at") or selected_source.get("retrieved_at_utc", "—")
metrics = st.columns(4)
metrics[0].metric("Kaynak kaydı", f"{summary['rows']:,}")
named_ratio = summary["named_rows"] / summary["rows"] if summary["rows"] else 0
metrics[1].metric("Adı bulunan", f"{named_ratio:.1%}")
coordinate_rows = summary["rows"] - summary["missing_coordinates"] - summary["invalid_coordinates"]
coordinate_ratio = coordinate_rows / summary["rows"] if summary["rows"] else 0
metrics[2].metric("Geçerli koordinat alanı", f"{coordinate_ratio:.1%}")
metrics[3].metric("Veri dönemi", period)
st.caption(f"Kapsam: {selected_source.get('coverage', '—')} · Son güncelleme / edinim: {updated}")

if selected_id != "osm_geofabrik_turkey":
    st.info("Bu kaynak OSM’den bağımsız tutuluyor; kayıtlar henüz eşleştirilmedi.")

st.divider()
left, right = st.columns([1, 1])
with left:
    st.subheader("Bu kaynağın kategorileri")
    category_frame = pd.DataFrame(summary["top_categories"], columns=["Kategori", "Kayıt"])
    if category_frame.empty:
        st.info("Kategori bilgisi bulunamadı.")
    else:
        st.bar_chart(category_frame, x="Kategori", y="Kayıt", height=300)
with right:
    st.subheader("Kalite özeti")
    if selected_id == "osm_geofabrik_turkey":
        type_frame = pd.DataFrame(
            [{"OSM türü": key, "Kayıt": value} for key, value in summary["type_counts"].items()],
            columns=["OSM türü", "Kayıt"],
        )
        if type_frame.empty:
            st.info("OSM türü özeti bulunamadı.")
        else:
            st.bar_chart(type_frame, x="OSM türü", y="Kayıt", height=250)
        st.caption(
            f"Adsız: {summary['unnamed_rows']:,} · "
            f"Koordinatı eksik: {summary['missing_coordinates']:,} · "
            f"Koordinat aralık dışında: {summary['invalid_coordinates']:,} · "
            f"Bozuk etiket JSON’u: {summary['malformed_tags']:,}"
        )
    else:
        quality_rows = [
            {"Kontrol": "Adı eksik", "Kayıt": summary["unnamed_rows"]},
            {"Kontrol": "Koordinatı eksik", "Kayıt": summary["missing_coordinates"]},
            {"Kontrol": "Koordinat aralık dışında", "Kayıt": summary["invalid_coordinates"]},
        ]
        if summary.get("duplicate_name_location") is not None:
            quality_rows.append({
                "Kontrol": "Aynı ad ve konum", "Kayıt": summary["duplicate_name_location"]
            })
        for flag, count in summary.get("quality_flags", {}).items():
            quality_rows.append({"Kontrol": f"Kaynak bayrağı: {flag}", "Kayıt": count})
        st.dataframe(pd.DataFrame(quality_rows), use_container_width=True, hide_index=True)

st.caption("Koordinat kontrolü genel enlem/boylam aralığını doğrular; Türkiye sınır poligonu kontrolü değildir.")
if selected_id == "osm_geofabrik_turkey":
    st.caption("OSM dışa aktarımında way/relation geometrileri henüz üretilmediği için bu kayıtlarda nokta koordinatı bulunmayabilir.")
elif summary.get("duplicate_name_location"):
    st.caption("Aynı ad ve konum sayısı, 5 ondalık koordinata yuvarlanmış olası tekrarları gösterir; otomatik silme yapılmaz.")

st.subheader("Kaynak kayıtları")
filters = st.columns([2, 1, 1, 1])
with filters[0]:
    query = st.text_input(
        "Bu kaynakta ara",
        placeholder="Ad, kategori, adres veya etiket",
        key=f"source-query-{selected_id}",
    )
with filters[1]:
    categories = [category for category, _ in summary["top_categories"]]
    category_filter = st.selectbox(
        "Kategori", ["all", *categories],
        format_func=lambda value: "Tüm kategoriler" if value == "all" else value,
        key=f"source-category-{selected_id}",
    )
with filters[2]:
    quality_options = [
        "all", "missing_name", "missing_coordinates", "invalid_coordinates"
    ]
    if summary.get("quality_flags"):
        quality_options.append("source_flags")
    quality_filter = st.selectbox(
        "Kalite filtresi",
        quality_options,
        format_func=lambda value: {
            "all": "Tüm kayıtlar",
            "missing_name": "Adı eksik",
            "missing_coordinates": "Koordinatı eksik",
            "invalid_coordinates": "Geçersiz koordinat",
            "source_flags": "Kaynakça işaretli",
        }[value],
        key=f"source-quality-{selected_id}",
    )
with filters[3]:
    limit = st.selectbox("Sonuç sınırı", [100, 500, 2_000], index=0)
records = cached_records(
    selected_id, str(processed_path), file_stat.st_size, file_stat.st_mtime_ns,
    query, quality_filter, category_filter, limit,
)
st.caption(f"Gösterilen kayıt: {len(records):,} · sınır {limit:,}; arama ve filtreler tüm kaynak dosyasında uygulanır.")
if records:
    map_rows = []
    for record in records:
        try:
            map_rows.append({
                "lat": float(record.get("Enlem", "")),
                "lon": float(record.get("Boylam", "")),
            })
        except (TypeError, ValueError):
            continue
    if map_rows:
        with st.expander(f"Harita önizlemesi · {len(map_rows):,} gösterilen kayıt"):
            st.map(pd.DataFrame(map_rows), latitude="lat", longitude="lon", size=12)
    st.dataframe(pd.DataFrame(records), use_container_width=True, hide_index=True)
else:
    st.info("Bu aramayla eşleşen kayıt bulunamadı.")

with st.expander("Kaynak metaverisi"):
    st.write(selected_source)
    if selected_id == "osm_geofabrik_turkey":
        st.write({
            "PBF boyutu": format_size(manifest.get("raw_bytes", 0)),
            "SHA-256": manifest.get("sha256", "—"),
            "PBF yolu": manifest.get("raw_file", "—"),
        })
