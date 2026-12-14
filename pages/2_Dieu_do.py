"""Trang M2 - Tạo lệnh, điều độ, phân công và phát lệnh sản xuất."""
from datetime import date

import plotly.express as px
import streamlit as st

from db.database import query_df
from services import planning as P
from ui import require_role, show_error

st.set_page_config(page_title="Điều độ", layout="wide")
require_role("Kế hoạch viên", "Tổ trưởng ca")
st.title("M2 – Lệnh sản xuất và điều độ")
st.caption("Luồng thực hiện: tạo lệnh → lập lịch → phân công → phát lệnh.")

# -----------------------------------------------------------------------------
# 1. Đơn hàng chờ lập lệnh
# -----------------------------------------------------------------------------
st.subheader("1. Đơn hàng chờ lập lệnh")
new_orders = query_df(
    """SELECT d.ma_dh, k.ten_kh, d.ma_san_pham, d.so_luong,
              d.ngay_dat, d.ngay_giao, d.trang_thai
       FROM don_hang d JOIN khach_hang k ON k.ma_kh = d.ma_kh
       WHERE d.trang_thai = 'mới'
       ORDER BY d.ngay_giao, d.ma_dh"""
)
if new_orders.empty:
    st.info("Không còn đơn hàng mới cần tạo lệnh.")
else:
    st.dataframe(new_orders, width="stretch", hide_index=True)
    selected_orders = st.multiselect(
        "Chọn đơn hàng cần tạo lệnh (bỏ trống = tạo tất cả)",
        options=new_orders["ma_dh"].tolist(),
        default=new_orders["ma_dh"].tolist(),
        key="m2_orders_to_create",
    )
    if st.button("Tạo lệnh sản xuất", type="primary", key="m2_create_orders"):
        targets = selected_orders or new_orders["ma_dh"].tolist()
        created = []
        failed = []
        for ma_dh in targets:
            try:
                created.append(P.create_work_order(ma_dh))
            except Exception as exc:  # hiển thị lỗi theo từng đơn, không dừng cả danh sách
                failed.append(f"{ma_dh}: {exc}")
        if created:
            st.success(f"Đã tạo {len(created)} lệnh: {', '.join(created)}")
        for message in failed:
            st.error(message)
        if created:
            st.rerun()

# -----------------------------------------------------------------------------
# 2. Lập lịch - so sánh FIFO/EDD/SPT và Gantt
# -----------------------------------------------------------------------------
st.divider()
st.subheader("2. Lập lịch điều độ")
col_date, col_rule = st.columns([1, 2])
with col_date:
    start_day = st.date_input(
        "Ngày bắt đầu sản xuất",
        value=date(2026, 11, 10),
        key="m2_start_day",
    )
with col_rule:
    rule = st.radio(
        "Quy tắc điều độ",
        options=list(P.RULES.keys()),
        format_func=lambda item: f"{item} – {P.RULES[item]}",
        horizontal=True,
        key="m2_rule",
    )

pending_count = query_df(
    "SELECT COUNT(*) AS n FROM lenh_san_xuat WHERE trang_thai IN (?, ?)",
    (P.MOI_TAO, P.DA_LAP_LICH),
).iloc[0]["n"]

if int(pending_count) == 0:
    st.info("Chưa có lệnh ở trạng thái 'Mới tạo' hoặc 'Đã lập lịch'. Hãy tạo lệnh ở khối 1.")
else:
    try:
        comparison = P.compare_rules(str(start_day))
        if not comparison.empty:
            st.markdown("**So sánh ba quy tắc điều độ**")
            st.dataframe(comparison, width="stretch", hide_index=True)

        plan, summary = P.schedule_orders(rule, str(start_day))
        if plan.empty:
            st.info("Không có lệnh phù hợp để lập lịch.")
        else:
            st.markdown(f"**Lịch sản xuất theo {rule}**")
            st.caption("Trục dọc là trạm; màu sắc đại diện cho từng lệnh sản xuất.")
            fig = px.timeline(
                plan,
                x_start="bat_dau",
                x_end="ket_thuc",
                y="ma_tram",
                color="ma_lsx",
                hover_data=["thu_tu", "start_min", "end_min"],
                category_orders={
                    "ma_tram": query_df(
                        "SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
                    )["ma_tram"].tolist()
                },
                labels={
                    "ma_tram": "Trạm",
                    "ma_lsx": "Lệnh sản xuất",
                    "bat_dau": "Bắt đầu",
                    "ket_thuc": "Kết thúc",
                },
            )
            fig.update_yaxes(autorange="reversed", title="Trạm")
            fig.update_xaxes(title="Thời điểm")
            st.plotly_chart(fig, width="stretch")

            st.markdown("**Lịch chi tiết theo trạm**")
            st.dataframe(
                plan[["thu_tu", "ma_lsx", "ma_tram", "bat_dau", "ket_thuc"]],
                width="stretch",
                hide_index=True,
            )
            st.markdown("**Kết quả hoàn thành và thời gian trễ theo lệnh**")
            st.dataframe(summary, width="stretch", hide_index=True)

            if st.button("Lưu lịch điều độ", type="primary", key="m2_save_schedule"):
                result = show_error(P.save_schedule, plan)
                if result is not None:
                    st.success("Đã lưu lịch và chuyển các lệnh sang 'Đã lập lịch'.")
                    st.rerun()
    except Exception as exc:
        st.error(f"Không thể lập lịch: {exc}")

# -----------------------------------------------------------------------------
# 3. Nhu cầu vật tư, phân công và phát lệnh
# -----------------------------------------------------------------------------
st.divider()
st.subheader("3. Nhu cầu vật tư, phân công và phát lệnh")
scheduled = query_df(
    """SELECT ma_lsx, ma_san_pham, so_luong_ke_hoach, uu_tien,
              bat_dau_kh, ket_thuc_kh, trang_thai
       FROM lenh_san_xuat WHERE trang_thai = ?
       ORDER BY uu_tien, ma_lsx""",
    (P.DA_LAP_LICH,),
)
if scheduled.empty:
    st.info("Chưa có lệnh 'Đã lập lịch' để phân công và phát lệnh.")
else:
    st.dataframe(scheduled, width="stretch", hide_index=True)
    ma_lsx = st.selectbox(
        "Chọn lệnh cần phân công",
        options=scheduled["ma_lsx"].tolist(),
        key="m2_assign_order",
    )
    try:
        requirements = P.material_requirements(ma_lsx)
        st.markdown("**Nhu cầu và khả năng đáp ứng vật tư**")
        st.dataframe(requirements, width="stretch", hide_index=True)
        if (requirements["thieu"] > 0).any():
            st.warning("Lệnh đang thiếu vật tư; hệ thống sẽ không cho phát lệnh.")
        else:
            st.success("Tồn kho hiện tại đáp ứng đủ nhu cầu vật tư của lệnh.")
    except Exception as exc:
        st.error(f"Không tính được nhu cầu vật tư: {exc}")

    col_shift, col_day = st.columns(2)
    with col_shift:
        shift = st.selectbox("Ca làm việc", ["CA1", "CA2"], key="m2_shift")
    with col_day:
        assign_day = st.date_input(
            "Ngày phân công",
            value=start_day,
            key="m2_assign_day",
        )

    col_auto, col_release = st.columns(2)
    with col_auto:
        if st.button("Tự phân công công nhân", key="m2_auto_assign"):
            result = show_error(P.auto_assign, ma_lsx, shift, str(assign_day))
            if result is not None:
                st.success("Đã tự phân công công nhân có kỹ năng cao nhất tại từng trạm.")
                st.rerun()
    with col_release:
        if st.button("Phát lệnh xuống xưởng", type="primary", key="m2_release"):
            result = show_error(P.release_order, ma_lsx)
            if result is not None:
                st.success(f"Đã phát lệnh {ma_lsx} xuống xưởng.")
                st.rerun()

    assignments = query_df(
        """SELECT p.ma_tram, t.ten_tram, p.ma_nv, n.ho_ten,
                  p.ma_ca, p.ngay, k.muc_thanh_thao
           FROM phan_cong p
           JOIN tram t ON t.ma_tram = p.ma_tram
           JOIN nhan_vien n ON n.ma_nv = p.ma_nv
           JOIN ky_nang k ON k.ma_nv = p.ma_nv AND k.ma_tram = p.ma_tram
           WHERE p.ma_lsx = ?
           ORDER BY t.thu_tu_tren_day_chuyen""",
        (ma_lsx,),
    )
    st.markdown("**Danh sách phân công hiện tại**")
    if assignments.empty:
        st.info("Lệnh chưa được phân công công nhân.")
    else:
        st.dataframe(assignments, width="stretch", hide_index=True)

    with st.expander("Phân công thủ công (tùy chọn)"):
        stations = query_df(
            "SELECT ma_tram, ten_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
        )
        station_choice = st.selectbox(
            "Trạm cần phân công",
            stations["ma_tram"].tolist(),
            format_func=lambda value: f"{value} – {stations.loc[stations.ma_tram == value, 'ten_tram'].iloc[0]}",
            key="m2_manual_station",
        )
        eligible = P.eligible_workers(station_choice, shift)
        if eligible.empty:
            st.warning(f"Không có công nhân thuộc {shift} có kỹ năng tại {station_choice}.")
        else:
            worker_choice = st.selectbox(
                "Công nhân",
                eligible["ma_nv"].tolist(),
                format_func=lambda value: (
                    f"{value} – "
                    f"{eligible.loc[eligible.ma_nv == value, 'ho_ten'].iloc[0]} "
                    f"(thành thạo {int(eligible.loc[eligible.ma_nv == value, 'muc_thanh_thao'].iloc[0])}/3)"
                ),
                key="m2_manual_worker",
            )
            if st.button("Lưu phân công thủ công", key="m2_save_manual"):
                result = show_error(
                    P.assign_worker,
                    ma_lsx,
                    station_choice,
                    worker_choice,
                    shift,
                    str(assign_day),
                )
                if result is not None:
                    st.success("Đã lưu phân công.")
                    st.rerun()
