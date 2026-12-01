import streamlit as st
import re
import pandas as pd

st.set_page_config(page_title="محلل السباقات الشامل", page_icon="🏇", layout="centered")

st.title("🏇 محلل السباقات الذكي (Geny + RAS + Boturfers)")
st.write("ألصق نص السباق من **Geny** أو **RAS** أو **Boturfers** وسيتعرف عليه التطبيق تلقائياً:")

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
        pattern_ras = r'(?P<tab>\d{1,2})(?P<names>[A-Z\'\-\s]+?)(?P<wt>\d{2}\.\d)(?P<nr>\d+\.\d+)\$(?P<pr>\d+(?:\.\d+)?)(?P<bp>\d{1,2})\b'
        
        matches = list(re.finditer(pattern_ras, first_table))
        ras_results = []
        
        if matches:
            max_nr = max(float(m.group('nr')) for m in matches)
            for m in matches:
                tab_num = int(m.group('tab'))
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
                # السطر الأول فقط هو الترشيح المسبق، والسطر الثاني هو النتيجة (يتم تجاهله)
                ai_picks = [int(x) for x in re.findall(r'\b(\d{1,2})\b', p_lines)]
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
            # تجاهل سطر العناوين
            if "CF Cheval" in line or "Ordonner par" in line:
                continue
                
            # البحث عن رقم الخيل في بداية السطر (1 إلى 20)
            m_num = re.match(r'^(\d{1,2})(?:\s+([A-ZÀ-Ÿ\'\-\s]{3,}))?$', line)
            if m_num and 1 <= int(m_num.group(1)) <= 20 and len(line) < 35:
                # حفظ الحصان السابق إذا اكتملت بياناته
                if current_num is not None and len(current_coeffs) >= 3:
                    bot_results.append((current_num, current_name, current_coeffs))
                current_num = int(m_num.group(1))
                current_name = m_num.group(2).strip() if m_num.group(2) else f"حصان #{current_num}"
                current_coeffs = []
                continue
                
            if current_num is not None:
                # التقاط اسم الحصان إذا جاء في سطر منفصل بعد الرقم
                if current_name.startswith("حصان #") and re.match(r'^[A-ZÀ-Ÿ\'\-\s]{3,25}$', line):
                    current_name = line.strip()
                # التقاط المعاملات الرقمية (مثل 4,4 أو 8.6)
                found_nums = re.findall(r'\b(\d{1,2}[.,]\d)\b', line)
                for fn in found_nums:
                    val = float(fn.replace(',', '.'))
                    if 0.0 <= val <= 10.0:
                        current_coeffs.append(val)
                        
        # إضافة آخر حصان في القائمة
        if current_num is not None and len(current_coeffs) >= 3:
            bot_results.append((current_num, current_name, current_coeffs))

        final_bot = []
        for h_num, h_name, coeffs in bot_results:
            # تقسيم المعاملات: أول 3 فورمة (CF)، ثاني 3 نجاح (CR)، ثالث 3 ملاءمة (AP)
            cf_avg = sum(coeffs[:3]) / len(coeffs[:3]) if len(coeffs) >= 3 else 0
            cr_avg = sum(coeffs[3:6]) / len(coeffs[3:6]) if len(coeffs) >= 6 else 0
            ap_avg = sum(coeffs[6:9]) / len(coeffs[6:9]) if len(coeffs) >= 9 else 0
            
            score = (cf_avg * 3.5) + (cr_avg * 3.5) + (ap_avg * 2.0)
            reasons = []
            
            if cf_avg >= 6.0:
                reasons.append(f"⚡ فورمة عالية({round(cf_avg,1)})")
            if cr_avg >= 6.0:
                reasons.append(f"🏆 نسبة نجاح({round(cr_avg,1)})")
            if ap_avg >= 6.5:
                reasons.append(f"🎯 ملاءمة مضمار({round(ap_avg,1)})")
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
            st.success(f"✅ تم تحليل {len(df_bot)} خيول من مؤشرات Boturfers (مع تجاهل النتيجة)!")
            st.dataframe(df_bot.head(7), use_container_width=True, hide_index=True)
            
            top_bot = df_bot['رقم'].tolist()
            st.subheader("🎯 الخلاصة المقترحة")
            if len(top_bot) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_bot.pop(0)} و {top_bot.pop(0)}")
            if len(top_bot) >= 3:
                st.write(f"**المكملات (Trio / Quinté):** {top_bot.pop(0)} ، {top_bot.pop(0)} ، {top_bot.pop(0)}")
        elif ai_picks:
            # خطة احتياطية إذا لم يُنسخ جدول المعاملات كاملاً
            st.warning("⚠️ لم يكتمل نسخ جدول المعاملات، تم الاعتماد على ترشيح الذكاء الاصطناعي للموقع:")
            st.info(f"**الركيزة الأساسية (Base):** #{ai_picks.pop(0)} و #{ai_picks.pop(0)}")
            if len(ai_picks) >= 3:
                st.write(f"**المكملات (Trio / Quinté):** #{ai_picks.pop(0)} ، #{ai_picks.pop(0)} ، #{ai_picks.pop(0)}")
        else:
            st.error("❌ لم يتم العثور على جدول المشاركين. تأكد من فتح تبويب (Partants) قبل النسخ.")

    # ==========================================================
    # المسار الثالث: بيانات Geny Courses
    # ==========================================================
    else:
        st.info("📡 تم التعرف على بيانات **Geny Courses**")
        press_scores = {}
        if "Favoris" in raw_page_text:
            _, _, fav_sec = raw_page_text.partition("Favoris")
