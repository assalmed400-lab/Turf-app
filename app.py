import streamlit as st
import pandas as pd
import re

st.set_page_config(page_title="محلل السباقات الشامل", page_icon="🏇", layout="centered")
st.title("🏇 محلل السباقات الذكي (Geny + RAS)")
st.write("ألصق نص السباق من **Geny** أو من **Racing and Sports (Neurals)**")

raw_page_text = st.text_area("📋 نص صفحة السباق:", height=150)

if st.button("🚀 تحليل السباق الآن", use_container_width=True):
    if not raw_page_text.strip():
        st.warning("⚠️ ألصق نص صفحة السباق أولاً!")
    else:
        # مسار Racing and Sports (RAS)
        if "Neurals" in raw_page_text or "TAB" in raw_page_text or "Racing and Sports" in raw_page_text:
            st.info("📡 تم التعرف على بيانات **Racing and Sports (Neurals)**")
            
            # البحث عن النمط الملتصق: اسم الحصان متبوعاً بمؤشر NR (رقم عشري من 3 أرقام مثل 177.9 أو 93.2)
            pattern = re.compile(r'([A-Z\s\'-]{4,35})(\d{2,3}\.\d)')
            matches = pattern.finditer(raw_page_text)
            
            ras_horses = []
            seen = set()
            
            for m in matches:
                raw_name = m.group(1).strip()
                nr_val = float(m.group(2))
                
                # تنظيف الاسم من أي كلمات زائدة في البداية
                clean_name = re.sub(r'^(TAB|HORSE|BP|WT|NR|PR|\d)+\s*', '', raw_name).strip()
                if len(clean_name) < 4 or clean_name in seen:
                    continue
                
                # البحث عن رقم الحصان الحقيقي (1 إلى 24) قبل الاسم مباشرة
                start_pos = max(0, m.start() - 25)
                prefix = raw_page_text[start_pos:m.start()]
                num_matches = re.findall(r'(?<!\d)(\d{1,2})(?!\d|\.)', prefix)
                
                horse_num = "?"
                for n in reversed(num_matches):
                    if 1 <= int(n) <= 24:
                        horse_num = n
                        break
                
                # البحث عن السعر PR بعد المؤشر
                suffix = raw_page_text[m.end():min(len(raw_page_text), m.end() + 40)]
                pr_match = re.search(r'\$(\d+\.\d+)', suffix)
                pr_val = f"${pr_match.group(1)}" if pr_match else "-"
                
                # البحث عن البوابة (BP)
                bp_match = re.search(r'(?<!\d)(\d{1,2})(?!\d|\.)', suffix)
                bp_val = bp_match.group(1) if bp_match and int(bp_match.group(1)) <= 24 else "0"
                
                seen.add(clean_name)
                ras_horses.append({
                    "رقم": f"#{horse_num}",
                    "الحصان": clean_name,
                    "البوابة": bp_val,
                    "مؤشر_NR": nr_val,
                    "السعر_PR": pr_val
                })
            
            if ras_horses:
                df = pd.DataFrame(ras_horses)
                # ترتيب تنازلي حسب مؤشر NR
                df = df.sort_values(by="مؤشر_NR", ascending=False).reset_index(drop=True)
                st.success(f"✅ تم تحليل {len(df)} خيول بنجاح من مؤشرات RAS!")
                st.dataframe(df, use_container_width=True, hide_index=True)
                
                st.subheader("🎯 الخلاصة المقترحة")
                nums = df["رقم"].tolist()
                if len(nums) >= 2:
                    st.info(f"**الركيزة الأساسية (Base):** {nums} و {nums}")
                if len(nums) >= 5:
                    st.write(f"**المكملات (Trio):** {' ، '.join(nums[2:5])}")
            else:
                st.error("⚠️ لم يتم العثور على بيانات خيول، تأكد من نسخ الصفحة كاملة.")
