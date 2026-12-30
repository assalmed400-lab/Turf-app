import streamlit as st
import pandas as pd
import numpy as np
import requests
import re

st.set_page_config(page_title="Turf AI - Race Twin Matcher", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

def clean_person_name(name):
    if not name or not isinstance(name, str):
        return ""
    s = name.upper().strip()
    s = re.sub(r'^(MME|MLLE|M\.|MR|ASSO\.|STE\.|ENT\.|EC\.|ECURIE)\s+', '', s)
    parts = [p for p in re.split(r'[\s\.\-\/]+', s) if len(p) > 2]
    return parts[-1] if parts else s

def parse_musique_vector(m_str):
    if not m_str or not isinstance(m_str, str):
        return 0.0, 0.0, 0.0
    clean_m = re.sub(r'\(\d+\)', '', m_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq = len(re.findall(r'[DART][a-zA-Z]', clean_m[:14]))
    if not places:
        return 0.0, float(disq), 0.0
    recent = places[:4]
    podiums = sum(1 for p in recent if p <= 3)
    avg_rank = sum(min(p, 10) for p in recent) / len(recent)
    return float(podiums), float(disq), round(10.0 - avg_rank, 2)

@st.cache_data
def load_twin_database(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df['num'] = pd.to_numeric(df['num'], errors='coerce').fillna(0)
        df['nb_partants'] = pd.to_numeric(df['nb_partants'], errors='coerce').fillna(0)
        df['gains'] = pd.to_numeric(df['gains'], errors='coerce').fillna(0)
        df['poids'] = pd.to_numeric(df['poids'], errors='coerce').fillna(58)
        df['chrono'] = pd.to_numeric(df['chrono'], errors='coerce').fillna(0)
        df['is_placed'] = pd.to_numeric(df['is_placed'], errors='coerce').fillna(0)
        df['j_clean'] = df['jockey'].astype(str).apply(clean_person_name)
        df['t_clean'] = df['trainer'].astype(str).apply(clean_person_name)

        # تقسيم السباقات التاريخية إلى معرفات مستقلة
        new_race = (
            (df['hippo'] != df['hippo'].shift(1)) |
            (df['discipline'] != df['discipline'].shift(1)) |
            (df['nb_partants'] != df['nb_partants'].shift(1)) |
            (df['num'] <= df['num'].shift(1))
        )
        df['race_uid'] = new_race.cumsum()
        return df
    except Exception:
        return pd.DataFrame()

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
def find_race_twins_and_predict(df, track_name, discipline, active_parts):
    n_run = len(active_parts)
    if df.empty or n_run < 6:
        return [], "قاعدة البيانات غير متوفرة أو السباق قصير."

    # 1) بناء بصمة خيول السباق الحي الحالي (بدون أي كوطة)
    live_horses = []
    gains_list = [float(p.get("gainsParticipant", {}).get("gainsCarriere", 0) or 0) for p in active_parts]
    max_gain = max(gains_list) if max(gains_list) > 0 else 1.0

    for p in active_parts:
        num = p.get("numPmu", 0)
        nom = p.get("nom", "")
        g_raw = float(p.get("gainsParticipant", {}).get("gainsCarriere", 0) or 0)
        g_norm = g_raw / max_gain
        num_norm = num / float(n_run)
        poids = (p.get("handicapPoids", 580) or 580) / 10.0
        deferre = str(p.get("deferre", "FERRE"))
        is_d4 = 1.0 if deferre == "DEFERRE_QUATRE" else (0.5 if "DEFERRE" in deferre else 0.0)
        pod, disq, form_idx = parse_musique_vector(p.get("musique", ""))
        j_clean = clean_person_name(str(p.get("driver", p.get("jockey", ""))))
        t_clean = clean_person_name(str(p.get("entraineur", "")))

        live_horses.append({
            "num": num, "nom": nom, "num_norm": num_norm, "gain_norm": g_norm,
            "poids": poids, "is_d4": is_d4, "pod": pod, "disq": disq,
            "form_idx": form_idx, "j_clean": j_clean, "t_clean": t_clean
        })

    # 2) البحث في الـ 18K DB عن أقرب 25 سباقاً توأماً في نفس المضمار والتخصص وحجم المشاركة
    disc_df = df[df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)].copy()
    if disc_df.empty:
        disc_df = df.copy()

    track_df = disc_df[disc_df['hippo'].astype(str).str.upper().str.contains(track_name.upper()[:6], na=False)]
    if len(track_df) < 150:
        track_df = disc_df

    # فلترة السباقات القريبة في عدد المشاركين (±3 خيول)
    twin_df = track_df[track_df['nb_partants'].between(n_run - 3, n_run + 3)].copy()
    if len(twin_df) < 100:
        twin_df = track_df.copy()

    # حساب الخصائص النسبية داخل كل سباق تاريخي توأم
    twin_df['race_max_gain'] = twin_df.groupby('race_uid')['gains'].transform('max').replace(0, 1)
    twin_df['gain_norm'] = twin_df['gains'] / twin_df['race_max_gain']
    twin_df['num_norm'] = twin_df['num'] / twin_df['nb_partants'].replace(0, 1)
    twin_df['is_d4'] = twin_df['deferrage'].astype(str).apply(lambda x: 1.0 if '4' in x else (0.5 if 'D' in x.upper() else 0.0))

    # استخراج متجهات الموسيقى للسجلات التاريخية
    m_vecs = twin_df['musique'].apply(parse_musique_vector)
    twin_df['pod'] = [v[0] for v in m_vecs]
    twin_df['disq'] = [v[1] for v in m_vecs]
    twin_df['form_idx'] = [v[2] for v in m_vecs]

    # 3) استخراج "البروفايل الفائز" (Centroid of Winners) من السباقات التوأم
    winners = twin_df[twin_df['is_placed'] == 1]
    if winners.empty:
        return [], "لا توجد بيانات فائزين كافية في السباقات التوأم."

    win_num_norm = winners['num_norm'].mean()
    win_gain_norm = winners['gain_norm'].mean()
    win_d4 = winners['is_d4'].mean()
    win_pod = winners['pod'].mean()
    win_disq = winners['disq'].mean()
    win_form = winners['form_idx'].mean()
    win_poids = winners['poids'].mean()

    # نسبة نجاح الفارس والمدرب في السباقات التوأم تحديداً
    j_twin_rate = twin_df.groupby('j_clean')['is_placed'].mean().to_dict()
    t_twin_rate = twin_df.groupby('t_clean')['is_placed'].mean().to_dict()

    # 4) مطابقة كل حصان حي اليوم مع "البروفايل الفائز المستنسخ من التوأم"
    twin_races_count = twin_df['race_uid'].nunique()
    for h in live_horses:
        # حساب المسافة الإقليدية (التشابه الفيزيائي مع الفائزين التاريخيين)
        diff_num = abs(h['num_norm'] - win_num_norm) * 1.2
        diff_gain = abs(h['gain_norm'] - win_gain_norm) * 1.5
        diff_pod = abs(h['pod'] - win_pod) / 4.0
        diff_disq = abs(h['disq'] - win_disq) / 3.0
        diff_form = abs(h['form_idx'] - win_form) / 10.0

        if discipline in ["ATTELE", "MONTE"]:
            diff_spec = abs(h['is_d4'] - win_d4) * 1.1
        else:
            diff_spec = abs(h['poids'] - win_poids) / 8.0

        distance = np.sqrt(diff_num**2 + diff_gain**2 + diff_pod**2 + diff_disq**2 + diff_form**2 + diff_spec**2)
        similarity = max(0.0, 100.0 - (distance * 28.0))

        # إضافة بصمة الفارس والمدرب في هذا المضمار التوأم
        human_boost = ((j_twin_rate.get(h['j_clean'], 0.2) + t_twin_rate.get(h['t_clean'], 0.2)) / 2.0) * 35.0
        # عقوبة قاسية إذا كان الحصان كثير الاستبعاد مقارنة بفائزي التوأم
        disq_pen = max(0.0, (h['disq'] - win_disq) * 8.0)

        final_twin_score = round(min(99.0, max(0.0, (similarity * 0.72) + human_boost - disq_pen)), 1)
        h['twin_score'] = final_twin_score
        h['human_pct'] = round(((j_twin_rate.get(h['j_clean'], 0.2) + t_twin_rate.get(h['t_clean'], 0.2)) / 2.0) * 100, 1)

    live_horses.sort(key=lambda x: x['twin_score'], reverse=True)
    summary = f"تم استنساخ بصمة الفائزين من **{twin_races_count}** سباق توأم مطابق في الـ 18K DB."
    return live_horses, summary
st.title("🧬 محرك التوأم التاريخي للسباق")
st.caption("استنساخ بصمة الفائزين من أقرب السباقات المشابهة في 18K DB (0% Cote)")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="30122026")
prog = get_pmu_programme(date_input)

if not prog:
    st.error("تعذر جلب برنامج السباقات. تأكد من التاريخ أو الاتصال.")
    st.stop()

reunions = prog.get("programme", {}).get("reunions", [])
reunion_map = {f"R{r['numExterne']} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r for r in reunions}
selected_r_label = st.selectbox("اختر الاجتماع (Réunion):", list(reunion_map.keys()))
selected_r = reunion_map[selected_r_label]
track_name = selected_r.get('hippodrome', {}).get('libelleCourt', '')

courses = selected_r.get("courses", [])
course_map = {f"C{c['numOrdre']} - {c['libelle']} ({c['discipline']})": c for c in courses}
selected_c_label = st.selectbox("اختر السباق (Course):", list(course_map.keys()))
selected_c = course_map[selected_c_label]

if st.button("🧬 استنساخ التوأم واستخراج الثنائي", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    if len(active_parts) < 6:
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) — عدد المشاركين قليل.")
        st.stop()

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_twin_database(db_group)

    ranked, summary = find_race_twins_and_predict(df_hist, track_name, discipline, active_parts)

    if len(ranked) < 2:
        st.error(f"🛑 القرار النهائي: لا تراهن (NE PAS PARIER) — {summary}")
        st.stop()

    st.info(summary)
    h1, h2 = ranked[0], ranked[1]
    h3 = ranked[2] if len(ranked) > 2 else None
    gap = round(h2['twin_score'] - (h3['twin_score'] if h3 else 0), 1)

    if h1['twin_score'] < 52.0 or h2['twin_score'] < 48.0 or gap < 0.8:
        st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — تشابه متقارب أو سباق فخ (أقرب ثنائي: {h1['num']} - {h2['num']}).")
    else:
        bet_type = "Couplé Placé / 2sur4" if len(active_parts) >= 14 else "Couplé Placé / Gagnant"
        st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **{bet_type}**")
        st.markdown(f"## 🧬 الثنائي المستنسخ: **{h1['num']}  -  {h2['num']}**")
        st.write(f"• **رقم {h1['num']} ({h1['nom']})**: تطابق التوأم **{h1['twin_score']}%** | كفاءة الفارس/المدرب في التوأم: `{h1['human_pct']}%`")
        st.write(f"• **رقم {h2['num']} ({h2['nom']})**: تطابق التوأم **{h2['twin_score']}%** | كفاءة الفارس/المدرب في التوأم: `{h2['human_pct']}%`")
