import streamlit as st

st.set_page_config(page_title="Türkiye POI", page_icon="📍", layout="wide")

pages = [
    st.Page("poi_dashboard/source_page.py", title="Kaynakları İncele", icon="🔎", default=True),
    st.Page("poi_dashboard/download_page.py", title="İndirme Yönetimi", icon="⬇️"),
]
st.navigation(pages).run()
