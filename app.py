import streamlit as st
import re
import pandas as pd

st.set_page_config(page_title="محلل RAS الذكي", page_icon="🏇", layout="centered")

st.title("🏇 محلل سباقات Racing and Sports (RAS)")
st.write("افتح تبويب **Neurals** في صفحة السباق، انسخ الصفحة كاملة (Select All + Copy) وألصقها هنا:")

raw_page_text = st.text_area("نص صفحة السباق (RAS):", height=160, placeholder="ألصق نص صفحة RAS هنا...")


def parse_second_table_stats(digits_str, expected_bp):
    """تفكيك سلسلة الأرقام الملتصقة في الجدول الثاني مع التحقق عبر رقم البوابة BP"""
    bp_str = str(expected_bp)
    # الأعمدة هي: HCP, CP, CF, TIM, JAT, AJT, BP, WET, CRS, D$, DLR (11 عموداً)
    # نبحث عن موضع BP في النصف الثاني من السلسلة لتقسيمها إلى 6 أعمدة قبله و 4 أعمدة بعده
    best_split = None

    def split_n_fields(s, n):
        res = []
        def backtrack(idx, current):
            if len(current) == n:
                if idx == len(s):
                    res.append(list(current))
                return
            rem_chars = len(s) - idx
            rem_fields = n - len(current)
            if rem_chars < rem_fields or rem_chars > rem_fields * 3:
                return
            # جرب أخذ رقم من خانة واحدة أو خانتين أو ثلاث
            for length in (2, 1, 3):
                if idx + length <= len(s):
                    chunk = s[idx:idx + length]
                    if length > 1 and chunk.startswith('0'):
                        continue
                    val = int(chunk)
                    if val <= 150:
                        current.append(val)
                        backtrack(idx + length, current)
                        current.pop()
                        if len(res) >= 5:
                            return
        backtrack(0, [])
        return res

    for pos in range(4, len(digits_str) - 3):
        if digits_str[pos:pos + len(bp_str)] == bp_str:
            left_part = digits_str[:pos]
            right_part = digits_str[pos + len(bp_str):]
            left_options = split_n_fields(left_part, 6)
            right_options = split_n_fields(right_part, 4)
            if left_options and right_options:
                # نختار التقسيم الأكثر منطقية (حيث HCP غالباً 0 أو صغير)
                left_options.sort(key=lambda x: (x[0] != 0, -x[3], -x[4]))
                best_split = (left_options[0], right_options[0])
                break

    if best_split:
        left, right = best_split
        return {
            'hcp': left[0], 'cp': left[1], 'cf': left[2],
            'tim': left[3], 'jat': left[4], 'ajt': left[5],
            'wet': right[0], 'crs': right[1], 'ds': right[2], 'dlr': right[3]
        }
    return {'hcp': 0, 'cp': 0, 'cf': 0, 'tim': 0, 'jat': 0, 'ajt': 0, 'wet': 0, 'crs': 0, 'ds': 0, 'dlr': 0}


if st.button("🚀 تحليل وكسر ترتيب الموقع", use_container_width=True):
    if not raw_page_text.strip():
        st.warning("⚠️ المربع فارغ! ألصق نص صفحة السباق أولاً.")
    elif "$" not in raw_page_text:
        st.error("❌ لم يتم العثور على بيانات الأسعار ($). تأكد من فتح تبويب Neurals قبل النسخ.")
    else:
        first_table, _, second_table = raw_page_text.partition("Set Preference Scale")
        if "PRBP" in first_table:
            _, _, first_table = first_table.partition("PRBP")

        # 1. استخراج بيانات الجدول الأول عبر التقطيع عند علامة ($)
        segments = first_table.split('$')
        ras_results = []

        if len(segments) > 1:
            m_first = re.search(
                r'(?P<tab>\d{1,2})(?P<names>[A-Z][A-Z\'\-\&\.\s]{2,120}?)(?P<wt>\d{2}\.\d)(?P<nr>\d{1,3}\.\d)$',
                segments[0].strip()
            )
            pending_horse = m_first.groupdict() if m_first else None

            for idx in range(1, len(segments)):
                seg = segments[idx].strip()
                if idx < len(segments) - 1:
                    m_mid = re.match(
                        r'^(?P<pr>\d+\.\d)(?P<nums>\d+?)(?P<next_names>[A-Z][A-Z\'\-\&\.\s]{2,120}?)(?P<next_wt>\d{2}\.\d)(?P<next_nr>\d{1,3}\.\d)$',
                        seg
                    )
                    if m_mid and pending_horse:
                        nums = m_mid.group('nums')
                        bp_val, next_tab = 1, 1
                        if len(nums) == 2:
                            bp_val, next_tab = int(nums[0]), int(nums[1])
                        elif len(nums) == 3:
                            if 1 <= int(nums[:2]) <= 20 and 1 <= int(nums[2]) <= 9:
                                bp_val, next_tab = int(nums[:2]), int(nums[2])
                            else:
                                bp_val, next_tab = int(nums[0]), int(nums[1:])
                        elif len(nums) >= 4:
                            bp_val, next_tab = int(nums[:2]), int(nums[2:4])

                        pending_horse['pr'] = m_mid.group('pr')
                        pending_horse['bp'] = bp_val
                        ras_results.append(pending_horse)

                        pending_horse = {
                            'tab': str(next_tab),
                            'names': m_mid.group('next_names'),
                            'wt': m_mid.group('next_wt'),
                            'nr': m_mid.group('next_nr')
                        }
                else:
                    m_last = re.match(r'^(?P<pr>\d+\.\d)(?P<bp>\d{1,2})', seg)
                    if m_last and pending_horse:
                        pending_horse['pr'] = m_last.group('pr')
                        pending_horse['bp'] = int(m_last.group('bp'))
                        ras_results.append(pending_horse)

        # 2. ربط كل حصان بمؤشراته في الجدول الثاني (TIM, JAT, AJT, WET, CRS)
        second_table_stats = {}
        if second_table:
            for h in ras_results:
                tab_s = str(int(h['tab']))
                nr_s = re.escape(h['nr'])
                pattern = rf'(?<!\d){tab_s}[A-Z][A-Z\'\-\&\.\s]{{1,45}}?{nr_s}(?P<digits>\d{{10,24}})'
                m_sec = re.search(pattern, second_table)
                if m_sec:
                    second_table_stats[int(h['tab'])] = parse_second_table_stats(
                        m_sec.group('digits'), int(h['bp'])
                    )

        if ras_results:
            final_ras = []
            max_nr = max(float(h['nr']) for h in ras_results) or 1.0
            max_tim = max((s['tim'] for s in second_table_stats.values()), default=0) or 1
            max_jat = max((s['jat'] for s in second_table_stats.values()), default=0) or 1

            for h in ras_results:
                tab_num = int(h['tab'])
                if not (1 <= tab_num <= 24):
                    continue

                horse_name = h['names'].strip()[:16].strip()
                wt = float(h['wt'])
                nr_score = float(h['nr'])
                price = float(h['pr'])
                bp = int(h['bp'])

                st2 = second_table_stats.get(
                    tab_num, {'tim': 0, 'jat': 0, 'ajt': 0, 'wet': 0, 'crs': 0}
                )
                tim = st2['tim']
                jat = st2['jat']
                ajt = st2['ajt']
                wet = st2['wet']
                crs = st2['crs']

                score = 0.0
                reasons = []

                # أ. سرعة المضمار TIM (أقوى مؤشر لكسر الترتيب - حتى 35 نقطة)
                if tim > 0:
                    tim_pts = (tim / max_tim) * 35
                    score += tim_pts
                    if tim >= 70:
                        reasons.append(f"⚡سرعة({tim})")

                # ب. كفاءة الفارس JAT وتناغم المدرب AJT (حتى 30 نقطة)
                if jat > 0:
                    jat_pts = (jat / max_jat) * 22
                    score += jat_pts
                    if jat >= 70:
                        reasons.append(f"🏇فارس({jat})")
                if ajt >= 15:
                    score += min(8, ajt / 4)
                    reasons.append(f"🤝مدرب({ajt})")

                # ج. تخصص الأرضية والمضمار (WET & CRS)
                if wet >= 15:
                    score += 5
                    reasons.append(f"🌧️أرضية({wet})")
                if crs >= 12:
                    score += 4

                # د. مؤشر الموقع NR بوزن متوازن (20 نقطة فقط كي لا يبتلع النتائج)
                nr_pts = (nr_score / max_nr) * 20
                score += nr_pts

                # هـ. البوابة والوزن الخفيف
                if 1 <= bp <= 4:
                    score += 6
                    reasons.append(f"🚪بوابة({bp})")
                elif bp >= 11:
                    score -= 3

                if wt <= 56.0:
                    score += 5
                    reasons.append(f"⚖️خفيف({wt})")

                # و. مكافأة "كاسر الترتيب" (حصان بمؤشرات خفية قوية وسعر مرتفع)
                if price >= 8.0 and (tim >= 60 or jat >= 70):
                    score += 12
                    reasons.append(f"💎كاسر(${price})")

                final_ras.append({
                    'رقم': f"#{tab_num}",
                    'الحصان': horse_name,
                    'التقييم': round(score, 1),
                    'TIM': tim,
                    'JAT': jat,
                    'AJT': ajt,
                    'NR': nr_score,
                    'السعر': f"${price}",
                    'مفاتيح_القوة': " + ".join(reasons) if reasons else "-"
                })

            df_ras = pd.DataFrame(final_ras).sort_values(by='التقييم', ascending=False)
            st.success(f"✅ تم تحليل {len(df_ras)} خيول ودمج الجدول الثاني بنجاح!")
            st.dataframe(df_ras, use_container_width=True, hide_index=True)

            top_ras = df_ras['رقم'].tolist()
            st.subheader("🎯 الخلاصة المقترحة (كسر الترتيب)")
            if len(top_ras) >= 2:
                st.info(f"**الركيزة الأساسية (Base):** {top_ras.pop(0)} و {top_ras.pop(0)}")
            if len(top_ras) >= 2:
                st.write(f"**المكملات (Trio / Quarté):** {top_ras.pop(0)} ، {top_ras.pop(0)}")
        else:
