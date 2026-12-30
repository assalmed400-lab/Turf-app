import streamlit as st
import pandas as pd
import requests
import re

st.set_page_config(page_title="Turf AI - 3-Horse Fortress", layout="centered")
import os
for f in ["trot_history.csv", "galop_history.csv"]:
    if os.path.exists(f):
        st.sidebar.success(f"✅ {f}: موجود ({os.path.getsize(f)//1024} KB)")
    else:
        st.sidebar.error(f"❌ {f}: غير موجود في المسار الرئيسي!")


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
def load_fortress_db(discipline_group):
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

def parse_form_metrics(m_str):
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
    pts = sum((10.0 if p == 1 else (7.0 if p == 2 else (5.0 if p == 3 else (2.5 if p <= 5 else 0.0)))) * weights[i] for i, p in enumerate(recent))
    return round(pts, 1), disq, podiums
def get_human_efficiency(df):
    jt_eff = {}
    j_eff = {}
    t_eff = {}
    if df.empty:
        return jt_eff, j_eff, t_eff

    jt = df.groupby(['j_clean', 't_clean'])['is_placed'].agg(['count', 'mean'])
    for (j, t), row in jt.iterrows():
        if j and t and row['count'] >= 2:
            jt_eff[(j, t)] = round(row['mean'] * 100, 1)

    for col, target in [('j_clean', j_eff), ('t_clean', t_eff)]:
        g = df.groupby(col)['is_placed'].agg(['count', 'mean'])
        for k, row in g.iterrows():
            if k and row['count'] >= 4:
                target[k] = round(row['mean'] * 100, 1)

    return jt_eff, j_eff, t_eff

def analyze_fortress_trio(active_parts, discipline, jt_eff, j_eff, t_eff):
    n = len(active_parts)
    if n < 8 or n > 15:
        return [], "NO_BET", f"عدد المشاركين ({n}) غير مثالي (النطاق الآمن بين 8 و 15 مشاركاً)."

    horses = []
    disq_count_total = 0
    unraced_count = 0

    for p in active_parts:
        cote = get_live_cote(p)
        num = p.get("numPmu")
        nom = p.get("nom", "")
        form_pts, disq, podiums = parse_form_metrics(p.get("musique", ""))
        deferre = str(p.get("deferre", "FERRE"))
        poids = (p.get("handicapPoids", 580) or 580) / 10.0
        j_clean = clean_person_name(str(p.get("driver", p.get("jockey", ""))))
        t_clean = clean_person_name(str(p.get("entraineur", "")))

        if disq >= 2:
            disq_count_total += 1
        if form_pts == 0:
            unraced_count += 1

        db_rate = jt_eff.get((j_clean, t_clean))
        if db_rate is None:
            bj = j_eff.get(j_clean, 34.0 if j_clean in ELITE_DRIVERS else 17.0)
            bt = t_eff.get(t_clean, 18.0)
            db_rate = round((bj + bt) / 2.0, 1)

        # 1) وزن إجماع السوق الحقيقي (لا نعاند الكوطة أبداً - بحد أقصى 40 نقطة)
        if cote <= 2.2:
            market_pts = 40.0
        elif cote <= 3.5:
            market_pts = 35.0
        elif cote <= 5.5:
            market_pts = 28.0
        elif cote <= 9.0:
            market_pts = 20.0
        elif cote <= 15.0:
            market_pts = 12.0
        else:
            market_pts = 3.0

        # 2) وزن الموسيقى والانضباط (بحد أقصى 28 نقطة)
        form_score = min(28.0, form_pts * 0.72) - (disq * 6.5)

        # 3) وزن الكفاءة البشرية 18K DB (بحد أقصى 22 نقطة)
        human_score = min(22.0, db_rate * 0.45)

        # 4) وزن الجاهزية الميدانية D4 / الوزن (بحد أقصى 10 نقاط)
        gear_score = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if deferre == "DEFERRE_QUATRE":
                gear_score = 10.0
                tag = "D4"
            elif "DEFERRE" in deferre:
                gear_score = 5.0
                tag = "D"
            else:
                tag = "Ferré"
        else:
            tag = f"{poids}kg"
            if poids <= 56.0:
                gear_score = 8.0

        total_score = round(min(99.0, max(0.0, market_pts + form_score + human_score + gear_score)), 1)

        horses.append({
            "num": num, "nom": nom, "cote": cote, "score": total_score,
            "disq": disq, "podiums": podiums, "db_rate": db_rate, "tag": tag
        })

    horses.sort(key=lambda x: x['score'], reverse=True)
    top3 = horses[:3]
    fourth = horses[3]

    # بوابات الأمان للسباق السهل والواضح
    if unraced_count >= n * 0.30:
        return top3, "NO_BET", "سباق مبتدئين أو قليل الخبرة (للمراقبة فقط)."
    if disq_count_total >= n * 0.38:
        return top3, "NO_BET", "سباق فوضوي كثير الاستبعاد (للمراقبة فقط)."

    # شرط الاعتماد الذهبي للنواة الثلاثية:
    # 1) جميع الخيول الثلاثة كوطتها منطقية (<= 14.0) ومنضبطة (disq <= 1)
    # 2) نقاط الثلاثي عالية ومفصولة بوضوح عن الحصان الرابع
    all_disciplined = all(h['disq'] <= 1 and h['cote'] <= 14.0 for h in top3)
    strong_core = (top3[0]['score'] >= 68.0 and top3[1]['score'] >= 58.0 and top3[2]['score'] >= 50.0)
    clear_gap = (top3[2]['score'] - fourth['score']) >= 3.5

    if all_disciplined and strong_core and clear_gap:
        return top3, "GOLD", "سباق محكم السيطرة: الثلاثي الأقوى متفوق بوضوح على بقية المشاركين!"

    return top3, "NO_BET", "التقارب شديد بين المنافسين (للمراقبة فقط — لا تخاطر)."
st.title("🏰 النواة الثلاثية المحصنة (3-Horse Fortress)")
st.caption("دمج إجماع السوق + 18K DB + الموسيقى | استراتيجية 2sur4 و Couplé Placé المضمونة")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="30122026")
prog = get_pmu_programme(date_input)

if not prog:
    st.error("تعذر جلب برنامج السباقات. تأكد من التاريخ أو الاتصال.")
    st.stop()

reunions = prog.get("programme", {}).get("reunions", [])

# --- زر المسح الشامل لبرنامج اليوم لاستخراج السباقات الذهبية فقط ---
if st.button("🚀 مسح شامل لليوم (استخراج سباقات النواة الذهبية فقط)", use_container_width=True):
    df_trot = load_fortress_db("TROT")
    df_galop = load_fortress_db("GALOP")
    jt_t, j_t, t_t = get_human_efficiency(df_trot)
    jt_g, j_g, t_g = get_human_efficiency(df_galop)

    gold_races = []
    bar = st.progress(0)
    total_r = max(1, len(reunions))

    for idx, r in enumerate(reunions):
        r_num = r.get('numExterne')
        hippo = r.get('hippodrome', {}).get('libelleCourt', '')
        for c in r.get("courses", []):
            c_num = c.get('numOrdre')
            disc = c.get("discipline", "ATTELE")
            parts = get_pmu_participants(date_input, r_num, c_num)
            active = [p for p in parts if p.get("statut") == "PARTANT"]
            if len(active) < 8:
                continue
            if disc in ["ATTELE", "MONTE"]:
                trio, status, _ = analyze_fortress_trio(active, disc, jt_t, j_t, t_t)
            else:
                trio, status, _ = analyze_fortress_trio(active, disc, jt_g, j_g, t_g)
            if status == "GOLD":
                gold_races.append((f"R{r_num} C{c_num} - {hippo} ({disc})", trio, len(active)))
        bar.progress((idx + 1) / total_r)

    if not gold_races:
        st.warning("🛑 لا يوجد أي سباق ذهبي مكتمل الشروط اليوم — احتفظ برأس مالك.")
    else:
        st.success(f"🏆 تم اصطياد **{len(gold_races)}** سباق ذهبي محكم في برنامج اليوم:")
        for title, trio, n_run in gold_races:
            nums = f"{trio[0]['num']} - {trio[1]['num']} - {trio[2]['num']}"
            strat = "2sur4 (3 خيول) أو Couplé Placé Combiné" if n_run >= 10 else "Couplé Placé Combiné (3 خيول)"
            st.markdown(f"### 🎯 {title} -> الثلاثي: **{nums}**")
            st.caption(f"الاستراتيجية: {strat} | كوطات الثلاثي: ({trio[0]['cote']} / {trio[1]['cote']} / {trio[2]['cote']})")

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
    df_hist = load_fortress_db(db_group)
    jt_eff, j_eff, t_eff = get_human_efficiency(df_hist)

    trio, status, reason = analyze_fortress_trio(active_parts, discipline, jt_eff, j_eff, t_eff)

    if not trio:
        st.error(f"🛑 القرار: لا تراهن (NE PAS PARIER) — {reason}")
    elif status == "GOLD":
        strat = "2sur4 (3 خيول) أو Couplé Placé Combiné" if len(active_parts) >= 10 else "Couplé Placé Combiné (3 خيول)"
        st.success(f"🏆 القرار: راهن الآن (سباق ذهبي) — **{strat}**\n\n{reason}")
        st.markdown(f"## 🏰 النواة الثلاثية: **{trio[0]['num']}  -  {trio[1]['num']}  -  {trio[2]['num']}**")
        for idx, h in enumerate(trio, 1):
            st.write(f"• **الركيزة {idx} — رقم {h['num']} ({h['nom']})**: كوطة `{h['cote']}` | قوة `{h['score']}%` | {h['tag']} | كفاءة DB: `{h['db_rate']}%`")
    else:
        st.warning(f"🛑 القرار: لا تراهن (NE PAS PARIER) — {reason}")
        st.markdown(f"### 👀 أقرب ثلاثي للمراقبة فقط: **{trio[0]['num']}  -  {trio[1]['num']}  -  {trio[2]['num']}**")
        for idx, h in enumerate(trio, 1):
            st.write(f"• **رقم {h['num']} ({h['nom']})**: كوطة `{h['cote']}` | قوة `{h['score']}%` | {h['tag']} | كفاءة DB: `{h['db_rate']}%`")
