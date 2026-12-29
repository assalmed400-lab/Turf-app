import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - Pure Field Engine (0% Cote)", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

ELITE_DRIVERS = {
    "RAFFIN", "ABRIVARD", "BAZIRE", "ROCHARD", "LEBOURGEOIS", "THOMAIN",
    "NIVARD", "BARRIER", "PLOQUIN", "MOTTIER", "LAGADEUC", "GELORMINI",
    "VERVA", "DUVALDESTIN", "BEKAERT", "BRIAND", "SOUMILLON", "GUYON",
    "BARZALONA", "PASQUIER", "DEMURO", "POUCHIN", "MENDIZABAL", "BEAURAIN"
}

def clean_person_name(name):
    if not name or not isinstance(name, str):
        return ""
    s = name.upper().strip()
    s = re.sub(r'^(MME|MLLE|M\.|MR|ASSO\.|STE\.|ENT\.|EC\.|ECURIE)\s+', '', s)
    parts = [p for p in re.split(r'[\s\.\-\/]+', s) if len(p) > 2]
    return parts[-1] if parts else s

@st.cache_data
def load_smart_db(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df['is_placed'] = pd.to_numeric(df['is_placed'], errors='coerce').fillna(0)
        df['chrono'] = pd.to_numeric(df['chrono'], errors='coerce').fillna(0)
        df['j_clean'] = df['jockey'].astype(str).apply(clean_person_name)
        df['t_clean'] = df['trainer'].astype(str).apply(clean_person_name)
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

def analyze_stability(musique_str):
    if not musique_str or not isinstance(musique_str, str):
        return 0.0, 0, False
    clean_m = re.sub(r'\(\d+\)', '', musique_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:16])]
    disq = len(re.findall(r'[DART][a-zA-Z]', clean_m[:14]))
    has_hidden_class = any(p in [1, 2] for p in places[:6])
    if not places:
        return 0.0, disq, False
    recent = places[:4]
    weights = [1.5, 1.25, 1.0, 0.8]
    pts_sum = sum((10.0 if p == 1 else (7.5 if p == 2 else (5.5 if p == 3 else (3.0 if p <= 5 else 0.0)))) * weights[i] for i, p in enumerate(recent))
    return round(pts_sum, 1), disq, has_hidden_class
def get_track_and_human_dna(df, track_name, discipline):
    jt_synergy = {}
    j_rate = {}
    t_rate = {}
    track_target_chrono = 0.0

    if df.empty:
        return jt_synergy, j_rate, t_rate, track_target_chrono

    jt_grp = df.groupby(['j_clean', 't_clean'])['is_placed'].agg(['count', 'mean'])
    for (j, t), r in jt_grp.iterrows():
        if j and t and r['count'] >= 2:
            jt_synergy[(j, t)] = round(r['mean'] * 100, 1)

    for col, target_dict in [('j_clean', j_rate), ('t_clean', t_rate)]:
        grp = df.groupby(col)['is_placed'].agg(['count', 'mean'])
        for k, r in grp.iterrows():
            if k and r['count'] >= 3:
                target_dict[k] = round(r['mean'] * 100, 1)

    disc_df = df[df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)]
    if disc_df.empty:
        disc_df = df
    t_placed = disc_df[(disc_df['hippo'].astype(str).str.upper().str.contains(track_name.upper()[:6], na=False)) & (disc_df['is_placed'] == 1) & (disc_df['chrono'] > 60000)]
    if not t_placed.empty:
        track_target_chrono = float(t_placed['chrono'].median())

    return jt_synergy, j_rate, t_rate, track_target_chrono

def run_universal_field_engine(active_parts, discipline, is_autostart, has_handicap, jt_synergy, j_rate, t_rate, track_chrono):
    all_horses = []
    distances = [p.get("handicapDistance", 0) for p in active_parts]
    min_dist = min(distances) if distances else 0

    for p in active_parts:
        num = p.get("numPmu")
        nom = p.get("nom", "")
        form_pts, disq, has_class = analyze_stability(p.get("musique", ""))
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        corde = p.get("placeCorde", 99) or 99
        dist = p.get("handicapDistance", 0)
        j_clean = clean_person_name(str(p.get("driver", p.get("jockey", ""))))
        t_clean = clean_person_name(str(p.get("entraineur", "")))

        syn = jt_synergy.get((j_clean, t_clean))
        if syn is None:
            base_j = j_rate.get(j_clean, 36.0 if j_clean in ELITE_DRIVERS else 18.0)
            base_t = t_rate.get(t_clean, 20.0)
            syn = round((base_j + base_t) / 2.0, 1)
        elif j_clean in ELITE_DRIVERS and syn < 32.0:
            syn = 34.0

        try:
            chrono = float(p.get("reductionKilometrique", 0) or 0)
        except Exception:
            chrono = 0.0

        all_horses.append({
            "num": num, "nom": nom, "form": form_pts, "disq": disq,
            "has_class": has_class, "deferre": deferre, "poids": poids,
            "corde": corde, "dist": dist, "syn": syn, "chrono": chrono, "j_clean": j_clean
        })

    valid_chronos = sorted([h['chrono'] for h in all_horses if h['chrono'] > 60000])
    top3_chrono_limit = valid_chronos[min(2, len(valid_chronos) - 1)] if valid_chronos else 0
    valid_weights = [h['poids'] for h in all_horses if h['poids'] > 40]
    avg_weight = (sum(valid_weights) / len(valid_weights)) if valid_weights else 58.0

    # --- تقييم شامل لجميع الخيول بدون أي فلتر كوطة (0% Cote) ---
    for c in all_horses:
        # 1) نقاط الموسيقى والاستقرار الميداني (بحد أقصى 38)
        form_score = min(38.0, c['form'] * 0.95) - (c['disq'] * 5.0)

        # 2) نقاط التناغم البشري من قاعدة البيانات 18K DB (بحد أقصى 36)
        human_score = min(36.0, c['syn'] * 0.75)

        # 3) الجاهزية الميدانية + السرعة القياسية + إنصاف الأرقام الكبيرة (بحد أقصى 26)
        tech_score = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if c['deferre'] == "DEFERRE_QUATRE":
                tech_score += 12.0
                c['tag'] = "D4"
            elif c['deferre'] in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                tech_score += 6.0
                c['tag'] = "D"
            else:
                c['tag'] = "Ferré"
        else:
            c['tag'] = f"{c['poids']}kg"
            if c['poids'] <= avg_weight - 1.5:
                tech_score += 11.0
            if 1 <= c['corde'] <= 5:
                tech_score += 5.0

        if (top3_chrono_limit > 0 and 0 < c['chrono'] <= top3_chrono_limit) or (track_chrono > 0 and 0 < c['chrono'] < track_chrono):
            tech_score += 8.0

        if is_autostart and 1 <= c['num'] <= 6:
            tech_score += 5.0

        # إنصاف الأرقام الكبيرة وخيول الإعاقة +25m في السباقات المزدحمة
        if (len(all_horses) >= 14 or has_handicap) and (c['num'] >= 11 or c['dist'] > min_dist):
            tech_score += 4.5

        total = form_score + human_score + tech_score
        c['field_score'] = round(min(99.0, max(0.0, total)), 1)

    all_horses.sort(key=lambda x: x['field_score'], reverse=True)
    h1 = all_horses[0]

    # --- صائد القنابل التكتيكي (يبحث في بقية المشاركين عن قنبلة سرعتية أو موقعية) ---
    bomb_candidate = None
    best_bomb_score = 0.0

    for o in all_horses[2:]:
        is_elite_driver = (o['j_clean'] in ELITE_DRIVERS) or (o['syn'] >= 28.0)
        reasons = []
        b_score = 0.0

        if discipline in ["ATTELE", "MONTE"]:
            is_fast = (top3_chrono_limit > 0 and 0 < o['chrono'] <= top3_chrono_limit)
            is_good_draw = is_autostart and (1 <= o['num'] <= 6 or o['num'] in (9, 10))
            is_unshod = (o['deferre'] in ("DEFERRE_QUATRE", "DEFERRE_POSTERIEURS", "DEFERRE_ANTERIEURS"))

            if o['has_class'] and ((is_fast and (is_elite_driver or is_good_draw)) or (is_elite_driver and is_good_draw and is_unshod)):
                b_score = (20 if is_fast else 0) + (16 if is_elite_driver else 0) + (12 if is_good_draw else 0) + (10 if is_unshod else 0) + (o['syn'] * 0.4)
                if is_fast: reasons.append("توقيت قياسي خارق")
                if is_elite_driver: reasons.append("سائق نخبة")
                if is_good_draw: reasons.append("انطلاق ذهبي")
        else:
            light_weight = (o['poids'] <= avg_weight - 1.5)
            good_corde = (1 <= o['corde'] <= 5)
            if o['has_class'] and ((light_weight and (good_corde or is_elite_driver)) or (good_corde and is_elite_driver)):
                b_score = (18 if light_weight else 0) + (15 if good_corde else 0) + (15 if is_elite_driver else 0) + (o['syn'] * 0.45)
                if light_weight: reasons.append(f"وزن خفيف ({o['poids']}kg)")
                if good_corde: reasons.append(f"حبل داخلي ({o['corde']})")
                if is_elite_driver: reasons.append("فارس/تناغم قوي")

        if b_score > best_bomb_score:
            best_bomb_score = b_score
            o['bomb_reason'] = " + ".join(reasons) if reasons else "ذاكرة فوز مخفية"
            bomb_candidate = o

    if bomb_candidate and best_bomb_score >= 42.0:
        msg = f"💣 تم التقاط قنبلة تكتيكية رقم {bomb_candidate['num']} — {bomb_candidate['bomb_reason']}!"
        return all_horses, bomb_candidate, msg
    else:
        msg = "⚖️ الفحص الشامل (0% Cote): اختيار أقوى حصانين ميدانياً وبشرياً من جميع المشاركين."
        return all_horses, None, msg
st.title("🏇 المحرك الميداني الشامل + صائد القنابل")
st.caption("فحص جميع المشاركين (0% Cote) + 18K DB + الموسيقى + صائد القنابل التكتيكي")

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

if st.button("🎯 تحليل السباق وإصدار القرار", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    full_info = f"{selected_c.get('conditions', '')} {selected_c.get('parcours', '')} {selected_c.get('libelle', '')}".upper()
    is_autostart = "AUTOSTART" in full_info

    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    if len(active_parts) < 6:
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) — عدد المشاركين قليل.")
        st.stop()

    distances = set(p.get("handicapDistance", 0) for p in active_parts)
    has_handicap = len(distances) > 1

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_smart_db(db_group)
    jt_synergy, j_rate, t_rate, track_chrono = get_track_and_human_dna(df_hist, track_name, discipline)

    ranked, bomb, msg = run_universal_field_engine(
        active_parts, discipline, is_autostart, has_handicap, jt_synergy, j_rate, t_rate, track_chrono
    )

    st.info(msg)
    h1 = ranked[0]

    if bomb:
        if h1['field_score'] < 46.0:
            st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — القاعدة غير مستقرة رغم وجود قنبلة ({h1['num']} - {bomb['num']}).")
        else:
            st.success("✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **Couplé Placé / 2sur4 (قاعدة + قنبلة)**")
            st.markdown(f"## 💣 الثنائي المتفجر: **{h1['num']}  -  {bomb['num']}**")
            st.write(f"• **القاعدة رقم {h1['num']} ({h1['nom']})**: قوة ميدانية **{h1['field_score']}%** | {h1['tag']} | تناغم DB: `{h1['syn']}%`")
            st.write(f"• **القنبلة رقم {bomb['num']} ({bomb['nom']})**: **{bomb['bomb_reason']}** | {bomb['tag']} | تناغم DB: `{bomb['syn']}%`")
    else:
        h2 = ranked[1]
        if h1['field_score'] < 48.0 or h2['field_score'] < 44.0:
            st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — السباق غير واضح (أقرب ثنائي: {h1['num']} - {h2['num']}).")
        else:
            bet_type = "Couplé Placé / 2sur4" if (len(active_parts) >= 14 or has_handicap) else "Couplé Placé / Gagnant"
            st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **{bet_type}**")
            st.markdown(f"## 🎯 الثنائي المختار: **{h1['num']}  -  {h2['num']}**")
            st.write(f"• **رقم {h1['num']} ({h1['nom']})**: قوة ميدانية **{h1['field_score']}%** | {h1['tag']} | تناغم DB: `{h1['syn']}%`")
            st.write(f"• **رقم {h2['num']} ({h2['nom']})**: قوة ميدانية **{h2['field_score']}%** | {h2['tag']} | تناغم DB: `{h2['syn']}%`")
