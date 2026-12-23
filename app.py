import datetime
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Turf-App Radar", page_icon="🐎", layout="centered")

st.title("🐎 كاشف الأسرار - Turf-App Pro")
st.caption("تحليل تلقائي للحدوة (D4/DA)، التوقيت الكيلومتري، وتناغم الجوكي والمدرب")


def fetch_reunions(date_str):
    url = (
        f"https://pmu.fr{date_str}"
    )
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json().get("programme", {}).get("reunions", [])
    except Exception:
        return []
    return []


def fetch_participants(date_str, r_num, c_num):
    url = f"https://pmu.fr{date_str}/R{r_num}/C{c_num}/participants"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json().get("participants", [])
    except Exception:
        return []
    return []


def format_chrono(ms):
    if not ms or not isinstance(ms, (int, float)) or ms <= 0:
        return "-"
    total_sec = ms / 1000.0
    mins = int(total_sec // 60)
    secs = total_sec % 60
    return f"{mins}'{secs:04.1f}"


def parse_deferrage(def_raw):
    mapping = {
        "DEFERRE_QUATRE": "D4",
        "DEFERRE_ANTERIEURS": "DA",
        "DEFERRE_POSTERIEURS": "DP",
        "PROTEGE_QUATRE": "P4",
        "PROTEGE_ANTERIEURS": "PA",
        "PROTEGE_POSTERIEURS": "PP",
    }
    return mapping.get(def_raw, "-")


selected_date = st.date_input("اختر تاريخ السباق:", datetime.date.today())
date_formatted = selected_date.strftime("%d%m%Y")

reunions = fetch_reunions(date_formatted)

if not reunions:
    st.warning("لا توجد سباقات متاحة حالياً لهذا التاريخ أو تعذر الاتصال.")
else:
    reunion_options = {
        f"R{r.get('numOfficiel')} - {r.get('hippodrome', {}).get('libelleCourt', '')}": (
            r
        )
        for r in reunions
    }
    selected_r_label = st.selectbox(
        "اختر الاجتماع (المضمار):", list(reunion_options.keys())
    )
    selected_r = reunion_options[selected_r_label]
    r_num = selected_r.get("numOfficiel")

    courses = selected_r.get("courses", [])
    course_options = {
        f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in courses
    }
    selected_c_label = st.selectbox(
        "اختر السباق:", list(course_options.keys())
    )
    selected_c = course_options[selected_c_label]
    c_num = selected_c.get("numOrdre")
    is_autostart = "AUTOSTART" in str(selected_c.get("conditions", "")).upper() or "AUTOSTART" in str(selected_c.get("libelle", "")).upper()

    if st.button("🚀 فحص الإشارات واستخراج الرقمين", use_container_width=True):
        with st.spinner("جاري تحليل الحدوة والتوقيت والاحتمالات..."):
            participants = fetch_participants(date_formatted, r_num, c_num)

        if not participants:
            st.error("تعذر جلب المشاركين في هذا السباق.")
        else:
            active_horses = [
                p for p in participants if p.get("statut") != "NON_PARTANT"
            ]

            # استخراج أسرع 3 توقيتات كيلومترية في السباق
            chronos = sorted([
                p.get("reductionKilometrique")
                for p in active_horses
                if isinstance(p.get("reductionKilometrique"), (int, float))
                and p.get("reductionKilometrique") > 0
            ])
            top_chronos = chronos[:3]

            # استخراج أعلى الأرباح
            gains = sorted(
                [
                    p.get("gainsParticipant", {}).get("gainsCarriere", 0)
                    for p in active_horses
                ],
                reverse=True,
            )
            top_gain = gains[0] if gains else 0

            rows = []
            for p in active_horses:
                num = p.get("numPmu")
                nom = p.get("nom", "")
                jockey = p.get("driver", "غير معروف")
                trainer = p.get("entraineur", "غير معروف")
                musique = p.get("musique", "")
                cote = p.get("dernierRapportDirect", {}).get("rapport", 99.0)
                def_code = parse_deferrage(p.get("deferrage", ""))
                chrono_ms = p.get("reductionKilometrique", 0)
                gain_carriere = p.get("gainsParticipant", {}).get("gainsCarriere", 0)

                score = 0
                signals = []

                # 1. تحليل الحدوة (Deferrage)
                if def_code == "D4":
                    score += 25
                    signals.append("D4")
                elif def_code in ["DA", "DP"]:
                    score += 15
                    signals.append(def_code)
                elif def_code in ["P4", "PA", "PP"]:
                    score += 10
                    signals.append(def_code)

                # 2. تحليل التوقيت الكيلومتري (السرعة)
                if chrono_ms in top_chronos:
                    rank = top_chronos.index(chrono_ms) + 1
                    pts = 30 if rank == 1 else (20 if rank == 2 else 10)
                    score += pts
                    signals.append(f"SPD-{rank}")

                # 3. ميزة الصف الأول في Autostart
                if is_autostart and isinstance(num, int) and 1 <= num <= 9:
                    score += 15
                    signals.append("AUTO-1")

                # 4. أعلى الأرباح (خبرة الحصان)
                if top_gain > 0 and gain_carriere == top_gain:
                    score += 15
                    signals.append("TOP-GAIN")

                # 5. تحليل آخر 3 سباقات (الموسيقى)
                recent_form = [c for c in musique if c.isdigit()][:3]
                for pos in recent_form:
                    if pos == "1":
                        score += 20
                    elif pos == "2":
                        score += 12
                    elif pos == "3":
                        score += 6

                # 6. تناغم المدرب والجوكي
                if (
                    jockey
                    and trainer
                    and (
                        jockey.split()[-1] == trainer.split()[-1]
                        or jockey == trainer
                    )
                ):
                    score += 15
                    signals.append("HARMONY")

                # 7. فلتر السعر (Cote) لتجنب الفخاخ الجماهيرية
                if isinstance(cote, (int, float)):
                    if 3.5 <= cote <= 14.0:
                        score += 20
                        signals.append("VALUE")
                    elif cote < 2.5:
                        score -= 10  # خصم بسيط للمرشح المبالغ فيه لتجنب سقوط المفضلين
                        signals.append("FAV-RISK")

                rows.append({
                    "الرقم": num,
                    "الحصان": nom,
                    "الحدوة": def_code,
                    "التوقيت": format_chrono(chrono_ms),
                    "الإشارات": " | ".join(signals) if signals else "-",
                    "السعر": cote,
                    "النقاط": score,
                })

            df = pd.DataFrame(rows).sort_values(by="النقاط", ascending=False)

            st.subheader("🎯 القرار النهائي للسباق")
            if len(df) >= 2:
                top_two = df.head(2)
                num1 = int(top_two.iloc[0]["الرقم"])
                num2 = int(top_two.iloc[1]["الرقم"])
                score1 = top_two.iloc[0]["النقاط"]
                score2 = top_two.iloc[1]["النقاط"]

                # أمر الرهان الصارم بناءً على وضوح الإشارات
                if score1 >= 60 and score2 >= 45 and len(df) >= 8:
                    st.success(f"✅ **العب (BET)** — الرقمان: **{num1} - {num2}**")
                else:
                    st.error(f"⛔ **لا تلعب (DO NOT BET)** — الإشارات غير كافية (أقرب رقمين: {num1} - {num2})")

            st.subheader("📊 جدول تحليل الإشارات")
            st.dataframe(df, use_container_width=True, hide_index=True)

