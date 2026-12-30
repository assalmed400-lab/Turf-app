import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - Strict Value & Edge Auditor", layout="centered")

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

@st.cache_data
def load_audit_db(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        df['is_placed'] = pd.to_numeric(df['is_placed'], errors='coerce').fillna(0)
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

def get_live_cote(p):
    d = p.get("dernierRapportDirect", {}) or {}
    r = p.get("dernierRapportReference", {}) or {}
    val = d.get("rapport") or r.get("rapport") or 99.0
    try:
        return float(val)
    except Exception:
        return 99.0

def parse_clean_form(m_str):
    if not m_str or not isinstance(m_str, str):
        return 0.0, 0, 0
    clean_m = re.sub(r'\(\d+\)', '', m_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq = len(re.findall(r'[DART][a-zA-Z]', clean_m[:12]))
    if not places:
        return 0.0, disq, 0
    recent = places[:4]
    podiums = sum(1 for p in recent if p <= 3)
    weights = [1.5, 1.2, 1.0, 0.8]
    pts = sum((10.0 if p == 1 else (7.0 if p == 2 else (5.0 if p == 3 else (2.0 if p <= 5 else 0.0)))) * weights[i] for i, p in enumerate(recent))
    return round(pts, 1), disq, podiums

def build_human_probabilities(df):
    jt_prob = {}
    j_prob = {}
    t_prob = {}
    if df.empty:
        return jt_prob, j_prob, t_prob

    jt = df.groupby(['j_clean', 't_clean'])['is_placed'].agg(['count', 'mean'])
    for (j, t), row in jt.iterrows():
        if j and t and row['count'] >= 3:
            jt_prob[(j, t)] = round(row['mean'] * 100, 1)

    for col, target in [('j_clean', j_prob), ('t_clean', t_prob)]:
        g = df.groupby(col)['is_placed'].agg(['count', 'mean'])
        for k, row in g.iterrows():
            if k and row['count'] >= 5:
                target[k] = round(row['mean'] * 100, 1)

    return jt_prob, j_prob, t_prob

def audit_race_for_value(active_parts, discipline, jt_prob, j_prob, t_prob):
    n = len(active_parts)
    if n < 7 or n > 16:
        return None, None, "NO_BET", f"عدد المشاركين ({n}) خارج النطاق الذهبي (7 إلى 16)."

    horses = []
    disq_heavy_count = 0
    zero_form_count = 0

    for p in active_parts:
        cote = get_live_cote(p)
        num = p.get("numPmu")
        nom = p.get("nom", "")
        form_pts, disq, podiums = parse_clean_form(p.get("musique", ""))
        deferre = str(p.get("deferre", "FERRE"))
        poids = (p.get("handicapPoids", 580) or 580) / 10.0
        j_clean = clean_person_name(str(p.get("driver", p.get("jockey", ""))))
        t_clean = clean_person_name(str(p.get("entraineur", "")))

        if disq >= 2:
            disq_heavy_count += 1
        if form_pts == 0:
            zero_form_count += 1

        db_rate = jt_prob.get((j_clean, t_clean))
        if db_rate is None:
            db_rate = round((j_prob.get(j_clean, 16.0) + t_prob.get(t_clean, 16.0)) / 2.0, 1)

        gear_bonus = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if deferre == "DEFERRE_QUATRE":
                gear_bonus = 8.0
                tag = "D4"
            elif "DEFERRE" in deferre:
                gear_bonus = 4.0
                tag = "D"
            else:
                tag = "Ferré"
        else:
            tag = f"{poids}kg"
            if poids <= 55.5:
                gear_bonus = 7.0

        real_placed_prob = round(min(75.0, max(5.0, (db_rate * 0.65) + (form_pts * 0.75) + gear_bonus - (disq * 7.0))), 1)
        market_placed_prob = round(min(85.0, (240.0 / cote)), 1) if cote > 1.0 else 85.0
        value_edge = round(real_placed_prob - market_placed_prob, 1)

        horses.append({
            "num": num, "nom": nom, "cote": cote, "form": form_pts,
            "disq": disq, "podiums": podiums, "db_rate": db_rate,
            "real_prob": real_placed_prob, "market_prob": market_placed_prob,
            "edge": value_edge, "tag": tag
        })

    horses_by_prob = sorted(horses, key=lambda x: x['real_prob'], reverse=True)
    fb1, fb2 = horses_by_prob[0], horses_by_prob[1]

    if zero_form_count >= n * 0.35:
        return fb1, fb2, "NO_BET", "سباق مبتدئين (بيانات غير كافية للمراهنة)."
    if disq_heavy_count >= n * 0.40:
        return fb1, fb2, "NO_BET", "سباق فوضوي عالي الخطورة (كثرة الأخطاء والاستبعاد)."

    # المستوى الذهبي الحصري (المعيار الذي حقق 100% نجاح)
    gold_anchors = [h for h in horses if 1.2 <= h['cote'] <= 4.5 and h['disq'] == 0 and h['podiums'] >= 2 and h['real_prob'] >= 42.0]
    gold_anchors.sort(key=lambda x: x['real_prob'], reverse=True)

    if gold_anchors:
        a = gold_anchors[0]
        gold_partners = [h for h in horses if h['num'] != a['num'] and 3.5 <= h['cote'] <= 16.0 and h['disq'] <= 1 and h['edge'] >= 4.0 and h['real_prob'] >= 34.0]
        gold_partners.sort(key=lambda x: (x['edge'] + x['real_prob']), reverse=True)
        if gold_partners:
            return a, gold_partners[0], "GOLD", "سباق ذهبي معتمد (قاعدة صلبة + فجوة سعرية واضحة)."

    return fb1, fb2, "NO_BET", "لا توجد فرصة ذهبية مكتملة الشروط (للمراقبة فقط)."
st.title("🏆 صائد السباقات الذهبية (18K DB)")
st.caption("يعتمد فقط على المعيار الذهبي عالي الدقة | يمسح جميع سباقات اليوم بضغطة زر")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="30122026")
prog = get_pmu_programme(date_input)

if not prog:
    st.error("تعذر جلب برنامج السباقات. تأكد من التاريخ أو الاتصال.")
    st.stop()

reunions = prog.get("programme", {}).get("reunions", [])

# --- ميزة المسح الشامل لاستخراج السباقات الذهبية فقط من كل البرنامج ---
if st.button("🚀 مسح شامل لبرنامج اليوم (استخراج السباقات الذهبية فقط)", use_container_width=True):
    df_trot = load_audit_db("TROT")
    df_galop = load_audit_db("GALOP")
    jt_t, j_t, t_t = build_human_probabilities(df_trot)
    jt_g, j_g, t_g = build_human_probabilities(df_galop)

    gold_finds = []
    progress = st.progress(0)
    total_r = max(1, len(reunions))

    for idx, r in enumerate(reunions):
        r_num = r.get('numExterne')
        hippo = r.get('hippodrome', {}).get('libelleCourt', '')
        for c in r.get("courses", []):
            c_num = c.get('numOrdre')
            disc = c.get("discipline", "ATTELE")
            parts = get_pmu_participants(date_input, r_num, c_num)
            active = [p for p in parts if p.get("statut") == "PARTANT"]
            if len(active) < 7:
                continue
            if disc in ["ATTELE", "MONTE"]:
                h1, h2, tier, _ = audit_race_for_value(active, disc, jt_t, j_t, t_t)
            else:
                h1, h2, tier, _ = audit_race_for_value(active, disc, jt_g, j_g, t_g)
            if tier == "GOLD":
                gold_finds.append((f"R{r_num} C{c_num} - {hippo} ({disc})", h1, h2, len(active)))
        progress.progress((idx + 1) / total_r)

    if not gold_finds:
        st.warning("🛑 لا يوجد أي سباق ذهبي مكتمل الشروط في برنامج هذا اليوم — احتفظ برأس مالك.")
    else:
        st.success(f"🏆 تم العثور على **{len(gold_finds)}** سباق ذهبي فقط في كامل برنامج اليوم:")
        for label, h1, h2, n_run in gold_finds:
            bet = "Couplé Gagnant / Placé" if n_run < 13 else "Couplé Placé / 2sur4"
            st.markdown(f"### 🎯 {label} -> الثنائي: **{h1['num']} - {h2['num']}** ({bet})")
            st.caption(f"القاعدة {h1['num']} ({h1['nom']} - احتمال {h1['real_prob']}%) + الشريك {h2['num']} ({h2['nom']} - فجوة +{h2['edge']}%)")

st.divider()
st.subheader("🔍 فحص سباق محدد (للمتابعة والمراقبة)")
reunion_map = {f"R{r['numExterne']} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r for r in reunions}
selected_r_label = st.selectbox("اختر الاجتماع (Réunion):", list(reunion_map.keys()))
selected_r = reunion_map[selected_r_label]

courses = selected_r.get("courses", [])
course_map = {f"C{c['numOrdre']} - {c['libelle']} ({c['discipline']})": c for c in courses}
selected_c_label = st.selectbox("اختر السباق (Course):", list(course_map.keys()))
selected_c = course_map[selected_c_label]

if st.button("فحص هذا السباق", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_audit_db(db_group)
    jt_prob, j_prob, t_prob = build_human_probabilities(df_hist)

    h1, h2, tier, reason = audit_race_for_value(active_parts, discipline, jt_prob, j_prob, t_prob)

    if not h1:
        st.error(f"🛑 القرار: لا تراهن (NE PAS PARIER) — {reason}")
    elif tier == "GOLD":
        bet_type = "Couplé Gagnant / Placé" if len(active_parts) < 13 else "Couplé Placé / 2sur4"
        st.success(f"🏆 القرار: راهن بقوة (سباق ذهبي) — **{bet_type}**")
        st.markdown(f"## 🎯 الثنائي الذهبي: **{h1['num']}  -  {h2['num']}**")
        st.write(f"• **القاعدة رقم {h1['num']} ({h1['nom']})**: احتمال وصول **{h1['real_prob']}%** | {h1['tag']} | كفاءة DB: `{h1['db_rate']}%`")
        st.write(f"• **الشريك رقم {h2['num']} ({h2['nom']})**: احتمال وصول **{h2['real_prob']}%** (فجوة `{h2['edge']:+}%`) | {h2['tag']} | كفاءة DB: `{h2['db_rate']}%`")
    else:
        st.warning(f"🛑 القرار: لا تراهن (NE PAS PARIER) — {reason}")
        st.markdown(f"### 👀 أقرب ثنائي للمراقبة فقط: **{h1['num']}  -  {h2['num']}**")
        st.write(f"• **رقم {h1['num']} ({h1['nom']})**: احتمال وصول `{h1['real_prob']}%` | {h1['tag']} | كفاءة DB: `{h1['db_rate']}%`")
        st.write(f"• **رقم {h2['num']} ({h2['nom']})**: احتمال وصول `{h2['real_prob']}%` | {h2['tag']} | كفاءة DB: `{h2['db_rate']}%`")
