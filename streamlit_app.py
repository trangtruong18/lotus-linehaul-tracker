import streamlit as st

from tracker import ui

st.set_page_config(page_title="Lotus Linehaul Tracker", page_icon="🚚", layout="wide")
ui.keep_filters()

page = st.navigation([
    st.Page("app_pages/overview.py", title="KPI Overview", icon=":material/dashboard:", default=True),
    st.Page("app_pages/region.py", title="Region Deep Dive", icon=":material/map:"),
    st.Page("app_pages/volume.py", title="Volume and Network", icon=":material/route:"),
    st.Page("app_pages/occupancy.py", title="Occupancy", icon=":material/local_shipping:"),
    st.Page("app_pages/ask.py", title="Ask the Data", icon=":material/chat:"),
])
page.run()
st.sidebar.caption("Portfolio project. Lotus Linehaul is a fictional company and all data is synthetic.")
