import streamlit as st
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
    # المسار الأول: بيانات Racing and Sports (RAS)
    # ==========================================================
    elif "Neurals" in raw_page_text or "TABHorse" in raw_page_text or "TABHORSE" in raw_page_text:
        st.info("📡 تم التعرف على بيانات **Racing and Sports (Neurals)**")
        
        first_table, _, _ = raw_page_text.partition("Set Preference Scale")
        # فصل الخيول الملتصقة عند السعر والبوابة دون تغيير أي شيء آخر
        separated_rows = re.sub(r'(\$\d+\.\d\d?)(\d{1,2})(?=\d{1,2}[A-Z])', r'\1\2\n', first_table)
        pattern_ras = r'(?P<tab>\d{1,2})(?P<names>[A-Z\'\-\&\.\s]+?)(?P<wt>\d{2}\.\d)(?P<nr>\d+\.\d+)\$(?P<pr>\d+(?:\.\d+)?)(?P<bp>\d{1,2})\b'
        
        matches = list(re.finditer(pattern_ras, separated_rows))
        ras_results = []
        
        if matches:
            max_nr = max(float(m.group('nr')) for m in matches)
            for m in matches:
                tab_num = int(m.group('tab'))
                if not (1 <= tab_num <= 24):
                    continue
                raw_names = m.group('names').strip()
                wt = float(m.group('wt'))
                nr_score = float(m.group('nr'))
                price = float(m.group('pr'))
                bp = int(m.group('bp'))
                
                horse_name = raw_names[:16].strip()
                score = 0.0
                reasons = []
                
                nr_pts = (nr_score / max_nr) * 50
                score += nr_pts
                if nr_score == max_nr:
                    reasons.append("🧠 أعلى تقييم NR")
                elif nr_pts >= 35:
                    reasons.append("⚡ NR قوي")
                
                if 1 <= bp <= 4:
                    score += 12
                    reasons.append(f"🚪 بوابة({bp})")
                elif bp >= 10:
                    score -= 4
                
                if wt <= 55.5:
                    score += 8
                    reasons.append(f"⚖️ وزن خفيف({wt})")
                
                if price <= 4.5:
                    score += 10
                    reasons.append("🔥 مرشح")
                elif nr_pts >= 30 and price >= 8.0:
                    score += 12
                    reasons.append(f"💎 قيمة(${price})")
                
                ras_results.append({
                    'رقم': f"#{tab_num}",
                    'الحصان': horse_name,
                    'البوابة': bp,
                    'NR_مؤشر': nr_score,
                    'السعر_PR': f"${price}",
                    'التقييم': round(score, 1),
                    'أسباب_القوة': " + ".join(reasons) if reasons else "-"
                })
                
            df_ras = pd.DataFrame(ras_results).sort_values(by='التقييم', ascending=False)
            st.success(f"✅ تم تحليل {len(df_ras)} خيول بنجاح من مؤشرات RAS!")
            st.dataframe(df_ras, use_container_width=True, hide_index=True)
            
            top_ras = df_ras['رقم'].tolist()
            st.subheader("🎯 الخلاصة المقترحة")
            if len(top_ras) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_ras.pop(0)} و {top_ras.pop(0)}")
            if len(top_ras) >= 2:
                st.write(f"**المكملات (Trio):** {top_ras.pop(0)} ، {top_ras.pop(0)}")
        else:
            st.error("❌ لم يتم العثور على الجدول الأول، تأكد من نسخ الصفحة من الأعلى إلى الأسفل.")

    # ==========================================================
    # المسار الثاني: بيانات Geny Courses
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
            for m in re.finditer(r'\b(?P<h>\d{1,2})\s+Casaque\s+.*?\b(?P<pts>\d{1,3})\s*pts\b', syn_sec):
                h_i = int(m.group('h'))
                press_scores[h_i] = press_scores.get(h_i, 0) + (int(m.group('pts')) / 3)
            for m in re.finditer(r'\b(?P<h>\d{1,2})\s+Casaque\s+.*?\b(?P<fois>\d{1,2})\s*fois\b', syn_sec):
                h_i = int(m.group('h'))
                press_scores[h_i] = press_scores.get(h_i, 0) + (int(m.group('fois')) * 4)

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
            'RAFFIN', 'ABRIVARD', 'ROCHARD', 'NIVARD', 'GELORMINI', 'THOMAIN', 'PLOQUIN',
            'MOTTIER', 'BAZIRE', 'LEVESQUE', 'GUYON', 'BARZALONA', 'SOUMILLON', 'PASQUIER',
            'DEMURO', 'ORANI', 'GRANDIN', 'BESNIER', 'BACHELOT', 'PICCONE', 'CRASTUS', 'MENDIZABAL'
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
                
            geny_odd = float(nums.pop().replace(',', '.'))
            pmu_odd = float(nums.pop().replace(',', '.'))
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
                    if res_char == '1': form_val += 10 * w
                    elif res_char == '2': form_val += 7 * w
                    elif res_char == '3': form_val += 5 * w
                    elif res_char in ('4', '5'): form_val += 2 * w
                    elif res_char in ('D', 'T') and idx == 0: form_val -= 5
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
                st.info(f"**الركيزة الأساسية (Base):** {top_list.pop(0)} و {top_list.pop(0)}")
            if len(top_list) >= 3:
                                st.write(f"**المكملات (Trio / Quinté):** {top_list.pop(0)} ، {top_list.pop(0)} ، {top_list.pop(0)}")

