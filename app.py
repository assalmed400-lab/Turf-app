import datetime
import pandas as pd
import requests
import streamlit as st
from sklearn.ensemble import GradientBoostingClassifier

st.set_page_config(page_title="Turf-App AI Pro", page_icon="🧠", layout="centered")
st.title("🧠 عقل المراهن المحترف - Turf-App AI")
st.caption("نموذج التدرج المعزز (Gradient Boosting) المعاير للقيمة الحقيقية")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"

def parse_musique(m):
    if not isinstance(m, str):
        return 0
    digits = [int(c) for c in m if c.isdigit()][:3]
    return sum(3 if d == 1 else (2 if d == 2 else (1 if d == 3 else 0)) for d in digits)

def smoothed_rate(df, col, target="is_placed", prior=0.22, weight=10):
    stats = df.groupby(col)[target].agg(["count", "sum"])
    return ((stats["sum"] + (prior * weight)) / (stats["count"] + weight)).to_dict()

@st.cache_resource
def train_ai_models():
    try:
        def_map = {"DEFERRE_QUATRE": 3, "DEFERRE_ANTERIEURS": 2, "DEFERRE_POSTERIEURS": 2, "PROTEGE_QUATRE": 1}
        
        df_trot = pd.read_csv("trot_history.csv")
        for c, f in [("cote_direct", 50.0), ("gains", 0), ("nb_partants", 12), ("num", 10), ("chrono", 0)]:
            df_trot[c] = pd.to_numeric(df_trot[c], errors="coerce").fillna(f)
        df_trot["has_chrono"] = (df_trot["chrono"] > 0).astype(int)
        df_trot["form_score"] = df_trot["musique"].apply(parse_musique)
        df_trot["def_code"] = df_trot["deferrage"].map(def_map).fillna(0)
        df_trot["pair"] = df_trot["jockey"].astype(str) + "_" + df_trot["trainer"].astype(str)
        
        t_tr, t_jk, t_pr = smoothed_rate(df_trot, "trainer"), smoothed_rate(df_trot, "jockey"), smoothed_rate(df_trot, "pair", weight=6)
        df_trot["trainer_rate"] = df_trot["trainer"].map(t_tr).fillna(0.22)
        df_trot["jockey_rate"] = df_trot["jockey"].map(t_jk).fillna(0.22)
        df_trot["pair_rate"] = df_trot["pair"].map(t_pr).fillna(0.22)
        
        trot_cols = ["cote_direct", "gains", "nb_partants", "num", "form_score", "def_code", "chrono", "has_chrono", "trainer_rate", "jockey_rate", "pair_rate"]
        m_trot = GradientBoostingClassifier(n_estimators=120, max_depth=3, learning_rate=0.05, random_state=42).fit(df_trot[trot_cols], df_trot["is_placed"])

        df_galop = pd.read_csv("galop_history.csv")
        for c, f in [("cote_direct", 50.0), ("gains", 0), ("nb_partants", 12), ("num", 10), ("poids", 550)]:
            df_galop[c] = pd.to_numeric(df_galop[c], errors="coerce").fillna(f)
        df_galop["form_score"] = df_galop["musique"].apply(parse_musique)
        df_galop["pair"] = df_galop["jockey"].astype(str) + "_" + df_galop["trainer"].astype(str)
        
        g_tr, g_jk, g_pr = smoothed_rate(df_galop, "trainer"), smoothed_rate(df_galop, "jockey"), smoothed_rate(df_galop, "pair", weight=6)
        df_galop["trainer_rate"] = df_galop["trainer"].map(g_tr).fillna(0.22)
        df_galop["jockey_rate"] = df_galop["jockey"].map(g_jk).fillna(0.22)
        df_galop["pair_rate"] = df_galop["pair"].map(g_pr).fillna(0.22)
        
        galop_cols = ["cote_direct", "gains", "nb_partants", "num", "form_score", "poids", "trainer_rate", "jockey_rate", "pair_rate"]
        m_galop = GradientBoostingClassifier(n_estimators=120, max_depth=3, learning_rate=0.05, random_state=42).fit(df_galop[galop_cols], df_galop["is_placed"])

        return m_trot, m_galop, (t_tr, t_jk, t_pr), (g_tr, g_jk, g_pr)
    except Exception:
        return None, None, None, None

model_trot, model_galop, trot_stats, galop_stats = train_ai_models()

def fetch_json(url):
    try:
        res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return res.json() if res.status_code == 200 else {}
    except Exception:
        return {}

if model_trot is None or model_galop is None:
    st.error("⚠️ تعذر قراءة ملفات البيانات التاريخية.")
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
    course_options = {f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in selected_r.get("courses", [])}
    selected_c = course_options[st.selectbox("اختر السباق:", list(course_options.keys()))]
    c_num = selected_c.get("numOrdre")
    nb_partants = selected_c.get("nombreDeclaresPartants", 12)
    is_trot = selected_c.get("discipline", "") in ["ATTELE", "MONTE"]

    if st.button("🧠 تحليل السباق بعقل المحترفين", use_container_width=True):
        participants = fetch_json(f"{BASE_DOMAIN}{BASE_PATH}{date_formatted}/R{r_num}/C{c_num}/participants").get("participants", [])
        if not participants:
            st.error("تعذر جلب بيانات المشاركين.")
        else:
            def_map = {"DEFERRE_QUATRE": 3, "DEFERRE_ANTERIEURS": 2, "DEFERRE_POSTERIEURS": 2, "PROTEGE_QUATRE": 1}
            rows = []
            for p in participants:
                if p.get("statut") == "NON_PARTANT":
                    continue
                num = p.get("numPmu")
                jockey, trainer = str(p.get("driver", "")), str(p.get("entraineur", ""))
                pair = f"{jockey}_{trainer}"
                cote = p.get("dernierRapportDirect", {}).get("rapport", 50.0)
                cote = cote if isinstance(cote, (int, float)) and cote > 0 else 50.0
                gains = p.get("gainsParticipant", {}).get("gainsCarriere", 0)
                form_score = parse_musique(p.get("musique", ""))

                if is_trot:
                    t_tr, t_jk, t_pr = trot_stats
                    chrono_val = p.get("reductionKilometrique", 0) or 0
                    has_chr = 1 if chrono_val > 0 else 0
                    X_in = pd.DataFrame([[cote, gains, nb_partants, num, form_score, def_map.get(p.get("deferrage", ""), 0), chrono_val, has_chr, t_tr.get(trainer, 0.22), t_jk.get(jockey, 0.22), t_pr.get(pair, 0.22)]], columns=["cote_direct", "gains", "nb_partants", "num", "form_score", "def_code", "chrono", "has_chrono", "trainer_rate", "jockey_rate", "pair_rate"])
                    ai_prob = model_trot.predict_proba(X_in)[0][1]
                    pr_r = t_pr.get(pair, 0.22)
                else:
                    g_tr, g_jk, g_pr = galop_stats
                    X_in = pd.DataFrame([[cote, gains, nb_partants, num, form_score, p.get("handicapPoids", 550) or 550, g_tr.get(trainer, 0.22), g_jk.get(jockey, 0.22), g_pr.get(pair, 0.22)]], columns=["cote_direct", "gains", "nb_partants", "num", "form_score", "poids", "trainer_rate", "jockey_rate", "pair_rate"])
                    ai_prob = model_galop.predict_proba(X_in)[0][1]
                    pr_r = g_pr.get(pair, 0.22)

                # معادلة القيمة المتوازنة مع استبعاد الأسعار الفلكية (> 28)
                capped_cote = min(cote, 22.0)
                ev_value = round((ai_prob * (1.0 + ((capped_cote - 1.0) * 0.25))) - 1.0, 2)
                longshot_penalty = -40 if cote > 28.0 else 0
                pro_score = round((ai_prob * 100) + (ev_value * 15) + (pr_r * 25) + longshot_penalty, 1)

                rows.append({"الرقم": num, "الحصان": p.get("nom", ""), "السعر": cote, "التناغم": f"{pr_r*100:.0f}%", "احتمال AI": f"{ai_prob*100:.1f}%", "القيمة (EV)": f"{ev_value:+.2f}", "تقييم المحترف": pro_score})

            df = pd.DataFrame(rows).sort_values(by="تقييم المحترف", ascending=False)
            st.subheader("🎯 قرار المراهن المحترف")
            if len(df) >= 2:
                top_two = df.head(2)
                num1, num2 = int(top_two.iloc[0]["الرقم"]), int(top_two.iloc[1]["الرقم"])
                ev1 = float(top_two.iloc[0]["القيمة (EV)"])
                score1 = top_two.iloc[0]["تقييم المحترف"]
                if ev1 > 0.0 and score1 >= 35 and len(df) >= 7:
                    st.success(f"✅ **العب (VALUE BET)** — الرقمان: **{num1} - {num2}**")
                else:
                    st.error(f"⛔ **لا تلعب (NO VALUE)** — السباق غير مربح رياضياً (أقرب رقمين: {num1} - {num2})")
            st.subheader("📊 لوحة تحليل التناغم والقيمة")
            st.dataframe(df, use_container_width=True, hide_index=True)

