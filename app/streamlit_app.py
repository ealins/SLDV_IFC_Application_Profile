"""Browser version of the VIBRO-IFC app (stlite): profile v0.7."""
import streamlit as st

from vibro_ifc.v07 import page

st.set_page_config(page_title="VIBRO-IFC | Profile v0.7", layout="wide", initial_sidebar_state="expanded")
page.render()
with st.sidebar:
    st.divider()
    st.caption("Browser version: the files you choose are read in this browser and are not uploaded anywhere. "
               "The IFC is read by a built-in reader (extrusions, B-reps, tessellated and mapped geometry; openings are not cut).")
