"""Dashboard gempa bumi: membaca data hasil pipeline dari Supabase PostgreSQL."""
from datetime import timedelta

import pandas as pd
import plotly.express as px
import psycopg2
import streamlit as st

st.set_page_config(page_title="Earthquake Monitoring", page_icon="🌍", layout="wide")

BLUE = "#338ced"
MAG_ORDER = ["Minor", "Light", "Moderate", "Strong"]
DEPTH_ORDER = ["Shallow", "Intermediate", "Deep"]
DEPTH_COLORS = {"Shallow": "#257de0", "Intermediate": "#f47230", "Deep": "#00b894"}
NO_ALERT = "tidak ada"


# ---------- Akses data ----------
def run_query(sql):
    """Buka koneksi lewat Session Pooler, ambil data, lalu tutup lagi."""
    conn = psycopg2.connect(
        host=st.secrets["DB_HOST"], port=st.secrets["DB_PORT"],
        user=st.secrets["DB_USER"], password=st.secrets["DB_PASSWORD"],
        dbname=st.secrets["DB_NAME"], sslmode="require", connect_timeout=15)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    finally:
        conn.close()


# ttl=600: hasil query disimpan 10 menit agar tidak membebani Supabase
@st.cache_data(ttl=600, show_spinner="Mengambil data dari Supabase...")
def load_events():
    df = run_query("""
        select event_id, event_time_utc, event_date, event_hour, day_of_week,
               magnitude, magnitude_category, depth_km, depth_category,
               latitude, longitude, place, region, tsunami, alert, event_type, significance
        from fact_earthquake order by event_time_utc""")
    # Simpan sebagai UTC tanpa label zona, supaya browser tidak menggesernya ke WIB
    df["event_time_utc"] = pd.to_datetime(df["event_time_utc"], utc=True).dt.tz_localize(None)
    df["alert"] = df["alert"].fillna(NO_ALERT)
    df["event_type"] = df["event_type"].fillna("unknown")
    df["tsunami"] = df["tsunami"].fillna(0).astype(int)
    return df


@st.cache_data(ttl=600, show_spinner=False)
def load_table(name):
    queries = {
        "audit": "select * from pipeline_run_audit order by created_at desc",
        "quarantine": """
            select reject_reason, count(*) as jumlah from quarantine_earthquake
            where run_id = (select run_id from pipeline_run_audit
                            where status = 'SUCCESS' order by created_at desc limit 1)
            group by reject_reason order by jumlah desc""",
        "summary_magnitude": "select * from summary_magnitude order by event_count desc",
        "summary_depth": "select * from summary_depth order by event_count desc",
        "summary_time": "select * from summary_time order by event_date, event_hour",
        "summary_region": "select * from summary_region order by event_count desc",
    }
    return run_query(queries[name])


def show(fig, key, height=340):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10))
    st.plotly_chart(fig, width="stretch", key=key)


def number_slider(label, series, step):
    """Slider rentang angka yang mencakup seluruh nilai pada data."""
    low = float(series.min() // step * step)
    high = float(-(-series.max() // step) * step)
    if high <= low:
        high = low + step
    return st.sidebar.slider(label, low, high, (low, high), step=step)


# ---------- Muat data ----------
st.title("🌍 Earthquake Monitoring Dashboard")

try:
    events = load_events()
except Exception as err:
    st.error("Gagal mengambil data dari Supabase. Periksa Streamlit Secrets dan "
             f"pastikan project Supabase tidak sedang paused. ({type(err).__name__})")
    st.stop()

if events.empty:
    st.warning("Tabel fact_earthquake masih kosong. Jalankan pipeline di Colab dulu.")
    st.stop()

# ---------- Filter ----------
st.sidebar.header("Filter")

t_min = events["event_time_utc"].min().floor("h").to_pydatetime()
t_max = events["event_time_utc"].max().ceil("h").to_pydatetime()
if t_max <= t_min:
    t_max = t_min + timedelta(hours=1)
t_from, t_to = st.sidebar.slider("Rentang waktu (UTC)", t_min, t_max, (t_min, t_max),
                                 step=timedelta(hours=1), format="DD MMM HH:mm")

regions = st.sidebar.multiselect("Negara / wilayah", sorted(events["region"].dropna().unique()),
                                 placeholder="Semua (ketik untuk mencari)")
mag_range = number_slider("Magnitudo", events["magnitude"], 0.1)
mag_cats = st.sidebar.multiselect("Kategori magnitudo", MAG_ORDER, placeholder="Semua")
depth_range = number_slider("Kedalaman (km)", events["depth_km"], 5.0)
depth_cats = st.sidebar.multiselect("Kategori kedalaman", DEPTH_ORDER, placeholder="Semua")
tsunami = st.sidebar.selectbox("Flag tsunami", ["Semua", "Ya", "Tidak"])
alerts = st.sidebar.multiselect("Level alert", sorted(events["alert"].unique()), placeholder="Semua")
types = st.sidebar.multiselect("Tipe event", sorted(events["event_type"].unique()),
                               placeholder="Semua")
if st.sidebar.button("Muat ulang data"):
    st.cache_data.clear()
    st.rerun()

# Pembulatan kecil mencegah nilai di ujung slider terbuang karena presisi float
EPS = 1e-6
mask = (events["event_time_utc"].between(t_from, t_to)
        & events["magnitude"].between(mag_range[0] - EPS, mag_range[1] + EPS)
        & events["depth_km"].between(depth_range[0] - EPS, depth_range[1] + EPS))
for column, chosen in [("region", regions), ("magnitude_category", mag_cats),
                       ("depth_category", depth_cats), ("alert", alerts), ("event_type", types)]:
    if chosen:                      # tidak memilih apa pun berarti semua
        mask &= events[column].isin(chosen)
if tsunami != "Semua":
    mask &= events["tsunami"].eq(1 if tsunami == "Ya" else 0)
data = events[mask]

# ---------- KPI ----------
st.caption(f"Data tersedia {events['event_time_utc'].min():%d %b %Y %H:%M} sampai "
           f"{events['event_time_utc'].max():%d %b %Y %H:%M} UTC. Sumber: USGS.")
has = not data.empty
k = st.columns(5)
k[0].metric("Event hasil filter", f"{len(data):,}")
k[1].metric("Total di database", f"{len(events):,}")
k[2].metric("Magnitudo maksimum", f"{data['magnitude'].max():.1f}" if has else "-")
k[3].metric("Rata-rata kedalaman", f"{data['depth_km'].mean():.1f} km" if has else "-")
k[4].metric("Flag tsunami", f"{int(data['tsunami'].sum()):,}")

tab_main, tab_map, tab_insight, tab_data, tab_run = st.tabs(
    ["Ringkasan", "Peta", "Insight", "Data explorer", "Riwayat pipeline"])

# ---------- Ringkasan ----------
with tab_main:
    if not has:
        st.info("Tidak ada event yang cocok dengan filter.")
    else:
        level = st.radio("Tren per", ["Hari", "Jam"], horizontal=True)
        trend = (data.set_index("event_time_utc").resample("D" if level == "Hari" else "h")
                 .size().rename("Jumlah").reset_index())
        st.subheader("Jumlah event dari waktu ke waktu (UTC)")
        fig = px.line(trend, x="event_time_utc", y="Jumlah", markers=level == "Hari",
                      labels={"event_time_utc": "Waktu (UTC)"}, color_discrete_sequence=[BLUE])
        fig.update_yaxes(rangemode="tozero")
        fig.update_layout(hovermode="x unified")
        show(fig, "trend")

        left, right = st.columns(2)
        with left:
            st.subheader("Distribusi magnitudo")
            show(px.histogram(data, x="magnitude", nbins=40, color_discrete_sequence=[BLUE],
                              labels={"magnitude": "Magnitudo"})
                 .update_layout(bargap=0.08, yaxis_title="Jumlah event"), "hist_mag")
        with right:
            st.subheader("Distribusi kedalaman")
            show(px.histogram(data, x="depth_km", nbins=40, color_discrete_sequence=[BLUE],
                              labels={"depth_km": "Kedalaman (km)"})
                 .update_layout(bargap=0.08, yaxis_title="Jumlah event"), "hist_depth")

        left, right = st.columns(2)
        for box, column, order, title in [
                (left, "magnitude_category", MAG_ORDER, "Event per kategori magnitudo"),
                (right, "depth_category", DEPTH_ORDER, "Event per kategori kedalaman")]:
            counts = data[column].value_counts().reindex(order, fill_value=0).reset_index()
            counts.columns = ["Kategori", "Jumlah"]
            with box:
                st.subheader(title)
                show(px.bar(counts, x="Kategori", y="Jumlah", text="Jumlah",
                            color_discrete_sequence=[BLUE])
                     .update_traces(textposition="outside", cliponaxis=False), column)

        st.subheader("10 wilayah dengan event terbanyak")
        top = data["region"].value_counts().head(10).reset_index()
        top.columns = ["Wilayah", "Jumlah"]
        show(px.bar(top, x="Jumlah", y="Wilayah", orientation="h", text="Jumlah",
                    color_discrete_sequence=[BLUE])
             .update_traces(textposition="outside", cliponaxis=False)
             .update_yaxes(autorange="reversed", title=None), "top_region", 420)

# ---------- Peta ----------
with tab_map:
    if not has:
        st.info("Tidak ada event yang cocok dengan filter.")
    else:
        st.subheader("Peta episentrum")
        st.caption("Ukuran titik menunjukkan magnitudo, warna menunjukkan zona kedalaman.")
        points = data.assign(ukuran=data["magnitude"].clip(lower=0.5) ** 1.5)
        fig = px.scatter_map(
            points, lat="latitude", lon="longitude", color="depth_category", size="ukuran",
            size_max=18, zoom=1, opacity=0.65, map_style="carto-positron",
            color_discrete_map=DEPTH_COLORS, category_orders={"depth_category": DEPTH_ORDER},
            hover_name="place", labels={"depth_category": "Kedalaman", "magnitude": "Magnitudo",
                                        "depth_km": "Kedalaman (km)", "event_time_utc": "Waktu UTC"},
            hover_data={"magnitude": ":.1f", "depth_km": ":.1f", "event_time_utc": True,
                        "ukuran": False, "latitude": False, "longitude": False})
        fig.update_layout(legend=dict(orientation="h", y=1.05))
        show(fig, "map", 600)

# ---------- Insight ----------
with tab_insight:
    if not has:
        st.info("Tidak ada event yang cocok dengan filter.")
    else:
        st.subheader("Hubungan kedalaman dengan keparahan")
        cross = (data.groupby("depth_category").agg(
            jumlah=("event_id", "count"), rata_magnitudo=("magnitude", "mean"),
            rata_significance=("significance", "mean"), flag_tsunami=("tsunami", "sum"))
            .reindex([d for d in DEPTH_ORDER if d in set(data["depth_category"])]))
        cross["persen_tsunami"] = cross["flag_tsunami"] / cross["jumlah"] * 100
        st.dataframe(cross.round(2), width="stretch")
        st.caption("Perbandingan ini dipengaruhi cakupan sensor: gempa kecil di Amerika Serikat "
                   "tercatat jauh lebih lengkap daripada di wilayah lain.")

        st.subheader("Magnitudo dan significance")
        fig = px.scatter(data, x="magnitude", y="significance", color="depth_category",
                         color_discrete_map=DEPTH_COLORS, opacity=0.6, hover_name="place",
                         category_orders={"depth_category": DEPTH_ORDER},
                         labels={"magnitude": "Magnitudo", "significance": "Significance",
                                 "depth_category": "Kedalaman"})
        fig.update_traces(marker_size=8)
        show(fig, "scatter", 420)

        st.subheader("Rata-rata event per jam dan hari (UTC)")
        days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        heat = (data.pivot_table(index="day_of_week", columns="event_hour", values="event_id",
                                 aggfunc="count", fill_value=0)
                .reindex(index=days, columns=range(24), fill_value=0))
        # Bagi dengan jumlah tanggal per hari: dalam 12 hari, tidak semua hari muncul 2 kali
        dates = pd.date_range(pd.Timestamp(t_from).normalize(),
                              pd.Timestamp(t_to) - pd.Timedelta(microseconds=1), freq="D")
        n_dates = dates.day_name().value_counts().reindex(days)
        heat = heat.div(n_dates, axis=0).dropna().round(1)
        show(px.imshow(heat, aspect="auto", color_continuous_scale=["#cce3fd", "#338ced", "#0e3d7e"],
                       labels=dict(x="Jam (UTC)", y="Hari", color="Rata-rata event")), "heat")

# ---------- Data explorer ----------
with tab_data:
    st.subheader("Data explorer")
    keyword = st.text_input("Cari lokasi, wilayah, atau ID event")
    table = data
    if keyword:
        text = table[["event_id", "place", "region"]].fillna("").agg(" ".join, axis=1)
        table = table[text.str.contains(keyword, case=False, regex=False)]
    st.caption(f"{len(table):,} baris")
    st.dataframe(table.sort_values("event_time_utc", ascending=False),
                 width="stretch", hide_index=True)
    st.download_button("Unduh CSV", table.to_csv(index=False).encode("utf-8"),
                       "earthquake_filtered.csv", "text/csv")

# ---------- Riwayat pipeline ----------
with tab_run:
    st.subheader("Riwayat run")
    st.dataframe(load_table("audit"), width="stretch", hide_index=True)
    st.subheader("Alasan penolakan pada run sukses terakhir")
    st.dataframe(load_table("quarantine"), width="stretch", hide_index=True)
    st.subheader("Summary table")
    st.caption("Isi tabel ini mencakup seluruh data di database dan tidak mengikuti filter.")
    choice = st.selectbox("Pilih tabel", ["summary_magnitude", "summary_depth",
                                         "summary_time", "summary_region"])
    st.dataframe(load_table(choice), width="stretch", hide_index=True)
