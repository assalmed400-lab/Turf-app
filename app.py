import streamlit as st
import pandas as pd
import requests
import re
from collections import Counter

st.set_page_config(page_title="Turf AI - 18K DB & Scenario Engine", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

# --- 1. تحميل وفهرسة قاعدة البيانات الضخمة (18K DB) ---
@st.cache_data
def load_and_index_db(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        # تقسيم السباقات تلقائياً عند بداية كل سباق جديد (تغير المضمار أو رجوع الرقم للبداية)
        num_s = pd.to_numeric(df['num'], errors='coerce').fillna(0)
        new_race = (
            (df['hippo'] != df['hippo'].shift(1)) |
            (df['discipline'] != df['discipline'].shift(1)) |
            (df['nb_partants'] != df['nb_partants'].shift(1)) |
            (num_s <= num_s.shift(1))
        )
        df['race_uid'] = new_race.cumsum()
        return df
    except Exception:
        return pd.DataFrame()

# --- 2. جلب البيانات الحية من PMU ---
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

# --- 3. تحليل الموسيقى الميدانية (0% Cote) ---
def parse_musique(musique_str):
    if not musique_str or not isinstance(musique_str, str):
        return 0, 0, False
    clean_m = re.sub(r'\(\d+\)', '', musique_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq_count = len(re.findall(r'[DART][a-zA-Z]', clean_m[:14]))
    if not places:
        return 0, disq_count, False
    recent = places[:4]
    form_score = sum([10 if p == 1 else (7 if p == 2 else (5 if p == 3 else (2 if p <= 5 else 0))) for p in recent])
    is_finisher = (len(recent) >= 2 and recent[0] <= 3 and recent[1] >= 5)
    return form_score, disq_count, is_finisher
# --- 4. المعادلة الأولى: استخراج الثنائيات التاريخية والتناغم البشري من ملفك ---
def analyze_18k_database(df, track_name, discipline, num_runners, has_handicap):
    pair_weights = Counter()
    synergy_map = {}
    if df.empty:
        return pair_weights, synergy_map

    disc_df = df[df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)]
    if disc_df.empty:
        disc_df = df

    # أ) حساب التناغم البشري الحقيقي (Jockey + Trainer) من كل السباقات
    jt_stats = disc_df.groupby(['jockey', 'trainer'])['is_placed'].agg(['count', 'mean'])
    for (joc, trn), row in jt_stats.iterrows():
        if row['count'] >= 3:
            synergy_map[(str(joc).upper().strip(), str(trn).upper().strip())] = round(row['mean'] * 100, 1)

    # ب) فلترة السباقات المطابقة لبصمة السباق (المضمار + الفئة العددية)
    track_df = disc_df[disc_df['hippo'].astype(str).str.upper().str.contains(track_name.upper()[:6], na=False)]
    if len(track_df) < 120:
        track_df = disc_df  # توسيع العينة إذا كان المضمار قليل السباقات في الملف

    # مطابقة حجم السباق (مزدحم 14+ أو متوسط/صغير)
    if num_runners >= 14:
        sized_df = track_df[pd.to_numeric(track_df['nb_partants'], errors='coerce') >= 14]
    else:
        sized_df = track_df[pd.to_numeric(track_df['nb_partants'], errors='coerce') < 14]
    if len(sized_df) >= 80:
        track_df = sized_df

    # استخراج الثنائيات التي وصلت معاً في البوديوم (is_placed == 1)
    placed_df = track_df[pd.to_numeric(track_df['is_placed'], errors='coerce') == 1]
    for _, group in placed_df.groupby('race_uid'):
        nums = sorted(pd.to_numeric(group['num'], errors='coerce').dropna().astype(int).unique().tolist())
        if len(nums) >= 2:
            for i in range(len(nums)):
                for j in range(i + 1, len(nums)):
                    pair = (nums[i], nums[j])
                    # إنصاف الأرقام الكبيرة (Gros Numéros) في السباقات المزدحمة و +25m
                    boost = 1.4 if (num_runners >= 14 or has_handicap) and (nums[j] >= 11) else 1.0
                    pair_weights[pair] += boost

    if pair_weights:
        max_w = max(pair_weights.values())
        for k in pair_weights:
            pair_weights[k] = round(min(100.0, (pair_weights[k] / max_w) * 100), 1)
    return pair_weights, synergy_map

# --- 5. المعادلة الثانية: محاكي سيناريو السباق وربط الأرقام ---
def simulate_race_scenario(horses, discipline, is_autostart, has_handicap):
    front_runners = sum(1 for h in horses if h['role'] == "FRONT" and h['form'] >= 12)
    chaotic_horses = sum(1 for h in horses if h['disq'] >= 2)

    if chaotic_horses >= len(horses) * 0.45:
        scenario = "CHAOTIC"
        desc = "سيناريو فوضوي (كثرة الأخطاء/الاستبعاد) -> اقتران أكثر حصانين استقراراً وانضباطاً."
    elif front_runners >= 4 or is_autostart:
        scenario = "FAST_PACE"
        desc = "إيقاع ناري وحرب في المقدمة -> اقتران حصان هجومي صامد مع حصان منقض من الخلف (+25m أو رقم كبير)."
    else:
        scenario = "TACTICAL"
        desc = "إيقاع تكتيكي بطيء -> صعوبة التعويض من الخلف؛ اقتران حصانين في المقدمة (+0m أو أرقام صغيرة)."

    scenario_scores = {}
    for i in range(len(horses)):
        for j in range(i + 1, len(horses)):
            h1, h2 = horses[i], horses[j]
            pair = tuple(sorted((h1['num'], h2['num'])))
            # تطبيع نقاط الميدان لكل حصان إلى سقف 85
            s1 = min(85.0, h1['field_score'])
            s2 = min(85.0, h2['field_score'])
            base_fit = (s1 + s2) / 2.0

            if scenario == "CHAOTIC":
                penalty = (h1['disq'] + h2['disq']) * 12
                fit = base_fit + 12 - penalty
            elif scenario == "FAST_PACE":
                one_front = (h1['role'] == "FRONT") != (h2['role'] == "FRONT")
                fit = base_fit + (15 if one_front else -8)
            else:
                both_front = (h1['role'] == "FRONT" and h2['role'] == "FRONT")
                fit = base_fit + (15 if both_front else -10)

            scenario_scores[pair] = round(min(99.0, max(0.0, fit)), 1)
    return scenario, desc, scenario_scores
# --- 6. واجهة المستخدم والقرار النهائي ---
st.title("🏇 محرك الثنائيات وسيناريو السباق")
st.caption("18K DB + التناغم البشري + محاكي الإيقاع (0% Cote)")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="29122026")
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

if st.button("🚀 تحليل السيناريو واستخراج الثنائي الذهبي", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    is_autostart = "AUTOSTART" in selected_c.get("conditions", "").upper()
    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    if len(active_parts) < 6:
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) — عدد المشاركين قليل.")
        st.stop()

    distances = set(p.get("handicapDistance", 0) for p in active_parts)
    has_handicap = len(distances) > 1
    min_dist = min(distances)

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_and_index_db(db_group)
    db_pairs, synergy_map = analyze_18k_database(df_hist, track_name, discipline, len(active_parts), has_handicap)

    horses = []
    for p in active_parts:
        num = p.get("numPmu")
        form, disq, is_finisher = parse_musique(p.get("musique", ""))
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        dist = p.get("handicapDistance", 0)
        driver = str(p.get("driver", "")).upper().strip()
        trainer = str(p.get("entraineur", "")).upper().strip()

        # الجاهزية الميدانية + التناغم البشري من الـ DB
        syn_rate = synergy_map.get((driver, trainer), 20.0)
        field_score = (form * 1.8) + (syn_rate * 0.35)

        if discipline in ["ATTELE", "MONTE"]:
            if deferre == "DEFERRE_QUATRE":
                field_score += 14
            elif deferre in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                field_score += 8
        else:
            if poids <= 55.5:
                field_score += 12

        if (has_handicap and dist > min_dist) or is_finisher or (num >= 12 and len(active_parts) >= 14):
            role = "CLOSER"
        else:
            role = "FRONT"

        horses.append({
            "num": num, "form": form, "disq": disq,
            "field_score": field_score, "role": role
        })

    scenario, scenario_desc, scen_pairs = simulate_race_scenario(horses, discipline, is_autostart, has_handicap)

    final_ranking = []
    for pair, s_score in scen_pairs.items():
        h_score = db_pairs.get(pair, 15.0)
        total = round((h_score * 0.45) + (s_score * 0.55), 1)
        final_ranking.append((pair, total, h_score, s_score))

    final_ranking.sort(key=lambda x: x[1], reverse=True)
    best_pair, best_total, best_hist, best_scen = final_ranking[0]
    second_total = final_ranking[1][1]

    st.info(f"**السيناريو المتوقع:** {scenario_desc}")

    if (scenario == "CHAOTIC" and best_total < 50) or (best_total < 48) or ((best_total - second_total) < 1.0):
        st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — السباق غير حاسم (أقرب ثنائي: {best_pair[0]} - {best_pair[1]}).")
    else:
        bet_type = "2sur4 / Couplé Placé" if (len(active_parts) >= 14 or has_handicap) else "Couplé Placé / Gagnant"
        st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — نوع الرهان: **{bet_type}**")
        st.markdown(f"## 🎯 الثنائي الذهبي: **{best_pair[0]}  -  {best_pair[1]}**")
        st.caption(f"قوة التوافق الإجمالية: {best_total}% | تطابق 18K DB: {best_hist}% | توافق السيناريو: {best_scen}%")
