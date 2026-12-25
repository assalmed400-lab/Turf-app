import datetime
import re
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="حدس الخبير Pro - Turf-App", page_icon="👁️", layout="centered")
st.title("👁️ حدس الخبير Pro + كاشف الديفيراج")
st.caption("النسخة المعايرة بناءً على التجارب الحية + ذاكرة 150 يوماً + Écart الفوز")

BASE_DOMAIN = "https://" + "online.turfinfo.api.pmu.fr"
BASE_PATH = "/rest/client/61/programme/"

def smoothed_rate(df, col, target="is_placed", prior=0.22, weight=10):
    stats = df.groupby(col)[target].agg(["count", "sum"])
    return ((stats["sum"] + (prior * weight)) / (stats["count"] + weight)).to_dict()

def compute_win_ecart(df, col):
    target_col = "is_winner" if "is_winner" in df.columns else "is_placed"
    ecart_dict = {}
    for name, group in df.groupby(col):
        vals = group[target_col].tolist()
        count = 0
        for v in reversed(vals):
            if v == 1:
                break
            count += 1
        ecart_dict[name] = count
    return ecart_dict

@st.cache_resource
def load_expert_memory():
    try:
        df_trot = pd.read_csv("trot_history.csv")
        df_trot["pair"] = df_trot["jockey"].astype(str) + "_" + df_trot["trainer"].astype(str)
        t_tr, t_jk, t_pr = smoothed_rate(df_trot, "trainer"), smoothed_rate(df_trot, "jockey"), smoothed_rate(df_trot, "pair", weight=6)
        t_jk_ec, t_tr_ec = compute_win_ecart(df_trot, "jockey"), compute_win_ecart(df_trot, "trainer")

        df_galop = pd.read_csv("galop_history.csv")
        df_galop["pair"] = df_galop["jockey"].astype(str) + "_" + df_galop["trainer"].astype(str)
        g_tr, g_jk, g_pr = smoothed_rate(df_galop, "trainer"), smoothed_rate(df_galop, "jockey"), smoothed_rate(df_galop, "pair", weight=6)
        g_jk_ec, g_tr_ec = compute_win_ecart(df_galop, "jockey"), compute_win_ecart(df_galop, "trainer")

        return (t_tr, t_jk, t_pr, t_jk_ec, t_tr_ec), (g_tr, g_jk, g_pr, g_jk_ec, g_tr_ec)
    except Exception:
        return ({}, {}, {}, {}, {}), ({}, {}, {}, {}, {})

trot_stats, galop_stats = load_expert_memory()

def extract_deferrage_code(p):
    raw = str(p.get("deferrage", "")).upper()
    if "QUATRE" in raw or ("ANTERIEURS" in raw and "POSTERIEURS" in raw) or raw == "D4":
        return "D4"
    if "ANTERIEURS" in raw or raw == "DA":
        return "DA"
    if "POSTERIEURS" in raw or raw == "DP":
        return "DP"
    if "PROTEGE" in raw or raw.startswith("P"):
        return "P4"
    return "-"

def calc_perf_score(musique, cote_direct, cote_ref):
    m_str = str(musique) if musique else ""
    wins = len(re.findall(r"(?:^|[^0-9])1(?:[^0-9]|$)", m_str))
    win_bonus = min(4.5, wins * 0.7)
    price_bonus = 1.5 if (cote_direct > 0 and cote_ref > 0 and cote_direct < cote_ref * 0.85) else 0.0
    return round(min(10.0, 4.0 + win_bonus + price_bonus), 2)

def calc_form_score(musique):
    m_str = str(musique) if musique else ""
    tokens = re.findall(r"([0-9D])[a-zA-Z()]+", m_str)
    score = 5.0
    if len(tokens) >= 1:
        r1 = tokens[0]
        if r1 == "1": score += 3.0
        elif r1 in ["2", "3"]: score += 2.0
        elif r1 in ["4", "5"]: score += 1.0
        elif r1 in ["0", "D"]: score -= 1.5
    if len(tokens) >= 2 and tokens[1] in ["1", "2", "3"]:
        score += 1.5
    return round(min(10.0, max(3.0, score)), 2), tokens

def fetch_json(url):
    try:
        res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return res.json() if res.status_code == 200 else {}
    except Exception:
        return {}

selected_date = st.date_input("اختر تاريخ السباق:", datetime.date.today())
date_formatted = selected_date.strftime("%d%m%Y")
reunions = fetch_json(BASE_DOMAIN + BASE_PATH + date_formatted).get("programme", {}).get("reunions", [])

if not reunions:
    st.warning("لم يتم العثور على سباقات لهذا التاريخ.")
else:
    reunion_options = {f"R{r.get('numOfficiel')} - {r.get('hippodrome', {}).get('libelleCourt', '')}": r for r in reunions}
    selected_r = reunion_options[st.selectbox("اختر المضمار:", list(reunion_options.keys()))]
    r_num = selected_r.get("numOfficiel")
    course_options = {f"C{c.get('numOrdre')} - {c.get('libelle', '')}": c for c in selected_r.get("courses", [])}
    selected_c = course_options[st.selectbox("اختر السباق:", list(course_options.keys()))]
    c_num = selected_c.get("numOrdre")
    is_trot = selected_c.get("discipline", "") in ["ATTELE", "MONTE"]

    if st.button("👁️ قراءة السباق بالنسخة المعايرة", use_container_width=True):
        participants = fetch_json(f"{BASE_DOMAIN}{BASE_PATH}{date_formatted}/R{r_num}/C{c_num}/participants").get("participants", [])
        if not participants:
            st.error("تعذر جلب بيانات المشاركين.")
        else:
            active = [p for p in participants if p.get("statut") != "NON_PARTANT"]
            def_bonus_map = {"D4": 2.5, "DA": 1.5, "DP": 1.5, "P4": 0.6}
            chronos = sorted([p.get("reductionKilometrique", 0) for p in active if isinstance(p.get("reductionKilometrique"), (int, float)) and p.get("reductionKilometrique") > 0])
            best_chrono = chronos[0] if chronos else 0
            trainer_counts = {}
            for p in active:
                tr = str(p.get("entraineur", ""))
                trainer_counts[tr] = trainer_counts.get(tr, 0) + 1

            rows = []
            tr_map, jk_map, pr_map, jk_ecart_map, tr_ecart_map = trot_stats if is_trot else galop_stats

            for p in active:
                num = p.get("numPmu")
                jockey, trainer = str(p.get("driver", "")), str(p.get("entraineur", ""))
                pair = f"{jockey}_{trainer}"
                musique = p.get("musique", "")
                cote_direct = p.get("dernierRapportDirect", {}).get("rapport", 50.0)
                cote_direct = cote_direct if isinstance(cote_direct, (int, float)) and cote_direct > 0 else 50.0
                cote_ref = p.get("rapportReference", {}).get("rapport", cote_direct)
                cote_ref = cote_ref if isinstance(cote_ref, (int, float)) and cote_ref > 0 else cote_direct

                perf_pts = calc_perf_score(musique, cote_direct, cote_ref)
                form_pts, tokens = calc_form_score(musique)
                d_code = extract_deferrage_code(p)
                d_bonus = def_bonus_map.get(d_code, 0.0)
                tr_rate, jk_rate, pr_rate = tr_map.get(trainer, 0.22), jk_map.get(jockey, 0.22), pr_map.get(pair, 0.22)
                jk_ec, tr_ec = jk_ecart_map.get(jockey, 0), tr_ecart_map.get(trainer, 0)
                big_data_bonus = round((pr_rate - 0.22) * 12.0, 2)

                intuition_notes, intuition_bonus = [], 0.0
                chrono = p.get("reductionKilometrique", 0) or 0
                avis = str(p.get("avisEntraineur", "")).upper()

                if best_chrono > 0 and chrono == best_chrono:
                    intuition_notes.append("🚀أسرع توقيت")
                    intuition_bonus += 2.8
                if trainer_counts.get(trainer, 0) == 1 and tr_rate >= 0.25 and cote_direct <= 20.0:
                    intuition_notes.append("🎯هدف مدرب")
                    intuition_bonus += 2.8
                if d_code == "D4" and tokens and tokens[0] in ["0", "D", "6", "7", "8", "9"]:
                    intuition_notes.append("⚡D4 بعد تمويه")
                    intuition_bonus += 2.6
                if avis == "POSITIF" and cote_direct <= 22.0:
                    intuition_notes.append("🟢تفاؤل مدرب")
                    intuition_bonus += 1.4
                if (jk_rate >= 0.25 and jk_ec >= 12) or (tr_rate >= 0.25 and tr_ec >= 12):
                    intuition_notes.append(f"🔥كسر Écart ({max(jk_ec, tr_ec)})")
                    intuition_bonus += 2.2
                elif jk_ec == 0 and jk_rate >= 0.25 and cote_direct <= 25.0:
                    intuition_notes.append("⚡فارس فائز (Écart 0)")
                    intuition_bonus += 1.2
                if jk_rate >= 0.28 and (jk_rate - tr_rate) >= 0.05 and cote_direct <= 28.0:
                    intuition_notes.append("👑فارس نجم")
                    intuition_bonus += 2.0
                if jockey and trainer and (jockey == trainer or jockey.split()[-1] == trainer.split()[-1]):
                    intuition_notes.append("👨‍✈️المدرب يقود")
                    intuition_bonus += 1.2

                longshot_penalty = -3.0 if cote_direct > 35.0 else 0.0
                tech_score = round(perf_pts + form_pts + d_bonus + big_data_bonus + intuition_bonus + longshot_penalty, 2)
                rows.append({"الرقم": num, "الحصان": p.get("nom", ""), "السعر": cote_direct, "Écart الفوز": f"{jk_ec} / {tr_ec}", "حدس الخبير": " + ".join(intuition_notes) if intuition_notes else "عادي", "الديفيراج": d_code, "النقاط الفنية": tech_score})

            df = pd.DataFrame(rows).sort_values(by="النقاط الفنية", ascending=False)
            df.insert(0, "الترتيب", range(1, len(df) + 1))

            st.subheader("🏆 خلاصة حدس الخبير")
            if len(df) >= 2:
                top_two = df.head(2)
                num1, num2 = int(top_two.iloc[0]["الرقم"]), int(top_two.iloc[1]["الرقم"])
                sc1, sc2 = top_two.iloc[0]["النقاط الفنية"], top_two.iloc[1]["النقاط الفنية"]
                note1, note2 = top_two.iloc[0]["حدس الخبير"], top_two.iloc[1]["حدس الخبير"]
                if sc1 >= 13.5 and sc2 >= 12.2 and len(df) >= 7:
                    st.success(f"✅ **العب (BET)** — الرقمان: **{num1} - {num2}**")
                    st.info(f"💡 **سبب الحدس:** رقم **{num1}** ({note1}) | رقم **{num2}** ({note2})")
                else:
                    st.error(f"⛔ **لا تلعب (DO NOT BET)** — غياب الإشارات القوية (أقرب رقمين: {num1} - {num2})")

            st.subheader("📊 جدول قراءة السباق والـ Écart")
            st.dataframe(df, use_container_width=True, hide_index=True)
