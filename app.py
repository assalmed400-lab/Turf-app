import datetime
import numpy as np
import pandas as pd
import requests
import streamlit as st
from sklearn.ensemble import RandomForestClassifier

st.set_page_config(page_title="Turf-App AI Pro", page_icon="🧠", layout="centered")

st.title("🧠 عقل المراهن المحترف - Turf-App AI")
st.caption("التوقع بالذكاء الاصطناعي واكتشاف الخلل السعري (Expected Value)")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"

def parse_musique(m):
    if not isinstance(m, str):
        return 0
    digits = [int(c) for c in m if c.isdigit()][:3]
    score = 0
    for d in digits:
        if d == 1:
            score += 3
        elif d == 2:
            score += 2
        elif d == 3:
            score += 1
    return score

@st.cache_resource
def train_ai_models():
    try:
        def_map = {
            "DEFERRE_QUATRE": 3,
            "DEFERRE_ANTERIEURS": 2,
            "DEFERRE_POSTERIEURS": 2,
            "PROTEGE_QUATRE": 1,
        }

        df_trot = pd.read_csv("trot_history.csv")
        df_trot["cote_direct"] = pd.to_numeric(df_trot["cote_direct"], errors="coerce").fillna(50.0)
        df_trot["smart_money_ratio"] = pd.to_numeric(df_trot["smart_money_ratio"], errors="coerce").fillna(1.0)
        df_trot["gains"] = pd.to_numeric(df_trot["gains"], errors="coerce").fillna(0)
        df_trot["nb_partants"] = pd.to_numeric(df_trot["nb_partants"], errors="coerce").fillna(12)
        df_trot["num"] = pd.to_numeric(df_trot["num"], errors="coerce").fillna(10)
        df_trot["form_score"] = df_trot["musique"].apply(parse_musique)
        df_trot["def_code"] = df_trot["deferrage"].map(def_map).fillna(0)
        df_trot["chrono"] = pd.to_numeric(df_trot["chrono"], errors="coerce").fillna(0)

        trot_cols = ["cote_direct", "smart_money_ratio", "gains", "nb_partants", "num", "form_score", "def_code", "chrono"]
        m_trot = RandomForestClassifier(n_estimators=200, max_depth=5, class_weight="balanced", random_state=42)
        m_trot.fit(df_trot[trot_cols], df_trot["is_placed"])

        df_galop = pd.read_csv("galop_history.csv")
        df_galop["cote_direct"] = pd.to_numeric(df_galop["cote_direct"], errors="coerce").fillna(50.0)
        df_galop["smart_money_ratio"] = pd.to_numeric(df_galop["smart_money_ratio"], errors="coerce").fillna(1.0)
        df_galop["gains"] = pd.to_numeric(df_galop["gains"], errors="coerce").fillna(0)
        df_galop["nb_partants"] = pd.to_numeric(df_galop["nb_partants"], errors="coerce").fillna(12)
        df_galop["num"] = pd.to_numeric(df_galop["num"], errors="coerce").fillna(10)
        df_galop["form_score"] = df_galop["musique"].apply(parse_musique)
        df_galop["poids"] = pd.to_numeric(df_galop["poids"], errors="coerce").fillna(550)

        galop_cols = ["cote_direct", "smart_money_ratio", "gains", "nb_partants", "num", "form_score", "poids"]
        m_galop = RandomForestClassifier(n_estimators=200, max_depth=5, class_weight="balanced", random_state=42)
        m_galop.fit(df_galop[galop_cols], df_galop["is_placed"])

        return m_trot, m_galop
    except Exception:
        return None, None

model_trot, model_galop = train_ai_models()

def fetch_reunions(date_str):
    url = BASE_DOMAIN + BASE_PATH + date_str
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json().get("programme", {}).get("reunions", [])
    except Exception:
        return []
    return []

def fetch_participants(date_str, r_num, c_num):
    url = f"{BASE_DOMAIN}{BASE_PATH}{date_str}/R{r_num}/C{c_num}/participants"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json().get("participants", [])
    except Exception:
        return []
    return []

if model_trot is None or model_galop is None:
    st.error("⚠️ تعذر قراءة ملفات البيانات التاريخية.")
    st.stop()

selected_date = st.date_input("اختر تاريخ السباق:", datetime.date.today())
date_formatted = selected_date.strftime("%d%m%Y")

reunions = fetch_reunions(date_formatted)

if not reunions:
    st.warning("لم يتم العثور على سباقات لهذا التاريخ.")
else:
    reunion_options = {
        f"R{r.get('numOfficiel')} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r
        for r in reunions
    }
    selected_r_label = st.selectbox("اختر المضمار:", list(reunion_options.keys()))
    selected_r = reunion_options[selected_r_label]
    r_num = selected_r.get("numOfficiel")

    courses = selected_r.get("courses", [])
    course_options = {
        f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in courses
    }
    selected_c_label = st.selectbox("اختر السباق:", list(course_options.keys()))
    selected_c = course_options[selected_c_label]
    c_num = selected_c.get("numOrdre")
    discipline = selected_c.get("discipline", "")
    nb_partants = selected_c.get("nombreDeclaresPartants", 12)
    is_trot = discipline in ["ATTELE", "MONTE"]

    if st.button("🧠 تحليل السباق بعقل المحترفين", use_container_width=True):
        with st.spinner("الذكاء الاصطناعي يحسب الاحتمالات الحقيقية والقيمة السعرية..."):
            participants = fetch_participants(date_formatted, r_num, c_num)

        if not participants:
            st.error("تعذر جلب بيانات المشاركين.")
        else:
            active_horses = [p for p in participants if p.get("statut") != "NON_PARTANT"]
            def_map = {
                "DEFERRE_QUATRE": 3,
                "DEFERRE_ANTERIEURS": 2,
                "DEFERRE_POSTERIEURS": 2,
                "PROTEGE_QUATRE": 1,
            }

            rows = []
            for p in active_horses:
                num = p.get("numPmu")
                nom = p.get("nom", "")
                musique = p.get("musique", "")
                cote_direct = p.get("dernierRapportDirect", {}).get("rapport", 50.0)
                cote_ref = p.get("rapportReference", {}).get("rapport", cote_direct)

                if not isinstance(cote_direct, (int, float)) or cote_direct <= 0:
                    cote_direct = 50.0
                if not isinstance(cote_ref, (int, float)) or cote_ref <= 0:
                    cote_ref = cote_direct

                smart_money = round(cote_ref / cote_direct, 3)
                gains = p.get("gainsParticipant", {}).get("gainsCarriere", 0)
                form_score = parse_musique(musique)

                if is_trot:
                    def_code = def_map.get(p.get("deferrage", ""), 0)
                    chrono = p.get("reductionKilometrique", 0) or 0
                    X_input = pd.DataFrame([[
                        cote_direct, smart_money, gains, nb_partants, num, form_score, def_code, chrono
                    ]], columns=["cote_direct", "smart_money_ratio", "gains", "nb_partants", "num", "form_score", "def_code", "chrono"])
                    ai_prob = model_trot.predict_proba(X_input)[0][1]
                else:
                    poids = p.get("handicapPoids", 550) or 550
                    X_input = pd.DataFrame([[
                        cote_direct, smart_money, gains, nb_partants, num, form_score, poids
                    ]], columns=["cote_direct", "smart_money_ratio", "gains", "nb_partants", "num", "form_score", "poids"])
                    ai_prob = model_galop.predict_proba(X_input)[0][1]

                # معادلة متوازنة لاحتمال السوق في الدخول (Placé)
                market_place_prob = min(0.75, (1.0 / cote_direct) * 1.6)
                edge = round((ai_prob - market_place_prob) * 100, 1)

                # استبعاد الخيول الفلكية المستحيلة (أكبر من 45) من التقييم العالي
                cote_penalty = -30 if cote_direct > 45 else 0
                pro_score = round((ai_prob * 100) + (edge * 0.8) + ((smart_money - 1.0) * 40) + cote_penalty, 1)

                rows.append({
                    "الرقم": num,
                    "الحصان": nom,
                    "السعر": cote_direct,
                    "المال الذكي": f"{smart_money}x",
                    "احتمال AI": f"{ai_prob*100:.1f}%",
                    "الخلل السعري (Edge)": f"{edge:+.1f}%",
                    "تقييم المحترف": pro_score,
                })

            df = pd.DataFrame(rows).sort_values(by="تقييم المحترف", ascending=False)

            st.subheader("🎯 قرار المراهن المحترف")
            if len(df) >= 2:
                top_two = df.head(2)
                num1 = int(top_two.iloc[0]["الرقم"])
                num2 = int(top_two.iloc[1]["الرقم"])
                score1 = top_two.iloc[0]["تقييم المحترف"]
                edge1 = float(top_two.iloc[0]["الخلل السعري (Edge)"].replace("%", ""))

                if edge1 > 5.0 and score1 >= 45 and len(df) >= 8:
                    st.success(f"✅ **العب (VALUE BET)** — الرقمان: **{num1} - {num2}**")
                else:
                    st.error(f"⛔ **لا تلعب (NO EDGE)** — السوق غير ناضج بعد (أقرب رقمين: {num1} - {num2})")

            st.subheader("📊 لوحة تحليل القيمة والاحتمالات")
            st.dataframe(df, use_container_width=True, hide_index=True)

