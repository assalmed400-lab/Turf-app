import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - Pure Field & Bomb Hunter", layout="centered")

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

def extract_odds_movement(p):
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
    drop_pct = round(((ref_val - live_val) / ref_val) * 100, 1) if ref_val > 1.0 else 0.0
    return live_val, ref_val, drop_pct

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

def run_pure_field_and_bomb_hunter(active_parts, discipline, is_autostart, jt_synergy, j_rate, t_rate, track_chrono):
    all_horses = []
    for p in active_parts:
        live_c, ref_c, drop_pct = extract_odds_movement(p)
        if live_c <= 1.0:
            continue

        num = p.get("numPmu")
        nom = p.get("nom", "")
        form_pts, disq, has_class = analyze_stability(p.get("musique", ""))
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        corde = p.get("placeCorde", 99) or 99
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

        if drop_pct >= 12.0:
            sig = f"هبطت (-{drop_pct}%)"
        elif drop_pct <= -12.0:
            sig = f"ارتفعت (+{abs(drop_pct)}%)"
        else:
            sig = "مستقرة"

        all_horses.append({
            "num": num, "nom": nom, "cote": live_c, "ref_cote": ref_c,
            "signal": sig, "form": form_pts, "disq": disq,
            "has_class": has_class, "deferre": deferre, "poids": poids,
            "corde": corde, "syn": syn, "chrono": chrono, "j_clean": j_clean
        })

    valid_chronos = sorted([h['chrono'] for h in all_horses if h['chrono'] > 60000])
    top3_chrono_limit = valid_chronos[min(2, len(valid_chronos) - 1)] if valid_chronos else 0
    valid_weights = [h['poids'] for h in all_horses if h['poids'] > 40]
    avg_weight = (sum(valid_weights) / len(valid_weights)) if valid_weights else 58.0

    # --- المرحلة 1: نخبة المفضلين (Cote <= 20) ---
    elite_pool = [h for h in all_horses if h['cote'] <= 20.0]
    elite_pool.sort(key=lambda x: x['cote'])
    top7 = elite_pool[:7]

    if len(top7) < 4:
        return [], None, "LOCKDOWN", "سباق مفتوح جداً (أقل من 4 خيول كوطتها تحت 20)."

    fav1 = top7[0]
    fav1_is_trap = (fav1['disq'] >= 3) or (fav1['disq'] >= 2 and fav1['form'] < 12.0)

    for c in top7:
        if c['cote'] <= 2.5:
            base_cote = 32.0
        elif c['cote'] <= 5.0:
            base_cote = 27.0
        else:
            base_cote = max(5.0, 26.0 - (c['cote'] * 1.05))

        human_pts = min(30.0, c['syn'] * 0.62)
        form_pts = min(26.0, c['form'] * 0.68) - (c['disq'] * 4.5)

        tech_pts = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if c['deferre'] == "DEFERRE_QUATRE":
                tech_pts += 10.0
                c['tag'] = "D4"
            elif c['deferre'] in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                tech_pts += 5.0
                c['tag'] = "D"
            else:
                c['tag'] = "Ferré"
        else:
            c['tag'] = f"{c['poids']}kg"
            if c['poids'] <= avg_weight - 1.5:
                tech_pts += 9.0
            if 1 <= c['corde'] <= 5:
                tech_pts += 4.0

        if (top3_chrono_limit > 0 and 0 < c['chrono'] <= top3_chrono_limit) or (track_chrono > 0 and 0 < c['chrono'] < track_chrono):
            tech_pts += 6.0

        if is_autostart and 1 <= c['num'] <= 6:
            tech_pts += 4.0

        trap_pen = -20.0 if (c['num'] == fav1['num'] and fav1_is_trap) else 0.0
        score = base_cote + human_pts + form_pts + tech_pts + trap_pen
        c['radar_score'] = round(min(99.0, max(0.0, score)), 1)

    top7.sort(key=lambda x: x['radar_score'], reverse=True)

    # --- المرحلة 2: صائد القنابل الشامل (يدعم TROT و GALOP) ---
    bomb_candidate = None
    outsiders = [h for h in all_horses if 20.0 < h['cote'] <= 75.0]
    best_bomb_score = 0

    for o in outsiders:
        is_elite_driver = (o['j_clean'] in ELITE_DRIVERS) or (o['syn'] >= 26.0)
        reasons = []
        b_score = 0.0

        if discipline in ["ATTELE", "MONTE"]:
            is_fast = (top3_chrono_limit > 0 and 0 < o['chrono'] <= top3_chrono_limit)
            is_good_draw = is_autostart and (1 <= o['num'] <= 6 or o['num'] in (9, 10))
            is_unshod = (o['deferre'] in ("DEFERRE_QUATRE", "DEFERRE_POSTERIEURS", "DEFERRE_ANTERIEURS"))

            if o['has_class'] and ((is_fast and (is_elite_driver or is_good_draw)) or (is_elite_driver and is_good_draw and is_unshod)):
                b_score = (20 if is_fast else 0) + (16 if is_elite_driver else 0) + (12 if is_good_draw else 0) + (10 if is_unshod else 0) + (o['syn'] * 0.4)
                o['tag'] = "D4/D" if is_unshod else "Ferré"
                if is_fast: reasons.append("توقيت قياسي خارق")
                if is_elite_driver: reasons.append("سائق نخبة")
                if is_good_draw: reasons.append("انطلاق ذهبي")
        else:
            # منطق صائد القنابل في سباقات الـ GALOP (الوزن الخفيف + الحبل الداخلي + ذاكرة الفوز + تناغم DB)
            light_weight = (o['poids'] <= avg_weight - 1.5)
            good_corde = (1 <= o['corde'] <= 5)
            o['tag'] = f"{o['poids']}kg"

            if o['has_class'] and ((light_weight and (good_corde or is_elite_driver)) or (good_corde and is_elite_driver)):
                b_score = (18 if light_weight else 0) + (15 if good_corde else 0) + (15 if is_elite_driver else 0) + (o['syn'] * 0.45)
                if light_weight: reasons.append(f"وزن خفيف ({o['poids']}kg)")
                if good_corde: reasons.append(f"حبل داخلي ({o['corde']})")
                if is_elite_driver: reasons.append("فارس/تناغم قوي")

        if b_score > best_bomb_score:
            best_bomb_score = b_score
            o['bomb_reason'] = " + ".join(reasons) if reasons else "ذاكرة فوز مخفية"
            bomb_candidate = o

    if bomb_candidate and best_bomb_score >= 40.0:
        mode = "BOMB_HUNTER"
        msg = f"💣 تم التقاط قنبلة تكتيكية رقم {bomb_candidate['num']} (كوطة {bomb_candidate['cote']}) — {bomb_candidate['bomb_reason']}!"
    elif fav1_is_trap:
        mode = "FAVORITE_TRAP"
        msg = f"🚨 تم رصد فخ ميداني في المفضل الأول رقم {fav1['num']} (أخطاء متكررة) -> تحويل الرهان إلى الورثة الأقوى!"
    else:
        mode = "STANDARD"
        msg = "⚖️ التقييم الميداني النقي: أقوى حصانين فنياً وبشرياً داخل النخبة (Cote ≤ 20)."

    return top7, bomb_candidate if mode == "BOMB_HUNTER" else None, mode, msg
st.title("🏇 مصفاة النخبة + صائد القنابل")
st.caption("تقييم ميداني نقي (18K DB + الموسيقى + D4 + Autostart) بدون تضليل حركة السوق")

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

if st.button("🎯 تحليل المفضلين وصيد القنابل", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    # كشف Autostart من جميع الحقول الممكنة
    full_info = f"{selected_c.get('conditions', '')} {selected_c.get('parcours', '')} {selected_c.get('libelle', '')}".upper()
    is_autostart = "AUTOSTART" in full_info

    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    if len(active_parts) < 6:
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) — عدد المشاركين قليل.")
        st.stop()

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_smart_db(db_group)
    jt_synergy, j_rate, t_rate, track_chrono = get_track_and_human_dna(df_hist, track_name, discipline)

    ranked, bomb, mode, msg = run_pure_field_and_bomb_hunter(
        active_parts, discipline, is_autostart, jt_synergy, j_rate, t_rate, track_chrono
    )

    if mode == "LOCKDOWN" or len(ranked) < 2:
        st.error(f"🛑 القرار النهائي: لا تراهن (NE PAS PARIER) — {msg}")
        st.stop()

    st.info(msg)
    h1 = ranked[0]

    if bomb:
        if h1['radar_score'] < 46.0:
            st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — القاعدة غير مستقرة رغم وجود قنبلة ({h1['num']} - {bomb['num']}).")
        else:
            st.success("✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **Couplé Placé / 2sur4 (قاعدة + قنبلة)**")
            st.markdown(f"## 💣 الثنائي المتفجر: **{h1['num']}  -  {bomb['num']}**")
            st.write(f"• **القاعدة رقم {h1['num']} ({h1['nom']})**: كوطة `{h1['cote']}` | قوة ميدانية: **{h1['radar_score']}%** | {h1['tag']} | تناغم DB: `{h1['syn']}%`")
            st.write(f"• **القنبلة رقم {bomb['num']} ({bomb['nom']})**: كوطة **`{bomb['cote']}`** | **{bomb['bomb_reason']}** | {bomb['tag']} | تناغم DB: `{bomb['syn']}%`")
    else:
        h2 = ranked[1]
        if h1['radar_score'] < 48.0 or h2['radar_score'] < 45.0:
            st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — السباق غير واضح (أقرب ثنائي: {h1['num']} - {h2['num']}).")
        else:
            bet_type = "Couplé Placé / 2sur4" if len(active_parts) >= 14 else "Couplé Placé / Gagnant"
            st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — الاستراتيجية: **{bet_type}**")
            st.markdown(f"## 🎯 الثنائي المختار: **{h1['num']}  -  {h2['num']}**")
            st.write(f"• **رقم {h1['num']} ({h1['nom']})**: كوطة `{h1['cote']}` | قوة ميدانية: **{h1['radar_score']}%** | {h1['tag']} | تناغم DB: `{h1['syn']}%`")
            st.write(f"• **رقم {h2['num']} ({h2['nom']})**: كوطة `{h2['cote']}` | قوة ميدانية: **{h2['radar_score']}%** | {h2['tag']} | تناغم DB: `{h2['syn']}%`")

    with st.expander("📊 ترتيب نخبة المفضلين (Cote ≤ 20)"):
        table_data = [
            {
                "الرقم": c['num'],
                "الحصان": c['nom'],
                "الكوطة": c['cote'],
                "حركة السوق": c['signal'],
                "القوة الميدانية %": c['radar_score'],
                "الجاهزية": c['tag'],
                "تناغم DB %": c['syn']
            }
            for c in ranked
        ]
        st.dataframe(table_data, use_container_width=True, hide_index=True)
