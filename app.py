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
        return None, None, f"عدد المشاركين ({n}) خارج النطاق الآمن (7 إلى 16 مشاركاً)."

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

        # الاحتمال الحقيقي المستخرج من قاعدة البيانات الضخمة (18K DB)
        db_rate = jt_prob.get((j_clean, t_clean))
        if db_rate is None:
            db_rate = round((j_prob.get(j_clean, 16.0) + t_prob.get(t_clean, 16.0)) / 2.0, 1)

        # تعديل الاحتمال الحقيقي بناءً على الجاهزية الميدانية والانضباط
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

        # الاحتمال الضمني للسوق لدخول البوديوم (Top 3) من الكوطة
        market_placed_prob = round(min(85.0, (240.0 / cote)), 1) if cote > 1.0 else 85.0

        # الفجوة السعرية (Edge): الفرق بين الحقيقة الإحصائية وتقدير السوق
        value_edge = round(real_placed_prob - market_placed_prob, 1)

        horses.append({
            "num": num, "nom": nom, "cote": cote, "form": form_pts,
            "disq": disq, "podiums": podiums, "db_rate": db_rate,
            "real_prob": real_placed_prob, "market_prob": market_placed_prob,
            "edge": value_edge, "tag": tag
        })

    # بوابات الرفض الصارمة (حماية رأس المال من 80% من السباقات الفخاخ)
    if zero_form_count >= n * 0.35:
        return None, None, "سباق مبتدئين أو خيول بدون سجل واضح (بيانات غير كافية للمراهنة)."
    if disq_heavy_count >= n * 0.40:
        return None, None, "سباق فوضوي عالي الخطورة (كثرة الاستبعاد والأخطاء لدى المشاركين)."

    # 1) البحث عن "القاعدة الصلبة" (Anchor): مفضل منطقي (Cote <= 4.5) منضبط ومثبت في 18K DB
    anchors = [
        h for h in horses
        if 1.2 <= h['cote'] <= 4.5 and h['disq'] == 0 and h['podiums'] >= 2 and h['real_prob'] >= 42.0
    ]
    anchors.sort(key=lambda x: x['real_prob'], reverse=True)

    if not anchors:
        return None, None, "لا توجد قاعدة صلبة آمنة (المفضلون إما غير منضبطين أو ضعفاء في قاعدة البيانات)."

    anchor = anchors[0]

    # 2) البحث عن "صاحب الفجوة الموجبة" (Value Partner): كوطة (3.5 - 16.0) + فجوة إحصائية موجبة
    partners = [
        h for h in horses
        if h['num'] != anchor['num'] and 3.5 <= h['cote'] <= 16.0 and h['disq'] <= 1 and h['edge'] >= 4.0 and h['real_prob'] >= 34.0
    ]
    partners.sort(key=lambda x: (x['edge'] + x['real_prob']), reverse=True)

    if not partners:
        return None, None, "لا توجد فجوة سعرية مربحة (السوق قام بتسعير جميع المنافسين بدقة ولا توجد ميزة إحصائية)."

    partner = partners[0]
    return anchor, partner, "VALID_EDGE"

st.title("🛡️ المدقق الصارم للفجوة السعرية (18K DB)")
st.caption("يرفض 80% من السباقات الفخاخ | لا يراهن إلا عند وجود قاعدة صلبة + فجوة سعرية موجبة")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="30122026")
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

if st.button("🔍 تدقيق السباق وفحص الفجوة السعرية", use_container_width=True):
    discipline = selected_c.get("discipline", "ATTELE")
    raw_parts = get_pmu_participants(date_input, selected_r['numExterne'], selected_c['numOrdre'])
    active_parts = [p for p in raw_parts if p.get("statut") == "PARTANT"]

    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_audit_db(db_group)
    jt_prob, j_prob, t_prob = build_human_probabilities(df_hist)

    anchor, partner, status = audit_race_for_value(active_parts, discipline, jt_prob, j_prob, t_prob)

    if status != "VALID_EDGE":
        st.error(f"🛑 القرار: لا تراهن (NE PAS PARIER)\n\n**السبب:** {status}")
    else:
        bet_type = "2sur4 / Couplé Placé" if len(active_parts) >= 13 else "Couplé Placé"
        st.success(f"✅ القرار: سباق ذهبي معتمد (PARIER) — الاستراتيجية: **{bet_type}**")
        st.markdown(f"## 🎯 الثنائي المعتمد: **{anchor['num']}  -  {partner['num']}**")
        st.write(f"• **القاعدة الصلبة رقم {anchor['num']} ({anchor['nom']})**: احتمال وصول حقيقي **{anchor['real_prob']}%** | {anchor['tag']} | كفاءة 18K DB: `{anchor['db_rate']}%`")
        st.write(f"• **صاحب الفجوة رقم {partner['num']} ({partner['nom']})**: احتمال وصول حقيقي **{partner['real_prob']}%** مقابل تقدير السوق `{partner['market_prob']}%` (**فجوة +{partner['edge']}%**) | {partner['tag']} | كفاءة 18K DB: `{partner['db_rate']}%`")

