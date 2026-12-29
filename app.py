import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - Scenario Simulator (18K DB)", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

# --- 1. تحميل وفهرسة قاعدة البيانات الضخمة (18K DB) ---
@st.cache_data
def load_18k_db(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df['is_placed'] = pd.to_numeric(df['is_placed'], errors='coerce').fillna(0)
        df['nb_partants'] = pd.to_numeric(df['nb_partants'], errors='coerce').fillna(0)
        df['chrono'] = pd.to_numeric(df['chrono'], errors='coerce').fillna(0)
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

# --- 3. تحليل الموسيقى واستخراج سلوك الحصان ---
def analyze_musique_behavior(musique_str):
    if not musique_str or not isinstance(musique_str, str):
        return 0.0, 0, False, False
    clean_m = re.sub(r'\(\d+\)', '', musique_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq_count = len(re.findall(r'[DART][a-zA-Z]', clean_m[:14]))
    if not places:
        return 0.0, disq_count, False, False
    recent = places[:4]
    # وزن تصاعدي لآخر 4 سباقات (الأحدث له الوزن الأكبر)
    weights = [1.5, 1.2, 1.0, 0.8]
    form_score = 0.0
    for idx, p in enumerate(recent):
        pts = 10.0 if p == 1 else (7.0 if p == 2 else (5.0 if p == 3 else (2.5 if p <= 5 else 0.0)))
        form_score += pts * weights[idx]
    # كشف أسلوب الجري: هجومي (Front) أم منقض من الخلف (Closer)
    is_front_style = (recent[0] <= 2 and len(recent) >= 2 and recent[1] <= 3)
    is_closer_style = (len(recent) >= 2 and recent[0] <= 3 and recent[1] >= 5)
    return round(form_score, 1), disq_count, is_front_style, is_closer_style
# --- 4. استخراج المؤشرات السلوكية والتناغم البشري من الـ 18K DB (بدون أرقام ثابتة) ---
def extract_db_profiles(df, track_name, discipline, num_runners):
    jt_synergy = {}
    jockey_rate = {}
    trainer_rate = {}
    track_favors_closers = False
    db_samples = 0

    if df.empty:
        return jt_synergy, jockey_rate, trainer_rate, track_favors_closers, db_samples

    disc_df = df[df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)]
    if disc_df.empty:
        disc_df = df

    # 1) التناغم البشري (Jockey + Trainer) ونسبة نجاح كل منهما من كامل القاعدة
    jt_grp = disc_df.groupby(['jockey', 'trainer'])['is_placed'].agg(['count', 'mean'])
    for (j, t), r in jt_grp.iterrows():
        if r['count'] >= 2:
            jt_synergy[(str(j).upper().strip(), str(t).upper().strip())] = round(r['mean'] * 100, 1)

    j_grp = disc_df.groupby('jockey')['is_placed'].agg(['count', 'mean'])
    for j, r in j_grp.iterrows():
        if r['count'] >= 4:
            jockey_rate[str(j).upper().strip()] = round(r['mean'] * 100, 1)

    t_grp = disc_df.groupby('trainer')['is_placed'].agg(['count', 'mean'])
    for t, r in t_grp.iterrows():
        if r['count'] >= 4:
            trainer_rate[str(t).upper().strip()] = round(r['mean'] * 100, 1)

    # 2) تحليل طبيعة المضمار وعدد المشاركين: هل ينصف المنقضين من الخلف (الأرقام الكبيرة)؟
    track_df = disc_df[disc_df['hippo'].astype(str).str.upper().str.contains(track_name.upper()[:6], na=False)]
    if len(track_df) < 50:
        track_df = disc_df
    db_samples = len(track_df)

    placed_only = track_df[track_df['is_placed'] == 1]
    if not placed_only.empty:
        big_nums_ratio = (pd.to_numeric(placed_only['num'], errors='coerce') >= 11).mean()
        if num_runners >= 14 and big_nums_ratio >= 0.35:
            track_favors_closers = True

    return jt_synergy, jockey_rate, trainer_rate, track_favors_closers, db_samples

# --- 5. محاكي سيناريو السباق وتوليد الثنائي المتوافق مع السيناريو ---
def run_scenario_engine(horses, discipline, is_autostart, has_handicap, track_favors_closers):
    n = len(horses)
    front_pressure = sum(1 for h in horses if h['role'] == "FRONT" and h['true_power'] >= 45)
    chaotic_ratio = sum(1 for h in horses if h['disq'] >= 2) / max(1, n)

    # تحديد السيناريو المحتمل قبل الانطلاقة
    if chaotic_ratio >= 0.42:
        scenario = "CHAOTIC"
        desc = "سيناريو فوضوي (ارتفاع نسبة الاستبعاد والخطأ لدى المشاركين) -> الاقتران بين أكثر حصانين انضباطاً واستقراراً."
    elif front_pressure >= 4 or (is_autostart and n >= 13) or track_favors_closers:
        scenario = "FAST_PACE"
        desc = "سيناريو إيقاع ناري / ضغط في المقدمة -> اقتران أقوى حصان صامد في المقدمة مع أقوى حصان منقض من الخلف (+25m أو صف ثاني/رقم كبير)."
    else:
        scenario = "TACTICAL"
        desc = "سيناريو إيقاع تكتيكي منضبط -> صعوبة العودة من الخلف؛ اقتران أقوى حصانين في المقدمة (+0m / صف أول)."

    # ترتيب الخيول حسب قوتها الميدانية الحقيقية (0% Cote)
    fronts = sorted([h for h in horses if h['role'] == "FRONT"], key=lambda x: x['true_power'], reverse=True)
    closers = sorted([h for h in horses if h['role'] == "CLOSER"], key=lambda x: x['true_power'], reverse=True)
    reliable = sorted([h for h in horses if h['disq'] == 0], key=lambda x: x['true_power'], reverse=True)
    all_sorted = sorted(horses, key=lambda x: x['true_power'], reverse=True)

    # اختيار الثنائي بناءً على السيناريو المتوقع فقط (بدون أي تحيز لرقم قميص ثابت)
    if scenario == "CHAOTIC":
        pool = reliable if len(reliable) >= 2 else all_sorted
        h1, h2 = pool[0], pool[1]
        scenario_bonus = 8.0 if (h1['disq'] == 0 and h2['disq'] == 0) else -12.0
    elif scenario == "FAST_PACE":
        if fronts and closers:
            h1, h2 = fronts[0], closers[0]
            scenario_bonus = 14.0
        else:
            h1, h2 = all_sorted[0], all_sorted[1]
            scenario_bonus = 4.0
    else:  # TACTICAL
        if len(fronts) >= 2:
            h1, h2 = fronts[0], fronts[1]
            scenario_bonus = 14.0
        else:
            h1, h2 = all_sorted[0], all_sorted[1]
            scenario_bonus = 4.0

    pair = tuple(sorted((h1['num'], h2['num'])))
    # حساب قوة الثنائي وتوافق السيناريو (مقيدة تحت 98%)
    raw_conf = ((h1['true_power'] + h2['true_power']) / 2.0) + scenario_bonus
    confidence = round(min(97.5, max(15.0, raw_conf)), 1)

    # حساب الفارق مع أقرب منافس للتأكد من عدم العشوائية
    third_horse = next((h for h in all_sorted if h['num'] not in pair), all_sorted[-1])
    edge_gap = round(((h1['true_power'] + h2['true_power']) / 2.0) - third_horse['true_power'], 1)

    return scenario, desc, pair, confidence, edge_gap, (h1, h2)
# --- 6. واجهة التطبيق وإصدار القرار الحاسم ---
st.title("🏇 محاكي سيناريو السباق (18K DB)")
st.caption("إلغاء الأرقام الثابتة | الاعتماد الكلي على السيناريو والتناغم والجاهزية (0% Cote)")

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

if st.button("🚀 محاكاة السيناريو واستخراج الثنائي", use_container_width=True):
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
    df_hist = load_18k_db(db_group)
    jt_syn, j_rate, t_rate, track_closers, db_samples = extract_db_profiles(df_hist, track_name, discipline, len(active_parts))

    horses = []
    for p in active_parts:
        num = p.get("numPmu")
        nom = p.get("nom", "")
        form, disq, is_front_s, is_closer_s = analyze_musique_behavior(p.get("musique", ""))
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        dist = p.get("handicapDistance", 0)
        driver = str(p.get("driver", p.get("jockey", ""))).upper().strip()
        trainer = str(p.get("entraineur", "")).upper().strip()

        # استخراج التناغم البشري الحقيقي من ملفات 18K DB
        syn = jt_syn.get((driver, trainer))
        if syn is None:
            syn = (j_rate.get(driver, 18.0) + t_rate.get(trainer, 18.0)) / 2.0

        # حساب القوة الميدانية الحقيقية للحصان (0% Cote)
        power = (form * 1.15) + (syn * 0.55)
        tag = ""

        if discipline in ["ATTELE", "MONTE"]:
            if deferre == "DEFERRE_QUATRE":
                power += 11.0
                tag = "D4"
            elif deferre in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                power += 6.0
                tag = "D"
            else:
                tag = "Ferré"
        else:
            tag = f"{poids}kg"
            if poids <= 55.5:
                power += 10.0

        # تحديد الدور التكتيكي الدقيق لكل حصان في السيناريو
        if (has_handicap and dist > min_dist) or is_closer_s or (is_autostart and num >= 9) or (not is_autostart and num >= 12 and len(active_parts) >= 14):
            role = "CLOSER"
            role_ar = "منقض من الخلف"
        else:
            role = "FRONT"
            role_ar = "مقدمة / هجومي"

        horses.append({
            "num": num, "nom": nom, "form": form, "disq": disq,
            "true_power": round(power, 1), "role": role, "role_ar": role_ar,
            "tag": tag, "syn": syn
        })

    scenario, scen_desc, best_pair, conf, edge_gap, (h1, h2) = run_scenario_engine(
        horses, discipline, is_autostart, has_handicap, track_closers
    )

    st.info(f"**السيناريو المتوقع ({db_samples} سجل تاريخي):** {scen_desc}")

    # قرار الرهان الصارم لتجنب العشوائية والسباقات الفخاخ
    if (scenario == "CHAOTIC" and conf < 62.0) or (conf < 56.0) or (edge_gap < 2.5):
        st.error(f"🛑 القرار النهائي: لا تراهن (NE PAS PARIER) — السباق غير واضح أو التقارب شديد (أقرب ثنائي: {best_pair[0]} - {best_pair[1]} بنسبة {conf}%).")
    else:
        bet_type = "2sur4 / Couplé Placé" if (len(active_parts) >= 14 or has_handicap) else "Couplé Placé / Gagnant"
        st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **{bet_type}**")
        st.markdown(f"## 🎯 الثنائي المتوافق مع السيناريو: **{best_pair[0]}  -  {best_pair[1]}**")
        st.write(f"• **رقم {h1['num']} ({h1['nom']})**: {h1['role_ar']} | {h1['tag']} | تناغم المدرب/السائق: {h1['syn']}%")
        st.write(f"• **رقم {h2['num']} ({h2['nom']})**: {h2['role_ar']} | {h2['tag']} | تناغم المدرب/السائق: {h2['syn']}%")
        st.caption(f"مؤشر ثقة السيناريو: {conf}% | فارق الأفضلية عن بقية المشاركين: +{edge_gap} نقطة")
