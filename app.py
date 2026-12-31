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
    .trot-card {
        background-color: #111827;
        border-right: 5px solid #00e676;
        border-top: 1px solid #1f2937;
        border-bottom: 1px solid #1f2937;
        border-left: 1px solid #1f2937;
        padding: 14px 16px;
        border-radius: 10px;
        margin-bottom: 14px;
        color: #ffffff;
    }
    .trot-header { font-size: 1.05rem; font-weight: bold; color: #38bdf8; }
    .trot-pair { font-size: 1.5rem; font-weight: bold; color: #00e676; margin: 6px 0; }
    .trot-reason { font-size: 0.86rem; color: #e5e7eb; line-height: 1.65; }
    .sorec-bet-bar {
        background-color: #064e3b;
        border: 1px solid #10b981;
        border-radius: 8px;
        padding: 10px 12px;
        margin-top: 10px;
        font-size: 0.9rem;
        color: #ecfdf5;
    }
    .sorec-skip-bar {
        background-color: #450a0a;
        border: 1px solid #ef4444;
        border-radius: 8px;
        padding: 10px 12px;
        margin-top: 10px;
        font-size: 0.9rem;
        color: #fef2f2;
    }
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
    ferrure = (p.get("deferre") or "").upper()
    if "ATTELE" in discipline or "MONTE" in discipline:
        if ferrure in ["DEFERRE_QUATRE", "D4"]:
            tech_bonus += 8.0
        elif ferrure in ["DEFERRE_ANTERIEURS", "DEFERRE_POSTERIEURS", "DA", "DP"]:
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

# =====================================================================
# مختبر الـ Trot V5 - النسخة المتكاملة (السرعة الكيلومترية المعززة + حاسبة 12 DH)
# =====================================================================
def format_rk(rk_ms):
    if not rk_ms or rk_ms <= 0:
        return "-"
    total_sec = rk_ms / 1000.0
    mins = int(total_sec // 60)
    secs = total_sec % 60
    return f"{mins}'{secs:04.1f}"

def get_optional_shoe_bonus(p):
    raw_val = str(p.get("deferre") or p.get("ferrure") or "").upper().strip()
    if raw_val in ["DEFERRE_QUATRE", "D4", "4"]:
        return "D4", 6.0
    if raw_val in ["DEFERRE_POSTERIEURS", "DP", "P"]:
        return "DP", 3.5
    if raw_val in ["DEFERRE_ANTERIEURS", "DA", "A"]:
        return "DA", 3.0
    return "عادي", 0.0

def evaluate_trot_lab_v5(reunion_num, course_obj, date_str, hippo):
    disc = (course_obj.get("discipline") or "").upper()
    if disc not in ["ATTELE", "MONTE"]:
        return {"status": "rejected", "reason": "ليس سباق Trot"}

    # استبعاد سباقات المتدربين والهواة (Apprentis / Lads / Amateurs)
    libelle_full = ((course_obj.get("libelle") or "") + " " + (course_obj.get("conditions") or "")).upper()
    if any(k in libelle_full for k in ["APPRENTI", "LADS", "AMATEUR"]):
        return {"status": "rejected", "reason": "سباق متدربين أو هواة (Apprentis/Lads/Amateurs)"}

    nb_partants = course_obj.get("nombreDeclaresPartants", 0) or 0
    if not (8 <= nb_partants <= 14):
        return {"status": "rejected", "reason": f"عدد المشاركين ({nb_partants}) خارج النطاق (8-14)"}

    c_num = course_obj.get("numOrdre")
    url = build_pmu_url(f"{date_str}/R{reunion_num}/C{c_num}/participants")
    data = fetch_json(url)
    if not data or "participants" not in data:
        return {"status": "rejected", "reason": "بيانات المشاركين غير متوفرة"}

    partants = [p for p in data["participants"] if p.get("statut") == "PARTANT"]
    if not (8 <= len(partants) <= 14):
        return {"status": "rejected", "reason": f"عدد المشاركين الفعلي ({len(partants)}) خارج النطاق"}

    ages = [p.get("age", 0) or 0 for p in partants if p.get("age")]
    if ages and min(ages) < 4:
        return {"status": "rejected", "reason": f"سباق خيول صغار ({min(ages)} سنوات)"}

    is_autostart = "AUTOSTART" in libelle_full
    distances = [p.get("distance", 0) or 0 for p in partants if p.get("distance")]
    min_dist = min(distances) if distances else 0
    has_recul = len(set(distances)) > 1

    valid_rks = sorted([p.get("reductionKilometrique") for p in partants if (p.get("reductionKilometrique") or 0) > 50000])
    best_rk_in_race = valid_rks[0] if valid_rks else None
    second_best_rk = valid_rks[1] if len(valid_rks) > 1 else best_rk_in_race

    top_drivers = [
        "BAZIRE", "RAFFIN", "ABRIVARD", "NIVARD", "ROCHARD", "MOTTIER",
        "THOMAIN", "LEBOURGEOIS", "PLOQUIN", "GELORMINI", "DUVALDESTIN",
        "BIGEON", "COLLETTE", "LAGADEUC", "VERVA", "GUINHUT", "OUVRIE"
    ]

    analyzed_trot = []
    for p in partants:
        num = p.get("numPmu")
        nom = p.get("nom", "")
        courses = p.get("nombreCourses", 0) or 0
        victoires = p.get("nombreVictoires", 0) or 0
        places = p.get("nombrePlaces", 0) or 0

        if courses < 4:
            continue

        podium_rate = ((victoires + places) / courses) * 100.0
        musique = p.get("musique", "")
        top3_rec, disq_rec = parse_musique(musique)

        if disq_rec >= 2:
            continue

        # 1. نقاط البوديوم والنتائج الحديثة
        podium_score = (podium_rate * 0.42) + (top3_rec * 4.5) - (disq_rec * 6.0)

        # 2. نقاط السرعة الكيلومترية المعززة (Réduction kilométrique)
        rk = p.get("reductionKilometrique") or 0
        speed_score = 0.0
        is_top2_speed = False
        if best_rk_in_race and rk > 50000:
            diff_sec = (rk - best_rk_in_race) / 1000.0
            speed_score = max(0.0, 32.0 - (diff_sec * 8.5))
            if second_best_rk and rk <= second_best_rk:
                speed_score += 4.5  # مكافأة خاصة لأسرع حصانين توقيتاً في السباق
                is_top2_speed = True

        # 3. مكافأة الحذاء الاختيارية
        shoe_label, shoe_bonus = get_optional_shoe_bonus(p)

        # 4. نقاط السائق المحترف
        driver = (p.get("driver") or "").upper()
        trainer = (p.get("entraineur") or "").upper()
        is_top_driver = any(ed in driver for ed in top_drivers)
        driver_score = 14.0 if is_top_driver else 0.0
        if any(ed in trainer for ed in top_drivers):
            driver_score += 4.0

        # 5. أفضلية المسار والانطلاق
        pos_score = 0.0
        if is_autostart and 1 <= num <= 6:
            pos_score = 5.5
        elif has_recul and (p.get("distance") or 0) == min_dist:
            pos_score = 4.5

        cote = float((p.get("dernierRapportDirect", {}) or {}).get("rapport") or \
                     (p.get("dernierRapportReference", {}) or {}).get("rapport") or 8.0)

        total_trot_score = round(speed_score + podium_score + shoe_bonus + driver_score + pos_score, 2)

        analyzed_trot.append({
            "num": num,
            "nom": nom,
            "rk": rk,
            "rk_str": format_rk(rk),
            "is_top2_speed": is_top2_speed,
            "podium": round(podium_rate, 1),
            "shoe": shoe_label,
            "driver": p.get("driver", ""),
            "is_top_driver": is_top_driver,
            "cote": cote,
            "musique": musique,
            "score": total_trot_score
        })

    if len(analyzed_trot) < 4:
        return {"status": "rejected", "reason": "عدد الخيول المنضبطة قليل جداً"}

    analyzed_trot.sort(key=lambda x: x["score"], reverse=True)

    # الأساس الثابت (Base): الحصان الأول بشرط بوديوم >= 48%
    base_horse = analyzed_trot[0]
    if base_horse["podium"] < 48.0:
        return {"status": "rejected", "reason": f"نسبة بوديوم المرشح الأول ({base_horse['num']}) ضعيفة ({base_horse['podium']}%)"}

    # الشريك الثاني (Partner): أفضل حصان تالٍ ببويديوم >= 42%
    valid_partners = [h for h in analyzed_trot[1:] if h["podium"] >= 42.0]
    if len(valid_partners) < 2:
        return {"status": "rejected", "reason": "لا يوجد عدد كافٍ من الشركاء المؤهلين (بوديوم >= 42%)"}

    partner_horse = valid_partners[0]
    next_partner = valid_partners[1]
    gap_to_third = round(partner_horse["score"] - next_partner["score"], 2)

    # ضبط عتبة الأمان إلى 1.0 نقطة
    if gap_to_third < 1.0:
        return {"status": "rejected", "reason": f"تقارب شديد مع المركز الثالث (الفارق {gap_to_third} نقطة فقط)"}

    start_type = "Autostart" if is_autostart else ("Recul +25m" if has_recul else "Volté")
    return {
        "status": "qualified",
        "reunion": reunion_num,
        "course": c_num,
        "hippo": hippo,
        "disc": disc,
        "nb": len(partants),
        "start_type": start_type,
        "top1": base_horse,
        "top2": partner_horse,
        "gap": gap_to_third
    }

def analyze_geny_musique(musique_line):
    tokens = re.findall(r'(\d+|D|A|T|R)[a-z]', musique_line)
    if not tokens:
        return 0.0, 0, ""
    recent = tokens[:5]
    score = 0.0
    disq = 0
    for idx, t in enumerate(recent):
        weight = 1.0 if idx < 2 else 0.65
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

        musique_pts, disq_count, musique_str = 0.0, 0, "-"
        for line in block:
            if re.match(r'^([0-9DATR]+[a-z]){2,}', line):
                musique_pts, disq_count, musique_str = analyze_geny_musique(line)
                break

        elite_hits = sum(1 for name in elites if name in block_joined)
        harmony_pts = min(14.0, elite_hits * 5.0)

        is_d4 = bool(re.search(r'\bd4\b', block_joined))
        is_dadp = bool(re.search(r'\b(da|dp)\b', block_joined))
        shoe_pts = 5.0 if is_d4 else (3.0 if is_dadp else 0.0)

        d4_surprise_bonus = 0.0
        signal_tag = ""
        if is_d4 and 8.0 <= pmu_odds <= 16.0:
            if musique_pts < 0:
                musique_pts = round(musique_pts * 0.25, 1)
            d4_surprise_bonus = 18.0
            if elite_hits > 0:
                d4_surprise_bonus += 5.0
            signal_tag = "🔥 D4 مفاجئ"

        market_base = min(18.0, 75.0 / pmu_odds)
        value_sweetspot = 6.0 if (6.5 <= pmu_odds <= 16.0 and (elite_hits > 0 or is_dadp) and d4_surprise_bonus == 0) else 0.0
        fav_trap_penalty = -6.0 if (pmu_odds < 4.5 and disq_count >= 2) else 0.0
        press_pts = min(6.0, press_mentions.get(horse_num, 0) * 1.5)

        total_score = round(
            market_base +
            musique_pts +
            harmony_pts +
            shoe_pts +
            d4_surprise_bonus +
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
            "إشارة ذكية": signal_tag if signal_tag else ("D4" if is_d4 else ("DA/DP" if is_dadp else "-")),
            "نقاط الفورمة والنخبة": round(musique_pts + harmony_pts + shoe_pts + d4_surprise_bonus, 1),
            "الاحتمال %": implied_prob,
            "التقييم الشامل": total_score
        })

    results.sort(key=lambda x: x["التقييم الشامل"], reverse=True)
    return results

st.title("🏇 Turf AI — Sorec Pro")

tab_trot, tab1, tab2, tab3 = st.tabs([
    "🧪 مختبر Trot V5",
    "🏆 السباقات الذهبية",
    "📊 سجل الاختبار",
    "📋 محلل Geny V4"
])

with tab_trot:
    st.subheader("🧪 مختبر Trot V5 + حاسبة رهان e-sorec")
    st.caption("السرعة الكيلومترية المعززة + نخبة السائقين + تسعير Couplé Placé بوحدة 12 درهم.")

    c_t1, c_t2, c_t3 = st.columns(3)
    trot_date = c_t1.date_input("تاريخ الفحص:", datetime.date.today(), key="trot_date_input")
    trot_target_profit = c_t2.number_input("الربح الصافي (DH):", value=450, step=50, key="trot_profit")
    trot_bankroll = c_t3.number_input("رأس المال (DH):", value=2000, step=100, key="trot_bankroll")
    trot_date_str = trot_date.strftime("%d%m%Y")

    if st.button("🔬 تشغيل مختبر Trot V5 على برنامج اليوم", use_container_width=True):
        prog_trot = fetch_json(build_pmu_url(trot_date_str))
        if not prog_trot or "programme" not in prog_trot:
            st.error("تعذر جلب برنامج هذا اليوم من PMU.")
        else:
            reunions_fra = [r for r in prog_trot["programme"].get("reunions", []) if (r.get("pays", {}) or {}).get("code") == "FRA"]
            qualified_races = []
            rejected_summary = []

            with st.spinner("جاري فحص سباقات الـ Trot وتطبيق معادلة V5 وحساب رهانات e-sorec..."):
                for r in reunions_fra:
                    r_num = r.get("numOfficiel")
                    hippo = (r.get("hippodrome", {}) or {}).get("libelleCourt", "")
                    for c in r.get("courses", []):
                        disc = (c.get("discipline") or "").upper()
                        if disc in ["ATTELE", "MONTE"]:
                            eval_res = evaluate_trot_lab_v5(r_num, c, trot_date_str, hippo)
                            if eval_res["status"] == "qualified":
                                qualified_races.append(eval_res)
                            else:
                                rejected_summary.append(f"R{r_num} C{c.get('numOrdre')} ({hippo}): {eval_res['reason']}")

            if qualified_races:
                st.success(f"🎯 اجتاز مصفاة V5 الصارمة **{len(qualified_races)}** سباق Trot مؤهل اليوم:")
                for q in qualified_races:
                    h1 = q["top1"]
                    h2 = q["top2"]
                    pair_txt = f"{h1['num']} - {h2['num']}"

                    # تقدير عائد Couplé Placé بناءً على كوطة الحصانين وحساب مضاعفات 12 درهم
                    c1_val = max(1.8, h1["cote"])
                    c2_val = max(1.8, h2["cote"])
                    est_cp_return = round(1.45 + (math.sqrt(c1_val * c2_val) * 0.42), 2)
                    raw_stake = trot_target_profit / max(0.5, (est_cp_return - 1.0))
                    stake_12 = max(12, int(math.ceil(raw_stake / 12.0) * 12))
                    is_bet_safe = (est_cp_return >= 2.1 and stake_12 <= (trot_bankroll * 0.25))

                    speed_badge1 = " ⚡" if h1["is_top2_speed"] else ""
                    speed_badge2 = " ⚡" if h2["is_top2_speed"] else ""

                    bet_html = (
                        f'<div class="sorec-bet-bar">✅ <b>أمر e-sorec: راهن الآن (Couplé Placé - P)</b> | العائد التقديري: <b>{est_cp_return}</b> | مبلغ الرهان: <b>{stake_12} درهم</b> ({stake_12 // 12} تذاكر × 12 DH)</div>'
                        if is_bet_safe else
                        f'<div class="sorec-skip-bar">⛔ <b>أمر e-sorec: لا تراهن</b> | العائد التقديري ({est_cp_return}) منخفض أو الرهان المطلوب ({stake_12} DH) يتجاوز سقف الأمان</div>'
                    )

                    st.markdown(f"""
                    <div class="trot-card">
                        <div class="trot-header">🏇 R{q['reunion']} C{q['course']} — {q['hippo']} ({q['disc']} | {q['start_type']} | {q['nb']} خيول)</div>
                        <div class="trot-pair">ثنائي Couplé Placé: {pair_txt}</div>
                        <div class="trot-reason">
                            • <b>الأساس (Base) رقم {h1['num']} ({h1['nom']})</b>: توقيت <code>{h1['rk_str']}</code>{speed_badge1} | بوديوم <b>{h1['podium']}%</b> | كوطة <b>{h1['cote']}</b> | سائق: <b>{h1['driver']}</b><br>
                            • <b>الشريك الثاني رقم {h2['num']} ({h2['nom']})</b>: توقيت <code>{h2['rk_str']}</code>{speed_badge2} | بوديوم <b>{h2['podium']}%</b> | كوطة <b>{h2['cote']}</b> | سائق: <b>{h2['driver']}</b><br>
                            • <b>فارق الأمان عن الشريك التالي:</b> +{q['gap']} نقطة
                        </div>
                        {bet_html}
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.warning("⛔ لم يجتز أي سباق Trot شروط التأهيل الصارمة اليوم (قرار المختبر: لا تراهن).")

            with st.expander(f"📋 عرض السباقات المستبعدة وأسباب رفضها ({len(rejected_summary)})"):
                for r_line in rejected_summary:
                    st.write(f"• {r_line}")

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
    st.subheader("📋 محلل صفحة Geny V4 (كاشف D4 المفاجئ)")
    col_t1, col_t2 = st.columns(2)
    target_profit = col_t1.number_input("هدف الربح الصافي (درهم):", value=450, step=50)
    bankroll = col_t2.number_input("رأس المال المتاح (درهم):", value=2000, step=100)

    pasted_geny = st.text_area(
        "الصق نص صفحة Geny كاملة هنا (تحديد الكل -> نسخ -> لصق):",
        height=180,
        placeholder="الصق هنا ما نسخته من صفحة partants-pronostics في موقع Geny..."
    )

    if st.button("🚀 تحليل السباق الآن (V4)", use_container_width=True):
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
