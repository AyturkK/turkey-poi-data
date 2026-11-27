from pathlib import Path

import streamlit as st

from poi_dashboard import jobs
from poi_dashboard.paths import ROOT
from poi_dashboard.storage import progress_is_active, read_job, read_progress, read_sources
from poi_acquisition import list_captures


def format_size(size: int) -> str:
    if size >= 1_000_000_000:
        return f"{size / 1_000_000_000:.1f} GB"
    return f"{size / 1_000_000:.0f} MB"


def read_log_tail(path: Path, limit: int = 35) -> str:
    if not path.is_file():
        return "Henüz günlük çıktısı yok."
    with path.open("r", encoding="utf-8", errors="replace") as log:
        return "".join(log.readlines()[-limit:]).strip() or "Henüz günlük çıktısı yok."


@st.fragment(run_every="2s")
def render_job_status() -> None:
    progress = read_progress()
    job = read_job()
    active = progress_is_active(progress)
    with st.container(border=True):
        st.subheader("İşlem durumu")
        if active:
            st.info(f"{progress.get('source_id', 'OSM')} · {progress.get('message', 'Başlatılıyor')}")
            if progress.get("total_bytes"):
                done = progress.get("bytes_downloaded", 0)
                total = progress["total_bytes"]
                st.progress(min(done / total, 1.0), text=f"{format_size(done)} / {format_size(total)}")
            elif progress.get("rows_written"):
                st.caption(f"Hazırlanan kayıt: {progress['rows_written']:,}")
            elif progress.get("operation") == "overture":
                st.caption("Overture sorgusu sürüyor; bu aşamada yüzde ilerlemesi sağlanmıyor.")
        elif progress.get("state") == "failed":
            st.error(progress.get("error") or progress.get("message", "İşlem başarısız oldu."))
        elif progress.get("state") == "completed":
            st.success(progress.get("message", "Son işlem tamamlandı."))
        elif progress.get("state") == "running":
            st.warning("Durum güncellemesi gecikti; günlük çıktısını kontrol et.")
        else:
            st.caption("Çalışan bir indirme veya hazırlama işlemi yok.")

        if job:
            log_path = ROOT / job.get("log_file", "")
            if log_path.is_file():
                with st.expander("Son günlük satırları"):
                    st.code(read_log_tail(log_path), language="text")


st.title("İndirme Yönetimi")
st.caption("İndirme ve veri hazırlama işlemlerini buradan başlat; hiçbir iş sayfa açılınca kendiliğinden başlamaz.")

sources = {item["source_id"]: item for item in read_sources()}
busy = progress_is_active(read_progress())
osm_source = sources.get("osm_geofabrik_turkey", {})
pbf_path = ROOT / osm_source.get("raw_file", "data/raw/turkey-latest.osm.pbf")

with st.container(border=True):
    st.subheader("OpenStreetMap · Geofabrik")
    st.write("Türkiye OSM PBF dosyası ve POI adaylarını CSV’ye aktarma.")
    pbf_ready = pbf_path.is_file()
    if pbf_ready:
        st.caption(f"Mevcut PBF: {format_size(pbf_path.stat().st_size)}")
    left, right = st.columns(2)
    with left:
        if st.button("PBF’yi güncelle" if pbf_ready else "PBF’yi indir", disabled=busy, use_container_width=True):
            jobs.start_job("download", force=pbf_ready)
            st.rerun()
    with right:
        if st.button("POI adaylarını dışa aktar", disabled=busy or not pbf_ready, use_container_width=True):
            jobs.start_job("export")
            st.rerun()
    st.caption("İndirme büyük bir PBF dosyası alır; dışa aktarım CPU ve disk kullanır.")

with st.container(border=True):
    st.subheader("Overture Maps Places · Türkiye")
    st.write("İşletme, hizmet, okul, sağlık, ibadet ve diğer yer kayıtları. Yalnızca Türkiye adresli kayıtlar alınır.")
    item = sources.get("overture_places_turkey", {})
    if item.get("record_count") is not None:
        st.caption(f"Son alınan: {item['record_count']:,} kayıt · sürüm {item.get('source_version', '—')}")
    st.caption("Bulut Parquet verisini tarar; ağ ve CPU kullanımı yüksek olabilir. İlerleme yüzdesi kaynaktan sağlanmıyor.")
    st.link_button("Kaynak açıklaması", "https://docs.overturemaps.org/guides/places/")
    if st.button("Overture Türkiye verisini indir", disabled=busy, use_container_width=True):
        jobs.start_job("overture")
        st.rerun()

with st.container(border=True):
    st.subheader("GeoNames · Türkiye")
    st.write("Yerleşim ve coğrafi adlar; işletme POI’leri için tamamlayıcı referans kaynağıdır.")
    item = sources.get("geonames_turkey", {})
    if item.get("record_count") is not None:
        st.caption(f"Son alınan: {item['record_count']:,} coğrafi kayıt")
    st.caption("Küçük ZIP arşivi; indirme sonrası arayüzün inceleyebileceği ortak tabloya dönüştürülür.")
    st.link_button("Kaynak açıklaması", "https://www.geonames.org/export/")
    if st.button("GeoNames Türkiye verisini indir", disabled=busy, use_container_width=True):
        jobs.start_job("geonames")
        st.rerun()

with st.container(border=True):
    st.subheader("Tuzla Belediyesi · Sosyal Tesisler")
    st.write("Belediyenin özgün CSV kaynağını yeni bir yakalama olarak edin.")
    item = sources.get("tuzla_social_facilities", {})
    if item.get("record_count") is not None:
        st.caption(f"Son işlenen: {item['record_count']:,} kayıt · sürüm {item.get('source_version', '—')}")
    left, right = st.columns(2)
    with left:
        if st.button("Özgün CSV’yi edin", disabled=busy, use_container_width=True):
            jobs.start_job("tuzla_acquire", force=True)
            st.rerun()
    with right:
        if st.button("Güncel CSV’yi işle", disabled=busy or not (ROOT / item.get("raw_file", "")).is_file(), use_container_width=True):
            jobs.start_job("tuzla_import")
            st.rerun()

render_job_status()

st.subheader("İndirilen kaynak dosyaları")
downloaded = []
for item in sources.values():
    raw_path = ROOT / item.get("raw_file", "")
    if item.get("status") in {"downloaded", "collected"} and raw_path.is_file():
        downloaded.append({
            "Kaynak": item.get("title", item["source_id"]),
            "Kayıt": item.get("record_count", "—"),
            "Boyut": format_size(raw_path.stat().st_size),
            "İndirildi": item.get("retrieved_at_utc", "—"),
            "Dosya": item.get("raw_file", ""),
        })
if downloaded:
    st.dataframe(downloaded, use_container_width=True, hide_index=True)
else:
    st.info("Ek kaynak henüz indirilmedi.")

st.subheader("Edinim geçmişi")
captures = list_captures(root=ROOT)
if captures:
    titles = {item["source_id"]: item.get("title", item["source_id"]) for item in sources.values()}
    capture_rows = [{
        "Kaynak": titles.get(item["source_id"], item["source_id"]),
        "Durum": item.get("status", "—"),
        "Sürüm": item.get("source_version", "—"),
        "Edinim zamanı": item.get("retrieved_at_utc", "—"),
        "Kayıt": item.get("record_count", "—"),
        "Boyut (byte)": item.get("raw_bytes", "—"),
        "SHA-256": item.get("raw_sha256", "—"),
        "Ham dosya": item.get("raw_file", "—"),
        "Yakalama": item["capture_id"],
    } for item in captures]
    st.dataframe(capture_rows, use_container_width=True, hide_index=True)
else:
    st.info("Henüz edinim manifesti yok. İlk edinimden sonra sürüm ve kaynak geçmişi burada görünür.")
