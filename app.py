    # ==========================================================
    # المسار الثاني: بيانات Boturfers (مثالي لسباقات Trot و Galop)
    # ==========================================================
    elif "Boturfers" in raw_page_text or "CF Cheval" in raw_page_text or "Coeff. de forme" in raw_page_text:
        st.info("📡 تم التعرف على بيانات **Boturfers (تحليل الذكاء الاصطناعي والـ Heatmap)**")
        
        # 1. استخراج ترشيح الذكاء الاصطناعي للموقع (مع تجاهل سطر النتيجة تماماً)
        ai_picks = []
        if "Pronostic vs Arrivée" in raw_page_text:
            _, _, p_sec = raw_page_text.partition("Pronostic vs Arrivée")
            p_lines = [l.strip() for l in p_sec.strip().split('\n') if l.strip()]
            if p_lines:
                first_line = p_lines.pop(0)
                ai_picks = [int(x) for x in re.findall(r'\b(\d{1,2})\b', first_line)]
        elif "Pronostic" in raw_page_text:
            _, _, p_sec = raw_page_text.partition("Pronostic")
            p_sec, _, _ = p_sec.partition("Comparateur")
            ai_picks = [int(x) for x in re.findall(r'\b(\d{1,2})\b', p_sec)][:8]

        # 2. قراءة جدول المشاركين من قسم Les partants حتى Lexique
        _, _, partants_sec = raw_page_text.partition("Les partants")
        table_text, _, _ = partants_sec.partition("Lexique")
        
        bot_results = []
        lines = [l.strip() for l in table_text.split('\n') if l.strip()]
        
        current_num = None
        current_name = ""
        current_coeffs = []
        
        for line in lines:
            if "CF Cheval" in line or "Ordonner par" in line:
                continue
                
            m_num = re.match(r'^(\d{1,2})(?:\s+([A-ZÀ-Ÿ\'\-\s]{3,}))?$', line)
            if m_num and 1 <= int(m_num.group(1)) <= 20 and len(line) < 35:
                if current_num is not None and len(current_coeffs) >= 3:
                    bot_results.append((current_num, current_name, current_coeffs))
                current_num = int(m_num.group(1))
                current_name = m_num.group(2).strip() if m_num.group(2) else f"حصان #{current_num}"
                current_coeffs = []
                continue
                
            if current_num is not None:
                if current_name.startswith("حصان #") and re.match(r'^[A-ZÀ-Ÿ\'\-\s]{3,25}$', line):
                    current_name = line.strip()
                found_nums = re.findall(r'\b(\d{1,2}[.,]\d)\b', line)
                for fn in found_nums:
                    val = float(fn.replace(',', '.'))
                    if 0.0 <= val <= 10.0:
                        current_coeffs.append(val)
                        
        if current_num is not None and len(current_coeffs) >= 3:
            bot_results.append((current_num, current_name, current_coeffs))

        final_bot = []
        for h_num, h_name, coeffs in bot_results:
            cf_list = coeffs[:3]
            cr_list = coeffs[3:6]
            ap_list = coeffs[6:9]
            
            cf_avg = sum(cf_list) / len(cf_list) if cf_list else 0
            cr_avg = sum(cr_list) / len(cr_list) if cr_list else 0
            ap_avg = sum(ap_list) / len(ap_list) if ap_list else 0
            
            score = (cf_avg * 3.5) + (cr_avg * 3.5) + (ap_avg * 2.0)
            reasons = []
            
            if cf_avg >= 6.0:
                reasons.append(f"⚡ فورمة({round(cf_avg,1)})")
            if cr_avg >= 6.0:
                reasons.append(f"🏆 نجاح({round(cr_avg,1)})")
            if ap_avg >= 6.5:
                reasons.append(f"🎯 ملاءمة({round(ap_avg,1)})")
            if h_num in ai_picks:
                rank = ai_picks.index(h_num) + 1
                bonus = max(5, 16 - (rank * 2))
                score += bonus
                reasons.append(f"🤖 ترشيح AI (#{rank})")
                
            final_bot.append({
                'رقم': f"#{h_num}",
                'الحصان': h_name[:16],
                'فورمة_CF': round(cf_avg, 1),
                'نجاح_CR': round(cr_avg, 1),
                'التقييم': round(score, 1),
                'أسباب_القوة': " + ".join(reasons) if reasons else "-"
            })
            
        if final_bot:
            df_bot = pd.DataFrame(final_bot).sort_values(by='التقييم', ascending=False)
            st.success(f"✅ تم تحليل {len(df_bot)} خيول من مؤشرات Boturfers!")
            st.dataframe(df_bot.head(7), use_container_width=True, hide_index=True)
            
            top_bot = df_bot['رقم'].tolist()
            st.subheader("🎯 الخلاصة المقترحة")
            if len(top_bot) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_bot.pop(0)} و {top_bot.pop(0)}")
            if len(top_bot) >= 3:
                st.write(f"**المكملات (Trio / Quinté):** {top_bot.pop(0)} ، {top_bot.pop(0)} ، {top_bot.pop(0)}")
        elif ai_picks:
            st.info(f"🤖 **ترشيح الذكاء الاصطناعي للموقع:** {' - '.join([f'#{x}' for x in ai_picks])}")
            if len(ai_picks) >= 2:
                st.success(f"**الركيزة الأساسية (Base):** #{ai_picks.pop(0)} و #{ai_picks.pop(0)}")
            if len(ai_picks) >= 3:
                st.write(f"**المكملات (Trio / Quinté):** #{ai_picks.pop(0)} ، #{ai_picks.pop(0)} ، #{ai_picks.pop(0)}")
        else:
            st.error("❌ لم يتم العثور على جدول المشاركين. تأكد من فتح تبويب (Partants) قبل النسخ.")
