٨import streamlit as st
import re
import pandas as pd

st.set_page_config(page_title="محلل السباقات الشامل", page_icon="🏇", layout="centered")

st.title("🏇 محلل السباقات الذكي (Geny + RAS)")
st.write("ألصق نص السباق من **Geny** أو من **Racing and Sports (Neurals)** وسيتعرف عليه التطبيق تلقائياً:")

raw_page_text = st.text_area("نص صفحة السباق:", height=160, placeholder="ألصق النص المنسوخ هنا...")

if st.button("🚀 تحليل السباق الآن", use_container_width=True):
    if not raw_page_text.strip():
        st.warning("⚠️ المربع فارغ! ألصق نص صفحة السباق أولاً.")

    # ==========================================================
    # المسار الأول: إذا كان النص من موقع Racing and Sports (RAS)
    # ==========================================================
    elif "Neurals" in raw_page_text or "TABHorse" in raw_page_text or "TABHORSE" in raw_page_text:
        st.info("📡 تم التعرف على بيانات **Racing and Sports (Neurals)**")

        # النمط يبحث عن: [رقم الخيل] [الاسم] [الوزن] [NR] $[PR] [BP]
        pattern_ras = r'(?<!\d)(\d{1,2})([A-Z\'\-\s]+?)(\d{2}\.\d)(\d+\.\d+)\$(\d+(?:\.\d+)?)(\d{1,2})\b'
        matches = re.findall(pattern_ras, raw_page_text)

        ras_results = []
        if matches:
            max_nr = max([float(m[3]) for m in matches]) if matches else 1.0
            for m in matches:
                tab_num = int(m[0])
                # تجاهل الأرقام الخاطئة التي ليست أرقام خيول (مثل 95 أو 39)
                if not (1 <= tab_num <= 24):
                    continue
                full_text = m[1].strip()
                wt = float(m[2])
                nr_score = float(m[3])
                price = float(m[4])
                bp = int(m[5])

                # استخراج اسم الحصان فقط
                horse_name = full_text[:18].strip()

                # حساب التقييم الذكي لمؤشرات RAS
                score = 0.0
                reasons = []

                # 1. مؤشر الشبكة العصبية NR (حتى 50 نقطة)
                nr_pts = (nr_score / max_nr) * 50
                score += nr_pts
                if nr_score == max_nr:
                    reasons.append("🧠 أعلى تقييم عصبي (NR)")
                elif nr_pts >= 35:
                    reasons.append("⚡ تقييم NR قوي")

                # 2. أفضلية البوابة الداخلية (BP 1-4)
                if 1 <= bp <= 4:
                    score += 12
                    reasons.append(f"🚪 بوابة داخلية ({bp})")
                elif bp >= 10:
                    score -= 4

                # 3. ميزة الوزن الخفيف
                if wt <= 55.5:
                    score += 8
                    reasons.append(f"⚖️ وزن خفيف ({wt}kg)")

                # 4. القيمة مقارنة بالسعر المتوقع (PR)
                if price <= 4.5:
                    score += 10
                    reasons.append("🔥 مرشح السوق")
                elif nr_pts >= 30 and price >= 8.0:
                    score += 12
                    reasons.append(f"💎 قيمة خفية (${price})")

                ras_results.append({
                    'رقم': f"#{tab_num}",
                    'الحصان': horse_name,
                    'البوابة': bp,
                    'NR_مؤشر': nr_score,
                    'السعر_PR': f"${price}",
                    'التقييم_الكلي': round(score, 1),
                    'أسباب_القوة': " + ".join(reasons) if reasons else "-"
                })

            df_ras = pd.DataFrame(ras_results).sort_values(by='التقييم_الكلي', ascending=False)
            st.success(f"✅ تم تحليل {len(df_ras)} خيول بنجاح من مؤشرات RAS!")
            st.dataframe(df_ras, use_container_width=True, hide_index=True)

            top_ras = df_ras['رقم'].tolist()
            st.subheader("🎯 الخلاصة المقترحة")
            if len(top_ras) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_ras[0]} و {top_ras[1]}")
            if len(top_ras) >= 4:
                st.write(f"**المكملات (Trio):** {top_ras[2]} ، {top_ras[3]}")
        else:
            st.error("❌ لم يتمكن الكود من قراءة جدول RAS، تأكد من نسخ جدول الخيول بالكامل.")

    # ==========================================================
    # المسار الثاني: إذا كان النص من موقع Geny
    # ==========================================================
    else:
        st.info("📡 تم التعرف على بيانات **Geny Courses**")
        press_scores = {}

        if "Favoris" in raw_page_text:
            _, _, fav_sec = raw_page_text.partition("Favoris")
            fav_part, _, opp_part = fav_sec.partition("Opposants")
            opp_part, _, _ = opp_part.partition("Outsiders")
            for h in re.findall(r'\b(\d{1,2})\s+Casaque\b', fav_part):
                press_scores[int(h)] = press_scores.get(int(h), 0) + 25
            for h in re.findall(r'\b(\d{1,2})\s+Casaque\b', opp_part):
                press_scores[int(h)] = press_scores.get(int(h), 0) + 15

        if "Synthèse de la presse" in raw_page_text:
            _, _, syn_sec = raw_page_text.partition("Synthèse de la presse")
            syn_sec, _, _ = syn_sec.partition("COURSES DE RÉFÉRENCE")
            for h_s, pts_s in re.findall(r'\b(\d{1,2})\s+Casaque\s+.*?\b(\d{1,3})\s*pts\b', syn_sec):
                press_scores[int(h_s)] = press_scores.get(int(h_s), 0) + (int(pts_s) / 3)
            for h_s, fois_s in re.findall(r'\b(\d{1,2})\s+Casaque\s+.*?\b(\d{1,2})\s*fois\b', syn_sec):
                press_scores[int(h_s)] = press_scores.get(int(h_s), 0) + (int(fois_s) * 4)

        fast_horses = []
        if "Les plus rapides sur le parcours" in raw_page_text:
            _, _, fast_sec = raw_page_text.partition("Les plus rapides sur le parcours")
            fast_sec, _, _ = fast_sec.partition("PRONOSTIC")
            fast_horses = [int(x) for x in re.findall(r'\b(\d{1,2})\.\s+[A-Z]', fast_sec)]

        last_minute_horses = []
        if "Dernière minute" in raw_page_text:
            _, _, dm_sec = raw_page_text.partition("Dernière minute")
            dm_sec, _, _ = dm_sec.partition("SÉLECTIONS")
            last_minute_horses = [int(x) for x in re.findall(r'\((\d{1,2})\)', dm_sec)]

        partants_section, _, _ = raw_page_text.partition("PRONOSTIC")
        chunks = re.split(r'(?=\b\d{1,2}\s+Casaque\b)', partants_section)

        elite_names = [
            'RAFFIN', 'ABRIVARD', 'ROCHARD', 'NIVARD', 'GELORMINI', 'THOMAIN', 'PLOQUIN', 'MOTTIER',
            'BAZIRE', 'LEVESQUE', 'GUYON', 'BARZALONA', 'SOUMILLON', 'PASQUIER', 'DEMURO', 'ORANI',
            'GRANDIN', 'BESNIER', 'BACHELOT', 'PICCONE', 'CRASTUS', 'MENDIZABAL'
        ]

        results = []
        for chunk in chunks:
            m_num = re.match(r'^(\d{1,2})\s+Casaque\b', chunk.strip())
            if not m_num:
                continue
            h_num = int(m_num.group(1))
            chunk_upper = chunk.upper()
            clean_chunk = re.sub(r'\d+\s*(?:m|kg|€)', '', chunk)
            nums = re.findall(r'\b\d+(?:[.,]\d+)?\b', clean_chunk)
            if len(nums) < 2:
                continue
            pmu_odd = float(nums[-2].replace(',', '.'))
            geny_odd = float(nums[-1].replace(',', '.'))
            if not (1.1 <= pmu_odd <= 350.0):
                continue

            score = 0.0
            reasons = []

            p_val = press_scores.get(h_num, 0)
            if p_val > 0:
                score += min(30, p_val)
                if p_val >= 20:
                    reasons.append("📰 صحافة")

            m_musique = re.search(r'\b([0-9DaTmApPhHsScC\(\)]{5,})', chunk)
            if m_musique:
                musique = re.sub(r'\(\d+\)', '', m_musique.group(1))
                recent = re.findall(r'[0-9DT]', musique)[:3]
                weights = [1.5, 1.0, 0.7]
                form_val = 0
                for idx, res_char in enumerate(recent):
                    w = weights[idx]
                    if res_char == '1':
                        form_val += 10 * w
                    elif res_char == '2':
                        form_val += 7 * w
                    elif res_char == '3':
                        form_val += 5 * w
                    elif res_char in ('4', '5'):
                        form_val += 2 * w
                    elif res_char in ('D', 'T') and idx == 0:
                        form_val -= 5
                score += max(0, form_val)
                if form_val >= 14:
                    reasons.append("⚡ فورمة")

            if geny_odd > 1.0 and pmu_odd > 1.0:
                if geny_odd <= pmu_odd * 0.65 and geny_odd <= 16.0:
                    score += 12
                    reasons.append(f"📉 هبوط({geny_odd})")
                elif pmu_odd <= 7.0:
                    score += 10
                    reasons.append("🔥 مرشح")

            if h_num in fast_horses:
                score += 10
                reasons.append("⏱️ سريع")
            if h_num in last_minute_horses:
                score += 12
                reasons.append("🚨 لحظة أخيرة")
            if any(elite in chunk_upper for elite in elite_names):
                score += 8
                reasons.append("🏆 نخبة")

            results.append({
                'الحصان': f"#{h_num}",
                'PMU': pmu_odd,
                'Genybet': geny_odd,
                'التقييم': round(score, 1),
                'أسباب_القوة': " + ".join(reasons) if reasons else "-"
            })

        if len(results) < 3:
            st.error("❌ تأكد من نسخ الصفحة كاملة من الأعلى إلى الأسفل.")
        else:
            df = pd.DataFrame(results).sort_values(by='التقييم', ascending=False)
            st.success(f"✅ تم تحليل {len(df)} حصاناً بنجاح!")
            st.dataframe(df.head(7), use_container_width=True, hide_index=True)

            top_list = df['الحصان'].tolist()
            st.subheader("🎯 الخلاصة المقترحة")
            if len(top_list) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_list[0]} و {top_list[1]}")
            if len(top_list) >= 5:
            if len(top_list) >= 5:
                st.write(f"**المكملات (Trio / Quinté):** {top_list} ، {top_list} ، {top_list}")
