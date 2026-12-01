import streamlit as st
import pandas as pd
import re

# إعداد الصفحة لتناسب شاشة الهاتف
st.set_page_config(page_title="محلل سباقات الخيول", page_icon="🏇", layout="centered")

st.title("🏇 محلل السباقات الذكي (Geny + RAS)")
st.caption("انسخ صفحة السباق كاملة من الهاتف والصقها بالأسفل")

raw_text = st.text_area("📋 الصق نص السباق هنا:", height=180, placeholder="اضغط مطولاً هنا واختر لصق (Paste)...")

def parse_ras(text):
    horses = []
    seen_horses = set()
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    
    # كلمات مستبعدة ليست أسماء خيول
    ignored_words = {
        'TAB', 'HORSE', 'BP', 'WT', 'NR', 'PR', 'JOCKEY', 'TRAINER', 'FORM', 
        'RACE', 'RACING', 'SPORTS', 'NEURAL', 'WIN', 'PLACE', 'ODDS', 'GEAR',
        'LAST', 'RUN', 'DAYS', 'AGE', 'SEX', 'WGT', 'BAR', 'RTG', 'PMU', 'FR'
    }

    for i, line in enumerate(lines):
        # البحث عن مؤشر NR (رقم عشري مثل 93.2 أو 131.5)
        nr_match = re.search(r'\b(\d{2,3}\.\d)\b', line)
        if not nr_match:
            continue
            
        nr_val = float(nr_match.group(1))
        # استبعاد الأرقام التي قد تكون أوزاناً (عادة بين 50.0 و 65.0 إلا إذا كان السطر يحتوي على $)
        if 48.0 <= nr_val <= 66.0 and '$' not in line and (i + 1 < len(lines) and '$' not in lines[i+1]):
            continue

        # دمج السطر الحالي مع 3 أسطر قبله وسطر بعده لضمان عدم ضياع أي معلومة
        start_idx = max(0, i - 3)
        end_idx = min(len(lines), i + 2)
        block = " ".join(lines[start_idx:end_idx])

        # 1. استخراج السعر PR
        pr_match = re.search(r'\$(\d+(?:\.\d+)?)', block)
        pr_str = f"${pr_match.group(1)}" if pr_match else "-"

        # 2. استخراج اسم الحصان (حروف كبيرة فقط، كلمتان أو أكثر أو كلمة طويلة)
        name_candidates = re.findall(r'\b[A-Z]{3,}(?:\s+[A-Z]{2,})*\b', block)
        valid_names = [
            n for n in name_candidates 
            if n not in ignored_words and not any(w in ignored_words for w in n.split())
        ]
        if not valid_names:
            continue
        horse_name = max(valid_names, key=len)

        # تجنب تكرار نفس الحصان
        if horse_name in seen_horses:
            continue

        # 3. استخراج رقم الحصان الحقيقي (عدد صحيح بين 1 و 24)
        horse_num = "?"
        # البحث عن رقم يسبق اسم الحصان مباشرة أو في بداية السطر
        before_name = block.split(horse_name)
        nums_before = re.findall(r'\b(\d{1,2})\b', before_name)
        for n in reversed(nums_before):
            if 1 <= int(n) <= 24:
                horse_num = n
                break
        
        # إذا لم يُعثر عليه قبل الاسم، نبحث في بداية الأسطر القريبة
        if horse_num == "?":
            for l in lines[start_idx:i+1]:
                m = re.match(r'^(\d{1,2})\b', l)
                if m and 1 <= int(m.group(1)) <= 24:
                    horse_num = m.group(1)
                    break

        # 4. استخراج البوابة (BP)
        bp_match = re.search(r'\((\d{1,2})\)', block)
        barrier = bp_match.group(1) if bp_match else "-"

        seen_horses.add(horse_name)
        horses.append({
            "رقم": f"#{horse_num}",
            "الحصان": horse_name,
            "البوابة": barrier,
            "مؤشر_NR": nr_val,
            "السعر_PR": pr_str
        })

    df = pd.DataFrame(horses)
    if not df.empty:
        # ترتيب تنازلي من الأعلى مؤشراً إلى الأقل
        df = df.sort_values(by="مؤشر_NR", ascending=False).reset_index(drop=True)
    return df

def parse_geny(text):
    horses = []
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    
    # البحث عن سطور الخيول في Geny (رقم + اسم الحصان + سجل Musique)
    for i, line in enumerate(lines):
        m = re.match(r'^(\d{1,2})\s+([A-ZÀ-Ÿ\s\'-]{3,})$', line)
        if m:
            num = int(m.group(1))
            if not (1 <= num <= 24):
                continue
            name = m.group(2).strip()
            context = " ".join(lines[i:min(len(lines), i+6)])
            
            score = 0
            reasons = []
            
            # نقاط السجل (Musique) لآخر مشاركات
            musique_match = re.search(r'\b([1-9pDa][a-zA-Z0-9\(\)]{2,})\b', context)
            if musique_match:
                mus = musique_match.group(1)
                if mus.startswith('1'):
                    score += 30
                    reasons.append("فائز مؤخراً")
                elif mus.startswith(('2', '3')):
                    score += 20
                    reasons.append("منصة تتويج")
            
            # فحص الترشيحات والصحافة
            if "Favori" in context or "Base" in context:
                score += 25
                reasons.append("مرشح قوي")
            if "Dernière minute" in context or "Tuyau" in context:
                score += 20
                reasons.append("توصية اللحظة الأخيرة")
                
            # استخراج السعر (Cote PMU)
            cote_match = re.search(r'\b(\d{1,2}[.,]\d)\b', context)
            cote = cote_match.group(1) if cote_match else "-"
            if cote != "-":
                try:
                    c_val = float(cote.replace(',', '.'))
                    if c_val < 6.0:
                        score += 25
                        reasons.append(f"سعر منخفض ({cote})")
                    elif c_val < 12.0:
                        score += 15
                except:
                    pass

            horses.append({
                "رقم": f"#{num}",
                "الحصان": name,
                "السعر": cote,
                "النقاط": score,
                "أسباب القوة": " + ".join(reasons) if reasons else "مشارك"
            })
            
    df = pd.DataFrame(horses)
    if not df.empty:
        df = df.sort_values(by="النقاط", ascending=False).reset_index(drop=True)
    return df

if raw_text:
    # التعرف التلقائي على المصدر
    is_ras = any(k in raw_text for k in ["Racing and Sports", "Neural", "NR", "PR", "$"])
    
    if is_ras:
        st.info("📡 تم التعرف على بيانات **Racing and Sports (Neurals)**")
        df_res = parse_ras(raw_text)
        if not df_res.empty:
            st.success(f"✅ تم تحليل {len(df_res)} خيول بنجاح من مؤشرات RAS!")
            # عرض كل الخيول المستخرجة بدون اقتطاع
            st.dataframe(df_res, use_container_width=True, hide_index=True)
            
            # الخلاصة المقترحة
            st.subheader("🎯 الخلاصة المقترحة")
            top_horses = df_res["رقم"].tolist()
            if len(top_horses) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_horses} و {top_horses}")
            if len(top_horses) >= 5:
                st.write(f"**المكملات (Trio):** {' ، '.join(top_horses[2:5])}")
            if len(top_horses) >= 7:
                st.write(f"**توسيع الخماسي (Quinté):** {' ، '.join(top_horses[5:7])}")
        else:
            st.warning("⚠️ لم يتم العثور على جدول مؤشرات واضح. تأكد من نسخ الصفحة كاملة.")
            
    else:
        st.info("📡 تم التعرف على بيانات **Geny Courses**")
        df_res = parse_geny(raw_text)
        if not df_res.empty:
            st.success(f"✅ تم تحليل {len(df_res)} خيول بنجاح من Geny!")
            st.dataframe(df_res.head(10), use_container_width=True, hide_index=True)
            
            st.subheader("🎯 الخلاصة المقترحة")
            top_horses = df_res["رقم"].tolist()
            if len(top_horses) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_horses} و {top_horses}")
            if len(top_horses) >= 5:
                st.write(f"**المكملات (Trio / Quinté):** {' ، '.join(top_horses[2:6])}")
        else:
            st.warning("⚠️ تعذر استخراج الخيول. تأكد من نسخ قائمة المشاركين من Geny.")
