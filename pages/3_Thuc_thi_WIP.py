"""Trang M3 - WIP/truy xuất và M4 - thực thi công đoạn."""
from datetime import datetime

import streamlit as st

from db.database import fetch_one, query_df
from services import execution as X
from services import planning as P
from simulator import station_sim as S
from ui import require_role

st.set_page_config(page_title="Thực thi, WIP", layout="wide")
require_role("Tổ trưởng ca", "Công nhân vận hành")
st.title("M3 – Theo dõi WIP, truy xuất | M4 – Thực thi công đoạn")
st.caption("Ghi nhận sự kiện tại từng trạm; dữ liệu được lưu vào SQLite để theo dõi và truy xuất.")

# -----------------------------------------------------------------------------
# 1. Bộ mô phỏng trạm (công cụ thực hành tích hợp)
# -----------------------------------------------------------------------------
st.subheader("1. Chạy mô phỏng các lệnh đã phát")
col_time, col_seed = st.columns([2, 1])
with col_time:
    simulation_start = st.text_input(
        "Thời điểm bắt đầu (YYYY-MM-DD HH:MM:SS)",
        value="2026-11-10 06:00:00",
        key="m34_sim_start",
    )
with col_seed:
    seed = st.number_input("Hạt giống (seed)", min_value=0, value=1, step=1, key="m34_seed")

if st.button("Chạy mô phỏng các lệnh đã phát", type="primary", key="m34_run_sim"):
    try:
        datetime.strptime(simulation_start, "%Y-%m-%d %H:%M:%S")
        events = S.simulate_released(simulation_start, seed=int(seed))
        if not events:
            st.info("Không có lệnh ở trạng thái 'Đã phát lệnh' để mô phỏng.")
        else:
            st.session_state["m34_last_sim_events"] = events
            st.success(f"Đã mô phỏng {len(events)} lệnh.")
            st.rerun()
    except ValueError as exc:
        st.error(f"Dữ liệu mô phỏng không hợp lệ: {exc}")
    except NotImplementedError as exc:
        st.error(
            "Bộ mô phỏng cần hoàn thành thêm module M5 (services/quality.py, "
            "hàm record_inspection) vì mô phỏng tự ghi phiếu QC khi phát sinh lỗi. "
            f"Chi tiết: {exc}"
        )
    except Exception as exc:
        st.error(f"Mô phỏng thất bại: {exc}")

last_events = st.session_state.get("m34_last_sim_events")
if last_events:
    with st.expander("Xem sự kiện mô phỏng gần nhất", expanded=False):
        for order_code, events in last_events.items():
            st.markdown(f"**{order_code}**")
            st.write(events)

# -----------------------------------------------------------------------------
# 2. Bảng WIP
# -----------------------------------------------------------------------------
st.divider()
st.subheader("2. Bảng theo dõi WIP – bán thành phẩm đang sản xuất")
wip = X.wip_status()
if wip.empty:
    st.info("Hiện không có lệnh đang chờ sản xuất, đang sản xuất hoặc tạm dừng.")
else:
    st.dataframe(wip, width="stretch", hide_index=True)

# -----------------------------------------------------------------------------
# 3. Thực thi thủ công tại trạm
# -----------------------------------------------------------------------------
st.divider()
st.subheader("3. Bắt đầu và kết thúc công đoạn")
active_orders = query_df(
    """SELECT ma_lsx, ma_san_pham, so_luong_ke_hoach, trang_thai
       FROM lenh_san_xuat
       WHERE trang_thai IN (?, ?)
       ORDER BY COALESCE(uu_tien, 999), ma_lsx""",
    (P.DA_PHAT_LENH, P.DANG_SX),
)
if active_orders.empty:
    st.info("Không có lệnh đã phát hoặc đang sản xuất để thực hiện thủ công.")
else:
    selected_order = st.selectbox(
        "Chọn lệnh sản xuất",
        active_orders["ma_lsx"].tolist(),
        format_func=lambda code: (
            f"{code} – "
            f"{active_orders.loc[active_orders.ma_lsx == code, 'ma_san_pham'].iloc[0]} – "
            f"{active_orders.loc[active_orders.ma_lsx == code, 'trang_thai'].iloc[0]}"
        ),
        key="m34_selected_order",
    )
    order_row = active_orders[active_orders["ma_lsx"] == selected_order].iloc[0]
    current_station = X.next_station(selected_order)
    if current_station is None:
        st.success("Lệnh đã đi qua toàn bộ công đoạn.")
    else:
        qty_in = X.input_quantity(selected_order, current_station)
        st.write(f"**Trạm kế tiếp:** {current_station}")
        st.write(f"**Số lượng đầu vào dự kiến:** {qty_in} sản phẩm")

        open_log = fetch_one(
            """SELECT id, ma_tram, ma_nv, thoi_diem_bat_dau
               FROM nhat_ky_cong_doan
               WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NULL
               ORDER BY id DESC LIMIT 1""",
            (selected_order,),
        )
        if open_log is None:
            st.markdown("**Bắt đầu công đoạn**")
            start_ts = st.text_input(
                "Thời điểm bắt đầu (YYYY-MM-DD HH:MM:SS)",
                value=datetime.now().replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S"),
                key=f"m34_start_ts_{selected_order}",
            )
            assigned = fetch_one(
                "SELECT ma_nv FROM phan_cong WHERE ma_lsx = ? AND ma_tram = ?",
                (selected_order, current_station),
            )
            if assigned:
                st.caption(f"Công nhân được phân công: {assigned['ma_nv']}")
            if st.button("Bắt đầu công đoạn", type="primary", key=f"m34_start_{selected_order}"):
                try:
                    datetime.strptime(start_ts, "%Y-%m-%d %H:%M:%S")
                    log_id = X.start_operation(selected_order, current_station, start_ts)
                    st.success(f"Đã bắt đầu công đoạn. Mã nhật ký: {log_id}")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        else:
            st.success(
                f"Đang thực hiện {open_log['ma_tram']} – nhật ký #{open_log['id']} "
                f"(bắt đầu {open_log['thoi_diem_bat_dau']})."
            )
            st.markdown("**Kết thúc công đoạn và báo cáo sản lượng**")
            with st.form(key=f"m34_finish_form_{open_log['id']}"):
                end_ts = st.text_input(
                    "Thời điểm kết thúc (YYYY-MM-DD HH:MM:SS)",
                    value=datetime.now().replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S"),
                )
                col_good, col_bad = st.columns(2)
                with col_good:
                    good_qty = st.number_input(
                        "Số lượng đạt",
                        min_value=0,
                        max_value=int(qty_in),
                        value=int(qty_in),
                        step=1,
                    )
                with col_bad:
                    bad_qty = st.number_input(
                        "Số lượng lỗi",
                        min_value=0,
                        max_value=int(qty_in),
                        value=0,
                        step=1,
                    )
                submitted = st.form_submit_button("Ghi nhận kết thúc công đoạn")
            if submitted:
                try:
                    datetime.strptime(end_ts, "%Y-%m-%d %H:%M:%S")
                    X.finish_operation(open_log["id"], int(good_qty), int(bad_qty), end_ts)
                    st.success("Đã ghi nhận kết quả công đoạn.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

# -----------------------------------------------------------------------------
# 4. Truy xuất nguồn gốc xuôi và ngược
# -----------------------------------------------------------------------------
st.divider()
st.subheader("4. Truy xuất nguồn gốc")
tab_order, tab_lot = st.tabs(["Truy xuất theo lệnh", "Truy xuất theo lô vật tư"])
with tab_order:
    order_codes = query_df("SELECT ma_lsx FROM lenh_san_xuat ORDER BY ma_lsx DESC")
    if order_codes.empty:
        st.info("Chưa có lệnh sản xuất.")
    else:
        trace_order_code = st.selectbox(
            "Chọn mã lệnh cần truy xuất",
            order_codes["ma_lsx"].tolist(),
            key="m34_trace_order_code",
        )
        if st.button("Tra cứu hồ sơ lệnh", key="m34_trace_order_btn"):
            try:
                st.session_state["m34_trace_order_result"] = X.trace_order(trace_order_code)
            except Exception as exc:
                st.error(f"Không truy xuất được lệnh: {exc}")
        order_trace = st.session_state.get("m34_trace_order_result")
        if order_trace:
            labels = {
                "cong_doan": "Nhật ký công đoạn",
                "vat_tu": "Vật tư đã xuất",
                "kiem_tra": "Kiểm tra chất lượng",
                "dung_may": "Lịch sử dừng máy",
                "trang_thai": "Lịch sử trạng thái",
            }
            for key, label in labels.items():
                st.markdown(f"**{label}**")
                st.dataframe(order_trace[key], width="stretch", hide_index=True)

with tab_lot:
    lots = query_df("SELECT ma_lo, ma_vat_tu, ngay_nhap, so_luong_con FROM lo_vat_tu ORDER BY ngay_nhap, ma_lo")
    if lots.empty:
        st.info("Chưa có lô vật tư.")
    else:
        lot_choice = st.selectbox(
            "Chọn lô vật tư",
            lots["ma_lo"].tolist(),
            format_func=lambda code: (
                f"{code} – {lots.loc[lots.ma_lo == code, 'ma_vat_tu'].iloc[0]} "
                f"(nhập {lots.loc[lots.ma_lo == code, 'ngay_nhap'].iloc[0]})"
            ),
            key="m34_trace_lot_code",
        )
        if st.button("Tra cứu lô vật tư", key="m34_trace_lot_btn"):
            try:
                st.session_state["m34_trace_lot_result"] = X.trace_lot(lot_choice)
            except Exception as exc:
                st.error(f"Không truy xuất được lô: {exc}")
        lot_trace = st.session_state.get("m34_trace_lot_result")
        if lot_trace is not None:
            st.dataframe(lot_trace, width="stretch", hide_index=True)
            if lot_trace.empty:
                st.info("Lô này chưa được xuất cho lệnh sản xuất nào.")
