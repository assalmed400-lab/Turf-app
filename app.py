import datetime
from collections import Counter
from itertools import combinations
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="مصفوفة الثنائيات الذكية - Couplé Placé", page_icon="🎯", layout="centered")
st.title("🎯 كاشف الثنائيات الذكي (Couplé Placé Pro)")
st.caption("دمج التكرار التاريخي لـ 150 يوماً مع القوة السعرية الحية لتحديد الثنائي الذهبي")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"

@st.cache_resource
def load_history_data():
    try:
        df_trot = pd.read_csv("trot_history.csv")
        df_galop = pd.read_csv("galop_history.csv")
        return df_trot, df_galop
    except Exception:
        return pd.DataFrame(), pd.DataFrame()

df_trot_hist, df_galop_hist = load_history_data()

def compute_smart_pairs(df, hippo_name, nb_partants, horse_info):
    if df.empty:
        return [], []

    sub = df[df["is_placed"] == 1].copy()
    sub["num"] = pd.to_numeric(sub["num"], errors="coerce")
    sub = sub.dropna(subset=["num"])
    sub["num"] = sub["num"].astype(int)

    sub["race_id"] = (
        (sub["num"].diff() < 0)
        | (sub["hippo"] != sub["hippo"].shift())
        | (sub["nb_partants"] != sub["nb_partants"].shift())
    ).cumsum()

    hist_scores = {}
    pair_counts = {}
    hippo_counts = {}
    available_nums = set(horse_info.keys())

    for _, group in sub.groupby("race_id"):
        if len(group) < 2 or len(group) > 4:
            continue
        r_hippo = str(group["hippo"].iloc[0]).upper()
        r_nb = int(group["nb_partants"].iloc[0])

        if abs(r_nb - nb_partants) > 3:
            continue

        nums = sorted(list(set(group["num"].tolist())))
        for a, b in combinations(nums, 2):
            if a not in available_nums or b not in available_nums:
                continue

            c1, c2 = horse_info[a]["cote"], horse_info[b]["cote"]
            if c1 > 45.0 or c2 > 45.0:
                continue

            pair = (a, b)
            is_same_hippo = (hippo_name.upper() in r_hippo or r_hippo in hippo_name.upper()) and len(hippo_name) > 2
            weight = 2.5 if is_same_hippo else 1.0

            hist_scores[pair] = hist_scores.get(pair, 0.0) + weight
            pair_counts[pair] = pair_counts.get(pair, 0) + 1
            if is_same_hippo:
                hippo_counts[pair] = hippo_counts.get(pair, 0) + 1

    active_pairs = []
    surprise_pairs = []

    for pair, h_score in hist_scores.items():
        a, b = pair
        c1, c2 = horse_info[a]["cote"], horse_info[b]["cote"]
        is_hot = (c1 <= 20.0 and c2 <= 20.0)

        # معادلة القوة السعرية الهجينة: تكافئ الأسعار المنخفضة والمتوازنة وتمنع طغيان التكرار القديم على السعر الحي
        avg_cote = (c1 + c2) / 2.0
        max_cote = max(c1, c2)
        price_factor = 18.0 / (avg_cote + (max_cote * 0.35))

        # مكافأة النخبة السعرية (كلا الحصانين <= 10.5) التي حققت أعلى نسبة فوز
        elite_bonus = 1.45 if (c1 <= 10.5 and c2 <= 10.5) else (1.15 if (c1 <= 15.0 and c2 <= 15.0) else 0.85)
        smart_score = round(h_score * price_factor * elite_bonus, 2)

        entry = {
            "pair": pair,
            "smart_score": smart_score,
            "hist_score": h_score,
            "total_hits": pair_counts.get(pair, 0),
            "hippo_hits": hippo_counts.get(pair, 0),
            "c1": c1,
            "c2": c2,
            "is_hot": is_hot,
        }

        if is_hot:
            active_pairs.append(entry)
        else:
            surprise_pairs.append(entry)

    active_pairs.sort(key=lambda x: (x["smart_score"], x["hippo_hits"], x["total_hits"]), reverse=True)
    surprise_pairs.sort(key=lambda x: (x["smart_score"], x["total_hits"]), reverse=True)

    return active_pairs, surprise_pairs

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
    selected_r_label = st.selectbox("اختر المضمار:", list(reunion_options.keys()))
    selected_r = reunion_options[selected_r_label]
    r_num = selected_r.get("numOfficiel")
    hippo_name = selected_r.get("hippodrome", {}).get("libelleCourt", "")

    course_options = {f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in selected_r.get("courses", [])}
    selected_c = course_options[st.selectbox("اختر السباق:", list(course_options.keys()))]
    c_num = selected_c.get("numOrdre")
    is_trot = selected_c.get("discipline", "") in ["ATTELE", "MONTE"]

    if st.button("🎯 تحليل السباق واستخراج الثنائي الذهبي", use_container_width=True):
        participants = fetch_json(f"{BASE_DOMAIN}{BASE_PATH}{date_formatted}/R{r_num}/C{c_num}/participants").get("participants", [])
        if not participants:
            st.error("تعذر جلب بيانات المشاركين.")
        else:
            active = [p for p in participants if p.get("statut") != "NON_PARTANT"]
            nb_partants = len(active)
            horse_info = {}
            for p in active:
                n = int(p.get("numPmu"))
                c_val = p.get("dernierRapportDirect", {}).get("rapport", 50.0)
                c_val = c_val if isinstance(c_val, (int, float)) and c_val > 0 else 50.0
                rec_dist = p.get("handicapDistance", 0)
                horse_info[n] = {"nom": p.get("nom", ""), "cote": c_val, "dist": rec_dist}

            hist_df = df_trot_hist if is_trot else df_galop_hist
            active_pairs, surprise_pairs = compute_smart_pairs(hist_df, hippo_name, nb_partants, horse_info)

            st.divider()

            # 1. فحص أهلية السباق للرهان (8 مشاركين فأكثر + وجود ثنائيات نشطة قوية)
            if nb_partants < 8:
                st.error(f"⛔ تجاوز السباق: عدد المشاركين ({nb_partants} خيول) أقل من 8 — رهان Couplé Placé غير متاح فعلياً (مراكز 1 و 2 فقط).")
            elif not active_pairs:
                st.error("⛔ تجاوز السباق: لا توجد ثنائيات نشطة سعرياً (جميع الأسعار مرتفعة جداً والسباق مفتوح للمفاجآت).")
            else:
                top_pick = active_pairs[0]
                a, b = top_pick["pair"]

                # حساب الحصان المحوري (نقطة الارتكاز) من أفضل 5 ثنائيات نشطة
                pivot_counter = Counter()
                for item in active_pairs[:5]:
                    pivot_counter[item["pair"][0]] += 1
                    pivot_counter[item["pair"][1]] += 1
                pivot_num, pivot_freq = pivot_counter.most_common(1)[0]

                # تنبيه خاص لسباقات المسافة الإضافية (+25m) في التروت
                late_favs = [
                    n for n, info in horse_info.items()
                    if nb_partants >= 14 and n >= 14 and info["cote"] <= 6.5 and is_trot
                ]

                # بطاقة القرار النهائي الواضحة
                if top_pick["smart_score"] >= 3.2 or len(active_pairs) == 1:
                    st.success(f"✅ رهان مؤكد (Couplé Placé): **{a} - {b}**")
                else:
                    st.warning(f"⚠️ سباق متقارب (حذر): المرشح الأول **{a} - {b}** (يفضل تقليل الرهان أو التجاوز)")

                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric(
                        label="🏆 الثنائي الذهبي #1",
                        value=f"{a} - {b}",
                        delta=f"أسعار: {top_pick['c1']} / {top_pick['c2']}"
                    )
                with col2:
                    st.metric(
                        label="🎯 الحصان المحوري (الارتكاز)",
                        value=f"رقم {pivot_num}",
                        delta=f"ظهر في {pivot_freq} من أفضل 5 ثنائيات"
                    )
                with col3:
                    st.metric(
                        label="📊 مؤشر القوة الذكي",
                        value=f"{top_pick['smart_score']}",
                        delta=f"تكرار {top_pick['total_hits']} مرة"
                    )

                if late_favs:
                    st.info(f"💡 تنبيه مسافة إضافية (+25m): انتبه للخيول ذات الأرقام الكبيرة والكوطة القوية اليوم: **{', '.join(map(str, late_favs))}**")

            # 2. عرض جدول أفضل 10 ثنائيات (النخبة النشطة أولاً)
            combined_list = (active_pairs + surprise_pairs)[:10]
            if combined_list:
                table_rows = []
                for rank, item in enumerate(combined_list, start=1):
                    pa, pb = item["pair"]
                    status = "🔥 نشط جداً" if item["is_hot"] else "⚡ قيمة ومفاجأة"
                    table_rows.append({
                        "الترتيب": rank,
                        "الثنائي (Couplé Placé)": f"{pa} - {pb}",
                        "مؤشر القوة الذكي": item["smart_score"],
                        "تكرار في 150 يوم": f"{item['total_hits']} مرة",
                        f"في {hippo_name}": f"{item['hippo_hits']} مرة",
                        "أسعار الخيول اليوم": f"{item['c1']} / {item['c2']}",
                        "التصنيف": status,
                    })

                st.subheader(f"📋 جدول ترتيب النخبة لسباق {hippo_name} ({nb_partants} مشارك)")
                st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)
