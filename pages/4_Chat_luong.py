"""Trang M5 - Ghi nhận và phân tích chất lượng."""
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from db.database import query_df
from services import quality as Q
from ui import require_role, show_error

st.set_page_config(page_title="Chất lượng", layout="wide")
require_role("Nhân viên QC")
st.title("M5 – Quản lý chất lượng")
st.caption(
    "Ghi nhận kết quả kiểm tra tại từng trạm, phân tích Pareto lỗi và cảnh báo "
    "các công đoạn có tỷ lệ lỗi vượt ngưỡng."
)

# -----------------------------------------------------------------------------
# 1. Form ghi nhận kết quả kiểm tra
# -----------------------------------------------------------------------------
st.subheader("1. Ghi nhận kết quả kiểm tra")
orders = query_df(
    """SELECT ma_lsx, ma_san_pham, trang_thai
       FROM lenh_san_xuat
       ORDER BY ngay_tao DESC, ma_lsx DESC"""
)
stations = query_df(
    "SELECT ma_tram, ten_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
)

if orders.empty:
    st.info("Chưa có lệnh sản xuất. Hãy tạo lệnh ở trang Điều độ trước.")
elif stations.empty:
    st.warning("Chưa có dữ liệu trạm trong cơ sở dữ liệu.")
else:
    c_order, c_station = st.columns(2)
    with c_order:
        selected_order = st.selectbox(
            "Lệnh sản xuất",
            options=orders["ma_lsx"].tolist(),
            format_func=lambda code: (
                f"{code} – "
                f"{orders.loc[orders.ma_lsx == code, 'ma_san_pham'].iloc[0]} – "
                f"{orders.loc[orders.ma_lsx == code, 'trang_thai'].iloc[0]}"
            ),
            key="m5_order",
        )
    with c_station:
        selected_station = st.selectbox(
            "Trạm kiểm tra",
            options=stations["ma_tram"].tolist(),
            format_func=lambda code: (
                f"{code} – "
                f"{stations.loc[stations.ma_tram == code, 'ten_tram'].iloc[0]}"
            ),
            key="m5_station",
        )

    defect_codes = query_df(
        """SELECT ma_loi, ten_loi, muc_do, huong_xu_ly
           FROM ma_loi
           WHERE ma_tram_phat_sinh = ?
           ORDER BY ma_loi""",
        (selected_station,),
    )

    with st.form("m5_inspection_form", clear_on_submit=False):
        c_sample, c_good, c_bad = st.columns(3)
        with c_sample:
            sample_qty = st.number_input(
                "Số mẫu kiểm tra",
                min_value=1,
                value=10,
                step=1,
                key="m5_sample_qty",
            )
        with c_good:
            good_qty = st.number_input(
                "Số lượng đạt",
                min_value=0,
                value=10,
                step=1,
                key="m5_good_qty",
            )
        with c_bad:
            bad_qty = st.number_input(
                "Số lượng lỗi",
                min_value=0,
                value=0,
                step=1,
                key="m5_bad_qty",
            )

        defect_options = [None] + defect_codes["ma_loi"].tolist()
        selected_defect = st.selectbox(
            "Mã lỗi (bắt buộc nếu có sản phẩm lỗi)",
            options=defect_options,
            format_func=lambda code: (
                "Không có mã lỗi" if code is None else
                f"{code} – "
                f"{defect_codes.loc[defect_codes.ma_loi == code, 'ten_loi'].iloc[0]}"
            ),
            key="m5_defect_code",
        )
        qc_workers = query_df(
            "SELECT ma_nv, ho_ten FROM nhan_vien WHERE vai_tro = 'QC' ORDER BY ma_nv"
        )
        worker_options = [None] + qc_workers["ma_nv"].tolist()
        qc_worker = st.selectbox(
            "Nhân viên QC",
            options=worker_options,
            format_func=lambda code: (
                "Không chọn" if code is None else
                f"{code} – {qc_workers.loc[qc_workers.ma_nv == code, 'ho_ten'].iloc[0]}"
            ),
            key="m5_qc_worker",
        )
        submitted = st.form_submit_button("Lưu phiếu kiểm tra", type="primary")

    if submitted:
        result = show_error(
            Q.record_inspection,
            selected_order,
            selected_station,
            int(sample_qty),
            int(good_qty),
            selected_defect,
            int(bad_qty),
            qc_worker,
        )
        if result is not None:
            st.success("Đã lưu phiếu kiểm tra chất lượng.")
            st.rerun()

    if defect_codes.empty:
        st.caption("Trạm này chưa có mã lỗi được khai báo trong dữ liệu nền.")

# -----------------------------------------------------------------------------
# 2. Biểu đồ Pareto lỗi
# -----------------------------------------------------------------------------
st.divider()
st.subheader("2. Phân tích Pareto lỗi")
pareto = Q.pareto_defects()
if pareto.empty:
    st.info("Chưa có phiếu QC phát sinh lỗi để lập biểu đồ Pareto.")
else:
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=pareto["ma_loi"],
            y=pareto["so_luong"],
            name="Số lượng lỗi",
            customdata=pareto[["ten_loi"]],
            hovertemplate="Mã lỗi: %{x}<br>Tên lỗi: %{customdata[0]}<br>Số lỗi: %{y}<extra></extra>",
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=pareto["ma_loi"],
            y=pareto["ty_le_tich_luy"] * 100,
            name="Tỷ lệ tích lũy",
            mode="lines+markers+text",
            text=[f"{v:.1f}%" for v in pareto["ty_le_tich_luy"] * 100],
            textposition="top center",
            hovertemplate="Mã lỗi: %{x}<br>Tích lũy: %{y:.1f}%<extra></extra>",
        ),
        secondary_y=True,
    )
    fig.add_hline(
        y=80,
        line_dash="dash",
        annotation_text="Ngưỡng 80%",
        annotation_position="bottom right",
        secondary_y=True,
    )
    fig.update_layout(
        title="Pareto số lượng lỗi theo mã lỗi",
        xaxis_title="Mã lỗi",
        legend_title="Chỉ tiêu",
        hovermode="x unified",
    )
    fig.update_yaxes(title_text="Số lượng lỗi (sản phẩm)", secondary_y=False)
    fig.update_yaxes(title_text="Tỷ lệ tích lũy (%)", range=[0, 110], secondary_y=True)
    st.plotly_chart(fig, width="stretch")
    st.dataframe(pareto, width="stretch", hide_index=True)

# -----------------------------------------------------------------------------
# 3. Tỷ lệ lỗi theo trạm và cảnh báo
# -----------------------------------------------------------------------------
st.divider()
st.subheader("3. Tỷ lệ lỗi theo trạm")
station_quality = Q.defect_rate_by_station()
if station_quality.empty:
    st.info("Chưa có nhật ký công đoạn đã kết thúc để tính tỷ lệ lỗi.")
else:
    display_quality = station_quality.copy()
    display_quality["ty_le_loi_pct"] = (display_quality["ty_le_loi"] * 100).round(2)
    display_quality = display_quality.rename(
        columns={
            "ma_tram": "Mã trạm",
            "dat": "Số lượng đạt",
            "loi": "Số lượng lỗi",
            "ty_le_loi": "Tỷ lệ lỗi (dạng số)",
            "ty_le_loi_pct": "Tỷ lệ lỗi (%)",
        }
    )
    st.dataframe(display_quality, width="stretch", hide_index=True)

st.markdown("**Cảnh báo chất lượng**")
threshold_pct = st.slider(
    "Ngưỡng tỷ lệ lỗi (%)",
    min_value=0.0,
    max_value=20.0,
    value=5.0,
    step=0.5,
    key="m5_alert_threshold",
)
alerts = Q.quality_alerts(threshold_pct / 100)
if alerts.empty:
    st.success(f"Không có trạm nào vượt ngưỡng {threshold_pct:.1f}%.")
else:
    st.error(f"Có {len(alerts)} trạm vượt ngưỡng tỷ lệ lỗi {threshold_pct:.1f}%.")
    alert_display = alerts.copy()
    alert_display["ty_le_loi_pct"] = (alert_display["ty_le_loi"] * 100).round(2)
    alert_display = alert_display.rename(
        columns={
            "ma_tram": "Mã trạm",
            "dat": "Số lượng đạt",
            "loi": "Số lượng lỗi",
            "ty_le_loi": "Tỷ lệ lỗi (dạng số)",
            "ty_le_loi_pct": "Tỷ lệ lỗi (%)",
        }
    )
    st.dataframe(alert_display, width="stretch", hide_index=True)

# -----------------------------------------------------------------------------
# 4. Lịch sử phiếu kiểm tra
# -----------------------------------------------------------------------------
with st.expander("Xem lịch sử phiếu kiểm tra"):
    inspection_history = query_df(
        """SELECT q.id, q.ma_lsx, q.ma_tram, t.ten_tram, q.thoi_diem,
                  q.so_mau, q.so_dat, q.ma_loi, m.ten_loi,
                  q.so_luong_loi, q.ket_luan, q.ma_nv_qc
           FROM kiem_tra_chat_luong q
           JOIN tram t ON t.ma_tram = q.ma_tram
           LEFT JOIN ma_loi m ON m.ma_loi = q.ma_loi
           ORDER BY q.thoi_diem DESC, q.id DESC"""
    )
    if inspection_history.empty:
        st.info("Chưa có phiếu kiểm tra nào.")
    else:
        st.dataframe(inspection_history, width="stretch", hide_index=True)
