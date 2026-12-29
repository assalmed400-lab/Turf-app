import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - Elite Favorites Filter", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

# --- 1. تحميل قاعدة البيانات الضخمة (18K DB) ---
@st.cache_data
def load_18k_db(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df['is_placed'] = pd.to_numeric(df['is_placed'], errors='coerce').fillna(0)
        df['chrono'] = pd.to_numeric(df['chrono'], errors='coerce').fillna(0)
        return df
    except Exception:
        return pd.DataFrame()

# --- 2. جلب البرنامج والمشاركين مع الكوطة الحية من PMU ---
def get_pmu_programme(date_str):
    for cid in ["61", "1", "7"]:
        try:
            r = requests.get(f"{BASE_API}/{cid}/programme/{date_str}", headers=HEADERS, timeout=12)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
    return None

def get_pmu_participants(date_str, r_num, c_num):
    for cid in ["61", "1", "7"]:
        try:
            r = requests.get(f"{BASE_API}/{cid}/programme/{date_str}/R{r_num}/C{c_num}/participants", headers=HEADERS, timeout=12)
            if r.status_code == 200:
                return r.json().get("participants", [])
        except Exception:
            pass
    return []

def extract_live_cote(participant):
    # استخراج الكوطة المباشرة أو المرجعية من PMU
    direct = participant.get("dernierRapportDirect", {})
    ref = participant.get("dernierRapportReference", {})
    cote = direct.get("rapport") or ref.get("rapport") or 99.0
    try:
        return float(cote)
    except Exception:
        return 99.0

# --- 3. تحليل الموسيقى واستقرار الحصان ---
def evaluate_musique(musique_str):
    if not musique_str or not isinstance(musique_str, str):
        return 0.0, 0
    clean_m = re.sub(r'\(\d+\)', '', musique_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq = len(re.findall(r'[DART][a-zA-Z]', clean_m[:14]))
    if not places:
        return 0.0, disq
    recent = places[:4]
    weights = [1.5, 1.25, 1.0, 0.8]
    score = 0.0
    for idx, p in enumerate(recent):
        pts = 10.0 if p == 1 else (7.5 if p == 2 else (5.5 if p == 3 else (3.0 if p <= 5 else 0.0)))
        score += pts * weights[idx]
    return round(score, 1), disq
# --- 4. استخراج التناغم البشري والسرعة القياسية من الـ 18K DB ---
def get_db_metrics(df, discipline):
    jt_synergy = {}
    j_rate = {}
    t_rate = {}
    if df.empty:
        return jt_synergy, j_rate, t_rate

    disc_df = df[df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)]
    if disc_df.empty:
        disc_df = df

    jt_grp = disc_df.groupby(['jockey', 'trainer'])['is_placed'].agg(['count', 'mean'])
    for (j, t), r in jt_grp.iterrows():
        if r['count'] >= 2:
            jt_synergy[(str(j).upper().strip(), str(t).upper().strip())] = round(r['mean'] * 100, 1)

    for col, target_dict in [('jockey', j_rate), ('trainer', t_rate)]:
        grp = disc_df.groupby(col)['is_placed'].agg(['count', 'mean'])
        for k, r in grp.iterrows():
            if r['count'] >= 4:
                target_dict[str(k).upper().strip()] = round(r['mean'] * 100, 1)

    return jt_synergy, j_rate, t_rate

# --- 5. معادلة اختيار الأقوى من جميع النواحي داخل دائرة المفضلين (< 20) ---
def rank_elite_favorites(active_parts, discipline, jt_synergy, j_rate, t_rate):
    candidates = []
    for p in active_parts:
        cote = extract_live_cote(p)
        num = p.get("numPmu")
        nom = p.get("nom", "")
        musique = p.get("musique", "")
        form_pts, disq = evaluate_musique(musique)
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        driver = str(p.get("driver", p.get("jockey", ""))).upper().strip()
        trainer = str(p.get("entraineur", "")).upper().strip()

        # استخراج التناغم البشري من قاعدة البيانات الضخمة
        syn = jt_synergy.get((driver, trainer))
        if syn is None:
            syn = (j_rate.get(driver, 18.0) + t_rate.get(trainer, 18.0)) / 2.0

        # استخراج أفضل سرعة قياسية (chrono) إن وجدت في بيانات PMU
        raw_chrono = p.get("reductionKilometrique", 0) or 0
        try:
            chrono_val = float(raw_chrono)
        except Exception:
            chrono_val = 0.0

        candidates.append({
            "num": num, "nom": nom, "cote": cote, "form": form_pts,
            "disq": disq, "deferre": deferre, "poids": poids,
            "syn": syn, "chrono": chrono_val
        })

    # الخطوة 1: حصر الدائرة في أقل 7 خيول كوطة بشرط ألا تتعدى الكوطة 20.0
    valid_favs = [c for c in candidates if 1.0 < c['cote'] <= 20.0]
    valid_favs.sort(key=lambda x: x['cote'])
    top_pool = valid_favs[:7]

    if len(top_pool) < 4:
        return [], "سباق مفتوح جداً (أقل من 4 خيول كوطتها تحت 20)."

    # حساب متوسط السرعة داخل نخبة المفضلين للمقارنة العادلة
    valid_chronos = [c['chrono'] for c in top_pool if c['chrono'] > 0]
    avg_chrono = (sum(valid_chronos) / len(valid_chronos)) if valid_chronos else 0

    # الخطوة 2: تقييم القوة الشاملة من جميع النواحي لكل حصان داخل النخبة
    for c in top_pool:
        # 1) نقاط الكوطة (أصغر كوطة تحصل على أعلى نقاط بحد أقصى 30)
        cote_score = max(5.0, 32.0 - (c['cote'] * 1.3))

        # 2) نقاط الموسيقى والاستقرار (بحد أقصى 30)
        form_score = min(30.0, c['form'] * 0.75) - (c['disq'] * 4.5)

        # 3) نقاط التناغم البشري من 18K DB (بحد أقصى 25)
        syn_score = min(25.0, c['syn'] * 0.5)

        # 4) نقاط الجاهزية الميدانية (D4 / الوزن) + السرعة (بحد أقصى 15)
        gear_score = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if c['deferre'] == "DEFERRE_QUATRE":
                gear_score += 10.0
                c['tag'] = "D4"
            elif c['deferre'] in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                gear_score += 5.0
                c['tag'] = "D"
            else:
                c['tag'] = "Ferré"
        else:
            c['tag'] = f"{c['poids']}kg"
            if c['poids'] <= 56.0:
                gear_score += 9.0

        if avg_chrono > 0 and 0 < c['chrono'] < avg_chrono:
            gear_score += 5.0  # أسرع من متوسط النخبة

        total_power = round(max(0.0, min(99.0, cote_score + form_score + syn_score + gear_score)), 1)
        c['total_power'] = total_power

    top_pool.sort(key=lambda x: x['total_power'], reverse=True)
    return top_pool, "OK"
# --- 6. واجهة المستخدم والقرار النهائي ---
st.title("🏇 مصفاة النخبة المفضلة (Cote ≤ 20)")
st.caption("حصر الفحص في أقل 7 خيول كوطة + اختيار الأقوى من جميع النواحي (18K DB)")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="29122026")
prog = get_pmu_programme(date_input)

if not prog:
    st.error("تعذر جلب برنامج السباقات. تأكد من التاريخ أو الاتصال.")
    st.stop()

reunions = prog.get("programme", {}).get("reunions", [])
reunion_map = {f"R{r['numExterne']} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r for r in reunions}
selected_r_label = st.selectbox("اختر الاجتماع (Réunion):", list(reunion_map.keys()))
selected_r = reunion_map[selected_r_label]

courses = selected_r.get("courses", [])
course_map = {f"C{c['numOrdre']} - {c['libelle']} ({c['discipline']})": c for c in courses}
selected_c_label = st.selectbox("اختر السباق (Course):", list(course_map.keys()))
selected_c = course_map[selected_c_label]

if st.button("🎯 فحص المفضلين واستخراج الأقوى", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    if len(active_parts) < 6:
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) — عدد المشاركين قليل جداً.")
        st.stop()

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_18k_db(db_group)
    jt_synergy, j_rate, t_rate = get_db_metrics(df_hist, discipline)

    ranked_pool, status = rank_elite_favorites(active_parts, discipline, jt_synergy, j_rate, t_rate)

    if status != "OK" or len(ranked_pool) < 2:
        st.error(f"🛑 القرار النهائي: لا تراهن (NE PAS PARIER) — {status}")
        st.stop()

    h1, h2 = ranked_pool[0], ranked_pool[1]
    h3 = ranked_pool[2] if len(ranked_pool) > 2 else None
    gap = round(h2['total_power'] - (h3['total_power'] if h3 else 0), 1)

    # شرط الأمان: يجب أن تكون القوة الإجمالية عالية وواضحة لتجنب السباقات المعقدة
    if h1['total_power'] < 55.0 or h2['total_power'] < 48.0:
        st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — المفضلون ضعفاء أو متذبذبون (أقرب ثنائي: {h1['num']} - {h2['num']}).")
    else:
        bet_type = "Couplé Placé / 2sur4" if len(active_parts) >= 14 else "Couplé Placé / Gagnant"
        st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **{bet_type}**")
        st.markdown(f"## 🏆 الثنائي الأقوى في النخبة: **{h1['num']}  -  {h2['num']}**")
        st.write(f"• **رقم {h1['num']} ({h1['nom']})**: كوطة `{h1['cote']}` | قوة شاملة: **{h1['total_power']}%** | {h1['tag']} | تناغم 18K DB: `{h1['syn']}%`")
        st.write(f"• **رقم {h2['num']} ({h2['nom']})**: كوطة `{h2['cote']}` | قوة شاملة: **{h2['total_power']}%** | {h2['tag']} | تناغم 18K DB: `{h2['syn']}%`")

    with st.expander("📊 عرض ترتيب دائرة المفضلين (أقل 7 خيول كوطة ≤ 20)"):
        table_data = [
            {
                "الرقم": c['num'],
                "الحصان": c['nom'],
                "الكوطة": c['cote'],
                "القوة الشاملة %": c['total_power'],
                "الجاهزية": c['tag'],
                "تناغم DB %": c['syn']
            }
            for c in ranked_pool
        ]
        st.dataframe(table_data, use_container_width=True, hide_index=True)
