import datetime
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="كاسر المنطق - Anti-Logic Radar", page_icon="⚡", layout="centered")

st.title("⚡ كاسر المنطق - صائد المفاجآت")
st.caption("استبعاد المرشحين التقليديين والبحث عن الخيول المموهة ذات الأسعار المرتفعة")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"


def fetch_reunions(date_str):
    url = BASE_DOMAIN + BASE_PATH + date_str
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            return res.json().get("programme", {}).get("reunions", []), None
        return [], f"رمز الاستجابة: {res.status_code}"
    except Exception as e:
        return [], str(e)


def fetch_participants(date_str, r_num, c_num):
    url = f"{BASE_DOMAIN}{BASE_PATH}{date_str}/R{r_num}/C{c_num}/participants"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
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

reunions, error_msg = fetch_reunions(date_formatted)

if not reunions:
    st.warning("لم يتم سحب السباقات تلقائياً لهذا التاريخ.")
    if error_msg:
        st.caption(f"التفاصيل: {error_msg}")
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
    is_autostart = (
        "AUTOSTART" in str(selected_c.get("conditions", "")).upper()
        or "AUTOSTART" in str(selected_c.get("libelle", "")).upper()
    )

    if st.button("⚡ كشف الخيول ضد المنطق", use_container_width=True):
        with st.spinner("جاري عكس المعادلة وصيد المفاجآت..."):
            participants = fetch_participants(date_formatted, r_num, c_num)

        if not participants:
            st.error("تعذر جلب المشاركين في هذا السباق.")
        else:
            active_horses = [
                p for p in participants if p.get("statut") != "NON_PARTANT"
            ]

            chronos = sorted([
                p.get("reductionKilometrique")
                for p in active_horses
                if isinstance(p.get("reductionKilometrique"), (int, float))
                and p.get("reductionKilometrique") > 0
            ])
            top_chronos = chronos[:5]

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
                poids = p.get("handicapPoids", 0)

                anti_score = 0
                signals = []

                if not isinstance(cote, (int, float)):
                    continue

                # 1. معاقبة المنطق الجماهيري (استبعاد المفضلين)
                if cote < 6.5:
                    anti_score -= 50
                    signals.append("مفضل-مرفوض")
                elif 12.0 <= cote <= 42.0:
                    anti_score += 35
                    signals.append("سعر-مفاجأة")
                elif 42.0 < cote <= 75.0:
                    anti_score += 15
                    signals.append("قنبلة-بعيدة")

                # 2. التمويه في الموسيقى (نتائج أخيرة سيئة تخدع الجمهور)
                recent_form = [c for c in musique if c.isdigit()][:2]
                if recent_form and all(pos in ["0", "7", "8", "9"] for pos in recent_form):
                    anti_score += 25
                    signals.append("موسيقى-مموهة")
                elif recent_form and "1" in recent_form:
                    anti_score -= 20  # فائز مؤخراً = مكشوف للجمهور

                # 3. الدافع الخفي (حافي D4/DA رغم السعر المرتفع)
                if def_code == "D4" and cote >= 10.0:
                    anti_score += 30
                    signals.append("فخ-D4")
                elif def_code in ["DA", "DP"] and cote >= 10.0:
                    anti_score += 20
                    signals.append(f"فخ-{def_code}")

                # 4. سرعة مدفونة (توقيت جيد رغم تجاهل الجمهور)
                if chrono_ms in top_chronos and cote >= 10.0:
                    anti_score += 25
                    signals.append("سرعة-مخفية")

                # 5. تناغم صامت (المدرب يقود حصانه المغمور أو نفس العائلة)
                if (
                    jockey
                    and trainer
                    and (
                        jockey.split()[-1] == trainer.split()[-1]
                        or jockey == trainer
                    )
                    and cote >= 10.0
                ):
                    anti_score += 20
                    signals.append("خطة-مدرب")

                # 6. ميزة الصف الثاني المخفي في Autostart (أرقام 10 إلى 14 بسعر عالٍ)
                if is_autostart and isinstance(num, int) and 10 <= num <= 14 and cote >= 12.0:
                    anti_score += 15
                    signals.append("صف-ثاني-خفي")

                rows.append({
                    "الرقم": num,
                    "الحصان": nom,
                    "الحدوة": def_code,
                    "الموسيقى": musique,
                    "الإشارات العكسية": " | ".join(signals) if signals else "-",
                    "السعر": cote,
                    "نقاط الكسر": anti_score,
                })

            df = pd.DataFrame(rows).sort_values(by="نقاط الكسر", ascending=False)

            st.subheader("🎯 قرار كسر المنطق")
            if len(df) >= 2:
                top_two = df.head(2)
                num1 = int(top_two.iloc[0]["الرقم"])
                num2 = int(top_two.iloc[1]["الرقم"])
                score1 = top_two.iloc[0]["نقاط الكسر"]
                score2 = top_two.iloc[1]["نقاط الكسر"]

                # نلعب فقط عندما يكون السباق مهيأً للانفجار (نقاط كسر عالية وعدد خيول كبير)
                if score1 >= 65 and score2 >= 50 and len(df) >= 10:
                    st.success(f"✅ **العب (BET)** — صيد المفاجأة: **{num1} - {num2}**")
                else:
                    st.error(
                        f"⛔ **لا تلعب (DO NOT BET)** — السباق منطقي جداً للمفضلين (أقرب كاسرين: {num1} - {num2})"
                    )

            st.subheader("📊 جدول كسر الترتيب")
            st.dataframe(df, use_container_width=True, hide_index=True)

