import datetime
from itertools import combinations
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="مصفوفة الثنائيات - Couplé Placé", page_icon="🔢", layout="centered")
st.title("🔢 كاشف الثنائيات من قاعدة البيانات الضخمة")
st.caption("استخراج جميع الثنائيات الممكنة والمتكررة على البوديوم في 150 يوماً")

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

def find_all_database_pairs(df, hippo_name, nb_partants, horse_info):
    if df.empty:
        return []

    sub = df[df["is_placed"] == 1].copy()
    sub["num"] = pd.to_numeric(sub["num"], errors="coerce")
    sub = sub.dropna(subset=["num"])
    sub["num"] = sub["num"].astype(int)

    # فصل السباقات بدقة عبر تغير المضمار أو عدد المشاركين أو تسلسل الأرقام
    sub["race_id"] = (
        (sub["num"].diff() < 0)
        | (sub["hippo"] != sub["hippo"].shift())
        | (sub["nb_partants"] != sub["nb_partants"].shift())
    ).cumsum()

    pair_scores = {}
    pair_counts = {}
    hippo_counts = {}
    available_nums = set(horse_info.keys())

    for _, group in sub.groupby("race_id"):
        if len(group) < 2 or len(group) > 4:
            continue
        r_hippo = str(group["hippo"].iloc[0]).upper()
        r_nb = int(group["nb_partants"].iloc[0])

        # مقارنة مع السباقات التي لها نفس عدد المشاركين (بهامش ±3 خيول)
        if abs(r_nb - nb_partants) > 3:
            continue

        nums = sorted(list(set(group["num"].tolist())))
        for a, b in combinations(nums, 2):
            if a not in available_nums or b not in available_nums:
                continue

            # استبعاد الخيول الميتة تماماً في السوق اليوم (سعر > 45)
            if horse_info[a]["cote"] > 45.0 or horse_info[b]["cote"] > 45.0:
                continue

            pair = (a, b)
            is_same_hippo = (hippo_name.upper() in r_hippo or r_hippo in hippo_name.upper()) and len(hippo_name) > 2
            weight = 2.5 if is_same_hippo else 1.0

            pair_scores[pair] = pair_scores.get(pair, 0.0) + weight
            pair_counts[pair] = pair_counts.get(pair, 0) + 1
            if is_same_hippo:
                hippo_counts[pair] = hippo_counts.get(pair, 0) + 1

    results = []
    for pair, score in pair_scores.items():
        results.append({
            "pair": pair,
            "score": score,
            "total_hits": pair_counts.get(pair, 0),
            "hippo_hits": hippo_counts.get(pair, 0),
        })

    return sorted(results, key=lambda x: (x["score"], x["total_hits"]), reverse=True)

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

    if st.button("🔢 استخراج الثنائيات الممكنة من قاعدة البيانات", use_container_width=True):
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
                horse_info[n] = {"nom": p.get("nom", ""), "cote": c_val}

            hist_df = df_trot_hist if is_trot else df_galop_hist
            top_pairs = find_all_database_pairs(hist_df, hippo_name, nb_partants, horse_info)

            if not top_pairs:
                st.warning("لا توجد ثنائيات مطابقة في قاعدة البيانات لهذا العدد من المشاركين.")
            else:
                st.subheader(f"🏆 أقوى الثنائيات المستخرجة لسباق {hippo_name} ({nb_partants} مشارك)")

                best_3 = top_pairs[:3]
                cols = st.columns(3)
                for idx, item in enumerate(best_3):
                    a, b = item["pair"]
                    with cols[idx]:
                        st.metric(
                            label=f"الثنائي #{idx+1}",
                            value=f"{a} - {b}",
                            delta=f"تكرر {item['total_hits']} مرة"
                        )

                table_rows = []
                for rank, item in enumerate(top_pairs[:10], start=1):
                    a, b = item["pair"]
                    c1, c2 = horse_info[a]["cote"], horse_info[b]["cote"]
                    status = "🔥 نشط جداً" if (c1 <= 20 and c2 <= 20) else "⚡ قيمة ومفاجأة"

                    table_rows.append({
                        "الترتيب": rank,
                        "الثنائي (Couplé Placé)": f"{a} - {b}",
                        "تكرار في 150 يوم": f"{item['total_hits']} مرة",
                        f"في {hippo_name}": f"{item['hippo_hits']} مرة",
                        "أسعار الخيول اليوم": f"{c1} / {c2}",
                        "التصنيف": status,
                    })

                st.subheader("📊 جدول أقوى 10 ثنائيات ممكنة من قاعدة البيانات")
                st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

