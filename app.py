import datetime
import re
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="رادار القيمة الهجين - Turf-App", page_icon="🎯", layout="centered")
st.title("🎯 رادار القيمة التلقائي + البيانات الضخمة")
st.caption("معادلات كاشف السباقات الدقيقة + تحليل 150 يوماً من بيانات PMU")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"

def smoothed_rate(df, col, target="is_placed", prior=0.22, weight=10):
    stats = df.groupby(col)[target].agg(["count", "sum"])
    return ((stats["sum"] + (prior * weight)) / (stats["count"] + weight)).to_dict()

@st.cache_resource
def load_big_data_stats():
    try:
        df_trot = pd.read_csv("trot_history.csv")
        df_trot["pair"] = df_trot["jockey"].astype(str) + "_" + df_trot["trainer"].astype(str)
        t_tr, t_jk, t_pr = smoothed_rate(df_trot, "trainer"), smoothed_rate(df_trot, "jockey"), smoothed_rate(df_trot, "pair", weight=6)

        df_galop = pd.read_csv("galop_history.csv")
        df_galop["pair"] = df_galop["jockey"].astype(str) + "_" + df_galop["trainer"].astype(str)
        g_tr, g_jk, g_pr = smoothed_rate(df_galop, "trainer"), smoothed_rate(df_galop, "jockey"), smoothed_rate(df_galop, "pair", weight=6)

        return (t_tr, t_jk, t_pr), (g_tr, g_jk, g_pr)
    except Exception:
        return ({}, {}, {}), ({}, {}, {})

trot_stats, galop_stats = load_big_data_stats()

def calc_sheets_g6(musique, cote_direct, cote_ref):
    # ترجمة دقيقة لمعادلة G6 (نقاط الأداء والفوز وضغط السعر)
    m_str = str(musique) if musique else ""
    wins = len(re.findall(r"(?:^|[^0-9])1(?:[^0-9]|$)", m_str))
    win_bonus = min(4.5, wins * 0.7)
    price_bonus = 1.5 if (cote_direct > 0 and cote_ref > 0 and cote_direct < cote_ref * 0.85) else 0.0
    return round(min(10.0, 4.0 + win_bonus + price_bonus), 2)

def calc_sheets_h6(musique):
    # ترجمة دقيقة لمعادلة H6 (نقاط الفورمة الأخيرة من آخر سباقين)
    m_str = str(musique) if musique else ""
    tokens = re.findall(r"([0-9D])[a-zA-Z()]+", m_str)
    score = 5.0
    if len(tokens) >= 1:
        r1 = tokens[0]
        if r1 == "1":
            score += 3.0
        elif r1 in ["2", "3"]:
            score += 2.0
        elif r1 in ["4", "5"]:
            score += 1.0
        elif r1 in ["0", "D"]:
            score -= 1.5
    if len(tokens) >= 2:
        r2 = tokens[1]
        if r2 in ["1", "2", "3"]:
            score += 1.5
    return round(min(10.0, max(3.0, score)), 2)

def fetch_json(url):
    try:
        res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return res.json() if res.status_code == 200 else {}
    except Exception:
        return {}

selected_date = st.date_input("اختر تاريخ السباق:", datetime.date.today())
date_formatted = selected_date.strftime("%d%m%Y")
reunions = fetch_json(BASE_DOMAIN + BASE_PATH + date_formatted).get("programme", {}).get("reunions", [])

if not reunions:
    st.warning("لم يتم العثور على سباقات لهذا التاريخ.")
else:
    reunion_options = {f"R{r.get('numOfficiel')} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r for r in reunions}
    selected_r = reunion_options[st.selectbox("اختر المضمار:", list(reunion_options.keys()))]
    r_num = selected_r.get("numOfficiel")
    course_options = {f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in selected_r.get("courses", [])}
    selected_c = course_options[st.selectbox("اختر السباق:", list(course_options.keys()))]
    c_num = selected_c.get("numOrdre")
    is_trot = selected_c.get("discipline", "") in ["ATTELE", "MONTE"]

    if st.button("🎯 تشغيل الرادار الهجين واستخراج الرقمين", use_container_width=True):
        participants = fetch_json(f"{BASE_DOMAIN}{BASE_PATH}{date_formatted}/R{r_num}/C{c_num}/participants").get("participants", [])
        if not participants:
            st.error("تعذر جلب بيانات المشاركين.")
        else:
            def_labels = {"DEFERRE_QUATRE": "D4", "DEFERRE_ANTERIEURS": "DA", "DEFERRE_POSTERIEURS": "DP", "PROTEGE_QUATRE": "P4"}
            def_bonus_map = {"D4": 1.5, "DA": 0.8, "DP": 0.8, "P4": 0.4}
            rows = []

            for p in participants:
                if p.get("statut") == "NON_PARTANT":
                    continue
                num = p.get("numPmu")
                nom = p.get("nom", "")
                jockey, trainer = str(p.get("driver", "")), str(p.get("entraineur", ""))
                pair = f"{jockey}_{trainer}"
                musique = p.get("musique", "")

                cote_direct = p.get("dernierRapportDirect", {}).get("rapport", 50.0)
                cote_direct = cote_direct if isinstance(cote_direct, (int, float)) and cote_direct > 0 else 50.0
                cote_ref = p.get("rapportReference", {}).get("rapport", cote_direct)
                cote_ref = cote_ref if isinstance(cote_ref, (int, float)) and cote_ref > 0 else cote_direct

                # 1. حساب نقاط Google Sheets الخاصة بك (G6 و H6)
                perf_pts = calc_sheets_g6(musique, cote_direct, cote_ref)
                form_pts = calc_sheets_h6(musique)

                # 2. حساب الديفيراج
                d_code = def_labels.get(p.get("deferrage", ""), "-")
                d_bonus = def_bonus_map.get(d_code, 0.0)

                # 3. دعم البيانات الضخمة (150 يوماً) لكفاءة الثنائي
                tr_map, jk_map, pr_map = trot_stats if is_trot else galop_stats
                synergy_rate = pr_map.get(pair, 0.22)
                big_data_bonus = round((synergy_rate - 0.22) * 10.0, 2)

                # 4. النقاط الفنية الإجمالية
                tech_score = round(perf_pts + form_pts + d_bonus + big_data_bonus, 2)

                # 5. الاحتمالية وقيمة الرهان (Value)
                market_prob = (1.0 / cote_direct) * 100.0
                value_index = round((tech_score / 20.0) * cote_direct, 2)

                rows.append({
                    "الرقم": num,
                    "الحصان": nom,
                    "السعر": cote_direct,
                    "الأداء (G6)": perf_pts,
                    "الفورمة (H6)": form_pts,
                    "الديفيراج": d_code,
                    "التناغم (150d)": f"{synergy_rate*100:.0f}%",
                    "النقاط الفنية": tech_score,
                    "قيمة (Value)": value_index,
                })

            df = pd.DataFrame(rows).sort_values(by="النقاط الفنية", ascending=False)
            df.insert(0, "الترتيب", range(1, len(df) + 1))

            st.subheader("🏆 أقوى رقمين والقرار")
            if len(df) >= 2:
                top_two = df.head(2)
                num1, num2 = int(top_two.iloc[0]["الرقم"]), int(top_two.iloc[1]["الرقم"])
                sc1, sc2 = top_two.iloc[0]["النقاط الفنية"], top_two.iloc[1]["النقاط الفنية"]
                if sc1 >= 12.5 and sc2 >= 11.5 and len(df) >= 7:
                    st.success(f"✅ **العب (BET)** — الرقمان: **{num1} - {num2}** (قوة فنية عالية)")
                else:
                    st.error(f"⛔ **لا تلعب (DO NOT BET)** — تقارب النقاط أو ضعف الأداء (أقرب رقمين: {num1} - {num2})")

            st.subheader("📊 جدول الترتيب الفني التلقائي")
            st.dataframe(df, use_container_width=True, hide_index=True)
