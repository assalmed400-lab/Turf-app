import streamlit as st
import pandas as pd
import requests
import re
from collections import Counter

st.set_page_config(page_title="Turf AI - Scenario & Pairs Engine", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Referer": "https://pmu.fr"
}

BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

# --- 1. تحميل وقراءة قاعدة البيانات الضخمة (18K DB) ---
@st.cache_data
def load_history_data(discipline_group):
    filename = "trot_history.csv" if discipline_group == "TROT" else "galop_history.csv"
    try:
        df = pd.read_csv(filename, low_memory=False)
        df.columns = [c.strip().lower() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()

# --- 2. جلب السباقات الحية من PMU API (بتجميع الرابط برمجياً) ---
def get_pmu_programme(date_str):
    for client_id in ["61", "1", "7"]:
        full_url = f"{BASE_API}/{client_id}/programme/{date_str}"
        try:
            r = requests.get(full_url, headers=HEADERS, timeout=12)
            if r.status_code == 200:
                return r.json()
        except Exception as e:
            last_err = str(e)
    st.caption(f"تفاصيل الاتصال: لم يستجب الخادم للتاريخ {date_str}")
    return None

def get_pmu_participants(date_str, r_num, c_num):
    for client_id in ["61", "1", "7"]:
        full_url = f"{BASE_API}/{client_id}/programme/{date_str}/R{r_num}/C{c_num}/participants"
        try:
            r = requests.get(full_url, headers=HEADERS, timeout=12)
            if r.status_code == 200:
                return r.json().get("participants", [])
        except Exception:
            pass
    return []

# --- 3. دوال تحليل الموسيقى والجاهزية الميدانية (0% Cote) ---
def parse_musique(musique_str):
    if not musique_str or not isinstance(musique_str, str):
        return 0, 0, False
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', musique_str[:12])]
    disq_count = len(re.findall(r'D[a-zA-Z]', musique_str[:12]))
    if not places:
        return 0, disq_count, False
    recent = places[:4]
    form_score = sum([10 if p == 1 else (7 if p == 2 else (5 if p == 3 else (2 if p <= 5 else 0))) for p in recent])
    is_finisher = (len(recent) >= 2 and recent[0] <= 3 and recent[1] >= 5)
    return form_score, disq_count, is_finisher

# --- 4. المعادلة الأولى: رادار الثنائيات التاريخية من الـ 18 ألف سباق ---
def compute_historical_pairs(df, track_name, discipline, num_runners, has_handicap):
    pair_weights = Counter()
    if df.empty:
        return pair_weights

    # تصفية مرنة للمضمار والتخصص
    mask = pd.Series(True, index=df.index)
    if 'hippodrome' in df.columns:
        mask &= df['hippodrome'].astype(str).str.upper().str.contains(track_name.upper()[:6], na=False)
    if 'discipline' in df.columns:
        mask &= df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)

    filtered = df[mask]
    if len(filtered) < 50:  # توسيع البحث إذا كانت البيانات قليلة للمضمار
        filtered = df[df['discipline'].astype(str).str.upper().str.contains(discipline.upper()[:4], na=False)] if 'discipline' in df.columns else df

    # تحديد عمود معرف السباق والرقم والترتيب
    race_col = next((c for c in ['id_course', 'course_id', 'date_course', 'race_id'] if c in filtered.columns), None)
    num_col = next((c for c in ['numero', 'num', 'number'] if c in filtered.columns), None)
    rank_col = next((c for c in ['classement', 'arrivee', 'place', 'rank'] if c in filtered.columns), None)

    if race_col and num_col and rank_col:
        top3 = filtered[pd.to_numeric(filtered[rank_col], errors='coerce').isin([1, 2, 3])]
        for _, group in top3.groupby(race_col):
            if abs(len(group) - 3) <= 1:
                nums = sorted(pd.to_numeric(group[num_col], errors='coerce').dropna().astype(int).tolist())
                for i in range(len(nums)):
                    for j in range(i + 1, len(nums)):
                        pair = (nums[i], nums[j])
                        # إنصاف الأرقام الكبيرة في السباقات المزدحمة أو +25m
                        boost = 1.35 if (num_runners >= 14 or has_handicap) and (nums[j] >= 11) else 1.0
                        pair_weights[pair] += (1.0 * boost)

    # تطبيع النقاط من 0 إلى 100
    if pair_weights:
        max_w = max(pair_weights.values())
        for k in pair_weights:
            pair_weights[k] = round((pair_weights[k] / max_w) * 100, 1)
    return pair_weights

# --- 5. المعادلة الثانية: محاكي سيناريو السباق وربط الأرقام ---
def simulate_race_scenario(horses, discipline, is_autostart, has_handicap):
    front_runners = 0
    chaotic_horses = 0
    for h in horses:
        if h['disq'] >= 2:
            chaotic_horses += 1
        # تحديد الخيول المندفعة في المقدمة
        if discipline in ["ATTELE", "MONTE"]:
            if (is_autostart and h['num'] <= 5 and h['form'] >= 12) or (not has_handicap and h['deferre'] == "D4" and h['form'] >= 15):
                front_runners += 1
        else:
            if h['num'] <= 5 and h['form'] >= 12:
                front_runners += 1

    # تحديد السيناريو الغالب
    if chaotic_horses >= len(horses) * 0.45:
        scenario = "CHAOTIC"
        desc = "سباق فوضوي (كثرة الأخطاء/الاستبعاد) -> الأفضلية للاقتران بين أكثر حصانين استقراراً."
    elif front_runners >= 4:
        scenario = "FAST_PACE"
        desc = "إيقاع ناري وحرب في المقدمة -> الأفضلية لاقتران حصان هجومي صامد مع حصان منقض من الخلف (+25m أو رقم كبير)."
    else:
        scenario = "TACTICAL"
        desc = "إيقاع تكتيكي بطيء -> صعوبة العودة من الخلف؛ الأفضلية لاقتران حصانين في المقدمة (+0m أو أرقام صغيرة/متوسطة)."

    # حساب توافق كل ثنائي مع السيناريو المتوقع
    scenario_scores = {}
    for i in range(len(horses)):
        for j in range(i + 1, len(horses)):
            h1, h2 = horses[i], horses[j]
            pair = tuple(sorted((h1['num'], h2['num'])))
            base_fit = (h1['field_score'] + h2['field_score']) / 2.0

            if scenario == "CHAOTIC":
                # مكافأة انعدام الأخطاء
                penalty = (h1['disq'] + h2['disq']) * 15
                fit = base_fit + 20 - penalty
            elif scenario == "FAST_PACE":
                # اقتران متكامل: (مهاجم + منقض من الخلف)
                one_front = (h1['role'] == "FRONT") != (h2['role'] == "FRONT")
                one_closer = (h1['role'] == "CLOSER") or (h2['role'] == "CLOSER")
                fit = base_fit + (25 if (one_front and one_closer) else -10)
            else:  # TACTICAL
                # اقتران المقدمة
                both_front = (h1['role'] == "FRONT" and h2['role'] == "FRONT")
                fit = base_fit + (25 if both_front else -12)

            scenario_scores[pair] = round(max(0, fit), 1)
    return scenario, desc, scenario_scores
# --- 6. واجهة المستخدم (Streamlit UI) ---
st.title("🏇 محرك الثنائيات وسيناريو السباق")
st.caption("تحليل 18K DB + محاكاة الإيقاع الميداني (0% Cote)")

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
        st.warning("⛔ القرار: لا تراهن (NE PAS PARIER) - عدد المشاركين قليل جداً.")
        st.stop()

    # كشف مسافة الإعاقة +25m
    distances = set(p.get("handicapDistance", 0) for p in active_parts)
    has_handicap = len(distances) > 1
    min_dist = min(distances)

    # تجهيز بيانات الخيول الميدانية
    horses = []
    for p in active_parts:
        num = p.get("numPmu")
        musique = p.get("musique", "")
        form, disq, is_finisher = parse_musique(musique)
        deferre = p.get("deferre", "FERRE")
        poids = p.get("handicapPoids", 600) / 10.0
        dist = p.get("handicapDistance", 0)

        # حساب الجاهزية الميدانية الفردية (بدون كوطة)
        field_score = form * 2.5
        if discipline in ["ATTELE", "MONTE"]:
            if deferre == "DEFERRE_QUATRE":
                field_score += 18
                deferre_tag = "D4"
            elif deferre in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
                field_score += 10
                deferre_tag = "D"
            else:
                deferre_tag = "F"
        else:
            deferre_tag = f"{poids}kg"
            if poids <= 55.5:
                field_score += 15

        # تحديد الدور التكتيكي للحصان في السباق
        if (has_handicap and dist > min_dist) or is_finisher or (num >= 12 and len(active_parts) >= 14):
            role = "CLOSER"
        else:
            role = "FRONT"

        horses.append({
            "num": num, "nom": p.get("nom", ""), "form": form, "disq": disq,
            "deferre": deferre_tag, "field_score": field_score, "role": role
        })

    # تشغيل المعادلة 1 (قاعدة البيانات) والمعادلة 2 (محاكي السيناريو)
    db_group = "TROT" if discipline in ["ATTELE", "MONTE"] else "GALOP"
    df_hist = load_history_data(db_group)
    db_pairs = compute_historical_pairs(df_hist, track_name, discipline, len(active_parts), has_handicap)
    scenario, scenario_desc, scen_pairs = simulate_race_scenario(horses, discipline, is_autostart, has_handicap)

    # دمج المعادلتين (50% تاريخ + 50% سيناريو وميدان)
    final_ranking = []
    for pair, s_score in scen_pairs.items():
        h_score = db_pairs.get(pair, 35.0)  # قيمة افتراضية متوازنة إذا لم يتوفر تطابق كافٍ
        total = round((h_score * 0.45) + (s_score * 0.55), 1)
        final_ranking.append((pair, total, h_score, s_score))

    final_ranking.sort(key=lambda x: x[1], reverse=True)
    best_pair, best_total, best_hist, best_scen = final_ranking[0]
    second_total = final_ranking[1][1]

    # عرض السيناريو والقرار النهائي الحاسم
    st.info(f"**السيناريو المتوقع للسباق:** {scenario_desc}")

    # شرط الأمان: لا نراهن إلا إذا كان هناك تفوق واضح للثنائي ولا يوجد فوضى عارمة
    confidence_gap = best_total - second_total
    if scenario == "CHAOTIC" and best_total < 55:
        st.error("🛑 القرار النهائي: لا تراهن (NE PAS PARIER) — سباق فوضوي وغير مستقر.")
    elif best_total < 52 or confidence_gap < 1.2:
        st.warning(f"⚠️ القرار النهائي: لا تراهن (NE PAS PARIER) — التقارب شديد ولا يوجد ثنائي حاسم (أقرب ثنائي: {best_pair[0]} - {best_pair[1]}).")
    else:
        bet_type = "2sur4 / Couplé Placé" if (len(active_parts) >= 14 or has_handicap) else "Couplé Placé / Gagnant"
        st.success(f"✅ القرار النهائي: راهن الآن (PARIER) — نوع الرهان: **{bet_type}**")
        st.markdown(f"## 🎯 الثنائي الذهبي: **{best_pair[0]}  -  {best_pair[1]}**")
        st.caption(f"قوة التوافق الإجمالية: {best_total}% | تطابق التاريخ (18K DB): {best_hist}% | توافق السيناريو: {best_scen}%")
