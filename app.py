import datetime
from collections import Counter
from itertools import combinations
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="كاشف الثنائيات المحسوبة - Couplé Placé Pro", page_icon="🎯", layout="centered")
st.title("🎯 كاشف الثنائيات المحسوبة (Couplé Placé Pro)")
st.caption("التوازن الذكي بين التكرار التاريخي والقيمة السعرية المربحة (سقف 18.0)")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"

@st.cache_resource
def load_history_data():
    try:
        return pd.read_csv("trot_history.csv"), pd.read_csv("galop_history.csv")
    except Exception:
        return pd.DataFrame(), pd.DataFrame()

df_trot_hist, df_galop_hist = load_history_data()

def compute_calculated_pairs(df, hippo_name, nb_partants, horse_info):
    if df.empty:
        return [], []
    sub = df[df["is_placed"] == 1].copy()
    sub["num"] = pd.to_numeric(sub["num"], errors="coerce")
    sub = sub.dropna(subset=["num"])
    sub["num"] = sub["num"].astype(int)
    sub["race_id"] = ((sub["num"].diff() < 0) | (sub["hippo"] != sub["hippo"].shift()) | (sub["nb_partants"] != sub["nb_partants"].shift())).cumsum()

    hist_scores, pair_counts, hippo_counts = {}, {}, {}
    available_nums = set(horse_info.keys())

    for _, group in sub.groupby("race_id"):
        if len(group) < 2 or len(group) > 4:
            continue
        r_hippo = str(group["hippo"].iloc[0]).upper()
        if abs(int(group["nb_partants"].iloc[0]) - nb_partants) > 3:
            continue
        nums = sorted(list(set(group["num"].tolist())))
        for a, b in combinations(nums, 2):
            if a not in available_nums or b not in available_nums:
                continue
            c1, c2 = horse_info[a]["cote"], horse_info[b]["cote"]
            if c1 > 40.0 or c2 > 40.0:
                continue
            pair = (a, b)
            is_same_hippo = (hippo_name.upper() in r_hippo or r_hippo in hippo_name.upper()) and len(hippo_name) > 2
            hist_scores[pair] = hist_scores.get(pair, 0.0) + (2.5 if is_same_hippo else 1.0)
            pair_counts[pair] = pair_counts.get(pair, 0) + 1
            if is_same_hippo:
                hippo_counts[pair] = hippo_counts.get(pair, 0) + 1

    calculated_pairs, longshot_pairs = [], []
    for pair, h_score in hist_scores.items():
        a, b = pair
        c1, c2 = horse_info[a]["cote"], horse_info[b]["cote"]
        low_c, high_c = min(c1, c2), max(c1, c2)
        is_calc = high_c <= 18.0
        history_power = h_score ** 1.30

        if low_c <= 5.5 and high_c <= 5.5:
            val_mult, tag = 0.82, "📉 مفضل مدعوم"
        elif (4.0 <= low_c <= 10.5 and 7.5 <= high_c <= 18.0) or (6.5 <= low_c <= 16.0 and 6.5 <= high_c <= 16.0):
            val_mult, tag = 1.45, "💎 محسوب مثالي"
        elif high_c <= 18.0:
            val_mult, tag = 1.15, "🔥 نشط متوازن"
        else:
            val_mult, tag = 0.65, "⚡ مفاجأة بعيدة"

        smart_score = round(history_power * (15.0 / (((c1 + c2) / 2.0) + 3.5)) * val_mult, 2)
        entry = {"pair": pair, "smart_score": smart_score, "total_hits": pair_counts.get(pair, 0), "hippo_hits": hippo_counts.get(pair, 0), "c1": c1, "c2": c2, "tag": tag}
        (calculated_pairs if is_calc else longshot_pairs).append(entry)

    calculated_pairs.sort(key=lambda x: (x["smart_score"], x["hippo_hits"], x["total_hits"]), reverse=True)
    longshot_pairs.sort(key=lambda x: (x["smart_score"], x["total_hits"]), reverse=True)
    return calculated_pairs, longshot_pairs

def fetch_json(url):
    try:
        res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return res.json() if res.status_code == 200 else {}
    except Exception:
        return {}

if df_trot_hist.empty and df_galop_hist.empty:
    st.error("⚠️ لم يتم العثور على ملفات البيانات التاريخية.")
    st.stop()

selected_date = st.date_input("اختر تاريخ السباق:", datetime.date.today())
date_formatted = selected_date.strftime("%d%m%Y")
reunions = fetch_json(BASE_DOMAIN + BASE_PATH + date_formatted).get("programme", {}).get("reunions", [])

if not reunions:
    st.warning("لم يتم العثور على سباقات لهذا التاريخ.")
else:
    reunion_options = {f"R{r.get('numOfficiel')} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r for r in reunions}
    selected_r = reunion_options[st.selectbox("اختر المضمار:", list(reunion_options.keys()))]
    r_num = selected_r.get("numOfficiel")
    hippo_name = selected_r.get("hippodrome", {}).get("libelleCourt", "")

    course_options = {f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in selected_r.get("courses", [])}
    selected_c = course_options[st.selectbox("اختر السباق:", list(course_options.keys()))]
    c_num = selected_c.get("numOrdre")
    is_trot = selected_c.get("discipline", "") in ["ATTELE", "MONTE"]

    if st.button("🎯 تحليل السباق واستخراج الثنائي المحسوب", use_container_width=True):
        participants = fetch_json(f"{BASE_DOMAIN}{BASE_PATH}{date_formatted}/R{r_num}/C{c_num}/participants").get("participants", [])
        if not participants:
            st.error("تعذر جلب بيانات المشاركين.")
        else:
            active = [p for p in participants if p.get("statut") != "NON_PARTANT"]
            nb_partants = len(active)
            horse_info = {int(p.get("numPmu")): {"cote": p.get("dernierRapportDirect", {}).get("rapport", 50.0) if isinstance(p.get("dernierRapportDirect", {}).get("rapport"), (int, float)) and p.get("dernierRapportDirect", {}).get("rapport", 0) > 0 else 50.0} for p in active}

            calculated_pairs, longshot_pairs = compute_calculated_pairs(df_trot_hist if is_trot else df_galop_hist, hippo_name, nb_partants, horse_info)
            st.divider()

            if nb_partants < 8:
                st.error(f"⛔ تجاوز السباق: عدد المشاركين ({nb_partants} خيول) أقل من 8 — رهان Couplé Placé غير متاح فعلياً.")
            elif not calculated_pairs:
                st.error("⛔ تجاوز السباق: لا توجد ثنائيات محسوبة ضمن سقف 18.0 بتكرار تاريخي كافٍ.")
            else:
                top_pick = calculated_pairs[0]
                a, b = top_pick["pair"]
                second_txt = f" | البديل #2: **{calculated_pairs[1]['pair'][0]} - {calculated_pairs[1]['pair'][1]}**" if len(calculated_pairs) > 1 else ""
                pivot_counter = Counter(num for item in calculated_pairs[:5] for num in item["pair"])
                pivot_num, pivot_freq = pivot_counter.most_common(1)[0]
                late_favs = [n for n, info in horse_info.items() if nb_partants >= 14 and n >= 14 and info["cote"] <= 8.0 and is_trot]

                if not is_trot:
                    st.warning(f"⚠️ سباق عدو (Galop - ثقة منخفضة): الثنائي المحسوب **{a} - {b}**{second_txt}")
                elif top_pick["smart_score"] >= 2.8 or len(calculated_pairs) == 1:
                    st.success(f"✅ رهان محسوب مؤكد (Couplé Placé): **{a} - {b}**{second_txt}")
                else:
                    st.warning(f"⚠️ سباق متقارب (حذر): المرشح المحسوب **{a} - {b}**{second_txt}")

                col1, col2, col3 = st.columns(3)
                col1.metric("💎 الثنائي المحسوب #1", f"{a} - {b}", f"أسعار: {top_pick['c1']} / {top_pick['c2']}")
                col2.metric("🎯 الحصان المحوري", f"رقم {pivot_num}", f"ظهر في {pivot_freq} من أفضل 5")
                col3.metric("📊 مؤشر القيمة", f"{top_pick['smart_score']}", f"تكرار {top_pick['total_hits']} مرة")

                if late_favs:
                    st.markdown(f'<div dir="rtl" style="background-color:#e8f4fd;color:#0c5460;padding:12px;border-radius:8px;border-right:5px solid #17a2b8;margin-top:10px;">💡 <b>تنبيه مسافة إضافية (+25m):</b> انتبه للخيول ذات الأرقام الكبيرة والكوطة القوية اليوم: <b>{" - ".join(map(str, late_favs))}</b></div>', unsafe_allow_html=True)

            combined_list = (calculated_pairs + longshot_pairs)[:10]
            if combined_list:
                table_rows = [{"الترتيب": i, "الثنائي": f"{x['pair'][0]} - {x['pair'][1]}", "مؤشر القيمة": x["smart_score"], "تكرار 150 يوم": f"{x['total_hits']} مرة", f"في {hippo_name}": f"{x['hippo_hits']} مرة", "الأسعار": f"{x['c1']} / {x['c2']}", "التصنيف": x["tag"]} for i, x in enumerate(combined_list, 1)]
                st.subheader(f"📋 جدول الثنائيات المحسوبة لسباق {hippo_name} ({nb_partants} مشارك)")
                st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

