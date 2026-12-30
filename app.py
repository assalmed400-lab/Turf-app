import streamlit as st
import requests
import re

st.set_page_config(page_title="Turf AI - Live Career DNA", layout="centered")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://pmu.fr"
}
BASE_API = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client"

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

def analyze_recent_musique(m_str):
    if not m_str or not isinstance(m_str, str):
        return 0.0, 0
    clean_m = re.sub(r'\(\d+\)', '', m_str)
    places = [int(x) for x in re.findall(r'(\d+)[a-zA-Z]', clean_m[:14])]
    disq = len(re.findall(r'[DART][a-zA-Z]', clean_m[:12]))
    if not places:
        return 0.0, disq
    recent = places[:4]
    weights = [1.5, 1.25, 1.0, 0.8]
    pts = sum((10.0 if p == 1 else (7.5 if p == 2 else (5.5 if p == 3 else (2.5 if p <= 5 else 0.0)))) * weights[i] for i, p in enumerate(recent))
    return round(pts, 1), disq
def evaluate_live_career_race(active_parts, discipline):
    n = len(active_parts)
    if n < 7 or n > 15:
        return [], "NO_BET", f"عدد المشاركين ({n}) خارج النطاق الآمن (7 إلى 15 مشاركاً)."

    horses = []
    disq_heavy = 0
    novices = 0

    for p in active_parts:
        num = p.get("numPmu")
        nom = p.get("nom", "")
        cote = get_live_cote(p)
        form_pts, disq = analyze_recent_musique(p.get("musique", ""))

        # استخراج السيرة الذاتية الحقيقية من PMU
        nb_courses = p.get("nombreCourses", 0) or 0
        nb_victoires = p.get("nombreVictoires", 0) or 0
        nb_places = p.get("nombrePlaces", 0) or 0
        gains_obj = p.get("gainsParticipant", {}) or {}
        gains_carriere = (gains_obj.get("gainsCarriere", 0) or 0) / 100.0

        if nb_courses < 3:
            novices += 1
        if disq >= 2:
            disq_heavy += 1

        # حساب معدلات المسيرة الحقيقية
        podium_rate = ((nb_victoires + nb_places) / float(nb_courses)) * 100.0 if nb_courses > 0 else 15.0
        win_rate = (nb_victoires / float(nb_courses)) * 100.0 if nb_courses > 0 else 5.0
        avg_gain_per_race = (gains_carriere / float(nb_courses)) if nb_courses > 0 else 0.0

        deferre = str(p.get("deferre", "FERRE"))
        poids = (p.get("handicapPoids", 580) or 580) / 10.0

        horses.append({
            "num": num, "nom": nom, "cote": cote, "form": form_pts, "disq": disq,
            "nb_courses": nb_courses, "podium_rate": round(podium_rate, 1),
            "win_rate": round(win_rate, 1), "avg_gain": avg_gain_per_race,
            "deferre": deferre, "poids": poids
        })

    max_avg_gain = max((h['avg_gain'] for h in horses), default=1.0) or 1.0

    for h in horses:
        # 1) نقاط السيرة الذاتية الحية (نسبة البوديوم + الانتصارات + القيمة الطبقية للمكاسب) بحد أقصى 36
        career_pts = min(22.0, h['podium_rate'] * 0.42) + min(8.0, h['win_rate'] * 0.35) + ((h['avg_gain'] / max_avg_gain) * 6.0)

        # 2) نقاط الجاهزية الحالية (الموسيقى والانضباط) بحد أقصى 28
        form_score = min(28.0, h['form'] * 0.72) - (h['disq'] * 6.5)

        # 3) نقاط إجماع السوق (الكوطة) بحد أقصى 26
        if h['cote'] <= 2.2:
            market_pts = 26.0
        elif h['cote'] <= 3.5:
            market_pts = 22.0
        elif h['cote'] <= 5.5:
            market_pts = 17.0
        elif h['cote'] <= 9.0:
            market_pts = 12.0
        elif h['cote'] <= 15.0:
            market_pts = 7.0
        else:
            market_pts = 1.0

        # 4) نقاط الإعداد الفني (D4 أو الوزن الخفيف) بحد أقصى 10
        gear_pts = 0.0
        if discipline in ["ATTELE", "MONTE"]:
            if h['deferre'] == "DEFERRE_QUATRE":
                gear_pts = 10.0
                h['tag'] = "D4"
            elif "DEFERRE" in h['deferre']:
                gear_pts = 5.0
                h['tag'] = "D"
            else:
                h['tag'] = "Ferré"
        else:
            h['tag'] = f"{h['poids']}kg"
            if h['poids'] <= 56.0:
                gear_pts = 8.0

        h['dna_score'] = round(min(99.0, max(0.0, career_pts + form_score + market_pts + gear_pts)), 1)

    horses.sort(key=lambda x: x['dna_score'], reverse=True)
    top3 = horses[:3]
    fourth = horses[3]

    # بوابات الحماية من السباقات العشوائية
    if novices >= n * 0.30:
        return top3, "NO_BET", "سباق مبتدئين (أغلب الخيول لم تخض 3 سباقات بعد)."
    if disq_heavy >= n * 0.38:
        return top3, "NO_BET", "سباق فوضوي كثير الأخطاء والاستبعاد."

    # شروط السباق الذهبي: 3 خيول منضبطة ذات سيرة ذاتية قوية ومفصولة عن الرابع
    clean_trio = all(h['disq'] <= 1 and h['cote'] <= 14.0 and h['nb_courses'] >= 3 for h in top3)
    high_scores = (top3[0]['dna_score'] >= 64.0 and top3[1]['dna_score'] >= 55.0 and top3[2]['dna_score'] >= 48.0)
    clear_margin = (top3[2]['dna_score'] - fourth['dna_score']) >= 3.0

    if clean_trio and high_scores and clear_margin:
        return top3, "GOLD", "سباق ذهبي: تفوق واضح للسيرة الذاتية والجاهزية على بقية المشاركين!"

    return top3, "NO_BET", "المنافسة متقاربة جداً (للمراقبة فقط — احتفظ برأس مالك)."
st.title("🧬 محرك السيرة الذاتية الحية (Live Career DNA)")
st.caption("تحليل مسيرة كل حصان مباشرة من PMU (نسبة البوديوم + الانتصارات + المكاسب + الجاهزية)")

date_input = st.text_input("تاريخ السباقات (DDMMYYYY):", value="30122026")
prog = get_pmu_programme(date_input)

if not prog:
    st.error("تعذر جلب برنامج السباقات. تأكد من التاريخ أو الاتصال.")
    st.stop()

reunions = prog.get("programme", {}).get("reunions", [])

if st.button("🚀 مسح شامل لبرنامج اليوم (استخراج السباقات الذهبية فقط)", use_container_width=True):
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
            if len(active) < 7:
                continue
            trio, status, _ = evaluate_live_career_race(active, disc)
            if status == "GOLD":
                gold_races.append((f"R{r_num} C{c_num} - {hippo} ({disc})", trio, len(active)))
        bar.progress((idx + 1) / total_r)

    if not gold_races:
        st.warning("🛑 لا يوجد أي سباق ذهبي مكتمل الشروط اليوم — لا تخاطر.")
    else:
        st.success(f"🏆 تم استخراج **{len(gold_races)}** سباق ذهبي من كامل برنامج اليوم:")
        for title, trio, n_run in gold_races:
            nums = f"{trio[0]['num']} - {trio[1]['num']} - {trio[2]['num']}"
            strat = "2sur4 (3 خيول) أو Couplé Placé Combiné" if n_run >= 10 else "Couplé Placé Combiné (3 خيول)"
            st.markdown(f"### 🎯 {title} -> الثلاثي: **{nums}**")
            st.caption(f"الاستراتيجية: {strat} | نسب البوديوم في المسيرة: ({trio[0]['podium_rate']}% / {trio[1]['podium_rate']}% / {trio[2]['podium_rate']}%)")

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

    trio, status, reason = evaluate_live_career_race(active_parts, discipline)

    if not trio:
        st.error(f"🛑 القرار: لا تراهن (NE PAS PARIER) — {reason}")
    elif status == "GOLD":
        strat = "2sur4 (3 خيول) أو Couplé Placé Combiné" if len(active_parts) >= 10 else "Couplé Placé Combiné (3 خيول)"
        st.success(f"🏆 القرار: راهن الآن (سباق ذهبي) — **{strat}**\n\n{reason}")
        st.markdown(f"## 🧬 النواة الثلاثية: **{trio[0]['num']}  -  {trio[1]['num']}  -  {trio[2]['num']}**")
        for idx, h in enumerate(trio, 1):
            st.write(f"• **الركيزة {idx} — رقم {h['num']} ({h['nom']})**: نسبة البوديوم بالمسيرة **`{h['podium_rate']}%`** ({h['nb_courses']} سباق) | قوة `{h['dna_score']}%` | {h['tag']}")
    else:
        st.warning(f"🛑 القرار: لا تراهن (NE PAS PARIER) — {reason}")
        st.markdown(f"### 👀 أقرب ثلاثي للمراقبة فقط: **{trio[0]['num']}  -  {trio[1]['num']}  -  {trio[2]['num']}**")
        for idx, h in enumerate(trio, 1):
            st.write(f"• **رقم {h['num']} ({h['nom']})**: نسبة البوديوم بالمسيرة `{h['podium_rate']}%` ({h['nb_courses']} سباق) | قوة `{h['dna_score']}%` | {h['tag']}")
