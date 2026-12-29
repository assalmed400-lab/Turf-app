import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - Smart Money Radar", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

# --- 1. تحميل واستخراج بصمة السرعة والتناغم من 18K DB ---
@st.cache_data
def load_smart_db(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df['is_placed'] = pd.to_numeric(df['is_placed'], errors='coerce').fillna(0)
        df['chrono'] = pd.to_numeric(df['chrono'], errors='coerce').fillna(0)
        return df
    except Exception:
        return pd.DataFrame()

# --- 2. جلب بيانات PMU الحية والمرجعية ---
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

def extract_odds_movement(p):
    # استخراج كوطة الصباح (المرجعية) والكوطة الحية الآن لكشف الأموال الذكية
    direct_obj = p.get("dernierRapportDirect", {}) or {}
    ref_obj = p.get("dernierRapportReference", {}) or {}
    live_c = direct_obj.get("rapport")
    ref_c = ref_obj.get("rapport")
    try:
        live_val = float(live_c) if live_c else 99.0
    except Exception:
        live_val = 99.0
    try:
        ref_val = float(ref_c) if ref_c else live_val
    except Exception:
        ref_val = live_val
    if live_val == 99.0 and ref_val != 99.0:
        live_val = ref_val
    # نسبة التغير: قيمة موجبة تعني انهيار الكوطة (تدفق أموال ذكية!)
    drop_pct = round(((ref_val - live_val) / ref_val) * 100, 1) if ref_val > 1.0 else 0.0
    return live_val, ref_val, drop_pct

# --- 3. تحليل انضباط الحصان ومخاطر السقوط ---
def analyze_stability(musique_str):
    if not musique_str or not isinstance(musique_str, str):
        return 0.0, 0
    clean_m = re.sub(r'\(\d+\)', '', musique_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq = len(re.findall(r'[DART][a-zA-Z]', clean_m[:14]))
    if not places:
        return 0.0, disq
    recent = places[:4]
    weights = [1.5, 1.25, 1.0, 0.8]
    pts_sum = sum((10.0 if p == 1 else (7.5 if p == 2 else (5.5 if p == 3 else (3.0 if p <= 5 else 0.0)))) * weights[i] for i, p in enumerate(recent))
    return round(pts_sum, 1), disq

# --- 4. استخراج التناغم البشري ومعيار السرعة القياسية للمضمار ---
def get_track_and_human_dna(df, track_name, discipline):
    jt_synergy = {}
    j_rate = {}
    t_rate = {}
    track_target_chrono = 0.0

    if df.empty:
        return jt_synergy, j_rate, t_rate, track_target_chrono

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

    # استخراج متوسط السرعة الفائزة في هذا المضمار من قاعدة البيانات
    t_placed = disc_df[(disc_df['hippo'].astype(str).str.upper().str.contains(track_name.upper()[:6], na=False)) & (disc_df['is_placed'] == 1) & (disc_df['chrono'] > 60000)]
    if not t_placed.empty:
        track_target_chrono = float(t_placed['chrono'].median())

    return jt_synergy, j_rate, t_rate, track_target_chrono

# --- 5. خوارزمية القناص: كشف فخ المفضل + تتبع الأموال الذكية ---
def run_smart_money_radar(active_parts, discipline, jt_synergy, j_rate, t_rate, track_chrono):
    pool = []
    for p in active_parts:
        live_c, ref_c, drop_pct = extract_odds_movement(p)
        if not (1.0 < live_c <= 20.0):
            continue

        num = p.get("numPmu")
        nom = p.get("nom", "")
        form_pts, disq = analyze_stability(p.get("musique", ""))
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        driver = str(p.get("driver", p.get("jockey", ""))).upper().strip()
        trainer = str(p.get("entraineur", "")).upper().strip()

        syn = jt_synergy.get((driver, trainer))
        if syn is None:
            syn = (j_rate.get(driver, 18.0) + t_rate.get(trainer, 18.0)) / 2.0

        try:
            chrono = float(p.get("reductionKilometrique", 0) or 0)
        except Exception:
            chrono = 0.0

        pool.append({
            "num": num, "nom": nom, "cote": live_c, "ref_cote": ref_c,
            "drop_pct": drop_pct, "form": form_pts, "disq": disq,
            "deferre": deferre, "poids": poids, "syn": syn, "chrono": chrono
        })

    pool.sort(key=lambda x: x['cote'])
    top7 = pool[:7]

    if len(top7) < 4:
        return [], "LOCKDOWN", "سباق عشوائي (أقل من 4 خيول كوطتها تحت 20)."

    # فحص المفضل الأول: هل هو "مفضل فخ"؟ (كثرة الأخطاء + ارتفاع كوطته)
    fav1 = top7[0]
    fav1_is_trap = (fav1['disq'] >= 2 and fav1['drop_pct'] < -5.0) or (fav1['disq'] >= 3)

    for c in top7:
        # 1) نقاط الكوطة الأساسية (بحد أقصى 24)
        base_cote = max(4.0, 26.0 - (c['cote'] * 1.1))

        # 2) مكافأة الأموال الذكية (انهيار الكوطة = ضخ أموال من المقربين!)
        smart_money_bonus = 0.0
        if c['drop_pct'] >= 15.0:
            smart_money_bonus = 16.0
            c['signal'] = f"🔥 أموال ذكية (-{c['drop_pct']}%)"
        elif c['drop_pct'] >= 7.0:
            smart_money_bonus = 9.0
            c['signal'] = f"📈 دعم قوي (-{c['drop_pct']}%)"
        elif c['drop_pct'] <= -12.0:
            smart_money_bonus = -10.0
            c['signal'] = f"⚠️ تراجع ({abs(c['drop_pct'])}%)"
        else:
            c['signal'] = "مستقر"

        # 3) نقاط التناغم البشري (18K DB) والموسيقى
        human_pts = min(28.0, c['syn'] * 0.58)
        form_pts = min(24.0, c['form'] * 0.6) - (c['disq'] * 4.5)

        # 4) الجاهزية الميدانية + كسر السرعة القياسية للمضمار
        tech_pts = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if c['deferre'] == "DEFERRE_QUATRE":
                tech_pts += 9.0
                c['tag'] = "D4"
            elif c['deferre'] in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                tech_pts += 4.5
                c['tag'] = "D"
            else:
                c['tag'] = "Ferré"
        else:
            c['tag'] = f"{c['poids']}kg"
            if c['poids'] <= 56.0:
                tech_pts += 8.0

        if track_chrono > 0 and 0 < c['chrono'] < track_chrono:
            tech_pts += 6.0  # أسرع من معيار المضمار التاريخي

        # عقوبة الفخ للمفضل الأول غير المنضبط
        trap_penalty = -22.0 if (c['num'] == fav1['num'] and fav1_is_trap) else 0.0

        score = base_cote + smart_money_bonus + human_pts + form_pts + tech_pts + trap_penalty
        c['radar_score'] = round(min(99.0, max(0.0, score)), 1)

    top7.sort(key=lambda x: x['radar_score'], reverse=True)

    # تحديد وضع التشغيل
    has_smart_money = any(c['drop_pct'] >= 10.0 for c in top7[:3])
    if fav1_is_trap:
        mode = "FAVORITE_TRAP"
        msg = f"🚨 تم رصد فخ في المفضل الأول رقم {fav1['num']} (أخطاء متكررة/تراجع كوطة) -> تحويل الرهان إلى الورثة الأقوى!"
    elif has_smart_money:
        mode = "SNIPER_MODE"
        msg = "🎯 وضع القناص: رصد تدفق أموال ذكية (انهيار مفاجئ في الكوطة) متطابق مع تناغم 18K DB!"
    else:
        mode = "STANDARD"
        msg = "⚖️ وضع التوازن المنطقي: اختيار أقوى حصانين فنياً وبشرياً داخل النخبة (Cote ≤ 20)."

    return top7, mode, msg

# --- 6. واجهة التطبيق وعرض الإشارات الحية ---
st.title("📡 رادار الأموال الذكية وكاشف الفخاخ")
st.caption("مقارنة كوطة الصباح vs الحية + بصمة 18K DB + اغتيال المفضلين المزيفين")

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

if st.button("🛰️ مسح السوق واستخراج الثنائي الذهبي", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    if len(active_parts) < 6:
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) — عدد المشاركين قليل.")
        st.stop()

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_smart_db(db_group)
    jt_synergy, j_rate, t_rate, track_chrono = get_track_and_human_dna(df_hist, track_name, discipline)

    ranked, mode, msg = run_smart_money_radar(active_parts, discipline, jt_synergy, j_rate, t_rate, track_chrono)

    if mode == "LOCKDOWN" or len(ranked) < 2:
        st.error(f"🛑 القرار النهائي: لا تراهن (NE PAS PARIER) — {msg}")
        st.stop()

    st.info(msg)
    h1, h2 = ranked[0], ranked[1]

    if h1['radar_score'] < 48.0 or h2['radar_score'] < 45.0:
        st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — إشارات السوق ضعيفة (أقرب ثنائي: {h1['num']} - {h2['num']}).")
    else:
        bet_type = "Couplé Placé / 2sur4" if len(active_parts) >= 14 else "Couplé Placé / Gagnant"
        st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **{bet_type}**")
        st.markdown(f"## 🎯 الثنائي المختار: **{h1['num']}  -  {h2['num']}**")
        st.write(f"• **رقم {h1['num']} ({h1['nom']})**: كوطة `{h1['cote']}` (صباحاً `{h1['ref_cote']}`) | **{h1['signal']}** | قوة الرادار: **{h1['radar_score']}%** | {h1['tag']} | تناغم DB: `{h1['syn']}%`")
        st.write(f"• **رقم {h2['num']} ({h2['nom']})**: كوطة `{h2['cote']}` (صباحاً `{h2['ref_cote']}`) | **{h2['signal']}** | قوة الرادار: **{h2['radar_score']}%** | {h2['tag']} | تناغم DB: `{h2['syn']}%`")

    with st.expander("📊 رادار النخبة الكامل (تحليل الكوطة الصباحية vs الحية)"):
        table_data = [
            {
                "الرقم": c['num'],
                "الحصان": c['nom'],
                "صباحاً": c['ref_cote'],
                "الآن": c['cote'],
                "حركة المال": c['signal'],
                "قوة الرادار %": c['radar_score'],
                "تناغم DB %": c['syn']
            }
            for c in ranked
        ]
        st.dataframe(table_data, use_container_width=True, hide_index=True)

