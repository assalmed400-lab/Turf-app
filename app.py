import streamlit as st
import requests
import datetime
import re
import math
import pandas as pd
import os

st.set_page_config(page_title="Turf AI - Sorec Pro", page_icon="🏇", layout="centered")

st.markdown("""
<style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; }
    .gold-card {
        background-color: #1e2129;
        border-right: 5px solid #ffd700;
        padding: 12px 15px;
        border-radius: 8px;
        margin-bottom: 12px;
        color: #ffffff;
    }
    .gold-title { font-size: 1.1rem; font-weight: bold; color: #ffd700; }
    .gold-sub { font-size: 0.88rem; color: #d1d5db; margin-top: 4px; }
    .decision-box {
        background-color: #131720;
        border: 2px solid #2e3646;
        border-radius: 10px;
        padding: 16px;
        margin-top: 10px;
        margin-bottom: 15px;
        color: #ffffff;
    }
    .decision-nums {
        font-size: 1.6rem;
        font-weight: bold;
        color: #00e676;
        text-align: center;
        margin: 8px 0;
    }
</style>
""", unsafe_allow_html=True)

LOG_FILE = "sorec_30days_log.csv"

def load_logs():
    if os.path.exists(LOG_FILE):
        return pd.read_csv(LOG_FILE)
    return pd.DataFrame(columns=["التاريخ", "السباق", "المضمار", "التخصص", "الثلاثي", "النتيجة", "الرهان_درهم", "العائد_درهم", "الصافي_درهم"])

def save_log(entry):
    df = load_logs()
    df = pd.concat([df, pd.DataFrame([entry])], ignore_index=True)
    df.to_csv(LOG_FILE, index=False)

def build_pmu_url(path):
    base = "https://" + "online.turfinfo.api" + ".pmu.fr/rest/client/61/programme/"
    return base + path

@st.cache_data(ttl=120)
def fetch_json(url):
    headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36"}
    for client_id in ["61", "1", "7"]:
        test_url = url.replace("/client/61/", f"/client/{client_id}/")
        try:
            r = requests.get(test_url, headers=headers, timeout=8)
            if r.status_code == 200:
                return r.json()
        except Exception:
            continue
    return None

def parse_musique(musique_str):
    if not musique_str:
        return 0, 0
    tokens = re.findall(r'(\d+|D|A|T)', musique_str)
    recent = tokens[:5]
    disq = sum(1 for t in recent if t in ['D', 'A', 'T'])
    top3 = sum(1 for t in recent if t.isdigit() and 1 <= int(t) <= 3)
    return top3, disq

def analyze_horse(p, discipline):
    if p.get("statut") != "PARTANT":
        return None
    num = p.get("numPmu")
    nom = p.get("nom", "")
    courses = p.get("nombreCourses", 0) or 0
    victoires = p.get("nombreVictoires", 0) or 0
    places = p.get("nombrePlaces", 0) or 0
    gains = (p.get("gainsParticipant", {}) or {}).get("gainsCarriere", 0) or 0

    podium_rate = ((victoires + places) / courses * 100.0) if courses > 0 else 0.0
    win_rate = (victoires / courses * 100.0) if courses > 0 else 0.0
    avg_gain = ((gains / 100.0) / courses) if courses > 0 else 0.0

    musique = p.get("musique", "")
    top3_rec, disq_rec = parse_musique(musique)

    cote_ref = (p.get("dernierRapportDirect", {}) or {}).get("rapport") or \
               (p.get("dernierRapportReference", {}) or {}).get("rapport") or 25.0

    tech_bonus = 0.0
    ferrure = p.get("deferre", "")
    if "ATTELE" in discipline or "MONTE" in discipline:
        if ferrure == "DEFERRE_QUATRE":
            tech_bonus += 8.0
        elif ferrure in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS"]:
            tech_bonus += 4.5
    else:
        poids = (p.get("handicapPoids", 0) or 0) / 10.0
        if 0 < poids <= 57.5:
            tech_bonus += 5.0

    market_score = max(0.0, 30.0 - float(cote_ref))
    exp_penalty = -12.0 if courses < 4 else 0.0

    score = (
        (podium_rate * 0.45) +
        (win_rate * 0.25) +
        (min(avg_gain / 150.0, 15.0)) +
        (top3_rec * 3.5) -
        (disq_rec * 5.0) +
        tech_bonus +
        (market_score * 0.65) +
        exp_penalty
    )

    return {
        "num": num,
        "nom": nom,
        "courses": courses,
        "score": round(score, 2),
        "podium": round(podium_rate, 1),
        "win": round(win_rate, 1),
        "cote": cote_ref,
        "musique": musique,
        "disq": disq_rec
    }

def evaluate_race(reunion_num, course_num, date_str, hippo, discipline, nb_partants):
    url = build_pmu_url(f"{date_str}/R{reunion_num}/C{course_num}/participants")
    data = fetch_json(url)
    if not data or "participants" not in data:
        return None

    analyzed = []
    for p in data["participants"]:
        res = analyze_horse(p, discipline)
        if res:
            analyzed.append(res)

    if len(analyzed) < 3:
        return None

    analyzed.sort(key=lambda x: x["score"], reverse=True)
    top3 = analyzed[:3]
    fourth = analyzed[3] if len(analyzed) > 3 else {"score": 0}

    excluded_hippos = ["MONS", "GHLIN", "SANTIAGO", "PALERMO", "SON PARDO", "AVENCHES", "WOLVEGA", "HAPPY VALLEY", "SHA TIN", "BJERKE"]
    is_foreign = reunion_num > 4 or any(ex in hippo.upper() for ex in excluded_hippos)

    disc_up = discipline.upper()
    is_obstacle = any(k in disc_up for k in ["HAIE", "STEEPLE", "CROSS"])
    is_plat = "PLAT" in disc_up

    if is_obstacle:
        min_podium, min_gap, max_disq = 65.0, 4.0, 0
    elif is_plat:
        min_podium, min_gap, max_disq = 54.0, 2.8, 0
    else:
        min_podium, min_gap, max_disq = 56.0, 2.5, 1

    valid_count = 7 <= nb_partants <= 16
    all_solid = all(h["courses"] >= 4 and h["podium"] >= min_podium and h["disq"] <= max_disq for h in top3)
    clear_gap = (top3[2]["score"] - fourth["score"]) >= min_gap

    reasons = []
    if is_foreign:
        reasons.append("اجتماع غير فرنسي")
    if not valid_count:
        reasons.append(f"عدد المشاركين ({nb_partants})")
    if not all_solid:
        reasons.append("نسبة بوديوم أو إقصاءات غير مطابقة")
    if not clear_gap:
        reasons.append("تقارب كبير مع المركز الرابع")

    avg_podium = sum(h["podium"] for h in top3) / 3.0
    if avg_podium >= 68.0 and not is_obstacle:
        strategy = "Couplé Placé Combiné + Couplé Gagnant Combiné (3 أرقام)"
    else:
        strategy = "Couplé Placé Combiné (3 أرقام = 3 تذاكر)"

    return {
        "reunion": reunion_num,
        "course": course_num,
        "hippo": hippo,
        "discipline": discipline,
        "nb": nb_partants,
        "top3": top3,
        "is_gold": (len(reasons) == 0),
        "reject_reason": " + ".join(reasons),
        "strategy": strategy
    }

def analyze_geny_musique(musique_line):
    # تحليل الموسيقى مثل 0a8a7a5a6a أو 2a1aDa3a
    tokens = re.findall(r'(\d+|D|A|T|R)[a-z]', musique_line)
    if not tokens:
        return 0.0, 0, ""
    recent = tokens[:5]
    score = 0.0
    disq = 0
    for idx, t in enumerate(recent):
        weight = 1.0 if idx < 2 else 0.65  # السباقات الأحدث لها وزن أكبر
        if t in ['D', 'A', 'T', 'R']:
            score -= 3.5 * weight
            disq += 1
        elif t.isdigit():
            pos = int(t)
            if pos == 1:
                score += 8.0 * weight
            elif pos == 2:
                score += 6.0 * weight
            elif pos == 3:
                score += 4.5 * weight
            elif pos in [4, 5]:
                score += 2.0 * weight
            elif pos == 0 or pos >= 7:
                score -= 1.5 * weight
    return round(score, 1), disq, musique_line

def parse_geny_pasted_text(raw_text):
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    horse_indices = []
    seen_nums = set()
    for i in range(len(lines) - 1):
        if lines[i].isdigit() and 1 <= int(lines[i]) <= 20:
            h_num = int(lines[i])
            if lines[i + 1].lower() == "casaque" and h_num not in seen_nums:
                horse_indices.append((i, h_num))
                seen_nums.add(h_num)

    if not horse_indices:
        return []

    elites = [
        "bazire", "abrivard", "raffin", "nivard", "soumillon", "guyon",
        "bigeon", "duvaldestin", "guarato", "lebourgeois", "thomain",
        "barzalona", "demuro", "pasquier", "mottier", "rochard", "ploquin", "gelormini"
    ]

    # التحقق هل السباق يضم Rendement de distance (+25m / +50m)
    has_rendement = any("+25m" in line.lower() or "+50m" in line.lower() or "2 875m" in line.lower() or "2 900m" in line.lower() for line in lines)

    # استخراج ترشيحات الصحافة من أسفل الصفحة (Synthèse de la presse / Pronostics)
    press_mentions = {n: 0 for _, n in horse_indices}
    last_horse_end = horse_indices[-1][0] + 12
    footer_text = " ".join(lines[last_horse_end:])
    for _, h_num in horse_indices:
        press_mentions[h_num] = len(re.findall(rf'\b{h_num}\b', footer_text))

    results = []
    for idx_pos, (start_line, horse_num) in enumerate(horse_indices):
        end_line = horse_indices[idx_pos + 1][0] if idx_pos + 1 < len(horse_indices) else min(len(lines), start_line + 14)
        block = lines[start_line + 1 : end_line]
        if not block:
            continue

        horse_name = block[1] if len(block) > 1 else f"Cheval {horse_num}"
        block_joined = " ".join(block).lower()
        if "non-partant" in block_joined or "non partant" in block_joined:
            continue

        # 1. استخراج سعر PMU+ وسعر Genybet (Gb) لحساب تحرك السوق (Market Steam / Value)
        valid_odds = []
        for line in block:
            cleaned = line.replace(",", ".").replace(" ", "")
            if any(ch in line.lower() for ch in ["€", "m", "/", ":", "a", "p", "d", "h", "f", "-"]):
                continue
            if re.fullmatch(r'\d+(\.\d+)?', cleaned):
                val = float(cleaned)
                if 1.5 <= val <= 500.0:
                    valid_odds.append(val)

        if not valid_odds:
            continue

        pmu_odds = valid_odds[-2] if len(valid_odds) >= 2 else valid_odds[-1]
        gb_odds = valid_odds[-1] if len(valid_odds) >= 2 else pmu_odds

        # 2. تحليل الموسيقى (Musique)
        musique_pts, disq_count, musique_str = 0.0, 0, "-"
        for line in block:
            if re.match(r'^([0-9DATR]+[a-z]){2,}', line):
                musique_pts, disq_count, musique_str = analyze_geny_musique(line)
                break

        # 3. استخراج الأرباح (Gains) والمسافة (Distance)
        gains_val = 0
        dist_val = 0
        for line in block:
            if "€" in line:
                digits = re.sub(r'[^0-9]', '', line)
                if digits:
                    gains_val = int(digits)
            elif re.search(r'\d\s*\d{3}\s*m', line.lower()):
                digits = re.sub(r'[^0-9]', '', line)
                if digits:
                    dist_val = int(digits)

        # 4. نقاط النخبة والحذاء
        elite_hits = sum(1 for name in elites if name in block_joined)
        harmony_pts = min(14.0, elite_hits * 5.0)
        shoe_pts = 5.0 if re.search(r'\bd4\b', block_joined) else (3.0 if re.search(r'\b(da|dp)\b', block_joined) else 0.0)

        # 5. ذكاء كشف القيمة المخفية (Smart Value & Class Edge - بعيداً عن مجرد ترتيب الكوطة!)
        # - إشارة السوق الذكي: إذا كان سعر PMU+ أقل بكثير من Genybet فهناك أموال ذكية تضغط عليه، والعكس في الكوطات المتوسطة (6-18) مع مدرب نخبة
        market_base = min(18.0, 75.0 / pmu_odds)  # سقف صارم للكوطة حتى لا تسيطر الكوطات الصغيرة وحدها!
        value_sweetspot = 7.0 if (6.5 <= pmu_odds <= 16.0 and (elite_hits > 0 or shoe_pts > 0)) else 0.0
        fav_trap_penalty = -6.0 if (pmu_odds < 4.5 and disq_count >= 2) else 0.0
        press_pts = min(6.0, press_mentions.get(horse_num, 0) * 1.5)

        total_score = round(
            market_base +
            musique_pts +
            harmony_pts +
            shoe_pts +
            value_sweetspot +
            fav_trap_penalty +
            press_pts,
            2
        )

        implied_prob = round((1.0 / pmu_odds) * 100.0, 1)

        results.append({
            "الرقم": horse_num,
            "الحصان": horse_name,
            "سعر PMU+": pmu_odds,
            "الموسيقى": musique_str,
            "نقاط الفورمة والنخبة": round(musique_pts + harmony_pts + shoe_pts, 1),
            "الاحتمال %": implied_prob,
            "التقييم الشامل": total_score
        })

    results.sort(key=lambda x: x["التقييم الشامل"], reverse=True)
    return results

st.title("🏇 Turf AI — Sorec Pro")

tab1, tab2, tab3 = st.tabs(["🏆 السباقات الذهبية", "📊 سجل الاختبار (30 يوماً)", "📋 محلل Geny V3 الذكي"])

with tab1:
    selected_date = st.date_input("تاريخ السباق:", datetime.date.today())
    date_pmu = selected_date.strftime("%d%m%Y")
    prog_data = fetch_json(build_pmu_url(date_pmu))

    if not prog_data or "programme" not in prog_data:
        st.error("تعذر جلب برنامج هذا اليوم من PMU.")
    else:
        reunions = [r for r in prog_data["programme"].get("reunions", []) if (r.get("pays", {}) or {}).get("code") == "FRA"]

        if st.button("🏆 مسح شامل لبرنامج اليوم (السباقات الذهبية فقط)", use_container_width=True):
            gold_races = []
            with st.spinner("جاري فحص السباقات الفرنسية وتطبيق فلتر Sorec..."):
                for r in reunions:
                    r_num = r.get("numOfficiel")
                    hippo = (r.get("hippodrome", {}) or {}).get("libelleCourt", "")
                    for c in r.get("courses", []):
                        res = evaluate_race(r_num, c.get("numOrdre"), date_pmu, hippo, c.get("discipline", ""), c.get("nombreDeclaresPartants", 0) or 0)
                        if res and res["is_gold"]:
                            gold_races.append(res)

            if gold_races:
                st.success(f"🏆 تم استخراج {len(gold_races)} سباق ذهبي فرنسي مؤهل للرهان اليوم:")
                for g in gold_races:
                    nums = " - ".join(str(h["num"]) for h in g["top3"])
                    pods = " / ".join(f"{h['podium']}%" for h in g["top3"])
                    st.markdown(f"""
                    <div class="gold-card">
                        <div class="gold-title">🎯 R{g['reunion']} C{g['course']} - {g['hippo']} ({g['discipline']}) ➔ الثلاثي: {nums}</div>
                        <div class="gold-sub">نسب البوديوم: {pods} | المشاركون: {g['nb']}</div>
                        <div class="gold-sub">💡 <b>استراتيجية Sorec:</b> {g['strategy']}</div>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.warning("لا توجد سباقات ذهبية مطابقة للشروط الصارمة في هذا اليوم.")

        st.divider()
        st.subheader("🔍 فحص سباق محدد (للمراقبة)")
        if reunions:
            reunion_map = {f"R{r['numOfficiel']} - {(r.get('hippodrome', {}) or {}).get('libelleCourt', '')}": r for r in reunions}
            sel_r_label = st.selectbox("اختر الاجتماع الفرنسي (Réunion):", list(reunion_map.keys()))
            sel_r = reunion_map[sel_r_label]
            course_map = {f"C{c['numOrdre']} - {c.get('libelle', '')} ({c.get('discipline', '')})": c for c in sel_r.get("courses", [])}
            sel_c_label = st.selectbox("اختر السباق (Course):", list(course_map.keys()))
            sel_c = course_map[sel_c_label]

            if st.button("تحليل السباق المختار", use_container_width=True):
                res = evaluate_race(sel_r["numOfficiel"], sel_c["numOrdre"], date_pmu, (sel_r.get("hippodrome", {}) or {}).get("libelleCourt", ""), sel_c.get("discipline", ""), sel_c.get("nombreDeclaresPartants", 0) or 0)
                if res:
                    nums = " - ".join(str(h["num"]) for h in res["top3"])
                    if res["is_gold"]:
                        st.success(f"✅ سباق ذهبي معتمد! الثلاثي: {nums} | {res['strategy']}")
                    else:
                        st.error(f"⛔ NE PAS PARIER ({res['reject_reason']}) — أقرب ثلاثي: {nums}")
                    for h in res["top3"]:
                        st.write(f"• رقم **{h['num']}** ({h['nom']}) | بوديوم: **{h['podium']}%** | كوطة: **{h['cote']}** | موسيقى: `{h['musique']}`")

with tab2:
    st.subheader("📝 تسجيل نتيجة سباق ذهبي (الرهان الثابت)")
    with st.form("log_form"):
        c1, c2 = st.columns(2)
        f_date = c1.text_input("التاريخ", value=str(datetime.date.today()))
        f_race = c2.text_input("السباق (مثال: R4 C8)")
        f_hippo = c1.text_input("المضمار (مثال: Vincennes)")
        f_disc = c2.selectbox("التخصص", ["ATTELE", "MONTE", "PLAT", "OBSTACLES"])
        f_tri = c1.text_input("الثلاثي (مثال: 6-11-9)")
        f_res = c2.selectbox("النتيجة", ["فوز Couplé Gagnant + Placé", "فوز Couplé Placé", "خسارة"])
        f_bet = c1.number_input("مجموع الرهان الثابت (درهم)", value=150, step=10)
        f_ret = c2.number_input("إجمالي العائد المحصل (درهم)", value=0, step=10)
        if st.form_submit_button("💾 حفظ في سجل الـ 30 يوماً", use_container_width=True):
            save_log({
                "التاريخ": f_date, "السباق": f_race, "المضمار": f_hippo,
                "التخصص": f_disc, "الثلاثي": f_tri, "النتيجة": f_res,
                "الرهان_درهم": f_bet, "العائد_درهم": f_ret, "الصافي_درهم": f_ret - f_bet
            })
            st.success("تم الحفظ بنجاح!")

    logs_df = load_logs()
    if not logs_df.empty:
        total_races = len(logs_df)
        wins = len(logs_df[logs_df["النتيجة"] != "خسارة"])
        win_rate = round((wins / total_races) * 100, 1)
        net_profit = logs_df["الصافي_درهم"].sum()
        m1, m2, m3 = st.columns(3)
        m1.metric("السباقات المسجلة", total_races)
        m2.metric("نسبة النجاح", f"{win_rate}%")
        m3.metric("صافي الربح (درهم)", f"{net_profit:+}")
        st.dataframe(logs_df.iloc[::-1], use_container_width=True)
        st.download_button("📥 تحميل السجل CSV", logs_df.to_csv(index=False).encode("utf-8"), "sorec_30days_log.csv", "text/csv")

with tab3:
    st.subheader("📋 محلل صفحة Geny V3 الذكي (Couplé Placé)")
    col_t1, col_t2 = st.columns(2)
    target_profit = col_t1.number_input("هدف الربح الصافي (درهم):", value=450, step=50)
    bankroll = col_t2.number_input("رأس المال المتاح (درهم):", value=2000, step=100)

    pasted_geny = st.text_area(
        "الصق نص صفحة Geny كاملة هنا (تحديد الكل -> نسخ -> لصق):",
        height=180,
        placeholder="الصق هنا ما نسخته من صفحة partants-pronostics في موقع Geny..."
    )

    if st.button("🚀 تحليل السباق الآن (V3)", use_container_width=True):
        if not pasted_geny.strip():
            st.warning("يرجى لصق نص صفحة السباق أولاً.")
        else:
            parsed_horses = parse_geny_pasted_text(pasted_geny)
            if len(parsed_horses) < 2:
                st.error("تعذر التعرف على الخيول. تأكد من عمل (تحديد الكل ونسخ) لصفحة السباق من Geny.")
            else:
                top1 = parsed_horses[0]
                top2 = parsed_horses[1]
                pair_str = f"{top1['الرقم']} - {top2['الرقم']}"

                est_return = round(1.5 + (math.sqrt(top1["سعر PMU+"] * top2["سعر PMU+"]) * 0.45), 2)
                est_prob = round(min(85.0, (top1["الاحتمال %"] + top2["الاحتمال %"]) * 1.15), 1)

                if est_return <= 1.5:
                    stake = 12
                else:
                    raw_stake = target_profit / (est_return - 1.0)
                    stake = max(12, int(math.ceil(raw_stake / 12.0) * 12))

                is_safe = (
                    est_return >= 2.2 and
                    stake <= (bankroll * 0.25) and
                    top1["سعر PMU+"] >= 1.8 and
                    top2["سعر PMU+"] >= 1.8
                )

                st.markdown(f"""
                <div class="decision-box">
                    <div style="text-align:center; color:#9ca3af;">الرقمان المختاران (Couplé Placé - P)</div>
                    <div class="decision-nums">{pair_str}</div>
                    <div style="text-align:center;">العائد التقديري: <b>{est_return}</b> | احتمال النجاح: <b>{est_prob}%</b> | الرهان: <b>{stake} درهم</b></div>
                </div>
                """, unsafe_allow_html=True)

                if is_safe:
                    st.success(f"✅ **راهن الآن** بمبلغ **{stake} درهم** على الثنائي **{pair_str}** (صيغة P - وحدة 12 درهم)")
                else:
                    st.error(f"⛔ **لا تراهن** — العائد التقديري ({est_return}) أو قيمة الرهان ({stake} DH) لا تحقق شروط الأمان.")

                st.markdown("#### 📊 ترتيب الخيول المستخرجة من الصفحة:")
                df_geny = pd.DataFrame(parsed_horses)
                st.dataframe(df_geny, use_container_width=True, hide_index=True)
